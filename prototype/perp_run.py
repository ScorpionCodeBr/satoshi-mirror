#!/usr/bin/env python3
"""Emulated long perp run: 90 days of funding and liquidation.

``perps.py`` proves the section 8 mechanics trade by trade;
this driver asks what they do over time. One matched
long/short pair per wave symbol (the same seven as
``phase2_run.py``) at the decided leverage cap for its
class (2x A/B, 1x C), US$ 100,000 notional a side, each
class insurance sub-fund seeded at the 5% target on that
class's open notional. Logical hours, default 2,160
(90 days, the Phase 2 convention):

- BTC/USD and each asset USD price walk on seeded streams
  (+/-25 bps/hour), with scheduled corroborated stress:
  BTC -20% at hour 1000 and -25% at hour 1700 with partial
  recoveries, few-percent asset jumps -- the same schedule
  shape as the Phase 2 run, so the two are comparable. With
  ``price_path=`` injected (the composed criterion run does
  this) the book settles at the shared path's hourly marks
  instead of walking its own stream, so the same crash hits
  spot, perp and derivative books at the same price; the
  funding mark premium stays a seeded book event, not a
  price, and still draws on ``seed``.
- Variation margin settles hourly; funding settles every
  8 hours at a seeded mark premium (+/-40 bps), with two
  scheduled manipulated-mark prints (+300 bps) that the
  proposed +/-1% clamp must absorb, counted.
- Keepers liquidate hourly at/below the level. A
  liquidated side is replaced the next hour by a new
  entrant at the then-current price and full margin --
  the book stays matched, and reopenings are counted, so
  a run cannot look calm by emptying. Owners never top
  up: passive margin is the stress case.
- Any insurance draw or haircut the engine produces is
  recorded with hour, symbol and class; fault injections
  (``btc_shock`` / ``asset_shock``) prove the liquidation
  and draw paths end to end, as in ``phase2_run.py``.

Honest limits -- emulation only: seeded paths are not
market data; same-hour liquidation (no keeper latency or
gas, so a real gap could draw where this run does not);
replacement entrants always arrive with full margin (a
real book after a crash may stay one-sided, and unmatched
interest here would then neither gain nor lose); the
funding clamp is proposed, not decided; the decided 0.05%
opening fee is charged on every (re)opening and credited
to the class sub-fund (liquidation is exempt, and this
driver never closes voluntarily); launch gate unchanged (no perps before spot
has 6 clean months). Exact Fraction accounting, throwaway
amounts, never real funds or mainnet.
"""

import random
from fractions import Fraction

import decisions as D
from perps import FUNDING_INTERVAL_HOURS, PerpEngine
from price_path import PricePathError, check_price_path

SYMBOLS = ("mSPY", "mAAPL", "mPETR4", "mVALE3", "mMSFT",
           "mQQQ", "mMXRF11")
_SYMBOL_CLASS = {"mSPY": "A", "mAAPL": "A", "mPETR4": "B",
                 "mVALE3": "B", "mMSFT": "A", "mQQQ": "A",
                 "mMXRF11": "C"}
# Illustrative starting asset prices, USD cents.
_ASSET_START_CENTS = {"mSPY": 68_000, "mAAPL": 27_000,
                      "mPETR4": 750, "mVALE3": 1_100,
                      "mMSFT": 51_000, "mQQQ": 61_000,
                      "mMXRF11": 1_900}
_BTC_START_CENTS = 10_000_000           # US$ 100,000
_NOTIONAL_CENTS = 10_000_000            # US$ 100,000 a side
_INSURANCE_TARGET_BPS = 500             # 5% of class notional
_WALK_BPS = 25
_PREMIUM_BPS = 40
_BTC_MOVES = {1000: -2_000, 1100: 1_200,
              1700: -2_500, 1800: 1_500}
_ASSET_JUMPS = {720: ("mPETR4", -280), 1440: ("mQQQ", 350),
                2000: ("mMXRF11", -300)}
# Manipulated mark prints at funding hours: +3% premium,
# three times the proposed clamp.
_MARK_SPIKES = {800: "mSPY", 1600: "mMSFT"}
_MARK_SPIKE_BPS = 300
DEFAULT_HOURS = 90 * 24
DEFAULT_SEED = 20261216


class PerpRunError(ValueError):
    """Refused driver input; nothing has run."""


def _require_int(value, label, minimum=None):
    if isinstance(value, bool) or not isinstance(value, int):
        raise PerpRunError(
            f"{label} must be an integer, got {value!r}")
    if minimum is not None and value < minimum:
        raise PerpRunError(f"{label} must be >= {minimum}, got {value}")
    return value


def _check_shock(shock, label, hours, with_symbol):
    if shock is None:
        return None
    try:
        if with_symbol:
            hour, symbol, bps = shock
        else:
            hour, bps = shock
            symbol = None
    except (TypeError, ValueError):
        shape = "(hour, symbol, bps)" if with_symbol else "(hour, bps)"
        raise PerpRunError(
            f"{label} must be {shape}, got {shock!r}") from None
    _require_int(hour, f"{label} hour", minimum=0)
    if hour >= hours:
        raise PerpRunError(
            f"{label} hour {hour} is outside the {hours}-hour run")
    if with_symbol and symbol not in SYMBOLS:
        raise PerpRunError(
            f"{label} symbol {symbol!r} is not one of {list(SYMBOLS)}")
    _require_int(bps, f"{label} bps")
    if not -9_999 < bps < 100_000:
        raise PerpRunError(f"{label} bps {bps} outside (-9999, 100000)")
    return hour, symbol, bps


def _moved(cents, bps):
    # Round half up: flooring a bps move on a cheap asset
    # (mPETR4 at 750 cents) biases every step down until the
    # price collapses to a few cents and a 1-cent mark tick
    # alone breaches the funding clamp -- measured, then fixed.
    return max(1, (2 * cents * (10_000 + bps) + 10_000) // 20_000)


def run_emulated_perps(hours=DEFAULT_HOURS, seed=DEFAULT_SEED,
                       btc_shock=None, asset_shock=None,
                       price_path=None):
    """Run the deterministic emulated perp book.

    ``btc_shock=(hour, bps)`` replaces that hour's BTC move;
    ``asset_shock=(hour, symbol, bps)`` replaces that
    symbol's move. Both are fault-injection inputs for
    tests, not discovered events. ``price_path`` optionally
    injects a shared ``price_path.PricePath``: positions open
    at mark 0, settle hourly at mark ``hour + 1`` and reopen
    at the then-current mark; without it the driver walks its
    own seeded stream exactly as before. A path whose length
    or symbols do not match this run is refused before
    anything runs. Shocks with a path transform this book's
    copy of the path (a per-book fault injection; the shared
    path object is unchanged).
    """
    _require_int(hours, "hours", minimum=1)
    _require_int(seed, "seed")
    btc_shock = _check_shock(btc_shock, "btc_shock", hours, False)
    asset_shock = _check_shock(asset_shock, "asset_shock", hours, True)
    path = None
    if price_path is not None:
        try:
            path = check_price_path(price_path, hours, SYMBOLS)
            if btc_shock is not None:
                path = path.with_btc_shock(btc_shock[0], btc_shock[2])
            if asset_shock is not None:
                path = path.with_asset_shock(
                    asset_shock[0], asset_shock[1], asset_shock[2])
        except PricePathError as exc:
            raise PerpRunError(str(exc)) from None

    rng = random.Random(seed)
    engine = PerpEngine()
    if path is not None:
        btc_cents = path.btc_at(0)
        asset_cents = path.assets_at(0)
    else:
        btc_cents = _BTC_START_CENTS
        asset_cents = dict(_ASSET_START_CENTS)
    # Seed each class sub-fund at 5% of its open notional
    # (one matched pair per symbol counts once: the pair's
    # notional is the exposure either side can gap against).
    for asset_class in D.CLASSES:
        symbols = [s for s in SYMBOLS
                   if _SYMBOL_CLASS[s] == asset_class]
        seed_cents = (len(symbols) * _NOTIONAL_CENTS
                      * _INSURANCE_TARGET_BPS // D.BPS)
        engine.seed_insurance(
            asset_class, Fraction(seed_cents, btc_cents))

    live = {}          # (symbol, side) -> pid
    reopen_at = {}     # (symbol, side) -> hour to reopen

    def open_side(symbol, side, hour):
        asset_class = _SYMBOL_CLASS[symbol]
        # Opens price at the driver's verified hourly mark: the
        # section 5.3 breaker's 5-minute window has long elapsed
        # between hourly marks, so the print is corroborated by
        # construction. The breaker guards uncorroborated prints,
        # which this driver never supplies.
        live[(symbol, side)] = engine.open(
            f"{symbol}-{side}", symbol, asset_class, side,
            _NOTIONAL_CENTS, D.leverage_cap(asset_class),
            btc_cents, asset_cents[symbol], hour=hour,
            corroborated=True, btc_corroborated=True)

    for symbol in SYMBOLS:
        for side in ("long", "short"):
            open_side(symbol, side, 0)

    liquidations = reopenings = 0
    funding_settlements = funding_clamped = 0
    funding_gross_cents = Fraction(0)
    funding_net_cents = Fraction(0)   # longs pay shorts, signed
    max_funding_rate = Fraction(0)
    draws = []         # (hour, symbol, class, draw_cents, haircut)

    for hour in range(hours):
        if path is not None:
            # Reopenings price at the start-of-hour mark, the
            # price the previous hour settled at.
            btc_cents = path.btc_at(hour)
            asset_cents = path.assets_at(hour)
        for (symbol, side), at in list(reopen_at.items()):
            if at == hour:
                open_side(symbol, side, hour)
                reopenings += 1
                del reopen_at[(symbol, side)]

        if path is not None:
            btc_cents = path.btc_at(hour + 1)
            asset_cents = path.assets_at(hour + 1)
        else:
            btc_bps = _BTC_MOVES.get(hour)
            if btc_shock is not None and hour == btc_shock[0]:
                btc_bps = btc_shock[2]
            if btc_bps is None:
                btc_bps = rng.randint(-_WALK_BPS, _WALK_BPS)
            if btc_bps:
                # Quantise BTC to a US$ 10 grid: exact-Fraction
                # margins divide by the BTC price every hour, and
                # unquantised cent prices compound denominators
                # without bound over 2,160 settlements (the same
                # fix phase2_run.py applies to oracle prices).
                btc_cents = max(1_000, round(
                    _moved(btc_cents, btc_bps) / 1_000) * 1_000)
            jump = _ASSET_JUMPS.get(hour)
            for symbol in SYMBOLS:
                if asset_shock is not None \
                        and hour == asset_shock[0] \
                        and symbol == asset_shock[1]:
                    bps = asset_shock[2]
                elif jump is not None and symbol == jump[0]:
                    bps = jump[1]
                else:
                    bps = rng.randint(-_WALK_BPS, _WALK_BPS)
                if bps:
                    asset_cents[symbol] = _moved(
                        asset_cents[symbol], bps)

        for symbol in SYMBOLS:
            engine.settle(symbol, btc_cents, asset_cents[symbol])

        if hour > 0 and hour % FUNDING_INTERVAL_HOURS == 0:
            for symbol in SYMBOLS:
                premium_bps = rng.randint(-_PREMIUM_BPS, _PREMIUM_BPS)
                if _MARK_SPIKES.get(hour) == symbol:
                    premium_bps = _MARK_SPIKE_BPS
                oracle = asset_cents[symbol]
                mark = _moved(oracle, premium_bps)
                result = engine.settle_funding(
                    symbol, btc_cents, oracle, mark, hour)
                funding_settlements += 1
                funding_clamped += bool(result["clamped"])
                funding_gross_cents += abs(result["longs_pay_cents"])
                funding_net_cents += result["longs_pay_cents"]
                max_funding_rate = max(max_funding_rate,
                                       abs(result["rate"]))

        # Liquidate only positions at/below their level on the
        # just-settled margins (liquidate() re-settles, a no-op
        # at the same price); liquidate_all would re-settle
        # every book once per position, every hour.
        # Count every liquidation the engine books, including
        # insolvent counterparties resolved first inside a
        # liquidation (ADL): those carry the insurance draw and
        # haircut, so reading only the direct return values
        # reported a calm run -- no draw, one liquidation fewer,
        # and the ADL side never replaced, leaving the book
        # one-sided for the rest of the run.
        events_before = len(engine.events)
        for pid, pos in sorted(engine.positions.items()):
            if not pos.closed and engine.liquidatable(pos, btc_cents):
                engine.liquidate(pid, btc_cents,
                                 asset_cents[pos.symbol])
        results = [event for event in engine.events[events_before:]
                   if event["kind"] == "liquidation"]
        for result in results:
            liquidations += 1
            key = (result["symbol"], result["side"])
            if live.get(key) == result["pid"]:
                del live[key]
                if hour + 1 < hours:
                    reopen_at[key] = hour + 1
            if result["draw_cents"] > 0 or result["haircut_cents"] > 0:
                draws.append((hour, result["symbol"],
                              result["class"], result["draw_cents"],
                              result["haircut_cents"]))

    return {
        "hours": hours,
        "seed": seed,
        "symbols": list(SYMBOLS),
        "liquidations": liquidations,
        "reopenings": reopenings,
        "positions_open": sum(
            1 for p in engine.positions.values() if not p.closed),
        "funding_settlements": funding_settlements,
        "funding_clamped": funding_clamped,
        "funding_gross_cents": funding_gross_cents,
        "funding_net_longs_pay_cents": funding_net_cents,
        "max_funding_rate": max_funding_rate,
        "insurance_draws": draws,
        "insurance_draw_total_cents": sum(
            (d[3] for d in draws), Fraction(0)),
        "haircut_total_cents": sum(
            (d[4] for d in draws), Fraction(0)),
        "insurance_qbtc": dict(engine.insurance),
        "treasury_qbtc": engine.treasury,
        "final_btc_cents": btc_cents,
        "final_asset_cents": dict(asset_cents),
        "price_path": path.summary() if path is not None else None,
        "conservation_ok": engine.conservation_check(),
    }
