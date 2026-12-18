"""Response-time regressions (2026-12-18 speed round).

Each test pins a measured pathological cost or the equivalence
of its fix. Time bounds are deliberately generous -- orders of
magnitude above the fixed cost, well below the measured defect
-- so a loaded machine does not flake them; the numbers in the
comments were measured on a loaded shared VM, before and after,
so the ratios matter more than the absolutes.
"""

import hashlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "prototype"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import ledger as L  # noqa: E402
import oracle_fetch as O  # noqa: E402
import signet as S  # noqa: E402
import wp2c_final_watcher as W  # noqa: E402
from prototype.qbtc_wrap import QbtcWrap  # noqa: E402

BOUND = 5.0  # seconds; every fixed path below runs in ms


def _timed(fn):
    start = time.perf_counter()
    try:
        return fn(), time.perf_counter() - start
    except Exception as exc:  # noqa: BLE001 - refusal is the result
        return exc, time.perf_counter() - start


class TestCurveInverseEquivalence(unittest.TestCase):
    """pow(x, -1, p) must be the Fermat inverse it replaced."""

    @staticmethod
    def _fermat_add(p1, p2):
        if p1 is None:
            return p2
        if p2 is None:
            return p1
        x1, y1 = p1
        x2, y2 = p2
        if x1 == x2 and y1 != y2:
            return None
        if p1 == p2:
            slope = 3 * x1 * x1 * pow(2 * y1, L._P - 2, L._P) % L._P
        else:
            slope = (y2 - y1) * pow(x2 - x1, L._P - 2, L._P) % L._P
        x3 = (slope * slope - x1 - x2) % L._P
        return (x3, (slope * (x1 - x3) - y1) % L._P)

    def _fermat_mul(self, point, scalar):
        result, addend = None, point
        while scalar:
            if scalar & 1:
                result = self._fermat_add(result, addend)
            addend = self._fermat_add(addend, addend)
            scalar >>= 1
        return result

    def test_same_points_as_fermat(self):
        for scalar in (1, 2, 3, 7, 12_345, L._N - 1,
                       int.from_bytes(hashlib.sha256(b"speed").digest(),
                                      "big") % L._N):
            self.assertEqual(L._point_mul(L._G, scalar),
                             self._fermat_mul(L._G, scalar), scalar)
            self.assertEqual(S._ec_mul(S._EC_G, scalar),
                             self._fermat_mul(L._G, scalar), scalar)
        # Infinity and negation still behave.
        self.assertIsNone(L._point_add(L._G, (L._G[0], L._P - L._G[1])))
        self.assertIsNone(L._point_mul(L._G, 0))
        self.assertEqual(L._point_add(None, L._G), L._G)


class TestAddressCaps(unittest.TestCase):
    def test_base58_valid_corpus_unchanged(self):
        for version, kind in ((0x6F, "p2pkh"), (0xC4, "p2sh")):
            for seed in range(30):
                body = hashlib.sha256(bytes([seed])).digest()[:20]
                address = S._base58check_encode(bytes([version]) + body)
                self.assertEqual(S._legacy_signet_address_type(address),
                                 kind, address)
                broken = address[:-1] + ("z" if address[-1] != "z"
                                         else "y")
                self.assertIsNone(S._legacy_signet_address_type(broken))
        for bad in ("", None, 7, "0" * 34, "1" * 26, "z" * 36,
                    "1" * 25 + "z" * 36):
            self.assertIsNone(S._legacy_signet_address_type(bad), bad)

    def test_base58_huge_refused_fast(self):
        # Was 59.5 s at 180k chars (quadratic big-int fold).
        result, secs = _timed(
            lambda: S._legacy_signet_address_type("z" * 180_000))
        self.assertIsNone(result)
        self.assertLess(secs, BOUND)

    def test_bech32_corpus_unchanged(self):
        for version, size in ((0, 20), (0, 32), (1, 32), (2, 2),
                              (16, 40)):
            program = bytes((i * 37 + size) % 256 for i in range(size))
            address = S.encode_signet_address(version, program)
            self.assertEqual(S.decode_signet_address(address),
                             (version, program), address)
        good = S.encode_signet_address(1, b"\x11" * 32)
        for bad in (good[:-1] + "q", "bc1" + good[3:], good.upper(),
                    "tb1q", "tb1" + "q" * 72):
            with self.assertRaises(S.SignetError, msg=bad):
                S.decode_signet_address(bad)

    def test_bech32_checksum_valid_huge_refused_fast(self):
        # Checksum-valid, so the old code reached the quadratic
        # unmasked conversion: 28.5 s at 180,010 chars.
        data = [0] + [31] * 180_000
        hrp = [ord(c) >> 5 for c in "tb"] + [0] + \
            [ord(c) & 31 for c in "tb"]
        polymod = S._bech32_polymod(hrp + data + [0] * 6) ^ 1
        checksum = [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]
        address = "tb1" + "".join(S._BECH32_CHARSET[d]
                                  for d in data + checksum)
        result, secs = _timed(lambda: S.decode_signet_address(address))
        self.assertIsInstance(result, S.SignetError)
        self.assertLess(secs, BOUND)


class TestRawHexCapFirst(unittest.TestCase):
    def test_over_cap_undecoded_and_under_cap_unchanged(self):
        # 20 MB of hex was 3.6 s of scan+decode before the cap.
        result, secs = _timed(lambda: S.parse_raw_tx("aa" * 10_000_000))
        self.assertIsInstance(result, S.SignetError)
        self.assertIn("undecoded", str(result))
        self.assertLess(secs, BOUND)
        for bad, why in (("", "not valid hex"), ("abc", "not valid hex"),
                         ("zz", "not valid hex"), (7, "hex string")):
            with self.assertRaises(S.SignetError) as caught:
                S.parse_raw_tx(bad)
            self.assertIn(why, str(caught.exception))


class TestNasdaqRows(unittest.TestCase):
    @staticmethod
    def _text(rows):
        return json.dumps({"data": {"symbol": "SPY", "tradesTable":
                                    {"rows": rows}}})

    def test_many_rows_and_duplicate(self):
        rows = [{"date": (date(1900, 1, 1)
                          + timedelta(days=i)).strftime("%m/%d/%Y"),
                 "close": "$10.00"} for i in range(15_000)]
        # 645 KB, inside the venue cap; was 35.1 s quadratic.
        result, secs = _timed(lambda: O.parse_nasdaq_json(
            self._text(rows), "mSPY", 2_000_000_000))
        self.assertEqual(result, (date(1941, 1, 25), 1000))
        self.assertLess(secs, 20.0)  # strptime per row is the floor
        rows.append(dict(rows[123]))
        with self.assertRaises(O.OracleError):
            O.parse_nasdaq_json(self._text(rows), "mSPY", 2_000_000_000)


class TestQbtcScaling(unittest.TestCase):
    def test_fifo_order_counter_and_conservation(self):
        wrap = QbtcWrap()
        for i in range(6):
            wrap.mint(f"owner{i % 2}", f"{i:064x}", 0, 100, f"vault{i}")
        wrap.record_vault_loss(f"{0:064x}", 0, 100)  # drain prefix
        wrap.record_vault_loss(f"{2:064x}", 0, 40)
        exit_id = wrap.request_forced_exit(
            "owner0", 50, "payout", 0)["forced_exit_id"]
        self.assertEqual(wrap.circulation(), 600)  # escrow circulates
        out = wrap.burn("owner1", 150, "payout")
        self.assertEqual(out["circulation_sats"], 450)
        wrap.execute_forced_exit(exit_id, 10_000)
        wrap.transfer("owner0", "owner1", 10)
        self.assertTrue(wrap.conservation_check())
        # Oldest backing drained first, exactly as the rescan did:
        # backing was 0/100/60/100/100/100, haircut releases
        # 150*460//600=115 then 50*345//450=38, all from the front.
        self.assertEqual(
            [wrap.lock(f"{i:064x}", 0)["backing_sats"] for i in range(6)],
            [0, 0, 7, 100, 100, 100])

    def test_many_burns_not_quadratic(self):
        # 4,000 one-sat burns were 10.9 s of drained-prefix rescan.
        wrap = QbtcWrap()
        for i in range(4_000):
            wrap.mint(f"owner{i}", f"{i:064x}", 0, 1, f"vault{i}")
        _, secs = _timed(lambda: [wrap.burn(f"owner{i}", 1, "payout")
                                  for i in range(4_000)])
        self.assertLess(secs, BOUND)
        self.assertEqual(wrap.circulation(), 0)
        self.assertTrue(wrap.conservation_check())


class TestHostileJsonRefusals(unittest.TestCase):
    def test_ledger_huge_integer_is_a_refusal(self):
        with self.assertRaises(L.LedgerError):
            L._strict_json_load(
                io.StringIO('{"a": ' + "1" * 5_000 + "}"), "state")

    def test_watcher_deep_and_oversize_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            deep = os.path.join(tmp, "deep.json")
            with open(deep, "w") as handle:
                handle.write("[" * 100_000 + "]" * 100_000)
            with self.assertRaises(W.WatcherError):
                W.load_vault(deep, "b")
            big = os.path.join(tmp, "big.json")
            with open(big, "w") as handle:
                handle.write('{"b": {"pad": "')
                handle.write("a" * (W.MAX_STATE_BYTES + 1))
                handle.write('"}}')
            result, secs = _timed(lambda: W.load_vault(big, "b"))
            self.assertIsInstance(result, W.WatcherError)
            self.assertIn("cap", str(result))
            self.assertLess(secs, BOUND)

    def test_watcher_deep_api_answer_retries(self):
        class Response:
            def __init__(self, url):
                self.url = url

            def read(self, n=-1):
                return (b"[" * 400_000 + b"]" * 400_000)[:n]

            def geturl(self):
                return self.url

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

        client = W.SignetClient(
            opener=lambda req, timeout=None: Response(req.full_url))
        for call in (lambda: client.tx_status("00" * 32),
                     lambda: client.tx_known("00" * 32),
                     lambda: client.outspend("00" * 32, 0)):
            with self.assertRaises(W.ApiAnswerError):
                call()


if __name__ == "__main__":
    unittest.main()
