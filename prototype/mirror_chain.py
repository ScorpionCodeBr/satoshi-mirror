#!/usr/bin/env python3
"""Emulated Mirror Chain mint/redeem + auto-liquidation engine.

ROADMAP.md Phase 2: "7-of-11 FROST oracle ..., auto-liquidation,
mint/redeem on a Mirror Chain testnet". The oracle slices and the
success-criterion judge (``phase2_run.py``) exist; what was missing
is the engine whose shortfalls would *produce* an insurance draw.
Until now a draw was an injected input event. This module models
the events themselves, under the decided parameters
(``decisions.py`` / WHITEPAPER.md sections 3, 7.1, 9.1, 10):

- ``mint``: lock qBTC worth target-CR x V (class tiers A 180%,
  B 210%, C 250%), pay the 0.10% mint fee (50% to the class
  insurance sub-fund, 50% treasury), receive V of mASSET debt.
- ``redeem`` (partial or full close): burn debt worth V, release
  qBTC minus the 0.10% redeem fee (same split). At or above
  100% collateralisation a partial close releases exactly V,
  which can only raise the ratio. Below 100% a partial close
  releases only the pro-rata share ``collateral x V / debt``:
  releasing V at par there would pay the first exit more than
  its share, worsen (or negate) the surviving collateral, and
  drain later holders, so the surviving ratio is left exactly
  unchanged instead. A full close releases all remaining
  collateral. The fee is nominally 0.10% of V but capped at
  the qBTC released, so a deeply underwater exit still closes
  (paid may be zero) instead of trapping the position or
  breaking conservation; collateral never goes negative and
  a keeper is never paid a negative amount. Redemption is
  never halted by an emergency pause.
- Symbol-to-class registry: a symbol's class is fixed by its
  first *accepted* mint (long or short); a later mint of the
  same symbol in another class is refused with state unchanged
  (no cheaper tier, no other class's sub-fund -- "class
  shopping"). A refused mint fixes nothing, so a symbol cannot
  be squatted by an attempt that never opened. Which class a
  symbol *should* list in remains listing governance outside
  this module; this is defence in depth inside it.
- ``top_up``: add collateral at any time, never halted.
- ``liquidate``: permissionless, at or below the class liquidation
  line (inclusive, WHITEPAPER.md section 3.4). Partial by design:
  the keeper burns debt notional x and receives collateral worth
  1.01x (the 1.00% keeper bonus), with x solved so the surviving
  position sits exactly at the class target ratio:
  (C - 1.01x) / (D - x) = T  =>  x = (T*D - C) / (T - 1.01).
  When that x would meet or exceed the whole debt (collateral at
  or below ~101% of debt), the position closes in full: the
  keeper takes the collateral (bonus capped by what exists), and
  any gap below 100% is a modelled insurance draw on that class's
  sub-fund only (per-class, owner decision 2026-12-16); whatever
  the sub-fund cannot pay is recorded as a residual haircut for
  that class's holders, never socialised to another class.
- ``mint_short``: the inverse mint (WHITEPAPER.md section 7.3),
  the sign-flipped twin of section 3.1. Same target-CR collateral,
  same fee, same liquidation line; the debt is an inverse claim
  worth ``units x max(2 x entry_price - price, 0)`` cents, so it
  gains exactly what the asset loses (linear, 1x), the ratio falls
  when the asset *falls* (or BTC falls), and partial liquidation
  restores the target by the same formula. The floor at zero is
  the 1x bound: an asset that doubles from entry wipes the inverse
  claim out, after which the collateral is releasable in full
  (``redeem`` of 0 against 0 debt, fee on the released value).
  A short is never a borrowed asset: no borrow fee, no recall.
- Insurance overflow sweep (DECISIONS.md section 5): each fee
  credit sweeps the class sub-fund's excess above 7.5% of current
  class supply to the treasury, exact qBTC, so fee income cannot
  hoard cover far beyond the 5% target as supply shrinks. Supply
  and the sub-fund are both measured at reference prints -- each
  symbol's last *accepted mint* asset print and the last accepted
  mint's BTC print -- never at an exit print: a dust redeem or
  liquidation at a manipulated print settles that exit at its
  print but cannot reprice the class, drain the sub-fund through
  the sweep, or shrink measured supply under a cap. Only an
  accepted mint moves a reference print. Zero class supply
  sweeps nothing -- the same dormant-book guard as the perp
  book: a zero ceiling would strip the cover (and the
  5%-of-new-cap seeding) reopening relies on. Price moves alone
  never sweep; excess they create sits until the next fee credit
  in that class. A sweep never blocks mint, redeem or
  liquidation.
- Spot wind-down / formal closure (DECISIONS.md section 5,
  mirroring the perp sequence): after 4,320 logical hours with
  no open position in the class, anyone may sweep the sub-fund
  to the treasury in qBTC (no price input, so no oracle print
  can enlarge it). Unlike the perp book this engine takes no
  seeded principal -- the spot sub-fund is fee income only, so
  the whole remaining balance is the fee layer and sweeps;
  nothing owed to a seeder is taken. ``close_class`` adds the
  terminal act on the same dormancy proof: the class refuses
  new mints permanently and a second closure pays nothing.
  Dormancy must be provable: mint/redeem/liquidate accept an
  optional logical ``hour``; a class that never opened, is
  live, or emptied without a recorded hour is refused, and
  reopening resets the clock. Honest limit: a reopened class
  restarts its sub-fund from zero (the seeding gate bounds its
  supply cap until fees rebuild cover).
- Emergency closure (DECISIONS.md section 5, tribunal
  2026-12-16): 9-of-11 operators, a qualifying trigger
  (``oracle_dead`` / ``asset_delisted`` / ``listing_fraud``)
  and an anchored evidence hash declare terminal settlement
  mode, scoped to one symbol when the trigger is the symbol's
  (one delisting must not kill its whole tier) or class-wide
  for class-wide failure. New mints in scope halt permanently;
  redeem, top-up and liquidation never halt; there is no
  forced settlement at a print -- the print is exactly what
  died or lied. A class-wide declaration also freezes the
  overflow sweep during runoff, so shrinking supply cannot
  sweep cover to the treasury ahead of the holders who remain,
  and once the book is empty ``close_class`` runs immediately
  instead of waiting out 4,320 dormant hours. Dust-tail reserve
  (DECISIONS.md section 5): after 4,320 hours in class-wide
  settlement, aggregate remaining debt at reference (last
  accepted mint) prices of at most US$ 1,000 no longer strands
  the sub-fund -- closure retains 100% of that dust debt in
  qBTC (at the closure BTC
  price, capped by the balance) claimable indefinitely, sweeps
  only the excess, and dust redeem/liquidation never halt; when
  the book finally empties, a further ``close_class`` releases
  the unspent reserve to the treasury. Honest limits: the
  declaration is irreversible (no resume path, unlike the
  pause), triggers are attestations the evidence hash makes
  auditable but not true, the dust measure uses reference
  prices (a dead oracle's last mint print can understate the tail -- the
  US$ 1,000 cap and 100% reserve bound, not eliminate, that),
  and a declaration recorded without an hour cannot prove the
  4,320-hour wait until re-declared with one.
- Reversible asset halt, stage one (DECISIONS.md section 5):
  7-of-11 plus a trigger and evidence halt one symbol's mints
  for 72 hours (tier-mates keep minting, unlike the global
  pause) while a 9-of-11 closure vote assembles; the same
  7-of-11 lifts it, at most two renewed-evidence extensions
  (216 hours per episode), exits never halt.
- Emergency pause (``decisions.pause_decision``): a qualifying
  trigger with >= 7 of 11 attestations halts minting only
  (long and short); redeem, top-up and liquidation keep running.
- Circuit breaker (WHITEPAPER.md section 5.3, mirroring the AMM
  pool's guard): a mint (long or short) whose asset print moved
  strictly more than 10% from the symbol's last accepted mint
  print is refused unless the caller corroborates it
  (``corroborated=True``: a second independent source, the
  5-minute window elapsed, or an ex-date distribution drop,
  which section 5.4 says must never trip the breaker). The
  reference print moves only on an accepted mint -- never on
  redeem/liquidation, or a dust exit at a manipulated print
  would reset the reference and unlock a large mint at that
  print. Exits are never breaker-blocked, a refused mint
  mutates nothing, tier-mates are unaffected, and a symbol's
  first mint has no reference and is accepted (its print is
  the oracle layer's attestation problem, not the breaker's).
  Honest limits: the 5-minute window and corroboration are
  caller inputs, as in ``amm.py``.
- BTC/USD circuit breaker (same section 5.3, the collateral
  leg): the asset print is only half the mint price -- an
  inflated BTC/USD print shrinks the qBTC collateral a mint
  posts for the same USD debt, opening undercollateralised
  against the section 3 target. A mint (long or short) whose
  BTC/USD print moved strictly more than 10% from the last
  accepted mint's BTC print (one global reference, not per
  symbol) is refused unless the caller corroborates the BTC
  leg itself (``btc_corroborated=True``: a second independent
  source or the window elapsed -- section 5.1's exchange set).
  Asset corroboration (e.g. an ex-date drop) never corroborates
  the BTC leg, and vice versa. The reference moves only on an
  accepted mint, never on redeem/liquidation; exits are never
  breaker-blocked; a refused mint mutates nothing; the first
  mint has no reference. Honest limits: window/corroboration
  are caller inputs; the perp book carries the same BTC-leg
  breaker on its margin leg.
- Oracle-disagreement breaker (section 5.3, second trigger): a
  mint reporting an oracle spread -- highest minus lowest
  accepted report -- above 1% on either leg
  (``oracle_spread_bps`` / ``btc_spread_bps`` > 100; exactly 100
  mints) is refused with state unchanged, and corroboration of
  the move never overrides it: sources disagreeing by more than
  1% leave no print to corroborate. Exits take no spread input
  and never halt. Honest limit: the spread is a caller input in
  the emulation (``None`` = unreported, accepted as before);
  the Phase 1 ledger already requires measured dispersion under
  the same 100 bps cap, and the threshold oracle must report it
  for every print before launch.
- Settlement-fix breaker (section 5.3, third trigger): a mint
  reporting the asset's settlement fix still unpublished
  ``fix_delay_minutes`` after it was due, beyond its declared
  ``fix_window_minutes`` publication window (exactly at the
  window's end mints, one minute beyond refuses), is refused
  with state unchanged, and corroboration never overrides it:
  a corroborated TWAP is not the fix settlement is written
  against. The two inputs must be reported together or not at
  all -- a delay without its window (or the reverse) judges
  nothing and is refused rather than silently accepted. Exits
  take no fix input and never halt. Honest limit: due time and
  window are caller inputs in the emulation (both ``None`` =
  unreported, accepted as before); the window is per fix,
  declared at listing, never a universal constant.
- Halt-lifting rule (ORACLE_SPEC.md section 5): a tripped
  section 5.3 trigger -- any of the three, the uncorroborated
  >10% move included -- latches a per-symbol halt instead of
  refusing one mint and forgetting: later mints (long or
  short) for that symbol are refused, however clean they look,
  until the halt lifts. It lifts automatically after two
  consecutive clean oracle rounds reported through
  ``report_oracle_round`` (spread strictly under 100 bps --
  exactly 100 is not clean -- with a second source
  corroborating; any non-clean round, or a fresh tripping
  attempt, resets the count), or by a 7-of-11 oracle vote
  (``lift_breaker_halt``) once the halt has lasted more than
  1 hour. The trip minute is the mint's ``minute`` input, else
  ``hour`` x 60, else unknown -- an unknown-age halt fails
  closed for the vote but still lifts on clean rounds. A
  BTC-leg trip (uncorroborated >10% BTC/USD move, or BTC
  disagreement over 1%) latches the system-wide BTC halt of
  ORACLE_SPEC section 7 instead of the attempted symbol:
  minting stops for every symbol -- the collateral leg is
  common to all -- until two consecutive clean BTC oracle
  rounds (``report_btc_oracle_round``) or a 7-of-11 vote
  after 1 hour (``lift_btc_breaker_halt``); symbol rounds
  never lift it and BTC rounds never lift a symbol halt.
  An attempt tripping both scopes latches both. Redeem,
  top-up and liquidation never consult either halt.
  Judges in ``decisions.py``
  (``breaker_halt_trip`` / ``breaker_halt_round`` /
  ``breaker_halt_vote_lift``). Honest limits: rounds, votes
  and the clock are caller inputs; symbol halts are per
  book, while the system-wide BTC halt is one shared state
  (``decisions.SystemicBtcHalt``) when the caller wires the
  same instance into several books -- a BTC trip in any
  wired book then halts minting/opening in all of them, and
  rounds or a vote reported to any wired book lift it for
  all. Unwired books keep a private halt.
- Per-class supply caps with the seeding gate (DECISIONS.md
  section 5): a mint (long or short) that would take the class's
  open debt at current prices above its cap is refused with state
  unchanged -- exactly at the cap mints. Caps are genesis
  parameters (``supply_caps_cents``; a class left uncapped is an
  explicit emulation choice, e.g. the stress runs), and thereafter
  a cap may only rise once that class's sub-fund already holds 5%
  of the new cap (``decisions.supply_cap_raise_allowed``, sub-fund
  valued at the caller's BTC price and floored to whole cents so
  cover is never rounded up); removing a cap is a raise to
  infinity and is refused. Lowering a cap never needs seeding and
  never forces an exit: positions above a lowered (or
  price-appreciated-over) cap are grandfathered, new mints wait,
  and redeem, top-up and liquidation are never cap-blocked.

All amounts are exact ``Fraction`` qBTC units / mASSET units;
prices and cent amounts enter as strict integer USD cents (BTC
and asset; ``bool`` and ``float`` are refused, never coerced),
owner and symbol as non-empty strings, and a top-up as an exact
``Fraction``/``int`` of qBTC. Every entry point validates the
types and values of all its inputs and computes its full result
before mutating anything, so a refused call leaves the book
exactly as it was (a well-formed circuit-breaker trip latching
its halt is the one deliberate exception) and a retry cannot
double-book. Every flow is booked so ``conservation_check``
can prove no qBTC is created or destroyed inside the emulation:
collateral locked plus fees and top-ups in equals position
collateral + insurance + treasury + everything paid out, with
no negative balance masking creation.

Honest limits -- emulation only: no rollup, no L1 vault movement,
no oracle attestation verification (prices are caller-supplied
inputs, as in ``amm_testnet.py``), no keeper market or gas, no
funding payments between longs and shorts (that is the Phase 3
perp mechanism, section 8 -- spot shorts here pay none), the
inverse payoff is linear in the asset move from the entry price
with no rebalancing, so a short held through a round trip back to
entry is worth exactly its entry value and one held through a
doubling is worth zero, logical calls not wall-clock. Reference
prints are only as fresh as the last accepted mint, so sweep,
cap and dust-tail measures can lag a genuine price move until
the next accepted (or corroborated) mint recognises it -- the
conservative direction for cover, but a real lag; an exit's own
settlement still uses its exit print, which the oracle layer
must attest. A pro-rata underwater redeem leaves the holder
bearing the same shortfall share as everyone who stays; it
creates no cover the insurance draw/haircut would not. Nothing
here moves real money or touches mainnet.
"""

from fractions import Fraction

try:
    from prototype import decisions as D
except ImportError:  # running inside prototype/ directly
    import decisions as D

MINT_FEE_BPS = 10          # 0.10% (WHITEPAPER.md section 9.1)
REDEEM_FEE_BPS = 10        # 0.10%
INSURANCE_FEE_SHARE_BPS = 5_000   # 50% of mint/redeem fees (section 10.2)
KEEPER_BONUS_BPS = 100     # 1.00% of liquidated notional (section 10.1)
SAT = Fraction(1, 100_000_000)


class MirrorChainError(Exception):
    pass


class Position:
    __slots__ = ("pid", "owner", "symbol", "asset_class",
                 "collateral", "debt_units", "closed", "side",
                 "entry_asset_cents")

    def __init__(self, pid, owner, symbol, asset_class,
                 collateral, debt_units, side="long",
                 entry_asset_cents=None):
        self.pid = pid
        self.owner = owner
        self.symbol = symbol
        self.asset_class = asset_class
        self.collateral = collateral      # qBTC, Fraction
        self.debt_units = debt_units      # mASSET units, Fraction
        self.closed = False
        self.side = side                  # "long" or "short"
        # Shorts price their inverse claim off the entry price;
        # longs do not need it (debt is units x current price).
        self.entry_asset_cents = entry_asset_cents


class MirrorChain:
    """One emulated chain: positions, per-class insurance, treasury."""

    def __init__(self, supply_caps_cents=None, systemic_btc_halt=None):
        # System-wide BTC halt state (ORACLE_SPEC section 7):
        # shared when the caller wires one instance into
        # several books, private otherwise. A trip in any
        # wired book halts minting/opening in all of them.
        if systemic_btc_halt is None:
            systemic_btc_halt = D.SystemicBtcHalt()
        elif not isinstance(systemic_btc_halt,
                            D.SystemicBtcHalt):
            raise MirrorChainError(
                "systemic_btc_halt must be a "
                "decisions.SystemicBtcHalt")
        self._systemic_btc_halt = systemic_btc_halt
        # Genesis per-class supply caps in cents; None = uncapped
        # (explicit emulation choice). Raises after genesis go
        # through set_supply_cap and its seeding gate.
        self.supply_caps = {c: None for c in D.CLASSES}
        if supply_caps_cents is not None:
            if not isinstance(supply_caps_cents, dict):
                raise MirrorChainError(
                    "supply_caps_cents must be a dict of class to "
                    "cap cents")
            for asset_class, cap in supply_caps_cents.items():
                D._check_class(asset_class)
                self._check_cap(cap, allow_none=True)
                self.supply_caps[asset_class] = cap
        self.positions = {}
        self._next_pid = 1
        self.insurance = {c: Fraction(0) for c in D.CLASSES}  # qBTC
        self.treasury = Fraction(0)                            # qBTC
        self.paused = False
        self._pause_until_hour = None  # None: no clock proved
        self.events = []        # dicts: kind, symbol, class, amounts
        # Symbol -> class, fixed by the first accepted mint;
        # a divergent mint is refused (class shopping).
        self._symbol_class = {}
        # Reference print per symbol: last *accepted mint* asset
        # price. Exits never move it, so a dust exit cannot
        # reprice supply for the sweep, caps or the dust tail.
        self._last_asset_cents = {}
        # Circuit-breaker reference: symbol -> last accepted mint
        # print. Exits never move it (see module docstring).
        self._breaker_ref_cents = {}
        # BTC/USD breaker reference: last accepted mint's BTC
        # print, global across symbols. Exits never move it.
        self._breaker_btc_ref_cents = None
        # Latched section 5.3 circuit-breaker halts:
        # symbol -> decisions halt record (trigger, since_minute,
        # clean_rounds). Exits never consult this.
        self._breaker_halts = {}
        # System-wide BTC/USD halt (ORACLE_SPEC section 7):
        # one record or None. A BTC-leg trip latches this,
        # not the attempted symbol -- the collateral leg is
        # common to every asset, so every symbol's minting
        # stops until it lifts. Exits never consult it.
        # Logical hour the class last became empty, or None while
        # live / never opened / unknown (emptied without an hour):
        # wind-down needs proof, as in the perp book.
        self._empty_since = {c: None for c in D.CLASSES}
        self._closed_classes = set()  # formally closed, terminal
        # Emergency settlement mode (terminal mint halt, exits
        # open): class-wide scopes and (class, symbol) scopes.
        self._settlement_classes = set()
        self._settlement_symbols = set()
        # Logical hour each class-wide settlement was declared
        # (first recorded hour wins) and the dust-tail reserve
        # retained at a dust closure, qBTC.
        self._settlement_since = {}
        # Reversible 7-of-11 asset halts (stage one):
        # (class, symbol) -> decisions halt record.
        self._asset_halts = {}
        # Oracle-staleness fallback: (class, symbol) -> logical
        # hour of last verified oracle print, and symbols in
        # staleness settlement (lifted by a fresh print; the
        # 9-of-11 emergency settlement above is separate and
        # terminal). Caller-supplied prices never move this clock.
        self._last_oracle_print_hour = {}
        self._staleness_settlement_symbols = set()
        self._dust_reserve = {c: Fraction(0) for c in D.CLASSES}
        self._in = Fraction(0)  # qBTC that entered from outside
        self._out = Fraction(0)  # qBTC paid out to owners/keepers

    # -- prices ---------------------------------------------------
    @staticmethod
    def _check_cents(value, name, allow_zero=False):
        """Strict integer cents: bool/float/str/Fraction refused.

        Coercing a float price or value would silently break the
        exact-Fraction accounting (and, before this check, could
        raise deep inside the sweep after the book had mutated).
        """
        if isinstance(value, bool) or not isinstance(value, int) \
                or value < 0 or (value == 0 and not allow_zero):
            raise MirrorChainError(
                f"{name} must be a "
                f"{'non-negative' if allow_zero else 'positive'} "
                "integer of cents")

    @staticmethod
    def _check_name(value, name):
        # Same whitespace-identity guard as the perp book: the
        # symbol-class pin is keyed on the raw string, so a
        # padded symbol minted as a new symbol outside its
        # pinned class. Non-blank, no surrounding whitespace.
        if not isinstance(value, str) or not value.strip() \
                or value != value.strip():
            raise MirrorChainError(
                f"{name} must be a non-blank name with no "
                "surrounding whitespace")

    @classmethod
    def _check_prices(cls, btc_usd_cents, asset_usd_cents):
        cls._check_cents(btc_usd_cents, "btc price")
        cls._check_cents(asset_usd_cents, "asset price")

    @staticmethod
    def _check_cap(cap_cents, allow_none=False):
        if cap_cents is None and allow_none:
            return
        if isinstance(cap_cents, bool) \
                or not isinstance(cap_cents, int) or cap_cents < 0:
            raise MirrorChainError(
                "supply cap must be a non-negative integer of cents")

    def set_supply_cap(self, asset_class, new_cap_cents,
                       btc_usd_cents):
        """Move one class's supply cap under the seeding gate.

        Lowering (or setting a first finite cap on an uncapped
        class) never needs seeding and never forces an exit --
        open positions above the new cap are grandfathered and
        only new mints wait. Raising a finite cap requires the
        class sub-fund to already hold 5% of the new cap
        (DECISIONS.md section 5), valued at ``btc_usd_cents`` and
        floored to whole cents. Removing a cap (``None``) is a
        raise to infinity, which no sub-fund seeds, so it is
        refused. A refused move mutates nothing. Returns a
        result dict.
        """
        D._check_class(asset_class)
        if asset_class in self._closed_classes:
            raise MirrorChainError(
                f"class {asset_class} is formally closed")
        if new_cap_cents is None:
            raise MirrorChainError(
                "removing a supply cap is a raise to infinity; "
                "no sub-fund seeds it")
        self._check_cap(new_cap_cents)
        if isinstance(btc_usd_cents, bool) \
                or not isinstance(btc_usd_cents, int) \
                or btc_usd_cents <= 0:
            raise MirrorChainError("prices must be positive cents")
        old_cap = self.supply_caps[asset_class]
        subfund_cents = int(self.insurance[asset_class]
                            * btc_usd_cents)  # floor: never round up
        if old_cap is not None and new_cap_cents > old_cap \
                and not D.supply_cap_raise_allowed(
                    subfund_cents, new_cap_cents):
            raise MirrorChainError(
                f"class {asset_class} supply cap cannot rise to "
                f"{new_cap_cents} cents: sub-fund holds "
                f"{subfund_cents} cents, seeding gate allows at "
                f"most {D.max_supported_cap_cents(subfund_cents)}")
        self.supply_caps[asset_class] = new_cap_cents
        result = {"kind": "supply_cap", "class": asset_class,
                  "old_cap_cents": old_cap,
                  "new_cap_cents": new_cap_cents,
                  "subfund_cents": subfund_cents,
                  "max_supported_cap_cents":
                      D.max_supported_cap_cents(subfund_cents)}
        self.events.append(result)
        return result

    def unit_debt_cents(self, pos, asset_usd_cents):
        """Cents of debt per unit at the current asset price.

        Long: the price itself. Short (inverse mint): the linear
        inverse claim ``max(2 x entry - price, 0)`` -- worth the
        entry price at entry, gaining cent-for-cent as the asset
        falls, floored at zero when the asset has doubled.
        """
        if pos.side == "short":
            return max(2 * pos.entry_asset_cents - asset_usd_cents, 0)
        return asset_usd_cents

    def debt_cents(self, pos, asset_usd_cents):
        return pos.debt_units * self.unit_debt_cents(
            pos, asset_usd_cents)

    def collateral_cents(self, pos, btc_usd_cents):
        return pos.collateral * btc_usd_cents

    def ratio_bps(self, pos, btc_usd_cents, asset_usd_cents):
        """Collateral ratio in bps (Fraction); None if no debt."""
        debt = self.debt_cents(pos, asset_usd_cents)
        if debt == 0:
            return None
        return self.collateral_cents(pos, btc_usd_cents) * D.BPS / debt

    def liquidatable(self, pos, btc_usd_cents, asset_usd_cents):
        if pos.closed or pos.debt_units == 0:
            return False
        ratio = self.ratio_bps(pos, btc_usd_cents, asset_usd_cents)
        # A short whose inverse claim floored at zero has no debt
        # to liquidate against, whatever BTC does.
        if ratio is None:
            return False
        return ratio <= D.CR_LIQUIDATION_BPS[pos.asset_class]

    # -- fees -----------------------------------------------------
    def _book_fee(self, asset_class, fee_qbtc, reference_btc_cents):
        """Book a fee split, then sweep at reference prints.

        ``reference_btc_cents`` is the last accepted mint's BTC
        print (the mint's own print for a mint fee), never an
        exit print, so a dust exit cannot inflate the sub-fund's
        measured value and sweep it away.
        """
        to_insurance = fee_qbtc * INSURANCE_FEE_SHARE_BPS / D.BPS
        self.insurance[asset_class] += to_insurance
        self.treasury += fee_qbtc - to_insurance
        self._sweep_overflow(asset_class, reference_btc_cents)
        return to_insurance

    def _sweep_overflow(self, asset_class, reference_btc_cents):
        """Sweep sub-fund excess above 7.5% of class supply.

        Supply is open debt at each symbol's last accepted mint
        print and the sub-fund is valued at the last accepted
        mint's BTC print (every open position's symbol was priced
        at mint; exits move neither reference). Zero supply sweeps
        nothing (dormant-book guard, module docstring). Frozen
        while the class is in emergency settlement: runoff must
        not sweep cover ahead of remaining holders.
        """
        btc_usd_cents = reference_btc_cents
        if asset_class in self._settlement_classes:
            return Fraction(0)
        supply = self.class_supply_cents(asset_class,
                                         self._last_asset_cents)
        if supply == 0:
            return Fraction(0)
        swept_cents = D.book_insurance_overflow_cents(
            "spot", self.insurance[asset_class] * btc_usd_cents,
            supply)
        swept = swept_cents / btc_usd_cents
        self.insurance[asset_class] -= swept
        self.treasury += swept
        if swept:
            self.events.append({"kind": "insurance_overflow_sweep",
                                "class": asset_class,
                                "swept_qbtc": swept})
        return swept

    @staticmethod
    def _check_hour(hour):
        if hour is not None and (isinstance(hour, bool)
                                 or not isinstance(hour, int)
                                 or hour < 0):
            raise MirrorChainError(
                "hour must be a non-negative integer")

    def _refresh_empty(self, asset_class, hour):
        live = any(not pos.closed and pos.asset_class == asset_class
                   for pos in self.positions.values())
        if live:
            self._empty_since[asset_class] = None
        elif hour is not None and self._empty_since[asset_class] is None:
            self._empty_since[asset_class] = hour

    def _require_dormant(self, asset_class, hour):
        """Provable dormancy gate shared by wind-down and closure."""
        D._check_class(asset_class)
        if isinstance(hour, bool) or not isinstance(hour, int) \
                or hour < 0:
            raise MirrorChainError(
                "hour must be a non-negative integer")
        empty_since = self._empty_since[asset_class]
        if empty_since is None:
            raise MirrorChainError(
                f"class {asset_class} is not provably dormant")
        if hour - empty_since < D.SPOT_WIND_DOWN_DORMANT_HOURS:
            raise MirrorChainError(
                f"class {asset_class} dormant since hour "
                f"{empty_since}; wind-down at hour "
                f"{empty_since + D.SPOT_WIND_DOWN_DORMANT_HOURS}")
        return empty_since

    def _check_symbol_class(self, symbol, asset_class):
        """Refuse a symbol-scoped act naming the wrong class.

        Halts, closures and oracle prints are keyed by
        (class, symbol), so accepting one under a class the
        symbol is not fixed to would record a declared halt
        that minting never consults -- a 9-of-11 closure that
        halts nothing. Mirrors the perp book's guard. An
        unpinned symbol (never minted) has no class to check.
        """
        pinned = self._symbol_class.get(symbol)
        if pinned is not None and pinned != asset_class:
            raise MirrorChainError(
                f"{symbol} is fixed to class {pinned} by its "
                f"first accepted mint; class {asset_class} refused")

    def declare_emergency_closure(self, asset_class, trigger,
                                  attesting_operators, evidence_hash,
                                  symbol=None, hour=None):
        """Declare terminal settlement mode for a symbol or class.

        Valid only under ``decisions.closure_decision``: a
        qualifying trigger, 9-of-11 operators and an anchored
        evidence hash. ``symbol`` scopes the mint halt to that
        symbol (its tier-mates keep minting); without it the
        whole class enters settlement, the overflow sweep
        freezes, and formal closure needs no dormancy wait once
        the book empties. Redeem, top-up and liquidation are
        never halted and nothing is force-settled. An invalid
        declaration mutates nothing; re-declaring the same
        scope is idempotent. Returns a result dict.
        """
        D._check_class(asset_class)
        self._check_hour(hour)
        if symbol is not None and (not isinstance(symbol, str)
                                   or not symbol):
            raise MirrorChainError("symbol must be a non-empty name")
        if symbol is not None:
            self._check_symbol_class(symbol, asset_class)
        if asset_class in self._closed_classes:
            raise MirrorChainError(
                f"class {asset_class} is formally closed")
        try:
            decision = D.closure_decision(trigger,
                                          attesting_operators,
                                          evidence_hash)
        except ValueError as exc:
            raise MirrorChainError(str(exc)) from exc
        result = {"kind": "emergency_closure", "class": asset_class,
                  "symbol": symbol, "trigger": trigger,
                  "attesting_operators": attesting_operators,
                  "evidence_hash": evidence_hash, "hour": hour,
                  "declared": decision["declared"],
                  "already_declared": False}
        if not decision["declared"]:
            return result
        if symbol is None:
            result["already_declared"] = \
                asset_class in self._settlement_classes
            self._settlement_classes.add(asset_class)
            if hour is not None and \
                    asset_class not in self._settlement_since:
                self._settlement_since[asset_class] = hour
        else:
            result["already_declared"] = \
                (asset_class, symbol) in self._settlement_symbols
            self._settlement_symbols.add((asset_class, symbol))
        if not result["already_declared"]:
            self.events.append(result)
        return result


    def _asset_halted(self, asset_class, symbol, hour):
        """Whether a reversible halt covers this symbol now.

        A missing hour cannot prove expiry, so it fails closed
        for new minting only; exits never consult this.
        """
        record = self._asset_halts.get((asset_class, symbol))
        return record is not None and \
            (hour is None or hour < record["until_hour"])

    def declare_asset_halt(self, asset_class, symbol, trigger,
                           attesting_operators, evidence_hash, hour):
        """Stage-one reversible halt of one symbol (7-of-11).

        Halts new minting for this symbol only for 72 logical
        hours (tier-mates keep going, unlike the global pause)
        while a 9-of-11 closure vote assembles; at most two
        extensions with renewed evidence (216 hours per episode,
        cooldown re-halts count), then closure or lapse. Exits
        never halt. A refused declaration mutates nothing.
        """
        D._check_class(asset_class)
        if not isinstance(symbol, str) or not symbol:
            raise MirrorChainError("symbol must be a non-empty name")
        self._check_symbol_class(symbol, asset_class)
        if asset_class in self._closed_classes:
            raise MirrorChainError(f"class {asset_class} is formally closed")
        key = (asset_class, symbol)
        try:
            record, decision = D.asset_halt_transition(
                self._asset_halts.get(key), trigger,
                attesting_operators, evidence_hash, hour)
        except ValueError as exc:
            raise MirrorChainError(str(exc)) from exc
        result = {"kind": "asset_halt", "class": asset_class,
                  "symbol": symbol, "trigger": trigger,
                  "attesting_operators": attesting_operators,
                  "evidence_hash": evidence_hash, "hour": hour,
                  **decision}
        if decision["declared"]:
            self._asset_halts[key] = record
            self.events.append(result)
        return result

    def lift_asset_halt(self, asset_class, symbol,
                        attesting_operators, evidence_hash, hour):
        """Lift a reversible asset halt early (same 7-of-11 bar)."""
        D._check_class(asset_class)
        if not isinstance(symbol, str) or not symbol:
            raise MirrorChainError("symbol must be a non-empty name")
        self._check_symbol_class(symbol, asset_class)
        key = (asset_class, symbol)
        try:
            record, decision = D.asset_halt_lift(
                self._asset_halts.get(key), attesting_operators,
                evidence_hash, hour)
        except ValueError as exc:
            raise MirrorChainError(str(exc)) from exc
        result = {"kind": "asset_halt_lift", "class": asset_class,
                  "symbol": symbol,
                  "attesting_operators": attesting_operators,
                  "evidence_hash": evidence_hash, "hour": hour,
                  **decision}
        if decision["lifted"]:
            self._asset_halts[key] = record
            self.events.append(result)
        return result

    @property
    def systemic_btc_halt(self):
        """The shared system-wide BTC halt state object.

        Pass this to another book's constructor to wire both
        books to one halt (ORACLE_SPEC section 7).
        """
        return self._systemic_btc_halt

    @property
    def _btc_breaker_halt(self):
        return self._systemic_btc_halt.record

    @_btc_breaker_halt.setter
    def _btc_breaker_halt(self, record):
        self._systemic_btc_halt.record = record

    def breaker_halt(self, symbol):
        """Latched section 5.3 halt record for a symbol, or None."""
        record = self._breaker_halts.get(symbol)
        return None if record is None else dict(record)

    def btc_breaker_halt(self):
        """Latched system-wide BTC halt record, or None."""
        record = self._btc_breaker_halt
        return None if record is None else dict(record)

    def _latch_breaker(self, symbol, trigger, minute):
        """Latch one tripped trigger at its own scope.

        Asset-leg triggers latch the symbol; BTC-leg triggers
        latch the system-wide BTC halt (ORACLE_SPEC section 7)
        instead of the attempted symbol, so lifting it reopens
        every symbol at once and no symbol carries a second,
        redundant halt for a collateral-leg fault.
        """
        if trigger in ("btc_price_move", "btc_oracle_disagreement"):
            result = self._systemic_btc_halt.trip(trigger, minute)
            self.events.append({"kind": "btc_breaker_halt",
                                "symbol": symbol, **result})
        else:
            record, result = D.breaker_halt_trip(
                self._breaker_halts.get(symbol), trigger, minute)
            self._breaker_halts[symbol] = record
            self.events.append({"kind": "breaker_halt",
                                "symbol": symbol, **result})

    def _trip_breakers(self, symbol, trips, minute):
        """Latch every tripped scope, audit, refuse the mint.

        All scopes latch, not only the first trigger's: an
        attempt tripping both an asset trigger and a BTC-leg
        trigger leaves both halts standing, so lifting one
        never silently clears the other. The refusal names
        the first trigger, as before.
        """
        for trigger, _message in trips:
            self._latch_breaker(symbol, trigger, minute)
        raise MirrorChainError(
            trips[0][1] + "; halt latched until two consecutive "
            "clean oracle rounds or a 7-of-11 vote after "
            "1 hour (ORACLE_SPEC.md section 5)")

    def report_btc_oracle_round(self, spread_bps, corroborated):
        """Report one BTC/USD oracle round against the BTC halt.

        Same clean rule as a symbol round (spread strictly
        under 100 bps, second source corroborating); two
        consecutive clean BTC rounds lift the system-wide
        halt. A symbol's rounds never lift it, and BTC rounds
        never lift a symbol halt. No active halt: no-op.
        """
        was_halted = self._systemic_btc_halt.halted
        try:
            result = self._systemic_btc_halt.report_round(
                spread_bps, corroborated)
        except ValueError as exc:
            raise MirrorChainError(str(exc)) from exc
        if was_halted:
            self.events.append({"kind": "btc_oracle_round",
                                "spread_bps": spread_bps,
                                "corroborated": corroborated,
                                **result})
        return {"kind": "btc_oracle_round",
                "spread_bps": spread_bps,
                "corroborated": corroborated, **result}

    def lift_btc_breaker_halt(self, attesting_operators, minute):
        """Lift the system-wide BTC halt by 7-of-11 after >1h.

        Same vote rule as a symbol halt; a refused lift
        mutates nothing.
        """
        try:
            result = self._systemic_btc_halt.vote_lift(
                attesting_operators, minute)
        except ValueError as exc:
            raise MirrorChainError(str(exc)) from exc
        out = {"kind": "btc_breaker_halt_lift",
               "attesting_operators": attesting_operators,
               "minute": minute, **result}
        if result["lifted"]:
            self.events.append(out)
        return out

    def report_oracle_round(self, symbol, spread_bps, corroborated):
        """Report one oracle round against a latched halt.

        A clean round (spread strictly under 100 bps and a
        second source corroborating) advances the count; two
        consecutive clean rounds lift the halt automatically.
        Any non-clean round resets the count. With no active
        halt this is a no-op. Mint attempts never count as
        rounds -- the oracle layer reports rounds, a minter
        cannot lift its own halt by trying.
        """
        if not isinstance(symbol, str) or not symbol:
            raise MirrorChainError("symbol must be a non-empty name")
        try:
            record, result = D.breaker_halt_round(
                self._breaker_halts.get(symbol), spread_bps,
                corroborated)
        except ValueError as exc:
            raise MirrorChainError(str(exc)) from exc
        if symbol in self._breaker_halts:
            if record is None:
                del self._breaker_halts[symbol]
            else:
                self._breaker_halts[symbol] = record
            self.events.append({"kind": "oracle_round",
                                "symbol": symbol,
                                "spread_bps": spread_bps,
                                "corroborated": corroborated,
                                **result})
        return {"kind": "oracle_round", "symbol": symbol,
                "spread_bps": spread_bps,
                "corroborated": corroborated, **result}

    def lift_breaker_halt(self, symbol, attesting_operators, minute):
        """Lift a latched halt by 7-of-11 vote after >1 hour.

        The escape hatch when the oracle never produces two
        clean rounds; exactly 60 minutes is not enough, and a
        halt latched without a clock cannot prove its age. A
        refused lift mutates nothing.
        """
        if not isinstance(symbol, str) or not symbol:
            raise MirrorChainError("symbol must be a non-empty name")
        try:
            record, result = D.breaker_halt_vote_lift(
                self._breaker_halts.get(symbol),
                attesting_operators, minute)
        except ValueError as exc:
            raise MirrorChainError(str(exc)) from exc
        out = {"kind": "breaker_halt_lift", "symbol": symbol,
               "attesting_operators": attesting_operators,
               "minute": minute, **result}
        if result["lifted"]:
            del self._breaker_halts[symbol]
            self.events.append(out)
        return out

    def record_oracle_print(self, asset_class, symbol, hour):
        """Record a verified oracle print; lifts staleness settlement.

        Models ingestion of a fresh quorum-attested print (the
        attestation/freshness gates live in the oracle layer);
        caller-supplied prices in mint/open/redeem/close never
        reset this clock, or minting on a stale print would
        prove its own freshness. Prints must move forward: a
        backdated or duplicate hour records nothing. A fresh
        print lifts staleness settlement for the symbol -- the
        oracle is demonstrably alive -- but never lifts a
        9-of-11 emergency settlement or a 7-of-11 asset halt.
        """
        D._check_class(asset_class)
        if not isinstance(symbol, str) or not symbol:
            raise MirrorChainError("symbol must be a non-empty name")
        if isinstance(hour, bool) or not isinstance(hour, int) \
                or hour < 0:
            raise MirrorChainError("hour must be a non-negative integer")
        self._check_symbol_class(symbol, asset_class)
        key = (asset_class, symbol)
        last = self._last_oracle_print_hour.get(key)
        if last is not None and hour <= last:
            raise MirrorChainError(
                f"oracle print hour {hour} does not move past "
                f"last recorded print hour {last}")
        self._last_oracle_print_hour[key] = hour
        lifted = key in self._staleness_settlement_symbols
        self._staleness_settlement_symbols.discard(key)
        result = {"kind": "oracle_print", "class": asset_class,
                  "symbol": symbol, "hour": hour,
                  "staleness_settlement_lifted": lifted}
        self.events.append(result)
        return result

    def declare_oracle_staleness_settlement(self, asset_class,
                                            symbol, hour):
        """Permissionless 90-day oracle-staleness fallback.

        Anyone may declare once no verified print for the
        symbol has been recorded for 2,160 logical hours: the
        operators themselves may be dead, so no vote can be
        required. Symbol-scoped only (tier-mates keep going),
        exits never halt, nothing is force-settled or
        distributed, and a fresh verified print lifts it -- so
        censoring the oracle for 90 days cannot kill a class
        or move funds, it only stops new activity against a
        dead print. No recorded print proves nothing.
        Idempotent; a refused declaration mutates nothing.
        """
        D._check_class(asset_class)
        if not isinstance(symbol, str) or not symbol:
            raise MirrorChainError("symbol must be a non-empty name")
        self._check_symbol_class(symbol, asset_class)
        if asset_class in self._closed_classes:
            raise MirrorChainError(f"class {asset_class} is formally closed")
        key = (asset_class, symbol)
        try:
            decision = D.oracle_staleness_decision(
                self._last_oracle_print_hour.get(key), hour)
        except ValueError as exc:
            raise MirrorChainError(str(exc)) from exc
        result = {"kind": "oracle_staleness_settlement",
                  "class": asset_class, "symbol": symbol,
                  "hour": hour,
                  "last_print_hour":
                      self._last_oracle_print_hour.get(key),
                  "already_declared":
                      key in self._staleness_settlement_symbols,
                  **decision}
        if decision["declared"] and not result["already_declared"]:
            self._staleness_settlement_symbols.add(key)
            self.events.append(result)
        return result

    def wind_down(self, asset_class, hour):
        """Release a dormant class's sub-fund to the treasury.

        Permissionless and idempotent. Refused unless the class
        has had no open position for at least
        ``SPOT_WIND_DOWN_DORMANT_HOURS`` logical hours. The spot
        sub-fund holds fee income only (no seeded principal in
        this engine), so the whole remaining balance sweeps, in
        qBTC with no price input. The class may reopen; its
        sub-fund then restarts from zero under the seeding gate.
        Returns qBTC swept.
        """
        empty_since = self._require_dormant(asset_class, hour)
        swept = self.insurance[asset_class]
        if swept > 0:
            self.insurance[asset_class] = Fraction(0)
            self.treasury += swept
        self.events.append({"kind": "wind_down", "class": asset_class,
                            "hour": hour, "empty_since": empty_since,
                            "swept_qbtc": swept,
                            "remaining_qbtc":
                                self.insurance[asset_class]})
        return swept

    def close_class(self, asset_class, hour, btc_usd_cents=None):
        """Formally close a dormant spot class, terminally.

        Same provable 4,320-hour dormancy as ``wind_down``, so
        live cover can never be stripped and no open position is
        stranded without its sub-fund -- or, after a class-wide
        emergency declaration, an empty book closes immediately:
        the 9-of-11 declaration substitutes for the dormancy
        wait, never for emptiness. Dust-tail exception
        (DECISIONS.md section 5): after 4,320 hours in class-wide
        settlement, aggregate remaining debt at reference
        prices of at most US$ 1,000 closes with 100% of that
        debt retained in qBTC (converted at ``btc_usd_cents``,
        capped by the balance) as a reserve claimable
        indefinitely -- only the excess sweeps, dust redeem and
        liquidation never halt, and once the book finally
        empties a further call releases the unspent reserve.
        The remaining fee layer otherwise sweeps to the treasury
        exactly as in wind-down (there is no seeded principal to
        return in this engine); the class then refuses new
        mints permanently, and a second closure pays nothing
        again while dust remains open. Returns a result dict.
        """
        D._check_class(asset_class)
        if btc_usd_cents is not None:
            self._check_cents(btc_usd_cents, "btc price")
        if asset_class in self._closed_classes:
            self._check_hour(hour)
            if hour is None:
                raise MirrorChainError(
                    "hour must be a non-negative integer")
            live = any(not pos.closed
                       and pos.asset_class == asset_class
                       for pos in self.positions.values())
            released = Fraction(0)
            if not live and self._dust_reserve[asset_class] > 0:
                # Book finally empty: release whatever reserve
                # (plus dust exit fees booked since) remains.
                released = self.insurance[asset_class]
                self.insurance[asset_class] = Fraction(0)
                self.treasury += released
                self._dust_reserve[asset_class] = Fraction(0)
            result = {"kind": "class_closure", "class": asset_class,
                      "hour": hour, "already_closed": True,
                      "emergency": asset_class
                      in self._settlement_classes,
                      "dust_tail": False,
                      "dust_reserve_released_qbtc": released,
                      "fee_swept_qbtc": released,
                      "locked_qbtc": self.insurance[asset_class]}
            if released:
                self.events.append(result)
            return result
        emergency = asset_class in self._settlement_classes
        dust_cents = None
        reserve = Fraction(0)
        if emergency:
            self._check_hour(hour)
            if hour is None:
                raise MirrorChainError(
                    "hour must be a non-negative integer")
            live = [pos for pos in self.positions.values()
                    if not pos.closed
                    and pos.asset_class == asset_class]
            empty_since = self._empty_since[asset_class]
            if live:
                since = self._settlement_since.get(asset_class)
                dust_cents = self.class_supply_cents(
                    asset_class, self._last_asset_cents)
                if btc_usd_cents is None or since is None \
                        or hour - since \
                        < D.DUST_TAIL_SETTLEMENT_HOURS \
                        or dust_cents > D.DUST_TAIL_MAX_CENTS:
                    raise MirrorChainError(
                        f"class {asset_class} in emergency "
                        "settlement still has open positions "
                        f"(dust-tail closure needs "
                        f"{D.DUST_TAIL_SETTLEMENT_HOURS} settlement "
                        f"hours, aggregate debt at most "
                        f"US$ {D.DUST_TAIL_MAX_CENTS // 100} and a "
                        "BTC price)")
                if isinstance(btc_usd_cents, bool) \
                        or not isinstance(btc_usd_cents, int) \
                        or btc_usd_cents <= 0:
                    raise MirrorChainError(
                        "btc price must be positive cents")
                reserve = min(
                    self.insurance[asset_class],
                    dust_cents * D.DUST_TAIL_RESERVE_BPS / D.BPS
                    / btc_usd_cents)
            else:
                dust_cents = None
        else:
            empty_since = self._require_dormant(asset_class, hour)
        fee_swept = self.insurance[asset_class] - reserve
        if fee_swept > 0:
            self.insurance[asset_class] = reserve
            self.treasury += fee_swept
        self._dust_reserve[asset_class] = reserve
        self._closed_classes.add(asset_class)
        result = {"kind": "class_closure", "class": asset_class,
                  "hour": hour, "empty_since": empty_since,
                  "already_closed": False, "emergency": emergency,
                  "dust_tail": dust_cents is not None,
                  "dust_debt_cents": dust_cents,
                  "dust_reserve_qbtc": reserve,
                  "fee_swept_qbtc": fee_swept,
                  "locked_qbtc": self.insurance[asset_class]}
        self.events.append(result)
        return result

    # -- lifecycle ------------------------------------------------
    def mint(self, owner, symbol, asset_class, value_cents,
             btc_usd_cents, asset_usd_cents, hour=None,
             corroborated=False, btc_corroborated=False,
             oracle_spread_bps=None, btc_spread_bps=None,
             fix_delay_minutes=None, fix_window_minutes=None,
             minute=None):
        """Lock target-CR collateral, pay the mint fee, open a long.

        ``value_cents`` is the mASSET notional minted. The minter
        supplies collateral plus fee from outside; both are booked
        as inflow. ``corroborated`` is the section 5.3 breaker
        input for the asset leg (second independent source /
        window elapsed / ex-date drop); ``btc_corroborated`` is
        the same input for the BTC/USD collateral leg.
        ``minute`` is the logical minute a tripped breaker
        latches its halt at (else ``hour`` x 60, else unknown).
        Returns the new position id.
        """
        return self._mint(owner, symbol, asset_class, value_cents,
                          btc_usd_cents, asset_usd_cents, "long", hour,
                          corroborated, btc_corroborated,
                          oracle_spread_bps, btc_spread_bps,
                          fix_delay_minutes, fix_window_minutes,
                          minute)

    def mint_short(self, owner, symbol, asset_class, value_cents,
                   btc_usd_cents, asset_usd_cents, hour=None,
                   corroborated=False, btc_corroborated=False,
                   oracle_spread_bps=None, btc_spread_bps=None,
                   fix_delay_minutes=None, fix_window_minutes=None,
                   minute=None):
        """Inverse mint (section 7.3): open a 1x short position.

        Same collateral, fee and tiers as a long; the position's
        debt is the inverse claim priced off ``asset_usd_cents``
        as its entry price, so it gains when the asset falls.
        Returns the new position id.
        """
        return self._mint(owner, symbol, asset_class, value_cents,
                          btc_usd_cents, asset_usd_cents, "short", hour,
                          corroborated, btc_corroborated,
                          oracle_spread_bps, btc_spread_bps,
                          fix_delay_minutes, fix_window_minutes,
                          minute)

    def _mint(self, owner, symbol, asset_class, value_cents,
              btc_usd_cents, asset_usd_cents, side, hour=None,
              corroborated=False, btc_corroborated=False,
              oracle_spread_bps=None, btc_spread_bps=None,
              fix_delay_minutes=None, fix_window_minutes=None,
              minute=None):
        # Validate every input before judging any gate: a
        # malformed or class-shopping mint mutates nothing and
        # latches no halt.
        D._check_class(asset_class)
        self._check_name(owner, "owner")
        self._check_name(symbol, "symbol")
        self._check_cents(value_cents, "mint value")
        self._check_prices(btc_usd_cents, asset_usd_cents)
        self._check_hour(hour)
        fixed_class = self._symbol_class.get(symbol)
        if fixed_class is not None and fixed_class != asset_class:
            raise MirrorChainError(
                f"{symbol} is fixed to class {fixed_class} by its "
                f"first accepted mint; minting it in class "
                f"{asset_class} is refused")
        if asset_class in self._closed_classes:
            raise MirrorChainError(
                f"class {asset_class} is formally closed")
        if asset_class in self._settlement_classes \
                or (asset_class, symbol) in self._settlement_symbols:
            raise MirrorChainError(
                f"{symbol} is in emergency settlement; "
                "minting halted permanently, exits open")
        if self._asset_halted(asset_class, symbol, hour):
            raise MirrorChainError(
                f"{symbol} is under a reversible asset halt; "
                "minting halted until hour "
                f"{self._asset_halts[(asset_class, symbol)]['until_hour']}, "
                "exits open")
        if (asset_class, symbol) \
                in self._staleness_settlement_symbols:
            raise MirrorChainError(
                f"{symbol} is in oracle-staleness settlement; "
                "minting halted until a fresh verified oracle "
                "print, exits open")
        # Validate every breaker input before judging any
        # trigger: a malformed input refuses the mint but must
        # never latch a halt. A well-formed tripping input
        # latches the symbol's halt (ORACLE_SPEC section 5).
        if not isinstance(corroborated, bool) \
                or not isinstance(btc_corroborated, bool):
            raise MirrorChainError(
                "corroborated and btc_corroborated must be bools")
        if minute is not None and (isinstance(minute, bool)
                                   or not isinstance(minute, int)
                                   or minute < 0):
            raise MirrorChainError(
                "minute must be a non-negative integer")
        trip_minute = minute if minute is not None else (
            hour * 60 if hour is not None else None)
        trips = []
        reference = self._breaker_ref_cents.get(symbol)
        if reference is not None and not corroborated \
                and D.circuit_breaker_tripped(reference,
                                              asset_usd_cents):
            trips.append((
                "price_move",
                f"{symbol} print {asset_usd_cents} cents moved "
                f"more than 10% from the last accepted mint print "
                f"{reference} cents without corroboration; "
                "circuit breaker halts minting, exits open "
                "(WHITEPAPER.md section 5.3)"))
        for trigger, label, spread in (
                ("oracle_disagreement", "oracle",
                 oracle_spread_bps),
                ("btc_oracle_disagreement", "BTC/USD oracle",
                 btc_spread_bps)):
            if spread is None:
                continue
            try:
                tripped = D.oracle_disagreement_tripped(spread)
            except ValueError as exc:
                raise MirrorChainError(str(exc)) from exc
            if tripped:
                trips.append((
                    trigger,
                    f"{label} disagreement {spread} bps exceeds "
                    f"1%; circuit breaker halts minting, exits "
                    f"open (WHITEPAPER.md section 5.3)"))
        if (fix_delay_minutes is None) \
                != (fix_window_minutes is None):
            raise MirrorChainError(
                "fix_delay_minutes and fix_window_minutes must "
                "be reported together or not at all")
        if fix_delay_minutes is not None:
            try:
                fix_tripped = D.settlement_fix_tripped(
                    fix_delay_minutes, fix_window_minutes)
            except ValueError as exc:
                raise MirrorChainError(str(exc)) from exc
            if fix_tripped:
                trips.append((
                    "settlement_fix",
                    f"{symbol} settlement fix is "
                    f"{fix_delay_minutes} minutes past due, "
                    f"beyond its {fix_window_minutes}-minute "
                    "publication window; circuit breaker halts "
                    "minting, exits open "
                    "(WHITEPAPER.md section 5.3)"))
        btc_reference = self._breaker_btc_ref_cents
        if btc_reference is not None and not btc_corroborated \
                and D.circuit_breaker_tripped(btc_reference,
                                              btc_usd_cents):
            trips.append((
                "btc_price_move",
                f"BTC/USD print {btc_usd_cents} cents moved more "
                f"than 10% from the last accepted mint print "
                f"{btc_reference} cents without corroboration; "
                "circuit breaker halts minting, exits open "
                "(WHITEPAPER.md section 5.3)"))
        if trips:
            self._trip_breakers(symbol, trips, trip_minute)
        halt = self._breaker_halts.get(symbol)
        if halt is not None:
            raise MirrorChainError(
                f"{symbol} is under a latched circuit-breaker "
                f"halt ({halt['trigger']}); minting halted until "
                "two consecutive clean oracle rounds or a "
                "7-of-11 vote after 1 hour, exits open "
                "(ORACLE_SPEC.md section 5)")
        if self._btc_breaker_halt is not None:
            raise MirrorChainError(
                "system-wide BTC/USD circuit-breaker halt "
                f"({self._btc_breaker_halt['trigger']}); minting "
                "halted for every symbol until two consecutive "
                "clean BTC oracle rounds or a 7-of-11 vote "
                "after 1 hour, exits open "
                "(ORACLE_SPEC.md section 7)")
        if self._pause_active(hour):
            raise MirrorChainError("minting halted by emergency pause")
        cap = self.supply_caps[asset_class]
        if cap is not None:
            # Open debt of the class at reference prices (this
            # symbol repriced at the mint's print, tier-mates at
            # their last accepted mint prints -- never an exit
            # print) plus the new debt, which is worth
            # value_cents at entry on both sides.
            prices = dict(self._last_asset_cents)
            prices[symbol] = asset_usd_cents
            projected = self.class_supply_cents(
                asset_class, prices) + value_cents
            if projected > cap:
                raise MirrorChainError(
                    f"mint would take class {asset_class} supply "
                    f"to {projected} cents, above its cap of "
                    f"{cap} cents")
        collateral_cents = (Fraction(value_cents)
                            * D.CR_TARGET_BPS[asset_class] / D.BPS)
        collateral = collateral_cents / btc_usd_cents
        fee = Fraction(value_cents) * MINT_FEE_BPS / D.BPS / btc_usd_cents
        self._in += collateral + fee
        # Accepted: fix the symbol's class and move both
        # reference prints. Refused mints above fixed neither.
        self._symbol_class[symbol] = asset_class
        self._last_asset_cents[symbol] = asset_usd_cents
        self._breaker_ref_cents[symbol] = asset_usd_cents
        self._breaker_btc_ref_cents = btc_usd_cents
        pid = self._next_pid
        self._next_pid += 1
        self.positions[pid] = Position(
            pid, owner, symbol, asset_class, collateral,
            Fraction(value_cents) / asset_usd_cents, side=side,
            entry_asset_cents=asset_usd_cents)
        self._book_fee(asset_class, fee, btc_usd_cents)
        self._empty_since[asset_class] = None  # live again
        self.events.append({"kind": "mint", "pid": pid, "symbol": symbol,
                            "class": asset_class, "side": side,
                            "value_cents": Fraction(value_cents)})
        return pid

    def top_up(self, pid, qbtc):
        # Exact qBTC only: a float top-up would poison the
        # Fraction collateral (and conservation) silently.
        if isinstance(qbtc, bool) \
                or not isinstance(qbtc, (Fraction, int)) or qbtc <= 0:
            raise MirrorChainError(
                "top-up must be a positive exact Fraction/int of qBTC")
        qbtc = Fraction(qbtc)
        pos = self._open(pid)
        pos.collateral += qbtc
        self._in += qbtc
        self.events.append({"kind": "top_up", "pid": pid,
                            "symbol": pos.symbol, "class": pos.asset_class,
                            "qbtc": qbtc})

    def redeem(self, pid, value_cents, btc_usd_cents, asset_usd_cents,
               hour=None):
        """Burn debt worth ``value_cents``; release collateral minus fee.

        A partial close at or above 100% collateralisation
        releases exactly the redeemed value (less fee), which
        raises the surviving ratio; below 100% it releases only
        the pro-rata share ``collateral x value / debt``, leaving
        the surviving ratio unchanged -- never more than the
        collateral, never negative. Redeeming the full debt
        releases all remaining collateral and closes the
        position. The fee is 0.10% of the redeemed value capped
        at the qBTC released, so an exit whose collateral is
        worth less than the nominal fee still closes (paid may
        be zero) with conservation intact. Never halted by a
        pause; the exit print settles this exit only and moves
        no reference print. Returns the qBTC paid to the owner.
        """
        # Validate and compute everything before mutating: a
        # refused redeem leaves the position exactly as it was.
        # Exact cents, int or Fraction (bool/float/str refused):
        # debt itself is an exact Fraction of a cent whenever
        # units x price is not whole, so an integer-only redeem
        # could never close such a position -- the sub-cent
        # remainder would trap the surviving collateral and
        # block dormancy forever.
        if isinstance(value_cents, bool) or not isinstance(
                value_cents, (int, Fraction)) or value_cents < 0:
            raise MirrorChainError(
                "redeem value must be a non-negative exact "
                "int/Fraction of cents")
        value_cents = Fraction(value_cents)
        self._check_prices(btc_usd_cents, asset_usd_cents)
        self._check_hour(hour)
        pos = self._open(pid)
        debt = self.debt_cents(pos, asset_usd_cents)
        collateral_cents = self.collateral_cents(pos, btc_usd_cents)
        if debt == 0:
            # A short whose inverse claim floored at zero (asset
            # doubled from entry): nothing to burn, the collateral
            # is releasable in full, fee on the released value.
            if value_cents != 0:
                raise MirrorChainError(
                    "zero-debt position closes by redeeming 0")
            released = pos.collateral
            nominal_fee = released * REDEEM_FEE_BPS / D.BPS
            closing = True
        elif value_cents <= 0 or value_cents > debt:
            raise MirrorChainError("redeem value outside (0, debt]")
        elif value_cents == debt:
            released = pos.collateral
            nominal_fee = (Fraction(value_cents) * REDEEM_FEE_BPS
                           / D.BPS / btc_usd_cents)
            closing = True
        else:
            if collateral_cents >= debt:
                released_cents = Fraction(value_cents)
            else:
                # Underwater: pro-rata only. At par the first
                # exit would take more than its share and could
                # drive the surviving collateral negative.
                released_cents = (collateral_cents * value_cents
                                  / debt)
            released = released_cents / btc_usd_cents
            nominal_fee = (Fraction(value_cents) * REDEEM_FEE_BPS
                           / D.BPS / btc_usd_cents)
            closing = False
        # Fee capped at what is released: paid is never
        # negative and the exit never traps.
        fee = min(nominal_fee, released)
        paid = released - fee
        if closing:
            pos.collateral = Fraction(0)
            pos.debt_units = Fraction(0)
            pos.closed = True
        else:
            pos.collateral -= released
            pos.debt_units -= Fraction(value_cents) / \
                self.unit_debt_cents(pos, asset_usd_cents)
        # Sweep (inside the fee booking) measures supply and
        # cover at reference prints, not this exit print.
        reference_btc = self._breaker_btc_ref_cents
        self._book_fee(pos.asset_class, fee,
                       reference_btc if reference_btc is not None
                       else btc_usd_cents)
        self._out += paid
        self._refresh_empty(pos.asset_class, hour)
        self.events.append({"kind": "redeem", "pid": pid,
                            "symbol": pos.symbol, "class": pos.asset_class,
                            "value_cents": Fraction(value_cents),
                            "paid_qbtc": paid, "closed": pos.closed})
        return paid

    def liquidate(self, pid, btc_usd_cents, asset_usd_cents,
                  hour=None):
        """Permissionless partial (or, when unavoidable, full) liquidation.

        Returns a result dict. A modelled insurance draw, when the
        collateral is below the debt, is booked against the class
        sub-fund and reported in cents so the Phase 2 criterion
        judge can consume it as an observed event, not an injection.
        """
        # Validate and compute everything before mutating; the
        # exit print settles this liquidation only and moves no
        # reference print (supply/sweep/cap stay mint-priced).
        self._check_prices(btc_usd_cents, asset_usd_cents)
        self._check_hour(hour)
        pos = self._open(pid)
        if not self.liquidatable(pos, btc_usd_cents, asset_usd_cents):
            raise MirrorChainError("position is above its liquidation line")
        debt = self.debt_cents(pos, asset_usd_cents)          # cents
        coll = self.collateral_cents(pos, btc_usd_cents)      # cents
        target = Fraction(D.CR_TARGET_BPS[pos.asset_class], D.BPS)
        bonus = Fraction(KEEPER_BONUS_BPS, D.BPS)
        # x = (T*D - C) / (T - 1 - bonus); full close when x >= D.
        x = (target * debt - coll) / (target - 1 - bonus)
        draw_cents = Fraction(0)
        haircut_cents = Fraction(0)
        owner_return = Fraction(0)   # qBTC above debt+bonus
        if x < debt:
            # Keeper is paid from collateral that exists, never
            # a negative amount (the formula already keeps it
            # inside the collateral; the clamp is defence).
            keeper_cents = max(Fraction(0),
                               min(x * (1 + bonus), coll))
            full = False
        else:
            x = debt
            keeper_cents = max(Fraction(0),
                               min(coll, debt * (1 + bonus)))
            shortfall = debt - coll
            if shortfall > 0:
                fund_cents = self.insurance[pos.asset_class] * btc_usd_cents
                # Same rule as decisions.insurance_draw, kept exact
                # for fractional cents: pay min(fund, shortfall),
                # the residual is this class's haircut.
                draw_cents = min(fund_cents, shortfall)
                haircut_cents = shortfall - draw_cents
            # Any collateral above debt+bonus returns to the owner.
            owner_return = max(Fraction(0),
                               pos.collateral
                               - keeper_cents / btc_usd_cents)
            full = True
        if full:
            if draw_cents:
                self.insurance[pos.asset_class] -= \
                    draw_cents / btc_usd_cents
                # The draw makes redeemers whole: it leaves the
                # chain to the holders of the burned debt.
                self._out += draw_cents / btc_usd_cents
            pos.collateral = Fraction(0)
            pos.debt_units = Fraction(0)
            pos.closed = True
            self._out += owner_return
        else:
            pos.collateral -= keeper_cents / btc_usd_cents
            pos.debt_units -= x / self.unit_debt_cents(
                pos, asset_usd_cents)
        self._out += keeper_cents / btc_usd_cents
        self._refresh_empty(pos.asset_class, hour)
        result = {"kind": "liquidation", "pid": pid, "symbol": pos.symbol,
                  "class": pos.asset_class, "side": pos.side,
                  "full": full,
                  "liquidated_cents": x,
                  "keeper_cents": keeper_cents,
                  "draw_cents": draw_cents,
                  "haircut_cents": haircut_cents,
                  "closed": pos.closed}
        self.events.append(result)
        return result

    def liquidate_all(self, prices):
        """Liquidate every position at/below its line.

        ``prices`` maps symbol -> (btc_usd_cents, asset_usd_cents).
        Returns the list of liquidation results (possibly empty).
        Every price is validated before any liquidation runs, so
        a malformed entry cannot leave a half-liquidated book.
        """
        if not isinstance(prices, dict):
            raise MirrorChainError(
                "prices must map symbol to (btc, asset) cents")
        for symbol, pair in prices.items():
            self._check_name(symbol, "symbol")
            if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                raise MirrorChainError(
                    "prices must map symbol to (btc, asset) cents")
            self._check_prices(pair[0], pair[1])
        results = []
        for pid in sorted(self.positions):
            pos = self.positions[pid]
            if pos.closed or pos.symbol not in prices:
                continue
            btc, asset = prices[pos.symbol]
            if self.liquidatable(pos, btc, asset):
                results.append(self.liquidate(pid, btc, asset))
        return results

    # -- pause ----------------------------------------------------
    def _pause_active(self, hour=None):
        """Whether the recorded pause halts minting at ``hour``.

        A pause declared with a clock expires 72 hours later
        (DECISIONS.md section 6); without an hour on either
        side expiry cannot be proved, so it fails closed for
        minting only, as in the qBTC book.
        """
        if not self.paused:
            return False
        if self._pause_until_hour is not None and hour is not None \
                and hour >= self._pause_until_hour:
            self.paused = False
            self._pause_until_hour = None
            return False
        return True

    def set_pause(self, trigger, attesting_operators, hour=None):
        """Declare the emergency pause (7-of-11); never lift it.

        A short attestation simply does not declare: it must
        not resume a pause already standing, or anyone could
        end a 7-of-11 emergency by re-calling with zero
        operators (resume is 9-of-11, ``resume_pause``, or
        72-hour expiry when a clock was given). Declaring over
        an active pause neither shortens nor extends it --
        extension is likewise the 9-of-11 act, not a fresh
        7-of-11 call. Honest limit: this engine's call carries
        no anchored evidence hash (the qBTC book requires
        one); trigger and attestation are caller inputs.
        Returns the decision with ``paused`` reporting the
        state after the call.
        """
        self._check_hour(hour)
        try:
            decision = D.pause_decision(trigger, attesting_operators)
        except ValueError as exc:
            raise MirrorChainError(str(exc)) from exc
        if decision["paused"] and not self._pause_active(hour):
            self.paused = True
            self._pause_until_hour = None if hour is None \
                else hour + D.PAUSE_HOURS
            self.events.append(
                {"kind": "pause", "trigger": trigger,
                 "attesting_operators": attesting_operators,
                 "hour": hour,
                 "until_hour": self._pause_until_hour})
        return {**decision, "paused": self._pause_active(hour),
                "until_hour": self._pause_until_hour}

    def resume_pause(self, attesting_operators, hour=None):
        """Resume minting early: 9-of-11 (section 6). Expiry
        needs no vote; a refused resume mutates nothing."""
        self._check_hour(hour)
        if isinstance(attesting_operators, bool) or not isinstance(
                attesting_operators, int) \
                or not 0 <= attesting_operators <= 11:
            raise MirrorChainError("attesting operators must be 0..11")
        if not self._pause_active(hour):
            raise MirrorChainError("no active pause to resume")
        if attesting_operators < D.PAUSE_EXTEND_THRESHOLD:
            raise MirrorChainError(
                "pause resume needs 9-of-11 operators, got "
                f"{attesting_operators}")
        until = self._pause_until_hour
        self.paused = False
        self._pause_until_hour = None
        result = {"kind": "pause_resume",
                  "attesting_operators": attesting_operators,
                  "hour": hour, "was_until_hour": until}
        self.events.append(result)
        return result

    # -- accounting -----------------------------------------------
    def _open(self, pid):
        # Strict pid: True/1.0 would otherwise alias position 1.
        if isinstance(pid, bool) or not isinstance(pid, int):
            raise MirrorChainError(f"no open position {pid!r}")
        pos = self.positions.get(pid)
        if pos is None or pos.closed:
            raise MirrorChainError(f"no open position {pid}")
        return pos

    def class_supply_cents(self, asset_class, asset_prices):
        """Open debt of one class at current asset prices, in cents."""
        total = Fraction(0)
        for pos in self.positions.values():
            if not pos.closed and pos.asset_class == asset_class:
                total += self.debt_cents(pos, asset_prices[pos.symbol])
        return total

    def insurance_target_met(self, asset_class, btc_usd_cents,
                             asset_prices):
        """Whether the class sub-fund holds its 5%-of-supply target."""
        supply = self.class_supply_cents(asset_class, asset_prices)
        target_cents = supply * D.INSURANCE_TARGET_BPS / D.BPS
        return self.insurance[asset_class] * btc_usd_cents >= target_cents

    def conservation_check(self):
        """Inflow == held + outflow, exactly. Raises if not.

        A negative balance is creation masked by algebra (a
        negative collateral once let an over-redeem balance the
        books), so it fails here even if the totals agree.
        """
        if self.treasury < 0 \
                or any(v < 0 for v in self.insurance.values()) \
                or any(p.collateral < 0
                       for p in self.positions.values()):
            raise MirrorChainError(
                "conservation broken: negative balance held")
        held = (sum((p.collateral for p in self.positions.values()),
                    Fraction(0))
                + sum(self.insurance.values(), Fraction(0))
                + self.treasury)
        if self._in != held + self._out:
            raise MirrorChainError(
                f"conservation broken: in={self._in} held={held} "
                f"out={self._out}")
        return True
