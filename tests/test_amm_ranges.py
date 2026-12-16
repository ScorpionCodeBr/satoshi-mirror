#!/usr/bin/env python3
"""Tests for prototype/amm_ranges.py (per-LP range positions)."""

import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

from amm import AmmError, quote_router  # noqa: E402
from amm_ranges import FEE_TIERS, RangePool  # noqa: E402

# Oracle sqrt price 2 -> price 4 qBTC-minor per mASSET-minor.
SQRT = Fraction(2)
NARROW = (Fraction(19, 10), Fraction(21, 10))
WIDE = (Fraction(1), Fraction(4))
LIQ = 1_000_000


def make_pool():
    return RangePool("mSPY", SQRT)


def assert_reserves_cover(test, pool):
    claim_m = sum(p.amounts_at(pool.sqrt_price)[0] + p.fees_owed_m
                  for p in pool.positions.values())
    claim_q = sum(p.amounts_at(pool.sqrt_price)[1] + p.fees_owed_q
                  for p in pool.positions.values())
    test.assertLessEqual(claim_m, pool.reserve_m)
    test.assertLessEqual(claim_q, pool.reserve_q)


class TestPositions(unittest.TestCase):
    def test_in_range_deposit_amounts(self):
        pool = make_pool()
        _, amount_m, amount_q = pool.add_position("narrow", *NARROW, LIQ)
        # x = L*(1/2 - 10/21) = 23,809.52 -> ceil; y = L*(2-1.9).
        self.assertEqual(amount_m, 23_810)
        self.assertEqual(amount_q, 100_000)
        self.assertEqual(pool.active_liquidity(), LIQ)
        self.assertEqual(pool.spot_price(), 4)
        self.assertEqual(pool.deviation_bps(), 0)

    def test_out_of_range_deposits_are_single_sided(self):
        pool = make_pool()
        # Range entirely above spot: all mASSET, no qBTC.
        _, amount_m, amount_q = pool.add_position(
            "above", Fraction(3), Fraction(4), LIQ)
        self.assertEqual(amount_m, 83_334)  # ceil(L*(1/3-1/4))
        self.assertEqual(amount_q, 0)
        # Range entirely below spot: all qBTC.
        _, amount_m, amount_q = pool.add_position(
            "below", Fraction(1), Fraction(3, 2), LIQ)
        self.assertEqual(amount_m, 0)
        self.assertEqual(amount_q, 500_000)
        self.assertEqual(pool.active_liquidity(), 0)

    def test_invalid_position_refused(self):
        pool = make_pool()
        with self.assertRaises(AmmError):
            pool.add_position("lp", Fraction(2), Fraction(2), LIQ)
        with self.assertRaises(AmmError):
            pool.add_position("lp", 1.9, Fraction(21, 10), LIQ)  # float
        with self.assertRaises(AmmError):
            pool.add_position("lp", *NARROW, 0)
        with self.assertRaises(AmmError):
            RangePool("SPY", SQRT)
        self.assertEqual(pool.positions, {})

    def test_remove_only_by_owner(self):
        pool = make_pool()
        pid, amount_m, amount_q = pool.add_position("lp1", *NARROW, LIQ)
        with self.assertRaises(AmmError):
            pool.remove_position("lp2", pid)
        out_m, out_q = pool.remove_position("lp1", pid)
        # Floored principal back; the ceil dust stays in the pool.
        self.assertEqual((out_m, out_q), (amount_m - 1, amount_q))
        self.assertEqual(pool.positions, {})


class TestSwapsAndFees(unittest.TestCase):
    def test_fee_only_to_active_positions(self):
        pool = make_pool()
        narrow, _, _ = pool.add_position("narrow", *NARROW, LIQ)
        far, _, _ = pool.add_position(
            "far", Fraction(3), Fraction(4), LIQ)
        quote = pool.swap("q_to_m", 10_000, max_deviation_bps=1_000)
        self.assertEqual(quote.fee, 5)
        self.assertEqual(quote.insurance_fee, 1)
        self.assertEqual(pool.positions[narrow].fees_owed_q, 4)
        self.assertEqual(pool.positions[far].fees_owed_q, 0)
        self.assertGreater(pool.spot_price(), 4)
        assert_reserves_cover(self, pool)

    def test_narrow_earns_more_per_capital_than_wide(self):
        # Same liquidity, same fee share while both are active,
        # but the narrow range ties up far less capital: the
        # measurable upside of LP-chosen ranges.
        pool = make_pool()
        narrow, nm, nq = pool.add_position("narrow", *NARROW, LIQ)
        wide, wm, wq = pool.add_position("wide", *WIDE, LIQ)
        pool.swap("q_to_m", 10_000)
        self.assertEqual(pool.positions[narrow].fees_owed_q,
                         pool.positions[wide].fees_owed_q)
        narrow_capital = nm * 4 + nq
        wide_capital = wm * 4 + wq
        self.assertLess(narrow_capital * 4, wide_capital)

    def test_crossing_boundary_turns_position_single_sided(self):
        pool = make_pool()
        narrow, _, _ = pool.add_position("narrow", *NARROW, LIQ)
        pool.add_position("wide", *WIDE, LIQ)
        # Push spot above the narrow upper bound (sqrt 2.1).
        pool.swap("q_to_m", 500_000, max_deviation_bps=100_000)
        self.assertGreater(pool.sqrt_price, NARROW[1])
        self.assertEqual(pool.active_liquidity(), LIQ)  # wide only
        fees_before = pool.positions[narrow].fees_owed_q
        pool.swap("q_to_m", 10_000, max_deviation_bps=100_000)
        # Out of range: earns exactly nothing further.
        self.assertEqual(pool.positions[narrow].fees_owed_q, fees_before)
        out_m, out_q = pool.remove_position("narrow", narrow)
        self.assertEqual(out_m, 0)  # fully converted to qBTC
        self.assertGreaterEqual(out_q, 200_000)  # L*(2.1-1.9) + fees
        assert_reserves_cover(self, pool)

    def test_downward_crossing_and_return(self):
        pool = make_pool()
        narrow, _, _ = pool.add_position("narrow", *NARROW, LIQ)
        pool.add_position("wide", *WIDE, LIQ)
        pool.swap("m_to_q", 200_000, max_deviation_bps=100_000)
        self.assertLess(pool.sqrt_price, NARROW[0])
        # Buying back up re-enters the narrow range; the exact
        # boundary is active going up, exhausted coming down.
        pool.swap("q_to_m", 500_000, max_deviation_bps=100_000)
        self.assertGreater(pool.positions[narrow].fees_owed_q, 0)
        assert_reserves_cover(self, pool)

    def test_empty_gap_jumps_to_next_boundary(self):
        pool = make_pool()
        pool.add_position("narrow", *NARROW, LIQ)
        pool.add_position("far", Fraction(3), Fraction(4), LIQ)
        quote = pool.swap("q_to_m", 150_000, max_deviation_bps=100_000)
        self.assertGreaterEqual(quote.boundaries_crossed, 2)
        # Spot jumped the empty 2.1..3.0 stretch for free and
        # traded inside the far range.
        self.assertGreater(pool.sqrt_price, 3)
        assert_reserves_cover(self, pool)

    def test_exhausted_range_refuses_unchanged(self):
        pool = make_pool()
        pool.add_position("narrow", *NARROW, LIQ)
        before = (pool.reserve_m, pool.reserve_q, pool.sqrt_price)
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 10 ** 9, max_deviation_bps=100_000)
        self.assertEqual(
            (pool.reserve_m, pool.reserve_q, pool.sqrt_price), before)
        with self.assertRaises(AmmError):
            make_pool().quote("q_to_m", 10_000)  # empty pool

    def test_collect_fees_floors_and_keeps_remainder(self):
        pool = make_pool()
        narrow, _, _ = pool.add_position("narrow", *NARROW, LIQ)
        pool.add_position("wide", *WIDE, LIQ)
        pool.swap("q_to_m", 10_000)  # lp fee 4, split by liquidity
        self.assertEqual(pool.collect_fees("narrow", narrow), (0, 2))
        self.assertEqual(pool.collect_fees("narrow", narrow), (0, 0))
        assert_reserves_cover(self, pool)


class TestGuardBreakerRouter(unittest.TestCase):
    def test_depeg_guard_and_corrective_arbitrage(self):
        pool = make_pool()
        pool.add_position("narrow", *NARROW, LIQ)
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 50_000)  # pushes price >1% off oracle
        pool.swap("q_to_m", 50_000, max_deviation_bps=100_000)
        self.assertGreater(pool.deviation_bps(), 100)
        pool.swap("m_to_q", 5_000)  # corrective: always allowed

    def test_breaker_halts_but_exit_stays_open(self):
        pool = make_pool()
        pid, _, _ = pool.add_position("lp", *NARROW, LIQ)
        accepted = pool.update_oracle(Fraction(23, 10))  # price +32%
        self.assertFalse(accepted)
        self.assertTrue(pool.halted)
        self.assertEqual(pool.oracle_price, 4)  # last good kept
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 10_000)
        with self.assertRaises(AmmError):
            pool.add_position("lp2", *WIDE, LIQ)
        out_m, out_q = pool.remove_position("lp", pid)
        self.assertGreater(out_m + out_q, 0)

    def test_corroborated_oracle_move_does_not_recentre(self):
        # The design difference from amm.py: ranges are the
        # LPs' choice, so a corroborated jump moves the oracle
        # only -- spot and ranges stay, depth at the new oracle
        # is whatever LPs chose to put there (here: none).
        pool = make_pool()
        pool.add_position("narrow", *NARROW, LIQ)
        accepted = pool.update_oracle(Fraction(3), corroborated=True)
        self.assertTrue(accepted)
        self.assertEqual(pool.oracle_price, 9)
        self.assertEqual(pool.spot_price(), 4)
        self.assertEqual(pool.active_liquidity(Fraction(3)), 0)

    def test_router_uses_range_pool(self):
        pool = make_pool()
        pool.add_position("wide", *WIDE, 10 * LIQ)
        routed = quote_router(pool, "q_to_m", 10_000)
        self.assertEqual(routed.path, "amm")  # 5 bps beats 10 bps
        pool.update_oracle(Fraction(23, 10))  # trips breaker
        routed = quote_router(pool, "m_to_q", 10_000)
        self.assertEqual(routed.path, "redeem")


class TestFeeTiersAndTickGrid(unittest.TestCase):
    def test_default_tier_is_documented_5bps(self):
        pool = make_pool()
        self.assertEqual(pool.fee_tier_bps, 5)
        self.assertEqual(pool.tick_spacing, 10)
        self.assertEqual(pool.grid_step, Fraction(1, 1000))
        pool.add_position("lp", *NARROW, LIQ)
        quote = pool.swap("q_to_m", 10_000, max_deviation_bps=1_000)
        self.assertEqual((quote.fee, quote.fee_tier_bps), (5, 5))

    def test_unknown_tier_refused(self):
        for bad in (0, 7, -5, True, "5"):
            with self.assertRaises(AmmError):
                RangePool("mSPY", SQRT, fee_tier_bps=bad)

    def test_dearer_tier_charges_more_and_splits_same(self):
        pool = RangePool("mSPY", SQRT, fee_tier_bps=30)
        pid, _, _ = pool.add_position("lp", Fraction(1), Fraction(4), LIQ)
        quote = pool.swap("q_to_m", 10_000)
        self.assertEqual(quote.fee, 30)
        self.assertEqual(quote.insurance_fee, 6)  # still 20%
        self.assertEqual(pool.positions[pid].fees_owed_q, 24)
        assert_reserves_cover(self, pool)

    def test_cheap_tier_fee_rounds_up_never_free(self):
        pool = RangePool("mSPY", SQRT, fee_tier_bps=1)
        pool.add_position("lp", *WIDE, LIQ)
        quote = pool.swap("q_to_m", 100)  # 1 bp of 100 = 0.01 -> 1
        self.assertEqual(quote.fee, 1)

    def test_off_grid_bound_refused_state_unchanged(self):
        pool = RangePool("mSPY", SQRT, fee_tier_bps=30)  # step 0.005
        with self.assertRaises(AmmError):
            pool.add_position("lp", Fraction(1901, 1000), NARROW[1], LIQ)
        self.assertEqual(pool.positions, {})
        self.assertEqual((pool.reserve_m, pool.reserve_q), (0, 0))

    def test_snap_widens_to_grid(self):
        pool = RangePool("mSPY", SQRT, fee_tier_bps=30)
        lo = pool.snap_down(Fraction(1903, 1000))
        hi = pool.snap_up(Fraction(2097, 1000))
        self.assertEqual((lo, hi), NARROW)  # widened, never narrowed
        self.assertTrue(pool.on_grid(lo) and pool.on_grid(hi))
        pool.add_position("lp", lo, hi, LIQ)  # snapped range accepted
        # On-grid values snap to themselves.
        self.assertEqual(pool.snap_down(lo), lo)
        self.assertEqual(pool.snap_up(hi), hi)

    def test_coarser_tier_rejects_finer_range(self):
        # The same bounds are legal at 5 bps, illegal at 100 bps:
        # dearer pools cannot be sliced into dust ranges.
        fine = RangePool("mSPY", SQRT, fee_tier_bps=5)
        fine.add_position("lp", Fraction(199, 100), Fraction(201, 100), LIQ)
        coarse = RangePool("mSPY", SQRT, fee_tier_bps=100)
        with self.assertRaises(AmmError):
            coarse.add_position(
                "lp", Fraction(199, 100), Fraction(201, 100), LIQ)
        self.assertEqual(FEE_TIERS, {1: 1, 5: 10, 30: 50, 100: 200})

    def test_router_sees_tier_fee(self):
        # A 100 bps pool loses to the 10 bps mint/redeem backstop
        # on fee alone -- tier choice is measurable, not cosmetic.
        pool = RangePool("mSPY", SQRT, fee_tier_bps=100)
        pool.add_position("wide", *WIDE, 10 * LIQ)
        routed = quote_router(pool, "q_to_m", 10_000)
        self.assertEqual(routed.path, "mint")


if __name__ == "__main__":
    unittest.main()
