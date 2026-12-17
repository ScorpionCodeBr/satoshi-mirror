#!/usr/bin/env python3
"""AMM pools wired into the systemic BTC halt (ORACLE_SPEC s.7).

One ``decisions.SystemicBtcHalt`` shared by pools and books:
a BTC-leg trip reported to any pool halts trading/deposits
in every wired pool and minting in the wired book, exits
never halt, and clean BTC rounds / a 7-of-11 vote lift it
for all. Symbol halts stay per pool.

Hand literals: BTC US$ 47,500 (4,750,000 cents); +20% print
5,700,000; exactly +10% is 5,225,000 (does not trip);
mSPY pool centred at 2 qBTC-minor per mSPY-minor.
"""

import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "prototype"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from amm import AmmError, AmmPool  # noqa: E402
from amm_ranges import RangePool  # noqa: E402
from amm_router import TierRouter  # noqa: E402
from amm_testnet import AmmTestnet  # noqa: E402
from prototype.mirror_chain import (  # noqa: E402
    MirrorChain, MirrorChainError)

BTC = 4_750_000
BTC_UP_20 = 5_700_000
BTC_UP_10 = 5_225_000


def make_pool(symbol="mSPY", price=Fraction(2), halt=None):
    pool = AmmPool(symbol, price, systemic_btc_halt=halt)
    pool.add_liquidity("lp", 1_000_000, int(1_000_000 * price))
    return pool


class PoolBtcLeg(unittest.TestCase):
    def test_btc_move_trips_shared_halt_books_and_pools(self):
        spot = MirrorChain()
        spy = make_pool(halt=spot.systemic_btc_halt)
        aapl = make_pool("mAAPL", Fraction(1),
                         halt=spot.systemic_btc_halt)
        self.assertTrue(spy.update_oracle(
            Fraction(2), btc_usd_cents=BTC))
        self.assertFalse(spy.update_oracle(
            Fraction(2), minute=1_000, btc_usd_cents=BTC_UP_20))
        self.assertEqual(spy.btc_breaker_halt()["trigger"],
                         "btc_price_move")
        self.assertTrue(spy.halted)
        self.assertTrue(aapl.halted)
        with self.assertRaises(AmmError):
            aapl.swap("q_to_m", 10_000)
        with self.assertRaises(AmmError):
            aapl.add_liquidity("lp2", 1_000, 1_000)
        with self.assertRaises(MirrorChainError):
            spot.mint("alice", "mSPY", "A", 1_000_000, BTC, 68_000)
        # Exits never consult the halt.
        out_m, _out_q = aapl.remove_liquidity("lp", 1_000)
        self.assertGreater(out_m, 0)
        # Two clean BTC rounds reported to the other pool lift
        # it for both pools and the book; one does not.
        aapl.report_btc_oracle_round(99, True)
        self.assertTrue(spy.halted)
        aapl.report_btc_oracle_round(99, True)
        self.assertFalse(spy.halted)
        self.assertFalse(aapl.halted)
        self.assertIsNone(spy.halt_reason)
        spot.mint("alice", "mSPY", "A", 1_000_000, BTC, 68_000)
        spot.conservation_check()

    def test_exactly_10pct_and_corroborated_move_pass(self):
        pool = make_pool()
        pool.update_oracle(Fraction(2), btc_usd_cents=BTC)
        self.assertTrue(pool.update_oracle(
            Fraction(2), btc_usd_cents=BTC_UP_10))
        self.assertFalse(pool.halted)
        # Reference moved to 5,225,000: a corroborated jump to
        # 6,270,000 (+20%) is accepted and re-references, so
        # the same print again is no move at all.
        self.assertTrue(pool.update_oracle(
            Fraction(2), btc_usd_cents=6_270_000,
            btc_corroborated=True))
        self.assertTrue(pool.update_oracle(
            Fraction(2), btc_usd_cents=6_270_000))
        self.assertFalse(pool.halted)

    def test_btc_disagreement_boundary(self):
        pool = make_pool()
        self.assertTrue(pool.update_oracle(
            Fraction(2), btc_spread_bps=100))
        self.assertFalse(pool.update_oracle(
            Fraction(2), minute=10, btc_spread_bps=101))
        self.assertEqual(pool.btc_breaker_halt()["trigger"],
                         "btc_oracle_disagreement")
        # Symbol rounds never lift the systemic halt.
        pool.report_oracle_round(99, True)
        pool.report_oracle_round(99, True)
        self.assertTrue(pool.halted)

    def test_both_scopes_latch_and_lift_independently(self):
        pool = make_pool()
        pool.update_oracle(Fraction(2), btc_usd_cents=BTC)
        # Asset +20% uncorroborated and BTC +20% in one update.
        self.assertFalse(pool.update_oracle(
            Fraction(12, 5), minute=1_000,
            btc_usd_cents=BTC_UP_20))
        self.assertEqual(pool.breaker_halt()["trigger"],
                         "price_move")
        self.assertEqual(pool.btc_breaker_halt()["trigger"],
                         "btc_price_move")
        self.assertEqual(pool.oracle_price, Fraction(2))
        pool.report_btc_oracle_round(99, True)
        pool.report_btc_oracle_round(99, True)
        self.assertIsNone(pool.btc_breaker_halt())
        self.assertTrue(pool.halted)  # symbol halt remains
        pool.report_oracle_round(99, True)
        pool.report_oracle_round(99, True)
        self.assertFalse(pool.halted)

    def test_symbol_trip_still_advances_clean_btc_reference(self):
        # Regression (Phase 2 driver, 2026-12-17): an asset
        # update refused during a corroborated +20% BTC move
        # kept the pre-move BTC reference, so the next true
        # print near the corroborated level tripped the
        # systemic halt on a stale reference. A BTC leg that
        # did not itself trip advances the reference; a BTC
        # leg that tripped never does.
        for pool in (make_pool(),
                     RangePool("mSPY", Fraction(2),
                               fee_tier_bps=5)):
            if isinstance(pool, RangePool):
                pool.add_position("lp", Fraction(1), Fraction(4),
                                  1_000_000)
            pool.update_oracle(Fraction(2), btc_usd_cents=BTC)
            price_before = pool.oracle_price
            self.assertFalse(pool.update_oracle(
                Fraction(12, 5), minute=1_000,
                btc_usd_cents=BTC_UP_20, btc_corroborated=True))
            self.assertIsNotNone(pool.breaker_halt())
            self.assertIsNone(pool.btc_breaker_halt())
            self.assertEqual(pool.oracle_price, price_before)
            pool.report_oracle_round(99, True)
            pool.report_oracle_round(99, True)
            self.assertFalse(pool.halted)
            # Same BTC level, now uncorroborated: judged
            # against the advanced reference, it passes.
            self.assertTrue(pool.update_oracle(
                Fraction(2), minute=1_060,
                btc_usd_cents=BTC_UP_20))
            self.assertFalse(pool.halted)
        pool = make_pool()
        pool.update_oracle(Fraction(2), btc_usd_cents=BTC)
        self.assertFalse(pool.update_oracle(
            Fraction(2), minute=1_000, btc_usd_cents=BTC_UP_20))
        pool.report_btc_oracle_round(99, True)
        pool.report_btc_oracle_round(99, True)
        # The tripping print was not accepted as reference:
        # reporting it again trips again.
        self.assertFalse(pool.update_oracle(
            Fraction(2), minute=1_060, btc_usd_cents=BTC_UP_20))
        self.assertIsNotNone(pool.btc_breaker_halt())

    def test_vote_lift_after_strictly_more_than_an_hour(self):
        pool = make_pool()
        pool.update_oracle(Fraction(2), btc_usd_cents=BTC)
        pool.update_oracle(Fraction(2), minute=1_000,
                           btc_usd_cents=BTC_UP_20)
        self.assertFalse(
            pool.lift_btc_breaker_halt(7, 1_060)["lifted"])
        self.assertTrue(pool.halted)
        self.assertTrue(
            pool.lift_btc_breaker_halt(7, 1_061)["lifted"])
        self.assertFalse(pool.halted)

    def test_malformed_btc_inputs_latch_and_mutate_nothing(self):
        pool = make_pool()
        pool.update_oracle(Fraction(2), btc_usd_cents=BTC)
        for kwargs in ({"btc_usd_cents": 0},
                       {"btc_usd_cents": True},
                       {"btc_usd_cents": 4_750_000.0},
                       {"btc_spread_bps": -1},
                       {"btc_corroborated": "yes"}):
            with self.assertRaises(AmmError):
                # Beside an asset move that would trip: the
                # malformed input still refuses everything.
                pool.update_oracle(Fraction(12, 5), **kwargs)
            self.assertFalse(pool.halted)
            self.assertEqual(pool.oracle_price, Fraction(2))

    def test_malformed_wiring_refused(self):
        for bad in (object(), {"trigger": "btc_price_move"}, 7):
            with self.assertRaises(AmmError):
                AmmPool("mSPY", Fraction(2), systemic_btc_halt=bad)
            with self.assertRaises(AmmError):
                RangePool("mSPY", Fraction(2),
                          systemic_btc_halt=bad)
            with self.assertRaises(AmmError):
                AmmTestnet(systemic_btc_halt=bad)

    def test_range_pool_private_halt_exit_open(self):
        pool = RangePool("mSPY", Fraction(2), fee_tier_bps=5)
        pid, _m, _q = pool.add_position(
            "lp", Fraction(1), Fraction(4), 1_000_000)
        pool.update_oracle(Fraction(2), btc_usd_cents=BTC)
        self.assertFalse(pool.update_oracle(
            Fraction(2), minute=5, btc_spread_bps=101))
        with self.assertRaises(AmmError):
            pool.add_position("lp2", Fraction(1), Fraction(4),
                              1_000)
        out_m, _out_q = pool.remove_position("lp", pid)
        self.assertGreater(out_m, 0)


class RouterAndTestnetWiring(unittest.TestCase):
    def test_router_broadcast_round_counts_once_per_shared_halt(self):
        spot = MirrorChain()
        pools = []
        for tier in (5, 30):
            pool = RangePool(
                "mSPY", Fraction(2), fee_tier_bps=tier,
                systemic_btc_halt=spot.systemic_btc_halt)
            pool.add_position("lp", Fraction(1), Fraction(4),
                              1_000_000)
            pools.append(pool)
        router = TierRouter(pools)
        router.update_oracle(Fraction(2), btc_usd_cents=BTC)
        accepted = router.update_oracle(
            Fraction(2), minute=1_000, btc_usd_cents=BTC_UP_20)
        self.assertEqual(accepted, {5: False, 30: False})
        self.assertTrue(all(p.halted for p in pools))
        # One broadcast clean round is one round, not one per
        # tier: the halt must survive it.
        router.report_btc_oracle_round(99, True)
        self.assertTrue(all(p.halted for p in pools))
        router.report_btc_oracle_round(99, True)
        self.assertFalse(any(p.halted for p in pools))

    def test_router_rollback_keeps_shared_halt_identity(self):
        spot = MirrorChain()
        pool = RangePool(
            "mSPY", Fraction(2), fee_tier_bps=5,
            systemic_btc_halt=spot.systemic_btc_halt)
        pool.add_position("lp", Fraction(1), Fraction(4),
                          1_000_000)
        router = TierRouter([pool])

        def boom(*_args, **_kwargs):
            raise AmmError("injected leg failure")

        pool.swap = boom
        with self.assertRaises(AmmError):
            router.swap("q_to_m", 10_000)
        self.assertIs(pool.systemic_btc_halt,
                      spot.systemic_btc_halt)

    def test_testnet_one_btc_trip_halts_every_pool(self):
        spot = MirrorChain()
        net = AmmTestnet(systemic_btc_halt=spot.systemic_btc_halt)
        net.deploy_launch_pools(
            {"mSPY": Fraction(2), "mAAPL": Fraction(1),
             "mPETR4": Fraction(1, 2)})
        net.add_liquidity("mSPY", "lp", 1_000_000, 2_000_000)
        net.add_liquidity("mAAPL", "lp", 1_000_000, 1_000_000)
        net.add_liquidity("mPETR4", "lp", 1_000_000, 500_000)
        net.update_oracle("mSPY", Fraction(2), btc_usd_cents=BTC)
        self.assertFalse(net.update_oracle(
            "mSPY", Fraction(2), minute=1_000,
            btc_usd_cents=BTC_UP_20))
        status = net.status()
        self.assertEqual(status["halted"],
                         ["mAAPL", "mPETR4", "mSPY"])
        self.assertEqual(status["btc_breaker_halt"]["trigger"],
                         "btc_price_move")
        with self.assertRaises(AmmError):
            net.swap("mAAPL", "q_to_m", 10_000)
        out_m, _out_q = net.remove_liquidity("mAAPL", "lp", 1_000)
        self.assertGreater(out_m, 0)
        net.report_btc_oracle_round(99, True)
        self.assertEqual(net.status()["halted"],
                         ["mAAPL", "mPETR4", "mSPY"])
        net.report_btc_oracle_round(99, True)
        self.assertEqual(net.status()["halted"], [])
        self.assertIsNone(net.btc_breaker_halt())

    def test_testnet_cross_rollback_keeps_shared_identity(self):
        net = AmmTestnet()
        net.deploy_launch_pools(
            {"mSPY": Fraction(2), "mAAPL": Fraction(1),
             "mPETR4": Fraction(1, 2)})
        net.add_liquidity("mSPY", "lp", 1_000_000, 2_000_000)
        net.add_liquidity("mAAPL", "lp", 1_000_000, 1_000_000)
        with self.assertRaises(AmmError):
            net.swap_cross("mSPY", "mAAPL", 10_000,
                           min_out=10 ** 12)
        for pool in net.pools.values():
            self.assertIs(pool.systemic_btc_halt,
                          net.systemic_btc_halt)


if __name__ == "__main__":
    unittest.main()
