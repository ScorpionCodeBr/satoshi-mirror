"""DKG transcripts on the authenticated bulletin board.

Deterministic throwaway identity secrets and DKG polynomials only;
nothing here is, or may become, a real oracle or transport key.
"""

import hashlib
import os
import sys
import unittest
from dataclasses import replace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "prototype"))

import auth_transport as A  # noqa: E402
import bulletin_board as BB  # noqa: E402
import chilldkg as D  # noqa: E402
import dkg_board as DB  # noqa: E402
import frost_oracle as F  # noqa: E402
import ledger as L  # noqa: E402

NOW = 1_766_000_000
SESSION = b"dkg-board-session-1"
T, N = 3, 5


def make_ceremony():
    identities = {i: A.Identity.generate(i, secret=50_000 + 977 * i)
                  for i in range(1, N + 1)}
    roster = A.Roster.from_identities(
        A.dkg_roster_context(SESSION), identities)
    contributions = [D.generate_contribution(
        d, T, N, polynomial=[10_000 * d + 100 * j + 7
                             for j in range(T)])
        for d in range(1, N + 1)]
    return identities, roster, contributions


def run(board, identities, roster, contributions):
    return DB.run_board_dkg(
        roster, identities, SESSION, board, T, N,
        contributions=contributions)


class TestBoardCeremony(unittest.TestCase):
    def test_ceremony_over_board_signs_and_attests(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        out = run(board, identities, roster, contributions)
        self.assertEqual(out.qualified_dealers,
                         tuple(range(1, N + 1)))
        self.assertEqual(out.disqualified, ())
        # One transcript per dealer, posted before delivery,
        # snapshot verifies from the roster alone, and the
        # board-derived hash is what recipients checked.
        self.assertEqual(len(board), N)
        BB.verify_snapshot(roster, board.snapshot())
        for contribution in contributions:
            entry = board.get(
                contribution.dealer_index,
                DB.transcript_slot(contribution.dealer_index))
            self.assertIsNotNone(entry)
            transcript = DB.decode_transcript(entry.payload)
            self.assertEqual(transcript["commitments"],
                             contribution.commitments)
            self.assertEqual(transcript["pop_commitment"],
                             contribution.pop_commitment)
            self.assertEqual(transcript["pop_response"],
                             contribution.pop_response)
            self.assertEqual(
                DB.board_public_hash(
                    board,
                    dealer_index=contribution.dealer_index,
                    threshold=T, num_signers=N),
                A.contribution_public_hash(contribution))
        attestation = {"asset": "mSPY", "price_usd_cents": 72_436,
                       "confidence_bps": 5,
                       "kind": "official_close", "window_secs": 0,
                       "source": "test-source",
                       "observed_at_unix": NOW - 60,
                       "expires_at_unix": NOW + 3600}
        signed = F.sign_attestation(
            out.public, [out.key_package(i) for i in (1, 3, 5)],
            attestation)
        verified = L.verify_attestation(
            signed, out.public.group_xonly.hex(), NOW)
        self.assertEqual(verified["asset"], "mSPY")

    def test_identical_prepost_is_idempotent_retry(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        board.post(identities[2], DB.transcript_slot(2),
                   DB.encode_transcript(contributions[1], T, N))
        out = run(board, identities, roster, contributions)
        self.assertEqual(out.qualified_dealers,
                         tuple(range(1, N + 1)))
        self.assertEqual(len(board), N)

    def test_preposted_conflicting_transcript_aborts(self):
        # Dealer 1 pre-posts a transcript for OTHER commitments
        # under its slot; the ceremony's real transcript then
        # equivocates against the board and aborts with no
        # output instead of delivering against either view.
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        other = D.generate_contribution(
            1, T, N, polynomial=[77_001, 77_101, 77_201])
        board.post(identities[1], DB.transcript_slot(1),
                   DB.encode_transcript(other, T, N))
        with self.assertRaises(BB.EquivocationError) as caught:
            run(board, identities, roster, contributions)
        self.assertTrue(BB.verify_equivocation(
            roster, caught.exception.existing,
            caught.exception.attempted))

    def test_bad_pop_dealer_disqualified_not_aborted(self):
        identities, roster, contributions = make_ceremony()
        bad = replace(
            contributions[0],
            pop_response=(contributions[0].pop_response + 1)
            % F._N)
        contributions[0] = bad
        board = BB.BulletinBoard(roster)
        out = run(board, identities, roster, contributions)
        self.assertEqual(out.qualified_dealers, (2, 3, 4, 5))
        self.assertEqual(out.disqualified[0][0], 1)
        self.assertIn("proof of possession",
                      out.disqualified[0][1])
        # The faulty transcript is still on the board: the
        # disqualification is auditable against what was posted.
        self.assertEqual(len(board), N)

    def test_bad_share_dealer_disqualified_not_aborted(self):
        identities, roster, contributions = make_ceremony()
        shares = dict(contributions[1].shares)
        shares[3] = shares[3] % (F._N - 2) + 1
        if shares[3] == contributions[1].shares[3]:
            shares[3] += 1
        contributions[1] = replace(contributions[1],
                                   shares=shares)
        board = BB.BulletinBoard(roster)
        out = run(board, identities, roster, contributions)
        self.assertEqual(out.qualified_dealers, (1, 3, 4, 5))
        self.assertEqual(out.disqualified[0][0], 2)
        self.assertEqual(len(board), N)

    def test_malformed_shape_aborts_before_any_post(self):
        identities, roster, contributions = make_ceremony()
        contributions[2] = replace(
            contributions[2],
            commitments=contributions[2].commitments[:T - 1])
        board = BB.BulletinBoard(roster)
        with self.assertRaises(A.TransportError):
            run(board, identities, roster, contributions)
        self.assertEqual(len(board), 0)

    def test_duplicate_contributions_refused_before_posting(self):
        identities, roster, contributions = make_ceremony()
        contributions[4] = contributions[0]
        board = BB.BulletinBoard(roster)
        with self.assertRaises(A.TransportError):
            run(board, identities, roster, contributions)
        self.assertEqual(len(board), 0)

    def test_board_roster_mismatch_refused(self):
        identities, roster, contributions = make_ceremony()
        other_roster = A.Roster.from_identities(
            b"someone-elses-ceremony", identities)
        board = BB.BulletinBoard(other_roster)
        with self.assertRaises(A.TransportError):
            run(board, identities, roster, contributions)
        self.assertEqual(len(board), 0)

    def test_unpinned_identity_refused_before_posting(self):
        identities, roster, contributions = make_ceremony()
        identities[4] = A.Identity.generate(4, secret=555_555)
        board = BB.BulletinBoard(roster)
        with self.assertRaises(A.TransportError):
            run(board, identities, roster, contributions)
        self.assertEqual(len(board), 0)


class TestExpectedPublicHashes(unittest.TestCase):
    def test_wrong_expected_hash_aborts_delivery(self):
        identities, roster, contributions = make_ceremony()
        hashes = {c.dealer_index:
                  A.contribution_public_hash(c)
                  for c in contributions}
        hashes[2] = hashlib.sha256(b"other transcript").digest()
        with self.assertRaises(A.TransportError):
            A.run_authenticated_dkg(
                roster, identities, SESSION, T, N,
                contributions=contributions,
                expected_public_hashes=hashes)

    def test_incomplete_expected_hashes_refused(self):
        identities, roster, contributions = make_ceremony()
        hashes = {c.dealer_index:
                  A.contribution_public_hash(c)
                  for c in contributions}
        del hashes[5]
        with self.assertRaises(A.TransportError):
            A.run_authenticated_dkg(
                roster, identities, SESSION, T, N,
                contributions=contributions,
                expected_public_hashes=hashes)


class TestTranscriptCodec(unittest.TestCase):
    def test_round_trip_and_strict_parse(self):
        _, _, contributions = make_ceremony()
        payload = DB.encode_transcript(contributions[0], T, N)
        decoded = DB.decode_transcript(payload)
        self.assertEqual(decoded["threshold"], T)
        self.assertEqual(decoded["num_signers"], N)
        self.assertEqual(decoded["dealer_index"], 1)
        self.assertEqual(decoded["commitments"],
                         contributions[0].commitments)
        for bad in (b"", payload[:-1], payload + b"\x00",
                    b"XXXXXXXX" + payload[8:]):
            with self.assertRaises(A.TransportError):
                DB.decode_transcript(bad)

    def test_out_of_range_pop_response_refused_both_ways(self):
        _, _, contributions = make_ceremony()
        bad = replace(contributions[0], pop_response=F._N)
        with self.assertRaises(A.TransportError):
            DB.encode_transcript(bad, T, N)
        payload = bytearray(
            DB.encode_transcript(contributions[0], T, N))
        payload[-32:] = F._N.to_bytes(32, "big")
        with self.assertRaises(A.TransportError):
            DB.decode_transcript(bytes(payload))

    def test_board_hash_missing_entry_refused(self):
        identities, roster, _ = make_ceremony()
        board = BB.BulletinBoard(roster)
        with self.assertRaises(A.TransportError):
            DB.board_public_hash(board, dealer_index=1,
                                 threshold=T, num_signers=N)


SALTS = {d: bytes([d]) * 32 for d in range(1, N + 1)}


def run_cr(board, identities, roster, contributions, salts=SALTS):
    return DB.run_commit_reveal_dkg(
        roster, identities, SESSION, board, T, N,
        contributions=contributions, salts=salts)


class TestCommitReveal(unittest.TestCase):
    def test_ceremony_commits_before_any_reveal(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        out = run_cr(board, identities, roster, contributions)
        self.assertEqual(out.qualified_dealers,
                         tuple(range(1, N + 1)))
        self.assertEqual(out.disqualified, ())
        # Commitment + transcript + opening per dealer, and
        # every commitment precedes every reveal on the board:
        # no transcript was visible while anyone could still
        # choose a polynomial.
        self.assertEqual(len(board), 3 * N)
        BB.verify_snapshot(roster, board.snapshot())
        self.assertTrue(DB.verify_commit_reveal(board, T, N))
        commit_seqs = [board.get(d, DB.commitment_slot(d)).seq
                       for d in range(1, N + 1)]
        reveal_seqs = [board.get(d, DB.transcript_slot(d)).seq
                       for d in range(1, N + 1)]
        self.assertLess(max(commit_seqs), min(reveal_seqs))
        signed = F.sign_attestation(
            out.public, [out.key_package(i) for i in (2, 3, 4)],
            {"asset": "mSPY", "price_usd_cents": 72_436,
             "confidence_bps": 5, "kind": "official_close",
             "window_secs": 0, "source": "test-source",
             "observed_at_unix": NOW - 60,
             "expires_at_unix": NOW + 3600})
        verified = L.verify_attestation(
            signed, out.public.group_xonly.hex(), NOW)
        self.assertEqual(verified["asset"], "mSPY")

    def test_commitment_hides_transcript(self):
        _, roster, contributions = make_ceremony()
        payload = DB.encode_commitment(
            roster, contributions[0], T, N, SALTS[1])
        transcript = DB.encode_transcript(contributions[0], T, N)
        # No commitment point bytes leak, and the same
        # transcript under another salt is unlinkable.
        self.assertNotIn(transcript[24:57], payload)
        other = DB.encode_commitment(
            roster, contributions[0], T, N, bytes([9]) * 32)
        self.assertNotEqual(
            DB.decode_commitment(payload)["digest"],
            DB.decode_commitment(other)["digest"])
        decoded = DB.decode_commitment(payload)
        self.assertEqual(decoded["dealer_index"], 1)
        for bad in (b"", payload[:-1], payload + b"\x00",
                    b"XXXXXXXX" + payload[8:]):
            with self.assertRaises(A.TransportError):
                DB.decode_commitment(bad)
        with self.assertRaises(A.TransportError):
            DB.encode_commitment(roster, contributions[0], T, N,
                                 b"short salt")
        opening = DB.encode_opening(1, SALTS[1])
        self.assertEqual(DB.decode_opening(opening),
                         {"dealer_index": 1, "salt": SALTS[1]})
        with self.assertRaises(A.TransportError):
            DB.decode_opening(opening + b"\x00")

    def test_reveal_refused_until_everyone_committed(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        for dealer in range(1, N):
            DB.post_commitment(board, identities[dealer],
                               contributions[dealer - 1], T, N,
                               SALTS[dealer])
        self.assertEqual(DB.missing_commitments(board, T, N),
                         (N,))
        with self.assertRaises(A.TransportError):
            DB.post_reveal(board, identities[1], contributions[0],
                           T, N, SALTS[1])
        # Nothing was revealed early.
        self.assertEqual(len(board), N - 1)
        self.assertIsNone(
            board.get(1, DB.transcript_slot(1)))

    def test_adapted_reveal_does_not_open_commitment(self):
        # Dealer 1 commits, sees the phase barrier close, then
        # tries to reveal a DIFFERENT polynomial chosen after
        # the fact: refused before anything is posted.
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        for dealer in range(1, N + 1):
            DB.post_commitment(board, identities[dealer],
                               contributions[dealer - 1], T, N,
                               SALTS[dealer])
        adapted = D.generate_contribution(
            1, T, N, polynomial=[88_001, 88_101, 88_201])
        with self.assertRaises(A.TransportError):
            DB.post_reveal(board, identities[1], adapted, T, N,
                           SALTS[1])
        with self.assertRaises(A.TransportError):
            DB.post_reveal(board, identities[1], contributions[0],
                           T, N, bytes([7]) * 32)
        self.assertEqual(len(board), N)
        # The honest reveal still works afterwards.
        DB.post_reveal(board, identities[1], contributions[0],
                       T, N, SALTS[1])
        self.assertIsNotNone(board.get(1, DB.transcript_slot(1)))

    def test_commitment_after_reveal_refused(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        for dealer in range(1, N + 1):
            DB.post_commitment(board, identities[dealer],
                               contributions[dealer - 1], T, N,
                               SALTS[dealer])
        DB.post_reveal(board, identities[1], contributions[0],
                       T, N, SALTS[1])
        late = D.generate_contribution(
            2, T, N, polynomial=[99_001, 99_101, 99_201])
        with self.assertRaises(A.TransportError):
            DB.post_commitment(board, identities[2], late, T, N,
                               bytes([8]) * 32)

    def test_early_transcript_aborts_ceremony(self):
        # A transcript already on the board before phase 1
        # means the rushing window was opened; abort before
        # posting any commitment.
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        board.post(identities[3], DB.transcript_slot(3),
                   DB.encode_transcript(contributions[2], T, N))
        with self.assertRaises(A.TransportError):
            run_cr(board, identities, roster, contributions)
        self.assertEqual(len(board), 1)

    def test_conflicting_preposted_commitment_is_equivocation(
            self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        other = D.generate_contribution(
            1, T, N, polynomial=[66_001, 66_101, 66_201])
        DB.post_commitment(board, identities[1], other, T, N,
                           SALTS[1])
        with self.assertRaises(BB.EquivocationError) as caught:
            run_cr(board, identities, roster, contributions)
        self.assertTrue(BB.verify_equivocation(
            roster, caught.exception.existing,
            caught.exception.attempted))

    def test_identical_preposted_commitment_is_retry(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        DB.post_commitment(board, identities[2], contributions[1],
                           T, N, SALTS[2])
        out = run_cr(board, identities, roster, contributions)
        self.assertEqual(out.qualified_dealers,
                         tuple(range(1, N + 1)))
        self.assertEqual(len(board), 3 * N)

    def test_bad_pop_still_disqualified_not_aborted(self):
        identities, roster, contributions = make_ceremony()
        contributions[0] = replace(
            contributions[0],
            pop_response=(contributions[0].pop_response + 1)
            % F._N)
        board = BB.BulletinBoard(roster)
        out = run_cr(board, identities, roster, contributions)
        self.assertEqual(out.qualified_dealers, (2, 3, 4, 5))
        self.assertEqual(out.disqualified[0][0], 1)
        self.assertTrue(DB.verify_commit_reveal(board, T, N))

    def test_verify_names_unrevealed_dealer(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        for dealer in range(1, N + 1):
            DB.post_commitment(board, identities[dealer],
                               contributions[dealer - 1], T, N,
                               SALTS[dealer])
        for dealer in range(1, N):
            DB.post_reveal(board, identities[dealer],
                           contributions[dealer - 1], T, N,
                           SALTS[dealer])
        with self.assertRaises(A.TransportError) as caught:
            DB.verify_commit_reveal(board, T, N)
        self.assertIn(str(N), str(caught.exception))

    def test_salts_must_cover_each_dealer(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        with self.assertRaises(A.TransportError):
            run_cr(board, identities, roster, contributions,
                   salts={1: SALTS[1]})
        self.assertEqual(len(board), 0)


class TestDeadlinesIdentifiableAbort(unittest.TestCase):
    POLICY = DB.DeadlinePolicy(commit_by=10, reveal_by=20)

    def committed_board(self, dealers=range(1, N + 1)):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        for dealer in dealers:
            DB.post_commitment(
                board, identities[dealer],
                contributions[dealer - 1], T, N, SALTS[dealer],
                policy=self.POLICY, now=dealer)
        return identities, roster, contributions, board

    def test_policy_validation(self):
        for bad in ((10, 10), (20, 10), (-1, 10), (True, 10),
                    (10, "20")):
            with self.assertRaises(A.TransportError):
                DB.DeadlinePolicy(*bad)
        identities, roster, contributions, board = \
            self.committed_board()
        with self.assertRaises(A.TransportError):
            DB.post_commitment(board, identities[1],
                               contributions[0], T, N, SALTS[1],
                               policy=self.POLICY)  # no tick
        with self.assertRaises(A.TransportError):
            DB.abort_report(board, T, N, None, None)

    def test_missing_committer_pending_then_culprit(self):
        _i, _r, _c, board = self.committed_board(
            dealers=(1, 2, 3, 4))
        early = DB.abort_report(board, T, N, self.POLICY, 10)
        self.assertEqual(early["status"], "in_progress")
        self.assertEqual(early["culprits"], ())
        self.assertEqual(early["missing_commitments"], (5,))
        # Even past the reveal deadline, only the missing
        # committer is blamed: the barrier kept reveals closed.
        late = DB.abort_report(board, T, N, self.POLICY, 99)
        self.assertEqual(late["status"], "aborted")
        self.assertEqual(late["phase"], "commit")
        self.assertEqual(late["culprits"], (5,))
        self.assertEqual(late["missing_reveals"], ())
        with self.assertRaises(DB.IdentifiableAbort) as caught:
            DB.require_not_aborted(board, T, N, self.POLICY, 11)
        self.assertEqual(caught.exception.culprits, (5,))
        self.assertEqual(caught.exception.deadline, 10)

    def test_late_commit_refused_identical_retry_allowed(self):
        identities, roster, contributions, board = \
            self.committed_board(dealers=(1, 2, 3, 4))
        with self.assertRaises(DB.IdentifiableAbort) as caught:
            DB.post_commitment(board, identities[5],
                               contributions[4], T, N, SALTS[5],
                               policy=self.POLICY, now=11)
        self.assertEqual(caught.exception.culprits, (5,))
        self.assertIsNone(board.get(5, DB.commitment_slot(5)))
        # Identical re-post of an on-time commitment is a
        # retry, not a late commit.
        entry = DB.post_commitment(
            board, identities[1], contributions[0], T, N,
            SALTS[1], policy=self.POLICY, now=99)
        self.assertEqual(entry.author_id, 1)

    def test_non_revealer_pending_then_culprit(self):
        identities, _r, contributions, board = \
            self.committed_board()
        for dealer in range(1, N):
            DB.post_reveal(board, identities[dealer],
                           contributions[dealer - 1], T, N,
                           SALTS[dealer], policy=self.POLICY,
                           now=15)
        early = DB.abort_report(board, T, N, self.POLICY, 20)
        self.assertEqual(early["status"], "in_progress")
        self.assertEqual(early["missing_reveals"], (5,))
        late = DB.abort_report(board, T, N, self.POLICY, 21)
        self.assertEqual((late["status"], late["phase"],
                          late["culprits"]),
                         ("aborted", "reveal", (5,)))
        with self.assertRaises(DB.IdentifiableAbort):
            DB.post_reveal(board, identities[5],
                           contributions[4], T, N, SALTS[5],
                           policy=self.POLICY, now=21)
        self.assertIsNone(board.get(5, DB.transcript_slot(5)))
        # Identical reveal already on board retries fine late.
        DB.post_reveal(board, identities[1], contributions[0],
                       T, N, SALTS[1], policy=self.POLICY, now=99)

    def test_faulty_reveal_culprit_without_deadline(self):
        identities, _r, contributions, board = \
            self.committed_board()
        # Dealer 2 bypasses post_reveal and posts a transcript
        # its commitment does not open, with a signed opening.
        other = D.generate_contribution(
            2, T, N, polynomial=[55_001, 55_101, 55_201])
        board.post(identities[2], DB.transcript_slot(2),
                   DB.encode_transcript(other, T, N))
        board.post(identities[2], DB.opening_slot(2),
                   DB.encode_opening(2, SALTS[2]))
        report = DB.abort_report(board, T, N, self.POLICY, 12)
        self.assertEqual(report["status"], "aborted")
        self.assertEqual(report["faulty_reveals"], (2,))
        self.assertEqual(report["culprits"], (2,))

    def test_reveal_after_commit_deadline_blames_missing(self):
        identities, _r, contributions, board = \
            self.committed_board(dealers=(1, 2, 3, 4))
        with self.assertRaises(DB.IdentifiableAbort) as caught:
            DB.post_reveal(board, identities[1],
                           contributions[0], T, N, SALTS[1],
                           policy=self.POLICY, now=11)
        self.assertEqual(caught.exception.phase, "commit")
        self.assertEqual(caught.exception.culprits, (5,))

    def test_full_ceremony_under_deadlines(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        ticks = iter([1, 2, 3, 4, 5, 11, 12, 13, 14, 15, 16])
        out = DB.run_commit_reveal_dkg(
            roster, identities, SESSION, board, T, N,
            contributions=contributions, salts=SALTS,
            deadline_policy=self.POLICY,
            clock=lambda: next(ticks))
        self.assertEqual(out.qualified_dealers,
                         tuple(range(1, N + 1)))
        report = DB.abort_report(board, T, N, self.POLICY, 99)
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["culprits"], ())

    def test_ceremony_clock_late_reveal_aborts_named(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        ticks = iter([1, 2, 3, 4, 5, 11, 12, 13, 14, 21])
        with self.assertRaises(DB.IdentifiableAbort) as caught:
            DB.run_commit_reveal_dkg(
                roster, identities, SESSION, board, T, N,
                contributions=contributions, salts=SALTS,
                deadline_policy=self.POLICY,
                clock=lambda: next(ticks))
        self.assertEqual(caught.exception.culprits, (5,))
        report = DB.abort_report(board, T, N, self.POLICY, 21)
        self.assertEqual(report["culprits"], (5,))

    def test_ceremony_clock_backwards_refused(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        ticks = iter([5, 4])
        with self.assertRaises(A.TransportError):
            DB.run_commit_reveal_dkg(
                roster, identities, SESSION, board, T, N,
                contributions=contributions, salts=SALTS,
                deadline_policy=self.POLICY,
                clock=lambda: next(ticks))
        with self.assertRaises(A.TransportError):
            DB.run_commit_reveal_dkg(
                roster, identities, SESSION, board, T, N,
                contributions=contributions, salts=SALTS,
                clock=lambda: 0)



class TestBarrierAndShapeRegressions(unittest.TestCase):
    """2026-12-18 maintenance probe regressions."""

    def committed(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        for dealer in range(1, N + 1):
            DB.post_commitment(board, identities[dealer],
                               contributions[dealer - 1], T, N,
                               SALTS[dealer])
        return identities, roster, contributions, board

    def test_reveals_before_commitments_never_verify(self):
        # Direct posts put every transcript/opening at seq 0..9
        # and the commitments after; verify_commit_reveal said
        # True and abort_report said "complete" -- a fully rushed
        # ceremony certified as commit-then-reveal.
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        for dealer in range(1, N + 1):
            board.post(identities[dealer],
                       DB.transcript_slot(dealer),
                       DB.encode_transcript(
                           contributions[dealer - 1], T, N))
            board.post(identities[dealer], DB.opening_slot(dealer),
                       DB.encode_opening(dealer, SALTS[dealer]))
        for dealer in range(1, N + 1):
            board.post(identities[dealer],
                       DB.commitment_slot(dealer),
                       DB.encode_commitment(
                           roster, contributions[dealer - 1], T, N,
                           SALTS[dealer]))
        with self.assertRaises(A.TransportError):
            DB.verify_commit_reveal(board, T, N)
        report = DB.abort_report(board, T, N,
                                 DB.DeadlinePolicy(10, 20), 15)
        self.assertEqual(report["status"], "aborted")
        self.assertEqual(report["culprits"], tuple(range(1, N + 1)))

    def test_transcript_under_any_slot_closes_commitment_phase(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        board.post(identities[1], b"notes",
                   DB.encode_transcript(contributions[0], T, N))
        with self.assertRaises(A.TransportError):
            DB.post_commitment(board, identities[2],
                               contributions[1], T, N, SALTS[2])

    def test_malformed_commitment_names_its_dealer(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        board.post(identities[1], DB.commitment_slot(1), b"garbage")
        for dealer in range(2, N + 1):
            DB.post_commitment(board, identities[dealer],
                               contributions[dealer - 1], T, N,
                               SALTS[dealer])
        self.assertEqual(DB.missing_commitments(board, T, N), (1,))
        with self.assertRaises(DB.IdentifiableAbort) as caught:
            DB.post_reveal(board, identities[2], contributions[1],
                           T, N, SALTS[2],
                           policy=DB.DeadlinePolicy(10, 20), now=11)
        self.assertEqual(caught.exception.culprits, (1,))

    def test_deadline_policy_without_clock_refused(self):
        # Policy alone judged every post at tick 0: commit_by=0,
        # reveal_by=1 completed with no deadline enforced.
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        with self.assertRaises(A.TransportError):
            DB.run_commit_reveal_dkg(
                roster, identities, SESSION, board, T, N,
                contributions=contributions, salts=SALTS,
                deadline_policy=DB.DeadlinePolicy(0, 1))
        self.assertEqual(len(board), 0)

    def test_reveal_refusal_is_atomic_and_identity_bound(self):
        identities, _r, contributions, board = self.committed()
        with self.assertRaises(A.TransportError):
            DB.post_reveal(board, identities[2], contributions[0],
                           T, N, SALTS[1])
        with self.assertRaises(A.TransportError):
            DB.post_commitment(board, identities[2],
                               contributions[0], T, N, SALTS[1])
        # Wrong opening pre-posted directly: the refusal used to
        # append the transcript first (board grew on refusal).
        board.post(identities[1], DB.opening_slot(1),
                   DB.encode_opening(1, b"\xee" * 32))
        before = len(board)
        with self.assertRaises(BB.EquivocationError):
            DB.post_reveal(board, identities[1], contributions[0],
                           T, N, SALTS[1])
        self.assertEqual(len(board), before)
        self.assertIsNone(board.get(1, DB.transcript_slot(1)))

    def test_off_curve_points_and_bad_parameters_refused(self):
        _i, roster, contributions = make_ceremony()
        x, y = contributions[0].commitments[0]
        off_curve = replace(
            contributions[0],
            commitments=((x, (y + 2) % F._P),)
            + contributions[0].commitments[1:])
        no_point = replace(
            contributions[0],
            commitments=((5, 2),) + contributions[0].commitments[1:])
        for bad in (off_curve, no_point):
            with self.assertRaises(A.TransportError):
                DB.encode_transcript(bad, T, N)
        one = replace(contributions[0],
                      commitments=contributions[0].commitments[:1])
        with self.assertRaises(A.TransportError):
            DB.encode_transcript(one, 1, N)
        board = BB.BulletinBoard(roster)
        for threshold, num in ((999, 0), (True, 3), (3, 2), (2, 0)):
            with self.assertRaises(A.TransportError):
                DB.verify_commit_reveal(board, threshold, num)
            with self.assertRaises(A.TransportError):
                DB.abort_report(board, threshold, num,
                                DB.DeadlinePolicy(1, 2), 99)


class TestPrefixedLeakAndCapRegressions(unittest.TestCase):
    """2026-12-18 probe: a one-byte prefix walked a transcript
    past the commit barrier; signer counts were uncapped."""

    def test_prefixed_transcript_closes_commit_phase(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        board.post(identities[1], b"notes",
                   b" " + DB.encode_transcript(
                       contributions[0], T, N))
        with self.assertRaises(A.TransportError):
            DB.post_commitment(board, identities[2],
                               contributions[1], T, N, b"s" * 32)

    def test_signer_count_capped_before_range(self):
        identities, roster, contributions = make_ceremony()
        board = BB.BulletinBoard(roster)
        with self.assertRaises(A.TransportError):
            DB.run_board_dkg(roster, identities, SESSION, board,
                             2, 10 ** 12)
        with self.assertRaises(A.TransportError):
            DB._check_params(2, F.MAX_SIGNERS + 1)

if __name__ == "__main__":
    unittest.main()
