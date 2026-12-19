#!/usr/bin/env python3
"""Tests for prototype/amm_testnet.py (emulated first pools)."""

import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

from amm import AmmError  # noqa: E402
from amm_testnet import (  # noqa: E402
    EXPANSION_SYMBOLS, FIRST_SIX_SYMBOLS, LAUNCH_SYMBOLS,
    SECOND_WAVE_SYMBOLS, AmmTestnet, launch_prices_from_usd,
)

# Round-number qBTC prices: mSPY 2, mAAPL 1, mPETR4 1/2.
PRICES = {"mSPY": Fraction(2), "mAAPL": Fraction(1),
          "mPETR4": Fraction(1, 2)}


def make_testnet():
    net = AmmTestnet()
    net.deploy_launch_pools(PRICES)
    net.add_liquidity("mSPY", "lp", 1_000_000, 2_000_000)
    net.add_liquidity("mAAPL", "lp", 1_000_000, 1_000_000)
    net.add_liquidity("mPETR4", "lp", 1_000_000, 500_000)
    return net


class TestDeployment(unittest.TestCase):
    def test_launch_set_is_exactly_the_roadmap_three(self):
        net = AmmTestnet()
        pools = net.deploy_launch_pools(PRICES)
        self.assertEqual(sorted(pools), sorted(LAUNCH_SYMBOLS))
        with self.assertRaises(AmmError):
            net.deploy("mSPY", Fraction(2))  # duplicate
        with self.assertRaises(AmmError):
            net.pool("mNVDA")  # not deployed

    def test_partial_or_extra_launch_set_deploys_nothing(self):
        net = AmmTestnet()
        with self.assertRaises(AmmError):
            net.deploy_launch_pools({"mSPY": Fraction(2)})
        with self.assertRaises(AmmError):
            net.deploy_launch_pools(
                dict(PRICES, mVALE3=Fraction(1)))
        self.assertEqual(net.pools, {})

    def test_bad_price_deploys_nothing(self):
        net = AmmTestnet()
        with self.assertRaises(AmmError):
            net.deploy_launch_pools(dict(PRICES, mAAPL=1.0))
        self.assertEqual(net.pools, {})

    def test_launch_prices_from_usd_exact(self):
        # ASSET_REGISTRY.md 8 Dec 2026 closes over a round BTC/USD.
        prices = launch_prices_from_usd(
            {"mSPY": Fraction(72436, 100),
             "mAAPL": Fraction(35405, 100)},
            Fraction(50_000))
        self.assertEqual(prices["mSPY"], Fraction(72436, 5_000_000))
        with self.assertRaises(AmmError):
            launch_prices_from_usd({"mSPY": 724.36}, Fraction(50_000))
        with self.assertRaises(AmmError):
            launch_prices_from_usd({"mSPY": Fraction(1)}, Fraction(0))


class TestHaltIsolation(unittest.TestCase):
    def test_breaker_halts_one_pool_only(self):
        net = make_testnet()
        # +20% uncorroborated in mPETR4: halts that pool alone.
        self.assertFalse(net.update_oracle("mPETR4", Fraction(3, 5)))
        self.assertEqual(net.status()["halted"], ["mPETR4"])
        with self.assertRaises(AmmError):
            net.swap("mPETR4", "q_to_m", 1_000)
        # The other pools keep trading and taking deposits.
        net.swap("mSPY", "q_to_m", 1_000)
        net.add_liquidity("mAAPL", "lp2", 10_000, 10_000)
        # Withdrawal is never halted, even in the halted pool.
        shares = net.pool("mPETR4").shares["lp"]
        out_m, out_q = net.remove_liquidity("mPETR4", "lp", shares // 2)
        self.assertGreater(out_m, 0)
        self.assertGreater(out_q, 0)

    def test_corroborated_move_alone_does_not_clear_halt(self):
        # Renamed from test_corroborated_move_clears_halt:
        # under the section 5.3 halt-lifting regime the
        # corroborated price is accepted but the halt stays
        # latched until two consecutive clean rounds (or a
        # 7-of-11 vote after more than 1 hour) lift it.
        net = make_testnet()
        net.update_oracle("mPETR4", Fraction(3, 5), minute=100)
        self.assertTrue(net.update_oracle(
            "mPETR4", Fraction(3, 5), corroborated=True))
        self.assertEqual(net.status()["halted"], ["mPETR4"])
        self.assertEqual(
            net.status()["pools"]["mPETR4"]["breaker_halt"],
            {"trigger": "price_move", "since_minute": 100,
             "clean_rounds": 0})
        net.report_oracle_round("mPETR4", 50, True)
        self.assertEqual(net.status()["halted"], ["mPETR4"])
        lifted = net.report_oracle_round("mPETR4", 50, True)
        self.assertTrue(lifted["lifted"])
        self.assertEqual(net.status()["halted"], [])
        self.assertIsNone(
            net.status()["pools"]["mPETR4"]["breaker_halt"])


    def test_disagreement_and_fix_halt_one_pool_only(self):
        net = make_testnet()
        # Exactly 100 bps passes; 101 latches mPETR4 alone.
        self.assertTrue(net.update_oracle(
            "mPETR4", Fraction(1, 2), oracle_spread_bps=100))
        self.assertFalse(net.update_oracle(
            "mPETR4", Fraction(1, 2), corroborated=True,
            minute=100, oracle_spread_bps=101))
        self.assertEqual(net.status()["halted"], ["mPETR4"])
        self.assertEqual(
            net.status()["pools"]["mPETR4"]["breaker_halt"],
            {"trigger": "oracle_disagreement",
             "since_minute": 100, "clean_rounds": 0})
        net.swap("mSPY", "q_to_m", 1_000)  # others keep trading
        net.report_oracle_round("mPETR4", 50, True)
        net.report_oracle_round("mPETR4", 50, True)
        self.assertEqual(net.status()["halted"], [])
        # A fix beyond its window halts mAAPL alone.
        self.assertTrue(net.update_oracle(
            "mAAPL", Fraction(1), fix_delay_minutes=30,
            fix_window_minutes=30))
        self.assertFalse(net.update_oracle(
            "mAAPL", Fraction(1), minute=200,
            fix_delay_minutes=31, fix_window_minutes=30))
        self.assertEqual(net.status()["halted"], ["mAAPL"])
        self.assertEqual(
            net.pool("mAAPL").breaker_halt()["trigger"],
            "settlement_fix")


class TestCrossRouting(unittest.TestCase):
    def test_quote_cross_matches_execution_and_touches_nothing(self):
        net = make_testnet()
        before = net.status()
        quote = net.quote_cross("mSPY", "mAAPL", 10_000)
        self.assertEqual(net.status(), before)
        executed = net.swap_cross("mSPY", "mAAPL", 10_000)
        self.assertEqual(quote, executed)
        # 10k mSPY at 2 qBTC, then into mAAPL at 1: ~20k out,
        # minus two 0.05% fees and price impact.
        self.assertLess(executed.amount_out, 20_000)
        self.assertGreater(executed.amount_out, 19_800)
        self.assertGreater(executed.leg1_fee, 0)
        self.assertGreater(executed.leg2_fee, 0)

    def test_second_leg_refusal_rolls_back_first_exactly(self):
        net = make_testnet()
        net.update_oracle("mAAPL", Fraction(6, 5))  # halt destination
        before = net.status()
        with self.assertRaises(AmmError):
            net.swap_cross("mSPY", "mAAPL", 10_000)
        self.assertEqual(net.status(), before)

    def test_min_out_refusal_rolls_back(self):
        net = make_testnet()
        before = net.status()
        with self.assertRaises(AmmError):
            net.swap_cross("mSPY", "mAAPL", 10_000, min_out=20_000)
        self.assertEqual(net.status(), before)

    def test_same_asset_and_unknown_refused(self):
        net = make_testnet()
        with self.assertRaises(AmmError):
            net.swap_cross("mSPY", "mSPY", 1_000)
        with self.assertRaises(AmmError):
            net.swap_cross("mSPY", "mNVDA", 1_000)
        with self.assertRaises(AmmError):
            net.swap_cross("mSPY", "mAAPL", 1_000, min_out=0)


class TestInsuranceSweep(unittest.TestCase):
    def test_sweep_reports_per_symbol_and_total(self):
        net = make_testnet()
        net.swap("mSPY", "q_to_m", 10_000)    # fee in qBTC
        net.swap("mAAPL", "m_to_q", 10_000)   # fee in mAAPL
        swept = net.sweep_insurance()
        self.assertGreater(swept["per_symbol"]["mSPY"][1], 0)
        self.assertGreater(swept["per_symbol"]["mAAPL"][0], 0)
        self.assertEqual(swept["per_symbol"]["mPETR4"], (0, 0))
        self.assertEqual(
            swept["total_q"],
            sum(q for _, q in swept["per_symbol"].values()))
        # Second sweep is empty: accumulators were drained.
        again = net.sweep_insurance()
        self.assertEqual(again["total_q"], 0)
        self.assertTrue(all(v == (0, 0)
                            for v in again["per_symbol"].values()))


class TestDepegCriterion(unittest.TestCase):
    def test_on_peg_pools_meet_criterion(self):
        net = make_testnet()
        for tick in range(5):
            net.observe(tick)
        report = net.depeg_report(max_stretch_ticks=0)
        self.assertTrue(report["criterion_met"])
        self.assertTrue(all(
            v["longest_depeg_stretch"] == 0
            for v in report["per_symbol"].values()))

    def test_depeg_stretch_measured_and_budget_enforced(self):
        net = make_testnet()
        # Push mSPY off peg with a corrective-direction setup:
        # corroborated oracle move beyond recentring leaves spot
        # far from the new oracle (deviation >> 1%).
        net.update_oracle("mSPY", Fraction(400), corroborated=True)
        self.assertGreater(
            abs(net.pool("mSPY").deviation_bps()), 100)
        for tick in range(3):
            net.observe(tick)
        report = net.depeg_report(max_stretch_ticks=2)
        self.assertEqual(
            report["per_symbol"]["mSPY"]["longest_depeg_stretch"], 3)
        self.assertFalse(report["criterion_met"])
        self.assertTrue(
            net.depeg_report(max_stretch_ticks=3)["criterion_met"])

    def test_gap_breaks_stretch_and_ticks_never_go_backwards(self):
        net = make_testnet()
        net.update_oracle("mSPY", Fraction(400), corroborated=True)
        net.observe(0)
        net.observe(2)  # tick 1 unobserved: proves nothing
        report = net.depeg_report(max_stretch_ticks=1)
        self.assertEqual(
            report["per_symbol"]["mSPY"]["longest_depeg_stretch"], 1)
        with self.assertRaises(AmmError):
            net.observe(2)
        with self.assertRaises(AmmError):
            net.observe(1)

    def test_unobserved_pool_cannot_pass_by_silence(self):
        net = AmmTestnet()
        net.deploy_launch_pools(PRICES)  # deployed, never seeded
        report = net.depeg_report(max_stretch_ticks=10)
        self.assertFalse(report["criterion_met"])
        self.assertTrue(all(
            v["observed_ticks"] == 0
            for v in report["per_symbol"].values()))


# Round-number qBTC prices for the expansion/second waves.
EXPANSION_PRICES = {"mVALE3": Fraction(1, 4), "mMSFT": Fraction(3),
                    "mQQQ": Fraction(4)}


def make_first_six():
    net = make_testnet()
    net.deploy_expansion_pools(EXPANSION_PRICES)
    net.add_liquidity("mVALE3", "lp", 1_000_000, 250_000)
    net.add_liquidity("mMSFT", "lp", 1_000_000, 3_000_000)
    net.add_liquidity("mQQQ", "lp", 1_000_000, 4_000_000)
    return net


class TestFirstSixWaves(unittest.TestCase):
    def test_expansion_gated_on_seeded_launch_pools(self):
        net = AmmTestnet()
        with self.assertRaises(AmmError):
            net.deploy_expansion_pools(EXPANSION_PRICES)
        net.deploy_launch_pools(PRICES)  # deployed, not seeded
        with self.assertRaises(AmmError):
            net.deploy_expansion_pools(EXPANSION_PRICES)
        net.add_liquidity("mSPY", "lp", 1_000_000, 2_000_000)
        net.add_liquidity("mAAPL", "lp", 1_000_000, 1_000_000)
        with self.assertRaises(AmmError):  # mPETR4 still empty
            net.deploy_expansion_pools(EXPANSION_PRICES)
        self.assertEqual(sorted(net.pools), sorted(LAUNCH_SYMBOLS))

    def test_halted_launch_pool_still_counts_as_live(self):
        net = make_testnet()
        net.update_oracle("mPETR4", Fraction(2))  # uncorroborated
        self.assertTrue(net.pool("mPETR4").halted)
        pools = net.deploy_expansion_pools(EXPANSION_PRICES)
        self.assertEqual(sorted(pools), sorted(EXPANSION_SYMBOLS))

    def test_partial_extra_or_bad_expansion_deploys_nothing(self):
        net = make_testnet()
        with self.assertRaises(AmmError):
            net.deploy_expansion_pools({"mVALE3": Fraction(1)})
        with self.assertRaises(AmmError):
            net.deploy_expansion_pools(
                dict(EXPANSION_PRICES, mMXRF11=Fraction(1)))
        with self.assertRaises(AmmError):
            net.deploy_expansion_pools(
                dict(EXPANSION_PRICES, mMSFT=3.0))
        self.assertEqual(sorted(net.pools), sorted(LAUNCH_SYMBOLS))

    def test_first_six_cross_route_and_halt_isolation(self):
        net = make_first_six()
        self.assertEqual(sorted(net.pools),
                         sorted(FIRST_SIX_SYMBOLS))
        quote = net.quote_cross("mVALE3", "mQQQ", 10_000)
        executed = net.swap_cross("mVALE3", "mQQQ", 10_000)
        self.assertEqual(quote, executed)
        self.assertGreater(executed.amount_out, 0)
        net.update_oracle("mMSFT", Fraction(30))  # bad feed
        self.assertEqual(net.status()["halted"], ["mMSFT"])
        # The other five still trade; withdrawal never halts.
        net.swap("mQQQ", "m_to_q", 1_000)
        shares = net.pool("mMSFT").shares["lp"]
        out_m, out_q = net.remove_liquidity("mMSFT", "lp", shares)
        self.assertGreater(out_m, 0)
        self.assertGreater(out_q, 0)

    def test_unseeded_expansion_pool_fails_criterion(self):
        net = make_testnet()
        net.deploy_expansion_pools(EXPANSION_PRICES)  # never seeded
        net.observe(0)
        report = net.depeg_report(max_stretch_ticks=10)
        self.assertFalse(report["criterion_met"])
        self.assertEqual(
            report["per_symbol"]["mQQQ"]["observed_ticks"], 0)
        self.assertEqual(
            report["per_symbol"]["mSPY"]["observed_ticks"], 1)

    def test_second_wave_gated_on_all_six_seeded(self):
        net = make_testnet()
        with self.assertRaises(AmmError):
            net.deploy_second_wave({"mMXRF11": Fraction(1, 8)})
        net.deploy_expansion_pools(EXPANSION_PRICES)  # unseeded
        with self.assertRaises(AmmError):
            net.deploy_second_wave({"mMXRF11": Fraction(1, 8)})
        net = make_first_six()
        pools = net.deploy_second_wave({"mMXRF11": Fraction(1, 8)})
        self.assertEqual(sorted(pools), list(SECOND_WAVE_SYMBOLS))
        with self.assertRaises(AmmError):  # exact set, no extras
            net.deploy_second_wave({"mMXRF11": Fraction(1, 8),
                                    "mNVDA": Fraction(1)})

    def test_waves_report_rollout_state(self):
        net = AmmTestnet()
        self.assertEqual(net.waves()["next_wave"], "launch")
        net = make_testnet()
        waves = net.waves()
        self.assertTrue(waves["launch"]["live"])
        self.assertFalse(waves["expansion"]["live"])
        self.assertEqual(waves["next_wave"], "expansion")
        net = make_first_six()
        net.deploy_second_wave({"mMXRF11": Fraction(1, 8)})
        waves = net.waves()
        self.assertEqual(waves["next_wave"], "second_wave")
        net.add_liquidity("mMXRF11", "lp", 1_000_000, 125_000)
        waves = net.waves()
        self.assertTrue(waves["second_wave"]["live"])
        self.assertIsNone(waves["next_wave"])
        self.assertEqual(waves["off_wave"], [])
        net.deploy("mNVDA", Fraction(1))  # generic, off-wave
        self.assertEqual(net.waves()["off_wave"], ["mNVDA"])
        self.assertIsNone(net.waves()["next_wave"])


class TestAdversarialMaintenance20261218Testnet(unittest.TestCase):
    """Venue probe, 2026-12-18: pool-hopping, silence, LP cost."""

    def test_btc_crash_reported_through_another_pool_still_trips(self):
        # The BTC reference was per pool: pre-crash print via
        # mSPY, -20% print via mAAPL (no reference of its own),
        # and the system-wide breaker never tripped.
        net = make_testnet()
        self.assertTrue(net.update_oracle(
            "mSPY", Fraction(2), btc_usd_cents=10_000_000))
        self.assertFalse(net.update_oracle(
            "mAAPL", Fraction(1), btc_usd_cents=8_000_000))
        self.assertIsNotNone(net.btc_breaker_halt())
        for symbol in LAUNCH_SYMBOLS:
            self.assertTrue(net.pool(symbol).halted)
            with self.assertRaises(AmmError):
                net.swap(symbol, "q_to_m", 10_000)
            # Exit never halts.
            net.remove_liquidity(symbol, "lp", 1)

    def test_depeg_criterion_cannot_pass_on_even_ticks(self):
        # 9,950 bps off peg at every observation, observed on
        # even ticks only: the longest observed stretch is 1,
        # but the criterion must not pass on the silence.
        net = AmmTestnet()
        net.deploy("mSPY", Fraction(2))
        net.add_liquidity("mSPY", "lp", 1_000_000, 2_000_000)
        net.update_oracle("mSPY", Fraction(400), corroborated=True)
        for tick in range(0, 200, 2):
            net.observe(tick)
        report = net.depeg_report(max_stretch_ticks=1)
        self.assertEqual(
            report["per_symbol"]["mSPY"]["longest_depeg_stretch"], 1)
        self.assertEqual(
            report["per_symbol"]["mSPY"]["missing_ticks"], 99)
        self.assertFalse(report["criterion_met"])

    def test_pool_seeded_late_cannot_pass_on_its_slice(self):
        net = AmmTestnet()
        net.deploy("mSPY", Fraction(2))
        net.deploy("mAAPL", Fraction(1))
        net.add_liquidity("mSPY", "lp", 1_000_000, 2_000_000)
        for tick in range(5):
            net.observe(tick)
        net.add_liquidity("mAAPL", "lp", 1_000_000, 1_000_000)
        net.observe(5)
        report = net.depeg_report(max_stretch_ticks=0)
        self.assertEqual(
            report["per_symbol"]["mAAPL"]["missing_ticks"], 5)
        self.assertFalse(report["criterion_met"])

    def test_cross_rollback_never_copies_the_lp_book(self):
        # Rollback snapshots the six scalar fields a swap can
        # assign; the shares dict is the same object after a
        # refused cross trade (a deep copy per trade made the
        # path O(LPs): ~240 ms at 50,000 LPs/pool, measured),
        # and reserves/insurance/residues restore exactly.
        net = make_testnet()
        net.swap("mSPY", "m_to_q", 12_345)  # residues non-trivial
        src, dst = net.pool("mSPY"), net.pool("mAAPL")
        shares = (src.shares, dst.shares)
        before = [(p.reserve_m, p.reserve_q, p.insurance_m,
                   p.insurance_q, p._insurance_residue_m,
                   p._insurance_residue_q) for p in (src, dst)]
        with self.assertRaises(AmmError):
            net.swap_cross("mSPY", "mAAPL", 10_000,
                           min_out=10 ** 12)
        self.assertIs(src.shares, shares[0])
        self.assertIs(dst.shares, shares[1])
        self.assertEqual(
            [(p.reserve_m, p.reserve_q, p.insurance_m,
              p.insurance_q, p._insurance_residue_m,
              p._insurance_residue_q) for p in (src, dst)], before)
        # Quote is still the execution, LP book untouched.
        quoted = net.quote_cross("mSPY", "mAAPL", 10_000)
        self.assertEqual(net.swap_cross("mSPY", "mAAPL", 10_000),
                         quoted)

    def test_malformed_symbol_and_prices_are_amm_errors(self):
        net = AmmTestnet()
        with self.assertRaises(AmmError):
            net.deploy(["mSPY"], Fraction(2))
        with self.assertRaises(AmmError):
            net.pool(["mSPY"])
        with self.assertRaises(AmmError):
            net.deploy_launch_pools(5)

if __name__ == "__main__":
    unittest.main()
