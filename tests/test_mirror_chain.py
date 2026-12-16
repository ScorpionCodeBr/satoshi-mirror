#!/usr/bin/env python3
"""Emulated Mirror Chain mint/redeem + auto-liquidation tests.

Prices are illustrative inputs (BTC US$ 47,500, SPY US$ 680 --
WHITEPAPER.md section 3.5 levels), not live quotes.
"""

import unittest
from fractions import Fraction

from prototype import decisions as D
from prototype.mirror_chain import MirrorChain, MirrorChainError

BTC = 4_750_000      # US$ 47,500 in cents
SPY = 68_000         # US$ 680 in cents
VALUE = 1_000_000    # US$ 10,000 notional in cents


class MintRedeem(unittest.TestCase):
    def setUp(self):
        self.chain = MirrorChain()

    def test_mint_locks_target_cr_and_splits_fee(self):
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        pos = self.chain.positions[pid]
        self.assertEqual(self.chain.ratio_bps(pos, BTC, SPY), 18_000)
        fee_qbtc = Fraction(VALUE) * 10 / 10_000 / BTC
        self.assertEqual(self.chain.insurance["A"], fee_qbtc / 2)
        self.assertEqual(self.chain.treasury, fee_qbtc / 2)
        self.assertEqual(self.chain.insurance["B"], 0)
        self.chain.conservation_check()

    def test_partial_redeem_raises_ratio_and_books_fee(self):
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        # BTC -10%: ratio 162%, still above the 150% line.
        btc = BTC * 9 // 10
        pos = self.chain.positions[pid]
        before = self.chain.ratio_bps(pos, btc, SPY)
        paid = self.chain.redeem(pid, VALUE // 4, btc, SPY)
        self.assertGreater(self.chain.ratio_bps(pos, btc, SPY), before)
        fee = Fraction(VALUE // 4) * 10 / 10_000 / btc
        self.assertEqual(paid, Fraction(VALUE // 4) / btc - fee)
        self.chain.conservation_check()

    def test_full_redeem_releases_all_collateral_minus_fee(self):
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        pos = self.chain.positions[pid]
        collateral = pos.collateral
        paid = self.chain.redeem(pid, VALUE, BTC, SPY)
        fee = Fraction(VALUE) * 10 / 10_000 / BTC
        self.assertEqual(paid, collateral - fee)
        self.assertTrue(pos.closed)
        self.chain.conservation_check()

    def test_redeem_above_debt_refused(self):
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        with self.assertRaises(MirrorChainError):
            self.chain.redeem(pid, VALUE + 1, BTC, SPY)

    def test_pause_halts_mint_never_redeem_topup_liquidation(self):
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        decision = self.chain.set_pause("unexplained_vault_spend", 7)
        self.assertTrue(decision["paused"])
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY)
        self.chain.top_up(pid, Fraction(1, 100))
        self.chain.redeem(pid, VALUE // 10, BTC, SPY)
        # BTC -50% puts the position through the line; liquidation
        # still runs while paused.
        results = self.chain.liquidate_all({"mSPY": (BTC // 2, SPY)})
        self.assertEqual(len(results), 1)
        self.chain.conservation_check()

    def test_pause_below_threshold_does_not_halt(self):
        decision = self.chain.set_pause("ec_break_demonstrated", 6)
        self.assertFalse(decision["paused"])
        self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)


class Liquidation(unittest.TestCase):
    def setUp(self):
        self.chain = MirrorChain()
        self.pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        self.pos = self.chain.positions[self.pid]

    def test_above_line_refused(self):
        with self.assertRaises(MirrorChainError):
            self.chain.liquidate(self.pid, BTC, SPY)

    def test_line_is_inclusive(self):
        # Class A: 180% -> 150% is asset x 180/150 = x 1.2 exactly.
        spy = SPY * 6 // 5
        self.assertEqual(self.chain.ratio_bps(self.pos, BTC, spy), 15_000)
        self.assertTrue(self.chain.liquidatable(self.pos, BTC, spy))

    def test_partial_liquidation_restores_target_with_bonus(self):
        # BTC -25%, asset flat: ratio 135% (WHITEPAPER.md 3.4).
        btc = BTC * 3 // 4
        result = self.chain.liquidate(self.pid, btc, SPY)
        self.assertFalse(result["full"])
        self.assertEqual(result["draw_cents"], 0)
        self.assertEqual(result["keeper_cents"],
                         result["liquidated_cents"] * Fraction(101, 100))
        self.assertEqual(self.chain.ratio_bps(self.pos, btc, SPY), 18_000)
        self.assertFalse(self.pos.closed)
        self.chain.conservation_check()

    def test_top_up_before_line_avoids_liquidation(self):
        btc = BTC * 3 // 4
        # Restore to target: collateral must be 180% of debt again.
        need_cents = (Fraction(VALUE) * 18_000 / 10_000
                      - self.chain.collateral_cents(self.pos, btc))
        self.chain.top_up(self.pid, need_cents / btc)
        self.assertFalse(self.chain.liquidatable(self.pos, btc, SPY))
        self.chain.conservation_check()

    def test_simultaneous_shock_models_insurance_draw(self):
        # WHITEPAPER.md 3.4 killer: BTC -50%, asset +10% -> class A
        # ratio 180% x 0.5 / 1.1 = 81.82%: below 100%, full close,
        # the gap is a draw on the class A sub-fund only.
        # Seed the sub-fund to its 5% target first via fee income
        # from a second, larger mint that stays healthy.
        big = self.chain.mint("bob", "mAAPL", "A", VALUE * 40, BTC, SPY)
        btc, spy = BTC // 2, SPY * 11 // 10
        fund_before = self.chain.insurance["A"] * btc
        result = self.chain.liquidate(self.pid, btc, spy)
        debt = Fraction(VALUE) * 11 / 10
        coll = Fraction(VALUE) * 18_000 / 10_000 / 2
        shortfall = debt - coll
        self.assertTrue(result["full"])
        self.assertTrue(self.pos.closed)
        self.assertEqual(result["draw_cents"], min(fund_before, shortfall))
        self.assertEqual(result["haircut_cents"],
                         shortfall - result["draw_cents"])
        self.assertEqual(self.chain.insurance["B"], 0)
        self.assertEqual(self.chain.insurance["C"], 0)
        self.assertFalse(self.chain.positions[big].closed)
        self.chain.conservation_check()

    def test_exhausted_subfund_leaves_class_haircut(self):
        # Only this position's own mint fee is in the fund: far
        # below the shock shortfall, so most of it is haircut.
        btc, spy = BTC // 2, SPY * 11 // 10
        result = self.chain.liquidate(self.pid, btc, spy)
        self.assertGreater(result["draw_cents"], 0)
        self.assertGreater(result["haircut_cents"], result["draw_cents"])
        self.assertEqual(self.chain.insurance["A"], 0)
        self.chain.conservation_check()

    def test_liquidate_all_skips_healthy_and_unpriced(self):
        other = self.chain.mint("bob", "mXAU", "A", VALUE, BTC, SPY)
        results = self.chain.liquidate_all({"mSPY": (BTC * 3 // 4, SPY)})
        self.assertEqual([r["pid"] for r in results], [self.pid])
        self.assertFalse(self.chain.positions[other].closed)
        self.chain.conservation_check()

    def test_insurance_target_check(self):
        # One mint's fee share (0.05% of supply) is far below the
        # 5% target: the seeding gate correctly reports unmet.
        self.assertFalse(self.chain.insurance_target_met(
            "A", BTC, {"mSPY": SPY}))
        self.chain.insurance["A"] += Fraction(VALUE) * 5 / 100 / BTC
        self.chain._in += Fraction(VALUE) * 5 / 100 / BTC
        self.assertTrue(self.chain.insurance_target_met(
            "A", BTC, {"mSPY": SPY}))
        self.chain.conservation_check()


class ClassTiers(unittest.TestCase):
    def test_each_class_mints_at_its_target(self):
        chain = MirrorChain()
        for cls in D.CLASSES:
            pid = chain.mint("alice", "mX", cls, VALUE, BTC, SPY)
            self.assertEqual(
                chain.ratio_bps(chain.positions[pid], BTC, SPY),
                D.CR_TARGET_BPS[cls])
        chain.conservation_check()


if __name__ == "__main__":
    unittest.main()
