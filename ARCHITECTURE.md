# Satoshi Mirror Exchange — Architecture (v0.1)

Design only. No code is deployed, no mainnet, no audit yet.

## Overview

```
User wallet (BTC L1 + Mirror Chain wallet)
   |
   | locks BTC in Taproot MuSig2 vault (Bitcoin L1)
   v
L1 Vaults — one vault family per mASSET
  - Minter locks qBTC-equivalent BTC worth CR x V (CR by class)
  - Oracle set signs asset price (TWAP) + BTC/USD
  - Payout / liquidation is deterministic from CR, prices, class
   |
   | ZK proof of lock (hash-based STARK/FRI only — pairing-based
   Groth16/BN254 falls to Shor; proof only, no custody)
   v
Mirror Chain — Bitcoin-anchored ZK rollup
  - 2-second blocks, batch settlement to L1 every 10 min, fees < US$ 0.01
  - qBTC mint / burn engine (1:1 against L1 locks)
  - mASSET mint / redeem / liquidation engine (immutable, per asset)
  - Per-asset insurance fund accounting (target 5% of supply)
  - AMM pools: mASSET/qBTC, oracle-re-centred concentrated liquidity
   |
   v
mASSET tokens (on the Mirror Chain)
  mPETR4, mVALE3, mITUB4, mMXRF11, mBOVA11, mAAPL, mNVDA, mMSFT,
  mSPY, mQQQ, mXAU, mEWZ, ...
  Bridgeable only by burning on the rollup and proving it on L1.
  The rollup never holds user BTC.
```

## Components

### 1. L1 vault (per mASSET)

- Taproot MuSig2 lock. Minter locks BTC worth `CR x V` at the TWAP
  at mint (1-minute for liquid, 5-minute for illiquid / B3
  after-hours). See WHITEPAPER.md §3 for the tiers.
- Liquidation: when CR reaches the class line, any keeper may
  partially close the position to restore CR to target; keeper bonus
  1.00% of liquidated notional.
- One vault family per asset. Vaults are independent: a crash in
  mNVDA does not touch a mPETR4 vault.
- Fresh Taproot address per lock; one compromised key compromises one
  vault, not all of them (blast-radius control, not hiding — a Taproot
  vault's aggregate key is public from lock time; see the L1 backing
  gap, QUANTUM_WRAP_SPEC.md §5.1).

### 2. qBTC wrap

- BTC locked on L1 -> qBTC minted 1:1 on the Mirror Chain against a
  ZK proof of the lock. Burn qBTC -> release the same BTC from L1.
- Mint/burn authorisations are hybrid-signed: Schnorr + ML-DSA-65
  (NIST FIPS 204). Key exchange via ML-KEM-1024 (FIPS 203).
  Long-term vault keys are SPHINCS+ (FIPS 205).
- Full spec: [QUANTUM_WRAP_SPEC.md](QUANTUM_WRAP_SPEC.md).

### 3. Oracle

- 11 independent operators, 7-of-11 FROST threshold. At least 2
  independent price sources per asset; 1% outlier rejection.
- TWAPs: 1 minute (liquid), 5 minutes (illiquid / B3 after-hours).
  Settlement uses the fix per asset class (B3 closing auction,
  NYSE/Nasdaq official close, LBMA PM fix, ANBIMA/B3 data).
- Circuit breaker: halt mint/trade if price moves >10% in 5 min
  without a second source, or oracle disagreement >1%.
- Full spec: [ORACLE_SPEC.md](ORACLE_SPEC.md).

### 4. Rollup engine (immutable)

- `mint(V, asset)`: verify L1 lock proof -> mint `V` mASSET minus
  0.10% fee. Requires CR >= class target.
- `redeem(V, asset)`: burn mASSET -> pay `V` worth of qBTC at TWAP
  minus 0.10% fee. Redemption never pauses except the short automatic
  circuit breaker after an extreme oracle move.
- `topUp / partialClose`: add collateral or close part of a position
  at any time.
- `liquidate(position)`: keeper closes enough to restore CR to
  target; 1.00% bonus.
- `forceExit`: if the sequencer censors a user, submit a forced-exit
  transaction on L1 with a proof of ownership. Exit window: 7 days.
- No admin key, no upgrade proxy, no pause controlled by a company.
  Parameters are fixed at deployment; supply caps are in immutable
  code per phase, per asset.

### 5. DEX

**a) Mint/redeem router (backstop, always available).**
Burn mASSET -> qBTC at the TWAP, or lock qBTC -> mint mASSET. Fee
0.10% each way. No pool needed, so it works for any listed asset,
including one with no pool. It is also the arbitrage bound: a pool
quoting worse than this rate (after fees) gets arbitraged.

**b) AMM pools (fast path).**
Concentrated-liquidity mASSET/qBTC pools, centred on the oracle
price, re-centred automatically as the 5-minute TWAP moves. Fee
0.05%. One rollup transaction, atomic. Liquidity providers earn the
fee; their risk is the peg risk of the synthetic, bounded by the
mint/redeem backstop.

The router picks the cheapest path for the requested size and shows
the quote and the path before confirming; it never silently switches
to a worse path.

**c) Perpetuals (Phase 3).**
Funding every 8h, max 2x (Classes A/B) / 1x (Class C), margin =
notional x (CR_target / leverage), liquidation at notional x
(CR_liquidation / leverage). See WHITEPAPER.md §8.

**d) Forwards and options (Phase 4-5).**
Fully collateralised at inception, no margin calls. A forward
long posts units x forward price and the short units x
(cap - forward price), where the settlement cap is a contract
term both parties agree (an uncapped short/call has no finite
full collateral -- the DLC payout-curve bound). Put writer posts
units x strike; call writer units x (cap - strike); buyer pays
the agreed premium up front. The locked qBTC pot splits in the
exact USD payout fractions at expiry, so no BTC path creates a
shortfall. Emulated in `prototype/derivatives.py`, run as a
90-day rolling book in `prototype/derivative_run.py`; see
WHITEPAPER.md §8. All three books (spot, perps,
forwards/options) are judged together over the same
90-day window by `prototype/criterion_run.py`: pass only
with no insurance draw or haircut in any book, every
derivative contract accounted, and all conservation checks
exact -- on one shared seeded hourly price path
(`prototype/price_path.py`, sampled at day marks by the
derivative book) -- including scheduled BTC shocks
propagating through the crypto loadings and a scheduled
equity crash/recovery propagating through the equity
loadings to every series, BTC included, with
crash-amplified betas and post-crash volatility and
ordinary-hour loading amplification over a
three-window excess-halving decay (volatility x2,
then x3/2, then x5/4; the crashed factor's loading
x3/2, then x5/4, then x9/8, capped at 1.00, with
directionally asymmetric partial cross-factor
spillover -- an equity crash spills 2/3 of its excess
into crypto (x4/3, then x7/6, then x13/12), a crypto
crash 1/3 into equity (x7/6, then x13/12, then
x25/24), assumed fractions averaging to 1/2, same in
all three windows) clustering --
with spot/perp sub-funds separate in emulation and
production alike -- six sub-funds, no cross-draw
(DECISIONS.md section 5).

## Data flow — buying mPETR4 (AMM path)

```
User: R$ 10,000 in qBTC
  -> Router quotes: oracle PETR4 R$ 38.50, pool depth OK, fee 0.05%
  -> 1 rollup tx: qBTC in, 259.74 mPETR4 out (minus R$ 5.00 fee)
  -> Atomic: both legs complete together, or neither does
  -> No BTC moves, no vault opens, no broker involved
```

## Data flow — minting mAAPL (mint path)

```
User: 0.421053 BTC in qBTC
  -> Lock qBTC worth US$ 20,000 at BTC/USD 47,500 (200% CR)
  -> Mint US$ 10,000 mAAPL minus 0.10% fee
  -> L1 vault records the lock; the Mirror Chain records the position
  -> Redeem any time: burn mAAPL, receive qBTC at the TWAP minus 0.10%
```

## Security properties (and non-properties)

- The rollup holds **no BTC**. It holds accounting only.
- A payout still needs the oracle signature and the vault script
  conditions, even if the rollup operator is malicious.
- A censored user can force-exit to L1 in 7 days.
- The oracle set is the residual trust point, for every asset on
  BTC/USD and per asset on the asset price. See RISKS.md.
- This architecture has **not** been audited. Treat it as a design to
  be broken, not as a system to trust with funds.

## Decisions (2026-12-15, see DECISIONS.md)

- Rollup: dedicated Mirror Chain, hash-based proofs only.
- Insurance fund: per-class sub-funds A/B/C (5% of that class's supply), never one pooled fund.
- Perpetual leverage cap: 2x for Classes A/B, 1x for Class C.
- Operator economics, launch order, qBTC pause and listing bond:
  decided in DECISIONS.md, implemented in `prototype/decisions.py`.
