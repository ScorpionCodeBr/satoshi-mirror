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
  a decision for the project owner; Phase 1 has no rollup.
- The perpetuals leverage cap, the launch asset order, pooled vs
  per-class insurance fund, the qBTC emergency-pause trigger policy,
  and the listing-bond size — all decisions for the project owner; Phase 1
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
      clawback.rs            # delay-plus-clawback vault (WP2c)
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

**Update 2026-12-10 (Mirror loop, third slice):** the release spend
is built and signed offline in `prototype/vault/src/release.rs` —
7 new Rust tests, 22 total, clippy clean, fmt clean.
`build_release_tx` makes the 1-in/1-out key-path spend of the vault
UTXO (output = lock − 10 bps redeem fee − on-chain fee, measured
from the real 111 vB signed shape at the fee rate; demo 37,895 →
37,857 → **36,747 sats** to the user at 10 sat/vB; canonical
37,894,737 → 37,856,842 → **37,855,732 sats**);
`release_sighash` is the BIP 341 key-spend sighash; `sign_release`
runs the two-party MuSig2 session under the TapTweak-applied
context, and the signature verifies against the Taproot output key
(and fails against the untweaked aggregate); `attach_signature`
sets the single 64-byte witness. The `musig2` crate adjusts each
signer's secret share for the x-only tweak internally — verified
by the tests, not assumed. The lock transaction's *broadcast* is
still gated on faucet coins, but the spend path no longer is: the
release transaction is fully built, signed, and verified offline.
Still to do: the ML-DSA-65 half, the on-Signet funding (needs
faucet coins), and the lock-transaction verification in the CLI.

**Update 2026-12-11 (Mirror loop, fourth slice):** the ML-DSA-65
half is done in `prototype/vault/src/pqc.rs` — 10 new Rust tests,
39 total, clippy clean, fmt clean. The hybrid authorisation (step 4)
is built on the RustCrypto `ml-dsa` 0.1.3 crate (FIPS 204 ML-DSA-65:
32-byte seed, 1,952-byte public key, 3,309-byte signature). Keygen
and deterministic signing reproduce the independent Wycheproof
vector exactly (`mldsa_65_sign_seed_test.json`, group 0, tcId 1,
fetched 2026-12-11: seed `2a`×32, message `"Hello world"`, empty
context) — the implementation is pinned against a standard vector
set, not just against itself. The signed message is the SHA-256
digest of a canonical encoding of the vault terms, so a signature
binds every term field; the tests pin that changing any single field
(asset, value, ratio, price, timestamp) invalidates it, and that a
mint signature is not a burn authorisation. The burn message binds
the vault id and the release amount; the release destination is
bound by the Schnorr signature over the BIP 341 sighash, not by
this message. A keypair is fully determined by its 32-byte seed, so
the CLI stores the seed and rebuilds the keypair from it. Invalid
signature encodings are rejected at decode. The ML-DSA-65 half is
generated and verified off-chain in Phase 1 — no L1 spend can
verify it until Bitcoin adopts a post-quantum signature opcode.
Still to do: the on-Signet funding (needs faucet coins), and the
lock-transaction verification in the CLI (WP4).

1. `VaultTerms` struct with every field the plan needs (`vault_id`
   is the canonical domain-separated hash over owner pubkey, asset,
   minted value, collateral ratio, BTC price, lock amount, creation
   time and a 16-byte uniqueness nonce — `derive_vault_id`, identical
   in `terms.rs` and `ledger.py`, golden-vector pinned in both;
   unified 2026-12-11, see WP4 status), asset, minted value,
   collateral ratio, lock amount in satoshis, mint/redeem fees 10 bps.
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

**Status 2026-12-11 (Mirror loop, WP2b built — code-complete,
on-Signet acceptance still gated on faucet coins).**
`prototype/vault/src/p2wsh.rs`, 7 new Rust tests, 29 total, clippy
clean, fmt clean. The variant is a 2-of-2 ECDSA multisig, `OP_2
<pk1> <pk2> OP_2 OP_CHECKMULTISIG` (71-byte witness script, keys
BIP 67 sorted) — **not** a MuSig2 vault: SegWit v0 has no Schnorr,
so a MuSig2 signature would fail consensus in a P2WSH script (see
`prototype/README.md`). The lock math is identical to the Taproot
vault (same 37,895 sats for the US$ 10 demo mint); the address
(`tb1q…`, 62 chars) commits only to `sha256(script)` and the tests
pin that neither key appears in the scriptPubKey, while the Taproot
scriptPubKey embeds its output key directly. The BIP 143 sighash
is computed two ways (`bitcoin` crate + a manual implementation)
and the tests require them to agree; each ECDSA signature verifies
against its own party's key and no other. Measured cost of the
switch at 10 sat/vB: the signed release is 149–150 vB (fee
measured at the 72-byte DER ceiling) vs the Taproot 111 vB, so the
demo release is 36,357 sats to the user instead of 36,747
(−390 sats) and the canonical release 37,855,342 instead of
37,855,732. The remaining hole is documented honestly: at spend
time the keys appear in the mempool, so hiding buys time, not
immunity. Making P2WSH the default vault is the project owner's decision
(SOTA memo R1) and is not taken here.

### WP2c — Delay-plus-clawback vault (mempool-race defence)

Implement the SOTA memo's R2 (`research/sota-quantum-custody.md`
§2.2): the WP2b P2WSH variant hides the keys until spend, but at
spend time they appear in the mempool and a fast quantum attacker
can race the legitimate spend. WP2c makes a withdrawal take two
steps through a staging output — a final path (the same 2-of-2,
BIP 68-delayed by `OP_CHECKSEQUENCEVERIFY`) and a clawback path
(a single recovery key, immediate, to a cold recovery address).
The trigger, clawback and final transactions are pre-signed at
vault creation (Bishop/Revault pattern), so no soft fork is
needed; CTV/CCV would express the same pattern without
pre-signing if they ever activate.

**Status 2026-12-15 (Mirror loop, WP2c built offline, then
operator surface + checked broadcast + clawback leg of the
on-Signet acceptance closed; final leg waiting out its delay;
CPFP anchor added to the clawback).**
`prototype/vault/src/clawback.rs`,
10 new Rust tests (72 total), clippy and fmt clean. The staging
script is `OP_IF <delay> OP_CHECKSEQUENCEVERIFY OP_DROP OP_2
<pk1> <pk2> OP_2 OP_CHECKMULTISIG OP_ELSE <recovery_pk>
OP_CHECKSIG OP_ENDIF` (114 bytes at a 144-block delay; keys
BIP 67 sorted, delay minimally encoded). `presign_clawback_vault`
signs the whole chain at creation: clawback and final spend the
trigger's output, so their outpoint is fixed once the trigger is
signed at creation: clawback and final spend the
trigger's output, so their outpoint is fixed once the trigger is
signed and the recovery key can go back offline. The clawback
carries a CPFP anchor output (vout 1, 330 sats — the P2WSH dust
floor — to a 1-of-3 script over the vault and recovery keys):
pre-signed fees are fixed at creation, and a clawback stuck in
a fee spike while the delay runs out is the dangerous case, so
any holder can spend the anchor with a high-fee child and pull
it into a block, without bringing the cold recovery key online
and without an anyone-can-spend output a griefer could burn to
consume the bump hook. The trigger and final get no anchor: a
slow trigger only lengthens the window (the delay counts from
its confirmation) and a slow final only delays completion
while the clawback path stays open. Measured at 10 sat/vB on
the 37,895-sat demo vault (fees at the 72-byte DER ceiling):
trigger 150 vB pays 36,395 to staging; clawback 173 vB pays
34,335 to recovery plus the 330-sat anchor; final 149 vB pays
34,905 to the destination — the anchor makes recovering the
dearer hop, and the numbers say so plainly. The delay
is a parameter with a 6-block floor (hours minimum against a
minutes-scale key derivation) and the BIP 68 65,535-block cap;
its actual value and the watcher duty are the project owner's
open decisions (SOTA memo §6.2/§6.3) and are not taken here.
Stated limits: pre-signed fees are fixed at creation (the
clawback's CPFP anchor is the mitigation, and it costs 330 sats
plus 43 vB on every recovery, bumped or not); the recovery key
is a single key
that must stay colder than the vault keys; an unwatched delay
protects nothing. The operator surface is `mirror-vault
clawback-presign` (user+HP+recovery secrets on stdin, recovery
key refused if it shares an x-coordinate with a vault key,
whole chain self-verified from the witness bytes, anchor
output included; stdout ends with the anchor value and script)
and the checked broadcast path is
`signet.broadcast_clawback_trigger_tx`
/ `signet.broadcast_staging_spend_tx` (staging script, branch
selector, sequence, delay push minimality, the clawback's
anchor value and 1-of-3 script, and every ECDSA signature
judged locally before the POST; the fee cap excludes the
anchor, which returns to whoever bumps; 8 new Python tests,
583 total). On-Signet acceptance, two fresh 12,000-sat vaults
at 2 sat/vB with the 6-block delay floor as a test parameter
(not the owner's chosen value), both chains pre-signed before
their locks broadcast: clawback leg closed — lock `0c0a740f…`
confirmed block 335322, trigger `da0647bb…` paid 11,700 to
staging and clawback `1797a42c…` paid 11,440 to recovery, both
confirmed block 335323, six blocks before the final path could
become valid (that acceptance chain predates the anchor; the
anchor shape is cross-validated offline, CLI against checked
validator, and rides the next presigned chain); final leg in
flight — lock `c368c7bc…` block 335322, trigger `e4e454b1…`
paid 11,700 to staging block 335323, presigned final
`2d76d272…` (pays 11,402) broadcasts once the delay elapses
(Signet tip still 335323 at the anchor round — slow blocks,
watcher running). WP2c acceptance closes when that final
confirms.

### WP3 — Single-oracle attestation service

Implement the Phase 1 subset of ORACLE_SPEC.md with one signer.

1. Fetch the SPY and AAPL closes from one source (Finnhub, as used
   by the §6 deep dives).
2. Emit an attestation JSON (canonical, keys sorted, no whitespace)
   with the asset, the price, the source, and the timestamp, and
   sign its SHA-256 with a plain Schnorr signature under the oracle
   key.
3. Reject (do not sign) any price that is stale, expired, or
   future-dated. CORRECTION 2026-12-11: the original step 3 also
   asked the service to refuse a price that would liquidate a
   position — that premise is rejected. It couples the price
   source to ledger state and gives the oracle a veto over
   truthful prices exactly in a crash. The service attests
   prices; liquidation is the ledger's decision on a verified
   attestation.

**Acceptance:** the service produces a valid attestation for the
live closes; an independent verifier (the CLI) recomputes the hash,
checks the signature against the oracle public key, and checks the
price is fresh — all before any mint or burn proceeds.

**Status 2026-12-11 (Mirror loop, WP3 COMPLETE — live fetch built
and first live attestations emitted; see the update at the end of
this section). First slice:**
`prototype/vault/src/oracle.rs`, 9 new Rust tests, 48 total,
clippy + fmt clean. The payload is canonical JSON (keys sorted, no
whitespace, integer USD cents, `schema` field as domain
separator, price kind — official close vs TWAP with its window —
inside the payload per ORACLE_SPEC.md section 4), signed with
plain BIP 340 Schnorr over its SHA-256. The format is
threshold-ready: a FROST 7-of-11 signature is a BIP 340 signature,
so Phase 2 changes the pinned key, not the verifier
(`research/sota-oracles.md` section 1.1). Bounded staleness (R3)
and published dispersion (R4) are in the format now:
`observed_at_unix`/`expires_at_unix` with freshness gates on both
signing and verification (max age is caller policy per asset
class; 60 s clock-skew allowance), and `confidence_bps` where 0 =
unknown dispersion (the honest single-source value) and fails
any verifier policy that sets a cap. Assets are allowlisted to
mSPY/mAAPL/BTCUSD — a new asset is a listing decision, not a
string. The 1% corroboration rule (ORACLE_SPEC.md sections 2/5)
is implemented as integer deviation math. Verification is pinned
against the independent BIP 340 test vector 0. Library finding:
`secp256k1` 0.31 without `rand` signs via
`sign_schnorr_with_aux_rand` over a byte slice, so the caller
supplies fresh BIP 340 aux randomness. **Second slice DONE
2026-12-11:** `prototype/oracle_fetch.py` +
`tests/test_oracle_fetch.py`, 12 new Python tests (117 total).
Finnhub needs a key this machine does not have and Stooq's CSV
endpoint answered with a JavaScript bot-wall, so the live source
is the Nasdaq historical-quote API (payload slug `nasdaq` — the
payload never claims a source it did not use; its 8 Dec 2026
closes, SPY US$ 724.36 / AAPL US$ 354.05, match
ASSET_REGISTRY.md exactly). Pure-Python BIP 340 signing pinned
against test vector 0; oracle test key outside the repo, mode
0600, group/other-readable key files refused. First live
attestations 11 Dec 2026: 10 Dec closes mSPY US$ 703.50, mAAPL
US$ 341.43, verified through the ledger's independent verifier —
the acceptance criterion above is met. `observed_at_unix` is
the 16:00 ET close, never the fetch time (fetch-time stamping
would launder a day-old price into a fresh one); consequence: a
Friday close is ~65.5h old at Monday's open, so the ledger's
flat 24h `max_age_secs` refused official-close attestations all
weekend. **Kind-aware freshness DONE 2026-12-11** (next loop
run): `default_max_age_secs` in both `ledger.py` and `oracle.rs`
— official close 96h (equal to the signer's expiry, so a Friday
close mints on Monday and a >96h holiday stretch fails both
gates), TWAP window + 300s grace (1-minute TWAP: 6 minutes), and
BTCUSD official-close refused outright in both implementations
(BTC trades 24/7; the collateral leg must be a live TWAP, so in
a liquidation the leg that moves around the clock is the one
that must be fresh). The Python verifier's field validation now
matches `oracle.rs::Attestation::new` exactly (kind/window
consistency, confidence range, source slug, expiry after
observation) — before this, Python accepted correctly-signed
payloads the Rust signer cannot produce. 119 Python tests, 49
Rust tests, clippy + fmt clean. Phase 1 compromise recorded in
ORACLE_SPEC.md section 4: execution on the close until a TWAP
feed exists. Single source, so `confidence_bps: 0` and
capped-dispersion policies refuse these attestations by design.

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

**Status 2026-12-11 (Mirror loop, WP4 slice 2b built — lock is
chain-checked and the ML-DSA-65 burn half is verified through the
Rust `mirror-mldsa` binary, fail-closed; release broadcast
remains, gated on faucet coins).**
`prototype/signet.py` + `tests/test_signet.py`, 15 new Python
tests, 105 total: `lock-chain` verifies the lock transaction
through the public Signet API (confirmations derived from the
tip, exactly one vault UTXO — split locks refused because the
release spend is 1-input — value/script-type/txid checked,
mainnet addresses refused), verified live against tip 334,714
and a real P2TR output in that block. A public API is a trusted
third party; the evidence records `source: mempool.space-signet`
and Phase 2 must not rely on it. Earlier status (first slice):
`prototype/ledger.py` + `tests/test_ledger.py`, 12 new Python
tests, 90 total. The state
machine, integer math, attestation verification (pure-Python BIP
340, canonical JSON byte-identical to `oracle.rs`), insurance-fund
accounting (5% target, draw before haircut) and the WP6 shock row
(200% -> 9,091 bps, DEFAULTED when the fund cannot cover the gap)
all run and are tested offline. Slice 2b (2026-12-11) wired
ML-DSA-65 verification of the burn: `prototype/mldsa.py` delegates
to the Rust `mirror-mldsa` binary (same `pqc.rs` verifier, hex
over stdin), the burn digest is byte-identical to `pqc.rs`, and a
missing binary / missing pinned pubkey / bad signature refuses
the burn — `mldsa_verified: false` can no longer be recorded.
**Vault-id unification DONE 2026-12-11** (next loop run): one
canonical `derive_vault_id` in both `terms.rs` and `ledger.py` —
domain-separated (`SATOSHI-MIRROR/VAULT-ID/v1`), length-prefixed
asset, every term bound (owner key, asset, value, collateral ratio,
BTC price, lock sats, creation time) plus a 16-byte proposer nonce.
Neither old encoding could simply win: the Rust one omitted ratio/
price/lock (economically different vaults, same id) and had no
uniqueness term (identical same-second proposals would collide and
the ledger dict would silently overwrite a live record); the ledger
one had no owner key. `propose` now requires the owner's compressed
pubkey (CLI argument; `--nonce` optional, random by default, always
recorded), a duplicate id is refused with state unchanged, and burn
refuses a valid Schnorr signature from any key but the recorded
owner. Golden vector pinned in both languages (demo terms, generator
key, nonce `00..0f` -> `64e16cea…e1f`). 131 Python tests (+5), 50
Rust (+1), clippy + fmt clean, `simulate.py` exit 0. **Release
chain-verification DONE 2026-12-11** (next loop run):
`verify_release_tx` in `signet.py` + `Ledger.release_verified` /
CLI `release-chain` — the release must spend this vault's lock
UTXO in the exact 1-in/1-out shape, pay the user's Signet
address, and decompose exactly (paid + capped on-chain fee =
nominal release; demo 36,747 + 1,110 = 37,857, redeem fee 38,
miner fee 1,148); the ledger books the paid amount and refuses
without chain-checked lock evidence. Before this, any 64-hex txid
closed a burned vault and the nominal release was booked instead
of the amount received. 12 new Python tests (143 total),
`simulate.py` exit 0. **Release broadcast DONE 2026-12-11**
(next loop run, WP4 slice 2d): `validate_raw_release_tx` /
`broadcast_release_tx` in `signet.py` + `Ledger.
record_release_broadcast` / CLI `release-broadcast [--dry-run]` —
the raw signed Taproot release is parsed and checked locally
before anything is sent (exact `release.rs` shape, lock UTXO,
user script from a checksum-verified bech32/bech32m decode, exact
fee decomposition under the cap, witness signature verified
against the vault output key over the BIP 341 sighash computed in
Python); broadcast POSTs only to a Signet API base (mainnet base
refused pre-network, no verifier = no broadcast) and the API must
echo the locally computed txid. The ledger records the broadcast
and stays BURNED; `release-chain` must confirm that same txid to
close the vault, and a second different release txid is refused
(no RBF at sequence MAX). Scope: Taproot key-path release; the
WP2b P2WSH witness shape is not broadcast by this code. 10 new
Python tests (153 total), `simulate.py` exit 0, CLI dry-run smoke
OK. A real broadcast still needs faucet coins for a funded vault.
**Lock broadcast DONE 2026-12-11** (next loop run, WP4 slice 2e):
`validate_raw_lock_tx` / `broadcast_lock_tx` in `signet.py` +
`Ledger.record_lock_broadcast` / CLI `lock-broadcast [--dry-run]`
— the funding-side mirror of slice 2d. The signed lock tx is
parsed and checked locally before anything is sent: exactly one
output to the vault script (P2TR or WP2b P2WSH; a P2WPKH-shaped
"vault" is refused) holding at least the required lock, positive
outputs only, no duplicated or coinbase-shaped inputs, a
signature-shaped scriptSig/witness on every input. Honest limit:
funding signatures are not verified (the prevouts are the user's
wallet's, unknown here; evidence records
`signatures_verified: false`) — the Signet API/node is the
validity check. The BIP 125 RBF signal is recorded but not
trusted: Core relays full-RBF replacements regardless of the
signal since v28, so the ledger stays PROPOSED after broadcast
and `lock-chain` must confirm that same txid/vout/value/address
to lock the vault; a different confirmed funding tx (replacement
or operator error) is refused, as is a second different broadcast
txid. 9 new Python tests (162 total), `simulate.py` exit 0, CLI
dry-run smoke OK. **Merkle proof-of-lock DONE 2026-12-11** (next
loop run, WP4 slice 2f): `verify_merkle_proof` /
`fetch_merkle_proof_evidence` in `signet.py` — the WP2 step 3
proof-of-lock. Fetched lock/release evidence must carry an
Electrum-format inclusion proof (`/tx/:txid/merkle-proof`) folded
locally with double SHA-256 to the Merkle root of the 80-byte
block header (`/block/:hash/header`), with the header hash pinned
to the tx-status hash and cross-checked against
`/block-height/:height`, so the three API answers must name one
block and the API cannot invent a confirmed lock for a header it
did not also fabricate. Odd-level duplicate-last siblings are
accepted (legitimate Bitcoin shape); malformed branches, pos
beyond the branch, wrong header hash/height, and a mainnet API
base are refused pre-network where applicable. Honest limit:
which header is in the best chain is still API-trusted (no
header-chain validation; Signet headers carry no meaningful
proof-of-work) — Phase 2 needs a self-hosted node or header-chain
validation. Verified live the same run against Signet block
334,758 (388 transactions; proofs for positions 0, 194 and 387
all fold to the header root). 6 new Python tests (168 total),
`simulate.py` exit 0. The acceptance criterion above is not met
until a full cycle runs against Signet. **Mint hybrid
authorisation DONE 2026-12-11** (next loop run): premise check
found WP2 step 4 half-built — `pqc.rs` claimed the ledger refuses
a mint without a valid ML-DSA-65 signature, but `Ledger.mint`
verified neither half, so a fresh oracle attestation alone minted
against anyone's locked vault. Now mint requires both halves,
fail-closed, exactly like burn: owner Schnorr over
`ledger.mint_message` (vault id + asset + value + required lock;
new `mirror-vault mint-sign`) and ML-DSA-65 over
`mldsa.mint_digest` (every term field, byte-identical to
`pqc.rs::mint_authorisation_message`; new `mldsa.py mint-digest`
operator command), recorded as `mint_authorisation`. The WP6 demo
now signs/verifies the real ML-DSA-65 half through the Rust binary
and refuses to mint without it. 6 new Python tests (198 total),
50 Rust, clippy + fmt clean, `simulate.py` exit 0. WP5 remains
blocked only on faucet coins. **Unverified-provenance guard DONE
2026-12-11** (next loop run): the plain CLI lock/release booked
any 64-hex txid with caller-supplied numbers, indistinguishable
in `status()` from a chain-checked acceptance round trip — a
fake WP5 would have looked exactly like a real one. Plain
lock/release now require `--unverified-offline`, are recorded
with `lock/release_chain_verified: false`, and `status()` lists
`unverified_lock/release_vaults` (legacy records: recorded
tests (201 total), `simulate.py` exit 0. **Vault-address binding
DONE 2026-12-11** (next loop run): premise check found the ledger
never recorded the HP key, so `lock-chain` accepted a confirmed
payment of the right amount to ANY `tb1p...` address — including
a single-signature wallet the user controls alone, with no 2-of-2
backing — and minted against it like a real vault lock. `propose`
now takes both party keys (CLI requires the HP key), derives the
one funding address itself in pure Python (BIP 327 MuSig2 KeyAgg
with the second-key coefficient rule + BIP 341 TapTweak + BIP 350
bech32m, pinned byte-for-byte against the Rust `mirror-vault
address` output for the secret-1/secret-2 keys: aggregate
`3b46d262...`, address `tb1p405nwnn...`), and records it on the
vault; `lock_verified` / `record_lock_broadcast` refuse evidence
paying any other address and refuse vaults proposed without an HP
key (listed as `unbound_vaults` in `status()`), the CLI refuses a
mismatched address before any network call, and the release chain
paths refuse evidence naming a non-bound address. Same key twice
(a 1-of-1 in 2-of-2 costume) and non-point keys are refused at
propose. 5 new Python tests (206 total), `simulate.py` exit 0.
WP5 remains blocked only on faucet coins. **Payout-address
binding DONE 2026-12-11** (next loop run): the symmetric hole —
the burn authorisation binds the release amount, not its
destination, so `release_verified` / `record_release_broadcast`
accepted any `tb1...` address as the user being paid, the HP's
wallet included, and the CLI broadcast before the ledger could
refuse the booking. `propose` derives the owner's payout
addresses from the recorded owner key (P2WPKH + P2TR, pure
Python with a RIPEMD-160 fallback, pinned against the Rust
`mirror-vault pubkey` secret-1 output `tb1qw508...`), both
release paths refuse any other destination, and the CLI checks
before any network call. 4 new Python tests (210 total),
`simulate.py` exit 0. WP5 remains blocked only on faucet coins.
**UTXO-uniqueness guard DONE 2026-12-11** (next loop run): the
same confirmed lock output could be booked against a second
vault and minted against twice -- backing counted twice. One
`(txid, vout)` now backs one vault (booked lock, chain evidence
and broadcast reservation alike; a different output of the same
tx stays legal; a plain lock names no vout and speaks for its
whole tx), one release tx closes one vault, lock/release txid
recycling across vaults is refused, and `status()` flags
`duplicate_lock_utxos` / `duplicate_release_txids` in pre-guard
or hand-edited state. 3 new Python tests (213 total),
`simulate.py` exit 0. WP5 remains blocked only on faucet coins.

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

**Status 2026-12-11 (Mirror loop, operator CLI built — WP5 now
blocked only on faucet coins).** The vault library could derive
the funding address and sign the release, but no command exposed
either, so the acceptance run was un-runnable even funded. New
Rust binary `prototype/vault/src/bin/mirror-vault.rs`:
`pubkey`, `address` (aggregate, Taproot output key, Signet P2TR
and P2WSH funding addresses, order-independent), `burn-sign`
(Schnorr half over the ledger's canonical burn message), and
`release-sign` (two-party MuSig2 release, BIP 327 sorting,
fresh /dev/urandom nonce seeds — no flag to supply one, since
nonce-seed reuse leaks the key — mainnet user address refused
by address type, signature self-verified against the Taproot
output key before emitting). Secrets travel on stdin only,
never argv. Cross-checked against the Python side, not just
itself: the burn signature verifies under `ledger.bip340_verify`
over the canonical message, and the signed release passes
`signet.validate_raw_release_tx` with signature verification
(demo lock 37,895 sats to the P2WPKH `mirror-user` address:
99 vB signed spend, 990-sat fee at 10 sat/vB, 36,867 paid —
the 111 vB / 1,110 figure assumes a P2TR user address).
6 new Python tests (179 total), `simulate.py` exit 0.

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

**Status 2026-12-11 (Mirror loop, WP6 DONE locally — acceptance met
on the ledger; WP5 on Signet remains faucet-gated).** Building the
demo surfaced a spec/code divergence: WHITEPAPER.md's fee table
routes 50% of mint/redeem fees to the insurance fund, but the
ledger collected 100% as generic fees and the fund was seeded only
by hand — the adversarial review's "fund does not refill" finding,
in code. Fixed: `split_fee`/`_collect_fee` in `ledger.py` route
50% of every mint/redeem fee to the fund (odd cent to the fund),
`status` reports insurance/treasury fee totals and the shortfall
against the 5% target, and pre-split state files backfill.
`prototype/wp6_shock_demo.py` runs the acceptance row end to end:
US$ 10,000 mSPY at 200%, fund exactly at the 5% target
(US$ 499.50 — of which the mint fee contributed US$ 5.00 and the
operator seeded US$ 494.50; fees alone need ~100x supply turnover
to fill a 5% fund, so a young fund is seeded or below target),
BTC −50% + mSPY +10% → CR 9,091 bps, gap US$ 999.92, fund draw
US$ 499.50, haircut US$ 500.42 (5.01% of supply, matching
`simulate.py` section (d)), vault DEFAULTED, draw and haircut
visible in `status`. A test pins the ledger CR to
`simulate.cr_after(2.00, -0.50, +0.10)` exactly. 5 new Python
tests (173 total), `simulate.py` exit 0, demo exit 0.
**Seized-collateral booking DONE 2026-12-12** (Mirror loop,
local, upload freeze): the WP6 default left the lock UTXO
flagged unsettled with no ledger path to clear it.
`signet.verify_seizure_tx` + `Ledger.seizure_verified` + CLI
`seizure-chain` book the confirmed disposition spend of a
LIQUIDATED/DEFAULTED vault, outputs verbatim (destination split
is unsettled policy), refusing the timelocked refund shape, a
vault-address output, an over-cap fee, and the recorded refund
txid; both status flags clear on booking. Signing/broadcasting
the seizure spend is not built yet. 6 new Python tests (250
total), `simulate.py` exit 0.
**Seizure signing/broadcast DONE 2026-12-12** (local, upload
freeze): `build_seizure_tx` + `mirror-vault seizure-sign`
(fixed outputs + residual, full lock minus miner fee only,
dust/overcommit/vault-address/mainnet refused),
`signet.validate_raw_seizure_tx` / `broadcast_seizure_tx`
(sighash over every output, default fee cap 10 sat/vB x
vsize), CLI `seizure-broadcast` (all ledger refusals pre-POST;
broadcast recorded, settlement still `seizure-chain` on the
same txid; `seizure_broadcast_unconfirmed_vaults` in
`status`). Cooperative only -- both keys must sign; a
refusing liquidated user needs the DLC CET path
(research/sota-dlc.md), not built. 7 new Python tests (257
total), 3 new Rust tests (57 total), clippy/fmt clean,
`simulate.py` exit 0. WP5 remains blocked only on faucet
coins.
**Oracle-key pinning DONE 2026-12-12** (local, upload
freeze): the "pinned" oracle key was per-call and the runbook
read it from the attestation JSON, so any self-declared signer
could mint/liquidate on fake prices. Pin now in ledger state
(`pin-oracle` + `oracle_fetch.py --pubkey-only`, out of band);
CLI mint/liquidate refuse unpinned or non-pinned keys,
rotation over an existing pin refused, signer recorded per
vault, `status()` flags `oracle_unpinned_vaults` /
`oracle_key_mismatch_vaults`. 6 new tests (263 total),
`simulate.py` exit 0. WP5 remains blocked only on faucet
coins.
**ML-DSA-65 key binding DONE 2026-12-12** (local, upload
freeze): the symmetric hole to oracle pinning -- the "pinned"
ML-DSA-65 verifying key was per-call, so any fresh keypair
signed and pinned itself and the post-quantum half added
nothing over the Schnorr half. `propose` binds the key's
SHA-256 fingerprint to the vault (CLI requires the key file),
mint/burn refuse any other key, CLI refuses unbound vaults,
`status()` flags `mldsa_unpinned_vaults` /
`mldsa_key_mismatch_vaults`; WP6 demo binds its real key at
propose. 4 new tests (267 total), `simulate.py` exit 0. WP5
remains blocked only on faucet coins.
**Refund-lead-at-mint DONE 2026-12-12** (local, upload
freeze): the refund's 6h minimum lead was checked only at
recording, while mint refused only an already-matured
locktime -- a vault could mint a minute before maturity and
the supply was born against collateral the user could spend
alone almost immediately. Mint now re-checks the same
`REFUND_MIN_LEAD_SECS` lead at issuance. 1 new test (268
total), `simulate.py` exit 0. WP5 remains blocked only on
faucet coins.
**Lock-unspent recheck at mint DONE 2026-12-12** (local,
upload freeze): premise check -- `lock-chain` proved the lock
UTXO at booking time, but mint could come hours or days later
and nothing re-asked the chain, so a cooperative spend, a
matured refund, or a reorg between booking and mint left
supply issued against backing that had already left,
undetectable until the release failed to confirm.
`signet.verify_lock_unspent` / `fetch_lock_unspent_evidence`
re-fetch the output's spend status and the lock tx's
confirmation status (the status leg catches a reorg-erased
lock, whose outspend lookup also reads unspent); the CLI mint
fetches it fail-closed -- an API failure refuses the mint, it
does not waive the check -- and now refuses a lock that was
never chain-checked at all. Evidence is recorded on the vault;
`status()` flags chain-locked mints without it
(`mint_lock_unspent_unchecked_vaults`). 9 new tests (277
total), `simulate.py` exit 0. WP5 remains blocked only on
faucet coins; burn/liquidate do not re-check the UTXO yet
(release-chain/seizure-chain still verify the spend itself).
**Lock-unspent recheck at burn/liquidate DONE 2026-12-12**
(local, upload freeze): the two exits trusted mint-time
state, so a lock spent since mint burned cleanly -- supply
destroyed, redeem fee charged, a release that can never
confirm, the user's claim record erased -- and liquidated
against phantom collateral, the draw/haircut sized from
`locked_sats` and the loss understated. One shared
`_require_lock_unspent` now gates mint/burn/liquidate; the
CLI fetches fresh evidence fail-closed at all three
(`_fetch_lock_unspent_or_refuse`) and refuses a
never-chain-checked lock before any network call; a spent
lock refuses state-unchanged as an incident, not a clean
exit (the expiry/incident policy itself stays open, Q6).
Evidence is recorded on the vault / liquidation record;
`status()` flags unchecked chain-locked exits
(`burn_lock_unspent_unchecked_vaults`,
`liquidation_lock_unspent_unchecked_vaults`). 4 new tests
(281 total), `simulate.py` exit 0. WP5 remains blocked only
on faucet coins.
**TWAP-window cap DONE 2026-12-12** (local, upload freeze):
ORACLE_SPEC.md section 3 defines 60s/300s TWAPs, but any positive
window verified and the freshness budget scales with the window,
so a 30-day "TWAP" laundered a month-old average into a fresh
price. `MAX_TWAP_WINDOW_SECS = 300` in `oracle.rs` construction,
Rust verification (public fields bypass `new`), and
`ledger.verify_attestation`; boundary 300s verifies, 301s and
30-day refuse. 282 Python tests (+1), 58 Rust (+1), clippy/fmt
clean, `simulate.py` exit 0. WP5 remains blocked only on faucet
coins.
**BTCUSD two-venue leg DONE 2026-12-12** (local, upload freeze):
premise check -- ORACLE_SPEC.md section 2 gives BTC/USD the
strongest diversity requirement (median of four venues; a
corrupted collateral leg corrupts every asset at once), but the
Phase 1 producer read Kraken alone and published
`confidence_bps: 0`, so one venue's bad print re-priced every
vault and the payload could not say how far apart the venues
were. `oracle_fetch.py BTCUSD` now reads Kraken per-minute
VWAPs and Coinbase per-minute closes (its public candles carry
no VWAP; asymmetry stated in the code) over the same five
completed minutes, attests the mean of the two venue TWAPs,
publishes their spread as `confidence_bps` (ceiling, floored
at 1 -- 0 means unknown), and emits nothing when the venues
disagree by more than 1%: with two sources there is no median
to discard an outlier against, so the round is skipped
(sections 2/5). Live check 12 Dec 2026: US$ 48,128.97, venue
spread 3 bps -- and the first live attempt exposed that
Coinbase without an explicit start/end window served candles
~4 minutes stale (newest start 272s old vs Kraken's 32s),
which the no-gaps rule refused; the window is now explicit.
The equity leg stays single-source `confidence_bps: 0`. 284
Python tests (+2), `simulate.py` exit 0. WP5 remains blocked
only on faucet coins.

**Equity two-source corroboration DONE 12 Dec 2026 (local,
upload freeze).** The symmetric gap to the BTCUSD slice: the
mSPY/mAAPL official-close leg was Nasdaq alone with
`confidence_bps: 0`, so any capped-dispersion verifier policy
refused the very attestations WP5 mints on, and one vendor's
bad print priced every vault. `oracle_fetch.py` now
corroborates the Nasdaq close against Yahoo Finance's
unadjusted close for the identical session (free, no key;
Stooq bot-walled 11 Dec and timed out 12 Dec; session date
read in America/New_York from the 09:30 ET timestamp, the
separate `adjclose` series never read, wrong
symbol/currency, null close, chart error, or a missing
session all refuse). The Nasdaq print is attested as-is --
an official close has one definition and a mean of two
vendor prints is a price neither published -- with the
spread as `confidence_bps` (ceiling, floored at 1) and
nothing emitted on >1% disagreement (sections 2/5: no median
to discard against). Live check 12 Dec 2026: the 11 Dec
closes agreed to the cent, SPY US$ 705.29 and AAPL
US$ 338.65, confidence 1 bp, source slug `nasdaq-yahoo`.
Honest limit, now stated in ORACLE_SPEC.md section 2: both
vendors report the same primary-exchange auction /
consolidated tape, so this is independence of vendor path,
not of price formation. 286 Python tests (+2),
`simulate.py` exit 0. WP5 remains blocked only on faucet
coins.

**Dispersion cap enforced at the consumer DONE 2026-12-12**
(local, upload freeze): premise check -- with both legs
publishing measured dispersion, the consumer still ignored it:
mint defaulted `max_confidence_bps` to None, the CLI never
passed one, and liquidate accepted none, so `confidence_bps`
5000 (or 0, unknown) minted and liquidated like a tight print.
`MAX_CONFIDENCE_BPS = 100` (ORACLE_SPEC.md sections 2/5) now
applies by default on both legs at mint and liquidate, may be
tightened but never widened, and the producer self-verifies
under the same cap; `status()` flags `wide_dispersion_vaults`
for pre-guard/hand-edited records. Burn takes no price and
never halts on dispersion (section 5). 291 Python tests (+5),
`simulate.py` exit 0. WP5 remains blocked only on faucet
coins.

**Class A target floor DONE 2026-12-12** (local, upload
freeze): premise check -- the 180% Class A target was a
default, not a floor. `Ledger.propose` and Rust
`VaultTerms::new` accepted any target above the 150%
liquidation line, so a 151% vault locked 31,789 sats for the
US$ 10 demo mint instead of 37,895: supply born with a
1-point buffer, and `thin_mint_vaults` compared against the
vault's own lowered target, so nothing flagged it. Both
implementations now refuse targets below 18,000 bps (higher
stays legal -- WP6 proposes 200%), and the thin-mint flag
floors at the Class A target for pre-guard/hand-edited
records. 292 Python tests (+1), 58 Rust, clippy/fmt clean,
`simulate.py` exit 0. WP5 remains blocked only on faucet
coins.

**Freshness budget cannot widen DONE 2026-12-12** (local,
upload freeze): premise check -- the kind-aware max age was
documented as the widest policy ("callers may pass a tighter
`max_age_secs`"), but neither implementation enforced it: an
explicit budget overrode the default, and `liquidate` shares
one budget across both legs, so passing the equity leg's 96h
verified a 3-day-old BTCUSD TWAP as fresh and a 365-day budget
verified a month-old official close (expiry is signer-chosen
and does not bound age). `_effective_max_age_secs` in
`ledger.py` and the cap in `oracle.rs::check_fresh` now refuse
or clamp any budget wider than the kind-aware default --
tightening still works, signing a stale price under a wide
budget refuses too -- and `status()` flags
`stale_attestation_vaults` for pre-guard/hand-edited records,
aged at consumption time from the transition log. 293 Python
tests (+1), 59 Rust (+1), clippy/fmt clean, `simulate.py`
exit 0. WP5 remains blocked only on faucet coins.

**Attestation provenance bound at the consumer DONE
2026-12-12** (local, upload freeze): premise check --
ORACLE_SPEC.md section 2 requires two sources per leg and
both producer legs emit the two-source slug, but the consumer
checked only the slug's shape: a correctly signed
single-vendor print (`nasdaq` / `kraken`) claiming
`confidence_bps` 1, or an equity TWAP from a hand-typed
source (no such Phase 1 feed exists), minted exactly like
the spec'd print (reproduced before the fix). The dispersion
cap trusts the signer's claimed spread; the slug is the only
provenance signal in the payload. Mint/liquidate now require
the exact Phase 1 (kind, source) path per leg
(`official_close`/`nasdaq-yahoo` for mSPY/mAAPL,
`twap`/`kraken-coinbase` for BTCUSD), state unchanged on
refusal, and `status()` flags `wrong_source_vaults` for
pre-guard/hand-edited records. Honest limit: a compromised
signer can lie in the slug -- this makes the provenance
claim explicit, recorded and auditable; it does not verify
the vendors were read. 295 Python tests (+2), `simulate.py`
exit 0, WP6 demo OK. WP5 remains blocked only on faucet
coins.

**Attestation replay refused DONE 2026-12-12** (local, upload
freeze): premise check -- freshness is a window, not an
ordering. An official close stays usable for 96h, so a vault
minted on the current close could be liquidated on an older,
higher close (reproduced before the fix: debt doubled, a
healthy 180% vault DEFAULTED), shielded by an older low close,
or minted/liquidated on an older BTCUSD print still inside the
TWAP freshness window -- a favourable signed print selected
from the past, on either leg. Acceptance is now monotonic per
asset: mint/liquidate refuse any print older than one this
ledger already accepted (high-water mark in state, derived
from the recorded attestations so a pre-guard state file gains
the guard on load; equal timestamps stay legal -- one close
can mint several vaults and a liquidation may mark to the mint
close), state unchanged on refusal, and `status()` flags
`replayed_attestation_vaults` plus exposes
`latest_attestation_observed_at_unix`. Honest limit: the guard
is per-ledger -- a newer print no transition has presented yet
is invisible to it, so the Phase 2 attestation format needs a
round/sequence identifier comparable against the published
round. 297 Python tests (+2), `simulate.py` exit 0, WP6 demo
OK. WP5 remains blocked only on faucet coins.

**Inclusive liquidation line, exact comparison DONE
2026-12-12** (local, upload freeze): premise check --
WHITEPAPER.md sections 3.4/10.1 and `simulate.py` make the
150% line inclusive ("LIQ = at or below the liquidation
line"), but the ledger compared the rounded `cr_bps` and got
the boundary backwards on both sides (reproduced before the
fix: 40,000 sats at BTC US$ 37,500 is exactly 1,500 cents
against the US$ 10 demo mint -- mint allowed it at 15,000
bps, born liquidatable, and liquidation then refused it;
collateral of 1,499.6 cents rounds to 1,500 cents / 15,000
bps, so a position already below the line minted and could
not be liquidated). `_at_or_below_liquidation_line`
cross-multiplies the exact rationals -- locked sats x BTC
price against the minted value (mint) or minted x asset /
mint price (liquidation) -- so no cent or bps rounding gates
either transition; the recorded `cr_bps` is now display /
accounting only. One satoshi over the exact line mints thin
(flagged) and refuses liquidation even though the rounded
figure still reads 15,000 bps. 299 Python tests (+2),
`simulate.py` exit 0, WP6 demo OK. WP5 remains blocked only
on faucet coins.

**Negated party key refused DONE 2026-12-12** (local, upload
freeze): premise check -- the 2-of-2 guard refused identical
user/HP keys, but not a key paired with its negation: P and
-P differ only in the 02/03 compressed prefix, and whoever
knows the secret for P knows the negated secret for -P, so
that pair is one secret holding both shares (reproduced
before the fix: G + -G proposed in the ledger and derived
Taproot and P2WSH addresses through the Rust CLI exactly
like a real co-signed vault, spendable alone while supply
was outstanding). Distinct now means distinct x-coordinates
in `ledger.musig2_aggregate_xonly`, Rust `key_agg_context`
(so the CLI address/sign paths and release signing inherit
it) and both CLI party checks; `status()` flags
`single_secret_party_key_vaults` for pre-guard or
hand-edited state. 301 Python tests (+2), 60 Rust tests
(+1), clippy/fmt clean, `simulate.py` exit 0, WP6 demo OK.
WP5 remains blocked only on faucet coins.
**Ledger file lock DONE 2026-12-12** (local, upload freeze):
every CLI command is load -> dispatch -> save with no
serialisation, and dispatch can sit on a network fetch, so
two overlapping commands lost the first one's transition to
the second one's stale save (reproduced: funded 500 cents,
stale save, 0 -- and `status` saves too, so a read could
clobber a mint or broadcast record after the sats moved).
The CLI now holds an exclusive advisory flock on
`<ledger>.lock` for the whole command and `save` fsyncs a
per-process tmp file around the atomic replace. 303 Python
tests (+2), `simulate.py` exit 0. WP5 remains blocked only
on faucet coins.
**Broadcast refused before the POST DONE 2026-12-12** (local,
upload freeze): lock/release-broadcast checked only the bound
address (and the recorded refund) before sending, so
release-broadcast on a MINTED vault posted the cooperative
spend -- collateral back while supply was outstanding -- and
only the booking was refused (reproduced with a faked
network). `_require_lock_broadcastable` /
`_require_release_broadcastable` now hold every locally
decidable refusal, shared by `record_*` and the CLI (validate,
refuse, then POST; dry-run surfaces the same refusal), and the
refund settlement check refuses a txid another vault claims
pre-POST. 305 Python tests (+2), `simulate.py` exit 0. WP5
remains blocked only on faucet coins.
**Raw-content binding DONE 2026-12-13** (local, upload
freeze): the Merkle proof binds the txid, not the JSON
contents the verifiers consume, so fabricated JSON under a
genuine confirmed txid booked as a chain-checked lock
(reproduced). All four fetchers now fetch the raw transaction
too, parse it locally, recompute the txid, and require every
consumed JSON field (version, locktime, input identity/
sequence, output value/script/address/type) to match the
bytes; evidence records `raw_tx` (sha256/size,
`contents_verified`), and `status()` flags
`unproven_chain_evidence_vaults` for evidence lacking the
Merkle proof or the raw binding. Prevout value/address stay
API assertions checked against the raw-bound lock evidence;
confirmation/tip/header-chain stay API-trusted as before.
Live API check timed out this run; offline fixtures in the
API's exact shape cover it, incl. legacy P2PKH. 311 Python
tests (+6), `simulate.py` exit 0. WP5 remains blocked only
on faucet coins.

**Integer-domain guard DONE 2026-12-13**: fractional cents
booked through `fund_insurance(10.5)`, float/string propose
amounts crashed instead of refusing, and a string-typed
attestation price crashed the verifier (canonical JSON formats
it identically to the integer) -- all reproduced. `_require_int`
now guards the public money/sats/timestamp entry points and
every numeric attestation field (`bool` refused), and
`status()` flags `non_integer_accounting_fields` for pre-guard
or hand-edited books. 316 Python tests (+5), `simulate.py`
exit 0. WP5 remains blocked only on faucet coins.

**Dust floor DONE 2026-12-13**: the 330-sat P2TR/P2WSH dust
limit was enforced only on seizure outputs, so a 1-cent mint
built valid terms in both implementations locking 38 sats --
non-standard to relay, unfundable as recorded, with a dust
release/refund payout behind it (reproduced). The floor now
refuses dust locks at propose/`VaultTerms::new`/`lock-sign`/
`validate_raw_lock_tx` and dust payouts in the Taproot/P2WSH
spend builders and raw release/refund validation (330 exactly
builds); `status()` flags `dust_lock_vaults`. A
relay-standardness floor, not an economic minimum. 320 Python
tests (+4), 62 Rust (+2), clippy/fmt clean, `simulate.py`
exit 0. WP5 remains blocked only on faucet coins.

**MAX_MONEY ceiling DONE 2026-12-13**: the dust floor's mirror
image. Propose accepted a required lock of 85x the total BTC
supply (reproduced), and Rust `lock_sats` truncated u128 into
u64, so the implementations could disagree on the lock amount.
`MAX_VAULT_LOCK_SATS` (21M BTC) now refuses over-ceiling locks
at propose, the plain `lock`, and `VaultTerms::new` (exactly
MAX_MONEY builds, +1 sat refuses); `lock_sats` asserts instead
of truncating; `status()` flags `over_max_money_lock_vaults`.
323 Python tests (+3), 62 Rust (assertions extended),
clippy/fmt clean, `simulate.py` exit 0. WP5 remains blocked
only on faucet coins.

**Integer-domain guard, second half DONE 2026-12-13**: the
first pass guarded only propose/lock/fund_insurance and the
attestation fields, so a fractional `now_unix` still minted
and wrote a float into the transition log (the WP5 evidence
record), and the fee/collateral/CR helpers still returned
floats (reproduced). Every `now_unix` entry point now routes
through `_require_int`, `_transition` re-checks as a backstop,
the math helpers refuse non-integer inputs, and `status()`
flags `non_integer_log_timestamps`. 326 Python tests (+3),
`simulate.py` exit 0. WP5 remains blocked only on faucet
coins.

**Monotonic vault time DONE 2026-12-13**: every time gate
(attestation freshness/expiry, refund 6h lead, refund
maturity) is evaluated against the caller-supplied
`now_unix`, and nothing tied it to the vault's history -- a
lock booked a year before its proposal was accepted
(reproduced), and backdating defeated the lead/freshness
gates. `_require_monotonic_vault_time` refuses any
transition or record stamped before the vault's last logged
event (equal timestamps legal), in `_transition` as a
backstop and before every non-transition record mutates;
`status()` flags `out_of_order_log_vaults`. Honest limit:
bounds backdating to the last recorded event, does not
prove the clock (Phase 2: trusted clock / chain-time
anchor). 329 Python tests (+3), `simulate.py` exit 0. WP5
remains blocked only on faucet coins.

**Accounting conservation DONE 2026-12-13**: premise check --
the integer-domain guard audited the books' type but not their
sign or conservation, so a negative insurance fund passed
`status()` clean and liquidation's `draw = min(gap, fund)`
booked a negative draw: haircut inflated by the fund's
deficit, fund "repaid" to zero by the sign flip (reproduced:
fund -50,000 cents, draw -50,000, haircut 149,992 against a
99,992 gap). Mint/burn/liquidate now refuse to book on
non-integer or negative accounting fields
(`_require_sane_books`, state unchanged), and `status()`
flags `negative_accounting_fields` plus
`accounting_mismatch_fields` -- supply re-derived from the
MINTED vaults net of mint fee, draws/haircuts from the
liquidation records, fee split against fees collected (a
pre-split file with both split halves zero is not flagged
for that alone). Honest limit: the fund balance has no
conservation identity here, because seeding is operator
input not derivable from the vaults. 333 Python tests (+4),
`simulate.py` exit 0. WP5 remains blocked only on faucet
coins.

**Fee/fund conservation DONE 2026-12-13**: premise check --
that audit checked only that the fee split sums to fees
collected, so a hand-inflated insurance fund (or fees and
both split halves inflated consistently) passed `status()`
clean and liquidation drew against coverage that never
existed (reproduced); `fund_insurance` also booked onto
corrupt books. The honest limit above was too pessimistic:
seeding is operator input, but *logged* input. Fees now
re-derive from the recorded per-vault mint/redeem fee
records (missing/misplaced/mis-sized records flag), each
split half from its share of those fees, and the fund from
the logged `INSURANCE_FUNDED` seeding plus the insurance
fee share minus recorded draws (pre-split unsplit legacy
still exempt); `fund_insurance` refuses corrupt books,
state unchanged. 337 Python tests (+4), `simulate.py`
exit 0. WP5 remains blocked only on faucet coins.

**Audit-as-gate DONE 2026-12-13**: premise check -- that
audit only *flagged* a mismatch in `status()`; the booking
transitions consulted only the non-negative-integer check,
so a hand-inflated fund (flagged `insurance_fund_cents`)
still liquidated, drew the full US$ 999.92 gap from
coverage that never existed, and booked a zero haircut
(reproduced). A flag nobody is forced to read is not a
gate: `_require_sane_books` now also refuses while any
conservation identity fails, at mint, burn, liquidate and
`fund_insurance`, state unchanged (pre-split legacy stays
exempt via the audit itself). 339 Python tests (+2),
`simulate.py` exit 0. WP5 remains blocked only on faucet
coins.

**Vault-identity re-derivation DONE 2026-12-13**: premise
check -- `propose` binds every term into the vault id, but
nothing ever re-derived it, so editing
`minted_value_usd_cents` +10% after the lock minted 1,099
cents against collateral sized for 1,000 with a clean
conservation audit (the fee re-derives from the edited
value), and a MINTED record cloned under a second key
double-counted supply once totals were edited to match
(both reproduced). `_vault_identity_mismatches` now
requires key, recorded `vault_id` and the id re-derived
from the recorded terms to agree, the required lock to
re-derive from value/CR/price, and the terms to be ones
`propose` would accept; `status()` flags
`vault_identity_mismatch_vaults` and the booking
transitions (mint, burn, liquidate, `fund_insurance`)
refuse while any exist, state unchanged. A legacy record
missing its nonce/owner cannot prove its identity and
flags the same way. 341 Python tests (+2), `simulate.py`
exit 0. WP5 remains blocked only on faucet coins.

**Vault-address re-derivation DONE 2026-12-13**: premise
check -- the funding address is bound at propose, but every
chain path read it back from the stored `vault_address`
string, so editing that one field to the owner's
single-signature P2TR payout address booked a confirmed
payment there as 2-of-2 backing (reproduced), and swapping
the recorded HP key after propose left the stored binding
naming parties it no longer matched. The payout binding
already re-derived from the owner key on every check; the
vault binding now does the same from both party keys --
aggregate key, Taproot output key and address must all
re-derive at lock, refund-record and lock-broadcast, and
on the release/refund/seizure exit paths (legacy unbound
records keep their leniency there and stay flagged
`unbound_vaults`). `status()` flags
`vault_address_mismatch_vaults`. 343 Python tests (+2),
`simulate.py` exit 0. WP5 remains blocked only on faucet
coins.

**Duplicate-claim gate DONE 2026-12-13**: premise check --
the booking paths refuse one lock UTXO backing two vaults,
one release tx closing two, and one tx as both a lock and
another vault's release, but a pre-guard or hand-edited
duplicate was only flagged in `status()`
(`duplicate_lock_utxos` / `duplicate_release_txids`), so
copying a lock txid onto a second LOCKED record minted
both -- 1,998 cents of supply against one 37,895-sat lock
(reproduced); the lock/release cross-shape was not even
flagged. `_claim_conflicts` mirrors the booking rules
exactly (lock vouts must not overlap, an unnamed vout
covers the whole tx, different named outputs of one tx
stay legal) and `_require_sane_books` refuses mint, burn,
liquidate and `fund_insurance` while any conflict exists,
state unchanged. 345 Python tests (+2), `simulate.py`
exit 0. WP5 remains blocked only on faucet coins.

**State/log consistency gate DONE 2026-12-13**: premise check
-- every audit derived from the stored `state` field, which
was never checked against the transition log, so editing a
LIQUIDATED vault back to MINTED (supply restored to match)
passed the conservation and identity audits clean and a
second liquidation drew another 99,992 cents from the
insurance fund for the same position (reproduced).
`_state_log_mismatches` replays each vault's log through
`LEGAL_TRANSITIONS` (self-loops for non-transition records)
and requires landing exactly on the recorded state;
`status()` flags `state_log_mismatch_vaults` and
`_require_sane_books` refuses mint, burn, liquidate and
`fund_insurance` while any exist, state unchanged. Honest
limit: rewriting state and log consistently still passes --
the log is evidence, not a signature; Phase 2 needs it
anchored. 347 Python tests (+2), `simulate.py` exit 0. WP5
remains blocked only on faucet coins.

**Liquidation-record re-derivation DONE 2026-12-13**: premise
check -- the conservation audit summed recorded draws and
haircuts but never re-derived the record, so moving a
LIQUIDATED vault's whole 99,992-cent draw into its haircut
(totals and fund edited to match) passed every audit clean
and restored the insurance fund to its pre-liquidation
balance -- coverage the next liquidation would draw a second
time (reproduced). `_liquidation_record_mismatches`
re-derives debt, collateral, CR, gap, the DEFAULTED/haircut
correspondence and unsettled sats from the recorded
attestations and booked lock, and the draw as
`min(gap, fund)` with the fund reconstructed at that point
in the log (seedings and insurance fee shares logged before
the entry, minus earlier draws); `status()` flags
`liquidation_record_mismatch_vaults` and
`_require_sane_books` refuses mint, burn, liquidate and
`fund_insurance` while any exist, state unchanged. 349
Python tests (+2), `simulate.py` exit 0. WP5 remains blocked
only on faucet coins.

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

**Status 2026-12-11 (Mirror loop, WP7 runbook written —
pre-acceptance).** `prototype/RUNBOOK.md`: prerequisites, fresh
keys per vault (a reused key pair reuses the vault address, which
the fresh-address rule forbids), the full mSPY then mAAPL
sequence with expected amounts at the reference price (lock
37,895, release 37,857, paid 36,867 to a P2WPKH user / 36,747 to
P2TR at 10 sat/vB), WP6 demo, known limitations, Phase 2
handover naming the files the rollup replaces (`ledger.py`,
single-signer half of `oracle_fetch.py`) and the ones it does
not. Writing it surfaced the same class of gap as the operator
CLI: `mirror-mldsa sign` signs a message hex, but nothing printed
the canonical burn digest to sign — fixed with
`python3 prototype/mldsa.py burn-digest <vault_id> <release_sats>`.
`tests/test_runbook.py` (7 new tests, 186 total) pins every
command named in the runbook to a real CLI subcommand/mode and
every reference amount to the ledger math, so the runbook cannot
silently drift. The txid evidence table is TBD until the
acceptance run. **Lock-transaction builder DONE 2026-12-11**
(next loop run): `mirror-vault lock-sign` spends one named
P2WPKH UTXO (the unsynced node knows none, so the operator reads
it from the public API) into exactly one vault output, change
back to the funding address that `pubkey` now also prints
(BIP 173 vector pinned); 153 vB signed shape, fee 1,530 sats at
10 sat/vB on a 102,000-sat faucet UTXO, change 62,575; dust
change, insufficient UTXO, mainnet vault and lock-to-self all
refused; the signed tx passes the ledger's own
`validate_raw_lock_tx`. 6 new Python tests (192 total),
`simulate.py` exit 0. WP5 is now blocked only on faucet coins.
**Pre-signed timelocked refund DONE 2026-12-12** (research/
sota-dlc.md R3, first slice): `build_refund_tx` in `release.rs`
+ `mirror-vault refund-sign` + `signet.validate_raw_refund_tx`;
RUNBOOK step 3b makes "fund only after the refund is signed and
stored" part of the acceptance sequence. Full lock back (no
redeem fee), timestamp locktime (>= 6h ahead at the CLI),
sequence 0xFFFFFFFE; height-form/zero/near locktimes refused,
locktime bound by the BIP 341 sighash. Not yet done, stated in
the runbook limitations: the ledger neither records nor gates
on the refund, and `VaultTerms` has no expiry term, so a refund
maturing on an open position is still possible by operator
error. 219 Python tests, 54 Rust, `simulate.py` exit 0. WP5
remains blocked only on faucet coins.
**Mint collateral check DONE 2026-12-12** (extraordinary round,
local, upload freeze): premise check found mint verified only
the asset leg -- the lock is sized from the operator-supplied
propose-time BTC price and nothing re-priced the collateral, so
proposing at 10x the real BTC price locked 3,789 sats and minted
US$ 10 of supply at an 18% real collateral ratio (a BTC crash
between propose and mint does the same honestly). `Ledger.mint`
now requires a fresh BTCUSD TWAP attestation from the same
pinned oracle, re-prices the locked sats, and refuses (state
unchanged) below the 150% liquidation line -- a vault is never
born liquidatable. The floor is the liquidation line, not the
180% target, because Phase 1 has no top-up/abort path; a mint
between line and target is recorded (`mint_cr_bps`) and flagged
as `thin_mint_vaults` in `status()`. Producer built too:
`oracle_fetch.py BTCUSD` emits a signed 5-minute TWAP from one
public spot venue's completed 1-minute candles (single source,
`confidence_bps: 0`; live check 12 Dec 2026: US$ 47,398.12).
CLI `mint` takes the BTC attestation JSON; RUNBOOK step 6
fetches it immediately before minting. 7 new Python tests (226
total), `simulate.py` exit 0, WP6 demo OK. WP5 remains blocked
only on faucet coins.
**Refund recording/gating DONE 2026-12-12** (research/
sota-dlc.md R3, second slice): premise check -- the refund
above was operator discipline only; nothing stopped funding
without one. `Ledger.record_refund` / CLI `refund-record`
book the validated refund before funding (full lock, bound
payout address, verified BIP 341 signature, locktime >= 6h
ahead, second different refund refused since the earlier
locktime governs); `record_lock_broadcast` and
`lock_verified` refuse a lock UTXO no recorded refund
spends, the CLI checks before the broadcast POST, mint
refuses a chain-locked vault with no refund or a matured
locktime, and `status()` flags `no_refund_vaults` /
`refund_matured_open_vaults`. RUNBOOK step 3b now records
the refund. Still open: `VaultTerms` expiry term and the
mainnet locktime policy (Q6, the project owner's decision). 6 new
Python tests (232 total), `simulate.py` exit 0. WP5 remains
blocked only on faucet coins.
**Refund settlement DONE 2026-12-12** (research/sota-dlc.md R3,
third slice): premise check -- the recorded refund could gate
funding but nothing could broadcast it at maturity or book its
confirmation, so a stalled pre-mint vault stayed LOCKED in the
ledger forever even after the user recovered the collateral on
chain. `signet.broadcast_refund_tx` refuses an immature
locktime before any network call (median-time-past caveat
recorded: a broadcast minutes after maturity can still be
rejected, and the same raw refund re-sends); `verify_refund_tx`
/ `fetch_refund_evidence` require the exact recorded locktime
and refund sequence on chain, so a cooperative release cannot
book as a refund; CLI `refund-broadcast` decides every local
refusal (bound payout, settleable state, exact recorded txid)
before the POST, and `refund-chain` / `Ledger.refund_verified`
close LOCKED -> REFUNDED booking the amount actually paid
(full lock minus miner fee, supply untouched). Settlement
accepts the recorded txid and no other spend, and refuses a
MINTED/BURNED vault as an incident rather than a clean close
-- the expiry-term policy (Q6) stays the project owner's. RUNBOOK step 3b
documents the settlement path. 8 new Python tests (240 total),
`simulate.py` exit 0. WP5 remains blocked only on faucet coins.
**Fresh-address enforcement DONE 2026-12-12** (local, upload
freeze): premise check -- WP2's "fresh address per lock" was
enforced nowhere; the aggregate key is a pure function of the
two party keys, so a second `propose` with the same pair (either
role order) reused the `tb1p...` address and linked the locks.
`Ledger.propose` refuses an address the ledger already knows
(released vaults included) and `status()` flags
`reused_vault_addresses` for legacy/hand-edited state. 2 new
Python tests (242 total), `simulate.py` exit 0. WP5 remains
blocked only on faucet coins.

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
| WP2c Delay-plus-clawback vault | WP2b | Half a day |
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
  Turnstile captcha (needs a browser — the project owner was already asked
  for the faucet coins by the BTCDOWN loop).

Re-run with `python3 simulate.py` and
`python3 -m unittest discover -s tests`. An implementation must
reproduce the WHITEPAPER.md §3.4/§3.5 rows in integer satoshi arithmetic within 1 satoshi;
the Python simulation uses floats for readability and is the
reference, not the implementation.

Rust reproduction (2026-12-10, `prototype/`): `cargo test`
passes 22/22 — `VaultTerms` reproduces the section (i) figures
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
chars on Signet). The release spend is built and signed offline:
the 1-in/1-out key-path spend is 111 vB, so the demo release at
10 sat/vB pays 1,110 sats of fee on top of the 10 bps redeem fee
(37,895 locked → 36,747 to the user; canonical 37,894,737 →
37,855,732); the MuSig2 session signs the BIP 341 key-spend
sighash under the TapTweak-applied aggregate, and the signature
verifies against the Taproot output key but not the untweaked
aggregate.

P2WSH variant (2026-12-11, `prototype/vault/src/p2wsh.rs`):
`cargo test` passes 29/29 — the 2-of-2 ECDSA multisig witness
script is 71 bytes (`OP_2 <pk1> <pk2> OP_2 OP_CHECKMULTISIG`,
BIP 67 sorted); the `tb1q…` funding address commits only to
`sha256(script)` (neither key in the scriptPubKey); the BIP 143
sighash from the `bitcoin` crate agrees with a manual
implementation; the signed 1-in/1-out release is 149–150 vB, so
the demo release at 10 sat/vB pays 1,500 sats of fee (37,895
locked → 36,357 to the user; canonical 37,894,737 → 37,855,342) —
390 sats more than the Taproot release. Key finding: SegWit v0
has no Schnorr, so the P2WSH variant signs with ECDSA, not MuSig2.

ML-DSA-65 half (2026-12-11, `prototype/vault/src/pqc.rs`):
`cargo test` passes 39/39 — the hybrid authorisation half (WP2
step 4) on the RustCrypto `ml-dsa` 0.1.3 crate (FIPS 204 ML-DSA-65:
32-byte seed, 1,952-byte public key, 3,309-byte signature). Keygen
and deterministic signing reproduce the independent Wycheproof
vector exactly (group 0, tcId 1: seed `2a`×32, message `"Hello
world"`, empty context — public key `f5408337…`, signature
`69da5aec…`). The signed message is the SHA-256 digest of a
canonical encoding of the vault terms, so one signature binds
every term field; changing any single field invalidates it, and a
mint signature is not a burn authorisation (the burn message binds
vault id + release amount; the destination is bound by the Schnorr
signature over the BIP 341 sighash). A keypair is fully determined
by its 32-byte seed. Invalid signature encodings are rejected at
decode. The demo mint authorises end to end: US$ 10 mSPY, 37,895
sats locked, 37,857 released, mint and burn signatures both
verify. Honest limit: the ML-DSA-65 half is generated and verified
off-chain in Phase 1.

Oracle attestation (2026-12-11, `prototype/vault/src/oracle.rs`):
`cargo test` passes 48/48 — canonical JSON pinned byte-for-byte
(SPY close US$ 724.36 = 72_436 cents, 8 Dec 2026); BIP 340 test
vector 0 verifies through the same `verify_digest` the attestation
verifier uses; tampering with price, kind, or expiry breaks the
signature; a valid signature from an unpinned key is rejected;
stale, expired, and future-dated prices neither sign nor verify;
unknown dispersion (0 bps) fails a capped policy while 25 bps
passes a 100 bps cap and fails a 10 bps cap; deviation math pins
the 1% corroboration rule (72_436 vs 72_798 = 50 bps, corroborates;
vs 73_523 does not).
