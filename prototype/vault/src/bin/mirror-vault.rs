//! Operator CLI for the Phase 1 vault (PHASE1_PLAN.md WP4/WP5).
//!
//! Until 2026-12-11 the vault library could derive the funding
//! address and sign the release, but no command exposed either:
//! even with faucet coins an operator could not run WP5 without
//! writing Rust. This binary is that missing operator surface.
//! It never broadcasts and never touches mainnet; the ledger's
//! `lock-broadcast` / `release-broadcast` remain the only senders,
//! and they re-validate everything locally before POSTing.
//!
//! Secrets travel on stdin, one hex value per line, never argv
//! (same protocol as `mirror-mldsa`, so they stay out of `ps`):
//!
//!   mirror-vault pubkey
//!     stdin:  secret_key_hex (32 bytes)
//!     stdout: compressed_pubkey_hex, xonly_pubkey_hex,
//!             signet_p2wpkh_address (the funding address: send
//!             faucet coins here, spend them with lock-sign)
//!   mirror-vault lock-sign <utxo_txid> <vout> <utxo_sats>
//!                          <vault_signet_address> <lock_sats>
//!                          <fee_rate_sat_vb>
//!     stdin:  funding_secret_key_hex (owns the P2WPKH UTXO)
//!     stdout: raw_tx_hex, txid, change_sats, onchain_fee_sats
//!             (1-input funding tx: exactly one vault output of
//!             lock_sats, change back to the funding address;
//!             BIP 143 ECDSA, self-verified before emitting.
//!             The shared node is unsynced and knows no UTXOs,
//!             so the operator names the UTXO explicitly --
//!             read it from the public Signet API.)
//!   mirror-vault address
//!     stdin:  user_pubkey_hex, hp_pubkey_hex (33-byte compressed)
//!     stdout: aggregate_xonly_hex, taproot_output_key_hex,
//!             signet_p2tr_address, signet_p2wsh_address
//!   mirror-vault mint-sign <vault_id_hex> <asset> <value_cents>
//!                          <required_lock_sats>
//!     stdin:  owner_secret_key_hex
//!     stdout: schnorr_signature_hex
//!             (signs SHA-256 of the ledger's canonical mint
//!             message, byte-identical to `ledger.mint_message`;
//!             the ML-DSA-65 half signs `mldsa.py mint-digest`)
//!   mirror-vault burn-sign <vault_id_hex> <asset> <value_cents>
//!                          <locked_sats>
//!     stdin:  owner_secret_key_hex
//!     stdout: schnorr_signature_hex, release_sats
//!             (signs SHA-256 of the ledger's canonical burn
//!             message, byte-identical to `ledger.burn_message`)
//!   mirror-vault release-sign <lock_txid> <vout> <locked_sats>
//!                             <user_signet_address> <fee_rate_sat_vb>
//!     stdin:  user_secret_key_hex, hp_secret_key_hex
//!     stdout: raw_tx_hex, txid, paid_sats, onchain_fee_sats
//!   mirror-vault p2wsh-release-sign <lock_txid> <vout>
//!                             <locked_sats> <user_signet_address>
//!                             <fee_rate_sat_vb>
//!     stdin:  user_secret_key_hex, hp_secret_key_hex
//!     stdout: raw_tx_hex, txid, paid_sats, onchain_fee_sats
//!             (WP2b backing-gap variant: the same release math
//!             as release-sign, but spending the P2WSH 2-of-2
//!             ECDSA multisig vault -- SegWit v0 has no Schnorr,
//!             so each party signs the BIP 143 sighash with
//!             ECDSA and the witness is [dummy, sig, sig,
//!             script], signatures in BIP 67 key order
//!             regardless of stdin order. Self-verified before
//!             emitting, like release-sign.)
//!   mirror-vault clawback-presign <lock_txid> <vout>
//!                             <locked_sats> <delay_blocks>
//!                             <recovery_signet_address>
//!                             <destination_signet_address>
//!                             <fee_rate_sat_vb>
//!     stdin:  user_secret_key_hex, hp_secret_key_hex,
//!             recovery_secret_key_hex
//!     stdout: staging_signet_address,
//!             trigger_raw_tx_hex, trigger_txid, staging_sats,
//!             trigger_fee_sats, clawback_raw_tx_hex,
//!             clawback_txid, clawback_paid_sats,
//!             clawback_fee_sats, final_raw_tx_hex, final_txid,
//!             final_paid_sats, final_fee_sats,
//!             clawback_anchor_sats, clawback_anchor_script_hex
//!             (WP2c delay-plus-clawback: pre-signs the whole
//!             trigger/clawback/final chain at vault creation,
//!             before the lock broadcasts -- the lock txid is
//!             already known then. The trigger spends the WP2b
//!             P2WSH 2-of-2 vault into the staging output; the
//!             clawback sweeps staging to the recovery address
//!             immediately under the recovery key alone and
//!             carries a CPFP anchor output (vout 1, 1-of-3 over
//!             the vault and recovery keys) so any holder can
//!             fee-bump it if it sticks while the delay runs
//!             out; clawback_fee_sats excludes the anchor, which
//!             returns to whoever bumps. The
//!             final pays the destination only after
//!             delay_blocks (BIP 68). All three signatures are
//!             self-verified from the finished witness bytes
//!             before emitting. The recovery key must differ
//!             from both vault keys -- a recovery key that is
//!             also a vault key collapses the two paths into
//!             one holder.)
//!   mirror-vault refund-sign <lock_txid> <vout> <locked_sats>
//!                            <user_signet_address> <fee_rate_sat_vb>
//!                            <locktime_unix>
//!     stdin:  user_secret_key_hex, hp_secret_key_hex
//!     stdout: raw_tx_hex, txid, paid_sats, onchain_fee_sats,
//!             locktime_unix
//!             (timelocked refund of the FULL lock, no redeem fee,
//!             pre-signed BEFORE the lock tx is broadcast — the
//!             lock txid is already known then. Locktime must be
//!             a Unix timestamp at least MIN_REFUND_DELAY_SECS
//!             ahead; the user stores the signed raw tx and can
//!             broadcast it alone after the locktime if the
//!             cooperative release never happens.)
//!   mirror-vault seizure-sign <lock_txid> <vout> <locked_sats>
//!                             <fee_rate_sat_vb> <residual_signet_address>
//!                             [<address>:<sats> ...]
//!     stdin:  user_secret_key_hex, hp_secret_key_hex
//!     stdout: raw_tx_hex, txid, seized_sats, onchain_fee_sats,
//!             residual_sats
//!             (cooperative disposition of a LIQUIDATED/DEFAULTED
//!             vault's lock: fixed outputs paid exactly, residual
//!             last, full lock minus only the miner fee. Needs
//!             BOTH keys -- a liquidated user who refuses cannot
//!             be seized against this way; that non-cooperative
//!             path is the DLC CET machinery, not this command.
//!             Paying the vault address itself is refused.)
//!
//! Nonce seeds and BIP 340 aux randomness are fresh bytes from
//! /dev/urandom per invocation — reusing a MuSig2 nonce seed
//! across messages leaks the secret key, so there is deliberately
//! no flag to supply one. Phase 1 test keys hold no value; never
//! feed this binary a key that does. A mainnet user address is
//! refused, not converted.

use std::io::Read;
use std::process::ExitCode;
use std::str::FromStr;

use bitcoin::address::{Address, NetworkUnchecked};
use bitcoin::blockdata::locktime::absolute::LockTime;
use bitcoin::blockdata::transaction::Version;
use bitcoin::consensus::serialize;
use bitcoin::hashes::Hash;
use bitcoin::key::CompressedPublicKey;
use bitcoin::sighash::{EcdsaSighashType, SighashCache};
use bitcoin::{
    Amount, Network, OutPoint, ScriptBuf, Sequence, Transaction, TxIn, TxOut, Txid, Witness,
};
use mirror_vault::clawback::{
    presign_clawback_vault, staging_address, ANCHOR_SATS, MAX_DELAY_BLOCKS, MIN_DELAY_BLOCKS,
};
use mirror_vault::musig::aggregate_keys;
use mirror_vault::p2wsh::{
    attach_p2wsh_signatures, build_p2wsh_release_tx, p2wsh_address, p2wsh_sighash, script_hash,
    sign_p2wsh, verify_p2wsh_signature, witness_script,
};
use mirror_vault::release::{
    attach_signature, build_refund_tx, build_release_tx, build_seizure_tx, release_sighash,
    sign_release, tweaked_key_agg_ctx, verify_release_signature, MIN_REFUND_DELAY_SECS,
};
use mirror_vault::taproot::{funding_address, taproot_output_key};
use mirror_vault::terms::{release_sats, MAX_VAULT_LOCK_SATS, MIN_VAULT_LOCK_SATS, REDEEM_FEE_BPS};
use secp256k1::ecdsa::Signature as EcdsaSignature;
use secp256k1::{Keypair, PublicKey, Secp256k1, SecretKey};
use sha2::{Digest, Sha256};

/// Hard cap on stdin: the largest legitimate input is two
/// 66-byte hex lines, so 4 KiB is generous headroom. Without a
/// cap, `read_to_string` buffered whatever was piped in --
/// a wrong file or a runaway producer could exhaust memory
/// before any check ran, and a read error (including invalid
/// UTF-8) was silently discarded, surfacing later as the
/// misleading "needs the secret key hex on stdin".
const MAX_STDIN_BYTES: u64 = 4 * 1024;

fn stdin_lines() -> Result<Vec<String>, String> {
    let mut bytes = Vec::new();
    std::io::stdin()
        .take(MAX_STDIN_BYTES + 1)
        .read_to_end(&mut bytes)
        .map_err(|e| format!("reading stdin failed: {e}"))?;
    if bytes.len() as u64 > MAX_STDIN_BYTES {
        return Err(format!(
            "stdin exceeds {MAX_STDIN_BYTES} bytes; refusing \
             (expected at most two hex lines)"
        ));
    }
    let buf =
        String::from_utf8(bytes).map_err(|_| "stdin is not valid UTF-8 hex lines".to_string())?;
    Ok(buf.lines().map(|l| l.trim().to_string()).collect())
}

fn fresh_random_32() -> Result<[u8; 32], String> {
    let mut bytes = [0u8; 32];
    std::fs::File::open("/dev/urandom")
        .and_then(|mut f| f.read_exact(&mut bytes))
        .map_err(|e| format!("reading /dev/urandom failed: {e}"))?;
    Ok(bytes)
}

fn parse_secret(hex_str: &str) -> Result<SecretKey, String> {
    let bytes: [u8; 32] = hex::decode(hex_str)
        .map_err(|_| "secret key is not hex".to_string())?
        .try_into()
        .map_err(|_| "secret key must be 32 bytes hex".to_string())?;
    SecretKey::from_byte_array(bytes).map_err(|e| format!("invalid secret key: {e}"))
}

fn parse_pubkey(hex_str: &str) -> Result<PublicKey, String> {
    let bytes = hex::decode(hex_str).map_err(|_| "public key is not hex".to_string())?;
    if bytes.len() != 33 {
        return Err(format!(
            "public key must be 33-byte compressed, got {} bytes",
            bytes.len()
        ));
    }
    PublicKey::from_slice(&bytes).map_err(|e| format!("invalid public key: {e}"))
}

/// One canonical decimal spelling for a CLI integer, the same
/// rule the Python CLIs apply (`ledger._canonical_int`,
/// `mldsa._canonical_cli_int`). This binary was the one entry
/// point still calling `.parse()` directly, and Rust's integer
/// parse accepts a leading `+` and leading zeros: `mint-sign
/// <id> mSPY +1000 037895` and `burn-sign <id> mSPY 01000
/// 37895` both signed silently (reproduced 2026-12-14), so the
/// amount a reviewer reads in the transcript could be spelled
/// differently from the value actually signed -- in the one
/// binary whose whole job is signing amounts. ASCII digits
/// only, no sign, no leading zeros (`0` itself stays legal:
/// vout 0 is ordinary).
fn parse_canonical_uint<T: FromStr>(text: &str, what: &str) -> Result<T, String> {
    if text.is_empty()
        || !text.bytes().all(|b| b.is_ascii_digit())
        || (text.len() > 1 && text.starts_with('0'))
    {
        return Err(format!(
            "{what} must be a canonical decimal integer \
             (ASCII digits, no leading zeros or '+' sign)"
        ));
    }
    text.parse().map_err(|_| format!("{what} is out of range"))
}

/// One canonical spelling for the vault id mint-sign/burn-sign
/// sign. Unlike a txid or an address -- whose spelling
/// canonicalises to the same bytes/script either way -- the
/// vault id enters the signed message as text
/// (`satoshi-mirror/mint/v1|<vault_id>|...`), and the ledger
/// rebuilds that message from the lowercase id it derived.
/// `hex::decode` accepts uppercase, so an uppercase or
/// mixed-case id signed silently over a different message
/// than the ledger verifies (reproduced 2026-12-14): a valid
/// signature the books must refuse, indistinguishable in the
/// transcript from the real authorisation. Lowercase hex
/// only, the spelling `derive_vault_id` emits.
fn require_canonical_vault_id(text: &str) -> Result<(), String> {
    if text.len() != 64
        || !text
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err("vault_id must be 32 bytes lowercase hex (canonical \
             spelling; the signed message binds the spelling, \
             and the ledger verifies the lowercase id)"
            .into());
    }
    Ok(())
}

fn require_signet_address(text: &str, what: &str) -> Result<(), String> {
    Address::<NetworkUnchecked>::from_str(text)
        .map_err(|e| format!("invalid {what} address: {e}"))?
        .require_network(Network::Signet)
        .map_err(|e| format!("{what} address is not a Signet address: {e}"))?;
    Ok(())
}

/// Judge every argv value that can be judged without the
/// secret before stdin is read, like mode/arity already are:
/// integer spelling/range, the vault id, and -- until
/// 2026-12-14 judged only inside the branches, after
/// `stdin_lines()` had already consumed the secret channel --
/// the Phase 1 asset, both txids, every Signet address
/// (vault/user/residual/fixed-output), lock-sign's positive
/// lock/fee and dust floor, and the refund locktime window.
/// A mistyped asset, a mainnet address or a past locktime
/// blocked on stdin and ate a piped secret before refusing
/// (all reproduced). The branches re-judge as second judge;
/// this gate only moves the same refusals ahead of the read.
fn require_argv_values(args: &[String]) -> Result<(), String> {
    let mode = args.first().map(String::as_str).unwrap_or("");
    let uints: &[(usize, &str, bool)] = match mode {
        "lock-sign" => &[
            (2, "vout", true),
            (3, "utxo_sats", false),
            (5, "lock_sats", false),
            (6, "fee_rate_sat_vb", false),
        ],
        "mint-sign" => &[(3, "value_cents", false), (4, "required_lock_sats", false)],
        "burn-sign" => &[(3, "value_cents", false), (4, "locked_sats", false)],
        "release-sign" | "p2wsh-release-sign" => &[
            (2, "vout", true),
            (3, "locked_sats", false),
            (5, "fee_rate_sat_vb", false),
        ],
        "refund-sign" => &[
            (2, "vout", true),
            (3, "locked_sats", false),
            (5, "fee_rate_sat_vb", false),
            (6, "locktime_unix", true),
        ],
        "seizure-sign" => &[
            (2, "vout", true),
            (3, "locked_sats", false),
            (4, "fee_rate_sat_vb", false),
        ],
        "clawback-presign" => &[
            (2, "vout", true),
            (3, "locked_sats", false),
            (4, "delay_blocks", true),
            (7, "fee_rate_sat_vb", false),
        ],
        _ => &[],
    };
    for (index, what, is_u32) in uints {
        // Range is judged here too, so an overflowing spelling
        // refuses before the secret channel, not after it.
        if *is_u32 {
            parse_canonical_uint::<u32>(&args[*index], what)?;
        } else {
            parse_canonical_uint::<u64>(&args[*index], what)?;
        }
    }
    if mode == "mint-sign" || mode == "burn-sign" {
        require_canonical_vault_id(&args[1])?;
        if args[2] != "mSPY" && args[2] != "mAAPL" {
            return Err(format!("Phase 1 assets are mSPY/mAAPL, got {}", args[2]));
        }
    }
    if mode == "lock-sign" {
        Txid::from_str(&args[1]).map_err(|e| format!("invalid UTXO txid: {e}"))?;
        require_signet_address(&args[4], "vault")?;
        let lock_sats: u64 = parse_canonical_uint(&args[5], "lock_sats")?;
        let fee_rate: u64 = parse_canonical_uint(&args[6], "fee_rate_sat_vb")?;
        if lock_sats == 0 || fee_rate == 0 {
            return Err("lock_sats and fee_rate_sat_vb must be positive".into());
        }
        if lock_sats < MIN_VAULT_LOCK_SATS {
            return Err(format!(
                "lock_sats {lock_sats} is below the {MIN_VAULT_LOCK_SATS}-sat P2TR/P2WSH dust floor; the funding output would be non-standard to relay"
            ));
        }
    }
    if matches!(
        mode,
        "release-sign" | "p2wsh-release-sign" | "refund-sign" | "seizure-sign"
    ) {
        Txid::from_str(&args[1]).map_err(|e| format!("invalid lock txid: {e}"))?;
        if mode == "seizure-sign" {
            require_signet_address(&args[5], "residual")?;
        } else {
            require_signet_address(&args[4], "user")?;
        }
    }
    if mode == "clawback-presign" {
        Txid::from_str(&args[1]).map_err(|e| format!("invalid lock txid: {e}"))?;
        require_signet_address(&args[5], "recovery")?;
        require_signet_address(&args[6], "destination")?;
        let delay: u32 = parse_canonical_uint(&args[4], "delay_blocks")?;
        if !(MIN_DELAY_BLOCKS..=MAX_DELAY_BLOCKS).contains(&delay) {
            return Err(format!(
                "delay_blocks {delay} is outside {MIN_DELAY_BLOCKS}..={MAX_DELAY_BLOCKS} \
                 (hours minimum against a minutes-scale key derivation; BIP 68 block cap)"
            ));
        }
    }
    if mode == "refund-sign" {
        let parsed: u32 = parse_canonical_uint(&args[6], "locktime_unix")?;
        let now = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map_err(|e| format!("system clock before epoch: {e}"))?
            .as_secs();
        if (parsed as u64) < now + MIN_REFUND_DELAY_SECS {
            return Err(format!(
                "refund locktime {parsed} is less than {MIN_REFUND_DELAY_SECS}s \
                 ahead of now ({now}); the refund must leave a real \
                 window for the cooperative release first"
            ));
        }
    }
    if mode == "seizure-sign" {
        for spec in &args[6..] {
            let (addr_text, sats_text) = spec
                .rsplit_once(':')
                .ok_or_else(|| format!("fixed output {spec:?} is not <address>:<sats>"))?;
            parse_canonical_uint::<u64>(sats_text, &format!("fixed output {spec:?} sats"))?;
            require_signet_address(addr_text, "fixed output")?;
        }
    }
    require_amount_domains(args)
}

/// Judge the amount domains the ledger itself books, before
/// stdin. Spelling and shape were judged first, but the values
/// were not: `mint-sign <id> mSPY 0 0` and a required lock above
/// MAX_MONEY signed silently (both reproduced 2026-12-14), as
/// did `burn-sign ... 0`, a zero-fee release (a pre-signed
/// refund at 0 sat/vB would never relay -- discovered exactly
/// when the unilateral exit is needed), a release of more sats
/// than will ever exist, and a spend of the coinbase sentinel
/// vout 0xffffffff, which is never a real output. Every one of
/// those signatures authorises a vault the books must refuse,
/// indistinguishable in the transcript from the real
/// authorisation. Domains mirror `ledger.py` propose/lock:
/// minted value positive cents, every lock between the dust
/// floor and MAX_MONEY, fee rate positive, vout a real index.
fn require_amount_domains(args: &[String]) -> Result<(), String> {
    let mode = args.first().map(String::as_str).unwrap_or("");
    let uint = |index: usize, what: &str| parse_canonical_uint::<u64>(&args[index], what);
    let require_lock_domain = |sats: u64, what: &str| -> Result<(), String> {
        if sats < MIN_VAULT_LOCK_SATS {
            return Err(format!(
                "{what} {sats} is below the {MIN_VAULT_LOCK_SATS}-sat P2TR/P2WSH dust floor; no vault lock lives there"
            ));
        }
        if sats > MAX_VAULT_LOCK_SATS {
            return Err(format!(
                "{what} {sats} exceeds Bitcoin's MAX_MONEY ({MAX_VAULT_LOCK_SATS} sats, 21M BTC); no output can ever fund it"
            ));
        }
        Ok(())
    };
    let require_real_vout = |index: usize| -> Result<(), String> {
        if parse_canonical_uint::<u32>(&args[index], "vout")? == u32::MAX {
            return Err("vout 4294967295 is the coinbase sentinel, never a real output".into());
        }
        Ok(())
    };
    match mode {
        "mint-sign" | "burn-sign" => {
            if uint(3, "value_cents")? == 0 {
                return Err(
                    "value_cents must be positive; a zero-value mint/burn authorises nothing the ledger can book"
                        .into(),
                );
            }
            let what = if mode == "mint-sign" {
                "required_lock_sats"
            } else {
                "locked_sats"
            };
            require_lock_domain(uint(4, what)?, what)?;
        }
        "lock-sign" => {
            require_real_vout(2)?;
            let utxo_sats = uint(3, "utxo_sats")?;
            if utxo_sats == 0 || utxo_sats > MAX_VAULT_LOCK_SATS {
                return Err(format!(
                    "utxo_sats {utxo_sats} is outside 1..={MAX_VAULT_LOCK_SATS} (MAX_MONEY); no UTXO holds that"
                ));
            }
            require_lock_domain(uint(5, "lock_sats")?, "lock_sats")?;
        }
        "release-sign" | "p2wsh-release-sign" | "refund-sign" | "seizure-sign"
        | "clawback-presign" => {
            require_real_vout(2)?;
            let locked_sats = uint(3, "locked_sats")?;
            require_lock_domain(locked_sats, "locked_sats")?;
            let fee_index = match mode {
                "seizure-sign" => 4,
                "clawback-presign" => 7,
                _ => 5,
            };
            if uint(fee_index, "fee_rate_sat_vb")? == 0 {
                return Err(
                    "fee_rate_sat_vb must be positive; a zero-fee vault spend is non-standard to relay"
                        .into(),
                );
            }
            if mode == "seizure-sign" {
                // The builder's own caps, judged before the
                // secret channel instead of after it.
                if args.len() - 6 + 1 > 8 {
                    return Err(format!(
                        "seizure has {} outputs, above the cap of 8",
                        args.len() - 6 + 1
                    ));
                }
                let mut fixed_total: u64 = 0;
                for spec in &args[6..] {
                    let (_, sats_text) = spec.rsplit_once(':').unwrap_or(("", ""));
                    let sats = parse_canonical_uint::<u64>(
                        sats_text,
                        &format!("fixed output {spec:?} sats"),
                    )?;
                    require_lock_domain(sats, "fixed output sats")?;
                    fixed_total = fixed_total
                        .checked_add(sats)
                        .ok_or("seizure fixed outputs overflow u64")?;
                }
                if fixed_total >= locked_sats {
                    return Err(format!(
                        "seizure fixed outputs total {fixed_total} sats, at or above the full lock {locked_sats} sats; nothing would remain for the residual or the fee"
                    ));
                }
            }
        }
        _ => {}
    }
    Ok(())
}

/// Exactly one hex line. The single-secret modes used to take
/// `lines.first()` and ignore the rest, so piping the two-secret
/// file into mint-sign silently signed with the first key
/// instead of refusing the wrong input shape.
fn one_line<'a>(lines: &'a [String], what: &str) -> Result<&'a str, String> {
    if lines.len() != 1 {
        return Err(format!("{what} needs exactly 1 hex line on stdin"));
    }
    Ok(&lines[0])
}

fn two_lines<'a>(lines: &'a [String], what: &str) -> Result<(&'a str, &'a str), String> {
    if lines.len() != 2 {
        return Err(format!("{what} needs exactly 2 hex lines on stdin"));
    }
    Ok((&lines[0], &lines[1]))
}

fn three_lines<'a>(lines: &'a [String], what: &str) -> Result<(&'a str, &'a str, &'a str), String> {
    if lines.len() != 3 {
        return Err(format!("{what} needs exactly 3 hex lines on stdin"));
    }
    Ok((&lines[0], &lines[1], &lines[2]))
}

/// Signet P2WPKH address for a key: where faucet coins land and
/// where lock-sign sends change. The bitcoin crate pins secp256k1
/// 0.29 while this binary signs with 0.31, so the boundary goes
/// through the 33-byte compressed serialization (same bytes).
fn funding_address_of(pk: &PublicKey) -> Result<Address, String> {
    let compressed = CompressedPublicKey::from_slice(&pk.serialize())
        .map_err(|e| format!("compressed pubkey conversion failed: {e}"))?;
    Ok(Address::p2wpkh(&compressed, Network::Signet))
}

/// Judge mode and arity before reading stdin. Until
/// 2026-12-14 `run` read the secret channel first and judged
/// argv only inside each branch, so a refused invocation --
/// `--help`, a mistyped mode, a short `lock-sign` -- blocked
/// on stdin (reproduced: all three hung until the pipe
/// closed) and, with a secret piped in, consumed it before
/// refusing. The per-branch checks stay as the second judge;
/// this gate only moves the same refusals ahead of the read.
fn require_argv_shape(args: &[String]) -> Result<(), String> {
    let mode = args.first().map(String::as_str).unwrap_or("");
    let arity_ok = match mode {
        "pubkey" | "address" => args.len() == 1,
        "lock-sign" | "refund-sign" => args.len() == 7,
        "mint-sign" | "burn-sign" => args.len() == 5,
        "release-sign" | "p2wsh-release-sign" => args.len() == 6,
        "clawback-presign" => args.len() == 8,
        "seizure-sign" => args.len() >= 6,
        _ => {
            return Err(
                "usage: mirror-vault pubkey|address|lock-sign|mint-sign|burn-sign|release-sign|p2wsh-release-sign|clawback-presign|refund-sign|seizure-sign \
                 (secrets as hex lines on stdin; see module docs)"
                    .into(),
            )
        }
    };
    if arity_ok {
        return require_argv_values(args);
    }
    Err(match mode {
        "pubkey" => "usage: mirror-vault pubkey (secret key hex on stdin)".into(),
        "address" => "usage: mirror-vault address (two pubkey hex lines on stdin)".into(),
        "lock-sign" => "usage: mirror-vault lock-sign <utxo_txid> <vout> \
             <utxo_sats> <vault_signet_address> <lock_sats> \
             <fee_rate_sat_vb> (funding secret key hex on stdin)"
            .into(),
        "mint-sign" | "burn-sign" => format!(
            "usage: mirror-vault {mode} <vault_id_hex> <asset> \
             <value_cents> <{}> (secret key hex on stdin)",
            if mode == "mint-sign" {
                "required_lock_sats"
            } else {
                "locked_sats"
            }
        ),
        "clawback-presign" => "usage: mirror-vault clawback-presign <lock_txid> <vout> \
             <locked_sats> <delay_blocks> <recovery_signet_address> \
             <destination_signet_address> <fee_rate_sat_vb> \
             (user, HP and recovery secret key hex on stdin)"
            .into(),
        _ => format!(
            "usage: mirror-vault {mode} <lock_txid> <vout> \
             <locked_sats> {} \
             (user and HP secret key hex on stdin)",
            if mode == "seizure-sign" {
                "<fee_rate_sat_vb> <residual_signet_address> \
                 [<address>:<sats> ...]"
            } else if mode == "refund-sign" {
                "<user_signet_address> <fee_rate_sat_vb> <locktime_unix>"
            } else {
                "<user_signet_address> <fee_rate_sat_vb>"
            }
        ),
    })
}

fn run() -> Result<Vec<String>, String> {
    // args_os, not args: the latter panics on a non-Unicode
    // argument, and a crash is not a refusal.
    let args: Vec<String> = std::env::args_os()
        .skip(1)
        .map(|a| {
            a.into_string()
                .map_err(|_| "arguments must be valid UTF-8".to_string())
        })
        .collect::<Result<_, _>>()?;
    let mode = args.first().map(String::as_str).unwrap_or("");
    require_argv_shape(&args)?;
    let lines = stdin_lines()?;
    let secp = Secp256k1::new();
    match mode {
        "pubkey" => {
            if args.len() != 1 {
                return Err(
                    "usage: mirror-vault pubkey (secret key hex on stdin)".into(),
                );
            }
            let secret = one_line(&lines, "pubkey")?;
            let sk = parse_secret(secret)?;
            let pk = PublicKey::from_secret_key(&secp, &sk);
            let (xonly, _) = pk.x_only_public_key();
            let funding = funding_address_of(&pk)?;
            Ok(vec![
                hex::encode(pk.serialize()),
                hex::encode(xonly.serialize()),
                funding.to_string(),
            ])
        }
        "address" => {
            if args.len() != 1 {
                return Err(
                    "usage: mirror-vault address (two pubkey hex lines on stdin)"
                        .into(),
                );
            }
            let (a, b) = two_lines(&lines, "address")?;
            let pubkeys = [parse_pubkey(a)?, parse_pubkey(b)?];
            // x-only comparison: a key and its negation (02/03
            // prefix flip) are one secret holding both shares.
            if pubkeys[0].x_only_public_key().0 == pubkeys[1].x_only_public_key().0 {
                return Err(
                    "user and HP keys share an x-coordinate (identical or negations); \
                     a 2-of-2 vault needs two distinct keys"
                        .into(),
                );
            }
            let internal = aggregate_keys(&pubkeys)?;
            let output = taproot_output_key(&internal)?;
            let p2tr = funding_address(&internal, Network::Signet)?;
            let p2wsh = p2wsh_address(&witness_script(&pubkeys), Network::Signet);
            Ok(vec![
                hex::encode(internal.serialize()),
                hex::encode(output.serialize()),
                p2tr.to_string(),
                p2wsh.to_string(),
            ])
        }

        "lock-sign" => {
            if args.len() != 7 {
                return Err("usage: mirror-vault lock-sign <utxo_txid> <vout> \
                     <utxo_sats> <vault_signet_address> <lock_sats> \
                     <fee_rate_sat_vb> (funding secret key hex on stdin)"
                    .into());
            }
            let utxo_txid =
                Txid::from_str(&args[1]).map_err(|e| format!("invalid UTXO txid: {e}"))?;
            let vout: u32 = parse_canonical_uint(&args[2], "vout")?;
            let utxo_sats: u64 = parse_canonical_uint(&args[3], "utxo_sats")?;
            let vault_address = Address::<NetworkUnchecked>::from_str(&args[4])
                .map_err(|e| format!("invalid vault address: {e}"))?
                .require_network(Network::Signet)
                .map_err(|e| format!("vault address is not a Signet address: {e}"))?;
            let lock_sats: u64 = parse_canonical_uint(&args[5], "lock_sats")?;
            let fee_rate: u64 = parse_canonical_uint(&args[6], "fee_rate_sat_vb")?;
            if lock_sats == 0 || fee_rate == 0 {
                return Err("lock_sats and fee_rate_sat_vb must be positive".into());
            }
            if lock_sats < MIN_VAULT_LOCK_SATS {
                return Err(format!(
                    "lock_sats {lock_sats} is below the {MIN_VAULT_LOCK_SATS}-sat P2TR/P2WSH dust floor; the funding output would be non-standard to relay"
                ));
            }
            let secret = one_line(&lines, "lock-sign")?;
            let sk = parse_secret(secret)?;
            let pk = PublicKey::from_secret_key(&secp, &sk);
            let funding_address = funding_address_of(&pk)?;
            if vault_address == funding_address {
                return Err(
                    "vault address equals the funding address; refusing to lock to self".into(),
                );
            }
            // Fee measured on the signed shape: witness is a
            // DER signature (72-byte ceiling incl. sighash byte)
            // plus the 33-byte compressed pubkey.
            let skeleton = |change_sats: u64, witness: Witness| Transaction {
                version: Version::TWO,
                lock_time: LockTime::ZERO,
                input: vec![TxIn {
                    previous_output: OutPoint::new(utxo_txid, vout),
                    script_sig: ScriptBuf::new(),
                    sequence: Sequence::MAX,
                    witness,
                }],
                output: vec![
                    TxOut {
                        value: Amount::from_sat(lock_sats),
                        script_pubkey: vault_address.script_pubkey(),
                    },
                    TxOut {
                        value: Amount::from_sat(change_sats),
                        script_pubkey: funding_address.script_pubkey(),
                    },
                ],
            };
            let placeholder = Witness::from_slice(&[&[0u8; 72][..], &pk.serialize()[..]]);
            let vsize = skeleton(0, placeholder).vsize() as u64;
            let fee = vsize.checked_mul(fee_rate).ok_or("fee overflows u64")?;
            let change = utxo_sats
                .checked_sub(lock_sats)
                .and_then(|rest| rest.checked_sub(fee))
                .ok_or_else(|| {
                    format!(
                        "UTXO of {utxo_sats} sats cannot fund a {lock_sats}-sat lock \
                         plus {fee} sats fee at {fee_rate} sat/vB"
                    )
                })?;
            // P2WPKH dust limit: a change output at or below it
            // would be non-standard; refuse instead of silently
            // donating the remainder to miners.
            if change <= 294 {
                return Err(format!(
                    "change would be {change} sats (dust); use a larger UTXO \
                     or a lower fee rate"
                ));
            }
            let mut tx = skeleton(change, Witness::default());
            let mut cache = SighashCache::new(&tx);
            let sighash = cache
                .p2wpkh_signature_hash(
                    0,
                    &funding_address.script_pubkey(),
                    Amount::from_sat(utxo_sats),
                    EcdsaSighashType::All,
                )
                .map_err(|e| format!("BIP 143 sighash failed: {e}"))?;
            let msg = secp256k1::Message::from_digest(*sighash.as_byte_array());
            let sig = secp.sign_ecdsa(msg, &sk);
            // Self-check before emitting, same rule as release-sign.
            secp.verify_ecdsa(msg, &sig, &pk)
                .map_err(|e| format!("lock signature self-check failed: {e}"))?;
            let mut sig_bytes = sig.serialize_der().to_vec();
            sig_bytes.push(EcdsaSighashType::All as u8);
            tx.input[0].witness = Witness::from_slice(&[&sig_bytes[..], &pk.serialize()[..]]);
            Ok(vec![
                hex::encode(serialize(&tx)),
                tx.compute_txid().to_string(),
                change.to_string(),
                fee.to_string(),
            ])
        }
        "mint-sign" | "burn-sign" => {
            // Both sign SHA-256 of the ledger's canonical message
            // (ledger.mint_message / ledger.burn_message); they
            // differ only in the domain word and the amount bound
            // (required lock for mint, release for burn).
            let mint = mode == "mint-sign";
            if args.len() != 5 {
                return Err(format!(
                    "usage: mirror-vault {mode} <vault_id_hex> <asset> \
                     <value_cents> <{}> (secret key hex on stdin)",
                    if mint {
                        "required_lock_sats"
                    } else {
                        "locked_sats"
                    }
                ));
            }
            let vault_id = &args[1];
            require_canonical_vault_id(vault_id)?;
            let asset = &args[2];
            if asset != "mSPY" && asset != "mAAPL" {
                return Err(format!("Phase 1 assets are mSPY/mAAPL, got {asset}"));
            }
            let value_cents: u64 = parse_canonical_uint(&args[3], "value_cents")?;
            let amount_sats: u64 = parse_canonical_uint(
                &args[4],
                if mint {
                    "required_lock_sats"
                } else {
                    "locked_sats"
                },
            )?;
            let bound_sats = if mint {
                amount_sats
            } else {
                release_sats(amount_sats, REDEEM_FEE_BPS)
            };
            let message = format!(
                "satoshi-mirror/{}/v1|{vault_id}|{asset}|{value_cents}|{bound_sats}",
                if mint { "mint" } else { "burn" }
            );
            let digest: [u8; 32] = Sha256::digest(message.as_bytes()).into();
            let secret = one_line(&lines, mode)?;
            let sk = parse_secret(secret)?;
            let keypair = Keypair::from_secret_key(&secp, &sk);
            let aux = fresh_random_32()?;
            let sig = secp.sign_schnorr_with_aux_rand(&digest, &keypair, &aux);
            if mint {
                Ok(vec![hex::encode(sig.to_byte_array())])
            } else {
                Ok(vec![
                    hex::encode(sig.to_byte_array()),
                    bound_sats.to_string(),
                ])
            }
        }
        "p2wsh-release-sign" => {
            // WP2b variant of release-sign: identical argv,
            // stdin and stdout shape, but the spend is the
            // P2WSH 2-of-2 ECDSA multisig (SegWit v0 has no
            // Schnorr), so there is no MuSig2 aggregation --
            // each party signs the BIP 143 sighash on its own.
            if args.len() != 6 {
                return Err(
                    "usage: mirror-vault p2wsh-release-sign <lock_txid> <vout> \
                     <locked_sats> <user_signet_address> <fee_rate_sat_vb> \
                     (user and HP secret key hex on stdin)"
                        .into(),
                );
            }
            let lock_txid =
                Txid::from_str(&args[1]).map_err(|e| format!("invalid lock txid: {e}"))?;
            let vout: u32 = parse_canonical_uint(&args[2], "vout")?;
            let locked_sats: u64 = parse_canonical_uint(&args[3], "locked_sats")?;
            // Signet only, enforced by the address type: a
            // mainnet (bc1...) or testnet3 address is refused,
            // never paid -- same gate as release-sign.
            let user_address = Address::<NetworkUnchecked>::from_str(&args[4])
                .map_err(|e| format!("invalid user address: {e}"))?
                .require_network(Network::Signet)
                .map_err(|e| format!("user address is not a Signet address: {e}"))?;
            let fee_rate: u64 = parse_canonical_uint(&args[5], "fee_rate_sat_vb")?;

            let (a, b) = two_lines(&lines, mode)?;
            let mut parties = [parse_secret(a)?, parse_secret(b)?]
                .map(|sk| (PublicKey::from_secret_key(&secp, &sk), sk));
            // x-only comparison: negated secrets give negated
            // pubkeys, still one secret holding both shares.
            if parties[0].0.x_only_public_key().0 == parties[1].0.x_only_public_key().0 {
                return Err(
                    "user and HP keys share an x-coordinate (identical or negations); \
                     a 2-of-2 vault needs two distinct keys"
                        .into(),
                );
            }
            // CHECKMULTISIG matches signatures to script keys
            // in script order, and the witness script lists the
            // keys BIP 67 sorted (witness_script sorts too):
            // sign in that order, whatever order stdin used.
            parties.sort_by_key(|(pk, _)| pk.serialize());
            let pubkeys = [parties[0].0, parties[1].0];
            let secret_keys = [parties[0].1, parties[1].1];

            let script = witness_script(&pubkeys);
            let vault_address = p2wsh_address(&script, Network::Signet);
            // The builder refuses a fee that consumes the
            // release and a payout below the dust floor.
            let mut tx = build_p2wsh_release_tx(
                &lock_txid,
                vout,
                locked_sats,
                &script,
                &user_address,
                fee_rate,
            )?;
            let sighash = p2wsh_sighash(&tx, &script, locked_sats)?;
            let sigs = [
                sign_p2wsh(&secret_keys[0], &sighash),
                sign_p2wsh(&secret_keys[1], &sighash),
            ];
            // Self-check before emitting: a signature that does
            // not verify against its party's key never leaves.
            for (sig, pubkey) in sigs.iter().zip(pubkeys.iter()) {
                verify_p2wsh_signature(pubkey, sig, &sighash)?;
            }
            attach_p2wsh_signatures(&mut tx, &sigs, &script);
            // Self-verify the finished shape, not just the
            // signature objects: witness is exactly [dummy,
            // sig, sig, script], each DER signature carries
            // the SIGHASH_ALL byte and re-verifies from the
            // witness bytes against the script-order key, the
            // script hashes to the vault address the `address`
            // mode prints, and the single output pays the user
            // the nominal release minus the on-chain fee.
            let witness = &tx.input[0].witness;
            let nominal = release_sats(locked_sats, REDEEM_FEE_BPS);
            let paid = tx.output[0].value.to_sat();
            let shape_ok = tx.input.len() == 1
                && tx.output.len() == 1
                && tx.input[0].previous_output == OutPoint::new(lock_txid, vout)
                && tx.output[0].script_pubkey == user_address.script_pubkey()
                && paid < nominal
                && witness.len() == 4
                && witness[0].is_empty()
                && &witness[3] == script.as_bytes()
                && vault_address.script_pubkey().as_bytes()[2..] == script_hash(&script)[..];
            if !shape_ok {
                return Err("P2WSH release self-check failed: finished tx shape".into());
            }
            for (item, pubkey) in witness.iter().skip(1).take(2).zip(pubkeys.iter()) {
                let (sighash_byte, der) = item
                    .split_last()
                    .ok_or("P2WSH release self-check failed: empty signature")?;
                if *sighash_byte != EcdsaSighashType::All as u8 {
                    return Err(
                        "P2WSH release self-check failed: signature lacks SIGHASH_ALL".into(),
                    );
                }
                let sig = EcdsaSignature::from_der(der).map_err(|e| {
                    format!("P2WSH release self-check failed: witness signature is not DER: {e}")
                })?;
                verify_p2wsh_signature(pubkey, &sig, &sighash)?;
            }
            Ok(vec![
                hex::encode(serialize(&tx)),
                tx.compute_txid().to_string(),
                paid.to_string(),
                (nominal - paid).to_string(),
            ])
        }
        "clawback-presign" => {
            // WP2c: pre-sign trigger/clawback/final at vault
            // creation. The lock txid/vout name the WP2b P2WSH
            // vault UTXO the trigger will spend; presigning
            // before the lock broadcasts is the point -- the
            // recovery path exists before the coins move.
            if args.len() != 8 {
                return Err(
                    "usage: mirror-vault clawback-presign <lock_txid> <vout> \
                     <locked_sats> <delay_blocks> <recovery_signet_address> \
                     <destination_signet_address> <fee_rate_sat_vb> \
                     (user, HP and recovery secret key hex on stdin)"
                        .into(),
                );
            }
            let lock_txid =
                Txid::from_str(&args[1]).map_err(|e| format!("invalid lock txid: {e}"))?;
            let vout: u32 = parse_canonical_uint(&args[2], "vout")?;
            let locked_sats: u64 = parse_canonical_uint(&args[3], "locked_sats")?;
            let delay_blocks: u32 = parse_canonical_uint(&args[4], "delay_blocks")?;
            let recovery_address = Address::<NetworkUnchecked>::from_str(&args[5])
                .map_err(|e| format!("invalid recovery address: {e}"))?
                .require_network(Network::Signet)
                .map_err(|e| format!("recovery address is not a Signet address: {e}"))?;
            let destination_address = Address::<NetworkUnchecked>::from_str(&args[6])
                .map_err(|e| format!("invalid destination address: {e}"))?
                .require_network(Network::Signet)
                .map_err(|e| format!("destination address is not a Signet address: {e}"))?;
            let fee_rate: u64 = parse_canonical_uint(&args[7], "fee_rate_sat_vb")?;

            let (a, b, c) = three_lines(&lines, mode)?;
            let vault_secrets = [parse_secret(a)?, parse_secret(b)?];
            let recovery_secret = parse_secret(c)?;
            let mut vault_pubkeys =
                vault_secrets.map(|sk| PublicKey::from_secret_key(&secp, &sk));
            let recovery_pubkey = PublicKey::from_secret_key(&secp, &recovery_secret);
            // x-only comparison, as in p2wsh-release-sign: a
            // negated secret is the same holder. The recovery
            // key must be a third holder, or whoever can claw
            // back also co-signs the final path and the delay
            // defends against nobody.
            let xonly = |pk: &PublicKey| pk.x_only_public_key().0;
            if xonly(&vault_pubkeys[0]) == xonly(&vault_pubkeys[1]) {
                return Err(
                    "user and HP keys share an x-coordinate (identical or negations); \
                     a 2-of-2 vault needs two distinct keys"
                        .into(),
                );
            }
            if vault_pubkeys.iter().any(|pk| xonly(pk) == xonly(&recovery_pubkey)) {
                return Err(
                    "recovery key shares an x-coordinate with a vault key; \
                     the clawback path needs a third, colder holder"
                        .into(),
                );
            }
            vault_pubkeys.sort_by_key(|pk| pk.serialize());
            let vault_script = witness_script(&vault_pubkeys);
            let presigned = presign_clawback_vault(
                &lock_txid,
                vout,
                locked_sats,
                &vault_script,
                &vault_secrets,
                &recovery_secret,
                delay_blocks,
                &recovery_address,
                &destination_address,
                Network::Signet,
                fee_rate,
            )?;
            let staging_addr = staging_address(&presigned.staging_script, Network::Signet);
            let staging_sats = presigned.trigger.output[0].value.to_sat();

            // Self-verify the finished chain from the witness
            // bytes, like p2wsh-release-sign: shape, branch
            // selectors, sequences, destinations, and every
            // signature against its script key over the BIP
            // 143 sighash. A presigned chain that does not
            // verify never leaves -- discovered at clawback
            // time, it would be worthless.
            let verify_witness_sig = |item: &[u8],
                                      pubkey: &PublicKey,
                                      sighash: &[u8; 32],
                                      what: &str|
             -> Result<(), String> {
                let (sighash_byte, der) = item
                    .split_last()
                    .ok_or_else(|| format!("clawback self-check failed: empty {what}"))?;
                if *sighash_byte != EcdsaSighashType::All as u8 {
                    return Err(format!(
                        "clawback self-check failed: {what} lacks SIGHASH_ALL"
                    ));
                }
                let sig = EcdsaSignature::from_der(der).map_err(|e| {
                    format!("clawback self-check failed: {what} is not DER: {e}")
                })?;
                verify_p2wsh_signature(pubkey, &sig, sighash)
            };
            let trigger = &presigned.trigger;
            let clawback = &presigned.clawback;
            let final_tx = &presigned.final_tx;
            let shape_ok = trigger.input[0].previous_output == OutPoint::new(lock_txid, vout)
                && trigger.output[0].script_pubkey == staging_addr.script_pubkey()
                && trigger.input[0].witness.len() == 4
                && trigger.input[0].witness[0].is_empty()
                && &trigger.input[0].witness[3] == vault_script.as_bytes()
                && clawback.input[0].previous_output
                    == OutPoint::new(trigger.compute_txid(), 0)
                && clawback.output.len() == 2
                && clawback.output[0].script_pubkey == recovery_address.script_pubkey()
                && clawback.output[1].value.to_sat() == ANCHOR_SATS
                && clawback.output[1].script_pubkey
                    == p2wsh_address(&presigned.anchor_script, Network::Signet).script_pubkey()
                && clawback.input[0].sequence == Sequence::MAX
                && clawback.input[0].witness.len() == 3
                && clawback.input[0].witness[1].is_empty()
                && &clawback.input[0].witness[2] == presigned.staging_script.as_bytes()
                && final_tx.input[0].previous_output
                    == OutPoint::new(trigger.compute_txid(), 0)
                && final_tx.output[0].script_pubkey == destination_address.script_pubkey()
                && final_tx.input[0].sequence == Sequence(delay_blocks)
                && final_tx.input[0].witness.len() == 5
                && final_tx.input[0].witness[0].is_empty()
                && final_tx.input[0].witness[3] == [0x01]
                && &final_tx.input[0].witness[4] == presigned.staging_script.as_bytes()
                && staging_addr.script_pubkey().as_bytes()[2..]
                    == script_hash(&presigned.staging_script)[..];
            if !shape_ok {
                return Err("clawback self-check failed: finished chain shape".into());
            }
            let trigger_sighash = p2wsh_sighash(trigger, &vault_script, locked_sats)?;
            for (item, pubkey) in trigger
                .input[0]
                .witness
                .iter()
                .skip(1)
                .take(2)
                .zip(vault_pubkeys.iter())
            {
                verify_witness_sig(item, pubkey, &trigger_sighash, "trigger signature")?;
            }
            let clawback_sighash =
                p2wsh_sighash(clawback, &presigned.staging_script, staging_sats)?;
            verify_witness_sig(
                &clawback.input[0].witness[0],
                &recovery_pubkey,
                &clawback_sighash,
                "clawback signature",
            )?;
            let final_sighash =
                p2wsh_sighash(final_tx, &presigned.staging_script, staging_sats)?;
            for (item, pubkey) in final_tx
                .input[0]
                .witness
                .iter()
                .skip(1)
                .take(2)
                .zip(vault_pubkeys.iter())
            {
                verify_witness_sig(item, pubkey, &final_sighash, "final signature")?;
            }
            let clawback_paid = clawback.output[0].value.to_sat();
            let final_paid = final_tx.output[0].value.to_sat();
            Ok(vec![
                staging_addr.to_string(),
                hex::encode(serialize(trigger)),
                trigger.compute_txid().to_string(),
                staging_sats.to_string(),
                (locked_sats - staging_sats).to_string(),
                hex::encode(serialize(clawback)),
                clawback.compute_txid().to_string(),
                clawback_paid.to_string(),
                (staging_sats - clawback_paid - ANCHOR_SATS).to_string(),
                hex::encode(serialize(final_tx)),
                final_tx.compute_txid().to_string(),
                final_paid.to_string(),
                (staging_sats - final_paid).to_string(),
                ANCHOR_SATS.to_string(),
                hex::encode(presigned.anchor_script.as_bytes()),
            ])
        }
        "release-sign" | "refund-sign" | "seizure-sign" => {
            let refund = mode == "refund-sign";
            let seizure = mode == "seizure-sign";
            if (!seizure && args.len() != if refund { 7 } else { 6 })
                || (seizure && args.len() < 6)
            {
                return Err(format!(
                    "usage: mirror-vault {mode} <lock_txid> <vout> \
                     <locked_sats> {} \
                     (user and HP secret key hex on stdin)",
                    if seizure {
                        "<fee_rate_sat_vb> <residual_signet_address> \
                         [<address>:<sats> ...]"
                    } else if refund {
                        "<user_signet_address> <fee_rate_sat_vb> <locktime_unix>"
                    } else {
                        "<user_signet_address> <fee_rate_sat_vb>"
                    }
                ));
            }
            let lock_txid =
                Txid::from_str(&args[1]).map_err(|e| format!("invalid lock txid: {e}"))?;
            let vout: u32 = parse_canonical_uint(&args[2], "vout")?;
            let locked_sats: u64 = parse_canonical_uint(&args[3], "locked_sats")?;
            // Signet only, enforced by the address type: a mainnet
            // (bc1...) or testnet3 address is refused, never paid.
            // Seizure swaps the fee/residual order and adds fixed
            // <address>:<sats> outputs after them.
            let parse_signet = |text: &str, what: &str| {
                Address::<NetworkUnchecked>::from_str(text)
                    .map_err(|e| format!("invalid {what} address: {e}"))?
                    .require_network(Network::Signet)
                    .map_err(|e| format!("{what} address is not a Signet address: {e}"))
            };
            let (user_address, fee_rate): (Address, u64) = if seizure {
                let fee_rate: u64 = parse_canonical_uint(&args[4], "fee_rate_sat_vb")?;
                (parse_signet(&args[5], "residual")?, fee_rate)
            } else {
                let fee_rate: u64 = parse_canonical_uint(&args[5], "fee_rate_sat_vb")?;
                (parse_signet(&args[4], "user")?, fee_rate)
            };
            let mut fixed_outputs: Vec<(Address, u64)> = Vec::new();
            if seizure {
                for spec in &args[6..] {
                    let (addr_text, sats_text) = spec
                        .rsplit_once(':')
                        .ok_or_else(|| format!("fixed output {spec:?} is not <address>:<sats>"))?;
                    let sats: u64 = parse_canonical_uint(
                        sats_text,
                        &format!("fixed output {spec:?} sats"),
                    )?;
                    fixed_outputs.push((parse_signet(addr_text, "fixed output")?, sats));
                }
            }
            // Refund only: the locktime must leave a real window
            // for the cooperative path to happen first (R3). A
            // locktime in the past or minutes ahead would make
            // the refund an immediate unilateral exit that races
            // the mint it is supposed to backstop.
            let locktime_unix: Option<u32> = if refund {
                let parsed: u32 = parse_canonical_uint(&args[6], "locktime_unix")?;
                let now = std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .map_err(|e| format!("system clock before epoch: {e}"))?
                    .as_secs();
                if (parsed as u64) < now + MIN_REFUND_DELAY_SECS {
                    return Err(format!(
                        "refund locktime {parsed} is less than {MIN_REFUND_DELAY_SECS}s \
                         ahead of now ({now}); the refund must leave a real \
                         window for the cooperative release first"
                    ));
                }
                Some(parsed)
            } else {
                None
            };

            let (a, b) = two_lines(&lines, mode)?;
            let mut parties = [parse_secret(a)?, parse_secret(b)?]
                .map(|sk| (PublicKey::from_secret_key(&secp, &sk), sk));
            // x-only comparison: negated secrets give negated
            // pubkeys, still one secret holding both shares.
            if parties[0].0.x_only_public_key().0 == parties[1].0.x_only_public_key().0 {
                return Err(
                    "user and HP keys share an x-coordinate (identical or negations); \
                     a 2-of-2 vault needs two distinct keys"
                        .into(),
                );
            }
            // sign_release expects BIP 327 sorted order.
            parties.sort_by_key(|(pk, _)| pk.serialize());
            let pubkeys = [parties[0].0, parties[1].0];
            let secret_keys = [parties[0].1, parties[1].1];

            let internal = aggregate_keys(&pubkeys)?;
            let vault_address = funding_address(&internal, Network::Signet)?;
            // A seizure paying the vault itself is not a
            // disposition (the sats would still sit in the 2-of-2);
            // the ledger refuses to book it, so refuse to sign it.
            if seizure
                && (user_address == vault_address
                    || fixed_outputs.iter().any(|(a, _)| *a == vault_address))
            {
                return Err(
                    "seizure pays the vault address itself; that is not a disposition".into(),
                );
            }
            let mut tx = if seizure {
                build_seizure_tx(
                    &lock_txid,
                    vout,
                    locked_sats,
                    &fixed_outputs,
                    &user_address,
                    fee_rate,
                )?
            } else {
                match locktime_unix {
                    Some(locktime) => build_refund_tx(
                        &lock_txid,
                        vout,
                        locked_sats,
                        &user_address,
                        fee_rate,
                        locktime,
                    )?,
                    None => {
                        build_release_tx(&lock_txid, vout, locked_sats, &user_address, fee_rate)?
                    }
                }
            };
            let sighash = release_sighash(&tx, &vault_address.script_pubkey(), locked_sats)?;
            let ctx = tweaked_key_agg_ctx(&pubkeys)?;
            let nonce_seeds = [fresh_random_32()?, fresh_random_32()?];
            let sig = sign_release(&ctx, &secret_keys, &nonce_seeds, &sighash)?;
            // Self-check before emitting: a signature that does not
            // verify against the Taproot output key never leaves.
            let output_key = taproot_output_key(&internal)?;
            verify_release_signature(&output_key, &sig, &sighash)?;
            attach_signature(&mut tx, &sig);
            if seizure {
                let seized: u64 = tx.output.iter().map(|o| o.value.to_sat()).sum();
                let residual = tx.output.last().map(|o| o.value.to_sat()).unwrap_or(0);
                return Ok(vec![
                    hex::encode(serialize(&tx)),
                    tx.compute_txid().to_string(),
                    seized.to_string(),
                    (locked_sats - seized).to_string(),
                    residual.to_string(),
                ]);
            }
            let paid = tx.output[0].value.to_sat();
            // Refund nominal is the full lock (no redeem fee);
            // release nominal is the lock minus the redeem fee.
            let nominal = if refund {
                locked_sats
            } else {
                release_sats(locked_sats, REDEEM_FEE_BPS)
            };
            let mut out = vec![
                hex::encode(serialize(&tx)),
                tx.compute_txid().to_string(),
                paid.to_string(),
                (nominal - paid).to_string(),
            ];
            if let Some(locktime) = locktime_unix {
                out.push(locktime.to_string());
            }
            Ok(out)
        }
        _ => Err(
            "usage: mirror-vault pubkey|address|lock-sign|mint-sign|burn-sign|release-sign|p2wsh-release-sign|refund-sign|seizure-sign \
             (secrets as hex lines on stdin; see module docs)"
                .into(),
        ),
    }
}

fn main() -> ExitCode {
    match run() {
        Ok(lines) => {
            for line in lines {
                println!("{line}");
            }
            ExitCode::SUCCESS
        }
        Err(message) => {
            eprintln!("mirror-vault: {message}");
            ExitCode::from(2)
        }
    }
}
