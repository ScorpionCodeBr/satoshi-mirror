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
    ASSET_START_CENTS, BTC_START_CENTS, SYMBOLS, PricePath,
    PricePathError, check_price_path, generate_price_path)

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
