#!/usr/bin/env python3
"""WP3 second slice: live official-close fetch + signed attestation.

Plus the BTCUSD collateral leg (2026-12-12): ``oracle_fetch.py
BTCUSD`` emits a signed 5-minute TWAP attestation, because
``ledger.py mint`` now re-prices the locked collateral against
a fresh BTCUSD leg before minting (see ``Ledger.mint``). The
collateral leg is the one price every vault shares, and
ORACLE_SPEC.md section 2 gives it the strongest diversity
requirement (median of four venues) -- so it is also the first
leg with two venues: Kraken per-minute VWAPs and Coinbase
per-minute closes over the same five completed minutes, mean
of the two venue TWAPs, published dispersion in
``confidence_bps``, and no attestation at all when the venues
disagree by more than 1% (the section 5 circuit breaker).
Until 2026-12-12 this leg was Kraken alone with
``confidence_bps`` 0: one venue's bad print re-priced every
vault's collateral, and the payload could not even say how
far apart the venues were, because there was only one.

Fetches the latest SPY / AAPL daily close from the Nasdaq
historical-quote API (free, no API key; the Finnhub source named
in PHASE1_PLAN.md needs a key this machine does not have, and
Stooq's CSV endpoint answered with a JavaScript bot-wall on
11 Dec 2026 and timed out on 12 Dec) and corroborates it
against Yahoo Finance's chart API for the identical session
(also free, no key; live 12 Dec 2026 the two agreed to the cent
on the 11 Dec closes, SPY US$ 705.29 and AAPL US$ 338.65).
The attested price stays the Nasdaq official close -- the
primary-exchange auction print is what an official close *is*,
and a mean of two vendor prints would be a price neither
published -- while their spread is published in
``confidence_bps`` and a disagreement over 1%, a missing
session, or a wrong symbol emits nothing at all. The source
slug says ``nasdaq-yahoo``: the payload never claims a source
it did not use,
builds the ``oracle.rs`` attestation payload, signs its SHA-256
with plain BIP 340 Schnorr under a local oracle test key, and
verifies the result through the ledger's independent verifier
before printing it. The signed JSON is exactly the shape
``ledger.py mint`` consumes.

Honest limits, stated plainly:

- The equity leg now reads two vendor paths, but that is not
  yet ORACLE_SPEC.md section 2 independence: Nasdaq and Yahoo
  both ultimately report the same primary-exchange auction /
  consolidated tape, so the cross-check catches a corrupted or
  stale vendor feed, not a corrupted auction. The BTCUSD leg's
  two venues are independent order books; the equity leg's two
  sources are independent *paths* to one print, and both legs
  are still read by one signer -- diversity of sources, not
  yet of operators.
- ``observed_at_unix`` is the close itself (16:00 America/New_York
  on the session date), never the fetch time. Stamping fetch time
  would launder a day-old price into a fresh one. A Friday close
  is ~65.5 hours old at Monday's open; the ledger's freshness
  policy is therefore kind-aware (``ledger.default_max_age_secs``,
  2026-12-11): an official close is usable for 96 hours, a TWAP
  for its window plus 5 minutes, and BTCUSD — a 24/7 market with
  no close — is refused as an official close outright.
- ``expires_at_unix`` is observed + 96 hours, covering a long
  weekend, and now equals the ledger's official-close max age:
  expiry (signer's outer bound) and policy (verifier's gate)
  agree, and a holiday stretch longer than 96 hours fails both.
- The oracle key is a Phase 1 test key: generated locally, stored
  outside the repo with mode 0600, never reused anywhere with
  value. Phase 2 replaces the single signer with the FROST
  threshold set; the payload and verifier do not change.
- Nasdaq daily bars are unadjusted closes as published; a split
  or distribution ex-date changes what the close means, and the
  corporate-action rule (ASSET_REGISTRY.md) is not implemented
  here. Phase 1 mints US$ 10 on Signet; nobody settles real
  money on this feed.

The network fetch is a thin stdlib-urllib wrapper with an
injectable opener, so parsing, signing, and every refusal rule
are tested offline against fixture JSON in Nasdaq's exact shape.
"""

import argparse
import hashlib
import json
import os
import secrets
import sys
import time
import urllib.request
from datetime import date, datetime, time as dtime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from zoneinfo import ZoneInfo

try:
    import ledger as _ledger
except ImportError:  # pragma: no cover - package-style import
    from prototype import ledger as _ledger

NASDAQ_URL = ("https://api.nasdaq.com/api/quote/{symbol}/historical"
              "?assetclass={assetclass}&fromdate={fromdate}&limit=9999")
# Mirrored asset -> (Nasdaq symbol, asset class). Phase 1
# allowlist only; a new asset is a listing decision, not a
# string (oracle.rs).
SYMBOLS = {"mSPY": ("SPY", "etf"), "mAAPL": ("AAPL", "stocks")}
SOURCE_SLUG = "nasdaq-yahoo"
YAHOO_URL = ("https://query1.finance.yahoo.com/v8/finance/chart/"
             "{symbol}?range=10d&interval=1d")
# ORACLE_SPEC.md sections 2/5: a source >1% from the other is
# discarded, and with only two sources fewer than 2 remain, so
# the round is skipped -- nothing is attested.
EQUITY_MAX_DISAGREEMENT_BPS = 100
# BTCUSD collateral leg (2026-12-12): mint re-prices the locked
# sats against a fresh BTCUSD TWAP, so the producer must be able
# to emit one. Two public spot venues over the same five
# completed minutes: Kraken (time-weighted mean of per-minute
# VWAPs) and Coinbase (mean of per-minute closes -- its public
# candles carry no VWAP, and the asymmetry is stated here
# rather than hidden in the number). The attested price is the
# mean of the two venue TWAPs; confidence_bps is their spread
# in bps of that mean, rounded up and floored at 1 (0 means
# "unknown" in this format, and a measured spread must never
# read as unknown). Venues more than BTC_MAX_DISAGREEMENT_BPS
# apart emit nothing: ORACLE_SPEC.md section 5 halts minting
# on >1% oracle disagreement, and with two venues there is no
# median to discard the outlier against, so the round is
# skipped -- the section 2 rule for fewer than 2 sources
# remaining. The slug names both venues actually used.
BTCUSD_ASSET = "BTCUSD"
BTC_SOURCE_SLUG = "kraken-coinbase"
BTC_OHLC_URL = ("https://api.kraken.com/0/public/OHLC"
                "?pair=XBTUSD&interval=1")
# The series key Kraken answers under for pair=XBTUSD (verified
# live 13 Dec 2026). The equity legs pin the symbol inside the
# payload (Nasdaq ``data.symbol``, Yahoo ``meta.symbol``); the
# BTC leg must too -- an answer carrying any other pair's series
# is a price for the wrong asset, however plausible.
KRAKEN_PAIR_KEY = "XXBTZUSD"
BTC_COINBASE_URL = ("https://api.exchange.coinbase.com/products/"
                    "BTC-USD/candles?granularity=60"
                    "&start={start}&end={end}")
BTC_TWAP_MINUTES = 5
BTC_MAX_DISAGREEMENT_BPS = 100  # ORACLE_SPEC.md sections 2/5: 1%
CLOSE_TZ = ZoneInfo("America/New_York")
CLOSE_TIME = dtime(16, 0)  # official close, 4 p.m. ET auction
EXPIRY_SECS = 96 * 3_600  # covers a long weekend; see module doc
DEFAULT_KEY_PATH = os.path.expanduser(
    "~/.config/satoshi-mirror-oracle/oracle-key.hex")


class OracleError(Exception):
    """Any refused fetch/sign. Nothing is emitted."""


def _strict_json_loads(text, label):
    """Parse a venue payload the way a signed price must be read.

    Python's default parser keeps the last of duplicate keys, so
    a Nasdaq row carrying ``"close": "$1.00", "close": "$705.29"``
    attested the second print while a first-wins reader sees the
    first (reproduced 2026-12-13), and ``NaN``/``Infinity``
    constants parse into floats no strict JSON reader accepts --
    a NaN close could poison a TWAP mean instead of refusing.
    Every venue answer (Nasdaq, Yahoo, Kraken, Coinbase)
    therefore parses strictly: duplicate keys at any depth and
    non-JSON constants refuse, and nothing is attested.
    """
    def no_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise OracleError(
                    f"{label}: duplicate JSON key {key!r}; refusing "
                    "to guess which value the venue means")
            obj[key] = value
        return obj

    def no_constants(name):
        raise OracleError(
            f"{label}: {name} is not JSON; refusing a value no "
            "strict JSON reader can read back")

    try:
        return json.loads(text, object_pairs_hook=no_duplicates,
                          parse_constant=no_constants)
    except OracleError:
        raise
    except (ValueError, UnicodeDecodeError) as exc:
        raise OracleError(f"{label} is not JSON: {exc}")


# ------------------------------------------------------- BIP 340 signing
# Signing half of BIP 340, reusing the ledger's curve arithmetic.
# Pinned against BIP 340 test vector 0 in tests/test_oracle_fetch.py
# (secret 3, aux 0, message 0 -> the published signature).

def bip340_pubkey(secret):
    """X-only public key bytes for a 32-byte secret."""
    d = int.from_bytes(secret, "big")
    if not 1 <= d < _ledger._N:
        raise OracleError("oracle secret out of range")
    point = _ledger._point_mul(_ledger._G, d)
    return point[0].to_bytes(32, "big")


def bip340_sign(secret, message, aux_rand=None):
    """BIP 340 Schnorr signature of `message` under `secret`."""
    d0 = int.from_bytes(secret, "big")
    if not 1 <= d0 < _ledger._N:
        raise OracleError("oracle secret out of range")
    if aux_rand is None:
        aux_rand = secrets.token_bytes(32)
    if len(aux_rand) != 32:
        raise OracleError("aux randomness must be 32 bytes")
    point = _ledger._point_mul(_ledger._G, d0)
    d = d0 if point[1] % 2 == 0 else _ledger._N - d0
    pubkey = point[0].to_bytes(32, "big")
    t = bytes(a ^ b for a, b in zip(
        d.to_bytes(32, "big"),
        _ledger._tagged_hash("BIP0340/aux", aux_rand)))
    rand = _ledger._tagged_hash(
        "BIP0340/nonce", t + pubkey + message)
    k0 = int.from_bytes(rand, "big") % _ledger._N
    if k0 == 0:
        raise OracleError("nonce generation failed")
    r_point = _ledger._point_mul(_ledger._G, k0)
    k = k0 if r_point[1] % 2 == 0 else _ledger._N - k0
    r_x = r_point[0].to_bytes(32, "big")
    e = int.from_bytes(_ledger._tagged_hash(
        "BIP0340/challenge", r_x + pubkey + message), "big") % _ledger._N
    sig = r_x + ((k + e * d) % _ledger._N).to_bytes(32, "big")
    if not _ledger.bip340_verify(pubkey, sig, message):
        raise OracleError("self-verification of signature failed")
    return sig


# ------------------------------------------------------------- key file

def load_or_create_key(path=DEFAULT_KEY_PATH):
    """Load the oracle test secret, creating it (0600) if absent.

    Refuses a key file readable by group/other: testnet keys are
    valueless, but the habit is the point (PHASE1_PLAN.md WP7).
    """
    if os.path.exists(path):
        mode = os.stat(path).st_mode & 0o777
        if mode & 0o077:
            raise OracleError(
                f"oracle key file {path} has mode {mode:04o}; "
                "refusing a group/other-readable secret")
        with open(path) as fh:
            hex_secret = fh.read().strip()
        try:
            secret = bytes.fromhex(hex_secret)
        except ValueError as exc:
            raise OracleError(f"oracle key file is not hex: {exc}")
        if len(secret) != 32:
            raise OracleError("oracle secret must be 32 bytes")
        return secret
    os.makedirs(os.path.dirname(path), exist_ok=True)
    secret = secrets.token_bytes(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(secret.hex() + "\n")
    return secret


# ---------------------------------------------------------- Nasdaq fetch

def parse_nasdaq_json(text, asset, now_unix):
    """Latest close from Nasdaq historical JSON -> (session, cents).

    Refuses: unknown asset, a payload for a different symbol,
    missing rows, a non-positive or unparseable close, a session
    printed twice (row order must never decide which close is
    attested -- reproduced 13 Dec 2026: the same duplicated
    latest session attested 72436 or 100 cents depending on
    which row came first), and a session whose 16:00 ET close
    is still in the future (today's intraday print is not an
    official close).
    """
    if asset not in SYMBOLS:
        raise OracleError(
            f"asset {asset!r} is not a Phase 1 attested asset "
            f"{sorted(SYMBOLS)}")
    payload = _strict_json_loads(text, "Nasdaq response")
    if not isinstance(payload, dict):
        raise OracleError("Nasdaq response is not a JSON object")
    data = payload.get("data") or {}
    symbol, _assetclass = SYMBOLS[asset]
    if data.get("symbol") != symbol:
        raise OracleError(
            f"Nasdaq returned symbol {data.get('symbol')!r}, "
            f"not {symbol!r}; refusing a price for the wrong asset")
    rows = ((data.get("tradesTable") or {}).get("rows")) or []
    parsed = []
    for row in rows:
        try:
            session = datetime.strptime(
                (row.get("date") or "").strip(), "%m/%d/%Y").date()
            close = Decimal(
                (row.get("close") or "").replace("$", "")
                .replace(",", "").strip())
        except (ValueError, InvalidOperation, AttributeError):
            continue  # malformed rows carry no price
        if any(seen == session for seen, _ in parsed):
            raise OracleError(
                f"Nasdaq printed session {session} twice; "
                "refusing to let row order pick the close")
        parsed.append((session, close))
    if not parsed:
        raise OracleError("Nasdaq response has no parseable daily bars")
    session, close = max(parsed, key=lambda item: item[0])
    if close <= 0:
        raise OracleError(f"close {close} is not positive")
    cents = int((close * 100).quantize(Decimal("1"),
                                        rounding=ROUND_HALF_UP))
    if cents <= 0:
        raise OracleError(f"close {close} rounds to zero cents")
    if close_unix(session) > now_unix + _ledger.MAX_CLOCK_SKEW_SECS:
        raise OracleError(
            f"latest bar {session} has not closed yet "
            "(16:00 ET is in the future); refusing to attest an "
            "intraday price as an official close")
    return session, cents


def close_unix(session):
    """Unix time of the 16:00 America/New_York close on `session`."""
    return int(datetime.combine(session, CLOSE_TIME,
                                tzinfo=CLOSE_TZ).timestamp())


def build_attestation(asset, session, price_cents,
                      confidence_bps=0):
    # Default 0 = unknown dispersion (single source); the live
    # fetch passes the measured Nasdaq/Yahoo spread instead.
    observed = close_unix(session)
    return {
        "asset": asset,
        "price_usd_cents": price_cents,
        "confidence_bps": confidence_bps,
        "kind": "official_close",
        "window_secs": 0,
        "source": SOURCE_SLUG,
        "observed_at_unix": observed,
        "expires_at_unix": observed + EXPIRY_SECS,
    }


def parse_yahoo_json(text, asset, session):
    """Yahoo chart JSON -> close cents for exactly `session`.

    The corroborating leg must price the identical session the
    Nasdaq leg attests: a stale Yahoo series missing that date,
    a wrong symbol/currency, a null or non-positive close, or a
    chart error all refuse -- corroborating a different day
    corroborates nothing. Yahoo daily timestamps are the 09:30
    America/New_York session open; the session date is read in
    that timezone, never UTC (a UTC date would shift evening
    sessions). `quote.close` is the unadjusted close; the
    separate `adjclose` series is never read, so a dividend
    ex-date cannot silently reprice the corroboration.
    """
    if asset not in SYMBOLS:
        raise OracleError(
            f"asset {asset!r} is not a Phase 1 attested asset "
            f"{sorted(SYMBOLS)}")
    payload = _strict_json_loads(text, "Yahoo response")
    if not isinstance(payload, dict):
        raise OracleError("Yahoo response is not a JSON object")
    chart = payload.get("chart") or {}
    if chart.get("error"):
        raise OracleError(f"Yahoo chart error: {chart['error']}")
    results = chart.get("result") or []
    if len(results) != 1:
        raise OracleError(
            f"Yahoo returned {len(results)} chart results, not 1")
    result = results[0] or {}
    meta = result.get("meta") or {}
    symbol, _assetclass = SYMBOLS[asset]
    if meta.get("symbol") != symbol or meta.get("currency") != "USD":
        raise OracleError(
            f"Yahoo returned {meta.get('symbol')!r}/"
            f"{meta.get('currency')!r}, not {symbol!r}/'USD'; "
            "refusing a price for the wrong asset")
    timestamps = result.get("timestamp") or []
    quotes = ((result.get("indicators") or {}).get("quote")
              or [{}])[0]
    closes = quotes.get("close") or []
    if len(timestamps) != len(closes) or not timestamps:
        raise OracleError(
            "Yahoo timestamps/closes are missing or misaligned")
    matches = []
    for stamp, close in zip(timestamps, closes):
        try:
            day = datetime.fromtimestamp(stamp, tz=CLOSE_TZ).date()
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        if day == session:
            matches.append(close)
    if len(matches) > 1:
        # One session, one print: returning the first of two
        # closes for the attested session lets row order pick
        # the corroboration (reproduced 13 Dec 2026).
        raise OracleError(
            f"Yahoo printed session {session} {len(matches)} "
            "times; refusing to let row order pick the close")
    for close in matches:
        if close is None:
            raise OracleError(
                f"Yahoo close for {session} is null; refusing "
                "to attest an uncorroborated close")
        try:
            cents = int((Decimal(str(close)) * 100).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP))
        except InvalidOperation:
            raise OracleError(
                f"Yahoo close {close!r} for {session} is "
                "unparseable")
        if cents <= 0:
            raise OracleError(
                f"Yahoo close {close!r} for {session} is not "
                "positive")
        return cents
    raise OracleError(
        f"Yahoo series has no {session} session; refusing to "
        "attest a close the second source has not printed")


def _spread_confidence_bps(first_cents, second_cents, label,
                           max_bps):
    """Measured spread in bps of the mean, ceiling, floored at 1.

    0 means unknown dispersion in this format, so a measured
    agreement must never read as unknown. Over `max_bps` the
    round is refused outright: with two sources there is no
    median to discard the outlier against.
    """
    total = first_cents + second_cents
    spread = abs(first_cents - second_cents)
    # spread_bps = spread / mean * 10_000 = spread * 20_000 / total
    if spread * 20_000 > max_bps * total:
        raise OracleError(
            f"{label} disagree: {first_cents} vs {second_cents} "
            f"cents is over {max_bps} bps apart; refusing to "
            "attest either (circuit breaker)")
    return max(1, -(-spread * 20_000 // total))


def corroborate_equity_close(nasdaq_cents, yahoo_cents):
    """(attested cents, confidence_bps) for the equity leg.

    The Nasdaq official close is attested as-is; Yahoo only
    corroborates. Averaging would invent a price neither
    vendor published for an auction print that has one
    definition.
    """
    confidence_bps = _spread_confidence_bps(
        nasdaq_cents, yahoo_cents, "equity sources (nasdaq/yahoo)",
        EQUITY_MAX_DISAGREEMENT_BPS)
    return nasdaq_cents, confidence_bps


def sign_attestation(att, secret):
    digest = hashlib.sha256(
        _ledger.attestation_canonical_json(att).encode()).digest()
    return {
        "attestation": att,
        "oracle_pubkey": bip340_pubkey(secret).hex(),
        "signature": bip340_sign(secret, digest).hex(),
    }


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: a venue answer stays on the venue URL.

    urllib's default opener follows redirects across scheme and
    host, so a 30x from (or injected in front of) a venue could
    bounce the fetch to plain HTTP or another host entirely --
    and the signed payload would still claim ``nasdaq-yahoo`` /
    ``kraken-coinbase`` for a print neither venue served. The
    two-source spread cap bounds the damage (a redirected leg
    must stay within 1% of the honest leg), but provenance is
    the claim being signed, so the redirect itself refuses.
    Returning None here makes urllib raise HTTPError instead of
    following. Verified live 13 Dec 2026: none of the four venue
    URLs redirects, so refusing costs nothing on the live path.
    Same gate as ``signet.py`` (2026-12-13); the oracle leg was
    the symmetric hole it left.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _resolve_opener(opener):
    """Injected opener (tests) or the no-redirect default opener."""
    if opener is not None:
        return opener
    director = urllib.request.build_opener(_NoRedirectHandler)
    return lambda request, timeout=None: director.open(
        request, timeout=timeout)


def _fetch(url, opener):
    request = urllib.request.Request(
        url, headers={"User-Agent": "satoshi-mirror-oracle/0.1",
                      "Accept": "application/json"})
    with _resolve_opener(opener)(request, timeout=30) as response:
        # Real urllib responses expose geturl(); offline fixtures
        # (BytesIO) do not and are the caller's own test seam. A
        # final URL other than the requested venue URL means a
        # redirect moved the fetch off the pinned endpoint, and
        # the answer must not be signed under that venue's name.
        geturl = getattr(response, "geturl", None)
        if callable(geturl) and geturl() != request.full_url:
            raise OracleError(
                f"venue request to {request.full_url} was "
                f"redirected to {geturl()}; refusing to attest "
                f"an answer from any other endpoint")
        return response.read().decode("utf-8", "replace")


def parse_btc_ohlc_json(text, now_unix):
    """5-minute BTCUSD TWAP from 1-minute OHLC candles.

    Returns (observed_at_unix, price_cents): the mean of the
    per-minute VWAPs of the last ``BTC_TWAP_MINUTES`` completed
    minutes (each candle spans one minute, so the plain mean of
    its VWAPs is the time-weighted average). The still-forming
    current minute is excluded -- attesting it would stamp a
    partial window as a full one. Refuses gaps, a series for
    any pair but ``XXBTZUSD``, a minute printed twice,
    non-positive VWAPs, venue errors, and a newest completed
    candle too old to be the live market (the ledger's TWAP
    freshness gate would refuse it anyway; failing here keeps
    the producer honest about what it emits).
    """
    payload = _strict_json_loads(text, "BTC OHLC response")
    if not isinstance(payload, dict):
        raise OracleError("BTC OHLC response is not a JSON object")
    if payload.get("error"):
        raise OracleError(
            f"BTC OHLC venue error: {payload['error']}")
    result = payload.get("result") or {}
    series = [v for k, v in result.items() if k != "last"]
    if len(series) != 1 or not isinstance(series[0], list):
        raise OracleError("BTC OHLC response has no candle series")
    if KRAKEN_PAIR_KEY not in result:
        # The one series present is some other pair's (reproduced
        # 13 Dec 2026: an XETHZUSD series attested as BTCUSD at
        # the ETH price; only the Coinbase spread cap stood
        # between it and a signed collateral leg). The equity
        # legs pin their symbol in-payload; so does this one.
        raise OracleError(
            f"BTC OHLC response carries "
            f"{sorted(k for k in result if k != 'last')}, not "
            f"{KRAKEN_PAIR_KEY!r}; refusing a price for the "
            "wrong asset")
    candles = {}
    for row in series[0]:
        try:
            start = int(row[0])
            vwap = Decimal(str(row[5]))
        except (TypeError, ValueError, IndexError,
                InvalidOperation):
            continue  # malformed rows carry no price
        if vwap > 0:
            if start in candles:
                raise OracleError(
                    f"BTC OHLC series prints minute {start} "
                    "twice; refusing to let row order pick "
                    "the VWAP")
            candles[start] = vwap
    # Completed minutes only: a candle starting at S is complete
    # at S+60. The newest usable start is the last minute that
    # has fully elapsed.
    newest_start = (now_unix // 60 - 1) * 60
    starts = [newest_start - 60 * i
              for i in range(BTC_TWAP_MINUTES - 1, -1, -1)]
    missing = [s for s in starts if s not in candles]
    if missing:
        raise OracleError(
            f"BTC OHLC series is missing completed minute(s) "
            f"{missing}; refusing a TWAP over a gapped window")
    mean = sum(candles[s] for s in starts) / BTC_TWAP_MINUTES
    cents = int((mean * 100).quantize(Decimal("1"),
                                       rounding=ROUND_HALF_UP))
    if cents <= 0:
        raise OracleError(f"BTC TWAP {mean} rounds to zero cents")
    return newest_start + 60, cents


def _completed_minute_starts(now_unix):
    newest_start = (now_unix // 60 - 1) * 60
    return [newest_start - 60 * i
            for i in range(BTC_TWAP_MINUTES - 1, -1, -1)]


def parse_coinbase_candles_json(text, now_unix):
    """5-minute BTCUSD TWAP from Coinbase 1-minute candles.

    Rows are ``[time, low, high, open, close, volume]`` (the
    venue's documented candle shape); the public feed carries
    no VWAP, so the per-minute value is the close and the TWAP
    is the mean of the five completed minutes' closes -- the
    same completed-minutes-only, no-gaps rule as the Kraken
    leg, so both venues price the identical window. Returns
    price cents.
    """
    payload = _strict_json_loads(text, "Coinbase candles response")
    if not isinstance(payload, list):
        raise OracleError("Coinbase candles response is not a list")
    closes = {}
    for row in payload:
        try:
            start = int(row[0])
            close = Decimal(str(row[4]))
        except (TypeError, ValueError, IndexError,
                InvalidOperation):
            continue  # malformed rows carry no price
        if close > 0:
            if start in closes:
                raise OracleError(
                    f"Coinbase candles print minute {start} "
                    "twice; refusing to let row order pick "
                    "the close")
            closes[start] = close
    starts = _completed_minute_starts(now_unix)
    missing = [s for s in starts if s not in closes]
    if missing:
        raise OracleError(
            f"Coinbase candles are missing completed minute(s) "
            f"{missing}; refusing a TWAP over a gapped window")
    mean = sum(closes[s] for s in starts) / BTC_TWAP_MINUTES
    cents = int((mean * 100).quantize(Decimal("1"),
                                       rounding=ROUND_HALF_UP))
    if cents <= 0:
        raise OracleError(f"Coinbase BTC TWAP {mean} rounds to zero")
    return cents


def combine_btc_venues(kraken_cents, coinbase_cents):
    """Mean of the two venue TWAPs + published dispersion.

    Returns (price_cents, confidence_bps). Refuses when the
    venues disagree by more than BTC_MAX_DISAGREEMENT_BPS of
    their mean: with two sources there is no median to discard
    an outlier against (ORACLE_SPEC.md section 2), so a >1%
    disagreement skips the round instead of attesting either
    venue's number (section 5 circuit breaker).
    """
    confidence_bps = _spread_confidence_bps(
        kraken_cents, coinbase_cents,
        "BTCUSD venues (kraken/coinbase)",
        BTC_MAX_DISAGREEMENT_BPS)
    price_cents = (kraken_cents + coinbase_cents + 1) // 2
    return price_cents, confidence_bps


def build_btc_attestation(observed_at_unix, price_cents,
                          confidence_bps):
    window = BTC_TWAP_MINUTES * 60
    return {
        "asset": BTCUSD_ASSET,
        "price_usd_cents": price_cents,
        "confidence_bps": confidence_bps,
        "kind": "twap",
        "window_secs": window,
        "source": BTC_SOURCE_SLUG,
        "observed_at_unix": observed_at_unix,
        # Expiry equals the ledger's TWAP policy (window + grace),
        # same producer/consumer agreement as the equity close.
        "expires_at_unix": observed_at_unix + window
        + _ledger.TWAP_GRACE_SECS,
    }


def fetch_signed_attestation(asset, secret, now_unix, opener=None):
    """Fetch -> parse -> sign -> verify through the ledger.

    Verification uses the ledger's kind-aware default policy, so
    a close this module emits on a weekend is exactly as usable
    by ``ledger.py mint`` as the self-check here claims — no
    wider gate for the producer than for the consumer.
    """
    if asset == BTCUSD_ASSET:
        observed, kraken_cents = parse_btc_ohlc_json(
            _fetch(BTC_OHLC_URL, opener), now_unix)
        # The window must be explicit: without start/end the
        # venue served candles ~4 minutes stale on 12 Dec 2026
        # (newest start 272s old while Kraken's was 32s), which
        # the no-gaps rule rightly refused -- a corroborating
        # leg that is silently minutes behind corroborates a
        # market that no longer exists.
        fmt = "%Y-%m-%dT%H:%M:%SZ"
        coinbase_url = BTC_COINBASE_URL.format(
            start=datetime.fromtimestamp(
                now_unix - 900, tz=ZoneInfo("UTC")).strftime(fmt),
            end=datetime.fromtimestamp(
                now_unix, tz=ZoneInfo("UTC")).strftime(fmt))
        coinbase_cents = parse_coinbase_candles_json(
            _fetch(coinbase_url, opener), now_unix)
        cents, confidence_bps = combine_btc_venues(
            kraken_cents, coinbase_cents)
        signed = sign_attestation(
            build_btc_attestation(observed, cents, confidence_bps),
            secret)
        # Self-verify under the same dispersion cap mint/liquidate
        # enforce, so the producer never emits an attestation the
        # consumer must refuse (unknown or >1% dispersion).
        _ledger.verify_attestation(
            signed, signed["oracle_pubkey"], now_unix,
            max_confidence_bps=_ledger.MAX_CONFIDENCE_BPS)
        return signed
    if asset not in SYMBOLS:
        raise OracleError(
            f"asset {asset!r} is not a Phase 1 attested asset "
            f"{sorted(SYMBOLS) + [BTCUSD_ASSET]}")
    symbol, assetclass = SYMBOLS[asset]
    # Ten days back always spans a weekend plus a holiday.
    fromdate = datetime.fromtimestamp(
        now_unix - 10 * 86_400, tz=CLOSE_TZ).strftime("%Y-%m-%d")
    text = _fetch(NASDAQ_URL.format(symbol=symbol,
                                    assetclass=assetclass,
                                    fromdate=fromdate),
                  opener)
    session, nasdaq_cents = parse_nasdaq_json(text, asset, now_unix)
    yahoo_cents = parse_yahoo_json(
        _fetch(YAHOO_URL.format(symbol=symbol), opener),
        asset, session)
    cents, confidence_bps = corroborate_equity_close(
        nasdaq_cents, yahoo_cents)
    signed = sign_attestation(
        build_attestation(asset, session, cents, confidence_bps),
        secret)
    # Self-verify under the same dispersion cap mint/liquidate
    # enforce, so the producer never emits an attestation the
    # consumer must refuse (unknown or >1% dispersion).
    _ledger.verify_attestation(
        signed, signed["oracle_pubkey"], now_unix,
        max_confidence_bps=_ledger.MAX_CONFIDENCE_BPS)
    return signed


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Fetch a live official close and emit a signed "
                    "oracle attestation (WP3). Signet prototype; "
                    "no real value settles on this feed.")
    parser.add_argument("asset", nargs="?", default=None,
                        choices=sorted(SYMBOLS) + [BTCUSD_ASSET])
    parser.add_argument("--pubkey-only", action="store_true",
                        help="print only the oracle x-only pubkey "
                             "derived from the key file and exit "
                             "(the out-of-band value to pin with "
                             "ledger.py pin-oracle; never take "
                             "the pin from an attestation JSON)")
    parser.add_argument("--key", default=DEFAULT_KEY_PATH,
                        help="oracle test key file (created 0600)")
    parser.add_argument("--now", type=int, default=None,
                        help="override current Unix time (testing)")
    args = parser.parse_args(argv)
    if args.asset is None and not args.pubkey_only:
        parser.error("asset is required unless --pubkey-only")
    now = args.now if args.now is not None else int(time.time())
    try:
        secret = load_or_create_key(args.key)
        if args.pubkey_only:
            print(bip340_pubkey(secret).hex())
            return 0
        signed = fetch_signed_attestation(args.asset, secret, now)
    except (OracleError, _ledger.LedgerError, OSError) as exc:
        print(f"oracle: {exc}", file=sys.stderr)
        return 1
    att = signed["attestation"]
    age_s = now - att["observed_at_unix"]
    print(json.dumps(signed, indent=2, sort_keys=True))
    print(f"# {att['asset']} {att['kind']} "
          f"US$ {att['price_usd_cents'] / 100:,.2f} via "
          f"{att['source']}, observed {age_s}s ago, "
          f"confidence_bps={att['confidence_bps']}"
          + (" (single source)" if att["confidence_bps"] == 0
             else " (source spread)"), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
