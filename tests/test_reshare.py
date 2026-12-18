"""Phase 2 fourth slice: emulated resharing / operator rotation.

Deterministic throwaway keys only; nothing here is, or may
become, a real oracle key.
"""

import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "prototype"))

import chilldkg as D  # noqa: E402
import frost_oracle as F  # noqa: E402
import ledger as L  # noqa: E402
import reshare as RS  # noqa: E402

NOW = 1_766_000_000
MSG = hashlib.sha256(b"reshare test message").digest()


def old_key(t=3, n=5):
    return F.trusted_dealer_keygen(
        t, n, secret=987_654_321,
        coefficients=[111_222_333 + 17 * i for i in range(t - 1)])


class ReshareTest(unittest.TestCase):
    def test_rotation_preserves_group_key_and_signs(self):
        old = old_key()
        out = RS.reshare(list(old.key_packages), 2, 4)
        self.assertEqual(out.public.group_point,
                         old.public.group_point)
        self.assertEqual(out.public.group_xonly,
                         old.public.group_xonly)
        self.assertEqual((out.public.threshold,
                          out.public.num_signers), (2, 4))
        sig = F.run_signing_session(
            out.public, [out.key_package(2), out.key_package(4)],
            MSG)
        self.assertTrue(L.bip340_verify(out.public.group_xonly,
                                        sig, MSG))
        # The same signature verifies under the OLD pinned key:
        # rotation never moves the verifier's pin.
        self.assertTrue(L.bip340_verify(old.public.group_xonly,
                                        sig, MSG))

    def test_new_shares_are_fresh_and_old_shares_do_not_mix(self):
        old = old_key()
        out = RS.reshare(list(old.key_packages), 3, 5)
        for i in range(1, 6):
            self.assertTrue(F.verify_share(
                i, out.key_package(i).share, out.public))
            self.assertNotEqual(out.key_package(i).share,
                                old.key_package(i).share)
            # An old-epoch share is not a new-epoch share.
            self.assertFalse(F.verify_share(
                i, old.key_package(i).share, out.public))

    def test_below_old_threshold_cannot_reshare(self):
        old = old_key()
        with self.assertRaises(RS.ReshareError):
            RS.reshare(list(old.key_packages[:2]), 2, 4)

    def test_bad_subshare_dealer_named_excluded_and_replaced(self):
        old = old_key()

        def deal(kp, quorum):
            c = RS.generate_contribution(kp, quorum, 2, 4)
            if kp.index == 1:
                c.subshares[2] = (c.subshares[2] + 1) % F._N
            return c

        out = RS.reshare(list(old.key_packages), 2, 4, deal=deal)
        self.assertEqual(out.excluded[0][0], 1)
        self.assertIn("subshare", out.excluded[0][1])
        self.assertNotIn(1, out.dealer_quorum)
        self.assertEqual(out.attempts, 2)
        self.assertEqual(out.public.group_xonly,
                         old.public.group_xonly)

    def test_substituted_constant_term_fails_public_pin(self):
        # A dealer sharing some other value (rogue constant)
        # fails C_0 == lambda_i * Y_i, a check anyone can run
        # from the old commitments alone.
        old = old_key()
        quorum = (1, 2, 3)
        contributions = [
            RS.generate_contribution(old.key_package(i), quorum,
                                     2, 4)
            for i in quorum]
        rogue_poly = [424_242, 777]
        rogue = RS.SubshareContribution(
            1,
            tuple(F._point_mul(F._G, a) for a in rogue_poly),
            {r: (rogue_poly[0] + rogue_poly[1] * r) % F._N
             for r in range(1, 5)})
        with self.assertRaises(RS.ReshareError) as ctx:
            RS.run_reshare([rogue] + contributions[1:],
                           old.public, quorum, 2, 4)
        self.assertIn("dealer 1", str(ctx.exception))
        self.assertIn("lambda_i", str(ctx.exception))

    def test_silent_dealer_excluded(self):
        old = old_key()

        def deal(kp, quorum):
            if kp.index == 2:
                return None
            return RS.generate_contribution(kp, quorum, 2, 4)

        out = RS.reshare(list(old.key_packages), 2, 4, deal=deal)
        self.assertEqual(out.excluded, ((2, "silent (no contribution)"),))
        self.assertEqual(out.dealer_quorum, (1, 3, 4))

    def test_fails_closed_without_t_honest_dealers(self):
        old = old_key()

        def deal(kp, quorum):
            if kp.index in (1, 2, 3):
                return None
            return RS.generate_contribution(kp, quorum, 2, 4)

        with self.assertRaises(RS.ReshareError) as ctx:
            RS.reshare(list(old.key_packages), 2, 4, deal=deal)
        self.assertIn("aborted", str(ctx.exception))

    def test_missing_and_extra_contributions_refused(self):
        old = old_key()
        quorum = (1, 2, 3)
        contributions = [
            RS.generate_contribution(old.key_package(i), quorum,
                                     2, 4)
            for i in quorum]
        with self.assertRaises(RS.ReshareError):
            RS.run_reshare(contributions[:2], old.public, quorum,
                           2, 4)
        extra = RS.generate_contribution(old.key_package(4),
                                         (1, 2, 4), 2, 4)
        with self.assertRaises(RS.ReshareError):
            RS.run_reshare(contributions + [extra], old.public,
                           quorum, 2, 4)

    def test_corrupt_old_package_refused_before_dealing(self):
        old = old_key()
        bad = F.KeyPackage(1, old.key_package(1).share + 1,
                           old.public)
        with self.assertRaises(RS.ReshareError):
            RS.reshare([bad] + list(old.key_packages[1:]), 2, 4)

    def test_bad_new_params_refused(self):
        old = old_key()
        for t, n in ((1, 4), (5, 4), (2, 1)):
            with self.assertRaises(RS.ReshareError):
                RS.reshare(list(old.key_packages), t, n)

    def test_transcript_binds_quorum_and_new_params(self):
        old = old_key()
        a = RS.reshare(list(old.key_packages), 2, 4)
        b = RS.reshare(list(old.key_packages), 3, 4)
        self.assertNotEqual(a.transcript_hash, b.transcript_hash)
        self.assertEqual(len(a.transcript_hash), 32)

    def test_end_to_end_chilldkg_rotate_and_attest(self):
        # Full Phase 2 chain: ChillDKG 7-of-11 -> rotate to a
        # fresh 7-of-11 operator set -> threshold-sign an mSPY
        # attestation the existing verifier accepts under the
        # ORIGINAL pinned group key.
        dkg = D.run_ceremony()
        out = RS.reshare(list(dkg.key_packages), 7, 11)
        self.assertEqual(out.public.group_xonly,
                         dkg.public.group_xonly)
        attestation = {"asset": "mSPY", "price_usd_cents": 72_436,
                       "confidence_bps": 5,
                       "kind": "official_close", "window_secs": 0,
                       "source": "nasdaq-yahoo",
                       "observed_at_unix": NOW - 60,
                       "expires_at_unix": NOW + 3600}
        signed = F.sign_attestation(
            out.public,
            [out.key_package(i) for i in (2, 3, 5, 7, 8, 10, 11)],
            attestation)
        self.assertEqual(signed["oracle_pubkey"],
                         dkg.public.group_xonly.hex())
        verified = L.verify_attestation(
            signed, dkg.public.group_xonly.hex(), NOW)
        self.assertEqual(verified["asset"], "mSPY")



class TestMalformedDealerRegressions(unittest.TestCase):
    """2026-12-18 probe: a malformed or crashing dealer crashed
    the coordinator; resharing never revokes the old quorum."""

    def small(self):
        return F.trusted_dealer_keygen(
            2, 4, secret=1234567, coefficients=[99991])

    def test_string_commitment_dealer_excluded(self):
        import dataclasses
        old = self.small()

        def deal(kp, quorum):
            c = RS.generate_contribution(kp, quorum, 2, 3)
            if kp.index == 1:
                return dataclasses.replace(
                    c, commitments=(c.commitments[0], "x"))
            return c
        out = RS.reshare(list(old.key_packages), 2, 3, deal=deal)
        self.assertEqual([i for i, _ in out.excluded], [1])
        self.assertEqual(out.public.group_point,
                         old.public.group_point)

    def test_crashing_dealer_excluded_and_redealt(self):
        old = self.small()

        def deal(kp, quorum):
            if kp.index == 1:
                raise RuntimeError("dealer crashed")
            return RS.generate_contribution(kp, quorum, 2, 3)
        out = RS.reshare(list(old.key_packages), 2, 3, deal=deal)
        self.assertEqual(out.excluded,
                         ((1, "dealer raised RuntimeError"),))

    def test_duplicate_or_short_quorum_refused(self):
        old = self.small()
        for quorum in ((1, 1, 2), (1,), (1, 99), (1, "2")):
            with self.assertRaises(RS.ReshareError):
                RS.generate_contribution(
                    old.key_packages[0], quorum, 2, 3)

    def test_old_quorum_still_signs_after_rotation_limit(self):
        # The honest limit, pinned: same secret, so a kept old
        # quorum signs under the pinned key even after rotation
        # to a larger threshold. Erasure is operational.
        old = self.small()
        out = RS.reshare(list(old.key_packages), 3, 5)
        sig = F.run_signing_session(
            old.public, list(old.key_packages[:2]), MSG)
        self.assertTrue(L.bip340_verify(
            out.public.group_xonly, sig, MSG))

if __name__ == "__main__":
    unittest.main()
