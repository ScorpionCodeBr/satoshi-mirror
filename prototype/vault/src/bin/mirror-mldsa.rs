//! ML-DSA-65 helper binary (PHASE1_PLAN.md WP4 slice 2b).
//!
//! The Python ledger cannot verify ML-DSA-65 itself, so it shells out
//! to this binary — the same `pqc.rs` verifier the Rust tests pin
//! against the Wycheproof vector, not a second implementation.
//!
//! Protocol (hex on stdin, one value per line, so seeds never appear
//! in argv / `ps`):
//!   mirror-mldsa verify   stdin: pubkey_hex, signature_hex, message_hex
//!                         exit 0 = valid, 1 = invalid, 2 = malformed
//!   mirror-mldsa pubkey   stdin: seed_hex        stdout: pubkey_hex
//!   mirror-mldsa sign     stdin: seed_hex, message_hex
//!                         stdout: signature_hex
//!
//! `sign`/`pubkey` exist so an operator (and the cross-language
//! test) can produce a burn authorisation; the seed is the whole
//! secret (FIPS 204 keygen) and must be handled like one. Phase 1
//! test keys hold no value. Verification is off-chain: no L1 spend
//! can check ML-DSA-65 yet (see `pqc.rs`).

use std::io::Read;
use std::process::ExitCode;

use mirror_vault::pqc::{
    PqcKeypair, PqcSignature, PqcVerifyingKey, ML_DSA_65_PUBLIC_KEY_BYTES, ML_DSA_65_SEED_BYTES,
    ML_DSA_65_SIGNATURE_BYTES,
};

/// Hard cap on stdin: the largest legitimate input is a verify
/// (pubkey + signature + 32-byte digest, all hex: 10,589 bytes),
/// so 16 KiB is generous headroom. Without a cap,
/// `read_to_string` buffered whatever was piped in -- a 1 MiB
/// "message" line was decoded whole before refusing -- and a
/// read error (including invalid UTF-8) was silently discarded,
/// surfacing later as a misleading line-count refusal.
const MAX_STDIN_BYTES: u64 = 16 * 1024;

fn stdin_lines() -> Result<Vec<String>, String> {
    let mut bytes = Vec::new();
    std::io::stdin()
        .take(MAX_STDIN_BYTES + 1)
        .read_to_end(&mut bytes)
        .map_err(|e| format!("reading stdin failed: {e}"))?;
    if bytes.len() as u64 > MAX_STDIN_BYTES {
        return Err(format!(
            "stdin exceeds {MAX_STDIN_BYTES} bytes; refusing \
             (expected at most three hex lines)"
        ));
    }
    let buf =
        String::from_utf8(bytes).map_err(|_| "stdin is not valid UTF-8 hex lines".to_string())?;
    Ok(buf.lines().map(|l| l.trim().to_string()).collect())
}

fn decode<const N: usize>(hex_str: &str) -> Option<[u8; N]> {
    hex::decode(hex_str).ok()?.try_into().ok()
}

fn main() -> ExitCode {
    // args_os, not args: the latter panics on a non-Unicode
    // argument, and a crash is not a refusal. Exactly one
    // argument: extra argv used to be silently ignored.
    let args: Vec<String> = match std::env::args_os()
        .skip(1)
        .map(|a| a.into_string())
        .collect::<Result<_, _>>()
    {
        Ok(args) => args,
        Err(_) => {
            eprintln!("arguments must be valid UTF-8");
            return ExitCode::from(2);
        }
    };
    if args.len() != 1 {
        eprintln!("usage: mirror-mldsa verify|pubkey|sign (hex lines on stdin)");
        return ExitCode::from(2);
    }
    let mode = &args[0];
    // Judge the mode before reading stdin, as mirror-vault
    // does: until 2026-12-14 a mistyped mode (or --help)
    // blocked on the secret channel first (reproduced: hung
    // until the pipe closed) and consumed a piped seed
    // before refusing.
    if !matches!(mode.as_str(), "verify" | "pubkey" | "sign") {
        eprintln!("usage: mirror-mldsa verify|pubkey|sign (hex lines on stdin)");
        return ExitCode::from(2);
    }
    let lines = match stdin_lines() {
        Ok(lines) => lines,
        Err(message) => {
            eprintln!("mirror-mldsa: {message}");
            return ExitCode::from(2);
        }
    };
    match mode.as_str() {
        "verify" => {
            if lines.len() != 3 {
                eprintln!("verify needs pubkey, signature, message hex lines");
                return ExitCode::from(2);
            }
            let Some(pk) = decode::<ML_DSA_65_PUBLIC_KEY_BYTES>(&lines[0]) else {
                eprintln!("pubkey must be {ML_DSA_65_PUBLIC_KEY_BYTES} bytes hex");
                return ExitCode::from(2);
            };
            let Some(sig_bytes) = decode::<ML_DSA_65_SIGNATURE_BYTES>(&lines[1]) else {
                eprintln!("signature must be {ML_DSA_65_SIGNATURE_BYTES} bytes hex");
                return ExitCode::from(2);
            };
            let Ok(message) = hex::decode(&lines[2]) else {
                eprintln!("message is not hex");
                return ExitCode::from(2);
            };
            // An undecodable signature encoding is invalid, not a
            // usage error: the ledger refuses the burn either way,
            // but the distinction is kept for the operator.
            let Some(signature) = PqcSignature::from_bytes(&sig_bytes) else {
                return ExitCode::from(1);
            };
            if PqcVerifyingKey::from_bytes(&pk).verify(&message, &signature) {
                ExitCode::SUCCESS
            } else {
                ExitCode::from(1)
            }
        }
        "pubkey" => {
            // Exactly one line: an extra line used to be ignored,
            // so a two-value file silently derived from the first.
            if lines.len() != 1 {
                eprintln!("pubkey needs exactly 1 seed hex line");
                return ExitCode::from(2);
            }
            let Some(seed) = decode::<ML_DSA_65_SEED_BYTES>(&lines[0]) else {
                eprintln!("seed must be {ML_DSA_65_SEED_BYTES} bytes hex");
                return ExitCode::from(2);
            };
            println!(
                "{}",
                hex::encode(PqcKeypair::from_seed(&seed).verifying_key().as_bytes())
            );
            ExitCode::SUCCESS
        }
        "sign" => {
            if lines.len() != 2 {
                eprintln!("sign needs seed and message hex lines");
                return ExitCode::from(2);
            }
            let Some(seed) = decode::<ML_DSA_65_SEED_BYTES>(&lines[0]) else {
                eprintln!("seed must be {ML_DSA_65_SEED_BYTES} bytes hex");
                return ExitCode::from(2);
            };
            let Ok(message) = hex::decode(&lines[1]) else {
                eprintln!("message is not hex");
                return ExitCode::from(2);
            };
            println!(
                "{}",
                hex::encode(PqcKeypair::from_seed(&seed).sign(&message).as_bytes())
            );
            ExitCode::SUCCESS
        }
        _ => {
            eprintln!("usage: mirror-mldsa verify|pubkey|sign (hex lines on stdin)");
            ExitCode::from(2)
        }
    }
}
