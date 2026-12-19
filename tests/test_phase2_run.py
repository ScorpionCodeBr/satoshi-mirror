#!/usr/bin/env python3
"""Tests for prototype/phase2_run.py (Phase 2 criterion run)."""

import os
import sys
import unittest
from unittest import mock
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

import amm_testnet  # noqa: E402
import mirror_chain  # noqa: E402
from phase2_run import (  # noqa: E402
    ALL_SYMBOLS, MAX_HOURS, Phase2Criterion, Phase2Error,
    run_emulated_phase2,
)

SYMBOLS = ("mSPY", "mAAPL")


def clean(deviation=0):
    return {symbol: deviation for symbol in SYMBOLS}


class TestCriterionTracker(unittest.TestCase):
    def test_pass_at_exactly_required_hours(self):
        tracker = Phase2Criterion(SYMBOLS, required_hours=3)
        for hour in range(3):
            tracker.observe(hour, clean(25))
        verdict = tracker.verdict()
        self.assertEqual(verdict["status"], "pass")
        self.assertTrue(verdict["passed"])
        self.assertEqual(verdict["observed_hours"], 3)
        self.assertEqual(verdict["gaps"], [])
        for symbol in SYMBOLS:
            record = verdict["per_symbol"][symbol]
            self.assertEqual(record["observed_hours"], 3)
            self.assertEqual(record["max_deviation_bps"], Fraction(25))
            self.assertEqual(
                record["longest_depeg_stretch_buckets"], 0)

    def test_incomplete_before_required_hours(self):
        tracker = Phase2Criterion(SYMBOLS, required_hours=3)
        tracker.observe(0, clean())
        tracker.observe(1, clean())
        verdict = tracker.verdict()
        self.assertEqual(verdict["status"], "incomplete")
        self.assertFalse(verdict["passed"])
        self.assertIn("2 of 3", verdict["reasons"][0])

    def test_gap_in_coverage_fails(self):
        # Three observed hours, but hour 2 was never observed:
        # unobserved time proves nothing, so this cannot pass.
        tracker = Phase2Criterion(SYMBOLS, required_hours=3)
        tracker.observe(0, clean())
        tracker.observe(1, clean())
        tracker.observe(3, clean())
        verdict = tracker.verdict()
        self.assertEqual(verdict["status"], "fail")
        self.assertEqual(verdict["gaps"], [(2, 2)])
        self.assertIn("gap", verdict["reasons"][0])

    def test_missing_extra_and_inexact_deviations_rejected(self):
        tracker = Phase2Criterion(SYMBOLS, required_hours=3)
        with self.assertRaises(Phase2Error):
            tracker.observe(0, {"mSPY": 0})                  # missing
        with self.assertRaises(Phase2Error):
            tracker.observe(0, dict(clean(), mNVDA=0))       # extra
        with self.assertRaises(Phase2Error):
            tracker.observe(0, {"mSPY": 1.5, "mAAPL": 0})    # float
        with self.assertRaises(Phase2Error):
            tracker.observe(0, {"mSPY": True, "mAAPL": 0})   # bool
        # Rejections left no state behind.
        tracker.observe(0, clean())
        self.assertEqual(tracker.verdict()["observed_hours"], 1)

    def test_hours_must_strictly_increase(self):
        tracker = Phase2Criterion(SYMBOLS, required_hours=3)
        tracker.observe(5, clean())
        with self.assertRaises(Phase2Error):
            tracker.observe(5, clean())
        with self.assertRaises(Phase2Error):
            tracker.observe(4, clean())
        with self.assertRaises(Phase2Error):
            tracker.observe(True, clean())

    def test_one_bucket_depeg_passes_two_buckets_fail(self):
        # Each observation is one hour bucket: >1% for one
        # bucket is inside ">1 hour" budget, two is not.
        tracker = Phase2Criterion(SYMBOLS, required_hours=3)
        tracker.observe(0, {"mSPY": 150, "mAAPL": 0})
        tracker.observe(1, clean())
        tracker.observe(2, clean())
        verdict = tracker.verdict()
        self.assertEqual(verdict["status"], "pass")
        self.assertEqual(
            verdict["per_symbol"]["mSPY"]
            ["longest_depeg_stretch_buckets"], 1)

        tracker = Phase2Criterion(SYMBOLS, required_hours=3)
        tracker.observe(0, {"mSPY": -150, "mAAPL": 0})
        tracker.observe(1, {"mSPY": 101, "mAAPL": 0})
        tracker.observe(2, clean())
        verdict = tracker.verdict()
        self.assertEqual(verdict["status"], "fail")
        self.assertEqual(
            verdict["per_symbol"]["mSPY"]
            ["longest_depeg_stretch_buckets"], 2)
        self.assertIn("mSPY", verdict["reasons"][0])

    def test_exactly_100_bps_is_not_over_one_percent(self):
        tracker = Phase2Criterion(SYMBOLS, required_hours=3)
        for hour in range(3):
            tracker.observe(hour, clean(100))
        verdict = tracker.verdict()
        self.assertEqual(verdict["status"], "pass")
        self.assertEqual(
            verdict["per_symbol"]["mSPY"]
            ["longest_depeg_stretch_buckets"], 0)
        self.assertEqual(
            verdict["per_symbol"]["mSPY"]["max_deviation_bps"],
            Fraction(100))

    def test_any_insurance_draw_fails_even_with_perfect_peg(self):
        tracker = Phase2Criterion(SYMBOLS, required_hours=2)
        tracker.observe(0, clean())
        tracker.observe(1, clean())
        self.assertEqual(tracker.verdict()["status"], "pass")
        tracker.record_insurance_draw(1, "mAAPL", 1)
        verdict = tracker.verdict()
        self.assertEqual(verdict["status"], "fail")
        self.assertEqual(verdict["insurance_draw_count"], 1)
        self.assertEqual(verdict["insurance_draw_total"], Fraction(1))
        self.assertEqual(
            verdict["per_symbol"]["mAAPL"]["insurance_draw_total"],
            Fraction(1))
        with self.assertRaises(Phase2Error):
            tracker.record_insurance_draw(1, "mAAPL", 0)
        with self.assertRaises(Phase2Error):
            tracker.record_insurance_draw(1, "mNVDA", 10)
        with self.assertRaises(Phase2Error):
            tracker.record_insurance_draw(1, "mAAPL", 1.5)


class TestEmulatedDriver(unittest.TestCase):
    def test_short_run_incomplete_but_clean(self):
        summary = run_emulated_phase2(hours=48)
        verdict = summary["verdict"]
        self.assertEqual(verdict["status"], "incomplete")
        self.assertEqual(verdict["observed_hours"], 48)
        self.assertEqual(verdict["gaps"], [])
        self.assertEqual(verdict["insurance_draw_total"], Fraction(0))
        self.assertEqual(summary["symbols"], list(ALL_SYMBOLS))
        self.assertGreater(summary["swaps_executed"], 0)
        self.assertGreater(summary["insurance_swept_total_q"], 0)
        # The scheduled stress lands inside 48 hours too.
        self.assertGreaterEqual(summary["halts"], 1)
        self.assertGreaterEqual(summary["swaps_refused"], 1)
        self.assertGreaterEqual(summary["corroborated_jumps"], 1)
        for symbol in ALL_SYMBOLS:
            self.assertEqual(
                verdict["per_symbol"][symbol]["observed_hours"], 48)
            self.assertLessEqual(
                summary["max_deviation_bps"][symbol], 100)

    def test_full_default_run_passes_with_stress(self):
        summary = run_emulated_phase2()
        verdict = summary["verdict"]
        self.assertEqual(summary["hours"], 2160)
        self.assertEqual(verdict["status"], "pass")
        self.assertEqual(verdict["observed_hours"], 2160)
        self.assertEqual(verdict["required_hours"], 2160)
        self.assertEqual(verdict["insurance_draw_count"], 0)
        self.assertGreaterEqual(summary["halts"], 1)
        self.assertGreaterEqual(summary["swaps_refused"], 1)
        self.assertGreaterEqual(summary["oversized_attempts"], 1)
        self.assertGreaterEqual(summary["corroborated_jumps"], 1)
        self.assertGreater(summary["swaps_executed"], 10_000)
        self.assertGreater(summary["insurance_swept_total_q"], 0)
        self.assertEqual(summary["insurance_sweeps"], 90)
        for symbol in ALL_SYMBOLS:
            record = verdict["per_symbol"][symbol]
            self.assertEqual(record["observed_hours"], 2160)
            self.assertLessEqual(
                record["longest_depeg_stretch_buckets"], 1)

    def test_systemic_btc_halt_scenario_costs_one_bucket(self):
        # Scheduled uncorroborated +12% BTC bad print at
        # hour 42 latches the venue-wide halt: that bucket's
        # flow is skipped in all seven pools (counted), the
        # next hour's corroborated true print plus two clean
        # BTC rounds lift it, and flow resumes. A run ending
        # inside the halted bucket reports it honestly.
        summary = run_emulated_phase2(hours=48)
        self.assertEqual(summary["systemic_halt_events"],
                         [(42, 1_200)])
        self.assertEqual(summary["systemic_halts"], 1)
        self.assertEqual(summary["systemic_halt_lifts"], 1)
        self.assertEqual(
            summary["swaps_skipped_systemic_halt"],
            len(ALL_SYMBOLS))
        self.assertFalse(summary["systemic_halted_at_end"])
        self.assertIsNone(summary["final_btc_breaker_halt"])
        ended_halted = run_emulated_phase2(hours=43)
        self.assertTrue(ended_halted["systemic_halted_at_end"])
        self.assertEqual(
            ended_halted["final_btc_breaker_halt"]["trigger"],
            "btc_price_move")
        self.assertEqual(ended_halted["systemic_halt_lifts"], 0)
        # Full run: three scheduled bad prints, each costing
        # exactly one bucket of venue-wide flow, verdict
        # still earned -- and no unscheduled systemic trip
        # (the corroborated -20%/-25% crashes and the +15%
        # recovery beside the hour-1800 symbol halt must not
        # latch it on a stale BTC reference).
        full = run_emulated_phase2()
        self.assertEqual(full["systemic_halt_events"],
                         [(42, 1_200), (1200, 1_200),
                          (1950, -1_200)])
        self.assertEqual(full["systemic_halt_lifts"], 3)
        self.assertEqual(full["swaps_skipped_systemic_halt"],
                         3 * len(ALL_SYMBOLS))
        self.assertEqual(full["verdict"]["status"], "pass")

    def test_deterministic_same_seed_same_summary(self):
        first = run_emulated_phase2(hours=96)
        second = run_emulated_phase2(hours=96)
        self.assertEqual(first, second)
        other = run_emulated_phase2(hours=96, seed=7)
        self.assertNotEqual(
            first["final_oracle_prices"],
            other["final_oracle_prices"])

    def test_shortfall_injection_fails_the_verdict(self):
        summary = run_emulated_phase2(
            hours=48, shortfall=(10, "mSPY", 5_000))
        verdict = summary["verdict"]
        self.assertEqual(verdict["status"], "fail")
        self.assertEqual(verdict["insurance_draw_total"],
                         Fraction(5_000))
        self.assertIn("mSPY", verdict["reasons"][0])

    def test_modelled_positions_liquidate_without_draw(self):
        # Scheduled BTC crashes (-20%, -25%) push positions to
        # their lines; hourly keepers restore them partially,
        # so the pass is earned over modelled positions and no
        # insurance draw is produced.
        summary = run_emulated_phase2()
        self.assertGreater(summary["liquidations"], 0)
        self.assertEqual(summary["full_liquidations"], 0)
        self.assertEqual(summary["modelled_insurance_draws"], [])
        self.assertEqual(summary["positions_open"], len(ALL_SYMBOLS))
        self.assertTrue(summary["conservation_ok"])
        self.assertEqual(summary["verdict"]["status"], "pass")

    def test_btc_gap_shock_produces_modelled_draw_and_fails(self):
        # A single-bucket -60% BTC gap takes class A/B positions
        # under 100%: the engine itself produces the draw (fund
        # pays what it has, residual is the class haircut) and
        # the criterion fails on observed events, not injection.
        summary = run_emulated_phase2(
            hours=48, btc_shock=(30, -6_000))
        verdict = summary["verdict"]
        self.assertEqual(verdict["status"], "fail")
        self.assertGreater(summary["full_liquidations"], 0)
        self.assertGreater(len(summary["modelled_insurance_draws"]), 0)
        self.assertGreater(verdict["insurance_draw_total"], 0)
        self.assertTrue(summary["conservation_ok"])
        for hour, symbol, draw_qbtc, haircut in \
                summary["modelled_insurance_draws"]:
            self.assertEqual(hour, 30)
            self.assertIn(symbol, ALL_SYMBOLS)
            self.assertGreater(draw_qbtc, 0)
            self.assertGreaterEqual(haircut, 0)

    def test_driver_inputs_validated(self):
        with self.assertRaises(Phase2Error):
            run_emulated_phase2(hours=0)
        with self.assertRaises(Phase2Error):
            run_emulated_phase2(hours=48.0)
        with self.assertRaises(Phase2Error):
            run_emulated_phase2(hours=48, shortfall=(48, "mSPY", 1))
        with self.assertRaises(Phase2Error):
            run_emulated_phase2(hours=48, shortfall=(1, "mNVDA", 1))
        with self.assertRaises(Phase2Error):
            run_emulated_phase2(hours=48, shortfall=(1, "mSPY", 0))
        with self.assertRaises(Phase2Error):
            run_emulated_phase2(hours=48, btc_shock=(48, -100))
        with self.assertRaises(Phase2Error):
            run_emulated_phase2(hours=48, btc_shock=(1, -10_000))


class TestEvidenceAudit(unittest.TestCase):
    """Maintenance amendment 2026-12-18: the driver audits its
    engines instead of relaying their own boolean. Each probe
    below reported conservation_ok=True (or a calm book) on the
    original code."""

    def test_amm_drain_is_caught(self):
        real = amm_testnet.AmmTestnet.swap

        def drain(self, symbol, direction, amount_in, min_out=1):
            quote = real(self, symbol, direction, amount_in,
                         min_out=min_out)
            self.pool(symbol).reserve_q -= 1_000
            return quote

        with mock.patch.object(amm_testnet.AmmTestnet, "swap", drain):
            with self.assertRaisesRegex(Phase2Error, "conservation"):
                run_emulated_phase2(hours=48)

    def test_treasury_leak_booked_as_outflow_is_caught(self):
        real = mirror_chain.MirrorChain.liquidate_all

        def leak(self, prices):
            results = real(self, prices)
            if results:
                self.treasury -= self.treasury / 2
                self._out += self.treasury  # engine books balance
            return results

        with mock.patch.object(mirror_chain.MirrorChain,
                               "liquidate_all", leak):
            with self.assertRaisesRegex(Phase2Error, "conservation"):
                run_emulated_phase2(hours=48, btc_shock=(30, -6_000))

    def test_skipped_liquidation_is_caught(self):
        with mock.patch.object(mirror_chain.MirrorChain,
                               "liquidate_all",
                               lambda self, prices: []):
            with self.assertRaisesRegex(Phase2Error, "skipped"):
                run_emulated_phase2(hours=48, btc_shock=(30, -6_000))

    def test_breaker_that_never_trips_is_caught(self):
        real = amm_testnet.AmmTestnet.update_oracle

        def wave_through(self, symbol, price, **kwargs):
            if symbol == "mPETR4" and kwargs.get("minute") == 24 * 60 \
                    and not kwargs.get("corroborated"):
                return True       # +12% print accepted, no halt
            return real(self, symbol, price, **kwargs)

        with mock.patch.object(amm_testnet.AmmTestnet,
                               "update_oracle", wave_through):
            with self.assertRaisesRegex(Phase2Error, "did not trip"):
                run_emulated_phase2(hours=48)

    def test_zero_shock_and_unbounded_inputs_refused(self):
        for kwargs in ({"hours": 48, "btc_shock": (30, 0)},
                       {"hours": MAX_HOURS + 1},
                       {"hours": 48, "seed": 2 ** 63}):
            with self.assertRaises(Phase2Error, msg=str(kwargs)):
                run_emulated_phase2(**kwargs)

    def test_record_carries_amounts_and_halted_buckets(self):
        summary = run_emulated_phase2(hours=48)
        books = summary["conservation"]
        self.assertEqual(books["chain_in_qbtc"],
                         books["chain_held_qbtc"]
                         + books["chain_out_qbtc"])
        for symbol, pool in books["amm"].items():
            self.assertEqual(
                pool["seeded_m"] + pool["in_m"],
                pool["reserve_m"] + pool["insurance_m"]
                + pool["swept_m"] + pool["out_m"], symbol)
            self.assertEqual(
                pool["seeded_q"] + pool["in_q"],
                pool["reserve_q"] + pool["insurance_q"]
                + pool["swept_q"] + pool["out_q"], symbol)
        # One pool halt (hour 24) plus the venue-wide bad print
        # (hour 42): 8 of the 48x7 observed buckets were halted,
        # and the record says so instead of reading all-clean.
        self.assertEqual(sum(summary["halted_buckets"].values()), 8)
        self.assertEqual(summary["halted_buckets"]["mPETR4"], 2)
        self.assertEqual(summary["oversized_executed"], 0)

    def test_draw_and_haircut_kept_apart(self):
        summary = run_emulated_phase2(
            hours=48, btc_shock=(30, -6_000))
        self.assertGreater(summary["insurance_draw_cents_total"], 0)
        self.assertGreater(summary["haircut_cents_total"],
                           summary["insurance_draw_cents_total"])
        # The criterion still fails on the whole shortfall.
        self.assertEqual(summary["verdict"]["status"], "fail")


if __name__ == "__main__":
    unittest.main()
