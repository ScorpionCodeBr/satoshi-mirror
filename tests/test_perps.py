#!/usr/bin/env python3
"""Emulated Phase 3 perpetual tests (WHITEPAPER.md section 8).

Prices are illustrative inputs (BTC US$ 47,500, SPY US$ 680),
not live quotes. Notional US$ 10,000 throughout unless stated.
"""

import unittest
from fractions import Fraction

from prototype.perps import PerpEngine, PerpError

BTC = 4_750_000      # US$ 47,500 in cents
SPY = 68_000         # US$ 680 in cents
VALUE = 1_000_000    # US$ 10,000 notional in cents


def pair(engine, asset_class="A", leverage=2, symbol="mSPY",
         notional=VALUE, asset=SPY):
    long_pid = engine.open("alice", symbol, asset_class, "long",
                           notional, leverage, BTC, asset)
    short_pid = engine.open("bob", symbol, asset_class, "short",
                            notional, leverage, BTC, asset)
    return long_pid, short_pid


class MarginAndCaps(unittest.TestCase):
    def setUp(self):
        self.engine = PerpEngine()

    def test_worked_example_margin_and_level(self):
        pid, _ = pair(self.engine)
        pos = self.engine.positions[pid]
        # Class A 2x: US$ 9,000.00 margin, US$ 7,500.00 level.
        self.assertEqual(pos.margin * BTC, 900_000)
        self.assertEqual(self.engine.liquidation_level_cents(pos),
                         750_000)
        self.engine.conservation_check()

    def test_class_b_and_c_margins(self):
        b = self.engine.open("a", "mX", "B", "long", VALUE, 2, BTC, SPY)
        c = self.engine.open("a", "mY", "C", "long", VALUE, 1, BTC, SPY)
        self.assertEqual(self.engine.positions[b].margin * BTC, 1_050_000)
        self.assertEqual(
            self.engine.liquidation_level_cents(
                self.engine.positions[b]), 850_000)
        self.assertEqual(self.engine.positions[c].margin * BTC, 2_500_000)
        self.engine.conservation_check()

    def test_leverage_above_cap_refused(self):
        for asset_class, leverage in (("A", 3), ("B", 3), ("C", 2),
                                      ("A", 0)):
            with self.assertRaises(PerpError):
                self.engine.open("a", "mSPY", asset_class, "long",
                                 VALUE, leverage, BTC, SPY)
        self.assertEqual(self.engine.positions, {})


class VariationMargin(unittest.TestCase):
    def setUp(self):
        self.engine = PerpEngine()
        self.long_pid, self.short_pid = pair(self.engine)

    def test_price_move_transfers_pnl_between_sides(self):
        # Asset +10%: long gains US$ 1,000, short loses it.
        moved = self.engine.settle("mSPY", BTC, SPY * 11 // 10)
        self.assertEqual(moved, 100_000)
        long_pos = self.engine.positions[self.long_pid]
        short_pos = self.engine.positions[self.short_pid]
        self.assertEqual(long_pos.margin * BTC, 1_000_000)
        self.assertEqual(short_pos.margin * BTC, 800_000)
        self.engine.conservation_check()

    def test_unmatched_interest_creates_no_pnl(self):
        engine = PerpEngine()
        pid = engine.open("alice", "mSPY", "A", "long", VALUE, 2,
                          BTC, SPY)
        moved = engine.settle("mSPY", BTC, SPY * 2)
        self.assertEqual(moved, 0)
        self.assertEqual(engine.positions[pid].margin * BTC, 900_000)
        engine.conservation_check()

    def test_partial_match_settles_only_matched_units(self):
        engine = PerpEngine()
        long_pid = engine.open("a", "mSPY", "A", "long", VALUE, 2,
                               BTC, SPY)
        short_pid = engine.open("b", "mSPY", "A", "short", VALUE // 2,
                                2, BTC, SPY)
        # +10%: matched half settles -- long +US$ 500, short -US$ 500.
        engine.settle("mSPY", BTC, SPY * 11 // 10)
        self.assertEqual(
            engine.positions[long_pid].margin * BTC, 950_000)
        self.assertEqual(
            engine.positions[short_pid].margin * BTC, 400_000)
        engine.conservation_check()

    def test_close_releases_margin_plus_pnl_minus_closing_fee(self):
        self.engine.settle("mSPY", BTC, SPY * 11 // 10)
        paid = self.engine.close(self.long_pid, BTC, SPY * 11 // 10)
        # Margin US$ 10,000 less 0.05% of the US$ 11,000 current
        # notional (US$ 5.50), credited to the class A perp
        # sub-fund on top of the two US$ 5.00 opening fees.
        self.assertEqual(paid * BTC, 999_450)
        self.assertEqual(self.engine.insurance["A"] * BTC, 1_550)
        self.assertTrue(self.engine.positions[self.long_pid].closed)
        self.engine.conservation_check()


class Funding(unittest.TestCase):
    def setUp(self):
        self.engine = PerpEngine()
        self.long_pid, self.short_pid = pair(self.engine)

    def test_premium_longs_pay_shorts(self):
        # Mark 0.50% above oracle: longs pay 0.50% of US$ 10,000.
        result = self.engine.settle_funding(
            "mSPY", BTC, SPY, SPY * 1005 // 1000, hour=8)
        self.assertEqual(result["rate"], Fraction(5, 1000))
        self.assertEqual(result["longs_pay_cents"], 5_000)
        self.assertFalse(result["clamped"])
        self.assertEqual(
            self.engine.positions[self.long_pid].margin * BTC, 895_000)
        self.assertEqual(
            self.engine.positions[self.short_pid].margin * BTC, 905_000)
        self.engine.conservation_check()

    def test_discount_shorts_pay_longs(self):
        result = self.engine.settle_funding(
            "mSPY", BTC, SPY, SPY * 995 // 1000, hour=8)
        self.assertEqual(result["longs_pay_cents"], -5_000)
        self.assertEqual(
            self.engine.positions[self.long_pid].margin * BTC, 905_000)
        self.engine.conservation_check()

    def test_funding_not_due_before_eight_hours(self):
        self.engine.settle_funding("mSPY", BTC, SPY, SPY, hour=8)
        self.assertEqual(self.engine.funding_due_hour("mSPY"), 16)
        with self.assertRaises(PerpError):
            self.engine.settle_funding("mSPY", BTC, SPY, SPY, hour=15)
        self.engine.settle_funding("mSPY", BTC, SPY, SPY, hour=16)
        self.engine.conservation_check()

    def test_manipulated_mark_clamped(self):
        # Mark +50% over oracle settles at the +/-1% clamp, not 50%.
        result = self.engine.settle_funding(
            "mSPY", BTC, SPY, SPY * 3 // 2, hour=8)
        self.assertTrue(result["clamped"])
        self.assertEqual(result["rate"], Fraction(1, 100))
        self.assertEqual(result["longs_pay_cents"], 10_000)
        self.engine.conservation_check()

    def test_funding_on_unmatched_book_moves_nothing(self):
        engine = PerpEngine()
        pid = engine.open("a", "mSPY", "A", "long", VALUE, 2, BTC, SPY)
        result = engine.settle_funding(
            "mSPY", BTC, SPY, SPY * 11 // 10, hour=8)
        self.assertEqual(result["longs_pay_cents"], 0)
        self.assertEqual(engine.positions[pid].margin * BTC, 900_000)
        engine.conservation_check()


class PerpFeeReplenishment(unittest.TestCase):
    def test_opening_fees_credit_class_subfund_not_margin(self):
        engine = PerpEngine()
        long_pid, _ = pair(engine)
        # Two US$ 10,000 opens at 0.05% = US$ 5.00 each, all to
        # the class A perp sub-fund; margin stays US$ 9,000.00.
        self.assertEqual(engine.insurance["A"] * BTC, 1_000)
        self.assertEqual(engine.insurance["B"], 0)
        self.assertEqual(engine.positions[long_pid].margin * BTC,
                         900_000)
        engine.conservation_check()

    def test_closing_fee_capped_by_margin_exit_never_blocked(self):
        engine = PerpEngine()
        pid = engine.open("a", "mSPY", "A", "long", VALUE, 2,
                          BTC, SPY)
        # Set the settled balance to US$ 1.00 directly: the fee
        # due on US$ 10,000 notional is US$ 5.00, only US$ 1.00
        # exists -- paid is zero, US$ 4.00 forgiven, no draw.
        engine.positions[pid].margin = Fraction(100, BTC)
        paid = engine.close(pid, BTC, SPY)
        self.assertEqual(paid, 0)
        close_event = engine.events[-1]
        self.assertEqual(close_event["fee_cents"], 100)
        self.assertEqual(close_event["fee_forgiven_cents"], 400)


class Liquidation(unittest.TestCase):
    def setUp(self):
        self.engine = PerpEngine()
        self.long_pid, self.short_pid = pair(self.engine)

    def test_above_level_refused(self):
        with self.assertRaises(PerpError):
            self.engine.liquidate(self.long_pid, BTC, SPY)

    def test_at_level_inclusive_keeper_bonus_and_remainder(self):
        # Asset -15%: long margin US$ 9,000 - US$ 1,500 = US$ 7,500,
        # exactly the level. Keeper 1% of notional, owner the rest.
        result = self.engine.liquidate(
            self.long_pid, BTC, SPY * 85 // 100)
        self.assertEqual(result["equity_cents"], 750_000)
        self.assertEqual(result["keeper_cents"], 10_000)
        self.assertEqual(result["owner_cents"], 740_000)
        self.assertEqual(result["draw_cents"], 0)
        self.assertTrue(self.engine.positions[self.long_pid].closed)
        self.engine.conservation_check()

    def test_btc_fall_alone_triggers(self):
        # Asset flat, BTC -20%: margin value US$ 7,200 <= US$ 7,500.
        result = self.engine.liquidate(self.long_pid, BTC * 4 // 5, SPY)
        self.assertEqual(result["equity_cents"], 720_000)
        self.assertEqual(result["keeper_cents"], 10_000)
        self.engine.conservation_check()

    def test_top_up_rescues_above_level(self):
        self.engine.settle("mSPY", BTC, SPY * 85 // 100)
        self.engine.top_up(self.long_pid, Fraction(100_000, BTC))
        with self.assertRaises(PerpError):
            self.engine.liquidate(self.long_pid, BTC, SPY * 85 // 100)
        self.engine.conservation_check()

    def test_gap_draws_class_subfund_and_haircuts_winners(self):
        # Seed class A with US$ 300 of insurance; class B untouched
        # by the draw. Class A also holds the two US$ 5.00 opening
        # fees, so US$ 310.00 is available to draw.
        self.engine.seed_insurance("A", Fraction(30_000, BTC))
        self.engine.seed_insurance("B", Fraction(30_000, BTC))
        # Asset -95% in one gap: long margin 9,000 - 9,500 = -500.
        result = self.engine.liquidate(self.long_pid, BTC, SPY // 20)
        self.assertEqual(result["equity_cents"], -50_000)
        self.assertEqual(result["keeper_cents"], 0)
        self.assertEqual(result["draw_cents"], 31_000)
        self.assertEqual(result["haircut_cents"], 19_000)
        self.assertEqual(self.engine.insurance["A"], 0)
        self.assertEqual(self.engine.insurance["B"] * BTC, 30_000)
        # Short was credited 9,000 + 9,500, then haircut US$ 190.
        short_pos = self.engine.positions[self.short_pid]
        self.assertEqual(short_pos.margin * BTC, 1_831_000)
        self.engine.conservation_check()

    def test_negative_margin_cannot_close_voluntarily(self):
        self.engine.settle("mSPY", BTC, SPY // 20)
        with self.assertRaises(PerpError):
            self.engine.close(self.long_pid, BTC, SPY // 20)
        self.engine.conservation_check()


if __name__ == "__main__":
    unittest.main()
