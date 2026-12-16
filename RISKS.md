# Satoshi Mirror Exchange — Risk Register (v0.1)

Design only. No deployment, no audit, no real funds. Likelihoods are
judgements, not measurements — nothing here has survived contact with
a real market yet.

## 1. Oracle risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| 7-of-11 oracle collusion on one asset | Low–medium | High (that asset's positions) | Independent operators/jurisdictions/sources; 1% disagreement halt; settlement fixes |
| Oracle collusion/error on BTC/USD (collateral leg) | Low | Critical (every asset at once) | Strongest diversity requirement; median of 4 exchanges; whole-system mint halt |
| Oracle operator compromised (key theft) | Low–medium | Medium | 7-of-11 tolerates 4 bad operators; annual rotation; ML-KEM-1024 key exchange; revocation on-chain |
| Price source dies or goes stale (B3 after-hours, thin FII) | Medium | Medium | 2+ sources per asset; 5-min TWAP; delisting review after 30 days |
| Settlement fix missing or delayed | Low–medium | Medium | Circuit breaker; redemption at last good TWAP; fix source redundancy |

## 2. Collateral and market risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| BTC crash + asset spike gap (CR < 100%) | Low–medium | High | Tiered CRs (180–250%); partial liquidation; 5% insurance fund; pro-rata haircut as last resort |
| BTC flash crash >50% in <1 hour | Low | High | Liquidation at the line; insurance fund; mint halt; the survival table (WHITEPAPER.md §3.4) prices this honestly |
| Correlated crash: BTC falls while many mirrored assets rise | Low | High | Same as above; the fund is sized for one gap, not a systemic one — stated plainly |
| Thin AMM pool for a new asset | Medium at launch | Medium | Mint/redeem backstop always available; pools launch in liquidity order |
| Keeper failure during a fast crash (no liquidator acts) | Low–medium | High | Permissionless liquidation; 1.00% keeper bonus; keeper competition |
| Minter inattention (no top-up before the line) | Medium | Medium (for the minter) | Top-up always available; alerts; partial (not total) liquidation |

## 3. Corporate-action risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Wrong split mirrored; ex-date price drop misread as a crash | Medium | Medium | Public corporate-action source required at listing; splits adjusted by ratio; ex-dates published with the price feed; 7-of-11 threshold on action reports |
| Income drag: dividends, rents and coupons not paid (§5.4) | Certain | Medium over years | Stated in WHITEPAPER.md §5.4/§5.5, not hidden; CFD-style adjustment retired as a general solution (WHITEPAPER.md §5.5), not a promise |
| CRQC breaks secp256k1 — L1 vault bitcoin stolen despite the PQC rollup | Low | Critical | Taproot vault exposes its aggregate key at lock time; a direct L1 spend never consults the rollup's PQC signatures. Mitigations under research: P2WSH vaults (key hidden until spend), hash-based STARK proof verification (research-grade, ~4 MvB/assertion; BitVM2's Groth16 layer falls to Shor), emergency pause (stops new minting only). Insurance fund cannot cover a total loss of backing. Long-term fix: a Bitcoin PQC soft fork. |
| Spin-off with no listed mirror | Medium | Low–medium | No value is distributed — the mirror tracks the ex-spin-off price only; spin-off treated as a new asset proposal |

## 4. Technical risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| qBTC / vault / rollup smart-contract bug | Medium | Critical | 2 independent audits + formal verification before real BTC; phased caps; bug bounty |
| Mirror Chain sequencer censorship | Medium | Medium | Forced exit to L1 in 7 days; rollup holds no BTC |
| PQC migration risk (ML-DSA-65 key compromise; Bitcoin never adopts PQC) | Low–medium | Medium | Hybrid signatures; key rotation; emergency pause; honest scope in QUANTUM_WRAP_SPEC.md §5 |
| ZK proof / BitVM2 bridge bug | Medium | High | Proof only, no custody; L1 vault conditions still apply; audit |
| Listing spam / fraudulent proposals | Medium | Low | class-tiered listing bond (DECISIONS.md §7) slashed on fraud; 7-day challenge; oracle-diversity review |

## 5. Regulatory and legal risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| A jurisdiction restricts trading of a mirrored asset | Medium for some assets | Medium | Protocol cannot be switched off per asset by a government, but local off-ramps can be; users face local law |
| Tax treatment of synthetics changes or is clarified adversely | Uncertain | Medium | No tax advice in any document; users check their own obligations; the protocol collects no tax |
| Securities-law classification of mASSET in some jurisdiction | Uncertain | High | No issuer, no custodied underlying, no promise of the real asset; legal review per jurisdiction before any public launch |
| Oracle operator liability in its jurisdiction | Low | Medium | Operators publish prices that are already public; no operator holds user funds |

## 6. What is NOT covered

- The insurance fund covers **one gap**, not a systemic collapse.
  A simultaneous BTC −50% and broad asset spike across many classes
  would exhaust it. The 5% haircut rule (WHITEPAPER.md §10.2) is the
  disclosed outcome, not a failure of the design — it is the design.
- No risk register can cover a bug nobody has imagined. That is what
  the audits, the phased caps, and the bug bounty are for — and why
  no real BTC moves before Phase 3.
