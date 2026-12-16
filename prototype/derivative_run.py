#!/usr/bin/env python3
"""Emulated long forward/option run: 90 days of rolling expiries.

``derivatives.py`` proves the section 8 Phase 4-5 mechanics
contract by contract; this driver asks what a rolling book does
over time. Per wave symbol (the same seven as ``phase2_run.py``
and ``perp_run.py``), at US$ 100,000 notional each:

- forwards at every decided tenor (7 / 30 / 90 days), settled
  at expiry and immediately re-opened at the then-current price
  (a rolling hedge book, counted -- the book cannot look calm
  by expiring away);
- one 30-day European call and one 30-day European put, likewise
  rolled at expiry. The premium is an agreed emulation input
  (2% of notional), not a pricing model: no model is invented.
- The settlement cap is twice the inception price -- an agreed
  contract term in this emulation, priced into what the parties
  accept, not a policy knob or an owner decision.

Logical days, default 90. BTC/USD and each asset USD price walk
on seeded streams (+/-150 bps/day), with scheduled corroborated
stress: BTC -20% at day 42 and -25% at day 71 with partial
recoveries, few-percent asset jumps -- the same schedule shape
as the Phase 2 and perp runs, so the three are comparable.

What the run measures, beyond conservation: how often the cap
binds (fix at/above cap), how often a side is wiped to zero,
premiums paid, and the BTC-float converse made numeric -- the
USD value of settled pots at the settlement-day BTC price
versus their inception value. The claim under test is the
section 8 one: no BTC or asset path creates a shortfall, so
this book has no insurance draw to record; fault injections
(``asset_shock`` / ``btc_shock``) prove the cap and wipeout
paths end to end.

Honest limits -- emulation only: seeded paths are not market
data; the cap multiple and premium are agreed-term inputs, not
decided parameters; replacement contracts always find a
counterparty at the current price (a real book after a crash
may not roll); settlement fix is the modelled price with no
attestation; no DLC/CET construction, no secondary market, no
decided fee; launch gates unchanged (forwards/options are
Phase 4-5, after spot history). Exact Fraction accounting,
throwaway amounts, never real funds or mainnet.
"""

import random
from fractions import Fraction

from derivatives import FORWARD_TENORS_DAYS, DerivativeEngine
from price_path import PricePathError, check_price_path

SYMBOLS = ("mSPY", "mAAPL", "mPETR4", "mVALE3", "mMSFT",
           "mQQQ", "mMXRF11")
_SYMBOL_CLASS = {"mSPY": "A", "mAAPL": "A", "mPETR4": "B",
                 "mVALE3": "B", "mMSFT": "A", "mQQQ": "A",
                 "mMXRF11": "C"}
# Illustrative starting asset prices, USD cents (perp_run's).
_ASSET_START_CENTS = {"mSPY": 68_000, "mAAPL": 27_000,
                      "mPETR4": 750, "mVALE3": 1_100,
                      "mMSFT": 51_000, "mQQQ": 61_000,
                      "mMXRF11": 1_900}
_BTC_START_CENTS = 10_000_000           # US$ 100,000
_NOTIONAL_CENTS = 10_000_000            # US$ 100,000 a contract
_CAP_MULTIPLE = 2                       # agreed term, emulation input
_PREMIUM_BPS = 200                      # agreed premium, 2% of notional
_OPTION_EXPIRY_DAYS = 30
_WALK_BPS = 150
_BTC_MOVES = {42: -2_000, 46: 1_200, 71: -2_500, 75: 1_500}
_ASSET_JUMPS = {30: ("mPETR4", -280), 60: ("mQQQ", 350),
                83: ("mMXRF11", -300)}
DEFAULT_DAYS = 90
DEFAULT_SEED = 20261216


class DerivativeRunError(ValueError):
    """Refused driver input; nothing has run."""


def _require_int(value, label, minimum=None):
    if isinstance(value, bool) or not isinstance(value, int):
        raise DerivativeRunError(
            f"{label} must be an integer, got {value!r}")
    if minimum is not None and value < minimum:
        raise DerivativeRunError(
            f"{label} must be >= {minimum}, got {value}")
    return value


def _check_shock(shock, label, days, with_symbol):
    if shock is None:
        return None
    try:
        if with_symbol:
            day, symbol, bps = shock
        else:
            day, bps = shock
            symbol = None
    except (TypeError, ValueError):
        shape = "(day, symbol, bps)" if with_symbol else "(day, bps)"
        raise DerivativeRunError(
            f"{label} must be {shape}, got {shock!r}") from None
    _require_int(day, f"{label} day", minimum=0)
    if day > days:
        raise DerivativeRunError(
            f"{label} day {day} is outside the {days}-day run")
    if with_symbol and symbol not in SYMBOLS:
        raise DerivativeRunError(
            f"{label} symbol {symbol!r} is not one of {list(SYMBOLS)}")
    _require_int(bps, f"{label} bps")
    if not -9_999 < bps < 100_000:
        raise DerivativeRunError(
            f"{label} bps {bps} outside (-9999, 100000)")
    return day, symbol, bps


def _moved(cents, bps):
    # Round half up, as perp_run: flooring a bps move on a cheap
    # asset biases every step down until the price collapses.
    return max(1, (2 * cents * (10_000 + bps) + 10_000) // 20_000)


def run_emulated_derivatives(days=DEFAULT_DAYS, seed=DEFAULT_SEED,
                             btc_shock=None, asset_shock=None,
                             price_path=None):
    """Run the deterministic emulated rolling derivative book.

    ``btc_shock=(day, bps)`` replaces that day's BTC move;
    ``asset_shock=(day, symbol, bps)`` replaces that symbol's
    move. Both are fault-injection inputs for tests, not
    discovered events. ``price_path`` optionally injects a
    shared hourly ``price_path.PricePath`` covering exactly
    ``days * 24`` hours: contracts open at mark 0 and day
    ``d`` marks at hourly mark ``d * 24``; a day shock then
    replaces the whole move from the previous day mark to
    that day's mark. Without a path the driver walks its own
    seeded daily stream exactly as before. A path whose
    length or symbols do not match this run is refused
    before anything runs; shocks transform this book's copy
    of the path only. Contracts expiring after the horizon
    stay open (held pots are in the conservation check); every
    contract expiring on/before it settles and rolls.
    """
    _require_int(days, "days", minimum=1)
    _require_int(seed, "seed")
    btc_shock = _check_shock(btc_shock, "btc_shock", days, False)
    asset_shock = _check_shock(asset_shock, "asset_shock", days, True)
    path = None
    if price_path is not None:
        try:
            path = check_price_path(price_path, days * 24, SYMBOLS)
            # A day-0 shock never landed in the legacy walk
            # (the loop starts at day 1); keep that meaning.
            if btc_shock is not None and btc_shock[0] > 0:
                day = btc_shock[0]
                path = path.with_btc_shock(
                    day * 24 - 1, btc_shock[2],
                    base_mark=(day - 1) * 24)
            if asset_shock is not None and asset_shock[0] > 0:
                day = asset_shock[0]
                path = path.with_asset_shock(
                    day * 24 - 1, asset_shock[1], asset_shock[2],
                    base_mark=(day - 1) * 24)
        except PricePathError as exc:
            raise DerivativeRunError(str(exc)) from None

    rng = random.Random(seed)
    engine = DerivativeEngine()
    if path is not None:
        btc_cents = path.btc_at(0)
        asset_cents = path.assets_at(0)
    else:
        btc_cents = _BTC_START_CENTS
        asset_cents = dict(_ASSET_START_CENTS)

    opened = {"forward": 0, "call": 0, "put": 0}
    settled = {"forward": 0, "call": 0, "put": 0}
    rolls = 0
    cap_hits = 0
    wipeouts = 0
    premiums = [Fraction(0)]   # mutated by open_contract
    settled_pot_inception_cents = Fraction(0)
    settled_pot_settlement_cents = Fraction(0)
    live = {}          # (symbol, kind, tenor) -> cid

    def open_contract(symbol, kind, tenor, day):
        price = asset_cents[symbol]
        units = Fraction(_NOTIONAL_CENTS, price)
        cap = _CAP_MULTIPLE * price
        if kind == "forward":
            cid = engine.open_forward(
                f"{symbol}-long", f"{symbol}-short", symbol,
                _SYMBOL_CLASS[symbol], units, price, cap, tenor,
                btc_cents, day=day)
        else:
            premium = Fraction(_NOTIONAL_CENTS * _PREMIUM_BPS, 10_000)
            premiums[0] += premium
            cid = engine.open_option(
                f"{symbol}-buyer", f"{symbol}-writer", symbol,
                _SYMBOL_CLASS[symbol], kind, units, price, premium,
                btc_cents, tenor,
                cap_cents=cap if kind == "call" else None, day=day)
        opened[kind] += 1
        live[(symbol, kind, tenor)] = cid

    book = [(symbol, "forward", tenor)
            for symbol in SYMBOLS for tenor in FORWARD_TENORS_DAYS]
    book += [(symbol, kind, _OPTION_EXPIRY_DAYS)
             for symbol in SYMBOLS for kind in ("call", "put")]
    for symbol, kind, tenor in book:
        open_contract(symbol, kind, tenor, 0)

    for day in range(1, days + 1):
        if path is not None:
            btc_cents = path.btc_at(day * 24)
            asset_cents = path.assets_at(day * 24)
        else:
            btc_bps = _BTC_MOVES.get(day)
            if btc_shock is not None and day == btc_shock[0]:
                btc_bps = btc_shock[2]
            if btc_bps is None:
                btc_bps = rng.randint(-_WALK_BPS, _WALK_BPS)
            if btc_bps:
                btc_cents = max(1_000, round(
                    _moved(btc_cents, btc_bps) / 1_000) * 1_000)
            jump = _ASSET_JUMPS.get(day)
            for symbol in SYMBOLS:
                if asset_shock is not None \
                        and day == asset_shock[0] \
                        and symbol == asset_shock[1]:
                    bps = asset_shock[2]
                elif jump is not None and symbol == jump[0]:
                    bps = jump[1]
                else:
                    bps = rng.randint(-_WALK_BPS, _WALK_BPS)
                if bps:
                    asset_cents[symbol] = _moved(
                        asset_cents[symbol], bps)

        for symbol, kind, tenor in book:
            con = engine.contracts[live[(symbol, kind, tenor)]]
            if con.expiry_day > day:
                continue
            fix = asset_cents[symbol]
            if con.cap_cents is not None and fix >= con.cap_cents:
                cap_hits += 1
            result = engine.settle(con.cid, fix, day)
            settled[kind] += 1
            # A wipeout is a collateral poster losing its whole
            # pot share: either forward side, or an option writer.
            # An option buyer paid out zero lost only the premium
            # -- ordinary expiry, not a wipeout.
            if result["b_payout_cents"] == 0 or (
                    kind == "forward"
                    and result["a_payout_cents"] == 0):
                wipeouts += 1
            settled_pot_inception_cents += con.pot_cents
            # USD value of the whole pot at today's BTC price:
            # the float both parties bore over the contract life.
            settled_pot_settlement_cents += (
                (result["a_qbtc"] + result["b_qbtc"]) * btc_cents)
            if day < days:
                open_contract(symbol, kind, tenor, day)
                rolls += 1

    return {
        "days": days,
        "seed": seed,
        "symbols": list(SYMBOLS),
        "opened": opened,
        "settled": settled,
        "rolls": rolls,
        "contracts_open": sum(
            1 for c in engine.contracts.values() if not c.settled),
        "cap_hits": cap_hits,
        "wipeouts": wipeouts,
        "premiums_cents": premiums[0],
        "settled_pot_inception_cents": settled_pot_inception_cents,
        "settled_pot_settlement_cents": settled_pot_settlement_cents,
        "final_btc_cents": btc_cents,
        "final_asset_cents": dict(asset_cents),
        "price_path": path.summary() if path is not None else None,
        "conservation_ok": engine.conservation_check(),
    }
