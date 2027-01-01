#!/usr/bin/env python3
"""Emulated qBTC wrap engine: mint 1:1 against a verified L1 lock,
burn authorising release, narrow emergency pause, forced exit.

QUANTUM_WRAP_SPEC.md sections 1-2, 7 and DECISIONS.md sections 2
(rollup) and 6 (qBTC emergency pause). Until now
``prototype/mirror_chain.py`` presupposed qBTC already exists and
``prototype/ledger.py`` / ``prototype/signet.py`` modelled the
Phase 1 lock/mint/burn/release flow; what was missing is qBTC
itself as a token with its own conservation law. This module is
that engine, under the decided parameters -- no decision is
reopened here:

- ``mint``: credits qBTC 1:1 (1 qBTC sat per locked sat) against
  lock evidence that the caller has *already verified* on Signet
  (``txid`` / ``vout`` / ``sats`` / ``vault_address``). There is no
  separate mint amount to get wrong: the minted amount is the
  locked amount, by construction.
- Fresh address per lock (spec section 2): a vault address may be
  used for exactly one lock, ever -- not again after release
  (spec section 7, burn step 4). Blast-radius control, not hiding:
  a Taproot vault's aggregate key is public from lock time (spec
  section 5.1), and this module claims nothing else.
- Duplicate / replay refusal: a ``(txid, vout)`` pair mints once,
  ever. The registry is never cleared, so replaying the evidence
  after a burn and release is refused exactly like replaying it
  immediately. The same transaction may fund several locks only
  through different outputs, each to its own fresh vault.
- ``burn``: destroys qBTC and authorises release of the same
  number of sats to a destination that is not any vault ever used.
  Burn (like redeem and forced exit) never halts -- not under the
  emergency pause, not for any other reason in this engine.
- Conservation: with no backing loss, qBTC in circulation equals
  sats locked minus sats released, exactly, after every operation
  (``conservation_check``). In full: circulation + burned ==
  minted == locked, and backing + released + lost == locked.
- Backing loss and haircut: if locked bitcoin is lost (the spec
  section 5.1 case -- a vault spent out from under the wrap), the
  loss is recorded against the specific lock
  (``record_vault_loss``) and backing falls below circulation.
  Burns then release pro-rata -- ``floor(burned * backing /
  circulation)`` -- so no burner can drain more than its share
  ahead of the holders who remain, the release never exceeds the
  backing that exists, and the shortfall is reported as an
  explicit ``haircut_sats`` on the authorisation, never printed
  away. Flooring favours the remaining holders by under a sat;
  a 1-sat burn under a haircut may release 0. The pause cannot
  un-steal backing (DECISIONS.md section 6); this is the honest
  accounting for that case, and the 5% insurance fund is not
  modelled as covering it (spec section 5.1 says it cannot cover
  a total loss). While backing is below circulation, new mint is
  refused outright (maintenance fix, 2026-12-17): minting 1:1 into
  a known-impaired wrap instantly transfers value from the new
  minter to the old holders -- measured, 100,000 sats locked into
  a 50%-backed 100,000-sat wrap redeemed for 75,000 at once, the
  old holders gaining the other 25,000. An impaired wrap winds
  down through burns and forced exits (which never halt); mint
  reopens only once nothing impaired circulates. Any flooring
  residue left in backing after a full wind-down stays locked --
  no operation here can claim it, which is stated, not hidden.
- Emergency pause (DECISIONS.md section 6, parameters in
  ``decisions.py``): a qualifying trigger attested by 7-of-11
  operators with an anchored evidence hash halts new qBTC mint
  for 72 logical hours; extension needs 9-of-11 plus renewed
  evidence -- a hash already used in the episode, the declaration's
  included, is refused, so one anchored hash cannot extend the
  pause forever (maintenance fix, 2026-12-17; the asset halt in
  ``decisions.py`` already enforced this, the wrap did not) -- in
  72-hour increments; resume needs 9-of-11. Burn,
  transfer and forced exit never halt. A mint call without a
  logical hour cannot prove the pause has expired and fails
  closed while a pause is recorded; expiry itself is automatic,
  no vote needed.
- Forced exit (DECISIONS.md section 2): a censored holder escrows
  qBTC with ``request_forced_exit`` and, 7 days (168 logical
  hours) later, ``execute_forced_exit`` burns the escrow and
  authorises the release (haircut rules identical to a burn).
  Executing early is refused; executing twice is refused; the
  owner may cancel before execution and recover the escrow.
  Request and execution both run during a pause.

All amounts are integer sats (qBTC sats for balances, L1 sats for
locks and releases -- the 1:1 unit). Logical hours are caller
inputs, as elsewhere in the prototype.

Honest limits -- emulation only, labelled as such: there is no
rollup here and no L1 movement. Lock evidence is an input the
caller asserts was already verified (Signet round trips closed
2026-12-15, ROADMAP.md WP5); this module checks its shape, its
freshness and its non-replay, but verifies no proof, no
confirmation count, no hybrid Schnorr + ML-DSA-65 signature
(spec section 4) and no vault script. A release is an
*authorisation record*, not a broadcast transaction; whether the
vault honours it, and forced-exit inclusion on L1 within any
window, are outside the emulation. Operator attestations are
named counts, not verified signatures, and evidence hashes are
auditable anchors, not proof the trigger is true (the same limit
DECISIONS.md sections 5-6 state). Vault-loss records are likewise
caller-asserted observations of an L1 spend. Nothing here moves
real money, touches mainnet, or makes the L1 backing
quantum-resistant.
"""

try:
    from prototype import decisions as D
except ImportError:  # running inside prototype/ directly
    import decisions as D

FORCED_EXIT_HOURS = 7 * 24       # DECISIONS.md section 2: 7 days
PAUSE_HOURS = D.PAUSE_HOURS      # 72 (DECISIONS.md section 6)


class QbtcWrapError(Exception):
    pass


def _check_name(name, value):
    # A name carrying surrounding whitespace is a second identity
    # for the same party: balances, the fresh-vault-address set
    # and release addresses are all keyed on the raw string, so
    # "alice " held a balance apart from "alice" and a used vault
    # address wearing a trailing space counted as fresh (the
    # derivatives and perp books closed this in amendments 11
    # and 14; the wrap still had it). Non-blank, no surrounding
    # whitespace, as written.
    if not isinstance(value, str) or not value.strip() \
            or value != value.strip():
        raise QbtcWrapError(
            f"{name} must be a non-blank name with no "
            "surrounding whitespace")


def _check_sats(name, value, allow_zero=False):
    if isinstance(value, bool) or not isinstance(value, int) \
            or value < 0 or (value == 0 and not allow_zero):
        raise QbtcWrapError(
            f"{name} must be a {'non-negative' if allow_zero else 'positive'}"
            f" integer of sats, got {value!r}")


def _check_hour(hour, required=False):
    if hour is None:
        if required:
            raise QbtcWrapError("hour must be a non-negative integer")
        return
    if isinstance(hour, bool) or not isinstance(hour, int) or hour < 0:
        raise QbtcWrapError("hour must be a non-negative integer")


def _check_txid(txid):
    if not isinstance(txid, str) or len(txid) != 64 \
            or any(c not in "0123456789abcdef" for c in txid):
        raise QbtcWrapError("txid must be 64 lowercase hex")


def _check_evidence(evidence_hash):
    if not isinstance(evidence_hash, str) \
            or len(evidence_hash) != 64 \
            or any(c not in "0123456789abcdef" for c in evidence_hash):
        raise QbtcWrapError("evidence hash must be 64 lowercase hex")


def _check_operators(attesting_operators):
    if isinstance(attesting_operators, bool) \
            or not isinstance(attesting_operators, int) \
            or not 0 <= attesting_operators <= 11:
        raise QbtcWrapError("attesting operators must be 0..11")


class QbtcWrap:
    """One emulated qBTC wrap: balances, locks, pause, forced exits."""

    def __init__(self):
        self.balances = {}          # owner -> qBTC sats (spendable)
        self._escrow = {}           # forced-exit id -> record
        self._locks = {}            # (txid, vout) -> lock record
        self._lock_order = []       # lock keys, mint order (FIFO release)
        self._lock_cursor = 0       # first lock that may still back
        self._circulation = 0       # spendable + escrowed, maintained
        self._vaults_ever = set()   # every vault address ever locked to
        self._total_locked = 0      # L1 sats ever locked (evidence)
        self._total_released = 0    # L1 sats release-authorised
        self._total_lost = 0        # L1 sats recorded lost from vaults
        self._total_minted = 0      # qBTC sats ever minted
        self._total_burned = 0      # qBTC sats ever burned
        self._total_haircut = 0     # burned sats not released (loss)
        self._pause = None          # {trigger, until_hour, extensions}
        self._next_authorization = 1
        self._next_forced_exit = 1
        self.events = []

    # -- views ----------------------------------------------------
    def balance(self, owner):
        _check_name("owner", owner)
        return self.balances.get(owner, 0)

    def escrowed(self, owner):
        """qBTC sats of ``owner`` sitting in open forced exits."""
        _check_name("owner", owner)
        return sum(r["sats"] for r in self._escrow.values()
                   if r["owner"] == owner and r["state"] == "open")

    def circulation(self):
        """All qBTC sats in existence: spendable plus escrowed.

        A maintained counter, not a rescan: mint and burn each
        read circulation, so summing every balance and escrow
        per operation made a run of n distinct-owner mints
        quadratic (2,000/4,000 mints = 0.17/1.10 s, measured
        2026-12-18 on a loaded VM). Only mint creates and only
        a booked burn destroys; transfer and forced-exit
        escrow move sats inside circulation.
        ``conservation_check`` still recomputes from the
        balances and escrow and holds the counter to them, so
        the audit lost nothing.
        """
        return self._circulation

    def _recomputed_circulation(self):
        return sum(self.balances.values()) + sum(
            r["sats"] for r in self._escrow.values()
            if r["state"] == "open")

    def backing(self):
        """L1 sats still locked behind the wrap, per the records."""
        return self._total_locked - self._total_released - self._total_lost

    def backing_ratio_bps(self):
        """Backing / circulation in bps; None when nothing circulates."""
        circ = self.circulation()
        if circ == 0:
            return None
        return self.backing() * 10_000 // circ

    def redemption_value(self, sats):
        """Release a burn of ``sats`` would authorise right now.

        1:1 while backing covers circulation; pro-rata (floored)
        under a haircut. Pure preview: mutates nothing.
        """
        _check_sats("sats", sats, allow_zero=True)
        circ = self.circulation()
        if circ == 0 or self.backing() >= circ:
            return sats
        return sats * self.backing() // circ

    def lock(self, txid, vout):
        """Copy of one lock record, or None if never minted against."""
        record = self._locks.get((txid, vout))
        return None if record is None else dict(record)

    def pause_state(self, hour=None):
        """Recorded pause plus whether it halts minting at ``hour``.

        Without an hour, expiry cannot be proved, so a recorded
        pause reports as halting (fail closed, mint side only).
        """
        if self._pause is None:
            return {"paused": False, "halts": (), "never_halts":
                    D.PAUSE_NEVER_HALTS, "until_hour": None}
        _check_hour(hour)
        active = hour is None or hour < self._pause["until_hour"]
        return {"paused": active,
                "halts": D.PAUSE_HALTS if active else (),
                "never_halts": D.PAUSE_NEVER_HALTS,
                "trigger": self._pause["trigger"],
                "until_hour": self._pause["until_hour"],
                "extensions": self._pause["extensions"]}

    def conservation_check(self):
        """Exact conservation, or raise. Returns True when it holds.

        Circulation + burned == minted == locked (qBTC is created
        only 1:1 against a lock and destroyed only by burning),
        backing + released + lost == locked, the per-lock backing
        records sum to the backing, and -- with no recorded loss --
        circulation == locked - released, the headline 1:1 law.
        """
        circ = self._recomputed_circulation()
        problems = []
        if circ != self._circulation:
            problems.append(
                f"maintained circulation {self._circulation} "
                f"!= recomputed {circ}")
        if circ + self._total_burned != self._total_minted:
            problems.append(
                f"circulation {circ} + burned {self._total_burned}"
                f" != minted {self._total_minted}")
        if self._total_minted != self._total_locked:
            problems.append(
                f"minted {self._total_minted} != locked"
                f" {self._total_locked}")
        if self.backing() + self._total_released + self._total_lost \
                != self._total_locked:
            problems.append("backing + released + lost != locked")
        per_lock = sum(r["backing_sats"] for r in self._locks.values())
        if per_lock != self.backing():
            problems.append(
                f"per-lock backing {per_lock} != backing {self.backing()}")
        if self._total_lost == 0 \
                and circ != self._total_locked - self._total_released:
            problems.append(
                f"circulation {circ} != locked - released"
                f" {self._total_locked - self._total_released}")
        if any(v < 0 for v in self.balances.values()) \
                or self.backing() < 0:
            problems.append("negative balance or backing")
        if problems:
            raise QbtcWrapError(
                "conservation broken: " + "; ".join(problems))
        return True

    def summary(self):
        return {"circulation_sats": self.circulation(),
                "backing_sats": self.backing(),
                "backing_ratio_bps": self.backing_ratio_bps(),
                "total_locked_sats": self._total_locked,
                "total_released_sats": self._total_released,
                "total_lost_sats": self._total_lost,
                "total_minted_sats": self._total_minted,
                "total_burned_sats": self._total_burned,
                "total_haircut_sats": self._total_haircut,
                "locks": len(self._locks)}

    # -- mint -----------------------------------------------------
    def mint(self, owner, txid, vout, sats, vault_address, hour=None):
        """Mint qBTC 1:1 against already-verified lock evidence.

        Refused, with state unchanged, when: the pause halts
        minting at ``hour`` (or no hour is given while a pause is
        recorded), the ``(txid, vout)`` evidence was already minted
        against (duplicate/replay, forever), or the vault address
        was ever used for a previous lock (fresh address per lock,
        never reused). Returns the mint record.
        """
        _check_name("owner", owner)
        _check_txid(txid)
        if isinstance(vout, bool) or not isinstance(vout, int) or vout < 0:
            raise QbtcWrapError("vout must be a non-negative integer")
        _check_sats("sats", sats)
        _check_name("vault_address", vault_address)
        _check_hour(hour)
        if self._pause is not None and (
                hour is None or hour < self._pause["until_hour"]):
            raise QbtcWrapError(
                "qBTC mint halted by emergency pause until hour "
                f"{self._pause['until_hour']} (burn and forced exit"
                " never halt)")
        if self.backing() < self.circulation():
            raise QbtcWrapError(
                "qBTC mint refused: backing "
                f"{self.backing()} sats is below circulation "
                f"{self.circulation()} sats after a recorded vault"
                " loss; minting 1:1 into an impaired wrap would"
                " transfer value from the new minter to the old"
                " holders (burn and forced exit never halt; mint"
                " reopens once nothing impaired circulates)")
        if (txid, vout) in self._locks:
            raise QbtcWrapError(
                f"lock evidence {txid}:{vout} already minted against"
                " (duplicate/replay refused)")
        if vault_address in self._vaults_ever:
            raise QbtcWrapError(
                f"vault address {vault_address!r} already used;"
                " every lock needs a fresh address, never reused")
        record = {"txid": txid, "vout": vout, "owner": owner,
                  "sats": sats, "backing_sats": sats,
                  "vault_address": vault_address, "hour": hour}
        self._locks[(txid, vout)] = record
        self._lock_order.append((txid, vout))
        self._vaults_ever.add(vault_address)
        self._total_locked += sats
        self._total_minted += sats
        self._circulation += sats
        self.balances[owner] = self.balances.get(owner, 0) + sats
        result = {"kind": "mint", **record, "minted_sats": sats,
                  "balance_sats": self.balances[owner],
                  "circulation_sats": self.circulation()}
        self.events.append(result)
        return result

    # -- transfer -------------------------------------------------
    def transfer(self, owner, to, sats):
        """Move qBTC between holders. Never halted by the pause."""
        _check_name("owner", owner)
        _check_name("to", to)
        _check_sats("sats", sats)
        if self.balances.get(owner, 0) < sats:
            raise QbtcWrapError(
                f"{owner!r} holds {self.balances.get(owner, 0)} qBTC"
                f" sats, cannot transfer {sats}")
        self.balances[owner] -= sats
        self.balances[to] = self.balances.get(to, 0) + sats
        result = {"kind": "transfer", "owner": owner, "to": to,
                  "sats": sats}
        self.events.append(result)
        return result

    # -- burn / release -------------------------------------------
    def _burn_booked(self, owner, burned, release_address, hour, via,
                     circulation_before):
        """Book a burn; return the release authorisation.

        The burned sats must already be out of the spendable /
        escrow balances, and ``circulation_before`` is the
        circulation including them, so the haircut share is judged
        against every holder who existed before this burn.
        """
        if circulation_before == 0 or self.backing() >= circulation_before:
            release = burned
        else:
            release = burned * self.backing() // circulation_before
        haircut = burned - release
        # Allocate the release against lock backing, oldest first,
        # so per-lock records always sum to the backing. The scan
        # starts at a cursor, not at the first lock ever: a lock's
        # backing only falls (burn, recorded loss), so a drained
        # prefix stays drained, and rescanning it made n burns
        # quadratic (2,000/4,000 one-sat burns = 4.7/10.9 s,
        # measured 2026-12-18 on a loaded VM). Same locks drained
        # in the same order.
        remaining = release
        while self._lock_cursor < len(self._lock_order) and \
                self._locks[self._lock_order[self._lock_cursor]][
                    "backing_sats"] == 0:
            self._lock_cursor += 1
        for index in range(self._lock_cursor,
                           len(self._lock_order)):
            if remaining == 0:
                break
            record = self._locks[self._lock_order[index]]
            take = min(record["backing_sats"], remaining)
            record["backing_sats"] -= take
            remaining -= take
        assert remaining == 0  # release never exceeds backing
        self._circulation -= burned
        self._total_burned += burned
        self._total_released += release
        self._total_haircut += haircut
        result = {"kind": "release_authorization",
                  "authorization_id": self._next_authorization,
                  "via": via, "owner": owner,
                  "burned_sats": burned, "release_sats": release,
                  "haircut_sats": haircut,
                  "release_address": release_address, "hour": hour,
                  "circulation_sats": self.circulation(),
                  "backing_sats": self.backing()}
        self._next_authorization += 1
        self.events.append(result)
        return result

    def _check_release_address(self, release_address):
        _check_name("release_address", release_address)
        if release_address in self._vaults_ever:
            raise QbtcWrapError(
                "release address is a vault address; vaults are"
                " never reused (spec section 7)")

    def burn(self, owner, sats, release_address, hour=None):
        """Burn qBTC, authorising release of the same sats.

        Never halted -- not by the emergency pause, not under a
        haircut (a burn against zero backing releases 0 and
        reports the whole amount as haircut; the exit still
        completes). Returns the release authorisation record.
        """
        _check_name("owner", owner)
        _check_sats("sats", sats)
        self._check_release_address(release_address)
        _check_hour(hour)
        if self.balances.get(owner, 0) < sats:
            raise QbtcWrapError(
                f"{owner!r} holds {self.balances.get(owner, 0)} qBTC"
                f" sats, cannot burn {sats}")
        circulation_before = self.circulation()
        self.balances[owner] -= sats
        return self._burn_booked(owner, sats, release_address, hour,
                                 "burn", circulation_before)

    # -- backing loss ---------------------------------------------
    def record_vault_loss(self, txid, vout, sats, hour=None):
        """Record locked sats lost from one vault (spec section 5.1).

        The caller-asserted observation of an unexplained vault
        spend. Backing falls; circulation does not -- qBTC keeps
        existing, now partly unbacked, and later burns haircut
        pro-rata. A loss larger than the lock's remaining backing
        is refused with state unchanged. Returns the loss record
        with the resulting backing ratio.
        """
        _check_txid(txid)
        _check_sats("sats", sats)
        _check_hour(hour)
        record = self._locks.get((txid, vout))
        if record is None:
            raise QbtcWrapError(f"unknown lock {txid}:{vout}")
        if sats > record["backing_sats"]:
            raise QbtcWrapError(
                f"loss of {sats} sats exceeds lock {txid}:{vout}"
                f" remaining backing {record['backing_sats']}")
        record["backing_sats"] -= sats
        self._total_lost += sats
        result = {"kind": "vault_loss", "txid": txid, "vout": vout,
                  "vault_address": record["vault_address"],
                  "lost_sats": sats, "hour": hour,
                  "circulation_sats": self.circulation(),
                  "backing_sats": self.backing(),
                  "backing_ratio_bps": self.backing_ratio_bps()}
        self.events.append(result)
        return result

    # -- emergency pause (DECISIONS.md section 6) -----------------
    def declare_pause(self, trigger, attesting_operators,
                      evidence_hash, hour):
        """Declare the narrow pause: 7-of-11 + anchored evidence.

        Halts new qBTC mint only, for 72 hours from ``hour``;
        burn, transfer and forced exit never halt. A short
        attestation simply does not declare (state unchanged);
        an unknown trigger and other malformed inputs raise.
        Declaring over
        an active pause does not shorten it -- use
        ``extend_pause`` (9-of-11, renewed evidence).
        """
        _check_operators(attesting_operators)
        _check_evidence(evidence_hash)
        _check_hour(hour, required=True)
        try:
            decision = D.pause_decision(trigger, attesting_operators)
        except ValueError as exc:
            raise QbtcWrapError(str(exc)) from exc
        result = {"kind": "pause", "trigger": trigger,
                  "attesting_operators": attesting_operators,
                  "evidence_hash": evidence_hash, "hour": hour,
                  "declared": decision["paused"],
                  "halts": decision["halts"],
                  "never_halts": decision["never_halts"],
                  "until_hour": None}
        if not decision["paused"]:
            return result
        if self._pause is not None and hour < self._pause["until_hour"]:
            raise QbtcWrapError(
                "pause already active until hour "
                f"{self._pause['until_hour']}; extension needs"
                " 9-of-11 with renewed evidence")
        self._pause = {"trigger": trigger,
                       "until_hour": hour + PAUSE_HOURS,
                       "extensions": 0,
                       "evidence_hashes": {evidence_hash}}
        result["until_hour"] = self._pause["until_hour"]
        self.events.append(result)
        return result

    def extend_pause(self, attesting_operators, evidence_hash, hour):
        """Extend an active pause by 72 hours: 9-of-11 + new evidence."""
        _check_operators(attesting_operators)
        _check_evidence(evidence_hash)
        _check_hour(hour, required=True)
        if self._pause is None or hour >= self._pause["until_hour"]:
            raise QbtcWrapError(
                "no active pause to extend; declare a new one"
                " (7-of-11 with evidence)")
        if attesting_operators < D.PAUSE_EXTEND_THRESHOLD:
            raise QbtcWrapError(
                "pause extension needs 9-of-11 operators, got"
                f" {attesting_operators}")
        if evidence_hash in self._pause["evidence_hashes"]:
            raise QbtcWrapError(
                "pause extension needs renewed anchored evidence;"
                " this hash was already used in the episode"
                " (DECISIONS.md section 6)")
        self._pause["evidence_hashes"].add(evidence_hash)
        self._pause["until_hour"] += PAUSE_HOURS
        self._pause["extensions"] += 1
        result = {"kind": "pause_extension",
                  "attesting_operators": attesting_operators,
                  "evidence_hash": evidence_hash, "hour": hour,
                  "until_hour": self._pause["until_hour"],
                  "extensions": self._pause["extensions"],
                  "never_halts": D.PAUSE_NEVER_HALTS}
        self.events.append(result)
        return result

    def resume_pause(self, attesting_operators, hour):
        """Resume minting early: 9-of-11. Expiry needs no vote."""
        _check_operators(attesting_operators)
        _check_hour(hour, required=True)
        if self._pause is None or hour >= self._pause["until_hour"]:
            raise QbtcWrapError("no active pause to resume")
        if attesting_operators < D.PAUSE_EXTEND_THRESHOLD:
            raise QbtcWrapError(
                "pause resume needs 9-of-11 operators, got"
                f" {attesting_operators}")
        until = self._pause["until_hour"]
        self._pause = None
        result = {"kind": "pause_resume",
                  "attesting_operators": attesting_operators,
                  "hour": hour, "was_until_hour": until}
        self.events.append(result)
        return result

    # -- forced exit (DECISIONS.md section 2) ---------------------
    def request_forced_exit(self, owner, sats, release_address, hour):
        """Escrow qBTC for forced exit, executable in 7 days.

        The escrow still counts in circulation (it is still
        backed qBTC until executed). Never halted by the pause.
        Returns the request with its executable hour.
        """
        _check_name("owner", owner)
        _check_sats("sats", sats)
        self._check_release_address(release_address)
        _check_hour(hour, required=True)
        if self.balances.get(owner, 0) < sats:
            raise QbtcWrapError(
                f"{owner!r} holds {self.balances.get(owner, 0)} qBTC"
                f" sats, cannot force-exit {sats}")
        self.balances[owner] -= sats
        exit_id = self._next_forced_exit
        self._next_forced_exit += 1
        record = {"forced_exit_id": exit_id, "owner": owner,
                  "sats": sats, "release_address": release_address,
                  "requested_hour": hour,
                  "executable_hour": hour + FORCED_EXIT_HOURS,
                  "state": "open"}
        self._escrow[exit_id] = record
        result = {"kind": "forced_exit_request", **record}
        self.events.append(result)
        return result

    def execute_forced_exit(self, forced_exit_id, hour):
        """Execute a matured forced exit: burn escrow, authorise release.

        Refused before ``requested_hour + 168`` and refused a
        second time. Never halted by the pause. Haircut rules are
        the burn rules, judged at execution time.
        """
        _check_hour(hour, required=True)
        record = self._escrow.get(forced_exit_id)
        if record is None:
            raise QbtcWrapError(
                f"unknown forced exit {forced_exit_id!r}")
        if record["state"] != "open":
            raise QbtcWrapError(
                f"forced exit {forced_exit_id} already"
                f" {record['state']}")
        if hour < record["executable_hour"]:
            raise QbtcWrapError(
                f"forced exit {forced_exit_id} executable at hour"
                f" {record['executable_hour']}, not hour {hour}")
        circulation_before = self.circulation()
        record["state"] = "executed"
        result = self._burn_booked(
            record["owner"], record["sats"],
            record["release_address"], hour, "forced_exit",
            circulation_before)
        result["forced_exit_id"] = forced_exit_id
        return result

    def cancel_forced_exit(self, forced_exit_id, owner):
        """Owner cancels an open forced exit; escrow returns."""
        _check_name("owner", owner)
        record = self._escrow.get(forced_exit_id)
        if record is None:
            raise QbtcWrapError(
                f"unknown forced exit {forced_exit_id!r}")
        if record["state"] != "open":
            raise QbtcWrapError(
                f"forced exit {forced_exit_id} already"
                f" {record['state']}")
        if record["owner"] != owner:
            raise QbtcWrapError(
                "only the owner may cancel a forced exit")
        record["state"] = "cancelled"
        self.balances[owner] = self.balances.get(owner, 0) \
            + record["sats"]
        result = {"kind": "forced_exit_cancel",
                  "forced_exit_id": forced_exit_id, "owner": owner,
                  "returned_sats": record["sats"]}
        self.events.append(result)
        return result
