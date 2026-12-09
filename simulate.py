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
    BTC/USD US$ 47,500 is the documented live level of that day
    (see Satoshi Forex DEX WHITEPAPER.md section 3.7).
Volatility figures in section (g) are 90-day realized volatility
unless stated otherwise: AAPL 24.65% computed here from Finnhub
daily closes through 7 Dec 2026; SPY 15.2% annualized over the last
252 sessions (Gale Finance, through 7 Dec 2026); NVDA 42.16%
(29 Aug 2026, FolioCenter) and ~42% (Oct-Nov 2026, Wealth Awesome),
1-year 53.3% (Gale Finance, through 7 Dec 2026).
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
    print("SPY US$ 724.36 | AAPL US$ 354.05 | BTC/USD US$ 47,500. "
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
    assert class_for_vol(0.152) == "A"    # SPY 252-session vol
    assert class_for_vol(0.2465) == "A"   # AAPL 90-day vol
    assert class_for_vol(0.40) == "A"     # exactly on the band: stays A
    assert class_for_vol(0.4216) == "B"   # NVDA 29 Aug 2026 print
    assert class_for_vol(0.533) == "B"    # NVDA 1-year vol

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
    assert abs(spy_drag - 104.64) < 0.01
    assert abs(aapl_drag - 30.22) < 0.01

    print("\nAll rows match WHITEPAPER.md sections 3, 5.4, 7, 8, 9 and 10, "
          "and ASSET_REGISTRY.md sections 5-6.")
