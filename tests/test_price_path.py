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
    ASSET_BETA_HUNDREDTHS, ASSET_JUMPS, ASSET_START_CENTS,
    BTC_BETA_HUNDREDTHS, BTC_MOVES, BTC_START_CENTS, FACTOR_BPS,
    IDIOSYNCRATIC_BPS, SYMBOLS, PricePath, PricePathError,
    _decomposed_bps, check_price_path, generate_price_path)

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
        self.assertEqual(first.factor_bps, FACTOR_BPS)
        self.assertEqual(first.idiosyncratic_bps,
                         IDIOSYNCRATIC_BPS)
        summary = first.summary()
        self.assertEqual(summary["factor_bps"], FACTOR_BPS)
        self.assertEqual(summary["betas_hundredths"]["BTC"],
                         BTC_BETA_HUNDREDTHS)
        self.assertEqual(
            {s: summary["betas_hundredths"][s] for s in SYMBOLS},
            ASSET_BETA_HUNDREDTHS)
        shocked = first.with_btc_shock(30, -6_000)
        self.assertEqual(shocked.betas_hundredths,
                         first.betas_hundredths)
        # A hand-built path claims no factor model.
        self.assertIsNone(flat_path().summary()["factor_bps"])
        self.assertEqual(flat_path().summary()["betas_hundredths"],
                         {})
        # Changing a factor parameter changes the path; a
        # shorter generation is still the prefix of a longer.
        self.assertNotEqual(
            first.btc_cents,
            generate_price_path(240, SEED,
                                factor_bps=0).btc_cents)
        short = generate_price_path(120, SEED)
        self.assertEqual(short.btc_cents, first.btc_cents[:121])
        self.assertEqual(short.asset_cents[0],
                         first.asset_cents[0][:121])

    def test_correlation_materially_above_independent_baseline(self):
        # Scheduled stress hours are skipped: this measures
        # the ordinary-hour correlation the factor creates,
        # against the same seed with the factor switched off
        # (independent per-series walks, the old model).
        skip = set(BTC_MOVES) | set(ASSET_JUMPS)
        factored = generate_price_path(2160, SEED)
        baseline = generate_price_path(2160, SEED, factor_bps=0)

        def returns(path, symbol):
            if symbol == "BTC":
                return hourly_returns(path.btc_cents, skip)
            index = path.symbols.index(symbol)
            return hourly_returns(path.asset_cents[index], skip)

        spy_qqq = correlation(returns(factored, "mSPY"),
                              returns(factored, "mQQQ"))
        base_spy_qqq = correlation(returns(baseline, "mSPY"),
                                    returns(baseline, "mQQQ"))
        # Measured on this seed: about 0.46 against about
        # 0.02; thresholds keep a wide margin either side.
        self.assertGreater(spy_qqq, 0.35)
        self.assertLess(abs(base_spy_qqq), 0.10)
        self.assertGreater(spy_qqq - base_spy_qqq, 0.30)
        self.assertGreater(
            correlation(returns(factored, "BTC"),
                        returns(factored, "mQQQ")), 0.45)
        # Sign agreement says the same without variances:
        # about 0.65 factored, about 0.50 independent.
        self.assertGreater(
            sign_agreement(returns(factored, "mSPY"),
                           returns(factored, "mQQQ")),
            Fraction(3, 5))
        self.assertLess(
            sign_agreement(returns(baseline, "mSPY"),
                           returns(baseline, "mQQQ")),
            Fraction(11, 20))

    def test_beta_ordering_on_pure_factor_path(self):
        # No idiosyncratic noise: every move is beta x factor,
        # so higher-beta series must move more, in the same
        # direction, and a zero-beta series must not move at
        # all outside its scheduled jump.
        betas = {"BTC": 100, "mSPY": 200, "mAAPL": 50,
                 "mPETR4": 0, "mVALE3": 0, "mMSFT": 0,
                 "mQQQ": 0, "mMXRF11": 0}
        path = generate_price_path(240, SEED,
                                   idiosyncratic_bps=0,
                                   betas=betas)
        skip = set(BTC_MOVES) | set(ASSET_JUMPS)

        def mean_abs_return(symbol):
            index = path.symbols.index(symbol)
            returns = hourly_returns(path.asset_cents[index], skip)
            return sum(abs(r) for r in returns) / len(returns)

        # Beta 2.00 moves about four times beta 0.50.
        self.assertGreater(mean_abs_return("mSPY"),
                           3 * mean_abs_return("mAAPL"))
        self.assertGreater(mean_abs_return("mAAPL"), 0)
        for symbol in ("mPETR4", "mVALE3", "mMSFT", "mQQQ",
                       "mMXRF11"):
            index = path.symbols.index(symbol)
            self.assertTrue(all(
                value == ASSET_START_CENTS[symbol]
                for value in path.asset_cents[index]), symbol)
        # Same factor, same sign: mSPY and mAAPL never move
        # in opposite directions in an ordinary hour.
        spy = hourly_returns(
            path.asset_cents[path.symbols.index("mSPY")], skip)
        aapl = hourly_returns(
            path.asset_cents[path.symbols.index("mAAPL")], skip)
        self.assertEqual(sign_agreement(spy, aapl), 1)

    def test_decomposition_rounding_and_integer_cents(self):
        # The stated rule: round(beta * factor + idiosyncratic)
        # in bps, halves away from zero, beta in hundredths.
        self.assertEqual(_decomposed_bps(60, 20, 0), 12)
        self.assertEqual(_decomposed_bps(75, 10, 0), 8)    # 7.5
        self.assertEqual(_decomposed_bps(75, -10, 0), -8)  # -7.5
        self.assertEqual(_decomposed_bps(15, 10, 3), 5)    # 4.5
        self.assertEqual(_decomposed_bps(15, -10, -3), -5)
        self.assertEqual(_decomposed_bps(0, 20, 7), 7)
        self.assertEqual(_decomposed_bps(90, 20, -15), 3)
        # Every mark stays exact integer cents, BTC on its
        # US$ 10 grid, over the full criterion window.
        path = generate_price_path(2160, SEED)
        self.assertTrue(all(isinstance(v, int) and v > 0
                            and v % 1_000 == 0
                            for v in path.btc_cents))
        for series in path.asset_cents:
            self.assertTrue(all(isinstance(v, int) and v > 0
                                for v in series))

    def test_scheduled_stress_exact_under_factor(self):
        # Even with factor/idiosyncratic bounds far wider than
        # the defaults, a scheduled move replaces the composed
        # move exactly: same hours, same magnitudes as before
        # the factor model.
        path = generate_price_path(2160, SEED, factor_bps=100,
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

    def test_malformed_factor_params_refused(self):
        good_betas = {"BTC": 100, **ASSET_BETA_HUNDREDTHS}
        bad_kwargs = [
            {"factor_bps": -1}, {"factor_bps": 1_001},
            {"factor_bps": 1.5}, {"factor_bps": True},
            {"idiosyncratic_bps": -1},
            {"idiosyncratic_bps": 1_001},
            {"idiosyncratic_bps": 0.5},
            {"idiosyncratic_bps": False},
            {"betas": {s: 50 for s in SYMBOLS}},       # no BTC
            {"betas": dict(good_betas, mNOPE=50)},     # extra
            {"betas": dict(good_betas, mSPY=0.6)},     # float
            {"betas": dict(good_betas, mSPY=True)},    # bool
            {"betas": dict(good_betas, mSPY=301)},
            {"betas": dict(good_betas, mSPY=-301)},
            {"betas": "mSPY=60"},
            {"betas": (100, 60)},                      # too short
            {"betas": 60},
        ]
        for kwargs in bad_kwargs:
            with self.assertRaises(PricePathError, msg=str(kwargs)):
                generate_price_path(48, SEED, **kwargs)
        # A partial factor record on a hand-built path is
        # refused rather than misstating its generation.
        base = flat_path()
        for kwargs in ({"factor_bps": FACTOR_BPS},
                       {"idiosyncratic_bps": IDIOSYNCRATIC_BPS},
                       {"betas_hundredths": (100,)},
                       {"factor_bps": FACTOR_BPS,
                        "idiosyncratic_bps": IDIOSYNCRATIC_BPS,
                        "betas_hundredths": (100, 60)}):
            with self.assertRaises(PricePathError, msg=str(kwargs)):
                PricePath(SEED, 48, SYMBOLS, base.btc_cents,
                          base.asset_cents, **kwargs)
        # Degenerate-but-valid edges generate: no factor and
        # no noise is flat outside scheduled stress, and a
        # negative beta is a stated loading, not an error.
        flat = generate_price_path(48, SEED, factor_bps=0,
                                   idiosyncratic_bps=0)
        self.assertTrue(all(v == BTC_START_CENTS
                            for v in flat.btc_cents))
        generate_price_path(48, SEED,
                            betas=dict(good_betas, mSPY=-100))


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
