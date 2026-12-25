# Satoshi Mirror Exchange

**Every public asset, backed by bitcoin. Every market, tradable at 3 a.m. on a Sunday. Every holder, their own bank.**

A synthetic mirror of any asset whose price is public — stocks on B3
and Nasdaq, ETFs, FIIs, CRI/CRA, bonds, commodities, indices — minted
against bitcoin locked on Bitcoin L1. No underlying asset is bought or
custodied. The synthetic tracks the public price, settles in bitcoin,
and lives in your wallet.

> **Status: v1.0 closed on its 20-slice ruler (2026-12-17, [report](CONSOLIDATED_REPORT.md)) — 100% of design/engine/simulations, NOT a product: not deployed, not audited, no token exists, no real funds, adoption zero.**
> What exists today: a manifesto and paper (the design), a
> verified simulation (`simulate.py`), a Phase 1 prototype
> whose full mint/burn round trips ran on Bitcoin **Signet**
> (test coins only, 2026-12-15 — `prototype/`, operator
> sequence in `prototype/RUNBOOK.md`), and extensive labelled
> **emulations** of the later phases (threshold oracle, AMM,
> Mirror Chain mint/redeem, perps, derivatives). What does
> not exist: any deployment, audit, live network, or real
> token. Everything below in the present tense describes the
> **design** unless it names the prototype/emulation. Do not
> send funds to any address claiming to be mASSET or qBTC.

Manifesto: [MANIFESTO.md](MANIFESTO.md) · Full design: [WHITEPAPER.md](WHITEPAPER.md) · Português: [README.pt-BR.md](README.pt-BR.md)

## Why

The world's listed equities alone are worth roughly US$ 115 trillion
(World Federation of Exchanges, approximate, 2024), bonds about
US$ 140 trillion (BIS, approximate, 2024) — and an ordinary person
who wants to own a piece of Apple, of the S&P 500, or of a shopping
mall in São Paulo still faces a broker, an account, market hours, T+2
settlement, and a 15% tax on the gain at sale.

Satoshi Mirror removes the intermediaries, not the assets. If the
price is public, the asset can be mirrored: mint mPETR4, mAAPL, mSPY
or mXAU by locking bitcoin worth 180–250% of the synthetic, trade it
24/7 at a 0.05% swap fee, redeem it for bitcoin whenever you want.
Anyone can propose a new asset — the listing rule is "is the price
public?", not "who do you know?".

## How it works (the design)

1. **Mint against bitcoin.** Lock qBTC worth `CR × V` (collateral
   ratio target / liquidation line by class: A 180% / 150%,
   B 210% / 170%, C 250% / 200%; the generic worked example
   below uses 200% / 150%) and receive `V` of mASSET. The bitcoin never leaves
   Bitcoin L1 custody logic — it is locked in a Taproot MuSig2 vault,
   and qBTC is its quantum-resistant wrapped form on the Mirror Chain.
2. **Trade on the AMM.** mASSET/qBTC pools, centred on the oracle
   price, 0.05% per swap, one rollup transaction, ~2-second
   settlement. Mint/redeem (0.10% each) is the backstop that keeps
   every pool honest.
3. **Short the same way, in reverse.** An inverse mint: lock the same
   collateral, gain when the asset falls. No borrowing, no borrow fee,
   no recall. 1x at launch; leverage waits for Phase 3.
4. **Oracle, minimized but stated.** 7-of-11 threshold oracle set,
   1-minute TWAP for liquid assets, 5-minute for illiquid and B3
   after-hours, at least 2 independent price sources per asset, and a
   settlement fix per asset class (B3 closing auction, NYSE/Nasdaq
   official close, LBMA PM fix for gold, ANBIMA/B3 data for CRI/CRA).
   A >10% move in 5 minutes without a second source, or oracle
   disagreement >1%, halts minting and trading for that asset.
   Redemption never halts for a circuit breaker alone.
5. **Price only — no income.** Splits adjust the synthetic amount,
   but dividends, FII distributions and CRI coupons are NOT paid:
   nobody in the system holds the underlying, so there is nothing to
   pass on. You gain when the price rises — or falls, if you are
   short — and that is all. The income you forgo is stated in the
   paper (§5.4), not hidden.

## Worked example — verified by simulation

Mint **US$ 10,000 mAAPL at 200% collateral**: lock **0.421053 BTC**
(20,000 / 47,500). Mint **R$ 10,000 mPETR4 at 200%**: R$ 10,000 =
US$ 1,760.56 at USD/BRL 5.68, lock **0.074129 BTC** — or 0.066716 BTC
at its Class A target of 180%.

The survival maths, from the whitepaper §3 (BTC/USD US$ 47,500,
illustrative prices dated 8 December 2026):

| Scenario | 200% position |
|---|---|
| BTC −25%, asset flat | 150.00% — exactly the liquidation line |
| BTC −33%, asset flat | 134.00% — top up or be liquidated |
| BTC −50%, asset +10% | 90.91% — undercollateralised; the insurance fund pays the gap |

Cost comparison, **R$ 10,000 of PETR4**: B3 charges R$ 6.50 in
round-trip exchange fees; Mirror charges R$ 10.00–20.00 in fees
(AMM figure fee-only, before slippage). The honest note, corrected
2026-12-18: B3's fees are *lower*, winning trade or not. Earlier
text compared B3 fees plus R$ 150.00 of IR on a R$ 1,000 gain
(R$ 156.50) against Mirror fees alone; on the same ruler, the same
tax both sides, Mirror totals R$ 160–170 — more. The IR itself is
conditional: depending on total stock sales in the month and the
rules then in force, a sale this size may even fall under Brazil's
small monthly stock-sale exemption. No tax saving is claimed.
Mirror's case is 24/7 access, self-custody and 2-second settlement,
not the fee or tax line. An on-chain swap levies no brokerage
withholding, but it does NOT remove tax or reporting duties where
you live. This is not tax advice.

## qBTC — the quantum-resistant wrap (design; emulated in `prototype/qbtc_wrap.py`)

In the design, bitcoin is locked on L1 in a Taproot MuSig2 vault and minted 1:1 as
**qBTC** on the Mirror Chain (2-second blocks, batch settlement to L1
every 10 minutes, fees under US$ 0.01). Quantum resistance is hybrid
and honestly scoped: ML-DSA-65 (NIST FIPS 204) for all wrap-mint/burn
authorisations, ML-KEM-1024 (FIPS 203) for key exchange, SPHINCS+ for
long-term vault keys, a fresh address per lock (which limits a break
to one vault — a Taproot vault's aggregate key is public from lock
time, so this hides nothing; see QUANTUM_WRAP_SPEC.md §5.1), a
published key-rotation schedule, and an
emergency pause if a cryptographically relevant quantum computer is
credibly demonstrated. PQC lives on the rollup and the authorisation
layer, not in every L1 spend — full migration to PQC L1 addresses only
when Bitcoin itself adopts them. The wrap is quantum-resistant; the L1 backing is not. See [QUANTUM_WRAP_SPEC.md](QUANTUM_WRAP_SPEC.md).

## Advantages, in short (design targets, not a live venue)

24/7/365 trading, any asset with a public price · atomic settlement
in ~2 seconds, no T+2 · no broker, no custody fee, no account to
freeze · 0.05% swap fee, the same percentage at US$ 50 as at
US$ 5 million · self-custody, redemption always in bitcoin · short
without borrowing · anyone can propose an asset · splits adjusted, no income promised · bitcoin is the collateral base of the whole
system (whether that lifts its value is speculation, not a design
target or a promise) · transparent backing, verifiable on Bitcoin
L1 in real time.

One honest caveat, repeated in the paper: swapping tokens on-chain
does not remove tax or reporting duties where you live. This is not
tax advice.

## Honest limits

Satoshi Mirror is **trust-minimized, not 100% trustless**. The
residual trust is a 7-of-11 oracle set, the correctness of the vault /
rollup / qBTC code, and the honesty of public price data. A 200%
collateral ratio survives a 25% bitcoin fall, not a 50% one — the
survival table in WHITEPAPER.md §3.4 shows exactly what each tier
survives. There is no live deployment, no audit, and no guarantee the
numbers hold in production. Supply is phased in per-asset caps —
US$ 100k, then US$ 1M, then US$ 10M — only after audits and clean
operating history, and only once that class's 5% insurance
sub-fund is seeded (per asset class, DECISIONS.md §5).
See [WHITEPAPER.md](WHITEPAPER.md) §12 and [RISKS.md](RISKS.md).

## Run it (quickstart)

Prerequisites: Linux or macOS (the ledger CLI uses Unix file locking
and non-blocking opens; on Windows use WSL — native Windows is not
supported or tested), Python 3.12+ (standard library only; nothing
to pip-install). The shock demo and prototype also need Rust/cargo
(verified with Rust 1.100.1; install via <https://rustup.rs> —
rustup puts cargo in `~/.cargo/bin`, which a fresh shell may not
have on `PATH`: `export PATH="$HOME/.cargo/bin:$PATH"`). On the
first build cargo downloads the crates pinned in
`prototype/Cargo.lock` (network needed once; tested from an empty
cargo cache on 2026-12-17 — see CONSOLIDATED_REPORT.md section 5).
Budget for that first build: minutes of compiling and hundreds of
megabytes of crates and build output, once; later builds are fast.

```bash
python3 simulate.py                  # math reference, seconds, stdlib only
# Shock demo (no Signet needed, but it verifies a real ML-DSA-65
# authorisation, so build the Rust helper first — Rust/cargo via
# https://rustup.rs; see prototype/RUNBOOK.md section 1):
(cd prototype && cargo build --bin mirror-mldsa)
python3 prototype/wp6_shock_demo.py
# Smoke tests (about a minute or less):
python3 -m unittest tests.test_runbook tests.test_simulate
# Full suite: over a thousand tests and SLOW (crypto/ledger
# modules dominate; allow tens of minutes on a loaded machine
# — dots with no failures mean "still running", not "hung"):
python3 -m unittest discover -s tests -v
```

The collateral survival table, mint examples, cost comparison,
insurance-fund coverage, AMM swaps and perpetual margin math in the
whitepaper (§3, §7, §8, §9, §10) are verified by `simulate.py`.
Stdlib only, no network calls, no real funds. The Signet
prototype's operator sequence is `prototype/RUNBOOK.md`
(copy-paste, test coins only).

It prints the survival table for all three classes plus the generic
200% example, the 0.421053 BTC mAAPL mint, the 0.074129 BTC mPETR4
mint, the same-ruler cost comparison (fees R$ 6.50 vs R$ 10–20;
with the same R$ 150 tax both sides, R$ 156.50 vs R$ 160–170), the
insurance fund
covering a gap to CR 95% exactly on a US$ 1M supply, and the AMM swap
(US$ 10,000 → US$ 9,995.00 net) — all matching the whitepaper.

## Repository

| File | What it is |
|---|---|
| [MANIFESTO.md](MANIFESTO.md) | Why this exists, in plain language |
| [WHITEPAPER.md](WHITEPAPER.md) | Full design, American English |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Vaults, oracle, rollup, qBTC, DEX |
| [ASSET_REGISTRY.md](ASSET_REGISTRY.md) | First 12 assets + proposal template + volatility bands + mSPY/mAAPL/mPETR4/mVALE3/mMSFT/mQQQ/mMXRF11/mITUB4/mBOVA11/mXAU deep dives (8–9 Dec 2026) + watch list |
| [ORACLE_SPEC.md](ORACLE_SPEC.md) | Oracle set, TWAPs, fixes, circuit breaker |
| [QUANTUM_WRAP_SPEC.md](QUANTUM_WRAP_SPEC.md) | qBTC wrap + post-quantum design |
| [RISKS.md](RISKS.md) | Full risk register |
| [ROADMAP.md](ROADMAP.md) | Phases 0–5 and hard gates |
| [V1_RULER.md](V1_RULER.md) | Closed v1.0 ruler: 20 named slices, evidence, honest label |
| [CONSOLIDATED_REPORT.md](CONSOLIDATED_REPORT.md) | v1.0 closure report (20/20 on the closed ruler, not a product): evidence, who pays, honest comparison, post-v1.0 observation |
| [PHASE1_PLAN.md](PHASE1_PLAN.md) | Phase 1 qBTC prototype plan: Signet, mSPY + mAAPL, demo-sized mints, P2WSH variant |
| [README.md](README.md) | This file |
| [simulate.py](simulate.py) | Collateral + mint + cost simulation (verified) |
| [tests/](tests/) | Unit tests (1,367 in 38 modules): simulation, ledger, Signet, oracle fetch, ML-DSA, vault CLI, runbook, quantum spec, FROST oracle, ChillDKG, ROAST, resharing, authenticated transport/delivery, bulletin board, DKG transcripts on the board, commit-then-reveal DKG rounds, AMM pool/ranges/deployment, peg monitor and persistent-depeg series, listing proposal flow, Phase 2 success-criterion run, Mirror Chain mint/redeem + inverse-mint shorts + auto-liquidation, Phase 3 perp margin/funding/liquidation emulation + long perp funding run, Phase 4-5 forwards/options + rolling expiry run, extended Phase 2 criterion judge over spot/perp/derivative books on one shared seeded price path with a two-factor (crypto + equity) correlation model with crash-amplified scheduled BTC/equity shock propagation through crypto/equity loadings and post-crash volatility clustering with ordinary-hour loading amplification and directionally asymmetric partial cross-factor spillover over a three-window excess-halving cluster decay |
| [prototype/](prototype/) | Phase 1 Signet prototype (round trips closed 2026-12-15) + labelled emulations of later phases (FROST oracle/ChillDKG/ROAST/resharing, authenticated transport/bulletin board, AMM pools/ranges/router, listing flow, Mirror Chain mint/redeem/shorts/liquidation, perps, forwards/options, qBTC wrap — full layout in prototype/README.md). Rust vault: `mirror-vault` crate — `VaultTerms` integer-satoshi mint math + MuSig2 key aggregation + BIP 341 Taproot tweak and bech32m P2TR funding address + Taproot key-path release spend built and MuSig2-signed offline + P2WSH 2-of-2 ECDSA multisig vault variant + ML-DSA-65 hybrid mint/burn authorisation, pinned against a Wycheproof test vector, the single-oracle price attestation (canonical JSON + BIP 340 Schnorr, freshness and dispersion gates), and `ledger.py`, the Phase 1 CLI + local ledger (lifecycle state machine, pure-Python BIP 340 attestation verification, insurance-fund draw/haircut accounting) (72 Rust tests, clippy clean) |
| [GOOD_FIRST_ISSUES.md](GOOD_FIRST_ISSUES.md) | Bite-size issues for contributors |
| [LICENSE](LICENSE) | MIT |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to contribute |
| [SECURITY.md](SECURITY.md) | How to report vulnerabilities |

## Decisions (2026-12-15)

Operator economics, rollup, leverage cap, launch order, insurance fund,
qBTC emergency pause and listing bond are decided in
[DECISIONS.md](DECISIONS.md) (proponent/adversary/consensus, concrete
parameters in `prototype/decisions.py`): dedicated hash-based-proof
Mirror Chain; 2x leverage cap for Classes A/B and 1x for Class C;
per-class insurance sub-funds, separate for spot and perp books with no cross-draw; gated launch mSPY -> mAAPL -> mPETR4 ->
mMXRF11; class-tiered listing bond.

## Disclaimer

This is a design document, not an investment offer and not financial,
legal, or tax advice. mASSET and qBTC tokens do not exist as deployed
tokens. The design has not been audited. Numbers are simulations on
stated assumptions, including illustrative prices dated 8 December
2026 (BTC/USD US$ 47,500 is the documented live level that day; all
other prices are illustrative) — not guarantees. Never send funds to
any address claiming to be mASSET or qBTC.
