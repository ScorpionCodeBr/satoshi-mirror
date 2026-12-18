"""Authenticated broadcast bulletin board + resharing wiring.

Deterministic throwaway keys only; nothing here is, or may
become, a real oracle or transport key.
"""

import hashlib
import os
import sys
import unittest
from dataclasses import replace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "prototype"))

import auth_reshare as AR  # noqa: E402
import auth_transport as A  # noqa: E402
import bulletin_board as BB  # noqa: E402
import frost_oracle as F  # noqa: E402
import ledger as L  # noqa: E402
import reshare as RS  # noqa: E402

NOW = 1_766_000_000
SESSION = b"rotation-session-1"


def make_board(ids=(101, 102, 103), context=b"board-test"):
    identities = {i: A.Identity.generate(i, secret=50_000 + 977 * i)
                  for i in ids}
    roster = A.Roster.from_identities(context, identities)
    return BB.BulletinBoard(roster), identities, roster


class TestBoardPosts(unittest.TestCase):
    def test_post_snapshot_verifies_and_chains(self):
        board, identities, roster = make_board()
        e1 = board.post(identities[101], b"slot/a", b"alpha")
        e2 = board.post(identities[102], b"slot/a", b"beta")
        self.assertEqual((e1.seq, e2.seq), (0, 1))
        self.assertEqual(e2.prev_hash, e1.entry_hash)
        self.assertEqual(board.head_hash, e2.entry_hash)
        self.assertEqual(
            BB.verify_snapshot(roster, board.snapshot()),
            board.head_hash)
        self.assertIs(board.get(101, b"slot/a"), e1)
        self.assertIsNone(board.get(103, b"slot/a"))

    def test_identical_repost_is_idempotent(self):
        board, identities, _ = make_board()
        first = board.post(identities[101], b"s", b"payload")
        again = board.post(identities[101], b"s", b"payload")
        self.assertIs(first, again)
        self.assertEqual(len(board), 1)

    def test_equivocation_refused_with_verifiable_evidence(self):
        board, identities, roster = make_board()
        board.post(identities[101], b"s", b"one transcript")
        with self.assertRaises(BB.EquivocationError) as caught:
            board.post(identities[101], b"s", b"other transcript")
        self.assertEqual(len(board), 1)  # board unchanged
        exc = caught.exception
        self.assertTrue(BB.verify_equivocation(
            roster, exc.existing, exc.attempted))
        # Evidence does not verify under a different roster.
        _, _, other_roster = make_board(context=b"other-ceremony")
        self.assertFalse(BB.verify_equivocation(
            other_roster, exc.existing, exc.attempted))

    def test_impersonator_and_non_roster_refused(self):
        board, identities, _ = make_board()
        impostor = A.Identity.generate(101, secret=999_999)
        with self.assertRaises(BB.BoardError):
            board.post(impostor, b"s", b"x")
        outsider = A.Identity.generate(999, secret=888_888)
        with self.assertRaises(BB.BoardError):
            board.post(outsider, b"s", b"x")
        self.assertEqual(len(board), 0)

    def test_slot_and_payload_bounds(self):
        board, identities, _ = make_board()
        with self.assertRaises(BB.BoardError):
            board.post(identities[101], b"", b"x")
        with self.assertRaises(BB.BoardError):
            board.post(identities[101], b"s" * 129, b"x")
        with self.assertRaises(BB.BoardError):
            board.post(identities[101], b"s", b"x" * (64 * 1024 + 1))

    def test_entry_bytes_round_trip_and_strict_parse(self):
        board, identities, roster = make_board()
        entry = board.post(identities[102], b"slot", b"payload")
        self.assertEqual(BB.Entry.from_bytes(entry.to_bytes()),
                         entry)
        for bad in (b"", entry.to_bytes()[:-1],
                    entry.to_bytes() + b"\x00",
                    b"XXXXXXXX" + entry.to_bytes()[8:]):
            with self.assertRaises(BB.BoardError):
                BB.Entry.from_bytes(bad)
        # A tampered payload no longer verifies in a snapshot.
        forged = replace(entry, payload=b"forged!")
        with self.assertRaises(BB.BoardError):
            BB.verify_snapshot(roster, (forged,))


class TestSnapshotsAndForks(unittest.TestCase):
    def test_snapshot_rejects_gap_reorder_and_double_slot(self):
        board, identities, roster = make_board()
        board.post(identities[101], b"a", b"1")
        board.post(identities[102], b"b", b"2")
        snap = board.snapshot()
        with self.assertRaises(BB.BoardError):
            BB.verify_snapshot(roster, snap[1:])  # gap at seq 0
        with self.assertRaises(BB.BoardError):
            BB.verify_snapshot(roster, (snap[1], snap[0]))
        # Same author+slot twice, even validly chained/signed by
        # hand, is refused: write-once holds in verification,
        # not only in this board object.
        rogue = BB.BulletinBoard(roster)
        rogue.post(identities[101], b"a", b"1")
        seq, prev = 1, rogue.head_hash
        sig = A._schnorr_sign(
            identities[101]._secret, identities[101].public_point,
            BB._signed_bytes(roster, seq, 101, b"a", b"2", prev))
        double = BB.Entry(seq, 101, b"a", b"2", prev, sig)
        with self.assertRaises(BB.BoardError):
            BB.verify_snapshot(roster, rogue.snapshot() + (double,))

    def test_common_view_prefix_ok_fork_named(self):
        board, identities, roster = make_board()
        board.post(identities[101], b"a", b"1")
        short = board.snapshot()
        board.post(identities[102], b"b", b"2")
        long = board.snapshot()
        self.assertEqual(
            BB.check_common_view(roster, [short, long]),
            board.head_hash)
        # A second board over the same roster shown a different
        # first entry: both views verify alone, together fork.
        forked = BB.BulletinBoard(roster)
        forked.post(identities[101], b"a", b"different")
        BB.verify_snapshot(roster, forked.snapshot())
        with self.assertRaises(BB.ForkError) as caught:
            BB.check_common_view(roster, [long, forked.snapshot()])
        self.assertEqual(caught.exception.seq, 0)
        with self.assertRaises(BB.BoardError):
            BB.check_common_view(roster, [])


def old_key(t=3, n=5):
    return F.trusted_dealer_keygen(
        t, n, secret=424_242,
        coefficients=[111_222_333 + 17 * i for i in range(t - 1)])


def ceremony(old, dealer_ops, recipient_ops, new_t=2, new_n=4,
             deal=None, board=None, pre_post=None):
    operator_ids = sorted(set(dealer_ops.values())
                          | set(recipient_ops.values()))
    identities = {i: A.Identity.generate(i, secret=50_000 + 977 * i)
                  for i in operator_ids}
    roster = A.Roster.from_identities(
        AR.reshare_roster_context(SESSION), identities)
    if board is True:
        board = BB.BulletinBoard(roster)
    if pre_post is not None:
        pre_post(board, identities, roster)
    out = AR.run_authenticated_reshare(
        list(old.key_packages), new_t, new_n, roster=roster,
        identities=identities, session_id=SESSION,
        dealer_operator_ids=dealer_ops,
        recipient_operator_ids=recipient_ops, deal=deal,
        board=board)
    return out, board, identities, roster


class TestBoardResharing(unittest.TestCase):
    def test_rotation_over_board_preserves_key_and_attests(self):
        old = old_key()
        dealer_ops = {i: 100 + i for i in range(1, 6)}
        recipient_ops = {i: 200 + i for i in range(1, 5)}
        out, board, _, roster = ceremony(
            old, dealer_ops, recipient_ops, new_t=3, new_n=4,
            board=True)
        self.assertEqual(out.public.group_point,
                         old.public.group_point)
        # One transcript per dealing dealer, snapshot verifies,
        # and the board hash matches what recipients checked.
        self.assertEqual(len(board), 3)
        BB.verify_snapshot(roster, board.snapshot())
        for dealer_index in out.dealer_quorum:
            entry = board.get(
                dealer_ops[dealer_index],
                AR.transcript_slot(out.dealer_quorum, dealer_index))
            self.assertIsNotNone(entry)
            transcript = AR.decode_transcript(entry.payload)
            self.assertEqual(transcript["dealer_index"],
                             dealer_index)
            self.assertEqual(transcript["quorum"],
                             out.dealer_quorum)
        attestation = {"asset": "mSPY", "price_usd_cents": 72_436,
                       "confidence_bps": 5,
                       "kind": "official_close", "window_secs": 0,
                       "source": "test-source",
                       "observed_at_unix": NOW - 60,
                       "expires_at_unix": NOW + 3600}
        signed = F.sign_attestation(
            out.public, [out.key_package(i) for i in (1, 3, 4)],
            attestation)
        verified = L.verify_attestation(
            signed, old.public.group_xonly.hex(), NOW)
        self.assertEqual(verified["asset"], "mSPY")

    def test_preposted_conflicting_transcript_aborts(self):
        # Dealer 1 pre-posts a transcript for OTHER commitments
        # under its quorum slot; the ceremony's real transcript
        # then equivocates against the board and aborts with no
        # output instead of delivering against either view.
        old = old_key()
        dealer_ops = {i: 100 + i for i in range(1, 6)}
        recipient_ops = {i: 200 + i for i in range(1, 5)}
        fake = RS.generate_contribution(
            old.key_package(1), (1, 2, 3), 2, 4)
        # Same dealer/quorum/params, different polynomial.
        other = RS.generate_contribution(
            old.key_package(1), (1, 2, 3), 2, 4)
        self.assertNotEqual(fake.commitments, other.commitments)

        def pre_post(board, identities, roster):
            board.post(
                identities[dealer_ops[1]],
                AR.transcript_slot((1, 2, 3), 1),
                AR.encode_transcript(other, (1, 2, 3), old.public,
                                     2, 4))

        with self.assertRaises(BB.EquivocationError):
            ceremony(old, dealer_ops, recipient_ops, board=True,
                     pre_post=pre_post)

    def test_faulty_dealer_redeal_posts_new_quorum_slots(self):
        old = old_key()
        dealer_ops = {i: 100 + i for i in range(1, 6)}
        recipient_ops = {i: 200 + i for i in range(1, 5)}

        def deal(kp, quorum):
            contribution = RS.generate_contribution(kp, quorum, 2, 4)
            if kp.index == 1 and 1 in quorum and 4 not in quorum:
                bad = dict(contribution.subshares)
                bad[2] = bad[2] % (F._N - 2) + 1
                if bad[2] == contribution.subshares[2]:
                    bad[2] += 1
                return RS.SubshareContribution(
                    kp.index, contribution.commitments, bad)
            return contribution

        out, board, _, roster = ceremony(
            old, dealer_ops, recipient_ops, deal=deal, board=True)
        self.assertEqual(out.attempts, 2)
        self.assertEqual(out.dealer_quorum, (2, 3, 4))
        BB.verify_snapshot(roster, board.snapshot())
        # Final quorum transcripts are on the board; the faulty
        # dealer's invalid transcript was never posted.
        for dealer_index in (2, 3, 4):
            self.assertIsNotNone(board.get(
                dealer_ops[dealer_index],
                AR.transcript_slot((2, 3, 4), dealer_index)))
        self.assertIsNone(board.get(
            dealer_ops[1], AR.transcript_slot((1, 2, 3), 1)))

    def test_board_roster_mismatch_refused(self):
        old = old_key()
        dealer_ops = {i: 100 + i for i in range(1, 6)}
        recipient_ops = {i: 200 + i for i in range(1, 5)}
        _, _, other_roster = make_board(
            ids=tuple(sorted(set(dealer_ops.values())
                             | set(recipient_ops.values()))),
            context=b"someone-elses-ceremony")
        with self.assertRaises(A.TransportError):
            ceremony(old, dealer_ops, recipient_ops,
                     board=BB.BulletinBoard(other_roster))

    def test_transcript_codec_strict(self):
        old = old_key()
        contribution = RS.generate_contribution(
            old.key_package(2), (1, 2, 3), 2, 4)
        payload = AR.encode_transcript(
            contribution, (1, 2, 3), old.public, 2, 4)
        decoded = AR.decode_transcript(payload)
        self.assertEqual(decoded["commitments"],
                         contribution.commitments)
        self.assertEqual(decoded["group_point"],
                         old.public.group_point)
        for bad in (b"", payload[:-1], payload + b"\x00",
                    b"XXXXXXXX" + payload[8:]):
            with self.assertRaises(A.TransportError):
                AR.decode_transcript(bad)



class TestBoardSignatureBoundaryRegressions(unittest.TestCase):
    """2026-12-18 maintenance probe regressions."""

    def test_spoofed_public_key_cannot_poison_board(self):
        # An identity object reporting the pinned point while
        # holding another secret appended an unverifiable entry:
        # the snapshot never verified again and the genuine
        # author met EquivocationError on its own slot.
        board, identities, roster = make_board()
        impostor = A.Identity.generate(101, secret=424_242)
        object.__setattr__(impostor, "_public",
                           identities[101].public_point)
        with self.assertRaises(BB.BoardError):
            board.post(impostor, b"slot", b"forged")
        self.assertEqual(len(board), 0)
        entry = board.post(identities[101], b"slot", b"genuine")
        self.assertEqual(BB.verify_snapshot(roster, board.snapshot()),
                         entry.entry_hash)

    def test_snapshot_bytearray_slot_and_bad_ids(self):
        board, identities, roster = make_board()
        entry = board.post(identities[101], b"s", b"p")
        # bytearray slot crashed with TypeError (unhashable).
        self.assertEqual(
            BB.verify_snapshot(
                roster, [replace(entry, slot=bytearray(b"s"))]),
            entry.entry_hash)
        for bad in (replace(entry, seq=True),
                    replace(entry, author_id=True)):
            with self.assertRaises(BB.BoardError):
                BB.verify_snapshot(roster, [bad])
        data = bytearray(entry.to_bytes())
        data[16:20] = (0).to_bytes(4, "big")
        with self.assertRaises(BB.BoardError):
            BB.Entry.from_bytes(bytes(data))


class TestBoardCapsAndShapeRegressions(unittest.TestCase):
    """2026-12-18 probe: unbounded flooding (every verification
    pays per flooded entry), hand-built malformed entries
    crashing verifiers, duplicate gossip re-verified."""

    def test_malformed_entries_refused_not_crashes(self):
        board, identities, roster = make_board()
        entry = board.post(identities[101], b"s", b"one")
        self.assertFalse(BB.verify_equivocation(
            roster, replace(entry, seq=-1),
            replace(entry, payload=b"two")))
        with self.assertRaises(BB.BoardError):
            BB.verify_snapshot(roster,
                               [replace(entry, signature=5)])
        with self.assertRaises(BB.BoardError):
            BB.verify_snapshot(roster, [replace(entry, seq="0")])

    def test_entry_and_view_caps(self):
        board, identities, roster = make_board()
        old_entries, old_views = BB._MAX_ENTRIES, BB._MAX_VIEWS
        BB._MAX_ENTRIES, BB._MAX_VIEWS = 3, 2
        try:
            for k in range(3):
                board.post(identities[101],
                           f"s/{k}".encode(), b"x")
            with self.assertRaises(BB.BoardError):
                board.post(identities[101], b"s/3", b"x")
            # Idempotent retry still answers on a full board.
            self.assertIs(board.post(identities[101], b"s/0", b"x"),
                          board.snapshot()[0])
            snap = board.snapshot()
            with self.assertRaises(BB.BoardError):
                BB.verify_snapshot(roster, snap + snap[:1])
            with self.assertRaises(BB.BoardError):
                BB.check_common_view(roster, [snap] * 3)
            self.assertEqual(
                BB.check_common_view(roster, [snap, snap]),
                board.head_hash)
        finally:
            BB._MAX_ENTRIES, BB._MAX_VIEWS = old_entries, old_views

    def test_payload_cap(self):
        board, identities, _ = make_board()
        old = BB._MAX_TOTAL_PAYLOAD
        BB._MAX_TOTAL_PAYLOAD = 10
        try:
            board.post(identities[101], b"a", b"x" * 10)
            with self.assertRaises(BB.BoardError):
                board.post(identities[101], b"b", b"y")
        finally:
            BB._MAX_TOTAL_PAYLOAD = old

    def test_reshare_transcript_parameters_consistent(self):
        old = F.trusted_dealer_keygen(
            2, 4, secret=1234567, coefficients=[99991])
        c = RS.generate_contribution(
            old.key_packages[0], (1, 2), 2, 3)
        payload = AR.encode_transcript(c, (1, 2), old.public, 2, 3)
        fixed = len(AR._TRANSCRIPT_MAGIC) + 33 + 20 + 4 + 8
        one_commitment = (payload[:fixed]
                          + (1).to_bytes(4, "big")
                          + payload[fixed + 4:fixed + 4 + 33])
        zeroed = bytearray(payload)
        off = len(AR._TRANSCRIPT_MAGIC) + 33
        zeroed[off:off + 20] = b"\x00" * 20
        for bad in (one_commitment, bytes(zeroed)):
            with self.assertRaises(A.TransportError):
                AR.decode_transcript(bad)
        self.assertEqual(
            AR.decode_transcript(payload)["dealer_index"], 1)

if __name__ == "__main__":
    unittest.main()
