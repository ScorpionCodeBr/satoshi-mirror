#!/usr/bin/env python3
"""Tests for prototype/derivative_run.py (rolling expiry run)."""

import os
import sys
import unittest
from unittest import mock
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

import derivatives  # noqa: E402
from derivative_run import (  # noqa: E402
    MAX_DAYS, DerivativeRunError, run_emulated_derivatives)


class TestLongRun(unittest.TestCase):
    def test_default_90_day_run(self):
        result = run_emulated_derivatives()
        self.assertEqual(result["days"], 90)
        # Per symbol: 7d forwards settle days 7..84 (12), 30d on
        # 30/60/90 (3), 90d on 90 (1); calls/puts settle 30/60/90.
        self.assertEqual(result["settled"],
                         {"forward": 7 * 16, "call": 21, "put": 21})
        # Every settlement before day 90 rolls; the 7d forwards
        # opened on day 84 expire past the horizon and stay open.
        self.assertEqual(result["rolls"], 126)
        self.assertEqual(result["contracts_open"], 7)
        # Seeded path with BTC -20%/-25%: no cap binds, no
        # collateral poster is wiped, conservation exact -- the
        # section 8 no-shortfall claim over a rolling book.
        self.assertEqual(result["cap_hits"], 0)
        self.assertEqual(result["wipeouts"], 0)
        self.assertTrue(result["conservation_ok"])
        # Premiums: 42 option opens (21 calls + 21 puts) at the
        # agreed 2% of US$ 100,000.
        self.assertEqual(result["premiums_cents"],
                         Fraction(42 * 200_000))
        # BTC-float converse, numeric: settled pots were worth
        # less in USD at settlement than at inception (BTC fell
        # over the run), yet every pot split in full.
        self.assertLess(result["settled_pot_settlement_cents"],
                        result["settled_pot_inception_cents"])
        self.assertLess(result["final_btc_cents"], 10_000_000)

    def test_deterministic(self):
        first = run_emulated_derivatives(days=35)
        second = run_emulated_derivatives(days=35)
        self.assertEqual(first, second)
        self.assertEqual(first["settled"]["call"], 7)

    def test_no_roll_at_horizon(self):
        result = run_emulated_derivatives(days=7)
        self.assertEqual(result["settled"]["forward"], 7)
        self.assertEqual(result["rolls"], 0)
        self.assertEqual(result["contracts_open"], 28)
        self.assertTrue(result["conservation_ok"])


class TestFaultInjection(unittest.TestCase):
    def test_asset_gap_through_cap_wipes_shorts_not_fund(self):
        # mSPY +150% on day 7: the 7d forward settles at its 2x
        # cap that day, and the 30d forward and call opened on
        # day 0 settle capped on day 30. Each wipeout is the
        # short/writer's own collateral -- no insurance exists
        # in this book to draw on, and conservation still holds.
        result = run_emulated_derivatives(
            days=30, asset_shock=(7, "mSPY", 15_000))
        self.assertEqual(result["cap_hits"], 3)
        self.assertEqual(result["wipeouts"], 3)
        self.assertTrue(result["conservation_ok"])

    def test_asset_crash_settles_without_cap_or_wipeout(self):
        # mSPY -99.9% on day 7: the long keeps a sliver (fix is
        # still positive), the put writer pays out most of its
        # pot on day 30, nothing is owed beyond any pot.
        result = run_emulated_derivatives(
            days=30, asset_shock=(7, "mSPY", -9_990))
        self.assertEqual(result["cap_hits"], 0)
        self.assertEqual(result["wipeouts"], 0)
        self.assertTrue(result["conservation_ok"])

    def test_btc_crash_only_floats_usd_value(self):
        # BTC -60% on day 1: every pot still splits in full;
        # only the USD value received falls (rolls opened after
        # the crash reprice in qBTC, so the book total falls by
        # less than the crash itself).
        result = run_emulated_derivatives(
            days=30, btc_shock=(1, -6_000))
        self.assertTrue(result["conservation_ok"])
        self.assertLess(result["settled_pot_settlement_cents"],
                        result["settled_pot_inception_cents"] * 3 // 4)


class TestInputRefusal(unittest.TestCase):
    def test_bad_inputs_refused(self):
        for kwargs in ({"days": 0}, {"days": True}, {"seed": "x"},
                       {"btc_shock": (91, -100)},
                       {"btc_shock": (1, -9_999)},
                       {"asset_shock": (1, "mNOPE", 100)},
                       {"asset_shock": (1, "mSPY")},
                       {"asset_shock": (-1, "mSPY", 100)}):
            with self.assertRaises(DerivativeRunError, msg=str(kwargs)):
                run_emulated_derivatives(**kwargs)


class TestEvidenceAudit(unittest.TestCase):
    """Maintenance amendment 2026-12-18: independent ledger,
    shocks that must fire, declared caps."""

    def test_payout_skim_is_caught(self):
        # Original code: 1 qBTC skimmed from each of 49
        # settlements still reported conservation_ok=True,
        # because the engine books the whole pot as outflow
        # whatever the payout dict says.
        real = derivatives.DerivativeEngine.settle

        def skim(self, *args, **kwargs):
            result = real(self, *args, **kwargs)
            result["a_qbtc"] -= 1
            return result

        with mock.patch.object(derivatives.DerivativeEngine,
                               "settle", skim):
            with self.assertRaisesRegex(DerivativeRunError,
                                        "agreed"):
                run_emulated_derivatives(days=30)

    def test_day_zero_and_zero_shocks_refused(self):
        for kwargs in ({"btc_shock": (0, -9_000)},
                       {"asset_shock": (0, "mSPY", 50_000)},
                       {"btc_shock": (42, 0)},
                       {"asset_shock": (30, "mPETR4", 0)},
                       {"days": MAX_DAYS + 1},
                       {"seed": 2 ** 63}):
            with self.assertRaises(DerivativeRunError,
                                   msg=str(kwargs)):
                run_emulated_derivatives(**kwargs)

    def test_record_carries_conservation_amounts(self):
        result = run_emulated_derivatives()
        books = result["conservation"]
        self.assertEqual(books["in_qbtc"],
                         books["held_qbtc"] + books["out_qbtc"])
        self.assertGreater(books["held_qbtc"], 0)
        # Published default numbers unchanged by the audit.
        self.assertEqual(result["final_btc_cents"], 7_396_000)
        self.assertEqual(result["premiums_cents"], 8_400_000)
        self.assertEqual(result["settled_pot_inception_cents"],
                         2_660_000_000)


if __name__ == "__main__":
    unittest.main()
