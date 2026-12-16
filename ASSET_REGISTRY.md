# Satoshi Mirror Exchange — Asset Registry (v0.1)

Proposed assets only. Nothing here is listed, tradable, or live.
Listing requires the proposal process in WHITEPAPER.md §6.1: public
ticker/ISIN, 2+ independent price sources, public corporate-action
data, 90-day average daily volume above threshold (US$ 1M/day for
equities/ETFs, R$ 500k/day for B3/FII), a class-tiered listing bond (DECISIONS.md §7), a 7-day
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
- **mVALE3 is confirmed Class A (§6.4):** its first quarterly
  90-day volatility print (31.39%, 8 December 2026) sits inside
  the Class A band on every window — 1-year 30.17% — so no watch
  entry and no breach-rule machinery is needed. The first
  Brazilian deep dive that confirms outright.
- **mPETR4 is on watch (§8):** its first quarterly 90-day
  volatility print (41.21%, 8 December 2026) sits above the Class A
  band; a second consecutive print above 40% at the March 2027
  review reclassifies it to Class B.
- **mNVDA was reclassified from Class A to Class B on 8 December
  2026** — see §7. The watch flag below it is now a reclassification
  record, not a warning: the asset's 90-day realized volatility
  printed above the Class A band in two consecutive quarterly
  reviews, so the rule in §5 moved it. A Class B mNVDA mint locks
  0.442105 BTC per US$ 10,000 instead of 0.378947 BTC at Class A.
- **mMSFT is confirmed Class A (§6.5):** its first quarterly
  90-day volatility print (30.12%, 8 December 2026) sits inside
  the Class A band on every window — 1-year 34.10%,
  last-21-session 31.76% — so no watch entry and no breach-rule
  machinery is needed. The second US single name that confirms
  outright.
- **mQQQ is confirmed Class A (§6.6):** its first quarterly
  90-day volatility print (32.00%, 8 December 2026) sits inside
  the Class A band — 1-year 23.75% — so no watch entry either.
  The one flag is the last-21-session print, 41.92%, above the
  band on the short window only: the November selloff is still
  inside that window at the 8 December review, so the March
  2027 quarterly review is a real test, not a formality. The
  quarterly rule (§5) uses the 90-day print, so this is a flag,
  not a watch entry.
- **mMXRF11 is confirmed Class B on structural grounds (§6.7):**
  its 90-day realized volatility (21.38%, distribution-adjusted
  19.79%) is deep inside the Class A band, yet it stays Class B —
  fund-share NAV opacity, credit concentration, monthly
  distribution mechanics and no cross-market oracle leg. The
  first asset whose class the band does not decide.
- **mITUB4 is on watch (§8):** its first quarterly 90-day
  volatility print (46.20%, 8 December 2026) sits above the Class A
  band — the second above-band print after mPETR4, and the highest
  90-day print in the registry; a second consecutive print above
  40% at the March 2027 review reclassifies it to Class B.
- **mBOVA11 is on watch (§8):** its first quarterly 90-day
  volatility print (41.04%, 9 December 2026) sits above the Class A
  band — the third above-band print after mPETR4 and mITUB4, and a
  hair below mPETR4's 41.21%; a second consecutive print above
  40% at the March 2027 review reclassifies it to Class B.
  The Finnhub-only print through 7 December is 41.37%, so the
  breach survives either source convention, and there is no
  distribution adjustment to rule out — BOVA11 distributes
  nothing, so the raw print IS the adjusted print.
- **mXAU is confirmed Class A (§6.10):** its first quarterly
  90-day volatility print (24.69%, 8 December 2026) sits inside
  the Class A band on every window — 1-year 29.06%,
  last-21-session 28.28% — so no watch entry and no breach-rule
  machinery is needed. Gold pays nothing, so the raw print IS
  the adjusted print, and the LBMA PM fix (US$ 3,782.95) and the
  New York close (US$ 3,758.90) are different prices on the same
  day by construction — the oracle settles on the fix, not the
  close.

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

A proposal is a public document posted with the class-tiered listing bond (DECISIONS.md §7)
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
- **Structural (non-vol) classification:** a vol print inside the
  band does not by itself move an asset to Class A. When an asset
  stays in Class B on other grounds — fund-share NAV opacity,
  credit concentration, distribution mechanics, missing oracle
  legs — the grounds are recorded in its deep dive (§6), and the
  quarterly vol review cannot move it to A on vol alone. Moving
  it needs a framework amendment, not a measurement. mMXRF11
  (§6.7) is the first asset classified this way.
- **Implementation:** `class_for_vol()` in `simulate.py`, verified by
  `tests/test_simulate.py` (boundary: exactly 40% stays A, 40.01%
  moves to B).

## 6. First-asset deep dives: mSPY, mAAPL, mPETR4, mVALE3, mMSFT, mQQQ, mMXRF11, mITUB4, mBOVA11 and mXAU

The three Phase 1/Phase 3 launch assets, reviewed in full on
8–9 December 2026, plus mVALE3, mMSFT, mQQQ, mMXRF11, mITUB4,
mBOVA11 and mXAU — the Phase 2 assets, reviewed 9 December 2026. All figures are dated
8 December 2026; prices are closes, not live quotes — except gold, whose settlement fix is the LBMA PM auction and whose close is the New York spot close, two different prices on the same day (§6.10). Mint math
is verified by `simulate.py` section (g).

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

### 6.3 mPETR4 — Petrobras PN (B3)

- **Scale:** Petrobras is the largest listed company in Brazil by
  market value — total market capitalisation R$ 566.49 billion
  (Finnhub, 8 December 2026); the PETR4 preferred class alone is
  5.447 billion shares × R$ 40.59 = R$ 221.1 billion. P/E 4.03
  (trailing 12 months), beta 0.59. The Brazilian state holds a
  majority of the voting (common) shares — the political-risk
  overlay no US launch asset carries, and the reason the first
  Brazilian mirror matters: it is the asset most likely to move on
  a Brasília headline rather than on its own earnings.
- **Liquidity:** average daily volume ~50.1 million shares over the
  last 63 sessions (Finnhub daily closes), ~R$ 2.39 billion a day
  in traded value; Finnhub's own average-daily-traded-value figure
  is R$ 2.06 billion. On 8 December itself 32.89 million shares
  traded (R$ 1.34 billion). The R$ 500k/day B3 listing threshold
  in §1 is cleared by a factor of ~4,000–4,800.
- **Price:** R$ 40.59 close on 8 December 2026 (R$ 42.18 on
  7 December, R$ 42.31 on the stockanalysis history). 52-week range
  R$ 29.53 (7 January 2026) – R$ 59.79 (23 October 2026) — a
  +102% run from the low to the high, then a −32.11% fall from the
  high to the 8 December close. R$ 10,000 of mPETR4 = 246.3661
  shares = US$ 1,751.31 at USD/BRL 5.71 (the 8 December close);
  at the Class A target of 180% the mint locks 0.066366 BTC
  (0.077426 BTC at Class B 210%).
- **Volatility — the first above-band print:** 90-day realized
  volatility 41.21%, computed from Finnhub daily closes
  9 September – 8 December 2026 (62 sessions; daily log-return
  standard deviation 2.60% × √252 — Macroaxis reports 2.58% on
  the same window, an independent cross-check). That is above the
  40% Class A band in §5. The dividend-adjusted figure — replacing
  the 8 December close with R$ 41.80 (40.59 + the R$ 1.2104
  ex-dividend) — is 40.48%, still above the band, so the breach is
  not a dividend artefact. But the breach rule needs **two**
  consecutive quarterly prints above 40% to reclassify, so mPETR4
  **stays Class A, on watch** (§8). The longer windows are inside
  the band — 1-year volatility 32.68%, last-90-session 39.21% —
  and the 90-day window is dominated by one event: the October–
  November crash from R$ 59.68 to R$ 40.55, a −32.05% maximum
  drawdown, with the worst single day −8.53% (27 October) and the
  best +7.87% (6 October). The next quarterly review (March 2027)
  decides: a second print above 40% moves mPETR4 to Class B.
- **Distributions — not paid (WHITEPAPER.md §5.4), and the
  sharpest case of the rule so far:** quarterly, R$ 3.92257 a share
  over the trailing 12 months — R$ 0.6631 (23 April 2026),
  R$ 0.70097 (2 June), R$ 1.34814 (24 August) and R$ 1.21036
  (8 December), dividend plus interest on equity combined — a
  9.66% yield at the 8 December close. A real PETR4 holder receives
  that income; a mPETR4 holder receives none of it — R$ 10,000 of
  mPETR4 forgoes R$ 966.39 a year (US$ 169.24 at USD/BRL 5.71),
  verified in `simulate.py` §(h). That is roughly nine times the
  mSPY drag (US$ 104.64) and five times the mAAPL drag
  (US$ 30.22) in dollar terms, on a smaller position. The
  8 December ex-date alone is worth R$ 298.19 on a R$ 10,000
  position — and it is the live proof of the oracle rule in
  ORACLE_SPEC.md §6: the day's −3.77% close is mostly mechanical,
  R$ 1.2104 of it (2.87% of the 7 December close) the dividend
  leaving the price, with Brent crude actually up 0.22% that day
  (US$ 90.95). The oracle must read that as a distribution, not a
  crash — on the very day this deep dive was written. Next ex-date:
  22 December 2026.
- **Oracle-diversity review (Phase 1):** three genuinely independent
  legs — (1) B3 official data / COTAHIST close and the B3 closing
  auction (primary, settlement fix); (2) an independent vendor close
  (e.g. Refinitiv); (3) the NYSE ADR as a same-day cross-check in a
  different market and currency: PBRA, the preferred ADR, closed
  US$ 14.59 on 8 December, and at the 2:1 ratio (one ADS = two
  shares, per Petrobras investor relations and the 20-F) it implies
  R$ 41.65 at USD/BRL 5.71 — +2.62% above the B3 close; PBR, the
  common ADR, closed US$ 16.35 and implies PETR3 R$ 46.68, +1.61%
  above its R$ 45.94 close. The ADR is a sanity check, not a
  settlement source: the NYSE close prints after the B3 close and
  the two legs are priced off different intraday FX levels, so the
  oracle must pin the FX fix it converts with (PTAX) and the
  divergence tolerance it accepts — a 1% outlier rule applied to a
  cross-market leg with 2–3% of FX-timing noise would halt minting
  on ordinary days. Vendor naming is inconsistent across sources
  (PBR / PBRA / PBR.A are used for different classes by different
  vendors), so the oracle pins the issuer's tickers — PBR common,
  PBRA preferred — not a vendor's label. Corporate-action source:
  B3 corporate-action data, corroborated by the company's CVM
  filings.
- **Why mPETR4 launches third:** it is the first Brazilian asset,
  the first mirror priced in reais, and the first one whose
  volatility has already tested the Class A band — so it is also
  the first live test of the reclassification machinery in §5 and
  the watch list in §8. It completes the launch trio: an index
  (mSPY), a US single name (mAAPL), a Brazilian single name
  (mPETR4).

### 6.4 mVALE3 — Vale ON (B3)

- **Scale:** Vale is the second-largest listed company in Brazil
  by market value — total market capitalisation R$ 260.1 billion
  (dadosb3, B3/CVM, 8 December 2026; Finnhub R$ 259.60 billion),
  ~4.44 billion shares outstanding at the 8 December close.
  P/E 118.9 (trailing 12 months, earnings to 3Q26) — the ratio is
  a warning, not a valuation: earnings collapsed while the price
  fell less. Beta 0.53. Vale's business is iron ore first, so the
  share is a leveraged play on the iron-ore price and Chinese
  steel demand — a different risk driver from Petrobras's oil,
  which is what diversifies the Brazilian leg of the registry.
- **Liquidity:** average daily volume ~26.2 million shares over
  the 90-day window (Finnhub daily closes), ~R$ 1.71 billion a
  day in traded value; Finnhub's own average-daily-traded-value
  figure is R$ 1.79 billion. On 8 December itself 19,696,100
  shares traded (~R$ 1.15 billion). The R$ 500k/day B3 listing
  threshold in §1 is cleared by a factor of ~3,400.
- **Price:** R$ 58.60 close on 8 December 2026 (B3/COTAHIST;
  stockanalysis prints R$ 58.50 for the same session — a
  different last-trade print, not the official close; the dive
  uses the B3 close). R$ 58.31 on 7 December. 52-week range
  R$ 55.19 (24 November 2026) – R$ 90.09 (close-based, dadosb3);
  intraday extremes run wider — R$ 54.61 (25 November) to
  R$ 91.62 (12 February 2026), per Finnhub. R$ 10,000 of mVALE3
  = 170.6485 shares = US$ 1,751.31 at USD/BRL 5.71; at the
  Class A target of 180% the mint locks 0.066366 BTC — exactly
  the same BTC as mPETR4, because both are R$ 10,000 at the
  same USD/BRL; only the share count differs (0.077426 BTC at
  Class B 210%).
- **Volatility — Class A confirmed, no watch entry:** 90-day
  realized volatility 31.39%, computed from Finnhub daily closes
  9 September – 8 December 2026 (62 sessions; daily log-return
  standard deviation 1.98% × √252; base close 8 September
  R$ 79.02). That is inside the 40% Class A band in §5 with
  ~8.6 points of headroom, and the longer windows agree — 1-year
  realized volatility 30.17% (250 Finnhub candles), last-21-session
  35.58%. No ex-dividend fell inside the window (last ex-date
  12 August 2026), so no dividend adjustment applies to the
  print — unlike mPETR4, there is no artefact to rule out. The
  last-21-session figure is the one to watch: it is rising into
  December even while the 90-day print stays inside, so the
  March 2027 quarterly review is a real test, not a formality.
  The window itself is a steep slide: 90-day return −25.84%
  (R$ 79.02 → 58.60), maximum drawdown −30.23% (R$ 79.10 on
  9 September to R$ 55.19 on 24 November), worst single day
  −5.51% (24 November, R$ 58.41 → 55.19) and best +4.01%
  (26 October, R$ 61.90 → 64.38). A −30% drawdown at 31% vol is
  the point of the exercise: the asset can fall hard without
  being volatile by the band's definition, because the fall was
  a grind, not a gap — and the collateral math in `simulate.py`
  §(a) is what prices that, not the class label.
- **Distributions — not paid (WHITEPAPER.md §5.4), the
  second-sharpest case of the rule:** semi-annual, R$ 5.61249 a
  share over the trailing 12 months — R$ 2.03072 (ex-date
  12 August 2026: R$ 1.568705805 interest on equity +
  R$ 0.462016093 dividend, per Vale's 30 July 2026 notice) and
  R$ 3.58177 (ex-date 12 December 2025: R$ 1.2441 + R$ 0.7681 +
  R$ 1.5695) — a 9.58% yield at the 8 December close. A real
  VALE3 holder receives that income; a mVALE3 holder receives
  none of it — R$ 10,000 of mVALE3 forgoes R$ 957.76 a year
  (US$ 167.73 at USD/BRL 5.71), verified in `simulate.py` §(h).
  That is a hair below mPETR4's R$ 966.39, so the two Brazilian
  mirrors now bracket the income-drag ranking: the Brazilian
  leg costs roughly 9.6% a year in forgone yield, against
  ~1.05% for mSPY and ~0.31% for mAAPL. Next ex-date: not
  announced as of 8 December 2026 — and no ex-date fell inside
  the 90-day window, so the oracle's corporate-action rule
  (ORACLE_SPEC.md §6) has no live VALE3 case yet; the next
  ex-date will be its first.
- **Oracle-diversity review (Phase 1):** three genuinely
  independent legs — (1) B3 official data / COTAHIST close and
  the B3 closing auction (primary, settlement fix); (2) an
  independent vendor close (e.g. Refinitiv); (3) the NYSE ADR
  as a same-day cross-check in a different market and currency:
  VALE closed US$ 10.21 on 8 December, and at the 1:1 ratio
  (one ADS = one VALE3 share — the ADR represents a single
  ordinary share, not two as with Petrobras) it implies
  R$ 58.30 at USD/BRL 5.71 — −0.51% below the B3 close, tighter
  agreement than the PETR4 ADR check (+2.62%). The ratio
  difference is the lesson: the oracle must pin the ADR ratio
  per asset — 1:1 for Vale, 2:1 for Petrobras — not assume one
  convention for all Brazilian ADRs. Same caveats as mPETR4:
  the ADR is a sanity check, not a settlement source, and the
  oracle must pin the FX fix (PTAX) and the divergence tolerance
  it accepts. Corporate-action source: B3 corporate-action data,
  corroborated by the company's CVM filings and its own
  shareholder-remuneration notices.
- **Why mVALE3 is fourth:** it is the first Phase 2 asset
  deep-dived, the second Brazilian mirror, and the first deep
  dive that confirms Class A outright — no watch entry, no
  breach-rule machinery needed. It also completes the Brazilian
  pair: an oil name and a mining name, whose risks do not move
  together, so a bad print on one shows up against the other.
  With mSPY, mAAPL, mPETR4 and mVALE3 done, four of the first
  six Phase 2 assets are deep-dived; mMSFT and mQQQ follow in
  §6.5–6.6.

### 6.5 mMSFT — Microsoft Corp. (Nasdaq)

- **Scale:** market capitalisation ~US$ 3.34 trillion (Finnhub,
  8 December 2026; MarketBeat prints US$ 3.54 trillion — the
  two disagree by ~6%, so the dive uses Finnhub's figure and
  notes the spread), ~7.00 billion shares outstanding, the
  second-largest listed company after Apple. P/E 23.43
  (trailing 12 months), beta 1.07, annual EPS US$ 17.95
  (fiscal year ended 30 June 2026).
- **Liquidity:** average daily volume ~24.9 million shares over
  the 90-day window (Finnhub daily closes), ~US$ 14.19 billion
  a day in traded value. On 8 December itself 27.3 million
  shares traded (~US$ 13.0 billion). The US$ 1M/day listing
  threshold in §1 is cleared by a factor of ~14,000.
- **Price:** US$ 476.88 close on 8 December 2026 (US$ 458.57 on
  7 December, +3.99% on the day — the largest rise among the
  heaviest S&P 500 weights that session). 52-week range
  US$ 349.20 (25 June 2026) – US$ 559.15 (4 November 2026).
  US$ 10,000 of mMSFT = 20.9696 shares; at the Class A target
  of 180% the mint locks 0.378947 BTC — the same BTC as mSPY
  and mAAPL, because collateral depends on the dollar value
  minted, not on the share price.
- **Volatility — Class A confirmed, no watch entry:** 90-day
  realized volatility 30.12%, computed from Finnhub daily closes
  10 September – 8 December 2026 (62 sessions; base close
  10 September US$ 492.44; daily log-return standard deviation
  1.90% × √252). That is inside the 40% Class A band in §5 with
  ~10 points of headroom, and the longer windows agree — 1-year
  realized volatility 34.10%, last-21-session 31.76%. The
  US$ 0.98 ex-dividend of 19 November 2026 falls inside the
  window, so the print is dividend-adjusted here — adding the
  dividend back to closes on/after the ex-date gives 30.05%,
  a move of 0.07 points only, because the dividend is 0.2% of
  the price: the classification is not a dividend artefact in
  either direction. The window itself is a shallow slide with
  a sharp round trip: 90-day return −3.16% (US$ 492.44 →
  476.88), maximum drawdown −19.04% (US$ 555.80 on 4 November
  to US$ 450.00 on 4 December) — the high prints inside the
  window, so the drawdown is a November round trip, not a slow
  bleed — best single day +6.68% (4 November, US$ 520.99 →
  555.80) and worst −3.67% (4 December, US$ 467.11 → 450.00).
  The next quarterly review (March 2027) is a formality unless
  the November pattern repeats.
- **Dividends — not paid (WHITEPAPER.md §5.4):** quarterly,
  US$ 3.71 a share over the trailing 12 months — US$ 0.98
  (ex-date 19 November 2026, the September 2026 raise from
  US$ 0.91) + US$ 0.91 (20 August 2026) + US$ 0.91 (21 May
  2026) + US$ 0.91 (19 February 2026) — a 0.78% yield at the
  8 December close. A real MSFT holder receives that income; a
  mMSFT holder receives none — US$ 10,000 of mMSFT forgoes
  US$ 77.80 a year (verified in `simulate.py` §(h)). That is
  the third-smallest drag in the registry, after mAAPL
  (US$ 30.22) and mQQQ (US$ 47.56) — and, like mAAPL, the
  oracle must still track ex-dates so the price drop is not
  misread as a crash. Next ex-date: 18 February 2027
  (US$ 0.98, payable 11 March 2027).
- **Oracle-diversity review (Phase 1):** (1) Nasdaq official
  close (primary listing venue); (2) the consolidated tape
  (SIP) last sale; (3) an independent vendor close. Same honest
  limit as mSPY and mAAPL: the tape and the exchange close
  record the same trades, so the third leg must be a genuinely
  separate computation, not a second front-end for the same
  feed. Settlement fix: Nasdaq official close.
  Corporate-action source: Nasdaq corporate-action data,
  corroborated by the company's SEC filings.
- **Why mMSFT is fifth:** it is the second US single name, the
  second-largest listed company, and it completes the US
  single-name trio with mAAPL and mNVDA — the three largest
  Nasdaq names, whose oracle prints cross-check each other.
  It is also mQQQ's third-largest holding (~6.0%), so its
  print cross-checks against the index mirror's NAV in §6.6.

### 6.6 mQQQ — Invesco QQQ Trust, Series 1 (Nasdaq)

- **Scale:** net assets ~US$ 462.44 billion (Invesco-reported;
  aggregators range US$ 453–501 billion on the same date — the
  dive uses the issuer's figure and notes the spread),
  ~711.7 million shares outstanding, ~100–101 holdings
  (the Nasdaq-100), expense ratio 0.18%, inception
  10 March 1999. The second-largest ETF on Earth after SPY,
  and the second index mirror in the registry.
- **Liquidity:** average daily volume ~45.7 million shares over
  the 90-day window (Finnhub daily closes), ~US$ 32.18 billion
  a day in traded value; on 8 December itself ~32.4 million
  shares traded (~US$ 21.5 billion). The US$ 1M/day listing
  threshold in §1 is cleared by a factor of ~32,000 — the
  second-deepest liquidity in the registry after mSPY.
- **Price:** US$ 649.73 close on 8 December 2026 (US$ 644.16 on
  7 December, +0.86% on the day). 52-week range US$ 555.60
  (30 March 2026) – US$ 762.86 (6 October 2026) — a 27.1%
  peak-to-trough span. US$ 10,000 of mQQQ = 15.3910 shares;
  at the Class A target of 180% the mint locks 0.378947 BTC —
  the same BTC as mSPY, mAAPL and mMSFT.
- **Volatility — Class A confirmed, no watch entry, one
  short-window flag:** 90-day realized volatility 32.00%,
  computed from Finnhub daily closes 10 September – 8 December
  2026 (62 sessions; base close 10 September US$ 708.69;
  daily log-return standard deviation 2.01% × √252). That is
  inside the 40% Class A band in §5 with ~8 points of
  headroom, and the 1-year window agrees — 23.75%. But the
  last-21-session print is 41.92%, above the band on the short
  window only: the November selloff is still inside the
  21-session window at the 8 December review, so the March
  2027 quarterly review is a real test, not a formality — the
  same shape as mVALE3's rising 21-session figure, but above
  the band rather than approaching it. The quarterly rule in
  §5 uses the 90-day print, so this is a flag, not a watch
  entry (§8 lists quarterly 90-day prints only). The US$ 0.7514
  ex-distribution of 21 September 2026 falls inside the window,
  so the print is dividend-adjusted here — adding the
  distribution back to closes on/after the ex-date leaves it
  at 32.00% to two decimals. The window itself is a −8.32%
  slide (US$ 708.69 → 649.73), maximum drawdown −19.90%
  (US$ 759.66 on 6 October to US$ 608.45 on 20 November),
  worst single day −6.49% (5 November, US$ 691.95 → 647.05)
  and best +7.00% (23 November, US$ 608.45 → 651.03).
- **Distributions — not paid (WHITEPAPER.md §5.4):** quarterly,
  US$ 3.09 a share over the trailing 12 months — US$ 0.7514
  (ex-date 21 September 2026) + US$ 0.8135 (22 June 2026) +
  US$ 0.7328 (23 March 2026) + US$ 0.7941 (22 December 2025) —
  a 0.48% yield at the 8 December close. A real QQQ holder
  receives that income; a mQQQ holder receives none — US$ 10,000
  of mQQQ forgoes US$ 47.56 a year (verified in `simulate.py`
  §(h)). That is the second-smallest drag in the registry, after
  mAAPL (US$ 30.22). Next ex-date: 21 December 2026, amount not
  yet declared at the 8 December review (the last four payments
  ranged US$ 0.73–0.81).
- **Oracle-diversity review (Phase 1):** three genuinely
  independent legs — (1) Nasdaq official close and NAV published
  by Invesco (the issuer, primary source); (2) the consolidated
  tape (SIP) last sale; (3) an independent vendor close. Same
  honest limit as mSPY: legs (1) and (2) ultimately record the
  same underlying trades, so the review treats them as one
  market-data leg plus the issuer's NAV as the independent
  check — the NAV is computed from ~100 holdings, not from
  QQQ's own tape, which is what makes it independent. The
  overlap is the extra check: the three largest holdings are
  NVDA (~8.5%), AAPL (~7.4%) and MSFT (~6.0%) — the three
  single names already deep-dived in §6.2, §6.5 and §7 — so a
  bad QQQ print shows up against its three largest constituents,
  and a bad print on any of the three shows up against QQQ.
  Settlement fix: Nasdaq official close.
- **Why mQQQ is sixth:** it is the second ETF, and it completes
  the first six — the Nasdaq-100 index mirror whose top three
  holdings are already deep-dived single names. With mSPY it
  gives the registry two index mirrors: the broad market and
  the tech-heavy Nasdaq-100, whose volatilities (15.2% and
  32.00%) bracket the index leg. All six of the first six Phase
  2 assets are now deep-dived; mMXRF11 follows in §6.7, as the
  FII and corporate-action proof.

### 6.7 mMXRF11 — Maxi Renda FII (B3)

- **Scale:** patrimônio líquido R$ 5,197,799,914.65 (October 2026
  informe) — about R$ 5.20 billion — on 567,206,273 shares, a book
  value of R$ 9.16 a share. Market capitalisation at the 8 December
  close: 567,206,273 × R$ 8.73 = R$ 4.95 billion. 1,617,116
  cotistas (October 2026 informe) — the largest FII in Brazil by
  number of holders, 91.25% of them individuals. Managed by XP
  Vista Asset Management since 2011. The fund's 12th share issuance
  closed in July 2026: 106,723,585 new shares at R$ 9.37 (plus a
  R$ 0.27 primary distribution fee, R$ 9.64 subscription price),
  a 23.19% increase in the share count — the share count moves by
  issuance, not by trading, and the oracle must track it.
  Portfolio at the end of September 2026: CRIs (real-estate
  receivables certificates) 75%, shares of other FIIs 13.4%,
  financial swaps (permutas) 5.9%, cash 5.7%. The CRI book holds
  82 operations, 87% linked to IPCA (IPCA + 9.21% a year on
  average) and 13% linked to CDI (CDI + 2.64%). Member of the
  IFIX, the B3 FII index, with a ~2.9% weight.
- **Liquidity:** average daily traded value R$ 17.73 million
  (Finnhub); over the 90-day window the Finnhub candles average
  ~2.63 million shares a day, ~R$ 23.6 million a day in traded
  value. On 8 December itself 2,077,768 shares traded
  (stockanalysis). The R$ 500k/day B3 listing threshold in §1 is
  cleared by a factor of ~35 — the thinnest of the deep-dived
  assets by far (PETR4 clears it by ~4,000×), but comfortably
  above the bar. About 33,548 trades a day over 12 months,
  56,276 a day over the last 30 (Bastter).
- **Price:** R$ 8.73 close on 8 December 2026 (stockanalysis and
  the manager's October 2026 report agree; Finnhub's last-trade
  print that session was R$ 8.71 — a different last trade, not
  the official close, the same pattern as mVALE3). 52-week range
  R$ 8.26 (intraday low, 24 November 2026) – R$ 10.00 (29 May
  2026); on closes, R$ 8.32 (23 November) – R$ 9.98 (29 May).
  R$ 10,000 of mMXRF11 = 1,145.4754 shares = US$ 1,751.31 at
  USD/BRL 5.71; at the Class B target of 210% the mint locks
  0.077426 BTC (0.066366 BTC at Class A 180%) — the same BTC as
  mPETR4 and mVALE3 at either class, because all three are
  R$ 10,000 at the same USD/BRL; only the share count differs.
- **Volatility — inside the band on every window, yet Class B:**
  90-day realized volatility 21.38%, computed from Finnhub daily
  closes 9 September – 8 December 2026 (62 closes; base close
  8 September R$ 9.19; daily log-return standard deviation 1.35%
  × √252). The distribution-adjusted figure — adding the three
  monthly distributions inside the window back to closes on or
  after their ex-dates (R$ 0.100 on 1 October, R$ 0.095 on
  3 November, R$ 0.095 on 1 December 2026) — is 19.79%, so the
  raw print overstates risk by 1.59 points: the largest
  distribution-adjustment gap in the registry (mPETR4's was 0.73
  points, mMSFT's 0.07, mQQQ's 0.00). The longer windows agree —
  1-year realized volatility 13.23%, last-21-session 24.08%.
  The window itself is a shallow slide: 90-day return −5.01%
  (R$ 9.19 → 8.73), maximum drawdown −12.24% (R$ 9.48 on
  22 October to R$ 8.32 on 23 November), worst single day −4.62%
  (3 November, R$ 8.88 → 8.47) and best +3.11% (27 November,
  R$ 8.69 → 8.96). **Class B confirmed — on structural grounds,
  not on volatility.** The band test says A; the registry says B
  (§5, structural classification). The grounds, in order:
  (1) the price is a fund share, and its NAV (R$ 9.16) is a
  manager computation from illiquid CRI valuations, not a market
  computation from traded holdings like the SPY/QQQ NAVs — and
  the market price detaches from it by ~5% either way (P/VP
  reached 1.05 during September, 0.95 at the 8 December close);
  (2) credit concentration — ~75% of the portfolio is CRI
  receivables, 82 operations, so a CRI default hits NAV directly
  with no diversification into traded equities;
  (3) monthly distribution mechanics — twelve ex-dates a year,
  each ~1.1% of the price, so the oracle must adjust the price
  series every month, not four times a year;
  (4) no cross-market oracle leg — FIIs have no ADR and no second
  listing, so unlike mPETR4 and mVALE3 there is no same-day
  cross-check in another market and currency; the three legs are
  the B3 close, a vendor close that records the same B3 trades,
  and the manager's NAV. A vol print alone cannot move mMXRF11
  to Class A: that needs a framework amendment (§5), not a
  measurement. The cost of the structural class is concrete: a
  R$ 10,000 mint locks 0.011061 BTC more collateral at Class B
  than it would at Class A.
- **Distributions — not paid (WHITEPAPER.md §5.4), and the
  sharpest case of the rule by a wide margin:** monthly, R$ 1.185
  a share over the trailing 12 months — nine months at R$ 0.100
  and three at R$ 0.095 (April, November and December 2026) — a
  13.57% yield at the 8 December close. The fund has paid every
  month since February 2014: 154 consecutive months. A real
  MXRF11 holder receives that income; a mMXRF11 holder receives
  none of it — R$ 10,000 of mMXRF11 forgoes R$ 1,357.39 a year
  (US$ 237.72 at USD/BRL 5.71), or R$ 113.12 a month, verified in
  `simulate.py` §(h). That is roughly 40% more than mPETR4's
  R$ 966.39 (9.66% yield) and about eight times mAAPL's
  US$ 30.22 in dollar terms — and the income forgone was tax-exempt for a real
  individual holder (Lei 14.754/2023 conditions: 100+ cotistas,
  exchange-traded shares, no holder above 10% — all met with
  1.6 million holders), so the drag is after-tax income, not a
  gross figure. The December distribution alone (R$ 0.095 a
  share, record 30 November, payable 14 December 2026) is
  R$ 108.82 on a R$ 10,000 position. Next ex-date: 1 January
  2027 (December 2026 results, amount not yet announced at the
  8 December review).
- **Oracle-diversity review (Phase 1):** three legs — (1) B3
  official data / COTAHIST close and the B3 closing auction
  (primary, settlement fix); (2) an independent vendor close
  (e.g. Funds Explorer / B3 fund data); (3) the fund's published
  NAV per share (valor patrimonial, monthly informe) as the
  independent check — with the honest limit stated in the
  volatility section: the NAV is a manager computation from
  illiquid valuations, published monthly (the October informe is
  the latest at the 8 December review), so it checks the price
  with a lag and cannot settle a round. No ADR, no second
  listing: this is the first deep dive with no cross-market leg
  at all, and legs (1) and (2) record the same B3 trades, so the
  NAV — lagged and manager-computed — is doing more of the
  independence work here than in any other deep dive, and the
  review records that as a weakness, not a strength.
  Corporate-action source: the fund's monthly informe and B3
  corporate-action data — twelve ex-dates a year, plus
  subscription events (the 12th issuance changed the share count
  by 23.19% and the NAV per share; the oracle tracks the
  corporate-action feed, not just the price). The worst day in
  the window (−4.62% on 3 November) is itself an ex-date: the
  oracle must separate the mechanical ~1.07% (the R$ 0.095
  distribution over the R$ 8.88 prior close) from the real
  ~−3.55% move on the same day — reading the whole day as
  either a crash or a distribution would both be wrong
  (ORACLE_SPEC.md §6).
- **Why mMXRF11 is seventh:** it is the first fund share, the
  first monthly payer, and the first asset whose class the
  volatility band does not decide — so it is also the first live
  test of the structural-classification rule in §5. It completes
  the first seven deep dives and proves the corporate-action
  oracle against twelve ex-dates a year instead of four. With
  mSPY, mAAPL, mPETR4, mVALE3, mMSFT and mQQQ done, seven of
  the first twelve are now deep-dived; mITUB4 is next.

### 6.8 mITUB4 — Itaú Unibanco PN (B3)

- **Scale:** Itaú Unibanco is the largest private bank in Brazil
  and in Latin America — total market capitalisation R$ 471.97
  billion (Finnhub, 8 December 2026; stockanalysis prints
  R$ 454.17 billion — the two disagree by ~4%, so the dive uses
  Finnhub's figure and notes the spread, the same pattern as
  mMSFT), on 11.02 billion shares outstanding (stockanalysis),
  of which the preferred class is 5.40 billion shares × R$ 39.14
  = R$ 211.36 billion. P/E 9.88 (trailing 12 months, Finnhub;
  stockanalysis 9.10), beta 1.20, annual EPS R$ 4.009. The bank's
  loan book is ~R$ 1.5 trillion, and its return on equity was
  24.8% in the first quarter of 2026. Control rests with a holding
  company of the controlling families — the political-risk overlay
  no US launch asset carries, and the reason the October
  election moved this share more than any other deep-dived asset.
  A 3% bonus share issue (103:100) took effect 26 December 2025,
  and the board approved a buyback of up to ~3.74% of the
  free-float preferred shares by August 2027 — the share count
  moves by corporate action, not by trading, and the oracle must
  track it. Third-quarter 2026 results were reported after the
  B3 close on 3 November 2026.
- **Liquidity:** average daily volume ~33.4 million shares over
  the 90-day window (Finnhub daily closes), ~R$ 1.45 billion a
  day in traded value; Finnhub's own average-daily-traded-value
  figure is R$ 1.24 billion (a different window). On 8 December
  itself 32.40 million shares traded (stockanalysis, R$ 1.27
  billion); cotab3 prints 40.24 million shares (R$ 1.57 billion)
  for the same session — the two disagree by ~24%, so the dive
  uses stockanalysis and notes the spread. The R$ 500k/day B3
  listing threshold in §1 is cleared by a factor of ~2,900.
- **Price:** R$ 39.14 close on 8 December 2026 (B3/COTAHIST;
  stockanalysis prints R$ 39.03 for the same session — a
  different last-trade print, not the official close; the dive
  uses the B3 close, the same pattern as mVALE3). R$ 39.79 on
  7 December. 52-week range R$ 37.35 (20 August 2026) –
  R$ 50.85 (6 October 2026, intraday high); the record close is
  R$ 50.47 (9 October 2026). R$ 10,000 of mITUB4 = 255.4931
  shares = US$ 1,751.31 at USD/BRL 5.71; at the Class A target
  of 180% the mint locks 0.066366 BTC — exactly the same BTC as
  mPETR4, mVALE3 and mMXRF11 at Class A, because all four are
  R$ 10,000 at the same USD/BRL; only the share count differs
  (0.077426 BTC at Class B 210%).
- **Volatility — the second above-band print, and the highest
  90-day print in the registry:** 90-day realized volatility
  46.20%, computed from Finnhub daily closes 9 September –
  8 December 2026 (62 closes; base close 8 September R$ 42.43;
  daily log-return standard deviation 2.91% × √252 — the 8
  December close is the B3 official close, the Finnhub series
  ends 7 December). That is above the 40% Class A band in §5
  by 6.2 points — further above than mPETR4's 41.21% and above
  NVDA's 42.16% (29 August 2026), so mITUB4 holds the highest
  90-day print in the registry. The dividend-adjusted figure —
  adding the three monthly JCPs inside the window back to closes
  on or after their ex-dates (R$ 0.01765 gross ex 1 October,
  3 November and 1 December 2026) — is 46.17%, so the breach is
  not a dividend artefact: the adjustment moves the print by
  0.03 points only, the smallest adjustment gap in the registry
  (mMXRF11's is 1.59 points), because the monthly JCP is
  ~0.045% of the price. But the breach rule needs **two**
  consecutive quarterly prints above 40% to reclassify, so
  mITUB4 **stays Class A, on watch** (§8) — the second asset on
  the watch list. The longer windows are inside the band —
  1-year volatility 32.69% (251 Finnhub closes, 26 November
  2025 – 7 December 2026; the 3% bonus shares of 26 December
  2025 are split-adjusted out of the Finnhub series, so the
  print is clean), last-21-session 35.12% — and the 90-day
  window is dominated by one event: the October election
  round-trip. The share rose +10.37% on 5 October (R$ 44.83 →
  49.48, the Monday after the first round) and fell −13.66% on
  26 October (R$ 48.30 → 41.70, the Monday after the second
  round, which Lula won), on 147.1 million shares — about 3.7×
  the 19-session average — the largest single-day fall in the
  registry (mPETR4's worst day is −8.53%). The window's maximum
  drawdown is −23.74% (R$ 50.47 on 9 October to R$ 38.49 on
  3 November), and the 90-day return is −7.75% (R$ 42.43 →
  39.14). The next quarterly review (March 2027) decides: a
  second print above 40% moves mITUB4 to Class B.
- **Distributions — not paid (WHITEPAPER.md §5.4), and the
  headline yield most overstates the run-rate:** monthly JCP
  (juros sobre capital próprio), R$ 0.01765 gross (R$ 0.015 net)
  a share, plus larger semiannual JCPs — and one extraordinary
  dividend. The trailing 12 months total R$ 2.88532 a share:
  R$ 2.11894 extraordinary dividend (ex-date 10 December 2025),
  R$ 0.28783 JCP (ex-date 20 March 2026), R$ 0.29855 JCP
  (ex-date 19 June 2026) and 12 × R$ 0.015 monthly JCP — a
  7.37% yield at the 8 December close. A real ITUB4 holder
  receives that income; a mITUB4 holder receives none of it —
  R$ 10,000 of mITUB4 forgoes R$ 737.18 a year (US$ 129.10 at
  USD/BRL 5.71), or R$ 61.43 a month, verified in `simulate.py`
  §(h). That is the fourth income drag in the registry, below
  mVALE3's R$ 957.76 — but the extraordinary dividend is 73% of
  the total, so the 7.37% yield is not the run-rate: without it
  the trailing total is R$ 0.76638 a share, a 1.96% yield, and
  the drag is R$ 195.80 a year on the same position. The March
  2027 review will show a much smaller drag once the
  extraordinary dividend rolls out of the trailing 12 months —
  the first deep dive whose income-drag ranking is set to fall
  on a known date. The three ex-dates inside the vol window
  (1 October, 3 November, 1 December) are also the proof that
  the monthly JCP barely moves the price: the JCP is ~0.045%
  of the price, so the −0.29%, −0.52% and −3.38% closes on those
  days are essentially real moves — the oracle's ex-date
  adjustment matters twenty times less here than for mMXRF11,
  where the distribution is ~1.07% of the price. Next ex-date:
  4 January 2027 (R$ 0.01818 gross, record 30 December 2026,
  payable 1 February 2027).
- **Oracle-diversity review (Phase 1):** three genuinely
  independent legs — (1) B3 official data / COTAHIST close and
  the B3 closing auction (primary, settlement fix); (2) an
  independent vendor close (e.g. Refinitiv); (3) the NYSE ADR
  as a same-day cross-check in a different market and currency:
  ITUB closed US$ 6.80 on 8 December, and at the 1:1 ratio
  (one ADS = one ITUB4 preferred share, per the 20-F and the
  depositary terms — the simplest ADR ratio in the registry,
  against Petrobras's 2:1) it implies R$ 38.83 at USD/BRL 5.71
  — −0.80% below the B3 close, the second-tightest Brazilian
  ADR check after VALE3's −0.51%. The ADR fell further than the
  B3 share on 26 October (−20.37% to US$ 7.70, against −13.66%
  in reais) because the real fell with the share that day — the
  ADR leg carries the currency move as well as the equity move,
  so the oracle must pin the FX fix (PTAX) and the divergence
  tolerance it accepts, the same requirement as for mPETR4 and
  mVALE3. Corporate-action source: B3 corporate-action data,
  corroborated by the company's CVM filings and its own
  shareholder-remuneration notices — twelve ex-dates a year,
  plus bonus issues and buybacks (the 3% bonus of December 2025
  and the buyback approved February 2026 both move the share
  count the oracle tracks).
- **Why mITUB4 is eighth:** it is the first bank, the first
  asset whose breach is a political event rather than an
  earnings or commodity move, and the second asset on the watch
  list — so it is also the second live test of the breach rule
  in §5, and the first test of whether two Brazilian watch-list
  assets move together at the March 2027 review. It completes
  the first eight deep dives; with mSPY, mAAPL, mPETR4, mVALE3,
  mMSFT, mQQQ and mMXRF11 done, eight of the first twelve are
  now deep-dived; mBOVA11 follows in §6.9.

### 6.9 mBOVA11 — iShares Ibovespa ETF (B3)

- **Scale:** the iShares Ibovespa fund is the largest ETF in
  Brazil — patrimônio líquido R$ 16.31 billion (R$ 16,308.87
  million, 7 December 2026 informe, dadosb3/B3 FNET), on
  98,050,000 cotas, a NAV of R$ 166.33 a share. Market
  capitalisation at the 8 December close: 98,050,000 ×
  R$ 165.10 = R$ 16.19 billion. 124,094 cotistas (7 December
  informe). Managed by BlackRock (iShares) since inception on
  28 November 2008; administrator Banco BNP Paribas Brasil
  (B3 cadastro). Expense ratio 0.13%. The portfolio holds 80
  assets tracking the Ibovespa (total-return, gross); the top
  five positions are 34.67% of the portfolio and the top ten
  51.68% — VALE3 9.09%, ITUB4 8.79%, PETR4 7.53%, PETR3 4.72%,
  AXIA3 4.54% (8 December 2026). The 12-month return by NAV
  is +7.9% to 7 December 2026 (dadosb3); Finnhub's 1-year
  price return is +6.33%.
- **Liquidity:** average daily traded value ~R$ 1.01 billion
  over the 90-day window (Finnhub candles, ~5.59 million
  shares a day); Finnhub's own average-daily-traded-value
  figure is R$ 833.71 million, and the B3's own 6-month
  average is R$ 773,502,638 a day on 50,593 trades a day. On
  8 December itself 9,918,924 shares traded (stockanalysis,
  R$ 1.64 billion). The R$ 500k/day B3 listing threshold in
  §1 is cleared by a factor of ~1,500–2,000 on any of the
  three figures — below mPETR4, mVALE3 and mITUB4 in absolute
  terms, but the deepest index-mirror liquidity in the
  registry.
- **Price:** R$ 165.10 close on 8 December 2026 (B3/COTAHIST;
  dadosb3 and stockanalysis agree; Finnhub's latest-price
  field that session reads R$ 165.88 — a different print, not
  the official close, the same pattern as mVALE3 and mMXRF11;
  the dive uses the B3 close). R$ 166.36 on 7 December.
  52-week range R$ 152.04 (intraday low, 9 December 2025) –
  R$ 207.00 (intraday high, 5 October 2026); on closes,
  R$ 154.18 (5 December 2025) – R$ 205.55 (9 October 2026).
  R$ 10,000 of mBOVA11 = 60.5694 shares = US$ 1,751.31 at
  USD/BRL 5.71; at the Class A target of 180% the mint locks
  0.066366 BTC — exactly the same BTC as every other Brazilian
  deep dive at Class A, because all of them are R$ 10,000 at
  the same USD/BRL; only the share count differs (0.077426
  BTC at Class B 210%).
- **Volatility — the third above-band print:** 90-day realized
  volatility 41.04%, computed from Finnhub daily closes
  9 September – 8 December 2026 (62 closes; base close
  8 September R$ 184.79; daily log-return standard deviation
  2.59% × √252 — the 8 December close is the B3 official
  close, the Finnhub series ends 7 December, as with
  mITUB4). That is above the 40% Class A band in §5 by 1.04
  points — a hair below mPETR4's 41.21% — and the Finnhub-only
  figure through 7 December is 41.37%, so the breach survives
  either source convention. There is no distribution
  adjustment to rule out: BOVA11 distributes nothing, so the
  raw print IS the adjusted print and the adjustment gap is
  0.00 — the opposite end of the registry from mMXRF11, whose
  gap is 1.59 points. But the breach rule needs **two**
  consecutive quarterly prints above 40% to reclassify, so
  mBOVA11 **stays Class A, on watch** (§8) — the third asset
  on the watch list. The longer windows are inside the band —
  1-year volatility 26.74% (251 Finnhub closes, 26 November
  2025 – 7 December 2026), last-21-session 28.62% — and the
  90-day window is dominated by one event: the October
  election round-trip. The share rose +7.55% on 5 October
  (R$ 190.00 → 204.35, the Monday after the first round) and
  fell −14.51% on 26 October (R$ 201.69 → 172.42, the Monday
  after the second round) — the largest single-day fall in the
  registry, larger than mITUB4's −13.66% the same day, and
  both dates match mITUB4's best and worst days: the index
  fell with its largest bank holding. The window's maximum
  drawdown is −21.44% (R$ 205.55 on 9 October to R$ 161.49 on
  24 November), and the 90-day return is −10.66% (R$ 184.79 →
  165.10). The next quarterly review (March 2027) decides: a
  second print above 40% moves mBOVA11 to Class B — and with
  three Brazilian assets now on watch, March 2027 is the
  first review where the breach rule could move more than one
  asset at once.
- **Distributions — none (WHITEPAPER.md §5.4 is vacuous
  here), the first zero-drag asset in the registry:** the
  fund reinvests the dividends its 80 holdings pay — it
  tracks the total-return Ibovespa — so the trailing
  12 months total R$ 0.00 a share, a 0.00% yield at the
  8 December close. A real BOVA11 holder receives no
  distribution; a mBOVA11 holder forgoes R$ 0.00 a year on a
  R$ 10,000 position, verified in `simulate.py` §(h). That is
  the first deep dive where the price-only rule costs the
  mirror holder nothing on income — against R$ 1,357.39 for
  mMXRF11, R$ 966.39 for mPETR4 and US$ 30.22 for mAAPL. The
  only income-side difference runs the other way: the real
  holder pays the 0.13% expense ratio through the NAV
  (~R$ 13.00 a year on R$ 10,000), and the mirror holder pays
  none of it. There is also no ex-date for the oracle to
  track — the corporate-action feed has nothing to adjust for
  mBOVA11, so the price series needs no distribution
  adjustment at all, ever. **Price-only, stated explicitly:**
  the mirror holder has no vote at fund assemblies, no
  redemption right against the fund and no claim on any of
  the 80 stocks — the mirror is a number that tracks the
  ex-distribution price, and here the ex-distribution price
  is the whole price, because nothing is ever distributed.
- **Oracle-diversity review (Phase 1):** three genuinely
  independent legs — (1) B3 official data / COTAHIST close
  and the B3 closing auction (primary, settlement fix);
  (2) an independent vendor close (e.g. BlackRock iShares /
  B3 fund data); (3) the Ibovespa index itself, plus the
  fund's published NAV per share, as the independent check:
  the index closed 167,726 on 8 December, so BOVA11 at
  R$ 165.10 is 0.98434 × IBOV/1000, and the NAV was
  R$ 166.3322 on 7 December against a R$ 166.36 close, a
  +0.02% premium — the price tracks the NAV to two hundredths
  of a percent. The NAV here is a market computation from 80
  traded holdings, like the SPY/QQQ NAVs, not a
  manager computation from illiquid valuations like the
  MXRF11 NAV — so the third leg is genuinely independent.
  No ADR, no second listing: this is the first B3 ETF dive
  whose cross-check leg is the index itself rather than an
  ADR, and the overlap is the extra check — the top three
  holdings are VALE3 (9.09%), ITUB4 (8.79%) and PETR4
  (7.53%), all three already deep-dived in §6.3, §6.4 and
  §6.8, so a bad BOVA11 print shows up against its three
  largest constituents, and a bad print on any of the three
  shows up against the index mirror, the same overlap as
  mQQQ. Corporate-action source: B3 corporate-action data
  and the fund's documents — with nothing to adjust, the
  feed is a standing confirmation, not a monthly task.
- **Why mBOVA11 is ninth:** it is the first Brazilian index
  mirror, the first ETF whose income drag is zero, and the
  third asset on the watch list — so it is also the third live
  test of the breach rule in §5, and the first review where
  the rule could move three assets at once. It completes the
  first nine deep dives and proves the index leg of the
  oracle against the index itself instead of an ADR. With
  mSPY, mAAPL, mPETR4, mVALE3, mMSFT, mQQQ, mMXRF11 and
  mITUB4 done, nine of the first twelve are now deep-dived;
  mXAU and mEWZ remain (mNVDA has a §7 reclassification
  record but no full §6 dive yet).

### 6.10 mXAU — Gold, spot (LBMA / OTC)

- **Scale:** the above-ground stock is ~224,200 tonnes
  (World Gold Council, end September 2026): jewellery 98,700 t
  (44%), bars and coins 48,100 t (21%), central banks 39,300 t
  (18%), ETFs 4,300 t, OTC holdings 10,000 t, other uses 23,800 t.
  At the 8 December close that stock is worth ~US$ 27.09 trillion
  — the largest single-commodity stock on Earth, and one with no
  issuer, no shares and no float to corner. A year's reported
  supply (5,226.5 tonnes, October 2025 – September 2026: 3,929.7 t
  newly mined + 1,374.2 t recycled, less 77.4 t as miners closed
  out hedges) is 2.33% of the stock: gold is a stock market, not a
  flow market. Known reserves below ground are ~61,000 tonnes
  (WGC) / ~66,000 tonnes (US Geological Survey). London vaults
  held 9,821 tonnes at the end of September 2026, ~US$ 1.3
  trillion at the third-quarter average PM price. The demand
  anchor is official: central banks bought a net 675 tonnes in
  January–September 2026 (+6% year on year), 321 tonnes in the
  third quarter alone (+42%, ~30% of the quarter's newly mined
  output); the People's Bank of China had bought for 24
  consecutive months to October 2026 (reserves 2,435 tonnes,
  ~8.1% of its foreign-exchange reserves), and in the WGC's
  June 2026 survey 89% of reserve managers expected global
  official gold holdings to rise over the next 12 months. Gold
  is ~27% of global official reserves at the end of 2025 — the
  second-largest reserve asset after the dollar, ahead of the
  euro (~16%). Total demand in Q3 2026 was 1,369 tonnes, with
  the LBMA PM price averaging US$ 4,262 an ounce.
- **Liquidity:** LBMA net clearing, October 2026 — 17.2 million
  ounces a day, US$ 70.5 billion a day, 6,161 transfers, ~2,455
  ounces per transfer (LBMA's own figures, published
  1 December 2026). Gross LBMA trading in Q3 2026 ran 44.9
  million ounces a day, ~US$ 191 billion a day; the WGC puts
  all-venue daily gold trading at ~US$ 361 billion in 2025.
  The US$ 1M/day listing threshold in §1 is cleared by a factor
  of ~70,000 on clearing alone, ~190,000 on gross trading — the
  deepest liquidity in the registry by orders of magnitude, and
  the only asset whose daily turnover is measured in hundreds of
  billions. Clearing and trading are different series and must
  not be confused: clearing is the net transfers settled between
  the four clearing banks (LPMCL), trading is the gross volume
  reported by all LBMA members — about 2.8–2.9× clearing.
- **Price:** US$ 3,758.90 a troy ounce, close on 8 December 2026
  (Finnhub OANDA XAU/USD; goldprice.com agrees; other feeds
  print US$ 3,759.08–3,759.37 for the same session — different
  last trades, not the official close, the same pattern as
  mVALE3 and mMXRF11; the dive uses the Finnhub close).
  US$ 3,781.08 on 7 December, −0.59% on the day. 52-week range
  on closes US$ 3,538.19 (20 November 2026) – US$ 5,418.55
  (late January 2026); intraday extremes run wider —
  US$ 3,426.81 (late November) to US$ 5,602.23 (late January).
  US$ 10,000 of mXAU = 2.6604 troy ounces; at the Class A target
  of 180% the mint locks 0.378947 BTC — the same BTC as mSPY,
  mAAPL, mMSFT and mQQQ, because collateral depends on the
  dollar value minted, not on the unit price.
- **Volatility — Class A confirmed, no watch entry:** 90-day
  realized volatility 24.69%, computed from Finnhub daily closes
  9 September – 8 December 2026 (65 closes; base close
  8 September US$ 4,355.71; daily log-return standard deviation
  1.56% × √252). That is inside the 40% Class A band in §5 with
  ~15 points of headroom, and the longer windows agree — 1-year
  realized volatility 29.06% (252 closes), last-21-session
  28.28%. Gold pays nothing, so there is no distribution
  adjustment to rule out: the raw print IS the adjusted print
  and the adjustment gap is 0.00, the same as mBOVA11 and the
  opposite end of the registry from mMXRF11, whose gap is 1.59
  points. Two numbers deserve a second look. First, the 90-day
  print (24.69%) is essentially identical to mAAPL's (24.65%):
  over this window the "safe haven" was exactly as volatile as
  Apple. Second, the window holds 65 sessions, not 62 like the
  equity windows: spot gold trades through US market holidays —
  it printed US$ 3,566.30 on Thanksgiving, 26 November — so the
  window is three sessions longer, and the quarterly review
  must count gold sessions, not equity sessions. The window
  itself is a −13.70% slide (US$ 4,355.71 → 3,758.90), maximum
  drawdown −19.63% (US$ 4,402.12 on 9 September to US$ 3,538.19
  on 20 November), worst single day −3.97% (28 September,
  US$ 4,284.97 → 4,114.99) and best +3.31% (4 November,
  US$ 3,930.33 → 4,060.36) — the second-mildest worst day in the
  registry, after mMSFT's −3.67%. And the slide is the tail of a
  bigger fall: from the 52-week intraday high (US$ 5,602.23) to
  the 8 December close gold is down −32.90%, while printing
  "only" 29.06% 1-year volatility. The band measures wiggle, not
  direction: a −33% fall spread over eleven months reads as calm
  by the band's definition — a grind, not a gap, like mVALE3's
  −25.84% slide at 31.39% vol. The next quarterly review
  (March 2027) is a formality unless the November pattern
  repeats.
- **Distributions — none (WHITEPAPER.md §5.4 is vacuous
  here), the second zero-drag asset in the registry:** gold pays
  no yield, no dividend, no coupon — US$ 0.00 a year forgone on
  a US$ 10,000 position, verified in `simulate.py` §(h). That is
  the second deep dive where the price-only rule costs the
  mirror holder nothing on income, after mBOVA11 — and the
  cleaner case, because there is not even a fund reinvesting
  income: the metal simply pays nothing. The carry runs the
  other way: a GLD holder pays the 0.40% sponsor fee (~US$ 40.00
  a year on US$ 10,000; GLD held 1,029.87 tonnes on 2 December
  2026, ~US$ 123.9 billion in net assets on 4 December, 0.0916
  ounces a share, custodians JPMorgan and HSBC, inception
  November 2004) and a physical holder pays vaulting and
  insurance, and the mirror holder pays neither. Global gold ETF
  holdings reached a record 4,275 tonnes at the end of October
  2026 (WGC), even as the price fell — the holders kept the
  metal and paid the fee anyway. There is also no ex-date for the
  oracle to track and no corporate-action feed to maintain: the
  price series needs no distribution adjustment at all, ever.
  **Price-only, stated explicitly:** the mirror holder has no
  bars in a vault, no claim on any custodian's stock and no
  delivery right — the mirror is a number that tracks the spot
  price, and here the spot price is the whole price, because
  nothing is ever paid on it.
- **Oracle-diversity review (Phase 1):** three genuinely
  independent legs — (1) the LBMA Gold Price (primary,
  settlement fix): a twice-daily electronic auction at 10:30
  and 15:00 London time, run by ICE Benchmark Administration,
  an FCA-regulated benchmark, physically settled, in continuous
  operation since September 1919 as the London fix — the most
  audited price in commodities; (2) COMEX gold futures (CME),
  the most liquid gold derivatives market, settlement 13:30 New
  York, plus OTC spot feeds; (3) the Shanghai Gold Exchange
  premium as the cross-market check: onshore Shanghai gold
  (SGE/SHFE) was US$ 3,792 on 8 December against a London PM
  benchmark of US$ 3,787 (rounded), a +0.1% premium — and the
  GLD net asset value per share as a holdings-based check, a
  trust whose bars are allocated, audited and listed by
  custodian. The honest limit is stated plainly: legs (1) and
  (2) are the same global spot price discovered in two venues,
  so the independence is weaker than the SPY/QQQ NAV legs —
  but the fix's auction mechanism (aggregated bids and offers
  rebalanced roughly every 30 seconds until the imbalance falls
  within a defined tolerance) is a genuinely separate computation
  from continuous spot, not a second front-end for the same
  feed, and Shanghai is a separate market under capital controls,
  so its premium is a real independent signal (it has ranged
  −0.5% to +1.5% over the 139-trading-day series to 8 December).
  The fix-vs-close point is a design requirement, not a footnote:
  the LBMA PM fix (US$ 3,782.95) and the New York close
  (US$ 3,758.90) are US$ 24.05 apart on the same day (+0.64%) —
  for equities the fix IS the close, for gold the fix and the
  close differ by construction, because the auction prints at
  15:00 London, hours before New York closes. The oracle settles
  on the fix, not the close, and the TWAP window must be stated
  against the fix's clock, not the close's. Spot gold also trades
  ~23 hours a day, Sunday 22:00 UTC to Friday 21:00 UTC, so the
  "close" itself is a convention: the dive uses the Finnhub/OANDA
  New York close, and the oracle must pin which close it means.
  Corporate-action source: none — gold has no issuer, no
  ex-dates, no splits, no distributions, so the corporate-action
  rule (ORACLE_SPEC.md §6) is vacuous for mXAU, with not even a
  fund to track, unlike mBOVA11.
- **Why mXAU is tenth:** it is the first commodity, the first
  asset with no issuer, no shares, no income and no corporate
  actions, and the only Class A asset whose price is set by an
  auction benchmark rather than an exchange close — so it is
  also the first live test of the fix-vs-close rule: the oracle
  must settle on a price that prints hours before the market
  closes. It completes the first ten deep dives and proves the
  commodity leg of the oracle against the most audited price in
  commodities. With mSPY, mAAPL, mPETR4, mVALE3, mMSFT, mQQQ,
  mMXRF11, mITUB4 and mBOVA11 done, ten of the first twelve are
  now deep-dived; mEWZ remains (mNVDA has a §7 reclassification
  record but no full §6 dive yet).

### 6.11 What the deep dives changed

- The Class A band is now defined (§5) instead of referenced.
- mSPY and mAAPL are confirmed Class A with measured volatilities
  (15.2% and 24.65%) and named, genuinely independent oracle legs.
- mNVDA is reclassified to Class B (§7) — the first asset the band
  has ever moved.
- mPETR4 is the first asset whose 90-day realized volatility prints
  above the Class A band (41.21%, dividend-adjusted 40.48%) — and
  the first test of the breach rule: one print is not enough, so it
  stays Class A on watch (§8), with the March 2027 quarterly review
  deciding. The breach rule itself is now implemented as
  `review_class()` in `simulate.py`, verified by tests.
- mPETR4 is also the sharpest income-drag case: R$ 966.39 a year
  forgone on a R$ 10,000 position (9.66% yield), and its
  8 December ex-date (R$ 1.2104/share) is the live example of the
  corporate-action oracle rule in ORACLE_SPEC.md §6.
- mVALE3 is the first Phase 2 asset deep-dived and the first
  Brazilian deep dive that confirms Class A outright — 90-day
  realized volatility 31.39%, 1-year 30.17%, no watch entry, no
  breach-rule machinery needed — even though the window is a
  −25.84% slide with a −30.23% drawdown: a grind, not a gap.
- mVALE3's ADR ratio is 1:1, not Petrobras's 2:1, and its ADR
  cross-check is tighter (−0.51% vs +2.62%): the oracle must pin
  the ADR ratio per asset, not assume one convention for all
  Brazilian ADRs.
- mVALE3 is the second-sharpest income drag: R$ 957.76 a year
  forgone on a R$ 10,000 position (9.58% yield). The two Brazilian
  mirrors now bracket the ranking at ~9.6% a year, against ~1.05%
  for mSPY and ~0.31% for mAAPL.
- mMSFT is the second US single name that confirms Class A
  outright — 90-day realized volatility 30.12% (dividend-adjusted
  30.05%), 1-year 34.10% — with no watch entry. Its US$ 0.98
  ex-dividend of 19 November 2026 falls inside the vol window,
  so the print is dividend-adjusted here; the adjustment moves it
  by 0.07 points only. Its income drag is US$ 77.80 a year on
  US$ 10,000 (0.78% yield), the third-smallest in the registry.
- mQQQ is the second ETF and the sixth deep dive — 90-day realized
  volatility 32.00% (dividend-adjusted 32.00%), 1-year 23.75% —
  Class A confirmed with no watch entry, but the last-21-session
  print, 41.92%, is above the band on the short window only: the
  November selloff is still inside that window, so the March 2027
  quarterly review is a real test. Its income drag is US$ 47.56 a
  year on US$ 10,000 (0.48% yield), the second-smallest in the
  registry. Its top three holdings — NVDA (~8.5%), AAPL (~7.4%),
  MSFT (~6.0%) — are the three single names already deep-dived,
  so its NAV cross-checks against them.
- mMXRF11 is the seventh deep dive and the first asset whose class
  the band does not decide — 90-day realized volatility 21.38%
  (distribution-adjusted 19.79%), 1-year 13.23% — inside the band
  on every window, yet Class B on structural grounds (§5, new):
  fund-share NAV opacity, credit concentration, monthly
  distribution mechanics, no cross-market oracle leg. The
  structural class costs 0.011061 BTC more collateral per
  R$ 10,000 minted than Class A would.
- mMXRF11 is also the sharpest income-drag case in the registry by
  a wide margin: R$ 1,357.39 a year forgone on a R$ 10,000 position
  (13.57% yield, monthly since February 2014), against 9.66% for
  mPETR4 and 0.31% for mAAPL — and the income forgone was
  tax-exempt for a real individual holder, so the drag is
  after-tax income. Its raw vol print overstates risk by 1.59
  points against the distribution-adjusted print, the largest
  adjustment gap in the registry, and its worst day (−4.62% on
  3 November) is itself an ex-date — the oracle must split the
  mechanical ~1.07% from the real ~−3.55% on the same day.
- mITUB4 is the eighth deep dive and the second asset whose
  90-day realized volatility prints above the Class A band
  (46.20%, dividend-adjusted 46.17%) — the highest 90-day print
  in the registry, above NVDA's 42.16% — so it joins mPETR4 on
  the watch list (§8). The breach is a political event, not a
  distribution: the October election round-trip (+10.37% on
  5 October, −13.66% on 26 October) drives the print, and the
  monthly JCP is ~0.045% of the price, so the dividend
  adjustment moves it by 0.03 points only — the smallest
  adjustment gap in the registry.
- mITUB4 is the fourth income-drag case in reais: R$ 737.18 a
  year forgone on a R$ 10,000 position (7.37% yield) — but the
  yield is dominated by a one-off extraordinary dividend
  (R$ 2.11894 of the R$ 2.88532 trailing total), so the run-rate
  yield is ~1.96% and the March 2027 review will show a much
  smaller drag. Its ADR ratio is 1:1, the simplest in the
  registry, and its ADR cross-check is the second-tightest
  Brazilian one (−0.80%, after VALE3's −0.51%).
- mBOVA11 is the ninth deep dive and the third asset whose
  90-day realized volatility prints above the Class A band
  (41.04%, Finnhub-only 41.37%) — a hair below mPETR4's
  41.21% — so it joins mPETR4 and mITUB4 on the watch list
  (§8). The breach is the same October election round-trip
  that drives mITUB4's print, and its worst day (−14.51% on
  26 October) is the largest single-day fall in the registry.
  There is no distribution adjustment to rule out: BOVA11
  distributes nothing, so the raw print IS the adjusted print.
- mBOVA11 is also the first zero-drag asset in the registry:
  R$ 0.00 a year forgone on a R$ 10,000 position (0.00%
  yield), because the fund reinvests its holdings' dividends
  — the price-only rule costs the mirror holder nothing on
  income, against R$ 1,357.39 for mMXRF11. Its cross-check leg
  is the Ibovespa itself (0.98434 × IBOV/1000 on 8 December)
  plus a NAV that tracks the close to +0.02%, and its top
  three holdings — VALE3, ITUB4, PETR4 — are all already
  deep-dived, the same overlap as mQQQ.
- mXAU is the tenth deep dive and the first commodity — 90-day
  realized volatility 24.69% (1-year 29.06%, last-21-session
  28.28%), Class A confirmed with no watch entry, even though
  the window is a −13.70% slide with a −19.63% drawdown and gold
  is down −32.90% from its 52-week intraday high: a grind, not a
  gap, like mVALE3. Its 90-day print is essentially identical to
  mAAPL's (24.65%) — the "safe haven" was exactly as volatile as
  Apple. The window holds 65 sessions, not 62, because spot gold
  trades through US market holidays.
- mXAU is also the second zero-drag asset in the registry:
  US$ 0.00 a year forgone on a US$ 10,000 position (0.00%
  yield), because gold pays nothing — and the carry runs the
  other way, since a GLD holder pays the 0.40% sponsor fee
  (~US$ 40.00 a year) and the mirror holder pays none of it.
  Its settlement fix is the LBMA PM auction (US$ 3,782.95),
  which prints hours before the New York close (US$ 3,758.90)
  — US$ 24.05 apart on the same day — so the oracle settles on
  a price that is not the close, the first fix-vs-close case in
  the registry. Its cross-check leg is the Shanghai premium
  (+0.1% on 8 December) plus the GLD NAV, and there is no
  corporate-action feed at all: the rule in ORACLE_SPEC.md §6 is
  vacuous for mXAU.
- All six of the first six Phase 2 assets are now deep-dived, and
  mMXRF11, mITUB4, mBOVA11 and mXAU with them — ten of the first twelve;
  mEWZ remains (mNVDA has a §7 reclassification record but
  no full §6 dive yet).
- The illustrative prices in `simulate.py` (SPY US$ 680, AAPL
  US$ 270) are now stale against the live 8 December closes
  (US$ 724.36 and US$ 354.05), and the illustrative PETR4
  R$ 38.50 is stale against the live R$ 40.59. They are kept as
  dated illustrative constants for sections (a)–(f); section (g)
  uses the live closes, with USD/BRL 5.71 for the PETR4 leg
  (the illustrative 5.68 is the dated design rate).
  Re-basing the whole simulation to live prices is a separate change,
  not done silently here.

## 7. Reclassification log

| Date | Asset | From → To | Evidence |
|---|---|---|---|
| 2026-12-08 | mNVDA | A (180% / 150%) → B (210% / 170%) | 90-day realized vol 42.16% (29 Aug 2026, FolioCenter) and ~42% again Oct–Nov 2026 (Wealth Awesome) — two consecutive quarterly reviews above the 40% band; 1-year vol 53.3%, max drawdown −47.5% (6 Oct – 20 Nov 2026, Gale Finance); 52-week high US$ 243.37 (6 Oct) to low US$ 124.50 (20 Nov) is a −48.84% peak-to-trough fall; −27.32% in one month to 7 Dec 2026. One mid-October print of ~37% (CoinDesk, 22 Oct) sits below the band — noted, but the quarterly review prints, not a single daily print, decide the class. A move back to A needs two consecutive quarterly prints at or below 40%. |

## 8. Watch list

Assets with one quarterly 90-day volatility print above the Class A
band — not reclassified (the breach rule in §5 needs two
consecutive prints), but one more print above the band moves them.
A watch entry is cleared by a quarterly print at or below 40%.

| Since | Asset | Class now | Evidence |
|---|---|---|---|
| 2026-12-08 | mPETR4 | A (180% / 150%), on watch | 90-day realized vol 41.21% (Finnhub daily closes 9 Sep – 8 Dec 2026, 62 sessions); dividend-adjusted 40.48% — still above the band, so the breach is not a dividend artefact; 1-year vol 32.68% inside the band; the window is dominated by the Oct–Nov crash (−32.05% max drawdown). Next quarterly review March 2027: a second print above 40% reclassifies mPETR4 to Class B (210% / 170%), which would raise the collateral on a R$ 10,000 mint from 0.066366 BTC to 0.077426 BTC. See §6.3. |
| 2026-12-09 | mITUB4 | A (180% / 150%), on watch | 90-day realized vol 46.20% (Finnhub daily closes 9 Sep – 8 Dec 2026, 62 closes; base close 8 Sep R$ 42.43); dividend-adjusted 46.17% — still above the band, so the breach is not a dividend artefact; 1-year vol 32.69% inside the band; the window is dominated by the October election round-trip (−23.74% max drawdown, worst day −13.66% on 26 Oct). Next quarterly review March 2027: a second print above 40% reclassifies mITUB4 to Class B (210% / 170%), which would raise the collateral on a R$ 10,000 mint from 0.066366 BTC to 0.077426 BTC. See §6.8. |
| 2026-12-09 | mBOVA11 | A (180% / 150%), on watch | 90-day realized vol 41.04% (Finnhub daily closes 9 Sep – 8 Dec 2026, 62 closes; base close 8 Sep R$ 184.79); Finnhub-only 41.37% through 7 Dec — still above the band, so the breach survives either source convention; there is no distribution adjustment, because BOVA11 distributes nothing (the raw print IS the adjusted print); 1-year vol 26.74% inside the band; the window is dominated by the October election round-trip (−21.44% max drawdown, worst day −14.51% on 26 Oct, the largest single-day fall in the registry). Next quarterly review March 2027: a second print above 40% reclassifies mBOVA11 to Class B (210% / 170%), which would raise the collateral on a R$ 10,000 mint from 0.066366 BTC to 0.077426 BTC. See §6.9. |
