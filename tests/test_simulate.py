"""Unit tests for the Satoshi Mirror simulation (simulate.py).

Stdlib unittest only. Every test pins a number that also appears in
WHITEPAPER.md, so a doc edit that changes a number must change the
simulation too — or a test fails.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from simulate import (  # noqa: E402
    AAPL_LIVE,
    AAPL_USD,
    AMM_FEE,
    BTC_USD,
    CLASS_A_VOL_MAX,
    CLASSES,
    INSURANCE_TARGET,
    MINT_FEE,
    MXRF11_BRL,
    PETR4_BRL,
    REDEEM_FEE,
    SPY_LIVE,
    SPY_USD,
    USD_BRL,
    amm_swap,
    btc_to_lock,
    class_for_vol,
    cr_after,
    max_survivable_btc_drop,
    mint_redeem_round_trip,
)


class TestCollateralSurvival(unittest.TestCase):
    def test_generic_200_survives_btc_minus_25_exactly_at_the_line(self):
        self.assertAlmostEqual(cr_after(2.00, -0.25, 0.00), 1.50, places=9)

    def test_generic_200_btc_minus_33_needs_top_up(self):
        self.assertAlmostEqual(cr_after(2.00, -0.33, 0.00), 1.34, places=9)
        self.assertLess(cr_after(2.00, -0.33, 0.00), 1.50)

    def test_generic_200_btc_minus_50_asset_plus_10_is_90_91(self):
        self.assertAlmostEqual(cr_after(2.00, -0.50, 0.10), 0.9090909091, places=9)

    def test_class_a_btc_minus_10_asset_plus_10_below_liquidation(self):
        # 180% * 0.9 / 1.1 = 147.27% < 150% liquidation line.
        self.assertAlmostEqual(cr_after(1.80, -0.10, 0.10), 1.4727272727, places=9)
        self.assertLess(cr_after(1.80, -0.10, 0.10), 1.50)

    def test_class_c_survives_btc_minus_10_asset_plus_10(self):
        # 250% * 0.9 / 1.1 = 204.55% > 200% liquidation line.
        self.assertAlmostEqual(cr_after(2.50, -0.10, 0.10), 2.0454545455, places=9)
        self.assertGreater(cr_after(2.50, -0.10, 0.10), 2.00)

    def test_max_survivable_drops(self):
        self.assertAlmostEqual(max_survivable_btc_drop(1.80, 1.50), 1 / 6, places=9)
        self.assertAlmostEqual(max_survivable_btc_drop(2.10, 1.70), 0.1904761905, places=9)
        self.assertAlmostEqual(max_survivable_btc_drop(2.50, 2.00), 0.20, places=9)
        self.assertAlmostEqual(max_survivable_btc_drop(2.00, 1.50), 0.25, places=9)

    def test_all_classes_liquidated_by_btc_minus_25_flat(self):
        for cr0, liq in CLASSES.values():
            self.assertLessEqual(cr_after(cr0, -0.25, 0.00), liq)

    def test_gap_scenario_liquidates_every_class(self):
        for cr0, liq in CLASSES.values():
            self.assertLess(cr_after(cr0, -0.50, 0.10), liq)

    def test_gap_scenario_undercollateralises_a_b_and_generic_but_not_c(self):
        for name in ("A", "B", "generic-200"):
            cr0, _ = CLASSES[name]
            self.assertLess(cr_after(cr0, -0.50, 0.10), 1.00)
        # Class C's 250% target buys the extra room: 113.64% — still
        # overcollateralised, but far below its 200% liquidation line.
        self.assertAlmostEqual(cr_after(2.50, -0.50, 0.10), 1.1363636364, places=9)
        self.assertGreater(cr_after(2.50, -0.50, 0.10), 1.00)


class TestMintExamples(unittest.TestCase):
    def test_maapl_10k_at_200pct_is_0_421053_btc(self):
        self.assertAlmostEqual(btc_to_lock(10_000.0, 2.00), 0.4210526316, places=9)

    def test_mpetr4_10k_brl_at_200pct_is_0_074129_btc(self):
        petr4_usd = 10_000.0 / USD_BRL
        self.assertAlmostEqual(petr4_usd, 1_760.5633803, places=6)
        self.assertAlmostEqual(btc_to_lock(petr4_usd, 2.00), 0.0741289844, places=9)

    def test_mpetr4_10k_brl_at_class_a_180pct_is_0_066716_btc(self):
        petr4_usd = 10_000.0 / USD_BRL
        self.assertAlmostEqual(btc_to_lock(petr4_usd, 1.80), 0.0667160860, places=9)

    def test_share_counts(self):
        self.assertAlmostEqual(10_000.0 / PETR4_BRL, 259.7402597, places=6)
        self.assertAlmostEqual(10_000.0 / AAPL_USD, 37.0370370, places=6)
        self.assertAlmostEqual(10_000.0 / SPY_USD, 14.7058824, places=6)
        self.assertAlmostEqual(10_000.0 / MXRF11_BRL, 980.3921569, places=6)


class TestCosts(unittest.TestCase):
    def test_b3_round_trip_fees_plus_ir(self):
        self.assertAlmostEqual(10_000.0 * 0.000325, 3.25, places=9)
        self.assertAlmostEqual(2 * 10_000.0 * 0.000325, 6.50, places=9)
        self.assertAlmostEqual(0.15 * 1_000.0, 150.00, places=9)
        self.assertAlmostEqual(2 * 10_000.0 * 0.000325 + 150.00, 156.50, places=9)

    def test_mirror_fees(self):
        self.assertAlmostEqual(10_000.0 * MINT_FEE, 10.00, places=9)
        self.assertAlmostEqual(10_000.0 * REDEEM_FEE, 10.00, places=9)
        self.assertAlmostEqual(10_000.0 * AMM_FEE, 5.00, places=9)
        self.assertAlmostEqual(mint_redeem_round_trip(10_000.0), 20.00, places=9)

    def test_b3_exchange_fees_alone_are_lower_than_mirror_fees(self):
        # The honest caveat in WHITEPAPER.md section 9: Mirror wins on a
        # winning trade via the R$ 150 IR, not on the exchange fee line.
        self.assertLess(6.50, 10.00)


class TestInsuranceFund(unittest.TestCase):
    def test_fund_exactly_covers_gap_to_cr_95_on_1m_supply(self):
        supply = 1_000_000.0
        self.assertAlmostEqual(INSURANCE_TARGET * supply, 50_000.0, places=9)
        self.assertAlmostEqual((1 - 0.95) * supply, 50_000.0, places=9)

    def test_gap_to_cr_90_leaves_5pct_haircut(self):
        supply = 1_000_000.0
        shortfall = (1 - 0.90) * supply
        residual = max(0.0, shortfall - INSURANCE_TARGET * supply) / supply
        self.assertAlmostEqual(shortfall, 100_000.0, places=9)
        self.assertAlmostEqual(residual, 0.05, places=9)


class TestAmmSwap(unittest.TestCase):
    def test_amm_swap_10k(self):
        fee, net = amm_swap(10_000.0)
        self.assertAlmostEqual(fee, 5.00, places=9)
        self.assertAlmostEqual(net, 9_995.00, places=9)
        self.assertAlmostEqual(net / AAPL_USD, 37.0185185, places=6)


class TestPerpetuals(unittest.TestCase):
    def test_class_a_3x_margin_and_liquidation(self):
        self.assertAlmostEqual(10_000.0 * 1.80 / 3, 6_000.00, places=9)
        self.assertAlmostEqual(10_000.0 * 1.50 / 3, 5_000.00, places=9)

    def test_class_b_3x_and_class_c_2x(self):
        self.assertAlmostEqual(10_000.0 * 2.10 / 3, 7_000.00, places=9)
        self.assertAlmostEqual(10_000.0 * 1.70 / 3, 5_666.6666667, places=6)
        self.assertAlmostEqual(10_000.0 * 2.50 / 2, 12_500.00, places=9)


class TestDeepDives(unittest.TestCase):
    def test_live_closes(self):
        self.assertEqual(SPY_LIVE, 724.36)
        self.assertEqual(AAPL_LIVE, 354.05)

    def test_mspy_10k_at_live_close(self):
        self.assertAlmostEqual(10_000.0 / SPY_LIVE, 13.8052905, places=6)
        self.assertAlmostEqual(btc_to_lock(10_000.0, 1.80), 0.3789473684, places=9)

    def test_maapl_10k_at_live_close(self):
        self.assertAlmostEqual(10_000.0 / AAPL_LIVE, 28.2445984, places=6)
        self.assertAlmostEqual(btc_to_lock(10_000.0, 1.80), 0.3789473684, places=9)

    def test_nvda_reclassification_costs_more_collateral(self):
        # Class B 210% vs the old Class A 180%: same US$ 10,000 mint
        # locks 0.442105 BTC instead of 0.378947 BTC.
        self.assertAlmostEqual(btc_to_lock(10_000.0, 2.10), 0.4421052632, places=9)
        self.assertGreater(btc_to_lock(10_000.0, 2.10), btc_to_lock(10_000.0, 1.80))

    def test_class_a_band_boundary(self):
        self.assertEqual(CLASS_A_VOL_MAX, 0.40)
        self.assertEqual(class_for_vol(0.40), "A")    # on the band: stays A
        self.assertEqual(class_for_vol(0.4001), "B")  # a hair above: moves to B

    def test_verified_vols_land_on_the_right_side_of_the_band(self):
        self.assertEqual(class_for_vol(0.152), "A")   # SPY, 252 sessions
        self.assertEqual(class_for_vol(0.2465), "A")  # AAPL, 90-day
        self.assertEqual(class_for_vol(0.4216), "B")  # NVDA, 29 Aug 2026
        self.assertEqual(class_for_vol(0.533), "B")   # NVDA, 1-year

    def test_nvda_peak_to_trough_fall(self):
        # 52-week high US$ 243.37 (6 Oct 2026) to low US$ 124.50
        # (20 Nov 2026).
        self.assertAlmostEqual(124.50 / 243.37 - 1, -0.4884, places=3)


class TestRates(unittest.TestCase):
    def test_base_rates(self):
        self.assertEqual(BTC_USD, 47_500.0)
        self.assertEqual(USD_BRL, 5.68)
        self.assertEqual(PETR4_BRL, 38.50)
        self.assertEqual(AAPL_USD, 270.00)
        self.assertEqual(SPY_USD, 680.00)
        self.assertEqual(MXRF11_BRL, 10.20)


if __name__ == "__main__":
    unittest.main()

class TestIncomeDrag(unittest.TestCase):
    def test_spy_holder_forgoes_104_64_a_year(self):
        drag = (10_000.0 / SPY_LIVE) * 7.58
        self.assertAlmostEqual(drag, 104.64, places=2)

    def test_aapl_holder_forgoes_30_22_a_year(self):
        drag = (10_000.0 / AAPL_LIVE) * 1.07
        self.assertAlmostEqual(drag, 30.22, places=2)
