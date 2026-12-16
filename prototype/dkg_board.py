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

Honest limits -- emulation, not deployment:

- In-process board and channels (bulletin_board.py and
  auth_transport.py limits apply in full): no consensus,
  replication, timestamps or complaint deadlines; a board can
  withhold (fail-closed stall) or fork views, and a fork is
  detectable only when participants gossip and compare
  snapshots (bulletin_board.check_common_view).
- Posting fixes the transcript before delivery, but in this
  emulation contributions are generated in one process before
  posting, so generation order is not enforced: rushing / abort
  bias (a dealer choosing its polynomial after seeing others'
  commitments, or aborting to bias the key) is NOT prevented
  beyond the proof of possession. A real ceremony needs a
  commit-then-reveal round with deadlines for that.
- Roster trust is the operational layer; Python curve math is
  not constant-time; throwaway keys only.
"""

import hmac
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import auth_transport as A  # noqa: E402
import bulletin_board as BB  # noqa: E402
import chilldkg as D  # noqa: E402
import frost_oracle as F  # noqa: E402

_TRANSCRIPT_MAGIC = b"SMDKGT01"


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
    if not 1 <= contribution.dealer_index <= num_signers:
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
        try:
            encoded = F._compress(point)
        except Exception:
            encoded = None
        if encoded is None or len(encoded) != 33:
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
                      num_signers):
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
    entry = board.get(dealer_index, transcript_slot(dealer_index))
    if entry is None:
        raise A.TransportError(
            f"dealer {dealer_index} has no transcript on the "
            f"board")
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
    """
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
    # Shape-check every transcript before posting any, so a
    # malformed contribution cannot half-post the ceremony.
    payloads = {dealer: encode_transcript(by_dealer[dealer],
                                          threshold, num_signers)
                for dealer in expected_ids}
    for dealer in expected_ids:
        board.post(identities[dealer], transcript_slot(dealer),
                   payloads[dealer])
    expected_hashes = {}
    for dealer in expected_ids:
        board_hash = board_public_hash(
            board, dealer_index=dealer, threshold=threshold,
            num_signers=num_signers)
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
