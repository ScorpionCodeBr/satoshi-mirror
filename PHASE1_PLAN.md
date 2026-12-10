# Phase 1 Implementation Plan — qBTC Wrap Prototype on Signet (Satoshi Mirror)

**Status:** Plan v0.1 — not started, no code written, no testnet activity yet.
**Companion docs:** [WHITEPAPER.md](WHITEPAPER.md) (design, §3.4–§3.5, §4),
[QUANTUM_WRAP_SPEC.md](QUANTUM_WRAP_SPEC.md) (qBTC wrap, §5.1 backing gap),
[ORACLE_SPEC.md](ORACLE_SPEC.md) (oracle interfaces),
[ASSET_REGISTRY.md](ASSET_REGISTRY.md) (mSPY/mAAPL deep dives, §6),
[simulate.py](simulate.py) (verified math, section (i)).
**Language:** American English.

## 0. Purpose

This plan turns the Phase 1 subset of the roadmap into a buildable
sequence of work packages. Phase 1 is the smallest end-to-end slice of
Satoshi Mirror: one qBTC vault on Bitcoin Signet, mSPY + mAAPL, a
single oracle, manual liquidation, no real value. It exists to prove
the mint math on a real Bitcoin test network before any rollup,
threshold oracle, or real money is involved.

Every dollar, BTC, and satoshi figure in this plan comes from
`simulate.py`. Run `python3 simulate.py` to reproduce them; no figure
here is asserted without a simulation run behind it (see §9).

## 1. What Phase 1 proves

Three claims, each with a concrete on-chain check:

1. **The mint math executes on Bitcoin.** BTC locked in a fresh
   Taproot MuSig2 vault on Signet mints qBTC 1:1, and the locked
   amount matches `simulate.py`'s `btc_to_lock` within 1 satoshi.
   The acceptance run mints a demo-sized position — US$ 10 of mSPY
   at the Class A 180% target locks **37,895 sats** — because the
   canonical US$ 10,000 mint (0.378947 BTC) cannot be funded from a
   faucet (§6).
2. **Burn releases the same BTC.** Burning qBTC on the local ledger
   authorizes release of exactly the locked amount from the L1
   vault to the user's address, minus the 0.10% redeem fee. The
   vault address is never reused.
3. **The survival table reproduces.** A position's collateral ratio
   after a BTC move matches `cr_after` from WHITEPAPER.md §3.4 —
   demonstrated on the local ledger with the on-chain lock as the
   starting point: a 200% position survives a 25% BTC fall exactly
   at the 150% line, and the simultaneous shock (BTC −50%, asset
   +10%) takes it to **90.91%**, undercollateralized, which is what
   the insurance fund exists for (§10).

A fourth demonstration, on the local ledger rather than on-chain:
the insurance-fund draw path on the simultaneous shock (fund pays
first, the remainder is a recorded haircut — WP6).

## 2. Scope

**In scope:**

- One vault per asset (mSPY, mAAPL), one mint each, manual
  liquidation, manual burn — driven by a CLI.
- Single-oracle attestations for the SPY and AAPL closes, signed
  with a plain Schnorr signature (the 7-of-11 FROST set drops in
  during Phase 2 without changing the vault or the message format).
- Taproot MuSig2 vaults, fresh address per lock, 2-of-2 style
  aggregated Schnorr keys (QUANTUM_WRAP_SPEC.md §2).
- Hybrid mint/burn authorisation: the Schnorr half is verified
  on-chain; the ML-DSA-65 half is generated and verified off-chain
  by the CLI in Phase 1 (no L1 spend can verify it — see §7) and
  recorded alongside the mint. The PQC authorisation is verified,
  but off-chain, until the rollup exists.
- A local ledger stub standing in for the Mirror Chain (WHITEPAPER.md
  §4.2): it records vault state, mints/releases the qBTC accounting,
  and tracks the insurance fund. It holds no BTC and is replaced by
  the real rollup in Phase 2.
- A parallel P2WSH vault variant (WP2b) that tests the §5.1 backing-gap
  mitigation — hiding the vault key behind a hash until spend — with
  measured sizes and fees. It is research, not a switch: the Taproot
  vault stays the primary prototype.
- Acceptance tests that reproduce every WHITEPAPER.md §3.4/§3.5 row on Signet.

**Out of scope (explicitly not Phase 1):**

- The rollup choice (Alpen Strata vs Citrea vs custom BitVM2 rollup) —
  a decision for Álesson; Phase 1 has no rollup.
- The perpetuals leverage cap, the launch asset order, pooled vs
  per-class insurance fund, the qBTC emergency-pause trigger policy,
  and the listing-bond size — all decisions for Álesson; Phase 1
  touches none of them.
- Threshold (7-of-11 FROST) oracle, auto-liquidation, mint/redeem on
  a rollup, AMM pools, public testnet, bug bounty, audit, formal
  verification, mainnet — all Phase 2 or later.
- A full zero-knowledge proof of the lock — Phase 1 records the lock
  transaction id and its Merkle proof as the proof-of-lock evidence;
  the ZK proof is a Phase 2 rollup component.
- Any real BTC, any real funds, any mainnet transaction.

## 3. Prerequisites and tooling

| Need | Choice for Phase 1 | Why |
|---|---|---|
| Bitcoin test network | Signet (default public Signet) | Same Taproot/MuSig2/Schnorr rules as mainnet; blocks are fast and free; the standard network for vault prototypes. |
| Node | `bitcoind` in Signet mode, or a public Signet RPC endpoint | Funding and release transactions must be observable and broadcastable. A local node is preferred; a public endpoint is acceptable for the prototype. |
| Test coins | Signet faucet | Vaults need real (valueless) test BTC. Faucet availability is a schedule risk (§7). |
| Vault library | Rust `musig2` 0.4 wrapping `secp256k1` 0.31 (decided 2026-12-10 — `secp256k1` dropped its `musig` feature in 0.29–0.31, so the standalone BIP 327 crate is the MuSig2 implementation; see `prototype/README.md`) | The maintained Schnorr/MuSig2 implementation. Library choice is an implementation decision, not a design decision: if it cannot reproduce the WHITEPAPER.md §3.4/§3.5 rows within 1 satoshi, evaluate an alternative before writing a custom vault stack. |
| Bitcoin primitives / addresses | Rust `bitcoin` 0.32 (decided 2026-12-10 — evaluated against the BIP 341 wallet test vector, reproduced exactly; pins `secp256k1` 0.29, so the boundary to the `musig2` side goes through the 32-byte x-only serialization; see `prototype/README.md`) | The maintained Taproot/address/transaction implementation. Same rule as the vault library: the tweak is also computed manually and the tests require both to agree. |
| PQC library | Rust ML-DSA-65 implementation (candidate) | Verifies the hybrid authorisation half off-chain. Same rule as the vault library: test against known vectors first. |
| Language | Rust for the vault/oracle code; Python (stdlib only) for the CLI driver and the local ledger | Rust matches the Bitcoin library ecosystem; the CLI and ledger stay in Python so they reuse `simulate.py` directly as the reference implementation of the mint math. |
| Oracle price source | One source per asset for Phase 1 (Finnhub daily close, as used by the §6 deep dives) | The deep dives already use Finnhub closes, so the Phase 1 feed is the documented feed with one signer instead of eleven. |
| Keys | Fresh testnet keys, generated locally, never reused on mainnet | Phase 1 keys must never hold real value. |

**Reference amounts for the prototype run.** The acceptance run uses
demo-sized mints so its results compare directly with the simulation
while staying fundable from a faucet (§6): **US$ 10 of mSPY at the
Class A 180% target locks 37,895 sats**; US$ 10 of mAAPL locks the
same 37,895 sats (the collateral depends on the dollar value minted,
not on the share price — WHITEPAPER.md §3.5). The canonical
US$ 10,000 mint at 180% locks **0.378947 BTC (37,894,737 sats)** and
is not fundable from a faucet. On Signet these are test coins; the
dollar figures are notional accounting only.

## 4. Repository layout

New code lives under `prototype/`, separate from the design docs and
the simulation, so the spec and `simulate.py` stay the unchanging
reference:

```
prototype/
  Cargo.toml                 # Rust workspace: vault + oracle
  vault/                     # MuSig2 funding, P2WSH variant, release
    src/
      terms.rs               # VaultTerms (asset, CR, lock amount, fees)
      musig.rs               # Taproot MuSig2 funding address
      p2wsh.rs               # P2WSH variant (WP2b)
      release.rs             # burn authorisation + release broadcast
  oracle/                    # single-oracle attestation service
    src/
      price.rs               # SPY/AAPL closes from one source
      attest.rs              # attestation JSON + Schnorr signature
  cli/                       # Python driver + local ledger (rollup stub)
    mirror.py                # lock / mint / burn / release / liquidate / status
    ledger.py                # local vault-state + qBTC + insurance-fund ledger
    vectors.py               # loads the WHITEPAPER.md §3.4/§3.5 rows from simulate.py
  tests/
    test_vectors.py          # acceptance tests: every §3.4/§3.5 row on Signet
    test_shock.py            # insurance-fund draw on a simulated shock
  RUNBOOK.md                 # step-by-step operator runbook (WP7)
```

## 5. Work packages

### WP1 — Signet environment (shared with SATD and SFD)

Set up the test network plumbing and prove coins can move. This
package is shared: SATD, SFD, and Mirror use the same node, the same
tooling, and the same public-API fallback — they do not each install
their own. Mirror adds only its own two wallets.

**Status (verified 2026-12-10 by the Mirror loop, see §9).**
`python3 ~/workspace/satoshi-dollar/scripts/check_signet_env.py`
is **green**: Python 3.12.3, `bitcoind`/`bitcoin-cli` v32.1.0
(GPG-verified: good signatures from Ava Chow and Michael Ford, SHA256
`OK`), `cargo`/`rustc` 1.100.1. The local node runs in Signet mode
but is **stuck at block 0, 0 peers** — VM egress blocks Bitcoin P2P
on port 38333 (documented with evidence in
`~/workspace/satoshi-dollar/prototype/SIGNET_ENV_SETUP.md` §5), so
chain visibility comes from the public mempool.space Signet API
(verified: tip height **334,546** on 2026-12-10). The SATD wallets
`satd-user`/`satd-hp` exist with zero balance. This run fixed wallet
autoload: `wallet=satd-user` and `wallet=satd-hp` were added to
`~/.bitcoin/bitcoin.conf` and the node was cleanly restarted with its
existing flags (`-dbcache=100 -maxmempool=50`); both wallets now load
automatically. The environment check only verifies tool presence — it
does **not** verify sync, balance, or faucet access, so green does not
mean WP1 is accepted.

**Update 2026-12-10 (Mirror loop):** step 1 done — Mirror's own
wallets `mirror-user` and `mirror-hp` created on the shared node
(first addresses `tb1q34z3l6739aqqfeuqvcfhtha7hp7zw35pn7g4cj` and
`tb1qfcd449mq4jzglm9ess9ykqjhua4f7npzrymrmd`, both balance 0).
Steps 2–3 are still blocked on the faucet captcha (see §6); the
node is still at block 0 with 0 peers, unchanged.

1. Create Mirror's own wallets on the shared node:
   `mirror-user` and `mirror-hp` (separate from SATD's wallets, so
   each project's test coins stay accounted separately).
   **DONE 2026-12-10** — see the update above.
2. Fund both from the Signet faucet (see §6 for the amounts and the
   blocker).
3. Send a test transaction between the two wallets and confirm it —
   via the local node if it ever syncs, otherwise by signing locally
   and broadcasting through the public API (`POST /signet/api/tx`).

**Acceptance:** both Mirror wallets hold faucet coins; a plain
payment confirms on Signet; the operator can inspect any transaction
through the public API (and through the node RPC once it syncs).

### WP2 — Vault terms and Taproot MuSig2 funding

Implement QUANTUM_WRAP_SPEC.md §2 and WHITEPAPER.md §4.2 in Rust.

**Status 2026-12-10 (Mirror loop, first slice):** the `prototype/`
workspace exists — `VaultTerms` (step 1) and MuSig2 key aggregation
(first half of step 2) implemented in the `mirror-vault` crate,
**11 Rust tests passing, clippy clean**. The lock math reproduces
`simulate.py` section (i) exactly in integer satoshis (canonical
37,894,737; demo 37,895; 1 mSPY 2,744,943; 1 mAAPL 1,341,663) and
the §3.4 survival rows (200% → 150% after BTC −25% flat;
90.91% after BTC −50% + asset +10%). Library finding:
`secp256k1` 0.29–0.31 no longer ship the `musig` feature, so the
vault uses the standalone `musig2` 0.4 crate; the wrapper sorts
keys before aggregating (the crate does not — opposite orders
aggregate differently) and rejects empty key sets (the crate
panics on them). Still to do: the lock transaction, the ML-DSA-65 half, and the
on-Signet funding (needs faucet coins).

**Update 2026-12-10 (Mirror loop, second slice):** Taproot tweak +
bech32m P2TR funding address done in `prototype/vault/src/taproot.rs`
— 4 new Rust tests, 15 total, clippy clean, fmt clean. The
`bitcoin` crate (0.32) is evaluated: its `TaprootSpendInfo`
reproduces the BIP 341 wallet test vector exactly (key-path-only
case, internal key `d6889cb0…a961d` → output key `53a1f6e4…da343`,
mainnet address `bc1p2wsldez5mud2yam29q22wgfh9439spgduvct83k3pm50fcxa5dps59h4z5`),
and the tweak is also computed manually (tagged hash `TapTweak` +
`secp256k1` tweak-add) with the tests requiring both
implementations to agree. Finding: `bitcoin` 0.32 pins
`secp256k1` 0.29 while `musig2` 0.4 wraps 0.31, so the boundary
conversion goes through the 32-byte x-only serialization.
`funding_address` returns a bech32m P2TR address — `tb1p…` on
Signet (62 chars), same witness program on every network. The
vault can now derive its funding address from the MuSig2
aggregate; the next slice is the lock transaction itself, still
gated on faucet coins.

1. `VaultTerms` struct with every field the plan needs (`vault_id =
   sha256(user_pubkey ‖ asset ‖ minted_value ‖ created_at)`, asset,
   minted value, collateral ratio, lock amount in satoshis,
   mint/redeem fees 10 bps).
2. MuSig2 aggregate key for the Taproot 2-of-2 funding address; a
   fresh address per lock.
3. Lock transaction: user funds the vault address; the CLI verifies
   the lock on Signet (via the public API while the node is unsynced)
   and records the transaction id plus Merkle proof as the
   proof-of-lock evidence.
4. Mint authorisation: hybrid-signed (Schnorr + ML-DSA-65). The
   Schnorr half is the on-chain signature; the ML-DSA-65 half is
   generated and verified off-chain by the CLI and recorded with the
   mint. A mint without a valid ML-DSA-65 signature is refused by
   the ledger, even though L1 cannot check it yet.
5. Unit tests: for the demo mint (US$ 10 at 180%) and the canonical
   mint (US$ 10,000 at 180%) the lock amount matches `simulate.py`'s
   `btc_to_lock` within 1 satoshi.

**Acceptance:** a vault is funded on Signet for the demo mint; the
lock amount is 37,895 sats for US$ 10 at 180%; the mint authorisation
carries a verified ML-DSA-65 signature; the WHITEPAPER.md §3.4/§3.5 rows reproduce exactly.

### WP2b — P2WSH vault variant (backing-gap research)

Implement the QUANTUM_WRAP_SPEC.md §5.1 mitigation in parallel with
WP2, as research — it does not switch the primary vault.

1. Build the same vault as P2WSH: the public key sits behind a hash
   until spend, so a quantum attacker cannot derive it from the
   on-chain output before the spend.
2. Measure and record: transaction sizes, fees, and confirmation
   behavior vs the Taproot vault, for the same demo mint.
3. Document the remaining hole honestly: at spend time the key
   appears in the mempool, so a quantum attacker can race the
   legitimate spend — hiding buys time, not immunity.

**Acceptance:** the P2WSH variant funds and releases on Signet; the
size/fee comparison table exists in the runbook; no claim is made
that it closes the gap. The Taproot-vs-P2WSH choice for Phase 2
stays open and is not decided here.

### WP3 — Single-oracle attestation service

Implement the Phase 1 subset of ORACLE_SPEC.md with one signer.

1. Fetch the SPY and AAPL closes from one source (Finnhub, as used
   by the §6 deep dives).
2. Emit an attestation JSON (canonical, keys sorted, no whitespace)
   with the asset, the price, the source, and the timestamp, and
   sign its SHA-256 with a plain Schnorr signature under the oracle
   key.
3. Reject (do not sign) any price that is stale (older than the
   last close) or any attestation whose price would liquidate a
   position that the ledger shows above its line — the service
   attests prices, it does not decide liquidations.

**Acceptance:** the service produces a valid attestation for the
live closes; an independent verifier (the CLI) recomputes the hash,
checks the signature against the oracle public key, and checks the
price is fresh — all before any mint or burn proceeds.

### WP4 — CLI lifecycle driver and local ledger

Implement the Phase 1 subset of WHITEPAPER.md §4 as a Python CLI
plus a local ledger.

1. Commands: `lock`, `mint`, `burn`, `release`, `liquidate`
   (manual), `status`. Each command moves the vault through exactly
   the states in the lifecycle (`PROPOSED → LOCKED → MINTED →
   BURNED → RELEASED`, with `LIQUIDATED` reachable only by the
   manual liquidation command); no other transition is possible.
2. `mint` verifies the lock transaction is confirmed (1 confirmation
   on Signet, checked through the public API while the node is
   unsynced) before minting the qBTC accounting minus the 0.10%
   mint fee.
3. `burn` requires the hybrid authorisation (Schnorr + ML-DSA-65);
   `release` broadcasts the vault spend to the user's address.
4. The local ledger records vault state, qBTC supply, fees, the
   insurance fund balance (5% of synthetic supply target), and any
   haircut. It is accounting only; it never holds BTC.

**Acceptance:** a full manual cycle runs from the CLI with no
hand-edited state: lock → mint → burn → release, for mSPY and for
mAAPL. Every state transition is logged with the vault id, the
attestation, and the Signet transaction id.

### WP5 — End-to-end acceptance run on Signet

Execute the demo scenario live and compare against the simulation.

1. Mint US$ 10 of mSPY at the Class A 180% target (lock 37,895 sats)
   and US$ 10 of mAAPL at the same target (lock 37,895 sats); fund
   both vaults; activate.
2. Verify the on-chain lock amounts against `simulate.py` within
   1 satoshi.
3. Burn both positions and verify the release amounts (lock minus
   the 0.10% redeem fee) land at the user's address.
4. Run the ledger through the §3.4 survival rows for the demo
   positions: BTC −25% flat holds the 200% example exactly at the
   150% line; BTC −50% + asset +10% takes it to 90.91%.

**Acceptance:** the WHITEPAPER.md §3.4/§3.5 rows reproduce on Signet; the
mint/burn round trip completes with the PQC authorisation verified
(off-chain, per WP2); every Signet transaction id is recorded in
`RUNBOOK.md` with the expected vs actual lock and release amounts.

### WP6 — Simultaneous-shock and insurance-fund draw demonstration

Demonstrate the failure path that the fund exists for, on the local
ledger with a crafted attestation (no real crash is needed or wanted).

1. Craft an attestation for a simultaneous shock (BTC −50%, mSPY
   +10%) and run the liquidation through the ledger.
2. Verify the gap math: a 200% position falls to 90.91% — the vault
   holds less than the synthetic it backs, and the insurance fund
   pays the difference so redeemers are made whole, up to its size.
3. Verify the vault enters a defaulted state, not a settled one, and
   the fund draw is recorded as a draw on the ledger, not hidden.

**Acceptance:** the fund-draw path executes end to end on the ledger;
the §3.4 shock row matches `simulate.py` exactly; the draw is
visible in the ledger output.

### WP7 — Runbook, handover, and Phase 2 notes

Write down everything an independent builder needs to repeat WP5
and WP6.

1. `prototype/RUNBOOK.md`: prerequisites, key generation, faucet
   steps, every CLI command in order, expected output at each step,
   and the observed Signet transaction ids from the acceptance run.
2. A "known limitations" section: single oracle (not 7-of-11),
   manual liquidation, local ledger instead of a rollup, ML-DSA-65
   verified off-chain, proof-of-lock as txid + Merkle proof (not a
   ZK proof), node unsynced (public API for chain visibility), no
   audit.
3. A Phase 2 handover note: what changes when the rollup choice is
   made (the §9-style engine replaces the CLI/ledger; the vault and
   oracle code do not change), what the FROST threshold set needs
   (the attestation format is already threshold-ready — only the
   signer changes), and the open P2WSH-vs-Taproot question from
   WP2b. The note also records the funding lesson of §6: any Phase 2
   testnet mint must be sized to what its funding source can
   actually provide, or funded from a source larger than a faucet.

**Acceptance:** a builder who did not write the code can repeat the
acceptance run from the runbook alone; the handover note names the
exact files that Phase 2 will replace.

## 6. Sequencing and effort

Work packages run in order; WP2, WP2b, and WP3 are independent of
each other and can proceed in parallel once WP1 is done. WP4 needs
WP2 and WP3. WP5 needs WP4. WP6 needs WP4. WP7 is written as the
work lands and finished last.

| Package | Depends on | Rough size (planning estimate, not a commitment) |
|---|---|---|
| WP1 Signet environment (shared) | — | Done on tooling; funding is the blocker |
| WP2 Vault terms + MuSig2 | WP1 | Largest package; MuSig2 + ML-DSA-65 are the hard parts |
| WP2b P2WSH variant | WP1, WP2 | Half a day |
| WP3 Oracle service | WP1 | One day |
| WP4 CLI + ledger | WP2, WP3 | Two days |
| WP5 Acceptance run | WP4 | One day plus Signet confirmation waits |
| WP6 Shock demo | WP4 | Half a day |
| WP7 Runbook + handover | WP1–WP6 | Half a day |

Sizes are rough planning estimates for a single builder who already
knows Rust and Bitcoin transaction construction. The honest
uncertainty is WP2: if the MuSig2 or ML-DSA-65 library does not
reproduce the WHITEPAPER.md §3.4/§3.5 rows within 1 satoshi, WP2 grows — that is the
first thing to test, before building the CLI around it.

## 7. Risks and mitigations

| Risk | Effect | Mitigation |
|---|---|---|
| MuSig2 / ML-DSA-65 library does not match the WHITEPAPER.md §3.4/§3.5 rows | WP2 stalls; a custom vault stack is a large job | Test each library against the §3.4/§3.5 rows first, before any CLI work. If one fails, evaluate alternatives and report before proceeding. |
| Signet faucet is dry, rate-limited, or captcha-blocked | WP1/WP5 cannot fund vaults | Request coins early; keep a small reserve of test coins; note that faucet availability is outside the project's control. The demo mint is sized to the faucet (§6), so a few requests fund the whole acceptance run. |
| VM egress blocks Bitcoin P2P (confirmed) | Local node never syncs; chain visibility depends on a third-party API | Accept the "offline node + public API" mode for the prototype (the SATD plan §3 allows a public endpoint). Do not silently substitute another network or real funds. |
| Oracle price source outage | Attestation degrades | Phase 1 has one source and one signer; an outage pauses the acceptance run, it does not corrupt it. The 7-of-11 set in Phase 2 is the real fix. |
| ML-DSA-65 lives off-chain in Phase 1 | The PQC authorisation is verified, but not by L1 | Stated plainly in WP2 and WP7: no L1 spend can verify ML-DSA-65 until Bitcoin adopts PQC addresses. The rollup verifies it in Phase 2. |
| Signet reorganizations | A lock confirmation is undone | 1 confirmation is the Phase 1 rule; the acceptance run records confirmation depth, and any reorg is logged as an incident, not silently retried. |
| Operator key handling on a shared machine | Testnet keys leak (valueless, but bad practice) | Fresh keys, local generation, never reused on mainnet, documented in the runbook. |

## 8. Exit criteria (Phase 1 is done when all of these hold)

From ROADMAP.md Phase 1, made measurable:

1. A full mint → burn round trip executes on Signet for mSPY and
   mAAPL, driven by the CLI, with the lock and release amounts
   reproducing `simulate.py` within 1 satoshi and the PQC
   authorisation verified.
2. Every row in WHITEPAPER.md §3.4 and §3.5 reproduces on Signet
   (lock amounts) and on the ledger (collateral ratios after moves).
3. The insurance-fund draw path is demonstrated on a simulated
   simultaneous shock (WP6), with the fund payment and the haircut
   recorded on the ledger.
4. The P2WSH variant is built and measured (WP2b), with the
   comparison table in the runbook.
5. `RUNBOOK.md` lets an independent builder repeat the acceptance run.
6. No real BTC moved at any point; no mainnet transaction exists; no
   token was created.
7. All code and docs are in the repo, tests pass, and the batch is
   ready for review — Phase 2 starts only after these criteria are
   met and the rollup decision is made.

## 9. Verification note

Every number in this plan was reproduced from `simulate.py` before
writing (section (i), `python3 simulate.py`, exit 0; 78 tests pass):

- Canonical mint: `btc_to_lock(10000, 1.80)` = **0.378947 BTC**
  (37,894,737 sats) at the Class A 180% target; at the generic 200%
  example `btc_to_lock(10000, 2.00)` = **0.421053 BTC**
  (WHITEPAPER.md §3.5).
- Demo mints: US$ 10 at 180% = **37,895 sats**; US$ 100 at 180% =
  **378,947 sats**.
- One whole share at the live 8 Dec closes: 1 mSPY (US$ 724.36) at
  180% = **2,744,943 sats**; 1 mAAPL (US$ 354.05) at 180% =
  **1,341,663 sats**.
- Faucet arithmetic: the canonical mint needs **3,790** requests at
  the 10,000-sat maximum rate and **37,895** at the 1,000-sat minimum
  — unfundable. The US$ 10 demo needs **4** requests at the maximum
  rate and **38** at the minimum; a single Babylon Discord request
  (102,000 sats) covers it. The US$ 100 demo needs **38** requests
  at the maximum rate and **4** Babylon requests.
- Survival rows: `cr_after(2.00, -0.25, 0.00)` = **1.50** (exactly at
  the line); `cr_after(2.00, -0.50, 0.10)` = **0.9090909091**
  (90.91%, undercollateralized); `max_survivable_btc_drop(1.80,
  1.50)` = **16.67%**.
- Environment (verified 2026-12-10, this run): the shared check
  script is green; Bitcoin Core 32.1.0 GPG-verified (2 good
  signatures) with SHA256 `OK`; Rust 1.100.1; node running, Signet,
  blocks 0, 0 peers; mempool.space Signet tip **334,546**; SATD
  wallets loaded with zero balance; faucet still blocked on its
  Turnstile captcha (needs a browser — Álesson was already asked
  for the faucet coins by the BTCDOWN loop).

Re-run with `python3 simulate.py` and
`python3 -m unittest discover -s tests`. An implementation must
reproduce the WHITEPAPER.md §3.4/§3.5 rows in integer satoshi arithmetic within 1 satoshi;
the Python simulation uses floats for readability and is the
reference, not the implementation.

Rust reproduction (2026-12-10, `prototype/`): `cargo test`
passes 15/15 — `VaultTerms` reproduces the section (i) figures
exactly (canonical 37,894,737 sats; demo 37,895; 1 mSPY 2,744,943;
1 mAAPL 1,341,663) and the §3.4 survival rows (200% → 150.00%
after BTC −25% flat; 90.91% after BTC −50% + asset +10%), and the
MuSig2 aggregate key is deterministic and order-independent after
the wrapper sorts the keys. `cargo clippy --all-targets` clean,
`cargo fmt --check` clean. The Taproot tweak is computed two ways
(`bitcoin` crate `TaprootSpendInfo` and a manual tagged-hash +
`secp256k1` tweak-add) and both reproduce the BIP 341 wallet test
vector exactly (key-path-only case: internal key
`d6889cb0…a961d`, tweak `b86e7be8…c6c70`, output key
`53a1f6e4…da343`, mainnet address
`bc1p2wsldez5mud2yam29q22wgfh9439spgduvct83k3pm50fcxa5dps59h4z5`);
`funding_address` returns a bech32m P2TR address (`tb1p…`, 62
chars on Signet).
