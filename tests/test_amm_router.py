#!/usr/bin/env python3
"""Tests for prototype/amm_router.py (multi-tier routing)."""

import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

from amm import AmmError  # noqa: E402
from amm_ranges import RangePool  # noqa: E402
from amm_router import TierRouter  # noqa: E402

SQRT = Fraction(2)                    # price 4 qBTC per mASSET
WIDE = (Fraction(1), Fraction(4))     # on every tier grid


def make_pool(tier, liquidity=1_000_000):
    pool = RangePool("mSPY", SQRT, fee_tier_bps=tier)
    pool.add_position("lp", *WIDE, liquidity)
    return pool


def state(pool):
    return (pool.reserve_m, pool.reserve_q, pool.insurance_m,
            pool.insurance_q, pool.sqrt_price, pool.halted,
            {pid: (p.fees_owed_m, p.fees_owed_q)
             for pid, p in pool.positions.items()})


class TestConstruction(unittest.TestCase):
    def test_router_validation(self):
        with self.assertRaises(AmmError):
            TierRouter([])
        with self.assertRaises(AmmError):
            TierRouter([make_pool(5), make_pool(5)])  # duplicate tier
        other = RangePool("mAAPL", SQRT, fee_tier_bps=30)
        with self.assertRaises(AmmError):
            TierRouter([make_pool(5), other])         # mixed symbol
        moved = RangePool("mSPY", Fraction(3), fee_tier_bps=30)
        with self.assertRaises(AmmError):
            TierRouter([make_pool(5), moved])         # oracle mismatch
        router = TierRouter([make_pool(30), make_pool(5)])
        self.assertEqual(router.tiers, (5, 30))
        self.assertEqual(router.symbol, "mSPY")
        with self.assertRaises(AmmError):
            router.pool(100)


class TestQuoting(unittest.TestCase):
    def test_small_trade_takes_cheapest_tier_whole(self):
        router = TierRouter([make_pool(5, 100_000_000),
                             make_pool(100, 100_000_000)])
        route = router.quote("q_to_m", 10_000)
        self.assertEqual([leg.fee_tier_bps for leg in route.legs], [5])
        self.assertEqual(route.split_gain, 0)
        self.assertEqual(route.best_single_tier_bps, 5)
        self.assertEqual(route.amount_out, route.best_single_out)
        self.assertEqual(route.refused, ())

    def test_quote_mutates_nothing(self):
        pools = [make_pool(5), make_pool(30)]
        router = TierRouter(pools)
        before = [state(p) for p in pools]
        router.quote("q_to_m", 10_000)
        self.assertEqual([state(p) for p in pools], before)

    def test_split_beats_single_on_price_impact(self):
        # Identical depth at 5 and 30 bps: whole-size in the
        # cheap pool moves its price twice as far as a split,
        # and the impact saved beats the dearer fee on part.
        router = TierRouter([make_pool(5, 10_000_000),
                             make_pool(30, 10_000_000)])
        route = router.quote("q_to_m", 100_000)
        self.assertEqual(len(route.legs), 2)
        self.assertGreater(route.split_gain, 0)
        self.assertEqual(route.amount_out,
                         route.best_single_out + route.split_gain)
        self.assertEqual(sum(leg.amount_in for leg in route.legs),
                         100_000)
        self.assertEqual(route.total_fee,
                         sum(leg.quote.fee for leg in route.legs))

    def test_split_stays_inside_depeg_guard_single_cannot(self):
        # Whole size breaches the 1% guard in either pool; each
        # split leg stays inside it, so the route exists only
        # as a split and both singles are reported refused.
        router = TierRouter([make_pool(5, 10_000_000),
                             make_pool(30, 10_000_000)])
        route = router.quote("q_to_m", 190_000)  # default 100 bps
        self.assertEqual(len(route.legs), 2)
        self.assertIsNone(route.best_single_tier_bps)
        self.assertEqual(route.best_single_out, 0)
        self.assertEqual({tier for tier, _ in route.refused}, {5, 30})
        for _, reason in route.refused:
            self.assertIn("depeg guard", reason)

    def test_halted_pool_excluded_not_silent(self):
        cheap, dear = make_pool(5), make_pool(100)
        cheap.update_oracle(Fraction(5, 2))  # >10%, uncorroborated
        self.assertTrue(cheap.halted)
        router = TierRouter([cheap, dear])
        route = router.quote("q_to_m", 10_000)
        self.assertEqual([leg.fee_tier_bps for leg in route.legs],
                         [100])
        self.assertEqual([tier for tier, _ in route.refused], [5])
        self.assertIn("halted", route.refused[0][1])

    def test_no_route_explains_every_tier(self):
        router = TierRouter([make_pool(5), make_pool(30)])
        with self.assertRaises(AmmError) as ctx:
            router.quote("q_to_m", 10**12, max_deviation_bps=100_000)
        self.assertIn("no route", str(ctx.exception))
        self.assertIn("5 bps", str(ctx.exception))
        self.assertIn("30 bps", str(ctx.exception))

    def test_bad_inputs_refused(self):
        router = TierRouter([make_pool(5)])
        with self.assertRaises(AmmError):
            router.quote("sideways", 100)
        with self.assertRaises(AmmError):
            router.quote("q_to_m", 0)
        with self.assertRaises(AmmError):
            router.quote("q_to_m", 100, split_steps=1)

    def test_split_steps_above_declared_cap_refused_before_work(self):
        # Amendment 18: split_steps was judged only from below
        # (minimum 2), so the pair-split grid grew without bound
        # -- 20,000 steps took ~88 s for the same output 20 steps
        # produced in ~0.2 s. Above the declared cap the quote
        # and the swap refuse before evaluating any leg, with
        # pool state unchanged; exactly at the cap still quotes.
        pools = [make_pool(5, 10_000_000), make_pool(30, 10_000_000)]
        router = TierRouter(pools)
        before = [state(p) for p in pools]
        for hostile in (101, 20_000, 10**9):
            with self.assertRaises(AmmError):
                router.quote("q_to_m", 100_000, split_steps=hostile)
            with self.assertRaises(AmmError):
                router.swap("q_to_m", 100_000, split_steps=hostile)
        self.assertEqual([state(p) for p in pools], before)
        at_cap = router.quote("q_to_m", 100_000, split_steps=100)
        self.assertGreater(at_cap.amount_out, 0)


class TestExecution(unittest.TestCase):
    def test_swap_executes_quote_exactly(self):
        pools = [make_pool(5, 10_000_000), make_pool(30, 10_000_000)]
        router = TierRouter(pools)
        quoted = router.quote("q_to_m", 190_000)
        route = router.swap("q_to_m", 190_000)
        self.assertEqual(route.amount_out, quoted.amount_out)
        for leg in route.legs:
            pool = router.pool(leg.fee_tier_bps)
            self.assertEqual(pool.insurance_q, leg.quote.insurance_fee)
            self.assertGreater(pool.spot_price(), 4)

    def test_min_out_refusal_leaves_state_unchanged(self):
        pools = [make_pool(5), make_pool(30)]
        router = TierRouter(pools)
        before = [state(p) for p in pools]
        with self.assertRaises(AmmError):
            router.swap("q_to_m", 10_000, min_out=10**9)
        self.assertEqual([state(p) for p in pools], before)

    def test_failed_leg_rolls_back_every_pool(self):
        pools = [make_pool(5, 10_000_000), make_pool(30, 10_000_000)]
        router = TierRouter(pools)
        before = [state(p) for p in pools]

        def boom(*args, **kwargs):
            raise AmmError("simulated leg failure")

        pools[1].swap = boom  # second leg fails after the first ran
        with self.assertRaises(AmmError):
            router.swap("q_to_m", 190_000)
        del pools[1].swap
        self.assertEqual([state(p) for p in pools], before)

    def test_oracle_broadcast_halts_together_clean_rounds_lift(self):
        # Renamed from "...halts_and_clears_together": under
        # the section 5.3 halt-lifting regime a corroborated
        # update no longer clears a latched halt -- only two
        # consecutive clean rounds (or the 7-of-11 vote) do.
        pools = [make_pool(5), make_pool(30)]
        router = TierRouter(pools)
        accepted = router.update_oracle(Fraction(5, 2), minute=100)
        self.assertEqual(accepted, {5: False, 30: False})
        self.assertTrue(all(p.halted for p in pools))
        accepted = router.update_oracle(Fraction(5, 2),
                                        corroborated=True)
        self.assertEqual(accepted, {5: True, 30: True})
        self.assertEqual({p.oracle_price for p in pools},
                         {Fraction(25, 4)})
        self.assertTrue(all(p.halted for p in pools))
        with self.assertRaises(AmmError):
            router.report_oracle_round(-1, True)
        self.assertTrue(all(p.halted for p in pools))
        first = router.report_oracle_round(50, True)
        self.assertEqual(
            {tier: r["clean_rounds"] for tier, r in first.items()},
            {5: 1, 30: 1})
        self.assertTrue(all(p.halted for p in pools))
        second = router.report_oracle_round(50, True)
        self.assertTrue(all(r["lifted"] for r in second.values()))
        self.assertTrue(all(not p.halted for p in pools))

    def test_trigger_inputs_broadcast_to_every_tier(self):
        pools = [make_pool(5), make_pool(30)]
        router = TierRouter(pools)
        # Exactly 100 bps passes on every tier.
        accepted = router.update_oracle(Fraction(2),
                                        oracle_spread_bps=100)
        self.assertEqual(accepted, {5: True, 30: True})
        self.assertTrue(all(not p.halted for p in pools))
        # 101 bps latches every tier, corroboration or not,
        # and the tripping print is taken by none.
        accepted = router.update_oracle(Fraction(21, 10),
                                        corroborated=True,
                                        minute=100,
                                        oracle_spread_bps=101)
        self.assertEqual(accepted, {5: False, 30: False})
        self.assertTrue(all(p.halted for p in pools))
        self.assertEqual({p.oracle_price for p in pools}, {4})
        self.assertEqual(
            {p.breaker_halt()["trigger"] for p in pools},
            {"oracle_disagreement"})
        router.report_oracle_round(50, True)
        router.report_oracle_round(50, True)
        self.assertTrue(all(not p.halted for p in pools))
        # A settlement fix beyond its window broadcasts too.
        accepted = router.update_oracle(Fraction(2), minute=200,
                                        fix_delay_minutes=31,
                                        fix_window_minutes=30)
        self.assertEqual(accepted, {5: False, 30: False})
        self.assertEqual(
            {p.breaker_halt()["trigger"] for p in pools},
            {"settlement_fix"})

    def test_malformed_trigger_broadcast_mutates_no_tier(self):
        pools = [make_pool(5), make_pool(30)]
        router = TierRouter(pools)
        before = [state(p) for p in pools]
        for kwargs in ({"oracle_spread_bps": -1},
                       {"fix_delay_minutes": 31}):
            with self.assertRaises(AmmError):
                router.update_oracle(Fraction(5, 2), minute=100,
                                     **kwargs)
            self.assertEqual([state(p) for p in pools], before)


class TestAdversarialMaintenance20261218(unittest.TestCase):
    """Unusable tier must not poison the equal split (2026-12-18).

    Hand literals: three funded tiers (1/5/30 bps, L=10,000,000
    each, sqrt 2) take 270,000 q only as a 90,000-each split
    inside the 100 bps guard (any pair leg is >= 135,000 and
    breaches it), out 67,116. Adding a fourth 100 bps tier,
    empty or dust, used to erase that route entirely -- the
    only equal split tried included the unusable pool, whose
    leg dropped the whole candidate: "no route" for a trade
    the funded tiers could serve.
    """

    def _funded(self):
        return [make_pool(tier, 10_000_000) for tier in (1, 5, 30)]

    def test_empty_tier_does_not_erase_funded_equal_split(self):
        route = TierRouter(
            self._funded()
            + [RangePool("mSPY", SQRT, fee_tier_bps=100)]
        ).quote("q_to_m", 270_000)
        self.assertEqual(route.amount_out, 67_116)
        self.assertEqual(
            [(leg.fee_tier_bps, leg.amount_in) for leg in route.legs],
            [(1, 90_000), (5, 90_000), (30, 90_000)])

    def test_dust_tier_does_not_erase_funded_equal_split(self):
        dust = RangePool("mSPY", SQRT, fee_tier_bps=100)
        dust.add_position("lp", *WIDE, 1)
        router = TierRouter(self._funded() + [dust])
        route = router.swap("q_to_m", 270_000)  # executes, too
        self.assertEqual(route.amount_out, 67_116)
        self.assertEqual([leg.fee_tier_bps for leg in route.legs],
                         [1, 5, 30])
        self.assertEqual(dust.sqrt_price, SQRT)  # untouched

    def test_tier_lookup_rejects_bool_and_float(self):
        router = TierRouter([make_pool(1)])
        for bad in (True, 1.0, "1"):
            with self.assertRaises(AmmError):
                router.pool(bad)
        self.assertEqual(router.pool(1).fee_tier_bps, 1)



class TestSignedDepegGuard20261218(unittest.TestCase):
    """A peg-flipping leg is ineligible, not quoted (2026-12-18).

    Same hand numbers as the ranges probe: spot -481.9 bps,
    80,000 q would land +294.4 bps. The old absolute rule made
    the leg eligible here while swap() -- once signed -- would
    refuse it; quote and execution must agree.
    """

    def test_peg_flip_leg_has_no_route(self):
        pool = make_pool(5)
        pool.update_oracle(Fraction(205, 100), corroborated=True)
        self.assertLess(pool.deviation_bps(), -481)
        router = TierRouter([pool])
        with self.assertRaises(AmmError) as caught:
            router.quote("q_to_m", 80_000)
        self.assertIn("depeg guard", str(caught.exception))
        # Same-side correction still routes.
        self.assertGreater(router.quote("q_to_m", 20_000).amount_out, 0)

if __name__ == "__main__":
    unittest.main()
