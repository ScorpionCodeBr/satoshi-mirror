"""Authenticated subshare delivery for resharing / rotation.

Deterministic throwaway keys only; nothing here is, or may
become, a real oracle or transport key.
"""

import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "prototype"))

import auth_reshare as AR  # noqa: E402
import auth_transport as A  # noqa: E402
import frost_oracle as F  # noqa: E402
import ledger as L  # noqa: E402
import reshare as RS  # noqa: E402

NOW = 1_766_000_000
SESSION = b"rotation-session-1"


def old_key(t=3, n=5):
    return F.trusted_dealer_keygen(
        t, n, secret=987_654_321,
        coefficients=[111_222_333 + 17 * i for i in range(t - 1)])


def ceremony(old, dealer_ops, recipient_ops, new_t=2, new_n=4,
             session=SESSION, deal=None):
    operator_ids = sorted(set(dealer_ops.values())
                          | set(recipient_ops.values()))
    identities = {i: A.Identity.generate(i, secret=50_000 + 977 * i)
                  for i in operator_ids}
    roster = A.Roster.from_identities(
        AR.reshare_roster_context(session), identities)
    out = AR.run_authenticated_reshare(
        list(old.key_packages), new_t, new_n, roster=roster,
        identities=identities, session_id=session,
        dealer_operator_ids=dealer_ops,
        recipient_operator_ids=recipient_ops, deal=deal)
    return out, identities, roster


class TestAuthenticatedRotation(unittest.TestCase):
    def test_fresh_operators_preserve_group_key_and_attest(self):
        old = old_key()
        # Every operator replaced: old 101..105 -> new 201..204.
        dealer_ops = {i: 100 + i for i in range(1, 6)}
        recipient_ops = {i: 200 + i for i in range(1, 5)}
        out, _, _ = ceremony(old, dealer_ops, recipient_ops,
                             new_t=3, new_n=4)
        self.assertEqual(out.public.group_point,
                         old.public.group_point)
        self.assertEqual(out.attempts, 1)
        self.assertEqual(out.excluded, ())
        for kp in out.key_packages:
            self.assertTrue(F.verify_share(kp.index, kp.share,
                                           out.public))
        attestation = {"asset": "mSPY", "price_usd_cents": 72_436,
                       "confidence_bps": 5,
                       "kind": "official_close", "window_secs": 0,
                       "source": "test-source",
                       "observed_at_unix": NOW - 60,
                       "expires_at_unix": NOW + 3600}
        signed = F.sign_attestation(
            out.public,
            [out.key_package(i) for i in (1, 3, 4)], attestation)
        # Verifies under the ORIGINAL pinned key: rotation over
        # authenticated channels never moves the verifier's pin.
        verified = L.verify_attestation(
            signed, old.public.group_xonly.hex(), NOW)
        self.assertEqual(verified["asset"], "mSPY")

    def test_continuing_and_replaced_operators(self):
        old = old_key()
        # Operators 101/102 continue (new indices 1/2); 103..105
        # are replaced by 201/202. Same numeric share index in
        # the two epochs is not the same person unless mapped so.
        dealer_ops = {i: 100 + i for i in range(1, 6)}
        recipient_ops = {1: 101, 2: 102, 3: 201, 4: 202}
        out, _, _ = ceremony(old, dealer_ops, recipient_ops)
        self.assertEqual(out.public.group_xonly,
                         old.public.group_xonly)
        sig = F.run_signing_session(
            out.public, [out.key_package(3), out.key_package(4)],
            hashlib.sha256(b"rotated").digest())
        self.assertTrue(L.bip340_verify(
            old.public.group_xonly, sig,
            hashlib.sha256(b"rotated").digest()))

    def test_faulty_dealer_named_excluded_and_redealt(self):
        old = old_key()
        dealer_ops = {i: 100 + i for i in range(1, 6)}
        recipient_ops = {i: 200 + i for i in range(1, 5)}

        def deal(kp, quorum):
            contribution = RS.generate_contribution(
                kp, quorum, 2, 4)
            if kp.index == 1 and 1 in quorum and 4 not in quorum:
                # Corrupt one subshare: valid channel, bad dealing.
                bad = dict(contribution.subshares)
                bad[2] = bad[2] % (F._N - 2) + 1
                if bad[2] == contribution.subshares[2]:
                    bad[2] += 1
                return RS.SubshareContribution(
                    kp.index, contribution.commitments, bad)
            return contribution

        out, _, _ = ceremony(old, dealer_ops, recipient_ops,
                             deal=deal)
        self.assertEqual(out.attempts, 2)
        self.assertEqual([i for i, _ in out.excluded], [1])
        self.assertEqual(out.dealer_quorum, (2, 3, 4))
        self.assertEqual(out.public.group_point,
                         old.public.group_point)

    def test_silent_dealer_excluded(self):
        old = old_key()
        dealer_ops = {i: 100 + i for i in range(1, 6)}
        recipient_ops = {i: 200 + i for i in range(1, 5)}

        def deal(kp, quorum):
            if kp.index == 2 and 5 not in quorum:
                return None
            return RS.generate_contribution(kp, quorum, 2, 4)

        out, _, _ = ceremony(old, dealer_ops, recipient_ops,
                             deal=deal)
        self.assertEqual([i for i, _ in out.excluded], [2])
        self.assertEqual(out.dealer_quorum, (1, 3, 4))

    def test_unpinned_identity_aborts_not_excludes(self):
        # Transport faults abort: they are not evidence against a
        # dealer, so no exclusion/retry may paper over them.
        old = old_key()
        dealer_ops = {i: 100 + i for i in range(1, 6)}
        recipient_ops = {i: 200 + i for i in range(1, 5)}
        operator_ids = sorted(set(dealer_ops.values())
                              | set(recipient_ops.values()))
        identities = {i: A.Identity.generate(
            i, secret=50_000 + 977 * i) for i in operator_ids}
        roster = A.Roster.from_identities(
            AR.reshare_roster_context(SESSION), identities)
        identities[201] = A.Identity.generate(201, secret=424_242)
        with self.assertRaises(A.TransportError):
            AR.run_authenticated_reshare(
                list(old.key_packages), 2, 4, roster=roster,
                identities=identities, session_id=SESSION,
                dealer_operator_ids=dealer_ops,
                recipient_operator_ids=recipient_ops)

    def test_roster_context_must_bind_this_ceremony(self):
        old = old_key()
        dealer_ops = {i: 100 + i for i in range(1, 6)}
        recipient_ops = {i: 200 + i for i in range(1, 5)}
        operator_ids = sorted(set(dealer_ops.values())
                              | set(recipient_ops.values()))
        identities = {i: A.Identity.generate(
            i, secret=50_000 + 977 * i) for i in operator_ids}
        # A DKG roster over the same session bytes is not a
        # resharing roster.
        roster = A.Roster.from_identities(
            A.dkg_roster_context(SESSION), identities)
        with self.assertRaises(A.TransportError):
            AR.run_authenticated_reshare(
                list(old.key_packages), 2, 4, roster=roster,
                identities=identities, session_id=SESSION,
                dealer_operator_ids=dealer_ops,
                recipient_operator_ids=recipient_ops)

    def test_operator_map_faults_refused(self):
        old = old_key()
        dealer_ops = {i: 100 + i for i in range(1, 6)}
        # One operator holding two new shares.
        with self.assertRaises(A.TransportError):
            ceremony(old, dealer_ops,
                     {1: 201, 2: 201, 3: 203, 4: 204})
        # Missing recipient index.
        with self.assertRaises(A.TransportError):
            ceremony(old, dealer_ops, {1: 201, 2: 202, 3: 203})
        # Missing dealer index for an available old package.
        with self.assertRaises(A.TransportError):
            ceremony(old, {i: 100 + i for i in range(1, 5)},
                     {i: 200 + i for i in range(1, 5)})


class TestSubsharePayloadBinding(unittest.TestCase):
    """One dealer -> one recipient channel, attacked directly."""

    def setUp(self):
        self.old = old_key()
        self.quorum = (1, 2, 3)
        self.contribution = RS.generate_contribution(
            self.old.key_package(1), self.quorum, 2, 4)
        self.public_hash = AR.subshare_public_hash(
            self.contribution, self.quorum, self.old.public, 2, 4)
        self.identities = {
            i: A.Identity.generate(i, secret=50_000 + 977 * i)
            for i in (101, 102, 201)}
        self.roster = A.Roster.from_identities(
            AR.reshare_roster_context(SESSION), self.identities)

    def open(self, dealer_op=101, recipient_op=201):
        return A.open_authenticated_channel(
            self.identities[dealer_op],
            self.identities[recipient_op], self.roster,
            expected_peer_id=dealer_op)

    def send(self, dealer_ch):
        return AR.send_subshare(
            dealer_ch, SESSION, self.contribution, 1,
            dealer_operator_id=101, public_hash=self.public_hash)

    def receive(self, recipient_ch, frame, **overrides):
        kwargs = dict(
            session_id=SESSION, expected_dealer_index=1,
            expected_recipient_index=1,
            expected_dealer_operator_id=101,
            expected_recipient_operator_id=201,
            expected_public_hash=self.public_hash)
        kwargs.update(overrides)
        return AR.receive_subshare(recipient_ch, frame, **kwargs)

    def test_honest_delivery(self):
        dealer_ch, recipient_ch = self.open()
        frame = self.send(dealer_ch)
        self.assertNotIn(
            self.contribution.subshares[1].to_bytes(32, "big"),
            frame)
        self.assertEqual(self.receive(recipient_ch, frame),
                         self.contribution.subshares[1])

    def test_wrong_session_recipient_and_transcript_refused(self):
        for overrides in (
                dict(session_id=b"other-session"),
                dict(expected_recipient_index=2),
                dict(expected_dealer_index=2),
                dict(expected_public_hash=hashlib.sha256(
                    b"x").digest())):
            dealer_ch, recipient_ch = self.open()
            frame = self.send(dealer_ch)
            with self.assertRaises(A.TransportError):
                self.receive(recipient_ch, frame, **overrides)

    def test_quorum_is_bound_into_transcript_hash(self):
        # Same dealer, different quorum: different Lagrange weight,
        # different transcript -- a subshare dealt for one quorum
        # must not be accepted in another.
        other = AR.subshare_public_hash(
            self.contribution, (1, 2, 4), self.old.public, 2, 4)
        self.assertNotEqual(other, self.public_hash)
        dealer_ch, recipient_ch = self.open()
        frame = self.send(dealer_ch)
        with self.assertRaises(A.TransportError):
            self.receive(recipient_ch, frame,
                         expected_public_hash=other)

    def test_other_operators_channel_refused(self):
        # Operator 102's genuine channel cannot deliver dealer 1's
        # subshare: identity comes from the handshake.
        dealer_ch, recipient_ch = self.open(dealer_op=102)
        frame = dealer_ch.send(AR.encode_subshare_payload(
            SESSION, self.contribution, 1, self.public_hash))
        with self.assertRaises(A.TransportError):
            self.receive(recipient_ch, frame)

    def test_dealer_cannot_send_anothers_subshare(self):
        dealer_ch, _ = self.open(dealer_op=102)
        with self.assertRaises(A.TransportError):
            AR.send_subshare(
                dealer_ch, SESSION, self.contribution, 1,
                dealer_operator_id=101,
                public_hash=self.public_hash)

    def test_tampered_and_replayed_frames_refused(self):
        dealer_ch, recipient_ch = self.open()
        frame = self.send(dealer_ch)
        tampered = frame[:-1] + bytes([frame[-1] ^ 1])
        with self.assertRaises(A.TransportError):
            self.receive(recipient_ch, tampered)
        # Genuine frame still accepted after the attack, then a
        # replay of it is refused by strict sequencing.
        self.assertEqual(self.receive(recipient_ch, frame),
                         self.contribution.subshares[1])
        with self.assertRaises(A.TransportError):
            self.receive(recipient_ch, frame)



class TestCrashingDealerRegressions(unittest.TestCase):
    """2026-12-18 probe: a crashing dealer crashed the
    authenticated ceremony instead of being excluded; transport
    faults still abort (they never pass through the deal hook)."""

    def test_crashing_dealer_excluded_and_redealt(self):
        old = old_key()
        dealer_ops = {i: 100 + i for i in range(1, 6)}
        recipient_ops = {i: 200 + i for i in range(1, 5)}

        def deal(kp, quorum):
            if kp.index == 1:
                raise RuntimeError("dealer crashed")
            return RS.generate_contribution(kp, quorum, 2, 4)

        out, _, _ = ceremony(old, dealer_ops, recipient_ops,
                             deal=deal)
        self.assertEqual(out.excluded,
                         ((1, "dealer raised RuntimeError"),))
        self.assertEqual(out.dealer_quorum, (2, 3, 4))
        self.assertEqual(out.public.group_point,
                         old.public.group_point)

if __name__ == "__main__":
    unittest.main()
