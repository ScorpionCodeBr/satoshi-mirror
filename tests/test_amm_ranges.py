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

    def test_padded_or_blank_owner_refused(self):
        # Amendment 17: positions are keyed on the raw owner
        # string, so "alice " was a second LP identity for the
        # same party and " " was an LP at all -- the flaw
        # amendments 11/14/15 closed in the other engines; the
        # range pool still had it (reproduced 2027-01-01:
        # "alice", "alice ", " " and "  alice" held four
        # positions side by side, 910 m / 1,000 q each).
        pool = make_pool()
        for bad in ("alice ", " alice", "  alice", " ", "", 7, None):
            with self.assertRaises(AmmError, msg=repr(bad)):
                pool.add_position(bad, *NARROW, LIQ)
        self.assertEqual(pool.positions, {})
        self.assertEqual((pool.reserve_m, pool.reserve_q), (0, 0))
        pid, _, _ = pool.add_position("alice", *NARROW, LIQ)
        for bad in ("alice ", " alice", " "):
            with self.assertRaises(AmmError, msg=repr(bad)):
                pool.remove_position(bad, pid)
            with self.assertRaises(AmmError, msg=repr(bad)):
                pool.collect_fees(bad, pid)
        self.assertIn(pid, pool.positions)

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
        # Oracle corroborated up first: the 10,000 swap
        # (~100.2 bps of impact) is then corrective, not a
        # depeg-guard breach.
        pool.update_oracle(Fraction(21, 10), corroborated=True)
        quote = pool.swap("q_to_m", 10_000)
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
        # Oracle corroborated up first so the push is
        # corrective arbitrage, inside the protocol guard.
        pool.update_oracle(Fraction(5, 2), corroborated=True)
        pool.swap("q_to_m", 500_000)
        self.assertGreater(pool.sqrt_price, NARROW[1])
        self.assertEqual(pool.active_liquidity(), LIQ)  # wide only
        fees_before = pool.positions[narrow].fees_owed_q
        pool.swap("q_to_m", 10_000)  # still corrective vs oracle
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
        pool.update_oracle(Fraction(3, 2), corroborated=True)
        # 150,000, not the old 200,000: that size overshot the
        # oracle to -204.3 bps and only passed the absolute-
        # value guard -- the peg flip refused since 2026-12-18.
        # This size is a same-side correction (+7,778 -> +1,429
        # bps) and still crosses below the narrow range.
        pool.swap("m_to_q", 150_000)
        self.assertLess(pool.sqrt_price, NARROW[0])
        # Buying back up re-enters the narrow range; the exact
        # boundary is active going up, exhausted coming down.
        pool.update_oracle(Fraction(5, 2), corroborated=True)
        pool.swap("q_to_m", 500_000)
        self.assertGreater(pool.positions[narrow].fees_owed_q, 0)
        assert_reserves_cover(self, pool)

    def test_empty_gap_jumps_to_next_boundary(self):
        pool = make_pool()
        pool.add_position("narrow", *NARROW, LIQ)
        pool.add_position("far", Fraction(3), Fraction(4), LIQ)
        pool.update_oracle(Fraction(4), corroborated=True)
        quote = pool.swap("q_to_m", 150_000)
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
            pool.swap("q_to_m", 10 ** 9)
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
        # An inflated caller limit cannot loosen the 100 bps
        # protocol cap.
        before = (pool.reserve_m, pool.reserve_q, pool.sqrt_price)
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 50_000, max_deviation_bps=100_000)
        self.assertEqual(
            (pool.reserve_m, pool.reserve_q, pool.sqrt_price), before)
        # Corrective arbitrage is always allowed: oracle
        # corroborated down leaves spot >1% above it, and
        # selling m moves the spot back toward the oracle.
        pool.update_oracle(Fraction(19, 10), corroborated=True)
        self.assertGreater(pool.deviation_bps(), 100)
        pool.swap("m_to_q", 5_000)

    def test_insurance_skim_not_avoidable_by_slicing(self):
        # Same invariant as amm.py: 800,000 q in, exact skim
        # 80 q however sliced (residue carried per token).
        for count, size in ((1, 800_000), (100, 8_000),
                            (1_000, 800)):
            pool = RangePool("mSPY", Fraction(1))
            pool.add_position("lp", Fraction(1, 2), Fraction(2),
                              10_000_000_000)
            for _ in range(count):
                quote = pool.swap("q_to_m", size)
                self.assertEqual(
                    quote.fee,
                    quote.insurance_fee + quote.lp_fee)
            self.assertEqual(pool.insurance_q, 80)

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


class TestBreakerHaltLifting(unittest.TestCase):
    """Section 5.3 halt-lifting regime on the range pool.

    Hand literals: oracle sqrt 2 (price 4); sqrt 23/10 is
    price 529/100, a +32% move; clean means spread strictly
    under 100 bps corroborated; the vote needs 7-of-11
    strictly more than 60 minutes after the trip minute.
    """

    def tripped_pool(self, minute=100):
        pool = make_pool()
        pool.add_position("narrow", *NARROW, LIQ)
        pool.add_position("wide", *WIDE, LIQ)
        accepted = pool.update_oracle(Fraction(23, 10),
                                      minute=minute)
        self.assertFalse(accepted)
        return pool

    def test_trip_latches_record_and_keeps_last_good_oracle(self):
        pool = self.tripped_pool()
        self.assertTrue(pool.halted)
        self.assertEqual(pool.oracle_price, 4)
        self.assertEqual(pool.breaker_halt(),
                         {"trigger": "price_move",
                          "since_minute": 100, "clean_rounds": 0})
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 10_000)
        with self.assertRaises(AmmError):
            pool.add_position("lp2", *WIDE, LIQ)

    def test_single_corroborated_update_does_not_lift(self):
        # The old behaviour unhalted here; ORACLE_SPEC.md
        # section 5 lifts a halt only on two consecutive
        # clean rounds or the 7-of-11 vote, so the oracle
        # price updates but trading stays halted.
        pool = self.tripped_pool()
        accepted = pool.update_oracle(Fraction(23, 10),
                                      corroborated=True)
        self.assertTrue(accepted)
        self.assertEqual(pool.oracle_price, Fraction(529, 100))
        self.assertTrue(pool.halted)
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 10_000)
        first = pool.report_oracle_round(50, True)
        self.assertEqual(
            (first["clean"], first["clean_rounds"],
             first["lifted"], first["halted"]),
            (True, 1, False, True))
        second = pool.report_oracle_round(99, True)
        self.assertEqual(
            (second["clean_rounds"], second["lifted"],
             second["halted"]), (2, True, False))
        self.assertFalse(pool.halted)
        self.assertIsNone(pool.halt_reason)
        self.assertIsNone(pool.breaker_halt())

    def test_dirty_round_and_exactly_100_bps_reset_count(self):
        pool = self.tripped_pool()
        pool.report_oracle_round(50, True)
        boundary = pool.report_oracle_round(100, True)
        self.assertEqual(
            (boundary["clean"], boundary["clean_rounds"]),
            (False, 0))
        pool.report_oracle_round(99, True)
        uncorroborated = pool.report_oracle_round(50, False)
        self.assertEqual(
            (uncorroborated["clean"],
             uncorroborated["clean_rounds"]), (False, 0))
        self.assertTrue(pool.halted)
        pool.report_oracle_round(10, True)
        lifted = pool.report_oracle_round(10, True)
        self.assertTrue(lifted["lifted"])
        self.assertFalse(pool.halted)

    def test_vote_needs_7_of_11_and_strictly_over_60_minutes(self):
        pool = self.tripped_pool(minute=100)
        early = pool.lift_breaker_halt(7, 160)  # exactly 60
        self.assertEqual(
            (early["lifted"], early["halted"]), (False, True))
        short = pool.lift_breaker_halt(6, 161)
        self.assertEqual(short["reason"], "below 7-of-11")
        self.assertTrue(pool.halted)
        lifted = pool.lift_breaker_halt(7, 161)
        self.assertTrue(lifted["lifted"])
        self.assertFalse(pool.halted)
        self.assertIsNone(pool.breaker_halt())

    def test_unknown_clock_vote_fails_closed_clean_rounds_lift(self):
        pool = make_pool()
        pool.add_position("narrow", *NARROW, LIQ)
        pool.update_oracle(Fraction(23, 10))  # minute=None
        self.assertEqual(pool.breaker_halt()["since_minute"], None)
        vote = pool.lift_breaker_halt(11, 100_000)
        self.assertEqual(vote["reason"], "halt start minute unknown")
        self.assertTrue(pool.halted)
        pool.report_oracle_round(10, True)
        lifted = pool.report_oracle_round(10, True)
        self.assertTrue(lifted["lifted"])
        self.assertFalse(pool.halted)

    def test_malformed_inputs_refuse_without_mutating(self):
        pool = self.tripped_pool(minute=100)
        pool.report_oracle_round(50, True)  # one clean round banked
        before = pool.breaker_halt()
        for call in (
                lambda: pool.report_oracle_round(-1, True),
                lambda: pool.report_oracle_round(50, "yes"),
                lambda: pool.report_oracle_round(True, True),
                lambda: pool.lift_breaker_halt(12, 200),
                lambda: pool.lift_breaker_halt(7, -1),
                lambda: pool.lift_breaker_halt(True, 200),
                lambda: pool.update_oracle(Fraction(23, 10),
                                           corroborated="yes"),
                lambda: pool.update_oracle(Fraction(3), minute=-5),
                lambda: pool.update_oracle(2.5)):
            with self.assertRaises(AmmError):
                call()
        self.assertEqual(pool.breaker_halt(), before)
        self.assertEqual(pool.oracle_price, 4)
        self.assertTrue(pool.halted)

    def test_exit_open_and_other_pool_unaffected_while_halted(self):
        pool = self.tripped_pool()
        other = RangePool("mAAPL", SQRT)
        other.add_position("lp", *NARROW, LIQ)
        self.assertFalse(other.halted)
        other.swap("q_to_m", 1_000)
        narrow_id = min(pool.positions)
        out_m, out_q = pool.remove_position("narrow", narrow_id)
        self.assertGreater(out_m + out_q, 0)
        self.assertTrue(pool.halted)  # exit does not lift either



class TestBreakerTriggersInRangePool(unittest.TestCase):
    """Section 5.3 triggers two and three reach the range pool.

    Hand literals: oracle sqrt 2 (price 4); sqrt 21/10 is
    price 441/100, +10.25% -- so corroborate it where the
    move itself must not trip. Disagreement trips strictly
    above 100 bps; a fix trips strictly beyond its window.
    """

    def test_disagreement_100_passes_101_latches(self):
        pool = make_pool()
        pool.add_position("wide", *WIDE, LIQ)
        accepted = pool.update_oracle(Fraction(21, 10),
                                      corroborated=True,
                                      oracle_spread_bps=100)
        self.assertTrue(accepted)
        self.assertEqual(pool.oracle_price, Fraction(441, 100))
        self.assertFalse(pool.halted)
        accepted = pool.update_oracle(Fraction(11, 5),
                                      corroborated=True, minute=100,
                                      oracle_spread_bps=101)
        self.assertFalse(accepted)
        self.assertEqual(pool.oracle_price, Fraction(441, 100))
        self.assertEqual(pool.breaker_halt(),
                         {"trigger": "oracle_disagreement",
                          "since_minute": 100, "clean_rounds": 0})
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 10_000)
        pid = next(iter(pool.positions))
        out = pool.remove_position("wide", pid)
        self.assertGreater(out[0] + out[1], 0)  # exit open

    def test_settlement_fix_at_window_passes_beyond_latches(self):
        pool = make_pool()
        pool.add_position("wide", *WIDE, LIQ)
        accepted = pool.update_oracle(Fraction(2),
                                      fix_delay_minutes=30,
                                      fix_window_minutes=30)
        self.assertTrue(accepted)
        self.assertFalse(pool.halted)
        accepted = pool.update_oracle(Fraction(2),
                                      corroborated=True, minute=100,
                                      fix_delay_minutes=31,
                                      fix_window_minutes=30)
        self.assertFalse(accepted)
        self.assertEqual(pool.breaker_halt(),
                         {"trigger": "settlement_fix",
                          "since_minute": 100, "clean_rounds": 0})
        pool.report_oracle_round(50, True)
        lifted = pool.report_oracle_round(50, True)
        self.assertTrue(lifted["lifted"])
        self.assertFalse(pool.halted)

    def test_malformed_trigger_inputs_refuse_without_latching(self):
        pool = make_pool()
        pool.add_position("wide", *WIDE, LIQ)
        for kwargs in ({"oracle_spread_bps": -1},
                       {"oracle_spread_bps": True},
                       {"fix_delay_minutes": 31},
                       {"fix_window_minutes": 30}):
            with self.assertRaises(AmmError):
                pool.update_oracle(Fraction(23, 10), minute=100,
                                   **kwargs)
            self.assertFalse(pool.halted)
            self.assertEqual(pool.oracle_price, 4)


class TestFeeTiersAndTickGrid(unittest.TestCase):
    def test_default_tier_is_documented_5bps(self):
        pool = make_pool()
        self.assertEqual(pool.fee_tier_bps, 5)
        self.assertEqual(pool.tick_spacing, 10)
        self.assertEqual(pool.grid_step, Fraction(1, 1000))
        pool.add_position("lp", *NARROW, LIQ)
        pool.update_oracle(Fraction(21, 10), corroborated=True)
        quote = pool.swap("q_to_m", 10_000)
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


class TestAdversarialMaintenance20261218(unittest.TestCase):
    """Boundary consumption and identity types (2026-12-18 probe).

    Hand literals: sqrt 2, one position (1, 4) at L=1,000,000
    deposits m=250,000 / q=1,000,000 exactly. Up: 2,001,001 q
    pays ceil fee 1,001 (insurance 200, LP 801), net 2,000,000
    = L*(4-2), landing exactly on the upper boundary for the
    whole 250,000 m principal. Down: 500,251 m pays fee 251
    (insurance 50, LP 201), net 500,000 = L*(1-1/2), landing
    exactly on the lower boundary for the whole 1,000,000 q.
    """

    def test_exact_last_boundary_consumes_whole_range_up(self):
        # Was refused by "amount_out >= reserve_out": a fully
        # funded range could not be consumed to its own
        # boundary, although curve output never exceeds
        # principal, so equality touches no fee or dust claim.
        pool = make_pool()
        pid, _, _ = pool.add_position("lp", *WIDE, LIQ)
        pool.update_oracle(Fraction(4), corroborated=True)
        quote = pool.swap("q_to_m", 2_001_001)
        self.assertEqual((quote.amount_out, quote.fee,
                          quote.insurance_fee, quote.lp_fee),
                         (250_000, 1_001, 200, 801))
        self.assertEqual(pool.sqrt_price, 4)
        self.assertEqual((pool.reserve_m, pool.reserve_q),
                         (0, 3_000_801))
        # Conservation to the unit: LP principal L*(4-1) plus
        # its 801 fee, insurance its 200, trader the 250,000.
        self.assertEqual(pool.remove_position("lp", pid),
                         (0, 3_000_801))
        self.assertEqual(pool.collect_insurance(), (0, 200))

    def test_exact_last_boundary_consumes_whole_range_down(self):
        pool = make_pool()
        pid, _, _ = pool.add_position("lp", *WIDE, LIQ)
        pool.update_oracle(Fraction(1), corroborated=True)
        quote = pool.swap("m_to_q", 500_251)
        self.assertEqual((quote.amount_out, quote.fee,
                          quote.insurance_fee, quote.lp_fee),
                         (1_000_000, 251, 50, 201))
        self.assertEqual(pool.sqrt_price, 1)
        self.assertEqual((pool.reserve_m, pool.reserve_q),
                         (750_201, 0))
        self.assertEqual(pool.remove_position("lp", pid),
                         (750_201, 0))
        # One net unit past the boundary still refuses whole.
        pool = make_pool()
        pool.add_position("lp", *WIDE, LIQ)
        pool.update_oracle(Fraction(4), corroborated=True)
        before = (pool.reserve_m, pool.reserve_q, pool.sqrt_price)
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 2_001_002)
        self.assertEqual(
            (pool.reserve_m, pool.reserve_q, pool.sqrt_price), before)

    def test_non_int_fee_tier_refused_before_deposits(self):
        # 5.0 is "in" FEE_TIERS by equality: the pool took a
        # 250,000/1,000,000 deposit and then every quote died
        # with an unhandled TypeError in the exact skim math.
        for tier in (5.0, 1.0, Fraction(5), True, "5"):
            with self.assertRaises(AmmError):
                RangePool("mSPY", SQRT, fee_tier_bps=tier)

    def test_symbol_and_position_id_cannot_be_respelled(self):
        # "$" accepted a trailing newline (a second identity
        # for one asset); True and 1.0 hashed to position 1.
        for symbol in ("mSPY\n", "mSPY ", " mSPY"):
            with self.assertRaises(AmmError):
                RangePool(symbol, SQRT)
        pool = make_pool()
        pid, _, _ = pool.add_position("lp", *WIDE, LIQ)
        for bad_id in (True, 1.0, "1", 0, -1):
            with self.assertRaises(AmmError):
                pool.collect_fees("lp", bad_id)
            with self.assertRaises(AmmError):
                pool.remove_position("lp", bad_id)
        self.assertIn(pid, pool.positions)  # nothing was closed

    def test_snap_down_never_returns_an_invalid_zero_bound(self):
        pool = make_pool()  # 5 bps grid step 1/1000
        with self.assertRaises(AmmError):
            pool.snap_down(Fraction(1, 2_000))
        self.assertEqual(pool.snap_down(Fraction(3, 2_000)),
                         Fraction(1, 1_000))
        with self.assertRaises(AmmError):
            pool.active_liquidity(2.0)  # no floats near money



class TestSignedDepegGuard20261218(unittest.TestCase):
    """The corrective exemption cannot flip the peg (ranges).

    Hand numbers: sqrt 2, wide position 1,000,000, corroborated
    oracle sqrt 2.05 leaves spot -481.9 bps. Buying 80,000 q
    lands +294.4 bps -- smaller in absolute value, so the old
    absolute rule passed it; 20,000 stays same-side (-290.6) and
    55,000 crosses landing in-cap (+48.6).
    """

    def _off_peg(self):
        pool = make_pool()
        pool.add_position("lp", *WIDE, LIQ)
        pool.update_oracle(Fraction(205, 100), corroborated=True)
        self.assertLess(pool.deviation_bps(), -481)
        return pool

    def test_peg_flip_refused_state_unchanged(self):
        pool = self._off_peg()
        before = (pool.reserve_m, pool.reserve_q, pool.sqrt_price)
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 80_000)
        self.assertEqual(
            (pool.reserve_m, pool.reserve_q, pool.sqrt_price), before)

    def test_same_side_and_in_cap_crossing_pass(self):
        pool = self._off_peg()
        pool.swap("q_to_m", 20_000)
        self.assertLess(pool.deviation_bps(), -100)
        pool = self._off_peg()
        pool.swap("q_to_m", 55_000)
        self.assertGreater(pool.deviation_bps(), 0)
        self.assertLessEqual(pool.deviation_bps(), 100)

if __name__ == "__main__":
    unittest.main()
