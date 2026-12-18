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
import stat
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
# Response-size / total-time bounds for venue fetches. The venue
# answers are small (measured live 14 Dec 2026: Nasdaq ~0.9 KB,
# Yahoo ~2.3 KB, Kraken OHLC ~57 KB, Coinbase candles ~21 KB), so
# 1 MiB is generous headroom, not a tight fit. Without a cap, a
# compromised or broken venue could stream unbounded bytes into
# memory before any parser gate runs; and the socket timeout
# alone is per-recv, so a slow drip (one byte just inside each
# timeout) could hold the producer -- and therefore minting --
# open indefinitely. The deadline bounds the whole body read.
MAX_VENUE_RESPONSE_BYTES = 1_048_576
# Largest venue price this producer will attest, USD: a trillion
# dollars per share/coin is absurd headroom over every Phase 1
# print (SPY ~US$ 724, BTC ~US$ 47k), and the bound exists so a
# finite-but-astronomical print ("1e999999" is a finite Decimal)
# refuses here instead of crashing the cents quantize with an
# uncaught decimal.Overflow (reproduced 14 Dec 2026).
MAX_VENUE_PRICE_USD = Decimal("1000000000000")
FETCH_TIMEOUT_SECS = 30
FETCH_DEADLINE_SECS = 60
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
    except RecursionError:
        # A body inside the size cap can still nest arrays/objects
        # ~500k deep; the C scanner recurses and raises
        # RecursionError, which escaped as a traceback instead of
        # a refusal (reproduced 14 Dec 2026). No venue payload
        # nests anywhere near the interpreter limit.
        raise OracleError(
            f"{label} nests too deeply to be a venue payload; "
            "refusing it")
    except (ValueError, UnicodeDecodeError) as exc:
        raise OracleError(f"{label} is not JSON: {exc}")


def _require_dict(value, label):
    if not isinstance(value, dict):
        raise OracleError(f"{label} is not a JSON object")
    return value


def _require_list(value, label):
    if not isinstance(value, list):
        raise OracleError(f"{label} is not a JSON array")
    return value


def _finite_decimal(value, label, currency=False):
    """A venue price field as a finite Decimal, or refusal.

    Strings are accepted only where the venue documents string
    prices (Nasdaq closes, Kraken VWAPs); callers pass the types
    their venue actually serves. ``Decimal`` happily parses
    ``"NaN"``/``"Infinity"`` strings that strict JSON refused as
    constants, and quantizing either crashed the producer with
    an uncaught ``InvalidOperation`` (reproduced 13 Dec 2026) --
    a non-finite price is a refusal, never a crash and never a
    silently skipped row.
    """
    if isinstance(value, bool) or not isinstance(
            value, (str, int, float)):
        raise OracleError(f"{label} {value!r} is not a price")
    try:
        text = str(value).strip()
        if currency:  # Nasdaq prints "$1,234.56"; no other leg does
            text = text.replace("$", "").replace(",", "")
        number = Decimal(text)
    except InvalidOperation:
        raise OracleError(f"{label} {value!r} is not a price")
    if not number.is_finite():
        raise OracleError(f"{label} {value!r} is not finite")
    if number.copy_abs() > MAX_VENUE_PRICE_USD:
        raise OracleError(
            f"{label} {value!r} exceeds the "
            f"US$ {MAX_VENUE_PRICE_USD} venue-price bound; "
            "refusing an astronomical print")
    return number


def _require_epoch(value, label):
    """A venue timestamp: a JSON integer, never bool/float/str.

    ``int()`` coercion truncated fractional stamps and parsed
    string stamps, so a malformed duplicate print could hide
    behind a coercion the duplicate gate never saw.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise OracleError(
            f"{label} {value!r} is not an integer timestamp")
    return value


# The last ``now`` whose derived instants all stay
# representable: the equity lookback (now - 10 days), the
# Coinbase window (now - 900s) and the attestation expiry
# (observed + 96h, observed at most now + the ledger's clock
# skew) are all converted with ``datetime.fromtimestamp`` or
# booked as Unix seconds. 253402300799 is
# 9999-12-31T23:59:59Z, the largest representable instant.
MAX_NOW_UNIX = 253_402_300_799 - 96 * 3_600 \
    - _ledger.MAX_CLOCK_SKEW_SECS


def _require_now_unix(now_unix):
    """The fetch clock: an integer Unix time in range.

    Until 2026-12-14 ``--now`` was never judged before use:
    a huge value escaped as a ``ValueError`` traceback from
    ``datetime.fromtimestamp`` (equity leg) or fetched live
    venue data only to refuse on missing minutes in the far
    future (BTC leg), a negative value fetched too -- and
    ``main`` created the oracle key file before either
    refusal, so a mistyped invocation minted a fresh key at
    whatever ``--key`` path it carried, the same
    pin-bricking hazard the ``--pubkey-only`` read gate
    closed from the other side. The ledger's verification
    time and the Rust signer's timestamps are unsigned, so
    a negative ``now`` could never verify either. Judged
    first, before the key file and before any network call.
    """
    if isinstance(now_unix, bool) \
            or not isinstance(now_unix, int):
        raise OracleError(
            f"now {now_unix!r} is not an integer Unix time")
    if not 0 <= now_unix <= MAX_NOW_UNIX:
        raise OracleError(
            f"now {now_unix} is outside 0..{MAX_NOW_UNIX}; "
            "refusing to fetch or sign against a clock no "
            "attestation could verify under")
    return now_unix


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

# A legitimate key file is 64 hex chars and a newline. The
# cap leaves room for whitespace and nothing else: until
# 2026-12-14 the file was buffered whole before the length
# check refused it, a FIFO at the key path blocked the open
# forever, and a 0700 directory escaped as an
# IsADirectoryError traceback (all reproduced).
MAX_KEY_FILE_BYTES = 4096


def _load_key_file(path):
    """The secret in an existing key file, or None if absent.

    The mode is judged on the opened descriptor, so the file
    whose permissions were checked is the file read -- the
    old exists()/stat()/open() sequence checked one inode
    and could read another swapped in between.
    """
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise OracleError(
            f"cannot read oracle key file {path}: {exc}")
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OracleError(
                f"oracle key file {path} is not a regular "
                "file; refusing to read a secret from it")
        mode = st.st_mode & 0o777
        if mode & 0o077:
            raise OracleError(
                f"oracle key file {path} has mode {mode:04o}; "
                "refusing a group/other-readable secret")
        with os.fdopen(fd, "rb") as fh:
            fd = None
            raw = fh.read(MAX_KEY_FILE_BYTES + 1)
    except OSError as exc:
        raise OracleError(
            f"cannot read oracle key file {path}: {exc}")
    finally:
        if fd is not None:
            os.close(fd)
    if len(raw) > MAX_KEY_FILE_BYTES:
        raise OracleError(
            f"oracle key file {path} is over the "
            f"{MAX_KEY_FILE_BYTES}-byte cap; refusing to "
            "buffer it whole")
    try:
        hex_text = raw.decode("ascii").strip()
    except UnicodeDecodeError:
        raise OracleError(
            f"oracle key file {path} is not ASCII hex; "
            "refusing it")
    try:
        secret = bytes.fromhex(hex_text)
    except ValueError as exc:
        raise OracleError(f"oracle key file is not hex: {exc}")
    if len(secret) != 32:
        raise OracleError("oracle secret must be 32 bytes")
    return secret


def load_or_create_key(path=DEFAULT_KEY_PATH):
    """Load the oracle test secret, creating it (0600) if absent.

    Refuses a key file readable by group/other: testnet keys are
    valueless, but the habit is the point (PHASE1_PLAN.md WP7).
    """
    existing = _load_key_file(path)
    if existing is not None:
        return existing
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    secret = secrets.token_bytes(32)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                     0o600)
    except FileExistsError:
        # Another invocation created it first; load theirs --
        # two signers with different keys would pin one pubkey
        # and sign with the other.
        created = _load_key_file(path)
        if created is None:
            raise OracleError(
                f"oracle key file {path} vanished while "
                "being created; refusing to guess a key")
        return created
    except OSError as exc:
        raise OracleError(
            f"cannot create oracle key file {path}: {exc}")
    with os.fdopen(fd, "w") as fh:
        fh.write(secret.hex() + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    return secret


def load_existing_key(path=DEFAULT_KEY_PATH):
    """Load the oracle test secret; refuse if the file is absent.

    ``--pubkey-only`` is a read: it prints the out-of-band value
    the operator pins in the ledger, and the pin is one-shot --
    a different key can never be pinned over it. Until
    2026-12-14 it went through ``load_or_create_key``, so a
    mistyped ``--key`` path silently created a fresh key file
    (directories included) and printed that key's pubkey
    (reproduced): pinning it bricked the ledger's oracle pin,
    because the real oracle's attestations then refused
    forever. Only a fetch -- the act that signs -- may create
    the key; reading the pin value creates nothing.
    """
    existing = _load_key_file(path)
    if existing is None:
        raise OracleError(
            f"oracle key file {path} does not exist; "
            "--pubkey-only reads the existing key only "
            "(check the --key path -- fetching an attestation "
            "creates the key on first use)")
    return existing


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
    official close). No row is ever skipped as malformed: a
    skipped row can be the newest session, and skipping it
    attested the previous session's close as the latest
    (reproduced 13 Dec 2026: newest row ``"N/A"`` attested the
    day before, Yahoo corroborating that older day exactly) --
    a stale equity leg inside the 96-hour freshness window,
    pricing mint debt off a session that is no longer latest.
    """
    if asset not in SYMBOLS:
        raise OracleError(
            f"asset {asset!r} is not a Phase 1 attested asset "
            f"{sorted(SYMBOLS)}")
    payload = _require_dict(
        _strict_json_loads(text, "Nasdaq response"),
        "Nasdaq response")
    data = _require_dict(payload.get("data"), "Nasdaq data")
    symbol, _assetclass = SYMBOLS[asset]
    if data.get("symbol") != symbol:
        raise OracleError(
            f"Nasdaq returned symbol {data.get('symbol')!r}, "
            f"not {symbol!r}; refusing a price for the wrong asset")
    table = _require_dict(data.get("tradesTable"),
                          "Nasdaq tradesTable")
    rows = _require_list(table.get("rows"), "Nasdaq rows")
    if not rows:
        raise OracleError("Nasdaq response has no daily bars")
    parsed = []
    # A set, not a rescan of ``parsed`` per row: the duplicate
    # check was quadratic in a venue-chosen row count, and
    # 15,000 distinct rows (645 KB, inside the 1 MiB venue
    # cap) took 35.1 s against 5.8 s for 5,000 (measured
    # 2026-12-18, loaded VM). Same rows accepted, same
    # duplicate refused, in row order.
    seen_sessions = set()
    for row in rows:
        row = _require_dict(row, "Nasdaq row")
        raw_date = row.get("date")
        if not isinstance(raw_date, str):
            raise OracleError(
                f"Nasdaq row date {raw_date!r} is not a string; "
                "refusing to skip a row that may be the newest "
                "session")
        try:
            session = datetime.strptime(
                raw_date.strip(), "%m/%d/%Y").date()
        except ValueError:
            raise OracleError(
                f"Nasdaq row date {raw_date!r} is unparseable; "
                "refusing to skip a row that may be the newest "
                "session")
        if not isinstance(row.get("close"), str):
            raise OracleError(
                f"Nasdaq close for {session} is not a string; "
                "refusing to skip the row")
        close = _finite_decimal(
            row["close"], f"Nasdaq close for {session}",
            currency=True)
        if close <= 0:
            raise OracleError(
                f"Nasdaq close {close} for {session} is not "
                "positive")
        if session in seen_sessions:
            raise OracleError(
                f"Nasdaq printed session {session} twice; "
                "refusing to let row order pick the close")
        seen_sessions.add(session)
        parsed.append((session, close))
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


def parse_yahoo_json(text, asset, session, now_unix=None):
    """Yahoo chart JSON -> close cents for exactly `session`.

    The corroborating leg must price the identical session the
    Nasdaq leg attests: a stale Yahoo series missing that date,
    a wrong symbol/currency, a null or non-positive close, or a
    chart error all refuse -- corroborating a different day
    corroborates nothing. When the caller supplies the fetch
    clock (the live path always does), the symmetric staleness
    refuses too: until 2026-12-18 a Nasdaq feed stuck on the
    prior session attested that close whenever Yahoo still
    carried the old day, even with a newer completed session
    in the same Yahoo series (reproduced: Nasdaq at 72,436
    cents on 8 Dec, Yahoo also printing 9 Dec at 68,800, the
    25-hour-old close attested 5.28% over the latest one) --
    a cross-check that ignores the second source's newest
    print catches a stale Yahoo, never a stale Nasdaq. A
    newer bar whose close has not happened yet is today's
    intraday bar and stays legal; a bar dated after today
    (America/New_York) is a future print and refuses. Yahoo daily timestamps are the 09:30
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
    payload = _require_dict(
        _strict_json_loads(text, "Yahoo response"),
        "Yahoo response")
    chart = _require_dict(payload.get("chart"), "Yahoo chart")
    if chart.get("error"):
        raise OracleError(f"Yahoo chart error: {chart['error']}")
    results = chart.get("result")
    if results is None:
        results = []
    results = _require_list(results, "Yahoo chart result")
    if len(results) != 1:
        raise OracleError(
            f"Yahoo returned {len(results)} chart results, not 1")
    result = _require_dict(results[0], "Yahoo chart result[0]")
    meta = _require_dict(result.get("meta"), "Yahoo meta")
    symbol, _assetclass = SYMBOLS[asset]
    if meta.get("symbol") != symbol or meta.get("currency") != "USD":
        raise OracleError(
            f"Yahoo returned {meta.get('symbol')!r}/"
            f"{meta.get('currency')!r}, not {symbol!r}/'USD'; "
            "refusing a price for the wrong asset")
    timestamps = _require_list(result.get("timestamp"),
                               "Yahoo timestamps")
    indicators = _require_dict(result.get("indicators"),
                               "Yahoo indicators")
    quote = _require_list(indicators.get("quote"),
                          "Yahoo quote indicators")
    if len(quote) != 1:
        raise OracleError(
            f"Yahoo returned {len(quote)} quote series, not 1")
    closes = _require_list(
        _require_dict(quote[0], "Yahoo quote series").get("close"),
        "Yahoo closes")
    if len(timestamps) != len(closes) or not timestamps:
        raise OracleError(
            "Yahoo timestamps/closes are missing or misaligned")
    if now_unix is not None:
        _require_now_unix(now_unix)
    matches = []
    prints = []
    for stamp, close in zip(timestamps, closes):
        # No skipped prints: a malformed stamp or close can be
        # a second print of the attested session hiding behind
        # the duplicate gate. Null closes are Yahoo's documented
        # no-trade marker and stay legal off-session; the
        # attested session's own null refuses below.
        stamp = _require_epoch(stamp, "Yahoo timestamp")
        if close is not None and (
                isinstance(close, bool)
                or not isinstance(close, (int, float))):
            raise OracleError(
                f"Yahoo close {close!r} is not a number; "
                "refusing to skip the print")
        try:
            day = datetime.fromtimestamp(stamp, tz=CLOSE_TZ).date()
        except (ValueError, OverflowError, OSError):
            raise OracleError(
                f"Yahoo timestamp {stamp} is out of range; "
                "refusing to skip the print")
        prints.append((day, close))
        if day == session:
            matches.append(close)
    if now_unix is not None:
        today = datetime.fromtimestamp(now_unix, tz=CLOSE_TZ).date()
        for day, close in prints:
            if day > today:
                raise OracleError(
                    f"Yahoo printed session {day}, after today "
                    f"{today} (America/New_York); refusing a "
                    "future-dated series")
            if day > session and close is not None and \
                    close_unix(day) <= now_unix \
                    + _ledger.MAX_CLOCK_SKEW_SECS:
                # A completed session newer than the attested
                # one exists in the corroborating series: the
                # primary feed is stale, and its old close must
                # not be signed as the latest inside the 96-hour
                # freshness window. A null newer bar printed no
                # close and proves no session.
                raise OracleError(
                    f"Yahoo has completed session {day}, newer "
                    f"than the Nasdaq latest {session}; refusing "
                    "to attest a stale primary feed's close as "
                    "the latest")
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
        cents = int((_finite_decimal(
            close, f"Yahoo close for {session}") * 100).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP))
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
    for cents in (first_cents, second_cents):
        if isinstance(cents, bool) or not isinstance(cents, int) \
                or cents <= 0:
            # Until 2026-12-18 (0, 0) escaped as an uncaught
            # ZeroDivisionError and float cents returned float
            # price/confidence; the parsers upstream refuse
            # non-positive prints, and this gate must refuse --
            # never crash or widen the type -- if one reaches it.
            raise OracleError(
                f"{label}: {cents!r} is not a positive integer "
                "number of cents; refusing to measure a spread "
                "against it")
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


def _read_bounded(response, url, _clock=time.monotonic):
    """Read a venue body under the size cap and total deadline.

    Reads at most ``MAX_VENUE_RESPONSE_BYTES + 1`` bytes, in
    chunks, so an oversized answer is refused after buffering
    one byte past the cap instead of the whole stream; a body
    that takes longer than ``FETCH_DEADLINE_SECS`` in total
    (slow drip inside the per-recv socket timeout) is refused
    too. Nothing is parsed or signed from a refused body.
    """
    read_chunk = getattr(response, "read1", None)
    if not callable(read_chunk):
        read_chunk = response.read
    start = _clock()
    chunks = []
    total = 0
    while True:
        if _clock() - start > FETCH_DEADLINE_SECS:
            raise OracleError(
                f"venue answer from {url} took longer than "
                f"{FETCH_DEADLINE_SECS}s to arrive; refusing to "
                f"attest a slow-dripped print")
        chunk = read_chunk(
            min(65_536, MAX_VENUE_RESPONSE_BYTES + 1 - total))
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_VENUE_RESPONSE_BYTES:
            raise OracleError(
                f"venue answer from {url} exceeds "
                f"{MAX_VENUE_RESPONSE_BYTES} bytes; refusing to "
                f"buffer or attest an unbounded response")
        chunks.append(chunk)
    if _clock() - start > FETCH_DEADLINE_SECS:
        raise OracleError(
            f"venue answer from {url} took longer than "
            f"{FETCH_DEADLINE_SECS}s to arrive; refusing to "
            f"attest a slow-dripped print")
    return b"".join(chunks)


def _fetch(url, opener):
    request = urllib.request.Request(
        url, headers={"User-Agent": "satoshi-mirror-oracle/0.1",
                      "Accept": "application/json"})
    with _resolve_opener(opener)(
            request, timeout=FETCH_TIMEOUT_SECS) as response:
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
        body = _read_bounded(response, request.full_url)
        try:
            return body.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise OracleError(
                f"venue answer from {request.full_url} is not "
                f"valid UTF-8 ({exc}); refusing to attest it"
            ) from exc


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
    payload = _require_dict(
        _strict_json_loads(text, "BTC OHLC response"),
        "BTC OHLC response")
    if payload.get("error"):
        raise OracleError(
            f"BTC OHLC venue error: {payload['error']}")
    result = _require_dict(payload.get("result"),
                           "BTC OHLC result")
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
    # Completed minutes only: a candle starting at S is complete
    # at S+60. The newest usable start is the last minute that
    # has fully elapsed. Only these window minutes are priced,
    # so only their VWAPs are judged: Kraken prints VWAP 0.0
    # for a zero-volume minute, and the venue returns ~720
    # candles (12 h) -- one tradeless minute hours before the
    # window refused the whole collateral leg (reproduced live
    # 15 Dec 2026, minute 1797322620). Shape, epoch and
    # duplicate checks still cover every row, so a malformed
    # second print of a window minute still refuses.
    newest_start = (now_unix // 60 - 1) * 60
    starts = [newest_start - 60 * i
              for i in range(BTC_TWAP_MINUTES - 1, -1, -1)]
    window = set(starts)
    candles = {}
    for row in series[0]:
        # No skipped candles: a malformed second print of a
        # window minute bypassed the duplicate gate and the
        # surviving print attested alone (reproduced 13 Dec
        # 2026). Kraken's documented row is 8 fields with
        # string prices; anything else is not this venue's
        # print and refuses the round.
        if not isinstance(row, list) or len(row) != 8:
            raise OracleError(
                f"BTC OHLC candle {row!r} is not an 8-field "
                "row; refusing to skip it")
        start = _require_epoch(row[0], "BTC OHLC candle time")
        if start in candles:
            raise OracleError(
                f"BTC OHLC series prints minute {start} "
                "twice; refusing to let row order pick "
                "the VWAP")
        if start not in window:
            candles[start] = None
            continue
        if not isinstance(row[5], str):
            raise OracleError(
                f"BTC OHLC VWAP for minute {start} is not a "
                "string; refusing to skip the candle")
        vwap = _finite_decimal(
            row[5], f"BTC OHLC VWAP for minute {start}")
        if vwap <= 0:
            raise OracleError(
                f"BTC OHLC VWAP {vwap} for minute {start} is "
                "not positive")
        candles[start] = vwap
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
    starts = _completed_minute_starts(now_unix)
    window = set(starts)
    closes = {}
    for row in payload:
        # Same no-skip rule as the Kraken leg: Coinbase's
        # documented row is 6 numeric fields, and a malformed
        # second print of a window minute must refuse, not
        # vanish behind the duplicate gate.
        if not isinstance(row, list) or len(row) != 6:
            raise OracleError(
                f"Coinbase candle {row!r} is not a 6-field "
                "row; refusing to skip it")
        start = _require_epoch(row[0], "Coinbase candle time")
        if start in closes:
            raise OracleError(
                f"Coinbase candles print minute {start} "
                "twice; refusing to let row order pick "
                "the close")
        if start not in window:
            # Same window-only value judgement as the Kraken
            # leg: only the priced minutes' closes are judged.
            closes[start] = None
            continue
        if isinstance(row[4], bool) or not isinstance(
                row[4], (int, float)):
            raise OracleError(
                f"Coinbase close for minute {start} is not a "
                "number; refusing to skip the candle")
        close = _finite_decimal(
            row[4], f"Coinbase close for minute {start}")
        if close <= 0:
            raise OracleError(
                f"Coinbase close {close} for minute {start} "
                "is not positive")
        closes[start] = close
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
    _require_now_unix(now_unix)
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
        asset, session, now_unix=now_unix)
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
    parser.add_argument("--key", action=_ledger._OnceAction,
                        default=DEFAULT_KEY_PATH,
                        help="oracle test key file (created 0600)")
    parser.add_argument("--now", action=_ledger._OnceAction,
                        type=_ledger._canonical_int, default=None,
                        help="override current Unix time (testing)")
    args = parser.parse_args(argv)
    if args.asset is None and not args.pubkey_only:
        parser.error("asset is required unless --pubkey-only")
    if args.pubkey_only and (args.asset is not None
                             or args.now is not None):
        # Mode gate: --pubkey-only is a key read, not a fetch.
        # Until 2026-12-14 an asset and/or --now beside it were
        # silently ignored (even a refused clock: ``mSPY
        # --pubkey-only --now -5`` printed the pubkey, exit 0),
        # so an operator who believed they had fetched an
        # attestation held only the pin value -- and a script
        # piping stdout into an attestation file would carry
        # the wrong artefact downstream. Refuse before the key
        # file is read or created; name the ignored argument.
        ignored = ("asset " + args.asset if args.asset is not None
                   else "--now")
        print(f"oracle: --pubkey-only reads the key only and "
              f"takes no {ignored}; drop --pubkey-only to fetch "
              f"an attestation, or drop the {ignored} to print "
              f"the pin value", file=sys.stderr)
        return 1
    now = args.now if args.now is not None else int(time.time())
    try:
        if not args.pubkey_only:
            # Judged before the key file: a refused fetch
            # creates no key (see _require_now_unix).
            _require_now_unix(now)
        secret = (load_existing_key(args.key) if args.pubkey_only
                  else load_or_create_key(args.key))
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
