#!/usr/bin/env python3
"""Emulated DKG transcripts on the authenticated bulletin board.

Phase 2 slice (ROADMAP.md "Phase 2 -- Threshold oracle"): the
common-view assumption auth_transport.py recorded as a limit for
the ChillDKG ceremony. Authenticated channels authenticate the
PRIVATE share delivery, but the public part of a contribution --
Feldman commitments and proof of possession -- was still assumed
to be a transcript every participant sees identically. A dealer
showing different commitments to different recipients would split
the ceremony even with every share crossing an authenticated
channel. This module posts that public part to the bulletin board
(bulletin_board.py), exactly as auth_reshare.py already does for
resharing transcripts:

- Every dealer's transcript is posted under a write-once slot
  BEFORE any share is delivered, so the commitments are fixed
  before private material moves. Identical re-post is an
  idempotent retry; a different transcript pre-posted under the
  dealer's slot makes the ceremony's post equivocation, refused
  with both signed entries as roster-verifiable evidence.
- Recipients check shares against the public hash derived from
  the BOARD entry (decoded back and re-hashed), never from the
  dealer's in-memory contribution, and the ceremony aborts if
  the two differ -- a dealer cannot deliver under commitments
  other than the ones it posted.
- Dealer faults keep the chilldkg.py semantics: a transcript
  with a bad proof of possession, or shares that do not match
  the posted commitments, is still posted and delivered, and
  the dealer is disqualified by name in finalisation. Only a
  transcript whose SHAPE cannot be encoded (wrong commitment
  count, non-point commitment, out-of-range PoP response)
  aborts, because there is no public transcript to fix on the
  board; that is a ceremony fault, not a disqualification.

Deadline rounds (DeadlinePolicy) turn the logical barrier
into an emulated logical clock: commitments are due by
``commit_by`` ticks and reveals by ``reveal_by`` ticks, a
late post is refused, and ``abort_report`` names exactly who
is at fault once a deadline passes -- missing committers in
phase 1, non-revealers (or dealers whose opening does not
open their commitment) in phase 2. That is identifiable
abort: the ceremony still fails closed with no output, but
the fault is attributable from the signed board alone, which
is what an operational penalty/exclusion rule would consume.

Commit-then-reveal rounds (run_commit_reveal_dkg) close the
rushing window the plain board ceremony leaves open: posting
transcripts one after another lets a late dealer choose its
polynomial after seeing earlier dealers' Feldman commitments.
So first every dealer posts a salted hash commitment to its
transcript (the salt keeps the commitment hiding -- the
transcript itself is not guessable from the digest), and the
reveal phase opens only when ALL dealers have committed: no
transcript may appear on the board before that barrier, a
commitment posted after reveals begin is refused, and a
reveal whose transcript and salt do not open the dealer's
commitment is refused before anything is posted. A dealer
therefore cannot adapt its contribution to anyone else's
commitments, because by the time any commitment is visible
every contribution is already fixed by its hash.

Honest limits -- emulation, not deployment:

- In-process board and channels (bulletin_board.py and
  auth_transport.py limits apply in full): no consensus,
  replication, timestamps or complaint deadlines; a board can
  withhold (fail-closed stall) or fork views, and a fork is
  detectable only when participants gossip and compare
  snapshots (bulletin_board.check_common_view).
- Deadlines here are an emulated logical tick clock supplied
  by the caller, not wall time, block height or a replicated
  timestamp: the board entries themselves carry no time, so
  ``abort_report`` proves who is missing at a stated tick,
  not when anyone posted. Identifiable abort makes a
  refusal attributable; it does not prevent abort bias -- a
  dealer can still refuse to reveal and force a restart, now
  identifiably, and repeated aborts can bias which key a
  restarted ceremony lands on unless the operational layer
  actually penalises/excludes named culprits, or a robust
  DKG completes without them. Neither penalty nor exclusion
  is implemented here, and without a DeadlinePolicy the
  barrier is purely logical and a non-revealer stalls
  fail-closed. The plain run_board_dkg path additionally
  leaves the rushing window open and exists only as the
  simpler board-transcript slice.
- In this emulation contributions are generated in one
  process; the board enforces the VISIBLE order (all
  commitments before any transcript), which is the order a
  real deployment's participants would each enforce locally
  before revealing. It cannot prove a dealer generated its
  polynomial when it claims to have.
- Roster trust is the operational layer; Python curve math is
  not constant-time; throwaway keys only.
"""

import hashlib
import hmac
import os
import secrets
import sys
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import auth_transport as A  # noqa: E402
import bulletin_board as BB  # noqa: E402
import chilldkg as D  # noqa: E402
import frost_oracle as F  # noqa: E402

_TRANSCRIPT_MAGIC = b"SMDKGT01"
_COMMIT_MAGIC = b"SMDKGC01"
_OPENING_MAGIC = b"SMDKGO01"
_SALT_LEN = 32


@dataclass(frozen=True)
class DeadlinePolicy:
    """Emulated logical deadlines, in caller-supplied ticks.

    Commitments are due at ticks <= ``commit_by`` and reveals
    at ticks <= ``reveal_by``; the reveal window must open
    after the commit window closes, so no dealer is ever
    asked to reveal before everyone had their full commit
    window. Ticks are an emulation of a clock (block height
    or wall time in deployment), never read from the board.
    """

    commit_by: int
    reveal_by: int

    def __post_init__(self):
        for name in ("commit_by", "reveal_by"):
            value = getattr(self, name)
            if not isinstance(value, int) \
                    or isinstance(value, bool) or value < 0:
                raise A.TransportError(
                    f"deadline {name} must be a tick >= 0")
        if self.reveal_by <= self.commit_by:
            raise A.TransportError(
                "reveal deadline must be after the commit "
                "deadline")


class IdentifiableAbort(A.TransportError):
    """A deadline passed with named culprits on the board.

    ``phase`` is "commit" or "reveal", ``culprits`` the exact
    dealers at fault (missing committers, non-revealers, or
    dealers whose opening does not open their commitment),
    and ``deadline`` the tick that passed. The signed board
    entries -- and the signed absence the snapshot proves at
    that tick -- are the evidence an operational penalty or
    exclusion rule would consume; this module imposes
    neither.
    """

    def __init__(self, phase, culprits, deadline):
        self.phase = phase
        self.culprits = tuple(culprits)
        self.deadline = deadline
        super().__init__(
            f"identifiable abort in {phase} phase: dealers "
            f"{self.culprits} at fault after tick {deadline}")


def _check_tick(now):
    if not isinstance(now, int) or isinstance(now, bool) \
            or now < 0:
        raise A.TransportError("tick must be an int >= 0")
    return now


def _check_deadline_args(policy, now):
    """Policy and tick come together or not at all: a tick
    without deadlines, or deadlines without a tick to judge
    them against, would silently mean different things to
    different callers."""
    if (policy is None) != (now is None):
        raise A.TransportError(
            "deadline policy and tick must be given together")
    if policy is not None:
        if not isinstance(policy, DeadlinePolicy):
            raise A.TransportError(
                "policy must be a DeadlinePolicy")
        _check_tick(now)
    return policy, now


def _check_params(threshold, num_signers):
    """Ceremony parameters, exactly as chilldkg.run_dkg and the
    decoders require them. Without this a threshold-1 transcript
    encoded but never decoded, and an empty board "verified" as
    a complete 999-of-0 ceremony."""
    if not F._valid_params(threshold, num_signers):
        raise A.TransportError(
            f"need 2 <= threshold <= num_signers <= "
            f"{F.MAX_SIGNERS}, got {threshold!r}-of-"
            f"{num_signers!r}")
    return threshold, num_signers


def transcript_slot(dealer_index):
    """Write-once board slot for one dealer's public transcript.
    One ceremony per roster (the roster context binds the
    session), so the dealer index alone names the slot."""
    return b"dkg-transcript/" + str(dealer_index).encode()


def _check_shape(contribution, threshold, num_signers):
    """Refuse a public part that cannot be encoded as a
    transcript: wrong commitment count, a commitment or PoP
    commitment that is not a curve point, or a PoP response
    outside [0, N). Value faults (bad PoP, bad shares) pass
    here and are disqualified in finalisation, as before."""
    _check_params(threshold, num_signers)
    if not isinstance(contribution.dealer_index, int) \
            or isinstance(contribution.dealer_index, bool) \
            or not 1 <= contribution.dealer_index <= num_signers:
        raise A.TransportError(
            f"dealer index {contribution.dealer_index} outside "
            f"1..{num_signers}")
    if len(contribution.commitments) != threshold:
        raise A.TransportError(
            f"dealer {contribution.dealer_index} has "
            f"{len(contribution.commitments)} commitments for a "
            f"{threshold}-of-{num_signers} ceremony; no "
            f"transcript can be posted")
    for point in (*contribution.commitments,
                  contribution.pop_commitment):
        # _compress only formats x and a parity bit, so it
        # happily encoded off-curve points (which decode to a
        # DIFFERENT point, under the same public hash) and
        # x-coordinates with no curve point at all. A transcript
        # point must be exactly on the curve, in range, so the
        # board copy is the point the dealer dealt under.
        if not (isinstance(point, tuple) and len(point) == 2
                and all(isinstance(v, int)
                        and not isinstance(v, bool)
                        and 0 <= v < F._P for v in point)
                and (point[1] * point[1] - pow(point[0], 3, F._P)
                     - 7) % F._P == 0):
            raise A.TransportError(
                f"dealer {contribution.dealer_index} public "
                f"transcript holds a non-point commitment")
    response = contribution.pop_response
    if not isinstance(response, int) \
            or isinstance(response, bool) \
            or not 0 <= response < F._N:
        raise A.TransportError(
            f"dealer {contribution.dealer_index} proof-of-"
            f"possession response is not a scalar in [0, N)")


def encode_transcript(contribution, threshold, num_signers):
    """Canonical public-transcript payload posted to the board:
    parameters, dealer, Feldman commitments and the proof of
    possession -- everything contribution_public_hash binds, in
    the open, so any reader can re-derive the hash recipients
    check shares against."""
    _check_shape(contribution, threshold, num_signers)
    out = [_TRANSCRIPT_MAGIC]
    for value in (threshold, num_signers,
                  contribution.dealer_index,
                  len(contribution.commitments)):
        out.append(A._u32(value))
    out.extend(F._compress(c) for c in contribution.commitments)
    out.append(F._compress(contribution.pop_commitment))
    out.append(contribution.pop_response.to_bytes(32, "big"))
    return b"".join(out)


def decode_transcript(payload):
    """Strict inverse of encode_transcript. Returns a dict;
    commitments and the PoP commitment come back as validated
    curve points."""
    fixed = len(_TRANSCRIPT_MAGIC) + 4 * 4
    if not isinstance(payload, (bytes, bytearray)) \
            or len(payload) < fixed \
            or payload[:len(_TRANSCRIPT_MAGIC)] \
            != _TRANSCRIPT_MAGIC:
        raise A.TransportError("malformed board transcript")
    offset = len(_TRANSCRIPT_MAGIC)
    values = []
    for _ in range(4):
        values.append(int.from_bytes(payload[offset:offset + 4],
                                     "big"))
        offset += 4
    threshold, num_signers, dealer_index, commit_len = values
    if threshold < 2 or num_signers < threshold \
            or not 1 <= dealer_index <= num_signers \
            or commit_len != threshold:
        raise A.TransportError(
            "board transcript parameters are inconsistent")
    if len(payload) != offset + 33 * commit_len + 33 + 32:
        raise A.TransportError(
            "malformed board transcript commitments")
    commitments = tuple(
        A._decompress_point(payload[offset + 33 * i:
                                    offset + 33 * i + 33])
        for i in range(commit_len))
    offset += 33 * commit_len
    pop_commitment = A._decompress_point(
        payload[offset:offset + 33])
    offset += 33
    pop_response = int.from_bytes(payload[offset:offset + 32],
                                  "big")
    if pop_response >= F._N:
        raise A.TransportError(
            "board transcript proof-of-possession response is "
            "not a scalar in [0, N)")
    return {"threshold": threshold,
            "num_signers": num_signers,
            "dealer_index": dealer_index,
            "commitments": commitments,
            "pop_commitment": pop_commitment,
            "pop_response": pop_response}


def board_public_hash(board, *, dealer_index, threshold,
                      num_signers, _verified_snapshot=None):
    """The public-transcript hash as the BOARD states it.

    Reads the dealer's write-once entry back, verifies the
    whole snapshot against the roster, checks the transcript
    names this ceremony's parameters and dealer, and derives
    the hash from the board's commitments and proof of
    possession -- never from the dealer's in-memory
    contribution. A missing entry, a transcript for other
    parameters, or a snapshot that does not verify aborts with
    TransportError.
    """
    _check_params(threshold, num_signers)
    entry = board.get(dealer_index, transcript_slot(dealer_index))
    if entry is None:
        raise A.TransportError(
            f"dealer {dealer_index} has no transcript on the "
            f"board")
    # A caller that already verified THIS exact snapshot (and
    # posted nothing since) need not pay a Schnorr verification
    # per entry per dealer; any change re-verifies in full.
    if _verified_snapshot is None \
            or board.snapshot() != _verified_snapshot:
        BB.verify_snapshot(board.roster, board.snapshot())
    transcript = decode_transcript(entry.payload)
    if transcript["threshold"] != threshold \
            or transcript["num_signers"] != num_signers \
            or transcript["dealer_index"] != dealer_index:
        raise A.TransportError(
            "board transcript does not name this ceremony")
    return A._public_hash(dealer_index,
                          transcript["commitments"],
                          transcript["pop_commitment"],
                          transcript["pop_response"])


def commitment_slot(dealer_index):
    """Write-once board slot for one dealer's hash commitment
    to its (still hidden) transcript."""
    return b"dkg-commitment/" + str(dealer_index).encode()


def opening_slot(dealer_index):
    """Write-once board slot for the salt that opens one
    dealer's commitment, posted with the reveal."""
    return b"dkg-opening/" + str(dealer_index).encode()


def _check_salt(salt):
    if not isinstance(salt, (bytes, bytearray)) \
            or len(salt) != _SALT_LEN:
        raise A.TransportError(
            f"commitment salt must be {_SALT_LEN} bytes")
    return bytes(salt)


def _commitment_digest(roster, transcript_payload, salt):
    """Salted hash binding one transcript to this ceremony.

    The roster hash binds the session context and every pinned
    identity, so a commitment cannot be replayed into another
    ceremony; the salt keeps it hiding until the reveal."""
    return hashlib.sha256(
        b"SMDKG-COMMIT-v1" + A._lp(roster.hash)
        + A._lp(salt) + A._lp(transcript_payload)).digest()


def encode_commitment(roster, contribution, threshold,
                      num_signers, salt):
    """Canonical commitment payload: parameters, dealer and
    the salted digest of the transcript -- nothing that lets a
    reader recover or test-guess the commitments inside."""
    salt = _check_salt(salt)
    payload = encode_transcript(contribution, threshold,
                                num_signers)
    out = [_COMMIT_MAGIC]
    for value in (threshold, num_signers,
                  contribution.dealer_index):
        out.append(A._u32(value))
    out.append(_commitment_digest(roster, payload, salt))
    return b"".join(out)


def decode_commitment(payload):
    """Strict inverse of encode_commitment."""
    fixed = len(_COMMIT_MAGIC) + 4 * 3 + 32
    if not isinstance(payload, (bytes, bytearray)) \
            or len(payload) != fixed \
            or payload[:len(_COMMIT_MAGIC)] != _COMMIT_MAGIC:
        raise A.TransportError("malformed board commitment")
    offset = len(_COMMIT_MAGIC)
    values = []
    for _ in range(3):
        values.append(int.from_bytes(payload[offset:offset + 4],
                                     "big"))
        offset += 4
    threshold, num_signers, dealer_index = values
    if threshold < 2 or num_signers < threshold \
            or not 1 <= dealer_index <= num_signers:
        raise A.TransportError(
            "board commitment parameters are inconsistent")
    return {"threshold": threshold,
            "num_signers": num_signers,
            "dealer_index": dealer_index,
            "digest": bytes(payload[offset:offset + 32])}


def encode_opening(dealer_index, salt):
    """Canonical opening payload: the dealer and its salt."""
    salt = _check_salt(salt)
    return _OPENING_MAGIC + A._u32(dealer_index) + salt


def decode_opening(payload):
    """Strict inverse of encode_opening."""
    fixed = len(_OPENING_MAGIC) + 4 + _SALT_LEN
    if not isinstance(payload, (bytes, bytearray)) \
            or len(payload) != fixed \
            or payload[:len(_OPENING_MAGIC)] != _OPENING_MAGIC:
        raise A.TransportError("malformed board opening")
    offset = len(_OPENING_MAGIC)
    dealer_index = int.from_bytes(payload[offset:offset + 4],
                                  "big")
    if dealer_index < 1:
        raise A.TransportError(
            "board opening names no dealer")
    return {"dealer_index": dealer_index,
            "salt": bytes(payload[offset + 4:])}


def _reveal_entries(board, num_signers):
    """Every entry that makes reveal material visible, in board
    order: a canonical transcript/opening slot, or a transcript
    or opening payload under ANY slot or author. A transcript
    posted as "notes" is just as visible to a rushing dealer as
    one in its canonical slot, so the barrier keys on what the
    board shows, not on where it was filed -- the canonical
    bytes anywhere in a payload, not only at offset 0 (a
    one-byte prefix used to walk a transcript past the
    barrier). A re-encoded leak (hex, encryption to a
    colluder) is undetectable by any board and not claimed."""
    canonical = {(dealer, slot(dealer))
                 for dealer in range(1, num_signers + 1)
                 for slot in (transcript_slot, opening_slot)}
    return tuple(
        entry for entry in board.snapshot()
        if (entry.author_id, bytes(entry.slot)) in canonical
        or _TRANSCRIPT_MAGIC in bytes(entry.payload)
        or _OPENING_MAGIC in bytes(entry.payload))


def _reveal_started(board, num_signers):
    """True once any transcript or opening is on the board:
    from that moment the commitment phase is closed."""
    return bool(_reveal_entries(board, num_signers))


def _early_reveals(board, threshold, num_signers):
    """Reveal entries visible before every valid commitment was
    on the board -- the rushing window, read straight off the
    signed sequence numbers. Empty only when all commitments
    precede all reveal material (or nothing was revealed)."""
    reveals = _reveal_entries(board, num_signers)
    if not reveals:
        return ()
    if missing_commitments(board, threshold, num_signers):
        return reveals
    barrier = max(board.get(dealer, commitment_slot(dealer)).seq
                  for dealer in range(1, num_signers + 1))
    return tuple(e for e in reveals if e.seq < barrier)


def _check_dealer_identity(identity, dealer):
    if identity.participant_id != dealer:
        raise A.TransportError(
            f"identity for participant "
            f"{identity.participant_id} cannot post dealer "
            f"{dealer}'s ceremony material; the entry would be "
            f"filed under the wrong author and count for no one")


def post_commitment(board, identity, contribution, threshold,
                    num_signers, salt, *, policy=None, now=None):
    """Post one dealer's commitment. Refused once any reveal
    is on the board -- a commitment made after seeing another
    dealer's transcript is exactly the rushing this round
    exists to prevent. With a DeadlinePolicy, a commitment
    first posted after ``commit_by`` is refused as an
    identifiable abort naming the dealer; re-posting the
    identical commitment already on the board stays an
    idempotent retry even after the deadline, because it
    fixes nothing new."""
    _check_deadline_args(policy, now)
    if _reveal_started(board, num_signers):
        raise A.TransportError(
            "commitment phase is closed: a reveal is already "
            "on the board")
    _check_dealer_identity(identity, contribution.dealer_index)
    payload = encode_commitment(board.roster, contribution,
                                threshold, num_signers, salt)
    dealer = contribution.dealer_index
    existing = board.get(dealer, commitment_slot(dealer))
    if policy is not None and now > policy.commit_by and not (
            existing is not None
            and bytes(existing.payload) == payload):
        raise IdentifiableAbort("commit", (dealer,),
                                policy.commit_by)
    return board.post(identity, commitment_slot(dealer), payload)


def missing_commitments(board, threshold, num_signers):
    """Dealers whose commitment is not (validly) on the board.
    A commitment naming other parameters counts as missing:
    it does not commit this ceremony to anything. So does a
    malformed one -- a dealer who posts garbage under its
    commitment slot is a named missing committer (and, after
    the deadline, a named culprit), not an anonymous parse
    error that hides who is at fault."""
    _check_params(threshold, num_signers)
    missing = []
    for dealer in range(1, num_signers + 1):
        entry = board.get(dealer, commitment_slot(dealer))
        if entry is None:
            missing.append(dealer)
            continue
        try:
            commitment = decode_commitment(entry.payload)
        except A.TransportError:
            missing.append(dealer)
            continue
        if commitment["threshold"] != threshold \
                or commitment["num_signers"] != num_signers \
                or commitment["dealer_index"] != dealer:
            missing.append(dealer)
    return tuple(missing)


def abort_report(board, threshold, num_signers, policy, now):
    """Who is at fault at tick ``now``, from the board alone.

    Verifies the snapshot, then classifies every dealer:
    missing commitment, missing reveal (transcript or
    opening absent), or faulty reveal (signed transcript /
    opening that does not name this ceremony or does not
    open the commitment -- identifiable immediately, no
    deadline needed). Missing committers become culprits
    only once ``commit_by`` has passed, and non-revealers
    only once ``reveal_by`` has passed; before that they are
    merely pending and the status is "in_progress". Dealers
    are never blamed for not revealing while a commitment is
    still missing, because the barrier rightly kept the
    reveal phase closed. Returns a dict with status
    ("complete" / "in_progress" / "aborted"), phase,
    culprits and the pending/faulty sets."""
    _check_deadline_args(policy, now)
    if policy is None:
        raise A.TransportError(
            "abort_report needs a deadline policy and tick")
    _check_params(threshold, num_signers)
    BB.verify_snapshot(board.roster, board.snapshot())
    missing_commit = []
    for dealer in range(1, num_signers + 1):
        entry = board.get(dealer, commitment_slot(dealer))
        if entry is None:
            missing_commit.append(dealer)
            continue
        try:
            commitment = decode_commitment(entry.payload)
        except A.TransportError:
            missing_commit.append(dealer)
            continue
        if commitment["threshold"] != threshold \
                or commitment["num_signers"] != num_signers \
                or commitment["dealer_index"] != dealer:
            missing_commit.append(dealer)
    missing_reveal, faulty_reveal = [], []
    if not missing_commit:
        for dealer in range(1, num_signers + 1):
            transcript_entry = board.get(
                dealer, transcript_slot(dealer))
            opening_entry = board.get(dealer,
                                      opening_slot(dealer))
            if transcript_entry is None \
                    or opening_entry is None:
                missing_reveal.append(dealer)
                continue
            try:
                transcript = decode_transcript(
                    transcript_entry.payload)
                opening = decode_opening(opening_entry.payload)
                commitment = decode_commitment(board.get(
                    dealer, commitment_slot(dealer)).payload)
                digest = _commitment_digest(
                    board.roster,
                    bytes(transcript_entry.payload),
                    opening["salt"])
                ok = transcript["threshold"] == threshold \
                    and transcript["num_signers"] == num_signers \
                    and transcript["dealer_index"] == dealer \
                    and opening["dealer_index"] == dealer \
                    and hmac.compare_digest(
                        digest, commitment["digest"])
            except A.TransportError:
                ok = False
            if not ok:
                faulty_reveal.append(dealer)
    # Reveal material visible before the barrier ruins the
    # round whoever posted it and however it was filed: its
    # signed author is at fault immediately, and such a board
    # is never "complete".
    early = _early_reveals(board, threshold, num_signers)
    early_authors = sorted({e.author_id for e in early})
    faulty_reveal = sorted(set(faulty_reveal) | set(early_authors))
    culprits = list(faulty_reveal)
    if missing_commit and now > policy.commit_by and not early:
        culprits = list(missing_commit)
        phase, deadline = "commit", policy.commit_by
    elif missing_reveal and now > policy.reveal_by:
        culprits = sorted(set(culprits) | set(missing_reveal))
        phase, deadline = "reveal", policy.reveal_by
    elif faulty_reveal:
        phase, deadline = "reveal", policy.reveal_by
    elif missing_commit:
        phase, deadline = "commit", policy.commit_by
    elif missing_reveal:
        phase, deadline = "reveal", policy.reveal_by
    else:
        phase, deadline = "complete", policy.reveal_by
    status = "aborted" if culprits else (
        "complete" if phase == "complete" else "in_progress")
    return {"status": status, "phase": phase,
            "culprits": tuple(culprits), "deadline": deadline,
            "now": now,
            "missing_commitments": tuple(missing_commit),
            "missing_reveals": tuple(missing_reveal),
            "faulty_reveals": tuple(faulty_reveal),
            "early_reveals": tuple(e.seq for e in early)}


def require_not_aborted(board, threshold, num_signers, policy,
                        now):
    """The abort_report, or IdentifiableAbort naming the
    culprits if a deadline has passed with dealers at
    fault."""
    report = abort_report(board, threshold, num_signers,
                          policy, now)
    if report["status"] == "aborted":
        raise IdentifiableAbort(report["phase"],
                                report["culprits"],
                                report["deadline"])
    return report


def post_reveal(board, identity, contribution, threshold,
                num_signers, salt, *, policy=None, now=None):
    """Reveal one dealer's transcript and opening salt.

    Refused until every dealer has committed (the phase
    barrier), and refused -- before anything is posted -- if
    the transcript and salt do not open the commitment on the
    board: what was committed is what must be revealed. With
    a DeadlinePolicy, a reveal attempted while committers
    are still missing after ``commit_by`` raises
    IdentifiableAbort naming those committers (not the
    revealer), and a first reveal after ``reveal_by`` raises
    it naming the late dealer; an identical reveal already
    on the board stays an idempotent retry."""
    _check_deadline_args(policy, now)
    _check_dealer_identity(identity, contribution.dealer_index)
    missing = missing_commitments(board, threshold, num_signers)
    if missing:
        if policy is not None and now > policy.commit_by:
            raise IdentifiableAbort("commit", missing,
                                    policy.commit_by)
        raise A.TransportError(
            f"reveal phase is closed: dealers {missing} have "
            f"not committed yet")
    early = _early_reveals(board, threshold, num_signers)
    if early:
        raise A.TransportError(
            f"reveal material was already on the board at seq "
            f"{early[0].seq}, before every commitment; the "
            f"rushing window was opened and this round cannot "
            f"be repaired by revealing into it")
    dealer0 = contribution.dealer_index
    if policy is not None and now > policy.reveal_by:
        already = board.get(dealer0,
                            transcript_slot(dealer0)) is not None \
            and board.get(dealer0,
                          opening_slot(dealer0)) is not None
        if not already:
            raise IdentifiableAbort("reveal", (dealer0,),
                                    policy.reveal_by)
    dealer = contribution.dealer_index
    entry = board.get(dealer, commitment_slot(dealer))
    commitment = decode_commitment(entry.payload)
    payload = encode_transcript(contribution, threshold,
                                num_signers)
    digest = _commitment_digest(board.roster, payload,
                                _check_salt(salt))
    if not hmac.compare_digest(digest, commitment["digest"]):
        raise A.TransportError(
            f"dealer {dealer} reveal does not open its "
            f"commitment; nothing posted")
    opening = encode_opening(dealer, salt)
    # Atomic refusal: a conflicting entry already in either
    # slot (say a wrong opening posted directly) must refuse
    # the whole reveal with the board unchanged, not append
    # the transcript and then fail on the opening. Posting
    # into the conflicting slot first raises the board's
    # EquivocationError, with its signed evidence, before
    # anything new is appended.
    for slot, data in ((transcript_slot(dealer), payload),
                       (opening_slot(dealer), opening)):
        existing = board.get(dealer, slot)
        if existing is not None and bytes(existing.payload) != data:
            board.post(identity, slot, data)
    board.post(identity, transcript_slot(dealer), payload)
    return board.post(identity, opening_slot(dealer), opening)


def verify_commit_reveal(board, threshold, num_signers):
    """Check the whole board: every commitment present, every
    transcript and opening present, and every opening actually
    opens its commitment. Any gap or mismatch aborts naming
    the dealer; returns True only for a complete, consistent
    commit-then-reveal transcript."""
    _check_params(threshold, num_signers)
    BB.verify_snapshot(board.roster, board.snapshot())
    missing = missing_commitments(board, threshold, num_signers)
    if missing:
        raise A.TransportError(
            f"dealers {missing} never committed")
    # Order is the whole point of the round, and the signed
    # sequence numbers prove it: a board whose transcripts
    # were posted first and commitments after (direct posts
    # bypassing the phase functions) is a rushed ceremony,
    # not a commit-then-reveal one, however well every opening
    # opens its commitment.
    early = _early_reveals(board, threshold, num_signers)
    if early:
        raise A.TransportError(
            f"reveal material at seq {early[0].seq} by operator "
            f"{early[0].author_id} was on the board before every "
            f"commitment; the rushing window was open")
    for dealer in range(1, num_signers + 1):
        transcript_entry = board.get(dealer,
                                     transcript_slot(dealer))
        opening_entry = board.get(dealer, opening_slot(dealer))
        if transcript_entry is None or opening_entry is None:
            raise A.TransportError(
                f"dealer {dealer} committed but never revealed")
        transcript = decode_transcript(transcript_entry.payload)
        if transcript["threshold"] != threshold \
                or transcript["num_signers"] != num_signers \
                or transcript["dealer_index"] != dealer:
            raise A.TransportError(
                f"dealer {dealer} revealed transcript does not "
                f"name this ceremony")
        opening = decode_opening(opening_entry.payload)
        if opening["dealer_index"] != dealer:
            raise A.TransportError(
                f"dealer {dealer} opening names dealer "
                f"{opening['dealer_index']}")
        commitment = decode_commitment(
            board.get(dealer, commitment_slot(dealer)).payload)
        digest = _commitment_digest(
            board.roster, bytes(transcript_entry.payload),
            opening["salt"])
        if not hmac.compare_digest(digest, commitment["digest"]):
            raise A.TransportError(
                f"dealer {dealer} reveal does not open its "
                f"commitment")
    return True


def _validate_ceremony(roster, identities, session_id, board,
                       num_signers, threshold=2):
    """Shared ceremony preconditions; returns (session_id,
    expected_ids). Nothing is posted before this passes."""
    # Parameters first: expected_ids below materialises the
    # signer range, so an uncapped count must be refused here.
    _check_params(threshold, num_signers)
    if board.roster.hash != roster.hash:
        raise A.TransportError(
            "bulletin board roster does not match the ceremony "
            "roster")
    session_id = A._check_session_id(session_id)
    if roster.context != A.dkg_roster_context(session_id):
        raise A.TransportError(
            "roster context does not bind this ceremony session; "
            "build it with dkg_roster_context(session_id)")
    expected_ids = tuple(range(1, num_signers + 1))
    if roster.participant_ids != expected_ids:
        raise A.TransportError(
            f"roster participants {roster.participant_ids} do "
            f"not match the ceremony set {expected_ids}")
    if sorted(identities) != list(expected_ids):
        raise A.TransportError(
            "identities do not cover exactly the ceremony "
            "participants")
    for participant_id in expected_ids:
        identity = identities[participant_id]
        if identity.participant_id != participant_id \
                or identity.public_bytes \
                != roster.pin_bytes(participant_id):
            raise A.TransportError(
                f"identity for participant {participant_id} "
                f"does not match its roster pin")
    return session_id, expected_ids


def _prepare_contributions(contributions, threshold, num_signers,
                           expected_ids):
    """Generate or validate contributions and shape-check every
    transcript before anything is posted, so a malformed
    contribution cannot half-post the ceremony. Returns
    (contributions, by_dealer, payloads)."""
    if contributions is None:
        contributions = [D.generate_contribution(
            dealer, threshold, num_signers)
            for dealer in expected_ids]
    else:
        contributions = list(contributions)
        if sorted(c.dealer_index for c in contributions) \
                != list(expected_ids):
            raise A.TransportError(
                "contributions must cover each dealer exactly "
                "once")
    by_dealer = {c.dealer_index: c for c in contributions}
    payloads = {dealer: encode_transcript(by_dealer[dealer],
                                          threshold, num_signers)
                for dealer in expected_ids}
    return contributions, by_dealer, payloads


def _deliver(roster, identities, session_id, board, threshold,
             num_signers, contributions, by_dealer, expected_ids):
    """Authenticated share delivery checked against the
    board-derived public hashes."""
    # The board does not change during delivery: verify the
    # snapshot once, not once per dealer (11 dealers x 33
    # entries was 363 Python Schnorr verifications for 33
    # entries' worth of evidence).
    snapshot = board.snapshot()
    BB.verify_snapshot(board.roster, snapshot)
    expected_hashes = {}
    for dealer in expected_ids:
        board_hash = board_public_hash(
            board, dealer_index=dealer, threshold=threshold,
            num_signers=num_signers,
            _verified_snapshot=snapshot)
        if not hmac.compare_digest(
                board_hash,
                A.contribution_public_hash(by_dealer[dealer])):
            raise A.TransportError(
                f"dealer {dealer} delivered public transcript "
                f"differs from its board transcript")
        expected_hashes[dealer] = board_hash
    return A.run_authenticated_dkg(
        roster, identities, session_id, threshold, num_signers,
        contributions=contributions,
        expected_public_hashes=expected_hashes)


def run_board_dkg(roster, identities, session_id, board,
                  threshold=F.DEFAULT_THRESHOLD,
                  num_signers=F.DEFAULT_NUM_SIGNERS, *,
                  contributions=None):
    """Full ChillDKG ceremony with board-fixed transcripts and
    authenticated share delivery.

    ``board`` is a bulletin_board.BulletinBoard over the same
    roster (whose context must be
    ``auth_transport.dkg_roster_context(session_id)``). Every
    dealer's public transcript is posted write-once before any
    share crosses a channel, and recipients check shares
    against the board-derived hash, so dealer equivocation
    between board and delivery -- or a conflicting pre-posted
    transcript -- aborts the ceremony with no output. Dealer
    value faults (bad proof of possession, shares not matching
    the posted commitments) still disqualify by name in
    finalisation, exactly as in chilldkg.run_dkg.

    This is the simpler slice: transcripts appear one after
    another, so the rushing window stays open. Prefer
    run_commit_reveal_dkg, which closes it.
    """
    session_id, expected_ids = _validate_ceremony(
        roster, identities, session_id, board, num_signers,
        threshold)
    contributions, by_dealer, payloads = _prepare_contributions(
        contributions, threshold, num_signers, expected_ids)
    for dealer in expected_ids:
        board.post(identities[dealer], transcript_slot(dealer),
                   payloads[dealer])
    return _deliver(roster, identities, session_id, board,
                    threshold, num_signers, contributions,
                    by_dealer, expected_ids)


def run_commit_reveal_dkg(roster, identities, session_id, board,
                          threshold=F.DEFAULT_THRESHOLD,
                          num_signers=F.DEFAULT_NUM_SIGNERS, *,
                          contributions=None, salts=None,
                          deadline_policy=None, clock=None):
    """Full ChillDKG ceremony with commit-then-reveal rounds on
    the board, then authenticated share delivery.

    Phase 1: every dealer posts a salted hash commitment to
    its transcript. Phase 2 opens only once all commitments
    are on the board: each dealer reveals its transcript and
    salt, and a reveal that does not open its commitment is
    refused before anything is posted. No dealer can adapt
    its polynomial to another's commitments, because every
    contribution is hash-fixed before any transcript is
    visible. A transcript or opening already on the board
    before phase 1 aborts the ceremony (the rushing window
    was already opened); an identical pre-posted commitment
    is an idempotent retry, a conflicting one is equivocation
    evidence. Dealer value faults keep chilldkg semantics and
    disqualify by name in finalisation.

    ``salts`` maps dealer index to its 32-byte salt; generated
    fresh when omitted. With ``deadline_policy``, ``clock``
    (a callable returning the current emulated tick, checked
    before every post and refused if it ever runs backwards)
    judges each post against the deadlines: a late commit or
    reveal aborts identifiably, naming the dealer, with no
    output. Without a policy the barrier is purely logical
    and a dealer that never reveals stalls the ceremony
    fail-closed. Abort bias is attributable, not prevented
    (see the module limits).
    """
    session_id, expected_ids = _validate_ceremony(
        roster, identities, session_id, board, num_signers,
        threshold)
    contributions, by_dealer, _payloads = _prepare_contributions(
        contributions, threshold, num_signers, expected_ids)
    if salts is None:
        salts = {dealer: secrets.token_bytes(_SALT_LEN)
                 for dealer in expected_ids}
    else:
        salts = {dealer: _check_salt(salts[dealer])
                 for dealer in expected_ids} \
            if sorted(salts) == list(expected_ids) else None
        if salts is None:
            raise A.TransportError(
                "salts must cover each dealer exactly once")
    if _reveal_started(board, num_signers):
        raise A.TransportError(
            "a transcript or opening is already on the board "
            "before the commitment phase; the rushing window "
            "was already opened, ceremony aborted")
    if (clock is None) != (deadline_policy is None):
        raise A.TransportError(
            "deadline policy and clock must be given together: "
            "a clock without a policy judges nothing, and a "
            "policy without a clock would silently judge every "
            "post at tick 0 and enforce no deadline at all")
    last_tick = [None]

    def tick():
        if deadline_policy is None:
            return None
        now = _check_tick(clock())
        if last_tick[0] is not None and now < last_tick[0]:
            raise A.TransportError(
                "ceremony clock ran backwards; a deadline "
                "already passed cannot un-pass")
        last_tick[0] = now
        return now

    for dealer in expected_ids:
        post_commitment(board, identities[dealer],
                        by_dealer[dealer], threshold, num_signers,
                        salts[dealer], policy=deadline_policy,
                        now=tick())
    missing = missing_commitments(board, threshold, num_signers)
    if missing:
        raise A.TransportError(
            f"dealers {missing} never committed; reveal phase "
            f"stays closed")
    for dealer in expected_ids:
        post_reveal(board, identities[dealer], by_dealer[dealer],
                    threshold, num_signers, salts[dealer],
                    policy=deadline_policy, now=tick())
    if deadline_policy is not None:
        require_not_aborted(board, threshold, num_signers,
                            deadline_policy, tick())
    verify_commit_reveal(board, threshold, num_signers)
    return _deliver(roster, identities, session_id, board,
                    threshold, num_signers, contributions,
                    by_dealer, expected_ids)
