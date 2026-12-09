# Satoshi Mirror Exchange — Oracle Specification (v0.1)

Design only. No oracle is deployed, no mainnet, no audit yet.

## 1. The oracle set

- **11 independent operators**, different organizations,
  infrastructure, and jurisdictions. Operator identities, public keys
  and data feeds are public.
- **7-of-11 threshold** (FROST-style threshold Schnorr) for any price
  to be accepted. Satoshi Dollar and Satoshi Forex DEX use 5-of-7;
  Mirror raises both numbers because the asset surface is far larger
  and a single corrupted feed can drain a whole asset class.
- **Rotation:** operators are reviewed annually; an operator that
  misses more than 5% of rounds in a quarter, or that signs a price
  more than 1% from the median twice in a quarter, is removed.
- **Key exchange:** ML-KEM-1024 (NIST FIPS 203) between operators.
  Oracle signatures on price reports are hybrid: Schnorr + ML-DSA-65
  (see QUANTUM_WRAP_SPEC.md).

## 2. Price sources

- **At least 2 independent price sources per asset.** "Independent"
  means genuinely independent: not two front-ends for the same feed.
  The oracle-diversity review at listing checks this, and re-checks
  it annually.
- **A source more than 1% from the median is discarded** for that
  round. If fewer than 2 sources remain, the round is skipped and the
  last good TWAP is used, with the circuit breaker (§5) watching.
- **BTC/USD** (the collateral leg of every price): median of Binance,
  Coinbase, Kraken, Bitstamp spot. Strongest diversity requirement —
  a corrupted BTC/USD feed corrupts every asset at once.

## 3. TWAPs

| Use | TWAP | Why |
|---|---|---|
| Mint / redeem / liquidation, liquid assets | 1 minute | Fast enough to track, slow enough to resist a single print |
| Mint / redeem / liquidation, illiquid assets and B3 after-hours | 5 minutes | The underlying market is closed or thin; the last print is stale |
| AMM re-centring | 5 minutes | A pool cannot be dragged by a single print |
| Settlement / corporate actions | Settlement fix (§4), not a TWAP | A fix is unambiguous and auditable |

## 4. Settlement fixes, per asset class

| Asset class | Settlement fix |
|---|---|
| Brazilian stocks / FIIs / ETFs (B3) | B3 closing auction (call de fechamento) |
| US stocks / ETFs (NYSE, Nasdaq) | Official closing price (NYSE/Nasdaq close) |
| Gold | LBMA PM fix |
| CRI / CRA basket (Phase 2) | ANBIMA / B3 reference data for the underlying receivables |
| Indices | Official index close from the index provider |
| Bonds | End-of-day evaluated pricing from two independent vendors |

Rule (borrowed from Satoshi Forex DEX): **the fix fixes the amount
owed; a live quote moves the money.** A settlement written against a
fix is unambiguous; execution between fixes uses the live TWAP.

## 5. Circuit breaker

Minting and trading for an asset halt automatically if any of these
holds:

- Its price moves **more than 10% in 5 minutes** without
  corroboration from a second independent source.
- Oracle disagreement exceeds **1%** (spread between the highest and
  lowest accepted oracle reports).
- A settlement fix is missing or delayed beyond its publication window.

**Redemption never halts for a circuit breaker alone:** a holder can
always exit at the last good TWAP, minus the redeem fee. Halting mint
while keeping redeem open protects holders without trapping them.

A halt is lifted automatically when two consecutive clean rounds pass
(disagreement back under 1%, second source corroborating), or by a
7-of-11 oracle vote if the halt lasts more than 1 hour.

## 6. Corporate-action oracle

Corporate actions (splits, ex-dates, FII distributions, CRI
amortisation) are reported by the same oracle set, from the public
corporate-action source declared at listing (see ASSET_REGISTRY.md).
A corporate-action report needs the same 7-of-11 threshold. A split
that is not corroborated by the declared source is not applied.
Ex-dates and distribution amounts are reported for transparency —
so the price drop on an ex-date is read as a distribution, not as a
crash — but they are not paid: the mirror is price-only
(WHITEPAPER.md §5.4). Nothing is credited in qBTC on a payment
date. Live example: on 8 December 2026 PETR4 went ex-dividend
(R$ 1.2104 a share, 2.87% of the prior close) and closed −3.77%,
with Brent crude up that day — most of the "crash" was the
distribution leaving the price (ASSET_REGISTRY.md §6.3).

## 7. Failure modes

- **One operator compromised:** 7-of-11 tolerates 4 malicious or
  failed operators. A single bad price is discarded by the 1%
  outlier rule.
- **One price source dies:** the second source carries the round;
  the asset enters a delisting review if a second source is not
  restored within 30 days.
- **All sources for an asset die:** minting halts, redemption
  continues at the last good TWAP, delisting review opens.
- **BTC/USD feed corrupted:** the whole system halts minting (the
  collateral leg is common to every asset). This is the core residual
  risk, stated in WHITEPAPER.md §12 — which is why BTC/USD gets the
  strongest diversity requirement.
