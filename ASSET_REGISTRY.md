# Satoshi Mirror Exchange — Asset Registry (v0.1)

Proposed assets only. Nothing here is listed, tradable, or live.
Listing requires the proposal process in WHITEPAPER.md §6.1: public
ticker/ISIN, 2+ independent price sources, public corporate-action
data, 90-day average daily volume above threshold (US$ 1M/day for
equities/ETFs, R$ 500k/day for B3/FII), a 0.01 BTC bond, a 7-day
challenge period, and an oracle-diversity review.

## 1. The first twelve (proposed)

| # | mASSET | Mirrors | Market | Class | Target / Liq CR | Price sources (min. 2) | Settlement fix |
|---|---|---|---|---|---|---|---|
| 1 | mPETR4 | Petrobras PN | B3 | A | 180% / 150% | B3 official data; Refinitiv | B3 closing auction |
| 2 | mVALE3 | Vale ON | B3 | A | 180% / 150% | B3 official data; Refinitiv | B3 closing auction |
| 3 | mITUB4 | Itaú Unibanco PN | B3 | A | 180% / 150% | B3 official data; Refinitiv | B3 closing auction |
| 4 | mMXRF11 | Maxi Renda FII | B3 | B | 210% / 170% | B3 official data; Funds Explorer / B3 fund data | B3 closing auction |
| 5 | mBOVA11 | iShares Ibovespa ETF | B3 | A | 180% / 150% | B3 official data; BlackRock iShares | B3 closing auction |
| 6 | mAAPL | Apple Inc. | Nasdaq | A | 180% / 150% | Nasdaq official data; NYSE/Nasdaq consolidated tape | Nasdaq official close |
| 7 | mNVDA | Nvidia Corp. | Nasdaq | B | 210% / 170% | Nasdaq official data; consolidated tape | Nasdaq official close |
| 8 | mMSFT | Microsoft Corp. | Nasdaq | A | 180% / 150% | Nasdaq official data; consolidated tape | Nasdaq official close |
| 9 | mSPY | SPDR S&P 500 ETF | NYSE Arca | A | 180% / 150% | NYSE official data; State Street SPDR | NYSE official close |
| 10 | mQQQ | Invesco QQQ (Nasdaq-100) | Nasdaq | A | 180% / 150% | Nasdaq official data; Invesco | Nasdaq official close |
| 11 | mXAU | Gold (spot) | LBMA / OTC | A | 180% / 150% | LBMA Gold Price; COMEX / major bullion feeds | LBMA PM fix |
| 12 | mEWZ | iShares MSCI Brazil ETF | NYSE Arca | B | 210% / 170% | NYSE official data; BlackRock iShares | NYSE official close |

Notes:

- **No mBTC.** Mirroring bitcoin with bitcoin collateral is circular
  and adds nothing.
- **mXAU, not mGLD.** The ticker names the asset (gold), not one fund
  that tracks it. Gold is the sole commodity in Class A at launch: the
  deepest commodity market on Earth, with realized volatility far
  below bitcoin's, and the most audited price in commodities (LBMA
  fix). Other commodities (oil, silver, agriculture) start in Class C.
- **mEWZ is the bridge asset:** a Brazilian can buy the mirror of a
  US-listed Brazil ETF at 3 a.m., and an American can buy the mirror
  of Brazil without a B3 account.
- **mMXRF11 is the FII proof — and the sharpest test of the
  price-only rule:** FIIs (*Fundos de Investimento
  Imobiliário*, Brazilian listed real-estate funds) pay monthly
  distributions, and the mirror pays none of them. mMXRF11 tracks
  the ex-distribution price only (WHITEPAPER.md §5.4).
- **mNVDA was reclassified from Class A to Class B on 8 December
  2026** — see §7. The watch flag below it is now a reclassification
  record, not a warning: the asset's 90-day realized volatility
  printed above the Class A band in two consecutive quarterly
  reviews, so the rule in §5 moved it. A Class B mNVDA mint locks
  0.442105 BTC per US$ 10,000 instead of 0.378947 BTC at Class A.

## 2. Phase 2 candidates (not proposed yet)

| Candidate | Mirrors | Why it waits |
|---|---|---|
| mCRI-BASKET | Basket of CRI (*Certificados de Recebíveis Imobiliários*, Brazilian real-estate receivables certificates) | Single-name CRI have no public ticker; the basket is built from ANBIMA/B3 reference data first |
| mCRA-BASKET | Basket of CRA (*Certificados de Recebíveis do Agronegócio*, agribusiness receivables certificates) | Same as CRI |
| mIFIX | B3 FII index (via its tradable constituents) | Index synthetic; needs an index-licence review |
| mTLT | iShares 20+ Year Treasury Bond ETF | Investment-grade bond proof; Class B |
| mAGG | iShares Core US Aggregate Bond ETF | Broad bond proof; Class B |
| mXAG | Silver (spot) | Commodity; Class C at launch |
| mUSO / mCL | Oil (WTI) | Commodity; Class C at launch |
| mEWG / mEWJ / mEEM | Country ETFs (Germany, Japan, emerging) | One per region, in liquidity order |

## 3. Proposal template

A proposal is a public document posted with the 0.01 BTC bond
transaction. Copy this template:

```markdown
# Asset proposal: m<TICKER>
- Ticker / ISIN:
- Market:
- Class requested (A/B/C) and why:
- Price source 1 (URL):
- Price source 2 (URL):
- Corporate-action source (URL):
- 90-day average daily volume (show the calculation):
- Settlement fix:
- Proposer bond tx (0.01 BTC):
- Conflicts of interest (if any):
```

A proposal that cannot show its volume arithmetic is not a proposal;
it is a wish. The 7-day challenge period and the oracle-diversity
review follow (WHITEPAPER.md §6.1). A listing can be challenged again
later if a source dies or volume falls below threshold for 30 days —
delisting freezes minting, never redemption.

## 4. Delisting rule

- Volume below threshold for 30 consecutive days, or loss of a second
  independent price source, triggers a delisting review.
- Delisting freezes **minting only**. Redemption stays open at the
  last good TWAP until every position is closed.
- Splits already announced are still applied by ratio. Distributions already announced are not credited — the price-only rule (WHITEPAPER.md §5.4) has no exception at delisting.

## 5. Class volatility bands (defined 8 December 2026)

The class of an asset is a function of measured risk, not a permanent
label. The band that decides between Class A and Class B is now
written down — before this section, the registry said "the Class A
band" without ever defining it.

- **Class A band: 90-day realized volatility, annualized, at or
  below 40%.** Measured from daily closes, sample standard deviation
  of log returns × √252, reviewed quarterly.
- **Breach rule:** an asset whose 90-day realized volatility prints
  above 40% in two consecutive quarterly reviews moves from Class A
  to Class B (target 180% → 210%, liquidation 150% → 170%). A move
  back to A needs two consecutive quarterly prints at or below 40%.
- **Why 40%:** it separates the launch assets from the volatile
  single name. SPY's annualized volatility over the last 252 sessions
  is 15.2% and AAPL's 90-day realized volatility is 24.65% (both
  through 7 December 2026) — comfortably inside. NVDA printed 42.16%
  on 29 August 2026 and ~42% again in October–November 2026, with a
  1-year volatility of 53.3% — outside on every window that matters.
  Bitcoin itself runs ~46% annualized over the same year, so a band
  at 40% keeps Class A for assets clearly calmer than the collateral.
- **The band is not the whole classification.** Class C is assigned
  on other grounds (small-cap, emerging market, commodity) and is not
  decided by this band alone. Liquidity can still disqualify an asset
  from Class A even if its volatility is inside the band.
- **Implementation:** `class_for_vol()` in `simulate.py`, verified by
  `tests/test_simulate.py` (boundary: exactly 40% stays A, 40.01%
  moves to B).

## 6. First-asset deep dives: mSPY and mAAPL

The two Phase 1 launch assets, reviewed in full on 8 December 2026.
All figures are dated that day; prices are closes, not live quotes.
Mint math is verified by `simulate.py` section (g).

### 6.1 mSPY — SPDR S&P 500 ETF Trust (NYSE Arca)

- **Scale:** assets under management US$ 769.1 billion (State Street,
  7 December 2026); 1,066.53 million shares outstanding; 505 holdings.
  The largest ETF on Earth and the most-traded one — State Street
  reports it accounted for more than 13.4% of all ETF trading through
  August 2026.
- **Liquidity:** average daily volume ~49.6 million shares
  (~US$ 35.9 billion a day at the 8 December close); the 20 sessions
  to 2 December averaged US$ 46.6 billion a day. On the 20 November
  selloff, 151 million shares traded. The US$ 1M/day listing
  threshold in §1 is cleared by a factor of ~40,000.
- **Price:** US$ 724.36 close on 8 December 2026 (US$ 721.14 on
  7 December). 52-week range US$ 629.28–781.62 — a 19.49%
  peak-to-trough span. US$ 10,000 of mSPY = 13.8053 shares; at the
  Class A target of 180% the mint locks 0.378947 BTC.
- **Volatility:** 15.2% annualized over the last 252 sessions to
  7 December 2026 (Gale Finance; AlgovestIQ and MindRative report
  15.12–15.1% on the same window). Shorter-window historical
  volatility prints ~27% during the November–December selloff — still
  inside the 40% band. Maximum drawdown over the year: −11.5%.
  **Class A confirmed.**
- **Distributions — not paid (WHITEPAPER.md §5.4):** quarterly, trailing yield ~1.03–1.05%; the last
  four quarterly payments totalled US$ 7.58 a share. Next ex-dividend
  date 18 December 2026, payment 29 January 2027. A real SPY holder receives that income; a mSPY holder receives none of it — US$ 10,000 of mSPY forgoes ~US$ 104.64 a year at the current yield (verified in `simulate.py` §(h)). The ex-date is still tracked by the oracle, so the price drop that day is read as a distribution, not a crash.
- **Oracle-diversity review (Phase 1):** three genuinely independent
  legs — (1) NYSE Arca official close and NAV published by State
  Street (the issuer, primary source); (2) the consolidated tape
  (SIP) last sale, an exchange-agnostic record of the same prints;
  (3) an independent vendor close (e.g. Nasdaq official data or a
  second vendor). Honest limit: legs (1) and (2) ultimately record
  the same underlying trades, so the review treats them as one
  market-data leg plus the issuer's NAV as the independent check —
  the NAV is computed from 505 holdings, not from SPY's own tape,
  which is what makes it independent. Settlement fix: NYSE official
  close. No single point of failure: if the tape is stale, the NAV
  still settles the round; if State Street's feed is late, the tape
  still prices it.

### 6.2 mAAPL — Apple Inc. (Nasdaq)

- **Scale:** market capitalisation ~US$ 5.03–5.11 trillion (the
  largest listed company; 14.53 billion shares outstanding). The
  largest single holding in the S&P 500 (~8% of SPY).
- **Liquidity:** average daily volume ~33.4 million shares (3-month
  average ~46.7 million); average daily traded value ~US$ 14.2
  billion. The US$ 1M/day threshold is cleared by a factor of
  ~14,000.
- **Price:** US$ 354.05 close on 8 December 2026 (US$ 349.46 on
  7 December). 52-week range US$ 243.42–360.83. US$ 10,000 of mAAPL =
  28.2446 shares; at the Class A target of 180% the mint locks
  0.378947 BTC — the same BTC as mSPY, because collateral depends on
  the dollar value minted, not on the share price.
- **Volatility:** 90-day realized volatility 24.65%, computed from
  Finnhub daily closes through 7 December 2026 (30-day 24.73%,
  60-day 20.33%, 252-day 24.98% — the number is stable across
  windows, not a one-window artefact). Worst single day in the year:
  −7.64% on 31 July 2026. **Class A confirmed** — inside the 40%
  band with ~15 points of headroom.
- **Dividends — not paid (WHITEPAPER.md §5.4):** quarterly, US$ 1.07 a share over the last 12 months
  (US$ 0.27 a quarter), a ~0.31% trailing yield at the 7 December
  close; last ex-dividend date 12 November 2026. A real AAPL holder receives that income; a mAAPL holder receives none — US$ 10,000 of mAAPL forgoes ~US$ 30.22 a year (verified in `simulate.py` §(h)). Small in one year, but the oracle must still track ex-dates so the price drop is not misread as a crash.
- **Oracle-diversity review (Phase 1):** (1) Nasdaq official close
  (primary listing venue); (2) the consolidated tape (SIP) last sale;
  (3) an independent vendor close. Same honest limit as mSPY: the
  tape and the exchange close record the same trades, so the third
  leg must be a genuinely separate computation (vendor close or a
  second exchange's print), not a second front-end for the same feed.
  Settlement fix: Nasdaq official close. Corporate-action source:
  Nasdaq corporate-action data, corroborated by the company's SEC
  filings.
- **Why mAAPL launches first with mSPY:** it is the single name with
  the deepest liquidity, the lowest volatility of the big single
  names, and the largest weight in the index mSPY tracks — so the two
  launch assets hedge each other's oracle risk: a bad AAPL print
  shows up against SPY's 505-stock NAV, and a bad SPY print shows up
  against its largest holding.

### 6.3 What the deep dives changed

- The Class A band is now defined (§5) instead of referenced.
- mSPY and mAAPL are confirmed Class A with measured volatilities
  (15.2% and 24.65%) and named, genuinely independent oracle legs.
- mNVDA is reclassified to Class B (§7) — the first asset the band
  has ever moved.
- The illustrative prices in `simulate.py` (SPY US$ 680, AAPL
  US$ 270) are now stale against the live 8 December closes
  (US$ 724.36 and US$ 354.05). They are kept as dated illustrative
  constants for sections (a)–(f); section (g) uses the live closes.
  Re-basing the whole simulation to live prices is a separate change,
  not done silently here.

## 7. Reclassification log

| Date | Asset | From → To | Evidence |
|---|---|---|---|
| 2026-12-08 | mNVDA | A (180% / 150%) → B (210% / 170%) | 90-day realized vol 42.16% (29 Aug 2026, FolioCenter) and ~42% again Oct–Nov 2026 (Wealth Awesome) — two consecutive quarterly reviews above the 40% band; 1-year vol 53.3%, max drawdown −47.5% (6 Oct – 20 Nov 2026, Gale Finance); 52-week high US$ 243.37 (6 Oct) to low US$ 124.50 (20 Nov) is a −48.84% peak-to-trough fall; −27.32% in one month to 7 Dec 2026. One mid-October print of ~37% (CoinDesk, 22 Oct) sits below the band — noted, but the quarterly review prints, not a single daily print, decide the class. A move back to A needs two consecutive quarterly prints at or below 40%. |
