#!/usr/bin/env python3
"""Emulated authenticated subshare delivery for resharing.

Phase 2 sixth slice (ROADMAP.md "Phase 2 -- Threshold oracle"):
the resharing of reshare.py, with every subshare delivered over
the authenticated transport of auth_transport.py instead of the
simulated in-process hand-off. Authenticated transport was built
before rotation precisely so this step would never send new-epoch
share material over a channel a man-in-the-middle or an
impersonated operator could read or redirect; this module closes
that loop. The group key still does not move: the output signs
through frost_oracle.py and verifies under the original pinned
key, exactly as in reshare.py.

Operator ids are distinct from share indices. A rotation maps each
old share index and each new share index to an operator id pinned
in one roster, so a replaced operator, a continuing operator and
a brand-new operator are all representable, and the same numeric
index in the two epochs never silently means the same person.
When the dealing operator is also the recipient operator, the
subshare never leaves that operator and crosses no channel (the
resharing analogue of the DKG self-share).

Each subshare payload binds the ceremony session, the dealer and
recipient share indices, and a hash of the public transcript it
must verify against: the old group point and parameters, the
dealing quorum (the Lagrange weights depend on it, so a subshare
dealt for one quorum is meaningless -- and refused -- in another),
the new parameters and the dealer's Feldman commitments. The
dealer identity itself comes from the channel handshake, never
from the payload; the payload fields only bind, they do not
assert identity. A delivery failure (impersonation, substitution,
replay, wrong session, wrong transcript) aborts the ceremony with
TransportError and produces no output: transport faults are not
dealer faults, so they are never "retried around" by excluding a
dealer the evidence does not name. A dealer who deals invalidly
over a sound channel is still named and excluded by the
reshare.py coordinator logic, which re-deals with a fresh quorum
-- and every re-deal crosses fresh authenticated channels under
the same session, with the new quorum bound into every payload.

Honest limits -- emulation, not deployment:

- In-process channels (auth_transport.py limits apply in full):
  not Noise/TLS/sockets, no wire claim, roster trust is the
  operational layer, Python curve math is not constant-time,
  throwaway keys only.
- The public transcript (old commitments, dealer commitments,
  quorum) is a common view only when the caller supplies the
  bulletin board (bulletin_board.py): each valid dealer's
  transcript is posted under a write-once slot before delivery
  and recipients check subshares against the hash derived from
  the board entry, so a dealer equivocating between board and
  delivery -- or pre-posting a different transcript -- aborts
  the ceremony. Without a board the transcript is still an
  assumed common view, as before. Even with a board, a forked
  board view is detectable only when participants gossip and
  compare snapshots (bulletin_board.check_common_view); the
  board can also withhold, which stalls delivery fail-closed.
- No complaint deadlines or timeouts: a silent dealer is named
  by the coordinator only when the deal hook returns nothing;
  a relay that drops frames stalls delivery, fail-closed.
  Old-share erasure remains an operational duty.
"""

import hashlib
import hmac
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import auth_transport as A  # noqa: E402
import bulletin_board as BB  # noqa: E402
import frost_oracle as F  # noqa: E402
import reshare as RS  # noqa: E402

_DOMAIN = b"satoshi-mirror/auth-reshare/v1/"
_SUBSHARE_MAGIC = b"SMATRSH1"


def reshare_roster_context(session_id):
    """Roster context binding a resharing ceremony session id, so
    the handshake itself -- not just the subshare payload -- is
    tied to this rotation and no other (in particular, not to a
    DKG ceremony reusing the same session id bytes)."""
    session_id = A._check_session_id(session_id)
    return b"reshare-subshare-delivery:" + session_id


def subshare_public_hash(contribution, quorum, old_public,
                         new_threshold, new_num_signers):
    """Hash of the public transcript a subshare must verify
    against: old group point and parameters, dealing quorum,
    new parameters, dealer index and dealer commitments."""
    return _public_hash(contribution.dealer_index,
                        contribution.commitments, quorum,
                        old_public, new_threshold, new_num_signers)


def _public_hash(dealer_index, commitments, quorum, old_public,
                 new_threshold, new_num_signers):
    digest = hashlib.sha256()
    digest.update(_DOMAIN + b"subshare-public")
    digest.update(F._compress(old_public.group_point))
    for value in (old_public.threshold, old_public.num_signers,
                  new_threshold, new_num_signers,
                  dealer_index):
        digest.update(A._u32(value))
    quorum = tuple(sorted(quorum))
    digest.update(A._u32(len(quorum)))
    for index in quorum:
        digest.update(A._u32(index))
    digest.update(A._u32(len(commitments)))
    for commitment in commitments:
        digest.update(F._compress(commitment))
    return digest.digest()


_TRANSCRIPT_MAGIC = b"SMRSTR01"


def transcript_slot(quorum, dealer_index):
    """Write-once board slot for one dealer's public transcript
    in one dealing quorum. A re-deal with a fresh quorum is a
    different slot; the same quorum re-posting is idempotent
    only for the identical transcript."""
    return (b"reshare-transcript/"
            + b",".join(str(i).encode() for i in sorted(quorum))
            + b"/" + str(dealer_index).encode())


def encode_transcript(contribution, quorum, old_public,
                      new_threshold, new_num_signers):
    """Canonical public-transcript payload posted to the board:
    everything subshare_public_hash binds, in the open, so any
    reader can re-derive the hash recipients check against."""
    out = [_TRANSCRIPT_MAGIC, F._compress(old_public.group_point)]
    for value in (old_public.threshold, old_public.num_signers,
                  new_threshold, new_num_signers,
                  contribution.dealer_index):
        out.append(A._u32(value))
    quorum = tuple(sorted(quorum))
    out.append(A._u32(len(quorum)))
    out.extend(A._u32(i) for i in quorum)
    out.append(A._u32(len(contribution.commitments)))
    out.extend(F._compress(c) for c in contribution.commitments)
    return b"".join(out)


def decode_transcript(payload):
    """Strict inverse of encode_transcript. Returns a dict;
    commitments come back as validated curve points."""
    fixed = len(_TRANSCRIPT_MAGIC) + 33 + 5 * 4 + 4
    if not isinstance(payload, (bytes, bytearray)) \
            or len(payload) < fixed + 4 \
            or payload[:len(_TRANSCRIPT_MAGIC)] \
            != _TRANSCRIPT_MAGIC:
        raise A.TransportError("malformed board transcript")
    offset = len(_TRANSCRIPT_MAGIC)
    group_point = A._decompress_point(payload[offset:offset + 33])
    offset += 33
    values = []
    for _ in range(5):
        values.append(int.from_bytes(payload[offset:offset + 4],
                                     "big"))
        offset += 4
    quorum_len = int.from_bytes(payload[offset:offset + 4], "big")
    offset += 4
    if quorum_len < 1 or len(payload) < offset + 4 * quorum_len + 4:
        raise A.TransportError("malformed board transcript quorum")
    quorum = tuple(int.from_bytes(payload[offset + 4 * i:
                                           offset + 4 * i + 4],
                                  "big")
                   for i in range(quorum_len))
    offset += 4 * quorum_len
    if tuple(sorted(quorum)) != quorum \
            or len(set(quorum)) != quorum_len:
        raise A.TransportError("board transcript quorum unsorted")
    commit_len = int.from_bytes(payload[offset:offset + 4], "big")
    offset += 4
    if commit_len < 1 \
            or len(payload) != offset + 33 * commit_len:
        raise A.TransportError(
            "malformed board transcript commitments")
    # Strict inverse means the parameters must be a ceremony at
    # all: an all-zero header and a 1-commitment transcript for
    # a 2-of-3 target both decoded before, and a recipient
    # deriving its hash from the board alone inherited them.
    if not F._valid_params(values[0], values[1]) \
            or not F._valid_params(values[2], values[3]) \
            or commit_len != values[2] \
            or len(quorum) < values[0] \
            or any(not 1 <= i <= values[1] for i in quorum) \
            or values[4] not in quorum:
        raise A.TransportError(
            "board transcript parameters are inconsistent")
    commitments = tuple(
        A._decompress_point(payload[offset + 33 * i:
                                    offset + 33 * i + 33])
        for i in range(commit_len))
    return {"group_point": group_point,
            "old_threshold": values[0],
            "old_num_signers": values[1],
            "new_threshold": values[2],
            "new_num_signers": values[3],
            "dealer_index": values[4],
            "quorum": quorum,
            "commitments": commitments}


def board_public_hash(board, *, dealer_operator_id, quorum,
                      dealer_index, old_public, new_threshold,
                      new_num_signers):
    """The public-transcript hash as the BOARD states it.

    Reads the dealer's write-once entry back, verifies the
    whole snapshot against the roster, checks the transcript
    names this ceremony's parameters and quorum, and derives
    the hash from the board's commitments -- never from the
    dealer's in-memory contribution. A missing entry, a
    transcript for other parameters, or a snapshot that does
    not verify aborts with TransportError.
    """
    entry = board.get(dealer_operator_id,
                      transcript_slot(quorum, dealer_index))
    if entry is None:
        raise A.TransportError(
            f"dealer operator {dealer_operator_id} has no "
            f"transcript on the board for quorum {tuple(quorum)}")
    BB.verify_snapshot(board.roster, board.snapshot())
    transcript = decode_transcript(entry.payload)
    if transcript["group_point"] != old_public.group_point \
            or transcript["old_threshold"] != old_public.threshold \
            or transcript["old_num_signers"] \
            != old_public.num_signers \
            or transcript["new_threshold"] != new_threshold \
            or transcript["new_num_signers"] != new_num_signers \
            or transcript["dealer_index"] != dealer_index \
            or transcript["quorum"] != tuple(sorted(quorum)):
        raise A.TransportError(
            "board transcript does not name this ceremony")
    return _public_hash(dealer_index, transcript["commitments"],
                        quorum, old_public, new_threshold,
                        new_num_signers)


def encode_subshare_payload(session_id, contribution, recipient_index,
                            public_hash):
    """Canonical subshare payload: session, dealer index,
    recipient index, public-transcript hash and the subshare
    scalar. Checked against the channel's handshake-derived
    operator identities on receipt; the fields bind the payload,
    they do not assert identity."""
    session_id = A._check_session_id(session_id)
    if recipient_index not in contribution.subshares:
        raise A.TransportError(
            f"dealer {contribution.dealer_index} has no subshare "
            f"for recipient {recipient_index}")
    subshare = contribution.subshares[recipient_index]
    if not isinstance(subshare, int) \
            or isinstance(subshare, bool) \
            or not 1 <= subshare < F._N:
        raise A.TransportError("subshare is not a scalar in [1, N)")
    if not isinstance(public_hash, (bytes, bytearray)) \
            or len(public_hash) != 32:
        raise A.TransportError("public hash must be 32 bytes")
    return (_SUBSHARE_MAGIC + A._lp(session_id)
            + A._u32(contribution.dealer_index)
            + A._u32(recipient_index)
            + bytes(public_hash)
            + subshare.to_bytes(32, "big"))


def send_subshare(channel, session_id, contribution,
                  recipient_index, *, dealer_operator_id,
                  public_hash):
    """Dealer side: seal this dealer's subshare for the channel
    peer. The channel's local operator must BE the dealer
    operator; an operator cannot use its own authenticated
    channel to deliver someone else's subshare."""
    if channel.local_id != dealer_operator_id:
        raise A.TransportError(
            f"channel local operator {channel.local_id} is not "
            f"dealer operator {dealer_operator_id}")
    payload = encode_subshare_payload(
        session_id, contribution, recipient_index, public_hash)
    return channel.send(payload)


def receive_subshare(channel, frame, *, session_id,
                     expected_dealer_index, expected_recipient_index,
                     expected_dealer_operator_id,
                     expected_recipient_operator_id,
                     expected_public_hash):
    """Recipient side: accept a subshare only on the pinned dealer
    operator's channel, bound to this session, dealer index,
    recipient index and public transcript.

    Both operator identities come from the handshake
    (``channel.peer_id`` / ``channel.local_id``); a frame arriving
    on any other operator's channel is refused before it is even
    decrypted.
    """
    session_id = A._check_session_id(session_id)
    if channel.peer_id != expected_dealer_operator_id:
        raise A.TransportError(
            f"subshare channel peer is operator {channel.peer_id}, "
            f"not the pinned dealer operator "
            f"{expected_dealer_operator_id}")
    if channel.local_id != expected_recipient_operator_id:
        raise A.TransportError(
            f"subshare channel local operator is "
            f"{channel.local_id}, not the pinned recipient "
            f"operator {expected_recipient_operator_id}")
    payload = channel.receive(frame)
    header = len(_SUBSHARE_MAGIC) + 4
    if len(payload) < header \
            or payload[:len(_SUBSHARE_MAGIC)] != _SUBSHARE_MAGIC:
        raise A.TransportError("malformed subshare payload")
    session_len = int.from_bytes(
        payload[len(_SUBSHARE_MAGIC):header], "big")
    expected_len = header + session_len + 4 + 4 + 32 + 32
    if len(payload) != expected_len:
        raise A.TransportError("malformed subshare payload length")
    offset = header
    payload_session = payload[offset:offset + session_len]
    offset += session_len
    dealer_index = int.from_bytes(payload[offset:offset + 4], "big")
    offset += 4
    recipient_index = int.from_bytes(payload[offset:offset + 4],
                                     "big")
    offset += 4
    public_hash = payload[offset:offset + 32]
    offset += 32
    subshare = int.from_bytes(payload[offset:offset + 32], "big")
    if payload_session != session_id:
        raise A.TransportError("subshare payload is for a different "
                               "ceremony session")
    if dealer_index != expected_dealer_index:
        raise A.TransportError("subshare payload names a different "
                               "dealer than its channel")
    if recipient_index != expected_recipient_index:
        raise A.TransportError("subshare payload is addressed to a "
                               "different recipient")
    if not hmac.compare_digest(public_hash, expected_public_hash):
        raise A.TransportError("subshare payload is bound to a "
                               "different public transcript")
    if not 1 <= subshare < F._N:
        raise A.TransportError("delivered subshare is not a scalar "
                               "in [1, N)")
    return subshare


def _check_operator_map(mapping, indices, what):
    if not isinstance(mapping, dict) \
            or any(not isinstance(k, int) or isinstance(k, bool)
                   for k in mapping) \
            or sorted(mapping) != sorted(indices):
        raise A.TransportError(
            f"{what} must map exactly the indices "
            f"{sorted(indices)} to operator ids")
    for index, operator_id in mapping.items():
        A._check_id(operator_id, f"{what} operator id")
    if len(set(mapping.values())) != len(mapping):
        raise A.TransportError(
            f"{what} maps two indices to one operator; one "
            f"operator must not hold two shares of one epoch")
    return dict(mapping)


def run_authenticated_reshare(old_key_packages, new_threshold,
                              new_num_signers, *, roster, identities,
                              session_id, dealer_operator_ids,
                              recipient_operator_ids, deal=None, board=None):
    """Full resharing with authenticated subshare delivery.

    ``dealer_operator_ids`` maps each available old share index to
    its operator id; ``recipient_operator_ids`` maps each new
    share index 1..new_num_signers to its operator id. The roster
    must pin exactly the union of those operators under
    ``reshare_roster_context(session_id)``. Every dealer->recipient
    pair with distinct operators opens a fresh mutually
    authenticated channel; a continuing operator's subshare to
    itself crosses no channel. Dealer faults keep the reshare.py
    semantics (named, excluded, re-dealt with a fresh quorum);
    transport faults abort with TransportError and no output.
    ``deal`` is the reshare.py test hook. ``board``, when
    given, is a bulletin_board.BulletinBoard over the same
    roster: each valid dealer's public transcript is posted
    write-once before delivery and subshares are checked
    against the board-derived hash, so dealer equivocation
    between board and delivery aborts the ceremony.
    """
    RS._check_new_params(new_threshold, new_num_signers)
    session_id = A._check_session_id(session_id)
    if board is not None and board.roster.hash != roster.hash:
        raise A.TransportError(
            "bulletin board roster does not match the ceremony "
            "roster")
    if roster.context != reshare_roster_context(session_id):
        raise A.TransportError(
            "roster context does not bind this ceremony session; "
            "build it with reshare_roster_context(session_id)")
    pool = sorted(old_key_packages, key=lambda kp: kp.index)
    if not pool:
        raise RS.ReshareError("no old key packages supplied")
    old_public = pool[0].public
    indices = [kp.index for kp in pool]
    if len(set(indices)) != len(indices):
        raise RS.ReshareError(
            f"duplicate old key packages {indices}")
    for kp in pool:
        if kp.public != old_public:
            raise RS.ReshareError(
                f"old key package {kp.index} belongs to a "
                f"different group key")
        if not F.verify_share(kp.index, kp.share, old_public):
            raise RS.ReshareError(
                f"old key package {kp.index}: share does not "
                f"match the old Feldman commitments")
    dealer_operator_ids = _check_operator_map(
        dealer_operator_ids, indices, "dealer_operator_ids")
    recipient_operator_ids = _check_operator_map(
        recipient_operator_ids, range(1, new_num_signers + 1),
        "recipient_operator_ids")
    operator_ids = tuple(sorted(
        set(dealer_operator_ids.values())
        | set(recipient_operator_ids.values())))
    if roster.participant_ids != operator_ids:
        raise A.TransportError(
            f"roster operators {roster.participant_ids} do not "
            f"match the ceremony operators {operator_ids}")
    if sorted(identities) != list(operator_ids):
        raise A.TransportError(
            "identities do not cover exactly the ceremony "
            "operators")
    for operator_id in operator_ids:
        identity = identities[operator_id]
        if identity.participant_id != operator_id \
                or identity.public_bytes \
                != roster.pin_bytes(operator_id):
            raise A.TransportError(
                f"identity for operator {operator_id} does not "
                f"match its roster pin")
    if deal is None:
        def deal(kp, quorum):
            return RS.generate_contribution(
                kp, quorum, new_threshold, new_num_signers)

    excluded = []
    attempts = 0
    while True:
        available = [kp for kp in pool
                     if kp.index not in {i for i, _ in excluded}]
        if len(available) < old_public.threshold:
            raise RS.ReshareError(
                f"only {len(available)} honest old signers "
                f"remain for a {old_public.threshold}-of-"
                f"{old_public.num_signers} key; resharing "
                f"aborted, excluded: {excluded}")
        quorum_kps = available[:old_public.threshold]
        quorum = tuple(kp.index for kp in quorum_kps)
        attempts += 1
        contributions = []
        fault = None
        for kp in quorum_kps:
            contribution, deal_fault = RS._deal_or_fault(
                deal, kp, quorum)
            if deal_fault is not None:
                fault = (kp.index, deal_fault)
                break
            if contribution is None:
                fault = (kp.index, "silent (no contribution)")
                break
            if contribution.dealer_index != kp.index:
                fault = (kp.index,
                         "contribution claims dealer "
                         f"{contribution.dealer_index}")
                break
            reason = RS._dealer_fault(
                contribution, old_public, quorum, new_threshold,
                new_num_signers)
            if reason is not None:
                fault = (kp.index, reason)
                break
            public_hash = None
            if board is not None:
                dealer_operator = dealer_operator_ids[kp.index]
                board.post(
                    identities[dealer_operator],
                    transcript_slot(quorum, kp.index),
                    encode_transcript(contribution, quorum,
                                      old_public, new_threshold,
                                      new_num_signers))
                public_hash = board_public_hash(
                    board, dealer_operator_id=dealer_operator,
                    quorum=quorum, dealer_index=kp.index,
                    old_public=old_public,
                    new_threshold=new_threshold,
                    new_num_signers=new_num_signers)
                if not hmac.compare_digest(
                        public_hash,
                        subshare_public_hash(
                            contribution, quorum, old_public,
                            new_threshold, new_num_signers)):
                    raise A.TransportError(
                        f"dealer {kp.index} delivered commitments "
                        f"differ from its board transcript")
            contributions.append(
                _deliver(contribution, quorum, old_public,
                         new_threshold, new_num_signers, roster,
                         identities, session_id,
                         dealer_operator_ids,
                         recipient_operator_ids,
                         public_hash=public_hash))
        if fault is not None:
            excluded.append(fault)
            continue
        output = RS.run_reshare(contributions, old_public, quorum,
                                new_threshold, new_num_signers)
        return RS.ReshareOutput(
            output.public, output.key_packages,
            output.dealer_quorum, tuple(excluded), attempts,
            output.transcript_hash)


def _deliver(contribution, quorum, old_public, new_threshold,
             new_num_signers, roster, identities, session_id,
             dealer_operator_ids, recipient_operator_ids,
             public_hash=None):
    """Move one dealer's subshares to the new set over
    authenticated channels; return the contribution as delivered
    (what recipients actually received, not what the dealer
    claims to have sent)."""
    dealer_operator = dealer_operator_ids[contribution.dealer_index]
    if public_hash is None:
        public_hash = subshare_public_hash(
            contribution, quorum, old_public, new_threshold,
            new_num_signers)
    delivered = {}
    for recipient_index in range(1, new_num_signers + 1):
        recipient_operator = recipient_operator_ids[recipient_index]
        if recipient_operator == dealer_operator:
            # Continuing operator: the subshare never leaves it,
            # crosses no channel (see module limits).
            subshare = contribution.subshares[recipient_index]
            if not 1 <= subshare < F._N:
                raise A.TransportError(
                    "self-subshare is not a scalar in [1, N)")
            delivered[recipient_index] = subshare
            continue
        dealer_channel, recipient_channel = \
            A.open_authenticated_channel(
                identities[dealer_operator],
                identities[recipient_operator], roster,
                expected_peer_id=dealer_operator)
        frame = send_subshare(
            dealer_channel, session_id, contribution,
            recipient_index, dealer_operator_id=dealer_operator,
            public_hash=public_hash)
        delivered[recipient_index] = receive_subshare(
            recipient_channel, frame, session_id=session_id,
            expected_dealer_index=contribution.dealer_index,
            expected_recipient_index=recipient_index,
            expected_dealer_operator_id=dealer_operator,
            expected_recipient_operator_id=recipient_operator,
            expected_public_hash=public_hash)
    return RS.SubshareContribution(contribution.dealer_index,
                                   contribution.commitments,
                                   delivered)
