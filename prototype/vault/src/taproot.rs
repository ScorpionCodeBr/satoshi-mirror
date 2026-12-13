//! Taproot output key and bech32m funding address (PHASE1_PLAN.md WP2 step 2,
//! second slice).
//!
//! Phase 1 vaults are key-path-only Taproot outputs: no script tree,
//! so the BIP 341 tweak is `hash_TapTweak(internal_key)` and the
//! output key is `internal + tweak*G`. The tweak is computed two
//! independent ways and the tests require them to agree:
//!
//! * the `bitcoin` crate's `TaprootSpendInfo` (library path), and
//! * a manual tagged-hash + `secp256k1` tweak-add (reference path).
//!
//! Both are also pinned against the BIP 341 wallet test vector for
//! the key-path-only case (internal key
//! `d6889cb0…a961d` → tweak `b86e7be8…c6c70` → output key
//! `53a1f6e4…da343`, scriptPubKey `512053a1f6e4…da343`, mainnet
//! address `bc1p2wsldez5mud2yam29q22wgfh9439spgduvct83k3pm50fcxa5dps59h4z5`;
//! bitcoin/bips `bip-0341/wallet-test-vectors.json`, first entry).
//!
//! Library check (PHASE1_PLAN.md section 7, risk 1): the `bitcoin`
//! crate (0.32) builds and its Taproot code reproduces the BIP 341
//! vector exactly. Finding, recorded 2026-12-10: `bitcoin` 0.32 pins
//! `secp256k1` 0.29 while `musig2` 0.4 wraps `secp256k1` 0.31, so
//! the two secp types are not interchangeable — the boundary
//! conversion in `to_untweaked` goes through the 32-byte x-only
//! serialization, which is the same bytes in both versions.

use bitcoin::address::{Address, KnownHrp};
use bitcoin::key::UntweakedPublicKey;
use bitcoin::taproot::TaprootSpendInfo;
use bitcoin::Network;
use secp256k1::{Scalar, Secp256k1, XOnlyPublicKey};
use sha2::{Digest, Sha256};

/// BIP 340/341 tagged hash: `SHA256(SHA256(tag) || SHA256(tag) || msg)`.
pub fn tagged_hash(tag: &str, msg: &[u8]) -> [u8; 32] {
    let tag_hash = Sha256::digest(tag.as_bytes());
    let mut hasher = Sha256::new();
    hasher.update(tag_hash);
    hasher.update(tag_hash);
    hasher.update(msg);
    hasher.finalize().into()
}

/// BIP 341 TapTweak for a key-path-only vault (no script tree):
/// `hash_TapTweak(internal_key_bytes)`.
pub fn tap_tweak(internal: &XOnlyPublicKey) -> [u8; 32] {
    tagged_hash("TapTweak", &internal.serialize())
}

/// Taproot output key computed manually: `internal + tweak*G`, via
/// secp256k1 0.31. Independent of the `bitcoin` crate — the tests
/// cross-check it against the crate's `TaprootSpendInfo` and the
/// BIP 341 wallet test vector.
pub fn taproot_output_key_manual(
    secp: &Secp256k1<secp256k1::All>,
    internal: &XOnlyPublicKey,
) -> Result<XOnlyPublicKey, String> {
    let tweak = tap_tweak(internal);
    let scalar = Scalar::from_be_bytes(tweak)
        .map_err(|e| format!("tap tweak is not a valid scalar: {e}"))?;
    let (tweaked, _parity) = internal
        .add_tweak(secp, &scalar)
        .map_err(|e| format!("taproot tweak failed: {e}"))?;
    Ok(tweaked)
}

/// Convert our secp256k1 0.31 x-only key into the `bitcoin` crate's
/// untweaked key. The crates pin different secp256k1 versions (0.31
/// vs 0.29), so the conversion goes through the 32-byte x-only
/// serialization — an x-only key is just its 32-byte x coordinate
/// in both versions.
pub fn to_untweaked(key: &XOnlyPublicKey) -> Result<UntweakedPublicKey, String> {
    // secp256k1 0.29 (the `bitcoin` crate's version) parses x-only
    // keys with `from_slice`; 0.31 renamed it `from_byte_array`.
    UntweakedPublicKey::from_slice(&key.serialize())
        .map_err(|e| format!("untweaked key conversion failed: {e}"))
}

/// Taproot output key via the `bitcoin` crate (key-path-only, no
/// script tree), returned as our secp256k1 0.31 x-only key.
pub fn taproot_output_key(internal: &XOnlyPublicKey) -> Result<XOnlyPublicKey, String> {
    let secp = bitcoin::secp256k1::Secp256k1::new();
    let untweaked = to_untweaked(internal)?;
    let info = TaprootSpendInfo::new_key_spend(&secp, untweaked, None);
    let tweaked = info.output_key().to_x_only_public_key();
    XOnlyPublicKey::from_byte_array(tweaked.serialize())
        .map_err(|e| format!("tweaked key conversion failed: {e}"))
}

/// Human-readable part for a network: Signet and testnet share "tb".
pub(crate) fn hrp_for(network: Network) -> KnownHrp {
    match network {
        Network::Bitcoin => KnownHrp::Mainnet,
        Network::Testnet | Network::Testnet4 | Network::Signet => KnownHrp::Testnets,
        Network::Regtest => KnownHrp::Regtest,
    }
}

/// Bech32m P2TR funding address for a vault internal key on the
/// given network (Signet for Phase 1).
pub fn funding_address(internal: &XOnlyPublicKey, network: Network) -> Result<Address, String> {
    let secp = bitcoin::secp256k1::Secp256k1::new();
    let untweaked = to_untweaked(internal)?;
    Ok(Address::p2tr(&secp, untweaked, None, hrp_for(network)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::musig::aggregate_keys;
    use secp256k1::{PublicKey, SecretKey};
    use std::str::FromStr;

    /// BIP 341 wallet test vector, first entry (key-path-only,
    /// `scriptTree: null`). Source: bitcoin/bips
    /// `bip-0341/wallet-test-vectors.json`.
    const VECTOR_INTERNAL: &str =
        "d6889cb081036e0faefa3a35157ad71086b123b2b144b649798b494c300a961d";
    const VECTOR_TWEAK: &str = "b86e7be8f39bab32a6f2c0443abbc210f0edac0e2c53d501b36b64437d9c6c70";
    const VECTOR_TWEAKED: &str = "53a1f6e454df1aa2776a2814a721372d6258050de330b3c6d10ee8f4e0dda343";
    const VECTOR_SCRIPT_PUBKEY: &str =
        "512053a1f6e454df1aa2776a2814a721372d6258050de330b3c6d10ee8f4e0dda343";
    const VECTOR_MAINNET_ADDRESS: &str =
        "bc1p2wsldez5mud2yam29q22wgfh9439spgduvct83k3pm50fcxa5dps59h4z5";

    fn hex32(s: &str) -> [u8; 32] {
        hex::decode(s)
            .expect("fixed hex vector")
            .try_into()
            .expect("32 bytes")
    }

    fn xonly_from_hex(s: &str) -> XOnlyPublicKey {
        XOnlyPublicKey::from_byte_array(hex32(s)).expect("fixed x-only vector")
    }

    /// Two fixed test keys (secret exponents 1 and 2 — testnet-only
    /// vectors, never used with real value).
    fn test_pubkeys() -> Vec<PublicKey> {
        let secp = Secp256k1::new();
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
    fn bip341_key_path_only_vector() {
        let internal = xonly_from_hex(VECTOR_INTERNAL);

        // The tweak itself reproduces the vector's intermediary value.
        assert_eq!(tap_tweak(&internal), hex32(VECTOR_TWEAK));

        // Both tweak implementations reproduce the vector's output key.
        let expected = xonly_from_hex(VECTOR_TWEAKED);
        let secp = Secp256k1::new();
        assert_eq!(
            taproot_output_key_manual(&secp, &internal).expect("manual tweak works"),
            expected,
            "manual tweak must match the BIP 341 vector"
        );
        assert_eq!(
            taproot_output_key(&internal).expect("bitcoin-crate tweak works"),
            expected,
            "bitcoin-crate tweak must match the BIP 341 vector"
        );

        // The mainnet address and scriptPubKey reproduce the vector.
        let address = funding_address(&internal, Network::Bitcoin).expect("address works");
        assert_eq!(address.to_string(), VECTOR_MAINNET_ADDRESS);
        assert_eq!(
            hex::encode(address.script_pubkey().as_bytes()),
            VECTOR_SCRIPT_PUBKEY,
            "scriptPubKey is OP_1 <32-byte output key>"
        );
    }

    #[test]
    fn manual_and_bitcoin_tweaks_agree_on_musig_aggregate() {
        let keys = test_pubkeys();
        let internal = aggregate_keys(&keys).expect("aggregation works");
        let secp = Secp256k1::new();
        let manual = taproot_output_key_manual(&secp, &internal).expect("manual tweak works");
        let via_crate = taproot_output_key(&internal).expect("bitcoin-crate tweak works");
        assert_eq!(
            manual, via_crate,
            "the two independent tweak implementations must agree on the MuSig2 aggregate"
        );
        assert_ne!(manual, internal, "tweaking must change the key");
    }

    #[test]
    fn signet_address_uses_tb_hrp_and_round_trips() {
        let keys = test_pubkeys();
        let internal = aggregate_keys(&keys).expect("aggregation works");

        let signet = funding_address(&internal, Network::Signet).expect("address works");
        let signet_str = signet.to_string();
        assert!(
            signet_str.starts_with("tb1p"),
            "Signet P2TR address starts tb1p"
        );
        assert_eq!(signet_str.len(), 62, "bech32m P2TR address is 62 chars");

        // The same vault on mainnet differs only in the human-readable part.
        let mainnet = funding_address(&internal, Network::Bitcoin).expect("address works");
        assert!(mainnet.to_string().starts_with("bc1p"));
        assert_eq!(
            signet.script_pubkey().as_bytes(),
            mainnet.script_pubkey().as_bytes(),
            "the witness program is network-independent; only the hrp changes"
        );

        // The address parses back to the same scriptPubKey.
        let parsed = Address::from_str(&signet_str)
            .expect("address parses")
            .assume_checked();
        assert_eq!(parsed.script_pubkey(), signet.script_pubkey());

        // The scriptPubKey is a v1 witness program: OP_1 + 32 bytes.
        let spk = signet.script_pubkey();
        assert_eq!(spk.as_bytes()[0], 0x51, "OP_1");
        assert_eq!(spk.as_bytes()[1], 0x20, "32-byte push");
        assert_eq!(spk.as_bytes().len(), 34);
    }

    #[test]
    fn different_internal_keys_give_different_addresses() {
        let keys = test_pubkeys();
        let internal = aggregate_keys(&keys).expect("aggregation works");
        let other = aggregate_keys(&keys[..1]).expect("aggregation works");
        let a = funding_address(&internal, Network::Signet).expect("address works");
        let b = funding_address(&other, Network::Signet).expect("address works");
        assert_ne!(a, b, "different vault keys must fund different addresses");
    }
}
