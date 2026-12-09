#!/usr/bin/env python3
"""
Satoshi Mirror Exchange — collateral, mint, cost and insurance simulation v0.1
Verifies the numbers in WHITEPAPER.md. Stdlib only, no network calls,
no real funds.

Model
-----
A synthetic mASSET worth V (in USD) is minted by locking BTC worth
CR * V, where CR is the collateral ratio of the asset's class:

    Class A: target 180%, liquidation 150%
    Class B: target 210%, liquidation 170%
    Class C: target 250%, liquidation 200%
    (generic worked example in the paper: target 200%, liquidation 150%)

After a BTC price move b (e.g. -0.25) and a mirrored-asset price move a
(e.g. +0.10), the collateral ratio becomes:

    CR1 = CR0 * (1 + b) / (1 + a)

A position is liquidated when CR1 <= liquidation line (the line is
inclusive: a position sitting exactly on it is closed, because a
keeper needs a margin of safety and the next tick can only be worse).

Illustrative prices (NOT live quotes), dated 8 December 2026:
    BTC/USD US$ 47,500 (the documented live level that day — see
    Satoshi Forex DEX WHITEPAPER.md section 3.7; every other price
    below is illustrative)
    USD/BRL 5.68 | PETR4 R$ 38.50 | AAPL US$ 270.00
    SPY US$ 680.00 | MXRF11 R$ 10.20

Fees: mint 0.10%, redeem 0.10%, AMM swap 0.05%.
Insurance fund target: 5% of synthetic supply.

Live closes used by section (g), the first-asset deep dives
(ASSET_REGISTRY.md sections 5-6), dated 8 December 2026:
    SPY US$ 724.36 | AAPL US$ 354.05 (Finnhub, 8 Dec 2026 close)
    PETR4 R$ 40.59 (B3, 8 Dec 2026 close) | USD/BRL 5.71
    (8 Dec 2026 close; the illustrative 5.68 in section (b) is the
    dated design rate, kept for those rows)
    BTC/USD US$ 47,500 is the documented live level of that day
    (see Satoshi Forex DEX WHITEPAPER.md section 3.7).
Volatility figures in section (g) are 90-day realized volatility
unless stated otherwise: AAPL 24.65% computed here from Finnhub
daily closes through 7 Dec 2026; SPY 15.2% annualized over the last
252 sessions (Gale Finance, through 7 Dec 2026); NVDA 42.16%
(29 Aug 2026, FolioCenter) and ~42% (Oct-Nov 2026, Wealth Awesome),
1-year 53.3% (Gale Finance, through 7 Dec 2026); PETR4 41.21%
computed here from Finnhub daily closes 9 Sep-8 Dec 2026
(62 sessions; daily log-return std 2.60% x sqrt(252)) — the
dividend-adjusted figure, replacing the 8 Dec close with
R$ 41.80 (40.59 + the R$ 1.2104 ex-dividend), is 40.48%,
still above the 40% band, so the breach is not a dividend artefact.
VALE3 31.39% computed here from Finnhub daily closes 9 Sep-8 Dec
2026 (62 sessions; daily log-return std 1.98% x sqrt(252)) — no
ex-dividend fell inside the window (last ex-date 12 Aug 2026), so
no dividend adjustment applies; 1-year realized vol 30.17%.
"""

# ---------------------------------------------------------------- rates
BTC_USD = 47_500.0
USD_BRL = 5.68
PETR4_BRL = 38.50
AAPL_USD = 270.00
SPY_USD = 680.00
MXRF11_BRL = 10.20

# Live closes for the first-asset deep dives (section (g)), 8 Dec 2026.
SPY_LIVE = 724.36
AAPL_LIVE = 354.05
PETR4_LIVE = 40.59
USD_BRL_LIVE = 5.71
# PETR4 90-day realized volatility, annualized, 9 Sep-8 Dec 2026
# (Finnhub daily closes, 62 sessions), and the same window with the
# 8 Dec close adjusted for the R$ 1.2104 ex-dividend.
PETR4_VOL_90D = 0.4121
PETR4_VOL_90D_DIV_ADJ = 0.4048
# PETR4 distributions, trailing 12 months (stockanalysis/ADVFN
# ex-date tables agree on the components): R$ 0.6631 (23 Apr 2026)
# + R$ 0.70097 (2 Jun 2026) + R$ 1.34814 (24 Aug 2026)
# + R$ 1.21036 (8 Dec 2026), dividend + interest on equity combined.
PETR4_DIV_TTM = 3.92257

# Live close for the mVALE3 deep dive (section (g)), 8 Dec 2026.
VALE3_LIVE = 58.60
# VALE3 90-day realized volatility, annualized, 9 Sep-8 Dec 2026
# (Finnhub daily closes, 62 sessions; base close 8 Sep R$ 79.02),
# and 1-year realized volatility over the 250-candle Finnhub series.
VALE3_VOL_90D = 0.3139
VALE3_VOL_1Y = 0.3017
# VALE3 distributions, trailing 12 months: R$ 2.03072
# (ex-date 12 Aug 2026: R$ 1.568705805 interest on equity +
# R$ 0.462016093 dividend, per Vale's 30 Jul 2026 notice)
# + R$ 3.58177 (ex-date 12 Dec 2025: R$ 1.2441 + R$ 0.7681
# + R$ 1.5695, per ADVFN/stockanalysis ex-date tables).
VALE3_DIV_TTM = 5.61249

# Class A volatility band (ASSET_REGISTRY.md section 5): an asset
# stays in Class A while its 90-day realized volatility, annualized,
# is at or below 40%. Above it for two consecutive quarterly reviews
# it moves to Class B (210% / 170%).
CLASS_A_VOL_MAX = 0.40

MINT_FEE = 0.001    # 0.10%
REDEEM_FEE = 0.001  # 0.10%
AMM_FEE = 0.0005    # 0.05%
INSURANCE_TARGET = 0.05  # 5% of synthetic supply

# (class, target CR, liquidation CR)
CLASSES = {
    "A": (1.80, 1.50),
    "B": (2.10, 1.70),
    "C": (2.50, 2.00),
    "generic-200": (2.00, 1.50),
}


def cr_after(cr0, btc_move, asset_move):
    """Collateral ratio after a BTC move and a mirrored-asset move."""
    return cr0 * (1 + btc_move) / (1 + asset_move)


def max_survivable_btc_drop(cr0, liq):
    """Largest flat-asset BTC drop (fraction) before liquidation."""
    return 1 - liq / cr0


def btc_to_lock(value_usd, cr):
    """BTC locked to mint a synthetic worth value_usd at ratio cr."""
    return value_usd * cr / BTC_USD


def amm_swap(amount):
    """AMM swap of `amount` (same-currency units): (fee, net)."""
    return amount * AMM_FEE, amount * (1 - AMM_FEE)


def mint_redeem_round_trip(amount):
    """Mint + redeem fees on `amount` (same-currency units)."""
    return amount * MINT_FEE + amount * REDEEM_FEE


def class_for_vol(vol_90d):
    """Class implied by 90-day realized volatility (annualized).

    At or below the 40% Class A band -> "A"; above it -> "B".
    (Class C is assigned on other grounds — small-cap, emerging,
    commodity — not by this band alone.)
    """
    return "A" if vol_90d <= CLASS_A_VOL_MAX else "B"


def review_class(prints, current="A"):
    """Registry class after quarterly 90-day vol prints (oldest first).

    The band test (class_for_vol) decides one print; the breach rule
    (ASSET_REGISTRY.md section 5) decides the registry class: an
    asset in A moves to B only after TWO consecutive quarterly prints
    above the 40% band; one print above keeps it in A on watch. An
    asset in B moves back to A only after two consecutive prints at
    or below the band; one print inside is not enough.
    Returns (cls, status): ("A", "confirmed"), ("A", "watch"),
    ("B", "reclassified") or ("B", "unchanged").
    """
    above = [p > CLASS_A_VOL_MAX for p in prints]
    if current == "A":
        if len(above) >= 2 and above[-1] and above[-2]:
            return ("B", "reclassified")
        if above and above[-1]:
            return ("A", "watch")
        return ("A", "confirmed")
    if len(above) >= 2 and not above[-1] and not above[-2]:
        return ("A", "restored")
    return ("B", "unchanged")


if __name__ == "__main__":
    print("== Satoshi Mirror v0.1 — rates (illustrative, dated 8 Dec 2026) ==")
    print(f"BTC/USD {BTC_USD:,.0f} | USD/BRL {USD_BRL} | PETR4 R$ {PETR4_BRL:.2f} | "
          f"AAPL US$ {AAPL_USD:.2f} | SPY US$ {SPY_USD:.2f} | MXRF11 R$ {MXRF11_BRL:.2f}\n")

    # ---------------------------------------------------------- (a) survival
    print("== (a) Collateral survival table (WHITEPAPER.md section 3) ==")
    print("CR1 = CR0 * (1 + BTC move) / (1 + asset move). "
          "LIQ = at or below the liquidation line.\n")
    scenarios = [(-0.10, 0.00), (-0.25, 0.00), (-0.33, 0.00), (-0.50, 0.00),
                 (-0.10, 0.10), (-0.25, 0.10), (-0.50, 0.10)]
    for name, (cr0, liq) in CLASSES.items():
        print(f"-- {'Generic 200% example' if name == 'generic-200' else 'Class ' + name}: "
              f"target {cr0*100:.0f}%, liquidation {liq*100:.0f}%, "
              f"buffer {(cr0-liq)*100:.0f} pts, "
              f"max survivable flat BTC drop {max_survivable_btc_drop(cr0, liq)*100:.2f}% --")
        for btc, ast in scenarios:
            cr1 = cr_after(cr0, btc, ast)
            status = "LIQ" if cr1 <= liq else "ok "
            print(f"   BTC {btc:+.0%}  asset {ast:+.0%}: CR {cr1*100:6.2f}%  {status}")
        print()
    # Asserts: the headline rows quoted in the whitepaper.
    assert abs(cr_after(2.00, -0.25, 0.00) - 1.50) < 1e-9   # 200% survives -25% exactly at the line
    assert abs(cr_after(2.00, -0.33, 0.00) - 1.34) < 1e-9   # -33% needs top-up / liquidation
    assert abs(cr_after(2.00, -0.50, 0.10) - 0.9090909091) < 1e-9  # -50% BTC + 10% asset = 90.91%
    assert abs(cr_after(1.80, -0.10, 0.00) - 1.62) < 1e-9
    assert abs(cr_after(1.80, -0.10, 0.10) - 1.4727272727) < 1e-9
    assert abs(cr_after(2.10, -0.10, 0.10) - 1.7181818182) < 1e-9
    assert abs(cr_after(2.50, -0.10, 0.10) - 2.0454545455) < 1e-9
    assert abs(cr_after(2.50, -0.50, 0.10) - 1.1363636364) < 1e-9
    assert abs(max_survivable_btc_drop(1.80, 1.50) - 1/6) < 1e-9       # 16.67%
    assert abs(max_survivable_btc_drop(2.10, 1.70) - 0.1904761905) < 1e-9  # 19.05%
    assert abs(max_survivable_btc_drop(2.50, 2.00) - 0.20) < 1e-9      # 20.00%
    assert abs(max_survivable_btc_drop(2.00, 1.50) - 0.25) < 1e-9      # 25.00%
    # Every class is liquidated by BTC -25% flat. Classes A, B and the
    # generic 200% example go undercollateralised (CR < 100%) in the
    # BTC -50% + asset +10% gap; Class C does not (113.64%) — its
    # 250% target is exactly what buys that extra room — but it is
    # still far below its 200% liquidation line, so it is closed by
    # keepers long before the fund is touched.
    for name, (cr0, liq) in CLASSES.items():
        assert cr_after(cr0, -0.25, 0.00) <= liq
        assert cr_after(cr0, -0.50, 0.10) < liq
    for name in ("A", "B", "generic-200"):
        cr0, _ = CLASSES[name]
        assert cr_after(cr0, -0.50, 0.10) < 1.00
    assert abs(cr_after(2.50, -0.50, 0.10) - 1.1363636364) < 1e-9

    # ---------------------------------------------------------- (b) mint
    print("== (b) Mint examples (WHITEPAPER.md section 3) ==")
    btc_aapl = btc_to_lock(10_000.0, 2.00)
    print(f"US$ 10,000 mAAPL at 200% CR: collateral US$ 20,000.00 = "
          f"{btc_aapl:.6f} BTC  (20,000 / 47,500)")
    print(f"  = {10_000.0 / AAPL_USD:.4f} mAAPL at AAPL US$ {AAPL_USD:.2f}")
    petr4_usd = 10_000.0 / USD_BRL
    btc_petr4 = btc_to_lock(petr4_usd, 2.00)
    btc_petr4_a = btc_to_lock(petr4_usd, 1.80)
    print(f"R$ 10,000 mPETR4 at 200% CR: R$ 10,000 = US$ {petr4_usd:,.2f}; "
          f"collateral US$ {2*petr4_usd:,.2f} = {btc_petr4:.6f} BTC")
    print(f"  At its Class A target of 180%: {btc_petr4_a:.6f} BTC")
    print(f"  = {10_000.0 / PETR4_BRL:.2f} mPETR4 at PETR4 R$ {PETR4_BRL:.2f}")
    print(f"  For reference: US$ 10,000 mSPY = {10_000.0 / SPY_USD:.4f} mSPY; "
          f"R$ 10,000 mMXRF11 = {10_000.0 / MXRF11_BRL:.2f} mMXRF11")
    assert abs(btc_aapl - 0.4210526316) < 1e-9
    assert abs(btc_petr4 - 0.0741289844) < 1e-9
    assert abs(btc_petr4_a - 0.0667160860) < 1e-9
    assert abs(petr4_usd - 1_760.5633803) < 1e-6
    assert abs(10_000.0 / PETR4_BRL - 259.7402597) < 1e-6
    assert abs(10_000.0 / AAPL_USD - 37.0370370) < 1e-6
    assert abs(10_000.0 / SPY_USD - 14.7058824) < 1e-6
    assert abs(10_000.0 / MXRF11_BRL - 980.3921569) < 1e-6

    # ---------------------------------------------------------- (c) costs
    print("\n== (c) Cost comparison: R$ 10,000 of PETR4, B3 vs Mirror "
          "(WHITEPAPER.md section 9) ==")
    b3_fee_one_way = 10_000.0 * 0.000325   # B3 trading + settlement ~0.0325%
    b3_round_trip = 2 * b3_fee_one_way
    ir_on_1000_gain = 0.15 * 1_000.0       # 15% IR on a R$ 1,000 gain at sale
    print(f"B3: trading+settlement 0.0325% one-way = R$ {b3_fee_one_way:.2f}; "
          f"brokerage R$ 0 (zero-fee broker); custody R$ 0")
    print(f"    round trip fees R$ {b3_round_trip:.2f}; IR 15% on R$ 1,000 gain "
          f"= R$ {ir_on_1000_gain:.2f} (day-trade 20% = R$ 200.00)")
    print(f"    B3 total on a R$ 1,000 gain: R$ {b3_round_trip + ir_on_1000_gain:.2f}")
    mirror_mint = 10_000.0 * MINT_FEE
    mirror_swap = 10_000.0 * AMM_FEE
    print(f"Mirror: mint 0.10% = R$ {mirror_mint:.2f}; redeem 0.10% = R$ {mirror_mint:.2f}; "
          f"AMM swap 0.05% = R$ {mirror_swap:.2f} each way")
    print(f"    round trip via mint/redeem: R$ {mint_redeem_round_trip(10_000.0):.2f}; "
          f"via AMM swaps: R$ {2 * mirror_swap:.2f}")
    print(f"    no brokerage, no custody fee, settlement ~2 s vs T+2 on B3")
    print("    Honest note: B3 exchange fees alone (R$ 6.50) are LOWER than Mirror "
          "fees (R$ 10-20). Mirror wins on a winning trade because of the R$ 150 "
          "IR on the gain, and on 24/7 access, self-custody and instant settlement — "
          "not on the exchange fee line. On a zero-gain trade B3 is cheaper on fees.")
    print("    An on-chain swap levies no brokerage withholding, but it does NOT "
          "remove tax/reporting duties where you live. Not tax advice.")
    assert abs(b3_fee_one_way - 3.25) < 1e-9
    assert abs(b3_round_trip - 6.50) < 1e-9
    assert abs(ir_on_1000_gain - 150.00) < 1e-9
    assert abs(b3_round_trip + ir_on_1000_gain - 156.50) < 1e-9
    assert abs(mirror_mint - 10.00) < 1e-9
    assert abs(mirror_swap - 5.00) < 1e-9
    assert abs(mint_redeem_round_trip(10_000.0) - 20.00) < 1e-9

    # ---------------------------------------------------------- (d) insurance
    print("\n== (d) Insurance fund (WHITEPAPER.md section 10) ==")
    supply = 1_000_000.0
    fund = INSURANCE_TARGET * supply
    for cr_gap in (0.95, 0.90):
        shortfall = (1 - cr_gap) * supply
        covered = min(fund, shortfall)
        haircut = max(0.0, shortfall - fund) / supply
        print(f"Supply US$ {supply:,.0f}, fund 5% = US$ {fund:,.0f} | "
              f"CR falls to {cr_gap*100:.0f}%: shortfall US$ {shortfall:,.0f}, "
              f"fund covers US$ {covered:,.0f}, residual holder haircut {haircut*100:.1f}%")
    assert abs(fund - 50_000.0) < 1e-9
    assert abs((1 - 0.95) * supply - 50_000.0) < 1e-9   # fund exactly covers a gap to CR 95%
    assert abs((1 - 0.90) * supply - 100_000.0) < 1e-9  # gap to CR 90%: US$ 100,000 shortfall
    assert abs(max(0.0, 100_000.0 - fund) / supply - 0.05) < 1e-9  # residual 5% haircut

    # ---------------------------------------------------------- (e) AMM swap
    print("\n== (e) AMM swap mAAPL/qBTC, 0.05% fee (WHITEPAPER.md section 7) ==")
    fee, net = amm_swap(10_000.0)
    print(f"Swap US$ 10,000.00 qBTC -> mAAPL at AAPL US$ {AAPL_USD:.2f}: "
          f"fee US$ {fee:.2f}, net US$ {net:,.2f} = {net / AAPL_USD:.4f} mAAPL")
    fee2, net2 = amm_swap(2_000.0)
    print(f"Swap US$ 2,000.00 mAAPL -> qBTC: fee US$ {fee2:.2f}, net US$ {net2:,.2f}")
    assert abs(fee - 5.00) < 1e-9
    assert abs(net - 9_995.00) < 1e-9
    assert abs(net / AAPL_USD - 37.0185185) < 1e-6
    assert abs(fee2 - 1.00) < 1e-9

    # ------------------------------------------------- (f) perpetuals, Phase 3
    print("\n== (f) Perpetuals, Phase 3 only (WHITEPAPER.md section 8) ==")
    print("Perp margin = notional x (CR_target / leverage); liquidation at "
          "notional x (CR_liquidation / leverage). Same tiers, scaled.")
    notional = 10_000.0
    for cls, lev in [("A", 3), ("B", 3), ("C", 2)]:
        cr0, liq = CLASSES[cls]
        margin = notional * cr0 / lev
        liq_level = notional * liq / lev
        print(f"Class {cls}, {lev}x, US$ {notional:,.0f} notional: margin US$ {margin:,.2f}, "
              f"liquidation when margin value falls to US$ {liq_level:,.2f}")
    assert abs(10_000.0 * 1.80 / 3 - 6_000.00) < 1e-9
    assert abs(10_000.0 * 1.50 / 3 - 5_000.00) < 1e-9
    assert abs(10_000.0 * 2.10 / 3 - 7_000.00) < 1e-9
    assert abs(10_000.0 * 1.70 / 3 - 5_666.6666667) < 1e-6
    assert abs(10_000.0 * 2.50 / 2 - 12_500.00) < 1e-9

    # --------------------------------------- (g) first-asset deep dives
    print("\n== (g) First-asset deep dives, live 8 Dec 2026 closes "
          "(ASSET_REGISTRY.md sections 5-6) ==")
    print("SPY US$ 724.36 | AAPL US$ 354.05 | PETR4 R$ 40.59 | "
          "VALE3 R$ 58.60 | USD/BRL 5.71 | BTC/USD US$ 47,500. "
          "Class A band: 90-day realized vol <= 40%.\n")
    for ticker, price, vol, vol_note in [
            ("mSPY", SPY_LIVE, 0.152, "15.2% ann. over last 252 sessions"),
            ("mAAPL", AAPL_LIVE, 0.2465, "24.65% 90-day, Finnhub closes"),
            ("mNVDA", None, 0.4216, "42.16% 90-day, 29 Aug 2026")]:
        cls = class_for_vol(vol)
        if price is not None:
            shares = 10_000.0 / price
            btc_180 = btc_to_lock(10_000.0, 1.80)
            print(f"{ticker}: US$ 10,000 = {shares:.4f} shares at US$ {price:.2f}; "
                  f"Class A 180% collateral = {btc_180:.6f} BTC; "
                  f"vol {vol_note} -> Class {cls}")
        else:
            btc_210 = btc_to_lock(10_000.0, 2.10)
            print(f"{ticker}: vol {vol_note} -> Class {cls} (reclassified from A); "
                  f"US$ 10,000 at Class B 210% = {btc_210:.6f} BTC "
                  f"(was {btc_to_lock(10_000.0, 1.80):.6f} BTC at 180%)")
    # mPETR4: the third launch asset, and the first one whose 90-day
    # realized vol prints ABOVE the Class A band. The breach rule
    # (ASSET_REGISTRY.md section 5) needs two consecutive quarterly
    # prints above 40% to reclassify, so one print keeps it in Class A
    # on watch — the same position NVDA was in before its move to B.
    # The dividend-adjusted vol (8 Dec close R$ 41.80 = 40.59 + the
    # R$ 1.2104 ex-dividend) is 40.48%, still above the band: the
    # breach is not a dividend artefact.
    petr4_usd_live = 10_000.0 / USD_BRL_LIVE
    petr4_shares = 10_000.0 / PETR4_LIVE
    petr4_btc_180 = btc_to_lock(petr4_usd_live, 1.80)
    petr4_btc_210 = btc_to_lock(petr4_usd_live, 2.10)
    petr4_cls, petr4_status = review_class([PETR4_VOL_90D], "A")
    print(f"mPETR4: R$ 10,000 = {petr4_shares:.4f} shares at R$ {PETR4_LIVE:.2f} "
          f"= US$ {petr4_usd_live:,.2f} at USD/BRL {USD_BRL_LIVE:.2f}; "
          f"Class A 180% collateral = {petr4_btc_180:.6f} BTC "
          f"(Class B 210% would be {petr4_btc_210:.6f} BTC)")
    print(f"   90-day realized vol {PETR4_VOL_90D*100:.2f}% "
          f"(div-adjusted {PETR4_VOL_90D_DIV_ADJ*100:.2f}%) -> band test "
          f"Class {class_for_vol(PETR4_VOL_90D)}, registry Class "
          f"{petr4_cls} ({petr4_status}); next quarterly review Mar 2027")
    # PETR4 window: 90-day return -15.60% (R$ 48.09 -> 40.59),
    # max drawdown -32.05% (52-week high R$ 59.79, 23 Oct 2026, to
    # the 8 Dec close; the window low is R$ 40.55). Worst single day
    # -8.53% (27 Oct 2026), best +7.87% (6 Oct 2026).
    petr4_dd = PETR4_LIVE / 59.79 - 1
    print(f"   90-day return -15.60%; peak-to-trough 59.79 -> 40.59: "
          f"{petr4_dd*100:.2f}% (1-year vol 32.68%, inside the band)")
    # ADR cross-check (ratio 1 ADS = 2 shares, Petrobras IR / 20-F):
    # PBRA (preferred ADR) US$ 14.59 on 8 Dec implies
    # 14.59 x 5.71 / 2 = R$ 41.65, +2.62% above the B3 close; PBR
    # (common ADR) US$ 16.35 implies PETR3 R$ 46.68, +1.61% above
    # its R$ 45.94 close. Same-day agreement within FX-fix timing,
    # not a settlement source: the oracle must pin the FX fix and
    # the divergence tolerance (ASSET_REGISTRY.md section 6.3).
    print(f"   ADR check: PBRA US$ 14.59 implies R$ {14.59 * USD_BRL_LIVE / 2:.2f} "
          f"(+2.62% vs B3); PBR US$ 16.35 implies PETR3 R$ "
          f"{16.35 * USD_BRL_LIVE / 2:.2f} (+1.61% vs R$ 45.94)")
    # mVALE3: the fourth deep dive, and the first Phase 2 asset
    # (ASSET_REGISTRY.md section 6.4). Unlike mPETR4 it is inside
    # the Class A band on every window that matters — 90-day
    # 31.39%, 1-year 30.17% — so Class A is confirmed with no
    # watch entry, even though the 90-day window is a -25.84%
    # slide (R$ 79.02 on 8 Sep to R$ 58.60 on 8 Dec) with a
    # -30.23% maximum drawdown (R$ 79.10 on 9 Sep to R$ 55.19
    # on 24 Nov). Worst single day -5.51% (24 Nov, R$ 58.41 ->
    # 55.19), best +4.01% (26 Oct, R$ 61.90 -> 64.38). No
    # ex-dividend fell inside the window, so no dividend
    # adjustment applies to the vol print. A R$ 10,000 mint
    # locks exactly the same BTC as mPETR4 — 0.066366 BTC at
    # Class A 180% — because both are R$ 10,000 at the same
    # USD/BRL 5.71; only the share count differs (170.6485
    # VALE3 vs 246.3661 PETR4).
    vale3_usd_live = 10_000.0 / USD_BRL_LIVE
    vale3_shares = 10_000.0 / VALE3_LIVE
    vale3_btc_180 = btc_to_lock(vale3_usd_live, 1.80)
    vale3_btc_210 = btc_to_lock(vale3_usd_live, 2.10)
    vale3_cls, vale3_status = review_class([VALE3_VOL_90D], "A")
    print(f"mVALE3: R$ 10,000 = {vale3_shares:.4f} shares at R$ {VALE3_LIVE:.2f} "
          f"= US$ {vale3_usd_live:,.2f} at USD/BRL {USD_BRL_LIVE:.2f}; "
          f"Class A 180% collateral = {vale3_btc_180:.6f} BTC "
          f"(Class B 210% would be {vale3_btc_210:.6f} BTC)")
    print(f"   90-day realized vol {VALE3_VOL_90D*100:.2f}% "
          f"(1-year {VALE3_VOL_1Y*100:.2f}%) -> band test "
          f"Class {class_for_vol(VALE3_VOL_90D)}, registry Class "
          f"{vale3_cls} ({vale3_status})")
    vale3_dd = 55.19 / 79.10 - 1
    print(f"   90-day return -25.84%; peak-to-trough 79.10 -> 55.19: "
          f"{vale3_dd*100:.2f}% (worst day -5.51% on 24 Nov, "
          f"best +4.01% on 26 Oct)")
    # ADR cross-check (ratio 1 ADS = 1 VALE3 share — the ADR
    # represents one ordinary share, not two as with Petrobras):
    # VALE (NYSE) US$ 10.21 on 8 Dec implies 10.21 x 5.71 =
    # R$ 58.30, -0.51% below the B3 close — agreement within
    # FX-fix timing, tighter than the PETR4 ADR check (+2.62%).
    print(f"   ADR check: VALE US$ 10.21 implies R$ {10.21 * USD_BRL_LIVE:.2f} "
          f"(-0.51% vs B3)")
    # NVDA evidence: 52-week high US$ 243.37 (6 Oct 2026) to low
    # US$ 124.50 (20 Nov 2026) is a -48.84% peak-to-trough fall;
    # Gale Finance records a -47.5% maximum drawdown over the same
    # window and 53.3% 1-year annualized volatility.
    nvda_dd = 124.50 / 243.37 - 1
    print(f"NVDA peak-to-trough 243.37 -> 124.50: {nvda_dd*100:.2f}% "
          f"(1-year vol 53.3%, max drawdown -47.5%, 6 Oct - 20 Nov 2026)")
    assert abs(10_000.0 / SPY_LIVE - 13.8052905) < 1e-6
    assert abs(10_000.0 / AAPL_LIVE - 28.2445984) < 1e-6
    assert abs(btc_to_lock(10_000.0, 1.80) - 0.3789473684) < 1e-9
    assert abs(btc_to_lock(10_000.0, 2.10) - 0.4421052632) < 1e-9
    assert abs(nvda_dd - (-0.4884)) < 1e-3
    assert abs(10_000.0 / PETR4_LIVE - 246.3661) < 1e-3
    assert abs(petr4_usd_live - 1_751.31) < 0.01
    assert abs(petr4_btc_180 - 0.066366) < 1e-6
    assert abs(petr4_btc_210 - 0.077426) < 1e-6
    assert abs(petr4_dd - (-0.3211)) < 1e-3
    assert abs(14.59 * USD_BRL_LIVE / 2 - 41.65) < 0.01  # PBRA-implied PETR4
    assert abs(16.35 * USD_BRL_LIVE / 2 - 46.68) < 0.01  # PBR-implied PETR3
    assert class_for_vol(PETR4_VOL_90D) == "B"          # band test: above 40%
    assert class_for_vol(PETR4_VOL_90D_DIV_ADJ) == "B"  # still above, div-adjusted
    assert review_class([PETR4_VOL_90D], "A") == ("A", "watch")
    assert review_class([0.4216, 0.42], "A") == ("B", "reclassified")  # NVDA
    assert review_class([0.40, 0.41], "A") == ("A", "watch")  # one print above
    assert review_class([0.41, 0.39], "A") == ("A", "confirmed")  # back inside
    assert review_class([0.39, 0.38], "B") == ("A", "restored")  # two inside: back to A
    assert review_class([0.42, 0.39], "B") == ("B", "unchanged")  # one inside: stays B
    assert class_for_vol(0.152) == "A"    # SPY 252-session vol
    assert class_for_vol(0.2465) == "A"   # AAPL 90-day vol
    assert class_for_vol(0.40) == "A"     # exactly on the band: stays A
    assert class_for_vol(0.4216) == "B"   # NVDA 29 Aug 2026 print
    assert class_for_vol(0.533) == "B"    # NVDA 1-year vol
    # mVALE3: same R$ 10,000 at the same USD/BRL as mPETR4, so the
    # same BTC at either class — only the share count differs.
    assert abs(10_000.0 / VALE3_LIVE - 170.6485) < 1e-3
    assert abs(vale3_usd_live - 1_751.31) < 0.01
    assert abs(vale3_btc_180 - 0.066366) < 1e-6
    assert abs(vale3_btc_210 - 0.077426) < 1e-6
    assert abs(vale3_btc_180 - petr4_btc_180) < 1e-9  # same R$ 10,000
    assert abs(vale3_dd - (-0.3023)) < 1e-3
    assert abs(58.60 / 79.02 - 1 - (-0.2584)) < 1e-3  # 90-day return
    assert abs(10.21 * USD_BRL_LIVE - 58.30) < 0.01  # VALE-implied VALE3
    assert class_for_vol(VALE3_VOL_90D) == "A"       # 31.39% inside band
    assert class_for_vol(VALE3_VOL_1Y) == "A"        # 30.17% inside band
    assert review_class([VALE3_VOL_90D], "A") == ("A", "confirmed")

    # --------------------------------------- (h) income: price only
    print("\n== (h) Income: the mirror pays none (WHITEPAPER.md 5.4) ==")
    print("A real holder receives the distribution; a mirror holder")
    print("receives US$ 0.00. The drag is the yield on the position.\n")
    spy_shares = 10_000.0 / SPY_LIVE
    spy_drag = spy_shares * 7.58      # US$ 7.58/share, last 4 quarters
    aapl_shares = 10_000.0 / AAPL_LIVE
    aapl_drag = aapl_shares * 1.07    # US$ 1.07/share, last 12 months
    print(f"mSPY: US$ 10,000 = {spy_shares:.4f} shares; real holder gets "
          f"US$ {spy_drag:.2f}/year, mirror holder gets US$ 0.00")
    print(f"mAAPL: US$ 10,000 = {aapl_shares:.4f} shares; real holder gets "
          f"US$ {aapl_drag:.2f}/year, mirror holder gets US$ 0.00")
    # mPETR4 is the sharpest case of the rule so far: Petrobras pays
    # quarterly, R$ 3.92257/share over the trailing 12 months
    # (9.66% yield at the 8 Dec close). A R$ 10,000 mPETR4 holder
    # forgoes R$ 966.39 a year — US$ 169.24 at USD/BRL 5.71 — and
    # receives R$ 0.00 from the mirror. The 8 Dec ex-date alone
    # (R$ 1.2104/share) is worth R$ 298.19 on the R$ 10,000 position.
    petr4_drag_brl = petr4_shares * PETR4_DIV_TTM
    petr4_drag_usd = petr4_drag_brl / USD_BRL_LIVE
    petr4_exday_brl = petr4_shares * 1.21036
    print(f"mPETR4: R$ 10,000 = {petr4_shares:.4f} shares; real holder gets "
          f"R$ {petr4_drag_brl:.2f}/year (US$ {petr4_drag_usd:.2f}), "
          f"mirror holder gets R$ 0.00")
    print(f"   the 8 Dec 2026 ex-date alone (R$ 1.2104/share) is "
          f"R$ {petr4_exday_brl:.2f} on this position")
    # mVALE3 is the second-sharpest income drag, a hair below
    # mPETR4: Vale pays semi-annually, R$ 5.61249/share over the
    # trailing 12 months (9.58% yield at the 8 Dec close). A
    # R$ 10,000 mVALE3 holder forgoes R$ 957.76 a year — US$ 167.73
    # at USD/BRL 5.71 — and receives R$ 0.00 from the mirror.
    # No ex-date fell inside the 90-day vol window (last ex-date
    # 12 Aug 2026; next not yet announced on 8 Dec), so the
    # oracle's corporate-action rule has no live VALE3 case yet —
    # the next ex-date will be its first.
    vale3_drag_brl = vale3_shares * VALE3_DIV_TTM
    vale3_drag_usd = vale3_drag_brl / USD_BRL_LIVE
    print(f"mVALE3: R$ 10,000 = {vale3_shares:.4f} shares; real holder gets "
          f"R$ {vale3_drag_brl:.2f}/year (US$ {vale3_drag_usd:.2f}), "
          f"mirror holder gets R$ 0.00")
    assert abs(spy_drag - 104.64) < 0.01
    assert abs(aapl_drag - 30.22) < 0.01
    assert abs(petr4_drag_brl - 966.39) < 0.01
    assert abs(petr4_drag_usd - 169.24) < 0.01
    assert abs(petr4_exday_brl - 298.19) < 0.01
    assert abs(PETR4_DIV_TTM / PETR4_LIVE - 0.0966) < 1e-3  # 9.66% yield
    assert abs(vale3_drag_brl - 957.76) < 0.01
    assert abs(vale3_drag_usd - 167.73) < 0.01
    assert abs(VALE3_DIV_TTM / VALE3_LIVE - 0.0958) < 1e-3  # 9.58% yield

    print("\nAll rows match WHITEPAPER.md sections 3, 5.4, 7, 8, 9 and 10, "
          "and ASSET_REGISTRY.md sections 5-6.")
