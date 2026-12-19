"""Unit tests for the Satoshi Mirror simulation (simulate.py).

Stdlib unittest only. Every test pins a number that also appears in
WHITEPAPER.md, so a doc edit that changes a number must change the
simulation too — or a test fails.
"""
import math
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from simulate import (  # noqa: E402
    AAPL_LIVE,
    AAPL_USD,
    AMM_FEE,
    BABYLON_FAUCET_SATS,
    BOVA11_CLASS,
    BOVA11_DIST_TTM,
    BOVA11_LIVE,
    BOVA11_VOL_1Y,
    BOVA11_VOL_21D,
    BOVA11_VOL_90D,
    BOVA11_VOL_90D_FH_ONLY,
    BTC_USD,
    CLASS_A_VOL_MAX,
    CLASSES,
    FAUCET_MAX_SATS,
    FAUCET_MIN_SATS,
    INSURANCE_TARGET,
    ITUB4_DIV_TTM,
    ITUB4_LIVE,
    ITUB4_VOL_1Y,
    ITUB4_VOL_21D,
    ITUB4_VOL_90D,
    ITUB4_VOL_90D_DIV_ADJ,
    LBMA_PM_FIX,
    MINT_FEE,
    MSFT_DIV_TTM,
    MSFT_LIVE,
    MSFT_VOL_1Y,
    MSFT_VOL_90D,
    MSFT_VOL_90D_DIV_ADJ,
    MXRF11_BRL,
    MXRF11_CLASS,
    MXRF11_DIST_TTM,
    MXRF11_LIVE,
    MXRF11_VOL_1Y,
    MXRF11_VOL_21D,
    MXRF11_VOL_90D,
    MXRF11_VOL_90D_DIST_ADJ,
    PETR4_BRL,
    PETR4_DIV_TTM,
    PETR4_LIVE,
    PETR4_VOL_90D,
    PETR4_VOL_90D_DIV_ADJ,
    QQQ_DIV_TTM,
    QQQ_LIVE,
    QQQ_VOL_1Y,
    QQQ_VOL_21D,
    QQQ_VOL_90D,
    QQQ_VOL_90D_DIV_ADJ,
    REDEEM_FEE,
    SPY_LIVE,
    SPY_USD,
    USD_BRL,
    USD_BRL_LIVE,
    VALE3_DIV_TTM,
    VALE3_LIVE,
    VALE3_VOL_1Y,
    VALE3_VOL_90D,
    XAU_CLASS,
    XAU_DIST_TTM,
    XAU_LIVE,
    XAU_VOL_1Y,
    XAU_VOL_21D,
    XAU_VOL_90D,
    amm_swap,
    btc_to_lock,
    btc_to_sats,
    class_for_vol,
    cr_after,
    faucet_requests_needed,
    max_survivable_btc_drop,
    mint_redeem_round_trip,
    review_class,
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
        # Fees alone, and fees plus the same R$ 150 gain tax on
        # both sides: the incumbent is cheaper either way. The
        # old "wins via the IR" line compared fees+tax against
        # fees alone (maintenance amendment, 2026-12-18).
        self.assertLess(6.50, 10.00)
        self.assertLess(6.50 + 150.00, 10.00 + 150.00)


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

    def test_petr4_live_close_and_mint(self):
        self.assertEqual(PETR4_LIVE, 40.59)
        self.assertEqual(USD_BRL_LIVE, 5.71)
        # R$ 10,000 = 246.3661 shares = US$ 1,751.31 at USD/BRL 5.71.
        self.assertAlmostEqual(10_000.0 / PETR4_LIVE, 246.3661, places=4)
        self.assertAlmostEqual(10_000.0 / USD_BRL_LIVE, 1_751.31, places=2)
        self.assertAlmostEqual(btc_to_lock(10_000.0 / USD_BRL_LIVE, 1.80),
                               0.066366, places=6)
        self.assertAlmostEqual(btc_to_lock(10_000.0 / USD_BRL_LIVE, 2.10),
                               0.077426, places=6)

    def test_petr4_vol_above_band_but_stays_a_on_watch(self):
        # First quarterly print above the 40% band: the band test
        # says B, but the breach rule needs a second consecutive
        # print, so the registry keeps it in A on watch. The
        # dividend-adjusted vol is above the band too, so the
        # breach is not a dividend artefact.
        self.assertEqual(class_for_vol(PETR4_VOL_90D), "B")
        self.assertEqual(class_for_vol(PETR4_VOL_90D_DIV_ADJ), "B")
        self.assertEqual(review_class([PETR4_VOL_90D], "A"), ("A", "watch"))

    def test_review_class_breach_rule(self):
        # Two consecutive prints above the band reclassify (NVDA).
        self.assertEqual(review_class([0.4216, 0.42], "A"),
                         ("B", "reclassified"))
        # One print above: watch, not a move.
        self.assertEqual(review_class([0.40, 0.41], "A"), ("A", "watch"))
        # A second print back inside the band clears the watch.
        self.assertEqual(review_class([0.41, 0.39], "A"), ("A", "confirmed"))
        # Moving back from B needs two consecutive prints inside.
        self.assertEqual(review_class([0.39, 0.38], "B"), ("A", "restored"))
        self.assertEqual(review_class([0.42, 0.39], "B"), ("B", "unchanged"))

    def test_petr4_peak_to_trough_fall(self):
        # 52-week high R$ 59.79 (23 Oct 2026) to the 8 Dec close.
        self.assertAlmostEqual(PETR4_LIVE / 59.79 - 1, -0.3211, places=3)
        # ADR cross-check at the 2:1 ratio (Petrobras IR / 20-F):
        # PBRA US$ 14.59 implies R$ 41.65; PBR US$ 16.35 implies
        # PETR3 R$ 46.68 — same-day agreement within FX-fix timing.
        self.assertAlmostEqual(14.59 * USD_BRL_LIVE / 2, 41.65, places=2)
        self.assertAlmostEqual(16.35 * USD_BRL_LIVE / 2, 46.68, places=2)

    def test_vale3_live_close_and_mint(self):
        self.assertEqual(VALE3_LIVE, 58.60)
        # R$ 10,000 = 170.6485 shares = US$ 1,751.31 at USD/BRL 5.71 —
        # the same BTC as mPETR4 at either class, because both are
        # R$ 10,000 at the same FX; only the share count differs.
        self.assertAlmostEqual(10_000.0 / VALE3_LIVE, 170.6485, places=4)
        self.assertAlmostEqual(10_000.0 / USD_BRL_LIVE, 1_751.31, places=2)
        self.assertAlmostEqual(btc_to_lock(10_000.0 / USD_BRL_LIVE, 1.80),
                               0.066366, places=6)
        self.assertAlmostEqual(btc_to_lock(10_000.0 / USD_BRL_LIVE, 2.10),
                               0.077426, places=6)

    def test_vale3_vol_inside_band_confirmed_a(self):
        # 90-day 31.39% (Finnhub closes 9 Sep-8 Dec 2026, 62 sessions)
        # and 1-year 30.17%: inside the 40% band on every window, so
        # Class A is confirmed with no watch entry — the first
        # Brazilian deep dive that needs no breach-rule machinery.
        self.assertEqual(VALE3_VOL_90D, 0.3139)
        self.assertEqual(VALE3_VOL_1Y, 0.3017)
        self.assertEqual(class_for_vol(VALE3_VOL_90D), "A")
        self.assertEqual(class_for_vol(VALE3_VOL_1Y), "A")
        self.assertEqual(review_class([VALE3_VOL_90D], "A"),
                         ("A", "confirmed"))

    def test_msft_live_close_and_mint(self):
        self.assertEqual(MSFT_LIVE, 476.88)
        # US$ 10,000 = 20.9696 shares; Class A 180% locks the same
        # BTC as mSPY, mAAPL and mQQQ — collateral depends on the
        # dollar value minted, not on the share price.
        self.assertAlmostEqual(10_000.0 / MSFT_LIVE, 20.9696, places=4)
        self.assertAlmostEqual(btc_to_lock(10_000.0, 1.80),
                               0.3789473684, places=9)

    def test_msft_vol_inside_band_confirmed_a(self):
        # 90-day 30.12% (Finnhub closes 10 Sep-8 Dec 2026, 62
        # sessions; base close 10 Sep US$ 492.44), dividend-adjusted
        # 30.05% (US$ 0.98 ex-dividend of 19 Nov 2026 added back to
        # closes on/after that date), 1-year 34.10%: inside the 40%
        # band on every window, so Class A is confirmed with no
        # watch entry — the second US single name that needs no
        # breach-rule machinery.
        self.assertEqual(MSFT_VOL_90D, 0.3012)
        self.assertEqual(MSFT_VOL_90D_DIV_ADJ, 0.3005)
        self.assertEqual(MSFT_VOL_1Y, 0.3410)
        self.assertEqual(class_for_vol(MSFT_VOL_90D), "A")
        self.assertEqual(class_for_vol(MSFT_VOL_90D_DIV_ADJ), "A")
        self.assertEqual(class_for_vol(MSFT_VOL_1Y), "A")
        self.assertEqual(review_class([MSFT_VOL_90D], "A"),
                         ("A", "confirmed"))

    def test_msft_drawdown_and_best_worst_days(self):
        # 90-day window: US$ 492.44 (10 Sep 2026) to US$ 476.88
        # (8 Dec), a -3.16% slide; max drawdown -19.04% (US$ 555.80
        # on 4 Nov to US$ 450.00 on 4 Dec) — the high prints inside
        # the window, so the drawdown is a November round trip.
        self.assertAlmostEqual(476.88 / 492.44 - 1, -0.0316, places=3)
        self.assertAlmostEqual(450.00 / 555.80 - 1, -0.1904, places=3)
        # Best day +6.68% (4 Nov, US$ 520.99 -> 555.80), worst
        # -3.67% (4 Dec, US$ 467.11 -> 450.00).
        self.assertAlmostEqual(555.80 / 520.99 - 1, 0.0668, places=3)
        self.assertAlmostEqual(450.00 / 467.11 - 1, -0.0366, places=3)

    def test_qqq_live_close_and_mint(self):
        self.assertEqual(QQQ_LIVE, 649.73)
        # US$ 10,000 = 15.3910 shares; Class A 180% locks the same
        # BTC as mSPY, mAAPL and mMSFT.
        self.assertAlmostEqual(10_000.0 / QQQ_LIVE, 15.3910, places=4)
        self.assertAlmostEqual(btc_to_lock(10_000.0, 1.80),
                               0.3789473684, places=9)

    def test_qqq_vol_inside_band_confirmed_a(self):
        # 90-day 32.00% (Finnhub closes 10 Sep-8 Dec 2026, 62
        # sessions; base close 10 Sep US$ 708.69), dividend-adjusted
        # 32.00% (US$ 0.7514 ex-distribution of 21 Sep 2026 added
        # back — unchanged to two decimals), 1-year 23.75%: inside
        # the 40% band, so Class A is confirmed with no watch entry.
        # The 21-session print, 41.92%, is above the band on the
        # short window only — a flag for the March 2027 review, not
        # a watch entry, because the quarterly rule uses the 90-day
        # print.
        self.assertEqual(QQQ_VOL_90D, 0.3200)
        self.assertEqual(QQQ_VOL_90D_DIV_ADJ, 0.3200)
        self.assertEqual(QQQ_VOL_1Y, 0.2375)
        self.assertEqual(QQQ_VOL_21D, 0.4192)
        self.assertEqual(class_for_vol(QQQ_VOL_90D), "A")
        self.assertEqual(class_for_vol(QQQ_VOL_90D_DIV_ADJ), "A")
        self.assertEqual(class_for_vol(QQQ_VOL_1Y), "A")
        self.assertEqual(class_for_vol(QQQ_VOL_21D), "B")
        self.assertEqual(review_class([QQQ_VOL_90D], "A"),
                         ("A", "confirmed"))

    def test_qqq_drawdown_and_best_worst_days(self):
        # 90-day window: US$ 708.69 (10 Sep 2026) to US$ 649.73
        # (8 Dec), a -8.32% slide; max drawdown -19.90% (US$ 759.66
        # on 6 Oct to US$ 608.45 on 20 Nov).
        self.assertAlmostEqual(649.73 / 708.69 - 1, -0.0832, places=3)
        self.assertAlmostEqual(608.45 / 759.66 - 1, -0.1990, places=3)
        # Worst day -6.49% (5 Nov, US$ 691.95 -> 647.05), best
        # +7.00% (23 Nov, US$ 608.45 -> 651.03).
        self.assertAlmostEqual(647.05 / 691.95 - 1, -0.0649, places=3)
        self.assertAlmostEqual(651.03 / 608.45 - 1, 0.0700, places=3)

    def test_mxrf11_live_close_and_mint(self):
        self.assertEqual(MXRF11_LIVE, 8.73)
        # R$ 10,000 = 1,145.4754 shares = US$ 1,751.31 at USD/BRL 5.71 —
        # the same BTC as mPETR4 and mVALE3 at either class, because
        # all three are R$ 10,000 at the same FX; only the share
        # count differs.
        self.assertAlmostEqual(10_000.0 / MXRF11_LIVE, 1145.4754, places=4)
        self.assertAlmostEqual(10_000.0 / USD_BRL_LIVE, 1_751.31, places=2)
        self.assertAlmostEqual(btc_to_lock(10_000.0 / USD_BRL_LIVE, 2.10),
                               0.077426, places=6)
        self.assertAlmostEqual(btc_to_lock(10_000.0 / USD_BRL_LIVE, 1.80),
                               0.066366, places=6)
        # The structural Class B costs 0.011061 BTC more collateral
        # per R$ 10,000 minted than Class A would.
        self.assertAlmostEqual(
            btc_to_lock(10_000.0 / USD_BRL_LIVE, 2.10)
            - btc_to_lock(10_000.0 / USD_BRL_LIVE, 1.80),
            0.011061, places=6)

    def test_mxrf11_vol_band_says_a_but_registry_stays_b(self):
        # 90-day 21.38% (Finnhub closes 9 Sep-8 Dec 2026, 62 closes;
        # base close 8 Sep R$ 9.19), distribution-adjusted 19.79%
        # (three monthly distributions inside the window added back),
        # 1-year 13.23%, 21-session 24.08%: inside the 40% band on
        # every window — yet the registry keeps mMXRF11 in Class B
        # on structural grounds (ASSET_REGISTRY.md section 6.7).
        # The band is not the whole classification (section 5).
        self.assertEqual(MXRF11_VOL_90D, 0.2138)
        self.assertEqual(MXRF11_VOL_90D_DIST_ADJ, 0.1979)
        self.assertEqual(MXRF11_VOL_1Y, 0.1323)
        self.assertEqual(MXRF11_VOL_21D, 0.2408)
        self.assertEqual(class_for_vol(MXRF11_VOL_90D), "A")
        self.assertEqual(class_for_vol(MXRF11_VOL_90D_DIST_ADJ), "A")
        self.assertEqual(class_for_vol(MXRF11_VOL_1Y), "A")
        self.assertEqual(class_for_vol(MXRF11_VOL_21D), "A")
        self.assertEqual(MXRF11_CLASS, "B")

    def test_mxrf11_drawdown_and_best_worst_days(self):
        # 90-day window: R$ 9.19 (8 Sep 2026) to R$ 8.73 (8 Dec),
        # a -5.01% slide; max drawdown -12.24% (R$ 9.48 on 22 Oct
        # to R$ 8.32 on 23 Nov).
        self.assertAlmostEqual(8.73 / 9.19 - 1, -0.0501, places=3)
        self.assertAlmostEqual(8.32 / 9.48 - 1, -0.1224, places=3)
        # Worst day -4.62% (3 Nov, R$ 8.88 -> 8.47) — itself an
        # ex-date (R$ 0.095 distribution, ~1.07% of the prior
        # close); best +3.11% (27 Nov, R$ 8.69 -> 8.96).
        self.assertAlmostEqual(8.47 / 8.88 - 1, -0.0462, places=3)
        self.assertAlmostEqual(8.96 / 8.69 - 1, 0.0311, places=3)

    def test_mxrf11_ex_date_drops_are_partly_mechanical(self):
        # The three ex-dates inside the vol window, simple returns:
        # 1 Oct -0.87% (R$ 9.17 -> 9.09), 3 Nov -4.62% (8.88 ->
        # 8.47), 1 Dec -1.79% (8.96 -> 8.80). The mechanical part
        # is the distribution over the prior close: ~1.09%,
        # ~1.07% and ~1.06% — so on 3 Nov most of the -4.62% is a
        # real move, not the distribution.
        self.assertAlmostEqual(9.09 / 9.17 - 1, -0.0087, places=3)
        self.assertAlmostEqual(8.80 / 8.96 - 1, -0.0179, places=3)
        self.assertAlmostEqual(0.100 / 9.17, 0.0109, places=3)
        self.assertAlmostEqual(0.095 / 8.88, 0.0107, places=3)
        self.assertAlmostEqual(0.095 / 8.96, 0.0106, places=3)

    def test_mxrf11_pvp_and_market_cap(self):
        # P/VP 0.95 at the 8 Dec close (VP R$ 9.16, October 2026
        # informe); market cap R$ 4.95bn on 567,206,273 shares.
        self.assertAlmostEqual(8.73 / 9.16, 0.95, places=2)
        self.assertAlmostEqual(567_206_273 * MXRF11_LIVE / 1e9, 4.95,
                               places=2)

    def test_itub4_live_close_and_mint(self):
        self.assertEqual(ITUB4_LIVE, 39.14)
        # R$ 10,000 = 255.4931 shares = US$ 1,751.31 at USD/BRL 5.71 —
        # the same BTC as mPETR4, mVALE3 and mMXRF11 at Class A,
        # because all four are R$ 10,000 at the same FX; only the
        # share count differs.
        self.assertAlmostEqual(10_000.0 / ITUB4_LIVE, 255.4931, places=4)
        self.assertAlmostEqual(10_000.0 / USD_BRL_LIVE, 1_751.31, places=2)
        self.assertAlmostEqual(btc_to_lock(10_000.0 / USD_BRL_LIVE, 1.80),
                               0.066366, places=6)
        self.assertAlmostEqual(btc_to_lock(10_000.0 / USD_BRL_LIVE, 2.10),
                               0.077426, places=6)

    def test_itub4_vol_above_band_first_print_watch(self):
        # 90-day 46.20% (Finnhub closes 9 Sep-8 Dec 2026, 62 closes;
        # base close 8 Sep R$ 42.43), dividend-adjusted 46.17%
        # (three monthly JCPs inside the window added back),
        # 1-year 32.69%, 21-session 35.12%: above the 40% band on
        # the 90-day print only — the second above-band print in
        # the registry, and the highest 90-day print of all eight
        # deep dives (above NVDA's 42.16%).
        self.assertEqual(ITUB4_VOL_90D, 0.4620)
        self.assertEqual(ITUB4_VOL_90D_DIV_ADJ, 0.4617)
        self.assertEqual(ITUB4_VOL_1Y, 0.3269)
        self.assertEqual(ITUB4_VOL_21D, 0.3512)
        self.assertEqual(class_for_vol(ITUB4_VOL_90D), "B")
        self.assertEqual(class_for_vol(ITUB4_VOL_90D_DIV_ADJ), "B")
        self.assertEqual(class_for_vol(ITUB4_VOL_1Y), "A")
        self.assertEqual(class_for_vol(ITUB4_VOL_21D), "A")
        # One print above the band: stays Class A on watch, the
        # same position mPETR4 is in (ASSET_REGISTRY.md section 8).
        self.assertEqual(review_class([ITUB4_VOL_90D], "A"), ("A", "watch"))

    def test_itub4_drawdown_and_best_worst_days(self):
        # 90-day window: R$ 42.43 (8 Sep 2026) to R$ 39.14 (8 Dec),
        # a -7.75% slide; max drawdown -23.74% (R$ 50.47 on 9 Oct
        # to R$ 38.49 on 3 Nov) — the October election round-trip.
        self.assertAlmostEqual(39.14 / 42.43 - 1, -0.0775, places=3)
        self.assertAlmostEqual(38.49 / 50.47 - 1, -0.2374, places=3)
        # Worst day -13.66% (26 Oct, R$ 48.30 -> 41.70, 147.1m
        # shares) — the largest single-day fall in the registry;
        # best +10.37% (5 Oct, R$ 44.83 -> 49.48).
        self.assertAlmostEqual(41.70 / 48.30 - 1, -0.1366, places=3)
        self.assertAlmostEqual(49.48 / 44.83 - 1, 0.1037, places=3)

    def test_itub4_ex_date_drops_are_negligible(self):
        # The three ex-dates inside the vol window, simple returns:
        # 1 Oct -0.29% (R$ 44.28 -> 44.15), 3 Nov -0.52% (38.69 ->
        # 38.49), 1 Dec -3.38% (43.82 -> 42.34). The mechanical part
        # is the monthly JCP over the prior close: ~0.04%, ~0.05%
        # and ~0.04% — so all three days are essentially real moves,
        # and the 1 Dec -3.38% is a real move in full. Contrast
        # mMXRF11, where the distribution is ~1.07% of the price.
        self.assertAlmostEqual(44.15 / 44.28 - 1, -0.0029, places=3)
        self.assertAlmostEqual(38.49 / 38.69 - 1, -0.0052, places=3)
        self.assertAlmostEqual(42.34 / 43.82 - 1, -0.0338, places=3)
        self.assertAlmostEqual(0.01765 / 44.28, 0.0004, places=3)
        self.assertAlmostEqual(0.01765 / 38.69, 0.0005, places=3)
        self.assertAlmostEqual(0.01765 / 43.82, 0.0004, places=3)

    def test_itub4_scale_and_adr(self):
        # Largest private bank in Brazil and Latin America; 11.02bn
        # shares outstanding (stockanalysis), 5.40bn preferred;
        # PN class worth R$ 211.36bn at the 8 Dec close; total
        # market cap R$ 471.97bn (Finnhub; stockanalysis
        # R$ 454.17bn — the spread is noted, the dive uses Finnhub).
        self.assertAlmostEqual(5.40 * ITUB4_LIVE, 211.36, places=2)
        # ADR cross-check at the 1:1 ratio (1 ADS = 1 ITUB4
        # preferred share): ITUB US$ 6.80 implies R$ 38.83, -0.80%
        # vs the B3 close — tighter than PETR4 (+2.62%).
        self.assertAlmostEqual(6.80 * USD_BRL_LIVE, 38.83, places=2)
        self.assertAlmostEqual(6.80 * USD_BRL_LIVE / ITUB4_LIVE - 1,
                               -0.0080, places=3)

    def test_bova11_live_close_and_mint(self):
        self.assertEqual(BOVA11_LIVE, 165.10)
        # R$ 10,000 = 60.5694 shares = US$ 1,751.31 at USD/BRL 5.71 —
        # the same BTC as every other Brazilian deep dive at Class A,
        # because all of them are R$ 10,000 at the same FX; only the
        # share count differs.
        self.assertAlmostEqual(10_000.0 / BOVA11_LIVE, 60.5694, places=4)
        self.assertAlmostEqual(10_000.0 / USD_BRL_LIVE, 1_751.31, places=2)
        self.assertAlmostEqual(btc_to_lock(10_000.0 / USD_BRL_LIVE, 1.80),
                               0.066366, places=6)
        self.assertAlmostEqual(btc_to_lock(10_000.0 / USD_BRL_LIVE, 2.10),
                               0.077426, places=6)

    def test_bova11_vol_above_band_first_print_watch(self):
        # 90-day 41.04% (Finnhub closes 9 Sep-8 Dec 2026, 62 closes;
        # base close 8 Sep R$ 184.79; the 8 Dec close is the B3
        # official close — the Finnhub series ends 7 Dec), 1-year
        # 26.74%, 21-session 28.62%: above the 40% band on the
        # 90-day print only — the third above-band print in the
        # registry, after mPETR4 (41.21%) and mITUB4 (46.20%), and
        # a hair below mPETR4's print. The Finnhub-only figure
        # through 7 Dec is 41.37%, so the breach survives either
        # source convention. There is no distribution adjustment:
        # BOVA11 distributes nothing, so the raw print IS the
        # adjusted print and the adjustment gap is 0.00.
        self.assertEqual(BOVA11_VOL_90D, 0.4104)
        self.assertEqual(BOVA11_VOL_90D_FH_ONLY, 0.4137)
        self.assertEqual(BOVA11_VOL_1Y, 0.2674)
        self.assertEqual(BOVA11_VOL_21D, 0.2862)
        self.assertEqual(class_for_vol(BOVA11_VOL_90D), "B")
        self.assertEqual(class_for_vol(BOVA11_VOL_90D_FH_ONLY), "B")
        self.assertEqual(class_for_vol(BOVA11_VOL_1Y), "A")
        self.assertEqual(class_for_vol(BOVA11_VOL_21D), "A")
        self.assertEqual(BOVA11_CLASS, "A")
        # One print above the band: stays Class A on watch, the
        # same position mPETR4 and mITUB4 are in (ASSET_REGISTRY.md
        # section 8). A second consecutive print above the band
        # at the March 2027 review reclassifies it to Class B.
        self.assertEqual(review_class([BOVA11_VOL_90D], "A"), ("A", "watch"))
        self.assertEqual(review_class([BOVA11_VOL_90D, BOVA11_VOL_90D], "A"),
                         ("B", "reclassified"))

    def test_bova11_drawdown_and_best_worst_days(self):
        # 90-day window: R$ 184.79 (8 Sep 2026) to R$ 165.10 (8 Dec),
        # a -10.66% slide; max drawdown -21.44% (R$ 205.55 on 9 Oct
        # to R$ 161.49 on 24 Nov) — the October election round-trip.
        self.assertAlmostEqual(165.10 / 184.79 - 1, -0.1066, places=3)
        self.assertAlmostEqual(161.49 / 205.55 - 1, -0.2144, places=3)
        # Worst day -14.51% (26 Oct, R$ 201.69 -> 172.42) — the
        # largest single-day fall in the registry, larger than
        # mITUB4's -13.66% the same day; best +7.55% (5 Oct,
        # R$ 190.00 -> 204.35). Both dates match mITUB4's worst
        # and best days: the index fell with its largest bank
        # holding.
        self.assertAlmostEqual(172.42 / 201.69 - 1, -0.1451, places=3)
        self.assertAlmostEqual(204.35 / 190.00 - 1, 0.0755, places=3)

    def test_bova11_scale_and_index_crosscheck(self):
        # Patrimônio R$ 16.31bn (7 Dec 2026 informe, dadosb3),
        # 98,050,000 cotas, 124,094 cotistas; market cap
        # R$ 16.19bn at the 8 Dec close. NAV per share
        # R$ 166.3322 (7 Dec) against a R$ 166.36 close: a +0.02%
        # premium — the price tracks the NAV to two hundredths
        # of a percent.
        self.assertAlmostEqual(98_050_000 * BOVA11_LIVE / 1e9, 16.19,
                               places=2)
        self.assertAlmostEqual((166.36 / 166.3322 - 1) * 100, 0.02,
                               places=2)
        # Index cross-check (no ADR, no second listing — the
        # cross-check is the index itself): the Ibovespa closed
        # 167,726 on 8 Dec, so BOVA11 is 0.98434 x IBOV/1000.
        self.assertAlmostEqual(BOVA11_LIVE / 167.726, 0.9843, places=4)
        # Top three holdings — VALE3 9.09%, ITUB4 8.79%, PETR4
        # 7.53% — are all three already deep-dived (sections
        # 6.3, 6.4, 6.8), the same overlap as mQQQ.
        self.assertAlmostEqual(9.09 + 8.79 + 7.53, 25.41, places=2)
        # 52-week range on closes: R$ 154.18 (5 Dec 2025) to
        # R$ 205.55 (9 Oct 2026); intraday extremes run wider —
        # R$ 152.04 (9 Dec 2025) to R$ 207.00 (5 Oct 2026).
        self.assertAlmostEqual(205.55 / 154.18 - 1, 0.3331, places=3)

    def test_bova11_liquidity_clears_threshold(self):
        # Average daily traded value R$ 1.01bn over the window
        # (Finnhub candles, ~5.59m shares a day); the B3's own
        # 6-month average is R$ 773.5m a day, Finnhub's own
        # figure R$ 833.71m. The R$ 500k/day B3 listing
        # threshold in section 1 is cleared by a factor of
        # ~1,500-2,000 on any of the three — below mPETR4,
        # mVALE3 and mITUB4 in absolute terms, but the deepest
        # index-mirror liquidity in the registry.
        self.assertGreater(1_012_215_969 / 500_000, 2000)
        self.assertGreater(773_502_638 / 500_000, 1500)
        self.assertGreater(833_710_000 / 500_000, 1600)
        # On 8 Dec itself 9,918,924 shares traded (stockanalysis),
        # R$ 1.64bn — above even the window average.
        self.assertAlmostEqual(9_918_924 * BOVA11_LIVE / 1e9, 1.64,
                               places=2)

    def test_xau_live_close_and_mint(self):
        self.assertEqual(XAU_LIVE, 3758.90)
        # US$ 10,000 = 2.6604 troy ounces at US$ 3,758.90 — one
        # mXAU is one troy ounce (31.1035 g), not a share. At the
        # Class A target of 180% the mint locks 0.378947 BTC, the
        # same BTC as mSPY, mAAPL, mMSFT and mQQQ, because
        # collateral depends on the dollar value minted, not on
        # the unit price.
        self.assertAlmostEqual(10_000.0 / XAU_LIVE, 2.6604, places=4)
        self.assertAlmostEqual(btc_to_lock(10_000.0, 1.80), 0.378947,
                               places=6)
        self.assertAlmostEqual(btc_to_lock(10_000.0, 2.10), 0.442105,
                               places=6)

    def test_xau_vol_inside_band_on_every_window(self):
        # 90-day 24.69% (Finnhub closes 9 Sep-8 Dec 2026, 65
        # sessions — spot gold trades through US market holidays,
        # so three more sessions than the 62-session equity
        # windows; daily log-return std 1.56% x sqrt(252)),
        # 1-year 29.06%, 21-session 28.28%: inside the 40% band
        # on every window, so Class A is confirmed with no watch
        # entry and no breach-rule machinery needed. Gold pays
        # nothing, so there is no distribution adjustment: the raw
        # print IS the adjusted print and the adjustment gap is
        # 0.00, the same as mBOVA11 and the opposite end of the
        # registry from mMXRF11's 1.59 points. Note the 90-day
        # print (24.69%) is essentially identical to mAAPL's
        # (24.65%): the "safe haven" was exactly as volatile as
        # Apple over this window.
        self.assertEqual(XAU_VOL_90D, 0.2469)
        self.assertEqual(XAU_VOL_1Y, 0.2906)
        self.assertEqual(XAU_VOL_21D, 0.2828)
        self.assertEqual(class_for_vol(XAU_VOL_90D), "A")
        self.assertEqual(class_for_vol(XAU_VOL_1Y), "A")
        self.assertEqual(class_for_vol(XAU_VOL_21D), "A")
        self.assertEqual(XAU_CLASS, "A")
        self.assertEqual(review_class([XAU_VOL_90D], "A"), ("A", "confirmed"))

    def test_xau_drawdown_and_best_worst_days(self):
        # 90-day window: US$ 4,355.71 (8 Sep 2026) to US$ 3,758.90
        # (8 Dec), a -13.70% slide; max drawdown -19.63%
        # (US$ 4,402.12 on 9 Sep to US$ 3,538.19 on 20 Nov) — a
        # grind, not a gap, like mVALE3's -25.84% slide at 31.39%
        # vol. Worst day -3.97% (28 Sep, US$ 4,284.97 ->
        # 4,114.99), best +3.31% (4 Nov, US$ 3,930.33 ->
        # 4,060.36) — the second-mildest worst day in the registry,
        # after mMSFT's -3.67%: gold's worst day in the window is
        # a normal bad day for an equity.
        self.assertAlmostEqual(3758.90 / 4355.705 - 1, -0.1370, places=3)
        self.assertAlmostEqual(3538.185 / 4402.115 - 1, -0.1963, places=3)
        self.assertAlmostEqual(4114.985 / 4284.97 - 1, -0.0397, places=3)
        self.assertAlmostEqual(4060.355 / 3930.325 - 1, 0.0331, places=3)
        # From the 52-week high (US$ 5,602.23 intraday, late Jan
        # 2026) to the 8 Dec close: -32.90%. The band measures
        # wiggle, not direction: gold fell by a third from its
        # high while printing "only" 29.06% 1-year vol.
        self.assertAlmostEqual(3758.90 / 5602.225 - 1, -0.3290, places=3)
        # 52-week range on closes: US$ 3,538.19 (20 Nov) to
        # US$ 5,418.55 (late Jan 2026), a +53.14% span.
        self.assertAlmostEqual(5418.545 / 3538.185 - 1, 0.5314, places=3)
        self.assertAlmostEqual(3758.90 / 5418.545 - 1, -0.3063, places=3)

    def test_xau_fix_vs_close_and_shanghai_crosscheck(self):
        # The LBMA PM fix (US$ 3,782.95, 15:00 London) and the New
        # York close (US$ 3,758.90) are US$ 24.05 apart on the same
        # day (+0.64%): for equities the fix IS the close, for gold
        # the fix and the close differ by construction, because the
        # auction prints hours before New York closes. The oracle
        # settles on the fix, not the close (ASSET_REGISTRY.md
        # section 6.10).
        self.assertEqual(LBMA_PM_FIX, 3782.95)
        self.assertAlmostEqual(LBMA_PM_FIX - XAU_LIVE, 24.05, places=2)
        self.assertAlmostEqual(LBMA_PM_FIX / XAU_LIVE - 1, 0.0064,
                               places=3)
        # Shanghai cross-check: SGE US$ 3,792 vs London PM
        # US$ 3,787 (rounded) is a +0.1% premium on 8 Dec — a
        # separate market with capital controls, so the premium is
        # a genuinely independent signal, not a second front-end
        # for the same feed.
        self.assertAlmostEqual(3792 / 3787 - 1, 0.001, places=3)

    def test_xau_scale_and_liquidity(self):
        # Above-ground stock ~224,200 tonnes (WGC, end Sep 2026):
        # jewellery 98,700 t (44%), bars and coins 48,100 t,
        # central banks 39,300 t (18%), ETFs 4,300 t, OTC 10,000 t,
        # other 23,800 t. At the 8 Dec close that stock is worth
        # ~US$ 27.09 trillion — the largest single-commodity stock
        # on Earth, and no issuer, no shares, no float to corner.
        self.assertAlmostEqual(224_200 * 32150.7 * XAU_LIVE / 1e12, 27.09,
                               places=2)
        # A year's reported supply (5,226.5 t, Oct 2025-Sep 2026:
        # 3,929.7 t mined + 1,374.2 t recycled, less 77.4 t of
        # hedge close-outs) is 2.33% of the stock — gold is a stock
        # market, not a flow market.
        self.assertAlmostEqual(5226.5 / 224_200, 0.0233, places=3)
        # Liquidity: LBMA net clearing, Oct 2026 — 17.2m oz a day,
        # US$ 70.5bn a day, 6,161 transfers (LBMA's own figures).
        # Gross LBMA trading in Q3 2026 ran 44.9m oz a day,
        # ~US$ 191bn; the WGC puts all-venue daily gold trading
        # at ~US$ 361bn in 2025. The US$ 1M/day listing threshold
        # in section 1 is cleared by a factor of ~70,000 on
        # clearing alone.
        self.assertGreater(70_500_000_000 / 1_000_000, 70_000)
        self.assertGreater(191_000_000_000 / 1_000_000, 190_000)
        # Central banks are the demand anchor: net 675 t in Jan-Sep
        # 2026 (+6% y/y), 321 t in Q3 alone (+42% y/y, ~30% of the
        # quarter's newly mined output); the PBoC's streak ran 24
        # consecutive months to Oct 2026 (reserves 2,435 t).
        self.assertGreater(675, 321)
        # London vaults held 9,821 t at end Sep 2026 — worth ~US$ 1.3tn
        # at the Q3 average PM price (US$ 4,262/oz), US$ 1.19tn at
        # the 8 Dec close.
        self.assertAlmostEqual(9_821 * 32150.7 * 4262 / 1e12, 1.35,
                               places=2)
        self.assertAlmostEqual(9_821 * 32150.7 * XAU_LIVE / 1e12, 1.19,
                               places=2)

    def test_vale3_peak_to_trough_fall_and_adr(self):
        # 90-day window: R$ 79.10 (9 Sep 2026) to R$ 55.19 (24 Nov),
        # a -30.23% drawdown; 90-day return -25.84% (79.02 -> 58.60).
        self.assertAlmostEqual(55.19 / 79.10 - 1, -0.3023, places=3)
        self.assertAlmostEqual(58.60 / 79.02 - 1, -0.2584, places=3)
        # Worst day -5.51% (24 Nov), best +4.01% (26 Oct).
        self.assertAlmostEqual(55.19 / 58.41 - 1, -0.0551, places=3)
        self.assertAlmostEqual(64.38 / 61.90 - 1, 0.0401, places=3)
        # ADR cross-check at the 1:1 ratio (1 ADS = 1 VALE3 share):
        # VALE US$ 10.21 implies R$ 58.30, -0.51% vs the B3 close.
        self.assertAlmostEqual(10.21 * USD_BRL_LIVE, 58.30, places=2)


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

    def test_petr4_holder_forgoes_966_39_brl_a_year(self):
        # R$ 3.92257/share trailing 12 months on 246.3661 shares.
        drag_brl = (10_000.0 / PETR4_LIVE) * PETR4_DIV_TTM
        self.assertAlmostEqual(drag_brl, 966.39, places=2)
        self.assertAlmostEqual(drag_brl / USD_BRL_LIVE, 169.24, places=2)
        # The 8 Dec 2026 ex-date alone (R$ 1.2104/share).
        self.assertAlmostEqual((10_000.0 / PETR4_LIVE) * 1.21036, 298.19,
                               places=2)
        # 9.66% yield at the 8 Dec close — the sharpest drag so far.
        self.assertAlmostEqual(PETR4_DIV_TTM / PETR4_LIVE, 0.0966, places=3)

    def test_msft_holder_forgoes_77_80_a_year(self):
        # US$ 3.71/share trailing 12 months (US$ 0.98 ex 19 Nov
        # 2026 + US$ 0.91 ex 20 Aug + US$ 0.91 ex 21 May + US$ 0.91
        # ex 19 Feb 2026) on 20.9696 shares.
        drag = (10_000.0 / MSFT_LIVE) * MSFT_DIV_TTM
        self.assertAlmostEqual(MSFT_DIV_TTM, 0.98 + 0.91 + 0.91 + 0.91,
                               places=9)
        self.assertAlmostEqual(drag, 77.80, places=2)
        # 0.78% yield at the 8 Dec close — the third-smallest drag
        # in the registry, after mAAPL (0.31%) and mQQQ (0.48%).
        self.assertAlmostEqual(MSFT_DIV_TTM / MSFT_LIVE, 0.0078, places=3)

    def test_qqq_holder_forgoes_47_56_a_year(self):
        # US$ 3.09/share trailing 12 months (US$ 0.7514 ex 21 Sep
        # 2026 + US$ 0.8135 ex 22 Jun + US$ 0.7328 ex 23 Mar
        # + US$ 0.7941 ex 22 Dec 2025) on 15.3910 shares.
        drag = (10_000.0 / QQQ_LIVE) * QQQ_DIV_TTM
        self.assertAlmostEqual(QQQ_DIV_TTM,
                               0.7514 + 0.8135 + 0.7328 + 0.7941,
                               places=2)  # 3.09 is the published TTM figure, rounded
        self.assertAlmostEqual(drag, 47.56, places=2)
        # 0.48% yield at the 8 Dec close — the second-smallest drag
        # in the registry, after mAAPL (0.31%).
        self.assertAlmostEqual(QQQ_DIV_TTM / QQQ_LIVE, 0.0048, places=3)

    def test_mxrf11_holder_forgoes_1357_39_brl_a_year(self):
        # R$ 1.185/share trailing 12 months (nine months at
        # R$ 0.100 and three at R$ 0.095 — Apr, Nov and Dec 2026)
        # on 1,145.4754 shares: the sharpest income drag in the
        # registry, 13.57% yield at the 8 Dec close — against
        # 9.66% for mPETR4 and 0.31% for mAAPL.
        drag_brl = (10_000.0 / MXRF11_LIVE) * MXRF11_DIST_TTM
        self.assertAlmostEqual(MXRF11_DIST_TTM, 9 * 0.100 + 3 * 0.095,
                               places=9)
        self.assertAlmostEqual(drag_brl, 1357.39, places=2)
        self.assertAlmostEqual(drag_brl / USD_BRL_LIVE, 237.72, places=2)
        self.assertAlmostEqual(drag_brl / 12, 113.12, places=2)
        # The Dec 2026 distribution alone (R$ 0.095/share, record
        # 30 Nov, payable 14 Dec 2026).
        self.assertAlmostEqual((10_000.0 / MXRF11_LIVE) * 0.095, 108.82,
                               places=2)
        self.assertAlmostEqual(MXRF11_DIST_TTM / MXRF11_LIVE, 0.1357,
                               places=3)

    def test_itub4_holder_forgoes_737_18_brl_a_year(self):
        # R$ 2.88532/share trailing 12 months (R$ 2.11894
        # extraordinary dividend ex 10 Dec 2025 + R$ 0.28783 JCP
        # ex 20 Mar 2026 + R$ 0.29855 JCP ex 19 Jun 2026 + 12 x
        # R$ 0.015 monthly JCP) on 255.4931 shares — the fourth
        # income drag in the registry, 7.37% yield at the 8 Dec
        # close. But the extraordinary dividend is 73% of the
        # total: ex-extraordinary the drag is R$ 195.80 a year
        # (1.96% yield), so the March 2027 review shows a much
        # smaller drag once it rolls out of the trailing 12 months.
        drag_brl = (10_000.0 / ITUB4_LIVE) * ITUB4_DIV_TTM
        self.assertAlmostEqual(ITUB4_DIV_TTM,
                               2.11894 + 0.28783 + 0.29855 + 12 * 0.015,
                               places=9)
        self.assertAlmostEqual(drag_brl, 737.18, places=2)
        self.assertAlmostEqual(drag_brl / USD_BRL_LIVE, 129.10, places=2)
        self.assertAlmostEqual(drag_brl / 12, 61.43, places=2)
        self.assertAlmostEqual(ITUB4_DIV_TTM / ITUB4_LIVE, 0.0737, places=3)
        self.assertAlmostEqual((ITUB4_DIV_TTM - 2.11894) / ITUB4_LIVE,
                               0.0196, places=3)

    def test_bova11_holder_forgoes_nothing(self):
        # R$ 0.00/share trailing 12 months on 60.5694 shares: the
        # fund reinvests the dividends its 80 holdings pay (it
        # tracks the total-return Ibovespa), so a real BOVA11
        # holder receives no distribution and a mirror holder
        # forgoes nothing — the first zero-drag asset in the
        # registry, and the first where WHITEPAPER.md section 5.4
        # is vacuous. The only income-side difference runs the
        # other way: the real holder pays the 0.13% expense ratio
        # through the NAV (~R$ 13.00 a year on R$ 10,000), and
        # the mirror holder pays none of it.
        drag_brl = (10_000.0 / BOVA11_LIVE) * BOVA11_DIST_TTM
        self.assertEqual(BOVA11_DIST_TTM, 0.0)
        self.assertAlmostEqual(drag_brl, 0.00, places=2)
        self.assertAlmostEqual(BOVA11_DIST_TTM / BOVA11_LIVE, 0.0000,
                               places=4)
        self.assertAlmostEqual(0.0013 * 10_000.0, 13.00, places=2)

    def test_xau_holder_forgoes_nothing(self):
        # US$ 0.00/oz trailing 12 months on 2.6604 oz: gold pays no
        # yield, no dividend, no coupon, so a real holder receives
        # nothing and a mirror holder forgoes nothing — the second
        # zero-drag asset in the registry, after mBOVA11, and the
        # cleaner case: there is not even a fund reinvesting
        # income. The carry runs the other way: a GLD holder pays
        # the 0.40% sponsor fee (~US$ 40.00 a year on US$ 10,000;
        # GLD held 1,029.87 t on 2 Dec 2026, ~US$ 123.9bn net
        # assets on 4 Dec) and a physical holder pays vaulting,
        # and the mirror holder pays neither.
        drag_usd = (10_000.0 / XAU_LIVE) * XAU_DIST_TTM
        self.assertEqual(XAU_DIST_TTM, 0.0)
        self.assertAlmostEqual(drag_usd, 0.00, places=2)
        self.assertAlmostEqual(XAU_DIST_TTM / XAU_LIVE, 0.0000,
                               places=4)
        self.assertAlmostEqual(0.0040 * 10_000.0, 40.00, places=2)

    def test_vale3_holder_forgoes_957_76_brl_a_year(self):
        # R$ 5.61249/share trailing 12 months (R$ 2.03072 ex 12 Aug
        # 2026 + R$ 3.58177 ex 12 Dec 2025) on 170.6485 shares.
        drag_brl = (10_000.0 / VALE3_LIVE) * VALE3_DIV_TTM
        self.assertAlmostEqual(VALE3_DIV_TTM, 2.03072 + 3.58177, places=5)
        self.assertAlmostEqual(drag_brl, 957.76, places=2)
        self.assertAlmostEqual(drag_brl / USD_BRL_LIVE, 167.73, places=2)
        # 9.58% yield at the 8 Dec close — second-sharpest drag,
        # a hair below mPETR4's 9.66%.
        self.assertAlmostEqual(VALE3_DIV_TTM / VALE3_LIVE, 0.0958, places=3)


class TestPhase1Funding(unittest.TestCase):
    """Phase 1 prototype funding math (PHASE1_PLAN.md section 6).

    Every number also appears in simulate.py section (i). The
    canonical mint is unfundable from a faucet, so the prototype
    mints a demo-sized position instead.
    """

    def test_canonical_usd10000_mint_at_180_locks_0_378947_btc(self):
        btc = btc_to_lock(10_000.0, 1.80)
        self.assertAlmostEqual(btc, 0.3789473684, places=9)
        self.assertEqual(btc_to_sats(btc), 37_894_737)

    def test_canonical_mint_needs_thousands_of_faucet_requests(self):
        sats = btc_to_sats(btc_to_lock(10_000.0, 1.80))
        self.assertEqual(faucet_requests_needed(sats, FAUCET_MAX_SATS), 3790)
        self.assertEqual(faucet_requests_needed(sats, FAUCET_MIN_SATS), 37895)

    def test_one_whole_share_is_too_big_for_a_faucet(self):
        # 1 mSPY at the live 8 Dec close US$ 724.36, 1 mAAPL at US$ 354.05,
        # both at the Class A 180% target.
        self.assertEqual(btc_to_sats(btc_to_lock(SPY_LIVE, 1.80)), 2_744_943)
        self.assertEqual(btc_to_sats(btc_to_lock(AAPL_LIVE, 1.80)), 1_341_663)
        self.assertGreater(btc_to_sats(btc_to_lock(SPY_LIVE, 1.80)),
                           BABYLON_FAUCET_SATS)

    def test_usd10_demo_mint_is_37895_sats(self):
        sats = btc_to_sats(btc_to_lock(10.0, 1.80))
        self.assertEqual(sats, 37_895)
        self.assertEqual(faucet_requests_needed(sats, FAUCET_MAX_SATS), 4)
        self.assertEqual(faucet_requests_needed(sats, FAUCET_MIN_SATS), 38)

    def test_single_babylon_request_covers_usd10_demo_only(self):
        demo10 = btc_to_sats(btc_to_lock(10.0, 1.80))
        demo100 = btc_to_sats(btc_to_lock(100.0, 1.80))
        self.assertGreaterEqual(BABYLON_FAUCET_SATS, demo10)
        self.assertLess(BABYLON_FAUCET_SATS, demo100)
        self.assertEqual(faucet_requests_needed(demo100, BABYLON_FAUCET_SATS), 4)

    def test_usd100_demo_mint_needs_38_requests_at_max_rate(self):
        sats = btc_to_sats(btc_to_lock(100.0, 1.80))
        self.assertEqual(sats, 378_947)
        self.assertEqual(faucet_requests_needed(sats, FAUCET_MAX_SATS), 38)
        self.assertEqual(faucet_requests_needed(sats, FAUCET_MIN_SATS), 379)


class TestEvidenceJudge(unittest.TestCase):
    """Maintenance amendment 2026-12-18."""

    def test_review_walks_the_whole_history(self):
        # Last-two-prints judging returned ("A", "confirmed")
        # and ("B", "unchanged") for these two histories.
        self.assertEqual(review_class([0.42, 0.42, 0.39], "A"),
                         ("B", "reclassified"))
        self.assertEqual(review_class([0.39, 0.38, 0.42], "B"),
                         ("A", "watch"))
        self.assertEqual(
            review_class([0.42, 0.42, 0.39, 0.38], "A"),
            ("A", "restored"))
        self.assertEqual(
            review_class([0.42, 0.39, 0.42, 0.42], "A"),
            ("B", "reclassified"))

    def test_missing_or_absurd_prints_refused(self):
        for bad in (math.nan, math.inf, -0.1, True, "0.3"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                class_for_vol(bad)
            with self.assertRaises(ValueError, msg=repr(bad)):
                review_class([bad], "A")
        with self.assertRaises(ValueError):
            review_class([], "A")
        with self.assertRaises(ValueError):
            review_class([0.9, 0.9], "C")

    def test_optimised_run_refuses_to_fake_verification(self):
        root = Path(__file__).resolve().parent.parent
        run = subprocess.run(
            [sys.executable, "-O", str(root / "simulate.py")],
            capture_output=True, text=True)
        self.assertEqual(run.returncode, 2)
        self.assertIn("strips the asserts", run.stderr)

    def test_cost_table_claims_no_tax_saving(self):
        root = Path(__file__).resolve().parent.parent
        run = subprocess.run(
            [sys.executable, str(root / "simulate.py")],
            capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("not comparable", run.stdout)
        self.assertIn("R$ 160-170, MORE than", run.stdout)
        self.assertNotIn("Mirror wins", run.stdout)
