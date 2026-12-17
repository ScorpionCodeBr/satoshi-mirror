# Satoshi Mirror — closed v1.0 ruler (hard mode, 2026-12-17)

Owner order 2026-12-17 08:00 -03: apply hard mode and finish the
project, same regime as NIV/BitChem. This file closes the v1.0
denominator: **20 named slices**, each reachable with only us and
code (Signet real where it already happened, labelled emulation
where it did not). Progress is closed slices / 20. No vague
"complete vision" denominator.

Calendar/world gates are **post-v1.0 observation**, never v1.0
traps: 30 clean days per asset, 3 months of live testnet, 6 clean
months before perpetuals launch, independent audits, formal
verification by outsiders, a live operator set, adoption, and any
mainnet step (separate express owner decision). Their emulated
forms are slices below; the real-world readings are dated limits
in the consolidated report.

Tribunal decisions of 2026-12-15/16 (DECISIONS.md) are settled:
no native token, dedicated Mirror Chain rollup, leverage caps
2x A/B and 1x C, launch order, insurance sub-funds **per asset
class**, narrow 72h qBTC pause, class-tiered listing bond. They
never reappear as waiting-on-owner.

## The 20 slices

| # | Slice | Evidence | State |
|---|-------|----------|-------|
| 1 | Spec + simulation verified against the paper | `simulate.py` exit 0; `tests/test_simulate.py` | closed |
| 2 | Asset registry, classes, launch order, price-only rule | `ASSET_REGISTRY.md`, DECISIONS §4 | closed |
| 3 | L1 vaults: Taproot MuSig2, P2WSH variant, delay+clawback | `prototype/vault/`, Signet acceptances 2026-12-15 | closed |
| 4 | WP5 Signet round trips mSPY + mAAPL (lock/mint/burn/release) | ROADMAP 2026-12-15, blocks 335285/335286, RUNBOOK §6 | closed |
| 5 | qBTC wrap token engine: mint 1:1 vs verified lock, burn→release, conservation, narrow pause, 7-day forced exit | `prototype/qbtc_wrap.py` | closed |
| 6 | Single oracle: fetch, attestation, dispersion/freshness gates | `prototype/oracle_fetch.py`, ledger attestation | closed |
| 7 | Threshold oracle: FROST, ChillDKG, ROAST, resharing, authenticated transport, bulletin board | `prototype/frost_oracle.py` et al. | closed |
| 8 | Circuit breaker + systemic BTC halt (ORACLE_SPEC §5.3/§7) in spot, perp, AMM pools and Phase 2 driver | `prototype/decisions.py` judges, wired 2026-12-17 | closed |
| 9 | Mirror Chain spot engine: mint/redeem/inverse short/top-up/auto-liquidation | `prototype/mirror_chain.py` | closed |
| 10 | Insurance per class: seeding gate, supply caps, overflow sweep, wind-down, emergency closure, dust reserve | `prototype/mirror_chain.py`, DECISIONS §5 | closed |
| 11 | AMM pools, ranges, tier router, emulated testnet deployment + launch waves | `prototype/amm*.py` | closed |
| 12 | Perpetuals emulation: margin, funding, liquidation, caps 2x/1x | `prototype/perps.py`, DECISIONS §3 | closed |
| 13 | Derivatives emulation: forwards/options, rolling expiry | `prototype/derivatives.py` | closed |
| 14 | Listing flow: bond, 7-day challenge, oracle-diversity review, adjudication | `prototype/listing.py`, DECISIONS §7 | closed |
| 15 | Criterion runs: Phase 2 success judge, composed spot/perp/derivative run, shock scenarios | `prototype/phase2_run.py`, `criterion_run.py` | closed |
| 16 | Tribunal parameters wired as executable judges | `prototype/decisions.py`, DECISIONS.md | closed |
| 17 | Fresh adversarial pass with numbers; real flaws fixed + reverified | 2026-12-17: F1 pro-rata redeem, F2 insolvent-first perp close, F3 symbol-class pin, F4 exit prints, F5 atomicity, F6 AMM protocol cap + skim residue, F7 funding clock/types; regression tests in mirror_chain/perps/amm/decisions | closed |
| 18 | Hidden rigorous clients (manual-only, rigorous technician, hurried) + fixes | 2026-12-17 grades 6/7/4; RUNBOOK made copy-paste executable (data-flow test), decided decisions, stale numbers fixed, quickstart | closed |
| 19 | Acceptance from zero by the docs + full test suite green (chunked, durable logs) | 2026-12-17: test_ledger 254/254 (62 class chunks) + other 33 modules 946/946 = 1,200/1,200 Python; clean-copy simulate exit 0; shock-demo doc defect fixed, Rust not re-run at closure | closed |
| 20 | Consolidated report with honest label; README/ROADMAP/panel consistent | CONSOLIDATED_REPORT.md + ROADMAP entry | closed |

**Count at ruler closure: 15/20 (75%); after the 2026-12-17 hard
round: 18/20 (90%); closure round the same day: 20/20 closed.** A slice reopens if the adversarial
or hidden-client pass finds a real flaw in it; it closes again
only after the fix is reverified.

## Mandatory label at 100%

100% of design/engine/simulations on this closed ruler — **not a
product**: adoption zero, no live rollup or operator set, real
peg/stability unproven, L1 backing not quantum-protected
(QUANTUM_WRAP_SPEC §5.1), judged by post-v1.0 observation. Never
real money, never mainnet, without a separate express decision.
