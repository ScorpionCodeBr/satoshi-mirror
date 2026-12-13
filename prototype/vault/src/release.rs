//! Taproot key-path release spend (PHASE1_PLAN.md WP2 step 3 / `release.rs`).
//!
//! The release is the vault spend: on burn, the vault's locked BTC is
//! released to the user's address in a single key-path spend of the
//! P2TR vault output, signed by the MuSig2 aggregate of the user and
//! operator keys, Taproot-tweaked. The flow, all offline and testable
//! without faucet coins:
//!
//! 1. `build_release_tx` — one input (the vault UTXO), one output
//!    (the user's address). The output is the lock minus the 10 bps
//!    redeem fee (`terms::release_sats`) minus the on-chain fee,
//!    measured from the real vsize with a 64-byte placeholder witness.
//! 2. `release_sighash` — the BIP 341 key-spend sighash of that
//!    transaction, via the `bitcoin` crate's `SighashCache`.
//! 3. `sign_release` — a two-party MuSig2 session over the sighash.
//!    The signing context is the key-aggregation context with the
//!    TapTweak applied as an x-only tweak, so the resulting Schnorr
//!    signature verifies against the Taproot output key, not the
//!    untweaked aggregate. The crate adjusts each signer's secret
//!    share for the tweak internally; the tests pin that the
//!    signature fails against the untweaked aggregate.
//! 4. `attach_signature` — the 64-byte signature is the whole
//!    witness of a key-path spend.
//!
//! Broadcast is still gated on faucet coins (PHASE1_PLAN.md §6):
//! this module builds and signs the transaction, it does not fund
//! or broadcast it. The on-chain fee is separate from the redeem
//! fee — the plan's §9 figures quote the release before the tx fee.
//!
//! The sibling `build_refund_tx` is the DLC liveness guarantee
//! (research/sota-dlc.md R3): a timelocked spend of the same vault
//! UTXO back to the user, pre-signed by both parties BEFORE the
//! lock transaction is broadcast (the lock txid is known then —
//! the txid excludes the witness), so a silent oracle or a
//! stalled/refusing operator cannot brick the collateral in a
//! 2-of-2 key-path-only vault. If the operator will not co-sign
//! the refund, the user does not fund. Honest limit: the chain
//! cannot see the mint, so a refund whose locktime matures while
//! a position is still open would return the collateral while
//! the synthetic is outstanding. The locktime must therefore sit
//! after the position's expiry/redemption deadline; Phase 1 has
//! no expiry term in `VaultTerms` yet, so until that term and a
//! ledger gate exist the refund covers unminted/stalled vaults
//! and the Signet demo — it is not yet a mainnet safety proof.

use crate::musig::key_agg_context;
use crate::taproot::tap_tweak;
use crate::terms::{release_sats, REDEEM_FEE_BPS};
use bitcoin::address::Address;
use bitcoin::hashes::Hash;
use bitcoin::locktime::absolute::LockTime;
use bitcoin::sighash::{Prevouts, SighashCache, TapSighashType};
use bitcoin::transaction::Version;
use bitcoin::{Amount, OutPoint, ScriptBuf, Sequence, Transaction, TxIn, TxOut, Txid, Witness};
use musig2::secp::MaybeScalar;
use musig2::{FirstRound, KeyAggContext, PartialSignature, SecNonceSpices};
use secp256k1::schnorr::Signature;
use secp256k1::{PublicKey, Secp256k1, SecretKey, XOnlyPublicKey};

/// The MuSig2 key-aggregation context for a vault, Taproot-tweaked.
///
/// Builds the context from the two party keys (sorted, BIP 327)
/// and applies the TapTweak of their aggregate as an x-only tweak,
/// so `aggregated_pubkey()` is the Taproot output key — the same
/// key `taproot::taproot_output_key` computes. A signature made
/// under this context verifies against the P2TR output key.
pub fn tweaked_key_agg_ctx(pubkeys: &[PublicKey]) -> Result<KeyAggContext, String> {
    let ctx = key_agg_context(pubkeys)?;
    let internal = {
        let agg: PublicKey = ctx.aggregated_pubkey();
        let (xonly, _) = agg.x_only_public_key();
        xonly
    };
    let tweak = MaybeScalar::try_from(tap_tweak(&internal))
        .map_err(|e| format!("tap tweak is not a valid scalar: {e}"))?;
    ctx.with_tweak(tweak, true)
        .map_err(|e| format!("applying the tap tweak failed: {e}"))
}

/// Smallest locktime Bitcoin reads as a Unix timestamp rather
/// than a block height (BIP 65 threshold). A refund locktime
/// below this is refused: a height-form or zero locktime would
/// make the "timelocked" refund broadcastable immediately (or
/// at a height nobody priced), which is exactly the failure the
/// refund exists to prevent.
pub const MIN_TIMESTAMP_LOCKTIME: u32 = 500_000_000;

/// Minimum refund delay the operator CLI enforces on Signet
/// (research/sota-dlc.md R3: long enough to survive a fee spike
/// and a pinning attempt — at least several hours, not minutes).
/// This is a Phase 1 prototype parameter, not the mainnet
/// policy: how long is long enough once positions carry an
/// expiry term is still an open design question (R3/Q6).
pub const MIN_REFUND_DELAY_SECS: u64 = 6 * 60 * 60;

/// Sequence for the refund input: `0xfffffffe` enables the
/// absolute locktime (BIP 65 requires sequence != MAX) without
/// signalling BIP 125 replaceability, so the pre-signed refund
/// cannot be fee-bumped away by a replacement — under full-RBF
/// relay that signal is advisory only, which is why the delay
/// above, not the sequence, is the real defence.
pub const REFUND_SEQUENCE: Sequence = Sequence::ENABLE_LOCKTIME_NO_RBF;

/// Shared 1-in/1-out key-path vault spend skeleton. `nominal_sats`
/// is what the output would pay before the on-chain fee (release:
/// lock minus redeem fee; refund: the full lock).
struct SpendShape {
    lock_time: LockTime,
    sequence: Sequence,
    kind: &'static str,
}

fn build_vault_spend(
    vault_txid: &Txid,
    vault_vout: u32,
    nominal_sats: u64,
    user_address: &Address,
    fee_rate_sat_vb: u64,
    shape: SpendShape,
) -> Result<Transaction, String> {
    let SpendShape {
        lock_time,
        sequence,
        kind,
    } = shape;
    let skeleton = |output_value: u64, witness: Witness| Transaction {
        version: Version::TWO,
        lock_time,
        input: vec![TxIn {
            previous_output: OutPoint::new(*vault_txid, vault_vout),
            script_sig: ScriptBuf::new(),
            sequence,
            witness,
        }],
        output: vec![TxOut {
            value: Amount::from_sat(output_value),
            script_pubkey: user_address.script_pubkey(),
        }],
    };
    // A key-path spend witness is exactly one 64-byte Schnorr
    // signature; measure the vsize with that placeholder, then
    // drop it — the real signature is attached after signing.
    let placeholder = Witness::from_slice(&[&[0u8; 64]]);
    let vsize = skeleton(0, placeholder).vsize() as u64;
    let fee = vsize
        .checked_mul(fee_rate_sat_vb)
        .ok_or("fee overflows u64")?;
    if fee >= nominal_sats {
        return Err(format!(
            "fee {fee} sats at {fee_rate_sat_vb} sat/vB consumes the whole {kind} of {nominal_sats} sats"
        ));
    }
    // Dust floor on the payout, the same 330 the seizure builder
    // already enforced: until 2026-12-13 a release/refund whose
    // fee left a few sats built and signed cleanly, and would
    // only fail as non-standard at relay -- for the pre-signed
    // refund, discovered exactly when the unilateral exit is
    // needed. Conservative for a P2WPKH payout (294-sat limit):
    // one floor for every vault output.
    let paid = nominal_sats - fee;
    if paid < MIN_SEIZURE_OUTPUT_SATS {
        return Err(format!(
            "{kind} would pay {paid} sats, below the {MIN_SEIZURE_OUTPUT_SATS}-sat dust floor; the output would be non-standard to relay (lower the fee rate or the vault is too small to exit)"
        ));
    }
    Ok(skeleton(paid, Witness::default()))
}

/// Build the unsigned release transaction for a vault UTXO.
///
/// One input (the vault outpoint), one output (the user's address).
/// The output value is the lock minus the 10 bps redeem fee minus
/// the on-chain fee at `fee_rate_sat_vb`, measured from the real
/// vsize of the finished transaction (a key-path spend carries a
/// single 64-byte witness item). The returned transaction has an
/// empty witness — call [`attach_signature`] after signing.
/// Errors when the fee alone would consume the release (the vault
/// value is too small for the fee rate).
pub fn build_release_tx(
    vault_txid: &Txid,
    vault_vout: u32,
    vault_value_sats: u64,
    user_address: &Address,
    fee_rate_sat_vb: u64,
) -> Result<Transaction, String> {
    build_vault_spend(
        vault_txid,
        vault_vout,
        release_sats(vault_value_sats, REDEEM_FEE_BPS),
        user_address,
        fee_rate_sat_vb,
        SpendShape {
            lock_time: LockTime::ZERO,
            sequence: Sequence::MAX,
            kind: "release",
        },
    )
}

/// Build the unsigned timelocked refund transaction for a vault
/// UTXO (research/sota-dlc.md R3, first slice).
///
/// Same 1-in/1-out key-path shape as the release, with three
/// differences: the output is the FULL lock minus only the
/// on-chain fee (a refund unwinds a vault that never minted or
/// stalled — it is not a redemption, so no redeem fee), the
/// transaction locktime is `locktime_unix`, and the input
/// sequence is [`REFUND_SEQUENCE`] so the locktime actually
/// binds. Both parties pre-sign it (same MuSig2 session as
/// [`sign_release`]) before the lock is broadcast; the user
/// stores the signed raw tx and can broadcast it alone once the
/// locktime matures if the cooperative release never happens.
///
/// `locktime_unix` must be in timestamp form
/// (>= [`MIN_TIMESTAMP_LOCKTIME`]); height-form and zero are
/// refused. This builder is offline and deterministic, so it
/// does not check the locktime against the wall clock — the
/// operator CLI enforces [`MIN_REFUND_DELAY_SECS`] from now.
pub fn build_refund_tx(
    vault_txid: &Txid,
    vault_vout: u32,
    vault_value_sats: u64,
    user_address: &Address,
    fee_rate_sat_vb: u64,
    locktime_unix: u32,
) -> Result<Transaction, String> {
    if locktime_unix < MIN_TIMESTAMP_LOCKTIME {
        return Err(format!(
            "refund locktime {locktime_unix} is not a Unix timestamp \
             (>= {MIN_TIMESTAMP_LOCKTIME}); a height-form or zero \
             locktime would not timelock the refund"
        ));
    }
    let lock_time = LockTime::from_consensus(locktime_unix);
    build_vault_spend(
        vault_txid,
        vault_vout,
        vault_value_sats,
        user_address,
        fee_rate_sat_vb,
        SpendShape {
            lock_time,
            sequence: REFUND_SEQUENCE,
            kind: "refund",
        },
    )
}

/// Most outputs a seizure may carry (fixed + residual). The
/// destination split (insurance fund, user residual, keeper) is
/// unsettled policy, but an unbounded output list would let a
/// fat-fingered or malicious split bleed the lock into dust and
/// fees; eight is far above any split the design discusses.
pub const MAX_SEIZURE_OUTPUTS: usize = 8;

/// Smallest seizure output, sats: the P2TR dust limit. A fixed
/// output below it would be non-standard to relay and worthless
/// to its recipient; the residual is held to the same floor.
pub const MIN_SEIZURE_OUTPUT_SATS: u64 = 330;

/// Build the unsigned cooperative seizure transaction for a
/// liquidated/defaulted vault UTXO.
///
/// One input (the vault outpoint), `fixed_outputs` paid exactly
/// as named, and one final residual output to
/// `residual_address` holding the full lock minus the fixed
/// outputs minus the on-chain fee at `fee_rate_sat_vb`, measured
/// from the real vsize of the signed shape. No redeem fee: a
/// seizure is not a redemption. Locktime ZERO and sequence MAX,
/// exactly the shape `signet.verify_seizure_tx` books — a
/// timelocked spend would be the pre-signed refund, never a
/// seizure. Which destinations get what is policy this builder
/// does not judge; it refuses only what cannot be a disposition:
/// paying the vault address itself is the caller's check (the
/// CLI knows the vault address; this builder does not), while
/// dust outputs, more than [`MAX_SEIZURE_OUTPUTS`] outputs, and
/// fixed outputs that leave no non-dust residual are refused
/// here. Both parties must co-sign ([`sign_release`]); see the
/// module docs for the non-cooperation limit.
pub fn build_seizure_tx(
    vault_txid: &Txid,
    vault_vout: u32,
    vault_value_sats: u64,
    fixed_outputs: &[(Address, u64)],
    residual_address: &Address,
    fee_rate_sat_vb: u64,
) -> Result<Transaction, String> {
    if fixed_outputs.len() + 1 > MAX_SEIZURE_OUTPUTS {
        return Err(format!(
            "seizure has {} outputs, above the cap of {MAX_SEIZURE_OUTPUTS}",
            fixed_outputs.len() + 1
        ));
    }
    let mut fixed_total: u64 = 0;
    for (address, sats) in fixed_outputs {
        if *sats < MIN_SEIZURE_OUTPUT_SATS {
            return Err(format!(
                "seizure output of {sats} sats to {address} is below \
                 the {MIN_SEIZURE_OUTPUT_SATS}-sat dust floor"
            ));
        }
        fixed_total = fixed_total
            .checked_add(*sats)
            .ok_or("seizure fixed outputs overflow u64")?;
    }
    if fixed_total >= vault_value_sats {
        return Err(format!(
            "seizure fixed outputs total {fixed_total} sats, at or \
             above the full lock {vault_value_sats} sats; nothing \
             would remain for the residual or the fee"
        ));
    }
    let skeleton = |residual_value: u64, witness: Witness| {
        let mut output: Vec<TxOut> = fixed_outputs
            .iter()
            .map(|(address, sats)| TxOut {
                value: Amount::from_sat(*sats),
                script_pubkey: address.script_pubkey(),
            })
            .collect();
        output.push(TxOut {
            value: Amount::from_sat(residual_value),
            script_pubkey: residual_address.script_pubkey(),
        });
        Transaction {
            version: Version::TWO,
            lock_time: LockTime::ZERO,
            input: vec![TxIn {
                previous_output: OutPoint::new(*vault_txid, vault_vout),
                script_sig: ScriptBuf::new(),
                sequence: Sequence::MAX,
                witness,
            }],
            output,
        }
    };
    let placeholder = Witness::from_slice(&[&[0u8; 64]]);
    let vsize = skeleton(0, placeholder).vsize() as u64;
    let fee = vsize
        .checked_mul(fee_rate_sat_vb)
        .ok_or("fee overflows u64")?;
    let residual = vault_value_sats
        .checked_sub(fixed_total)
        .and_then(|rest| rest.checked_sub(fee))
        .ok_or_else(|| {
            format!(
                "seizure fixed outputs {fixed_total} sats plus fee {fee} \
                 sats exceed the full lock {vault_value_sats} sats"
            )
        })?;
    if residual < MIN_SEIZURE_OUTPUT_SATS {
        return Err(format!(
            "seizure residual would be {residual} sats, below the \
             {MIN_SEIZURE_OUTPUT_SATS}-sat dust floor; reduce a fixed \
             output or the fee rate"
        ));
    }
    Ok(skeleton(residual, Witness::default()))
}

/// BIP 341 key-spend sighash for the release transaction's input 0.
///
/// The vault prevout (value + P2TR scriptPubKey) is what the
/// sighash commits to; a different vault value, output value, or
/// destination address produces a different sighash, so a signature
/// made for one release cannot be replayed onto another.
pub fn release_sighash(
    tx: &Transaction,
    prev_script_pubkey: &ScriptBuf,
    prev_value_sats: u64,
) -> Result<[u8; 32], String> {
    let prevout = TxOut {
        value: Amount::from_sat(prev_value_sats),
        script_pubkey: prev_script_pubkey.clone(),
    };
    let mut cache = SighashCache::new(tx);
    let sighash = cache
        .taproot_key_spend_signature_hash(0, &Prevouts::All(&[prevout]), TapSighashType::Default)
        .map_err(|e| format!("key-spend sighash failed: {e}"))?;
    Ok(*sighash.as_byte_array())
}

/// Run a two-party MuSig2 signing session over a 32-byte message
/// (the release sighash) under a Taproot-tweaked context.
///
/// `secret_keys[i]` must be the secret key of the signer at index
/// `i` of the tweaked context — i.e. the keys in BIP 327 sorted
/// order. The crate rejects a mismatched key loudly
/// (`MismatchingSecretKey`) instead of producing a bad signature.
/// `nonce_seeds` must be fresh random 32-byte seeds per signing
/// session in production; reusing a seed across messages leaks the
/// signer's secret key. The tests pass fixed seeds, which is safe
/// only because the test keys never hold value.
pub fn sign_release(
    tweaked_ctx: &KeyAggContext,
    secret_keys: &[SecretKey; 2],
    nonce_seeds: &[[u8; 32]; 2],
    message: &[u8; 32],
) -> Result<Signature, String> {
    let mut first_rounds = Vec::with_capacity(2);
    for (i, sk) in secret_keys.iter().enumerate() {
        let round = FirstRound::new(
            tweaked_ctx.clone(),
            nonce_seeds[i],
            i,
            SecNonceSpices::new().with_seckey(*sk),
        )
        .map_err(|e| format!("signer {i} first round failed: {e}"))?;
        first_rounds.push(round);
    }
    // Exchange public nonces: each signer receives the other's.
    let nonce0 = first_rounds[0].our_public_nonce();
    let nonce1 = first_rounds[1].our_public_nonce();
    first_rounds[0]
        .receive_nonce(1, nonce1)
        .map_err(|e| format!("signer 0 receiving nonce failed: {e}"))?;
    first_rounds[1]
        .receive_nonce(0, nonce0)
        .map_err(|e| format!("signer 1 receiving nonce failed: {e}"))?;
    // Each signer produces its partial signature on the message.
    let mut second0 = first_rounds
        .remove(0)
        .finalize(secret_keys[0], message)
        .map_err(|e| format!("signer 0 partial signature failed: {e}"))?;
    let second1 = first_rounds
        .remove(0)
        .finalize(secret_keys[1], message)
        .map_err(|e| format!("signer 1 partial signature failed: {e}"))?;
    // Signer 0 aggregates: its own partial plus signer 1's.
    // `receive_signature` verifies the partial before accepting it.
    let partial1: PartialSignature = second1.our_signature();
    second0
        .receive_signature(1, partial1)
        .map_err(|e| format!("signer 1 partial signature rejected: {e}"))?;
    second0
        .finalize::<Signature>()
        .map_err(|e| format!("aggregating the release signature failed: {e}"))
}

/// Verify a release signature against a Taproot output key and a
/// 32-byte sighash, with the signer's own secp256k1 — independent
/// of the `musig2` crate that produced the signature.
pub fn verify_release_signature(
    output_key: &XOnlyPublicKey,
    sig: &Signature,
    sighash: &[u8; 32],
) -> Result<(), String> {
    let secp = Secp256k1::new();
    secp.verify_schnorr(sig, sighash, output_key)
        .map_err(|e| format!("release signature does not verify: {e}"))
}

/// Attach the MuSig2 aggregate signature as the release
/// transaction's witness. A key-path spend has exactly one witness
/// item: the 64-byte Schnorr signature.
pub fn attach_signature(tx: &mut Transaction, sig: &Signature) {
    tx.input[0].witness = Witness::from_slice(&[&sig.to_byte_array()[..]]);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::musig::aggregate_keys;
    use crate::taproot::{funding_address, taproot_output_key};
    use bitcoin::consensus::{deserialize, serialize};
    use bitcoin::Network;
    use std::str::FromStr;

    /// Two fixed test keys (secret exponents 1 and 2 — testnet-only
    /// vectors, never used with real value). Already in BIP 327
    /// sorted order: `0279be66…` < `02c6047f…`.
    fn test_secret_keys() -> [SecretKey; 2] {
        [1u8, 2u8].map(|b| {
            let mut bytes = [0u8; 32];
            bytes[31] = b;
            SecretKey::from_byte_array(bytes).expect("fixed test key")
        })
    }

    fn test_pubkeys() -> Vec<PublicKey> {
        let secp = Secp256k1::new();
        test_secret_keys()
            .iter()
            .map(|sk| PublicKey::from_secret_key(&secp, sk))
            .collect()
    }

    /// Fixed nonce seeds for the tests. Safe only because the test
    /// keys never hold value — production must use fresh randomness
    /// per signing session (see `sign_release`).
    const NONCE_SEEDS: [[u8; 32]; 2] = [[0xA0; 32], [0xB0; 32]];

    /// A demo-mint vault UTXO: the US$ 10 mSPY mint locks 37,895 sats.
    fn demo_vault() -> (Txid, u32, u64, ScriptBuf, XOnlyPublicKey) {
        let internal = aggregate_keys(&test_pubkeys()).expect("aggregation works");
        let address = funding_address(&internal, Network::Signet).expect("funding address works");
        (
            Txid::from_str(&"11".repeat(32)).expect("fixed test txid"),
            0,
            37_895,
            address.script_pubkey(),
            internal,
        )
    }

    /// A user address: the P2TR address of a third, unrelated key.
    fn user_address() -> Address {
        let secp = Secp256k1::new();
        let mut bytes = [0u8; 32];
        bytes[31] = 3;
        let sk = SecretKey::from_byte_array(bytes).expect("fixed test key");
        let pk = PublicKey::from_secret_key(&secp, &sk);
        let internal = aggregate_keys(std::slice::from_ref(&pk)).expect("aggregation works");
        funding_address(&internal, Network::Signet).expect("address works")
    }

    #[test]
    fn demo_release_tx_math() {
        let (txid, vout, value, _spk, _internal) = demo_vault();
        let user = user_address();
        let tx = build_release_tx(&txid, vout, value, &user, 10).expect("release tx builds");

        // Lock 37,895 sats minus the 10 bps redeem fee is 37,857;
        // the on-chain fee is 1,110 sats: the signed 1-in/1-out
        // P2TR key-path spend is 111 vB at 10 sat/vB. (The unsigned
        // transaction reports 94 vB — the witness is attached after
        // signing; the fee is measured on the signed shape, see the
        // vsize assertion in `release_signature_verifies_against_tweaked_key`.)
        assert_eq!(tx.output[0].value.to_sat(), 37_857 - 1_110);
        assert_eq!(tx.output[0].script_pubkey, user.script_pubkey());
        assert_eq!(tx.input[0].previous_output.txid, txid);
        assert_eq!(tx.input[0].previous_output.vout, vout);
        assert!(
            tx.input[0].script_sig.is_empty(),
            "Taproot has no script_sig"
        );
        assert_eq!(tx.input[0].sequence, Sequence::MAX);
        assert!(
            tx.input[0].witness.is_empty(),
            "witness is attached after signing"
        );
    }

    #[test]
    fn canonical_release_tx_math() {
        let (txid, _vout, _value, _spk, _internal) = demo_vault();
        let user = user_address();
        // Canonical US$ 10,000 mint: lock 37,894,737, release 37,856,842,
        // minus the 1,110-sat on-chain fee of the 111 vB signed spend.
        let tx = build_release_tx(&txid, 0, 37_894_737, &user, 10).expect("release tx builds");
        assert_eq!(tx.output[0].value.to_sat(), 37_856_842 - 1_110);
    }

    #[test]
    fn zero_fee_rate_releases_the_full_redeem_amount() {
        let (txid, vout, value, _spk, _internal) = demo_vault();
        let tx = build_release_tx(&txid, vout, value, &user_address(), 0).expect("builds");
        assert_eq!(tx.output[0].value.to_sat(), 37_857);
    }

    #[test]
    fn fee_consuming_the_release_is_rejected() {
        let (txid, vout, value, _spk, _internal) = demo_vault();
        // 100,000 sat/vB * 111 vB = 11,100,000 sats of fee on a 37,857-sat release.
        let err = build_release_tx(&txid, vout, value, &user_address(), 100_000)
            .expect_err("fee must be rejected");
        assert!(err.contains("consumes the whole release"), "{err}");
    }

    #[test]
    fn dust_payout_is_rejected_boundary_builds() {
        let (txid, vout, _value, _spk, _internal) = demo_vault();
        let user = user_address();
        // 111 vB at 1 sat/vB: a 441-sat lock pays exactly the
        // 330-sat floor; 440 pays dust and must refuse, for the
        // release and for the pre-signed refund alike.
        let tx = build_release_tx(&txid, vout, 441, &user, 1).expect("floor builds");
        assert_eq!(tx.output[0].value.to_sat(), MIN_SEIZURE_OUTPUT_SATS);
        for err in [
            build_release_tx(&txid, vout, 440, &user, 1).expect_err("dust release"),
            build_refund_tx(&txid, vout, 440, &user, 1, REFUND_LOCKTIME).expect_err("dust refund"),
        ] {
            assert!(err.contains("dust floor"), "{err}");
        }
    }

    #[test]
    fn tweaked_musig_aggregate_matches_taproot_output_key() {
        let pubkeys = test_pubkeys();
        let internal = aggregate_keys(&pubkeys).expect("aggregation works");
        let expected = taproot_output_key(&internal).expect("taproot tweak works");

        let ctx = tweaked_key_agg_ctx(&pubkeys).expect("tweaked context builds");
        let tweaked: PublicKey = ctx.aggregated_pubkey();
        let (xonly, _parity) = tweaked.x_only_public_key();
        assert_eq!(
            xonly, expected,
            "the MuSig2 tweaked aggregate must be the Taproot output key"
        );
    }

    #[test]
    fn release_signature_verifies_against_tweaked_key() {
        let (txid, vout, value, spk, internal) = demo_vault();
        let user = user_address();
        let mut tx = build_release_tx(&txid, vout, value, &user, 10).expect("release tx builds");
        let sighash = release_sighash(&tx, &spk, value).expect("sighash works");

        let pubkeys = test_pubkeys();
        let ctx = tweaked_key_agg_ctx(&pubkeys).expect("tweaked context builds");
        let sig = sign_release(&ctx, &test_secret_keys(), &NONCE_SEEDS, &sighash)
            .expect("MuSig2 signing works");

        // Verifies against the Taproot output key (the tweaked aggregate).
        let output_key = taproot_output_key(&internal).expect("taproot tweak works");
        verify_release_signature(&output_key, &sig, &sighash).expect("signature verifies");

        // Does NOT verify against the untweaked aggregate — the
        // TapTweak binds the signature to the vault output.
        assert!(
            verify_release_signature(&internal, &sig, &sighash).is_err(),
            "the signature must not verify against the untweaked aggregate"
        );

        // Attach: the witness is exactly the 64-byte signature, and
        // the transaction round-trips through serialization. The
        // signed 1-in/1-out P2TR key-path spend is 111 vB — the
        // shape the release fee was measured on.
        attach_signature(&mut tx, &sig);
        assert_eq!(tx.vsize(), 111, "signed key-path spend is 111 vB");
        assert_eq!(tx.input[0].witness.len(), 1);
        assert_eq!(tx.input[0].witness[0].len(), 64);
        assert_eq!(
            tx.input[0].witness[0].to_vec(),
            sig.to_byte_array().to_vec()
        );
        let bytes = serialize(&tx);
        let parsed: Transaction = deserialize(&bytes).expect("tx parses back");
        assert_eq!(parsed.compute_txid(), tx.compute_txid());
        assert_eq!(
            parsed.input[0].witness[0].to_vec(),
            sig.to_byte_array().to_vec()
        );
    }

    #[test]
    fn sighash_binds_output_value_and_address() {
        let (txid, vout, value, spk, _internal) = demo_vault();
        let user = user_address();
        let tx = build_release_tx(&txid, vout, value, &user, 10).expect("release tx builds");
        let sighash = release_sighash(&tx, &spk, value).expect("sighash works");

        let pubkeys = test_pubkeys();
        let ctx = tweaked_key_agg_ctx(&pubkeys).expect("tweaked context builds");
        let output_key = taproot_output_key(&_internal).expect("taproot tweak works");
        let sig = sign_release(&ctx, &test_secret_keys(), &NONCE_SEEDS, &sighash)
            .expect("MuSig2 signing works");

        // A different output value (one satoshi more) has a different
        // sighash, and the old signature does not verify against it.
        let mut tampered = tx.clone();
        tampered.output[0].value = Amount::from_sat(tampered.output[0].value.to_sat() + 1);
        let tampered_sighash = release_sighash(&tampered, &spk, value).expect("sighash works");
        assert_ne!(
            sighash, tampered_sighash,
            "sighash must commit to the output"
        );
        assert!(
            verify_release_signature(&output_key, &sig, &tampered_sighash).is_err(),
            "a signature for one release must not validate a tampered release"
        );
    }

    /// A fixed timestamp-form locktime for the refund tests
    /// (2030-01-01T00:00:00Z) — deterministic, never wall-clock.
    const REFUND_LOCKTIME: u32 = 1_893_456_000;

    #[test]
    fn demo_refund_tx_math_and_timelock_shape() {
        let (txid, vout, value, _spk, _internal) = demo_vault();
        let user = user_address();
        let tx = build_refund_tx(&txid, vout, value, &user, 10, REFUND_LOCKTIME)
            .expect("refund tx builds");
        // Full lock back, no redeem fee: 37,895 - 1,110 on-chain
        // fee (same 111 vB signed shape as the release).
        assert_eq!(tx.output[0].value.to_sat(), 37_895 - 1_110);
        assert_eq!(tx.output[0].script_pubkey, user.script_pubkey());
        assert_eq!(tx.lock_time, LockTime::from_consensus(REFUND_LOCKTIME));
        // Sequence must not be MAX or BIP 65 ignores the locktime.
        assert_eq!(tx.input[0].sequence, REFUND_SEQUENCE);
        assert_ne!(tx.input[0].sequence, Sequence::MAX);
        assert!(tx.input[0].witness.is_empty());
    }

    #[test]
    fn refund_refuses_height_form_and_zero_locktime() {
        let (txid, vout, value, _spk, _internal) = demo_vault();
        for bad in [0, 334_758, MIN_TIMESTAMP_LOCKTIME - 1] {
            let err = build_refund_tx(&txid, vout, value, &user_address(), 10, bad)
                .expect_err("non-timestamp locktime must be refused");
            assert!(err.contains("not a Unix timestamp"), "{err}");
        }
    }

    #[test]
    fn refund_fee_consuming_the_lock_is_rejected() {
        let (txid, vout, value, _spk, _internal) = demo_vault();
        let err = build_refund_tx(
            &txid,
            vout,
            value,
            &user_address(),
            100_000,
            REFUND_LOCKTIME,
        )
        .expect_err("fee must be rejected");
        assert!(err.contains("consumes the whole refund"), "{err}");
    }

    #[test]
    fn refund_signature_verifies_and_locktime_is_bound() {
        let (txid, vout, value, spk, internal) = demo_vault();
        let mut tx = build_refund_tx(&txid, vout, value, &user_address(), 10, REFUND_LOCKTIME)
            .expect("refund tx builds");
        let sighash = release_sighash(&tx, &spk, value).expect("sighash works");
        let pubkeys = test_pubkeys();
        let ctx = tweaked_key_agg_ctx(&pubkeys).expect("tweaked context builds");
        let sig = sign_release(&ctx, &test_secret_keys(), &NONCE_SEEDS, &sighash)
            .expect("MuSig2 signing works");
        let output_key = taproot_output_key(&internal).expect("taproot tweak works");
        verify_release_signature(&output_key, &sig, &sighash).expect("signature verifies");
        attach_signature(&mut tx, &sig);
        assert_eq!(tx.vsize(), 111, "signed refund is the release shape");

        // Moving the locktime earlier (the operator/user trying to
        // make the refund spendable sooner than agreed) changes
        // the sighash and the pre-signed signature no longer
        // verifies — the timelock cannot be edited after signing.
        let mut tampered = tx.clone();
        tampered.lock_time = LockTime::from_consensus(REFUND_LOCKTIME - 86_400);
        let tampered_sighash = release_sighash(&tampered, &spk, value).expect("sighash works");
        assert_ne!(sighash, tampered_sighash);
        assert!(
            verify_release_signature(&output_key, &sig, &tampered_sighash).is_err(),
            "a refund signature must not validate an earlier locktime"
        );
    }

    #[test]
    fn demo_seizure_tx_math_and_shape() {
        let (txid, vout, value, _spk, _internal) = demo_vault();
        let fund = user_address();
        let residual = user_address();
        // One fixed P2TR output (5,000) + P2TR residual: signed
        // shape is 111 + 43 = 154 vB, fee 1,540 at 10 sat/vB.
        // No redeem fee: outputs + fee = the full 37,895 lock.
        let tx = build_seizure_tx(&txid, vout, value, &[(fund.clone(), 5_000)], &residual, 10)
            .expect("seizure tx builds");
        assert_eq!(tx.output.len(), 2);
        assert_eq!(tx.output[0].value.to_sat(), 5_000);
        assert_eq!(tx.output[0].script_pubkey, fund.script_pubkey());
        assert_eq!(tx.output[1].value.to_sat(), 37_895 - 5_000 - 1_540);
        assert_eq!(tx.lock_time, LockTime::ZERO);
        assert_eq!(tx.input[0].sequence, Sequence::MAX);
        assert!(tx.input[0].witness.is_empty());
        let total: u64 = tx.output.iter().map(|o| o.value.to_sat()).sum();
        assert_eq!(total + 1_540, value);
    }

    #[test]
    fn seizure_refuses_dust_overcommit_and_too_many_outputs() {
        let (txid, vout, value, _spk, _internal) = demo_vault();
        let addr = user_address();
        // Dust fixed output.
        let err = build_seizure_tx(&txid, vout, value, &[(addr.clone(), 329)], &addr, 10)
            .expect_err("dust must be refused");
        assert!(err.contains("dust floor"), "{err}");
        // Fixed outputs at/above the lock.
        let err = build_seizure_tx(&txid, vout, value, &[(addr.clone(), value)], &addr, 10)
            .expect_err("overcommit must be refused");
        assert!(err.contains("at or above the full lock"), "{err}");
        // Fixed + fee leaves a dust residual.
        let err = build_seizure_tx(
            &txid,
            vout,
            value,
            &[(addr.clone(), value - 1_700)],
            &addr,
            10,
        )
        .expect_err("dust residual must be refused");
        assert!(err.contains("dust floor"), "{err}");
        // More than MAX_SEIZURE_OUTPUTS outputs in total.
        let many: Vec<(Address, u64)> = (0..MAX_SEIZURE_OUTPUTS)
            .map(|_| (addr.clone(), 1_000))
            .collect();
        let err = build_seizure_tx(&txid, vout, value, &many, &addr, 10)
            .expect_err("too many outputs must be refused");
        assert!(err.contains("above the cap"), "{err}");
    }

    #[test]
    fn seizure_signature_verifies_and_binds_every_output() {
        let (txid, vout, value, spk, internal) = demo_vault();
        let addr = user_address();
        let mut tx = build_seizure_tx(&txid, vout, value, &[(addr.clone(), 5_000)], &addr, 10)
            .expect("seizure tx builds");
        let sighash = release_sighash(&tx, &spk, value).expect("sighash works");
        let pubkeys = test_pubkeys();
        let ctx = tweaked_key_agg_ctx(&pubkeys).expect("tweaked context builds");
        let sig = sign_release(&ctx, &test_secret_keys(), &NONCE_SEEDS, &sighash)
            .expect("MuSig2 signing works");
        let output_key = taproot_output_key(&internal).expect("taproot tweak works");
        verify_release_signature(&output_key, &sig, &sighash).expect("signature verifies");
        attach_signature(&mut tx, &sig);
        assert_eq!(tx.vsize(), 154, "two P2TR outputs: 111 + 43 vB");

        // Shifting one satoshi from the residual to the fixed
        // output (rewriting the split after co-signing) changes
        // the sighash and the signature no longer verifies.
        let mut tampered = tx.clone();
        tampered.output[0].value = Amount::from_sat(5_001);
        tampered.output[1].value = Amount::from_sat(tampered.output[1].value.to_sat() - 1);
        let tampered_sighash = release_sighash(&tampered, &spk, value).expect("sighash works");
        assert_ne!(sighash, tampered_sighash);
        assert!(
            verify_release_signature(&output_key, &sig, &tampered_sighash).is_err(),
            "a seizure signature must not validate a rewritten split"
        );
    }
}
