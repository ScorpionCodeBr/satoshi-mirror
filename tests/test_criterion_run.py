#!/usr/bin/env python3
"""Tests for prototype/criterion_run.py (extended criterion)."""

import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

import criterion_run  # noqa: E402
from criterion_run import (  # noqa: E402
    CriterionRunError, run_extended_criterion)
from price_path import (  # noqa: E402
    ASSET_START_CENTS, BTC_START_CENTS, SYMBOLS, PricePath,
    generate_price_path)


class TestExtendedVerdict(unittest.TestCase):
    def test_default_full_window_passes_with_measured_numbers(self):
        result = run_extended_criterion()
        verdict = result["verdict"]
        self.assertEqual(verdict["status"], "pass")
        self.assertTrue(verdict["passed"])
        self.assertEqual((result["hours"], result["days"]),
                         (2160, 90))
        spot = result["spot"]
        self.assertEqual(spot["status"], "pass")
        self.assertEqual(spot["observed_hours"], 2160)
        # 15,117 before the systemic-halt scenario: three
        # scheduled BTC bad prints each skip one bucket of
        # flow in all seven pools (21 swaps), counted below.
        self.assertEqual(spot["swaps_executed"], 15_096)
        self.assertEqual(spot["swaps_refused"], 3)
        self.assertEqual(spot["halts"], 3)
        self.assertEqual(spot["systemic_halts"], 3)
        self.assertEqual(spot["systemic_halt_lifts"], 3)
        self.assertEqual(
            spot["swaps_skipped_systemic_halt"], 21)
        self.assertEqual(spot["liquidations"], 8)
        self.assertEqual(spot["insurance_draw_count"], 0)
        self.assertGreater(spot["max_deviation_bps"], 10)
        self.assertLess(spot["max_deviation_bps"], 11)
        perp = result["perp"]
        self.assertEqual(perp["hours"], 2160)
        self.assertEqual(perp["funding_settlements"], 1_883)
        self.assertEqual(perp["funding_clamped"], 2)
        self.assertEqual(perp["liquidations"], 19)
        self.assertEqual(perp["reopenings"], 19)
        self.assertEqual(perp["positions_open"], 14)
        self.assertEqual(perp["insurance_draw_count"], 0)
        self.assertEqual(perp["haircut_total_cents"], 0)
        derivative = result["derivative"]
        self.assertEqual(derivative["days"], 90)
        self.assertEqual(derivative["opened_total"], 161)
        self.assertEqual(derivative["settled_total"], 154)
        self.assertEqual(derivative["contracts_open"], 7)
        self.assertTrue(derivative["accounted"])
        self.assertEqual(derivative["rolls"], 126)
        self.assertEqual(derivative["cap_hits"], 0)
        self.assertEqual(derivative["wipeouts"], 0)
        self.assertEqual(derivative["premiums_cents"],
                         Fraction(8_400_000))
        # One shared seeded path fed all three books: every
        # book ends at the path's final BTC/asset prices. Its
        # hourly returns carry the two-factor model (crypto
        # and equity factors +/-22 bps each, idiosyncratic
        # +/-10 bps, assumed (crypto, equity) loadings),
        # scheduled BTC moves propagate through the crypto
        # loadings and a scheduled equity crash (-1000 bps
        # at hour 1300, +600 recovery at 1350) propagates
        # through the equity loadings to every series, BTC
        # included, both with crash-regime amplification
        # (a crash doubles the effective beta, capped at
        # 1.00; recoveries use the calm beta), and each
        # scheduled crash opens a post-crash cluster
        # (ordinary moves x2 for 24h, x3/2 for the next
        # 24h, x5/4 for a third 24h -- the excess halving
        # at each step -- and ordinary-hour loadings
        # amplified inside it -- the crashed factor's
        # loading x3/2, then x5/4, then x9/8, capped at
        # 1.00, with directionally asymmetric partial
        # cross-factor spillover: an equity crash spills
        # 2/3 of its excess into crypto (x4/3, then x7/6,
        # then x13/12), a crypto crash 1/3 into equity
        # (x7/6, then x13/12, then x25/24); assumed
        # fractions averaging to 1/2, same in all three
        # windows), which is why the liquidation counts
        # above match the symmetric half-excess spillover
        # path's and the both-factors-amplify cluster
        # path's 8/19 counts but differ from the
        # zero-spillover
        # factor-specific path's 7/19, the
        # pre-cluster-loading path's 7/19, the
        # crypto-amplification-only path's 8/16, the
        # clustering-only path's 11/18, the
        # propagation-only path's 9/17, the
        # pre-propagation two-factor path's 12/18, the
        # single-factor path's 7/14 and the
        # independent-walk path's 11/23 (27 liquidations
        # in total, still no draw or haircut -- a path
        # effect, not a safety proof).
        path = result["price_path"]
        self.assertEqual((path["seed"], path["hours"]), (20261216, 2160))
        self.assertEqual(path["crypto_factor_bps"], 22)
        self.assertEqual(path["equity_factor_bps"], 22)
        self.assertEqual(path["idiosyncratic_bps"], 10)
        self.assertEqual(path["loadings_hundredths"]["BTC"],
                         [100, 25])
        self.assertEqual(path["loadings_hundredths"]["mQQQ"],
                         [20, 90])
        self.assertEqual(path["loadings_hundredths"]["mMXRF11"],
                         [3, 15])
        self.assertEqual(path["final_btc_cents"], 7_238_000)
        for book in (spot, perp, derivative):
            self.assertEqual(book["final_btc_cents"],
                             path["final_btc_cents"])
            self.assertEqual(book["final_asset_cents"],
                             path["final_asset_cents"])
        totals = result["totals"]
        self.assertEqual(totals["insurance_draw_count"], 0)
        self.assertEqual(totals["haircut_total_cents"], 0)
        self.assertEqual(totals["liquidations"], 27)
        self.assertTrue(totals["conservation_ok"])

    def test_short_clean_window_is_incomplete_not_pass_or_fail(self):
        result = run_extended_criterion(hours=720)
        self.assertEqual(result["verdict"]["status"], "incomplete")
        self.assertFalse(result["verdict"]["passed"])
        self.assertEqual(result["days"], 30)
        self.assertEqual(result["totals"]["insurance_draw_count"], 0)
        self.assertTrue(result["derivative"]["accounted"])
        self.assertTrue(result["totals"]["conservation_ok"])
        self.assertTrue(any("short of" in reason
                            for reason in result["verdict"]["reasons"]))

    def test_deterministic_same_seed_same_result(self):
        first = run_extended_criterion(hours=240)
        second = run_extended_criterion(hours=240)
        self.assertEqual(first, second)
        self.assertEqual(first["verdict"]["status"], "incomplete")


class TestFaultInjection(unittest.TestCase):
    def test_spot_shortfall_fails_even_in_short_window(self):
        # A recorded draw is a fail immediately; the short
        # window cannot soften it to incomplete.
        result = run_extended_criterion(
            hours=48, spot_shortfall=(10, "mSPY", 5_000))
        self.assertEqual(result["verdict"]["status"], "fail")
        self.assertEqual(result["spot"]["insurance_draw_count"], 1)
        self.assertTrue(any(reason.startswith("spot book:")
                            and "insurance fund" in reason
                            for reason in result["verdict"]["reasons"]))

    def test_spot_btc_gap_modelled_draws_fail(self):
        result = run_extended_criterion(
            hours=48, spot_btc_shock=(30, -6_000))
        self.assertEqual(result["verdict"]["status"], "fail")
        self.assertGreater(result["spot"]["modelled_draw_count"], 0)
        self.assertGreater(result["totals"]["haircut_total_cents"], 0)
        self.assertTrue(result["totals"]["conservation_ok"])

    def test_perp_asset_gap_draw_and_haircut_fail(self):
        # mSPY +150% in one bucket gaps the short through its
        # margin, exhausts the class A sub-fund and haircuts
        # the winning long (perp_run's known injection).
        result = run_extended_criterion(
            hours=48, perp_asset_shock=(10, "mSPY", 15_000))
        self.assertEqual(result["verdict"]["status"], "fail")
        self.assertEqual(result["perp"]["insurance_draw_count"], 1)
        self.assertGreater(
            result["perp"]["insurance_draw_total_cents"], 0)
        self.assertGreater(result["perp"]["haircut_total_cents"], 0)
        reasons = result["verdict"]["reasons"]
        self.assertTrue(any(reason.startswith("perp book:")
                            and "insurance draw" in reason
                            for reason in reasons))
        self.assertTrue(any(reason.startswith("perp book:")
                            and "haircut" in reason
                            for reason in reasons))
        # The spot leg was clean; the failure is named per book.
        self.assertEqual(result["spot"]["insurance_draw_count"], 0)

    def test_derivative_cap_hits_reported_but_do_not_fail(self):
        # mSPY +150% on day 7: the 7/30/90-day forwards and the
        # 30-day call settle at their agreed 2x cap, wiping the
        # shorts'/writer's own collateral. No insurance exists
        # in this book, so the full-window verdict still passes
        # -- with the cap hits named in the reasons.
        result = run_extended_criterion(
            derivative_asset_shock=(7, "mSPY", 15_000))
        self.assertEqual(result["derivative"]["cap_hits"], 4)
        self.assertEqual(result["derivative"]["wipeouts"], 4)
        self.assertEqual(result["totals"]["insurance_draw_count"], 0)
        self.assertTrue(result["derivative"]["accounted"])
        self.assertTrue(result["totals"]["conservation_ok"])
        self.assertEqual(result["verdict"]["status"], "pass")
        self.assertTrue(any("agreed contract terms" in reason
                            for reason in result["verdict"]["reasons"]))


class TestInputRefusal(unittest.TestCase):
    def test_coverage_mismatch_refused(self):
        for kwargs in ({"hours": 2160, "derivative_days": 89},
                       {"hours": 2160, "derivative_days": 91},
                       {"hours": 720, "derivative_days": 90},
                       {"hours": 100},          # not whole days
                       {"hours": 2161}):
            with self.assertRaises(CriterionRunError,
                                   msg=str(kwargs)):
                run_extended_criterion(**kwargs)
        # A matching explicit derivative_days is accepted.
        result = run_extended_criterion(hours=48, derivative_days=2)
        self.assertEqual(result["verdict"]["status"], "incomplete")

    def test_bad_inputs_refused(self):
        for kwargs in ({"hours": 0}, {"hours": True},
                       {"hours": 2160.0}, {"seed": "x"},
                       {"seed": False},
                       {"derivative_days": 90.0},
                       {"spot_shortfall": (48, "mSPY", 1),
                        "hours": 48},
                       {"spot_shortfall": (1, "mNOPE", 1)},
                       {"spot_shortfall": (1, "mSPY", 0)},
                       {"spot_shortfall": (1, "mSPY", 1.5)},
                       {"spot_btc_shock": (48, -100), "hours": 48},
                       {"spot_btc_shock": (1, -9_999)},
                       {"perp_btc_shock": "soon"},
                       {"perp_asset_shock": (1, "mNOPE", 100)},
                       {"perp_asset_shock": (1, "mSPY", True)},
                       {"derivative_btc_shock": (91, -100)},
                       {"derivative_asset_shock": (-1, "mSPY", 100)},
                       {"derivative_asset_shock": (1, "mSPY")}):
            with self.assertRaises(CriterionRunError,
                                   msg=str(kwargs)):
                run_extended_criterion(**kwargs)


def _consistent_books():
    """Minimal internally consistent driver records, 2,160h."""
    symbols = list(SYMBOLS)
    spot = {
        "verdict": {
            "status": "pass", "reasons": ["ok"],
            "observed_hours": 2160, "required_hours": 2160,
            "gaps": [], "max_depeg_stretch_buckets": 1,
            "per_symbol": {s: {
                "observed_hours": 2160,
                "longest_depeg_stretch_buckets": 0,
                "current_stretch_buckets": 0,
                "insurance_draw_total": Fraction(0),
                "insurance_draw_count": 0} for s in symbols},
            "insurance_draw_count": 0,
            "insurance_draw_total": Fraction(0),
            "insurance_draws": []},
        "conservation_ok": True, "swaps_executed": 1,
        "swaps_refused": 0, "halts": 0, "systemic_halts": 0,
        "systemic_halt_events": [], "systemic_halt_lifts": 0,
        "swaps_skipped_systemic_halt": 0, "liquidations": 0,
        "modelled_insurance_draws": [],
        "max_deviation_bps": {s: Fraction(1) for s in symbols},
        "final_btc_cents": 1, "final_asset_cents": {}}
    perp = {"hours": 2160, "liquidations": 0, "reopenings": 0,
            "positions_open": 14, "funding_settlements": 1,
            "funding_clamped": 0,
            "funding_gross_cents": Fraction(0),
            "insurance_draws": [],
            "insurance_draw_total_cents": Fraction(0),
            "haircut_total_cents": Fraction(0),
            "final_btc_cents": 1, "final_asset_cents": {},
            "conservation_ok": True}
    derivative = {"days": 90, "opened": {"f": 10},
                  "settled": {"f": 8}, "contracts_open": 2,
                  "rolls": 0, "cap_hits": 0, "wipeouts": 0,
                  "premiums_cents": Fraction(0),
                  "final_btc_cents": 1, "final_asset_cents": {},
                  "conservation_ok": True}
    return spot, perp, derivative


class TestJudgeDoesNotTrustProducers(unittest.TestCase):
    """2026-12-18 adversarial maintenance regressions.

    Before the fix every mutated record below passed, as did
    a hand-built flat 2,160-hour path with zero liquidations.
    """

    def _judge(self, mutate):
        spot, perp, derivative = _consistent_books()
        mutate(spot, perp, derivative)
        originals = (criterion_run.run_emulated_phase2,
                     criterion_run.run_emulated_perps,
                     criterion_run.run_emulated_derivatives)
        criterion_run.run_emulated_phase2 = lambda **k: spot
        criterion_run.run_emulated_perps = lambda **k: perp
        criterion_run.run_emulated_derivatives = \
            lambda **k: derivative
        try:
            return run_extended_criterion()
        finally:
            (criterion_run.run_emulated_phase2,
             criterion_run.run_emulated_perps,
             criterion_run.run_emulated_derivatives) = originals

    def test_consistent_record_passes_inconsistent_ones_fail(self):
        self.assertEqual(
            self._judge(lambda s, p, d: None)["verdict"]["status"],
            "pass")
        cases = {
            "spot haircut, no draw": lambda s, p, d: s.__setitem__(
                "modelled_insurance_draws",
                [(5, "mSPY", Fraction(0), Fraction(500_000))]),
            "spot pass, 100 hours, gaps, depeg 99":
                lambda s, p, d: (
                    s["verdict"].update(observed_hours=100,
                                        gaps=[3, 4]),
                    s["verdict"]["per_symbol"]["mSPY"].update(
                        longest_depeg_stretch_buckets=99,
                        observed_hours=100)),
            "spot unknown status": lambda s, p, d:
                s["verdict"].update(status="ok"),
            "spot fail, coverage-only reason": lambda s, p, d:
                s["verdict"].update(
                    status="fail",
                    reasons=["coverage gap exploded"]),
            "spot draw total without count": lambda s, p, d:
                s["verdict"].update(
                    insurance_draw_total=Fraction(10)),
            "perp recorded draw totalling zero":
                lambda s, p, d: p.__setitem__(
                    "insurance_draws",
                    [(1, "mSPY", Fraction(0))]),
            "perp negative haircut": lambda s, p, d:
                p.__setitem__("haircut_total_cents",
                              Fraction(-999)),
            "derivative zero contracts": lambda s, p, d:
                d.update(opened={"f": 0}, settled={"f": 0},
                         contracts_open=0),
            "derivative settled>opened, negative open":
                lambda s, p, d: d.update(settled={"f": 15},
                                         contracts_open=-5),
            "conservation string": lambda s, p, d: (
                s.__setitem__("conservation_ok", "yes"),
                p.__setitem__("conservation_ok", "yes"),
                d.__setitem__("conservation_ok", "yes")),
        }
        for name, mutate in cases.items():
            with self.subTest(name=name):
                self.assertEqual(
                    self._judge(mutate)["verdict"]["status"],
                    "fail")

    def test_flat_hand_built_path_cannot_pass(self):
        flat = PricePath(
            20261216, 2160, SYMBOLS,
            tuple([BTC_START_CENTS] * 2161),
            {s: tuple([ASSET_START_CENTS[s]] * 2161)
             for s in SYMBOLS})
        result = run_extended_criterion(hours=2160,
                                        price_path=flat)
        self.assertEqual(result["totals"]["liquidations"], 0)
        self.assertEqual(result["verdict"]["status"],
                         "incomplete")
        self.assertFalse(
            result["price_path"]["verified_generated"])
        self.assertTrue(any("not verifiable" in reason
                            for reason in
                            result["verdict"]["reasons"]))

    def test_injected_path_seed_must_match_run_seed(self):
        with self.assertRaises(CriterionRunError):
            run_extended_criterion(
                hours=48, price_path=generate_price_path(48, 777))


if __name__ == "__main__":
    unittest.main()
