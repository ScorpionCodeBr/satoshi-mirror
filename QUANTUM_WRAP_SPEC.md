# Satoshi Mirror Exchange — Quantum-Resistant Wrap Specification (v0.1)

Design only. No wrap is deployed, no mainnet, no audit yet.

## 1. qBTC in one paragraph

**Quantum-Resistant Wrapped BTC (qBTC)** is bitcoin locked on Bitcoin
L1, represented 1:1 on the Mirror Chain. The bitcoin never leaves L1
custody logic: it sits in a Taproot MuSig2 vault, and qBTC is minted
against a zero-knowledge proof of the lock. Burning qBTC authorizes
release of the same bitcoin. qBTC is the only collateral token inside
Satoshi Mirror — every mASSET is minted against it.

## 2. The lock (Bitcoin L1)

- **Vault:** Taproot MuSig2 — a multisignature with aggregated
  Schnorr keys, so the vault address looks like an ordinary Taproot
  output and reveals nothing about its structure until spent.
- **Fresh address per lock.** Every lock uses a fresh Taproot address.
  Public keys are never exposed until spend. This is the first line of
  quantum defense: a quantum attacker who has never seen a public key
  cannot derive the private key from it.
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
- **Rollup choice (open):** Alpen Strata vs Citrea vs a custom BitVM2
  rollup. The qBTC design does not depend on the choice.

## 4. Post-quantum design (hybrid, honestly scoped)

A cryptographically relevant quantum computer would break ECDSA and
Schnorr by deriving private keys from exposed public keys. The design
defends in layers:

| Layer | Mechanism | Standard |
|---|---|---|
| Wrap / burn authorisation | ML-DSA-65 (Dilithium), hybrid-signed with Schnorr: every mint and burn needs both signatures | NIST FIPS 204 |
| Key exchange | ML-KEM-1024 for oracle and operator key exchange | NIST FIPS 203 |
| Long-term vault keys | SPHINCS+ (hash-based) for the vault's long-term authorization keys | NIST FIPS 205 |
| Address hygiene | Fresh address per lock; public keys never exposed until spend | Protocol rule |
| Key rotation | PQC keys rotate on a published schedule (annual, plus rotation on any suspected compromise); old keys revoked on-chain | Protocol parameter |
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

1. No public key is ever exposed before it must be (fresh addresses).
2. The *authorization* to move wrapped bitcoin requires a
   quantum-resistant signature, so a quantum attacker who breaks
   Schnorr still cannot mint or burn qBTC.
3. A migration path: when Bitcoin adopts PQC addresses, the vaults
   migrate to them, and the SPHINCS+ long-term keys are already in
   place.

"Quantum-resistant wrapping" means the wrap layer is
quantum-resistant. It does not claim Bitcoin L1 is. Any document that
claims otherwise is selling something.

## 6. Migration policy (open decision)

- Full migration to PQC L1 addresses happens only when Bitcoin itself
  adopts them. Until then, the hybrid design above is the defense.
- The trigger criteria for the emergency pause — who attests that a
  "credibly demonstrated" quantum computer exists, and what evidence
  counts — need a written policy, not a vibe. That policy is an open
  decision for Phase 1 (see WHITEPAPER.md §14).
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
