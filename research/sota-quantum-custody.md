# State of the Art: Quantum-Resistant Bitcoin Custody

**Satoshi Mirror research memo — 11 December 2026.**
**Scope:** the L1 backing gap in `QUANTUM_WRAP_SPEC.md` §5.1 — the Taproot/MuSig2
vault exposes its aggregate public key on-chain from lock time, so a
cryptographically relevant quantum computer (CRQC) could derive the private key
via Shor's algorithm and steal the backing directly, bypassing the rollup.
The PQC layer (ML-DSA-65, ML-KEM-1024, SPHINCS+) protects rollup
authorization and mint/burn only.

**Status of this memo:** research only. No code, no mainnet, no deployment.
Every dated claim below is sourced; where a source is secondary or a vendor
estimate, that is flagged. Nothing here changes the design documents — the
corrections in §5 are proposals for the project owner to approve.

---

## 0. Bottom line

As of December 2026 there is **no deployed mechanism that fully closes the
L1 backing gap**, and no mechanism the project can deploy unilaterally that
does. The gap closes in stages, on Bitcoin's timeline, not the project's:

1. **Today, with no soft fork:** a P2WSH vault closes the *long-exposure*
   hole (the key is hidden behind a hash until spend). It does **not** close
   the mempool race at spend time.
2. **Today, with no soft fork:** a vault with a **delay plus a clawback /
   recovery path** is the only construction that survives the mempool race,
   because a theft attempt becomes a detectable event the defender can
   reverse inside the delay window.
3. **On Bitcoin's timeline (realistically the 2030s):** BIP-360 (Pay-to-Merkle-Root,
   a key-hiding output type) plus a post-quantum signature opcode — SHRINCS is
   the leading Bitcoin-native candidate, ML-DSA/SLH-DSA the NIST fallback —
   closes the gap completely. Neither is activated, and neither has an
   activation timeline.
4. **Emergency-only, today:** StarkWare's QSB makes a single spend
   quantum-safe under current consensus rules at roughly US$ 59–200 of GPU
   compute per transaction. It is a last-resort migration tool, not a standing
   design.

The project's Phase 1 plan already contains the right first step (WP2b, the
P2WSH vault variant). The highest-value addition is the delay-plus-clawback
path, which the plan does not yet contain.

---

## 1. The threat, as measured in 2026

### 1.1 No CRQC exists, and the gap to one is still large

- The largest elliptic-curve key publicly broken on quantum hardware was
  **15 bits, on 24 April 2026** (Project Eleven's Q-Day Prize, won by
  independent researcher Giancarlo Lelli). The previous public best, from
  September 2025, was 6 bits. Bitcoin's keys are 256 bits.
  (Banxa, "Can Quantum Computers Break Bitcoin?", updated 8 Dec 2026.)
- The best 2026 machines hold roughly 1,000–1,200 physical qubits (Google's
  Willow chip: 105) and at most about 100 logical qubits.
  (Gershteyn & Alber, "Quantum Horizon", arXiv, 4 Jun 2026; CoinShares,
  2 Dec 2026.)

### 1.2 The resource estimates keep falling — this is the news of 2026

- **Google Quantum AI, Babbush et al., "Securing Elliptic Curve
  Cryptocurrencies against Quantum Vulnerabilities", 30 March 2026**
  (IACR ePrint 2026/625; arXiv:2603.28846; revised 15 April 2026): breaking
  secp256k1 needs **at most 1,200 logical qubits and 90 million Toffoli
  gates**, or 1,450 logical qubits and 70 million Toffoli gates — under
  **500,000 physical qubits** on superconducting hardware at a 10⁻³ error
  rate, with the attack running in **minutes** (about 23 minutes; about 12
  minutes with precomputation). That is roughly a **20× reduction** from the
  ~9-million-physical-qubit estimate in Litinski (2023). The authors
  published a zero-knowledge proof that circuits meeting the bounds exist
  and kept the circuits private as responsible disclosure; the revised
  version patched a bug that had broken that proof's soundness.
  (Google Research blog / Fireblocks, 1 Apr 2026; DNZN research notes.)
- **July 2026 preprint:** the logical width falls to **835 qubits** at the
  cost of a much larger gate count. A neutral-atom variant needs roughly
  **10,000–26,000 physical qubits** but takes days to years.
  (qLabs, 27 Jul 2026 — preprint, treat as indicative, not settled.)
- **IonQ, September 2026 preprint (vendor estimate):** 19,397 physical
  qubits and 25.7 days per attempt, each attempt succeeding with probability
  at least 40.7%. No machine that size exists. (Lamarr Labs field guide.)
- The honest reading: the estimates are *what-ifs with specific inputs*,
  not measurements and not a countdown. But the direction of travel in 2026
  is one way — down — and it is the reason the whole field moved this year.

### 1.3 When a CRQC arrives (forecasts, not facts)

- Gershteyn & Alber, "Quantum Horizon" (4 Jun 2026): a Monte-Carlo forecast
  over hardware scaling, falling resource requirements, fault-tolerance lag
  and expert surveys gives a wide, bimodal distribution — **about a 1-in-6
  chance of a CRQC by 2035, near 30% by 2040, about 60% by 2050**; the 80%
  range runs roughly 2032–2060.
- Metaculus community forecast (cited August 2025): median around 2040,
  about a 20% chance before the end of 2030.
- **2 December 2026:** the US Office of the National Cyber Director, the
  NSA and CISA issued a joint statement saying recent AI advances "do not
  present an immediate and widespread threat" to current cryptography, while
  calling for faster preparation. The statement does not mention Bitcoin.
  (CoinShares, 2 Dec 2026.) NSA guidance in December 2026 separately advises
  an immediate PQC transition (DNZN timeline, Dec 2026).
- NIST recommends completing migration to post-quantum cryptography by
  2035. (NIST PQC program; FIPS 203/204/205 finalized 13 August 2024.)

### 1.4 How much bitcoin is exposed

Estimates differ by methodology; the order of magnitude is stable:

| Estimate | Exposed coins | Date / source |
|---|---|---|
| Deloitte analysis | ~4 million BTC, ~25% of supply | 2022 analysis, still widely cited 2026 |
| Glassnode count | ~6 million BTC | May 2026 |
| Google Quantum AI paper | ~6.7 million BTC | March 2026 |
| BIP-361 text | over 34% of all bitcoin had revealed a public key | 1 March 2026 |
| "Quantum Horizon" (2026) | ~6 million exposed; only ~2.3 million (~12%) irreducibly at risk (dormant, lost, Satoshi-era) | 4 June 2026 |

The distinction matters for this project: coins whose owners can move them
are migratable; coins that can never move are not. A vault's coins are
migratable by design — if the migration path exists when it is needed.

### 1.5 Long exposure vs short exposure — the split that organizes everything

The 2026 literature converges on one distinction (BIP-360's text is explicit
about it, and every serious survey repeats it):

- **Long exposure:** a public key permanently visible on-chain (P2PK
  outputs, reused addresses, Taproot key-path outputs). An attacker can work
  on it at leisure, for years, before striking. This is the Satoshi Mirror
  vault's problem today.
- **Short exposure:** a public key visible in the mempool between broadcast
  and confirmation. The attacker must derive the key and outbid the
  legitimate transaction inside one confirmation window. Google's March 2026
  attack runs in minutes — on the order of one 10-minute block — so this is
  a genuine race, not a theoretical one.

Any defence must state which of the two it closes. Most close only the
first. Section 2 is organized that way.

---

## 2. State of the art, approach by approach

### 2.1 P2WSH vaults — closes long exposure, today, no soft fork

**What it is.** A pay-to-witness-script-hash output commits only to the
SHA-256 hash of the witness script. Any public keys inside the script are
invisible until the output is spent. This is deployed Bitcoin, used since
SegWit (2017); no consensus change is needed.

**What it closes.** Long exposure, completely: there is no public key on
chain to attack while the coins sit in the vault. This is exactly the
property BIP-360 is trying to give Taproot-style outputs (see §2.3), and
P2WSH is the version of that idea that already exists.

**What it does not close.** The mempool race: at spend time the witness
script — and every key in it — appears in the mempool, and a CRQC fast
enough to derive a key within the confirmation window can front-run the
legitimate spend. A 2-of-3 multisig inside P2WSH reveals all three keys at
spend time; hiding buys time, not immunity — the project's spec (§5.1) is
correct on this point, and the 2026 numbers sharpen it: the attack takes
minutes, the window is ~10 minutes, so the race is real.

**Costs.** Taproot's privacy and key aggregation are lost (no MuSig2
key-path spend; the vault looks like a script output, not an ordinary
single-key output); transactions are larger; the vault needs one more
round-trip in the signing flow. None of these is a blocker for a vault that
is spent rarely.

**Status for this project.** Already in the Phase 1 plan as **WP2b**
(`PHASE1_PLAN.md` §WP2b, `prototype/vault/src/p2wsh.rs` planned; not yet
built as of 11 Dec 2026 — the Taproot vault, MuSig2 aggregation and release
spend are built; the P2WSH variant is not). This is the single
highest-leverage step available and it is entirely within the project's
control.

### 2.2 Delay-plus-clawback vaults — the only defence that survives the mempool race

**What it is.** A vault with two spending paths: a *trigger* path that
starts a withdrawal and enforces a time delay before the coins move, and a
*recovery* path that can claw the coins back to a safe address at any time
before the delay elapses. A quantum theft attempt must go through the delay,
which makes it visible on-chain while it is still reversible. The defence
is detection plus time, not cryptography alone.

**Status in 2026.**

- **BIP-345 (OP_VAULT / OP_VAULT_RECOVER, James O'Beirne): CLOSED.**
  Withdrawn by its author in May 2025 in favour of the more general
  BIP-443 (OP_CHECKCONTRACTVERIFY, Salvatore Ingala), which can express the
  same vault pattern plus partial withdrawals and automatic re-vaulting.
  BIP-443 is Draft with no activation timeline. Neither has activated.
  (Bitcoin Wiki, 6 Sep 2026; Spark covenant comparison, 2026.)
- **CTV (BIP-119, OP_CHECKTEMPLATEVERIFY) + CSFS (BIP-348):** the
  covenant pair that would let a vault pre-commit its withdrawal template.
  Both Draft, no activation timeline. OP_CAT (BIP-347) is marked Complete
  as a proposal but likewise not activated. (PipeFlare covenant comparison,
  17 Nov 2026.)
- **Works today, no soft fork:** pre-signed-transaction vaults (Bryan
  Bishop's 2019 pattern; Revault multisig-vault proof of concept) and
  miniscript timelock wallets — **Liana (Wizardsardine) is in production
  (v13+)**, using timelocked recovery paths without any consensus change.
  The pattern is: pre-sign the clawback transaction at vault creation, hold
  it with a watchtower or the user, and broadcast it if an unauthorized
  trigger appears. (Spark vault comparison, 2026.)

**What it closes.** Both exposures, *provided the delay exceeds the
attacker's key-derivation time and somebody is watching*. Against a CRQC
that derives keys in minutes, a delay of hours is the minimum credible
parameter; days are the conservative choice. The failure mode is
operational, not cryptographic: nobody watching, or a clawback key that is
itself exposed.

**Status for this project.** Not in the Phase 1 plan. It should be: this is
the missing half of the vault design. A presigned-clawback vault is
buildable on Signet today with the existing Taproot/MuSig2 crate plus a
watcher; it needs no soft fork and no new cryptography.

### 2.3 BIP-360 Pay-to-Merkle-Root (P2MR) — the container, not the fix

**What it is.** A new output type, SegWit witness version 2
(`OP_2 <32-byte Merkle root>`, mainnet addresses `bc1z…`). It is Taproot
with the key-path spend removed: the output commits only to the Merkle root
of a script tree, never to a public key. Every spend goes through the script
path. Authors: Hunter Beast (MARA), Ethan Heilman, Isabel Foxen Duke.

**History.** First posted on Delving Bitcoin 8 June 2024 as
Pay-to-Quantum-Resistant-Hash (P2QRH); BIP number assigned 18 December
2024; renamed twice (P2TSH, then P2MR); **merged into the official Bitcoin
BIPs repository 11 February 2026** (v0.11.0). Current version v0.12.1,
status Draft. The first P2MR transaction was executed on Signet
10 September 2025. (Nuri BIP-360 glossary; The Bitcoin Podcast report,
March 2026; DNZN research, Dec 2026.)

**What it closes — and what it does not.** The BIP is explicit: P2MR
outputs "are only resistant to 'long exposure attacks' on elliptic curve
cryptography" and "do not, by itself, protect against short exposure quantum
attacks." It introduces **no post-quantum signature scheme**. Its value is
architectural: it gives a future PQ opcode a place to live. A later BIP
could add opcodes such as `OP_CHECKMLSIG` (via OP_SUCCESSx redefinition)
and the same P2MR outputs would gain full quantum resistance without
another migration. Co-author Ethan Heilman estimates a full migration would
take approximately **seven years** if started immediately.

**Status.** Draft; no activation parameters; no Bitcoin Core implementation;
testnet implementations exist. The merge into the BIPs repository signals
that the proposal meets documentation standards for formal discussion — not
that activation is imminent or endorsed.

**Status for this project.** This is the migration target to name in the
spec's §6 migration policy. Vaults should be designed so the lock output
can move to a `bc1z…` P2MR output when/if it activates, with the PQ
signature leaf added later. Nothing to build against it today except
keeping the vault's script-path spend (which the project already has) as
the canonical path and treating the key path as a convenience to be
removable.

### 2.4 BIP-361 — the sunset clock (and why it matters even though it cannot work yet)

**What it is.** "Post Quantum Migration and Legacy Signature Sunset",
Jameson Lopp with Christian Papathanasiou, Ian Smith, Joe Ross, Steve
Vaile and Pierre-Luc Dallaire-Demers. BIP number assigned 11 February
2026; merged into the BIPs repository 14 April 2026 (PR #1895). Status
Draft, type Informational.

**The mechanism.** Two phases, both counted from an activation that does
not exist yet, and both gated on a post-quantum signature BIP that is
still listed as "TBD" in the header:

- **Phase A** (~160,000 blocks, ~3 years after activation): sending funds
  *to* quantum-vulnerable address types is disallowed. Holders can still
  spend from vulnerable addresses, but only *to* safe ones.
- **Phase B** (2 years after Phase A, ~5 years after activation): ECDSA /
  Schnorr spends are restricted; funds in vulnerable addresses can only move
  via a **quantum-safe rescue protocol** — the draft's example is proving
  knowledge of a BIP-32 hardened parent key, which a quantum attacker
  holding only the recovered on-chain key would not have. For old P2PK
  outputs (including Satoshi's), the text says it is "not currently believed
  possible to construct a rescue protocol."
- **Phase C** (timeline TBD, under research): recovery via zero-knowledge
  proof of BIP-39 seed-phrase ownership.

**Related:** **Hourglass** (Hunter Beast and Michael Casey) rate-limits
P2PK spends to one per block, spreading any movement of those coins across
a long period; BIP-361's authors state compatibility with it.

**Status and honesty check.** Lopp said in April 2026 that BIP-361 is "not
in a position to be adopted" and called it a rough sketch. Its text has not
changed since April 2026. What changed around it: on 3 December 2026 nine
developers made post-quantum signatures their top priority, and on
7 December 2026 a design for a new opt-in output type was published
(as reported by LearnBitcoin, Dec 2026 — secondary source, details not
independently verified here).

**Why it matters for this project.** BIP-361 is a *deadline*, not a
technology. If anything like it activates, every vault that has not
migrated to a PQ output type faces a hard clock: roughly three years from
activation before it cannot receive, five before it cannot spend normally.
The project's migration policy (§6) should be written against that shape
of deadline even though the dates are unknown — the policy is "migrate
within N years of a PQ output type activating", not "migrate someday".

### 2.5 SHRINCS / OP_CHECKSHRINCS — the leading Bitcoin-native PQ signature

**What it is.** A hash-based post-quantum signature scheme designed
specifically for Bitcoin's block-space and wallet constraints, by Blockstream
Research (Jonas Nick and Mikhail Kudinov). Security rests only on SHA-256 —
the hash function Bitcoin already depends on for proof-of-work, address
derivation and Merkle trees — so it adds no new cryptographic assumption.

**History.** SHRINCS introduced December 2025 (IACR ePrint; Delving
Bitcoin). **OP_CHECKSHRINCS** proposed 12 May 2026 (Blockstream Research
blog). First post-quantum-signed transactions broadcast on the **Liquid
sidechain mainnet in March 2026** (verified via Simplicity). **SHRIMPS**
(multi-device sibling) published 27 March 2026. A draft BIP for SHRINCS was
published **27 August 2026** — the first formal post-quantum signature
proposal built specifically for Bitcoin — with a 131-page specification
update on 20 November 2026. (Blockstream Q2 2026 update; postquantum.com,
3 Jun 2026; TFTC, Nov 2026.)

**Numbers.** Single 32-byte public key; two signing paths under it — a
compact **stateful** path (Winternitz one-time signatures in an unbalanced
XMSS-style tree; first signature 324 bytes, compact configuration ~580
bytes) and a stateless SPHINCS+-style fallback that is always available.
Supports BIP-39 seed recovery. Throughput, on Blockstream's figures
(average transaction 2.27 inputs / 2.64 outputs, current block weight
limit): Schnorr 6.5 TPS; **SHRINCS compact path up to 3 TPS**; ML-DSA
~0.5 TPS; SLH-DSA 0.36 TPS. Unlike the NIST schemes, SHRINCS preserves
BIP-32 unhardened key derivation, MuSig and planned cross-input signature
aggregation and silent payments.

**Caveats, stated plainly.** The compact path is **stateful** — the signing
device must track key usage, and reusing a one-time key breaks security.
**No completed formal security proof** as of the August 2026 BIP; no
independent cryptanalysis period; no audit. Blockstream itself says SHRINCS
is not intended to be Bitcoin's "final" signature scheme. A realistic
activation window, assuming the cryptanalysis goes well and consensus
forms, is **2028 at the earliest** (TFTC estimate, Nov 2026). No BIP
number had been assigned as of that reporting.

**Design note that matters for vaults.** The PQ option sits *dormant* in
the Taproot tree. Users only switch to the second path — and pay its cost —
once a CRQC arrives. That is the right pattern for this project too: build
the vault so a PQ leaf can be added to the script tree later without
re-locking.

**Status for this project.** Track, do not build. The candidate to watch
alongside it is ML-DSA (NIST FIPS 204) as the standardized fallback; the
project already uses ML-DSA-65 on the rollup, which is the correct hedge.

### 2.6 QSB — quantum-safe spends today, at emergency prices

**What it is.** Quantum Safe Bitcoin, Avihu Levy (StarkWare), published
9 April 2026, building on Robin Linus's Binohash. It replaces the
signature-size proof-of-work puzzle in Binohash with a **hash-to-sig
puzzle**: the script hashes a transaction-bound public key via RIPEMD-160
and checks whether the output is a valid DER signature — an event with
probability ~2⁻⁴⁶ that depends only on pre-image resistance, not on any
elliptic-curve assumption. A Lamport one-time signature over the
transaction identifier is verifiable entirely within legacy Script
(201-opcode, 10,000-byte limits). Recommended configuration: ~118-bit
second-pre-image resistance under the Shor threat model (roughly half
under Grover), 78-bit collision resistance.

**What it costs and what it proves.** Off-chain GPU search of roughly
**US$ 75–200 per transaction** at publication (about US$ 59 in later
runs); the first QSB transaction was mined 26 August 2026 at a reported
US$ 320 preparation cost. Transactions are consensus-valid but
**non-standard**, so they must go direct to a miner. It does not cover
Lightning channels, and full on-chain assembly/broadcast was still pending
in the open-source implementation as of October 2026.

**Author's own framing.** Levy calls it a **"last-resort measure"**, not a
replacement for protocol-level upgrades. StarkWare's position is that a
soft fork is the better long-term answer. QSB secures one coin at a time;
it does not make Bitcoin as a whole quantum-safe, and it **cannot protect
public keys that are already exposed**.

**Status for this project.** The only mechanism in this memo that works on
mainnet today against a CRQC. Its role in the design is narrow and
specific: the emergency migration tool. If a CRQC is demonstrated while
vaults still sit in Taproot outputs, a QSB-style spend is how a vault's
coins get moved to safety without trusting the broken key — at emergency
cost, one vault at a time. Worth a prototype measurement (cost and
feasibility on Signet) in Phase 2, not a Phase 1 build.

### 2.7 Winternitz / Lamport signatures via OP_CAT — the script-level primitive

**What it is.** Winternitz one-time signatures (WOTS) and Lamport
signatures are hash-based: the public key is the endpoint of a hash chain,
and a signature reveals intermediate hash values that verify by hashing
forward to the key. They are believed to resist Shor's algorithm because
they rest only on hash pre-image resistance.

**Bitcoin status.** OP_CAT (BIP-347, status Complete as a proposal) would
let Script concatenate stack values, which is what makes Lamport/WOTS
verification expressible in Script. OP_CAT is not activated. The
"Winternitz Vault" pattern (conceptual design, December 2025; described in
Ledger's glossary, 2 June 2026) puts assets in a script-protected address
requiring a valid hash-based signature for withdrawal. Trade-offs are
severe: signatures are one-time (every withdrawal needs a fresh vault and a
sweep of the remainder), signatures are large, and the pattern suits
long-term storage, not frequent transactions.

**Status for this project.** Not a Phase 1 build. Relevant as the
*primitive* underneath SHRINCS (which is Winternitz-based) and underneath
the hash-based proof verification in §2.8. The project should understand
WOTS; it should not implement a WOTS vault from scratch while SHRINCS is
being standardized for exactly this purpose.

### 2.8 BitVM2 and the bridge problem — a correction to the project's spec

**The finding.** The GOAT Network / Applied PQC "Post-Quantum Map"
(September 2026) mapped seven surfaces of a Bitcoin layer-2 bridge and
found **six of seven fall to Shor's algorithm**. The sharpest exposure is
**peg custody**: the bridge committee signs with MuSig2 over a Taproot key
path, and a Taproot output commits its output key in the scriptPubKey at
the moment the output is created. A CRQC recovers the secret from that key
and spends. Their conclusion: the fix is BIP-360 — "which is Bitcoin's
timeline." The same exposure applies to BitVM bridges from Citrea and
Bitlayer, which run on mainnet, and to Alpen's Strata bridge (December
2024, now marked historical). (GOAT Network, Sep 2026; verifier.cash,
Nov 2026.)

**The proof-system layer is a second, separate exposure.** The bridge
pipeline wraps a STARK proof into a Groth16 proof over the BN254 curve,
and the Groth16 verifier is what runs in Bitcoin script. Groth16 is
pairing-based and breaks under Shor. BitVM3 (May 2026 paper) garbles a
Groth16 verifier, but the *statement inside* the garbling is still
Groth16 — the garbling is safe and the statement is not. A quantum
adversary would forge the memory check, not attack FRI.

**The 2026 research answer.** "Toward Efficient Post-Quantum Bitcoin
Bridges" (GOAT Network / b10c, 16 November 2026) replaces the Groth16
verifier with a **garbled-circuit verifier for hash-based STARK proofs**
(Ziren WHIR STARK over F₂¹²⁸ with Blake3 commitments — no pairings, no
discrete logarithms, no lattices). Measured cost: the final verifier reads
520,832 input bits and has 175.4M non-free gates (~2.81 GB of garbled
tables); publishing the proof input under translated Winternitz keys takes
**3.93 MvB in 41 standard transactions** (vs 1.11 MvB for the Schnorr
adaptor baseline, which is not post-quantum); a 953 MB off-chain
translation table; a challenged dispute needs ~46 transactions; an
unchallenged claim needs only Kickoff and Take1. A Disprove is a 97 vB
hashlock spend, accepted and mined under strict Bitcoin Core 31.1 policy.
The paper is ePrint 2026/1684 for the Winternitz-to-Lamport translation.

**What this means for Satoshi Mirror — stated plainly, because the current
spec is wrong here.** `QUANTUM_WRAP_SPEC.md` §5.1 describes a "BitVM2
PQC-gated vault (research)" in which "an L1 spend must present a valid
ML-DSA signature, verified optimistically through BitVM challenge-response."
**That mechanism does not exist as described.** BitVM2's dispute path
verifies Groth16 proofs; it cannot verify an ML-DSA signature, and the
Groth16 layer itself falls to Shor — a "PQC gate" built on it would be
guarded by a quantum-breakable lock. The real 2026 research direction is a
**hash-based (STARK) proof verifier**, at a measured cost of ~4 MvB of
on-chain data per assertion. That is research-grade, not Phase 1
buildable, and its cost model (tens of transactions per dispute) rules it
out as a per-vault gate. The spec should be corrected to name the actual
mechanism and its cost, or the item should be restated as "research:
hash-based proof verification for vault release" with no claim that BitVM2
as built provides it.

**A second gap the spec does not mention.** The project's own rollup is a
"Bitcoin-anchored ZK rollup" (QUANTUM_WRAP_SPEC §3). If its ZK proofs are
Groth16/BN254-based, the *rollup's* proof system carries the same
Shor exposure as the bridges above — a quantum adversary could forge a
proof of a lock that never happened and mint unbacked qBTC. The spec's PQC
table covers authorization signatures but never states the quantum
resistance of the ZK proof system itself. STARK/FRI-based proofs are
hash-based and survive; Groth16 does not. This needs a one-line answer in
the spec (which proof system, and whether it is pairing-based).

---

## 3. Which approach realistically closes the L1 backing gap

### 3.1 The honest timeline

| Stage | Mechanism | Closes | Available |
|---|---|---|---|
| 1 | P2WSH vault | Long exposure | Today, no soft fork |
| 2 | Delay + clawback vault (presigned / miniscript) | Long exposure + mempool race, if watched | Today, no soft fork |
| 3 | QSB-style hash-puzzle spend | Single emergency migration | Today, ~US$ 59–200 per spend |
| 4 | BIP-360 P2MR output type | Long exposure, Taproot-style | Draft; no activation timeline |
| 5 | PQ signature opcode (SHRINCS, or ML-DSA/SLH-DSA) | Long + short exposure, fully | SHRINCS BIP Aug 2026, no number, no proof; earliest realistic activation 2028; then ~7-year migration |
| 6 | BIP-361-style sunset | Forces migration on a clock | Draft; gated on stage 5; cannot take effect yet |

Full closure is stage 5, and it arrives on Bitcoin's governance timeline,
not the project's. The project's job is to survive stages 1–3 indefinitely
and to be *ready* for stages 4–5 the day they activate — which means
keeping the vault's script-path spend canonical and the key path removable.

### 3.2 What Phase 1 should build or prototype now

The Phase 1 prototype (Signet DLC, mSPY + mAAPL) should build, in order:

1. **WP2b — the P2WSH vault variant.** Already planned; build it next.
   Acceptance as written in `PHASE1_PLAN.md`: funds and releases on Signet,
   with the measured cost difference against the Taproot vault stated
   (transaction size, fee, signing flow). Make it the **default vault** for
   Phase 1 unless the project owner decides otherwise — it is the only change in this
   memo that unilaterally removes the exact exposure §5.1 names.
2. **A delay-plus-clawback path on the vault.** New work package. Build
   the presigned-clawback form first (no soft fork): at vault creation,
   pre-sign a recovery transaction to a safe address; a watcher (the
   operator, or the user) broadcasts it if an unauthorized trigger is seen.
   Measure the delay parameter against the Google attack runtime (minutes):
   the delay must be hours at minimum; days are the conservative choice.
   Prototype on Signet; record the false-positive cost (an honest trigger
   that gets clawed back by mistake) as well as the theft case.
3. **A written CRQC trigger policy.** The emergency pause (§4 of the spec)
   fires "on oracle attestation" when a CRQC is "credibly demonstrated" —
   nobody has defined who attests or what counts. Write it now, while
   there is no emergency: candidate triggers are a public key break
   demonstrated on a test key (as Project Eleven's prize does at small
   scale), a NIST/NSA advisory, or a BIP-360/361 activation event. This is
   a policy document, not code, and it is the cheapest item in this memo.
4. **Track, do not build:** BIP-360 P2MR (name it as the migration target
   in §6), SHRINCS (follow the BIP's security-proof progress), and the
   GOAT hash-based STARK verifier (follow the on-chain cost trend).
   Revisit quarterly; the numbers move fast — they moved 20× in one paper
   in March 2026.
5. **Do not build in Phase 1:** a BitVM2 ML-DSA gate (the mechanism does
   not exist as specified — see §2.8), a from-scratch WOTS vault (SHRINCS
   is the standardized form of that idea), or a QSB migration flow (keep as
   a documented emergency procedure, prototype the cost measurement in
   Phase 2).

---

## 4. Recommendations, ranked by impact

### R1 — Make the P2WSH vault the Phase 1 default (build WP2b now)

*Impact: highest. Cost: half a day (per the Phase 1 plan). No soft fork.*
It removes the exact exposure §5.1 names — the aggregate public key visible
from lock time — using deployed Bitcoin. The cost is Taproot privacy and key
aggregation, which a rarely-spent vault does not need. If the project owner prefers to
keep Taproot as the default, the fallback is P2WSH as the opt-in
"high-assurance vault" with the trade-off stated in the docs.

### R2 — Add a delay-plus-clawback recovery path to the vault

*Impact: highest for the case R1 does not cover. Cost: one work package,
Signet-prototypeable today.*
This is the only construction in this memo that survives the mempool race,
because it turns theft into a detectable, reversible event. Presigned
clawback first (no soft fork); CTV/CCV vault opcodes later if they
activate. Set the delay in hours at minimum, days preferred, and state the
watcher requirement explicitly — an unwatched delay protects nothing.

### R3 — Correct the BitVM2 PQC-gate claim in QUANTUM_WRAP_SPEC §5.1 and audit the rollup's ZK stack

*Impact: prevents the project from building on a false premise. Cost:
documentation plus one verification task.*
Two corrections: (a) BitVM2 as built verifies Groth16 proofs and cannot
gate a spend on ML-DSA; the real direction is hash-based STARK
verification at ~4 MvB per assertion (GOAT, Nov 2026). (b) State the
quantum resistance of the Mirror Chain's own ZK proof system — STARK/FRI
survives Shor, Groth16/BN254 does not. If the rollup uses Groth16, that is
a second L1-adjacent gap of the same kind as §5.1 and it belongs in the
risk register next to it.

### R4 — Write BIP-360 P2MR into the migration policy (§6) as the target, with SHRINCS as the signature candidate

*Impact: makes the long-term migration a plan instead of a hope. Cost: a
policy paragraph plus quarterly tracking.*
Two-step migration: P2MR container first (hides the key), PQ signature
leaf second (SHRINCS preferred for its Bitcoin-native size profile and
SHA-256-only assumptions; ML-DSA/SLH-DSA as the NIST fallback). Express the
deadline in BIP-361's shape — migrate within a fixed window of a PQ output
type activating — even though the dates are unknown.

### R5 — Write the CRQC emergency-pause trigger policy now

*Impact: the pause is the only lever that works before migration exists;
an undefined trigger is a lever that will not be pulled in time. Cost: one
policy document.*
Define who attests (named parties or a stated evidence bar, not "the
oracles"), what evidence counts (demonstrated key break, NIST/NSA advisory,
BIP activation event), and what the pause does and does not do (it stops
new minting; it cannot un-steal locked bitcoin — the spec already says
this, and the policy should repeat it so nobody mistakes the pause for a
remedy).

---

## 5. Corrections to the current design (sources contradicting the spec)

1. **§5.1, "BitVM2 PQC-gated vault (research)".** Contradicted by the
   2026 literature: BitVM2's dispute mechanism is Groth16-based and falls
   to Shor; it cannot verify ML-DSA. The correct research item is
   hash-based STARK proof verification for vault release (GOAT, 16 Nov
   2026), at ~3.93 MvB per assertion. Proposed replacement text is in §4,
   R3.
2. **§5.1, "hiding buys time, not immunity" (P2WSH).** Correct, but
   understated as of March 2026: the Google attack runs in minutes against
   a ~10-minute confirmation window, so the mempool race is a real race.
   The spec should quantify it and point at R2 (delay + clawback) as the
   answer, rather than leaving P2WSH as the last word.
3. **§4 table (PQC layers).** The table covers authorization signatures
   and key exchange but never states the quantum resistance of the ZK proof
   system that proves locks to the rollup. If that system is pairing-based,
   the rollup has a Shor exposure the table omits. One line in the spec
   would close this.
4. **§6 migration policy.** "Full migration to PQC L1 addresses happens
   only when Bitcoin itself adopts them" is true but unactionable. It
   should name BIP-360 P2MR as the target output type, SHRINCS as the
   leading signature candidate, and a BIP-361-shaped deadline window.
5. **No contradiction found** in the spec's core claims: the Taproot key
   exposure, the mempool race, the insurance fund's inability to cover a
   total backing loss, and the statement that the wrap is quantum-resistant
   while the L1 backing is not are all consistent with the 2026 sources.
   The GOAT/Applied PQC analysis independently reaches the same conclusion
   for every Bitcoin L2 bridge: peg custody is the sharpest exposure, and
   the fix is BIP-360 on Bitcoin's timeline.

---

## 6. Open questions only the project owner can decide

1. **Default vault:** P2WSH as the Phase 1 default (R1), or Taproot
   default with P2WSH as an opt-in high-assurance vault? The trade is
   privacy/key-aggregation against closing the long-exposure hole now.
2. **Vault delay:** how long a clawback delay is acceptable for user
   experience — hours, or days? The delay is the security parameter
   against a minutes-scale quantum attack, so shorter is weaker.
3. **Watcher duty:** who watches for unauthorized vault triggers — the
   operator, the user, or a third-party watchtower — and who pays for it?
   An unwatched delay protects nothing.
4. **Insurance fund scope:** does the 5% fund cover a quantum theft of a
   *single* vault (plausible) as well as a total backing loss (impossible
   by the fund's own arithmetic)? The policy should say so explicitly.
5. **CRQC trigger:** who attests that a cryptographically relevant quantum
   computer exists, and what evidence counts — a demonstrated key break, a
   NIST/NSA advisory, a BIP activation? (Open decision already noted in
   spec §6; still open.)
6. **Engagement:** should the project only track BIP-360/SHRINCS, or
   contribute review/implementation effort to them? Tracking is free;
   contributing costs time and buys influence over the timeline the whole
   design depends on.

---

## Sources

Dated sources consulted 11 December 2026. Secondary summaries are marked
as such; primary sources (BIP texts, papers, vendor blogs) are preferred
where available.

- Hunter Beast, Ethan Heilman, Isabel Foxen Duke, "BIP-360: Pay-to-Merkle-Root
  (P2MR)", v0.12.1, Status: Draft. Merged into bitcoin/bips 11 Feb 2026.
  https://github.com/bitcoin/bips/blob/master/bip-0360.mediawiki
  (summarized: https://nuri.com/glossary/bip-360 ;
  https://research.dnzn.dev/post-quantum/bitcoin-quantum-threat/ ;
  https://thebitcoinpodcast.com/reports/bitcoin-post-quantum)
- Jameson Lopp et al., "BIP-361: Post Quantum Migration and Legacy Signature
  Sunset", Status: Draft, Informational. Assigned 11 Feb 2026; merged
  14 Apr 2026. https://bips.dev/361/
  (summarized: https://www.learnbitcoin.com/glossary/bip-361 ;
  https://chain.link/article/bitcoin-becoming-quantum-resistant)
- Ryan Babbush et al. (Google Quantum AI), "Securing Elliptic Curve
  Cryptocurrencies against Quantum Vulnerabilities", 30 Mar 2026, revised
  15 Apr 2026. IACR ePrint 2026/625; arXiv:2603.28846.
  (summarized: https://www.fireblocks.com/blog/google-quantum-research-institutional-crypto-security)
- Iosif M. Gershteyn & Jacob A. Alber, "Quantum Horizon: An evaluation of
  quantum computing as a threat to Bitcoin and Ethereum", 4 Jun 2026.
  https://arxiv.org/pdf/2606.14484
- Jonas Nick & Mikhail Kudinov (Blockstream Research), SHRINCS (Dec 2025);
  Jonas Nick, "OP_CHECKSHRINCS: A Hash-Based Signature Opcode for
  Post-Quantum Bitcoin", 12 May 2026.
  https://blog.blockstream.com/op_checkshrincs-a-hash-based-signature-opcode-for-post-quantum-bitcoin
  ; draft BIP published 27 Aug 2026 (summarized:
  https://www.tftc.io/shrincs-bip-post-quantum-bitcoin-signature-tradeoffs ;
  https://postquantum.com/security-pqc/shrincs-op-checkshrincs-bitcoin-pqc/ ;
  https://blog.blockstream.com/blockstream-quarterly-update-q2-2026)
- Avihu Levy (StarkWare), "Quantum-Safe Bitcoin Transactions Without
  Softforks" (QSB), 9 Apr 2026.
  https://raw.githubusercontent.com/avihu28/Quantum-Safe-Bitcoin-Transactions/main/paper/QSB.pdf
  (first mainnet transaction 26 Aug 2026; status:
  https://quantum.starkware.co/research/quantum-safe-bitcoin ;
  https://www.coindesk.com/markets/2026/04/10/quantum-safe-bitcoin-now-possible-without-a-soft-fork-but-costs-usd200-a-pop)
- GOAT Network / Applied PQC, "A Post-Quantum Map", September 2026.
  https://www.goat.network/news/a-post-quantum-map
- "Toward Efficient Post-Quantum Bitcoin Bridges" (garbled STARK verifier),
  16 Nov 2026. https://mirror.b10c.me/delvingbitcoin-org/2026-11-16-toward-efficient-post-quantum-bitcoin-bridges-id3079.html
  (Winternitz-to-Lamport translation: IACR ePrint 2026/1684)
- BIP-345 (OP_VAULT): Status Closed, withdrawn May 2025 in favour of
  BIP-443 (OP_CHECKCONTRACTVERIFY). https://en.bitcoin.it/wiki/OP_VAULT
  (summarized: https://www.spark.money/tools/bitcoin-covenant-opcode-comparison ;
  https://www.spark.money/tools/bitcoin-vault-custody-solution-comparison ;
  https://www.pipeflare.io/learn/what-is-a-bitcoin-covenant)
- NIST, Post-Quantum Cryptography Standards FIPS 203/204/205, finalized
  13 Aug 2024. https://csrc.nist.gov/projects/post-quantum-cryptography
- US ONCD / NSA / CISA joint statement, 2 Dec 2026 (summarized:
  https://coinshares.com/insights/knowledge/should-bitcoin-holders-worry-about-the-quantum-and-ai-warnings-/)
- Project Eleven Q-Day Prize: 15-bit elliptic-curve key broken
  24 Apr 2026 (summarized: https://banxa.com/learn/security-and-self-custody/can-quantum-computers-break-bitcoin)
- Winternitz Vault pattern (conceptual, Dec 2025):
  https://www.ledger.com/academy/glossary/winternitz-vault ;
  https://hackernoon.com/bitcoins-quantum-migration-playbook-every-proposal-compared
- Lamarr Labs field guides (secondary summaries, Dec 2026):
  https://fieldguide.lamarrlabs.com/Post-Quantum-Blockchains ;
  https://fieldguide.lamarrlabs.com/Bitcoin-and-Blockchain-Quantum-Risk
