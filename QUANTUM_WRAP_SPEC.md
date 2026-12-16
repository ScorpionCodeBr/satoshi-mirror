# Satoshi Mirror Exchange — Quantum-Resistant Wrap Specification (v0.1)

Design only. No wrap is deployed, no mainnet, no audit yet.

## 1. qBTC in one paragraph

**Quantum-Resistant Wrapped BTC (qBTC)** is bitcoin locked on Bitcoin
L1, represented 1:1 on the Mirror Chain. The name describes the wrap and authorisation layer, not the backing — the locked bitcoin on L1 is not quantum-resistant (§5.1). The bitcoin never leaves L1
custody logic: it sits in a Taproot MuSig2 vault, and qBTC is minted
against a zero-knowledge proof of the lock. Burning qBTC authorizes
release of the same bitcoin. qBTC is the only collateral token inside
Satoshi Mirror — every mASSET is minted against it.

## 2. The lock (Bitcoin L1)

- **Vault:** Taproot MuSig2 — a multisignature with aggregated
  Schnorr keys, so the vault address looks like an ordinary Taproot
  output and reveals nothing about its structure until spent. It does reveal its aggregate public key: a Taproot output commits to the tweaked key on-chain, so the key is public from lock time, and a quantum attacker who sees it can derive the private key (Shor) and spend the vault directly (§5.1).
- **Fresh address per lock.** Every lock uses a fresh Taproot address,
  so one compromised key compromises one vault, not all of them. But
  the sentence this bullet used to carry — 'public keys are never
  exposed until spend' — is wrong for Taproot and is struck here:
  the aggregate key is public from lock time (§5.1). Fresh
  addresses are blast-radius control, not hiding. A vault that
  genuinely hides its key until spend is a P2WSH vault, not a
  Taproot one (see §5.1).
- **No bridge holds the bitcoin.** There is no federation, no
  custodian, no multi-sig committee that can move the locked bitcoin
  on its own. Release requires the burn authorisation in §4 plus the
  vault script conditions.

## 3. The Mirror Chain

- **Bitcoin-anchored ZK rollup.** 2-second blocks, batch settlement
  to Bitcoin L1 every 10 minutes, fees under US$ 0.01 per transaction.
- **The rollup holds accounting only.** It never holds user bitcoin.
  A censored user can force-exit to L1 within 7 days with a proof of
  ownership.
- **Rollup choice (decided, DECISIONS.md §2):** dedicated Mirror Chain.
  The qBTC design does not depend on any external chain — and the chain
  must satisfy the proof-system requirement in §4: a
  pairing-based proof (Groth16/BN254) as the lock/settlement proof
  would reintroduce, inside the rollup, the same Shor exposure §5.1
  names on L1 (research/sota-quantum-custody.md §2.8).

## 4. Post-quantum design (hybrid, honestly scoped)

A cryptographically relevant quantum computer would break ECDSA and
Schnorr by deriving private keys from exposed public keys. The design
defends in layers:

| Layer | Mechanism | Standard |
|---|---|---|
| Wrap / burn authorisation | ML-DSA-65 (Dilithium), hybrid-signed with Schnorr: every mint and burn needs both signatures | NIST FIPS 204 |
| Key exchange | ML-KEM-1024 for oracle and operator key exchange | NIST FIPS 203 |
| Long-term vault keys | SPHINCS+ (hash-based) for the vault's long-term authorization keys | NIST FIPS 205 |
| Address hygiene | Fresh address per lock; limits a break to one vault — but a Taproot vault's aggregate key is public at lock time, so this is blast-radius control, not hiding | Protocol rule |
| Key rotation | PQC keys rotate on a published schedule (annual, plus rotation on any suspected compromise); old keys revoked on-chain | Protocol parameter |
| ZK proof system (lock proof + rollup settlement) | Hash-based only (STARK/FRI): Groth16/BN254 and other pairing-based proofs fall to Shor, so a forged lock proof could mint unbacked qBTC — the proof system is part of the quantum surface, not an implementation detail | Design requirement (2026-12-15, R3) |
| Emergency pause | If a cryptographically relevant quantum computer is credibly demonstrated, minting pauses automatically on oracle attestation until migration is complete | Protocol circuit breaker |

**Signature sizes (approximate, NIST figures):** ML-DSA-65 public key
~1.9 kB, signature ~3.3 kB; ML-KEM-1024 public key ~1.6 kB,
ciphertext ~1.6 kB; SPHINCS+ signatures ~8–50 kB depending on
parameter set (used only for long-term vault keys, not per
transaction). These sizes are why PQC lives on the rollup and the
vault authorisation layer, not in every L1 spend.

## 5. Honest scope — read this before quoting the design

**PQC adds signature size (~3.3 kB for ML-DSA-65) and verification
cost, so it lives on the rollup and the vault authorisation layer, not
in every L1 spend.** Bitcoin L1 still verifies ECDSA/Schnorr, and a
fully post-quantum L1 spend is impossible until Bitcoin itself adopts
post-quantum addresses.

What the design buys today:

1. Blast-radius control: a fresh address per lock limits a key break
   to one vault. It does not hide the key — a Taproot vault's
   aggregate key is public from lock time (§5.1).
2. The *authorization* to move wrapped bitcoin requires a
   quantum-resistant signature, so a quantum attacker who breaks
   Schnorr still cannot mint or burn qBTC.
3. A migration path: when Bitcoin adopts PQC addresses, the vaults
   migrate to them, and the SPHINCS+ long-term keys are already in
   place.

"Quantum-resistant wrapping" means the wrap layer is
quantum-resistant. It does not claim Bitcoin L1 is. Any document that
claims otherwise is selling something.

### 5.1 The L1 backing gap (found 8 December 2026, by Álesson)

The layers in §4 protect the rollup and the authorisation to move
qBTC. They do not protect the bitcoin backing it. The L1 vault is
a Taproot MuSig2 output, and a Taproot output commits to its
tweaked aggregate public key on-chain: the key is visible from the
moment the lock is created. A cryptographically relevant quantum
computer derives the vault's private key from that public key
(Shor's algorithm) and spends the vault directly, bypassing the
rollup entirely — the ML-DSA-65 signatures are never even
consulted. The qBTC would keep existing on the Mirror Chain,
unbacked. The 5% insurance fund cannot cover a total loss of
backing, and the emergency pause only stops new minting; it cannot
un-steal bitcoin already locked.

What would actually protect the backing:

- **P2WSH vaults.** A pay-to-witness-script-hash vault hides the
  public key behind a hash until spend — the key is revealed only
  when the vault is spent. Cost: Taproot's privacy and key
  aggregation are lost, and at spend time the key appears in the
  mempool, so a quantum attacker can race the legitimate spend —
  hiding buys time, not immunity.
- **Hash-based proof verification for vault release (research;
  corrected 2026-12-15).** Earlier drafts named a "BitVM2 PQC-gated
  vault" in which an L1 spend presents an ML-DSA signature verified
  through BitVM challenge-response. That mechanism does not exist
  as described: BitVM2 as built optimistically verifies Groth16
  proofs over BN254, it cannot verify an ML-DSA signature, and the
  Groth16 layer itself is pairing-based and falls to Shor — a PQC
  gate built on it would be guarded by a quantum-breakable lock
  (research/sota-quantum-custody.md §2.8, recommendation R3). The
  real research direction is a garbled-circuit verifier for
  hash-based STARK proofs, measured in the November 2026 literature
  at ~3.93 MvB of on-chain data in 41 transactions per assertion
  (~46 transactions for a challenged dispute). At that cost it is
  research-grade and ruled out as a per-vault gate; it is tracked,
  not built, and no v0.1 claim rests on it.
- **A Bitcoin PQC soft fork.** The real fix: post-quantum address
  types on L1. Until Bitcoin adopts them, every bitcoin on L1
  carries quantum exposure once its public key is public, and no
  wrapping layer changes that.

'Quantum-resistant wrapping' means the wrap layer is
quantum-resistant. It does not mean the backing is. This section
exists so the design is never quoted as claiming otherwise.

## 6. Migration and emergency-pause policy (decided 2026-12-15)

- Full migration to PQC L1 addresses happens only when Bitcoin itself
  adopts them. Until then, the hybrid design above is the defense.
  The named migration target (2026-12-15, R4) is two-step: first a
  BIP-360 P2MR output (Taproot's script tree without the key-path
  spend, so no elliptic-curve key sits on chain before a spend;
  Draft, no activation timeline as of December 2026), then a
  post-quantum signature leaf — SHRINCS (hash-based, SHA-256 only)
  is the leading candidate, with ML-DSA/SLH-DSA as the NIST
  fallback. Neither step is in the project's control; both are
  tracked, and vaults must stay migratable (script-path spend
  canonical, key path removable) so migration is a re-lock, not a
  redesign.
- Migration itself is a spend, and a spend exposes keys: re-locking
  vaults during a quantum emergency faces the same mempool race as
  any other spend (§5.1). Pre-signed migration transactions help
  only if broadcast before an attacker acts; they are preparation,
  not protection.
- The emergency-pause policy is decided (DECISIONS.md §6): defined
  triggers (reproducible break of the vault signature scheme attested
  7-of-11 with anchored evidence, unexplained vault spend, or a
  demonstrated post-quantum forgery), 72-hour automatic duration,
  9-of-11 to extend or resume, and redeem/burn/top-up/liquidation/
  forced exit never halt.
- On migration, existing locks are re-locked into PQC vaults in
  batches, with the old vaults closed only after the new locks are
  proven on L1. No user action is required beyond a single signature.

## 7. Mint / burn flow

```
Mint qBTC:
  1. User locks BTC in a fresh Taproot MuSig2 vault on L1.
  2. ZK proof of the lock is submitted to the Mirror Chain.
  3. Mint authorisation is hybrid-signed (Schnorr + ML-DSA-65).
  4. qBTC is minted 1:1 on the Mirror Chain.

Burn qBTC:
  1. User burns qBTC on the Mirror Chain.
  2. Burn authorisation is hybrid-signed (Schnorr + ML-DSA-65).
  3. The L1 vault releases the same BTC to the user's address.
  4. The vault address is never reused.
```
