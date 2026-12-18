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
- Generation is deterministic from ``seed`` and each hour's
  return decomposes into two independent common factors
  plus idiosyncratic noise: a crypto factor and an equity
  factor, each one seeded draw (uniform +/-22 bps) shared
  by BTC and every symbol in that hour, each series loads
  on both with its own pair of betas (see
  ``ASSET_LOADINGS_HUNDREDTHS``; BTC loads 1.00 on crypto
  and 0.25 on equity), and each series adds its own seeded
  idiosyncratic draw (uniform +/-10 bps). The composed
  move is ``round_half_away(crypto_beta * crypto_factor +
  equity_beta * equity_factor + idiosyncratic)`` in exact
  integer bps -- betas are carried in integer hundredths,
  so the only rounding in the decomposition is that one
  stated step (halves away from zero, so up and down moves
  round symmetrically) -- then applied to integer cents
  rounded half up as before. The calibration keeps BTC's
  hourly variance where the old independent +/-25 bps walk
  and the previous single-factor model put it (uniform-draw
  variance about 168.7 + 0.0625 x 168.7 + 36.7, about 216
  bps^2, against 220 single-factor and 216.7 for the legacy
  walk). Two factors fix the single factor's backwards
  ordering: it conflated the crypto and equity markets, so
  BTC correlated with each equity about as strongly as
  equities correlated with each other; now the equity
  loadings (0.60-0.90 for the equity assets, BTC 0.25) make
  equity-equity correlation exceed BTC-equity correlation,
  the small crypto loadings (0.03-0.20) keep a crypto shock
  mostly in BTC, and mMXRF11 (0.03 crypto, 0.15 equity) is
  calmer than under the single factor. The loadings are
  assumed, illustrative values ordered by how cyclical and
  how crypto-exposed each underlying is -- not estimated
  from any market data.
- The scheduled corroborated stress both hourly drivers
  already shared replaces the decomposed move for the
  affected series that hour, exactly as it replaced the
  walk step before -- BTC -20% at hour 1000, +12% at 1100,
  -25% at 1700, +15% at 1800; asset jumps mSPY +320 bps at
  hour 10, mPETR4 -280 at 720, mQQQ +350 at 1440, mMXRF11
  -300 at 2000 (the union of the spot and perp schedules;
  the derivative book previously applied the last three on
  days 30/60/83, now sampled at the day marks after those
  hours). A scheduled BTC move is a crypto-factor shock:
  it propagates to every asset that hour as an additive
  ``round_half_away(crypto_beta * scheduled_bps)`` on top
  of that asset's ordinary two-factor plus idiosyncratic
  move -- with crash-regime amplification: a scheduled
  crash (move <= -10%) doubles the effective crypto beta
  (capped at |beta| 1.00), because correlations spike in a
  crash, so mQQQ (calm beta 0.20, crash beta 0.40) takes
  an extra -800 bps in the -20% crash and mMXRF11 (0.03,
  crash beta 0.06) -120 bps, while the +12% recovery
  propagates back up at the calm beta (+240 bps to mQQQ):
  the regime is asymmetric, as crash correlation is --
  while BTC itself still lands exactly on the scheduled
  move. Symmetrically, a scheduled equity-factor shock --
  an equity crash of -1000 bps (-10%, at the crash
  threshold) at hour 1300 and a +600 bps recovery at hour
  1350, assumed stress magnitudes, not market data --
  propagates to every series, BTC included, as an additive
  ``round_half_away(equity_beta * scheduled_bps)`` on top
  of its ordinary composed move, with the same crash
  amplification on the equity loading: mSPY (calm equity
  beta 0.60, crash beta capped at 1.00) and mQQQ (0.90,
  capped at 1.00) each take an extra -1000 bps in the
  equity crash, mMXRF11 (0.15 -> 0.30) -300 bps and BTC
  (0.25 -> 0.50) -500 bps, while the +600 bps recovery
  propagates at the calm beta (+360 bps to mSPY, +150 to
  BTC, +90 to mMXRF11). An equity crash is the core risk
  for the mSPY/mAAPL book and was previously present only
  as small hourly factor draws; the equity schedule's
  hours overlap neither the BTC schedule nor the asset
  jumps, and at an equity-shock hour no series has an
  exact scheduled move of its own, so every series takes
  its ordinary composed move plus the propagation. A
  scheduled asset jump is asset-specific, lands exactly,
  and does not propagate (and takes no propagation).
  Volatility clusters after a scheduled crash (a BTC or
  equity move <= -10%): ordinary composed moves -- factor
  plus idiosyncratic, every series -- are scaled x2 for
  the next 24 hours, x3/2 for the 24 after that and x5/4
  for a third 24 hours (round half away from zero, exact
  Fractions; the excess over the calm scale halves at
  each step, 1 -> 1/2 -> 1/4, so the regime decays to
  calm instead of returning abruptly at hour crash+49),
  the stylised post-crash vol regime; scheduled moves,
  asset jumps and crash propagation themselves are never
  scaled, and a rally schedules no cluster. The scale has
  no scheduled-hour exemption of its own: it applies to
  the ordinary composed component of every hour inside
  the cluster, a scheduled crash/recovery hour included
  (only the loading amplification below is exempt there,
  and the scheduled move / propagation / jump component
  is never scaled) -- so the +600 bps equity recovery at
  hour 1350, 50 hours after the equity crash, now sits
  inside the third window and its ordinary component is
  vol-scaled x5/4 while its propagation stays the calm,
  unscaled rule. Correlation
  stays elevated through the same cluster, not only in
  the crash hour, led by the crashed factor with partial,
  directionally asymmetric cross-factor spillover: on
  ordinary hours inside it -- hours with no scheduled
  BTC or equity move -- the crashed factor's loading of
  every series is amplified x3/2 for the first 24 hours,
  x5/4 for the next 24 and x9/8 for a third 24 (assumed
  parameters, not estimated; the excess over the calm
  loading halves at each step, 1/2 -> 1/4 -> 1/8, as
  the volatility excess does, and every step sits below
  the crash hour's x2, which stays the peak), effective
  |beta| capped at 1.00, while the other factor's
  loading receives a direction-dependent fraction of
  the crashed factor's excess: an equity crash spills
  2/3 of its excess into the crypto loading (x4/3 in
  the first window, x7/6 in the second, x13/12 in the
  third), because an equity crash is read here as a
  broad risk-off / liquidity shock and crypto is a
  high-beta risk asset, while a crypto crash spills
  only 1/3 of its excess into the equity loading
  (x7/6, then x13/12, then x25/24), because a crypto
  crash is read as the narrower, crypto-market-specific
  shock. The two assumed fractions average to the
  previous symmetric 1/2 and are the same in all three
  windows.
  Formally the crypto multiplier is ``max(crypto
  direct, 1 + (equity direct - 1) x 2/3)`` and the
  equity multiplier ``max(equity direct, 1 + (crypto
  direct - 1) x 1/3)``. So in a BTC crash's cluster the
  multipliers run (crypto x3/2, equity x7/6), then
  (x5/4, x13/12), then (x9/8, x25/24): mQQQ's crypto
  loading runs 0.20 -> 0.30 -> 0.25 -> 0.225 while its
  equity loading 0.90 caps at 1.00 in the first window
  on spillover alone (1.05 uncapped) and runs to 0.975
  in the second and 0.9375 in the third, mSPY's equity
  loading runs 0.60 -> 0.70 -> 0.65 -> 0.625, mMXRF11's
  crypto 0.03 -> 0.045 -> 0.0375 -> 0.03375 and equity
  0.15 -> 0.175 -> 0.1625 -> 0.15625, and BTC's equity
  loading 0.25 -> 7/24 (about 0.2917) -> 13/48 (about
  0.2708) -> 25/96 (about 0.2604) (its crypto loading
  is already at the 1.00 cap). In an equity crash's
  cluster the multipliers run (crypto x4/3, equity
  x3/2), then (x7/6, x5/4), then (x13/12, x9/8):
  mSPY's equity loading runs 0.60 -> 0.90 -> 0.75 ->
  0.675 with crypto 0.10 -> 2/15 (about 0.1333) ->
  7/60 (about 0.1167) -> 13/120 (about 0.1083), mQQQ's
  equity 0.90 caps at 1.00 in all three steps (1.35,
  1.125 and 1.0125 uncapped) with crypto 0.20 -> 4/15
  (about 0.2667) -> 7/30 (about 0.2333) -> 13/60
  (about 0.2167), mMXRF11's equity 0.15 -> 0.225 ->
  0.1875 -> 0.16875 with crypto 0.03 -> 0.04 -> 0.035
  -> 0.0325, and BTC's equity loading 0.25 -> 0.375 ->
  0.3125 -> 0.28125, while a zero loading stays zero
  and immune under either multiplier. If
  clusters from both factors overlap, each factor takes
  that maximum independently and multipliers never
  compound: a crypto cluster in its second window with
  an equity cluster in its first gives crypto
  max(x5/4, x4/3) = x4/3 (the spillover from the equity
  first window beats its own direct step) and equity
  max(x3/2, x13/12) = x3/2 at the same hour.
  Cross-factor spillover is therefore directionally
  asymmetric by assumption -- assumed fractions (2/3
  equity-to-crypto, 1/3 crypto-to-equity, averaging to
  1/2), the same in all three windows, not estimated
  from any data: a stated simplification, not a
  measurement. The
  two cluster effects are distinct and both apply,
  without double-counting either: the loading
  amplification raises the common-factor share of the
  move relative to idiosyncratic noise (correlation
  up), the volatility scale then scales the whole
  composed move (volatility up) -- so before the cap
  and the two stated roundings, in a single-factor
  cluster the crashed factor component's coefficient
  against its calm value is x3/2 x2 = x3 in the first
  window, x5/4 x3/2 = x15/8 in the second and x9/8 x5/4
  = x45/32 in the third, the spillover-only other
  factor component's depends on the direction -- in a
  BTC cluster the equity component's is x7/6 x2 = x7/3,
  then x13/12 x3/2 = x13/8, then x25/24 x5/4 =
  x125/96, while in an equity cluster the crypto
  component's is x4/3 x2 = x8/3, then x7/6 x3/2 = x7/4,
  then x13/12 x5/4 = x65/48 -- and the idiosyncratic
  component's is only the volatility scale (x2, then
  x3/2, then x5/4). Precedence is explicit: a scheduled BTC or
  equity move hour -- crash or recovery -- takes no
  cluster loading amplification at all, even if it fell
  inside an earlier crash's cluster, so the crash hour
  keeps exactly its existing rule (propagation through
  the x2-amplified, capped loading; ordinary component
  at calm loadings) with no second amplification stacked
  on it, and a recovery hour is likewise unchanged
  (calm-beta propagation, calm loadings, opens no
  cluster); the cluster multipliers apply only to the
  ordinary composed component, never to propagation, a
  scheduled move, or an asset jump, which still lands
  exactly. Calm hours outside any cluster are unchanged.
  Overlapping clusters take the maximum above per
  factor, never compounding, as with the volatility
  scale (which stays factor-blind: either crash scales
  the whole ordinary move, largest wins). The seeded
  draws are consumed whether or not a scheduled move
  lands, so the stream does not depend on the
  schedule. BTC is quantised
  to a US$ 10 grid so exact-Fraction margins dividing by
  the BTC price keep bounded denominators over 2,160
  settlements (the fix both hourly drivers already applied
  separately).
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
correlation; the factor model is a two-factor simplification
(crypto and equity factors are still only two buckets for
every market, betas are constant and assumed rather than
estimated, factor and idiosyncratic draws are uniform and
independent across hours apart from the stated
post-crash volatility cluster (x2 for 24h, x3/2 for the
next 24h and x5/4 for a third 24h after a scheduled
BTC or equity crash of 10% or more -- a three-step
assumed regime with the excess halving at each step,
not an estimated GARCH fit), the crash correlation
regime is assumed
steps, not an estimated regime-switching fit -- a
scheduled crash doubles the loading it propagates
through (crypto for a BTC shock, equity for an equity
shock, capped at |beta| 1.00) while recoveries use the
calm beta, and ordinary hours inside the post-crash
cluster amplify the crashed factor's loading x3/2,
then x5/4, then x9/8 (the excess halving at each
step) with directionally asymmetric spillover into
the other factor -- an equity crash spills 2/3 of its
excess into crypto (x4/3, then x7/6, then x13/12), a
crypto crash 1/3 into equity (x7/6, then x13/12, then
x25/24), same cap; those spillover fractions and the
decay steps are assumed, not estimated (the fractions
averaging to the previous symmetric 1/2, the same in
all three windows -- a simplification, and the cap
binds the high equity loadings in all three steps of
an equity cluster and in the first window of a BTC
cluster on spillover alone, compressing their
ordering),
and the equity
schedule itself (-1000 bps at hour 1300, +600 at 1350)
is one assumed stress step, not market data);
the funding mark premium in the perp book and the spot
book's uncorroborated-print halts are feed/book events, not
prices, and stay in their drivers. Exact int/Fraction
arithmetic, throwaway amounts, never real funds or mainnet.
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
WALK_BPS = 25                           # legacy independent-walk
                                        # bound, kept for callers
                                        # that imported it; the
                                        # factor model below is
                                        # what generation uses now
CRYPTO_FACTOR_BPS = 22                  # crypto factor draw bound,
                                        # uniform +/- bps per hour
EQUITY_FACTOR_BPS = 22                  # equity factor draw bound,
                                        # uniform +/- bps per hour
IDIOSYNCRATIC_BPS = 10                  # per-series noise bound,
                                        # uniform +/- bps per hour
# Assumed factor loadings as (crypto, equity) pairs in integer
# hundredths (beta x 100). BTC loads 1.00 on crypto by
# definition and 0.25 on equity (risk-asset co-movement).
# Equity assets load mostly on equity -- diversified mSPY
# below single names, growth-heavy mQQQ highest, Brazilian
# cyclicals high, the mMXRF11 real-estate fund near-flat --
# with small crypto loadings ordered by growth/tech exposure.
# Illustrative emulation parameters, not estimated betas.
BTC_LOADINGS_HUNDREDTHS = (100, 25)
ASSET_LOADINGS_HUNDREDTHS = {
    "mSPY": (10, 60), "mAAPL": (15, 75),
    "mPETR4": (15, 85), "mVALE3": (12, 80),
    "mMSFT": (12, 70), "mQQQ": (20, 90),
    "mMXRF11": (3, 15)}
_MAX_BETA_HUNDREDTHS = 300              # |beta| <= 3.00
_MAX_DRAW_BPS = 1_000                   # factor/idiosyncratic bound cap
BTC_MOVES = {1000: -2_000, 1100: 1_200,
             1700: -2_500, 1800: 1_500}
# Scheduled equity-factor shocks, assumed stress magnitudes
# (not market data): a -10% equity crash at the crash
# threshold, then a +6% recovery. Hours overlap neither
# BTC_MOVES nor ASSET_JUMPS.
EQUITY_MOVES = {1300: -1_000, 1350: 600}
ASSET_JUMPS = {10: ("mSPY", 320), 720: ("mPETR4", -280),
               1440: ("mQQQ", 350), 2000: ("mMXRF11", -300)}
_BTC_GRID_CENTS = 1_000                 # US$ 10 quantisation grid
CRASH_CLUSTER_THRESHOLD_BPS = -1_000    # scheduled BTC/equity move
                                        # at or below this opens a
                                        # vol cluster / amplifies
CRASH_CLUSTER_WINDOW_HOURS = 24         # hours at each cluster step
CRASH_BETA_AMPLIFICATION = 2            # beta multiplier when a
                                        # scheduled crash propagates
CRASH_BETA_CAP_HUNDREDTHS = 100         # amplified |beta| cap (1.00)
# Assumed ordinary-hour loading amplification inside the
# post-crash cluster (not estimated): the crashed
# factor's direct multiplier is x3/2 for the first
# window, x5/4 for the second and x9/8 for the third --
# the excess over the calm loading halves at each step
# (1/2 -> 1/4 -> 1/8), as the volatility excess does,
# and every step sits below the crash hour's x2 peak.
# The other factor receives a direction-dependent
# fraction of the crashed factor's excess as
# cross-factor spillover (assumed, not estimated; the
# two fractions average to the previous symmetric 1/2
# and are the same in all three windows): an equity
# crash spills 2/3 of its excess into the crypto
# loading (x4/3, then x7/6, then x13/12) -- a broad
# risk-off / liquidity shock, crypto a high-beta risk
# asset -- while a crypto crash spills 1/3 into the
# equity loading (x7/6, then x13/12, then x25/24) --
# the narrower, crypto-market-specific shock. Each
# factor's multiplier is max(own direct, 1 + (other
# direct - 1) x its spillover fraction), so overlapping
# clusters take that maximum per factor and never
# compound. Same cap as above. The volatility scale
# decays on the same excess-halving schedule over the
# same three windows (x2, then x3/2, then x5/4; excess
# 1 -> 1/2 -> 1/4), assumed likewise.
CLUSTER_LOADING_MULTIPLIER_FIRST = Fraction(3, 2)
CLUSTER_LOADING_MULTIPLIER_SECOND = Fraction(5, 4)
CLUSTER_LOADING_MULTIPLIER_THIRD = Fraction(9, 8)
CLUSTER_VOL_MULTIPLIER_FIRST = Fraction(2)
CLUSTER_VOL_MULTIPLIER_SECOND = Fraction(3, 2)
CLUSTER_VOL_MULTIPLIER_THIRD = Fraction(5, 4)
CLUSTER_SPILLOVER_EQUITY_TO_CRYPTO_FRACTION = Fraction(2, 3)
CLUSTER_SPILLOVER_CRYPTO_TO_EQUITY_FRACTION = Fraction(1, 3)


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
    if bps <= -10_000:
        # A move of -100% or worse has no positive price to
        # land on. The parameter caps allow it on paper (two
        # 3.00 loadings on two 1000 bps factors plus 1000 bps
        # idiosyncratic, vol-scaled x2, composes to -14000
        # bps); silently flooring that to 1 cent would
        # fabricate a surviving price, so it is refused.
        raise PricePathError(
            f"composed move {bps} bps is -100% or worse; "
            "refusing to floor a wiped-out price to 1 cent")
    # Round half up: flooring a bps move on a cheap asset
    # (mPETR4 at 750 cents) biases every step down until the
    # price collapses (measured in perp_run.py, then fixed).
    return max(1, _round_half_up(
        Fraction(cents * (10_000 + bps), 10_000)))


def _round_half_away(value):
    """Exact Fraction to nearest int, halves away from zero.

    The decomposition's one rounding step: symmetric, so a
    +x.5 bps composed move and a -x.5 bps one round to the
    same magnitude and neither direction is favoured.
    """
    if value < 0:
        return -_round_half_away(-value)
    return (2 * value.numerator + value.denominator) \
        // (2 * value.denominator)


def _decomposed_bps(crypto_beta_hundredths,
                    equity_beta_hundredths, crypto_factor_bps,
                    equity_factor_bps, idiosyncratic_bps):
    """One hour's composed move in exact integer bps.

    ``crypto_beta * crypto_factor + equity_beta *
    equity_factor + idiosyncratic`` with betas in
    hundredths (integers for calm loadings, exact
    Fractions for cluster-amplified ones), rounded half
    away from zero -- the stated rounding rule;
    everything downstream (bps applied to integer cents,
    half up) is unchanged.
    """
    return _round_half_away(
        Fraction(crypto_beta_hundredths * crypto_factor_bps
                 + equity_beta_hundredths * equity_factor_bps,
                 100)
        + idiosyncratic_bps)


def _propagated_bps(beta_hundredths, scheduled_bps):
    """Additive move a scheduled factor shock passes on.

    ``round_half_away(beta * scheduled_bps)`` in exact
    integer bps, betas in integer hundredths -- the same
    stated rounding as the decomposition. The caller picks
    the loading for the shocked factor: the crypto beta for
    a scheduled BTC shock (passed to every asset; BTC itself
    lands exactly on its scheduled move), the equity beta
    for a scheduled equity shock (passed to every series,
    BTC included). A scheduled crash (move <= -10%, the
    cluster threshold) amplifies the loading first:
    correlations spike in a crash, so the effective beta
    doubles, capped at |beta| 1.00 -- a -20% BTC crash
    passes -800 bps to a 0.20-crypto-beta asset and -120
    bps to a 0.03-beta one, not the -400/-60 the calm beta
    would give, and the -10% equity crash passes -1000 bps
    to a 0.60- or 0.90-equity-beta asset (both capped at
    1.00), -300 bps to a 0.15-beta one and -500 bps to BTC
    (0.25 -> 0.50). Recoveries and smaller scheduled moves
    propagate at the calm beta (the +12% BTC recovery
    passes +240 bps to the 0.20-beta asset; the +600 bps
    equity recovery passes +360 bps to mSPY and +150 to
    BTC): the regime is asymmetric, as crash correlation
    is.
    """
    beta = beta_hundredths
    if scheduled_bps <= CRASH_CLUSTER_THRESHOLD_BPS:
        beta = max(-CRASH_BETA_CAP_HUNDREDTHS,
                   min(CRASH_BETA_CAP_HUNDREDTHS,
                       CRASH_BETA_AMPLIFICATION * beta))
    return _round_half_away(Fraction(beta * scheduled_bps, 100))


def _vol_multiplier(hour):
    """Post-crash volatility-cluster scale for ``hour``.

    A scheduled crash in either factor (a BTC or equity
    move <= -10%) opens a cluster: ordinary composed moves
    scale x2 for the next ``CRASH_CLUSTER_WINDOW_HOURS``
    hours, x3/2 for the window after that and x5/4 for a
    third window (the excess over the calm scale halving
    at each step, assumed, not estimated); overlapping
    clusters take the largest scale, never compounding.
    The crash hour itself and any rally schedule no
    cluster. There is no scheduled-hour exemption here:
    the caller applies the scale to the ordinary composed
    component of every hour inside the cluster, a
    scheduled crash/recovery hour included (only the
    loading amplification is exempt there; the scheduled
    move, propagation and asset jumps are never scaled).
    Exact Fraction, so scaling rounds once, half away
    from zero.
    """
    scale = Fraction(1)
    for crash_hour, bps in {**BTC_MOVES, **EQUITY_MOVES}.items():
        if bps > CRASH_CLUSTER_THRESHOLD_BPS:
            continue
        age = hour - crash_hour
        if 1 <= age <= CRASH_CLUSTER_WINDOW_HOURS:
            scale = max(scale, CLUSTER_VOL_MULTIPLIER_FIRST)
        elif CRASH_CLUSTER_WINDOW_HOURS < age \
                <= 2 * CRASH_CLUSTER_WINDOW_HOURS:
            scale = max(scale, CLUSTER_VOL_MULTIPLIER_SECOND)
        elif 2 * CRASH_CLUSTER_WINDOW_HOURS < age \
                <= 3 * CRASH_CLUSTER_WINDOW_HOURS:
            scale = max(scale, CLUSTER_VOL_MULTIPLIER_THIRD)
    return scale


def _factor_cluster_multiplier(hour, moves):
    """One factor's direct cluster multiplier for ``hour``.

    Only crashes in ``moves`` (that factor's own scheduled
    schedule) count: x3/2 for the 24 hours after a crash,
    x5/4 for the 24 after that, x9/8 for a third 24
    (the excess halving at each step), 1 otherwise;
    overlapping crashes in the same factor take the
    largest, never compounding. This is the direct
    multiplier before
    cross-factor spillover; ``_cluster_loading_multipliers``
    combines the two factors' direct multipliers.
    """
    multiplier = Fraction(1)
    for crash_hour, bps in moves.items():
        if bps > CRASH_CLUSTER_THRESHOLD_BPS:
            continue
        age = hour - crash_hour
        if 1 <= age <= CRASH_CLUSTER_WINDOW_HOURS:
            multiplier = max(
                multiplier, CLUSTER_LOADING_MULTIPLIER_FIRST)
        elif CRASH_CLUSTER_WINDOW_HOURS < age \
                <= 2 * CRASH_CLUSTER_WINDOW_HOURS:
            multiplier = max(
                multiplier, CLUSTER_LOADING_MULTIPLIER_SECOND)
        elif 2 * CRASH_CLUSTER_WINDOW_HOURS < age \
                <= 3 * CRASH_CLUSTER_WINDOW_HOURS:
            multiplier = max(
                multiplier, CLUSTER_LOADING_MULTIPLIER_THIRD)
    return multiplier


def _cluster_loading_multipliers(hour, scheduled_shock=False,
                                 btc_moves=None,
                                 equity_moves=None):
    """Ordinary-hour (crypto, equity) loading multipliers.

    Correlation stays elevated through the post-crash
    cluster, decaying with it, led by the crashed factor
    with partial, directionally asymmetric cross-factor
    spillover: on an ordinary hour inside a cluster (the
    24 hours after a scheduled crash, then the 24 after
    that, then a third 24 -- the same windows as
    ``_vol_multiplier``) the crashed factor's loading is
    amplified x3/2, then x5/4, then x9/8 (assumed
    parameters, not estimated; the excess over the calm
    loading halves at each step and every step sits
    below the crash hour's x2 peak), while the other
    factor's loading receives a direction-dependent
    fraction of the crashed factor's excess -- an equity
    crash spills 2/3 of its excess into crypto (x4/3 in
    the first window, x7/6 in the second, x13/12 in the
    third; a broad risk-off / liquidity shock, crypto a
    high-beta risk asset) and a crypto crash spills 1/3
    into equity (x7/6, then x13/12, then x25/24; the
    narrower, crypto-market-specific shock). Formally
    the crypto multiplier is ``max(crypto direct, 1 +
    (equity direct - 1) x 2/3)`` and the equity
    multiplier ``max(equity direct, 1 + (crypto direct
    - 1) x 1/3)`` over the two direct multipliers from
    ``_factor_cluster_multiplier``, so a BTC cluster
    runs (x3/2, x7/6), then (x5/4, x13/12), then (x9/8,
    x25/24), an equity cluster (x4/3, x3/2), then (x7/6,
    x5/4), then (x13/12, x9/8), and if
    clusters from both factors overlap each factor takes
    that maximum independently (a crypto cluster in its
    second window with an equity cluster in its first
    gives crypto max(x5/4, x4/3) = x4/3 and equity
    max(x3/2, x13/12) = x3/2); multipliers never
    compound. The spillover fractions are assumed, not
    estimated, averaging to the previous symmetric 1/2
    and the same in all three windows. Precedence: a
    scheduled BTC or equity move hour -- crash or
    recovery -- takes no cluster
    amplification at all (``scheduled_shock=True`` returns
    (1, 1) even inside an earlier crash's cluster), so
    the crash hour keeps exactly its propagation rule
    with no second amplification stacked on it and a
    recovery hour is unchanged; calm hours return (1, 1).
    The schedules default to ``BTC_MOVES`` /
    ``EQUITY_MOVES`` (whose clusters never overlap);
    tests pass their own to exercise the overlapping
    case.
    """
    if scheduled_shock:
        return (Fraction(1), Fraction(1))
    crypto_direct = _factor_cluster_multiplier(
        hour, BTC_MOVES if btc_moves is None else btc_moves)
    equity_direct = _factor_cluster_multiplier(
        hour, EQUITY_MOVES if equity_moves is None
        else equity_moves)
    return (max(crypto_direct,
                1 + (equity_direct - 1)
                * CLUSTER_SPILLOVER_EQUITY_TO_CRYPTO_FRACTION),
            max(equity_direct,
                1 + (crypto_direct - 1)
                * CLUSTER_SPILLOVER_CRYPTO_TO_EQUITY_FRACTION))


def _effective_beta_hundredths(beta_hundredths, multiplier):
    """Loading in hundredths under a cluster multiplier.

    Exact Fraction: ``beta * multiplier`` capped at
    |beta| 1.00, the same ceiling the crash-hour
    propagation amplification applies -- so mQQQ's 0.90
    equity loading caps at 1.00 in all three
    equity-cluster steps rather than reaching
    1.35/1.125/1.0125 (and in the first BTC-cluster
    window on spillover alone, 1.05 uncapped, running
    to 0.975 and 0.9375 uncapped in the second and
    third),
    BTC's 1.00 crypto loading is unchanged,
    and a zero loading stays zero
    (immune). A multiplier of 1 (calm or scheduled hour)
    returns the calm loading untouched, cap included.
    """
    if multiplier == 1:
        return Fraction(beta_hundredths)
    return max(Fraction(-CRASH_BETA_CAP_HUNDREDTHS),
               min(Fraction(CRASH_BETA_CAP_HUNDREDTHS),
                   beta_hundredths * multiplier))


def _ordinary_composed_bps(crypto_beta_hundredths,
                           equity_beta_hundredths,
                           crypto_factor_bps, equity_factor_bps,
                           idiosyncratic_bps, vol_scale,
                           loading_multipliers):
    """One ordinary hour's composed move in integer bps.

    Each loading is amplified by its own factor's entry
    in ``loading_multipliers`` -- a (crypto, equity) pair,
    capped, see ``_effective_beta_hundredths`` -- before
    the decomposition, and the composed move is then
    scaled by ``vol_scale`` -- the two distinct cluster
    effects: loading amplification raises the factor
    share against the idiosyncratic noise (correlation
    up, led by the crashed factor with directionally
    asymmetric spillover into the other loading (2/3 of
    an equity crash's excess into crypto, 1/3 of a
    crypto crash's into equity); the idiosyncratic
    draw itself is not amplified), volatility scaling
    raises the whole move (volatility up). Rounding is
    the stated two steps, each half away from zero:
    decomposition first, then vol scaling. Scheduled
    moves, propagation and asset jumps never pass
    through here.
    """
    crypto_multiplier, equity_multiplier = loading_multipliers
    move = _decomposed_bps(
        _effective_beta_hundredths(crypto_beta_hundredths,
                                   crypto_multiplier),
        _effective_beta_hundredths(equity_beta_hundredths,
                                   equity_multiplier),
        crypto_factor_bps, equity_factor_bps,
        idiosyncratic_bps)
    return _round_half_away(move * vol_scale)


def _check_draw_bound(value, label):
    _require_int(value, label, minimum=0)
    if value > _MAX_DRAW_BPS:
        raise PricePathError(
            f"{label} {value} exceeds the {_MAX_DRAW_BPS} bps "
            "bound cap; a wider hourly draw is a scheduled "
            "shock, not a walk parameter")
    return value


def _check_beta(value, label):
    _require_int(value, label)
    if abs(value) > _MAX_BETA_HUNDREDTHS:
        raise PricePathError(
            f"{label} {value} is outside "
            f"[-{_MAX_BETA_HUNDREDTHS}, "
            f"{_MAX_BETA_HUNDREDTHS}] hundredths "
            "(|beta| <= 3.00)")
    return value


def _check_loading_pair(value, label):
    """One series' (crypto, equity) loadings, in hundredths."""
    if isinstance(value, (str, bytes)):
        raise PricePathError(
            f"{label} must be a (crypto, equity) pair of "
            f"integer hundredths, got {value!r}")
    try:
        pair = tuple(value)
    except TypeError:
        raise PricePathError(
            f"{label} must be a (crypto, equity) pair of "
            f"integer hundredths, got {value!r}") from None
    if len(pair) != 2:
        raise PricePathError(
            f"{label} must be a (crypto, equity) pair, got "
            f"{value!r}")
    return (_check_beta(pair[0], f"{label} crypto beta"),
            _check_beta(pair[1], f"{label} equity beta"))


def _check_factor_params(crypto_factor_bps, equity_factor_bps,
                         idiosyncratic_bps, loadings, symbols):
    """Validate factor parameters; return them normalised.

    ``loadings`` is a dict keyed by ``"BTC"`` plus each
    symbol, each value a ``(crypto, equity)`` pair in
    integer hundredths, covering exactly those series -- a
    missing or extra loading is refused, never defaulted
    silently. Returns ``(crypto_factor_bps,
    equity_factor_bps, idiosyncratic_bps, loadings_tuple)``
    with the tuple of pairs aligned to ``("BTC",) + symbols``.
    """
    _check_draw_bound(crypto_factor_bps, "crypto_factor_bps")
    _check_draw_bound(equity_factor_bps, "equity_factor_bps")
    _check_draw_bound(idiosyncratic_bps, "idiosyncratic_bps")
    names = ("BTC",) + tuple(symbols)
    if isinstance(loadings, dict):
        missing = [n for n in names if n not in loadings]
        extra = [n for n in loadings if n not in names]
        if missing or extra:
            raise PricePathError(
                f"loadings must cover exactly {list(names)}; "
                f"missing={missing} extra={extra}")
        raw = [loadings[n] for n in names]
    else:
        if isinstance(loadings, (str, bytes)):
            raise PricePathError(
                f"loadings must be a dict by series or a "
                f"sequence aligned with {list(names)}, got "
                f"{loadings!r}")
        try:
            raw = list(loadings)
        except TypeError:
            raise PricePathError(
                f"loadings must be a dict by series or a "
                f"sequence aligned with {list(names)}, got "
                f"{loadings!r}") from None
        if len(raw) != len(names):
            raise PricePathError(
                f"loadings has {len(raw)} entries for "
                f"{len(names)} series {list(names)}")
    checked = tuple(
        _check_loading_pair(value, f"loadings[{name}]")
        for name, value in zip(names, raw))
    return (crypto_factor_bps, equity_factor_bps,
            idiosyncratic_bps, checked)


def _quantised_btc(cents):
    return max(_BTC_GRID_CENTS,
               _round_half_up(Fraction(cents, _BTC_GRID_CENTS))
               * _BTC_GRID_CENTS)


def _check_series(series, label, marks):
    if isinstance(series, (str, bytes, dict)):
        # A dict would iterate as its keys and a string as
        # its characters: neither is a price series.
        raise PricePathError(
            f"{label} must be a sequence of {marks} integer-cent "
            f"prices, got {series!r}")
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
    ``crypto_factor_bps`` / ``equity_factor_bps`` /
    ``idiosyncratic_bps`` / ``loadings_hundredths`` record
    the two-factor model generation used (loadings are
    ``(crypto, equity)`` pairs aligned with
    ``("BTC",) + symbols``, in integer hundredths); a
    hand-built path leaves them unspecified (``None`` /
    ``None`` / ``None`` / ``()``) rather than claiming a
    model it was not generated from. Construction validates
    everything and refuses malformed input before any book
    runs.
    """

    seed: int
    hours: int
    symbols: tuple
    btc_cents: tuple
    asset_cents: tuple
    asset_jumps: tuple = field(default=())
    crypto_factor_bps: int = field(default=None)
    equity_factor_bps: int = field(default=None)
    idiosyncratic_bps: int = field(default=None)
    loadings_hundredths: tuple = field(default=())

    def __post_init__(self):
        _require_int(self.seed, "price path seed")
        _require_int(self.hours, "price path hours", minimum=1)
        if isinstance(self.symbols, (str, bytes)):
            # "abc" is one name mistyped, not three symbols.
            raise PricePathError(
                f"price path symbols must be a sequence of "
                f"strings, got {self.symbols!r}")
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
            if not -9_999 < bps < 100_000:
                raise PricePathError(
                    f"asset jump bps {bps} outside "
                    "(-9999, 100000); a jump of -100% or worse "
                    "cannot have landed on a positive price")
            if any((h, s_) == (hour, symbol)
                   for h, s_, _ in jumps):
                raise PricePathError(
                    f"duplicate asset jump for {symbol!r} at "
                    f"hour {hour}; one hour lands one jump")
            jumps.append((hour, symbol, bps))
        loadings_given = self.loadings_hundredths != ()
        if self.crypto_factor_bps is None and \
                self.equity_factor_bps is None and \
                self.idiosyncratic_bps is None and \
                not loadings_given:
            crypto_factor_bps = equity_factor_bps = None
            idiosyncratic_bps = None
            loadings = ()
        elif self.crypto_factor_bps is None or \
                self.equity_factor_bps is None or \
                self.idiosyncratic_bps is None or \
                not loadings_given:
            raise PricePathError(
                "crypto_factor_bps, equity_factor_bps, "
                "idiosyncratic_bps and loadings_hundredths "
                "must be given together or not at all; a "
                "partial factor record would misstate how "
                "the path was generated")
        else:
            crypto_factor_bps, equity_factor_bps, \
                idiosyncratic_bps, loadings = \
                _check_factor_params(self.crypto_factor_bps,
                                     self.equity_factor_bps,
                                     self.idiosyncratic_bps,
                                     self.loadings_hundredths,
                                     symbols)
        object.__setattr__(self, "symbols", symbols)
        object.__setattr__(self, "btc_cents", btc)
        object.__setattr__(self, "asset_cents", assets)
        object.__setattr__(self, "asset_jumps", tuple(jumps))
        object.__setattr__(self, "crypto_factor_bps",
                           crypto_factor_bps)
        object.__setattr__(self, "equity_factor_bps",
                           equity_factor_bps)
        object.__setattr__(self, "idiosyncratic_bps",
                           idiosyncratic_bps)
        object.__setattr__(self, "loadings_hundredths", loadings)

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
            "crypto_factor_bps": self.crypto_factor_bps,
            "equity_factor_bps": self.equity_factor_bps,
            "idiosyncratic_bps": self.idiosyncratic_bps,
            # Per-series [crypto, equity] loadings.
            "loadings_hundredths": {
                name: list(pair) for name, pair in zip(
                    ("BTC",) + self.symbols,
                    self.loadings_hundredths)},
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
                         self.asset_cents, self.asset_jumps,
                         self.crypto_factor_bps,
                         self.equity_factor_bps,
                         self.idiosyncratic_bps,
                         self.loadings_hundredths)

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
                         self.asset_jumps, self.crypto_factor_bps,
                         self.equity_factor_bps,
                         self.idiosyncratic_bps,
                         self.loadings_hundredths)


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


def verify_generated_path(path):
    """True only if ``path`` is exactly the seeded generation.

    Regenerates from the path's own recorded seed, window,
    symbols and factor parameters and compares the whole
    object -- every mark and the jump record. A hand-built
    path (no factor record), a fault-injection transform of
    a generated path (same recorded parameters, different
    marks) and a hand-built path merely claiming generated
    parameters all return False. This is the provenance
    check a judge needs before a path can carry a pass: the
    recorded parameters alone are a claim, reproduction is
    the evidence. Note what it does not prove: a generated
    path with zeroed draws and loadings still verifies --
    the scheduled BTC crashes land regardless, and the
    parameters stay disclosed in ``summary()``.
    """
    if not isinstance(path, PricePath) \
            or path.crypto_factor_bps is None:
        return False
    try:
        regenerated = generate_price_path(
            path.hours, path.seed, path.symbols,
            crypto_factor_bps=path.crypto_factor_bps,
            equity_factor_bps=path.equity_factor_bps,
            idiosyncratic_bps=path.idiosyncratic_bps,
            loadings=path.loadings_hundredths)
    except PricePathError:
        return False
    return regenerated == path


def generate_price_path(hours, seed, symbols=SYMBOLS,
                        crypto_factor_bps=CRYPTO_FACTOR_BPS,
                        equity_factor_bps=EQUITY_FACTOR_BPS,
                        idiosyncratic_bps=IDIOSYNCRATIC_BPS,
                        loadings=None):
    """Generate the shared seeded hourly path for ``hours``.

    Deterministic from ``seed``: same seed and parameters,
    same path, mark for mark. Each hour draws two
    independent common factors -- crypto (uniform
    +/-``crypto_factor_bps``) and equity (uniform
    +/-``equity_factor_bps``) -- shared by BTC and every
    symbol, plus one idiosyncratic draw per series (uniform
    +/-``idiosyncratic_bps``); a series' move is
    ``round_half_away(crypto_beta * crypto_factor +
    equity_beta * equity_factor + idiosyncratic)`` bps with
    its ``(crypto, equity)`` loadings in integer hundredths
    (``loadings`` keyed by ``"BTC"`` plus each symbol;
    default ``BTC_LOADINGS_HUNDREDTHS`` and
    ``ASSET_LOADINGS_HUNDREDTHS``). Zeroing both factor
    bounds recovers independent per-series walks; zeroing
    one factor bound and the idiosyncratic bound gives a
    pure single-factor path, which is how tests measure
    what each factor adds. Scheduled stress replaces the
    affected series' composed move for that hour exactly
    (same hours and magnitudes as before the factor model),
    a scheduled BTC move additionally propagates to every
    asset as ``round_half_away(crypto_beta *
    scheduled_bps)`` added to its ordinary composed move,
    and a scheduled equity move (``EQUITY_MOVES``: -1000
    bps at hour 1300, +600 at 1350, assumed stress)
    propagates to every series, BTC included, as
    ``round_half_away(equity_beta * scheduled_bps)`` added
    to its ordinary composed move -- crash moves amplify
    the beta x2, capped at 1.00, recoveries use the calm
    beta, and a crash in either factor opens the
    post-crash cluster: ordinary composed moves scale x2
    for 24h, then x3/2 for 24h, then x5/4 for a third
    24h (volatility up, the excess halving at each step)
    and, on ordinary hours only, the crashed factor's
    loading amplifies x3/2, then x5/4, then x9/8 under
    the same cap while the other factor's receives
    directionally asymmetric spillover -- 2/3 of an
    equity crash's excess into crypto (x4/3, then x7/6,
    then x13/12), 1/3 of a crypto crash's into equity
    (x7/6, then x13/12, then x25/24) (correlation up, led
    by the crashed factor; assumed parameters,
    and a scheduled crash/recovery hour takes no cluster
    amplification, so its existing rule is unchanged);
    stress outside the
    window simply does not land. Draws
    are consumed every hour whether or not a scheduled
    move lands, in crypto factor, equity factor, BTC, then
    symbol order, so the stream is schedule-independent and
    a shorter generation is the prefix of a longer one.
    Malformed factor parameters are refused before any
    mark is generated.
    """
    _require_int(hours, "hours", minimum=1)
    _require_int(seed, "seed")
    symbols = tuple(symbols)
    unknown = [s for s in symbols if s not in ASSET_START_CENTS]
    if unknown:
        raise PricePathError(
            f"no starting price for symbols {unknown}; the "
            f"shared path covers {list(SYMBOLS)}")
    if loadings is None:
        loadings = {"BTC": BTC_LOADINGS_HUNDREDTHS}
        loadings.update({s: ASSET_LOADINGS_HUNDREDTHS[s]
                         for s in symbols})
    crypto_factor_bps, equity_factor_bps, idiosyncratic_bps, \
        loadings_tuple = _check_factor_params(
            crypto_factor_bps, equity_factor_bps,
            idiosyncratic_bps, loadings, symbols)
    loadings_of = dict(zip(("BTC",) + symbols, loadings_tuple))
    rng = random.Random(seed)
    btc = [BTC_START_CENTS]
    assets = {s: [ASSET_START_CENTS[s]] for s in symbols}
    jumps = []
    for hour in range(hours):
        crypto_factor = rng.randint(-crypto_factor_bps,
                                    crypto_factor_bps)
        equity_factor = rng.randint(-equity_factor_bps,
                                    equity_factor_bps)
        idiosyncratic = {"BTC": rng.randint(
            -idiosyncratic_bps, idiosyncratic_bps)}
        for symbol in symbols:
            idiosyncratic[symbol] = rng.randint(
                -idiosyncratic_bps, idiosyncratic_bps)

        scheduled_btc = BTC_MOVES.get(hour)
        scheduled_equity = EQUITY_MOVES.get(hour)
        vol_scale = _vol_multiplier(hour)
        # Cluster loading amplification is for ordinary
        # hours only: a scheduled crash/recovery hour keeps
        # calm loadings in its ordinary component (its
        # propagation rule is unchanged, nothing stacks).
        loading_multipliers = _cluster_loading_multipliers(
            hour,
            scheduled_shock=scheduled_btc is not None
            or scheduled_equity is not None)

        def composed(name):
            crypto_beta, equity_beta = loadings_of[name]
            return _ordinary_composed_bps(
                crypto_beta, equity_beta, crypto_factor,
                equity_factor, idiosyncratic[name], vol_scale,
                loading_multipliers)
        if scheduled_btc is not None:
            # BTC lands exactly on its scheduled move; the
            # equity schedule never shares its hour, and an
            # exact move takes no propagation in any case.
            btc_bps = scheduled_btc
        else:
            btc_bps = composed("BTC")
            if scheduled_equity is not None:
                btc_bps += _propagated_bps(
                    loadings_of["BTC"][1], scheduled_equity)
        btc.append(_quantised_btc(_moved(btc[-1], btc_bps))
                   if btc_bps else btc[-1])
        jump = ASSET_JUMPS.get(hour)
        for symbol in symbols:
            if jump is not None and symbol == jump[0]:
                # A jump lands exactly and takes no
                # propagation, even if a factor shock ever
                # shared its hour.
                bps = jump[1]
                jumps.append((hour, symbol, bps))
            else:
                bps = composed(symbol)
                if scheduled_btc is not None:
                    bps += _propagated_bps(
                        loadings_of[symbol][0], scheduled_btc)
                if scheduled_equity is not None:
                    bps += _propagated_bps(
                        loadings_of[symbol][1], scheduled_equity)
            assets[symbol].append(
                _moved(assets[symbol][-1], bps) if bps
                else assets[symbol][-1])
    return PricePath(seed, hours, symbols, tuple(btc),
                     {s: tuple(assets[s]) for s in symbols},
                     tuple(jumps), crypto_factor_bps,
                     equity_factor_bps, idiosyncratic_bps,
                     loadings_tuple)
