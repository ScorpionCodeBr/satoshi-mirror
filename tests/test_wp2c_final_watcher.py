"""WP2c final-leg watcher tests.

The watcher exists because the acceptance run's first
throwaway watcher died on a network timeout. These tests pin
the replacement's contract: network failure is retried,
never fatal; broadcast happens only once the BIP 68 delay
has elapsed; a staging output spent by anyone else aborts;
an already-known final is never rebroadcast.
"""

import json
import os
import sys
import tempfile
import unittest
import urllib.error

sys.path.insert(0, os.path.join(
    os.path.dirname(__file__), "..", "prototype"))
sys.path.insert(0, os.path.dirname(__file__))

import test_signet as F  # noqa: E402
import wp2c_final_watcher as W  # noqa: E402

TRIGGER_HEIGHT = 335_323
DELAY = F.STAGING_DELAY


def make_vault():
    raw = F.raw_staging_spend("final")
    evidence = F.validate_staging(raw, path="final")
    return {
        "trigger_txid": F.TXID,
        "staging_address": F.STAGING_ADDR,
        "staging_sats": F.STAGING_SATS,
        "destination_address": F.OWNER_PAYOUT_P2WPKH,
        "delay_blocks": DELAY,
        "final_raw": raw,
        "final_txid": evidence["txid"],
        "user_pubkey": F.USER_PUBKEY,
        "hp_pubkey": F.HP_PUBKEY,
        "recovery_pubkey": F.RECOVERY_KEY.hex(),
    }


class FakeClient:
    def __init__(self, tip, final_status=None,
                 outspend=None, trigger_status=None,
                 fail_polls=0):
        self.tip = tip
        self.final_status = final_status
        self.outspend_result = outspend or {"spent": False}
        self.trigger_status = trigger_status or {
            "confirmed": True, "block_height": TRIGGER_HEIGHT,
            "block_hash": "ef" * 32}
        self.fail_polls = fail_polls
        self.broadcasts = 0
        self.vault = None

    def _maybe_fail(self):
        if self.fail_polls:
            self.fail_polls -= 1
            raise urllib.error.URLError("timed out")

    def tip_height(self):
        self._maybe_fail()
        return self.tip

    def tx_status(self, txid):
        self._maybe_fail()
        if self.vault and txid == self.vault["final_txid"]:
            # mempool.space answers {"confirmed": false} for
            # unknown txids too; existence is tx_known's job.
            return ({"confirmed": False}
                    if self.final_status is None
                    else self.final_status)
        return self.trigger_status

    def tx_known(self, txid):
        self._maybe_fail()
        return bool(self.vault
                    and txid == self.vault["final_txid"]
                    and self.final_status is not None)

    def outspend(self, txid, vout):
        self._maybe_fail()
        return self.outspend_result

    def broadcast_final(self, vault):
        self.broadcasts += 1
        return {"txid": vault["final_txid"], "broadcast": True}


class TestFinalWatcher(unittest.TestCase):
    def setUp(self):
        self.vault = make_vault()
        self.logs = []

    def client(self, **kw):
        fake = FakeClient(**kw)
        fake.vault = self.vault
        return fake

    def check(self, fake):
        return W.check_once(fake, self.vault,
                            log=self.logs.append)

    def test_earliest_tip_is_trigger_plus_delay_minus_one(self):
        self.assertEqual(
            W.earliest_broadcast_tip(335_323, 6), 335_328)

    def test_waits_before_delay_elapses(self):
        fake = self.client(
            tip=W.earliest_broadcast_tip(TRIGGER_HEIGHT,
                                         DELAY) - 1)
        state, _ = self.check(fake)
        self.assertEqual(state, "waiting")
        self.assertEqual(fake.broadcasts, 0)

    def test_broadcasts_once_delay_elapses(self):
        fake = self.client(
            tip=W.earliest_broadcast_tip(TRIGGER_HEIGHT,
                                         DELAY))
        state, _ = self.check(fake)
        self.assertEqual(state, "broadcast")
        self.assertEqual(fake.broadcasts, 1)

    def test_clawback_spend_aborts(self):
        fake = self.client(
            tip=999_999,
            outspend={"spent": True, "txid": "cd" * 32})
        with self.assertRaises(W.WatcherError):
            self.check(fake)
        self.assertEqual(fake.broadcasts, 0)

    def test_known_unconfirmed_final_not_rebroadcast(self):
        fake = self.client(tip=999_999,
                           final_status={"confirmed": False})
        state, _ = self.check(fake)
        self.assertEqual(state, "broadcast")
        self.assertEqual(fake.broadcasts, 0)

    def test_confirmed_final_is_done(self):
        fake = self.client(
            tip=999_999,
            final_status={"confirmed": True,
                          "block_height": 335_329,
                          "block_hash": "ef" * 32})
        state, detail = self.check(fake)
        self.assertEqual(state, "confirmed")
        self.assertEqual(detail["block_height"], 335_329)

    def test_network_timeouts_are_retried_not_fatal(self):
        # The failure that killed the throwaway watcher: a
        # poll timeout must back off and keep watching.
        fake = self.client(
            tip=999_999, fail_polls=3,
            final_status={"confirmed": True,
                          "block_height": 335_329,
                          "block_hash": "ef" * 32})
        sleeps = []
        detail = W.watch(fake, self.vault, poll_secs=5,
                         sleep=sleeps.append,
                         log=self.logs.append)
        self.assertEqual(detail["block_height"], 335_329)
        self.assertEqual(sleeps, [5, 10, 20])

    def test_load_vault_validates_and_binds_txid(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            with open(path, "w") as handle:
                json.dump({"b": self.vault}, handle)
            loaded = W.load_vault(path, "b")
            self.assertEqual(loaded["final_txid"],
                             self.vault["final_txid"])
            bad = dict(self.vault, final_txid="00" * 32)
            with open(path, "w") as handle:
                json.dump({"b": bad}, handle)
            with self.assertRaises(W.WatcherError):
                W.load_vault(path, "b")


class _Response:
    def __init__(self, body, url):
        self.body, self.url = body, url

    def read(self, size=-1):
        return self.body[:size] if size > 0 else self.body

    def geturl(self):
        return self.url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


def canned_client(body, url=None):
    def opener(request, timeout=None):
        return _Response(body, url or request.full_url)
    return W.SignetClient(opener=opener)


class TestMalformedApiAnswers(unittest.TestCase):
    """2026-12-18 adversarial round, fakes only: a malformed
    API answer is a poll failure to retry, never a chain fact
    and never fatal. Every case below was reproduced against
    the original: ``confirmed: "false"`` wrote a confirmed
    result file, a ``true``/``NaN`` trigger height broadcast
    142 blocks early, one maintenance page killed the watch,
    and any HTTP 200 read as the final being known."""

    setUp = TestFinalWatcher.setUp
    client = TestFinalWatcher.client
    check = TestFinalWatcher.check

    def test_truthy_or_unpinned_confirmation_is_retried(self):
        for status in ({"confirmed": "false"},
                       {"confirmed": 1},
                       {"confirmed": True},
                       {"confirmed": True, "block_height": True,
                        "block_hash": "zz"},
                       {"confirmed": True,
                        "block_height": 10 ** 12,
                        "block_hash": "ef" * 32},
                       {"confirmed": True,
                        "block_height": 335_329},
                       [], "confirmed"):
            fake = self.client(tip=335_328, final_status=status)
            with self.assertRaises(W.ApiAnswerError):
                self.check(fake)
            self.assertEqual(fake.broadcasts, 0)

    def test_confirmation_above_the_tip_is_inconsistent(self):
        fake = self.client(
            tip=335_328,
            final_status={"confirmed": True,
                          "block_height": 400_000,
                          "block_hash": "ef" * 32})
        with self.assertRaises(W.ApiAnswerError):
            self.check(fake)

    def test_fake_confirmation_writes_no_result_and_retries(self):
        fake = self.client(tip=335_328,
                           final_status={"confirmed": "false"})
        real_status = fake.tx_status
        polls = []

        def flaky(txid):
            polls.append(txid)
            if len(polls) > 1:
                fake.final_status = {
                    "confirmed": True, "block_height": 335_328,
                    "block_hash": "ef" * 32}
            return real_status(txid)

        fake.tx_status = flaky
        with tempfile.TemporaryDirectory() as tmp:
            result = os.path.join(tmp, "result.json")
            detail = W.watch(fake, self.vault,
                             result_path=result, poll_secs=5,
                             sleep=lambda secs: None,
                             log=self.logs.append)
            self.assertEqual(detail["block_height"], 335_328)
            with open(result) as handle:
                self.assertEqual(json.load(handle)["block_hash"],
                                 "ef" * 32)

    def test_trigger_height_tricks_never_broadcast_early(self):
        # Tip 335,324 is 142 blocks before the earliest tip
        # (335,323 + 144 - 1); true and JSON NaN both broadcast.
        for status in ({"confirmed": True, "block_height": True,
                        "block_hash": "ef" * 32},
                       {"confirmed": True,
                        "block_height": float("nan"),
                        "block_hash": "ef" * 32},
                       {"confirmed": True,
                        "block_height": 335_323.9,
                        "block_hash": "ef" * 32},
                       {"confirmed": True,
                        "block_height": "335323",
                        "block_hash": "ef" * 32},
                       {"confirmed": "false", "block_height": 1,
                        "block_hash": "ef" * 32}):
            fake = self.client(tip=335_324, trigger_status=status)
            with self.assertRaises(W.ApiAnswerError):
                self.check(fake)
            self.assertEqual(fake.broadcasts, 0)

    def test_absurd_or_bool_tip_is_retried_not_broadcast_on(self):
        for tip in (10 ** 18, True, 335_466.0, "335466"):
            fake = self.client(tip=tip)
            with self.assertRaises(W.ApiAnswerError):
                self.check(fake)
            self.assertEqual(fake.broadcasts, 0)

    def test_malformed_outspend_retries_clawback_still_aborts(self):
        for spend in ({"spent": "false", "txid": "cd" * 32},
                      {"spent": "false",
                       "txid": self.vault["final_txid"]},
                      {"spent": True},
                      {"spent": True, "txid": 123},
                      {"spent": True, "txid": "0x" + "cd" * 32},
                      [], {}):
            fake = self.client(tip=335_324)
            fake.outspend_result = spend
            with self.assertRaises(W.ApiAnswerError):
                self.check(fake)
            self.assertEqual(fake.broadcasts, 0)
        # A named different spender stays the fatal chain fact,
        # in either hex case; the final itself is just pending.
        fake = self.client(tip=335_324, outspend={
            "spent": True, "txid": ("cd" * 32).upper()})
        with self.assertRaises(W.WatcherError):
            self.check(fake)
        fake = self.client(tip=335_324, outspend={
            "spent": True,
            "txid": self.vault["final_txid"].upper()})
        self.assertEqual(self.check(fake)[0], "broadcast")
        self.assertEqual(fake.broadcasts, 0)

    def test_client_tip_spellings_and_transport_are_retryable(self):
        self.assertEqual(canned_client(b"335328\n").tip_height(),
                         335_328)
        for body in (b"<html>maintenance</html>", b"", b"0335328",
                     b"1000000000000000000", b"9" * 5000,
                     b"9" * 1_000_001):
            with self.assertRaises(W.ApiAnswerError):
                canned_client(body).tip_height()
        with self.assertRaises(W.ApiAnswerError):
            canned_client(b"335328",
                          url="https://elsewhere.example/x"
                          ).tip_height()

    def test_tx_known_binds_the_answered_txid(self):
        final = self.vault["final_txid"]
        self.assertTrue(canned_client(json.dumps(
            {"txid": final.upper()}).encode()).tx_known(final))
        for body in (json.dumps({"txid": "cd" * 32}).encode(),
                     b'{"error": "not found"}',
                     b"<html>ok</html>", b"[]"):
            with self.assertRaises(W.ApiAnswerError):
                canned_client(body).tx_known(final)

        def not_found(request, timeout=None):
            raise urllib.error.HTTPError(
                request.full_url, 404, "nf", {}, None)

        self.assertFalse(W.SignetClient(
            opener=not_found).tx_known(final))

    def test_load_vault_types_and_hex_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")

            def load(vault):
                with open(path, "w") as handle:
                    json.dump({"b": vault}, handle)
                return W.load_vault(path, "b")

            for vault in (dict(self.vault, final_txid=123),
                          dict(self.vault, final_txid="0x"
                               + self.vault["final_txid"]),
                          list(W.REQUIRED_FIELDS),
                          " ".join(W.REQUIRED_FIELDS)):
                with self.assertRaises(W.WatcherError):
                    load(vault)
            loaded = load(dict(
                self.vault,
                trigger_txid=self.vault["trigger_txid"].upper(),
                final_txid=self.vault["final_txid"].upper()))
            self.assertEqual(loaded["trigger_txid"],
                             self.vault["trigger_txid"])
            self.assertEqual(loaded["final_txid"],
                             self.vault["final_txid"])

    def test_poll_interval_must_be_a_positive_int(self):
        for poll_secs in (0, -1, True, "60", 0.5):
            with self.assertRaises(W.WatcherError):
                W.watch(self.client(tip=335_324), self.vault,
                        poll_secs=poll_secs,
                        sleep=lambda secs: None,
                        log=self.logs.append, max_polls=1)


if __name__ == "__main__":
    unittest.main()
