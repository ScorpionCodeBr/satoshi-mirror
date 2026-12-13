//! Taproot MuSig2 funding address (PHASE1_PLAN.md WP2 step 2).
//!
//! Phase 1 vaults are 2-of-2 style aggregated Schnorr keys: the
//! user and the Mirror operator each hold a key, and the funding
//! address is the Taproot output key of their aggregate. This module
//! is the first slice — aggregate the two public keys into one
//! x-only key. Deriving the Taproot output key (tweak) and the
//! bech32m address is the next slice, once the `bitcoin` crate is
//! evaluated against the same reference vectors.
//!
//! Library check (PHASE1_PLAN.md section 7, risk 1): the MuSig2
//! library must aggregate keys deterministically. Finding, recorded
//! 2026-12-10: `secp256k1` 0.29/0.30/0.31 no longer ship the `musig`
//! feature — the MuSig2 module was removed upstream — so the vault
//! uses the standalone `musig2` crate (0.4), the maintained BIP 327
//! implementation wrapping `secp256k1`. The test below pins the
//! aggregation behaviour with two fixed keys before any CLI is built
//! around it.

use musig2::KeyAggContext;
use secp256k1::{PublicKey, XOnlyPublicKey};

/// Build the MuSig2 key-aggregation context for a set of public keys.
///
/// The keys are sorted by their compressed serialization before
/// aggregation (BIP 327 key sorting), so the same key set always
/// produces the same context, in either order. The sort matters —
/// both vault parties must derive the same funding address, and
/// neither side can assume the other lists the keys in the same
/// order. An empty key set is rejected, because the crate panics
/// on one instead of returning an error.
pub fn key_agg_context(pubkeys: &[PublicKey]) -> Result<KeyAggContext, String> {
    if pubkeys.is_empty() {
        return Err("cannot aggregate an empty key set".to_string());
    }
    // Distinct means distinct x-coordinates, not just distinct
    // compressed serializations: P and -P differ only in the 02/03
    // prefix, and whoever knows the secret for P knows the negated
    // secret for -P, so a user/HP pair sharing an x-coordinate is
    // one secret holding both shares of the 2-of-2 vault --
    // spendable alone while supply is outstanding. Until
    // 2026-12-12 only byte-identical keys were refused (and only
    // in the CLI / Python ledger), so the negation of the user key
    // derived a normal-looking vault address. Mirrors
    // ledger.py::musig2_aggregate_xonly.
    let mut xonly: Vec<[u8; 32]> = pubkeys
        .iter()
        .map(|pk| pk.x_only_public_key().0.serialize())
        .collect();
    xonly.sort_unstable();
    if xonly.windows(2).any(|pair| pair[0] == pair[1]) {
        return Err(
            "vault party keys must be distinct keys with distinct x-coordinates; \
             the same key twice, or a key and its negation (02/03 prefix flip), \
             is one secret holding both shares of a 2-of-2 vault"
                .to_string(),
        );
    }
    let mut sorted = pubkeys.to_vec();
    sorted.sort();
    KeyAggContext::new(sorted).map_err(|e| format!("key aggregation failed: {e}"))
}

/// Aggregate MuSig2 public keys into a single x-only key.
///
/// The aggregation is deterministic for a given key set: the keys
/// are sorted by their compressed serialization before aggregation
/// (BIP 327 key sorting), so the same two keys always produce the
/// same aggregate, in either order. The sort matters — both parties
/// to a vault must derive the same funding address, and neither
/// side can assume the other lists the keys in the same order.
pub fn aggregate_keys(pubkeys: &[PublicKey]) -> Result<XOnlyPublicKey, String> {
    let ctx = key_agg_context(pubkeys)?;
    let agg: PublicKey = ctx.aggregated_pubkey();
    let (xonly, _) = agg.x_only_public_key();
    Ok(xonly)
}

#[cfg(test)]
mod tests {
    use super::*;
    use secp256k1::SecretKey;

    /// Two fixed test keys (secret exponents 1 and 2 — testnet-only
    /// vectors, never used with real value).
    fn test_pubkeys() -> Vec<PublicKey> {
        let secp = secp256k1::Secp256k1::new();
        [1u8, 2u8]
            .iter()
            .map(|b| {
                let mut bytes = [0u8; 32];
                bytes[31] = *b;
                let sk = SecretKey::from_byte_array(bytes).expect("fixed test key");
                PublicKey::from_secret_key(&secp, &sk)
            })
            .collect()
    }

    #[test]
    fn aggregation_is_deterministic_and_order_independent() {
        let keys = test_pubkeys();
        let agg = aggregate_keys(&keys).expect("aggregation works");
        let agg_again = aggregate_keys(&keys).expect("aggregation works");
        assert_eq!(agg, agg_again, "same keys must aggregate to the same key");
        let mut reversed = keys.clone();
        reversed.reverse();
        let agg_reversed = aggregate_keys(&reversed).expect("aggregation works");
        assert_eq!(
            agg, agg_reversed,
            "BIP 327 key sorting makes aggregation order-independent"
        );
    }

    #[test]
    fn aggregate_differs_from_each_input() {
        let keys = test_pubkeys();
        let agg = aggregate_keys(&keys).expect("aggregation works");
        for key in &keys {
            let (xonly, _) = key.x_only_public_key();
            assert_ne!(agg, xonly, "aggregate must not equal an input key");
        }
        // The aggregate is a valid 32-byte x-only key.
        assert_eq!(agg.serialize().len(), 32);
    }

    #[test]
    fn aggregation_needs_at_least_one_key() {
        assert!(aggregate_keys(&[]).is_err());
    }

    #[test]
    fn aggregation_refuses_duplicate_and_negated_keys() {
        // The same key twice, and a key paired with its negation
        // (same x-coordinate, flipped parity), are one secret
        // holding both shares of the 2-of-2 vault.
        let keys = test_pubkeys();
        assert!(aggregate_keys(&[keys[0], keys[0]]).is_err());
        let secp = secp256k1::Secp256k1::new();
        let negated = keys[0].negate(&secp);
        assert_ne!(negated, keys[0]);
        assert!(aggregate_keys(&[keys[0], negated]).is_err());
        assert!(aggregate_keys(&[negated, keys[0]]).is_err());
    }
}
