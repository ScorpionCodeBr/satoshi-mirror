#!/usr/bin/env python3
"""Tests for prototype/price_path.py (shared seeded price path)."""

import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

from criterion_run import (  # noqa: E402
    CriterionRunError, run_extended_criterion)
from derivative_run import (  # noqa: E402
    DerivativeRunError, run_emulated_derivatives)
from perp_run import PerpRunError, run_emulated_perps  # noqa: E402
from phase2_run import Phase2Error, run_emulated_phase2  # noqa: E402
from price_path import (  # noqa: E402
    ASSET_JUMPS, ASSET_LOADINGS_HUNDREDTHS, ASSET_START_CENTS,
    BTC_LOADINGS_HUNDREDTHS, BTC_MOVES, BTC_START_CENTS,
    CRYPTO_FACTOR_BPS, EQUITY_FACTOR_BPS, EQUITY_MOVES,
    IDIOSYNCRATIC_BPS,
    SYMBOLS, PricePath, PricePathError,
    _cluster_loading_multipliers, _decomposed_bps,
    _effective_beta_hundredths, _ordinary_composed_bps,
    _propagated_bps, _vol_multiplier,
    check_price_path, generate_price_path)

SEED = 20261216


def flat_path(hours=48, seed=SEED):
    return PricePath(
        seed, hours, SYMBOLS,
        tuple([BTC_START_CENTS] * (hours + 1)),
        {s: tuple([ASSET_START_CENTS[s]] * (hours + 1))
         for s in SYMBOLS})


class TestGeneration(unittest.TestCase):
    def test_deterministic_marks_and_starts(self):
        first = generate_price_path(240, SEED)
        second = generate_price_path(240, SEED)
        self.assertEqual(first, second)
        self.assertEqual(len(first.btc_cents), 241)
        self.assertEqual(first.btc_at(0), BTC_START_CENTS)
        self.assertEqual(first.assets_at(0), ASSET_START_CENTS)
        for series in first.asset_cents:
            self.assertEqual(len(series), 241)
            self.assertTrue(all(isinstance(v, int) and v > 0
                                for v in series))
        other = generate_price_path(240, seed=7)
        self.assertNotEqual(first.btc_cents, other.btc_cents)
        # A shorter generation is the prefix of a longer one:
        # the same seed walks the same first hours.
        short = generate_price_path(120, SEED)
        self.assertEqual(short.btc_cents, first.btc_cents[:121])
        self.assertEqual(short.asset_at("mSPY", 120),
                         first.asset_at("mSPY", 120))

    def test_scheduled_stress_lands_on_the_path(self):
        path = generate_price_path(2160, SEED)
        # BTC -20% at hour 1000, -25% at hour 1700 (US$ 10
        # quantisation moves the ratio by well under 1 bp).
        crash = Fraction(path.btc_at(1001), path.btc_at(1000))
        self.assertLess(abs(crash - Fraction(4, 5)), Fraction(1, 1000))
        crash = Fraction(path.btc_at(1701), path.btc_at(1700))
        self.assertLess(abs(crash - Fraction(3, 4)), Fraction(1, 1000))
        # Asset jumps are recorded and applied.
        self.assertEqual(path.asset_jumps,
                         ((10, "mSPY", 320), (720, "mPETR4", -280),
                          (1440, "mQQQ", 350), (2000, "mMXRF11", -300)))
        jump = Fraction(path.asset_at("mSPY", 11),
                        path.asset_at("mSPY", 10))
        self.assertLess(abs(jump - Fraction(1032, 1000)),
                        Fraction(1, 1000))
        # A short window contains only the early jump.
        self.assertEqual(generate_price_path(48, SEED).asset_jumps,
                         ((10, "mSPY", 320),))


def hourly_returns(series, skip_hours=()):
    """Exact Fraction hourly returns, scheduled hours skipped."""
    return [Fraction(series[hour + 1] - series[hour], series[hour])
            for hour in range(len(series) - 1)
            if hour not in skip_hours]


def correlation(first, second):
    """Pearson correlation of exact returns (float only at
    the final square root; no float touches a price)."""
    count = len(first)
    mean_first = sum(first) / count
    mean_second = sum(second) / count
    covariance = sum((a - mean_first) * (b - mean_second)
                     for a, b in zip(first, second))
    var_first = sum((a - mean_first) ** 2 for a in first)
    var_second = sum((b - mean_second) ** 2 for b in second)
    return float(covariance) / float(var_first * var_second) ** 0.5


def sign_agreement(first, second):
    pairs = [(a, b) for a, b in zip(first, second) if a and b]
    agreed = sum(1 for a, b in pairs if (a > 0) == (b > 0))
    return Fraction(agreed, len(pairs))


class TestFactorModel(unittest.TestCase):
    def test_factor_determinism_and_record(self):
        first = generate_price_path(240, SEED)
        self.assertEqual(first, generate_price_path(240, SEED))
        # The path records the model that generated it, and a
        # shock transform preserves that record.
        self.assertEqual(first.crypto_factor_bps, CRYPTO_FACTOR_BPS)
        self.assertEqual(first.equity_factor_bps, EQUITY_FACTOR_BPS)
        self.assertEqual(first.idiosyncratic_bps,
                         IDIOSYNCRATIC_BPS)
        summary = first.summary()
        self.assertEqual(summary["crypto_factor_bps"],
                         CRYPTO_FACTOR_BPS)
        self.assertEqual(summary["equity_factor_bps"],
                         EQUITY_FACTOR_BPS)
        self.assertEqual(summary["loadings_hundredths"]["BTC"],
                         list(BTC_LOADINGS_HUNDREDTHS))
        self.assertEqual(
            {s: summary["loadings_hundredths"][s] for s in SYMBOLS},
            {s: list(pair) for s, pair in
             ASSET_LOADINGS_HUNDREDTHS.items()})
        shocked = first.with_btc_shock(30, -6_000)
        self.assertEqual(shocked.loadings_hundredths,
                         first.loadings_hundredths)
        self.assertEqual(shocked.crypto_factor_bps,
                         first.crypto_factor_bps)
        self.assertEqual(shocked.equity_factor_bps,
                         first.equity_factor_bps)
        # A hand-built path claims no factor model.
        self.assertIsNone(flat_path().summary()["crypto_factor_bps"])
        self.assertIsNone(flat_path().summary()["equity_factor_bps"])
        self.assertEqual(flat_path().summary()["loadings_hundredths"],
                         {})
        # Changing either factor bound changes the path; a
        # shorter generation is still the prefix of a longer.
        for kwargs in ({"crypto_factor_bps": 0},
                       {"equity_factor_bps": 0}):
            self.assertNotEqual(
                first.btc_cents,
                generate_price_path(240, SEED, **kwargs).btc_cents)
        short = generate_price_path(120, SEED)
        self.assertEqual(short.btc_cents, first.btc_cents[:121])
        self.assertEqual(short.asset_cents[0],
                         first.asset_cents[0][:121])
        # Loadings may also be given as a sequence of pairs
        # aligned with ("BTC",) + SYMBOLS: same path.
        as_sequence = generate_price_path(
            240, SEED,
            loadings=(BTC_LOADINGS_HUNDREDTHS,) + tuple(
                ASSET_LOADINGS_HUNDREDTHS[s] for s in SYMBOLS))
        self.assertEqual(as_sequence, first)

    def test_correlation_ordering_above_independent_baseline(self):
        # Scheduled stress hours are skipped: this measures
        # the ordinary-hour correlation the two factors
        # create, against the same seed with both factors
        # switched off (independent per-series walks, the old
        # model). The point of the second factor is the
        # ordering: equity-equity correlation must materially
        # exceed BTC-equity correlation, which the single
        # factor had backwards.
        skip = set(BTC_MOVES) | set(EQUITY_MOVES) | set(ASSET_JUMPS)
        factored = generate_price_path(2160, SEED)
        baseline = generate_price_path(
            2160, SEED, crypto_factor_bps=0, equity_factor_bps=0)

        def returns(path, symbol):
            if symbol == "BTC":
                return hourly_returns(path.btc_cents, skip)
            index = path.symbols.index(symbol)
            return hourly_returns(path.asset_cents[index], skip)

        spy_qqq = correlation(returns(factored, "mSPY"),
                              returns(factored, "mQQQ"))
        btc_qqq = correlation(returns(factored, "BTC"),
                              returns(factored, "mQQQ"))
        base_spy_qqq = correlation(returns(baseline, "mSPY"),
                                    returns(baseline, "mQQQ"))
        # Measured on this seed: mSPY/mQQQ 0.70,
        # BTC/mQQQ 0.36, baseline -0.00;
        # thresholds keep a wide margin either side.
        self.assertGreater(spy_qqq, 0.55)
        self.assertLess(abs(base_spy_qqq), 0.10)
        self.assertGreater(spy_qqq - base_spy_qqq, 0.45)
        self.assertGreater(btc_qqq, 0.20)
        self.assertGreater(spy_qqq - btc_qqq, 0.20)
        # Sign agreement says the same without variances:
        # 0.79 factored, 0.51 independent.
        self.assertGreater(
            sign_agreement(returns(factored, "mSPY"),
                           returns(factored, "mQQQ")),
            Fraction(3, 5))
        self.assertLess(
            sign_agreement(returns(baseline, "mSPY"),
                           returns(baseline, "mQQQ")),
            Fraction(11, 20))

    def _mean_abs_return(self, path, symbol):
        skip = set(BTC_MOVES) | set(EQUITY_MOVES) | set(ASSET_JUMPS)
        if symbol == "BTC":
            returns = hourly_returns(path.btc_cents, skip)
        else:
            index = path.symbols.index(symbol)
            returns = hourly_returns(path.asset_cents[index], skip)
        return sum(abs(r) for r in returns) / len(returns)

    def test_pure_crypto_factor_moves_btc_far_more(self):
        # Equity factor and idiosyncratic noise off: every
        # move is crypto beta x crypto factor, so BTC (1.00)
        # must move far more than mSPY (0.10), in the same
        # direction, and mMXRF11 (0.03) barely at all -- its
        # composed move rounds to at most 1 bp calm and 2 bp
        # inside a post-crash cluster (loading x3/2, vol
        # x2), under one cent at its price either way, so it
        # does not move outside scheduled stress.
        path = generate_price_path(2160, SEED,
                                   equity_factor_bps=0,
                                   idiosyncratic_bps=0)
        self.assertGreater(self._mean_abs_return(path, "BTC"),
                           5 * self._mean_abs_return(path, "mSPY"))
        self.assertGreater(self._mean_abs_return(path, "mSPY"), 0)
        self.assertEqual(self._mean_abs_return(path, "mMXRF11"), 0)
        skip = set(BTC_MOVES) | set(EQUITY_MOVES) | set(ASSET_JUMPS)
        btc = hourly_returns(path.btc_cents, skip)
        spy = hourly_returns(
            path.asset_cents[path.symbols.index("mSPY")], skip)
        self.assertEqual(sign_agreement(btc, spy), 1)

    def test_pure_equity_factor_moves_equities_more_than_btc(self):
        # Crypto factor and idiosyncratic noise off: every
        # move is equity beta x equity factor, so mQQQ (0.90)
        # must move materially more than BTC (0.25) and more
        # than mSPY (0.60), all in the same direction.
        path = generate_price_path(2160, SEED,
                                   crypto_factor_bps=0,
                                   idiosyncratic_bps=0)
        self.assertGreater(self._mean_abs_return(path, "mQQQ"),
                           2 * self._mean_abs_return(path, "BTC"))
        self.assertGreater(self._mean_abs_return(path, "mQQQ"),
                           self._mean_abs_return(path, "mSPY"))
        self.assertGreater(self._mean_abs_return(path, "BTC"), 0)
        skip = set(BTC_MOVES) | set(EQUITY_MOVES) | set(ASSET_JUMPS)
        qqq = hourly_returns(
            path.asset_cents[path.symbols.index("mQQQ")], skip)
        spy = hourly_returns(
            path.asset_cents[path.symbols.index("mSPY")], skip)
        self.assertEqual(sign_agreement(qqq, spy), 1)
        # A zero loading pair is a stated loading: that
        # series does not move outside its scheduled jump,
        # on either pure-factor path.
        loadings = {"BTC": BTC_LOADINGS_HUNDREDTHS,
                    **ASSET_LOADINGS_HUNDREDTHS,
                    "mVALE3": (0, 0)}
        for kwargs in ({"equity_factor_bps": 0},
                       {"crypto_factor_bps": 0}):
            zeroed = generate_price_path(
                240, SEED, idiosyncratic_bps=0,
                loadings=loadings, **kwargs)
            index = zeroed.symbols.index("mVALE3")
            self.assertTrue(all(
                value == ASSET_START_CENTS["mVALE3"]
                for value in zeroed.asset_cents[index]))

    def test_decomposition_rounding_and_integer_cents(self):
        # The stated rule: round(crypto_beta x crypto_factor
        # + equity_beta x equity_factor + idiosyncratic) in
        # bps, halves away from zero, betas in hundredths.
        self.assertEqual(_decomposed_bps(10, 60, 20, 10, 0), 8)
        self.assertEqual(_decomposed_bps(15, 75, 10, 10, 0), 9)
        self.assertEqual(_decomposed_bps(75, 0, 10, 22, 0), 8)
        self.assertEqual(_decomposed_bps(75, 0, -10, 22, 0), -8)
        self.assertEqual(_decomposed_bps(15, 0, 10, 0, 3), 5)
        self.assertEqual(_decomposed_bps(15, 0, -10, 0, -3), -5)
        self.assertEqual(_decomposed_bps(0, 0, 22, 22, 7), 7)
        self.assertEqual(_decomposed_bps(100, 25, 22, 22, 10), 38)
        self.assertEqual(
            _decomposed_bps(100, 25, -22, -22, -10), -38)
        self.assertEqual(_decomposed_bps(20, 90, -22, 22, -10), 5)
        # Every mark stays exact integer cents, BTC on its
        # US$ 10 grid, over the full criterion window.
        path = generate_price_path(2160, SEED)
        self.assertTrue(all(isinstance(v, int) and v > 0
                            and v % 1_000 == 0
                            for v in path.btc_cents))
        for series in path.asset_cents:
            self.assertTrue(all(isinstance(v, int) and v > 0
                                for v in series))

    def test_scheduled_stress_exact_under_factors(self):
        # Even with factor/idiosyncratic bounds far wider than
        # the defaults, a scheduled move replaces the composed
        # move exactly: same hours, same magnitudes as before
        # the factor model.
        path = generate_price_path(2160, SEED,
                                   crypto_factor_bps=100,
                                   equity_factor_bps=100,
                                   idiosyncratic_bps=100)
        for hour, bps in BTC_MOVES.items():
            ratio = Fraction(path.btc_at(hour + 1),
                             path.btc_at(hour))
            self.assertLess(
                abs(ratio - Fraction(10_000 + bps, 10_000)),
                Fraction(1, 1000), f"BTC hour {hour}")
        self.assertEqual(
            path.asset_jumps,
            tuple((hour, symbol, bps) for hour, (symbol, bps)
                  in sorted(ASSET_JUMPS.items())))
        for hour, (symbol, bps) in ASSET_JUMPS.items():
            ratio = Fraction(path.asset_at(symbol, hour + 1),
                             path.asset_at(symbol, hour))
            self.assertLess(
                abs(ratio - Fraction(10_000 + bps, 10_000)),
                Fraction(1, 1000), f"{symbol} hour {hour}")

    def test_scheduled_btc_shock_propagates_through_crypto_beta(self):
        # Exact propagation arithmetic, halves away from zero.
        # A scheduled crash (<= -10%) amplifies the crypto
        # beta x2 (capped at |beta| 1.00): crash correlation.
        self.assertEqual(_propagated_bps(20, -2_000), -800)
        self.assertEqual(_propagated_bps(10, -2_000), -400)
        self.assertEqual(_propagated_bps(3, -2_500), -150)
        self.assertEqual(_propagated_bps(80, -2_000), -2_000)
        self.assertEqual(_propagated_bps(-80, -2_000), 2_000)
        self.assertEqual(_propagated_bps(20, -1_000), -400)
        # Recoveries and sub-crash moves use the calm beta:
        # the regime is asymmetric.
        self.assertEqual(_propagated_bps(15, 1_200), 180)
        self.assertEqual(_propagated_bps(20, -999), -200)
        self.assertEqual(_propagated_bps(0, -2_000), 0)
        self.assertEqual(_propagated_bps(-10, -2_000), 400)
        self.assertEqual(_propagated_bps(15, 10), 2)
        self.assertEqual(_propagated_bps(15, -10), -2)
        # With factors and noise off, the only asset move at a
        # scheduled BTC hour is the propagated shock: BTC
        # lands exactly, mQQQ (calm 0.20, crash 0.40) falls
        # 8%, mSPY (0.10 -> 0.20) 4%, mMXRF11 (0.03 -> 0.06)
        # 1.2%, and the +12% recovery at hour 1100 propagates
        # back up at the calm beta (+2.4% / +1.2%).
        path = generate_price_path(2160, SEED,
                                   crypto_factor_bps=0,
                                   equity_factor_bps=0,
                                   idiosyncratic_bps=0)
        def ratio(symbol, hour):
            return Fraction(path.asset_at(symbol, hour + 1),
                            path.asset_at(symbol, hour))
        for symbol, expected in (("mQQQ", Fraction(92, 100)),
                                 ("mSPY", Fraction(96, 100)),
                                 ("mMXRF11", Fraction(988, 1000))):
            self.assertLess(abs(ratio(symbol, 1000) - expected),
                            Fraction(1, 1000), symbol)
        self.assertLess(ratio("mQQQ", 1000), ratio("mSPY", 1000))
        self.assertLess(ratio("mSPY", 1000), ratio("mMXRF11", 1000))
        self.assertLess(ratio("mMXRF11", 1000), 1)
        self.assertLess(abs(ratio("mQQQ", 1100)
                            - Fraction(1024, 1000)),
                        Fraction(1, 1000))
        self.assertGreater(ratio("mSPY", 1100), 1)
        # An asset jump stays asset-specific: at hour 10 only
        # mSPY moves; no other asset is dragged along.
        self.assertGreater(ratio("mSPY", 10), 1)
        for symbol in SYMBOLS:
            if symbol != "mSPY":
                self.assertEqual(ratio(symbol, 10), 1, symbol)

    def test_scheduled_equity_shock_propagates_through_equity_beta(self):
        # The equity schedule overlaps neither the BTC
        # schedule nor the asset jumps, so no series has an
        # exact scheduled move of its own at an equity hour.
        self.assertEqual(EQUITY_MOVES, {1300: -1_000, 1350: 600})
        self.assertFalse(set(EQUITY_MOVES) & set(BTC_MOVES))
        self.assertFalse(set(EQUITY_MOVES) & set(ASSET_JUMPS))
        # Exact propagation arithmetic through the equity
        # loading, halves away from zero. The -1000 bps
        # crash is at the amplification threshold: effective
        # equity beta doubles, capped at |beta| 1.00, so
        # mSPY (0.60) and mQQQ (0.90) both cap at 1.00.
        self.assertEqual(_propagated_bps(60, -1_000), -1_000)
        self.assertEqual(_propagated_bps(90, -1_000), -1_000)
        self.assertEqual(_propagated_bps(15, -1_000), -300)
        self.assertEqual(_propagated_bps(25, -1_000), -500)
        self.assertEqual(_propagated_bps(-80, -1_000), 1_000)
        self.assertEqual(_propagated_bps(0, -1_000), 0)
        # The +600 bps recovery propagates at the calm beta,
        # and a sub-crash move is not amplified.
        self.assertEqual(_propagated_bps(60, 600), 360)
        self.assertEqual(_propagated_bps(25, 600), 150)
        self.assertEqual(_propagated_bps(15, 600), 90)
        self.assertEqual(_propagated_bps(60, -999), -599)
        # With factors and noise off, the only move at an
        # equity-shock hour is the propagated shock, for
        # every series including BTC: the crash takes mSPY
        # and mQQQ down 10%, mMXRF11 3% and BTC 5%; the
        # recovery lifts mSPY 3.6%, BTC 1.5%, mMXRF11 0.9%.
        path = generate_price_path(2160, SEED,
                                   crypto_factor_bps=0,
                                   equity_factor_bps=0,
                                   idiosyncratic_bps=0)
        def ratio(symbol, hour):
            if symbol == "BTC":
                return Fraction(path.btc_at(hour + 1),
                                path.btc_at(hour))
            return Fraction(path.asset_at(symbol, hour + 1),
                            path.asset_at(symbol, hour))
        for symbol, expected in (("mSPY", Fraction(90, 100)),
                                 ("mQQQ", Fraction(90, 100)),
                                 ("mMXRF11", Fraction(97, 100)),
                                 ("BTC", Fraction(95, 100))):
            self.assertLess(abs(ratio(symbol, 1300) - expected),
                            Fraction(1, 1000), symbol)
        self.assertLess(ratio("mSPY", 1300), ratio("BTC", 1300))
        self.assertLess(ratio("BTC", 1300), ratio("mMXRF11", 1300))
        self.assertLess(ratio("mMXRF11", 1300), 1)
        for symbol, expected in (("mSPY", Fraction(1036, 1000)),
                                 ("BTC", Fraction(1015, 1000)),
                                 ("mMXRF11", Fraction(1009, 1000))):
            self.assertLess(abs(ratio(symbol, 1350) - expected),
                            Fraction(1, 1000), symbol)

    def test_volatility_clusters_after_scheduled_crash(self):
        # Exact two-step regime: x2 for 24h after each
        # scheduled crash (-20% BTC at 1000, -10% equity at
        # 1300, -25% BTC at 1700), x3/2 for the next 24h,
        # x1 elsewhere -- the crash hour itself and the
        # +12%/+6%/+15% recoveries open no cluster (the
        # equity recovery at 1350 lands after its crash's
        # cluster has ended at 1348).
        for hour, expected in ((999, 1), (1000, 1), (1001, 2),
                               (1024, 2), (1025, Fraction(3, 2)),
                               (1048, Fraction(3, 2)), (1049, 1),
                               (1100, 1), (1101, 1), (1299, 1),
                               (1300, 1), (1301, 2), (1324, 2),
                               (1325, Fraction(3, 2)),
                               (1348, Fraction(3, 2)), (1349, 1),
                               (1350, 1), (1351, 1), (1701, 2),
                               (1725, Fraction(3, 2)), (1749, 1),
                               (1801, 1)):
            self.assertEqual(_vol_multiplier(hour),
                             Fraction(expected), hour)
        # The cluster is visible in the generated path: mean
        # absolute hourly BTC move in the x2 window after the
        # hour-1000 crash exceeds the quiet window after the
        # cluster ends (same seed, same draws).
        path = generate_price_path(2160, SEED)
        def mean_abs_bps(first, last):
            return sum(abs(Fraction(path.btc_at(h + 1),
                                    path.btc_at(h)) - 1)
                       for h in range(first, last)) / (last - first)
        self.assertGreater(mean_abs_bps(1001, 1025),
                           mean_abs_bps(1049, 1097))
        # Scheduled moves are never scaled: BTC still lands
        # exactly on -20% at hour 1000 with factors off, and
        # propagation that hour is the unscaled, crash-
        # amplified -800 bps (pinned in the propagation test).
        quiet = generate_price_path(2160, SEED,
                                    crypto_factor_bps=0,
                                    equity_factor_bps=0,
                                    idiosyncratic_bps=0)
        self.assertLess(abs(Fraction(quiet.btc_at(1001),
                                     quiet.btc_at(1000))
                            - Fraction(80, 100)), Fraction(1, 1000))

    def test_cluster_loading_amplification_schedule(self):
        # Ordinary hours inside a post-crash cluster amplify
        # only the crashed factor's loading x3/2 for 24h,
        # then x5/4 for 24h -- the same windows as the
        # volatility cluster, the excess over calm halving
        # at the second step -- after each scheduled crash
        # (BTC 1000/1700 crypto, equity 1300). The other
        # factor stays calm (1) throughout; crash hours,
        # recovery hours and calm hours amplify nothing.
        # Expected pairs are (crypto, equity).
        one, first, second = Fraction(1), Fraction(3, 2), \
            Fraction(5, 4)
        for hour, expected in ((999, (one, one)),
                               (1000, (one, one)),
                               (1001, (first, one)),
                               (1024, (first, one)),
                               (1025, (second, one)),
                               (1048, (second, one)),
                               (1049, (one, one)),
                               (1100, (one, one)),
                               (1101, (one, one)),
                               (1299, (one, one)),
                               (1300, (one, one)),
                               (1301, (one, first)),
                               (1324, (one, first)),
                               (1325, (one, second)),
                               (1348, (one, second)),
                               (1349, (one, one)),
                               (1350, (one, one)),
                               (1351, (one, one)),
                               (1701, (first, one)),
                               (1725, (second, one)),
                               (1749, (one, one)),
                               (1800, (one, one)),
                               (1801, (one, one))):
            self.assertEqual(_cluster_loading_multipliers(hour),
                             expected, hour)
        # Precedence: a scheduled crash/recovery hour takes
        # no cluster amplification even inside an earlier
        # crash's cluster, so nothing stacks on the crash
        # hour's existing x2 propagation rule (pinned in
        # the propagation tests) and recoveries stay calm.
        for hour in (1001, 1025, 1301):
            self.assertEqual(
                _cluster_loading_multipliers(
                    hour, scheduled_shock=True),
                (one, one), hour)
        # Effective loadings, exact: decay step, cap at
        # |beta| 1.00 in both steps for the high equity
        # loadings, BTC's crypto loading already at the cap,
        # zero immune, sign preserved, calm untouched.
        self.assertEqual(_effective_beta_hundredths(60, first), 90)
        self.assertEqual(_effective_beta_hundredths(60, second), 75)
        self.assertEqual(_effective_beta_hundredths(90, first), 100)
        self.assertEqual(_effective_beta_hundredths(90, second), 100)
        self.assertEqual(_effective_beta_hundredths(-90, first), -100)
        self.assertEqual(_effective_beta_hundredths(100, first), 100)
        self.assertEqual(_effective_beta_hundredths(25, first),
                         Fraction(75, 2))
        self.assertEqual(_effective_beta_hundredths(15, second),
                         Fraction(75, 4))
        self.assertEqual(_effective_beta_hundredths(0, first), 0)
        self.assertEqual(_effective_beta_hundredths(0, second), 0)
        self.assertEqual(
            _effective_beta_hundredths(90, Fraction(1)), 90)

    def test_factor_specific_cluster_overlap_independent(self):
        # The default schedules' clusters never overlap, so
        # exercise the overlapping case with stated
        # schedules: a BTC crash at hour 100 and an equity
        # crash at hour 120. Each factor takes its own
        # largest multiplier independently -- at hour 130
        # the crypto cluster is in its second window (x5/4)
        # while the equity cluster is in its first (x3/2).
        one, first, second = Fraction(1), Fraction(3, 2), \
            Fraction(5, 4)
        btc_moves = {100: -2_000, 110: 1_200}
        equity_moves = {120: -1_000, 200: 600}
        for hour, expected in ((100, (one, one)),
                               (101, (first, one)),
                               (120, (first, one)),
                               (121, (first, first)),
                               (125, (second, first)),
                               (130, (second, first)),
                               (145, (second, second)),
                               (149, (one, second)),
                               (169, (one, one)),
                               (201, (one, one))):
            self.assertEqual(
                _cluster_loading_multipliers(
                    hour, btc_moves=btc_moves,
                    equity_moves=equity_moves),
                expected, hour)
        # Overlapping crashes in the SAME factor take the
        # largest multiplier, never compounding: crashes
        # at 100 and 120 give x3/2 at hour 130 (ages 30 and
        # 10), not x5/4 x3/2.
        self.assertEqual(
            _cluster_loading_multipliers(
                130, btc_moves={100: -2_000, 120: -2_500},
                equity_moves={}),
            (first, one))
        # A sub-crash scheduled move in either factor opens
        # no cluster for that factor.
        self.assertEqual(
            _cluster_loading_multipliers(
                101, btc_moves={100: -999},
                equity_moves={100: -999}),
            (one, one))
        # Scheduled-shock precedence beats an overlap too.
        self.assertEqual(
            _cluster_loading_multipliers(
                130, scheduled_shock=True,
                btc_moves=btc_moves, equity_moves=equity_moves),
            (one, one))

    def test_cluster_loading_amplification_composed_exact(self):
        # Exact composed moves with both multipliers
        # applied (the overlapping-clusters shape).
        # Uncapped loadings (0.10, 0.60), factors +20/+20,
        # no idiosyncratic: calm 2 + 12 = 14 bps; first
        # cluster window loadings (0.15, 0.90) give
        # 3 + 18 = 21, then vol x2 = 42; second window
        # (0.125, 0.75) gives 2.5 + 15 = 17.5, rounded
        # half away to 18, then vol x3/2 = 27 --
        # correlation and volatility both decay.
        self.assertEqual(_ordinary_composed_bps(
            10, 60, 20, 20, 0, Fraction(1),
            (Fraction(1), Fraction(1))), 14)
        self.assertEqual(_ordinary_composed_bps(
            10, 60, 20, 20, 0, Fraction(2),
            (Fraction(3, 2), Fraction(3, 2))), 42)
        self.assertEqual(_ordinary_composed_bps(
            10, 60, 20, 20, 0, Fraction(3, 2),
            (Fraction(5, 4), Fraction(5, 4))), 27)
        # The cap binds inside the composition: mQQQ
        # loadings (0.20, 0.90), factors +20/+10, idio +5.
        # Calm 4 + 9 + 5 = 18; first window effective
        # (0.30, 1.00 capped) gives 6 + 10 + 5 = 21, vol
        # x2 = 42; second (0.25, 1.00 capped) gives
        # 5 + 10 + 5 = 20, vol x3/2 = 30. The idiosyncratic
        # 5 is vol-scaled but never loading-amplified --
        # the two cluster effects stay distinct.
        self.assertEqual(_ordinary_composed_bps(
            20, 90, 20, 10, 5, Fraction(1),
            (Fraction(1), Fraction(1))), 18)
        self.assertEqual(_ordinary_composed_bps(
            20, 90, 20, 10, 5, Fraction(2),
            (Fraction(3, 2), Fraction(3, 2))), 42)
        self.assertEqual(_ordinary_composed_bps(
            20, 90, 20, 10, 5, Fraction(3, 2),
            (Fraction(5, 4), Fraction(5, 4))), 30)
        # A zero loading pair takes no factor move however
        # wide the factors and however deep the cluster:
        # only its idiosyncratic draw, vol-scaled, remains.
        self.assertEqual(_ordinary_composed_bps(
            0, 0, 22, -22, 7, Fraction(2),
            (Fraction(3, 2), Fraction(1))), 14)
        self.assertEqual(_ordinary_composed_bps(
            0, 0, 22, -22, 7, Fraction(1),
            (Fraction(1), Fraction(1))), 7)
        # On the generated path a zero-pair series with no
        # idiosyncratic noise never moves at all -- cluster
        # hours and scheduled propagation included -- while
        # a loaded peer does; the seeded stream is still
        # consumed schedule-independently (a generation
        # ending inside the first cluster is the prefix of
        # the full one), and the hour-1440 asset jump still
        # lands exactly.
        loadings = {"BTC": BTC_LOADINGS_HUNDREDTHS,
                    **ASSET_LOADINGS_HUNDREDTHS,
                    "mVALE3": (0, 0)}
        path = generate_price_path(2160, SEED,
                                   idiosyncratic_bps=0,
                                   loadings=loadings)
        index = path.symbols.index("mVALE3")
        self.assertTrue(all(
            value == ASSET_START_CENTS["mVALE3"]
            for value in path.asset_cents[index]))
        self.assertNotEqual(path.asset_at("mQQQ", 1025),
                            path.asset_at("mQQQ", 1000))
        short = generate_price_path(1049, SEED)
        full = generate_price_path(2160, SEED)
        self.assertEqual(short.btc_cents, full.btc_cents[:1050])
        self.assertEqual(short.asset_cents[0],
                         full.asset_cents[0][:1050])
        jump = Fraction(full.asset_at("mQQQ", 1441),
                        full.asset_at("mQQQ", 1440))
        self.assertLess(abs(jump - Fraction(1035, 1000)),
                        Fraction(1, 1000))

    def test_factor_specific_cluster_composed_exact(self):
        # Only the crashed factor's loading amplifies; the
        # other stays calm. Loadings (0.10, 0.60), factors
        # +20/+20, no idiosyncratic, calm move 14 bps.
        one, first, second = Fraction(1), Fraction(3, 2), \
            Fraction(5, 4)
        # Crypto crash cluster, first window: loadings
        # (0.15, 0.60 calm) give 3 + 12 = 15, vol x2 = 30
        # -- against 42 if both amplified.
        self.assertEqual(_ordinary_composed_bps(
            10, 60, 20, 20, 0, Fraction(2), (first, one)), 30)
        # Equity crash cluster, first window: loadings
        # (0.10 calm, 0.90) give 2 + 18 = 20, vol x2 = 40.
        self.assertEqual(_ordinary_composed_bps(
            10, 60, 20, 20, 0, Fraction(2), (one, first)), 40)
        # Second windows decay per factor: crypto-only
        # (0.125, 0.60) gives 2.5 + 12 = 14.5 -> 15 half
        # away, vol x3/2 = 22.5 -> 23; equity-only
        # (0.10, 0.75) gives 2 + 15 = 17, vol x3/2 = 26.
        self.assertEqual(_ordinary_composed_bps(
            10, 60, 20, 20, 0, Fraction(3, 2),
            (second, one)), 23)
        self.assertEqual(_ordinary_composed_bps(
            10, 60, 20, 20, 0, Fraction(3, 2),
            (one, second)), 26)
        # Overlapping clusters at different steps compose
        # independently: crypto x5/4 with equity x3/2
        # gives loadings (0.125, 0.90), 2.5 + 18 = 20.5
        # -> 21, vol x2 = 42.
        self.assertEqual(_ordinary_composed_bps(
            10, 60, 20, 20, 0, Fraction(2),
            (second, first)), 42)
        # Cap binds only on the amplified factor: mQQQ
        # (0.20, 0.90), factors +20/+10, idio +5. Crypto
        # cluster: (0.30, 0.90 calm) 6 + 9 + 5 = 20,
        # vol x2 = 40. Equity cluster: (0.20 calm, 1.00
        # capped) 4 + 10 + 5 = 19, vol x2 = 38.
        self.assertEqual(_ordinary_composed_bps(
            20, 90, 20, 10, 5, Fraction(2), (first, one)), 40)
        self.assertEqual(_ordinary_composed_bps(
            20, 90, 20, 10, 5, Fraction(2), (one, first)), 38)
        # Sign preserved under the cap, zero immune on the
        # crashed factor, calm factor untouched: loadings
        # (-0.90, 0.60), factors +20/+20. Crypto cluster
        # caps at -1.00: -20 + 12 = -8, vol x2 = -16.
        # Equity cluster: -18 + 18 = 0 exactly.
        self.assertEqual(_ordinary_composed_bps(
            -90, 60, 20, 20, 0, Fraction(2), (first, one)), -16)
        self.assertEqual(_ordinary_composed_bps(
            -90, 60, 20, 20, 0, Fraction(2), (one, first)), 0)
        # A zero loading on the crashed factor takes no
        # amplification; the calm other factor still moves
        # the series: (0, 0.60) in a crypto cluster gives
        # 12 bps at vol x1, (0.10, 0) in an equity cluster
        # gives 2 bps.
        self.assertEqual(_ordinary_composed_bps(
            0, 60, 20, 20, 0, Fraction(1), (first, one)), 12)
        self.assertEqual(_ordinary_composed_bps(
            10, 0, 20, 20, 0, Fraction(1), (one, first)), 2)

    def test_zero_crypto_loading_takes_no_propagation(self):
        # A stated zero crypto loading is immune to the
        # scheduled crash even with ordinary factors on: its
        # move that hour is only equity + idiosyncratic, so
        # with those off too it does not move at all, while a
        # loaded peer falls.
        loadings = {"BTC": BTC_LOADINGS_HUNDREDTHS,
                    **ASSET_LOADINGS_HUNDREDTHS,
                    "mVALE3": (0, 80)}
        path = generate_price_path(2160, SEED,
                                   crypto_factor_bps=0,
                                   equity_factor_bps=0,
                                   idiosyncratic_bps=0,
                                   loadings=loadings)
        self.assertEqual(path.asset_at("mVALE3", 1001),
                         path.asset_at("mVALE3", 1000))
        self.assertLess(path.asset_at("mQQQ", 1001),
                        path.asset_at("mQQQ", 1000))

    def test_zero_equity_loading_takes_no_equity_propagation(self):
        # A stated zero equity loading is immune to the
        # scheduled equity crash and recovery: with factors
        # and noise off it does not move at either equity
        # hour, while a loaded peer falls then recovers.
        loadings = {"BTC": BTC_LOADINGS_HUNDREDTHS,
                    **ASSET_LOADINGS_HUNDREDTHS,
                    "mVALE3": (12, 0)}
        path = generate_price_path(2160, SEED,
                                   crypto_factor_bps=0,
                                   equity_factor_bps=0,
                                   idiosyncratic_bps=0,
                                   loadings=loadings)
        for hour in EQUITY_MOVES:
            self.assertEqual(path.asset_at("mVALE3", hour + 1),
                             path.asset_at("mVALE3", hour), hour)
        self.assertLess(path.asset_at("mSPY", 1301),
                        path.asset_at("mSPY", 1300))
        self.assertGreater(path.asset_at("mSPY", 1351),
                           path.asset_at("mSPY", 1350))

    def test_malformed_factor_params_refused(self):
        good = {"BTC": BTC_LOADINGS_HUNDREDTHS,
                **ASSET_LOADINGS_HUNDREDTHS}
        bad_kwargs = [
            {"crypto_factor_bps": -1}, {"crypto_factor_bps": 1_001},
            {"crypto_factor_bps": 1.5}, {"crypto_factor_bps": True},
            {"equity_factor_bps": -1}, {"equity_factor_bps": 1_001},
            {"equity_factor_bps": 1.5}, {"equity_factor_bps": True},
            {"idiosyncratic_bps": -1},
            {"idiosyncratic_bps": 1_001},
            {"idiosyncratic_bps": 0.5},
            {"idiosyncratic_bps": False},
            {"loadings": {s: (50, 50) for s in SYMBOLS}},  # no BTC
            {"loadings": dict(good, mNOPE=(50, 50))},      # extra
            {"loadings": dict(good, mSPY=(0.1, 60))},      # float
            {"loadings": dict(good, mSPY=(10, 0.6))},      # float
            {"loadings": dict(good, mSPY=(True, 60))},     # bool
            {"loadings": dict(good, mSPY=(10, False))},    # bool
            {"loadings": dict(good, mSPY=(301, 60))},
            {"loadings": dict(good, mSPY=(10, -301))},
            {"loadings": dict(good, mSPY=60)},             # scalar
            {"loadings": dict(good, mSPY=(10,))},          # short
            {"loadings": dict(good, mSPY=(10, 60, 5))},    # long
            {"loadings": dict(good, mSPY="10,60")},        # string
            {"loadings": dict(good, mSPY=None)},
            {"loadings": "mSPY=(10,60)"},
            {"loadings": ((100, 25), (10, 60))},           # too short
            {"loadings": 60},
        ]
        for kwargs in bad_kwargs:
            with self.assertRaises(PricePathError, msg=str(kwargs)):
                generate_price_path(48, SEED, **kwargs)
        # A partial factor record on a hand-built path is
        # refused rather than misstating its generation.
        base = flat_path()
        full = {"crypto_factor_bps": CRYPTO_FACTOR_BPS,
                "equity_factor_bps": EQUITY_FACTOR_BPS,
                "idiosyncratic_bps": IDIOSYNCRATIC_BPS,
                "loadings_hundredths":
                    (BTC_LOADINGS_HUNDREDTHS,) + tuple(
                        ASSET_LOADINGS_HUNDREDTHS[s]
                        for s in SYMBOLS)}
        for dropped in full:
            kwargs = {k: v for k, v in full.items() if k != dropped}
            with self.assertRaises(PricePathError, msg=dropped):
                PricePath(SEED, 48, SYMBOLS, base.btc_cents,
                          base.asset_cents, **kwargs)
        with self.assertRaises(PricePathError):
            PricePath(SEED, 48, SYMBOLS, base.btc_cents,
                      base.asset_cents,
                      **dict(full, loadings_hundredths=(
                          (100, 25), (10, 60))))
        # Degenerate-but-valid edges generate: no factors and
        # no noise is flat outside scheduled stress, and a
        # negative loading is a stated loading, not an error.
        flat = generate_price_path(48, SEED, crypto_factor_bps=0,
                                   equity_factor_bps=0,
                                   idiosyncratic_bps=0)
        self.assertTrue(all(v == BTC_START_CENTS
                            for v in flat.btc_cents))
        generate_price_path(48, SEED,
                            loadings=dict(good, mSPY=(-100, 60)))


class TestRefusal(unittest.TestCase):
    def test_malformed_construction_refused(self):
        good_btc = tuple([BTC_START_CENTS] * 49)
        good_assets = {s: tuple([ASSET_START_CENTS[s]] * 49)
                       for s in SYMBOLS}
        bad = [
            # Float / bool / zero prices: no floats near money.
            (SEED, 48, SYMBOLS, (1.5,) + good_btc[1:], good_assets),
            (SEED, 48, SYMBOLS, (True,) + good_btc[1:], good_assets),
            (SEED, 48, SYMBOLS, (0,) + good_btc[1:], good_assets),
            # Wrong number of marks (hours, not hours + 1).
            (SEED, 48, SYMBOLS, good_btc[:-1], good_assets),
            (SEED, 48, SYMBOLS, good_btc,
             dict(good_assets, mSPY=good_assets["mSPY"][:-1])),
            # Missing / extra symbol series.
            (SEED, 48, SYMBOLS, good_btc,
             {s: good_assets[s] for s in SYMBOLS[:-1]}),
            (SEED, 48, SYMBOLS, good_btc,
             dict(good_assets, mNOPE=good_btc)),
            # Bad seed / hours / symbols.
            ("x", 48, SYMBOLS, good_btc, good_assets),
            (SEED, 0, SYMBOLS, good_btc, good_assets),
            (SEED, 48.0, SYMBOLS, good_btc, good_assets),
            (SEED, 48, SYMBOLS + ("mSPY",), good_btc, good_assets),
            (SEED, 48, (), good_btc, {}),
        ]
        for args in bad:
            with self.assertRaises(PricePathError, msg=str(args[:3])):
                PricePath(*args)
        with self.assertRaises(PricePathError):
            generate_price_path(48, SEED, symbols=("mNOPE",))
        with self.assertRaises(PricePathError):
            generate_price_path(0, SEED)

    def test_mismatched_path_refused_before_running(self):
        path = generate_price_path(240, SEED)
        with self.assertRaises(PricePathError):
            check_price_path(path, 241, SYMBOLS)
        with self.assertRaises(PricePathError):
            check_price_path(path, 240, SYMBOLS[:-1])
        with self.assertRaises(PricePathError):
            check_price_path("not a path", 240, SYMBOLS)
        # Each driver refuses in its own error type.
        with self.assertRaises(Phase2Error):
            run_emulated_phase2(hours=241, price_path=path)
        with self.assertRaises(PerpRunError):
            run_emulated_perps(hours=239, price_path=path)
        with self.assertRaises(DerivativeRunError):
            run_emulated_derivatives(days=11, price_path=path)
        with self.assertRaises(Phase2Error):
            run_emulated_phase2(hours=240, price_path={"btc": []})
        subset = generate_price_path(240, SEED, symbols=SYMBOLS[:-1])
        with self.assertRaises(PerpRunError):
            run_emulated_perps(hours=240, price_path=subset)
        # The composed judge refuses before any book runs.
        with self.assertRaises(CriterionRunError):
            run_extended_criterion(hours=240,
                                   price_path=generate_price_path(48, SEED))
        with self.assertRaises(CriterionRunError):
            run_extended_criterion(hours=240, price_path=subset)


class TestShockTransforms(unittest.TestCase):
    def test_btc_shock_is_a_persistent_level_shift(self):
        path = generate_price_path(48, SEED)
        shocked = path.with_btc_shock(30, -6_000)
        # Marks up to the shock hour are untouched, the shared
        # path object is unchanged, and the move into mark 31
        # is the injected -60% (to the US$ 10 grid).
        self.assertEqual(shocked.btc_cents[:31], path.btc_cents[:31])
        self.assertNotEqual(shocked.btc_cents, path.btc_cents)
        ratio = Fraction(shocked.btc_at(31), shocked.btc_at(30))
        self.assertLess(abs(ratio - Fraction(2, 5)), Fraction(1, 1000))
        # Later marks keep the level shift.
        later = Fraction(shocked.btc_at(48), path.btc_at(48))
        self.assertLess(abs(later - Fraction(2, 5)), Fraction(1, 100))
        self.assertEqual(shocked.asset_cents, path.asset_cents)

    def test_asset_shock_and_bad_shocks_refused(self):
        path = flat_path()
        shocked = path.with_asset_shock(10, "mSPY", 15_000)
        self.assertEqual(shocked.asset_at("mSPY", 10),
                         ASSET_START_CENTS["mSPY"])
        self.assertEqual(shocked.asset_at("mSPY", 11),
                         ASSET_START_CENTS["mSPY"] * 5 // 2)
        self.assertEqual(shocked.asset_at("mAAPL", 48),
                         ASSET_START_CENTS["mAAPL"])
        for call in (lambda: path.with_btc_shock(48, -100),
                     lambda: path.with_btc_shock(1, -9_999),
                     lambda: path.with_btc_shock(1, 1.5),
                     lambda: path.with_asset_shock(1, "mNOPE", 100),
                     lambda: path.with_asset_shock(-1, "mSPY", 100)):
            with self.assertRaises(PricePathError):
                call()


class TestSharedPathAcrossBooks(unittest.TestCase):
    def test_same_path_values_reach_all_three_books(self):
        path = generate_price_path(240, SEED)
        spot = run_emulated_phase2(hours=240, price_path=path)
        perp = run_emulated_perps(hours=240, price_path=path)
        derivative = run_emulated_derivatives(days=10, price_path=path)
        for book in (spot, perp, derivative):
            self.assertEqual(book["final_btc_cents"], path.btc_at(240))
            self.assertEqual(book["final_asset_cents"],
                             path.assets_at(240))
            self.assertEqual(book["price_path"], path.summary())
            self.assertTrue(book["conservation_ok"])
        # Deterministic: the same object in, the same books out.
        self.assertEqual(run_emulated_perps(hours=240, price_path=path),
                         perp)

    def test_derivative_samples_day_marks_only(self):
        # An intraday spike that retraces by the day mark is
        # invisible to the daily book: identical results.
        base = flat_path(hours=240)
        spiked_btc = list(base.btc_cents)
        spiked_btc[12] = BTC_START_CENTS // 2
        spiked = PricePath(SEED, 240, SYMBOLS, tuple(spiked_btc),
                           base.asset_cents)
        self.assertEqual(
            run_emulated_derivatives(days=10, price_path=base),
            run_emulated_derivatives(days=10, price_path=spiked))
        # But the day mark itself is sampled exactly.
        marked_btc = list(base.btc_cents)
        marked_btc[240] = BTC_START_CENTS // 2
        marked = PricePath(SEED, 240, SYMBOLS, tuple(marked_btc),
                           base.asset_cents)
        result = run_emulated_derivatives(days=10, price_path=marked)
        self.assertEqual(result["final_btc_cents"],
                         BTC_START_CENTS // 2)

    def test_shock_in_shared_path_moves_all_books(self):
        path = generate_price_path(240, SEED)
        base = run_extended_criterion(hours=240, price_path=path)
        shocked = run_extended_criterion(
            hours=240, price_path=path.with_btc_shock(30, -6_000))
        self.assertEqual(base["verdict"]["status"], "incomplete")
        self.assertEqual(base["spot"]["modelled_draw_count"], 0)
        self.assertEqual(base["perp"]["liquidations"], 0)
        # One -60% BTC gap on the shared path: spot positions
        # draw on insurance, every perp side liquidates, and
        # the derivative book marks the same crashed BTC.
        self.assertEqual(shocked["verdict"]["status"], "fail")
        self.assertGreater(shocked["spot"]["modelled_draw_count"], 0)
        self.assertEqual(shocked["perp"]["liquidations"], 14)
        finals = {shocked[book]["final_btc_cents"]
                  for book in ("spot", "perp", "derivative")}
        self.assertEqual(len(finals), 1)
        self.assertLess(finals.pop(), base["spot"]["final_btc_cents"])
        self.assertTrue(shocked["totals"]["conservation_ok"])

    def test_legacy_standalone_drivers_unchanged_shape(self):
        # Without injection each driver still walks its own
        # seeded stream and reports no shared path.
        self.assertIsNone(run_emulated_phase2(hours=48)["price_path"])
        self.assertIsNone(run_emulated_perps(hours=48)["price_path"])
        self.assertIsNone(
            run_emulated_derivatives(days=7)["price_path"])


if __name__ == "__main__":
    unittest.main()
