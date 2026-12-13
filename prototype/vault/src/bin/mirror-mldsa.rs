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

fn stdin_lines() -> Vec<String> {
    let mut buf = String::new();
    let _ = std::io::stdin().read_to_string(&mut buf);
    buf.lines().map(|l| l.trim().to_string()).collect()
}

fn decode<const N: usize>(hex_str: &str) -> Option<[u8; N]> {
    hex::decode(hex_str).ok()?.try_into().ok()
}

fn main() -> ExitCode {
    let mode = std::env::args().nth(1).unwrap_or_default();
    let lines = stdin_lines();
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
            let Some(seed) = lines
                .first()
                .and_then(|l| decode::<ML_DSA_65_SEED_BYTES>(l))
            else {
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
