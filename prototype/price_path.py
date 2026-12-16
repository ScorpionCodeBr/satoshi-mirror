#!/usr/bin/env python3
"""One shared seeded hourly price path for the three books.

The spot (``phase2_run.py``), perp (``perp_run.py``) and
forward/option (``derivative_run.py``) drivers each used to
walk their own seeded stream with the same schedule shape.
``criterion_run.py`` recorded that as an honest limit: a BTC
crash landed at the same logical time in each book, but the
walks around it differed, so cross-book correlation of losses
was modelled only by the shared schedule, not by a shared
path. This module replaces that limit: one deterministic
hourly path -- BTC/USD plus one USD price per wave symbol,
exact integer cents throughout -- is generated once and fed
to all three books, so the same crash, recovery and asset
jump hit every book at the same price. The derivative book,
which marks daily, samples this hourly path at day marks
(mark ``day * 24``) instead of walking its own daily stream.

Conventions, stated plainly:

- A path of ``hours`` hours carries ``hours + 1`` marks.
  Mark 0 is inception (before hour 0); mark ``h + 1`` is the
  price after hour ``h``'s move, i.e. the price hour ``h``
  settles / reprices / observes at. A driver opening at
  inception reads mark 0; a daily book's day ``d`` mark is
  hourly mark ``d * 24``.
- Generation is deterministic from ``seed``: each hour BTC
  and each asset move by a seeded walk of +/-25 bps, except
  the scheduled corroborated stress both hourly drivers
  already shared -- BTC -20% at hour 1000, +12% at 1100,
  -25% at 1700, +15% at 1800; asset jumps mSPY +320 bps at
  hour 10, mPETR4 -280 at 720, mQQQ +350 at 1440, mMXRF11
  -300 at 2000 (the union of the spot and perp schedules;
  the derivative book previously applied the last three on
  days 30/60/83, now sampled at the day marks after those
  hours). Moves are exact integer bps applied to integer
  cents, rounded half up; BTC is quantised to a US$ 10 grid
  so exact-Fraction margins dividing by the BTC price keep
  bounded denominators over 2,160 settlements (the fix both
  hourly drivers already applied separately).
- Starting prices are the perp/derivative books' illustrative
  ones (BTC US$ 100,000). The spot book's modelled positions
  previously started each asset at its AMM oracle ratio times
  BTC; on a shared path they start at these USD prices
  instead, and the AMM oracle price is the path-implied
  asset/BTC ratio normalised to each pool's seeded ratio
  (a constant unit scale per symbol -- see ``phase2_run.py``).
- ``with_btc_shock`` / ``with_asset_shock`` are the
  fault-injection transforms: the move into a stated mark
  is replaced by a stated bps move from a stated base mark,
  and every later mark is scaled by the same exact ratio
  (rounded half up to integer cents, BTC re-quantised to
  the US$ 10 grid), so a shock is a persistent level shift,
  exactly as replacing one walk step was in each driver.
  A shock applied to one book's copy diverges that book
  from the shared path from the shock on -- that is what a
  per-book fault injection is for, and it is named as such
  wherever it is used.

Honest limits -- emulation only: a seeded path is not market
data and proves nothing about real prices or real
correlation; the walk is independent per asset (no factor
model, so stress correlation comes only from the scheduled
BTC crashes and jumps landing on every book at once); the
funding mark premium in the perp book and the spot book's
uncorroborated-print halts are feed/book events, not prices,
and stay in their drivers. Exact int/Fraction arithmetic,
throwaway amounts, never real funds or mainnet.
"""

import random
from dataclasses import dataclass, field
from fractions import Fraction

SYMBOLS = ("mSPY", "mAAPL", "mPETR4", "mVALE3", "mMSFT",
           "mQQQ", "mMXRF11")
BTC_START_CENTS = 10_000_000            # US$ 100,000
# Illustrative starting asset prices, USD cents (the values
# perp_run.py and derivative_run.py already used).
ASSET_START_CENTS = {"mSPY": 68_000, "mAAPL": 27_000,
                     "mPETR4": 750, "mVALE3": 1_100,
                     "mMSFT": 51_000, "mQQQ": 61_000,
                     "mMXRF11": 1_900}
WALK_BPS = 25                           # hourly walk bound, +/- bps
BTC_MOVES = {1000: -2_000, 1100: 1_200,
             1700: -2_500, 1800: 1_500}
ASSET_JUMPS = {10: ("mSPY", 320), 720: ("mPETR4", -280),
               1440: ("mQQQ", 350), 2000: ("mMXRF11", -300)}
_BTC_GRID_CENTS = 1_000                 # US$ 10 quantisation grid


class PricePathError(ValueError):
    """Refused price-path input; nothing has run."""


def _require_int(value, label, minimum=None):
    if isinstance(value, bool) or not isinstance(value, int):
        raise PricePathError(
            f"{label} must be an integer, got {value!r}")
    if minimum is not None and value < minimum:
        raise PricePathError(
            f"{label} must be >= {minimum}, got {value}")
    return value


def _round_half_up(value):
    """Exact Fraction to nearest int, halves up (value > 0)."""
    return (2 * value.numerator + value.denominator) \
        // (2 * value.denominator)


def _moved(cents, bps):
    # Round half up: flooring a bps move on a cheap asset
    # (mPETR4 at 750 cents) biases every step down until the
    # price collapses (measured in perp_run.py, then fixed).
    return max(1, _round_half_up(
        Fraction(cents * (10_000 + bps), 10_000)))


def _quantised_btc(cents):
    return max(_BTC_GRID_CENTS,
               _round_half_up(Fraction(cents, _BTC_GRID_CENTS))
               * _BTC_GRID_CENTS)


def _check_series(series, label, marks):
    try:
        values = tuple(series)
    except TypeError:
        raise PricePathError(
            f"{label} must be a sequence of {marks} integer-cent "
            f"prices, got {series!r}") from None
    if len(values) != marks:
        raise PricePathError(
            f"{label} has {len(values)} marks, expected {marks} "
            "(hours + 1: inception plus one per hour)")
    for index, value in enumerate(values):
        _require_int(value, f"{label}[{index}]", minimum=1)
    return values


@dataclass(frozen=True)
class PricePath:
    """An immutable hourly price path: BTC plus per-symbol USD.

    ``btc_cents`` and each asset series carry ``hours + 1``
    integer-cent marks (mark 0 is inception). ``asset_cents``
    may be given as a dict keyed by symbol or as a sequence of
    series aligned with ``symbols``; it is stored aligned.
    ``asset_jumps`` records the scheduled jumps generation
    applied, as ``(hour, symbol, bps)`` triples, so consumers
    can report them without re-deriving the schedule.
    Construction validates everything and refuses malformed
    input before any book runs.
    """

    seed: int
    hours: int
    symbols: tuple
    btc_cents: tuple
    asset_cents: tuple
    asset_jumps: tuple = field(default=())

    def __post_init__(self):
        _require_int(self.seed, "price path seed")
        _require_int(self.hours, "price path hours", minimum=1)
        try:
            symbols = tuple(self.symbols)
        except TypeError:
            raise PricePathError(
                f"price path symbols must be a sequence, "
                f"got {self.symbols!r}") from None
        if not symbols or len(set(symbols)) != len(symbols) or any(
                not isinstance(s, str) or not s for s in symbols):
            raise PricePathError(
                f"price path symbols must be distinct non-empty "
                f"strings, got {self.symbols!r}")
        marks = self.hours + 1
        btc = _check_series(self.btc_cents, "btc_cents", marks)
        if isinstance(self.asset_cents, dict):
            missing = [s for s in symbols
                       if s not in self.asset_cents]
            extra = [s for s in self.asset_cents
                     if s not in symbols]
            if missing or extra:
                raise PricePathError(
                    f"asset_cents must cover exactly "
                    f"{list(symbols)}; missing={missing} "
                    f"extra={extra}")
            raw = [self.asset_cents[s] for s in symbols]
        else:
            try:
                raw = list(self.asset_cents)
            except TypeError:
                raise PricePathError(
                    "asset_cents must be a dict by symbol or a "
                    f"sequence of series, got "
                    f"{self.asset_cents!r}") from None
            if len(raw) != len(symbols):
                raise PricePathError(
                    f"asset_cents has {len(raw)} series for "
                    f"{len(symbols)} symbols")
        assets = tuple(
            _check_series(series, f"asset_cents[{symbol}]", marks)
            for symbol, series in zip(symbols, raw))
        jumps = []
        for jump in self.asset_jumps:
            try:
                hour, symbol, bps = jump
            except (TypeError, ValueError):
                raise PricePathError(
                    f"asset_jumps entries must be (hour, symbol, "
                    f"bps), got {jump!r}") from None
            _require_int(hour, "asset jump hour", minimum=0)
            if hour >= self.hours:
                raise PricePathError(
                    f"asset jump hour {hour} is outside the "
                    f"{self.hours}-hour path")
            if symbol not in symbols:
                raise PricePathError(
                    f"asset jump symbol {symbol!r} is not one of "
                    f"{list(symbols)}")
            _require_int(bps, "asset jump bps")
            jumps.append((hour, symbol, bps))
        object.__setattr__(self, "symbols", symbols)
        object.__setattr__(self, "btc_cents", btc)
        object.__setattr__(self, "asset_cents", assets)
        object.__setattr__(self, "asset_jumps", tuple(jumps))

    # -- accessors ---------------------------------------------------

    def _mark(self, mark):
        _require_int(mark, "mark", minimum=0)
        if mark > self.hours:
            raise PricePathError(
                f"mark {mark} is outside the {self.hours}-hour "
                f"path (last mark is {self.hours})")
        return mark

    def btc_at(self, mark):
        return self.btc_cents[self._mark(mark)]

    def asset_at(self, symbol, mark):
        if symbol not in self.symbols:
            raise PricePathError(
                f"symbol {symbol!r} is not one of "
                f"{list(self.symbols)}")
        return self.asset_cents[self.symbols.index(symbol)][
            self._mark(mark)]

    def assets_at(self, mark):
        mark = self._mark(mark)
        return {symbol: series[mark]
                for symbol, series in zip(self.symbols,
                                          self.asset_cents)}

    def summary(self):
        """JSON-shaped descriptor for driver/criterion summaries."""
        return {
            "seed": self.seed,
            "hours": self.hours,
            "symbols": list(self.symbols),
            "final_btc_cents": self.btc_cents[-1],
            "final_asset_cents": self.assets_at(self.hours),
        }

    # -- fault-injection transforms ----------------------------------

    def _scaled(self, series, base_mark, from_mark, bps, quantise):
        """Series with the move into ``from_mark`` replaced.

        The price at ``from_mark`` becomes the base mark's
        price moved by ``bps``; every later mark scales by the
        same exact ratio, so the shock persists as a level
        shift. Marks before ``from_mark`` are untouched.
        """
        _require_int(base_mark, "shock base mark", minimum=0)
        _require_int(from_mark, "shock mark", minimum=0)
        if not base_mark < from_mark <= self.hours:
            raise PricePathError(
                f"shock marks must satisfy 0 <= base < mark <= "
                f"{self.hours}, got base={base_mark} "
                f"mark={from_mark}")
        _require_int(bps, "shock bps")
        if not -9_999 < bps < 100_000:
            raise PricePathError(
                f"shock bps {bps} outside (-9999, 100000)")
        target = Fraction(series[base_mark] * (10_000 + bps),
                          10_000)
        ratio = target / series[from_mark]
        out = list(series)
        for mark in range(from_mark, self.hours + 1):
            scaled = _round_half_up(series[mark] * ratio)
            out[mark] = quantise(scaled) if quantise \
                else max(1, scaled)
        return tuple(out)

    def with_btc_shock(self, hour, bps, base_mark=None):
        """Copy with hour ``hour``'s BTC move replaced by ``bps``.

        The move into mark ``hour + 1`` is measured from
        ``base_mark`` (default mark ``hour``, the previous
        hour's close). The daily book passes the previous day
        mark as base so its shock replaces a whole day's move.
        """
        _require_int(hour, "btc_shock hour", minimum=0)
        if hour >= self.hours:
            raise PricePathError(
                f"btc_shock hour {hour} is outside the "
                f"{self.hours}-hour path")
        btc = self._scaled(self.btc_cents,
                           hour if base_mark is None else base_mark,
                           hour + 1, bps, _quantised_btc)
        return PricePath(self.seed, self.hours, self.symbols, btc,
                         self.asset_cents, self.asset_jumps)

    def with_asset_shock(self, hour, symbol, bps, base_mark=None):
        """Copy with ``symbol``'s move into hour ``hour`` replaced."""
        _require_int(hour, "asset_shock hour", minimum=0)
        if hour >= self.hours:
            raise PricePathError(
                f"asset_shock hour {hour} is outside the "
                f"{self.hours}-hour path")
        if symbol not in self.symbols:
            raise PricePathError(
                f"asset_shock symbol {symbol!r} is not one of "
                f"{list(self.symbols)}")
        index = self.symbols.index(symbol)
        assets = list(self.asset_cents)
        assets[index] = self._scaled(
            assets[index],
            hour if base_mark is None else base_mark,
            hour + 1, bps, None)
        return PricePath(self.seed, self.hours, self.symbols,
                         self.btc_cents, tuple(assets),
                         self.asset_jumps)


def check_price_path(path, hours, symbols):
    """Refuse a path that cannot feed a run, before it runs.

    ``hours`` is the run window and ``symbols`` the exact set
    the book trades. Returns the path unchanged on success;
    raises ``PricePathError`` (drivers wrap it in their own
    error type) on a non-path, a length mismatch, or a symbol
    mismatch.
    """
    if not isinstance(path, PricePath):
        raise PricePathError(
            f"price_path must be a PricePath, got {path!r}")
    _require_int(hours, "hours", minimum=1)
    if path.hours != hours:
        raise PricePathError(
            f"price_path covers {path.hours} hours against a "
            f"{hours}-hour run; refusing to judge a book over a "
            "different window than its prices")
    if set(path.symbols) != set(symbols):
        raise PricePathError(
            f"price_path symbols {list(path.symbols)} do not "
            f"match the book's symbols {list(symbols)}")
    return path


def generate_price_path(hours, seed, symbols=SYMBOLS):
    """Generate the shared seeded hourly path for ``hours``.

    Deterministic from ``seed``: same seed, same path, mark
    for mark. Scheduled stress outside the window simply does
    not land (a short run still gets the hour-10 jump and the
    hour-24-style early stress the drivers schedule).
    """
    _require_int(hours, "hours", minimum=1)
    _require_int(seed, "seed")
    symbols = tuple(symbols)
    unknown = [s for s in symbols if s not in ASSET_START_CENTS]
    if unknown:
        raise PricePathError(
            f"no starting price for symbols {unknown}; the "
            f"shared path covers {list(SYMBOLS)}")
    rng = random.Random(seed)
    btc = [BTC_START_CENTS]
    assets = {s: [ASSET_START_CENTS[s]] for s in symbols}
    jumps = []
    for hour in range(hours):
        btc_bps = BTC_MOVES.get(hour)
        if btc_bps is None:
            btc_bps = rng.randint(-WALK_BPS, WALK_BPS)
        btc.append(_quantised_btc(_moved(btc[-1], btc_bps))
                   if btc_bps else btc[-1])
        jump = ASSET_JUMPS.get(hour)
        for symbol in symbols:
            if jump is not None and symbol == jump[0]:
                bps = jump[1]
                jumps.append((hour, symbol, bps))
            else:
                bps = rng.randint(-WALK_BPS, WALK_BPS)
            assets[symbol].append(
                _moved(assets[symbol][-1], bps) if bps
                else assets[symbol][-1])
    return PricePath(seed, hours, symbols, tuple(btc),
                     {s: tuple(assets[s]) for s in symbols},
                     tuple(jumps))
