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
MSFT 30.12% computed here from Finnhub daily closes 10 Sep-8 Dec
2026 (62 sessions; base close 10 Sep US$ 492.44) — the dividend-
adjusted figure, adding the US$ 0.98 ex-dividend of 19 Nov 2026
back to closes on/after that date, is 30.05%; 1-year realized vol
34.10%, last-21-session 31.76%.
QQQ 32.00% computed here from Finnhub daily closes 10 Sep-8 Dec
2026 (62 sessions; base close 10 Sep US$ 708.69) — the dividend-
adjusted figure, adding the US$ 0.7514 ex-distribution of 21 Sep
2026 back to closes on/after that date, is 32.00% (unchanged to
two decimals); 1-year realized vol 23.75%, last-21-session 41.92%
— above the band on the short window, the one short-window flag
in this round (see ASSET_REGISTRY.md section 6.6).
MXRF11 R$ 8.73 (B3, 8 Dec 2026 close; stockanalysis and the
manager's October 2026 report agree; Finnhub's last-trade print
that session was R$ 8.71). 90-day realized volatility 21.38%
computed here from Finnhub daily closes 9 Sep-8 Dec 2026
(62 closes; daily log-return std 1.35% x sqrt(252)) — the
distribution-adjusted figure, adding the three monthly
distributions inside the window back to closes on/after their
ex-dates (R$ 0.100 ex 1 Oct, R$ 0.095 ex 3 Nov, R$ 0.095 ex
1 Dec 2026), is 19.79%; 1-year realized vol 13.23%,
last-21-session 24.08%. Every window is inside the 40% band,
yet mMXRF11 stays Class B on structural grounds — the first
asset whose class the band does not decide (see
ASSET_REGISTRY.md sections 5 and 6.7).
ITUB4 R$ 39.14 (B3, 8 Dec 2026 close; stockanalysis prints
R$ 39.03 for the same session — a different last trade, not the
official close, the same pattern as mVALE3). 90-day realized
volatility 46.20% computed here from Finnhub daily closes
9 Sep-8 Dec 2026 (62 closes; base close 8 Sep R$ 42.43; daily
log-return standard deviation 2.91% x sqrt(252)) — the
dividend-adjusted figure, adding the three monthly JCPs inside
the window back to closes on/after their ex-dates (R$ 0.01765
gross ex 1 Oct, 3 Nov and 1 Dec 2026), is 46.17%: the breach is
not a dividend artefact, the adjustment moves the print by 0.03
points only. 1-year realized vol 32.69%, last-21-session
35.12%. The 90-day print is above the 40% band, so mITUB4 is
the second asset on the watch list (see ASSET_REGISTRY.md
sections 6.8 and 8) — and the highest 90-day print in the
registry, above NVDA's 42.16%.
XAU US$ 3,758.90 (Finnhub OANDA XAU/USD close, 8 Dec 2026;
goldprice.com agrees; other feeds print US$ 3,759.08-3,759.37 —
different last trades, not the official close, the same pattern
as the equity dives). LBMA Gold Price, PM auction (15:00
London), 8 Dec 2026: US$ 3,782.95 — the settlement fix for mXAU,
US$ 24.05 above the close (+0.64%): for gold the fix and the
close differ by construction, because the auction prints hours
before New York closes. 90-day realized volatility 24.69%
computed here from Finnhub daily closes 9 Sep-8 Dec 2026
(65 sessions — spot gold trades through US market holidays, so
three more sessions than the 62-session equity windows; daily
log-return standard deviation 1.56% x sqrt(252)); 1-year
realized vol 29.06%, last-21-session 28.28%. Gold pays no
distribution, so there is no adjusted print either: the raw
print IS the adjusted print, and the adjustment gap is 0.00,
as with mBOVA11.
"""

import math
import sys

# ---------------------------------------------------------------- rates
BTC_USD = 47_500.0
USD_BRL = 5.68
PETR4_BRL = 38.50
AAPL_USD = 270.00
SPY_USD = 680.00
MXRF11_BRL = 10.20

# Signet faucet rates for the Phase 1 prototype (section (i),
# PHASE1_PLAN.md section 6): signetfaucet.com pays 1,000-10,000 sats
# per request (web form + Turnstile captcha, no CLI API); the Babylon
# Discord faucet pays 0.00102 sBTC (102,000 sats) per address.
FAUCET_MIN_SATS = 1_000
FAUCET_MAX_SATS = 10_000
BABYLON_FAUCET_SATS = 102_000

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

# Live closes for the mMSFT and mQQQ deep dives (section (g)),
# 8 Dec 2026.
MSFT_LIVE = 476.88
QQQ_LIVE = 649.73
# MSFT 90-day realized volatility, annualized, 10 Sep-8 Dec 2026
# (Finnhub daily closes, 62 sessions; base close 10 Sep
# US$ 492.44), the dividend-adjusted figure (US$ 0.98 ex-dividend
# of 19 Nov 2026 added back to closes on/after that date), and
# 1-year realized volatility over the 252-session Finnhub series.
MSFT_VOL_90D = 0.3012
MSFT_VOL_90D_DIV_ADJ = 0.3005
MSFT_VOL_1Y = 0.3410
# MSFT dividends, trailing 12 months: US$ 0.98 (ex-date 19 Nov
# 2026) + US$ 0.91 (20 Aug 2026) + US$ 0.91 (21 May 2026)
# + US$ 0.91 (19 Feb 2026) — the September 2026 raise, from
# US$ 0.91 to US$ 0.98 a quarter, is the first of the four.
MSFT_DIV_TTM = 3.71
# QQQ 90-day realized volatility, annualized, 10 Sep-8 Dec 2026
# (Finnhub daily closes, 62 sessions; base close 10 Sep
# US$ 708.69), the dividend-adjusted figure (US$ 0.7514
# ex-distribution of 21 Sep 2026 added back to closes on/after
# that date — unchanged to two decimals), 1-year realized
# volatility, and last-21-session realized volatility (above the
# 40% band on the short window only; the quarterly rule in
# ASSET_REGISTRY.md section 5 uses the 90-day print).
QQQ_VOL_90D = 0.3200
QQQ_VOL_90D_DIV_ADJ = 0.3200
QQQ_VOL_1Y = 0.2375
QQQ_VOL_21D = 0.4192
# QQQ distributions, trailing 12 months: US$ 0.7514 (ex-date
# 21 Sep 2026) + US$ 0.8135 (22 Jun 2026) + US$ 0.7328
# (23 Mar 2026) + US$ 0.7941 (22 Dec 2025).
QQQ_DIV_TTM = 3.09

# Live close for the mMXRF11 deep dive (section (g)), 8 Dec 2026.
MXRF11_LIVE = 8.73
# MXRF11 90-day realized volatility, annualized, 9 Sep-8 Dec 2026
# (Finnhub daily closes, 62 closes; base close 8 Sep R$ 9.19),
# the distribution-adjusted figure (the three monthly
# distributions inside the window — R$ 0.100 ex 1 Oct, R$ 0.095
# ex 3 Nov, R$ 0.095 ex 1 Dec 2026 — added back to closes
# on/after their ex-dates), 1-year realized volatility, and
# last-21-session realized volatility.
MXRF11_VOL_90D = 0.2138
MXRF11_VOL_90D_DIST_ADJ = 0.1979
MXRF11_VOL_1Y = 0.1323
MXRF11_VOL_21D = 0.2408
# MXRF11 distributions, trailing 12 months (data-com 30 Dec 2025
# through 30 Nov 2026, paid Jan-Dec 2026): nine months at
# R$ 0.100 and three at R$ 0.095 (Apr, Nov and Dec 2026) —
# R$ 1.185 a share, a 13.57% yield at the 8 Dec close. The fund
# has paid every month since February 2014 (154 consecutive
# months, Bastter).
MXRF11_DIST_TTM = 1.185
# Registry class for mMXRF11 (ASSET_REGISTRY.md section 6.7):
# "B" on structural grounds — fund-share NAV opacity, credit
# concentration, monthly distribution mechanics, no cross-market
# oracle leg — even though every volatility window is inside the
# Class A band. The band test (class_for_vol) says "A"; the
# registry says "B". The quarterly vol review cannot move it to
# A on vol alone (ASSET_REGISTRY.md section 5).
MXRF11_CLASS = "B"

# Live close for the mITUB4 deep dive (section (g)), 8 Dec 2026.
ITUB4_LIVE = 39.14
# ITUB4 90-day realized volatility, annualized, 9 Sep-8 Dec 2026
# (Finnhub daily closes, 62 closes; base close 8 Sep R$ 42.43;
# the 8 Dec close is the B3 official close — the Finnhub series
# ends 7 Dec — and the daily log-return standard deviation is
# 2.91% x sqrt(252)), the dividend-adjusted figure (the three
# monthly JCPs inside the window — R$ 0.01765 gross ex 1 Oct,
# 3 Nov and 1 Dec 2026 — added back to closes on/after their
# ex-dates), 1-year realized volatility (251 Finnhub closes,
# 26 Nov 2025-7 Dec 2026), and last-21-session realized vol.
ITUB4_VOL_90D = 0.4620
ITUB4_VOL_90D_DIV_ADJ = 0.4617
ITUB4_VOL_1Y = 0.3269
ITUB4_VOL_21D = 0.3512
# ITUB4 distributions, trailing 12 months (stockanalysis ex-date
# table, listed amounts summed): R$ 2.11894 extraordinary
# dividend (ex-date 10 Dec 2025) + R$ 0.28783 JCP (ex-date
# 20 Mar 2026) + R$ 0.29855 JCP (ex-date 19 Jun 2026) + 12 x
# R$ 0.015 monthly JCP (net; gross R$ 0.01765) = R$ 2.88532.
# The extraordinary dividend is 73% of the total, so the 7.37%
# yield is not the run-rate: ex-extraordinary the yield is 1.96%.
ITUB4_DIV_TTM = 2.88532

# Live close for the mBOVA11 deep dive (section (g)), 8 Dec 2026.
BOVA11_LIVE = 165.10
# BOVA11 90-day realized volatility, annualized, 9 Sep-8 Dec 2026
# (Finnhub daily closes, 62 closes; base close 8 Sep R$ 184.79 —
# the 8 Dec close is the B3 official close, the Finnhub series
# ends 7 Dec, as with mITUB4 — and the daily log-return standard
# deviation is 2.59% x sqrt(252)), the Finnhub-only figure
# (through 7 Dec, 41.37% — the breach survives either source
# convention), 1-year realized volatility (251 Finnhub closes,
# 26 Nov 2025-7 Dec 2026), and last-21-session realized vol.
# BOVA11 distributes nothing — the fund reinvests portfolio
# income — so there is no distribution-adjusted print: the raw
# print IS the adjusted print, and the adjustment gap is 0.00.
BOVA11_VOL_90D = 0.4104
BOVA11_VOL_90D_FH_ONLY = 0.4137
BOVA11_VOL_1Y = 0.2674
BOVA11_VOL_21D = 0.2862
# BOVA11 distributions, trailing 12 months: R$ 0.00. The fund
# reinvests the dividends its 80 holdings pay (it tracks the
# total-return Ibovespa), so a real BOVA11 holder receives no
# distribution either — the first asset in the registry with a
# zero income drag, and the first where WHITEPAPER.md section
# 5.4 is vacuous. The 0.13% expense ratio is embedded in the NAV,
# not distributed: a real holder pays ~R$ 13.00 a year on
# R$ 10,000 through the NAV, and a mirror holder pays none of it.
BOVA11_DIST_TTM = 0.0
# Registry class for mBOVA11 (ASSET_REGISTRY.md section 6.9):
# "A" on watch — the first 90-day print above the band (41.04%)
# keeps it in Class A under the breach rule (section 5), which
# needs two consecutive quarterly prints above 40% to reclassify.
BOVA11_CLASS = "A"

# Live close for the mXAU deep dive (section (g)), 8 Dec 2026.
XAU_LIVE = 3758.90
# LBMA Gold Price, PM auction (15:00 London), 8 Dec 2026 — the
# settlement fix for mXAU (ASSET_REGISTRY.md section 1). The fix
# prints hours before the New York close and is a different price
# on the same day by construction: US$ 3,782.95 vs the
# US$ 3,758.90 close, US$ 24.05 apart (+0.64%).
LBMA_PM_FIX = 3782.95
# XAU 90-day realized volatility, annualized, 9 Sep-8 Dec 2026
# (Finnhub daily closes, 65 sessions — spot gold trades through US
# market holidays, so three more sessions than the 62-session
# equity windows; daily log-return standard deviation 1.56% x
# sqrt(252)), 1-year realized volatility (252 closes), and
# last-21-session realized volatility. Gold pays no distribution,
# so there is no adjusted print: the raw print IS the adjusted
# print, and the adjustment gap is 0.00, as with mBOVA11.
XAU_VOL_90D = 0.2469
XAU_VOL_1Y = 0.2906
XAU_VOL_21D = 0.2828
# XAU distributions, trailing 12 months: US$ 0.00. Gold pays no
# yield, no dividend, no coupon — the second zero-drag asset in the
# registry after mBOVA11. The carry runs the other way: a GLD
# holder pays the 0.40% sponsor fee (~US$ 40.00 a year on
# US$ 10,000) and a physical holder pays vaulting, and the mirror
# holder pays neither.
XAU_DIST_TTM = 0.0
# Registry class for mXAU (ASSET_REGISTRY.md section 6.10):
# "A" confirmed — every volatility window is inside the band, so
# no watch entry and no breach-rule machinery is needed.
XAU_CLASS = "A"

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


def btc_to_sats(btc):
    """Satoshis in `btc` BTC, rounded to the nearest satoshi."""
    return int(round(btc * 100_000_000))


def faucet_requests_needed(sats_needed, per_request):
    """Faucet requests to accumulate `sats_needed` at `per_request` sats each.

    Rounds up: a partial request still counts as one request.
    """
    return -(-sats_needed // per_request)


def amm_swap(amount):
    """AMM swap of `amount` (same-currency units): (fee, net)."""
    return amount * AMM_FEE, amount * (1 - AMM_FEE)


def mint_redeem_round_trip(amount):
    """Mint + redeem fees on `amount` (same-currency units)."""
    return amount * MINT_FEE + amount * REDEEM_FEE


def _check_vol(vol_90d):
    """A volatility print is a finite, non-negative number.

    NaN compared False against the band in both directions, so
    a missing print read as "confirmed" Class A; a negative
    print read as calm. Missing evidence is refused, never
    judged as a clean window.
    """
    if isinstance(vol_90d, bool) \
            or not isinstance(vol_90d, (int, float)) \
            or not math.isfinite(vol_90d) or vol_90d < 0:
        raise ValueError(
            f"volatility print must be finite and >= 0, "
            f"got {vol_90d!r}")
    return vol_90d


def class_for_vol(vol_90d):
    """Class implied by 90-day realized volatility (annualized).

    At or below the 40% Class A band -> "A"; above it -> "B".
    (Class C is assigned on other grounds — small-cap, emerging,
    commodity — not by this band alone.)
    """
    return "A" if _check_vol(vol_90d) <= CLASS_A_VOL_MAX else "B"


def review_class(prints, current="A"):
    """Registry class after quarterly 90-day vol prints (oldest first).

    The band test (class_for_vol) decides one print; the breach rule
    (ASSET_REGISTRY.md section 5) decides the registry class: an
    asset in A moves to B only after TWO consecutive quarterly prints
    above the 40% band; one print above keeps it in A on watch. An
    asset in B moves back to A only after two consecutive prints at
    or below the band; one print inside is not enough.
    Returns (cls, status): ("A", "confirmed"), ("A", "watch"),
    ("A", "restored"), ("B", "reclassified") or ("B", "unchanged").

    The whole history is walked in order (maintenance amendment,
    2026-12-18). Judging only the last two prints erased a
    reclassification that had already happened: [0.42, 0.42, 0.39]
    from A returned ("A", "confirmed") although the second print
    moved the asset to B and one calm print cannot restore it, and
    [0.39, 0.38, 0.42] from B returned ("B", "unchanged") although
    it had been restored to A and then put on watch.
    """
    if current not in ("A", "B"):
        raise ValueError(
            f"current class must be 'A' or 'B' (C is structural, "
            f"not a volatility verdict), got {current!r}")
    prints = [_check_vol(print_) for print_ in prints]
    if not prints:
        raise ValueError(
            "no volatility prints: an unobserved asset has no "
            "review verdict, not a confirmed one")
    cls = current
    streak = 0            # consecutive prints against the class
    moved_to = None       # last class a transition landed in
    for print_ in prints:
        above = print_ > CLASS_A_VOL_MAX
        if above == (cls == "A"):
            streak += 1
            if streak >= 2:
                cls = "B" if cls == "A" else "A"
                moved_to = cls
                streak = 0
        else:
            streak = 0
    if cls == "A":
        if streak:
            return ("A", "watch")
        return ("A", "restored" if moved_to == "A" else "confirmed")
    return ("B", "reclassified" if moved_to == "B" else "unchanged")

if __name__ == "__main__":
    if not __debug__:
        # Every verification below is an assert, and -O strips
        # asserts: ``python3 -O simulate.py`` printed the same
        # tables and exited 0 having verified nothing
        # (measured 2026-12-18, byte-identical output). Refuse
        # rather than let an unverified run pass as the gate.
        print("simulate: refusing to run under -O/-OO, which "
              "strips the asserts that verify every number "
              "below; run plain python3 simulate.py",
              file=sys.stderr)
        raise SystemExit(2)
    # No-argument gate: until 2026-12-14 every argument was
    # silently ignored -- ``--help`` ran the full simulation
    # and exited 0, so a script passing a flag it believed
    # selected a scenario or an output file held the default
    # tables instead. Refuse by name; --help prints usage.
    if sys.argv[1:] in (["-h"], ["--help"]):
        print("usage: simulate.py (no arguments)")
        raise SystemExit(0)
    if sys.argv[1:]:
        print(f"simulate: takes no arguments, got "
              f"{' '.join(sys.argv[1:])!r}; "
              "usage: simulate.py (no arguments)",
              file=sys.stderr)
        raise SystemExit(2)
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
    assert abs(cr_after(2.00, -0.25, 0.00) - 1.50) < 1e-9   # -25% lands 200% exactly ON the line: liquidated, the line is inclusive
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
          "fees (R$ 10-20), on a winning trade as on a zero-gain one. The "
          "R$ 156.50 above is fees PLUS the R$ 150 IR on the gain; the Mirror "
          "R$ 10-20 is fees alone, before whatever tax applies to the same "
          "gain there — the two totals are not comparable, and no tax saving "
          "is claimed or measured here. If the same R$ 150 applied, Mirror "
          "would total R$ 160-170, MORE than the incumbent. Mirror's case is 24/7 "
          "access, self-custody and instant settlement, not the fee or tax "
          "line.")
    print("    An on-chain swap levies no brokerage withholding, but it does NOT "
          "remove tax/reporting duties where you live. Not tax advice.")
    assert abs(b3_fee_one_way - 3.25) < 1e-9
    assert abs(b3_round_trip - 6.50) < 1e-9
    assert abs(ir_on_1000_gain - 150.00) < 1e-9
    assert abs(b3_round_trip + ir_on_1000_gain - 156.50) < 1e-9
    assert abs(mirror_mint - 10.00) < 1e-9
    assert abs(mirror_swap - 5.00) < 1e-9
    assert abs(mint_redeem_round_trip(10_000.0) - 20.00) < 1e-9
    # Same-tax ruler: fees plus the same R$ 150 gain tax on both
    # sides leaves Mirror dearer, never cheaper.
    assert 2 * mirror_swap + ir_on_1000_gain > b3_round_trip + ir_on_1000_gain
    assert abs(mint_redeem_round_trip(10_000.0) + ir_on_1000_gain - 170.00) < 1e-9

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
    for cls, lev in [("A", 2), ("B", 2), ("C", 1)]:  # DECISIONS.md s.3 caps
        cr0, liq = CLASSES[cls]
        margin = notional * cr0 / lev
        liq_level = notional * liq / lev
        print(f"Class {cls}, {lev}x, US$ {notional:,.0f} notional: margin US$ {margin:,.2f}, "
              f"liquidation when margin value falls to US$ {liq_level:,.2f}")
    assert abs(10_000.0 * 1.80 / 2 - 9_000.00) < 1e-9
    assert abs(10_000.0 * 1.50 / 2 - 7_500.00) < 1e-9
    assert abs(10_000.0 * 2.10 / 2 - 10_500.00) < 1e-9
    assert abs(10_000.0 * 1.70 / 2 - 8_500.00) < 1e-9
    assert abs(10_000.0 * 2.50 / 1 - 25_000.00) < 1e-9
    assert abs(10_000.0 * 2.00 / 1 - 20_000.00) < 1e-9

    # --------------------------------------- (g) first-asset deep dives
    print("\n== (g) First-asset deep dives, live 8 Dec 2026 closes "
          "(ASSET_REGISTRY.md sections 5-6) ==")
    print("SPY US$ 724.36 | AAPL US$ 354.05 | PETR4 R$ 40.59 | "
          "VALE3 R$ 58.60 | MSFT US$ 476.88 | QQQ US$ 649.73 | "
          "MXRF11 R$ 8.73 | ITUB4 R$ 39.14 | BOVA11 R$ 165.10 | "
          "XAU US$ 3,758.90 | USD/BRL 5.71 | "
          "BTC/USD US$ 47,500. "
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
    # mMSFT: the fifth deep dive, and the second US single name
    # (ASSET_REGISTRY.md section 6.5). Like mVALE3 it confirms
    # Class A outright — 90-day realized vol 30.12%, dividend-
    # adjusted 30.05%, 1-year 34.10%, last-21-session 31.76% —
    # with no watch entry and no breach-rule machinery needed.
    # The 90-day window is a -3.16% slide (US$ 492.44 on 10 Sep
    # to US$ 476.88 on 8 Dec) with a -19.04% maximum drawdown
    # (US$ 555.80 on 4 Nov to US$ 450.00 on 4 Dec): the high
    # prints inside the window, so the drawdown is a November
    # round trip, not a slow bleed. Best single day +6.68%
    # (4 Nov, US$ 520.99 -> 555.80), worst -3.67% (4 Dec,
    # US$ 467.11 -> 450.00). The US$ 0.98 ex-dividend of
    # 19 Nov 2026 falls inside the window, so the vol print
    # is dividend-adjusted here — the adjustment moves it by
    # 0.07 points only, because the dividend is 0.2% of the
    # price; the breach is not a dividend artefact in either
    # direction. A US$ 10,000 mint locks 0.378947 BTC at
    # Class A 180% — the same BTC as mSPY and mAAPL, because
    # collateral depends on the dollar value minted, not on
    # the share price.
    msft_shares = 10_000.0 / MSFT_LIVE
    msft_btc_180 = btc_to_lock(10_000.0, 1.80)
    msft_cls, msft_status = review_class([MSFT_VOL_90D], "A")
    print(f"mMSFT: US$ 10,000 = {msft_shares:.4f} shares at US$ {MSFT_LIVE:.2f}; "
          f"Class A 180% collateral = {msft_btc_180:.6f} BTC")
    print(f"   90-day realized vol {MSFT_VOL_90D*100:.2f}% "
          f"(div-adjusted {MSFT_VOL_90D_DIV_ADJ*100:.2f}%, 1-year "
          f"{MSFT_VOL_1Y*100:.2f}%) -> band test "
          f"Class {class_for_vol(MSFT_VOL_90D)}, registry Class "
          f"{msft_cls} ({msft_status})")
    msft_dd = 450.00 / 555.80 - 1
    print(f"   90-day return -3.16%; peak-to-trough 555.80 -> 450.00: "
          f"{msft_dd*100:.2f}% (best day +6.68% on 4 Nov, "
          f"worst -3.67% on 4 Dec)")
    # mQQQ: the sixth deep dive, and the second ETF
    # (ASSET_REGISTRY.md section 6.6). It confirms Class A
    # outright too — 90-day realized vol 32.00%, dividend-
    # adjusted 32.00% (unchanged to two decimals), 1-year
    # 23.75% — with no watch entry. The one flag is the
    # last-21-session print, 41.92%, above the band on the
    # short window only: the November selloff is still inside
    # the 21-session window at the 8 Dec review, so the March
    # 2027 quarterly review is a real test, not a formality —
    # the same shape as mVALE3's rising 21-session figure, but
    # above the band rather than approaching it. The 90-day
    # window is a -8.32% slide (US$ 708.69 on 10 Sep to
    # US$ 649.73 on 8 Dec) with a -19.90% maximum drawdown
    # (US$ 759.66 on 6 Oct to US$ 608.45 on 20 Nov), worst
    # single day -6.49% (5 Nov, US$ 691.95 -> 647.05) and best
    # +7.00% (23 Nov, US$ 608.45 -> 651.03). The US$ 0.7514
    # ex-distribution of 21 Sep 2026 falls inside the window,
    # so the vol print is dividend-adjusted here as well. A
    # US$ 10,000 mint locks 0.378947 BTC at Class A 180% —
    # the same BTC as mSPY, mAAPL and mMSFT.
    qqq_shares = 10_000.0 / QQQ_LIVE
    qqq_btc_180 = btc_to_lock(10_000.0, 1.80)
    qqq_cls, qqq_status = review_class([QQQ_VOL_90D], "A")
    print(f"mQQQ: US$ 10,000 = {qqq_shares:.4f} shares at US$ {QQQ_LIVE:.2f}; "
          f"Class A 180% collateral = {qqq_btc_180:.6f} BTC")
    print(f"   90-day realized vol {QQQ_VOL_90D*100:.2f}% "
          f"(div-adjusted {QQQ_VOL_90D_DIV_ADJ*100:.2f}%, 1-year "
          f"{QQQ_VOL_1Y*100:.2f}%, 21-session {QQQ_VOL_21D*100:.2f}%) "
          f"-> band test Class {class_for_vol(QQQ_VOL_90D)}, "
          f"registry Class {qqq_cls} ({qqq_status})")
    qqq_dd = 608.45 / 759.66 - 1
    print(f"   90-day return -8.32%; peak-to-trough 759.66 -> 608.45: "
          f"{qqq_dd*100:.2f}% (worst day -6.49% on 5 Nov, "
          f"best +7.00% on 23 Nov)")
    # mMXRF11: the seventh deep dive, and the FII and
    # corporate-action proof (ASSET_REGISTRY.md section 6.7).
    # It is the first asset whose class is NOT decided by the
    # volatility band: every window is inside the Class A band —
    # 90-day realized vol 21.38%, distribution-adjusted 19.79%,
    # 1-year 13.23%, last-21-session 24.08% — yet the registry
    # keeps it in Class B on structural grounds (fund-share NAV
    # opacity, credit concentration, monthly distribution
    # mechanics, no cross-market oracle leg). The band test says
    # "A"; the registry says "B" — the split is the point of the
    # dive, and the quarterly vol review cannot move it to A on
    # vol alone (ASSET_REGISTRY.md section 5). A R$ 10,000 mint
    # locks 0.077426 BTC at the Class B target of 210% — the
    # same BTC as mPETR4 and mVALE3 at Class B, because all
    # three are R$ 10,000 at the same USD/BRL 5.71; at Class A
    # 180% it would lock 0.066366 BTC, so the structural class
    # costs 0.011061 BTC more collateral per R$ 10,000 minted.
    # The 90-day window is a -5.01% slide (R$ 9.19 on 8 Sep to
    # R$ 8.73 on 8 Dec) with a -12.24% maximum drawdown
    # (R$ 9.48 on 22 Oct to R$ 8.32 on 23 Nov). Worst single day
    # -4.62% (3 Nov, R$ 8.88 -> 8.47) — itself an ex-date, so
    # the oracle must separate the mechanical ~1.07% (the
    # R$ 0.095 distribution) from the real ~-3.55% move on the
    # same day; best +3.11% (27 Nov, R$ 8.69 -> 8.96).
    mxrf11_usd_live = 10_000.0 / USD_BRL_LIVE
    mxrf11_shares = 10_000.0 / MXRF11_LIVE
    mxrf11_btc_210 = btc_to_lock(mxrf11_usd_live, 2.10)
    mxrf11_btc_180 = btc_to_lock(mxrf11_usd_live, 1.80)
    print(f"mMXRF11: R$ 10,000 = {mxrf11_shares:.4f} shares at R$ {MXRF11_LIVE:.2f} "
          f"= US$ {mxrf11_usd_live:,.2f} at USD/BRL {USD_BRL_LIVE:.2f}; "
          f"Class B 210% collateral = {mxrf11_btc_210:.6f} BTC "
          f"(Class A 180% would be {mxrf11_btc_180:.6f} BTC)")
    print(f"   90-day realized vol {MXRF11_VOL_90D*100:.2f}% "
          f"(dist-adjusted {MXRF11_VOL_90D_DIST_ADJ*100:.2f}%, 1-year "
          f"{MXRF11_VOL_1Y*100:.2f}%, 21-session {MXRF11_VOL_21D*100:.2f}%) "
          f"-> band test Class {class_for_vol(MXRF11_VOL_90D_DIST_ADJ)}, "
          f"registry Class {MXRF11_CLASS} (structural, see ASSET_REGISTRY.md 6.7)")
    mxrf11_dd = 8.32 / 9.48 - 1
    print(f"   90-day return -5.01%; peak-to-trough 9.48 -> 8.32: "
          f"{mxrf11_dd*100:.2f}% (worst day -4.62% on 3 Nov, an ex-date; "
          f"best +3.11% on 27 Nov)")
    # P/VP: the 8 Dec close R$ 8.73 against the fund's book value
    # R$ 9.16 a share (October 2026 informe) is 0.95 — the market
    # price sits 5% below NAV, after reaching 5% above it during
    # September (P/VP 1.05): the price detaches from NAV by ~5%
    # either way, which is why the NAV leg is a manager-computed
    # check, not an independent market computation like the
    # SPY/QQQ NAVs. Market cap at the 8 Dec close: 567,206,273
    # shares (October 2026 informe) x R$ 8.73 = R$ 4.95 billion.
    print(f"   P/VP {8.73 / 9.16:.2f} (VP R$ 9.16, Oct 2026 informe); "
          f"market cap R$ {567_206_273 * MXRF11_LIVE / 1e9:.2f}bn on "
          f"567,206,273 shares; 1,617,116 cotistas (Oct 2026)")
    # mITUB4: the eighth deep dive, and the second asset whose
    # 90-day realized vol prints ABOVE the Class A band
    # (ASSET_REGISTRY.md section 6.8). The print is 46.20% —
    # the highest 90-day print in the registry, above NVDA's
    # 42.16% — and the dividend-adjusted figure is 46.17%, so
    # the breach is not a dividend artefact: the monthly JCP is
    # ~0.045% of the price, and adding the three JCPs inside the
    # window back moves the print by 0.03 points only. The
    # breach rule needs two consecutive quarterly prints above
    # 40% to reclassify, so one print keeps it in Class A on
    # watch — the same position mPETR4 is in. The longer windows
    # are inside the band — 1-year 32.69%, last-21-session
    # 35.12% — and the window is dominated by one event: the
    # October election round-trip, +10.37% on 5 Oct (R$ 44.83
    # -> 49.48) and -13.66% on 26 Oct (R$ 48.30 -> 41.70), a
    # -23.74% maximum drawdown (R$ 50.47 on 9 Oct to R$ 38.49
    # on 3 Nov). A R$ 10,000 mint locks exactly the same BTC as
    # mPETR4, mVALE3 and mMXRF11 at Class A — 0.066366 BTC —
    # because all four are R$ 10,000 at the same USD/BRL 5.71.
    itub4_usd_live = 10_000.0 / USD_BRL_LIVE
    itub4_shares = 10_000.0 / ITUB4_LIVE
    itub4_btc_180 = btc_to_lock(itub4_usd_live, 1.80)
    itub4_btc_210 = btc_to_lock(itub4_usd_live, 2.10)
    itub4_cls, itub4_status = review_class([ITUB4_VOL_90D], "A")
    print(f"mITUB4: R$ 10,000 = {itub4_shares:.4f} shares at R$ {ITUB4_LIVE:.2f} "
          f"= US$ {itub4_usd_live:,.2f} at USD/BRL {USD_BRL_LIVE:.2f}; "
          f"Class A 180% collateral = {itub4_btc_180:.6f} BTC "
          f"(Class B 210% would be {itub4_btc_210:.6f} BTC)")
    print(f"   90-day realized vol {ITUB4_VOL_90D*100:.2f}% "
          f"(div-adjusted {ITUB4_VOL_90D_DIV_ADJ*100:.2f}%, 1-year "
          f"{ITUB4_VOL_1Y*100:.2f}%, 21-session {ITUB4_VOL_21D*100:.2f}%) "
          f"-> band test Class {class_for_vol(ITUB4_VOL_90D)}, "
          f"registry Class {itub4_cls} ({itub4_status}); next quarterly "
          f"review Mar 2027")
    itub4_dd = 38.49 / 50.47 - 1
    print(f"   90-day return -7.75%; peak-to-trough 50.47 -> 38.49: "
          f"{itub4_dd*100:.2f}% (worst day -13.66% on 26 Oct, "
          f"best +10.37% on 5 Oct)")
    # ADR cross-check (ratio 1 ADS = 1 ITUB4 preferred share —
    # one ADS stands for one preferred share, per the 20-F and
    # the depositary terms): ITUB (NYSE) US$ 6.80 on 8 Dec
    # implies 6.80 x 5.71 = R$ 38.83, -0.80% below the B3 close
    # — tighter than the PETR4 ADR check (+2.62%) and the second-
    # tightest Brazilian ADR check after VALE3 (-0.51%). The ADR
    # fell further than the B3 share on 26 Oct (-20.37% to
    # US$ 7.70, against -13.66% in reais) because the real fell
    # with the share that day.
    print(f"   ADR check: ITUB US$ 6.80 implies R$ {6.80 * USD_BRL_LIVE:.2f} "
          f"(-0.80% vs B3)")
    # mBOVA11: the ninth deep dive, and the third asset whose
    # 90-day realized vol prints ABOVE the Class A band
    # (ASSET_REGISTRY.md section 6.9). The print is 41.04% —
    # just above the band, a hair below mPETR4's 41.21% — and
    # the Finnhub-only figure through 7 Dec is 41.37%, so the
    # breach is not an artefact of mixing the B3 official close
    # into the Finnhub series. There is no distribution
    # adjustment to rule out either: BOVA11 distributes
    # nothing, so the raw print IS the adjusted print and the
    # adjustment gap is 0.00. The breach rule needs two
    # consecutive quarterly prints above 40% to reclassify, so
    # one print keeps it in Class A on watch — the same position
    # mPETR4 and mITUB4 are in. The longer windows are inside
    # the band — 1-year 26.74%, last-21-session 28.62% — and the
    # window is dominated by one event: the October election
    # round-trip, +7.55% on 5 Oct (R$ 190.00 -> 204.35) and
    # -14.51% on 26 Oct (R$ 201.69 -> 172.42), a -21.44%
    # maximum drawdown (R$ 205.55 on 9 Oct to R$ 161.49 on
    # 24 Nov). The 26 Oct fall is the largest single-day fall
    # in the registry — larger than mITUB4's -13.66% the same
    # day — and the two moves share their dates with mITUB4's
    # best and worst days: the index fell with its largest bank
    # holding. A R$ 10,000 mint locks exactly the same BTC as
    # every other Brazilian deep dive at Class A — 0.066366 BTC
    # — because all of them are R$ 10,000 at the same USD/BRL 5.71.
    bova11_usd_live = 10_000.0 / USD_BRL_LIVE
    bova11_shares = 10_000.0 / BOVA11_LIVE
    bova11_btc_180 = btc_to_lock(bova11_usd_live, 1.80)
    bova11_btc_210 = btc_to_lock(bova11_usd_live, 2.10)
    bova11_cls, bova11_status = review_class([BOVA11_VOL_90D], "A")
    print(f"mBOVA11: R$ 10,000 = {bova11_shares:.4f} shares at R$ {BOVA11_LIVE:.2f} "
          f"= US$ {bova11_usd_live:,.2f} at USD/BRL {USD_BRL_LIVE:.2f}; "
          f"Class A 180% collateral = {bova11_btc_180:.6f} BTC "
          f"(Class B 210% would be {bova11_btc_210:.6f} BTC)")
    print(f"   90-day realized vol {BOVA11_VOL_90D*100:.2f}% "
          f"(Finnhub-only {BOVA11_VOL_90D_FH_ONLY*100:.2f}%, 1-year "
          f"{BOVA11_VOL_1Y*100:.2f}%, 21-session {BOVA11_VOL_21D*100:.2f}%) "
          f"-> band test Class {class_for_vol(BOVA11_VOL_90D)}, "
          f"registry Class {bova11_cls} ({bova11_status}); next quarterly "
          f"review Mar 2027")
    bova11_dd = 161.49 / 205.55 - 1
    print(f"   90-day return -10.66%; peak-to-trough 205.55 -> 161.49: "
          f"{bova11_dd*100:.2f}% (worst day -14.51% on 26 Oct, "
          f"best +7.55% on 5 Oct)")
    # Index cross-check (no ADR, no second listing — the
    # cross-check is the index itself): the Ibovespa closed
    # 167,726 on 8 Dec, so BOVA11 at R$ 165.10 is 0.98434 x
    # IBOV/1000; the fund's NAV per share was R$ 166.3322 on
    # 7 Dec against a R$ 166.36 close, a +0.02% premium — the
    # price tracks the NAV to two hundredths of a percent. The
    # NAV here is a market computation from 80 traded holdings,
    # like the SPY/QQQ NAVs, not a manager computation from
    # illiquid valuations like the MXRF11 NAV — so the third leg
    # is genuinely independent. The top three holdings are
    # VALE3 (9.09%), ITUB4 (8.79%) and PETR4 (7.53%), all three
    # already deep-dived (sections 6.3, 6.4, 6.8), so a bad
    # BOVA11 print shows up against its three largest
    # constituents, and a bad print on any of the three shows up
    # against the index mirror — the same overlap as mQQQ.
    # Liquidity: R$ 1.01bn a day on average over the window
    # (Finnhub candles, ~5.59m shares a day); the B3's own
    # 6-month average is R$ 773.5m a day, Finnhub's own figure
    # R$ 833.71m — the R$ 500k/day threshold is cleared by a
    # factor of ~1,500-2,000 on any of the three. On 8 Dec
    # itself 9,918,924 shares traded (R$ 1.64bn).
    print(f"   Index check: IBOV 167,726 on 8 Dec; BOVA11 R$ 165.10 is "
          f"{BOVA11_LIVE / 167.726:.5f} x IBOV/1000; NAV R$ 166.3322 on "
          f"7 Dec vs close R$ 166.36 (+0.02% premium)")
    print(f"   Liquidity: R$ 1.01bn/day avg over the window "
          f"(~5.59m shares/day); 8 Dec: 9,918,924 shares (R$ 1.64bn)")
    # mXAU: the tenth deep dive, and the first commodity
    # (ASSET_REGISTRY.md section 6.10). Gold is the sole commodity
    # in Class A at launch: the deepest commodity market on Earth,
    # with the most audited price in commodities (the LBMA fix).
    # It confirms Class A outright — 90-day realized vol 24.69%,
    # 1-year 29.06%, last-21-session 28.28% — with no watch entry,
    # even though the window is a -13.70% slide (US$ 4,355.71 on
    # 8 Sep to US$ 3,758.90 on 8 Dec) with a -19.63% maximum
    # drawdown (US$ 4,402.12 on 9 Sep to US$ 3,538.19 on 20 Nov),
    # and even though gold is down -32.90% from its 52-week high
    # (US$ 5,602.23 intraday, late Jan 2026) to the 8 Dec close:
    # a grind, not a gap, like mVALE3's -25.84% slide at 31.39%
    # vol. Worst single day -3.97% (28 Sep, US$ 4,284.97 ->
    # 4,114.99), best +3.31% (4 Nov, US$ 3,930.33 -> 4,060.36).
    # Gold pays nothing, so the raw vol print IS the adjusted
    # print and the adjustment gap is 0.00 — the same as mBOVA11,
    # and the opposite end of the registry from mMXRF11's 1.59
    # points. The 90-day window holds 65 sessions, not 62 like
    # the equity windows: spot gold trades through US market
    # holidays (it printed US$ 3,566.30 on Thanksgiving, 26 Nov),
    # so the window is three sessions longer. A US$ 10,000 mint
    # locks 0.378947 BTC at Class A 180% — the same BTC as mSPY,
    # mAAPL, mMSFT and mQQQ — and buys 2.6604 troy ounces: one
    # mXAU is one troy ounce, not a share.
    xau_oz = 10_000.0 / XAU_LIVE
    xau_btc_180 = btc_to_lock(10_000.0, 1.80)
    xau_cls, xau_status = review_class([XAU_VOL_90D], "A")
    print(f"mXAU: US$ 10,000 = {xau_oz:.4f} oz at US$ {XAU_LIVE:.2f}; "
          f"Class A 180% collateral = {xau_btc_180:.6f} BTC")
    print(f"   90-day realized vol {XAU_VOL_90D*100:.2f}% "
          f"(1-year {XAU_VOL_1Y*100:.2f}%, 21-session "
          f"{XAU_VOL_21D*100:.2f}%) -> band test "
          f"Class {class_for_vol(XAU_VOL_90D)}, registry Class "
          f"{xau_cls} ({xau_status})")
    xau_dd = 3538.185 / 4402.115 - 1
    print(f"   90-day return -13.70%; peak-to-trough 4402.12 -> 3538.19: "
          f"{xau_dd*100:.2f}% (worst day -3.97% on 28 Sep, "
          f"best +3.31% on 4 Nov)")
    # Settlement fix vs close: the LBMA PM fix (US$ 3,782.95) and
    # the New York close (US$ 3,758.90) are US$ 24.05 apart on the
    # same day (+0.64%) — for equities the fix IS the close, for
    # gold the fix and the close differ by construction, because
    # the auction prints at 15:00 London, hours before New York
    # closes. The oracle settles on the fix, not the close
    # (ASSET_REGISTRY.md section 6.10). Cross-check: the Shanghai
    # Gold Exchange premium over the London PM benchmark was
    # +0.1% on 8 Dec (SGE US$ 3,792 vs London PM US$ 3,787).
    print(f"   LBMA PM fix US$ {LBMA_PM_FIX:.2f} vs close US$ {XAU_LIVE:.2f} "
          f"(+{LBMA_PM_FIX / XAU_LIVE - 1:.2%} on the day); "
          f"Shanghai premium +0.1% on 8 Dec")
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
    # mXAU: the same US$ 10,000 mint as the other US assets, in
    # ounces instead of shares — one mXAU is one troy ounce.
    assert abs(10_000.0 / XAU_LIVE - 2.6604) < 1e-3
    assert abs(xau_btc_180 - 0.378947) < 1e-6
    assert abs(xau_dd - (-0.1963)) < 1e-3
    assert abs(3758.90 / 4355.705 - 1 - (-0.1370)) < 1e-3  # 90-day return
    assert abs(4114.985 / 4284.97 - 1 - (-0.0397)) < 1e-3  # worst day, 28 Sep
    assert abs(4060.355 / 3930.325 - 1 - 0.0331) < 1e-3   # best day, 4 Nov
    assert abs(LBMA_PM_FIX - XAU_LIVE - 24.05) < 0.01  # fix vs close
    assert abs(LBMA_PM_FIX / XAU_LIVE - 1 - 0.0064) < 1e-3
    assert abs(3758.90 / 5602.225 - 1 - (-0.3290)) < 1e-3  # vs 52-week high
    assert class_for_vol(XAU_VOL_90D) == "A"        # 24.69% inside band
    assert class_for_vol(XAU_VOL_1Y) == "A"         # 29.06% inside band
    assert class_for_vol(XAU_VOL_21D) == "A"        # 28.28% inside band
    assert review_class([XAU_VOL_90D], "A") == ("A", "confirmed")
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
    # mMSFT: same US$ 10,000 at Class A 180% locks the same BTC as
    # mSPY, mAAPL and mQQQ — collateral depends on the dollar value
    # minted, not on the share price.
    assert abs(10_000.0 / MSFT_LIVE - 20.9696) < 1e-3
    assert abs(msft_btc_180 - 0.378947) < 1e-6
    assert abs(msft_dd - (-0.1904)) < 1e-3
    assert abs(476.88 / 492.44 - 1 - (-0.0316)) < 1e-3  # 90-day return
    assert abs(555.80 / 520.99 - 1 - 0.0668) < 1e-3    # best day, 4 Nov
    assert abs(450.00 / 467.11 - 1 - (-0.0366)) < 1e-3  # worst day, 4 Dec
    assert class_for_vol(MSFT_VOL_90D) == "A"         # 30.12% inside band
    assert class_for_vol(MSFT_VOL_90D_DIV_ADJ) == "A"  # 30.05% div-adjusted
    assert class_for_vol(MSFT_VOL_1Y) == "A"          # 34.10% inside band
    assert review_class([MSFT_VOL_90D], "A") == ("A", "confirmed")
    # mQQQ: the same US$ 10,000 mint as the other US assets.
    assert abs(10_000.0 / QQQ_LIVE - 15.3910) < 1e-3
    assert abs(qqq_btc_180 - 0.378947) < 1e-6
    assert abs(qqq_dd - (-0.1990)) < 1e-3
    assert abs(649.73 / 708.69 - 1 - (-0.0832)) < 1e-3  # 90-day return
    assert abs(647.05 / 691.95 - 1 - (-0.0649)) < 1e-3  # worst day, 5 Nov
    assert abs(651.03 / 608.45 - 1 - 0.0700) < 1e-3    # best day, 23 Nov
    assert class_for_vol(QQQ_VOL_90D) == "A"          # 32.00% inside band
    assert class_for_vol(QQQ_VOL_90D_DIV_ADJ) == "A"   # 32.00% div-adjusted
    assert class_for_vol(QQQ_VOL_1Y) == "A"           # 23.75% inside band
    assert class_for_vol(QQQ_VOL_21D) == "B"  # 41.92%: above the band on
    # the 21-session window only — the quarterly rule uses the 90-day
    # print, so this is a flag for the March 2027 review, not a watch
    # entry (ASSET_REGISTRY.md section 6.6).
    assert review_class([QQQ_VOL_90D], "A") == ("A", "confirmed")
    # mMXRF11: the same R$ 10,000 at the same USD/BRL as mPETR4
    # and mVALE3, so the same BTC at either class — only the share
    # count differs (1,145.4754 MXRF11 vs 246.3661 PETR4).
    assert abs(10_000.0 / MXRF11_LIVE - 1145.4754) < 1e-3
    assert abs(mxrf11_usd_live - 1_751.31) < 0.01
    assert abs(mxrf11_btc_210 - 0.077426) < 1e-6
    assert abs(mxrf11_btc_180 - 0.066366) < 1e-6
    assert abs(mxrf11_btc_210 - mxrf11_btc_180 - 0.011061) < 1e-6
    assert abs(mxrf11_dd - (-0.1224)) < 1e-3
    assert abs(8.73 / 9.19 - 1 - (-0.0501)) < 1e-3  # 90-day return
    assert abs(8.47 / 8.88 - 1 - (-0.0462)) < 1e-3  # worst day, 3 Nov (ex-date)
    assert abs(8.96 / 8.69 - 1 - 0.0311) < 1e-3     # best day, 27 Nov
    assert class_for_vol(MXRF11_VOL_90D) == "A"          # 21.38% inside band
    assert class_for_vol(MXRF11_VOL_90D_DIST_ADJ) == "A"  # 19.79% dist-adjusted
    assert class_for_vol(MXRF11_VOL_1Y) == "A"           # 13.23% inside band
    assert class_for_vol(MXRF11_VOL_21D) == "A"          # 24.08% inside band
    assert MXRF11_CLASS == "B"  # ...but the registry keeps it in B on
    # structural grounds (ASSET_REGISTRY.md section 6.7): the band
    # is not the whole classification (section 5). The quarterly
    # vol review cannot move it to A on vol alone.
    assert abs(8.73 / 9.16 - 0.95) < 0.01  # P/VP 0.95 at the 8 Dec close
    assert abs(567_206_273 * MXRF11_LIVE / 1e9 - 4.95) < 0.01  # market cap
    # mITUB4: the same R$ 10,000 at the same USD/BRL as mPETR4,
    # mVALE3 and mMXRF11, so the same BTC at either class — only
    # the share count differs (255.4931 ITUB4 vs 246.3661 PETR4).
    assert abs(10_000.0 / ITUB4_LIVE - 255.4931) < 1e-3
    assert abs(itub4_usd_live - 1_751.31) < 0.01
    assert abs(itub4_btc_180 - 0.066366) < 1e-6
    assert abs(itub4_btc_210 - 0.077426) < 1e-6
    assert abs(itub4_btc_180 - petr4_btc_180) < 1e-9  # same R$ 10,000
    assert abs(itub4_dd - (-0.2374)) < 1e-3
    assert abs(39.14 / 42.43 - 1 - (-0.0775)) < 1e-3  # 90-day return
    assert abs(41.70 / 48.30 - 1 - (-0.1366)) < 1e-3  # worst day, 26 Oct
    assert abs(49.48 / 44.83 - 1 - 0.1037) < 1e-3     # best day, 5 Oct
    assert abs(6.80 * USD_BRL_LIVE - 38.83) < 0.01  # ITUB-implied ITUB4
    assert class_for_vol(ITUB4_VOL_90D) == "B"       # 46.20% above band
    assert class_for_vol(ITUB4_VOL_90D_DIV_ADJ) == "B"  # 46.17% div-adjusted
    assert class_for_vol(ITUB4_VOL_1Y) == "A"        # 32.69% inside band
    assert class_for_vol(ITUB4_VOL_21D) == "A"       # 35.12% inside band
    assert review_class([ITUB4_VOL_90D], "A") == ("A", "watch")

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
    # mMSFT: Microsoft pays quarterly, US$ 3.71/share over the
    # trailing 12 months — US$ 0.98 (ex-date 19 Nov 2026, the
    # September 2026 raise from US$ 0.91) + US$ 0.91 (20 Aug
    # 2026) + US$ 0.91 (21 May 2026) + US$ 0.91 (19 Feb 2026) —
    # a 0.78% yield at the 8 Dec close. A US$ 10,000 mMSFT holder
    # forgoes US$ 77.80 a year and receives US$ 0.00 from the
    # mirror. Next ex-date: 18 Feb 2027 (US$ 0.98).
    msft_drag = msft_shares * MSFT_DIV_TTM
    print(f"mMSFT: US$ 10,000 = {msft_shares:.4f} shares; real holder gets "
          f"US$ {msft_drag:.2f}/year, mirror holder gets US$ 0.00")
    # mQQQ: the trust distributes quarterly, US$ 3.09/share over
    # the trailing 12 months — US$ 0.7514 (ex-date 21 Sep 2026)
    # + US$ 0.8135 (22 Jun 2026) + US$ 0.7328 (23 Mar 2026)
    # + US$ 0.7941 (22 Dec 2025) — a 0.48% yield at the 8 Dec
    # close. A US$ 10,000 mQQQ holder forgoes US$ 47.56 a year
    # and receives US$ 0.00 from the mirror. Next ex-date:
    # 21 Dec 2026, amount not yet declared at the 8 Dec review.
    qqq_drag = qqq_shares * QQQ_DIV_TTM
    print(f"mQQQ: US$ 10,000 = {qqq_shares:.4f} shares; real holder gets "
          f"US$ {qqq_drag:.2f}/year, mirror holder gets US$ 0.00")
    # mMXRF11 is the sharpest income-drag case in the registry, by
    # a wide margin: Maxi Renda distributes monthly, R$ 1.185 a
    # share over the trailing 12 months (nine months at R$ 0.100
    # and three at R$ 0.095 — Apr, Nov and Dec 2026) — a 13.57%
    # yield at the 8 Dec close, against 9.66% for mPETR4 and
    # 0.31% for mAAPL. A R$ 10,000 mMXRF11 holder forgoes
    # R$ 1,357.39 a year — US$ 237.72 at USD/BRL 5.71, or
    # R$ 113.12 a month — and receives R$ 0.00 from the mirror.
    # The December distribution alone (R$ 0.095 a share, record
    # 30 Nov, payable 14 Dec 2026) is R$ 108.82 on this position.
    # Twelve ex-dates a year also make mMXRF11 the sharpest test
    # of the corporate-action oracle (ORACLE_SPEC.md section 6):
    # the raw 90-day vol print (21.38%) overstates risk by 1.59
    # points against the distribution-adjusted print (19.79%),
    # the largest adjustment gap in the registry.
    mxrf11_drag_brl = mxrf11_shares * MXRF11_DIST_TTM
    mxrf11_drag_usd = mxrf11_drag_brl / USD_BRL_LIVE
    mxrf11_dec_brl = mxrf11_shares * 0.095
    print(f"mMXRF11: R$ 10,000 = {mxrf11_shares:.4f} shares; real holder gets "
          f"R$ {mxrf11_drag_brl:.2f}/year (US$ {mxrf11_drag_usd:.2f}), "
          f"mirror holder gets R$ 0.00")
    print(f"   the Dec 2026 distribution alone (R$ 0.095/share) is "
          f"R$ {mxrf11_dec_brl:.2f} on this position")
    # mITUB4 is the fourth income-drag case in reais, and the
    # one whose headline yield most overstates the run-rate:
    # Itaú distributes monthly JCP (R$ 0.01765 gross, R$ 0.015
    # net a share) plus larger semiannual JCPs, and in December
    # 2025 it paid an extraordinary dividend of R$ 2.11894 a
    # share — 73% of the R$ 2.88532 trailing-12-month total. A
    # R$ 10,000 mITUB4 holder forgoes R$ 737.18 a year — US$
    # 129.10 at USD/BRL 5.71, or R$ 61.43 a month — and receives
    # R$ 0.00 from the mirror. Ex-extraordinary the drag is
    # R$ 195.80 a year on the same position (1.96% yield), so
    # the March 2027 review will show a much smaller drag once
    # the extraordinary dividend rolls out of the trailing
    # 12 months. Next ex-date: 4 Jan 2027 (R$ 0.01818 gross,
    # record 30 Dec 2026, payable 1 Feb 2027).
    itub4_drag_brl = itub4_shares * ITUB4_DIV_TTM
    itub4_drag_usd = itub4_drag_brl / USD_BRL_LIVE
    print(f"mITUB4: R$ 10,000 = {itub4_shares:.4f} shares; real holder gets "
          f"R$ {itub4_drag_brl:.2f}/year (US$ {itub4_drag_usd:.2f}), "
          f"mirror holder gets R$ 0.00")
    # mBOVA11 is the first asset in the registry with a ZERO
    # income drag: the fund reinvests the dividends its 80
    # holdings pay (it tracks the total-return Ibovespa), so a
    # real BOVA11 holder receives R$ 0.00 in distributions and a
    # mirror holder forgoes R$ 0.00 — WHITEPAPER.md section 5.4
    # is vacuous here. The only income-side difference runs the
    # other way: the real holder pays the 0.13% expense ratio
    # through the NAV (~R$ 13.00 a year on R$ 10,000), and the
    # mirror holder pays none of it. The mirror still pays
    # nothing else: no vote, no redemption against the fund, no
    # claim on the 80 stocks — price-only, like every mirror,
    # but here the price-only rule costs the holder nothing.
    bova11_drag_brl = bova11_shares * BOVA11_DIST_TTM
    print(f"mBOVA11: R$ 10,000 = {bova11_shares:.4f} shares; real holder gets "
          f"R$ {bova11_drag_brl:.2f}/year, mirror holder gets R$ 0.00 "
          f"(no distributions — the fund reinvests them)")
    # mXAU is the second zero-drag asset in the registry, after
    # mBOVA11 — and the cleaner case: gold pays no yield, no
    # dividend and no coupon, so a real holder receives nothing
    # and a mirror holder forgoes nothing. The carry runs the
    # other way: a GLD holder pays the 0.40% sponsor fee
    # (~US$ 40.00 a year on US$ 10,000) and a physical holder
    # pays vaulting and insurance, and the mirror holder pays
    # neither. There is no ex-date for the oracle to track and no
    # distribution adjustment for the price series — the
    # corporate-action rule (ORACLE_SPEC.md section 6) is vacuous
    # for mXAU, with not even a fund to track, unlike mBOVA11.
    xau_drag = xau_oz * XAU_DIST_TTM
    print(f"mXAU: US$ 10,000 = {xau_oz:.4f} oz; real holder gets "
          f"US$ {xau_drag:.2f}/year, mirror holder gets US$ 0.00 "
          f"(gold pays nothing — and the mirror holder also avoids "
          f"the 0.40% GLD sponsor fee, ~US$ 40.00 a year)")
    assert abs(spy_drag - 104.64) < 0.01
    assert abs(aapl_drag - 30.22) < 0.01
    assert abs(petr4_drag_brl - 966.39) < 0.01
    assert abs(petr4_drag_usd - 169.24) < 0.01
    assert abs(petr4_exday_brl - 298.19) < 0.01
    assert abs(PETR4_DIV_TTM / PETR4_LIVE - 0.0966) < 1e-3  # 9.66% yield
    assert abs(vale3_drag_brl - 957.76) < 0.01
    assert abs(vale3_drag_usd - 167.73) < 0.01
    assert abs(VALE3_DIV_TTM / VALE3_LIVE - 0.0958) < 1e-3  # 9.58% yield
    assert abs(MSFT_DIV_TTM - (0.98 + 0.91 + 0.91 + 0.91)) < 1e-9
    assert abs(msft_drag - 77.80) < 0.01
    assert abs(MSFT_DIV_TTM / MSFT_LIVE - 0.0078) < 1e-3  # 0.78% yield
    assert abs(QQQ_DIV_TTM - (0.7514 + 0.8135 + 0.7328 + 0.7941)) < 0.01  # 3.09 is the published TTM figure, rounded
    assert abs(qqq_drag - 47.56) < 0.01
    assert abs(QQQ_DIV_TTM / QQQ_LIVE - 0.0048) < 1e-3  # 0.48% yield
    assert abs(MXRF11_DIST_TTM - (9 * 0.100 + 3 * 0.095)) < 1e-9
    assert abs(mxrf11_drag_brl - 1357.39) < 0.01
    assert abs(mxrf11_drag_usd - 237.72) < 0.01
    assert abs(mxrf11_drag_brl / 12 - 113.12) < 0.01
    assert abs(mxrf11_dec_brl - 108.82) < 0.01
    assert abs(MXRF11_DIST_TTM / MXRF11_LIVE - 0.1357) < 1e-3  # 13.57% yield
    assert abs(MXRF11_VOL_90D - MXRF11_VOL_90D_DIST_ADJ - 0.0159) < 1e-3
    # 1.59 pts: the largest distribution-adjustment gap in the registry.
    assert abs(ITUB4_DIV_TTM - (2.11894 + 0.28783 + 0.29855 + 12 * 0.015)) < 1e-9
    assert abs(itub4_drag_brl - 737.18) < 0.01
    assert abs(itub4_drag_usd - 129.10) < 0.01
    assert abs(itub4_drag_brl / 12 - 61.43) < 0.01
    assert abs(ITUB4_DIV_TTM / ITUB4_LIVE - 0.0737) < 1e-3  # 7.37% yield
    assert abs((ITUB4_DIV_TTM - 2.11894) / ITUB4_LIVE - 0.0196) < 1e-3  # 1.96% run-rate
    assert abs(ITUB4_VOL_90D - ITUB4_VOL_90D_DIV_ADJ - 0.0003) < 1e-3
    # 0.03 pts: the smallest distribution-adjustment gap in the registry —
    # the monthly JCP is ~0.045% of the price (MXRF11's gap is 1.59 pts).
    assert abs(BOVA11_DIST_TTM - 0.0) < 1e-9
    assert abs(bova11_drag_brl - 0.00) < 0.01
    assert abs(BOVA11_DIST_TTM / BOVA11_LIVE - 0.0000) < 1e-4  # 0.00% yield
    # The first zero-drag asset: no distributions to forgo. The
    # 0.13% expense ratio (~R$ 13.00 a year on R$ 10,000) runs the
    # other way — the real holder pays it through the NAV, the
    # mirror holder pays none of it.
    assert abs(0.0013 * 10_000.0 - 13.00) < 0.01
    assert abs(BOVA11_VOL_90D - BOVA11_VOL_90D_FH_ONLY - (-0.0033)) < 1e-3
    # Finnhub-only 41.37% vs mixed 41.04%: the breach survives
    # either source convention, 0.33 points apart.
    assert abs(XAU_DIST_TTM - 0.0) < 1e-9
    assert abs(xau_drag - 0.00) < 0.01
    assert abs(XAU_DIST_TTM / XAU_LIVE - 0.0000) < 1e-4  # 0.00% yield
    # The second zero-drag asset: gold pays nothing to forgo. The
    # carry runs the other way — a GLD holder pays the 0.40%
    # sponsor fee (~US$ 40.00 a year on US$ 10,000), and the
    # mirror holder pays none of it.
    assert abs(0.0040 * 10_000.0 - 40.00) < 0.01

    # ---------------------------------------------------------- (i) Phase 1 prototype funding
    # (PHASE1_PLAN.md section 6). The canonical WHITEPAPER.md section 3.5
    # mint — US$ 10,000 of mSPY or mAAPL at the Class A 180% target —
    # locks 0.378947 BTC, which no faucet can fund: 3,790 requests even
    # at the 10,000-sat maximum rate, 37,895 at the 1,000-sat minimum.
    # The prototype therefore mints a demo-sized position, not the
    # canonical one: US$ 10 of mSPY at 180% locks 37,895 sats — 4
    # requests at the maximum rate, 38 at the minimum, and a single
    # Babylon Discord request (102,000 sats) covers it. US$ 100 needs
    # 378,947 sats — 38 requests at the maximum rate, 4 Babylon
    # requests. One whole share is still too big for a faucet: 1 mSPY
    # at the live 8 Dec close (US$ 724.36) locks 2,744,943 sats at
    # 180%, 1 mAAPL (US$ 354.05) locks 1,341,663 sats.
    canonical_btc = btc_to_lock(10_000.0, 1.80)
    canonical_sats = btc_to_sats(canonical_btc)
    one_spy_btc = btc_to_lock(SPY_LIVE, 1.80)
    one_aapl_btc = btc_to_lock(AAPL_LIVE, 1.80)
    demo10_sats = btc_to_sats(btc_to_lock(10.0, 1.80))
    demo100_sats = btc_to_sats(btc_to_lock(100.0, 1.80))
    print("== (i) Phase 1 prototype funding (PHASE1_PLAN.md section 6) ==")
    print(f"Canonical US$ 10,000 mint at Class A 180%: {canonical_btc:.6f} BTC "
          f"= {canonical_sats:,} sats")
    print(f"  faucet requests: {faucet_requests_needed(canonical_sats, FAUCET_MAX_SATS):,} "
          f"at {FAUCET_MAX_SATS:,} sats/request; "
          f"{faucet_requests_needed(canonical_sats, FAUCET_MIN_SATS):,} at {FAUCET_MIN_SATS:,}")
    print(f"1 mSPY at the live close (US$ {SPY_LIVE:.2f}): {one_spy_btc:.6f} BTC "
          f"= {btc_to_sats(one_spy_btc):,} sats")
    print(f"1 mAAPL at the live close (US$ {AAPL_LIVE:.2f}): {one_aapl_btc:.6f} BTC "
          f"= {btc_to_sats(one_aapl_btc):,} sats")
    print(f"US$ 10 demo mint at 180%: {demo10_sats:,} sats — "
          f"{faucet_requests_needed(demo10_sats, FAUCET_MAX_SATS)} requests at max rate, "
          f"{faucet_requests_needed(demo10_sats, FAUCET_MIN_SATS)} at min rate, "
          f"1 Babylon request covers it")
    print(f"US$ 100 demo mint at 180%: {demo100_sats:,} sats — "
          f"{faucet_requests_needed(demo100_sats, FAUCET_MAX_SATS)} requests at max rate, "
          f"{faucet_requests_needed(demo100_sats, BABYLON_FAUCET_SATS)} Babylon requests")
    assert abs(canonical_btc - 0.3789473684) < 1e-9
    assert canonical_sats == 37_894_737
    assert faucet_requests_needed(canonical_sats, FAUCET_MAX_SATS) == 3790
    assert faucet_requests_needed(canonical_sats, FAUCET_MIN_SATS) == 37895
    assert btc_to_sats(one_spy_btc) == 2_744_943
    assert btc_to_sats(one_aapl_btc) == 1_341_663
    assert demo10_sats == 37_895
    assert faucet_requests_needed(demo10_sats, FAUCET_MAX_SATS) == 4
    assert faucet_requests_needed(demo10_sats, FAUCET_MIN_SATS) == 38
    assert BABYLON_FAUCET_SATS >= demo10_sats
    assert demo100_sats == 378_947
    assert faucet_requests_needed(demo100_sats, FAUCET_MAX_SATS) == 38
    assert faucet_requests_needed(demo100_sats, BABYLON_FAUCET_SATS) == 4

    print("\nAll rows match WHITEPAPER.md sections 3, 5.4, 7, 8, 9 and 10, "
          "ASSET_REGISTRY.md sections 5-6, and PHASE1_PLAN.md section 6.")
