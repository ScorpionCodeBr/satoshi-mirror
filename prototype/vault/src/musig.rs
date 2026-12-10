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

/// Aggregate MuSig2 public keys into a single x-only key.
///
/// The aggregation is deterministic for a given key set: the keys
/// are sorted by their compressed serialization before aggregation
/// (BIP 327 key sorting), so the same two keys always produce the
/// same aggregate, in either order. The sort matters — both parties
/// to a vault must derive the same funding address, and neither
/// side can assume the other lists the keys in the same order.
pub fn aggregate_keys(pubkeys: &[PublicKey]) -> Result<XOnlyPublicKey, String> {
    if pubkeys.is_empty() {
        return Err("cannot aggregate an empty key set".to_string());
    }
    let mut sorted = pubkeys.to_vec();
    sorted.sort();
    let ctx = KeyAggContext::new(sorted).map_err(|e| format!("key aggregation failed: {e}"))?;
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
}
