//! Single-oracle price attestation (PHASE1_PLAN.md WP3, first slice).
//!
//! Phase 1 has one oracle signer; Phase 2 replaces it with the
//! 7-of-11 FROST threshold set (ORACLE_SPEC.md section 1). The
//! attestation format is therefore threshold-ready by construction:
//! the signed payload is a canonical JSON document and the signature
//! is a plain 64-byte BIP 340 Schnorr signature over its SHA-256
//! digest. A FROST threshold signature (RFC 9591; BIP-445 draft for
//! Bitcoin) is indistinguishable from a single signer's BIP 340
//! signature, so the verifier below does not change when the signer
//! does — only the public key it pins changes, from one operator's
//! key to the threshold group's key. See
//! `research/sota-oracles.md` section 1.1.
//!
//! Two state-of-the-art corrections are baked into the format rather
//! than left for later (same memo, recommendations R3/R4):
//!
//! - **Bounded staleness.** Every attestation carries
//!   `observed_at_unix` and `expires_at_unix`, and both signing and
//!   verification reject a price that is stale, expired, or dated in
//!   the future beyond a small clock skew. The maximum age is
//!   kind-aware (`default_max_age_secs`, mirrored in the Python
//!   ledger): an official close legitimately stays usable for
//!   96 hours — across a weekend — while a TWAP is usable for its
//!   window plus a 5-minute delivery grace. Callers may pass a
//!   tighter `max_age_secs`; the default is the widest policy, not
//!   a suggestion to widen further.
//! - **Dispersion is published, not hidden.** `confidence_bps` is
//!   the oracle's dispersion estimate around the price (Pyth-style,
//!   ORACLE_SPEC.md as amended by R4). `0` means "unknown" — the
//!   honest value for a single Phase 1 source — and a verifier that
//!   sets a dispersion cap rejects unknown dispersion instead of
//!   treating it as zero risk.
//!
//! The oracle attests prices; it does not decide liquidations.
//! PHASE1_PLAN.md WP3 step 3 as originally written asked the service
//! to refuse prices that would liquidate a position — that couples
//! the price source to the ledger's state and gives a compromised
//! or merely cautious oracle a veto over truthful prices exactly
//! when they matter most (a crash). Liquidation is the ledger's
//! decision, taken on a verified attestation; this module's job is
//! only to make the attestation authentic, fresh, and unambiguous.
//!
//! Prices are integer USD cents. No floats anywhere near money.

use secp256k1::schnorr::Signature;
use secp256k1::{Keypair, Secp256k1, SecretKey, XOnlyPublicKey};
use sha2::{Digest, Sha256};

/// Schema identifier inside every signed payload. It is the domain
/// separator: a signature over an attestation digest can never be
/// replayed as a signature over some other document that happens to
/// hash the same way, because no other document carries this schema.
pub const ATTESTATION_SCHEMA: &str = "satoshi-mirror/oracle-attestation/v1";

/// Assets the Phase 1 oracle may attest: the two launch mirrors and
/// the collateral leg every mint is priced against. Anything else is
/// rejected at construction, so a typo'd symbol can never be signed.
pub const PHASE1_ASSETS: [&str; 3] = ["mSPY", "mAAPL", "BTCUSD"];

/// How far an observation may be dated ahead of the verifier's clock
/// before it is rejected as future-dated (clock-skew allowance).
pub const MAX_CLOCK_SKEW_SECS: u64 = 60;

/// Kind-aware freshness policy (mirrored in `prototype/ledger.py`).
/// A flat max age cannot serve both price kinds: a 1-minute TWAP is
/// stale in minutes, while an official close is the settlement fix
/// until the next session's close supersedes it — a Friday close is
/// ~65.5h old at Monday's open and 96h old at Tuesday's close after
/// a Monday holiday. 96h also equals the signer's expiry
/// (`oracle_fetch.EXPIRY_SECS`), so policy and expiry agree; a
/// longer holiday stretch fails both, deliberately. Phase 1
/// compromise, stated plainly: ORACLE_SPEC.md section 3 wants
/// execution on a 1-minute TWAP and the fix only for settlement;
/// Phase 1 has no TWAP feed yet, so the close is the execution
/// price too. The collateral leg gets no such compromise: BTC
/// trades 24/7 and has no official close, so construction refuses
/// a BTCUSD official close outright.
pub const OFFICIAL_CLOSE_MAX_AGE_SECS: u64 = 96 * 3_600;
/// Delivery grace after a TWAP window ends (`observed_at_unix` is
/// the window end).
pub const TWAP_GRACE_SECS: u64 = 300;
/// Longest TWAP window the spec defines (ORACLE_SPEC.md section 3:
/// 60s liquid, 300s illiquid / after-hours / AMM). The cap is a
/// freshness rule, not a formatting one: the usable age is window +
/// grace, so an uncapped 30-day window would make a month-old
/// average usable for a month. Mirrored in `prototype/ledger.py`.
pub const MAX_TWAP_WINDOW_SECS: u32 = 300;

/// What kind of price this is. The settlement fix and the live quote
/// are different instruments (ORACLE_SPEC.md section 4: "the fix
/// fixes the amount owed; a live quote moves the money"), so the
/// kind is inside the signed payload, never implied by context.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PriceKind {
    /// Official closing price / settlement fix. `window_secs` is 0.
    OfficialClose,
    /// Time-weighted average over `window_secs` (60 for liquid
    /// assets, 300 for illiquid / after-hours; ORACLE_SPEC.md §3).
    Twap,
}

impl PriceKind {
    fn as_str(self) -> &'static str {
        match self {
            PriceKind::OfficialClose => "official_close",
            PriceKind::Twap => "twap",
        }
    }
}

/// One price attestation, unsigned. Construct via [`Attestation::new`]
/// so every field is validated before it can be signed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Attestation {
    /// Mirrored asset or collateral leg, e.g. "mSPY" (see
    /// [`PHASE1_ASSETS`]).
    pub asset: String,
    /// Price in USD cents (SPY close US$ 724.36 = 72_436).
    pub price_usd_cents: u64,
    /// Dispersion estimate in basis points; 0 = unknown (single
    /// source). See the module docs.
    pub confidence_bps: u32,
    /// Fix vs live quote.
    pub kind: PriceKind,
    /// TWAP window in seconds; 0 for an official close.
    pub window_secs: u32,
    /// Price source identifier, e.g. "finnhub". Restricted charset
    /// (see `new`) so canonical JSON needs no escaping rules.
    pub source: String,
    /// When the price was observed (Unix seconds).
    pub observed_at_unix: u64,
    /// After this time the attestation must not be used (Unix
    /// seconds). Always after `observed_at_unix`.
    pub expires_at_unix: u64,
}

impl Attestation {
    /// Build and validate an attestation.
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        asset: &str,
        price_usd_cents: u64,
        confidence_bps: u32,
        kind: PriceKind,
        window_secs: u32,
        source: &str,
        observed_at_unix: u64,
        expires_at_unix: u64,
    ) -> Result<Self, String> {
        if !PHASE1_ASSETS.contains(&asset) {
            return Err(format!(
                "asset {asset:?} is not a Phase 1 attested asset {PHASE1_ASSETS:?}"
            ));
        }
        if price_usd_cents == 0 {
            return Err("price must be positive".to_string());
        }
        if confidence_bps > 10_000 {
            return Err(format!(
                "confidence {confidence_bps} bps exceeds 100% (10000 bps)"
            ));
        }
        match kind {
            PriceKind::OfficialClose if window_secs != 0 => {
                return Err("an official close has no TWAP window (window_secs must be 0)".into());
            }
            PriceKind::Twap if window_secs == 0 => {
                return Err("a TWAP attestation must state its window".into());
            }
            PriceKind::Twap if window_secs > MAX_TWAP_WINDOW_SECS => {
                return Err(format!(
                    "TWAP window {window_secs}s exceeds the \
                     {MAX_TWAP_WINDOW_SECS}s maximum (ORACLE_SPEC.md \
                     section 3); a longer window would stretch the \
                     freshness budget"
                ));
            }
            _ => {}
        }
        if asset == "BTCUSD" && kind == PriceKind::OfficialClose {
            return Err("BTCUSD has no official close (24/7 market); \
                 the collateral leg must be a TWAP"
                .into());
        }
        // Source ids are lowercase slugs. Restricting the charset at
        // construction is what lets canonical_json() be a plain
        // format! with no escaping — two encoders can never disagree
        // about how a quote or backslash is written, because neither
        // can occur.
        if source.is_empty()
            || source.len() > 64
            || !source
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b"-._".contains(&b))
        {
            return Err(format!(
                "source {source:?} must be a 1-64 char slug [a-z0-9-._]"
            ));
        }
        if expires_at_unix <= observed_at_unix {
            return Err("expiry must be after the observation time".into());
        }
        Ok(Self {
            asset: asset.to_string(),
            price_usd_cents,
            confidence_bps,
            kind,
            window_secs,
            source: source.to_string(),
            observed_at_unix,
            expires_at_unix,
        })
    }

    /// Canonical JSON: keys sorted, no whitespace, integers bare.
    /// This exact byte string is what gets hashed and signed, so it
    /// is pinned by a test — changing it is a schema change.
    pub fn canonical_json(&self) -> String {
        format!(
            "{{\"asset\":\"{}\",\"confidence_bps\":{},\"expires_at_unix\":{},\
             \"kind\":\"{}\",\"observed_at_unix\":{},\"price_usd_cents\":{},\
             \"schema\":\"{}\",\"source\":\"{}\",\"window_secs\":{}}}",
            self.asset,
            self.confidence_bps,
            self.expires_at_unix,
            self.kind.as_str(),
            self.observed_at_unix,
            self.price_usd_cents,
            ATTESTATION_SCHEMA,
            self.source,
            self.window_secs,
        )
    }

    /// SHA-256 of the canonical JSON — the 32-byte message the
    /// Schnorr signature covers.
    pub fn digest(&self) -> [u8; 32] {
        Sha256::digest(self.canonical_json().as_bytes()).into()
    }

    /// Freshness gate shared by signer and verifier. `max_age_secs`
    /// is caller policy per asset class (R3); expiry and future
    /// dating are always enforced. The kind-aware default is the
    /// widest budget: a caller may tighten it, never widen it --
    /// until 2026-12-12 any explicit value overrode the default,
    /// so passing the equity leg's 96h budget verified a
    /// days-old BTC TWAP as fresh (a long signer-chosen expiry
    /// does not bound age). Mirrors
    /// `ledger.py::_effective_max_age_secs`.
    fn check_fresh(&self, now_unix: u64, max_age_secs: u64) -> Result<(), String> {
        let max_age_secs = max_age_secs.min(default_max_age_secs(self));
        if self.observed_at_unix > now_unix + MAX_CLOCK_SKEW_SECS {
            return Err(format!(
                "attestation is future-dated: observed {} > now {} + {}s skew",
                self.observed_at_unix, now_unix, MAX_CLOCK_SKEW_SECS
            ));
        }
        if now_unix > self.expires_at_unix {
            return Err(format!(
                "attestation expired at {} (now {})",
                self.expires_at_unix, now_unix
            ));
        }
        let age = now_unix.saturating_sub(self.observed_at_unix);
        if age > max_age_secs {
            return Err(format!(
                "attestation is stale: age {age}s exceeds max {max_age_secs}s"
            ));
        }
        Ok(())
    }
}

/// The kind-aware default max age for an attestation (see
/// [`OFFICIAL_CLOSE_MAX_AGE_SECS`]). Signing and verification take
/// `max_age_secs` explicitly so a caller can be tighter, but
/// `check_fresh` caps it at this default -- the widest budget
/// either implementation allows. The Python ledger applies the
/// same rule (`_effective_max_age_secs`).
pub fn default_max_age_secs(attestation: &Attestation) -> u64 {
    match attestation.kind {
        PriceKind::OfficialClose => OFFICIAL_CLOSE_MAX_AGE_SECS,
        PriceKind::Twap => attestation.window_secs as u64 + TWAP_GRACE_SECS,
    }
}

/// An attestation plus the oracle's signature over its digest.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SignedAttestation {
    pub attestation: Attestation,
    /// X-only public key of the signer (Phase 2: the FROST group key).
    pub oracle_pubkey: XOnlyPublicKey,
    pub signature: Signature,
}

/// Sign an attestation with the oracle secret key. Refuses to sign a
/// stale, expired, or future-dated price: the freshness gate runs at
/// signing time too, so the service cannot emit an attestation its
/// own verifier would reject.
///
/// `aux_rand` is the BIP 340 auxiliary randomness: pass 32 fresh
/// random bytes per signature in production (the `secp256k1` crate
/// is built without its `rand` feature, so the caller owns the
/// entropy source, as with the MuSig2 nonce seeds in `release.rs`).
/// Reusing it does not leak the key the way ECDSA nonce reuse does,
/// but fresh aux_rand is the BIP 340 recommendation. The tests pass
/// fixed bytes, safe only because the test key never holds value.
pub fn sign_attestation(
    attestation: Attestation,
    secret_key: &SecretKey,
    now_unix: u64,
    max_age_secs: u64,
    aux_rand: &[u8; 32],
) -> Result<SignedAttestation, String> {
    attestation.check_fresh(now_unix, max_age_secs)?;
    let secp = Secp256k1::new();
    let keypair = Keypair::from_secret_key(&secp, secret_key);
    let (oracle_pubkey, _parity) = keypair.x_only_public_key();
    // secp256k1 0.31 signs a byte slice (BIP 340 allows any message
    // length); ours is always the 32-byte attestation digest.
    let digest = attestation.digest();
    let signature = secp.sign_schnorr_with_aux_rand(&digest, &keypair, aux_rand);
    Ok(SignedAttestation {
        attestation,
        oracle_pubkey,
        signature,
    })
}

/// Verify a signed attestation before any mint or burn proceeds
/// (PHASE1_PLAN.md WP3 acceptance): the signer is the pinned oracle
/// key, the price is fresh, dispersion is within the caller's cap
/// when one is set (unknown dispersion fails a capped policy), and
/// the BIP 340 signature covers the recomputed digest.
pub fn verify_attestation(
    signed: &SignedAttestation,
    expected_oracle_pubkey: &XOnlyPublicKey,
    now_unix: u64,
    max_age_secs: u64,
    max_confidence_bps: Option<u32>,
) -> Result<(), String> {
    if signed.oracle_pubkey != *expected_oracle_pubkey {
        return Err("attestation signer is not the pinned oracle key".into());
    }
    // Struct fields are public, so a caller can bypass
    // Attestation::new; re-check the window cap here, before the
    // freshness budget (window + grace) is computed from it.
    if signed.attestation.kind == PriceKind::Twap
        && signed.attestation.window_secs > MAX_TWAP_WINDOW_SECS
    {
        return Err(format!(
            "TWAP window {}s exceeds the {MAX_TWAP_WINDOW_SECS}s maximum \
             (ORACLE_SPEC.md section 3)",
            signed.attestation.window_secs
        ));
    }
    signed.attestation.check_fresh(now_unix, max_age_secs)?;
    if let Some(cap) = max_confidence_bps {
        let conf = signed.attestation.confidence_bps;
        if conf == 0 {
            return Err(
                "dispersion is unknown (single source) and policy sets a dispersion cap".into(),
            );
        }
        if conf > cap {
            return Err(format!(
                "dispersion {conf} bps exceeds policy cap {cap} bps"
            ));
        }
    }
    verify_digest(
        expected_oracle_pubkey,
        &signed.signature,
        &signed.attestation.digest(),
    )
}

/// Raw BIP 340 verification of a signature over a 32-byte digest.
/// Split out so the tests can pin it against the independent BIP 340
/// test vector, not only against signatures this module produced.
pub fn verify_digest(
    pubkey: &XOnlyPublicKey,
    signature: &Signature,
    digest: &[u8; 32],
) -> Result<(), String> {
    let secp = Secp256k1::new();
    secp.verify_schnorr(signature, digest, pubkey)
        .map_err(|e| format!("oracle signature does not verify: {e}"))
}

/// Deviation between two prices, in basis points of the first.
/// Integer math, rounded half up. This is the corroboration check
/// behind ORACLE_SPEC.md section 2 (a source more than 1% from the
/// median is discarded) and the circuit breaker's disagreement leg
/// (section 5): Phase 1 has one signer but can still require a
/// second source's print to corroborate before signing.
pub fn deviation_bps(price_usd_cents: u64, other_usd_cents: u64) -> u32 {
    assert!(price_usd_cents > 0, "price must be positive");
    let diff = price_usd_cents.abs_diff(other_usd_cents) as u128;
    let num = diff * 10_000;
    let den = price_usd_cents as u128;
    ((num + den / 2) / den) as u32
}

/// True when `other` corroborates `price` within `tolerance_bps`.
pub fn corroborated(price_usd_cents: u64, other_usd_cents: u64, tolerance_bps: u32) -> bool {
    other_usd_cents > 0 && deviation_bps(price_usd_cents, other_usd_cents) <= tolerance_bps
}

#[cfg(test)]
mod tests {
    use super::*;

    // Fixed test key (secret exponent 3 — the BIP 340 vector key;
    // testnet-only, never holds value).
    fn oracle_secret() -> SecretKey {
        let mut bytes = [0u8; 32];
        bytes[31] = 3;
        SecretKey::from_byte_array(bytes).expect("fixed test key")
    }

    fn oracle_pubkey() -> XOnlyPublicKey {
        let secp = Secp256k1::new();
        Keypair::from_secret_key(&secp, &oracle_secret())
            .x_only_public_key()
            .0
    }

    // SPY official close, 8 Dec 2026 (ASSET_REGISTRY.md section 6.1):
    // US$ 724.36, observed at the close, usable for one day.
    const OBSERVED: u64 = 1_766_000_000;
    fn spy_close() -> Attestation {
        Attestation::new(
            "mSPY",
            72_436,
            0,
            PriceKind::OfficialClose,
            0,
            "finnhub",
            OBSERVED,
            OBSERVED + 86_400,
        )
        .expect("valid attestation")
    }

    #[test]
    fn canonical_json_is_pinned() {
        assert_eq!(
            spy_close().canonical_json(),
            "{\"asset\":\"mSPY\",\"confidence_bps\":0,\
             \"expires_at_unix\":1766086400,\"kind\":\"official_close\",\
             \"observed_at_unix\":1766000000,\"price_usd_cents\":72436,\
             \"schema\":\"satoshi-mirror/oracle-attestation/v1\",\
             \"source\":\"finnhub\",\"window_secs\":0}"
        );
    }

    #[test]
    fn bip340_vector_0_verifies() {
        // Independent pin: BIP 340 test vector 0 (secret 3, message
        // 32 zero bytes, aux_rand 32 zero bytes), cross-checked
        // against the Satoshi Dollar oracle's pure-Python BIP 340.
        let pubkey = XOnlyPublicKey::from_byte_array(
            hex::decode("f9308a019258c31049344f85f89d5229b531c845836f99b08601f113bce036f9")
                .unwrap()
                .try_into()
                .unwrap(),
        )
        .unwrap();
        assert_eq!(pubkey, oracle_pubkey());
        let sig = Signature::from_byte_array(
            hex::decode(
                "e907831f80848d1069a5371b402410364bdf1c5f8307b0084c55f1ce2dca8215\
                 25f66a4a85ea8b71e482a74f382d2ce5ebeee8fdb2172f477df4900d310536c0",
            )
            .unwrap()
            .try_into()
            .unwrap(),
        );
        verify_digest(&pubkey, &sig, &[0u8; 32]).expect("BIP 340 vector 0 verifies");
        // One flipped message byte must fail.
        let mut bad = [0u8; 32];
        bad[31] = 1;
        assert!(verify_digest(&pubkey, &sig, &bad).is_err());
    }

    #[test]
    fn sign_then_verify_round_trip() {
        let signed = sign_attestation(
            spy_close(),
            &oracle_secret(),
            OBSERVED + 60,
            86_400,
            &[7u8; 32],
        )
        .expect("fresh attestation signs");
        assert_eq!(signed.oracle_pubkey, oracle_pubkey());
        verify_attestation(&signed, &oracle_pubkey(), OBSERVED + 120, 86_400, None)
            .expect("valid attestation verifies");
    }

    #[test]
    fn tampering_with_any_field_breaks_the_signature() {
        let signed = sign_attestation(
            spy_close(),
            &oracle_secret(),
            OBSERVED + 60,
            86_400,
            &[7u8; 32],
        )
        .expect("signs");
        // Price moved by one cent after signing.
        let mut tampered = signed.clone();
        tampered.attestation.price_usd_cents += 1;
        assert!(
            verify_attestation(&tampered, &oracle_pubkey(), OBSERVED + 120, 86_400, None).is_err()
        );
        // A close relabelled as a TWAP (kind is inside the payload).
        let mut relabelled = signed.clone();
        relabelled.attestation.kind = PriceKind::Twap;
        relabelled.attestation.window_secs = 60;
        assert!(
            verify_attestation(&relabelled, &oracle_pubkey(), OBSERVED + 120, 86_400, None)
                .is_err()
        );
        // Expiry extended after signing.
        let mut extended = signed;
        extended.attestation.expires_at_unix += 86_400;
        assert!(
            verify_attestation(&extended, &oracle_pubkey(), OBSERVED + 120, 86_400, None).is_err()
        );
    }

    #[test]
    fn wrong_signer_is_rejected_even_with_a_valid_signature() {
        let mut other_bytes = [0u8; 32];
        other_bytes[31] = 4;
        let other = SecretKey::from_byte_array(other_bytes).unwrap();
        let signed = sign_attestation(spy_close(), &other, OBSERVED + 60, 86_400, &[7u8; 32])
            .expect("signs");
        // The signature is valid for its own key; the pin rejects it.
        assert!(
            verify_attestation(&signed, &oracle_pubkey(), OBSERVED + 120, 86_400, None).is_err()
        );
    }

    #[test]
    fn stale_expired_and_future_prices_never_sign_or_verify() {
        // Signing refuses a price older than the caller's max age.
        assert!(sign_attestation(
            spy_close(),
            &oracle_secret(),
            OBSERVED + 3_601,
            3_600,
            &[7u8; 32]
        )
        .is_err());
        // Signing refuses a future-dated price beyond the skew.
        assert!(sign_attestation(
            spy_close(),
            &oracle_secret(),
            OBSERVED - 3_600,
            86_400,
            &[7u8; 32]
        )
        .is_err());
        // Within the 60 s skew it signs.
        assert!(sign_attestation(
            spy_close(),
            &oracle_secret(),
            OBSERVED - 30,
            86_400,
            &[7u8; 32]
        )
        .is_ok());
        // Verification refuses after expiry even if max age allows.
        let signed = sign_attestation(
            spy_close(),
            &oracle_secret(),
            OBSERVED + 60,
            86_400,
            &[7u8; 32],
        )
        .expect("signs");
        assert!(verify_attestation(
            &signed,
            &oracle_pubkey(),
            OBSERVED + 86_401,
            7 * 86_400,
            None
        )
        .is_err());
        // Verification refuses a stale-but-unexpired price.
        assert!(
            verify_attestation(&signed, &oracle_pubkey(), OBSERVED + 7_200, 3_600, None).is_err()
        );
    }

    #[test]
    fn dispersion_cap_rejects_unknown_and_wide_dispersion() {
        // Single-source Phase 1: confidence 0 = unknown. A capped
        // policy must reject it, an uncapped one accepts.
        let signed = sign_attestation(
            spy_close(),
            &oracle_secret(),
            OBSERVED + 60,
            86_400,
            &[7u8; 32],
        )
        .expect("signs");
        assert!(
            verify_attestation(&signed, &oracle_pubkey(), OBSERVED + 120, 86_400, Some(100))
                .is_err()
        );
        // Known dispersion inside the cap passes; outside fails.
        let mut att = spy_close();
        att.confidence_bps = 25;
        let signed = sign_attestation(att, &oracle_secret(), OBSERVED + 60, 86_400, &[7u8; 32])
            .expect("signs");
        assert!(
            verify_attestation(&signed, &oracle_pubkey(), OBSERVED + 120, 86_400, Some(100))
                .is_ok()
        );
        assert!(
            verify_attestation(&signed, &oracle_pubkey(), OBSERVED + 120, 86_400, Some(10))
                .is_err()
        );
    }

    #[test]
    fn construction_rejects_invalid_attestations() {
        let base = |asset, price, conf, kind, window, source, obs, exp| {
            Attestation::new(asset, price, conf, kind, window, source, obs, exp)
        };
        // Asset outside the Phase 1 set (width is frozen; a new
        // asset is a listing decision, not a string).
        assert!(base("mEWZ", 1, 0, PriceKind::OfficialClose, 0, "finnhub", 1, 2).is_err());
        assert!(base("mSPY", 0, 0, PriceKind::OfficialClose, 0, "finnhub", 1, 2).is_err());
        assert!(base(
            "mSPY",
            1,
            10_001,
            PriceKind::OfficialClose,
            0,
            "finnhub",
            1,
            2
        )
        .is_err());
        // Kind/window consistency.
        assert!(base("mSPY", 1, 0, PriceKind::OfficialClose, 60, "finnhub", 1, 2).is_err());
        assert!(base("mSPY", 1, 0, PriceKind::Twap, 0, "finnhub", 1, 2).is_err());
        assert!(base("mAAPL", 35_405, 0, PriceKind::Twap, 60, "finnhub", 1, 2).is_ok());
        assert!(base("BTCUSD", 4_750_000, 0, PriceKind::Twap, 60, "kraken", 1, 2).is_ok());
        // BTC trades 24/7: no official close for the collateral leg.
        assert!(base(
            "BTCUSD",
            4_750_000,
            0,
            PriceKind::OfficialClose,
            0,
            "kraken",
            1,
            2
        )
        .is_err());
        // Source slug charset (no JSON-escaping ambiguity).
        assert!(base("mSPY", 1, 0, PriceKind::OfficialClose, 0, "Finnhub", 1, 2).is_err());
        assert!(base("mSPY", 1, 0, PriceKind::OfficialClose, 0, "a\"b", 1, 2).is_err());
        assert!(base("mSPY", 1, 0, PriceKind::OfficialClose, 0, "", 1, 2).is_err());
        // Expiry must follow observation.
        assert!(base("mSPY", 1, 0, PriceKind::OfficialClose, 0, "finnhub", 2, 2).is_err());
    }

    #[test]
    fn default_max_age_is_kind_aware() {
        // Official close: 96h, so a Friday close (~65.5h old at
        // Monday's open) verifies under the default policy.
        assert_eq!(default_max_age_secs(&spy_close()), 96 * 3_600);
        // TWAP: window + 300s grace (1-minute -> 6, 5-minute -> 10).
        let twap = |window| {
            Attestation::new(
                "BTCUSD",
                4_750_000,
                0,
                PriceKind::Twap,
                window,
                "kraken",
                OBSERVED,
                OBSERVED + 86_400,
            )
            .expect("valid TWAP")
        };
        assert_eq!(default_max_age_secs(&twap(60)), 360);
        assert_eq!(default_max_age_secs(&twap(300)), 600);
        // A weekend-old close signed and verified under the
        // default policy (expiry set to the same 96h bound).
        let mut att = spy_close();
        att.expires_at_unix = OBSERVED + OFFICIAL_CLOSE_MAX_AGE_SECS;
        let max_age = default_max_age_secs(&att);
        let signed = sign_attestation(
            att,
            &oracle_secret(),
            OBSERVED + 65 * 3_600,
            max_age,
            &[7u8; 32],
        )
        .expect("weekend close signs under default policy");
        verify_attestation(
            &signed,
            &oracle_pubkey(),
            OBSERVED + 65 * 3_600,
            max_age,
            None,
        )
        .expect("weekend close verifies under default policy");
        // One second past 96h it is stale (and expired) again.
        assert!(verify_attestation(
            &signed,
            &oracle_pubkey(),
            OBSERVED + OFFICIAL_CLOSE_MAX_AGE_SECS + 1,
            max_age,
            None,
        )
        .is_err());
    }

    #[test]
    fn twap_window_is_capped_at_spec_maximum() {
        // ORACLE_SPEC.md section 3: 60s / 300s windows only. The
        // freshness budget is window + grace, so an uncapped window
        // stretches it -- a 30-day "TWAP" would be usable for a
        // month. Construction refuses >300s; 300s is the boundary.
        let twap = |window| {
            Attestation::new(
                "BTCUSD",
                4_750_000,
                0,
                PriceKind::Twap,
                window,
                "kraken",
                OBSERVED,
                OBSERVED + 86_400,
            )
        };
        assert!(twap(300).is_ok());
        assert!(twap(301).is_err());
        assert!(twap(30 * 86_400).is_err());
        // Fields are public: a signed attestation mutated past the
        // cap (bypassing new) is refused at verification, on the
        // window rule itself, not merely on the broken signature.
        let signed = sign_attestation(
            twap(300).expect("valid TWAP"),
            &oracle_secret(),
            OBSERVED + 60,
            default_max_age_secs(&twap(300).expect("valid TWAP")),
            &[7u8; 32],
        )
        .expect("signs");
        let mut mutated = signed.clone();
        mutated.attestation.window_secs = 30 * 86_400;
        let err = verify_attestation(
            &mutated,
            &oracle_pubkey(),
            OBSERVED + 60,
            30 * 86_400 + TWAP_GRACE_SECS,
            None,
        )
        .expect_err("over-cap window refused");
        assert!(err.contains("exceeds"), "unexpected error: {err}");
    }

    #[test]
    fn max_age_cannot_widen_past_kind_aware_default() {
        // The default is the widest freshness budget, not a
        // suggestion: until 2026-12-12 an explicit max_age_secs
        // overrode it, so the equity leg's 96h budget verified a
        // 3-day-old BTC TWAP (long expiry does not bound age),
        // and a 365-day budget verified a month-old close.
        let btc_twap = Attestation::new(
            "BTCUSD",
            4_750_000,
            10,
            PriceKind::Twap,
            300,
            "kraken-coinbase",
            OBSERVED,
            OBSERVED + 10 * 86_400,
        )
        .expect("valid TWAP");
        let signed = sign_attestation(
            btc_twap,
            &oracle_secret(),
            OBSERVED + 60,
            96 * 3_600,
            &[7u8; 32],
        )
        .expect("fresh TWAP signs");
        // 3 days later, still inside expiry, budget 96h: stale
        // under the 600s kind-aware cap.
        let err = verify_attestation(
            &signed,
            &oracle_pubkey(),
            OBSERVED + 3 * 86_400,
            96 * 3_600,
            None,
        )
        .expect_err("days-old TWAP refused despite wide budget");
        assert!(err.contains("stale"), "unexpected error: {err}");
        // Signing a stale price under a wide budget refuses too.
        let mut close = spy_close();
        close.expires_at_unix = OBSERVED + 365 * 86_400;
        assert!(sign_attestation(
            close,
            &oracle_secret(),
            OBSERVED + 30 * 86_400,
            365 * 86_400,
            &[7u8; 32],
        )
        .is_err());
        // A tighter budget still tightens.
        assert!(verify_attestation(&signed, &oracle_pubkey(), OBSERVED + 120, 60, None,).is_err());
    }

    #[test]
    fn corroboration_uses_the_one_percent_rule() {
        // SPY close 72_436; a second source 0.50% away corroborates,
        // 1.50% away does not (ORACLE_SPEC.md sections 2 and 5).
        assert_eq!(deviation_bps(72_436, 72_436), 0);
        assert_eq!(deviation_bps(72_436, 72_798), 50);
        assert!(corroborated(72_436, 72_798, 100));
        assert!(!corroborated(72_436, 73_523, 100));
        assert!(!corroborated(72_436, 0, 100));
    }
}
