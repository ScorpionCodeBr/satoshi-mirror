#!/usr/bin/env python3
"""Emulated Phase 2 success-criterion run (3 months, logical hours).

ROADMAP.md Phase 2 success criterion: "3 months of testnet
operation with no insurance-fund draw and no depeg >1% for
>1 hour on any asset". ``amm_testnet.py`` already records
logical-tick depeg observations, but it has no duration or
coverage requirement and no insurance-draw accounting, so
nothing could actually judge the criterion. This module is
that judge, plus a deterministic long-run driver that feeds
it:

- ``Phase2Criterion`` -- the tracker. Conventions, stated
  plainly because the criterion's words need them: 3 months
  is 90 days x 24 = 2,160 hourly observations
  (``required_hours``); each hourly observation represents
  that hour bucket, so "no depeg >1% for >1 hour" means no
  symbol may sit above 100 bps for more than 1 consecutive
  hourly bucket (``max_depeg_stretch_buckets``). Exactly
  100 bps is not >1% and never counts toward a stretch.
  Coverage must be contiguous: a gap in hourly coverage
  fails, because unobserved time proves nothing -- a run
  cannot pass by not looking. Any insurance-fund draw
  above zero fails, however clean the peg. ``verdict()``
  distinguishes ``pass`` / ``fail`` / ``incomplete`` with
  human-readable reasons; a failure already on record
  (gap, over-long stretch, draw) is a fail even before the
  full duration has elapsed, because no later hour can
  undo it.
- ``run_emulated_phase2`` -- a seeded, deterministic driver
  over ``amm_testnet.AmmTestnet`` with all seven wave pools
  live (launch mSPY/mAAPL/mPETR4, expansion
  mVALE3/mMSFT/mQQQ, second wave mMXRF11). Each logical
  hour: a small seeded oracle walk in exact Fraction bps,
  scheduled stress (corroborated few-percent jumps;
  uncorroborated >10% moves that halt one pool, are
  corroborated the next hour and lift after two clean
  oracle rounds that same hour; uncorroborated +/-12%
  BTC/USD bad prints that latch the system-wide BTC halt
  (ORACLE_SPEC section 7) in every pool for one bucket --
  flow skipped while it stands is counted, never hidden --
  and lift the next hour on the corroborated true print
  plus two clean BTC oracle rounds; oversized swap
  attempts the depeg guard refuses, counted rather than
  hidden),
  alternating-direction swaps sized at 1/200 of the qBTC
  reserve in value in both directions (sizing each leg by
  its own token reserve lets the real reserves drift
  single-sided as the oracle walks, until the depeg guard
  refuses a third of the flow -- measured, then fixed), a
  daily insurance sweep, then the hourly
  observation. Oracle prices are quantised to a 1/1,000,000
  qBTC grid each hour so exact Fractions stay bounded over
  2,160 compounding moves instead of growing without limit.
  The optional ``shortfall`` argument injects a modelled
  insurance draw at a stated hour -- a fault-injection
  input for tests, not a discovered event.

Modelled positions (wired in 2026-12-16): alongside the AMM
pools, the driver opens one ``mirror_chain.MirrorChain``
position per symbol at its class target ratio and reprices
hourly -- by default BTC/USD on its own seeded walk with
scheduled corroborated crashes (-20% at hour 1000, -25% at
hour 1700, partial recoveries after), each asset's USD price
on an independent seeded walk that also takes the scheduled
corroborated jumps. With ``price_path=`` injected (the
composed criterion run does this), positions reprice at the
shared path's hourly marks instead, and each AMM pool's
oracle price is the path-implied asset/BTC ratio normalised
to the pool's seeded ratio (a constant unit scale per
symbol, so pool depth and the depeg guard behave as before
while oracle moves are exactly the shared path's relative
moves -- a BTC crash moves every pool's qBTC price, as it
would in production; path moves are corroborated by
construction, and the scheduled halts remain uncorroborated
bad prints deviating from the path, corroborated back to
the path price the next hour). Keepers liquidate every hour
at/below the class line, so an insurance draw is now an
event the engine produces (or not), recorded into the
criterion in qBTC when it happens; ``shortfall`` remains only as a
fault-injection input, and ``btc_shock`` injects a single
extra BTC move so tests can prove the draw path end to end.
Class assignment here is an emulation assumption (broad
ETFs/large caps A, Brazilian cyclicals B, the FII C), not a
registry classification.

Honest limits -- emulation only: the hours are logical, not
wall-clock; the oracle/BTC/asset paths are seeded models, not
market data, and prove nothing about real prices; positions
are passive (no owner top-ups, no keeper latency or gas, so
liquidation is same-bucket -- a real gap could draw where
this run does not); every oracle update also carries the
hour's BTC/USD leg (the same print that reprices the
positions: scheduled crashes, the ``btc_shock`` gap and
shared-path moves are corroborated by construction, the
small walk is not, and the scheduled bad prints above are
the uncorroborated systemic-halt scenario -- rounds and
the clock remain modelled caller inputs, as in the books);
there is no rollup, no public testnet
and no bug bounty (external-actor items, post-v1.0); the
fund is per-class (owner decision 2026-12-16), so draws
recorded per symbol book against that symbol's class
sub-fund. Exact int/Fraction arithmetic throughout, no
floats near money, throwaway amounts, never real funds or
mainnet.
"""

import random
from fractions import Fraction

from amm import AmmError
from mirror_chain import MirrorChain
from price_path import PricePathError, check_price_path
from amm_testnet import (
    EXPANSION_SYMBOLS, LAUNCH_SYMBOLS, SECOND_WAVE_SYMBOLS,
    AmmTestnet,
)

ALL_SYMBOLS = LAUNCH_SYMBOLS + EXPANSION_SYMBOLS + SECOND_WAVE_SYMBOLS
REQUIRED_HOURS = 90 * 24          # 3 months, stated convention
MAX_DEPEG_STRETCH_BUCKETS = 1     # ">1 hour" = >1 hourly bucket
DEPEG_LIMIT_BPS = 100             # 1%
DEFAULT_SEED = 20261216

# Round qBTC-per-mASSET oracle prices and proportional depth:
# every pool seeds 20,000,000 mASSET minor units against
# price x that many qBTC minor units, so depth is comparable
# across pools and a 1/200-reserve swap always pays a fee
# large enough for the 20% insurance skim to be non-zero.
_PRICES = {
    "mSPY": Fraction(2), "mAAPL": Fraction(1),
    "mPETR4": Fraction(1, 2), "mVALE3": Fraction(1, 4),
    "mMSFT": Fraction(3), "mQQQ": Fraction(4),
    "mMXRF11": Fraction(1, 8),
}
_SEED_M = 20_000_000
_PRICE_GRID = 1_000_000           # oracle quantisation denominator
_WALK_BPS = 25                    # hourly walk bound, +/- bps

# Scheduled stress, by logical hour. Corroborated jumps are a
# few percent (accepted, pool recentres); halts are
# uncorroborated +12% moves corroborated the next hour
# and lifted by two clean oracle rounds;
# oversized attempts are a full-reserve swap the depeg guard
# must refuse. All three kinds land inside the first 48
# hours as well as repeating across the full run, so a short
# driver run exercises the same machinery.
_CORROBORATED_JUMPS = {10: ("mSPY", 320), 720: ("mPETR4", -280),
                       1440: ("mQQQ", 350), 2000: ("mMXRF11", -300)}
_HALT_EVENTS = {24: "mPETR4", 1080: "mMSFT", 1800: "mVALE3"}
_OVERSIZED_ATTEMPTS = {36: "mSPY", 900: "mAAPL", 1620: "mQQQ"}
# Systemic BTC halt scenario (ORACLE_SPEC section 7): an
# uncorroborated BTC/USD bad print this many bps from the
# hour's true print, fed on every pool's oracle update, so
# the shared halt latches venue-wide and that bucket's flow
# is skipped (counted); the next hour the true print is
# corroborated and two clean BTC rounds lift it before flow.
_BTC_HALT_EVENTS = {42: 1_200, 1200: 1_200, 1950: -1_200}

# Modelled positions: one per symbol, passive owners, hourly
# keeper liquidation. BTC/USD starts at $100,000 (cents) and
# walks on a separate seeded stream so the AMM sequence above
# is unchanged; scheduled crashes exercise liquidation without
# gapping through 100% in a single bucket.
_SYMBOL_CLASS = {"mSPY": "A", "mAAPL": "A", "mPETR4": "B",
                 "mVALE3": "B", "mMSFT": "A", "mQQQ": "A",
                 "mMXRF11": "C"}
_BTC_START_CENTS = 10_000_000
_POSITION_VALUE_CENTS = 100_000_000     # $1M notional each
_BTC_MOVES = {1000: -2_000, 1100: 1_200,
              1700: -2_500, 1800: 1_500}


class Phase2Error(ValueError):
    """Refused criterion input; tracker state is unchanged."""


def _require_int(value, label, minimum=None):
    if isinstance(value, bool) or not isinstance(value, int):
        raise Phase2Error(f"{label} must be an integer, got {value!r}")
    if minimum is not None and value < minimum:
        raise Phase2Error(f"{label} must be >= {minimum}, got {value}")
    return value


def _require_exact(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise Phase2Error(
            f"{label} must be an int or Fraction (no floats near "
            f"money), got {value!r}")
    return Fraction(value)


class Phase2Criterion:
    """Judge the Phase 2 success criterion over hourly buckets."""

    def __init__(self, symbols, required_hours=REQUIRED_HOURS,
                 max_depeg_stretch_buckets=MAX_DEPEG_STRETCH_BUCKETS,
                 depeg_limit_bps=DEPEG_LIMIT_BPS):
        symbols = tuple(symbols)
        if not symbols:
            raise Phase2Error("expected symbol set must not be empty")
        if len(set(symbols)) != len(symbols) or any(
                not isinstance(s, str) or not s for s in symbols):
            raise Phase2Error(
                f"symbols must be distinct non-empty strings, "
                f"got {symbols!r}")
        self.symbols = symbols
        self.required_hours = _require_int(
            required_hours, "required_hours", minimum=1)
        self.max_depeg_stretch_buckets = _require_int(
            max_depeg_stretch_buckets, "max_depeg_stretch_buckets",
            minimum=0)
        self.depeg_limit_bps = _require_exact(
            depeg_limit_bps, "depeg_limit_bps")
        if self.depeg_limit_bps < 0:
            raise Phase2Error("depeg_limit_bps must be >= 0")
        self._first_hour = None
        self._last_hour = None
        self._observed_hours = 0
        self._gaps = []            # (first_missing, last_missing)
        self._per_symbol = {
            s: {"observed_hours": 0,
                "longest_depeg_stretch_buckets": 0,
                "current_stretch_buckets": 0,
                "max_deviation_bps": Fraction(0),
                "insurance_draw_total": Fraction(0),
                "insurance_draw_count": 0}
            for s in symbols}
        self._draws = []           # (hour, symbol, amount)

    def observe(self, hour, deviations_bps):
        """Record one hour bucket for exactly the expected set.

        Deviations may be signed; the absolute value is what
        the criterion judges. Hours must strictly increase --
        re-observing an hour would double-count it, and a
        skipped hour is recorded as a coverage gap.
        """
        _require_int(hour, "hour", minimum=0)
        if not isinstance(deviations_bps, dict):
            raise Phase2Error(
                f"deviations_bps must be a dict, got {deviations_bps!r}")
        missing = [s for s in self.symbols if s not in deviations_bps]
        extra = [s for s in deviations_bps if s not in self._per_symbol]
        if missing or extra:
            raise Phase2Error(
                f"observation must cover exactly {list(self.symbols)}; "
                f"missing={missing} extra={extra}")
        # Validate every value before mutating any state.
        deviations = {
            s: abs(_require_exact(deviations_bps[s],
                                  f"deviation for {s}"))
            for s in self.symbols}
        if self._last_hour is not None and hour <= self._last_hour:
            raise Phase2Error(
                f"hour {hour} does not advance past "
                f"{self._last_hour}; observations are append-only")
        gap = (self._last_hour is not None
               and hour > self._last_hour + 1)
        if gap:
            self._gaps.append((self._last_hour + 1, hour - 1))
        if self._first_hour is None:
            self._first_hour = hour
        self._last_hour = hour
        self._observed_hours += 1
        for symbol, deviation in deviations.items():
            record = self._per_symbol[symbol]
            record["observed_hours"] += 1
            record["max_deviation_bps"] = max(
                record["max_deviation_bps"], deviation)
            if deviation > self.depeg_limit_bps:
                # A gap breaks the stretch as a measurement,
                # but the gap itself already fails the verdict.
                record["current_stretch_buckets"] = (
                    1 if gap
                    else record["current_stretch_buckets"] + 1)
                record["longest_depeg_stretch_buckets"] = max(
                    record["longest_depeg_stretch_buckets"],
                    record["current_stretch_buckets"])
            else:
                record["current_stretch_buckets"] = 0
        return deviations

    def record_insurance_draw(self, hour, symbol, amount):
        """Record an insurance-fund draw for a shortfall (> 0)."""
        _require_int(hour, "hour", minimum=0)
        if symbol not in self._per_symbol:
            raise Phase2Error(
                f"insurance draw for unknown symbol {symbol!r}; "
                f"expected {list(self.symbols)}")
        amount = _require_exact(amount, "insurance draw amount")
        if amount <= 0:
            raise Phase2Error(
                f"insurance draw amount must be > 0, got {amount}")
        record = self._per_symbol[symbol]
        record["insurance_draw_total"] += amount
        record["insurance_draw_count"] += 1
        self._draws.append((hour, symbol, amount))
        return amount

    def verdict(self):
        """Pass / fail / incomplete, with reasons and the record."""
        reasons = []
        failures = []
        if self._gaps:
            failures.append(
                "gap in hourly coverage (unobserved time proves "
                f"nothing): missing hours {self._gaps}")
        for symbol in self.symbols:
            record = self._per_symbol[symbol]
            if self._observed_hours and \
                    record["observed_hours"] != self._observed_hours:
                failures.append(
                    f"{symbol} observed for "
                    f"{record['observed_hours']} of "
                    f"{self._observed_hours} hours")
            if record["longest_depeg_stretch_buckets"] > \
                    self.max_depeg_stretch_buckets:
                failures.append(
                    f"{symbol} depegged >{self.depeg_limit_bps} bps "
                    f"for {record['longest_depeg_stretch_buckets']} "
                    f"consecutive hourly buckets, over the "
                    f"{self.max_depeg_stretch_buckets}-bucket budget")
            if record["insurance_draw_total"] > 0:
                failures.append(
                    f"{symbol} drew {record['insurance_draw_total']} "
                    f"from the insurance fund in "
                    f"{record['insurance_draw_count']} draw(s); "
                    "the criterion allows none")
        if self._observed_hours < self.required_hours:
            reasons.append(
                f"coverage {self._observed_hours} of "
                f"{self.required_hours} required hours")
        if failures:
            status = "fail"
            reasons = failures + reasons
        elif reasons:
            status = "incomplete"
        else:
            status = "pass"
            reasons = [
                f"{self._observed_hours} contiguous hourly buckets "
                f"across {len(self.symbols)} assets, no insurance "
                f"draw, no depeg stretch over "
                f"{self.max_depeg_stretch_buckets} bucket(s)"]
        return {
            "status": status,
            "passed": status == "pass",
            "reasons": reasons,
            "required_hours": self.required_hours,
            "observed_hours": self._observed_hours,
            "coverage_hours": self._observed_hours,
            "first_hour": self._first_hour,
            "last_hour": self._last_hour,
            "gaps": list(self._gaps),
            "max_depeg_stretch_buckets":
                self.max_depeg_stretch_buckets,
            "depeg_limit_bps": self.depeg_limit_bps,
            "per_symbol": {
                s: dict(self._per_symbol[s]) for s in self.symbols},
            "insurance_draw_count": len(self._draws),
            "insurance_draw_total": sum(
                (amount for _, _, amount in self._draws), Fraction(0)),
            "insurance_draws": list(self._draws),
        }


def _quantised(price):
    """Exact price quantised to the price grid, half up."""
    scaled = price * _PRICE_GRID
    # Round half up in integers; the grid keeps denominators
    # bounded over thousands of compounding hourly moves.
    units = (2 * scaled.numerator + scaled.denominator) \
        // (2 * scaled.denominator)
    return Fraction(max(units, 1), _PRICE_GRID)


def _moved_price(price, bps):
    """Price moved by exact bps, quantised to the price grid."""
    return _quantised(price * Fraction(10_000 + bps, 10_000))


def _deploy_seeded():
    net = AmmTestnet()
    net.deploy_launch_pools(
        {s: _PRICES[s] for s in LAUNCH_SYMBOLS})
    for symbol in LAUNCH_SYMBOLS:
        net.add_liquidity(symbol, "lp", _SEED_M,
                          int(_PRICES[symbol] * _SEED_M))
    net.deploy_expansion_pools(
        {s: _PRICES[s] for s in EXPANSION_SYMBOLS})
    for symbol in EXPANSION_SYMBOLS:
        net.add_liquidity(symbol, "lp", _SEED_M,
                          int(_PRICES[symbol] * _SEED_M))
    net.deploy_second_wave(
        {s: _PRICES[s] for s in SECOND_WAVE_SYMBOLS})
    for symbol in SECOND_WAVE_SYMBOLS:
        net.add_liquidity(symbol, "lp", _SEED_M,
                          int(_PRICES[symbol] * _SEED_M))
    return net


def run_emulated_phase2(hours=REQUIRED_HOURS, seed=DEFAULT_SEED,
                        shortfall=None, btc_shock=None,
                        price_path=None):
    """Run the deterministic emulated Phase 2 criterion run.

    ``shortfall`` is an optional fault-injection input,
    ``(hour, symbol, amount_q)``: a modelled insurance draw
    recorded at that hour, so tests can prove the verdict
    fails on a draw. It is an input event, not something
    the driver discovers. ``price_path`` optionally injects
    a shared ``price_path.PricePath`` (see that module for
    mark conventions): modelled positions reprice at its
    hourly marks and AMM oracle prices follow its
    asset/BTC ratios. Without it the driver walks its own
    seeded streams exactly as before. A path whose length or
    symbols do not match this run is refused before anything
    runs. ``btc_shock`` with a path transforms this book's
    copy of the path (a per-book fault injection; the shared
    path object is unchanged).
    """
    _require_int(hours, "hours", minimum=1)
    _require_int(seed, "seed")
    if btc_shock is not None:
        try:
            shock_hour, shock_bps = btc_shock
        except (TypeError, ValueError):
            raise Phase2Error(
                "btc_shock must be (hour, bps), "
                f"got {btc_shock!r}") from None
        _require_int(shock_hour, "btc_shock hour", minimum=0)
        if shock_hour >= hours:
            raise Phase2Error(
                f"btc_shock hour {shock_hour} is outside the "
                f"{hours}-hour run")
        _require_int(shock_bps, "btc_shock bps")
        if not -9_999 < shock_bps < 100_000:
            raise Phase2Error(
                f"btc_shock bps {shock_bps} outside (-9999, 100000)")
    if shortfall is not None:
        try:
            shortfall_hour, shortfall_symbol, shortfall_amount = shortfall
        except (TypeError, ValueError):
            raise Phase2Error(
                "shortfall must be (hour, symbol, amount_q), "
                f"got {shortfall!r}") from None
        _require_int(shortfall_hour, "shortfall hour", minimum=0)
        if shortfall_hour >= hours:
            raise Phase2Error(
                f"shortfall hour {shortfall_hour} is outside the "
                f"{hours}-hour run")
        if shortfall_symbol not in ALL_SYMBOLS:
            raise Phase2Error(
                f"shortfall symbol {shortfall_symbol!r} is not one "
                f"of {list(ALL_SYMBOLS)}")
        _require_int(shortfall_amount, "shortfall amount_q", minimum=1)
    path = None
    if price_path is not None:
        try:
            path = check_price_path(price_path, hours, ALL_SYMBOLS)
            if btc_shock is not None:
                path = path.with_btc_shock(shock_hour, shock_bps)
        except PricePathError as exc:
            raise Phase2Error(str(exc)) from None

    rng = random.Random(seed)
    net = _deploy_seeded()
    criterion = Phase2Criterion(ALL_SYMBOLS)
    # Modelled positions on their own RNG stream.
    pos_rng = random.Random(seed + 1)
    chain = MirrorChain()
    if path is not None:
        btc_cents = path.btc_at(0)
        asset_cents = path.assets_at(0)
    else:
        btc_cents = _BTC_START_CENTS
        asset_cents = {s: int(_PRICES[s] * btc_cents)
                       for s in ALL_SYMBOLS}
    for symbol in ALL_SYMBOLS:
        chain.mint("lp", symbol, _SYMBOL_CLASS[symbol],
                   _POSITION_VALUE_CENTS, btc_cents,
                   asset_cents[symbol])
    liquidations = full_liquidations = 0
    modelled_draws = []      # (hour, symbol, draw_qbtc, haircut_cents)
    swaps_executed = swaps_refused = 0
    halts = corroborated_jumps = oversized_attempts = 0
    halt_events = []
    systemic_halts = systemic_halt_lifts = 0
    systemic_halt_events = []
    swaps_skipped_systemic_halt = 0
    pending_btc_corroboration = False
    swept_per_symbol = {s: [0, 0] for s in ALL_SYMBOLS}
    insurance_sweeps = 0
    pending_corroboration = None    # (symbol, attempted price)
    if path is not None:
        # The jumps are already in the path; count the ones
        # this window contains rather than re-applying them.
        corroborated_jumps = len(path.asset_jumps)

    def path_oracle_price(symbol, mark):
        # Path-implied asset/BTC ratio, normalised to the
        # pool's seeded ratio: oracle moves are exactly the
        # shared path's relative moves.
        relative = Fraction(path.asset_at(symbol, mark),
                            path.asset_at(symbol, 0)) \
            * Fraction(path.btc_at(0), path.btc_at(mark))
        return _quantised(_PRICES[symbol] * relative)

    for hour in range(hours):
        halt_symbol = _HALT_EVENTS.get(hour)
        jump = _CORROBORATED_JUMPS.get(hour)
        # This hour's marks first: the BTC/USD print that
        # reprices the modelled positions below is also the
        # BTC leg fed to every pool oracle update this hour
        # (ORACLE_SPEC section 7), so pools and positions
        # judge the same print. Draw order on pos_rng is
        # unchanged (BTC, then assets), so the seeded paths
        # are exactly as before. Scheduled crashes, the
        # btc_shock gap and shared-path moves are
        # corroborated by construction; the small walk is
        # not (and cannot trip the >10% trigger).
        if path is not None:
            next_btc_cents = path.btc_at(hour + 1)
            next_asset_cents = path.assets_at(hour + 1)
            btc_corroborated = True
        else:
            btc_bps = _BTC_MOVES.get(hour)
            if btc_shock is not None and hour == shock_hour:
                btc_bps = shock_bps
            btc_corroborated = btc_bps is not None
            if btc_bps is None:
                btc_bps = pos_rng.randint(-_WALK_BPS, _WALK_BPS)
            next_btc_cents = btc_cents
            if btc_bps:
                next_btc_cents = max(
                    1, btc_cents * (10_000 + btc_bps) // 10_000)
            next_asset_cents = dict(asset_cents)
            for symbol in ALL_SYMBOLS:
                if jump is not None and symbol == jump[0]:
                    bps = jump[1]
                else:
                    bps = pos_rng.randint(-_WALK_BPS, _WALK_BPS)
                if bps:
                    next_asset_cents[symbol] = max(
                        1, asset_cents[symbol]
                        * (10_000 + bps) // 10_000)
        # Scheduled systemic-halt scenario: this hour's BTC
        # leg is an uncorroborated bad print instead of the
        # true one (positions still reprice at the truth --
        # the print was bad, not the market).
        bad_btc_bps = _BTC_HALT_EVENTS.get(hour)
        if bad_btc_bps is not None:
            btc_leg = {
                "btc_usd_cents": max(
                    1, next_btc_cents * (10_000 + bad_btc_bps)
                    // 10_000),
                "btc_corroborated": False}
        else:
            btc_leg = {
                "btc_usd_cents": next_btc_cents,
                "btc_corroborated": bool(
                    btc_corroborated
                    or pending_btc_corroboration)}
        # The bad print is corroborated away the next hour:
        # the true print goes out corroborated (btc_leg
        # above) and two consecutive clean BTC oracle rounds
        # lift the systemic halt before that hour's flow --
        # corroboration alone never lifts a latched halt.
        if pending_btc_corroboration:
            net.report_btc_oracle_round(10, True)
            net.report_btc_oracle_round(10, True)
            if net.systemic_btc_halt.halted:
                raise Phase2Error(
                    "two clean BTC rounds did not lift the "
                    f"systemic halt at hour {hour}")
            systemic_halt_lifts += 1
            pending_btc_corroboration = False
        # A halted pool's move is corroborated the next hour,
        # before that hour's walk: the breaker costs one
        # bucket of trading, not the run. Corroboration alone
        # does not lift the latched halt (ORACLE_SPEC.md
        # section 5): the oracle then produces two consecutive
        # clean rounds (10 bps spread, second source
        # corroborating -- modelled inputs), which lift it.
        # On a shared path the corroborated price is the path
        # price -- the halted print was the bad one, not the
        # path.
        corroborated_this_hour = None
        if pending_corroboration is not None:
            symbol, price = pending_corroboration
            if path is not None:
                price = path_oracle_price(symbol, hour + 1)
            net.update_oracle(symbol, price, corroborated=True,
                              minute=hour * 60, **btc_leg)
            net.report_oracle_round(symbol, 10, True)
            net.report_oracle_round(symbol, 10, True)
            corroborated_this_hour = symbol
            pending_corroboration = None

        for symbol in ALL_SYMBOLS:
            pool = net.pool(symbol)
            if symbol == halt_symbol:
                attempted = _moved_price(pool.oracle_price, 1_200)
                if not net.update_oracle(symbol, attempted,
                                         minute=hour * 60,
                                         **btc_leg):
                    halts += 1
                    halt_events.append((hour, symbol))
                    pending_corroboration = (symbol, attempted)
                continue
            if symbol == corroborated_this_hour:
                continue
            if path is not None:
                # Path moves are corroborated by construction:
                # a BTC crash reprices every pool's qBTC oracle
                # at once, and the pool recentres on it.
                net.update_oracle(
                    symbol, path_oracle_price(symbol, hour + 1),
                    corroborated=True, minute=hour * 60,
                    **btc_leg)
                continue
            if jump is not None and symbol == jump[0]:
                net.update_oracle(
                    symbol, _moved_price(pool.oracle_price, jump[1]),
                    corroborated=True, minute=hour * 60,
                    **btc_leg)
                corroborated_jumps += 1
                continue
            bps = rng.randint(-_WALK_BPS, _WALK_BPS)
            # A zero walk normally sends no update (the pool's
            # BTC reference stays at its last accepted print);
            # on a bad-print hour every pool still gets the
            # update, so the systemic trip is judged venue-wide.
            if bps or bad_btc_bps is not None:
                net.update_oracle(
                    symbol, _moved_price(pool.oracle_price, bps),
                    minute=hour * 60, **btc_leg)

        if bad_btc_bps is not None:
            # The scheduled bad print must actually latch the
            # shared halt in every pool; a stress that silently
            # does not happen would fake the scenario.
            if not net.systemic_btc_halt.halted or not all(
                    net.pool(s).halted for s in ALL_SYMBOLS):
                raise Phase2Error(
                    "scheduled systemic BTC bad print at hour "
                    f"{hour} did not latch the venue-wide halt")
            systemic_halts += 1
            systemic_halt_events.append((hour, bad_btc_bps))
            pending_btc_corroboration = True

        # Regular flow: every live pool, direction alternating
        # hourly (offset per pool), sized at 1/200 of the qBTC
        # reserve in value whichever direction it runs, so a
        # pair of legs roughly reverses instead of drifting
        # the real reserves single-sided.
        for index, symbol in enumerate(ALL_SYMBOLS):
            pool = net.pool(symbol)
            if pool.halted:
                if net.systemic_btc_halt.halted:
                    swaps_skipped_systemic_halt += 1
                continue
            direction = ("q_to_m" if (hour + index) % 2 == 0
                         else "m_to_q")
            value_q = pool.reserve_q // 200
            if direction == "q_to_m":
                amount_in = value_q
            else:
                amount_m = Fraction(value_q) / pool.oracle_price
                amount_in = amount_m.numerator // amount_m.denominator
            try:
                net.swap(symbol, direction, amount_in)
                swaps_executed += 1
            except AmmError:
                swaps_refused += 1

        # Oversized attempt: a full-reserve swap the depeg
        # guard must refuse, counted rather than hidden.
        oversized_symbol = _OVERSIZED_ATTEMPTS.get(hour)
        if oversized_symbol is not None \
                and not net.pool(oversized_symbol).halted:
            oversized_attempts += 1
            try:
                net.swap(oversized_symbol, "q_to_m",
                         net.pool(oversized_symbol).reserve_q)
                swaps_executed += 1
            except AmmError:
                swaps_refused += 1

        if shortfall is not None and hour == shortfall_hour:
            criterion.record_insurance_draw(
                hour, shortfall_symbol, shortfall_amount)

        # Daily insurance sweep, plus a final collection when
        # the run does not end on a day boundary.
        if (hour + 1) % 24 == 0 or hour == hours - 1:
            swept = net.sweep_insurance()
            insurance_sweeps += 1
            for symbol, (amount_m, amount_q) in \
                    swept["per_symbol"].items():
                swept_per_symbol[symbol][0] += amount_m
                swept_per_symbol[symbol][1] += amount_q

        # Reprice modelled positions at this hour's marks
        # (computed at the top of the hour, where the BTC
        # leg was fed to the pools) and let keepers act.
        btc_cents = next_btc_cents
        asset_cents = next_asset_cents
        for result in chain.liquidate_all(
                {s: (btc_cents, asset_cents[s])
                 for s in ALL_SYMBOLS}):
            liquidations += 1
            full_liquidations += bool(result["full"])
            shortfall_cents = (result["draw_cents"]
                               + result["haircut_cents"])
            if shortfall_cents > 0:
                draw_qbtc = shortfall_cents / btc_cents
                criterion.record_insurance_draw(
                    hour, result["symbol"], draw_qbtc)
                modelled_draws.append(
                    (hour, result["symbol"], draw_qbtc,
                     result["haircut_cents"]))

        criterion.observe(hour, net.observe(hour))

    verdict = criterion.verdict()
    return {
        "verdict": verdict,
        "hours": hours,
        "seed": seed,
        "symbols": list(ALL_SYMBOLS),
        "swaps_executed": swaps_executed,
        "swaps_refused": swaps_refused,
        "halts": halts,
        "halt_events": halt_events,
        "systemic_halts": systemic_halts,
        "systemic_halt_events": systemic_halt_events,
        "systemic_halt_lifts": systemic_halt_lifts,
        "swaps_skipped_systemic_halt":
            swaps_skipped_systemic_halt,
        "systemic_halted_at_end":
            net.systemic_btc_halt.halted,
        "final_btc_breaker_halt": net.btc_breaker_halt(),
        "corroborated_jumps": corroborated_jumps,
        "oversized_attempts": oversized_attempts,
        "insurance_sweeps": insurance_sweeps,
        "insurance_swept_per_symbol": {
            s: tuple(swept_per_symbol[s]) for s in ALL_SYMBOLS},
        "insurance_swept_total_q": sum(
            q for _, q in swept_per_symbol.values()),
        "insurance_swept_total_m": sum(
            m for m, _ in swept_per_symbol.values()),
        "max_deviation_bps": {
            s: verdict["per_symbol"][s]["max_deviation_bps"]
            for s in ALL_SYMBOLS},
        "final_oracle_prices": {
            s: net.pool(s).oracle_price for s in ALL_SYMBOLS},
        "liquidations": liquidations,
        "full_liquidations": full_liquidations,
        "modelled_insurance_draws": modelled_draws,
        "positions_open": sum(
            1 for p in chain.positions.values() if not p.closed),
        "chain_insurance_qbtc": dict(chain.insurance),
        "final_btc_cents": btc_cents,
        "final_asset_cents": dict(asset_cents),
        "price_path": path.summary() if path is not None else None,
        "conservation_ok": chain.conservation_check(),
    }
