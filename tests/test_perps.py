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

def lift_breaker(book, symbol="mSPY"):
    """Two consecutive clean rounds lift a latched halt."""
    book.report_oracle_round(symbol, 99, True)
    book.report_oracle_round(symbol, 99, True)


def lift_btc_breaker(book):
    """Two consecutive clean BTC rounds lift the systemic halt."""
    book.report_btc_oracle_round(99, True)
    book.report_btc_oracle_round(99, True)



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


class PerpOverflowSweep(unittest.TestCase):
    # Hand-computed throughout: a matched US$ 10,000 pair is
    # US$ 10,000 of matched open notional counted once, so the
    # 7.5% ceiling is US$ 750.00 = 75,000 cents. Each US$ 10,000
    # open/close fee is US$ 5.00 = 500 cents.

    def test_fee_pushing_over_ceiling_sweeps_exact_excess(self):
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(74_600, BTC))
        # Long opens unmatched: fee credited (fund US$ 751.00)
        # but matched notional is zero, so nothing sweeps yet.
        engine.open("alice", "mSPY", "A", "long", VALUE, 2, BTC, SPY)
        self.assertEqual(engine.insurance["A"] * BTC, 75_100)
        self.assertEqual(engine.treasury, 0)
        # Short matches it: fund US$ 756.00 against the US$ 750.00
        # ceiling sweeps exactly US$ 6.00 to the treasury.
        engine.open("bob", "mSPY", "A", "short", VALUE, 2, BTC, SPY)
        self.assertEqual(engine.insurance["A"] * BTC, 75_000)
        self.assertEqual(engine.treasury * BTC, 600)
        self.assertEqual(engine.events[-1]["overflow_swept_cents"],
                         600)
        engine.conservation_check()

    def test_at_and_below_ceiling_sweeps_zero(self):
        # Seed US$ 740.00 + two US$ 5.00 opening fees lands exactly
        # on the US$ 750.00 ceiling: nothing sweeps.
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(74_000, BTC))
        pair(engine)
        self.assertEqual(engine.insurance["A"] * BTC, 75_000)
        self.assertEqual(engine.treasury, 0)
        # Seed US$ 700.00 + US$ 10.00 of fees is below it: same.
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(70_000, BTC))
        pair(engine)
        self.assertEqual(engine.insurance["A"] * BTC, 71_000)
        self.assertEqual(engine.treasury, 0)
        engine.conservation_check()

    def test_other_class_untouched_by_sweep(self):
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(74_600, BTC))
        engine.seed_insurance("B", Fraction(500_000, BTC))
        pair(engine)
        # Only class A's US$ 6.00 excess moved; class B's
        # US$ 5,000.00 sub-fund is exactly as seeded.
        self.assertEqual(engine.treasury * BTC, 600)
        self.assertEqual(engine.insurance["B"] * BTC, 500_000)
        self.assertEqual(engine.insurance["C"], 0)
        engine.conservation_check()

    def test_matched_interest_counted_once(self):
        # Long US$ 10,000 against short US$ 5,000: matched
        # notional is US$ 5,000, ceiling US$ 375.00. Seed
        # US$ 370.00 + US$ 5.00 + US$ 2.50 of opening fees is
        # US$ 377.50, so exactly US$ 2.50 sweeps. Counting both
        # sides (US$ 15,000, ceiling US$ 1,125.00) would sweep 0.
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(37_000, BTC))
        engine.open("alice", "mSPY", "A", "long", VALUE, 2, BTC, SPY)
        engine.open("bob", "mSPY", "A", "short", VALUE // 2, 2,
                    BTC, SPY)
        self.assertEqual(engine.matched_open_notional_cents("A"),
                         500_000)
        self.assertEqual(engine.insurance["A"] * BTC, 37_500)
        self.assertEqual(engine.treasury * BTC, 250)
        engine.conservation_check()

    def test_close_fee_sweeps_and_conserves_every_cent(self):
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(74_600, BTC))
        long_pid, short_pid = pair(engine)
        # After the opens: sub-fund US$ 750.00, treasury US$ 6.00.
        # Closing the long credits its US$ 5.00 fee (US$ 755.00)
        # and sweeps US$ 5.00 against the still-matched ceiling;
        # the owner is paid US$ 9,000.00 margin less the fee.
        paid = engine.close(long_pid, BTC, SPY)
        self.assertEqual(paid * BTC, 899_500)
        self.assertEqual(engine.insurance["A"] * BTC, 75_000)
        self.assertEqual(engine.treasury * BTC, 1_100)
        self.assertEqual(engine.events[-1]["overflow_swept_cents"],
                         500)
        # Every cent accounted: inflow was US$ 746.00 seed +
        # US$ 18,000.00 margins + US$ 10.00 opening fees on top =
        # US$ 18,756.00; held/paid is sub-fund 750.00 + treasury
        # 11.00 + payout 8,995.00 + short margin 9,000.00.
        held_cents = ((engine.insurance["A"] + engine.treasury)
                      * BTC + paid * BTC
                      + engine.positions[short_pid].margin * BTC)
        self.assertEqual(held_cents, 1_875_600)
        engine.conservation_check()

    def test_sweep_never_takes_seeded_principal(self):
        # Seed US$ 5,000.00 for a class whose first matched pair
        # is US$ 10,000 (ceiling US$ 750.00): the excess over the
        # ceiling is US$ 4,260.00 after both opening fees, but
        # only the US$ 10.00 of credited fees sweeps -- seed
        # posted for symbols not yet open is not fee income.
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(500_000, BTC))
        long_pid, _ = pair(engine)
        self.assertEqual(engine.insurance["A"] * BTC, 500_000)
        self.assertEqual(engine.treasury * BTC, 1_000)
        # The closing fee likewise sweeps only itself.
        engine.close(long_pid, BTC, SPY)
        self.assertEqual(engine.insurance["A"] * BTC, 500_000)
        self.assertEqual(engine.treasury * BTC, 1_500)
        engine.conservation_check()

    def test_zero_matched_notional_sweeps_nothing(self):
        # A dormant/unmatched book keeps its whole sub-fund: the
        # zero ceiling must not strip cover before reopening.
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(500_000, BTC))
        pid = engine.open("alice", "mSPY", "A", "long", VALUE, 2,
                          BTC, SPY)
        self.assertEqual(engine.insurance["A"] * BTC, 500_500)
        self.assertEqual(engine.treasury, 0)
        paid = engine.close(pid, BTC, SPY)
        self.assertEqual(paid * BTC, 899_500)
        self.assertEqual(engine.insurance["A"] * BTC, 501_000)
        self.assertEqual(engine.treasury, 0)
        engine.conservation_check()


class PerpWindDown(unittest.TestCase):
    # Tribunal 2026-12-16 (DECISIONS.md section 5): 4,320 dormant
    # hours, fee layer only, seeded principal never swept.
    # Hand-computed: seed US$ 5,000.00; each US$ 10,000 open/close
    # fee US$ 5.00; matched ceiling US$ 750.00.

    def test_fee_layer_sweeps_after_4320_dormant_hours_seed_stays(self):
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(500_000, BTC),
                              seeder="seeder-1", hour=0)
        long_pid, short_pid = pair(engine)
        # Opening fees (US$ 10.00) already swept as overflow.
        self.assertEqual(engine.treasury * BTC, 1_000)
        engine.close(long_pid, BTC, SPY, hour=10)
        engine.close(short_pid, BTC, SPY, hour=10)
        # First closing fee swept against the matched ceiling;
        # the second, unmatched, is the remaining fee layer.
        self.assertEqual(engine.insurance["A"] * BTC, 500_500)
        self.assertEqual(engine.treasury * BTC, 1_500)
        with self.assertRaises(PerpError):
            engine.wind_down("A", 10 + 4_319)
        swept = engine.wind_down("A", 10 + 4_320)
        self.assertEqual(swept * BTC, 500)
        # Seed intact: reopening keeps its 5%-of-US$100k seeding.
        self.assertEqual(engine.insurance["A"] * BTC, 500_000)
        self.assertEqual(engine.treasury * BTC, 2_000)
        self.assertEqual(engine.wind_down("A", 10 + 4_320), 0)
        self.assertEqual(engine.seed_ledger,
                         [("A", "seeder-1", Fraction(500_000, BTC), 0)])
        engine.conservation_check()

    def test_live_never_opened_and_reopened_classes_refuse(self):
        engine = PerpEngine()
        engine.seed_insurance("B", Fraction(500_000, BTC))
        with self.assertRaises(PerpError):
            engine.wind_down("B", 100_000)  # never opened
        long_pid, short_pid = pair(engine)
        with self.assertRaises(PerpError):
            engine.wind_down("A", 100_000)  # still live
        engine.close(long_pid, BTC, SPY, hour=10)
        engine.close(short_pid, BTC, SPY, hour=10)
        pid = engine.open("alice", "mSPY", "A", "long", VALUE, 2,
                          BTC, SPY, hour=4_000)
        engine.close(pid, BTC, SPY, hour=4_001)
        # Dormancy restarted at the second emptying.
        with self.assertRaises(PerpError):
            engine.wind_down("A", 10 + 4_320)
        with self.assertRaises(PerpError):
            engine.wind_down("A", True)
        engine.conservation_check()

    def test_draw_consumes_fee_layer_before_principal(self):
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(30_000, BTC))
        long_pid, short_pid = pair(engine)
        # Sub-fund US$ 310.00 (seed + two opening fees, below the
        # US$ 750 ceiling, nothing swept); the -95% gap draws it
        # all, consuming the US$ 10.00 fee layer first.
        result = engine.liquidate(long_pid, BTC, SPY // 20, hour=5)
        self.assertEqual(result["draw_cents"], 31_000)
        self.assertEqual(engine.insurance["A"], 0)
        # Short closes at the gapped price: current notional
        # US$ 500.00, closing fee US$ 0.25 -- the only fee layer
        # left, so wind-down sweeps exactly that, never the
        # US$ 10.25 a fees-minus-sweeps formula would claim.
        engine.close(short_pid, BTC, SPY // 20, hour=6)
        swept = engine.wind_down("A", 6 + 4_320)
        self.assertEqual(swept * BTC, 25)
        self.assertEqual(engine.insurance["A"], 0)
        engine.conservation_check()


class PerpClassClosure(unittest.TestCase):
    # Tribunal 2026-12-16 (DECISIONS.md section 5): formal
    # closure is the only act that moves seeded principal --
    # same 4,320-hour dormancy proof as wind-down, fee layer to
    # treasury, principal pro-rata to recorded seeders, legacy
    # unrecorded share stays locked, closure terminal.
    # Hand-computed literals, US$ cents via BTC.

    def test_principal_returns_pro_rata_and_class_is_terminal(self):
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(300_000, BTC),
                              seeder="seeder-1", hour=0)
        engine.seed_insurance("A", Fraction(200_000, BTC),
                              seeder="seeder-2", hour=0)
        engine.seed_insurance("B", Fraction(100_000, BTC),
                              seeder="seeder-b", hour=0)
        long_pid, short_pid = pair(engine)
        engine.close(long_pid, BTC, SPY, hour=10)
        engine.close(short_pid, BTC, SPY, hour=10)
        # As in the wind-down test: US$ 5,005.00 standing, of
        # which US$ 5.00 is the unconsumed fee layer.
        self.assertEqual(engine.insurance["A"] * BTC, 500_500)
        result = engine.close_class("A", 10 + 4_320)
        self.assertEqual(result["fee_swept_qbtc"] * BTC, 500)
        self.assertEqual(result["payouts"]["seeder-1"] * BTC, 300_000)
        self.assertEqual(result["payouts"]["seeder-2"] * BTC, 200_000)
        self.assertNotIn("seeder-b", result["payouts"])
        self.assertEqual(result["locked_qbtc"], 0)
        self.assertEqual(engine.insurance["A"], 0)
        self.assertEqual(engine.insurance["B"] * BTC, 100_000)
        self.assertEqual(engine.treasury * BTC, 2_000)
        # Idempotent: a second closure pays nothing again.
        again = engine.close_class("A", 10 + 4_320)
        self.assertTrue(again["already_closed"])
        self.assertEqual(again["payouts"], {})
        # Terminal: no reopening, no fresh seed into a dead class.
        with self.assertRaises(PerpError):
            engine.open("alice", "mSPY", "A", "long", VALUE, 2,
                        BTC, SPY, hour=10 + 4_320)
        with self.assertRaises(PerpError):
            engine.seed_insurance("A", Fraction(1, BTC),
                                  seeder="late", hour=10 + 4_320)
        engine.conservation_check()

    def test_draw_loss_shared_pro_rata_legacy_share_locked(self):
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(30_000, BTC),
                              seeder="seeder-1", hour=0)
        engine.seed_insurance("A", Fraction(10_000, BTC))  # legacy
        long_pid, short_pid = pair(engine)
        # Asset -92%: long margin US$ 9,000 - US$ 9,200 = -US$ 200;
        # the draw takes US$ 10.00 of fees then US$ 190.00 of the
        # US$ 400.00 principal, leaving US$ 210.00 of principal.
        result = engine.liquidate(long_pid, BTC, SPY * 8 // 100,
                                  hour=5)
        self.assertEqual(result["draw_cents"], 20_000)
        self.assertEqual(result["haircut_cents"], 0)
        # Short closes at the gapped price: notional US$ 800.00,
        # closing fee US$ 0.40 -- the only fee layer left.
        engine.close(short_pid, BTC, SPY * 8 // 100, hour=6)
        closure = engine.close_class("A", 6 + 4_320)
        self.assertEqual(closure["fee_swept_qbtc"] * BTC, 40)
        # Recorded seed is 3/4 of the US$ 400.00 posted, so the
        # seeder bears 3/4 of the loss: 210.00 x 3/4 = US$ 157.50.
        self.assertEqual(closure["payouts"]["seeder-1"] * BTC, 15_750)
        # The legacy quarter has no owner and stays locked --
        # never swept to the treasury.
        self.assertEqual(closure["locked_qbtc"] * BTC, 5_250)
        self.assertEqual(engine.insurance["A"] * BTC, 5_250)
        engine.conservation_check()

    def test_live_never_opened_and_too_early_refuse(self):
        engine = PerpEngine()
        engine.seed_insurance("B", Fraction(500_000, BTC),
                              seeder="seeder-b", hour=0)
        with self.assertRaises(PerpError):
            engine.close_class("B", 100_000)  # never opened
        long_pid, short_pid = pair(engine)
        with self.assertRaises(PerpError):
            engine.close_class("A", 100_000)  # still live
        engine.close(long_pid, BTC, SPY, hour=10)
        engine.close(short_pid, BTC, SPY, hour=10)
        with self.assertRaises(PerpError):
            engine.close_class("A", 10 + 4_319)  # one hour early
        # Refusals moved nothing.
        self.assertEqual(engine.insurance["B"] * BTC, 500_000)
        engine.conservation_check()


class WhitespaceIdentities(unittest.TestCase):
    """Amendment 14: a padded name was a second identity.

    The symbol-class pin, the settlement book and the seed
    ledger are keyed on the raw string, so "mSPY " opened in
    class C while "mSPY" stood pinned to class A (margin
    US$ 25,000.00 booked under the wrong class), "alice "
    posed as a party distinct from "alice", and a closure
    would have split one seeder's payout between "seeder-1"
    and "seeder-1 ". Names must be non-blank with no
    surrounding whitespace, as in the derivatives book
    (amendment 11).
    """

    def test_padded_symbol_cannot_escape_the_pin(self):
        engine = PerpEngine()
        pair(engine)  # pins mSPY to class A
        for padded in ("mSPY ", " mSPY", "mSPY\n", "mSPY\t"):
            with self.assertRaises(PerpError):
                engine.open("alice", padded, "C", "long", VALUE,
                            1, BTC, SPY)
        self.assertEqual(len(engine.positions), 2)
        engine.conservation_check()

    def test_padded_and_blank_names_refused_everywhere(self):
        engine = PerpEngine()
        for bad in ("alice ", " alice", " ", ""):
            with self.assertRaises(PerpError):
                engine.open(bad, "mSPY", "A", "long", VALUE, 2,
                            BTC, SPY)
            with self.assertRaises(PerpError):
                engine.seed_insurance(
                    "A", Fraction(1, BTC), seeder=bad, hour=0)
        for bad in (7, ["alice"]):
            with self.assertRaises(PerpError):
                engine.seed_insurance(
                    "A", Fraction(1, BTC), seeder=bad, hour=0)
        with self.assertRaises(PerpError):
            engine.open(None, "mSPY", "A", "long", VALUE, 2,
                        BTC, SPY)
        self.assertEqual(engine.positions, {})
        self.assertEqual(engine.seed_ledger, [])
        engine.conservation_check()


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


EVIDENCE = "b" * 64


class EmergencyClosure(unittest.TestCase):
    # Tribunal 2026-12-16 (DECISIONS.md section 5): 9-of-11 +
    # qualifying trigger + evidence hash; opens/seed/funding
    # halt in scope, exits never halt, sweep freezes class-wide,
    # empty settlement book closes immediately.

    def test_class_wide_settlement_and_immediate_closure(self):
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(300_000, BTC),
                              seeder="seeder-1", hour=0)
        engine.seed_insurance("A", Fraction(200_000, BTC),
                              seeder="seeder-2", hour=0)
        long_pid, short_pid = pair(engine)
        # Opening fees swept as overflow, as in PerpWindDown.
        self.assertEqual(engine.insurance["A"] * BTC, 500_000)
        self.assertEqual(engine.treasury * BTC, 1_000)
        # 8-of-11 does not declare and mutates nothing.
        out = engine.declare_emergency_closure(
            "A", "oracle_dead", 8, EVIDENCE, hour=1)
        self.assertFalse(out["declared"])
        out = engine.declare_emergency_closure(
            "A", "oracle_dead", 9, EVIDENCE, hour=2)
        self.assertTrue(out["declared"])
        with self.assertRaises(PerpError):
            engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                        BTC, SPY, hour=3)
        with self.assertRaises(PerpError):
            engine.seed_insurance("A", Fraction(1, BTC),
                                  seeder="late", hour=3)
        with self.assertRaises(PerpError):
            engine.settle_funding("mSPY", BTC, SPY, SPY, hour=8)
        # Still live: no closure until the book empties.
        with self.assertRaises(PerpError):
            engine.close_class("A", 9)
        # Exits never halt. Closing fees (500 + 500) stay in the
        # sub-fund: the overflow sweep is frozen during runoff,
        # where PerpWindDown swept the first 500.
        engine.close(long_pid, BTC, SPY, hour=10)
        engine.close(short_pid, BTC, SPY, hour=10)
        self.assertEqual(engine.insurance["A"] * BTC, 501_000)
        self.assertEqual(engine.treasury * BTC, 1_000)
        # Empty at hour 10: immediate closure at hour 11.
        result = engine.close_class("A", 11)
        self.assertTrue(result["emergency"])
        self.assertEqual(result["fee_swept_qbtc"] * BTC, 1_000)
        self.assertEqual(result["payouts"]["seeder-1"] * BTC,
                         300_000)
        self.assertEqual(result["payouts"]["seeder-2"] * BTC,
                         200_000)
        self.assertEqual(engine.insurance["A"], 0)
        self.assertEqual(engine.treasury * BTC, 2_000)
        engine.conservation_check()

    def test_symbol_scope_halts_only_that_symbol(self):
        engine = PerpEngine()
        spy_long, _ = pair(engine, symbol="mSPY")
        pair(engine, symbol="mAAPL")
        out = engine.declare_emergency_closure(
            "A", "asset_delisted", 10, EVIDENCE, symbol="mSPY",
            hour=1)
        self.assertTrue(out["declared"])
        with self.assertRaises(PerpError):
            engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                        BTC, SPY, hour=2)
        with self.assertRaises(PerpError):
            engine.settle_funding("mSPY", BTC, SPY, SPY, hour=8)
        # Tier-mate opens and funds (mark = oracle: rate zero);
        # the dead symbol's exit never halts.
        engine.open("carol", "mAAPL", "A", "long", VALUE, 2,
                    BTC, SPY, hour=2)
        funding = engine.settle_funding("mAAPL", BTC, SPY, SPY,
                                        hour=8)
        self.assertEqual(funding["longs_pay_cents"], 0)
        engine.close(spy_long, BTC, SPY, hour=9)
        engine.conservation_check()


class DustTailReserve(unittest.TestCase):
    """DECISIONS.md section 5: after 4,320 settlement hours a
    dust tail (aggregate gross notional <= US$ 1,000) closes
    retaining 100% of the notional; exits never halt."""

    def test_dust_closure_retains_reserve_then_releases(self):
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(300_000, BTC),
                              seeder="seeder-1", hour=0)
        engine.seed_insurance("A", Fraction(200_000, BTC),
                              seeder="seeder-2", hour=0)
        # US$ 400 a side: gross dust notional US$ 800. Opening
        # fees (20 + 20 cents) sweep as overflow, sub-fund
        # stands at the 500,000-cent seed.
        long_pid, short_pid = pair(engine, notional=40_000)
        self.assertEqual(engine.insurance["A"] * BTC, 500_000)
        engine.declare_emergency_closure(
            "A", "oracle_dead", 9, EVIDENCE, hour=10)
        with self.assertRaises(PerpError):
            engine.close_class("A", 10 + 4_319, btc_usd_cents=BTC)
        with self.assertRaises(PerpError):
            engine.close_class("A", 10 + 4_320)  # no BTC price
        result = engine.close_class("A", 10 + 4_320,
                                    btc_usd_cents=BTC)
        self.assertTrue(result["dust_tail"])
        self.assertEqual(result["dust_notional_cents"], 80_000)
        # 100% of the US$ 800 gross notional stays; principal
        # above it (420,000) returns 60/40 by recorded seed.
        self.assertEqual(result["dust_reserve_qbtc"] * BTC, 80_000)
        self.assertEqual(result["fee_swept_qbtc"], 0)
        self.assertEqual(result["payouts"]["seeder-1"] * BTC,
                         252_000)
        self.assertEqual(result["payouts"]["seeder-2"] * BTC,
                         168_000)
        self.assertEqual(engine.insurance["A"] * BTC, 80_000)
        # Dust exits never halt; closing fees (20 + 20) join the
        # reserve instead of sweeping.
        engine.close(long_pid, BTC, SPY, hour=5_000)
        engine.close(short_pid, BTC, SPY, hour=5_000)
        self.assertEqual(engine.insurance["A"] * BTC, 80_040)
        # Book empty: unspent reserve releases -- fee layer 40
        # to the treasury, principal 80,000 pro-rata 60/40.
        release = engine.close_class("A", 5_001)
        self.assertTrue(release["already_closed"])
        self.assertEqual(release["fee_swept_qbtc"] * BTC, 40)
        self.assertEqual(release["payouts"]["seeder-1"] * BTC,
                         48_000)
        self.assertEqual(release["payouts"]["seeder-2"] * BTC,
                         32_000)
        self.assertEqual(engine.insurance["A"], 0)
        self.assertEqual(engine.treasury * BTC, 80)
        again = engine.close_class("A", 5_002)
        self.assertEqual(again["fee_swept_qbtc"], 0)
        self.assertEqual(again["payouts"], {})
        engine.conservation_check()

    def test_above_cap_tail_never_dust_closes(self):
        engine = PerpEngine()
        pair(engine)  # US$ 10,000 a side, gross US$ 20,000
        engine.declare_emergency_closure(
            "A", "asset_delisted", 11, EVIDENCE, hour=0)
        with self.assertRaises(PerpError):
            engine.close_class("A", 4_320, btc_usd_cents=BTC)
        engine.conservation_check()


class OracleStalenessFallback(unittest.TestCase):
    """90-day dead oracle: opens/funding stop, exits open, print lifts."""

    def test_staleness_scopes_to_symbol_funding_and_lift(self):
        engine = PerpEngine()
        long_pid, short_pid = pair(engine)
        engine.record_oracle_print("A", "mSPY", hour=0)
        self.assertFalse(engine.declare_oracle_staleness_settlement(
            "A", "mSPY", hour=2_159)["declared"])
        out = engine.declare_oracle_staleness_settlement(
            "A", "mSPY", hour=2_160)
        self.assertTrue(out["declared"])
        with self.assertRaises(PerpError):
            engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                        BTC, SPY, hour=2_161)
        engine.open("carol", "mAAPL", "A", "long", VALUE, 2,
                    BTC, SPY, hour=2_161)
        with self.assertRaises(PerpError):
            engine.settle_funding("mSPY", BTC, SPY, SPY, hour=2_168)
        # Exits never halt.
        engine.top_up(long_pid, Fraction(1, 100))
        engine.close(long_pid, BTC, SPY, hour=2_169)
        engine.close(short_pid, BTC, SPY, hour=2_169)
        # Fresh verified print lifts; symbol opens again.
        out = engine.record_oracle_print("A", "mSPY", hour=2_170)
        self.assertTrue(out["staleness_settlement_lifted"])
        engine.open("dave", "mSPY", "A", "long", VALUE, 2,
                    BTC, SPY, hour=2_171)
        engine.conservation_check()


if __name__ == "__main__":
    unittest.main()


class ReversibleAssetHalt(unittest.TestCase):
    """Stage-one 7-of-11 symbol halt: opens/funding stop, exits open."""

    def test_halt_scopes_to_symbol_funding_and_expiry(self):
        engine = PerpEngine()
        long_pid, short_pid = pair(engine)
        out = engine.declare_asset_halt(
            "A", "mSPY", "oracle_dead", 7, "a" * 64, hour=0)
        self.assertTrue(out["declared"])
        self.assertEqual(out["until_hour"], 72)
        with self.assertRaises(PerpError):
            engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                        BTC, SPY, hour=1)
        # Tier-mate opens; funding on the halted symbol stops so
        # a stale premium cannot bleed margin.
        engine.open("carol", "mAAPL", "A", "long", VALUE, 2,
                    BTC, SPY, hour=1)
        with self.assertRaises(PerpError):
            engine.settle_funding("mSPY", BTC, SPY, SPY, hour=8)
        # Exits never halt: top-up and close during the halt.
        engine.top_up(long_pid, Fraction(1, 100))
        engine.close(long_pid, BTC, SPY, hour=9)
        engine.close(short_pid, BTC, SPY, hour=9)
        # After automatic expiry the symbol opens again.
        engine.open("dave", "mSPY", "A", "long", VALUE, 2,
                    BTC, SPY, hour=72)
        engine.conservation_check()


class OpenInterestCapSeedingGate(unittest.TestCase):
    """DECISIONS.md section 5: perp mirror of the spot cap gate.

    Hand-computed literals: VALUE is US$ 10,000 (1,000,000 cents)
    of notional; a matched pair counts once, so VALUE of matched
    interest. Seeding the perp sub-fund with qBTC worth
    US$ 510.00 at BTC (510_00/BTC) seeds a cap of US$ 10,200.00
    (1,020,000 cents) at 5%, and not one cent more.
    """

    def test_matched_up_to_cap_exactly_then_refused_unchanged(self):
        engine = PerpEngine(oi_caps_cents={"A": VALUE})
        pair(engine)  # matched interest exactly at the cap
        events = len(engine.events)
        # One more cent of short would match the spare long cent
        # only if a spare existed; here a fresh pair's long is
        # unmatched (allowed), its matching short is refused.
        engine.open("carol", "mSPY", "A", "long", 1, 2, BTC, SPY)
        with self.assertRaises(PerpError):
            engine.open("dave", "mSPY", "A", "short", 1, 2, BTC, SPY)
        self.assertEqual(len(engine.positions), 3)
        # Carol's open settles the book, then opens: +2 events;
        # Dave's refused open adds none.
        self.assertEqual(len(engine.events), events + 2)
        # A cap on class A does not bind class B.
        pair(engine, asset_class="B", symbol="mMXRF11")
        engine.conservation_check()

    def test_unmatched_interest_alone_never_breaches_cap(self):
        engine = PerpEngine(oi_caps_cents={"A": VALUE})
        # Ten times the cap on one side: matched interest is zero.
        engine.open("alice", "mSPY", "A", "long", VALUE * 10, 2,
                    BTC, SPY)
        self.assertEqual(engine.matched_open_notional_cents("A"), 0)
        # The matching short is judged: VALUE exactly fits.
        engine.open("bob", "mSPY", "A", "short", VALUE, 2, BTC, SPY)
        self.assertEqual(engine.matched_open_notional_cents("A"),
                         VALUE)
        with self.assertRaises(PerpError):
            engine.open("carol", "mSPY", "A", "short", 1, 2, BTC, SPY)
        engine.conservation_check()

    def test_raise_requires_perp_subfund_at_five_percent(self):
        engine = PerpEngine(oi_caps_cents={"A": VALUE})
        engine.seed_insurance("A", Fraction(51_000, BTC))
        with self.assertRaises(PerpError):
            engine.set_oi_cap("A", 1_020_001, BTC)
        self.assertEqual(engine.oi_caps["A"], VALUE)
        out = engine.set_oi_cap("A", 1_020_000, BTC)
        self.assertEqual(out["subfund_cents"], 51_000)
        self.assertEqual(out["max_supported_cap_cents"], 1_020_000)
        self.assertEqual(engine.oi_caps["A"], 1_020_000)
        engine.conservation_check()

    def test_unseeded_raise_and_cap_removal_refused(self):
        engine = PerpEngine(oi_caps_cents={"A": VALUE})
        pair(engine)
        # Opening fees: 0.05% of US$ 10,000 twice = US$ 10.00 in
        # the sub-fund, seeding at most a US$ 200 cap.
        with self.assertRaises(PerpError):
            engine.set_oi_cap("A", VALUE + 1, BTC)
        with self.assertRaises(PerpError):
            engine.set_oi_cap("A", None, BTC)
        self.assertEqual(engine.oi_caps["A"], VALUE)
        engine.conservation_check()

    def test_lowering_grandfathers_positions_exits_never_blocked(self):
        engine = PerpEngine(oi_caps_cents={"A": 2 * VALUE})
        long_pid, short_pid = pair(engine)
        engine.set_oi_cap("A", VALUE // 2, BTC)
        # Matched interest (VALUE) now sits above the lowered cap:
        # no forced exit, but no open that grows matched interest.
        engine.open("carol", "mSPY", "A", "long", 1, 2, BTC, SPY)
        with self.assertRaises(PerpError):
            engine.open("dave", "mSPY", "A", "short", 1, 2, BTC, SPY)
        engine.top_up(long_pid, Fraction(1, 100))
        engine.close(long_pid, BTC, SPY)
        engine.close(short_pid, BTC, SPY)
        engine.conservation_check()

    def test_price_appreciation_over_cap_blocks_match_not_exit(self):
        engine = PerpEngine(oi_caps_cents={"A": VALUE})
        long_pid, short_pid = pair(engine)
        # Asset doubles: matched notional is US$ 20,000 against a
        # US$ 10,000 cap. A matching open at the new print waits;
        # exits do not. The doubled print is corroborated (the
        # section 5.3 breaker is not what this test judges).
        engine.open("carol", "mSPY", "A", "long", 1, 2, BTC, SPY * 2,
                    corroborated=True)
        with self.assertRaises(PerpError):
            engine.open("dave", "mSPY", "A", "short", 1, 2, BTC,
                        SPY * 2, corroborated=True)
        # The short is underwater at the doubled print; top-up
        # (never cap-blocked) then both exits settle.
        engine.top_up(short_pid, Fraction(1))
        engine.close(long_pid, BTC, SPY * 2)
        engine.close(short_pid, BTC, SPY * 2)
        engine.conservation_check()

    def test_invalid_caps_refused(self):
        for bad in (-1, True, 1.5, "100"):
            with self.assertRaises(PerpError):
                PerpEngine(oi_caps_cents={"A": bad})
        with self.assertRaises(ValueError):  # decisions._check_class
            PerpEngine(oi_caps_cents={"Z": VALUE})
        engine = PerpEngine()
        with self.assertRaises(PerpError):
            engine.set_oi_cap("A", -1, BTC)
        # First finite cap on an uncapped class is a tightening:
        # allowed with an empty sub-fund.
        engine.set_oi_cap("A", VALUE, BTC)
        self.assertEqual(engine.oi_caps["A"], VALUE)
        engine.conservation_check()


class OpenSettlesExistingBook(unittest.TestCase):
    def test_newcomer_does_not_share_prior_variation_margin(self):
        engine = PerpEngine()
        long_pid, short_pid = pair(engine)
        # Asset doubles (corroborated print); a new long opens
        # at the doubled print. The existing pair settles
        # first: alice gains the full US$ 10,000 move (margin
        # US$ 9,000 -> US$ 19,000), bob loses it (US$ 9,000 ->
        # -US$ 1,000). Without settle-on-open the newcomer would
        # dilute alice's gain.
        engine.open("carol", "mSPY", "A", "long", VALUE, 2, BTC,
                    SPY * 2, corroborated=True)
        self.assertEqual(
            engine.positions[long_pid].margin * BTC, 1_900_000)
        self.assertEqual(
            engine.positions[short_pid].margin * BTC, -100_000)
        engine.top_up(short_pid, Fraction(1))
        engine.close(long_pid, BTC, SPY * 2)
        engine.close(short_pid, BTC, SPY * 2)
        engine.conservation_check()


class PerpCircuitBreaker(unittest.TestCase):
    """WHITEPAPER.md section 5.3: perp mirror of the spot breaker.

    Hand-computed literals: reference print US$ 500.00 (50,000
    cents), so exactly +10% is 55,000 and one cent beyond is
    55,001; exactly -10% is 45,000, one cent beyond 44,999.
    A US$ 10,000 pair at 50,000 is 20 units a side with
    US$ 9,000.00 margin each (class A 2x).
    """

    REF = 50_000

    def test_exactly_ten_percent_opens_one_cent_beyond_refused(self):
        for print_cents in (55_000, 45_000):
            engine = PerpEngine()
            engine.open("alice", "mSPY", "A", "long", VALUE, 2,
                        BTC, self.REF)
            engine.open("bob", "mSPY", "A", "short", VALUE, 2,
                        BTC, print_cents)
            engine.conservation_check()
        for print_cents in (55_001, 44_999):
            engine = PerpEngine()
            engine.open("alice", "mSPY", "A", "long", VALUE, 2,
                        BTC, self.REF)
            events = len(engine.events)
            for side in ("long", "short"):
                with self.assertRaises(PerpError):
                    engine.open("bob", "mSPY", "A", side, VALUE, 2,
                                BTC, print_cents)
            self.assertEqual(len(engine.positions), 1)
            # Each trip appended a halt audit event.
            self.assertEqual(len(engine.events), events + 2)
            engine.conservation_check()

    def test_refused_open_does_not_settle_existing_book(self):
        engine = PerpEngine()
        long_pid, short_pid = pair(engine, asset=self.REF)
        events = len(engine.events)
        # +20% uncorroborated: refused before settle-on-open, so
        # the newcomer cannot move the pair's variation margin
        # at the suspect print. Margins stay US$ 9,000.00 each.
        with self.assertRaises(PerpError):
            engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                        BTC, 60_000)
        self.assertEqual(
            engine.positions[long_pid].margin * BTC, 900_000)
        self.assertEqual(
            engine.positions[short_pid].margin * BTC, 900_000)
        self.assertEqual(
            engine.positions[long_pid].last_asset_cents, self.REF)
        self.assertEqual(len(engine.events), events + 1)
        # The trip latched a halt; corroboration alone cannot
        # open until two clean rounds lift it. Then the same
        # corroborated open lands and settles first:
        # 20 units x US$ 100.00 move = US$ 2,000.00 to the long.
        lift_breaker(engine)
        engine.open("carol", "mSPY", "A", "long", VALUE, 2, BTC,
                    60_000, corroborated=True)
        self.assertEqual(
            engine.positions[long_pid].margin * BTC, 1_100_000)
        self.assertEqual(
            engine.positions[short_pid].margin * BTC, 700_000)
        engine.conservation_check()

    def test_exit_at_far_print_never_resets_reference(self):
        engine = PerpEngine()
        long_pid, short_pid = pair(engine, asset=self.REF)
        # Exit at +20% is never breaker-blocked: long settles to
        # US$ 11,000.00 margin, pays the 0.05% closing fee on
        # the US$ 12,000.00 current notional (US$ 6.00), and
        # receives US$ 10,994.00 of value.
        paid = engine.close(long_pid, BTC, 60_000)
        self.assertEqual(paid * BTC, 1_099_400)
        # But the exit did not move the reference: opening at
        # that same print uncorroborated still trips against
        # the US$ 500.00 reference.
        with self.assertRaises(PerpError):
            engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                        BTC, 60_000)
        lift_breaker(engine)
        engine.open("carol", "mSPY", "A", "long", VALUE, 2, BTC,
                    60_000, corroborated=True)
        # The corroborated open moved the reference: exactly
        # +10% from US$ 600.00 now opens uncorroborated.
        engine.open("dave", "mSPY", "A", "short", VALUE, 2, BTC,
                    66_000)
        engine.conservation_check()

    def test_first_open_has_no_reference_tier_mate_unaffected(self):
        engine = PerpEngine()
        engine.open("alice", "mSPY", "A", "long", VALUE, 2, BTC,
                    self.REF)
        # mAAPL's first print is its own business, however far
        # from mSPY's; mSPY still trips against its reference.
        engine.open("bob", "mAAPL", "A", "long", VALUE, 2, BTC,
                    999_999)
        with self.assertRaises(PerpError):
            engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                        BTC, 55_001)
        engine.open("carol", "mAAPL", "A", "short", VALUE, 2, BTC,
                    999_999)
        engine.conservation_check()

    def test_corroborated_drop_opens_and_moves_reference(self):
        engine = PerpEngine()
        engine.open("alice", "mSPY", "A", "long", VALUE, 2, BTC,
                    self.REF)
        # -20% ex-date style drop, corroborated: opens (section
        # 5.4 -- a distribution drop must never trip the
        # breaker), and the reference follows the accepted open.
        engine.open("bob", "mSPY", "A", "short", VALUE, 2, BTC,
                    40_000, corroborated=True)
        engine.open("carol", "mSPY", "A", "long", VALUE, 2, BTC,
                    44_000)  # exactly +10% from 40,000
        engine.conservation_check()

    def test_non_bool_corroboration_refused_unchanged(self):
        engine = PerpEngine()
        engine.open("alice", "mSPY", "A", "long", VALUE, 2, BTC,
                    self.REF)
        events = len(engine.events)
        for bad in ("yes", 1, None):
            with self.assertRaises(PerpError):
                engine.open("bob", "mSPY", "A", "short", VALUE, 2,
                            BTC, 60_000, corroborated=bad)
        self.assertEqual(len(engine.positions), 1)
        self.assertEqual(len(engine.events), events)
        engine.conservation_check()


class PerpBtcCircuitBreaker(unittest.TestCase):
    """WHITEPAPER.md section 5.3: BTC/USD leg of the perp breaker.

    Hand-computed literals: reference BTC print US$ 47,500.00
    (4,750,000 cents), so exactly +10% is 5,225,000 and one cent
    beyond is 5,225,001; exactly -10% is 4,275,000, one cent
    beyond 4,274,999. Asset print held at US$ 500.00 unless a
    test says otherwise.
    """

    REF = 50_000

    def test_exactly_ten_percent_opens_one_cent_beyond_refused(self):
        for btc_cents in (5_225_000, 4_275_000):
            engine = PerpEngine()
            engine.open("alice", "mSPY", "A", "long", VALUE, 2,
                        BTC, self.REF)
            engine.open("bob", "mSPY", "A", "short", VALUE, 2,
                        btc_cents, self.REF)
            engine.conservation_check()
        for btc_cents in (5_225_001, 4_274_999):
            engine = PerpEngine()
            engine.open("alice", "mSPY", "A", "long", VALUE, 2,
                        BTC, self.REF)
            events = len(engine.events)
            for side in ("long", "short"):
                with self.assertRaises(PerpError):
                    engine.open("bob", "mSPY", "A", side, VALUE, 2,
                                btc_cents, self.REF)
            self.assertEqual(len(engine.positions), 1)
            self.assertEqual(len(engine.events), events + 2)
            engine.conservation_check()

    def test_refused_open_does_not_settle_existing_book(self):
        engine = PerpEngine()
        long_pid, short_pid = pair(engine, asset=self.REF)
        events = len(engine.events)
        # Asset exactly +10% (allowed) but BTC +20%
        # uncorroborated: refused before settle-on-open, so the
        # pair's variation margin is not converted at the suspect
        # BTC print. Margins stay US$ 9,000.00 each at BTC.
        with self.assertRaises(PerpError):
            engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                        5_700_000, 55_000)
        self.assertEqual(
            engine.positions[long_pid].margin * BTC, 900_000)
        self.assertEqual(
            engine.positions[short_pid].margin * BTC, 900_000)
        self.assertEqual(
            engine.positions[long_pid].last_asset_cents, self.REF)
        self.assertEqual(len(engine.events), events + 1)
        engine.conservation_check()

    def test_corroboration_never_crosses_legs(self):
        engine = PerpEngine()
        engine.open("alice", "mSPY", "A", "long", VALUE, 2,
                    BTC, self.REF)
        # Asset corroboration (ex-date) does not corroborate a
        # +20% BTC print.
        with self.assertRaises(PerpError):
            engine.open("bob", "mSPY", "A", "short", VALUE, 2,
                        5_700_000, self.REF, corroborated=True)
        # BTC corroboration does not corroborate a +20% asset
        # print.
        with self.assertRaises(PerpError):
            engine.open("bob", "mSPY", "A", "short", VALUE, 2,
                        5_700_000, 60_000, btc_corroborated=True)
        # Both legs corroborated still cannot open through
        # the latched halts (the first attempt latched the
        # system-wide BTC halt, the second the symbol halt);
        # after two clean rounds of each it opens and the
        # reference follows.
        with self.assertRaises(PerpError):
            engine.open("bob", "mSPY", "A", "short", VALUE, 2,
                        5_700_000, 60_000, corroborated=True,
                        btc_corroborated=True)
        lift_btc_breaker(engine)
        lift_breaker(engine)
        engine.open("bob", "mSPY", "A", "short", VALUE, 2,
                    5_700_000, 60_000, corroborated=True,
                    btc_corroborated=True)
        engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                    6_270_000, 60_000)  # exactly +10% BTC
        engine.conservation_check()

    def test_exit_at_far_btc_print_never_resets_reference(self):
        engine = PerpEngine()
        long_pid, _ = pair(engine, asset=self.REF)
        # Exit at BTC +20% is never breaker-blocked.
        paid = engine.close(long_pid, 5_700_000, self.REF)
        self.assertGreater(paid, 0)
        # But the exit did not move the BTC reference.
        with self.assertRaises(PerpError):
            engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                        5_700_000, self.REF)
        lift_btc_breaker(engine)
        engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                    5_700_000, self.REF, btc_corroborated=True)
        engine.conservation_check()

    def test_global_reference_across_symbols_first_open_free(self):
        engine = PerpEngine()
        # First open has no BTC reference, however far out.
        engine.open("alice", "mSPY", "A", "long", VALUE, 2,
                    5_700_000, self.REF)
        # The reference is global: a different symbol's first
        # open still trips on a >10% BTC move.
        with self.assertRaises(PerpError):
            engine.open("bob", "mAAPL", "A", "long", VALUE, 2,
                        BTC, self.REF)
        # The BTC-leg trip latched mAAPL (the attempted
        # symbol); two clean rounds lift it.
        lift_btc_breaker(engine)
        engine.open("bob", "mAAPL", "A", "long", VALUE, 2,
                    5_700_000, self.REF)
        engine.conservation_check()

    def test_non_bool_btc_corroboration_refused_unchanged(self):
        engine = PerpEngine()
        engine.open("alice", "mSPY", "A", "long", VALUE, 2,
                    BTC, self.REF)
        events = len(engine.events)
        for bad in ("yes", 1, None):
            with self.assertRaises(PerpError):
                engine.open("bob", "mSPY", "A", "short", VALUE, 2,
                            5_700_000, self.REF,
                            btc_corroborated=bad)
        self.assertEqual(len(engine.positions), 1)
        self.assertEqual(len(engine.events), events)
        engine.conservation_check()


class PerpOracleDisagreementBreaker(unittest.TestCase):
    """Section 5.3 second trigger on the perp book: disagreement
    over 1% refuses the open before settle-on-open; 100 bps opens,
    101 refuses (hand-set literals)."""

    REF = 50_000

    def test_boundary_and_no_settle_on_refusal(self):
        engine = PerpEngine()
        long_pid, short_pid = pair(engine, asset=self.REF)
        engine.open("carol", "mSPY", "A", "long", VALUE, 2, BTC,
                    self.REF, oracle_spread_bps=100,
                    btc_spread_bps=100)
        events = len(engine.events)
        for kwargs in ({"oracle_spread_bps": 101},
                       {"btc_spread_bps": 101}):
            for side in ("long", "short"):
                with self.assertRaises(PerpError):
                    engine.open("dave", "mSPY", "A", side, VALUE, 2,
                                BTC, 55_000, **kwargs)
        # Refused opens settled nothing: pair margins untouched.
        self.assertEqual(
            engine.positions[long_pid].margin * BTC, 900_000)
        self.assertEqual(
            engine.positions[short_pid].margin * BTC, 900_000)
        self.assertEqual(len(engine.events), events + 4)
        engine.conservation_check()

    def test_corroboration_never_overrides_and_bad_spread(self):
        engine = PerpEngine()
        engine.open("alice", "mSPY", "A", "long", VALUE, 2, BTC,
                    self.REF)
        with self.assertRaises(PerpError):
            engine.open("bob", "mSPY", "A", "short", VALUE, 2, BTC,
                        self.REF, corroborated=True,
                        btc_corroborated=True, oracle_spread_bps=500)
        for bad in (-1, True, "wide", 1.5):
            with self.assertRaises(PerpError):
                engine.open("bob", "mSPY", "A", "short", VALUE, 2,
                            BTC, self.REF, btc_spread_bps=bad)
        self.assertEqual(len(engine.positions), 1)
        engine.conservation_check()


class PerpSettlementFixBreaker(unittest.TestCase):
    """Section 5.3 third trigger on the perp book: a fix beyond
    its publication window refuses the open before settle-on-open;
    exactly at the window's end opens (hand-set literals)."""

    REF = 50_000

    def test_boundary_and_no_settle_on_refusal(self):
        engine = PerpEngine()
        long_pid, short_pid = pair(engine, asset=self.REF)
        engine.open("carol", "mSPY", "A", "long", VALUE, 2, BTC,
                    self.REF, fix_delay_minutes=30,
                    fix_window_minutes=30)
        events = len(engine.events)
        for side in ("long", "short"):
            with self.assertRaises(PerpError):
                engine.open("dave", "mSPY", "A", side, VALUE, 2,
                            BTC, 55_000, fix_delay_minutes=31,
                            fix_window_minutes=30)
        # Refused opens settled nothing: pair margins untouched.
        self.assertEqual(
            engine.positions[long_pid].margin * BTC, 900_000)
        self.assertEqual(
            engine.positions[short_pid].margin * BTC, 900_000)
        self.assertEqual(len(engine.events), events + 2)
        engine.conservation_check()

    def test_corroboration_never_overrides_and_bad_fix(self):
        engine = PerpEngine()
        engine.open("alice", "mSPY", "A", "long", VALUE, 2, BTC,
                    self.REF)
        with self.assertRaises(PerpError):
            engine.open("bob", "mSPY", "A", "short", VALUE, 2, BTC,
                        self.REF, corroborated=True,
                        btc_corroborated=True, fix_delay_minutes=600,
                        fix_window_minutes=30)
        for kwargs in ({"fix_delay_minutes": 31},
                       {"fix_window_minutes": 30},
                       {"fix_delay_minutes": -1,
                        "fix_window_minutes": 30},
                       {"fix_delay_minutes": 31,
                        "fix_window_minutes": "wide"}):
            with self.assertRaises(PerpError):
                engine.open("bob", "mSPY", "A", "short", VALUE, 2,
                            BTC, self.REF, **kwargs)
        self.assertEqual(len(engine.positions), 1)
        engine.conservation_check()


class PerpBreakerHaltLifting(unittest.TestCase):
    """ORACLE_SPEC section 5 on the perp book: a tripped
    trigger latches a per-symbol halt (refused opens settle
    nothing); two consecutive clean rounds lift it, or a
    7-of-11 vote after more than 1 hour. Exits never halt."""

    REF = 50_000

    def test_halt_latches_until_two_clean_rounds(self):
        engine = PerpEngine()
        long_pid, short_pid = pair(engine, asset=self.REF)
        with self.assertRaises(PerpError):
            engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                        BTC, self.REF, oracle_spread_bps=101)
        self.assertEqual(engine.breaker_halt("mSPY")["trigger"],
                         "oracle_disagreement")
        # A clean-looking open at a moved print is refused
        # before settle-on-open: margins stay US$ 9,000.00.
        before = (len(engine.positions), len(engine.events))
        with self.assertRaises(PerpError):
            engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                        BTC, 55_000, corroborated=True,
                        oracle_spread_bps=0)
        self.assertEqual(before, (len(engine.positions),
                                  len(engine.events)))
        self.assertEqual(
            engine.positions[long_pid].margin * BTC, 900_000)
        self.assertEqual(
            engine.positions[short_pid].margin * BTC, 900_000)
        # One clean round, a 100 bps non-clean round (reset),
        # then two clean rounds lift.
        out = engine.report_oracle_round("mSPY", 99, True)
        self.assertFalse(out["lifted"])
        out = engine.report_oracle_round("mSPY", 100, True)
        self.assertEqual(out["clean_rounds"], 0)
        engine.report_oracle_round("mSPY", 99, True)
        out = engine.report_oracle_round("mSPY", 99, True)
        self.assertTrue(out["lifted"])
        engine.open("carol", "mSPY", "A", "long", VALUE, 2, BTC,
                    self.REF)
        engine.conservation_check()

    def test_exits_and_tier_mates_never_halt(self):
        engine = PerpEngine()
        long_pid, short_pid = pair(engine, asset=self.REF)
        with self.assertRaises(PerpError):
            engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                        BTC, 60_000)
        self.assertEqual(engine.breaker_halt("mSPY")["trigger"],
                         "price_move")
        # Tier-mate opens; top-up and close run during the halt.
        engine.open("carol", "mAAPL", "A", "long", VALUE, 2, BTC,
                    999_999)
        engine.top_up(short_pid, Fraction(1, 100))
        self.assertGreater(engine.close(long_pid, BTC, self.REF), 0)
        self.assertIsNotNone(engine.breaker_halt("mSPY"))
        engine.conservation_check()

    def test_vote_lift_after_more_than_an_hour(self):
        engine = PerpEngine()
        engine.open("alice", "mSPY", "A", "long", VALUE, 2, BTC,
                    self.REF)
        with self.assertRaises(PerpError):
            engine.open("bob", "mSPY", "A", "short", VALUE, 2,
                        BTC, self.REF, fix_delay_minutes=31,
                        fix_window_minutes=30, minute=1_000)
        self.assertEqual(engine.breaker_halt("mSPY")["trigger"],
                         "settlement_fix")
        out = engine.lift_breaker_halt("mSPY", 6, 2_000)
        self.assertFalse(out["lifted"])
        out = engine.lift_breaker_halt("mSPY", 7, 1_060)
        self.assertFalse(out["lifted"])
        out = engine.lift_breaker_halt("mSPY", 7, 1_061)
        self.assertTrue(out["lifted"])
        engine.open("bob", "mSPY", "A", "short", VALUE, 2, BTC,
                    self.REF)
        engine.conservation_check()

    def test_hour_sets_trip_clock_and_malformed_never_latches(self):
        engine = PerpEngine()
        engine.open("alice", "mSPY", "A", "long", VALUE, 2, BTC,
                    self.REF)
        for kwargs in ({"oracle_spread_bps": "wide"},
                       {"corroborated": "yes"},
                       {"minute": -1},
                       {"fix_delay_minutes": 31}):
            with self.assertRaises(PerpError):
                engine.open("bob", "mSPY", "A", "short", VALUE, 2,
                            BTC, self.REF, **kwargs)
            self.assertIsNone(engine.breaker_halt("mSPY"))
        # Hour 10 on the tripping open = trip minute 600.
        with self.assertRaises(PerpError):
            engine.open("bob", "mSPY", "A", "short", VALUE, 2,
                        BTC, self.REF, oracle_spread_bps=101,
                        hour=10)
        self.assertEqual(
            engine.breaker_halt("mSPY")["since_minute"], 600)
        out = engine.lift_breaker_halt("mSPY", 7, 660)
        self.assertFalse(out["lifted"])
        out = engine.lift_breaker_halt("mSPY", 7, 661)
        self.assertTrue(out["lifted"])
        engine.conservation_check()


class SystemicBtcHalt(unittest.TestCase):
    """ORACLE_SPEC.md section 7 in the perp book: a BTC-leg trip
    halts opening for every symbol, exits never halt.

    Hand literals: seed BTC US$ 47,500 (4,750,000 cents); a
    +20% print is 5,700,000. Clean round spread 99 bps.
    """

    def setUp(self):
        self.engine = PerpEngine()
        self.long_pid, self.short_pid = pair(self.engine)

    def test_btc_trip_halts_every_symbol_exits_open(self):
        with self.assertRaises(PerpError):
            self.engine.open("carol", "mSPY", "A", "long", VALUE,
                             2, 5_700_000, SPY)
        self.assertEqual(
            self.engine.btc_breaker_halt()["trigger"],
            "btc_price_move")
        self.assertIsNone(self.engine.breaker_halt("mSPY"))
        with self.assertRaises(PerpError):
            self.engine.open("carol", "mAAPL", "A", "long", VALUE,
                             2, BTC, 20_000)
        # Voluntary close at the last good print never halts.
        self.assertGreater(
            self.engine.close(self.long_pid, BTC, SPY), 0)
        self.engine.conservation_check()

    def test_btc_disagreement_systemic_asset_disagreement_not(self):
        with self.assertRaises(PerpError):
            self.engine.open("carol", "mSPY", "A", "long", VALUE,
                             2, BTC, SPY, btc_spread_bps=101)
        self.assertEqual(
            self.engine.btc_breaker_halt()["trigger"],
            "btc_oracle_disagreement")
        lift_btc_breaker(self.engine)
        with self.assertRaises(PerpError):
            self.engine.open("carol", "mSPY", "A", "long", VALUE,
                             2, BTC, SPY, oracle_spread_bps=101)
        self.assertIsNone(self.engine.btc_breaker_halt())
        self.engine.open("carol", "mAAPL", "A", "long", VALUE, 2,
                         BTC, 20_000)
        self.engine.conservation_check()

    def test_symbol_rounds_never_lift_btc_halt_vote_does(self):
        with self.assertRaises(PerpError):
            self.engine.open("carol", "mSPY", "A", "long", VALUE,
                             2, 5_700_000, SPY, minute=1_000)
        lift_breaker(self.engine)
        self.assertIsNotNone(self.engine.btc_breaker_halt())
        self.assertFalse(
            self.engine.lift_btc_breaker_halt(7, 1_060)["lifted"])
        self.assertTrue(
            self.engine.lift_btc_breaker_halt(7, 1_061)["lifted"])
        self.engine.open("carol", "mAAPL", "A", "long", VALUE, 2,
                         BTC, 20_000)
        self.engine.conservation_check()

    def test_both_scopes_latch_and_lift_independently(self):
        # Asset +20% (81,600 from 68,000) and BTC +20% together.
        with self.assertRaises(PerpError):
            self.engine.open("carol", "mSPY", "A", "long", VALUE,
                             2, 5_700_000, 81_600)
        self.assertIsNotNone(self.engine.breaker_halt("mSPY"))
        self.assertIsNotNone(self.engine.btc_breaker_halt())
        lift_btc_breaker(self.engine)
        with self.assertRaises(PerpError):
            self.engine.open("carol", "mSPY", "A", "long", VALUE,
                             2, BTC, SPY)
        self.engine.open("carol", "mAAPL", "A", "long", VALUE, 2,
                         BTC, 20_000)
        lift_breaker(self.engine)
        self.engine.open("carol", "mSPY", "A", "long", VALUE, 2,
                         BTC, SPY)
        self.engine.conservation_check()


class AdversarialFixes20261217(unittest.TestCase):
    """F2/F3/F5/F7 (adversarial probe 2026-12-17).

    Hand-computed literals. The F2/F7 vectors use BTC
    US$ 100,000 (10,000,000 cents) and a US$ 100.00 asset, as
    in the probe; the rest reuse BTC/SPY/VALUE above.
    """

    BTC100K = 10_000_000

    def f2_book(self):
        engine = PerpEngine()
        engine.seed_insurance("A", Fraction(50_00, self.BTC100K),
                              seeder="seed")
        long_pid = engine.open("long", "mSPY", "A", "long",
                               100_00, 1, self.BTC100K, 100_00)
        short_pid = engine.open("short", "mSPY", "A", "short",
                                100_00, 1, self.BTC100K, 100_00)
        return engine, long_pid, short_pid

    def test_f2_winner_closing_first_cannot_socialise_gap(self):
        # Inflow: US$ 50.00 seed + 2 x US$ 180.00 margin +
        # 2 x US$ 0.05 opening fees = US$ 410.10. Asset x4:
        # long margin US$ 480.00, short margin -US$ 120.00.
        # Closing the long liquidates the short first: draw
        # US$ 50.00 (opening fees already swept to treasury as
        # overflow), haircut US$ 70.00 to the long, margin
        # US$ 410.00, closing fee US$ 0.20, paid US$ 409.80 --
        # never the unbacked US$ 479.80 with a US$ 70.00
        # unallocated haircut stranded behind it.
        engine, long_pid, short_pid = self.f2_book()
        paid = engine.close(long_pid, self.BTC100K, 400_00)
        self.assertEqual(paid * self.BTC100K, 40_980)
        self.assertTrue(engine.positions[short_pid].closed)
        self.assertEqual(engine.events[-1]["adl_liquidated_pids"],
                         [short_pid])
        self.assertEqual(engine.insurance["A"] * self.BTC100K, 20)
        self.assertEqual(engine.treasury * self.BTC100K, 10)
        self.assertEqual(engine.unallocated_haircut, 0)
        held = (paid + engine.insurance["A"] + engine.treasury)
        self.assertEqual(held * self.BTC100K, 41_010)
        engine.conservation_check()

    def test_f2_exit_order_pays_exactly_the_same(self):
        engine, long_pid, short_pid = self.f2_book()
        result = engine.liquidate(short_pid, self.BTC100K, 400_00)
        self.assertEqual(result["draw_cents"], 5_000)
        self.assertEqual(result["haircut_cents"], 7_000)
        self.assertEqual(result["haircut_allocated_cents"], 7_000)
        self.assertEqual(result["haircut_unallocated_cents"], 0)
        paid = engine.close(long_pid, self.BTC100K, 400_00)
        self.assertEqual(paid * self.BTC100K, 40_980)
        self.assertEqual(engine.unallocated_haircut, 0)
        engine.conservation_check()

    def test_f2_liquidation_payout_also_resolves_insolvent(self):
        # Asset quadruples (settled at the original BTC price),
        # then BTC falls 10x: the long is liquidatable on
        # margin value, but its payout still resolves the
        # insolvent short first. After the haircut (US$ 7.00
        # at the fallen BTC price) its margin is worth
        # US$ 41.00; keeper bonus US$ 1.00 (1% of the
        # US$ 100.00 entry notional), owner US$ 40.00.
        engine, long_pid, short_pid = self.f2_book()
        engine.settle("mSPY", self.BTC100K, 400_00)
        result = engine.liquidate(long_pid, self.BTC100K // 10,
                                  400_00)
        self.assertEqual(result["adl_liquidated_pids"], [short_pid])
        self.assertEqual(result["keeper_cents"], 100)
        self.assertEqual(result["owner_cents"], 4_000)
        self.assertEqual(engine.unallocated_haircut, 0)
        engine.conservation_check()

    def test_f2_haircut_capped_at_winner_margin_waterfills(self):
        # Margins set directly (as in the closing-fee cap test)
        # to reach a winner whose pro-rata share exceeds its
        # margin: alice long US$ 1.00, carol long US$ 9,000.00,
        # bob short -US$ 5,000.00, sub-fund US$ 15.00 of opening
        # fees. Haircut US$ 4,985.00: equal units would charge
        # US$ 2,492.50 each, so alice floors at zero and carol
        # absorbs the redistributed remainder, US$ 4,984.00.
        engine = PerpEngine()
        alice, bob = pair(engine)
        carol = engine.open("carol", "mSPY", "A", "long",
                            VALUE, 2, BTC, SPY)
        engine.positions[alice].margin = Fraction(100, BTC)
        engine.positions[carol].margin = Fraction(900_000, BTC)
        engine.positions[bob].margin = Fraction(-500_000, BTC)
        engine._in = Fraction(401_600, BTC)  # margins + sub-fund
        result = engine.liquidate(bob, BTC, SPY)
        self.assertEqual(result["draw_cents"], 1_500)
        self.assertEqual(result["haircut_cents"], 498_500)
        self.assertEqual(result["haircut_allocated_cents"], 498_500)
        self.assertEqual(result["haircut_unallocated_cents"], 0)
        self.assertEqual(engine.positions[alice].margin, 0)
        self.assertEqual(engine.positions[carol].margin * BTC,
                         401_600)
        self.assertEqual(engine.unallocated_haircut, 0)
        engine.conservation_check()

    def test_f3_symbol_class_pinned_by_first_accepted_open(self):
        # Probe vector: caps US$ 10.00 a class; the class C
        # short that used to bypass the cap and socialise its
        # haircut onto the class A long is now refused, state
        # unchanged.
        engine = PerpEngine(oi_caps_cents={"A": 10_00, "C": 10_00})
        long_pid = engine.open("long", "mSPY", "A", "long",
                               100_00, 2, self.BTC100K, 100_00)
        events = len(engine.events)
        with self.assertRaises(PerpError):
            engine.open("short", "mSPY", "C", "short",
                        100_00, 1, self.BTC100K, 100_00)
        self.assertEqual(len(engine.positions), 1)
        self.assertEqual(len(engine.events), events)
        self.assertEqual(
            engine.positions[long_pid].margin * self.BTC100K, 9_000)
        # Symbol-scoped declarations cannot orphan another
        # class's scope onto the pinned symbol either.
        with self.assertRaises(PerpError):
            engine.declare_asset_halt("C", "mSPY", "oracle_dead",
                                      7, "a" * 64, hour=0)
        # A different symbol in class C is unaffected.
        engine.open("short", "mRISKY", "C", "short",
                    100_00, 1, self.BTC100K, 100_00)
        engine.conservation_check()

    def test_f3_refused_first_open_pins_nothing(self):
        engine = PerpEngine()
        with self.assertRaises(PerpError):  # class C leverage cap
            engine.open("a", "mSPY", "C", "long", VALUE, 2,
                        BTC, SPY)
        engine.open("a", "mSPY", "A", "long", VALUE, 2, BTC, SPY)
        engine.conservation_check()

    def test_f5_refused_open_moves_no_third_party_margin(self):
        engine = PerpEngine()
        long_pid, short_pid = pair(engine)
        snapshot = (len(engine.positions), len(engine.events),
                    engine.positions[long_pid].margin,
                    engine.positions[short_pid].margin,
                    engine.insurance["A"])
        bad_opens = [
            # Float notional at a moved print: used to settle
            # the pair (US$ 180 -> 230/130 in the probe) before
            # the fee validation refused it.
            (("c", "mSPY", "A", "long", 100.5, 1, BTC, SPY), {}),
            (("c", "mSPY", "A", "long", VALUE, 1, float(BTC), SPY),
             {}),
            (("c", "mSPY", "A", "long", VALUE, 1, BTC, float(SPY)),
             {}),
            (("c", "mSPY", "A", "long", True, 1, BTC, SPY), {}),
            (("c", "mSPY", "A", "long", VALUE, True, BTC, SPY), {}),
            ((None, "mSPY", "A", "long", VALUE, 1, BTC, SPY), {}),
            (("c", 123, "A", "long", VALUE, 1, BTC, SPY), {}),
            (("c", "mSPY", "A", "long", VALUE, 1, BTC, SPY),
             {"hour": "x"}),
            (("c", "mSPY", "A", "long", VALUE, 1, BTC, SPY),
             {"hour": -5}),
            (("c", "mSPY", "A", "long", VALUE, 1, BTC, SPY),
             {"hour": True}),
        ]
        for args, kwargs in bad_opens:
            with self.assertRaises(PerpError):
                engine.open(*args, **kwargs)
            self.assertEqual(
                (len(engine.positions), len(engine.events),
                 engine.positions[long_pid].margin,
                 engine.positions[short_pid].margin,
                 engine.insurance["A"]), snapshot)
        engine.conservation_check()

    def test_f5_malformed_exit_and_inflow_inputs_mutate_nothing(self):
        engine = PerpEngine()
        long_pid, short_pid = pair(engine)
        margin = engine.positions[long_pid].margin
        events = len(engine.events)
        for call in (
                lambda: engine.close(long_pid, float(BTC), SPY),
                lambda: engine.close(long_pid, BTC, SPY, hour=-1),
                lambda: engine.liquidate(long_pid, BTC, "680"),
                lambda: engine.settle(123, BTC, SPY),
                lambda: engine.settle("mSPY", BTC, float(SPY)),
                lambda: engine.seed_insurance("A", 0.1),
                lambda: engine.top_up(long_pid, 0.1),
                lambda: engine.top_up(long_pid, "1"),
                lambda: engine.close(True, BTC, SPY),
        ):
            with self.assertRaises(PerpError):
                call()
        self.assertFalse(engine.positions[long_pid].closed)
        self.assertEqual(engine.positions[long_pid].margin, margin)
        self.assertEqual(len(engine.events), events)
        engine.conservation_check()

    def test_f7_delayed_funding_charges_every_elapsed_interval(self):
        # Probe vector: first settlement at hour 8,000 on a
        # book opened at hour 0 charges 1,000 intervals at the
        # 1% clamp on US$ 100.00 matched = US$ 1,000.00, not
        # one interval's US$ 1.00. Delay is not free.
        engine = PerpEngine()
        engine.open("a", "mSPY", "A", "long", 100_00, 1,
                    self.BTC100K, 100_00)
        engine.open("b", "mSPY", "A", "short", 100_00, 1,
                    self.BTC100K, 100_00)
        result = engine.settle_funding("mSPY", self.BTC100K,
                                       100_00, 101_00, hour=8_000)
        self.assertEqual(result["intervals"], 1_000)
        self.assertEqual(result["longs_pay_cents"], 100_000)
        self.assertEqual(engine.funding_due_hour("mSPY"), 8_008)
        engine.conservation_check()

    def test_f7_anchor_remainder_keeps_its_phase(self):
        # Mark 1% over oracle: US$ 100.00 an interval on the
        # US$ 10,000 pair. Settling at hour 20 charges the two
        # elapsed intervals and leaves the anchor at 16, so the
        # next is due at 24, not 28.
        engine = PerpEngine()
        long_pid, short_pid = pair(engine)
        result = engine.settle_funding("mSPY", BTC, SPY,
                                       SPY * 101 // 100, hour=20)
        self.assertEqual(result["intervals"], 2)
        self.assertEqual(result["longs_pay_cents"], 20_000)
        self.assertEqual(engine.funding_due_hour("mSPY"), 24)
        with self.assertRaises(PerpError):
            engine.settle_funding("mSPY", BTC, SPY, SPY, hour=23)
        result = engine.settle_funding("mSPY", BTC, SPY,
                                       SPY * 101 // 100, hour=24)
        self.assertEqual(result["intervals"], 1)
        self.assertEqual(
            engine.positions[long_pid].margin * BTC, 870_000)
        self.assertEqual(
            engine.positions[short_pid].margin * BTC, 930_000)
        engine.conservation_check()

    def test_f7_no_interval_elapsed_and_bad_hours_refused(self):
        engine = PerpEngine()
        long_pid, _ = pair(engine)
        margin = engine.positions[long_pid].margin
        # A first settlement before one interval has elapsed is
        # refused too: the anchor is the opening, not the
        # first call.
        for bad_hour in (7, -100, "8", 8.0, True):
            with self.assertRaises(PerpError):
                engine.settle_funding("mSPY", BTC, SPY, SPY,
                                      hour=bad_hour)
        self.assertEqual(engine.positions[long_pid].margin, margin)
        self.assertEqual(engine.funding_due_hour("mSPY"), 8)
        engine.conservation_check()

    def test_f7_reopening_skips_empty_intervals(self):
        engine = PerpEngine()
        long_pid, short_pid = pair(engine)
        engine.close(long_pid, BTC, SPY, hour=10)
        engine.close(short_pid, BTC, SPY, hour=10)
        # Book empty from hour 10 to 100: the reopening anchors
        # at the grid boundary 96, so one interval is due at
        # 104 -- the empty hours never charge.
        engine.open("a", "mSPY", "A", "long", VALUE, 2, BTC, SPY,
                    hour=100)
        engine.open("b", "mSPY", "A", "short", VALUE, 2, BTC, SPY,
                    hour=100)
        self.assertEqual(engine.funding_due_hour("mSPY"), 104)
        result = engine.settle_funding("mSPY", BTC, SPY,
                                       SPY * 101 // 100, hour=104)
        self.assertEqual(result["intervals"], 1)
        self.assertEqual(result["longs_pay_cents"], 10_000)
        engine.conservation_check()


class RefusedExitMutatesNothing(unittest.TestCase):
    BTC100K = 10_000_000

    def _pair(self):
        engine = PerpEngine()
        long_pid = engine.open("l", "mSPY", "A", "long", 100_00, 1,
                               self.BTC100K, 100_00, hour=0)
        short_pid = engine.open("s", "mSPY", "A", "short", 100_00, 1,
                                self.BTC100K, 100_00, hour=0)
        return engine, long_pid, short_pid

    def _snapshot(self, engine):
        return ({pid: (p.margin, p.last_asset_cents, p.closed)
                 for pid, p in engine.positions.items()},
                dict(engine._last_asset_cents), len(engine.events),
                dict(engine.insurance), engine.treasury)

    def test_refused_liquidation_and_close_move_no_margin(self):
        engine, long_pid, short_pid = self._pair()
        before = self._snapshot(engine)
        # Old code settled first: the refused liquidation moved
        # margins US$ 180/180 -> 190/170 and repriced the symbol
        # 100_00 -> 110_00 (the price caps/sweeps/dust measure).
        with self.assertRaises(PerpError):
            engine.liquidate(long_pid, self.BTC100K, 110_00)
        self.assertEqual(self._snapshot(engine), before)
        # Refused negative-margin close likewise (old code left
        # the book settled at 400_00, margins 480 / -120).
        with self.assertRaises(PerpError):
            engine.close(short_pid, self.BTC100K, 400_00)
        self.assertEqual(self._snapshot(engine), before)
        # The same print through liquidation still works exactly.
        result = engine.liquidate(short_pid, self.BTC100K, 400_00)
        self.assertEqual(result["equity_cents"], -12_000)
        engine.conservation_check()

    def test_liquidate_all_settles_each_symbol_once(self):
        engine = PerpEngine()
        for _ in range(50):
            engine.open("l", "mSPY", "A", "long", 100_00, 1,
                        self.BTC100K, 100_00, hour=0)
        before = len(engine.events)
        results = engine.liquidate_all(
            {"mSPY": (self.BTC100K // 2, 100_00)})
        self.assertEqual(len(results), 50)
        settles = [e for e in engine.events[before:]
                   if e["kind"] == "settle"]
        self.assertEqual(len(settles), 1)  # was one per position+
        engine.conservation_check()

    def test_matched_notional_many_symbols_exact(self):
        engine = PerpEngine()
        for i in range(30):
            engine.open("l", f"mS{i}", "A", "long", 100_00, 1,
                        self.BTC100K, 100_00, hour=0)
            engine.open("s", f"mS{i}", "A", "short", 60_00, 1,
                        self.BTC100K, 100_00, hour=0)
        self.assertEqual(engine.matched_open_notional_cents("A"),
                         30 * 60_00)
        engine.conservation_check()
