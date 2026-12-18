#!/usr/bin/env python3
"""Tests for prototype/perp_run.py (long perp funding run)."""

import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

from perp_run import PerpRunError, run_emulated_perps  # noqa: E402


class TestLongRun(unittest.TestCase):
    def test_default_90_day_run(self):
        result = run_emulated_perps()
        self.assertEqual(result["hours"], 2160)
        # Funding every 8 hours per symbol: hours 8..2152.
        self.assertEqual(result["funding_settlements"], 7 * 269)
        # Only the two scheduled manipulated-mark prints clamp.
        self.assertEqual(result["funding_clamped"], 2)
        self.assertEqual(result["max_funding_rate"], Fraction(1, 100))
        # Scheduled BTC crashes liquidate passive owners; every
        # liquidated side is replaced, book ends fully matched.
        self.assertGreater(result["liquidations"], 0)
        self.assertEqual(result["reopenings"], result["liquidations"])
        self.assertEqual(result["positions_open"], 14)
        # No gap through zero margin on the seeded path: the
        # per-class sub-funds are untouched.
        self.assertEqual(result["insurance_draws"], [])
        self.assertEqual(result["insurance_draw_total_cents"], 0)
        self.assertEqual(result["haircut_total_cents"], 0)
        self.assertGreater(result["funding_gross_cents"], 0)
        self.assertTrue(result["conservation_ok"])

    def test_deterministic(self):
        first = run_emulated_perps(hours=96)
        second = run_emulated_perps(hours=96)
        self.assertEqual(first, second)
        self.assertEqual(first["funding_settlements"], 7 * 11)

    def test_no_funding_before_first_interval(self):
        result = run_emulated_perps(hours=8)
        self.assertEqual(result["funding_settlements"], 0)
        self.assertEqual(result["positions_open"], 14)


class TestFaultInjection(unittest.TestCase):
    def test_btc_gap_liquidates_every_side_without_draw(self):
        # -30% BTC: every margin value falls below its level
        # (A 90k -> 63k < 75k; C 250k -> 175k < 200k), but
        # margins stay positive, so keepers/owners split the
        # remainder and insurance is never touched.
        result = run_emulated_perps(hours=48, btc_shock=(10, -3_000))
        self.assertEqual(result["liquidations"], 14)
        self.assertEqual(result["reopenings"], 14)
        self.assertEqual(result["positions_open"], 14)
        self.assertEqual(result["insurance_draws"], [])
        self.assertTrue(result["conservation_ok"])

    def test_asset_gap_draws_class_subfund_then_haircut(self):
        # mSPY +150% in one bucket: the short's matched PnL
        # loss (~US$ 150k) exceeds its US$ 90k margin; the
        # class A sub-fund (5% of 4 x US$ 100k = US$ 20k at
        # seed, valued at the shocked BTC price) pays first,
        # the residual haircuts the winning long. Other
        # classes keep seed plus opening fees.
        result = run_emulated_perps(
            hours=48, asset_shock=(10, "mSPY", 15_000))
        self.assertEqual(len(result["insurance_draws"]), 1)
        hour, symbol, asset_class, draw, haircut = \
            result["insurance_draws"][0]
        self.assertEqual((hour, symbol, asset_class),
                         (10, "mSPY", "A"))
        self.assertGreater(draw, 0)
        self.assertGreater(haircut, 0)
        # A was drawn to zero, then the replacement opening fee
        # (0.05% of US$ 100,000) starts refilling it -- the
        # replenishment stream, visible in the run. C keeps seed
        # plus opening fees: 0.05 + 2 x US$ 50 at US$ 100,000 BTC
        # = 0.051. B seed 0.10 + 4 opens x US$ 50 = 0.102 before
        # overflow sweeps: while only the first B pair is matched
        # (US$ 100,000, ceiling US$ 7,500 against a US$ 10,000
        # seed) the fee credits sweep, capped at credited fees --
        # US$ 100 when that pair completes, US$ 50 on the third
        # B open, nothing once both pairs match (ceiling
        # US$ 15,000) -- so B keeps 0.102 - US$ 150/100,000
        # = 0.1005 and the seeded principal is never swept.
        self.assertGreater(result["insurance_qbtc"]["A"], 0)
        self.assertEqual(result["insurance_qbtc"]["B"],
                         Fraction(201, 2000))
        self.assertEqual(result["insurance_qbtc"]["C"],
                         Fraction(51, 1000))
        self.assertEqual(result["positions_open"], 14)
        self.assertTrue(result["conservation_ok"])


class TestInputRefusal(unittest.TestCase):
    def test_invalid_inputs_refused(self):
        for kwargs in ({"hours": 0}, {"hours": True},
                       {"seed": "x"},
                       {"btc_shock": (48, -3_000), "hours": 48},
                       {"btc_shock": (1, -10_000)},
                       {"asset_shock": (1, "mNOPE", 100)},
                       {"asset_shock": (1, "mSPY")},
                       {"btc_shock": "soon"}):
            with self.assertRaises(PerpRunError, msg=str(kwargs)):
                run_emulated_perps(**kwargs)


class TestAdlLiquidationsCounted(unittest.TestCase):
    def test_insolvent_counterparty_draw_and_reopening_counted(self):
        # BTC -90% plus mSPY +20% at hour 1: the mSPY long is
        # liquidatable and its liquidation resolves the negative
        # short first (ADL), which carries the insurance draw.
        # Old driver read only direct returns: 13 liquidations,
        # no draws, 13 positions open (short never replaced).
        result = run_emulated_perps(hours=4, btc_shock=(1, -9000),
                                    asset_shock=(1, "mSPY", 2000))
        self.assertEqual(result["liquidations"], 14)
        self.assertEqual(result["reopenings"], 14)
        self.assertEqual(result["positions_open"], 14)
        self.assertGreater(result["insurance_draw_total_cents"], 0)
        self.assertTrue([d for d in result["insurance_draws"]
                         if d[1] == "mSPY"])
        self.assertTrue(result["conservation_ok"])


if __name__ == "__main__":
    unittest.main()
