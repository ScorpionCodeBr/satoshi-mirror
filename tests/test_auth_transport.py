"""Authenticated transport + ChillDKG share delivery over it.

Deterministic throwaway identity secrets and DKG polynomials only;
nothing here is, or may become, a real oracle or transport key.
"""

import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "prototype"))

import auth_transport as A  # noqa: E402
import chilldkg as D  # noqa: E402
import frost_oracle as F  # noqa: E402
import ledger as L  # noqa: E402

NOW = 1_766_000_000
CONTEXT = b"auth-transport-test"
SESSION = b"ceremony-session-1"


def identities(ids):
    return {i: A.Identity.generate(i, secret=50_000 + 977 * i)
             for i in ids}


def roster_for(ids, context=CONTEXT):
    ids_map = identities(ids)
    return ids_map, A.Roster.from_identities(context, ids_map)


def open_pair(ids=(1, 2, 3), initiator=1, responder=2):
    ids_map, roster = roster_for(ids)
    init_ch, resp_ch = A.open_authenticated_channel(
        ids_map[initiator], ids_map[responder], roster)
    return ids_map, roster, init_ch, resp_ch


class TestHandshake(unittest.TestCase):
    def test_honest_handshake_both_directions(self):
        _, _, init_ch, resp_ch = open_pair()
        # Sender identity is handshake-derived on both ends.
        self.assertEqual((init_ch.local_id, init_ch.peer_id), (1, 2))
        self.assertEqual((resp_ch.local_id, resp_ch.peer_id), (2, 1))
        self.assertEqual(init_ch.session_id, resp_ch.session_id)
        frame = init_ch.send(b"share material")
        self.assertNotIn(b"share material", frame)
        self.assertEqual(resp_ch.receive(frame), b"share material")
        reply = resp_ch.send(b"ack")
        self.assertEqual(init_ch.receive(reply), b"ack")
        # Empty and larger payloads round-trip too.
        self.assertEqual(resp_ch.receive(init_ch.send(b"")), b"")
        blob = bytes(range(256)) * 8
        self.assertEqual(resp_ch.receive(init_ch.send(blob)), blob)

    def test_impersonator_with_unpinned_key_fails(self):
        ids_map, roster = roster_for((1, 2, 3))
        attacker = A.Identity.generate(1, secret=999_999)
        initiator = A.HandshakeInitiator(attacker, roster, 2)
        responder = A.HandshakeResponder(ids_map[2], roster,
                                         expected_peer_id=1)
        with self.assertRaises(A.TransportError):
            responder.respond(initiator.hello())

    def test_claiming_another_participants_id_fails(self):
        # Participant 3's real key, but claiming to be participant 1.
        ids_map, roster = roster_for((1, 2, 3))
        impostor = A.Identity(1, ids_map[3]._secret)
        initiator = A.HandshakeInitiator(impostor, roster, 2)
        responder = A.HandshakeResponder(ids_map[2], roster,
                                         expected_peer_id=1)
        with self.assertRaises(A.TransportError):
            responder.respond(initiator.hello())

    def test_wrong_expected_peer_fails_even_if_pinned(self):
        # Genuine participant 3 cannot open a channel where the
        # responder expects dealer 1.
        ids_map, roster = roster_for((1, 2, 3))
        initiator = A.HandshakeInitiator(ids_map[3], roster, 2)
        responder = A.HandshakeResponder(ids_map[2], roster,
                                         expected_peer_id=1)
        with self.assertRaises(A.TransportError):
            responder.respond(initiator.hello())

    def test_impersonated_responder_fails(self):
        ids_map, roster = roster_for((1, 2, 3))
        attacker = A.Identity.generate(2, secret=888_888)
        initiator = A.HandshakeInitiator(ids_map[1], roster, 2)
        responder = A.HandshakeResponder(attacker, roster,
                                         expected_peer_id=1)
        hello2, _ = responder.respond(initiator.hello())
        with self.assertRaises(A.TransportError):
            initiator.finish(hello2)

    def test_non_participant_cannot_initiate(self):
        ids_map, roster = roster_for((1, 2, 3))
        outsider = A.Identity.generate(99, secret=777_777)
        initiator = A.HandshakeInitiator(outsider, roster, 2)
        responder = A.HandshakeResponder(ids_map[2], roster)
        with self.assertRaises(A.TransportError):
            responder.respond(initiator.hello())

    def test_different_roster_context_fails(self):
        ids_map, roster = roster_for((1, 2, 3))
        other = A.Roster.from_identities(b"other-context", ids_map)
        initiator = A.HandshakeInitiator(ids_map[1], other, 2)
        responder = A.HandshakeResponder(ids_map[2], roster,
                                         expected_peer_id=1)
        with self.assertRaises(A.TransportError):
            responder.respond(initiator.hello())

    def test_handshake_messages_are_not_interchangeable(self):
        ids_map, roster = roster_for((1, 2, 3))
        initiator = A.HandshakeInitiator(ids_map[1], roster, 2)
        hello1 = initiator.hello()
        with self.assertRaises(A.TransportError):
            initiator.finish(hello1)  # hello1 is not a reply
        responder = A.HandshakeResponder(ids_map[2], roster,
                                         expected_peer_id=1)
        hello2, _ = responder.respond(hello1)
        with self.assertRaises(A.TransportError):
            A.HandshakeResponder(ids_map[2], roster).respond(hello2)


class TestChannelAttacks(unittest.TestCase):
    def test_tampered_frame_fails_without_advancing_state(self):
        _, _, init_ch, resp_ch = open_pair()
        frame = init_ch.send(b"genuine")
        relay = A.AdversarialRelay()
        relay.enqueue(frame)
        relay.tamper_next(offset=20)  # inside the ciphertext
        with self.assertRaises(A.TransportError):
            relay.deliver_next(resp_ch)
        self.assertEqual(resp_ch.next_recv_seq, 0)
        # The genuine frame is still acceptable afterwards.
        self.assertEqual(resp_ch.receive(frame), b"genuine")

    def test_tampered_mac_and_truncation_fail(self):
        _, _, init_ch, resp_ch = open_pair()
        frame = init_ch.send(b"genuine")
        bad_mac = frame[:-1] + bytes([frame[-1] ^ 1])
        for bad in (bad_mac, frame[:-1], frame[:10],
                    frame + b"trailing"):
            with self.assertRaises(A.TransportError):
                resp_ch.receive(bad)
        self.assertEqual(resp_ch.next_recv_seq, 0)
        self.assertEqual(resp_ch.receive(frame), b"genuine")

    def test_replay_fails(self):
        _, _, init_ch, resp_ch = open_pair()
        frame = init_ch.send(b"once only")
        relay = A.AdversarialRelay()
        relay.enqueue(frame)
        relay.duplicate_next()
        self.assertEqual(relay.deliver_next(resp_ch), b"once only")
        with self.assertRaises(A.TransportError):
            relay.deliver_next(resp_ch)
        self.assertEqual(resp_ch.next_recv_seq, 1)

    def test_reorder_fails_then_in_order_succeeds(self):
        _, _, init_ch, resp_ch = open_pair()
        first = init_ch.send(b"first")
        second = init_ch.send(b"second")
        relay = A.AdversarialRelay()
        relay.enqueue(first)
        relay.enqueue(second)
        relay.hold_next()  # second now arrives first
        with self.assertRaises(A.TransportError):
            relay.deliver_next(resp_ch)
        self.assertEqual(resp_ch.next_recv_seq, 0)
        relay.release_held()
        self.assertEqual(relay.deliver_next(resp_ch), b"first")
        # The rejected second frame was consumed by the relay, so
        # deliver the sender's copy: sequence state is intact.
        self.assertEqual(resp_ch.receive(second), b"second")

    def test_drop_stalls_closed_not_open(self):
        _, _, init_ch, resp_ch = open_pair()
        relay = A.AdversarialRelay()
        relay.enqueue(init_ch.send(b"lost"))
        relay.enqueue(init_ch.send(b"after the gap"))
        relay.drop_next()
        with self.assertRaises(A.TransportError):
            relay.deliver_next(resp_ch)
        self.assertEqual(resp_ch.next_recv_seq, 0)

    def test_cross_session_injection_fails(self):
        ids_map, roster, init_ch, resp_ch = open_pair()
        # A second, independent session between the same peers.
        other_init, _ = A.open_authenticated_channel(
            ids_map[1], ids_map[2], roster)
        foreign = other_init.send(b"from another session")
        genuine = init_ch.send(b"genuine")
        with self.assertRaises(A.TransportError):
            resp_ch.receive(foreign)
        self.assertEqual(resp_ch.next_recv_seq, 0)
        self.assertEqual(resp_ch.receive(genuine), b"genuine")

    def test_frame_from_other_direction_fails(self):
        _, _, init_ch, resp_ch = open_pair()
        reflected = resp_ch.send(b"reflection")
        with self.assertRaises(A.TransportError):
            resp_ch.receive(reflected)


class TestDkgShareDelivery(unittest.TestCase):
    """Pair-level adapter attacks on a small 3-of-5 ceremony."""

    T, N = 3, 5

    def setUp(self):
        self.ids = identities(range(1, self.N + 1))
        self.roster = A.Roster.from_identities(
            A.dkg_roster_context(SESSION), self.ids)
        self.contribution = D.generate_contribution(
            1, self.T, self.N,
            polynomial=[10_007, 10_107, 10_207])
        self.public_hash = A.contribution_public_hash(
            self.contribution)

    def dealer_channel(self, dealer=1, recipient=2):
        return A.open_authenticated_channel(
            self.ids[dealer], self.ids[recipient], self.roster,
            expected_peer_id=dealer)

    def receive(self, channel, frame, **overrides):
        kwargs = {"session_id": SESSION, "expected_dealer_id": 1,
                  "expected_public_hash": self.public_hash}
        kwargs.update(overrides)
        return A.receive_dkg_share(channel, frame, **kwargs)

    def test_honest_share_delivery(self):
        dealer_ch, recipient_ch = self.dealer_channel()
        frame = A.send_dkg_share(dealer_ch, SESSION,
                                 self.contribution)
        share = self.receive(recipient_ch, frame)
        self.assertEqual(share, self.contribution.shares[2])

    def test_impersonated_dealer_cannot_deliver(self):
        attacker = A.Identity.generate(1, secret=999_999)
        initiator = A.HandshakeInitiator(attacker, self.roster, 2)
        responder = A.HandshakeResponder(self.ids[2], self.roster,
                                         expected_peer_id=1)
        with self.assertRaises(A.TransportError):
            responder.respond(initiator.hello())

    def test_non_participant_cannot_deliver(self):
        outsider = A.Identity.generate(42, secret=666_666)
        initiator = A.HandshakeInitiator(outsider, self.roster, 2)
        responder = A.HandshakeResponder(self.ids[2], self.roster,
                                         expected_peer_id=1)
        with self.assertRaises(A.TransportError):
            responder.respond(initiator.hello())

    def test_other_participants_channel_is_not_the_dealers(self):
        # Participant 3 delivers dealer 1's payload over its own
        # genuine channel: refused on channel identity alone.
        other_ch, recipient_ch = self.dealer_channel(dealer=3)
        payload = A.encode_share_payload(SESSION,
                                         self.contribution, 2)
        frame = other_ch.send(payload)
        with self.assertRaises(A.TransportError):
            self.receive(recipient_ch, frame)
        self.assertEqual(recipient_ch.next_recv_seq, 0)

    def test_relay_tamper_and_replay_fail_closed(self):
        dealer_ch, recipient_ch = self.dealer_channel()
        frame = A.send_dkg_share(dealer_ch, SESSION,
                                 self.contribution)
        relay = A.AdversarialRelay()
        relay.enqueue(frame)
        relay.tamper_next(offset=25)
        with self.assertRaises(A.TransportError):
            self.receive(recipient_ch, relay.take_next())
        self.assertEqual(recipient_ch.next_recv_seq, 0)
        share = self.receive(recipient_ch, frame)
        self.assertEqual(share, self.contribution.shares[2])
        with self.assertRaises(A.TransportError):
            self.receive(recipient_ch, frame)  # replay

    def test_payload_bound_to_session_and_recipient(self):
        dealer_ch, recipient_ch = self.dealer_channel()
        wrong_session = dealer_ch.send(A.encode_share_payload(
            b"another-session", self.contribution, 2))
        with self.assertRaises(A.TransportError):
            self.receive(recipient_ch, wrong_session)

        dealer_ch, recipient_ch = self.dealer_channel()
        wrong_recipient = dealer_ch.send(A.encode_share_payload(
            SESSION, self.contribution, 3))
        with self.assertRaises(A.TransportError):
            self.receive(recipient_ch, wrong_recipient)

        dealer_ch, recipient_ch = self.dealer_channel()
        frame = A.send_dkg_share(dealer_ch, SESSION,
                                 self.contribution)
        with self.assertRaises(A.TransportError):
            self.receive(
                recipient_ch, frame,
                expected_public_hash=hashlib.sha256(b"x").digest())


class TestAuthenticatedCeremony(unittest.TestCase):
    """Honest 7-of-11 ceremony, the ORACLE_SPEC parameters."""

    T, N = 7, 11

    @classmethod
    def setUpClass(cls):
        cls.ids = identities(range(1, cls.N + 1))
        cls.roster = A.Roster.from_identities(
            A.dkg_roster_context(SESSION), cls.ids)
        contributions = [D.generate_contribution(
            d, cls.T, cls.N,
            polynomial=[10000 * d + 100 * j + 7
                        for j in range(cls.T)])
            for d in range(1, cls.N + 1)]
        cls.out = A.run_authenticated_dkg(
            cls.roster, cls.ids, SESSION, cls.T, cls.N,
            contributions=contributions)

    def test_all_qualify_and_shares_verify(self):
        self.assertEqual(self.out.qualified_dealers,
                         tuple(range(1, self.N + 1)))
        self.assertEqual(self.out.disqualified, ())
        for kp in self.out.key_packages:
            self.assertTrue(F.verify_share(kp.index, kp.share,
                                           self.out.public))

    def test_signs_attestation_through_existing_verifier(self):
        attestation = {"asset": "mSPY", "price_usd_cents": 72_436,
                       "confidence_bps": 5, "kind": "official_close",
                       "window_secs": 0, "source": "test-source",
                       "observed_at_unix": NOW - 60,
                       "expires_at_unix": NOW + 3600}
        signers = [self.out.key_package(i) for i in range(1, 8)]
        signed = F.sign_attestation(self.out.public, signers,
                                    attestation)
        self.assertEqual(signed["oracle_pubkey"],
                         self.out.public.group_xonly.hex())
        verified = L.verify_attestation(
            signed, self.out.public.group_xonly.hex(), NOW)
        self.assertEqual(verified["asset"], "mSPY")

    def test_unpinned_identity_aborts_ceremony(self):
        bad_ids = dict(self.ids)
        bad_ids[4] = A.Identity.generate(4, secret=555_555)
        with self.assertRaises(A.TransportError):
            A.run_authenticated_dkg(self.roster, bad_ids, SESSION,
                                    self.T, self.N)

    def test_roster_not_bound_to_session_aborts(self):
        other_roster = A.Roster.from_identities(CONTEXT, self.ids)
        with self.assertRaises(A.TransportError):
            A.run_authenticated_dkg(other_roster, self.ids, SESSION,
                                    self.T, self.N)



class TestRosterKeyBindingRegressions(unittest.TestCase):
    """2026-12-18 maintenance probe regressions."""

    def test_negated_key_cannot_be_a_second_participant(self):
        # P and -P have secrets s and N-s: pinning both let the
        # holder of participant 1's secret alone open a channel
        # as participant 2 (peer_seen=2, message delivered).
        secret = 123_456_789
        one = A.Identity(1, secret)
        negated = A.Identity(2, F._N - secret)
        self.assertEqual(one.public_bytes[1:],
                         negated.public_bytes[1:])
        with self.assertRaises(A.TransportError):
            A.Roster.from_identities(
                b"ctx", {1: one, 2: negated,
                         3: A.Identity.generate(3, secret=999_331)})

    def test_from_identities_refuses_swapped_ids(self):
        ids_map = identities((1, 2, 3))
        with self.assertRaises(A.TransportError):
            A.Roster.from_identities(
                b"ctx", {1: ids_map[2], 2: ids_map[1],
                         3: ids_map[3]})

    def test_missing_or_float_self_share_is_transport_error(self):
        # A missing self-share crashed with KeyError and a float
        # one slipped the scalar check (1 <= 1.5 < N).
        from dataclasses import replace
        ids_map = identities((1, 2, 3))
        roster = A.Roster.from_identities(
            A.dkg_roster_context(SESSION), ids_map)
        contributions = [D.generate_contribution(
            d, 2, 3, polynomial=[10_000 * d + 7, 100 * d + 3])
            for d in (1, 2, 3)]
        for shares in ({k: v for k, v in
                        contributions[0].shares.items() if k != 1},
                       {**contributions[0].shares, 1: 1.5},
                       {**contributions[0].shares, 1: True}):
            bad = [replace(contributions[0], shares=shares),
                   *contributions[1:]]
            with self.assertRaises(A.TransportError):
                A.run_authenticated_dkg(
                    roster, ids_map, SESSION, 2, 3,
                    contributions=bad)

if __name__ == "__main__":
    unittest.main()
