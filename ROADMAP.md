# Satoshi Mirror Exchange — Roadmap (proposed)

## Phase 0 — Spec + simulation (now)

- Manifesto, whitepaper (American English only), architecture, asset registry,
  oracle spec, quantum wrap spec, risks, roadmap.
- `simulate.py`: collateral survival table + mint examples + cost
  comparison + insurance fund + AMM swaps + perpetual margin math.
  `tests/test_simulate.py`: 31 unit tests. No funds, no testnet.

## Phase 1 — qBTC wrap prototype on Signet

- First asset deep-dives DONE 8 Dec 2026: mSPY + mAAPL reviewed in
  full (ASSET_REGISTRY.md §6) with live 8 Dec 2026 closes, measured
  volatilities and per-asset oracle-diversity reviews; Class A band
  defined at 40% 90-day realized vol (§5) and mNVDA reclassified
  A → B on measured evidence (§7); `simulate.py` section (g) +
  9 new tests (31 total).
- qBTC mint/burn on Signet: Taproot MuSig2 vault, ZK proof of lock,
  hybrid Schnorr + ML-DSA-65 authorisation, fresh address per lock.
- Single-asset vault: mSPY only, single-oracle, manual liquidation,
  no real value.
- Success criterion: every row in WHITEPAPER.md §3.4 and §3.5
  reproduces on Signet, and a qBTC mint/burn round trip completes
  with the PQC authorisation verified.
- Open decision to settle in this phase: the emergency-pause trigger
  policy (who attests a "credibly demonstrated" quantum computer).
- L1 backing-gap research (QUANTUM_WRAP_SPEC.md §5.1): P2WSH vault prototype (key hidden until spend) and BitVM2 PQC-gated vault study — the Taproot vault exposes its aggregate key at lock time, so the PQC rollup does not protect the backing.

## Phase 2 — Threshold oracle + Mirror Chain testnet

- 7-of-11 FROST oracle with BTC/USD and the first asset prices,
  auto-liquidation, mint/redeem on a Mirror Chain testnet.
- First AMM pools: mSPY/qBTC, mAAPL/qBTC, mPETR4/qBTC. Public
  testnet, bug bounty.
- First six assets live on testnet (mSPY, mAAPL, mPETR4, mVALE3,
  mMSFT, mQQQ); mMXRF11 second, as the FII and corporate-action proof.
- Listing proposal flow live on testnet: bond, 7-day challenge,
  oracle-diversity review.
- Success criterion: 3 months of testnet operation with no
  insurance-fund draw and no depeg >1% for >1 hour on any asset.

## Phase 3 — Audit + guarded mainnet

- 2 independent audits + formal verification of the collateral,
  liquidation and payout formulas.
- Supply cap US$ 100,000 equivalent per asset, in immutable code.
- Real BTC, real users, limited. mSPY + mAAPL + mPETR4 first.
- Perpetuals design frozen (funding every 8h, max 3x A/B, 2x C),
  but not launched.

## Phase 4 — Scale only on evidence

- Per asset: 6 months with no insurance-fund draw and no depeg >1%
  for >1 hour → cap US$ 1,000,000 for that asset. Another 6 months
  clean → cap US$ 10,000,000.
- Any insurance draw pauses scaling for that asset until a public
  post-mortem.
- Perpetuals launch in this phase (after spot has 6 clean months),
  then DLC-based forwards (7 / 30 / 90 days) for hedging.
- Insurance fund must hold its 5% target for the new cap before the
  cap rises (seeding rule, WHITEPAPER.md §10.2).

## Phase 5 — Long tail

- CRI/CRA basket synthetics (mCRI-BASKET, mCRA-BASKET) from ANBIMA/B3
  reference data; bonds (mTLT, mAGG); commodities (mXAG, oil);
  country ETFs; community-proposed assets, in liquidity order — each
  with its own cap ladder and its own oracle-diversity review.
- Options on the most liquid mASSETs (cash-settled, fully
  collateralized at inception).
- No further scaling without a second audit after any material change
  to the oracle set, rollup, or vault library.

## Gates (hard stops)

- No real BTC before 2 audits + formal verification.
- No asset launches without its own oracle-diversity review.
- No perpetuals before spot has 6 clean months.
- No cap rise before the insurance fund holds its 5% target.
- Any insurance-fund draw stops scaling for that asset until a public
  post-mortem.
