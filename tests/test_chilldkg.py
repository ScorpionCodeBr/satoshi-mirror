"""Phase 2 second slice: emulated ChillDKG-style DKG.

Deterministic throwaway polynomials only; nothing here is, or may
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

NOW = 1_766_000_000
T, N = 7, 11


def contributions():
    # Dealer d deals polynomial with constant 10000*d + 7 etc.
    return [D.generate_contribution(
        d, T, N,
        polynomial=[10000 * d + 100 * j + 7 for j in range(T)])
        for d in range(1, N + 1)]


def attestation():
    return {"asset": "mSPY", "price_usd_cents": 72_436,
            "confidence_bps": 5, "kind": "official_close",
            "window_secs": 0, "source": "nasdaq-yahoo",
            "observed_at_unix": NOW - 60,
            "expires_at_unix": NOW + 3600}


class TestHonestCeremony(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = D.run_dkg(contributions(), T, N)

    def test_all_qualify_and_shares_verify(self):
        self.assertEqual(self.out.qualified_dealers,
                         tuple(range(1, N + 1)))
        self.assertEqual(self.out.disqualified, ())
        for kp in self.out.key_packages:
            self.assertTrue(F.verify_share(kp.index, kp.share,
                                           self.out.public))

    def test_group_secret_is_sum_of_constants_no_dealer_knows_it(self):
        def reconstruct(indices):
            return sum(F.lagrange_coefficient(i, indices)
                       * self.out.key_package(i).share
                       for i in indices) % F._N
        expected = sum(10000 * d + 7 for d in range(1, N + 1)) % F._N
        self.assertEqual(reconstruct(range(1, 8)), expected)
        self.assertNotEqual(reconstruct(range(1, 7)), expected)
        # No single dealer's constant is the group secret.
        for d in range(1, N + 1):
            self.assertNotEqual(10000 * d + 7, expected)

    def test_threshold_signs_attestation_through_existing_verifier(self):
        signers = [self.out.key_package(i) for i in range(1, 8)]
        signed = F.sign_attestation(self.out.public, signers,
                                    attestation())
        self.assertEqual(signed["oracle_pubkey"],
                         self.out.public.group_xonly.hex())
        verified = L.verify_attestation(
            signed, self.out.public.group_xonly.hex(), NOW)
        self.assertEqual(verified["asset"], "mSPY")

    def test_different_subset_and_superset_sign(self):
        msg = hashlib.sha256(b"chilldkg subset").digest()
        for indices in (range(5, 12), range(1, 10)):
            sig = F.run_signing_session(
                self.out.public,
                [self.out.key_package(i) for i in indices], msg)
            self.assertTrue(L.bip340_verify(
                self.out.public.group_xonly, sig, msg))

    def test_transcript_hash_binds_qualified_set(self):
        again = D.run_dkg(contributions(), T, N)
        self.assertEqual(again.transcript_hash,
                         self.out.transcript_hash)
        fewer = D.run_dkg(contributions()[:-1], T, N)
        self.assertNotEqual(fewer.transcript_hash,
                            self.out.transcript_hash)


class TestDisqualification(unittest.TestCase):
    def test_corrupt_share_disqualifies_dealer_key_still_signs(self):
        cs = contributions()
        bad = dict(cs[2].shares)
        bad[4] = (bad[4] + 1) % F._N
        cs[2] = dataclasses.replace(cs[2], shares=bad)
        out = D.run_dkg(cs, T, N)
        self.assertEqual([d for d, _ in out.disqualified], [3])
        self.assertNotIn(3, out.qualified_dealers)
        msg = hashlib.sha256(b"after disqualify").digest()
        sig = F.run_signing_session(
            out.public, [out.key_package(i) for i in range(1, 8)],
            msg)
        self.assertTrue(L.bip340_verify(out.public.group_xonly,
                                        sig, msg))

    def test_bad_proof_of_possession_disqualifies(self):
        cs = contributions()
        cs[0] = dataclasses.replace(
            cs[0], pop_response=(cs[0].pop_response + 1) % F._N)
        out = D.run_dkg(cs, T, N)
        self.assertEqual([d for d, _ in out.disqualified], [1])
        self.assertIn("possession", out.disqualified[0][1])

    def test_missing_dealer_disqualified_not_fatal(self):
        out = D.run_dkg(contributions()[:10], T, N)
        self.assertEqual([d for d, _ in out.disqualified], [11])
        self.assertEqual(len(out.qualified_dealers), 10)

    def test_too_few_qualified_aborts(self):
        # 6 qualified < threshold 7: those 6 would know the whole
        # secret, so the ceremony must abort, not degrade.
        with self.assertRaises(D.DkgError):
            D.run_dkg(contributions()[:6], T, N)

    def test_duplicate_dealer_aborts(self):
        cs = contributions()
        with self.assertRaises(D.DkgError):
            D.run_dkg(cs + [cs[0]], T, N)

    def test_rogue_commitment_without_pop_knowledge_fails(self):
        # Dealer 2 swaps C_0 for a point it does not know the log
        # of (sum of others' C_0): PoP no longer verifies.
        cs = contributions()
        rogue = None
        for c in cs:
            if c.dealer_index != 2:
                rogue = F._point_add(rogue, c.commitments[0])
        cs[1] = dataclasses.replace(
            cs[1], commitments=(rogue,) + cs[1].commitments[1:])
        out = D.run_dkg(cs, T, N)
        self.assertEqual([d for d, _ in out.disqualified], [2])

    def test_random_ceremony_signs(self):
        out = D.run_ceremony()
        self.assertEqual(len(out.qualified_dealers), 11)
        msg = hashlib.sha256(b"random ceremony").digest()
        sig = F.run_signing_session(
            out.public, [out.key_package(i) for i in range(1, 8)],
            msg)
        self.assertTrue(L.bip340_verify(out.public.group_xonly,
                                        sig, msg))



class TestMalformedDealerRegressions(unittest.TestCase):
    """2026-12-18 probe: one malformed dealer crashed the whole
    ceremony (TypeError/OverflowError) instead of being
    disqualified by name; PoP was malleable and replayable
    across signer counts."""

    def small(self):
        return [D.generate_contribution(
            i, 2, 4, polynomial=[1000 + i, 2000 + i])
            for i in range(1, 5)]

    def test_malformed_dealers_disqualified_honest_finish(self):
        base = self.small()
        variants = [
            dataclasses.replace(
                base[0], commitments=(base[0].commitments[0],
                                      "not-a-point")),
            dataclasses.replace(
                base[0], commitments=((2 ** 300, 5),
                                      base[0].commitments[1])),
            dataclasses.replace(base[0], pop_commitment=None),
            dataclasses.replace(base[0], shares=[1, 2]),
            dataclasses.replace(
                base[0],
                pop_response=base[0].pop_response + F._N),
            dataclasses.replace(
                base[0], commitments=(base[0].commitments[0],
                                      (5, 5))),
        ]
        for bad in variants:
            out = D.run_dkg([bad] + base[1:], 2, 4)
            self.assertEqual(out.qualified_dealers, (2, 3, 4))
            self.assertEqual([i for i, _ in out.disqualified], [1])

    def test_contribution_replay_across_signer_counts_refused(self):
        foreign = D.generate_contribution(
            1, 2, 4, polynomial=[1001, 2001])
        rest = [D.generate_contribution(
            i, 2, 3, polynomial=[1000 + i, 2000 + i])
            for i in (2, 3)]
        out = D.run_dkg([foreign] + rest, 2, 3)
        self.assertEqual(out.qualified_dealers, (2, 3))

    def test_parameters_strict_and_capped(self):
        for t, n in ((2.0, 4), (2, 10 ** 12), (True, 4), (2, 257)):
            with self.assertRaises(D.DkgError):
                D.run_dkg([], t, n)
            with self.assertRaises(D.DkgError):
                D.generate_contribution(1, t, n)

if __name__ == "__main__":
    unittest.main()
