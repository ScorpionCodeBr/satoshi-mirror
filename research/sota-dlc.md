# State of the Art: Discreet Log Contracts (DLCs) on Bitcoin

Research date: **2026-12-11**. Scope: the DLC specification, Rust implementations,
adapter (adaptor) signatures, oracle attestation formats, CET construction, and
known limitations — as they bear on the Satoshi Mirror Phase 1 Signet prototype
(mSPY + mAAPL, `prototype/vault` crate `mirror-vault`).

Status of this note: research only, local file, no code changed, no funds involved.
American English throughout, per project rule. Every dated claim below cites the
source it was checked against on 2026-12-11. Where a secondary source (a survey
or explainer) is the only source for a claim, that is marked. Where the project's
current design contradicts the spec or the live ecosystem, that is stated plainly
instead of smoothed over.

---

## 1. The state of the art today

### 1.1 The specification is still a draft, and v0 has no release

- The canonical specification lives at
  `discreetlogcontracts/dlcspecs` (created 2019-12-20). As crawled on
  2026-12-11 it has 142 commits, **0 releases, 0 tags**, and its README still
  opens: "The specifications are currently a work-in-progress and currently
  being drafted."
- The v0 milestone (`v0Milestone.md`, read in full on 2026-12-11) is structured
  in phases. What is DONE:
  - Phase 1: enumerated-outcome DLCs, unsigned numeric-outcome DLCs,
    generalized `contract_info` TLV, removal of range-outcome DLCs.
  - Phase 1.5: multi-oracle support for *corresponding* outcome sets.
  - Phase 2 (partial): updated ECDSA adaptor signatures, disjoint-union DLCs.
- What is still IN PROGRESS, i.e. **undecided or unfinished at v0**:
  - Updated Phase 1 test vectors.
  - **Oracle interface stability — attestations.** Two competing attestation
    generation algorithms are on the table: the current spec (BIP 340 Schnorr
    over tagged hashes, tag `attestation/v0`) and a Lloyd Fournier proposal
    described as more efficient and flexible. "No final decision has yet been
    made … pending further discussion as well as benchmarking which will be
    done in rust-dlc." Implementations are told to use the current spec "for
    the sake of interoperability" in the meantime.
  - Signed numeric-outcome DLCs (negative prices).
  - Multi-oracle support for *non-corresponding* outcome sets.
  - Simple fraud proofs.
- What is explicitly **out of v0 scope (future work)**: DLC transfers/updates,
  option-style DLCs, complex compound outcomes, **Segwit v1 (Taproot) DLCs**,
  and Lightning DLCs. The README's future-work list says the same.

**Consequence, stated plainly:** there is no stable, released DLC standard to
comply with. Anyone building DLCs in December 2026 is building against a
moving draft. That is normal for this field, but it means "spec-compliant" is
not currently a well-defined property — and, more importantly for this
project, **Taproot DLCs are explicitly not in v0 at all**. A Taproot-native
DLC design is ahead of the spec, not an implementation of it (see §2.2).

### 1.2 The oracle attestation format is split in two incompatible lineages

The spec (`Oracle.md`, read in full on 2026-12-11) defines the signing
algorithm as:

- Outcomes encoded as UTF-8 strings with NFC normalization.
- `Sign(sk, message, tag)`: `H = tag_hash("DLC/oracle/" || tag)`,
  `m = H(message)`, return `BIP340_sign(sk, m)`.
- Outcome values are signed with tag `attestation/v0`, i.e. the tag hash is
  over `"DLC/oracle/attestation/v0"`.
- An oracle announces an event first (public key, one nonce R-value per digit
  to be signed, earliest attestation time, event descriptor, event ID), then
  publishes the attestation (the signature) at maturity. Announcements are
  signed, so an oracle can be held accountable for committing to an event.

The live ecosystem does **not** uniformly follow this. A May 2026 survey of
the DLC oracle ecosystem (Logos RFP appendix, `logos-co/rfp`, appendix
`oracle-ecosystem.md`) documents the split:

- **Plain SHA-256 lineage** — the oracle signs `SHA256(message)` with no tag.
  Used by Pythia (DLC Markets, the only live mainnet DLC oracle in the
  survey), the P2PDerivatives reference oracle (repo dormant since 2022-05-24),
  and the rust-dlc reference verifier (`OracleAnnouncement::validate` and
  `OracleAttestation::validate`).
- **Tagged SHA-256 lineage** — the spec-correct path. Used by Kormir, Ernest
  (on hiatus since 2025-06-02), and Sibyls in `dlc_v0` mode (operator dead,
  repo deleted).

The two lineages sign **different bytes for the same message**. An
attestation verified under one lineage does not verify under the other. Any
implementation must pick one lineage and reject the other, or maintain both
code paths. The survey's own conclusion: the plain-SHA-256 path captures the
more numerous and historically deployed publishers; the tagged path captures
Kormir, Ernest, and any future deployments that follow the canonical
reference.

Live publisher status (same May 2026 survey, corroborated by November 2026
surveys):

- **Pythia** (DLC Markets): live on mainnet, BTC/USD only, attests every
  minute, single oracle public key, no key rotation, no public attestation
  index. Plain SHA-256.
- **Kormir** (dlcdevkit): active library, monthly releases continuing through
  March 2026. Nonces are derived from the event ID with HMAC, so a restored
  or duplicated oracle can never reuse a nonce and leak its key; it also
  supports oracle key rotation.
- **Sibyls** (Lava): operator dead, repo deleted. Lava abandoned DLCs in late
  2025 and went custodial.
- **Magnolia Financial** (powers Lygos institutional lending): live and
  commercial, attestations described as dlcspecs-shaped BIP-340, but the
  endpoint requires an API key and there is no public attestation explorer.
  Closed source.
- **P2PDerivatives oracle**: dormant since 2022. **Ernest**: on hiatus.

Net: as of late 2026 there is effectively **one public, live DLC oracle
(Pythia), and it only publishes BTC/USD**. There is no public DLC oracle for
equity prices. Any project needing SPY/AAPL attestations must run its own
oracle (which is what Satoshi Mirror Phase 1 already plans — see §2.4).

### 1.3 Adaptor signatures: Schnorr is the simple case, ECDSA is the legacy case

The DLC construction rests on adaptor signatures: a party pre-signs each CET
with a signature that is only completable once the oracle publishes its
attestation for that outcome. The oracle's signature scalar `s` is the
adaptor secret; adding it to the partial signature yields a valid signature,
and subtracting the partial from the valid signature recovers `s` (which is
how the counterparty completes their own CET).

- **Schnorr adaptors** (BIP 340) are simple and provably secure under standard
  assumptions because Schnorr signatures are linear. This is the construction
  Taproot makes practical, and it is why Taproot-native DLCs are the direction
  of travel.
- **ECDSA adaptors** exist in the spec (`ECDSA-adaptor.md`, updated per
  Lloyd Fournier's specification, implemented in `secp256k1-zkp`) because the
  pre-Taproot spec targets ECDSA. They are more complex: the original
  construction needed extra zero-knowledge proofs to prove adaptor
  correctness. rust-dlc's `dlc` crate implements ECDSA adaptor machinery
  (`secp_utils.rs`: adaptor points from oracle data, adaptor signature
  creation/verification, CET finalization from attestations).

The project's vault already uses Schnorr/MuSig2 throughout, so the Schnorr
adaptor construction is the natural fit — but note that the Schnorr adaptor
machinery is **not yet in the prototype**: `mirror-vault` today has mint math,
MuSig2 aggregation, the Taproot tweak, and an offline-signed key-path release
spend. There are no adaptor signatures and no CETs yet. The vault as built is
a 2-of-2 MuSig2 vault with a cooperative release path; the DLC settlement
path (CETs locked by adaptor signatures to oracle attestations) is the
missing piece, and it is the piece that makes it a DLC at all (§2.1).

### 1.4 CET construction: enumerated is trivial, numeric needs the full machinery

The spec's numeric-outcome documents (`NumericOutcome.md`,
`NumericOutcomeCompression.md`, `PayoutCurve.md` — all read via the spec repo)
define a three-part pipeline that is the state of the art for price-based
contracts:

1. **Digit decomposition.** The oracle signs each digit of the numeric
   outcome individually (one nonce R-value per digit; base 2, 10, or 16, with
   `base = 2` leaning to become the required value in v0). A 6-digit decimal
   price needs 6 signatures, not one per possible price.
2. **Payout curve.** The offerer's payout is a piecewise function over the
   outcome domain, serialized compactly. The curve — not an outcome table —
   is what the parties agree on.
3. **Rounding intervals + compression.** Any interval of the domain with a
   constant payout compresses to a *logarithmic* number of adaptor signatures
   instead of one per outcome, by building adaptor points that use only a
   prefix of the digit attestations (an adaptor point that ignores some digits
   covers every outcome agreeing on the used digits). Flat extremal payouts —
   the normal case for a contract with caps/floors, e.g. liquidation
   thresholds — compress to negligible size. Rounding intervals let
   near-flat portions compress too, at the cost of bounded rounding error in
   payouts. Pre-computing and memoization of adaptor points are specified
   optimizations.

Worked scale from the spec's own example: a BTC/USD rate in `[000000,
999999]` is covered with 6 R-values; outcomes below $10,000, between
$10,000–$10,999, $11,000–$19,999, $20,000–$99,999, and above $100,000 are
each covered by a handful of adaptor points using only the leading digits.
rust-dlc's `dlc-trie` crate implements the trie storage for these compressed
CET sets.

For Satoshi Mirror the consequence is direct (§2.3): a synthetic mirror's
payout is a function of a *price*, so enumerated CETs are not an option at
any realistic precision. A $0–$200,000 price range in cents is 20,000,000
outcomes enumerated — impossible — versus ~8 decimal digits plus compressed
flat tails with the numeric pipeline. Any CET work must start from the
numeric pipeline, not from enumerated outcomes.

Two further construction rules from the current implementation practice
(DDK 2.0, see §1.5):

- **Refund transaction first.** Every DLC pre-signs a timelocked refund
  transaction before funding, so a silent oracle or a stalled counterparty
  cannot brick the funds. The refund is the liveness guarantee.
- **CET locktime ≤ event maturity.** DDK 2.0.0-rc.8 restored the 1.x rule
  that a CET's locktime may be *earlier* than the closest oracle event
  maturity, so CETs can broadcast as soon as the oracles attest and
  contracts can close early. (An earlier 2.0 release candidate had required
  equality; the project reverted it as a bug fix.)

### 1.5 Implementations: rust-dlc is the reference, DDK 2.0 is where the momentum is

| Implementation | Language | State as of Dec 2026 |
|---|---|---|
| **rust-dlc** (`p2pderivatives/rust-dlc`) | Rust | Latest release **0.8.0 (13 Dec 2025)**. README warning, still current: "This library is still in early stage … We thus recommend avoiding using it on main-net at the moment." "Mainly based on the DLC specifications but is not yet fully compliant." Crates: `dlc` (tx creation/signing/verification), `dlc-trie`, `dlc-manager`, `p2pd-oracle-client`. Active `taproot-dlc` branch (research implementation, MuSig2 + Schnorr adaptors) — not merged into the spec path. |
| **dlcdevkit / DDK** (`bennyhodl/dlcdevkit`) | Rust | The most active DLC codebase. **v1.1.0 (June 2026)**; **2.0.0-rc.11 published 2026-12-08** (three days before this note). OpenSats-funded since 2023, 600+ commits, 25k+ downloads, Lygos runs on it. 2.0 ("moon math" release): stateless contracts (whole lifecycle from three wire messages + PSBTs, no manager/DB/chain client), PSBT as the signing boundary (fund from a DDK wallet, raw xpriv, descriptor, or hardware signer), **splicing** (a new contract spends the previous contract's 2-of-2 output, so rollovers are one transaction), adaptor signatures + numeric outcomes with digit-decomposition tries and payout curves, custom TLV records, Kormir oracle client. `ddk-node` defaults to Signet + Mutinynet Esplora + Kormir oracle. |
| **bitcoin-s** (Suredbits) | Scala | Reference implementation for spec interoperability; executed the first mainnet DLC (8 Sep 2020, Stewart/Dorier, US election bet). Mature but Scala, not Rust. |
| **cfd-dlc** (Crypto Garage) | C++/Rust | Maintained; used inside the P2PDerivatives app. |
| **DLC.Link** | TypeScript | `dlc-btc-lib`; iBTC self-wrapped BTC on Ethereum/Arbitrum, attestor layer + Chainlink. Live. |
| **NDLC** (Nicolas Dorier) | C# | Experimental, BTCPay Server oriented. |

Other live pieces of the ecosystem:

- **Kormir** (oracle library + server, part of the DDK project): HMAC-derived
  nonces, key rotation, HTTP and Nostr clients, WASM builds. The only oracle
  implementation under active maintenance found in this survey.
- **dlc-gym** (DDK project): a playground for DLC locking constructions —
  the funding/CET/refund glue stays fixed and the locking mechanism is a
  plug-in, so adaptor-signature DLCs can be compared against covenant
  versions built with CTV, OP_CAT, and CSFS on the same oracle and the same
  transactions. **dlcat** is a similar effort.
- **DLC channels and DLC factories (2025).** DLC channels settle repeated
  DLCs inside a Lightning-like channel with buffer and settle transactions
  instead of per-outcome CETs. DLC factories (January 2025) create multiple
  DLCs from a single on-chain funding transaction with perpetual extension.
  Both address the same weakness: one on-chain funding per contract is
  expensive when contracts are short-lived or repeated. 10101 — the first
  self-custodial DLC trading app and the main production test of DLC
  channels — shut down in November 2024, citing traction and scalability
  limits.

### 1.6 Production reality: lending won, consumer trading died, derivatives are beta

- **First mainnet DLC:** 8 September 2020 (Suredbits/ BTCPay, US election).
- **DLC Markets** (LN Markets team): mainnet September 2024, trustless OTC
  derivatives (futures, options, hashrate), coordinator role for matching,
  Pythia oracle, $3M seed. Still in beta with a sign-up waitlist as of late
  2025 (secondary source: Spark Money platform comparison, crawled
  2026-12-10).
- **Liquidium:** 102,000+ DLC loans, $450M borrowing volume, $8M+ lender
  interest, no reported security incidents (secondary source: Spark Money
  use-case survey, crawled 2026-12-10). The most commercially successful DLC
  use case to date, and it is *lending*, not trading.
- **Lygos Finance:** launched August 2025 after acquiring Atomic Finance's
  DLC technology (Atomic's options vaults did ~$140M cumulative volume, then
  the consumer app was sunset). Institutional BTC-backed lending, $25,000–
  $100M loans, 60–75% LTV, runs on DDK, Magnolia oracle (closed source).
- **DLC.Link (iBTC):** live on Ethereum and Arbitrum.
- **Dead or pivoted:** 10101 (Nov 2024), Atomic Finance consumer app (Aug
  2025, absorbed into Lygos), Lava (abandoned DLCs late 2025, went
  custodial Sept 2025), Sibyls oracle (repo deleted).

The pattern is consistent across three independent surveys (Spark Money,
November–December 2026; ungovernable.tech, 2026-11-23): the DLC *protocol*
outlived the companies built on it. What killed the consumer apps was
traction, UX complexity, and liquidity — not a cryptographic failure. Lending
is the use case that found product-market fit; per-trade derivatives remain
early-stage.

### 1.7 Known limitations and attacks

1. **Oracle trust is not eliminated, only constrained.** The spec itself
   notes its design "does not by itself prevent a contracting party from
   colluding with an oracle." An oracle can lie or go silent. What the
   construction buys: the oracle is cryptographically blind (it never learns
   which contracts used its nonces), and oracle fraud is *provable* — a
   signature on the wrong outcome is a publicly verifiable, publishable
   object. Provability is not prevention: a false attestation still settles
   the wrong CET. Mitigations are threshold oracles (k-of-n; spec Phase 1.5
   DONE for corresponding outcomes, non-corresponding IN PROGRESS) and the
   refund path.
2. **Nonce reuse leaks the oracle's key.** A Schnorr signer that reuses a
   nonce `R` across two different messages leaks its secret key. This is the
   sharpest operational risk for any DLC oracle, and the reason Kormir
   derives nonces from the event ID with HMAC. Any oracle the project runs
   must treat nonce discipline as a security invariant, not a nicety.
3. **Transaction pinning against timelocked refunds.** DLCs rely on a
   timelocked refund transaction. If a counterparty can pin the settlement
   transaction, the refund timelock may expire first and the settlement is
   wrong. This is the same class of attack as Lightning pinning. Defences
   shipped in Bitcoin Core: full RBF (v29.0, April 2025), ephemeral dust
   (v29.0), and **cluster mempool (v31.0, April 2026)**, which replaces
   ancestor/descendant limits with cluster-based linearization and a new RBF
   rule that a replacement must strictly improve the mempool's feerate
   diagram — closing all known cases where a replacement makes the mempool
   worse for miners. Pinning risk for DLCs is rated medium (secondary
   source: Spark Money pinning survey, crawled 2026-12-10); cluster mempool
   reduces it but the refund timelock still has to be long enough and the
   fee-bumping strategy explicit.
4. **Adaptor-secret extraction is by design — and is a feature with a
   sharp edge.** Completing one CET reveals the oracle's adaptor secret `s`,
   which lets the counterparty complete their corresponding CET. That is how
   the protocol works. It also means the oracle's attestation scalar becomes
   public the moment any CET settles.
5. **Privacy is "discreet", not anonymous.** Funding and settlement are
   on-chain. A Taproot key-path cooperative close looks like an ordinary
   single-signature spend (the best case), but transaction patterns, wallet
   behavior, and the oracle's public announcements can still leak
   information. The oracle's blindness holds only if the oracle never learns
   which contracts reference its nonces — true for public announcements, but
   a project-run oracle that also serves the project's own users may learn
   more through side channels.
6. **No arbitrary computation.** A DLC cannot run code on Bitcoin. It can
   only release pre-signed payout splits. Anything the design describes as
   "the oracle decides X" must be reducible to a pre-committed payout
   function evaluated at an attested number.
7. **Covenants would simplify DLCs, but no soft fork is active.** CTV +
   CSFS would let a DLC be expressed as a covenant instead of a CET/adaptor
   thicket (Optech covered a 2025 summary/criticism). `dlc-gym` exists
   precisely to compare the two on equal footing. As of December 2026 there
   is no activated or scheduled covenant soft fork (a BIP-110 soft-fork
   attempt failed to activate in 2026, per a secondary source). Covenant
   DLCs are a research direction, not a plan.
8. **Quantum exposure is inherited, not fixed by DLCs.** Schnorr/MuSig2
   adaptors are discrete-log cryptography. A cryptographically relevant
   quantum computer breaks the vault, the adaptors, and the oracle
   signatures alike — the same L1 backing gap already recorded in
   `QUANTUM_WRAP_SPEC.md` §5.1. Nothing in the DLC construction mitigates
   it; the PQC layer in this project covers rollup authorization, not the
   vault.

---

## 2. What this means for the Phase 1 Signet prototype

Current local state (verified against the repo on 2026-12-11):

- `mirror-vault` has four modules: `terms` (integer-satoshi mint math),
  `musig` (MuSig2 aggregation), `taproot` (BIP 341 tweak + P2TR funding
  address, pinned to the BIP 341 wallet test vector), and `release`
  (offline-signed Taproot key-path release spend: 1-in/1-out, 111 vB,
  10 bps redeem fee, MuSig2 session under the TapTweak-applied aggregate;
  signature verifies against the Taproot output key and fails against the
  untweaked aggregate; a 1-sat output change breaks the sighash). 22 Rust
  tests, clippy and fmt clean.
- `PHASE1_PLAN.md` WP3 (next) is a single-oracle attestation service: one
  signer, Finnhub daily close as the price source, attestation JSON
  (canonical, keys sorted, no whitespace), and — as currently written —
  **"sign its SHA-256 with a plain Schnorr signature"**.
- WP2b is a P2WSH vault variant, motivated in the plan as research for the
  quantum-backing gap (§5.1).
- No adaptor signatures, no CETs, no refund transaction, no funding
  transaction broadcast yet (faucet-blocked). The demo mint is US$ 10 of
  mSPY (37,895 sats locked) and the canonical mint US$ 10,000 (37,894,737
  sats).

### 2.1 The vault built so far is a vault, not yet a DLC

The honest framing: `release.rs` is a **cooperative close**. Two parties
agree, sign the release under the tweaked aggregate, and the money moves in
one key-path spend that looks like an ordinary Taproot spend. That is the
best possible settlement path in DLC practice — cheapest, most private — and
the prototype already has it, tested.

What makes a DLC a DLC is the *non-cooperative* path: CETs pre-signed with
adaptor signatures, each completable only by the oracle attestation for its
outcome, plus a pre-signed refund. None of that exists yet. Until it does,
the prototype proves funding and release mechanics, not DLC settlement.
That is fine for Phase 1 — it is the correct order of construction (funding
and release first, CETs second) — but the docs should not call the current
vault "a DLC" without the qualifier. Suggested wording: "Taproot 2-of-2
vault with cooperative key-path release; CET/adaptor settlement is WP4."

### 2.2 The Taproot-native design is ahead of the spec — say so, and keep it

dlcspecs v0 explicitly defers Taproot DLCs to future work. The prototype's
choices — P2TR funding output, MuSig2 aggregate as the internal key, TapTweak,
key-path cooperative close — are therefore **not** spec-compliant DLCs, and
they cannot be made spec-compliant by tweaking a constant: the spec's v0
funding output is a pre-Taproot 2-of-2 (P2WSH) and its adaptors are ECDSA
(`secp256k1-zkp`), with Schnorr adaptors as the Taproot-future direction.

This is a defensible divergence, and the prototype should keep it:

- Schnorr adaptors are simpler and provably secure under standard
  assumptions; ECDSA adaptors need the extra machinery the spec itself
  flags.
- A cooperative close under Taproot is a single-signature spend —
  indistinguishable from an ordinary payment — which is the strongest
  privacy property the DLC idea offers.
- The whole vault (terms, MuSig2, tweak, release) is already built and
  tested on this shape. Rebuilding it pre-Taproot would throw away the
  tested code to chase a draft spec that has no release.

But the divergence must be recorded as a decision, not assumed away. Two
corollaries worth writing into `PHASE1_PLAN.md`:

- There are **no spec test vectors** for the Taproot-native path. The
  prototype's vectors are its own (BIP 341 wallet vector for the tweak,
  self-made vectors for the release). Cross-checking against rust-dlc /
  DDK test vectors is only possible for the shared sub-pieces (BIP 340
  signatures, MuSig2 aggregation), not for the DLC protocol messages.
- The **WP2b P2WSH variant is doubly motivated**: it is the quantum-gap
  research already planned, *and* it is the funding shape dlcspecs v0
  actually specifies. If interop with rust-dlc / bitcoin-s ever becomes a
  goal, WP2b is the bridge — it just needs ECDSA adaptors instead of
  Schnorr ones. Keep WP2b alive for that reason even if the quantum
  argument alone would not justify it.

### 2.3 The CET work must be numeric from the start

mSPY and mAAPL settle on a *price*. The only feasible CET construction for
a price is the spec's numeric pipeline: digit decomposition (one oracle
nonce per digit), a payout curve (piecewise, with flat extremal payouts at
the liquidation caps), rounding intervals, and prefix-grouped adaptor
points. Enumerated CETs are not a stepping stone here — a price in cents
over any realistic range is millions of outcomes. Starting with enumerated
CETs for "simplicity" would produce code that has to be thrown away.

Concretely, for the Phase 1 demo the payout curve is simple and should be
kept simple: the mirror's payout as a function of the asset price is linear
between the liquidation caps and flat outside them. Flat extremal payouts
are exactly the case the compression machinery handles best — the tails
collapse to O(log n) adaptor signatures. The design work is: choose the
digit base and precision (recommendation: base 2, following the v0 lean,
with the price expressed in integer cents or finer), define the payout
function, and define the rounding intervals the project is willing to
accept. The `dlc-trie` data structure in rust-dlc is the reference for how
the compressed CET set is stored.

### 2.4 WP3's attestation choice contradicts the spec as written — decide now

`PHASE1_PLAN.md` WP3 currently specifies signing "its SHA-256 with a plain
Schnorr signature." That is the **plain-SHA-256 lineage**: it matches
rust-dlc's verifier and Pythia, the only live mainnet DLC oracle — but
Pythia publishes BTC/USD only, which is useless for mSPY/mAAPL, so that
compatibility buys this project nothing. And it contradicts `Oracle.md`'s
signing algorithm, which requires the tagged hash
`tag_hash("DLC/oracle/attestation/v0")`.

The choice has to be made before WP3 is implemented, because oracle
announcements commit to the format: an oracle that has announced events
under one lineage cannot switch without re-announcing (new nonces, new
event). The recommendation is in §3.1; the decision itself is the project owner's
(§4.1).

### 2.5 The oracle model has a conceptual mismatch to resolve

The whitepaper's oracle design (7-of-11 threshold, 1-minute TWAP, circuit
breaker, auto-liquidation) is a *streaming push-oracle* model. DLC oracles
are the opposite: they attest to **discrete events at maturity** — a daily
close, a liquidation trigger level crossed, a price at a fixed time. A DLC
does not watch a price continuously; it settles once, on one attested
number.

Phase 1 already resolves this in practice: WP3 attests "the SPY and AAPL
closes" — daily-close events, manual liquidation. That is coherent. The
mismatch lives in the Phase 2 story, where continuous TWAP + automatic
liquidation is described as if the DLC itself did the watching. It does not.
Either liquidation happens at discrete attested events (daily close, or a
threshold-crossing event the oracle attests to when observed), or the design
needs a different mechanism for continuous positions (DLC channels /
factories for repeated short contracts, or a non-DLC liquidation path with
the DLC as the final settlement). This is a design tension to resolve in the
whitepaper before Phase 2, not a bug in Phase 1.

Related: the project's oracle set is 7-of-11, but the spec's multi-oracle
support is DONE only for *corresponding* outcome sets (all oracles sign the
same digits/outcomes) and IN PROGRESS for non-corresponding sets. A FROST
threshold set that aggregates to a single BIP-340 signature sidesteps this
neatly — the DLC sees one attestation, and the threshold logic lives inside
the oracle set. That is the right shape for Phase 2, and the attestation
format should be designed threshold-ready from WP3 (one signature, one
public key, per event), which the plan already notes.

### 2.6 The refund transaction is missing and is the liveness guarantee

Nothing in `mirror-vault` today builds a refund transaction. Before any
vault is funded on Signet — even with valueless test coins — the refund
must exist, pre-signed, with a timelock, or a silent oracle / stalled
counterparty bricks the funds. The DDK 2.0 rule (CET locktime ≤ event
maturity) should be adopted: it lets a CET broadcast the moment the oracle
attests instead of waiting for a locktime that equals maturity. And the
timelock must be long enough to survive fee spikes and pinning attempts on
Signet (cluster mempool, Core 31.0, reduces the risk on mainnet; Signet's
mempool policy is whatever the Signet nodes run, so the timelock is the
real defence in the prototype).

### 2.7 DDK 2.0 is a real alternative to hand-rolling — and a useful yardstick either way

`ddk-dlc` 2.0.0-rc.11 was published on 2026-12-08. It already implements
exactly the machinery the prototype still has to build: CET creation,
adaptor signatures from oracle info, numeric outcomes with digit-decomposition
tries, payout curves, and a PSBT signing boundary that would let a hardware
signer sign the funding. Two honest options:

- **Adopt it** as a dependency for the CET/adaptor layer, keeping
  `mirror-vault` for the Mirror-specific math (terms, payout curve). Faster,
  and the code is the most reviewed DLC code in Rust. Costs: a large
  dependency with its own `bitcoin`/`secp256k1` versions (the project already
  felt this friction: `bitcoin` 0.32 pins secp256k1 0.29 while `musig2`
  needs 0.31, bridged via 32-byte x-only serialization), pre-1.0 release
  candidates, and less direct control over the exact construction.
- **Keep hand-rolling** and use DDK/rust-dlc as a *test oracle*: reproduce
  their adaptor-signature and CET test vectors in `mirror-vault` tests.
  Slower, but the point of Phase 1 is to verify the math by building it —
  and the prototype's Taproot-native shape means DDK's pre-Taproot CET
  machinery would not slot in unchanged anyway.

Either way, the prototype should not ship adaptor code that has never been
checked against an independent implementation's vectors. Hand-rolled
adaptor cryptography that only agrees with itself is the single
highest-risk code this project will write.

---

## 3. Recommendations, ranked by impact

### R1 — Decide the attestation lineage now, and write the decision into WP3 (highest impact)

**What:** Pick one attestation format before implementing the WP3 oracle
service, and record it as a decided rule in `PHASE1_PLAN.md` and
`ORACLE_SPEC.md`: either the spec's tagged hash
(`tag_hash("DLC/oracle/attestation/v0")`, BIP 340 over the tagged hash of
the UTF-8 NFC outcome string) or plain `SHA256(message)` as rust-dlc /
Pythia do. The verifier must accept exactly that one lineage.

**Recommendation:** the spec's **tagged hash**. Reasons: it is what the
spec says; it is what Kormir (the only actively maintained oracle
implementation) uses; it is future-proof for interop; and the plain
lineage's main asset — compatibility with Pythia — is worthless here
because Pythia only publishes BTC/USD. The cost is giving up
out-of-the-box compatibility with rust-dlc's verifier, which the prototype
does not currently use anyway.

**What would change:** WP3's step "sign its SHA-256 with a plain Schnorr
signature" becomes "sign the tagged hash per `Oracle.md` §Signing
Algorithm"; the attestation JSON gains an explicit `tag` field; the
verifier in the CLI checks the tagged hash and rejects anything else; a
test pins the exact bytes for a known event (e.g. the 2026-12-08 SPY close)
against a hand-computed tagged hash.

**If the project owner prefers the plain lineage instead:** equally workable, but
then the docs must say so explicitly ("we follow the rust-dlc/Pythia
lineage, diverging from `Oracle.md`") and the reason recorded — silent
divergence is what creates interop bugs a year later.

### R2 — Build CETs as numeric-outcome DLCs from the start (payout curve + digit decomposition + rounding intervals)

**What:** The next vault work package (WP4, or the CET part of WP3) implements
the spec's numeric pipeline: a `payout_function` for mSPY/mAAPL (linear
between liquidation caps, flat outside), digit decomposition of the price
(base 2, price in integer cents), rounding intervals the project accepts,
and prefix-grouped adaptor points so the flat tails compress to O(log n).

**What would change:** a new module (e.g. `cet.rs`) with the payout curve,
the digit decomposition of the settlement price, and the compressed adaptor
point set; tests that pin the CET count for the demo price range and show
the tails compressing; the payout curve parameters become part of
`VaultTerms` or a sibling struct, not an ad-hoc formula in the CLI.
Enumerated CETs are explicitly not built.

### R3 — Add the pre-signed refund transaction before any funding, with CET locktime ≤ maturity

**What:** A refund builder in `mirror-vault` (next to `release.rs`): a
transaction spending the vault output back to the funder(s) after a
timelock, pre-signed by both parties before the funding transaction is
broadcast. Adopt the DDK 2.0 rule that CET locktimes may be earlier than
event maturity, so settlement can happen the moment the oracle attests.

**What would change:** `release.rs` gains a sibling refund constructor;
the Phase 1 acceptance run adds a step "fund only after the refund is
signed and stored"; the timelock value becomes a documented parameter
(recommendation: long enough to survive a fee spike and a pinning attempt
on Signet — at least several hours, not minutes); a test broadcasts the
refund on Signet after the timeout in the acceptance run, or at minimum
verifies the refund's sighash and signatures offline.

### R4 — Cross-check all adaptor/CET code against rust-dlc or DDK test vectors (or adopt `ddk-dlc`)

**What:** Before any adaptor signature code is treated as done, reproduce
an independent implementation's test vectors in `mirror-vault` tests —
rust-dlc's adaptor vectors, or DDK 2.0's `ddk-dlc` vectors (2.0.0-rc.11,
2026-12-08). If the cross-check keeps failing on version friction
(`bitcoin` 0.32 / secp256k1 0.29 vs 0.31, which the project already hit),
treat that as a decision point: either pin a compatible set of versions
or adopt `ddk-dlc` as the CET/adaptor layer and keep `mirror-vault` for
Mirror-specific math.

**What would change:** a `vectors` test module (or a spike branch with
`ddk-dlc` as a dependency); the `PHASE1_PLAN.md` §9 library row gains a
line recording which external vectors were reproduced and on which date.
No change to the vault's public behavior — this is verification, not a
redesign.

### R5 — Harden the oracle's nonce discipline (HMAC-derived nonces, key rotation, never reuse)

**What:** The WP3 oracle service must derive each event's nonces
deterministically from the event ID with HMAC (the Kormir construction),
so a restored or duplicated oracle can never reuse a nonce — nonce reuse
in Schnorr leaks the oracle's secret key and lets anyone forge
attestations. Add key rotation support from the start (each announcement
carries the oracle public key, so rotation is just a new announcement).

**What would change:** WP3's oracle service gains a nonce-derivation
function and a documented rule ("one nonce per (event, digit), derived by
HMAC, never random-per-call, never reused"); a test that two different
messages signed under the same nonce are impossible by construction
(derivation is a pure function of the event ID); the oracle's key
generation and rotation procedure goes into the runbook.

---

## 4. Open questions only the project owner can decide

1. **Attestation lineage (R1):** spec-tagged hash
   (`DLC/oracle/attestation/v0`) or the rust-dlc/Pythia plain-SHA-256
   lineage? The recommendation is tagged, but it is a compatibility fork
   in the road — it decides which existing oracles and libraries the
   project can ever interoperate with.
2. **Adopt or hand-roll (R4):** take `ddk-dlc` 2.0 as a dependency for the
   CET/adaptor layer, or keep the hand-rolled `mirror-vault` and use DDK /
   rust-dlc only as test vectors? The first is faster and more reviewed;
   the second keeps full control and matches Phase 1's "verify the math by
   building it" purpose.
3. **Who operates the Phase 1 oracle, and what does that mean for the
   trust story?** No public DLC oracle publishes equity prices, so Phase 1
   must run its own. If the Mirror team operates the single oracle that
   attests the prices its own vaults settle on, the demo is honest as an
   engineering prototype but the "trustless" framing does not survive the
   demo — the oracle is trusted, full stop. Is that acceptable for Phase 1,
   with the 7-of-11 FROST set as the Phase 2 fix? And who are the eleven
   operators in Phase 2 — is there a realistic path to eleven independent
   equity-price attestors, or should the threshold set be smaller?
4. **Taproot-native dialect vs spec-compliant pre-Taproot (see §2.2):**
   keep the Taproot-native vault (ahead of the spec, no interop, best
   privacy) or align the funding shape with dlcspecs v0 (P2WSH + ECDSA
   adaptors, interoperable with rust-dlc/bitcoin-s)? Note the WP2b P2WSH
   variant is already the spec-compliant shape — keeping it alive preserves
   the option to switch.
5. **Settlement granularity:** does the mirror settle on discrete events
   (daily closes, as Phase 1 does) or is continuous liquidation a
   requirement? If continuous, the DLC itself cannot do the watching —
   the design needs DLC channels/factories for repeated short contracts, or
   a non-DLC liquidation path with the DLC as final settlement (§2.5).
   This decides whether the Phase 2 oracle story (1-min TWAP,
   auto-liquidation) is achievable inside DLCs at all.
6. **Refund timelock and CET locktime policy (R3):** how long is long
   enough for the refund timelock on Signet, and is the DDK 2.0 rule (CET
   locktime may precede maturity) adopted as project policy?

---

## Sources

Checked 2026-12-11 unless otherwise noted. Primary sources (repos and spec
documents read directly) first; secondary sources (surveys, explainers)
marked as such.

**Primary**

- `discreetlogcontracts/dlcspecs` (GitHub) — README, `v0Milestone.md`,
  `Oracle.md`, `NumericOutcome.md`, `NumericOutcomeCompression.md`.
  Crawled 2026-12-11. 142 commits, 0 releases, 0 tags; "work-in-progress".
  https://github.com/discreetlogcontracts/dlcspecs
- `p2pderivatives/rust-dlc` (GitHub) — README ("still in early stage …
  recommend avoiding using it on main-net"), `dlc/src/secp_utils.rs`
  (ECDSA adaptor machinery), `dlc-trie` 0.8.0.
  https://github.com/p2pderivatives/rust-dlc
- `bennyhodl/dlcdevkit` — release v2.0.0-rc.8 (CET locktime rule);
  `ddk-dlc` 2.0.0-rc.11 published 2026-12-08 (crates.io).
  https://github.com/bennyhodl/dlcdevkit
- `bennyb.dev/work` — DDK 2.0 feature list (stateless contracts, PSBT
  signing boundary, splicing, Kormir HMAC nonces, `taproot-dlc` research
  implementation, `dlc-gym`). Accessed 2026-12-11.
  https://www.bennyb.dev/work
- `logos-co/rfp`, appendix `oracle-ecosystem.md` — May 2026 survey of DLC
  oracle publishers; the plain-SHA-256 vs tagged-SHA-256 lineage split;
  Pythia live, Sibyls dead, P2PDerivatives dormant, Ernest on hiatus,
  Kormir active, Magnolia closed source.
  https://github.com/logos-co/rfp/blob/HEAD/appendix/oracle-ecosystem.md

**Secondary (surveys and explainers — claims from these are marked as such
in the text)**

- Spark Money, "Bitcoin DLC Use Cases and Implementations Compared" and
  "Bitcoin DLC Platforms Compared" — production status (Liquidium 102k
  loans / $450M, Lygos, DLC Markets beta, Atomic → Lygos Aug 2025),
  implementation table (rust-dlc "early stage", DDK v1.1.0 June 2026).
  Crawled 2026-12-10. https://www.spark.money/tools/bitcoin-dlc-use-cases
- Spark Money, "Transaction Pinning Attacks on Bitcoin" — DLC pinning risk
  (medium), Core 29.0 full RBF / ephemeral dust (Apr 2025), Core 31.0
  cluster mempool (Apr 2026). Crawled 2026-12-10.
  https://www.spark.money/research/bitcoin-transaction-pinning-attacks
- ungovernable.tech, "Bitcoin Contracts and Escrow" (updated 2026-11-23) —
  spec status, consumer-app shutdowns (10101 Nov 2024, Atomic sunset),
  oracle-collusion and threshold-oracle discussion.
  https://ungovernable.tech/kb/bitcoin-contracts-and-escrow/
- cryptogloss.io, "Discreet Log Contracts (DLCs)" (updated 2026-11-10) —
  spec work-in-progress status, oracle trust model, collusion note.
  https://cryptogloss.io/glossary/discreet-log-contracts/
- Bitcoin Optech, "Discreet Log Contracts (DLCs)" topic page — spec links,
  2025–2026 mentions (CTV+CSFS and DLCs, DLC channels vs factories).
  https://bitcoinops.org/en/topics/discreet-log-contracts/
- The Moonlight, "[Literature Review] From Multi-sig to DLCs" — academic
  scoping review; DLCs as the post-2015 attestation-based turn.
  https://www.themoonlight.io/en/review/from-multi-sig-to-dlcs-modern-oracle-designs-on-bitcoin

**Project-local sources (verified on disk 2026-12-11)**

- `~/workspace/satoshi-mirror/PHASE1_PLAN.md` — WP1/WP2/WP2b/WP3, §6
  faucet gate, §9 library row.
- `~/workspace/satoshi-mirror/prototype/vault/src/{lib,terms,musig,taproot,release}.rs`
  — current vault state (22 Rust tests).
- `~/workspace/satoshi-mirror/WHITEPAPER.md` §5 (oracle set, TWAP,
  circuit breaker), `ORACLE_SPEC.md`, `ROADMAP.md` Phase 1/2.
