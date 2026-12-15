//! P2WSH vault variant (PHASE1_PLAN.md WP2b) — the §5.1 backing-gap
//! mitigation: the vault keys hide behind a hash until spend.
//!
//! **Key design finding (2026-12-11): SegWit v0 has no Schnorr.**
//! `OP_CHECKSIG` in a P2WSH witness script verifies ECDSA only —
//! a 64-byte MuSig2 Schnorr signature would fail consensus, because
//! BIP 340 Schnorr is valid only in Taproot (v1) contexts. So the
//! P2WSH variant is *not* a MuSig2 vault: it is a plain 2-of-2 ECDSA
//! multisig, `OP_2 <user_pk> <operator_pk> OP_2 OP_CHECKMULTISIG`,
//! with the keys BIP 67 sorted so both parties derive the same
//! script. The vault's lock math is identical to the Taproot vault
//! (`terms::lock_sats` — same 37,895 sats for the US$ 10 demo mint);
//! only the output type and the signing scheme change. The costs of
//! the switch, measured in the tests below:
//!
//! * no key aggregation — both keys are revealed at spend time;
//! * a larger release spend (150 vB vs the Taproot 111 vB), so the
//!   demo release pays 1,500 sats of fee at 10 sat/vB instead of
//!   1,110, and the user receives 36,357 sats instead of 36,747;
//! * a dummy `OP_0` witness item, for the `OP_CHECKMULTISIG`
//!   off-by-one bug (the opcode pops one element too many).
//!
//! The fee is measured with 72-byte DER placeholder signatures —
//! the upper bound for a low-S ECDSA signature — so the charged
//! fee is a ceiling: the real signed transaction is 149–150 vB and
//! may overpay by at most one byte's worth of fee (10 sats at
//! 10 sat/vB). The remaining hole is documented honestly in the
//! plan: at spend time the keys appear in the mempool, so a quantum
//! attacker fast enough to derive a key within the confirmation
//! window can race the legitimate spend. Hiding buys time, not
//! immunity — the delay-plus-clawback path (research/sota-quantum-
//! custody.md R2) is the answer to that race, not this variant.
//!
//! This module builds and signs the release transaction offline;
//! it does not fund or broadcast it. Since 2026-12-15 the operator
//! CLI exposes the signing (`mirror-vault p2wsh-release-sign`,
//! mirroring `release-sign`); the on-Signet WP2b fund/release
//! acceptance run is still pending, unlike the Taproot vault's
//! closed WP5 round trips.

use crate::release::MIN_SEIZURE_OUTPUT_SATS;
use crate::taproot::hrp_for;
use crate::terms::{release_sats, REDEEM_FEE_BPS};
use bitcoin::address::Address;
use bitcoin::hashes::Hash;
use bitcoin::locktime::absolute::LockTime;
use bitcoin::sighash::{EcdsaSighashType, SighashCache};
use bitcoin::transaction::Version;
use bitcoin::{
    Amount, Network, OutPoint, Script, ScriptBuf, Sequence, Transaction, TxIn, TxOut, Txid, Witness,
};
use secp256k1::ecdsa::Signature as EcdsaSignature;
use secp256k1::{Message, PublicKey, Secp256k1, SecretKey};
use sha2::{Digest, Sha256};

/// Length of a low-S ECDSA signature in DER encoding, upper bound.
/// Real signatures are 70–72 bytes; the fee is measured at 72 so
/// the charged fee is a ceiling, never an underestimate.
pub const MAX_DER_SIG_LEN: usize = 72;

/// The 2-of-2 multisig witness script for a P2WSH vault.
///
/// `OP_2 <pk1> <pk2> OP_2 OP_CHECKMULTISIG`, 71 bytes. The keys are
/// BIP 67 sorted by compressed serialization before the script is
/// built, so both vault parties derive the same script (and the
/// same funding address) regardless of the order they list the keys
/// in. There is no MuSig2 aggregation here — SegWit v0 cannot spend
/// a Schnorr signature, so each party signs with ECDSA and both
/// signatures go in the witness.
pub fn witness_script(pubkeys: &[PublicKey; 2]) -> ScriptBuf {
    let mut sorted = pubkeys.to_vec();
    sorted.sort();
    let mut bytes = Vec::with_capacity(71);
    bytes.push(0x52); // OP_2
    for pk in &sorted {
        bytes.push(0x21); // push 33 bytes
        bytes.extend_from_slice(&pk.serialize());
    }
    bytes.push(0x52); // OP_2
    bytes.push(0xae); // OP_CHECKMULTISIG
    ScriptBuf::from_bytes(bytes)
}

/// SHA-256 of a witness script — the P2WSH witness program. The
/// funding address commits only to this hash; neither vault key
/// appears on-chain until the spend.
pub fn script_hash(script: &Script) -> [u8; 32] {
    Sha256::digest(script.as_bytes()).into()
}

/// Bech32 P2WSH funding address for a vault witness script on the
/// given network (Signet for Phase 1). `tb1q…`, 62 characters —
/// the same length as a P2TR address, but bech32 (not bech32m) and
/// version 0.
pub fn p2wsh_address(script: &Script, network: Network) -> Address {
    Address::p2wsh(script, hrp_for(network))
}

/// Build the unsigned P2WSH release transaction for a vault UTXO.
///
/// One input (the vault outpoint), one output (the user's address).
/// The output value is the lock minus the 10 bps redeem fee minus
/// the on-chain fee at `fee_rate_sat_vb`, measured from the real
/// vsize of the finished transaction: the witness is the dummy
/// `OP_0` item, two 72-byte DER signatures (the fee ceiling — see
/// [`MAX_DER_SIG_LEN`]), and the 71-byte witness script. The
/// returned transaction has an empty witness — call
/// [`attach_p2wsh_signatures`] after signing. Errors when the fee
/// alone would consume the release.
pub fn build_p2wsh_release_tx(
    vault_txid: &Txid,
    vault_vout: u32,
    vault_value_sats: u64,
    witness_script: &Script,
    user_address: &Address,
    fee_rate_sat_vb: u64,
) -> Result<Transaction, String> {
    let release = release_sats(vault_value_sats, REDEEM_FEE_BPS);
    let skeleton = |output_value: u64, witness: Witness| Transaction {
        version: Version::TWO,
        lock_time: LockTime::ZERO,
        input: vec![TxIn {
            previous_output: OutPoint::new(*vault_txid, vault_vout),
            script_sig: ScriptBuf::new(),
            sequence: Sequence::MAX,
            witness,
        }],
        output: vec![TxOut {
            value: Amount::from_sat(output_value),
            script_pubkey: user_address.script_pubkey(),
        }],
    };
    // The finished witness is [dummy, sig1, sig2, script]: the
    // dummy is the empty item OP_CHECKMULTISIG pops by mistake.
    let placeholder = Witness::from_slice(&[
        &[][..],
        &[0u8; MAX_DER_SIG_LEN][..],
        &[0u8; MAX_DER_SIG_LEN][..],
        witness_script.as_bytes(),
    ]);
    let vsize = skeleton(0, placeholder).vsize() as u64;
    let fee = vsize
        .checked_mul(fee_rate_sat_vb)
        .ok_or("fee overflows u64")?;
    if fee >= release {
        return Err(format!(
            "fee {fee} sats at {fee_rate_sat_vb} sat/vB consumes the whole release of {release} sats"
        ));
    }
    // Same dust floor as the Taproot spend builder: a payout
    // below it is non-standard to relay however valid the
    // signatures are.
    let paid = release - fee;
    if paid < MIN_SEIZURE_OUTPUT_SATS {
        return Err(format!(
            "release would pay {paid} sats, below the {MIN_SEIZURE_OUTPUT_SATS}-sat dust floor; the output would be non-standard to relay (lower the fee rate or the vault is too small to exit)"
        ));
    }
    Ok(skeleton(paid, Witness::default()))
}

/// BIP 143 (SegWit v0) sighash for the P2WSH release transaction's
/// input 0, via the `bitcoin` crate. The sighash commits to the
/// witness script (as scriptCode), the vault value, and the release
/// outputs, so a signature made for one release cannot be replayed
/// onto another. The tests cross-check it against a manual BIP 143
/// implementation ([`bip143_sighash_manual`]).
pub fn p2wsh_sighash(
    tx: &Transaction,
    witness_script: &Script,
    prev_value_sats: u64,
) -> Result<[u8; 32], String> {
    let mut cache = SighashCache::new(tx);
    let sighash = cache
        .p2wsh_signature_hash(
            0,
            witness_script,
            Amount::from_sat(prev_value_sats),
            EcdsaSighashType::All,
        )
        .map_err(|e| format!("P2WSH sighash failed: {e}"))?;
    Ok(*sighash.as_byte_array())
}

/// BIP 143 sighash computed manually from the spec (SIGHASH_ALL),
/// independent of the `bitcoin` crate — the tests require it to
/// agree with [`p2wsh_sighash`]. Double-SHA-256 of:
/// version ‖ hashPrevouts ‖ hashSequence ‖ outpoint ‖ scriptCode ‖
/// value ‖ sequence ‖ hashOutputs ‖ locktime ‖ sighash type.
pub fn bip143_sighash_manual(
    tx: &Transaction,
    witness_script: &Script,
    prev_value_sats: u64,
) -> [u8; 32] {
    fn sha256d(data: &[u8]) -> [u8; 32] {
        let once = Sha256::digest(data);
        Sha256::digest(once).into()
    }
    fn varint(n: usize) -> Vec<u8> {
        if n < 0xfd {
            vec![n as u8]
        } else if n <= 0xffff {
            let mut v = vec![0xfd];
            v.extend_from_slice(&(n as u16).to_le_bytes());
            v
        } else {
            let mut v = vec![0xfe];
            v.extend_from_slice(&(n as u32).to_le_bytes());
            v
        }
    }
    // hashPrevouts: sha256d of every input's outpoint.
    let mut prevouts = Vec::new();
    for input in &tx.input {
        prevouts.extend_from_slice(&input.previous_output.txid.to_byte_array());
        prevouts.extend_from_slice(&input.previous_output.vout.to_le_bytes());
    }
    let hash_prevouts = sha256d(&prevouts);
    // hashSequence: sha256d of every input's sequence.
    let mut sequences = Vec::new();
    for input in &tx.input {
        sequences.extend_from_slice(&input.sequence.to_consensus_u32().to_le_bytes());
    }
    let hash_sequence = sha256d(&sequences);
    // hashOutputs: sha256d of every output (value ‖ script).
    let mut outputs = Vec::new();
    for output in &tx.output {
        outputs.extend_from_slice(&output.value.to_sat().to_le_bytes());
        outputs.extend_from_slice(&varint(output.script_pubkey.len()));
        outputs.extend_from_slice(output.script_pubkey.as_bytes());
    }
    let hash_outputs = sha256d(&outputs);

    let mut preimage = Vec::new();
    preimage.extend_from_slice(&(tx.version.0 as u32).to_le_bytes());
    preimage.extend_from_slice(&hash_prevouts);
    preimage.extend_from_slice(&hash_sequence);
    let input = &tx.input[0];
    preimage.extend_from_slice(&input.previous_output.txid.to_byte_array());
    preimage.extend_from_slice(&input.previous_output.vout.to_le_bytes());
    preimage.extend_from_slice(&varint(witness_script.len()));
    preimage.extend_from_slice(witness_script.as_bytes());
    preimage.extend_from_slice(&prev_value_sats.to_le_bytes());
    preimage.extend_from_slice(&input.sequence.to_consensus_u32().to_le_bytes());
    preimage.extend_from_slice(&hash_outputs);
    preimage.extend_from_slice(&tx.lock_time.to_consensus_u32().to_le_bytes());
    preimage.extend_from_slice(&1u32.to_le_bytes()); // SIGHASH_ALL
    sha256d(&preimage)
}

/// Sign the P2WSH release sighash with one party's ECDSA key.
/// Each party signs the same sighash independently; the two
/// signatures go in the witness in BIP 67 key order (the same
/// order the witness script lists the keys in).
pub fn sign_p2wsh(secret_key: &SecretKey, sighash: &[u8; 32]) -> EcdsaSignature {
    let secp = Secp256k1::new();
    let msg = Message::from_digest(*sighash);
    secp.sign_ecdsa(msg, secret_key)
}

/// Verify one P2WSH release signature against a party's public key
/// and the sighash, with the signer's own secp256k1 — independent
/// of the code that produced the signature.
pub fn verify_p2wsh_signature(
    pubkey: &PublicKey,
    sig: &EcdsaSignature,
    sighash: &[u8; 32],
) -> Result<(), String> {
    let secp = Secp256k1::new();
    let msg = Message::from_digest(*sighash);
    secp.verify_ecdsa(msg, sig, pubkey)
        .map_err(|e| format!("P2WSH signature does not verify: {e}"))
}

/// Attach the two ECDSA signatures and the witness script as the
/// release transaction's witness: `[dummy, sig1, sig2, script]`.
/// Each signature is DER-encoded with the 1-byte SIGHASH_ALL
/// suffix appended, as consensus requires. `sigs` must be in BIP 67
/// key order — the same order as the keys in the witness script.
pub fn attach_p2wsh_signatures(
    tx: &mut Transaction,
    sigs: &[EcdsaSignature; 2],
    witness_script: &Script,
) {
    let mut items: Vec<Vec<u8>> = Vec::with_capacity(4);
    items.push(Vec::new()); // the OP_CHECKMULTISIG dummy
    for sig in sigs {
        let mut der = sig.serialize_der().to_vec();
        der.push(0x01); // SIGHASH_ALL
        items.push(der);
    }
    items.push(witness_script.as_bytes().to_vec());
    let refs: Vec<&[u8]> = items.iter().map(Vec::as_slice).collect();
    tx.input[0].witness = Witness::from_slice(&refs);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::taproot::funding_address;
    use bitcoin::consensus::{deserialize, serialize};
    use std::str::FromStr;

    /// Two fixed test keys (secret exponents 1 and 2 — testnet-only
    /// vectors, never used with real value). Already in BIP 67
    /// sorted order: `0279be66…` < `02c6047f…`.
    fn test_secret_keys() -> [SecretKey; 2] {
        [1u8, 2u8].map(|b| {
            let mut bytes = [0u8; 32];
            bytes[31] = b;
            SecretKey::from_byte_array(bytes).expect("fixed test key")
        })
    }

    fn test_pubkeys() -> [PublicKey; 2] {
        let secp = Secp256k1::new();
        test_secret_keys().map(|sk| PublicKey::from_secret_key(&secp, &sk))
    }

    /// A demo-mint P2WSH vault UTXO: the US$ 10 mSPY mint locks
    /// 37,895 sats, the same lock as the Taproot vault — only the
    /// output type differs.
    fn demo_vault() -> (Txid, u32, u64, ScriptBuf) {
        let script = witness_script(&test_pubkeys());
        (
            Txid::from_str(&"22".repeat(32)).expect("fixed test txid"),
            0,
            37_895,
            script,
        )
    }

    /// A user address: the P2TR address of a third, unrelated key.
    fn user_address() -> Address {
        let secp = Secp256k1::new();
        let mut bytes = [0u8; 32];
        bytes[31] = 3;
        let sk = SecretKey::from_byte_array(bytes).expect("fixed test key");
        let pk = PublicKey::from_secret_key(&secp, &sk);
        let internal =
            crate::musig::aggregate_keys(std::slice::from_ref(&pk)).expect("aggregation works");
        funding_address(&internal, Network::Signet).expect("address works")
    }

    #[test]
    fn witness_script_is_2_of_2_multisig_with_bip67_order() {
        let keys = test_pubkeys();
        let script = witness_script(&keys);
        let bytes = script.as_bytes();
        // OP_2 ‖ push33 ‖ pk1 ‖ push33 ‖ pk2 ‖ OP_2 ‖ OP_CHECKMULTISIG
        assert_eq!(bytes.len(), 71, "2-of-2 multisig script is 71 bytes");
        assert_eq!(bytes[0], 0x52, "OP_2");
        assert_eq!(bytes[1], 0x21, "push 33 bytes");
        assert_eq!(&bytes[2..35], &keys[0].serialize()[..]);
        assert_eq!(bytes[35], 0x21, "push 33 bytes");
        assert_eq!(&bytes[36..69], &keys[1].serialize()[..]);
        assert_eq!(bytes[69], 0x52, "OP_2");
        assert_eq!(bytes[70], 0xae, "OP_CHECKMULTISIG");

        // Key order is canonicalised: listing the keys in the
        // opposite order builds the same script.
        let reversed = [keys[1], keys[0]];
        assert_eq!(witness_script(&reversed), script);
    }

    #[test]
    fn p2wsh_address_hides_both_keys_behind_a_hash() {
        let keys = test_pubkeys();
        let script = witness_script(&keys);
        let address = p2wsh_address(script.as_script(), Network::Signet);
        let address_str = address.to_string();
        assert!(
            address_str.starts_with("tb1q"),
            "Signet P2WSH address starts tb1q"
        );
        assert_eq!(address_str.len(), 62, "bech32 P2WSH address is 62 chars");

        // The scriptPubKey is OP_0 ‖ sha256(script): 34 bytes, and
        // it contains neither vault key — the keys are invisible
        // until the spend. This is the property §5.1 buys.
        let spk = address.script_pubkey();
        assert_eq!(spk.as_bytes().len(), 34);
        assert_eq!(spk.as_bytes()[0], 0x00, "OP_0");
        assert_eq!(spk.as_bytes()[1], 0x20, "32-byte push");
        assert_eq!(&spk.as_bytes()[2..], &script_hash(script.as_script())[..]);
        for key in &keys {
            assert!(
                !spk.as_bytes()
                    .windows(33)
                    .any(|w| w == &key.serialize()[..]),
                "a vault key must not appear in the P2WSH scriptPubKey"
            );
        }

        // Contrast: the Taproot funding address for the same
        // aggregate *does* expose its output key in the scriptPubKey
        // — the tweaked key, not the raw aggregate.
        let internal = crate::musig::aggregate_keys(&keys).expect("aggregation works");
        let output_key =
            crate::taproot::taproot_output_key(&internal).expect("taproot tweak works");
        let taproot = funding_address(&internal, Network::Signet).expect("address works");
        assert_eq!(
            &taproot.script_pubkey().as_bytes()[2..],
            &output_key.serialize()[..],
            "the P2TR scriptPubKey embeds the output key directly"
        );
    }

    #[test]
    fn demo_p2wsh_release_tx_math() {
        let (txid, vout, value, script) = demo_vault();
        let user = user_address();
        let tx = build_p2wsh_release_tx(&txid, vout, value, script.as_script(), &user, 10)
            .expect("release tx builds");

        // Lock 37,895 sats minus the 10 bps redeem fee is 37,857;
        // the on-chain fee is 1,500 sats: the signed 1-in/1-out
        // P2WSH 2-of-2 spend is 150 vB at 10 sat/vB (measured at the
        // 72-byte DER ceiling — see the signed vsize assertion in
        // `p2wsh_release_signatures_verify`). The Taproot vault
        // releases 36,747 sats for the same mint; the P2WSH variant
        // costs 390 sats more in fees.
        assert_eq!(tx.output[0].value.to_sat(), 37_857 - 1_500);
        assert_eq!(tx.output[0].script_pubkey, user.script_pubkey());
        assert_eq!(tx.input[0].previous_output.txid, txid);
        assert_eq!(tx.input[0].previous_output.vout, vout);
        assert!(
            tx.input[0].script_sig.is_empty(),
            "SegWit has no script_sig"
        );
        assert!(
            tx.input[0].witness.is_empty(),
            "witness is attached after signing"
        );
    }

    #[test]
    fn canonical_p2wsh_release_tx_math() {
        let (txid, _vout, _value, script) = demo_vault();
        let user = user_address();
        // Canonical US$ 10,000 mint: lock 37,894,737, release
        // 37,856,842, minus the 1,500-sat on-chain fee of the 150 vB
        // signed spend — 390 sats more than the Taproot release.
        let tx = build_p2wsh_release_tx(&txid, 0, 37_894_737, script.as_script(), &user, 10)
            .expect("release tx builds");
        assert_eq!(tx.output[0].value.to_sat(), 37_856_842 - 1_500);
    }

    #[test]
    fn fee_consuming_the_release_is_rejected() {
        let (txid, vout, value, script) = demo_vault();
        // 100,000 sat/vB * 150 vB = 15,000,000 sats of fee on a
        // 37,857-sat release.
        let err = build_p2wsh_release_tx(
            &txid,
            vout,
            value,
            script.as_script(),
            &user_address(),
            100_000,
        )
        .expect_err("fee must be rejected");
        assert!(err.contains("consumes the whole release"), "{err}");
    }

    #[test]
    fn dust_payout_is_rejected_boundary_builds() {
        let (txid, vout, _value, script) = demo_vault();
        let user = user_address();
        // 150 vB at 1 sat/vB: a 480-sat lock pays exactly the
        // 330-sat floor; 479 pays dust and must refuse.
        let tx = build_p2wsh_release_tx(&txid, vout, 480, script.as_script(), &user, 1)
            .expect("floor builds");
        assert_eq!(tx.output[0].value.to_sat(), MIN_SEIZURE_OUTPUT_SATS);
        let err = build_p2wsh_release_tx(&txid, vout, 479, script.as_script(), &user, 1)
            .expect_err("dust payout must be refused");
        assert!(err.contains("dust floor"), "{err}");
    }

    #[test]
    fn sighash_matches_manual_bip143_and_binds_the_output() {
        let (txid, vout, value, script) = demo_vault();
        let user = user_address();
        let tx = build_p2wsh_release_tx(&txid, vout, value, script.as_script(), &user, 10)
            .expect("release tx builds");
        let sighash = p2wsh_sighash(&tx, script.as_script(), value).expect("sighash works");
        let manual = bip143_sighash_manual(&tx, script.as_script(), value);
        assert_eq!(
            sighash, manual,
            "the crate sighash and the manual BIP 143 sighash must agree"
        );

        // A different output value (one satoshi more) has a different
        // sighash.
        let mut tampered = tx.clone();
        tampered.output[0].value = Amount::from_sat(tampered.output[0].value.to_sat() + 1);
        let tampered_sighash =
            p2wsh_sighash(&tampered, script.as_script(), value).expect("sighash works");
        assert_ne!(
            sighash, tampered_sighash,
            "sighash must commit to the output"
        );
    }

    #[test]
    fn p2wsh_release_signatures_verify() {
        let (txid, vout, value, script) = demo_vault();
        let user = user_address();
        let mut tx = build_p2wsh_release_tx(&txid, vout, value, script.as_script(), &user, 10)
            .expect("release tx builds");
        let sighash = p2wsh_sighash(&tx, script.as_script(), value).expect("sighash works");

        let secret_keys = test_secret_keys();
        let pubkeys = test_pubkeys();
        let sigs = [
            sign_p2wsh(&secret_keys[0], &sighash),
            sign_p2wsh(&secret_keys[1], &sighash),
        ];
        // Each signature verifies against its own party's key…
        for (i, sig) in sigs.iter().enumerate() {
            verify_p2wsh_signature(&pubkeys[i], sig, &sighash).expect("signature verifies");
        }
        // …and against no other key, and against no other sighash.
        assert!(
            verify_p2wsh_signature(&pubkeys[1], &sigs[0], &sighash).is_err(),
            "party 0's signature must not verify against party 1's key"
        );
        let mut other_sighash = sighash;
        other_sighash[0] ^= 1;
        assert!(
            verify_p2wsh_signature(&pubkeys[0], &sigs[0], &other_sighash).is_err(),
            "a signature must not verify against a different sighash"
        );

        // Attach: the witness is [dummy, sig1, sig2, script], and
        // the transaction round-trips through serialization. The
        // signed spend is 149–150 vB — the fee was measured at the
        // 150 vB ceiling (72-byte DER placeholders), so the charged
        // fee never underestimates the real one.
        attach_p2wsh_signatures(&mut tx, &sigs, script.as_script());
        assert_eq!(tx.input[0].witness.len(), 4);
        assert!(tx.input[0].witness[0].is_empty(), "the CHECKMULTISIG dummy");
        assert_eq!(
            tx.input[0].witness[1].len(),
            sigs[0].serialize_der().len() + 1
        );
        assert_eq!(
            tx.input[0].witness[2].len(),
            sigs[1].serialize_der().len() + 1
        );
        assert_eq!(tx.input[0].witness[3].to_vec(), script.as_bytes().to_vec());
        assert!(
            (149..=150).contains(&tx.vsize()),
            "signed P2WSH 2-of-2 spend is 149-150 vB, got {}",
            tx.vsize()
        );
        let bytes = serialize(&tx);
        let parsed: Transaction = deserialize(&bytes).expect("tx parses back");
        assert_eq!(parsed.compute_txid(), tx.compute_txid());
    }
}
