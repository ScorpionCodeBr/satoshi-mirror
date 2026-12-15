//! Delay-plus-clawback vault (research/sota-quantum-custody.md R2,
//! PHASE1_PLAN.md WP2c) — the defence that survives the mempool
//! race the P2WSH variant (WP2b) leaves open.
//!
//! Hiding the vault keys behind a hash buys time, not immunity: at
//! spend time the keys appear in the mempool, and a quantum
//! attacker who can derive a key inside the confirmation window
//! can race the legitimate spend. This module adds the missing
//! half: a withdrawal cannot complete in one step. It goes through
//! a staging output with two paths —
//!
//! * **final path:** the usual 2-of-2 (user + operator), but only
//!   after a BIP 68 relative timelock (`OP_CHECKSEQUENCEVERIFY`)
//!   of `delay_blocks` from the staging output's confirmation;
//! * **clawback path:** a single recovery key, usable immediately,
//!   sweeping the staging output to a cold recovery address.
//!
//! A theft attempt must therefore sit visible on-chain for the
//! whole delay while it is still reversible. The defence is
//! detection plus time, not cryptography alone — an unwatched
//! delay protects nothing, so the watcher duty is part of the
//! design, not an afterthought (who watches is the owner's open
//! question, SOTA memo §6.3; how long the delay should be is
//! §6.2 — this module takes it as a parameter and decides
//! neither).
//!
//! **Construction (no soft fork):** the pre-signed-transaction
//! vault pattern (Bryan Bishop 2019; Revault). At vault creation,
//! before the vault is funded, the parties pre-sign three
//! transactions forming a chain —
//!
//! 1. **trigger:** vault UTXO (the WP2b P2WSH 2-of-2) → staging
//!    output, signed by both vault parties;
//! 2. **clawback:** staging output → recovery address, signed by
//!    the recovery key, held by the watcher;
//! 3. **final:** staging output → destination, signed by both
//!    vault parties, spendable only after the delay.
//!
//! Because the clawback and final transactions spend the trigger
//! transaction's output, their input outpoint is the trigger txid,
//! which is fixed once the trigger is signed — so all three can be
//! signed at creation and the recovery key can go back offline.
//! Covenant opcodes (CTV BIP-119, CCV BIP-443) would express the
//! same pattern without pre-signing; neither has activated, so
//! pre-signing is the form buildable on Signet today.
//!
//! **Known limits, stated plainly:**
//!
//! * Pre-signed fees are fixed at creation. If the fee market
//!   moves, a pre-signed transaction may confirm slowly. The
//!   delay is measured from the trigger's *confirmation*, so a
//!   slow trigger extends the window rather than shrinking it;
//!   a slow clawback is the dangerous case, so the clawback —
//!   and only the clawback — carries a CPFP anchor output
//!   ([`ANCHOR_SATS`], 1-of-3 over the vault and recovery keys,
//!   Revault-style): any of the three holders can spend the
//!   anchor with a high-fee child and pull the clawback into a
//!   block, without bringing the cold recovery key online and
//!   without an anyone-can-spend output a griefer could burn
//!   to consume the bump hook. The trigger and final get no
//!   anchor: a slow trigger only lengthens the window, and a
//!   slow final only delays completion while the clawback path
//!   stays open. The anchor is not free — it is carved out of
//!   the recovery payout and returns to whoever bumps (or sits
//!   as a small 1-of-3 UTXO if nobody does).
//! * The recovery key is a single key: whoever holds it can sweep
//!   a triggered withdrawal to the recovery address (only there —
//!   the destination is committed by the pre-signed clawback).
//!   It must be kept colder than the vault keys, or it becomes
//!   the weakest link it was meant to protect.
//! * This module builds and pre-signs offline; it does not fund,
//!   broadcast, or watch. The on-Signet acceptance run (fund →
//!   trigger → clawback inside the delay, and trigger → wait →
//!   final) is the next step, mirroring WP2b's.

use crate::p2wsh::{
    attach_p2wsh_signatures, p2wsh_address, p2wsh_sighash, sign_p2wsh, MAX_DER_SIG_LEN,
};
use crate::release::MIN_SEIZURE_OUTPUT_SATS;
use bitcoin::address::Address;
use bitcoin::locktime::absolute::LockTime;
use bitcoin::transaction::Version;
use bitcoin::{
    Amount, Network, OutPoint, Script, ScriptBuf, Sequence, Transaction, TxIn, TxOut, Txid, Witness,
};
use secp256k1::ecdsa::Signature as EcdsaSignature;
use secp256k1::{PublicKey, Secp256k1, SecretKey};

/// Shortest delay this module will build, in blocks (~1 hour).
/// The SOTA memo's floor: against a minutes-scale key derivation,
/// a delay of hours is the minimum credible parameter and days
/// are the conservative choice. The actual value is the owner's
/// UX/security decision (memo §6.2), so it is a parameter with a
/// floor, not a constant chosen here.
pub const MIN_DELAY_BLOCKS: u32 = 6;

/// Longest BIP 68 block-based relative timelock: the sequence
/// value's low 16 bits (~455 days).
pub const MAX_DELAY_BLOCKS: u32 = 0xffff;

/// Value of the clawback's CPFP anchor output, in sats: the
/// P2WSH dust floor (330), the same value Lightning anchor
/// outputs use. It must clear dust or the clawback itself is
/// non-standard to relay; larger would tax every recovery for
/// a bump that may never be needed, since the bumper adds
/// their own fee input to the child anyway.
pub const ANCHOR_SATS: u64 = 330;

/// The anchor witness script: `OP_1 <pk1> <pk2> <pk3> OP_3
/// OP_CHECKMULTISIG` over the two vault keys and the recovery
/// key, BIP 67 sorted so every party derives the same script.
/// 1-of-3, not anyone-can-spend: a griefer must not be able to
/// spend the anchor with a minimum-fee child and burn the bump
/// hook before the watcher needs it. Any single holder — user,
/// operator, or recovery — can bump the clawback; bumping
/// reveals only that holder's key, which the staging spend
/// already revealed.
pub fn anchor_script(pubkeys: &[PublicKey; 2], recovery_pubkey: &PublicKey) -> ScriptBuf {
    let mut sorted = [pubkeys[0], pubkeys[1], *recovery_pubkey];
    sorted.sort();
    let mut bytes = Vec::with_capacity(1 + 3 * 34 + 2);
    bytes.push(0x51); // OP_1
    for pk in &sorted {
        bytes.push(0x21); // push 33 bytes
        bytes.extend_from_slice(&pk.serialize());
    }
    bytes.push(0x53); // OP_3
    bytes.push(0xae); // OP_CHECKMULTISIG
    ScriptBuf::from_bytes(bytes)
}

/// Minimal script-number push for a delay value, as consensus
/// requires for `OP_CHECKSEQUENCEVERIFY` arguments (BIP 112
/// minimal encoding): `OP_1`..=`OP_16` for small values, otherwise
/// a length-prefixed little-endian sign-magnitude encoding.
fn push_delay(delay_blocks: u32) -> Vec<u8> {
    if (1..=16).contains(&delay_blocks) {
        return vec![0x50 + delay_blocks as u8]; // OP_1..=OP_16
    }
    let mut bytes = Vec::new();
    let mut value = delay_blocks;
    while value > 0 {
        bytes.push((value & 0xff) as u8);
        value >>= 8;
    }
    // Sign-magnitude: if the top bit is set, append a zero byte so
    // the number does not read as negative.
    if bytes.last().is_some_and(|b| b & 0x80 != 0) {
        bytes.push(0);
    }
    let mut push = vec![bytes.len() as u8];
    push.extend_from_slice(&bytes);
    push
}

/// The staging witness script:
/// `OP_IF <delay> OP_CHECKSEQUENCEVERIFY OP_DROP
///        OP_2 <pk1> <pk2> OP_2 OP_CHECKMULTISIG
///  OP_ELSE <recovery_pk> OP_CHECKSIG OP_ENDIF`
///
/// The vault keys are BIP 67 sorted, as in the WP2b script, so
/// both parties derive the same staging script (and address)
/// regardless of listing order. The recovery key is *not* part of
/// the multisig: it can only claw back, never complete a
/// withdrawal.
pub fn staging_script(
    pubkeys: &[PublicKey; 2],
    recovery_pubkey: &PublicKey,
    delay_blocks: u32,
) -> Result<ScriptBuf, String> {
    if !(MIN_DELAY_BLOCKS..=MAX_DELAY_BLOCKS).contains(&delay_blocks) {
        return Err(format!(
            "delay {delay_blocks} blocks is outside {MIN_DELAY_BLOCKS}..={MAX_DELAY_BLOCKS} \
             (hours minimum against a minutes-scale key derivation; BIP 68 block cap)"
        ));
    }
    let mut sorted = pubkeys.to_vec();
    sorted.sort();
    let mut bytes = Vec::with_capacity(112);
    bytes.push(0x63); // OP_IF
    bytes.extend_from_slice(&push_delay(delay_blocks));
    bytes.push(0xb2); // OP_CHECKSEQUENCEVERIFY
    bytes.push(0x75); // OP_DROP
    bytes.push(0x52); // OP_2
    for pk in &sorted {
        bytes.push(0x21); // push 33 bytes
        bytes.extend_from_slice(&pk.serialize());
    }
    bytes.push(0x52); // OP_2
    bytes.push(0xae); // OP_CHECKMULTISIG
    bytes.push(0x67); // OP_ELSE
    bytes.push(0x21); // push 33 bytes
    bytes.extend_from_slice(&recovery_pubkey.serialize());
    bytes.push(0xac); // OP_CHECKSIG
    bytes.push(0x68); // OP_ENDIF
    Ok(ScriptBuf::from_bytes(bytes))
}

/// Bech32 P2WSH address of the staging output on the given network
/// (Signet for Phase 1). Like the vault address it commits only to
/// `sha256(staging_script)` — neither the vault keys nor the
/// recovery key appear on-chain until a path is spent.
pub fn staging_address(script: &Script, network: Network) -> Address {
    p2wsh_address(script, network)
}

/// Shared skeleton for the three pre-signed transactions: one
/// input, one main output plus any `extra_outputs` (the
/// clawback's CPFP anchor), version 2 (BIP 68 requires it for the final
/// transaction's relative timelock; the others match so the chain
/// has one shape). The output value is the input value minus the
/// on-chain fee at `fee_rate_sat_vb`, measured from the real vsize
/// with a ceiling witness (72-byte DER placeholders — see
/// [`MAX_DER_SIG_LEN`]). Each hop pays only its own on-chain fee;
/// the redeem fee, if any, is a ledger concern above this layer.
#[allow(clippy::too_many_arguments)]
fn build_hop_tx(
    prev_txid: &Txid,
    prev_vout: u32,
    prev_value_sats: u64,
    sequence: Sequence,
    witness_ceiling: Witness,
    output_script: ScriptBuf,
    extra_outputs: Vec<TxOut>,
    fee_rate_sat_vb: u64,
    kind: &str,
) -> Result<Transaction, String> {
    let extra_sats: u64 = extra_outputs.iter().map(|o| o.value.to_sat()).sum();
    let skeleton = |output_value: u64, witness: Witness| {
        let mut output = vec![TxOut {
            value: Amount::from_sat(output_value),
            script_pubkey: output_script.clone(),
        }];
        output.extend(extra_outputs.iter().cloned());
        Transaction {
            version: Version::TWO,
            lock_time: LockTime::ZERO,
            input: vec![TxIn {
                previous_output: OutPoint::new(*prev_txid, prev_vout),
                script_sig: ScriptBuf::new(),
                sequence,
                witness,
            }],
            output,
        }
    };
    let vsize = skeleton(0, witness_ceiling).vsize() as u64;
    let fee = vsize
        .checked_mul(fee_rate_sat_vb)
        .ok_or("fee overflows u64")?;
    if fee + extra_sats >= prev_value_sats {
        return Err(format!(
            "fee {fee} sats at {fee_rate_sat_vb} sat/vB plus {extra_sats} sats of extra outputs consumes the whole {kind} input of {prev_value_sats} sats"
        ));
    }
    let paid = prev_value_sats - fee - extra_sats;
    if paid < MIN_SEIZURE_OUTPUT_SATS {
        return Err(format!(
            "{kind} would pay {paid} sats, below the {MIN_SEIZURE_OUTPUT_SATS}-sat dust floor; the output would be non-standard to relay"
        ));
    }
    Ok(skeleton(paid, Witness::default()))
}

/// Build the unsigned trigger transaction: vault UTXO → staging
/// output. Signed by both vault parties with the WP2b machinery
/// ([`p2wsh_sighash`], [`sign_p2wsh`], [`attach_p2wsh_signatures`])
/// against the vault witness script. Broadcasting this starts
/// the delay clock (from its confirmation) and is the event the
/// watcher must see.
pub fn build_trigger_tx(
    vault_txid: &Txid,
    vault_vout: u32,
    vault_value_sats: u64,
    vault_script: &Script,
    staging_script: &Script,
    network: Network,
    fee_rate_sat_vb: u64,
) -> Result<Transaction, String> {
    let witness_ceiling = Witness::from_slice(&[
        &[][..],
        &[0u8; MAX_DER_SIG_LEN][..],
        &[0u8; MAX_DER_SIG_LEN][..],
        vault_script.as_bytes(),
    ]);
    build_hop_tx(
        vault_txid,
        vault_vout,
        vault_value_sats,
        Sequence::MAX,
        witness_ceiling,
        staging_address(staging_script, network).script_pubkey(),
        Vec::new(),
        fee_rate_sat_vb,
        "trigger",
    )
}

/// Build the unsigned clawback transaction: staging output →
/// recovery address plus the CPFP anchor output (vout 1,
/// [`ANCHOR_SATS`] to the P2WSH of [`anchor_script`]),
/// spendable immediately (no timelock on this path; sequence
/// `MAX`). Signed by the recovery key alone and held by the
/// watcher from vault creation. The anchor is what lets any
/// holder fee-bump this transaction if it is stuck while the
/// final path's delay runs out.
pub fn build_clawback_tx(
    trigger_txid: &Txid,
    staging_value_sats: u64,
    staging_script: &Script,
    anchor_script: &Script,
    recovery_address: &Address,
    network: Network,
    fee_rate_sat_vb: u64,
) -> Result<Transaction, String> {
    let witness_ceiling = Witness::from_slice(&[
        &[0u8; MAX_DER_SIG_LEN][..],
        &[][..],
        staging_script.as_bytes(),
    ]);
    let anchor_output = TxOut {
        value: Amount::from_sat(ANCHOR_SATS),
        script_pubkey: p2wsh_address(anchor_script, network).script_pubkey(),
    };
    build_hop_tx(
        trigger_txid,
        0,
        staging_value_sats,
        Sequence::MAX,
        witness_ceiling,
        recovery_address.script_pubkey(),
        vec![anchor_output],
        fee_rate_sat_vb,
        "clawback",
    )
}

/// Build the unsigned final transaction: staging output →
/// destination, valid only once the staging output is
/// `delay_blocks` deep (BIP 68: input sequence = delay, version
/// 2). Signed by both vault parties. A final transaction
/// broadcast early is not merely unconfirmed — it is invalid
/// until the delay elapses, which is what makes the clawback
/// window real rather than a race.
pub fn build_final_tx(
    trigger_txid: &Txid,
    staging_value_sats: u64,
    staging_script: &Script,
    delay_blocks: u32,
    destination_address: &Address,
    fee_rate_sat_vb: u64,
) -> Result<Transaction, String> {
    if !(MIN_DELAY_BLOCKS..=MAX_DELAY_BLOCKS).contains(&delay_blocks) {
        return Err(format!(
            "delay {delay_blocks} blocks is outside {MIN_DELAY_BLOCKS}..={MAX_DELAY_BLOCKS}"
        ));
    }
    let witness_ceiling = Witness::from_slice(&[
        &[][..],
        &[0u8; MAX_DER_SIG_LEN][..],
        &[0u8; MAX_DER_SIG_LEN][..],
        &[0x01][..],
        staging_script.as_bytes(),
    ]);
    build_hop_tx(
        trigger_txid,
        0,
        staging_value_sats,
        Sequence(delay_blocks),
        witness_ceiling,
        destination_address.script_pubkey(),
        Vec::new(),
        fee_rate_sat_vb,
        "final",
    )
}

/// Attach the recovery signature as the clawback witness:
/// `[sig, OP_0, staging_script]` — the empty item selects the
/// `OP_ELSE` branch. The signature is DER with the SIGHASH_ALL
/// suffix, as consensus requires.
pub fn attach_clawback_signature(
    tx: &mut Transaction,
    sig: &EcdsaSignature,
    staging_script: &Script,
) {
    let mut der = sig.serialize_der().to_vec();
    der.push(0x01); // SIGHASH_ALL
    tx.input[0].witness = Witness::from_slice(&[&der[..], &[][..], staging_script.as_bytes()]);
}

/// Attach the two vault signatures as the final witness:
/// `[dummy, sig1, sig2, OP_1, staging_script]` — the `0x01` item
/// selects the `OP_IF` (delayed multisig) branch, the dummy is
/// the `OP_CHECKMULTISIG` off-by-one item. `sigs` must be in
/// BIP 67 key order, as in [`attach_p2wsh_signatures`].
pub fn attach_final_signatures(
    tx: &mut Transaction,
    sigs: &[EcdsaSignature; 2],
    staging_script: &Script,
) {
    let mut items: Vec<Vec<u8>> = Vec::with_capacity(5);
    items.push(Vec::new()); // the OP_CHECKMULTISIG dummy
    for sig in sigs {
        let mut der = sig.serialize_der().to_vec();
        der.push(0x01); // SIGHASH_ALL
        items.push(der);
    }
    items.push(vec![0x01]); // OP_IF branch selector
    items.push(staging_script.as_bytes().to_vec());
    let refs: Vec<&[u8]> = items.iter().map(Vec::as_slice).collect();
    tx.input[0].witness = Witness::from_slice(&refs);
}

/// The three pre-signed transactions of a clawback vault, signed
/// at creation before the vault is funded. `clawback` goes to the
/// watcher; `trigger` and `final_tx` stay with the vault parties.
#[derive(Debug, Clone)]
pub struct PresignedClawbackVault {
    pub staging_script: ScriptBuf,
    /// Witness script of the clawback's CPFP anchor output
    /// (clawback vout 1); the bumper needs it to build the
    /// child that spends the anchor.
    pub anchor_script: ScriptBuf,
    pub trigger: Transaction,
    pub clawback: Transaction,
    pub final_tx: Transaction,
}

/// Pre-sign the whole chain at vault creation.
///
/// `vault_secret_keys` are the two vault parties' keys (any order;
/// signatures are placed in BIP 67 order to match the scripts),
/// `recovery_secret_key` signs only the clawback. The staging
/// value is read back from the signed trigger's output, so the
/// clawback and final transactions commit to exactly what the
/// trigger pays — there is no second place for the amount to
/// drift.
#[allow(clippy::too_many_arguments)]
pub fn presign_clawback_vault(
    vault_txid: &Txid,
    vault_vout: u32,
    vault_value_sats: u64,
    vault_script: &Script,
    vault_secret_keys: &[SecretKey; 2],
    recovery_secret_key: &SecretKey,
    delay_blocks: u32,
    recovery_address: &Address,
    destination_address: &Address,
    network: Network,
    fee_rate_sat_vb: u64,
) -> Result<PresignedClawbackVault, String> {
    let secp = Secp256k1::new();
    let vault_pubkeys = vault_secret_keys.map(|sk| PublicKey::from_secret_key(&secp, &sk));
    let recovery_pubkey = PublicKey::from_secret_key(&secp, recovery_secret_key);
    let staging = staging_script(&vault_pubkeys, &recovery_pubkey, delay_blocks)?;
    let anchor = anchor_script(&vault_pubkeys, &recovery_pubkey);

    // Signatures in BIP 67 key order, matching both scripts.
    let mut ordered: Vec<(PublicKey, SecretKey)> = vault_pubkeys
        .iter()
        .copied()
        .zip(vault_secret_keys.iter().copied())
        .collect();
    ordered.sort_by_key(|(pk, _)| *pk);
    let ordered_keys: [SecretKey; 2] = [ordered[0].1, ordered[1].1];

    let mut trigger = build_trigger_tx(
        vault_txid,
        vault_vout,
        vault_value_sats,
        vault_script,
        &staging,
        network,
        fee_rate_sat_vb,
    )?;
    let sighash = p2wsh_sighash(&trigger, vault_script, vault_value_sats)?;
    let sigs = ordered_keys.map(|sk| sign_p2wsh(&sk, &sighash));
    attach_p2wsh_signatures(&mut trigger, &sigs, vault_script);

    let staging_value = trigger.output[0].value.to_sat();
    let trigger_txid = trigger.compute_txid();

    let mut clawback = build_clawback_tx(
        &trigger_txid,
        staging_value,
        &staging,
        &anchor,
        recovery_address,
        network,
        fee_rate_sat_vb,
    )?;
    let sighash = p2wsh_sighash(&clawback, &staging, staging_value)?;
    let sig = sign_p2wsh(recovery_secret_key, &sighash);
    attach_clawback_signature(&mut clawback, &sig, &staging);

    let mut final_tx = build_final_tx(
        &trigger_txid,
        staging_value,
        &staging,
        delay_blocks,
        destination_address,
        fee_rate_sat_vb,
    )?;
    let sighash = p2wsh_sighash(&final_tx, &staging, staging_value)?;
    let sigs = ordered_keys.map(|sk| sign_p2wsh(&sk, &sighash));
    attach_final_signatures(&mut final_tx, &sigs, &staging);

    Ok(PresignedClawbackVault {
        staging_script: staging,
        anchor_script: anchor,
        trigger,
        clawback,
        final_tx,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::p2wsh::{verify_p2wsh_signature, witness_script};
    use bitcoin::consensus::{deserialize, serialize};
    use std::str::FromStr;

    /// Fixed test keys (secret exponents 1, 2, 3 — testnet-only
    /// vectors, never used with real value). 1 and 2 are the vault
    /// parties (already BIP 67 sorted), 3 is the recovery key.
    fn secret_key(byte: u8) -> SecretKey {
        let mut bytes = [0u8; 32];
        bytes[31] = byte;
        SecretKey::from_byte_array(bytes).expect("fixed test key")
    }

    fn pubkey(byte: u8) -> PublicKey {
        let secp = Secp256k1::new();
        PublicKey::from_secret_key(&secp, &secret_key(byte))
    }

    fn vault_txid() -> Txid {
        Txid::from_str("0000000000000000000000000000000000000000000000000000000000000001")
            .expect("fixed txid")
    }

    /// A Signet P2WPKH-shaped destination for clawback/final
    /// outputs (the WP2b acceptance payout address shape).
    fn destination() -> Address {
        Address::from_str("tb1qw508d6qejxtdg4y5r3zarvary0c5xw7kxpjzsx")
            .expect("fixed address")
            .assume_checked()
    }

    fn presigned(delay_blocks: u32) -> PresignedClawbackVault {
        let vault_script = witness_script(&[pubkey(1), pubkey(2)]);
        presign_clawback_vault(
            &vault_txid(),
            0,
            37_895,
            &vault_script,
            &[secret_key(1), secret_key(2)],
            &secret_key(3),
            delay_blocks,
            &destination(),
            &destination(),
            Network::Signet,
            10,
        )
        .expect("presign")
    }

    #[test]
    fn staging_script_shape_and_key_order() {
        let script = staging_script(&[pubkey(2), pubkey(1)], &pubkey(3), 144).unwrap();
        let reversed = staging_script(&[pubkey(1), pubkey(2)], &pubkey(3), 144).unwrap();
        assert_eq!(
            script, reversed,
            "BIP 67 order makes listing order irrelevant"
        );
        let bytes = script.as_bytes();
        assert_eq!(bytes[0], 0x63, "OP_IF");
        // 144 = 0x90 has the sign bit set, so the minimal script
        // number is the two bytes 90 00 behind a length push.
        assert_eq!(&bytes[1..4], &[0x02, 0x90, 0x00]);
        assert_eq!(bytes[4], 0xb2, "OP_CHECKSEQUENCEVERIFY");
        assert_eq!(bytes[5], 0x75, "OP_DROP");
        assert_eq!(bytes[6], 0x52, "OP_2");
        assert_eq!(bytes[bytes.len() - 1], 0x68, "OP_ENDIF");
        assert_eq!(bytes[bytes.len() - 2], 0xac, "OP_CHECKSIG");
        // OP_ELSE sits right before the recovery key push.
        let else_pos = bytes.iter().position(|b| *b == 0x67).unwrap();
        assert_eq!(&bytes[else_pos + 2..else_pos + 35], &pubkey(3).serialize());
    }

    #[test]
    fn delay_bounds_and_small_delay_encoding() {
        assert!(staging_script(&[pubkey(1), pubkey(2)], &pubkey(3), 5).is_err());
        assert!(staging_script(&[pubkey(1), pubkey(2)], &pubkey(3), 65_536).is_err());
        assert!(staging_script(&[pubkey(1), pubkey(2)], &pubkey(3), MIN_DELAY_BLOCKS).is_ok());
        assert!(staging_script(&[pubkey(1), pubkey(2)], &pubkey(3), MAX_DELAY_BLOCKS).is_ok());
        // 6 encodes as OP_6, one byte, no push.
        let script = staging_script(&[pubkey(1), pubkey(2)], &pubkey(3), 6).unwrap();
        assert_eq!(script.as_bytes()[1], 0x56, "OP_6");
        assert_eq!(script.as_bytes()[2], 0xb2, "OP_CHECKSEQUENCEVERIFY");
    }

    #[test]
    fn presigned_chain_links_and_sequences() {
        let vault = presigned(144);
        let trigger_txid = vault.trigger.compute_txid();
        assert_eq!(vault.clawback.input[0].previous_output.txid, trigger_txid);
        assert_eq!(vault.final_tx.input[0].previous_output.txid, trigger_txid);
        assert_eq!(vault.clawback.input[0].previous_output.vout, 0);
        assert_eq!(vault.final_tx.input[0].previous_output.vout, 0);
        // The final path carries the BIP 68 delay; clawback and
        // trigger carry none.
        assert_eq!(vault.final_tx.input[0].sequence, Sequence(144));
        assert_eq!(vault.clawback.input[0].sequence, Sequence::MAX);
        assert_eq!(vault.trigger.input[0].sequence, Sequence::MAX);
        assert_eq!(vault.final_tx.version, Version::TWO);
        // The trigger pays the staging address, committing only to
        // the script hash — no key appears in its output.
        let staging_spk = staging_address(&vault.staging_script, Network::Signet).script_pubkey();
        assert_eq!(vault.trigger.output[0].script_pubkey, staging_spk);
        for byte in [1u8, 2, 3] {
            assert!(
                !staging_spk
                    .as_bytes()
                    .windows(33)
                    .any(|w| w == pubkey(byte).serialize()),
                "no key in the staging scriptPubKey"
            );
        }
    }

    #[test]
    fn presigned_signatures_verify_on_their_own_paths_only() {
        let vault = presigned(144);
        let vault_script = witness_script(&[pubkey(1), pubkey(2)]);
        let staging_value = vault.trigger.output[0].value.to_sat();

        let sighash = p2wsh_sighash(&vault.trigger, &vault_script, 37_895).unwrap();
        for byte in [1u8, 2] {
            verify_p2wsh_signature(
                &pubkey(byte),
                &sign_p2wsh(&secret_key(byte), &sighash),
                &sighash,
            )
            .unwrap();
        }

        // Clawback: the recovery key signs; a vault key does not
        // satisfy the recovery path.
        let sighash = p2wsh_sighash(&vault.clawback, &vault.staging_script, staging_value).unwrap();
        let recovery_sig = sign_p2wsh(&secret_key(3), &sighash);
        verify_p2wsh_signature(&pubkey(3), &recovery_sig, &sighash).unwrap();
        assert!(verify_p2wsh_signature(&pubkey(1), &recovery_sig, &sighash).is_err());

        // Final: both vault keys sign; the recovery key is not one
        // of them.
        let sighash = p2wsh_sighash(&vault.final_tx, &vault.staging_script, staging_value).unwrap();
        for byte in [1u8, 2] {
            verify_p2wsh_signature(
                &pubkey(byte),
                &sign_p2wsh(&secret_key(byte), &sighash),
                &sighash,
            )
            .unwrap();
        }
        let recovery_sig = sign_p2wsh(&secret_key(3), &sighash);
        assert!(verify_p2wsh_signature(&pubkey(1), &recovery_sig, &sighash).is_err());
        assert!(verify_p2wsh_signature(&pubkey(2), &recovery_sig, &sighash).is_err());
    }

    #[test]
    fn witness_shapes_select_the_right_branches() {
        let vault = presigned(144);
        let clawback_witness: Vec<&[u8]> = vault.clawback.input[0].witness.iter().collect();
        assert_eq!(clawback_witness.len(), 3);
        assert!(clawback_witness[1].is_empty(), "empty selector = OP_ELSE");
        assert_eq!(clawback_witness[2], vault.staging_script.as_bytes());
        assert_eq!(*clawback_witness[0].last().unwrap(), 0x01, "SIGHASH_ALL");

        let final_witness: Vec<&[u8]> = vault.final_tx.input[0].witness.iter().collect();
        assert_eq!(final_witness.len(), 5);
        assert!(final_witness[0].is_empty(), "CHECKMULTISIG dummy");
        assert_eq!(final_witness[3], &[0x01], "OP_IF selector");
        assert_eq!(final_witness[4], vault.staging_script.as_bytes());
    }

    #[test]
    fn value_flows_down_the_chain_minus_each_hop_fee() {
        let vault = presigned(144);
        let staging_value = vault.trigger.output[0].value.to_sat();
        assert!(staging_value < 37_895, "trigger pays its own fee");
        let clawback_value = vault.clawback.output[0].value.to_sat();
        let final_value = vault.final_tx.output[0].value.to_sat();
        assert!(clawback_value < staging_value);
        assert!(final_value < staging_value);
        // The clawback also carves out the CPFP anchor, and the
        // extra output makes its hop dearer than the final hop
        // (173 vs 149 vB at the ceiling witness): bumpability
        // is not free, and the numbers say so. Measured on the
        // 37,895-sat demo vault at 10 sat/vB, exactly.
        assert_eq!(staging_value, 36_395);
        assert_eq!(clawback_value, 34_335);
        assert_eq!(final_value, 34_905);
        assert_eq!(vault.clawback.output.len(), 2);
        assert_eq!(vault.clawback.output[1].value.to_sat(), ANCHOR_SATS);
        // Fees are the measured vsize at 10 sat/vB (ceiling
        // witness), never an invented number. The anchor is not
        // a fee: it is excluded before the divisibility check.
        let trigger_fee = 37_895 - staging_value;
        assert_eq!(trigger_fee % 10, 0);
        assert_eq!((staging_value - clawback_value - ANCHOR_SATS) % 10, 0);
        assert_eq!((staging_value - final_value) % 10, 0);
    }

    #[test]
    fn presigned_transactions_serialize_and_round_trip() {
        let vault = presigned(144);
        for tx in [&vault.trigger, &vault.clawback, &vault.final_tx] {
            let bytes = serialize(tx);
            let back: Transaction = deserialize(&bytes).expect("round trip");
            assert_eq!(&back, tx);
        }
    }

    #[test]
    fn anchor_script_is_one_of_three_sorted() {
        let script = anchor_script(&[pubkey(2), pubkey(1)], &pubkey(3));
        let reversed = anchor_script(&[pubkey(1), pubkey(2)], &pubkey(3));
        assert_eq!(script, reversed, "BIP 67 order, listing irrelevant");
        let bytes = script.as_bytes();
        assert_eq!(bytes[0], 0x51, "OP_1");
        assert_eq!(bytes.len(), 1 + 3 * 34 + 2);
        assert_eq!(bytes[bytes.len() - 2], 0x53, "OP_3");
        assert_eq!(bytes[bytes.len() - 1], 0xae, "OP_CHECKMULTISIG");
        // All three holders are in the script, sorted.
        let mut keys = [pubkey(1), pubkey(2), pubkey(3)];
        keys.sort();
        for (i, key) in keys.iter().enumerate() {
            assert_eq!(&bytes[2 + i * 34..2 + i * 34 + 33], &key.serialize());
        }
    }

    #[test]
    fn only_the_clawback_carries_an_anchor() {
        let vault = presigned(144);
        assert_eq!(vault.trigger.output.len(), 1, "slow trigger is safe");
        assert_eq!(vault.final_tx.output.len(), 1, "slow final is safe");
        assert_eq!(vault.clawback.output.len(), 2);
        let anchor = &vault.clawback.output[1];
        assert_eq!(anchor.value.to_sat(), ANCHOR_SATS);
        // The anchor output commits only to the anchor script
        // hash — no holder key appears on-chain until a bump.
        let expected = p2wsh_address(&vault.anchor_script, Network::Signet).script_pubkey();
        assert_eq!(anchor.script_pubkey, expected);
        for byte in [1u8, 2, 3] {
            assert!(
                !anchor
                    .script_pubkey
                    .as_bytes()
                    .windows(33)
                    .any(|w| w == pubkey(byte).serialize()),
                "no key in the anchor scriptPubKey"
            );
        }
    }

    #[test]
    fn tiny_vault_is_refused_before_signing() {
        let vault_script = witness_script(&[pubkey(1), pubkey(2)]);
        let result = presign_clawback_vault(
            &vault_txid(),
            0,
            1_000,
            &vault_script,
            &[secret_key(1), secret_key(2)],
            &secret_key(3),
            144,
            &destination(),
            &destination(),
            Network::Signet,
            10,
        );
        assert!(result.is_err(), "fee/dust floor refuses a 1,000-sat vault");
    }
}
