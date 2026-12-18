"""Phase 2 first slice: emulated FROST 7-of-11 oracle signing.

All key material here is deterministic throwaway scalars, dealt
by the trusted-dealer emulation in prototype/frost_oracle.py;
nothing in this file is, or may become, a real oracle key.
"""

import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

import frost_oracle as F  # noqa: E402
import ledger as L  # noqa: E402

NOW = 1_766_000_000
# Deterministic throwaway dealer inputs (test fixtures only).
SECRET = 0x5EED
COEFFICIENTS = [1000 + i for i in range(6)]
MESSAGE = hashlib.sha256(b"satoshi-mirror frost test").digest()


def deal(secret=SECRET, coefficients=COEFFICIENTS):
    return F.trusted_dealer_keygen(secret=secret,
                                   coefficients=coefficients)


def packages(dealer, indices):
    return [dealer.key_package(i) for i in indices]


class TestDealerAndShares(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dealer = deal()

    def test_defaults_are_7_of_11(self):
        public = self.dealer.public
        self.assertEqual((public.threshold, public.num_signers), (7, 11))
        self.assertEqual(len(public.commitments), 7)
        self.assertEqual(len(self.dealer.key_packages), 11)

    def test_every_share_verifies_against_commitments(self):
        public = self.dealer.public
        for kp in self.dealer.key_packages:
            self.assertTrue(F.verify_share(kp.index, kp.share, public))
            # Y_i derived from commitments equals share_i * G.
            self.assertEqual(public.verification_share(kp.index),
                             F._point_mul(F._G, kp.share))
        # C_0 is the group key; its x is the pinned oracle key.
        self.assertEqual(public.group_xonly,
                         public.commitments[0][0].to_bytes(32, "big"))

    def test_corrupted_share_is_detected(self):
        public = self.dealer.public
        kp = self.dealer.key_package(4)
        self.assertFalse(F.verify_share(4, kp.share + 1, public))
        self.assertFalse(F.verify_share(5, kp.share, public))
        self.assertFalse(F.verify_share(4, 0, public))
        self.assertFalse(F.verify_share(4, F._N, public))
        self.assertFalse(F.verify_share(12, kp.share, public))

    def test_seven_shares_reconstruct_six_do_not(self):
        # The threshold property itself, on the throwaway secret:
        # Lagrange interpolation at 0 over 7 shares is the secret,
        # over 6 it is not (and gives no signature either -- the
        # session refuses below-threshold signer sets outright).
        def reconstruct(indices):
            return sum(
                F.lagrange_coefficient(i, indices)
                * self.dealer.key_package(i).share
                for i in indices) % F._N

        self.assertEqual(reconstruct(range(1, 8)), SECRET)
        self.assertEqual(reconstruct(range(5, 12)), SECRET)
        self.assertNotEqual(reconstruct(range(1, 7)), SECRET)

    def test_invalid_dealer_parameters_refused(self):
        with self.assertRaises(F.FrostError):
            F.trusted_dealer_keygen(threshold=12, num_signers=11)
        with self.assertRaises(F.FrostError):
            F.trusted_dealer_keygen(threshold=1, num_signers=11)
        with self.assertRaises(F.FrostError):
            deal(secret=0)
        with self.assertRaises(F.FrostError):
            deal(coefficients=[1, 2, 3])  # need threshold - 1 = 6
        with self.assertRaises(F.FrostError):
            deal(coefficients=[0] + COEFFICIENTS[1:])


class TestSigning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dealer = deal()

    def test_seven_of_eleven_signature_verifies_as_bip340(self):
        public = self.dealer.public
        signature = F.run_signing_session(
            public, packages(self.dealer, range(1, 8)), MESSAGE)
        self.assertEqual(len(signature), 64)
        self.assertTrue(
            L.bip340_verify(public.group_xonly, signature, MESSAGE))
        # And it does not verify for another message or key.
        other = hashlib.sha256(b"other").digest()
        self.assertFalse(
            L.bip340_verify(public.group_xonly, signature, other))

    def test_different_seven_subset_and_superset_also_sign(self):
        public = self.dealer.public
        for indices in (range(5, 12), (2, 4, 6, 8, 9, 10, 11),
                        range(1, 10)):  # 9 signers: superset works
            signature = F.run_signing_session(
                public, packages(self.dealer, indices), MESSAGE)
            self.assertTrue(
                L.bip340_verify(public.group_xonly, signature, MESSAGE),
                f"subset {list(indices)}")

    def test_six_signers_cannot_sign(self):
        with self.assertRaises(F.FrostError) as caught:
            F.SigningSession(self.dealer.public, range(1, 7), MESSAGE)
        self.assertIn("7-of-11", str(caught.exception))

    def test_odd_y_group_key_still_verifies(self):
        # Throwaway secret 6 lands the group point on odd y; the
        # group_sign factor must carry the shares to the even-y
        # lift BIP 340 verifies against.
        dealer = deal(secret=6)
        self.assertEqual(dealer.public.group_sign, -1)
        signature = F.run_signing_session(
            dealer.public, packages(dealer, range(1, 8)), MESSAGE)
        self.assertTrue(L.bip340_verify(
            dealer.public.group_xonly, signature, MESSAGE))

    def test_odd_y_group_commitment_still_verifies(self):
        # Fresh nonces make R parity a coin flip; run sessions
        # until one lands odd and check the r_sign path end to end.
        public = self.dealer.public
        for attempt in range(64):
            message = hashlib.sha256(
                f"parity-{attempt}".encode()).digest()
            session = F.SigningSession(public, range(1, 8), message)
            if session.raw_group_commitment[1] % 2 == 1:
                break
        else:
            self.fail("no odd-y group commitment in 64 sessions")
        self.assertEqual(session.group_commitment[1] % 2, 0)
        shares = {kp.index: session.sign_share(kp)
                  for kp in packages(self.dealer, range(1, 8))}
        signature = session.aggregate(shares)
        self.assertTrue(
            L.bip340_verify(public.group_xonly, signature, message))

    def test_bad_signature_share_is_identifiable_abort(self):
        public = self.dealer.public
        session = F.SigningSession(public, range(1, 8), MESSAGE)
        shares = {kp.index: session.sign_share(kp)
                  for kp in packages(self.dealer, range(1, 8))}
        shares[3] = (shares[3] + 1) % F._N  # signer 3 misbehaves
        with self.assertRaises(F.IdentifiableAbort) as caught:
            session.aggregate(shares)
        self.assertEqual(caught.exception.signer_index, 3)
        self.assertIn("signer 3", str(caught.exception))
        # The abort spends the session: no retry with fixed shares
        # under the same nonces.
        self.assertTrue(session.spent)
        with self.assertRaises(F.FrostError):
            session.aggregate(shares)

    def test_corrupted_key_share_aborts_identifiably_at_signing(self):
        public = self.dealer.public
        session = F.SigningSession(public, range(1, 8), MESSAGE)
        good = self.dealer.key_package(2)
        corrupted = F.KeyPackage(2, good.share + 1, public)
        with self.assertRaises(F.IdentifiableAbort) as caught:
            session.sign_share(corrupted)
        self.assertEqual(caught.exception.signer_index, 2)

    def test_foreign_key_package_refused(self):
        other_dealer = deal(secret=0xBEEF)
        session = F.SigningSession(
            self.dealer.public, range(1, 8), MESSAGE)
        with self.assertRaises(F.IdentifiableAbort):
            session.sign_share(other_dealer.key_package(1))

    def test_session_and_nonce_single_use(self):
        public = self.dealer.public
        session = F.SigningSession(public, range(1, 8), MESSAGE)
        kp = self.dealer.key_package(1)
        session.sign_share(kp)
        with self.assertRaises(F.FrostError):
            session.sign_share(kp)  # nonce consumed
        shares = {1: 0}
        for other in packages(self.dealer, range(2, 8)):
            shares[other.index] = session.sign_share(other)
        with self.assertRaises(F.IdentifiableAbort):
            session.aggregate(shares)  # share 1 is bogus
        with self.assertRaises(F.FrostError):
            session.sign_share(self.dealer.key_package(2))

        # A completed session cannot aggregate or sign again.
        done = F.SigningSession(public, range(1, 8), MESSAGE)
        good_shares = {p.index: done.sign_share(p)
                       for p in packages(self.dealer, range(1, 8))}
        done.aggregate(good_shares)
        with self.assertRaises(F.FrostError):
            done.aggregate(good_shares)
        with self.assertRaises(F.FrostError):
            done.sign_share(self.dealer.key_package(1))

    def test_fresh_nonces_per_session(self):
        public = self.dealer.public
        first = F.SigningSession(public, range(1, 8), MESSAGE)
        second = F.SigningSession(public, range(1, 8), MESSAGE)
        self.assertNotEqual(first.nonce_commitments,
                            second.nonce_commitments)
        self.assertNotEqual(first.binding_factors,
                            second.binding_factors)

    def test_share_from_another_session_is_rejected(self):
        # Binding factors tie each share to its session's
        # commitments and message: replaying signer 1's share
        # from a parallel session is an identifiable abort, not
        # a valid aggregate (the ROS/Wagner defence).
        public = self.dealer.public
        session_a = F.SigningSession(public, range(1, 8), MESSAGE)
        session_b = F.SigningSession(public, range(1, 8), MESSAGE)
        shares_b = {p.index: session_b.sign_share(p)
                    for p in packages(self.dealer, range(1, 8))}
        shares_b[1] = session_a.sign_share(self.dealer.key_package(1))
        with self.assertRaises(F.IdentifiableAbort) as caught:
            session_b.aggregate(shares_b)
        self.assertEqual(caught.exception.signer_index, 1)

    def test_invalid_session_parameters_refused(self):
        public = self.dealer.public
        with self.assertRaises(F.FrostError):
            F.SigningSession(public, [1, 1, 2, 3, 4, 5, 6], MESSAGE)
        with self.assertRaises(F.FrostError):
            F.SigningSession(public, [1, 2, 3, 4, 5, 6, 12], MESSAGE)
        with self.assertRaises(F.FrostError):
            F.SigningSession(public, range(1, 8), "not bytes")


class TestAttestationIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dealer = deal()
        cls.attestation = {
            "asset": "mSPY",
            "price_usd_cents": 72_436,
            "confidence_bps": 5,
            "kind": "official_close",
            "window_secs": 0,
            "source": "nasdaq-yahoo",
            "observed_at_unix": NOW - 60,
            "expires_at_unix": NOW + 3600,
        }

    def test_threshold_signed_attestation_verifies_in_ledger(self):
        public = self.dealer.public
        signed = F.sign_attestation(
            public, packages(self.dealer, range(5, 12)),
            dict(self.attestation))
        self.assertEqual(signed["oracle_pubkey"],
                         public.group_xonly.hex())
        verified = L.verify_attestation(
            signed, public.group_xonly.hex(), NOW)
        self.assertEqual(verified["asset"], "mSPY")
        self.assertEqual(verified["price_usd_cents"], 72_436)

    def test_wrong_pin_and_tampered_price_refused(self):
        public = self.dealer.public
        signed = F.sign_attestation(
            public, packages(self.dealer, range(1, 8)),
            dict(self.attestation))
        other_pin = deal(secret=0xBEEF).public.group_xonly.hex()
        with self.assertRaises(L.LedgerError):
            L.verify_attestation(signed, other_pin, NOW)
        tampered = dict(signed)
        tampered["attestation"] = dict(
            self.attestation, price_usd_cents=99_999)
        with self.assertRaises(L.LedgerError):
            L.verify_attestation(
                tampered, public.group_xonly.hex(), NOW)



class TestPublicPackageRegressions(unittest.TestCase):
    """2026-12-18 probe: degree-1 commitments relabelled 4-of-4
    and off-curve points reached sessions; duplicate Lagrange
    indices silently double-counted."""

    def small(self):
        return F.trusted_dealer_keygen(
            2, 4, secret=1234567, coefficients=[99991])

    def test_relabelled_threshold_refused(self):
        dealt = self.small()
        with self.assertRaises(F.FrostError):
            F.PublicKeyPackage(4, 4, dealt.public.commitments)
        with self.assertRaises(F.FrostError):
            F.PublicKeyPackage(2, 4, ((5, 5), (6, 6)))
        with self.assertRaises(F.FrostError):
            F.PublicKeyPackage(2, 10 ** 9,
                               dealt.public.commitments)

    def test_verify_share_non_int_index_is_false(self):
        dealt = self.small()
        share = dealt.key_packages[0].share
        self.assertFalse(F.verify_share(1.0, share, dealt.public))
        self.assertFalse(F.verify_share(True, share, dealt.public))

    def test_lagrange_duplicate_or_foreign_index_refused(self):
        self.assertEqual(F.lagrange_coefficient(1, (1, 2)), 2)
        for index, indices in ((1, (1, 2, 2)), (3, (1, 2)),
                               (1, (1, True)), (1, ())):
            with self.assertRaises(F.FrostError):
                F.lagrange_coefficient(index, indices)

    def test_signer_count_capped(self):
        with self.assertRaises(F.FrostError):
            F.trusted_dealer_keygen(2, F.MAX_SIGNERS + 1)

if __name__ == "__main__":
    unittest.main()
