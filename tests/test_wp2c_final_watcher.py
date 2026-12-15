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
            "confirmed": True, "block_height": TRIGGER_HEIGHT}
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
            return self.final_status or {"confirmed": False}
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
                          "block_height": 335_329})
        state, detail = self.check(fake)
        self.assertEqual(state, "confirmed")
        self.assertEqual(detail["block_height"], 335_329)

    def test_network_timeouts_are_retried_not_fatal(self):
        # The failure that killed the throwaway watcher: a
        # poll timeout must back off and keep watching.
        fake = self.client(
            tip=999_999, fail_polls=3,
            final_status={"confirmed": True,
                          "block_height": 335_329})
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


if __name__ == "__main__":
    unittest.main()
