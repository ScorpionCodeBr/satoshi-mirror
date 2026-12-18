"""Phase 2 third slice: emulated ROAST coordinator.

Deterministic throwaway keys only; nothing here is, or may
become, a real oracle key.
"""

import dataclasses
import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "prototype"))

import chilldkg as D  # noqa: E402
import frost_oracle as F  # noqa: E402
import ledger as L  # noqa: E402
import roast as R  # noqa: E402

NOW = 1_766_000_000
T, N = 7, 11
MSG = hashlib.sha256(b"roast test message").digest()


def attestation():
    return {"asset": "mSPY", "price_usd_cents": 72_436,
            "confidence_bps": 5, "kind": "official_close",
            "window_secs": 0, "source": "nasdaq-yahoo",
            "observed_at_unix": NOW - 60,
            "expires_at_unix": NOW + 3600}


def silent(session, message):
    return None


def bad_share(session, message):
    return 12345  # in range, does not verify


class RoastCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dealt = F.trusted_dealer_keygen(
            T, N, secret=987_654_321,
            coefficients=[1000 * j + 17 for j in range(T - 1)])

    def coordinator(self, overrides=None, approve=None):
        signers = R.honest_signers(self.dealt.key_packages, approve)
        signers.update(overrides or {})
        return R.RoastCoordinator(self.dealt.public, signers)

    def assert_valid(self, result, message=MSG):
        self.assertTrue(L.bip340_verify(
            self.dealt.public.group_xonly, result.signature, message))
        self.assertEqual(len(result.signer_indices), T)


class TestLiveness(RoastCase):
    def test_honest_first_attempt(self):
        result = self.coordinator().sign(MSG)
        self.assert_valid(result)
        self.assertEqual(result.signer_indices, tuple(range(1, 8)))
        self.assertEqual(result.excluded, ())
        self.assertEqual(len(result.transcript), 1)

    def test_four_silent_signers_replaced(self):
        # n - t = 4 disruptions is the most liveness can absorb.
        coord = self.coordinator({i: silent for i in (1, 2, 3, 4)})
        result = coord.sign(MSG)
        self.assert_valid(result)
        self.assertEqual(result.signer_indices, tuple(range(5, 12)))
        self.assertEqual([i for i, _ in result.excluded],
                         [1, 2, 3, 4])
        self.assertTrue(all("silent" in reason
                            for _, reason in result.excluded))
        self.assertLessEqual(len(result.transcript),
                             coord.max_attempts)

    def test_bad_share_identified_and_excluded(self):
        result = self.coordinator({3: bad_share}).sign(MSG)
        self.assert_valid(result)
        self.assertNotIn(3, result.signer_indices)
        self.assertEqual([i for i, _ in result.excluded], [3])
        self.assertIn("does not verify", result.excluded[0][1])

    def test_mixed_silent_bad_and_aborting(self):
        def aborting(session, message):
            raise F.IdentifiableAbort(5, "share corrupted")

        coord = self.coordinator(
            {2: silent, 4: bad_share, 5: aborting, 6: silent})
        result = coord.sign(MSG)
        self.assert_valid(result)
        self.assertEqual({i for i, _ in result.excluded},
                         {2, 4, 5, 6})

    def test_disruption_in_replacement_round_still_completes(self):
        # Signer 8 only enters after 1 is excluded, then disrupts;
        # the coordinator must exclude it too and still finish.
        coord = self.coordinator({1: silent, 8: bad_share})
        result = coord.sign(MSG)
        self.assert_valid(result)
        self.assertEqual([i for i, _ in result.excluded], [1, 8])
        self.assertEqual(len(result.transcript), 3)

    def test_five_disruptive_fails_closed_with_transcript(self):
        coord = self.coordinator({i: silent for i in range(1, 6)})
        with self.assertRaises(R.RoastError) as caught:
            coord.sign(MSG)
        self.assertTrue(caught.exception.transcript)
        excluded = [i for attempt in caught.exception.transcript
                    for i, _ in attempt.excluded]
        self.assertEqual(excluded, [1, 2, 3, 4, 5])

    def test_every_attempt_uses_fresh_nonces(self):
        result = self.coordinator({1: silent, 8: silent}).sign(MSG)
        hashes = [a.nonce_commitments_hash
                  for a in result.transcript]
        self.assertEqual(len(hashes), len(set(hashes)))
        self.assertGreater(len(hashes), 1)


class TestCoordinatorCannotCheat(RoastCase):
    def test_policy_refusal_aborts_not_excludes(self):
        # Signers approve only MSG; coordinator asks for another
        # message. It must not shop for a subset: whole request
        # aborts and nobody is recorded as disruptive.
        coord = self.coordinator(approve=lambda m: m == MSG)
        other = hashlib.sha256(b"substituted").digest()
        with self.assertRaises(R.RoastError) as caught:
            coord.sign(other)
        self.assertIn("policy refusal", str(caught.exception))
        for attempt in caught.exception.transcript:
            self.assertEqual(attempt.excluded, ())

    def test_approved_message_signs(self):
        coord = self.coordinator(approve=lambda m: m == MSG)
        self.assert_valid(coord.sign(MSG))

    def test_transcript_hash_binds_exclusions(self):
        result = self.coordinator({3: bad_share}).sign(MSG)
        self.assertEqual(result.transcript_hash,
                         R.transcript_hash(result.transcript))
        forged = list(result.transcript)
        forged[0] = dataclasses.replace(forged[0], excluded=())
        self.assertNotEqual(R.transcript_hash(forged),
                            result.transcript_hash)

    def test_incomplete_signer_set_refused(self):
        signers = R.honest_signers(self.dealt.key_packages[:10])
        with self.assertRaises(R.RoastError):
            R.RoastCoordinator(self.dealt.public, signers)

    def test_non_bytes_message_refused(self):
        with self.assertRaises(R.RoastError):
            self.coordinator().sign("not bytes")


class TestAttestationEndToEnd(unittest.TestCase):
    def test_dkg_key_roast_signs_attestation_despite_disruption(self):
        # Full Phase 2 stack: ChillDKG key (no trusted dealer),
        # ROAST coordination over disruptive signers, existing
        # ledger verifier pinned to the group key.
        contributions = [D.generate_contribution(
            d, T, N,
            polynomial=[10000 * d + 100 * j + 7 for j in range(T)])
            for d in range(1, N + 1)]
        out = D.run_dkg(contributions, T, N)
        att = attestation()
        digest = hashlib.sha256(
            L.attestation_canonical_json(att).encode()).digest()
        signers = R.honest_signers(
            out.key_packages, approve=lambda m: m == digest)
        signers[1] = silent
        signers[2] = bad_share
        coord = R.RoastCoordinator(out.public, signers)
        signed = coord.sign_attestation(att)
        verified = L.verify_attestation(
            signed, out.public.group_xonly.hex(), NOW)
        self.assertEqual(verified["asset"], "mSPY")
        self.assertEqual({i for i, _ in signed["roast"].excluded},
                         {1, 2})

    def test_substituted_attestation_refused_by_signers(self):
        contributions = [D.generate_contribution(
            d, T, N,
            polynomial=[20000 * d + 100 * j + 3 for j in range(T)])
            for d in range(1, N + 1)]
        out = D.run_dkg(contributions, T, N)
        att = attestation()
        digest = hashlib.sha256(
            L.attestation_canonical_json(att).encode()).digest()
        signers = R.honest_signers(
            out.key_packages, approve=lambda m: m == digest)
        coord = R.RoastCoordinator(out.public, signers)
        forged = dict(att, price_usd_cents=1)
        with self.assertRaises(R.RoastError):
            coord.sign_attestation(forged)



class TestCrashAndSabotageRegressions(unittest.TestCase):
    """2026-12-18 probe: a signer raising anything but the two
    expected exceptions crashed the coordinator, and session
    sabotage blamed or crashed the honest victim."""

    @classmethod
    def setUpClass(cls):
        cls.dealt = F.trusted_dealer_keygen(
            2, 4, secret=1234567, coefficients=[99991])

    def coordinator(self, overrides):
        signers = R.honest_signers(self.dealt.key_packages)
        signers.update(overrides)
        return R.RoastCoordinator(self.dealt.public, signers)

    def test_crashing_signer_excluded_and_replaced(self):
        def boom(session, message):
            raise RuntimeError("network stack exploded")
        result = self.coordinator({1: boom}).sign(MSG)
        self.assertEqual(result.signer_indices, (2, 3))
        self.assertEqual(result.excluded,
                         ((1, "signer raised RuntimeError"),))
        self.assertTrue(L.bip340_verify(
            self.dealt.public.group_xonly, result.signature, MSG))

    def test_session_aborter_excluded_not_the_next_honest(self):
        def aborter(session, message):
            session.abort()
            return None
        result = self.coordinator({1: aborter}).sign(MSG)
        self.assertEqual(result.signer_indices, (2, 3))
        self.assertEqual([i for i, _ in result.excluded], [1])

    def test_nonce_thief_excluded_victim_signs(self):
        dealt = self.dealt

        def thief(session, message):
            try:
                session.sign_share(
                    F.KeyPackage(2, 111, dealt.public))
            except Exception:
                pass
            return session.sign_share(dealt.key_packages[0])
        result = self.coordinator({1: thief}).sign(MSG)
        self.assertEqual([i for i, _ in result.excluded], [1])
        self.assertIn(2, result.signer_indices)
        self.assertTrue(L.bip340_verify(
            self.dealt.public.group_xonly, result.signature, MSG))

    def test_transcript_hash_fields_unambiguous(self):
        h = b"\x11" * 32
        one = R.Attempt(1, (1, 2), h,
                        ((1, "x\x00\x00\x00\x02y"),), "retry")
        two = R.Attempt(1, (1, 2), h, ((1, "x"), (2, "y")), "retry")
        self.assertNotEqual(R.transcript_hash([one]),
                            R.transcript_hash([two]))
        a = R.Attempt(1, (1, 2), h, ((1, "x"),), "retry")
        b = R.Attempt(1, (1, 2), h, ((1, "xretry"),), "")
        self.assertNotEqual(R.transcript_hash([a]),
                            R.transcript_hash([b]))

    def test_signer_supplied_reason_bounded(self):
        def loud(session, message):
            raise F.IdentifiableAbort(1, "z" * 100_000)
        result = self.coordinator({1: loud}).sign(MSG)
        self.assertLess(len(result.excluded[0][1]), 250)

if __name__ == "__main__":
    unittest.main()
