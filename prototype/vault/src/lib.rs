//! Satoshi Mirror Phase 1 qBTC vault (Signet prototype, no real value).
//!
//! See PHASE1_PLAN.md WP2. Current slices:
//! - `terms`: `VaultTerms` — integer-satoshi mint math reproducing
//!   `simulate.py` within 1 satoshi.
//! - `musig`: MuSig2 key aggregation for the Taproot 2-of-2 funding key.
//! - `taproot`: BIP 341 output-key tweak + bech32m P2TR funding
//!   address, pinned against the BIP 341 wallet test vector.

pub mod musig;
pub mod taproot;
pub mod terms;
