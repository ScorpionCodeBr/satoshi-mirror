#!/usr/bin/env python3
"""Emulated authenticated broadcast bulletin board.

Phase 2 seventh slice (ROADMAP.md "Phase 2 -- Threshold
oracle"): the common-view assumption auth_reshare.py recorded
as a limit. Dealer commitments, quorums and other public
ceremony material are only useful if every participant checks
against the SAME transcript; a dealer (or a relay) that shows
different commitments to different recipients splits the
ceremony even when every private subshare crosses an
authenticated channel. This module is the board that material
is posted to instead:

- Every entry is signed by a roster-pinned operator identity
  (auth_transport.py Roster/Identity) and binds the roster
  hash -- so the ceremony context -- its sequence number, its
  author, a slot name, the payload and the hash of the
  previous entry. The board is an append-only hash chain:
  rewriting, reordering, dropping-from-the-middle or forging
  an entry breaks verification of any snapshot containing it.
- A slot is write-once per author. Re-posting the identical
  payload is an idempotent retry and returns the original
  entry; posting a different payload under the same slot is
  equivocation -- refused, board unchanged, and the refusal
  carries both signed entries as evidence anyone can verify
  against the roster pin without trusting this process.
- Snapshots are portable (entries encode to bytes) and
  verifiable by a third party who only holds the roster:
  sequence contiguity, chain links, author pins, signatures
  and slot uniqueness are all re-checked, never trusted.
- A board (or relay) that serves different views to different
  participants cannot be prevented by signatures alone, so
  views are compared explicitly: ``check_common_view``
  verifies each snapshot and requires them to be
  prefix-compatible, naming the first diverging sequence
  number as fork evidence. Participants who gossip snapshot
  heads detect a forked board; participants who never compare
  views get no such guarantee, and the module does not claim
  otherwise.

Honest limits -- emulation, not deployment:

- In-process board: no network, no consensus, no replication,
  no timestamps or complaint deadlines. A malicious board can
  withhold entries (liveness) or fork views; withholding is
  fail-closed for a ceremony waiting on the entry, forking is
  detectable only through ``check_common_view`` on gossiped
  snapshots. Nothing here decides which fork is canonical.
- Roster trust is the operational layer, as in
  auth_transport.py: whoever builds the roster decides whose
  posts count. Python curve math is not constant-time;
  throwaway keys only.
"""

import hashlib
import itertools
import os
import sys
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import auth_transport as A  # noqa: E402

_DOMAIN = b"satoshi-mirror/bulletin-board/v1/"
_ENTRY_MAGIC = b"SMBBE001"
_MAX_SLOT = 128
_MAX_PAYLOAD = 64 * 1024
_SIG_LEN = 65
# Declared board caps (2026-12-18). One ceremony posts tens of
# small entries (an 11-dealer commit-reveal DKG: 33); without a
# ceiling one roster author could flood unbounded 64 KiB slots,
# and every snapshot verification -- which ceremonies run per
# dealer -- paid a Python Schnorr verification per flooded
# entry forever. Uncapped is not fast, it is unbounded.
_MAX_ENTRIES = 1024
_MAX_TOTAL_PAYLOAD = 8 * 1024 * 1024
_MAX_VIEWS = 64


class BoardError(A.TransportError):
    """A board post, snapshot or view comparison was refused.

    Subclasses TransportError so a ceremony integrating the
    board aborts fail-closed on board faults exactly as it
    does on transport faults: no output, no retrying around a
    fault the evidence does not name.
    """


class EquivocationError(BoardError):
    """One author signed two payloads for one slot.

    ``existing`` is the entry already on the board and
    ``attempted`` the conflicting signed entry that was
    refused; together they are self-contained evidence --
    ``verify_equivocation`` checks both signatures against
    the roster pin without trusting the board.
    """

    def __init__(self, existing, attempted):
        super().__init__(
            f"operator {existing.author_id} equivocated on slot "
            f"{existing.slot!r}: two signed payloads for one slot")
        self.existing = existing
        self.attempted = attempted


class ForkError(BoardError):
    """Two snapshots diverge: a forked board view.

    ``seq`` is the first sequence number at which the views
    disagree; ``left``/``right`` are the conflicting entries
    there. Both verify individually -- that is the point:
    the board showed different histories to different readers.
    """

    def __init__(self, seq, left, right):
        super().__init__(
            f"board views fork at seq {seq}: entries "
            f"{left.entry_hash.hex()[:16]}... and "
            f"{right.entry_hash.hex()[:16]}... both verify")
        self.seq = seq
        self.left = left
        self.right = right


def _genesis_hash(roster):
    return hashlib.sha256(
        _DOMAIN + b"genesis" + roster.hash).digest()


def _check_slot(slot):
    if not isinstance(slot, (bytes, bytearray)) \
            or not 1 <= len(slot) <= _MAX_SLOT:
        raise BoardError(
            f"slot must be 1..{_MAX_SLOT} bytes")
    return bytes(slot)


def _check_payload(payload):
    if not isinstance(payload, (bytes, bytearray)) \
            or len(payload) > _MAX_PAYLOAD:
        raise BoardError(
            f"payload must be at most {_MAX_PAYLOAD} bytes")
    return bytes(payload)


def _signed_bytes(roster, seq, author_id, slot, payload, prev_hash):
    return (_DOMAIN + b"entry" + roster.hash
            + seq.to_bytes(8, "big") + A._u32(author_id)
            + A._lp(slot) + A._lp(payload) + prev_hash)


@dataclass(frozen=True)
class Entry:
    """One signed board entry. ``entry_hash`` chains the next
    entry to this one; it is derived, never stored or trusted
    from the wire."""

    seq: int
    author_id: int
    slot: bytes
    payload: bytes
    prev_hash: bytes
    signature: bytes

    @property
    def entry_hash(self):
        digest = hashlib.sha256()
        digest.update(_DOMAIN + b"entry-hash")
        digest.update(self.seq.to_bytes(8, "big"))
        digest.update(A._u32(self.author_id))
        digest.update(A._lp(self.slot))
        digest.update(A._lp(self.payload))
        digest.update(self.prev_hash)
        digest.update(self.signature)
        return digest.digest()

    def to_bytes(self):
        return (_ENTRY_MAGIC + self.seq.to_bytes(8, "big")
                + A._u32(self.author_id) + A._lp(self.slot)
                + A._lp(self.payload) + self.prev_hash
                + self.signature)

    @classmethod
    def from_bytes(cls, data):
        """Strict parse: exact length, bounded slot/payload,
        32-byte prev hash, 65-byte signature. A malformed
        encoding is refused, never partially accepted."""
        if not isinstance(data, (bytes, bytearray)):
            raise BoardError("entry encoding must be bytes")
        data = bytes(data)
        header = len(_ENTRY_MAGIC) + 8 + 4
        if len(data) < header + 4 + 4 + 32 + _SIG_LEN \
                or data[:len(_ENTRY_MAGIC)] != _ENTRY_MAGIC:
            raise BoardError("malformed entry encoding")
        offset = len(_ENTRY_MAGIC)
        seq = int.from_bytes(data[offset:offset + 8], "big")
        offset += 8
        author_id = int.from_bytes(data[offset:offset + 4], "big")
        offset += 4
        slot_len = int.from_bytes(data[offset:offset + 4], "big")
        offset += 4
        if not 1 <= slot_len <= _MAX_SLOT \
                or len(data) < offset + slot_len + 4:
            raise BoardError("malformed entry slot")
        slot = data[offset:offset + slot_len]
        offset += slot_len
        payload_len = int.from_bytes(
            data[offset:offset + 4], "big")
        offset += 4
        if payload_len > _MAX_PAYLOAD \
                or len(data) != offset + payload_len + 32 + _SIG_LEN:
            raise BoardError("malformed entry payload length")
        payload = data[offset:offset + payload_len]
        offset += payload_len
        prev_hash = data[offset:offset + 32]
        offset += 32
        signature = data[offset:offset + _SIG_LEN]
        try:
            A._check_id(author_id, "entry author id")
        except A.TransportError as exc:
            raise BoardError(str(exc)) from exc
        return cls(seq, author_id, slot, payload, prev_hash,
                   signature)


def _check_entry_shape(entry):
    """BoardError unless every field is wire-shaped. Hand-built
    entries reach verification directly (snapshots, equivocation
    evidence): a negative seq or an int signature used to crash
    the verifier with OverflowError/TypeError instead of a
    refusal."""
    if not isinstance(entry, Entry) \
            or not isinstance(entry.seq, int) \
            or isinstance(entry.seq, bool) \
            or not 0 <= entry.seq < 2 ** 64 \
            or not isinstance(entry.author_id, int) \
            or isinstance(entry.author_id, bool) \
            or not 1 <= entry.author_id <= 0xFFFFFFFF \
            or not isinstance(entry.prev_hash, (bytes, bytearray)) \
            or len(entry.prev_hash) != 32 \
            or not isinstance(entry.signature, (bytes, bytearray)) \
            or len(entry.signature) != _SIG_LEN:
        raise BoardError("malformed board entry")
    _check_slot(entry.slot)
    _check_payload(entry.payload)
    return entry


def _verify_entry_signature(roster, entry):
    if entry.author_id not in roster:
        return False
    return A._schnorr_verify(
        roster.pin(entry.author_id),
        _signed_bytes(roster, entry.seq, entry.author_id,
                      entry.slot, entry.payload,
                      entry.prev_hash),
        entry.signature)


def verify_equivocation(roster, first, second):
    """True iff both entries are validly signed by the same
    roster-pinned author for the same slot with different
    payloads -- evidence that stands without the board."""
    try:
        _check_entry_shape(first)
        _check_entry_shape(second)
    except BoardError:
        return False
    return (first.author_id == second.author_id
            and first.slot == second.slot
            and first.payload != second.payload
            and _verify_entry_signature(roster, first)
            and _verify_entry_signature(roster, second))


def verify_snapshot(roster, entries):
    """Verify a snapshot against the roster alone; return its
    head hash (the genesis hash for an empty snapshot).

    Re-checks everything: contiguous sequence from 0, hash
    chain from genesis, author in roster, signature valid,
    no author equivocating on a slot inside the snapshot.
    """
    # Cap before any signature work, and never materialise an
    # unbounded iterable to count it.
    entries = tuple(itertools.islice(entries, _MAX_ENTRIES + 1))
    if len(entries) > _MAX_ENTRIES:
        raise BoardError(
            f"snapshot holds more than {_MAX_ENTRIES} entries")
    if sum(len(e.payload) for e in entries
           if isinstance(e, Entry)
           and isinstance(e.payload, (bytes, bytearray))) \
            > _MAX_TOTAL_PAYLOAD:
        raise BoardError("snapshot payloads exceed the board cap")
    prev_hash = _genesis_hash(roster)
    slots = {}
    for expected_seq, entry in enumerate(entries):
        _check_entry_shape(entry)
        slot = bytes(entry.slot)
        if entry.seq != expected_seq:
            raise BoardError(
                f"snapshot sequence gap: expected "
                f"{expected_seq}, found {entry.seq}")
        if entry.prev_hash != prev_hash:
            raise BoardError(
                f"snapshot chain broken at seq {entry.seq}")
        if entry.author_id not in roster:
            raise BoardError(
                f"snapshot author {entry.author_id} is not in "
                f"the roster")
        if not _verify_entry_signature(roster, entry):
            raise BoardError(
                f"snapshot entry {entry.seq} signature does "
                f"not verify against its roster pin")
        key = (entry.author_id, slot)
        if key in slots:
            raise BoardError(
                f"snapshot author {entry.author_id} posted "
                f"slot {entry.slot!r} twice")
        slots[key] = entry
        prev_hash = entry.entry_hash
    return prev_hash


def check_common_view(roster, snapshots):
    """Require every snapshot to verify and all to be
    prefix-compatible views of one history; return the head
    hash of the longest. Divergence raises ForkError naming
    the first conflicting sequence number -- the detection a
    forked board cannot talk its way out of, provided
    participants actually gossip and compare views."""
    snapshots = [tuple(itertools.islice(s, _MAX_ENTRIES + 1))
                 for s in itertools.islice(snapshots,
                                           _MAX_VIEWS + 1)]
    if not snapshots:
        raise BoardError("no snapshots to compare")
    if len(snapshots) > _MAX_VIEWS:
        raise BoardError(f"more than {_MAX_VIEWS} views to compare")
    # Gossip mostly delivers the SAME view many times. Identical
    # entry-hash chains are verified once (the hash binds every
    # field and the signature, the same assumption the chain
    # itself rests on); 32 copies of a 40-entry view used to pay
    # 1,280 Schnorr verifications. Malformed entries skip the
    # cache and are refused by verify_snapshot itself.
    verified = {}
    heads = []
    hashes = []
    for snapshot in snapshots:
        try:
            key = tuple(_check_entry_shape(e).entry_hash
                        for e in snapshot)
        except BoardError:
            key = None
        if key is not None and key in verified:
            heads.append(verified[key])
        else:
            head = verify_snapshot(roster, snapshot)
            if key is not None:
                verified[key] = head
            heads.append(head)
        hashes.append(key if key is not None else tuple(
            e.entry_hash for e in snapshot))
    longest = max(range(len(snapshots)),
                  key=lambda i: len(snapshots[i]))
    for i, snapshot in enumerate(snapshots):
        for seq, entry in enumerate(snapshot):
            if hashes[i][seq] != hashes[longest][seq]:
                raise ForkError(seq, snapshots[longest][seq],
                                entry)
    return heads[longest]


class BulletinBoard:
    """Append-only board for one roster (one ceremony context,
    since the roster hash binds it). Posts are signed by the
    author's pinned identity; the board itself holds no key
    and cannot forge, rewrite or reorder entries -- it can
    only withhold or fork, both handled in the module limits.
    """

    def __init__(self, roster):
        self.roster = roster
        self._entries = []
        self._slots = {}
        self._payload_bytes = 0

    def __len__(self):
        return len(self._entries)

    @property
    def head_hash(self):
        if not self._entries:
            return _genesis_hash(self.roster)
        return self._entries[-1].entry_hash

    def snapshot(self):
        return tuple(self._entries)

    def get(self, author_id, slot):
        """The entry for (author, slot), or None."""
        return self._slots.get((author_id, _check_slot(slot)))

    def post(self, identity, slot, payload):
        """Append a signed entry, or refuse.

        The identity must match its roster pin (an impersonator
        holding an unpinned key for a roster id is refused
        before signing). Identical re-post returns the
        original entry; a different payload for the same slot
        raises EquivocationError and leaves the board
        unchanged.
        """
        slot = _check_slot(slot)
        payload = _check_payload(payload)
        author_id = identity.participant_id
        if author_id not in self.roster \
                or identity.public_bytes \
                != self.roster.pin_bytes(author_id):
            raise BoardError(
                f"identity for operator {author_id} does not "
                f"match its roster pin")
        seq = len(self._entries)
        prev_hash = self.head_hash
        signature = A._schnorr_sign(
            identity._secret, identity.public_point,
            _signed_bytes(self.roster, seq, author_id, slot,
                          payload, prev_hash))
        entry = Entry(seq, author_id, slot, payload, prev_hash,
                      signature)
        # Never trust the identity object's claimed public key:
        # an object that reports the pinned point while holding
        # another secret must not append an entry no snapshot
        # can verify (that would burn the slot and poison the
        # chain for the genuine author). The signature itself,
        # checked against the roster pin, is the boundary.
        if not _verify_entry_signature(self.roster, entry):
            raise BoardError(
                f"post by operator {author_id} does not verify "
                f"against its roster pin; board unchanged")
        existing = self._slots.get((author_id, slot))
        if existing is not None:
            if existing.payload == payload:
                return existing
            raise EquivocationError(existing, entry)
        # Caps after the idempotent-repost path: a full board
        # still answers retries, it just grows no further.
        if len(self._entries) >= _MAX_ENTRIES \
                or self._payload_bytes + len(payload) \
                > _MAX_TOTAL_PAYLOAD:
            raise BoardError(
                "board is at its declared entry/payload cap; "
                "one ceremony never legitimately fills it")
        self._entries.append(entry)
        self._slots[(author_id, slot)] = entry
        self._payload_bytes += len(payload)
        return entry
