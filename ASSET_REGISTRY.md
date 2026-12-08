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
| 7 | mNVDA | Nvidia Corp. | Nasdaq | A | 180% / 150% | Nasdaq official data; consolidated tape | Nasdaq official close |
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
- **mMXRF11 is the FII proof:** FIIs (*Fundos de Investimento
  Imobiliário*, Brazilian listed real-estate funds) pay monthly
  distributions, so mMXRF11 is also the first live test of the
  corporate-action mirroring in WHITEPAPER.md §5.4.
- **mNVDA in Class A, with a watch flag:** NVDA is a large-cap liquid
  name, so it qualifies for A on liquidity — but its single-name
  volatility is the highest of the twelve. If its 90-day realized
  volatility exceeds the Class A band for two consecutive reviews, it
  moves to Class B. The class is a function of measured risk, not a
  permanent label.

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
- Corporate actions already accrued are still credited in qBTC.
