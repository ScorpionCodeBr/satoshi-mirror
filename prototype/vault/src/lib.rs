//! Satoshi Mirror Phase 1 qBTC vault (Signet prototype, no real value).
//!
//! See PHASE1_PLAN.md WP2. Current slices:
//! - `terms`: `VaultTerms` — integer-satoshi mint math reproducing
//!   `simulate.py` within 1 satoshi.
//! - `musig`: MuSig2 key aggregation for the Taproot 2-of-2 funding key.
//! - `taproot`: BIP 341 output-key tweak + bech32m P2TR funding
//!   address, pinned against the BIP 341 wallet test vector.
//! - `release`: Taproot key-path release spend — build the release
//!   transaction, compute its BIP 341 sighash, sign it in a
//!   two-party MuSig2 session under the tweaked aggregate key, and
//!   attach the signature as the key-path witness.
//! - `p2wsh`: P2WSH 2-of-2 ECDSA multisig vault variant (WP2b) — the
//!   keys hide behind a SHA-256 hash until spend. SegWit v0 has no
//!   Schnorr, so this variant signs with ECDSA, not MuSig2; the
//!   BIP 143 sighash is computed two ways and the tests require
//!   them to agree.
//! - `clawback`: delay-plus-clawback vault (WP2c, SOTA memo R2) —
//!   a withdrawal goes through a staging output whose final path
//!   is BIP 68-delayed and whose clawback path a recovery key can
//!   sweep immediately; trigger, clawback and final transactions
//!   are pre-signed at vault creation, no soft fork needed.
//! - `oracle`: single-oracle price attestation (WP3, first slice) —
//!   canonical JSON, BIP 340 Schnorr over its SHA-256, freshness and
//!   dispersion gates; threshold-ready for the Phase 2 FROST set.
//! - `pqc`: ML-DSA-65 hybrid authorisation half (WP2 step 4) — the
//!   post-quantum signature on mint/burn authorisation, generated
//!   and verified off-chain in Phase 1, pinned against a Wycheproof
//!   test vector.

pub mod clawback;
pub mod musig;
pub mod oracle;
pub mod p2wsh;
pub mod pqc;
pub mod release;
pub mod taproot;
pub mod terms;
