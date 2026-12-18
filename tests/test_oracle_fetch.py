"""WP3 second-slice tests: live-close fetch + signing (oracle_fetch.py).

Offline: fixture JSON in Nasdaq's exact historical-quote shape. The session
dates are the real December 2026 calendar (10 Dec 2026 was a
Thursday; 11 Dec a Friday), and the SPY close reuses the registry's
8 Dec 2026 figure, US$ 724.36.
"""

import io
import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

import ledger as L  # noqa: E402
import oracle_fetch as O  # noqa: E402

import json

def nasdaq_json(rows, symbol="SPY"):
    return json.dumps({"data": {"symbol": symbol, "tradesTable": {
        "rows": [{"date": d, "close": c, "volume": "1,000",
                  "open": "1", "high": "1", "low": "1"}
                 for d, c in rows]}}})

# Real Nasdaq rows for 7-8 Dec 2026 (SPY close has no $ prefix;
# AAPL's does — the parser must accept both).
FIXTURE = nasdaq_json([("12/08/2026", "724.36"),
                       ("12/07/2026", "723.00")])
# 2026-12-09 12:00 UTC: after the 8 Dec 16:00 ET (= 21:00 UTC) close.
NOW = O.close_unix(date(2026, 12, 8)) + 15 * 3_600


def yahoo_json(rows, symbol="SPY", currency="USD"):
    """Yahoo chart shape: timestamps are the 09:30 ET session
    open (6.5h before the 16:00 close), closes unadjusted
    floats, adjclose present and deliberately different."""
    return json.dumps({"chart": {"error": None, "result": [{
        "meta": {"symbol": symbol, "currency": currency},
        "timestamp": [O.close_unix(d) - 23_400 for d, _ in rows],
        "indicators": {
            "quote": [{"close": [c for _, c in rows]}],
            "adjclose": [{"adjclose": [1.0 for _ in rows]}],
        }}]}})


# Yahoo's 8 Dec 2026 SPY close as served live (float noise and
# all); rounds to the same 72,436 cents Nasdaq published.
YAHOO_FIXTURE = yahoo_json([(date(2026, 12, 7), 723.0),
                            (date(2026, 12, 8), 724.3599853515625)])
SECRET = bytes(31) + b"\x03"  # BIP 340 test vector 0 secret


class TestBip340Sign(unittest.TestCase):
    def test_vector_0_reproduced_exactly(self):
        self.assertEqual(
            O.bip340_pubkey(SECRET).hex(),
            "f9308a019258c31049344f85f89d5229b531c845836f99b08601f113bce036f9")
        sig = O.bip340_sign(SECRET, bytes(32), aux_rand=bytes(32))
        self.assertEqual(
            sig.hex(),
            "e907831f80848d1069a5371b402410364bdf1c5f8307b0084c55f1ce2dca8215"
            "25f66a4a85ea8b71e482a74f382d2ce5ebeee8fdb2172f477df4900d310536c0")

    def test_out_of_range_secret_refused(self):
        with self.assertRaises(O.OracleError):
            O.bip340_sign(bytes(32), bytes(32), aux_rand=bytes(32))


class TestParse(unittest.TestCase):
    def test_latest_close_parsed_to_cents(self):
        session, cents = O.parse_nasdaq_json(FIXTURE, "mSPY", NOW)
        self.assertEqual(session, date(2026, 12, 8))
        self.assertEqual(cents, 72_436)

    def test_close_timestamp_is_1600_new_york(self):
        # December: EST is UTC-5, so 16:00 ET = 21:00 UTC.
        import calendar
        self.assertEqual(
            O.close_unix(date(2026, 12, 8)),
            calendar.timegm((2026, 12, 8, 21, 0, 0, 0, 0, 0)))
        # July: EDT is UTC-4, so 16:00 ET = 20:00 UTC.
        self.assertEqual(
            O.close_unix(date(2026, 7, 8)),
            calendar.timegm((2026, 7, 8, 20, 0, 0, 0, 0, 0)))

    def test_unclosed_bar_refused(self):
        # One hour before the 8 Dec close, the 8 Dec bar is intraday.
        before_close = O.close_unix(date(2026, 12, 8)) - 3_600
        with self.assertRaises(O.OracleError):
            O.parse_nasdaq_json(FIXTURE, "mSPY", before_close)

    def test_unknown_asset_and_garbage_refused(self):
        with self.assertRaises(O.OracleError):
            O.parse_nasdaq_json(FIXTURE, "mNVDA", NOW)
        with self.assertRaises(O.OracleError):
            O.parse_nasdaq_json("nope", "mSPY", NOW)
        with self.assertRaises(O.OracleError):
            O.parse_nasdaq_json(
                nasdaq_json([("12/08/2026", "0")]), "mSPY", NOW)
        with self.assertRaises(O.OracleError):  # wrong symbol
            O.parse_nasdaq_json(
                nasdaq_json([("12/08/2026", "724.36")], symbol="QQQ"),
                "mSPY", NOW)

    def test_half_up_cent_rounding(self):
        _, cents = O.parse_nasdaq_json(
            nasdaq_json([("12/08/2026", "$724.365")]), "mSPY", NOW)
        self.assertEqual(cents, 72_437)

    def test_duplicate_key_and_nan_payloads_refused(self):
        # Regression (2026-12-13): the default JSON parser keeps
        # the last duplicate key, so a row carrying two closes
        # attested the second while a first-wins reader sees the
        # first; NaN constants parsed into floats. Every venue
        # parser now refuses both, and nothing is attested.
        dup_close = (
            '{"data": {"symbol": "SPY", "tradesTable": {"rows": '
            '[{"date": "12/08/2026", "close": "$1.00", '
            '"close": "$724.36"}]}}}')
        with self.assertRaises(O.OracleError):
            O.parse_nasdaq_json(dup_close, "mSPY", NOW)
        with self.assertRaises(O.OracleError):  # not an object
            O.parse_nasdaq_json("[]", "mSPY", NOW)
        dup_symbol = YAHOO_FIXTURE.replace(
            '"symbol": "SPY"', '"symbol": "QQQ", "symbol": "SPY"')
        with self.assertRaises(O.OracleError):
            O.parse_yahoo_json(dup_symbol, "mSPY", date(2026, 12, 8))
        nan_close = YAHOO_FIXTURE.replace("724.3599853515625", "NaN")
        with self.assertRaises(O.OracleError):
            O.parse_yahoo_json(nan_close, "mSPY", date(2026, 12, 8))
        dup_last = btc_ohlc_json(["47500.00"] * 5).replace(
            '"last":', '"last": 1, "last":')
        with self.assertRaises(O.OracleError):
            O.parse_btc_ohlc_json(dup_last, BTC_NOW)
        with self.assertRaises(O.OracleError):  # NaN candle close
            O.parse_coinbase_candles_json(
                coinbase_json(["47500.00"] * 5).replace(
                    "47500.0", "NaN", 1), BTC_NOW)


class TestParserTotalityGate(unittest.TestCase):
    """Malformed venue bytes refuse; they never crash the producer.

    A body inside the 1 MiB cap can nest arrays ~500k deep, and
    the JSON scanner's RecursionError escaped as a traceback;
    a finite-but-astronomical string price ("1e999999") crashed
    the cents quantize with decimal.Overflow. Both reproduced
    14 Dec 2026 -- a crash is not fail-closed, it is an operator
    staring at a traceback with no attestation either way.
    """

    def test_deeply_nested_payload_refused_not_crash(self):
        deep = "[" * 100_000 + "]" * 100_000
        with self.assertRaises(O.OracleError):
            O.parse_btc_ohlc_json(deep, BTC_NOW)
        with self.assertRaises(O.OracleError):
            O.parse_nasdaq_json(deep, "mSPY", NOW)

    def test_astronomical_price_refused_not_crash(self):
        with self.assertRaises(O.OracleError):  # Kraken string VWAP
            O.parse_btc_ohlc_json(
                btc_ohlc_json(["1e999999"] * 5), BTC_NOW)
        with self.assertRaises(O.OracleError):  # Nasdaq string close
            O.parse_nasdaq_json(
                nasdaq_json([("12/08/2026", "$1e999999")]),
                "mSPY", NOW)
        with self.assertRaises(O.OracleError):  # Yahoo numeric close
            O.parse_yahoo_json(
                YAHOO_FIXTURE.replace("724.3599853515625", "1e308"),
                "mSPY", date(2026, 12, 8))
        # The bound is headroom, not a fit: a trillion-dollar
        # print still parses (the spread cap judges it next).
        _, cents = O.parse_nasdaq_json(
            nasdaq_json([("12/08/2026", "$1000000000000.00")]),
            "mSPY", NOW)
        self.assertEqual(cents, 100_000_000_000_000)


class TestSignedAttestation(unittest.TestCase):
    def fetch(self, fixture=FIXTURE, yahoo=YAHOO_FIXTURE, now=NOW):
        def opener(request, timeout=None):
            if "query1.finance.yahoo.com" in request.full_url:
                return io.BytesIO(yahoo.encode())
            self.assertIn("/SPY/historical", request.full_url)
            return io.BytesIO(fixture.encode())
        return O.fetch_signed_attestation("mSPY", SECRET, now,
                                          opener=opener)

    def test_round_trip_verifies_in_ledger(self):
        signed = self.fetch()
        att = L.verify_attestation(
            signed, signed["oracle_pubkey"], NOW, max_age_secs=86_400)
        self.assertEqual(att["price_usd_cents"], 72_436)
        self.assertEqual(att["kind"], "official_close")
        self.assertEqual(att["source"], "nasdaq-yahoo")
        # Exact agreement is a measured spread, floored at 1 bp:
        # 0 means unknown dispersion in this format.
        self.assertEqual(att["confidence_bps"], 1)

    def test_corroborated_close_passes_dispersion_cap(self):
        # The equity leg was refused by any capped policy while
        # it was single-source (confidence 0); corroborated, it
        # passes the same 1% cap the BTCUSD leg passes.
        signed = self.fetch()
        L.verify_attestation(signed, signed["oracle_pubkey"], NOW,
                             max_age_secs=86_400,
                             max_confidence_bps=100)

    def test_small_spread_published_nasdaq_price_attested(self):
        # Yahoo 10 bps over Nasdaq: the spread is published and
        # the attested price stays the Nasdaq official close,
        # never a mean neither vendor printed.
        yahoo = yahoo_json([(date(2026, 12, 8), 725.08)])
        signed = self.fetch(yahoo=yahoo)
        att = signed["attestation"]
        self.assertEqual(att["price_usd_cents"], 72_436)
        self.assertEqual(att["confidence_bps"], 10)
        self.assertEqual(
            O.corroborate_equity_close(72_436, 72_436), (72_436, 1))

    def test_disagreement_or_missing_session_emits_nothing(self):
        # >1% apart: with two sources there is no median to
        # discard against, so the round is skipped.
        with self.assertRaises(O.OracleError):
            self.fetch(yahoo=yahoo_json(
                [(date(2026, 12, 8), 740.00)]))
        # Yahoo has not printed the Nasdaq session yet (stale
        # second source): corroborating 7 Dec proves nothing
        # about the 8 Dec close.
        with self.assertRaises(O.OracleError):
            self.fetch(yahoo=yahoo_json(
                [(date(2026, 12, 7), 724.36)]))
        # Wrong symbol, wrong currency, null close, chart error.
        for bad in (yahoo_json([(date(2026, 12, 8), 724.36)],
                               symbol="QQQ"),
                    yahoo_json([(date(2026, 12, 8), 724.36)],
                               currency="EUR"),
                    yahoo_json([(date(2026, 12, 8), None)]),
                    json.dumps({"chart": {"error": {"code": "x"},
                                          "result": None}}),
                    "nope"):
            with self.assertRaises(O.OracleError):
                O.parse_yahoo_json(bad, "mSPY", date(2026, 12, 8))

    def test_weekend_close_verifies_under_kind_aware_policy(self):
        # Friday 11 Dec close, checked Monday 14 Dec 09:00 ET:
        # ~65.5 hours old. The old flat 24h gate refused it all
        # weekend; the kind-aware default (official close: 96h)
        # accepts it, and expiry (also 96h) agrees.
        friday = date(2026, 12, 11)
        monday_open = O.close_unix(date(2026, 12, 14)) - 6.5 * 3_600
        signed = O.sign_attestation(
            O.build_attestation("mSPY", friday, 72_436), SECRET)
        age_h = (monday_open - signed["attestation"]
                 ["observed_at_unix"]) / 3_600
        self.assertAlmostEqual(age_h, 65.5, places=1)
        self.assertEqual(
            L.default_max_age_secs(signed["attestation"]),
            O.EXPIRY_SECS)
        L.verify_attestation(signed, signed["oracle_pubkey"],
                             int(monday_open))
        # A caller may still impose a tighter policy explicitly.
        with self.assertRaises(L.LedgerError):
            L.verify_attestation(signed, signed["oracle_pubkey"],
                                 int(monday_open), max_age_secs=86_400)
        # Past 96h (Tuesday's close after a Monday holiday) both
        # policy and expiry refuse it.
        too_old = (signed["attestation"]["observed_at_unix"]
                   + O.EXPIRY_SECS + 1)
        with self.assertRaises(L.LedgerError):
            L.verify_attestation(signed, signed["oracle_pubkey"],
                                 too_old)


BTC_NOW = 1_766_000_040  # exactly on a minute boundary


def btc_ohlc_json(vwaps, now=BTC_NOW, drop_start=None):
    """Venue-shaped 1-minute candles ending with the last
    completed minute, plus a still-forming current minute whose
    wild VWAP must never enter the TWAP."""
    newest = now - 60
    starts = [newest - 60 * i for i in range(len(vwaps) - 1, -1, -1)]
    rows = [[s, "1", "1", "1", "1", str(v), "1", 1]
            for s, v in zip(starts, vwaps) if s != drop_start]
    rows.append([now, "1", "1", "1", "1", "1.00", "1", 1])
    return json.dumps({"error": [], "result": {
        "XXBTZUSD": rows, "last": now}})


def coinbase_json(closes, now=BTC_NOW, drop_start=None):
    """Coinbase-shaped candles [time, low, high, open, close,
    volume], newest first, plus a still-forming current minute
    whose wild close must never enter the TWAP."""
    newest = now - 60
    starts = [newest - 60 * i for i in range(len(closes))]
    rows = [[s, 1, 1, 1, float(c), 1]
            for s, c in zip(starts, closes) if s != drop_start]
    rows.insert(0, [now, 1, 1, 1, 1.00, 1])
    return json.dumps(rows)


class TestBtcTwap(unittest.TestCase):
    """BTCUSD collateral leg: 5-minute TWAP for ledger mint."""

    VWAPS = ["47500.00", "47600.00", "47400.00", "47500.00",
             "47600.00"]  # mean US$ 47,520.00

    def test_twap_of_completed_minutes_only(self):
        observed, cents = O.parse_btc_ohlc_json(
            btc_ohlc_json(self.VWAPS), BTC_NOW)
        self.assertEqual(observed, BTC_NOW)
        self.assertEqual(cents, 4_752_000)

    def test_gapped_or_stale_series_refused(self):
        with self.assertRaises(O.OracleError):  # one minute missing
            O.parse_btc_ohlc_json(
                btc_ohlc_json(self.VWAPS, drop_start=BTC_NOW - 180),
                BTC_NOW)
        with self.assertRaises(O.OracleError):  # series is old
            O.parse_btc_ohlc_json(btc_ohlc_json(self.VWAPS),
                                  BTC_NOW + 3_600)
        with self.assertRaises(O.OracleError):  # venue error
            O.parse_btc_ohlc_json(
                json.dumps({"error": ["EGeneral:Invalid arguments"],
                            "result": {}}), BTC_NOW)
        with self.assertRaises(O.OracleError):  # garbage
            O.parse_btc_ohlc_json("nope", BTC_NOW)

    def test_zero_volume_minute_outside_window_ignored(self):
        # Kraken prints VWAP 0.0 for a tradeless minute and
        # returns ~720 candles; one zero-volume minute hours
        # before the 5-minute window refused the whole
        # collateral leg live (15 Dec 2026). Only window
        # minutes are priced, so only their values are judged;
        # a zero inside the window still refuses.
        payload = json.loads(btc_ohlc_json(self.VWAPS))
        payload["result"]["XXBTZUSD"].insert(
            0, [BTC_NOW - 3600, "0", "0", "0", "0", "0.0", "0", 0])
        observed, cents = O.parse_btc_ohlc_json(
            json.dumps(payload), BTC_NOW)
        self.assertEqual(cents, 4_752_000)
        with self.assertRaises(O.OracleError):
            O.parse_btc_ohlc_json(
                btc_ohlc_json(["0.0"] + self.VWAPS[1:]), BTC_NOW)
        rows = json.loads(coinbase_json(["47500.00"] * 5))
        rows.append([BTC_NOW - 3600, 0, 0, 0, 0, 0])
        self.assertEqual(
            O.parse_coinbase_candles_json(json.dumps(rows), BTC_NOW),
            4_750_000)
        with self.assertRaises(O.OracleError):
            O.parse_coinbase_candles_json(
                coinbase_json(["0"] + ["47500.00"] * 4), BTC_NOW)

    def test_signed_btc_attestation_verifies_in_ledger(self):
        # Coinbase closes average US$ 47,567.52 -- 10 bps over
        # the Kraken VWAP TWAP (47,520.00) -- so the attested
        # price is the venue mean and the spread is published,
        # not the old single-source confidence 0.
        def opener(request, timeout=None):
            if "pair=XBTUSD" in request.full_url:
                return io.BytesIO(btc_ohlc_json(self.VWAPS).encode())
            self.assertIn("BTC-USD/candles", request.full_url)
            return io.BytesIO(
                coinbase_json(["47567.52"] * 5).encode())
        signed = O.fetch_signed_attestation(
            "BTCUSD", SECRET, BTC_NOW, opener=opener)
        att = L.verify_attestation(
            signed, signed["oracle_pubkey"], BTC_NOW)
        self.assertEqual(att["asset"], "BTCUSD")
        self.assertEqual(att["kind"], "twap")
        self.assertEqual(att["window_secs"], 300)
        self.assertEqual(att["source"], "kraken-coinbase")
        self.assertEqual(att["confidence_bps"], 10)
        self.assertEqual(att["price_usd_cents"], 4_754_376)
        self.assertEqual(att["expires_at_unix"], BTC_NOW + 600)
        # Measured dispersion passes a 1% capped policy.
        L.verify_attestation(signed, signed["oracle_pubkey"],
                             BTC_NOW, max_confidence_bps=100)
        # Past window+grace the ledger refuses it: the mint-time
        # collateral price cannot be replayed hours later.
        with self.assertRaises(L.LedgerError):
            L.verify_attestation(signed, signed["oracle_pubkey"],
                                 BTC_NOW + 601)

    def test_coinbase_leg_same_window_no_gaps(self):
        cents = O.parse_coinbase_candles_json(
            coinbase_json(["47500.00", "47600.00", "47400.00",
                           "47500.00", "47600.00"]), BTC_NOW)
        self.assertEqual(cents, 4_752_000)
        with self.assertRaises(O.OracleError):  # one minute missing
            O.parse_coinbase_candles_json(
                coinbase_json(["47520.00"] * 5,
                              drop_start=BTC_NOW - 180), BTC_NOW)
        with self.assertRaises(O.OracleError):  # not a list
            O.parse_coinbase_candles_json(
                json.dumps({"message": "error"}), BTC_NOW)

    def test_venue_disagreement_over_1pct_emits_nothing(self):
        # Exactly 100 bps apart attests, confidence 100; past
        # it the round is skipped (no median to discard against
        # with two venues), however fresh both legs are.
        self.assertEqual(O.combine_btc_venues(9_950, 10_050),
                         (10_000, 100))
        with self.assertRaises(O.OracleError):
            O.combine_btc_venues(9_949, 10_051)
        # Identical venues: measured spread floors at 1 bp,
        # never 0 -- 0 means unknown dispersion in this format.
        self.assertEqual(O.combine_btc_venues(4_752_000, 4_752_000),
                         (4_752_000, 1))

        def opener(request, timeout=None):
            if "pair=XBTUSD" in request.full_url:
                return io.BytesIO(btc_ohlc_json(self.VWAPS).encode())
            # ~2% over Kraken: one venue is wrong, and with two
            # venues the producer cannot tell which.
            return io.BytesIO(
                coinbase_json(["48470.40"] * 5).encode())
        with self.assertRaises(O.OracleError):
            O.fetch_signed_attestation(
                "BTCUSD", SECRET, BTC_NOW, opener=opener)


class _RedirectedResponse(io.BytesIO):
    """BytesIO that reports a final URL, like a real response."""

    def __init__(self, body, final_url):
        super().__init__(body)
        self._final_url = final_url

    def geturl(self):
        return self._final_url


class TestVenueRedirectGate(unittest.TestCase):
    """A redirected venue answer is never signed under its name.

    The Signet API got this gate on 2026-12-13; the oracle legs
    still used urllib's redirect-following default, so a 30x to
    another host serving a plausible print attested as
    ``nasdaq-yahoo`` / ``kraken-coinbase`` (reproduced). The 1%
    spread cap bounds how far a redirected leg can move the
    price, but the slug is a provenance claim and must be true.
    """

    def test_redirected_answer_refused_both_legs(self):
        def equity_opener(request, timeout=None):
            if "query1.finance.yahoo.com" in request.full_url:
                return _RedirectedResponse(
                    YAHOO_FIXTURE.encode(), request.full_url)
            return _RedirectedResponse(
                FIXTURE.encode(), "https://attacker.example/spy.json")
        with self.assertRaises(O.OracleError):
            O.fetch_signed_attestation(
                "mSPY", SECRET, NOW, opener=equity_opener)

        def btc_opener(request, timeout=None):
            if "pair=XBTUSD" in request.full_url:
                return _RedirectedResponse(
                    btc_ohlc_json(["47500.00"] * 5).encode(),
                    "http://api.kraken.com/0/public/OHLC"
                    "?pair=XBTUSD&interval=1")
            return _RedirectedResponse(
                coinbase_json(["47500.00"] * 5).encode(),
                request.full_url)
        with self.assertRaises(O.OracleError):
            O.fetch_signed_attestation(
                "BTCUSD", SECRET, BTC_NOW, opener=btc_opener)

    def test_matching_final_url_attests_and_default_no_redirect(self):
        # A response whose final URL is the requested venue URL
        # (the live shape, verified 13 Dec 2026: no venue
        # redirects) attests exactly as before.
        def opener(request, timeout=None):
            body = (YAHOO_FIXTURE
                    if "query1.finance.yahoo.com" in request.full_url
                    else FIXTURE)
            return _RedirectedResponse(body.encode(),
                                       request.full_url)
        signed = O.fetch_signed_attestation(
            "mSPY", SECRET, NOW, opener=opener)
        self.assertEqual(signed["attestation"]["source"],
                         "nasdaq-yahoo")
        # The default opener refuses redirects instead of
        # following them, and an injected opener passes through.
        handler = O._NoRedirectHandler()
        self.assertIsNone(handler.redirect_request(
            None, None, 302, "Found", {},
            "https://attacker.example/"))
        self.assertIs(O._resolve_opener(opener), opener)
        self.assertIsNotNone(O._resolve_opener(None))


class TestVenueResponseBounds(unittest.TestCase):
    """Venue bodies are size- and time-bounded before parsing.

    Every content gate ran after ``response.read()`` buffered the
    whole stream, so a compromised/broken venue could exhaust
    memory with an unbounded body, and the per-recv socket
    timeout let a slow drip hold the producer open indefinitely
    (both reproduced with a 5 MiB fixture body). Live answers
    measured 14 Dec 2026 are all under 60 KB; the 1 MiB cap is
    headroom, not a fit.
    """

    def test_oversized_venue_answer_refused_both_legs(self):
        big = b"x" * (O.MAX_VENUE_RESPONSE_BYTES + 1)
        with self.assertRaises(O.OracleError):
            O.fetch_signed_attestation(
                "mSPY", SECRET, NOW,
                opener=lambda req, timeout=None: io.BytesIO(big))
        with self.assertRaises(O.OracleError):
            O.fetch_signed_attestation(
                "BTCUSD", SECRET, BTC_NOW,
                opener=lambda req, timeout=None: io.BytesIO(big))

    def test_slow_drip_refused_by_total_deadline(self):
        now = [0.0]

        class Drip:
            def read1(self, size=-1):
                now[0] += O.FETCH_DEADLINE_SECS / 2 + 1
                return b"x"

        with self.assertRaises(O.OracleError):
            O._read_bounded(Drip(), "https://venue.example/",
                            _clock=lambda: now[0])

    def test_invalid_utf8_refused_not_replaced(self):
        with self.assertRaises(O.OracleError):
            O.fetch_signed_attestation(
                "mSPY", SECRET, NOW,
                opener=lambda req, timeout=None: io.BytesIO(
                    b'{"data": "\xff"}'))

    def test_body_at_cap_still_reads(self):
        body = b"x" * O.MAX_VENUE_RESPONSE_BYTES
        self.assertEqual(
            O._read_bounded(io.BytesIO(body), "https://v.example/"),
            body)


class TestKeyFile(unittest.TestCase):
    def test_create_0600_and_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "sub", "key.hex")
            secret = O.load_or_create_key(path)
            self.assertEqual(len(secret), 32)
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            self.assertEqual(O.load_or_create_key(path), secret)

    def test_non_regular_and_oversized_key_refused(self):
        # Until 2026-12-14 a FIFO at the key path blocked the
        # open forever, a 0700 directory escaped as an
        # IsADirectoryError traceback, and an oversized key
        # file was buffered whole before the length check.
        with tempfile.TemporaryDirectory() as tmp:
            fifo = os.path.join(tmp, "key.hex")
            os.mkfifo(fifo)
            os.chmod(fifo, 0o600)
            with self.assertRaises(O.OracleError):
                O.load_or_create_key(fifo)
            keydir = os.path.join(tmp, "keydir")
            os.mkdir(keydir)
            os.chmod(keydir, 0o700)
            with self.assertRaises(O.OracleError):
                O.load_or_create_key(keydir)
            big = os.path.join(tmp, "big.hex")
            with open(big, "w") as fh:
                fh.write("ab" * (O.MAX_KEY_FILE_BYTES + 1))
            os.chmod(big, 0o600)
            with self.assertRaises(O.OracleError):
                O.load_or_create_key(big)
            binary = os.path.join(tmp, "binary.hex")
            with open(binary, "wb") as fh:
                fh.write(b"\xff" * 64)
            os.chmod(binary, 0o600)
            with self.assertRaises(O.OracleError):
                O.load_or_create_key(binary)

    def test_world_readable_key_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "key.hex")
            with open(path, "w") as fh:
                fh.write((bytes(31) + b"\x03").hex())
            os.chmod(path, 0o644)
            with self.assertRaises(O.OracleError):
                O.load_or_create_key(path)


class TestPubkeyOnly(unittest.TestCase):
    """--pubkey-only: the out-of-band pin value, from the key file."""

    def test_pubkey_only_prints_key_file_pubkey(self):
        import contextlib
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "key.hex")
            secret = O.load_or_create_key(path)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = O.main(["--pubkey-only", "--key", path])
            self.assertEqual(rc, 0)
            self.assertEqual(out.getvalue().strip(),
                             O.bip340_pubkey(secret).hex())

    def test_pubkey_only_missing_key_refuses_and_creates_nothing(self):
        # --pubkey-only is a read of the one-shot pin value: a
        # mistyped --key path used to silently create a fresh
        # key and print its pubkey, and pinning that bricked
        # the ledger's oracle pin (reproduced 2026-12-14).
        import contextlib
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "oracle", "key-typo.hex")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(err):
                rc = O.main(["--pubkey-only", "--key", path])
            self.assertEqual(rc, 1)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("does not exist", err.getvalue())
            self.assertFalse(os.path.exists(path))
            self.assertFalse(os.path.exists(os.path.dirname(path)))
            with self.assertRaises(O.OracleError):
                O.load_existing_key(path)

    def test_pubkey_only_with_asset_refuses_and_creates_nothing(self):
        # Mode gate: an asset beside --pubkey-only was silently
        # ignored, so a fetch the operator believed happened
        # printed only the pin value (reproduced 2026-12-14:
        # ``mSPY --pubkey-only --now -5`` exited 0).
        import contextlib
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "oracle", "key.hex")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(err):
                rc = O.main(["mSPY", "--pubkey-only",
                             "--key", path])
            self.assertEqual(rc, 1)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("asset mSPY", err.getvalue())
            self.assertFalse(os.path.exists(path))
            self.assertFalse(os.path.exists(os.path.dirname(path)))

    def test_pubkey_only_with_now_refuses_before_key_read(self):
        # Same gate, clock half: --now beside --pubkey-only was
        # never judged, so even a refused clock exited 0. The
        # refusal precedes the key read, so an existing key
        # prints nothing and a missing key is not created.
        import contextlib
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "key.hex")
            O.load_or_create_key(path)
            for now in ("-5", "999999999999999", "1700000000"):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), \
                        contextlib.redirect_stderr(err):
                    rc = O.main(["--pubkey-only", "--now", now,
                                 "--key", path])
                self.assertEqual(rc, 1, now)
                self.assertEqual(out.getvalue(), "")
                self.assertIn("--now", err.getvalue())


    def test_repeated_key_refuses_and_creates_nothing(self):
        # argparse keeps the last occurrence silently, so
        # ``--key intended --key typo`` read the typo key --
        # the pin-bricking hazard reached by repeating the
        # flag instead of mistyping its value (reproduced
        # 2026-12-14). A repeated --key/--now refuses at
        # parse time, before any key file is read or created.
        import contextlib
        with tempfile.TemporaryDirectory() as tmp:
            intended = os.path.join(tmp, "key.hex")
            typo = os.path.join(tmp, "key-typo.hex")
            O.load_or_create_key(intended)
            for argv in (
                    ["--pubkey-only", "--key", intended,
                     "--key", typo],
                    ["--pubkey-only", f"--key={intended}",
                     "--ke", typo],
                    ["mSPY", "--now", "1700000000",
                     "--now", "1700000001",
                     "--key", intended]):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), \
                        contextlib.redirect_stderr(err):
                    with self.assertRaises(SystemExit) as ctx:
                        O.main(argv)
                self.assertEqual(ctx.exception.code, 2, argv)
                self.assertEqual(out.getvalue(), "", argv)
                self.assertIn("more than once", err.getvalue(),
                              argv)
            self.assertFalse(os.path.exists(typo))


class TestNowGate(unittest.TestCase):
    """--now is judged before the key file and the network.

    Reproduced 2026-12-14: ``mSPY --now 999999999999999``
    escaped as a ValueError traceback from
    ``datetime.fromtimestamp``, ``BTCUSD --now -5`` fetched
    live venue data before refusing, and both created the
    oracle key file (directories included) at the --key
    path first -- a mistyped invocation minting a fresh key
    is the pin-bricking hazard the --pubkey-only gate
    closed from the read side.
    """

    def test_refused_now_creates_no_key(self):
        import contextlib
        for asset, now in (("mSPY", "999999999999999"),
                           ("BTCUSD", "-5"),
                           ("mAAPL", str(O.MAX_NOW_UNIX + 1))):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "oracle", "key.hex")
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), \
                        contextlib.redirect_stderr(err):
                    rc = O.main([asset, "--now", now,
                                 "--key", path])
                self.assertEqual(rc, 1, (asset, now))
                self.assertEqual(out.getvalue(), "")
                self.assertIn("outside 0..", err.getvalue())
                self.assertFalse(os.path.exists(path))
                self.assertFalse(
                    os.path.exists(os.path.dirname(path)))

    def test_noncanonical_now_spelling_creates_no_key(self):
        # --now shares ledger.py's canonical-integer rule:
        # int() spellings (+100, 0100, 1_00, non-ASCII digits)
        # refuse at parse time, before the key file exists.
        import contextlib
        for now in ("+100", "0100", "1_00",
                    "\u0661\u0660\u0660"):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "oracle", "key.hex")
                err = io.StringIO()
                with contextlib.redirect_stdout(io.StringIO()), \
                        contextlib.redirect_stderr(err):
                    with self.assertRaises(SystemExit) as ctx:
                        O.main(["mSPY", "--now", now,
                                "--key", path])
                self.assertEqual(ctx.exception.code, 2, now)
                self.assertIn("canonical decimal integer",
                              err.getvalue(), now)
                self.assertFalse(os.path.exists(
                    os.path.dirname(path)), now)

    def test_fetch_refuses_bad_now_before_network(self):
        def no_network(request, timeout=None):
            raise AssertionError("network touched")
        for now in (-1, O.MAX_NOW_UNIX + 1, True, 1.5, "now"):
            for asset in ("mSPY", "BTCUSD"):
                with self.assertRaises(O.OracleError):
                    O.fetch_signed_attestation(
                        asset, bytes(31) + b"\x03", now,
                        opener=no_network)
        # The boundary itself is a legal clock: it reaches
        # the fetch (and fails there), it is not refused
        # as a time.
        with self.assertRaises(AssertionError):
            O.fetch_signed_attestation(
                "BTCUSD", bytes(31) + b"\x03", O.MAX_NOW_UNIX,
                opener=no_network)


class TestVenuePrintIdentityGate(unittest.TestCase):
    """One instrument, one print per session/minute (2026-12-13).

    Reproduced before the gate: a duplicated latest Nasdaq
    session attested 72436 or 100 cents depending on row order
    (``max`` keeps the first), a duplicated Yahoo session
    corroborated with whichever close came first, duplicated
    Kraken/Coinbase minutes kept the last row, and a Kraken
    answer carrying an XETHZUSD series attested as BTCUSD --
    the equity legs pin their symbol in-payload, the BTC leg
    pinned nothing. Verified live 13 Dec 2026: Kraken answers
    under ``XXBTZUSD`` with 721 unique minutes, and the
    Coinbase/Yahoo/Nasdaq answers carry no duplicate
    minute/session, so refusing costs nothing live.
    """

    def test_duplicate_equity_session_refused_both_orders(self):
        rows = [("12/08/2026", "724.36"), ("12/08/2026", "1.00")]
        for ordered in (rows, rows[::-1]):
            with self.assertRaises(O.OracleError):
                O.parse_nasdaq_json(nasdaq_json(ordered),
                                    "mSPY", NOW)
        dup_yahoo = yahoo_json([(date(2026, 12, 8), 724.36),
                                (date(2026, 12, 8), 1.0)])
        with self.assertRaises(O.OracleError):
            O.parse_yahoo_json(dup_yahoo, "mSPY", date(2026, 12, 8))
        # The honest single-print fixtures still parse.
        self.assertEqual(
            O.parse_nasdaq_json(FIXTURE, "mSPY", NOW),
            (date(2026, 12, 8), 72_436))
        self.assertEqual(
            O.parse_yahoo_json(YAHOO_FIXTURE, "mSPY",
                               date(2026, 12, 8)), 72_436)

    def test_wrong_pair_and_duplicate_minute_refused(self):
        wrong_pair = btc_ohlc_json(["3000.00"] * 5).replace(
            '"XXBTZUSD"', '"XETHZUSD"')
        with self.assertRaises(O.OracleError):
            O.parse_btc_ohlc_json(wrong_pair, BTC_NOW)
        dup_kraken = json.loads(btc_ohlc_json(["47500.00"] * 5))
        rows = dup_kraken["result"]["XXBTZUSD"]
        rows.append([rows[-2][0], "1", "1", "1", "1", "1.00",
                     "1", 1])
        with self.assertRaises(O.OracleError):
            O.parse_btc_ohlc_json(json.dumps(dup_kraken), BTC_NOW)
        dup_coinbase = json.loads(coinbase_json(["47500.00"] * 5))
        dup_coinbase.append([dup_coinbase[1][0], 1, 1, 1, 1.0, 1])
        with self.assertRaises(O.OracleError):
            O.parse_coinbase_candles_json(
                json.dumps(dup_coinbase), BTC_NOW)
        # The honest single-print series still parse.
        self.assertEqual(
            O.parse_btc_ohlc_json(btc_ohlc_json(["47500.00"] * 5),
                                  BTC_NOW),
            (BTC_NOW, 4_750_000))
        self.assertEqual(
            O.parse_coinbase_candles_json(
                coinbase_json(["47500.00"] * 5), BTC_NOW),
            4_750_000)


class TestVenuePayloadShapeGate(unittest.TestCase):
    """No venue row is skipped as malformed (2026-12-13).

    Reproduced before the gate: a Nasdaq answer whose newest
    row carried close ``"N/A"`` attested the previous session
    as the latest (Yahoo corroborating that older day exactly),
    a malformed second Kraken print of a window minute vanished
    behind the duplicate gate, ``"NaN"``/``"Infinity"`` string
    prices crashed the producer with an uncaught
    ``InvalidOperation``, and wrong-typed containers
    (``"data": [1]``, a string Yahoo result) crashed with
    ``AttributeError``. Every parser now requires the venue's
    documented shape for every row it is served and refuses --
    with ``OracleError``, never a crash -- anything else.
    """

    def test_malformed_newest_nasdaq_row_refused_not_skipped(self):
        stale = nasdaq_json([("12/08/2026", "N/A"),
                             ("12/07/2026", "723.00")])
        with self.assertRaises(O.OracleError):
            O.parse_nasdaq_json(stale, "mSPY", NOW)
        for bad_close in ("NaN", "Infinity", "-724.36", "", None,
                          724.36):
            with self.assertRaises(O.OracleError):
                O.parse_nasdaq_json(
                    nasdaq_json([("12/08/2026", bad_close)]),
                    "mSPY", NOW)
        for bad in ('{"data": [1]}',
                    '{"data": {"symbol": "SPY",'
                    ' "tradesTable": [1]}}',
                    '{"data": {"symbol": "SPY", "tradesTable":'
                    ' {"rows": {}}}}',
                    nasdaq_json([("not-a-date", "724.36")])):
            with self.assertRaises(O.OracleError):
                O.parse_nasdaq_json(bad, "mSPY", NOW)
        # The honest fixture still parses.
        self.assertEqual(
            O.parse_nasdaq_json(FIXTURE, "mSPY", NOW),
            (date(2026, 12, 8), 72_436))

    def test_malformed_yahoo_print_refused_not_skipped(self):
        # A second print of the attested session hiding behind
        # a string timestamp / string close must refuse, not
        # vanish behind the duplicate gate.
        payload = json.loads(YAHOO_FIXTURE)
        result = payload["chart"]["result"][0]
        result["timestamp"].append(str(result["timestamp"][-1]))
        result["indicators"]["quote"][0]["close"].append(1.0)
        with self.assertRaises(O.OracleError):
            O.parse_yahoo_json(json.dumps(payload), "mSPY",
                               date(2026, 12, 8))
        payload = json.loads(YAHOO_FIXTURE)
        payload["chart"]["result"][0]["indicators"]["quote"][0][
            "close"][-1] = "724.36"
        with self.assertRaises(O.OracleError):
            O.parse_yahoo_json(json.dumps(payload), "mSPY",
                               date(2026, 12, 8))
        for bad in ('{"chart": [1]}',
                    '{"chart": {"error": null, "result": ["x"]}}',
                    '{"chart": {"error": null, "result": [{'
                    '"meta": {"symbol": "SPY", "currency": "USD"},'
                    ' "timestamp": [1], "indicators":'
                    ' {"quote": [{}, {}]}}]}}'):
            with self.assertRaises(O.OracleError):
                O.parse_yahoo_json(bad, "mSPY", date(2026, 12, 8))
        self.assertEqual(
            O.parse_yahoo_json(YAHOO_FIXTURE, "mSPY",
                               date(2026, 12, 8)), 72_436)

    def test_malformed_btc_candle_refused_not_skipped(self):
        kraken = json.loads(btc_ohlc_json(["47500.00"] * 5))
        rows = kraken["result"]["XXBTZUSD"]
        rows.append([rows[-2][0], "1", "1", "1", "1", "garbage",
                     "1", 1])
        with self.assertRaises(O.OracleError):
            O.parse_btc_ohlc_json(json.dumps(kraken), BTC_NOW)
        kraken = json.loads(btc_ohlc_json(["Infinity"] * 5))
        with self.assertRaises(O.OracleError):
            O.parse_btc_ohlc_json(json.dumps(kraken), BTC_NOW)
        kraken = json.loads(btc_ohlc_json(["47500.00"] * 5))
        kraken["result"]["XXBTZUSD"][0] = kraken["result"][
            "XXBTZUSD"][0][:7]
        with self.assertRaises(O.OracleError):
            O.parse_btc_ohlc_json(json.dumps(kraken), BTC_NOW)
        coinbase = json.loads(coinbase_json(["47500.00"] * 5))
        coinbase.append([coinbase[1][0], 1, 1, 1, "47500.00", 1])
        with self.assertRaises(O.OracleError):
            O.parse_coinbase_candles_json(
                json.dumps(coinbase), BTC_NOW)
        coinbase = json.loads(coinbase_json(["47500.00"] * 5))
        coinbase[1][0] = float(coinbase[1][0]) + 0.5
        with self.assertRaises(O.OracleError):
            O.parse_coinbase_candles_json(
                json.dumps(coinbase), BTC_NOW)
        # The honest series still parse.
        self.assertEqual(
            O.parse_btc_ohlc_json(btc_ohlc_json(["47500.00"] * 5),
                                  BTC_NOW),
            (BTC_NOW, 4_750_000))
        self.assertEqual(
            O.parse_coinbase_candles_json(
                coinbase_json(["47500.00"] * 5), BTC_NOW),
            4_750_000)


class TestStalePrimaryFeedGate(unittest.TestCase):
    """2026-12-18 maintenance: the cross-check reads both ways."""

    def fetch(self, yahoo, now):
        def opener(request, timeout=None):
            if "query1.finance.yahoo.com" in request.full_url:
                return io.BytesIO(yahoo.encode())
            return io.BytesIO(FIXTURE.encode())  # Nasdaq: 8 Dec latest
        return O.fetch_signed_attestation("mSPY", SECRET, now,
                                          opener=opener)

    def test_newer_completed_yahoo_session_refuses_stale_nasdaq(self):
        # Reproduced before the fix: Nasdaq stuck at 8 Dec
        # (72,436 cents), Yahoo carrying 8 Dec plus a completed
        # 9 Dec at 68,800, one hour after the 9 Dec close -- the
        # 25-hour-old close was attested 5.28% over the latest.
        yahoo = yahoo_json([(date(2026, 12, 8), 724.36),
                            (date(2026, 12, 9), 688.00)])
        with self.assertRaises(O.OracleError):
            self.fetch(yahoo, O.close_unix(date(2026, 12, 9)) + 3_600)
        # The same series four hours before the 9 Dec close is
        # today's intraday bar: 8 Dec is still the latest close.
        signed = self.fetch(yahoo,
                            O.close_unix(date(2026, 12, 9)) - 4 * 3_600)
        self.assertEqual(
            signed["attestation"]["price_usd_cents"], 72_436)
        # A null newer bar printed no close and proves no session.
        signed = self.fetch(
            yahoo_json([(date(2026, 12, 8), 724.36),
                        (date(2026, 12, 9), None)]),
            O.close_unix(date(2026, 12, 9)) + 3_600)
        self.assertEqual(
            signed["attestation"]["price_usd_cents"], 72_436)

    def test_future_dated_yahoo_bar_refuses(self):
        # A 10 Dec bar served on 9 Dec was silently ignored.
        yahoo = yahoo_json([(date(2026, 12, 8), 724.36),
                            (date(2026, 12, 10), 688.00)])
        with self.assertRaises(O.OracleError):
            self.fetch(yahoo, O.close_unix(date(2026, 12, 9)) - 4 * 3_600)

    def test_spread_gate_refuses_non_positive_or_float_cents(self):
        # (0, 0) escaped as ZeroDivisionError; float cents
        # returned a float price and confidence.
        for fn, args in ((O.combine_btc_venues, (0, 0)),
                         (O.corroborate_equity_close, (0, 0)),
                         (O.combine_btc_venues, (100.5, 100)),
                         (O.combine_btc_venues, (True, 100)),
                         (O.corroborate_equity_close, (-100, 100))):
            with self.assertRaises(O.OracleError):
                fn(*args)
        self.assertEqual(O.combine_btc_venues(9_950, 10_050),
                         (10_000, 100))


if __name__ == "__main__":
    unittest.main()
