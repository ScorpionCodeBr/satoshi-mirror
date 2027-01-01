#!/usr/bin/env python3
"""Tests for prototype/amm.py (emulated mASSET/qBTC pool)."""

import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

from amm import (  # noqa: E402
    AmmError, AmmPool, backstop_out, quote_router,
)

# mSPY centred at 2 qBTC-minor per mSPY-minor for round numbers.
PRICE = Fraction(2)


def make_pool(concentration=10, amount_m=1_000_000):
    pool = AmmPool("mSPY", PRICE, concentration=concentration)
    pool.add_liquidity("lp1", amount_m, amount_m * 2)
    return pool


class TestCreationAndLiquidity(unittest.TestCase):
    def test_first_deposit_must_match_oracle_ratio(self):
        pool = AmmPool("mSPY", PRICE)
        with self.assertRaises(AmmError):
            pool.add_liquidity("lp", 1_000_000, 1_000_000)  # 1.0, not 2.0
        self.assertEqual(pool.total_shares, 0)

    def test_bad_symbol_and_float_price_refused(self):
        with self.assertRaises(AmmError):
            AmmPool("SPY", PRICE)
        with self.assertRaises(AmmError):
            AmmPool("mSPY", 2.0)  # no floats near money

    def test_symbol_cannot_be_respelled_with_newline(self):
        # 2026-12-18: "$" matches before a final newline, so "mSPY\n"
        # was a second pool identity for the same asset.
        with self.assertRaises(AmmError):
            AmmPool("mSPY\n", PRICE)

    def test_spot_price_is_oracle_at_centre(self):
        pool = make_pool()
        self.assertEqual(pool.spot_price(), PRICE)
        self.assertEqual(pool.deviation_bps(), 0)

    def test_second_lp_pro_rata_and_imbalance_refused(self):
        pool = make_pool()
        shares = pool.add_liquidity("lp2", 500_000, 1_000_000)
        self.assertAlmostEqual(shares * 2, pool.shares["lp1"], delta=2)
        with self.assertRaises(AmmError):
            pool.add_liquidity("lp3", 500_000, 2_000_000)

    def test_remove_pro_rata_and_last_lp_drains(self):
        pool = make_pool()
        pool.add_liquidity("lp2", 500_000, 1_000_000)
        out_m, out_q = pool.remove_liquidity("lp2", pool.shares["lp2"])
        self.assertAlmostEqual(out_m, 500_000, delta=2)
        self.assertAlmostEqual(out_q, 1_000_000, delta=2)
        out_m, out_q = pool.remove_liquidity("lp1", pool.shares["lp1"])
        self.assertAlmostEqual(out_m, 1_000_000, delta=2)
        self.assertAlmostEqual(out_q, 2_000_000, delta=2)
        self.assertEqual(pool.total_shares, 0)
        with self.assertRaises(AmmError):
            pool.spot_price()

    def test_cannot_remove_more_than_held(self):
        pool = make_pool()
        with self.assertRaises(AmmError):
            pool.remove_liquidity("lp1", pool.shares["lp1"] + 1)
        with self.assertRaises(AmmError):
            pool.remove_liquidity("nobody", 1)


class TestSwaps(unittest.TestCase):
    def test_fee_split_80_20(self):
        # WHITEPAPER worked shape: 10,000 in, 0.05% fee = 5,
        # of which 20% (1) to insurance, 80% (4) to LPs.
        pool = make_pool()
        quote = pool.quote("q_to_m", 1_000_000)
        self.assertEqual(quote.fee, 500)
        self.assertEqual(quote.insurance_fee, 100)
        self.assertEqual(quote.lp_fee, 400)

    def test_swap_moves_price_and_k_never_decreases(self):
        pool = make_pool()
        k_before = pool.k
        quote = pool.swap("q_to_m", 50_000)
        self.assertGreater(quote.amount_out, 0)
        self.assertGreater(pool.spot_price(), PRICE)
        self.assertGreaterEqual(pool.k, k_before)
        self.assertEqual(pool.insurance_q, quote.insurance_fee)

    def test_concentration_reduces_price_impact(self):
        thin = make_pool(concentration=1)
        deep = make_pool(concentration=10)
        self.assertGreater(
            deep.quote("q_to_m", 100_000).amount_out,
            thin.quote("q_to_m", 100_000).amount_out)

    def test_min_out_refusal_leaves_state_unchanged(self):
        pool = make_pool()
        before = (pool.reserve_m, pool.reserve_q, pool.insurance_q)
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 100_000, min_out=10 ** 9)
        self.assertEqual(
            (pool.reserve_m, pool.reserve_q, pool.insurance_q), before)

    def test_dust_and_range_exhaustion_refused(self):
        pool = make_pool()
        with self.assertRaises(AmmError):
            pool.quote("q_to_m", 1)
        with self.assertRaises(AmmError):
            pool.quote("q_to_m", 10 ** 12)  # would drain real reserve

    def test_round_trip_costs_about_two_fees(self):
        pool = make_pool()
        bought = pool.swap("q_to_m", 90_000).amount_out
        back = pool.swap("m_to_q", bought).amount_out
        # Two 0.05% fees on 90,000 is ~90; impact adds a little.
        self.assertLess(back, 90_000)
        self.assertGreater(back, 89_800)

    def test_lp_fees_accrue_to_shares_not_insurance(self):
        pool = make_pool()
        for _ in range(10):
            pool.swap("q_to_m", 50_000)
            pool.swap("m_to_q", 25_000)
        insurance_m, insurance_q = pool.collect_insurance()
        self.assertGreater(insurance_m + insurance_q, 0)
        self.assertEqual(pool.collect_insurance(), (0, 0))
        out_m, out_q = pool.remove_liquidity("lp1", pool.shares["lp1"])
        # LP withdraws more total value (at oracle) than deposited:
        # the 80% fee share stayed in the reserves.
        self.assertGreater(out_m * 2 + out_q, 1_000_000 * 2 + 2_000_000)


class TestDepegGuardAndBreaker(unittest.TestCase):
    def test_guard_blocks_worsening_beyond_one_percent(self):
        pool = make_pool(concentration=1)
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 200_000)  # pushes price far off oracle
        # An inflated caller limit cannot loosen the protocol
        # cap: the same trade is still refused, state unchanged.
        before = (pool.reserve_m, pool.reserve_q, pool.insurance_q)
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 200_000, max_deviation_bps=10 ** 9)
        self.assertEqual(
            (pool.reserve_m, pool.reserve_q, pool.insurance_q), before)
        self.assertEqual(pool.deviation_bps(), 0)

    def test_caller_limit_can_only_tighten_protocol_cap(self):
        # 75,000 in moves the deep pool ~75 bps: inside the
        # 100 bps protocol cap, outside a tightened 50 bps
        # caller limit.
        pool = make_pool()
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 75_000, max_deviation_bps=50)
        pool.swap("q_to_m", 75_000, max_deviation_bps=10 ** 9)
        self.assertLessEqual(abs(pool.deviation_bps()), 100)
        self.assertGreater(abs(pool.deviation_bps()), 50)

    def test_guard_allows_corrective_arbitrage(self):
        pool = make_pool(concentration=1)
        # Corroborated oracle halving is beyond the recentring
        # range, so the spot stays at 2 against oracle 1
        # (+10,000 bps) -- an off-peg pool no swap created.
        self.assertTrue(
            pool.update_oracle(Fraction(1), corroborated=True))
        self.assertGreater(pool.deviation_bps(), 100)
        # Selling m moves price toward the oracle: allowed
        # even though the pool is still >1% out afterwards.
        pool.swap("m_to_q", 10_000)
        self.assertGreater(pool.deviation_bps(), 100)

    def test_insurance_skim_not_avoidable_by_slicing(self):
        # 800,000 q total: exact skim is 20% of 0.05% = 80 q
        # however sliced; the carried residue stops each
        # slice flooring to zero. Fee conservation is exact
        # and reserves + insurance == deposits + input.
        for count, size in ((1, 800_000), (100, 8_000),
                            (1_000, 800)):
            pool = AmmPool("mSPY", Fraction(1), concentration=10)
            pool.add_liquidity("lp", 100_000_000, 100_000_000)
            for _ in range(count):
                quote = pool.swap("q_to_m", size)
                self.assertEqual(
                    quote.fee,
                    quote.insurance_fee + quote.lp_fee)
            self.assertEqual(pool.insurance_q, 80)
            self.assertEqual(pool.reserve_q + pool.insurance_q,
                             100_000_000 + 800_000)

    def test_uncorroborated_jump_halts_but_exit_stays_open(self):
        pool = make_pool()
        accepted = pool.update_oracle(Fraction(23, 10))  # +15%
        self.assertFalse(accepted)
        self.assertTrue(pool.halted)
        self.assertEqual(pool.oracle_price, PRICE)  # last good kept
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 10_000)
        with self.assertRaises(AmmError):
            pool.add_liquidity("lp2", 1_000, 2_000)
        out = pool.remove_liquidity("lp1", pool.shares["lp1"] // 2)
        self.assertGreater(out[0], 0)

    def test_corroborated_move_recentres(self):
        pool = make_pool()
        reserves = (pool.reserve_m, pool.reserve_q)
        accepted = pool.update_oracle(Fraction(23, 10), corroborated=True)
        self.assertTrue(accepted)
        self.assertFalse(pool.halted)
        self.assertEqual((pool.reserve_m, pool.reserve_q), reserves)
        self.assertLess(abs(pool.deviation_bps()), 1)

    def test_repeated_recentre_cycles_keep_arithmetic_bounded(self):
        # Exact-rational offsets compound denominators across
        # swap/recentre cycles (hundred-digit fractions within
        # 48 hourly cycles in phase2_run.py); integer minor-unit
        # virtual reserves keep k integral and the spot on peg.
        pool = make_pool()
        for cycle in range(200):
            price = Fraction(201, 100) if cycle % 2 == 0 \
                else Fraction(199, 100)
            self.assertTrue(
                pool.update_oracle(price, corroborated=True))
            self.assertLess(abs(pool.deviation_bps()), 1)
            pool.swap("q_to_m" if cycle % 2 == 0 else "m_to_q",
                      10_000)
            self.assertEqual(pool.k.denominator, 1)

    def test_recentring_beyond_range_refuses(self):
        pool = make_pool(concentration=2)
        # Oracle x100: offsets cannot express it; oracle still
        # updates (truth is truth), pool stays off-centre.
        accepted = pool.update_oracle(Fraction(200), corroborated=True)
        self.assertTrue(accepted)
        self.assertGreater(abs(pool.deviation_bps()), 1_000)
        with self.assertRaises(AmmError):
            pool.recentre()


class TestBreakerHaltLifting(unittest.TestCase):
    """Section 5.3 halt-lifting regime on the pool.

    Hand literals throughout: price 2, +15% is 23/10, clean
    means spread strictly under 100 bps corroborated, the
    vote needs 7-of-11 strictly more than 60 minutes after
    the trip minute.
    """

    def tripped_pool(self, minute=100):
        pool = make_pool()
        accepted = pool.update_oracle(Fraction(23, 10), minute=minute)
        self.assertFalse(accepted)
        return pool

    def test_trip_latches_record_and_keeps_last_good_oracle(self):
        pool = self.tripped_pool()
        self.assertTrue(pool.halted)
        self.assertEqual(pool.oracle_price, PRICE)
        self.assertEqual(pool.breaker_halt(),
                         {"trigger": "price_move",
                          "since_minute": 100, "clean_rounds": 0})
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 10_000)
        with self.assertRaises(AmmError):
            pool.add_liquidity("lp2", 1_000, 2_000)

    def test_single_corroborated_update_does_not_lift(self):
        # The old behaviour unhalted here; ORACLE_SPEC.md
        # section 5 lifts a halt only on two consecutive
        # clean rounds or the 7-of-11 vote, so the price
        # updates (ingestion is not trading) but trading
        # stays halted.
        pool = self.tripped_pool()
        accepted = pool.update_oracle(Fraction(23, 10),
                                      corroborated=True)
        self.assertTrue(accepted)
        self.assertEqual(pool.oracle_price, Fraction(23, 10))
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
        pool.swap("q_to_m", 10_000)  # trading reopened

    def test_dirty_round_and_exactly_100_bps_reset_count(self):
        pool = self.tripped_pool()
        pool.report_oracle_round(50, True)
        boundary = pool.report_oracle_round(100, True)
        # Exactly 100 bps does not trip, but is not clean.
        self.assertEqual(
            (boundary["clean"], boundary["clean_rounds"]),
            (False, 0))
        pool.report_oracle_round(99, True)
        uncorroborated = pool.report_oracle_round(50, False)
        self.assertEqual(
            (uncorroborated["clean"],
             uncorroborated["clean_rounds"]), (False, 0))
        pool.report_oracle_round(0, True)
        wide = pool.report_oracle_round(101, True)
        self.assertEqual(wide["clean_rounds"], 0)
        self.assertTrue(pool.halted)
        pool.report_oracle_round(10, True)
        lifted = pool.report_oracle_round(10, True)
        self.assertTrue(lifted["lifted"])
        self.assertFalse(pool.halted)

    def test_retrip_resets_count_but_keeps_original_start(self):
        pool = self.tripped_pool(minute=100)
        pool.report_oracle_round(50, True)
        pool.update_oracle(Fraction(23, 10), corroborated=True)
        # 27/10 is +17% from 23/10: a fresh tripping move.
        accepted = pool.update_oracle(Fraction(27, 10), minute=150)
        self.assertFalse(accepted)
        self.assertEqual(pool.oracle_price, Fraction(23, 10))
        self.assertEqual(pool.breaker_halt(),
                         {"trigger": "price_move",
                          "since_minute": 100, "clean_rounds": 0})
        # 61 minutes after the original trip lifts, even
        # though the re-trip was 11 minutes ago.
        vote = pool.lift_breaker_halt(7, 161)
        self.assertTrue(vote["lifted"])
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
        self.assertEqual(pool.oracle_price, PRICE)
        self.assertTrue(pool.halted)

    def test_exit_open_and_other_pool_unaffected_while_halted(self):
        pool = self.tripped_pool()
        other = AmmPool("mAAPL", Fraction(1))
        other.add_liquidity("lp", 1_000_000, 1_000_000)
        self.assertFalse(other.halted)
        other.swap("q_to_m", 10_000)
        out = pool.remove_liquidity("lp1", pool.shares["lp1"] // 2)
        self.assertGreater(out[0], 0)
        self.assertGreater(out[1], 0)
        self.assertTrue(pool.halted)  # exit does not lift either

    def test_rounds_and_vote_without_halt_are_noops(self):
        pool = make_pool()
        round_result = pool.report_oracle_round(50, True)
        self.assertEqual(
            (round_result["lifted"], round_result["reason"]),
            (False, "no active halt"))
        vote = pool.lift_breaker_halt(7, 10)
        self.assertEqual(vote["reason"], "no active halt")
        # No pre-arming: a later trip starts from zero rounds.
        pool.update_oracle(Fraction(23, 10), minute=20)
        self.assertEqual(pool.breaker_halt()["clean_rounds"], 0)



class TestBreakerTriggersInPool(unittest.TestCase):
    """Section 5.3 triggers two and three reach the pool.

    Hand literals: price 2; 21/10 is +5% (inside the move
    breaker); disagreement trips strictly above 100 bps;
    a fix trips strictly beyond its window (30 passes,
    31 trips against a 30-minute window). Corroboration
    overrides neither trigger.
    """

    def test_disagreement_100_passes_101_latches(self):
        pool = make_pool()
        accepted = pool.update_oracle(Fraction(21, 10),
                                      oracle_spread_bps=100)
        self.assertTrue(accepted)
        self.assertEqual(pool.oracle_price, Fraction(21, 10))
        self.assertFalse(pool.halted)
        accepted = pool.update_oracle(Fraction(11, 5),
                                      corroborated=True, minute=100,
                                      oracle_spread_bps=101)
        self.assertFalse(accepted)
        # The tripping print is not taken.
        self.assertEqual(pool.oracle_price, Fraction(21, 10))
        self.assertEqual(pool.breaker_halt(),
                         {"trigger": "oracle_disagreement",
                          "since_minute": 100, "clean_rounds": 0})
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 10_000)
        with self.assertRaises(AmmError):
            pool.add_liquidity("lp2", 1_000, 2_100)
        out = pool.remove_liquidity("lp1", pool.shares["lp1"] // 2)
        self.assertGreater(out[0], 0)  # exit never halts
        pool.report_oracle_round(50, True)
        lifted = pool.report_oracle_round(50, True)
        self.assertTrue(lifted["lifted"])
        self.assertFalse(pool.halted)

    def test_settlement_fix_at_window_passes_beyond_latches(self):
        pool = make_pool()
        accepted = pool.update_oracle(Fraction(21, 10),
                                      fix_delay_minutes=30,
                                      fix_window_minutes=30)
        self.assertTrue(accepted)
        self.assertFalse(pool.halted)
        accepted = pool.update_oracle(Fraction(11, 5),
                                      corroborated=True, minute=100,
                                      fix_delay_minutes=31,
                                      fix_window_minutes=30)
        self.assertFalse(accepted)
        self.assertEqual(pool.oracle_price, Fraction(21, 10))
        self.assertEqual(pool.breaker_halt(),
                         {"trigger": "settlement_fix",
                          "since_minute": 100, "clean_rounds": 0})
        vote = pool.lift_breaker_halt(7, 161)
        self.assertTrue(vote["lifted"])
        self.assertFalse(pool.halted)

    def test_trigger_order_price_then_disagreement_then_fix(self):
        pool = make_pool()
        # 23/10 is +15% uncorroborated, spread 101, fix 31/30:
        # the first trigger in the books' order is recorded.
        pool.update_oracle(Fraction(23, 10), minute=100,
                           oracle_spread_bps=101,
                           fix_delay_minutes=31,
                           fix_window_minutes=30)
        self.assertEqual(pool.breaker_halt()["trigger"],
                         "price_move")
        pool2 = make_pool()
        pool2.update_oracle(Fraction(21, 10), corroborated=True,
                            minute=100, oracle_spread_bps=101,
                            fix_delay_minutes=31,
                            fix_window_minutes=30)
        self.assertEqual(pool2.breaker_halt()["trigger"],
                         "oracle_disagreement")

    def test_retrip_by_disagreement_resets_count_keeps_start(self):
        pool = make_pool()
        pool.update_oracle(Fraction(23, 10), minute=100)
        pool.report_oracle_round(50, True)  # one clean banked
        accepted = pool.update_oracle(Fraction(2), minute=150,
                                      oracle_spread_bps=101)
        self.assertFalse(accepted)
        self.assertEqual(pool.breaker_halt(),
                         {"trigger": "price_move",
                          "since_minute": 100, "clean_rounds": 0})
        vote = pool.lift_breaker_halt(7, 161)
        self.assertTrue(vote["lifted"])

    def test_malformed_trigger_inputs_refuse_without_latching(self):
        pool = make_pool()
        for kwargs in ({"oracle_spread_bps": -1},
                       {"oracle_spread_bps": True},
                       {"oracle_spread_bps": "101"},
                       {"oracle_spread_bps": 101.0},
                       {"fix_delay_minutes": 31},
                       {"fix_window_minutes": 30},
                       {"fix_delay_minutes": -1,
                        "fix_window_minutes": 30},
                       {"fix_delay_minutes": 31,
                        "fix_window_minutes": True}):
            with self.assertRaises(AmmError):
                # A tripping price move rides along: the
                # malformed input still refuses, nothing latches.
                pool.update_oracle(Fraction(23, 10), minute=100,
                                   **kwargs)
            self.assertFalse(pool.halted)
            self.assertIsNone(pool.breaker_halt())
            self.assertEqual(pool.oracle_price, PRICE)

    def test_malformed_input_preserves_banked_clean_round(self):
        pool = make_pool()
        pool.update_oracle(Fraction(23, 10), minute=100)
        pool.report_oracle_round(50, True)
        before = pool.breaker_halt()
        with self.assertRaises(AmmError):
            pool.update_oracle(Fraction(2),
                               oracle_spread_bps="wide")
        self.assertEqual(pool.breaker_halt(), before)


class TestRouter(unittest.TestCase):
    def test_backstop_math(self):
        # Mint: 100,000 q at price 2, 0.10% fee -> 49,950 m.
        self.assertEqual(backstop_out("q_to_m", 100_000, PRICE), 49_950)
        # Redeem: 50,000 m at price 2, 0.10% fee -> 99,900 q.
        self.assertEqual(backstop_out("m_to_q", 50_000, PRICE), 99_900)

    def test_router_picks_amm_when_deep(self):
        pool = make_pool()
        routed = quote_router(pool, "q_to_m", 10_000)
        self.assertEqual(routed.path, "amm")  # 5 bps beats 10 bps
        self.assertGreaterEqual(routed.amount_out, routed.backstop_out)

    def test_router_picks_backstop_when_pool_thin(self):
        pool = make_pool(concentration=1, amount_m=10_000)
        routed = quote_router(pool, "q_to_m", 100_000)
        self.assertEqual(routed.path, "mint")
        self.assertEqual(routed.amount_out, routed.backstop_out)

    def test_router_picks_backstop_when_halted(self):
        pool = make_pool()
        pool.update_oracle(Fraction(23, 10))  # trips breaker
        routed = quote_router(pool, "m_to_q", 10_000)
        self.assertEqual(routed.path, "redeem")


class TestAdversarialMaintenance20261218Core(unittest.TestCase):
    """AMM core probe, 2026-12-18: signed guard, honest router.

    Hand numbers: concentration 1, 1,000,000/1,000,000 at
    oracle 1, corroborated oracle 1.05 leaves spot -476.2 bps
    (recentring cannot express it with no virtual depth).
    Buying 48,000 q used to land at +459.8 bps and pass,
    because 459.8 < 476.2 in absolute value.
    """

    def _off_peg(self):
        pool = AmmPool("mSPY", Fraction(1), concentration=1)
        pool.add_liquidity("lp", 1_000_000, 1_000_000)
        pool.update_oracle(Fraction(105, 100), corroborated=True)
        self.assertLess(pool.deviation_bps(), -476)
        return pool

    def test_corrective_exemption_cannot_flip_the_peg(self):
        pool = self._off_peg()
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 48_000)  # would land +459.8 bps
        self.assertEqual((pool.reserve_m, pool.reserve_q),
                         (1_000_000, 1_000_000))

    def test_same_side_correction_and_crossing_within_cap_pass(self):
        pool = self._off_peg()
        pool.swap("q_to_m", 10_000)      # still far under, same side
        self.assertLess(pool.deviation_bps(), -100)
        pool = self._off_peg()
        pool.swap("q_to_m", 26_000)      # crosses, lands +25.3 bps
        self.assertGreater(pool.deviation_bps(), 0)
        self.assertLessEqual(pool.deviation_bps(), 100)

    def test_router_never_names_a_guard_refused_amm(self):
        # Seeded exactly 100 bps under the oracle: 200,000 q
        # quotes 99,950 m on the AMM (mint: 99,900) but lands
        # +100.9 bps, so swap() refuses it. The router used to
        # name the AMM anyway.
        pool = AmmPool("mSPY", Fraction(2), concentration=10)
        pool.add_liquidity("lp", 1_000_000, 1_980_000)
        routed = quote_router(pool, "q_to_m", 200_000)
        self.assertEqual(routed.amm_quote.amount_out, 99_950)
        self.assertEqual(routed.path, "mint")
        self.assertEqual(routed.amount_out, 99_900)
        with self.assertRaises(AmmError):
            pool.swap("q_to_m", 200_000)

    def test_halted_mint_is_refused_redeem_stays_open(self):
        # Section 5.3 halts minting and trading; redemption
        # never halts. The router used to quote a 49,950 mint
        # straight through a latched breaker.
        pool = make_pool()
        pool.update_oracle(Fraction(23, 10))  # trips breaker
        self.assertTrue(pool.halted)
        with self.assertRaises(AmmError):
            quote_router(pool, "q_to_m", 100_000)
        self.assertEqual(quote_router(pool, "m_to_q", 100_000).path,
                         "redeem")

    def test_garbage_direction_and_all_dust_route_refused(self):
        pool = make_pool()
        with self.assertRaises(AmmError):
            backstop_out("SELL_EVERYTHING", 100_000, PRICE)
        with self.assertRaises(AmmError):
            quote_router(pool, "SELL_EVERYTHING", 100_000)
        with self.assertRaises(AmmError):
            quote_router(pool, "q_to_m", 1)  # every path pays 0

    def test_remove_liquidity_malformed_provider_is_amm_error(self):
        pool = make_pool()
        with self.assertRaises(AmmError):
            pool.remove_liquidity(["lp1"], 1)

class TestWhitespaceIdentities(unittest.TestCase):
    """Amendment 15: a padded or blank provider is not a second LP.

    Shares are keyed on the raw provider string, so "lp1 " minted
    a separate share identity from "lp1" and " " was an LP.
    """

    def test_padded_and_blank_provider_refused(self):
        pool = make_pool()
        for bad in ("lp1 ", " lp1", " ", ""):
            with self.assertRaises(AmmError):
                pool.add_liquidity(bad, 1_000, 2_000)
            with self.assertRaises(AmmError):
                pool.remove_liquidity(bad, 1)
        self.assertEqual(sorted(pool.shares), ["lp1"])


if __name__ == "__main__":
    unittest.main()
