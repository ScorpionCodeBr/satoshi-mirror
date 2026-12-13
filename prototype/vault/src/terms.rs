//! Vault terms for the Satoshi Mirror Phase 1 qBTC prototype.
//!
//! Implements PHASE1_PLAN.md WP2 step 1 and WHITEPAPER.md section 3.5:
//! a vault locks BTC against a minted synthetic, at a target collateral
//! ratio, with 10 bps mint/redeem fees. All money math is integer
//! satoshi arithmetic — no floats — so the Rust vault reproduces
//! `simulate.py`'s `btc_to_lock` within 1 satoshi by construction.
//!
//! Reference values (simulate.py section (i), BTC/USD 47,500,
//! Class A target 180%):
//!   US$ 10,000 mint at 180%  -> 37,894,737 sats
//!   US$ 10 demo mint at 180% -> 37,895 sats
//!   US$ 100 demo mint        -> 378,947 sats
//!   1 mSPY (US$ 724.36)      -> 2,744,943 sats
//!   1 mAAPL (US$ 354.05)     -> 1,341,663 sats

use sha2::{Digest, Sha256};

/// Satoshis per BTC.
pub const SATS_PER_BTC: u64 = 100_000_000;
/// Basis-point denominator (10,000 bps = 100%).
pub const BPS_DENOM: u64 = 10_000;
/// Mint fee, 10 bps (WHITEPAPER.md section 3.5).
pub const MINT_FEE_BPS: u32 = 10;
/// Redeem fee, 10 bps (WHITEPAPER.md section 3.5).
pub const REDEEM_FEE_BPS: u32 = 10;
/// Class A target collateral ratio, 180% (ASSET_REGISTRY.md section 5).
pub const CLASS_A_TARGET_CR_BPS: u32 = 18_000;
/// Liquidation line, 150% (WHITEPAPER.md section 3.4).
pub const LIQUIDATION_CR_BPS: u32 = 15_000;
/// Dust floor for a vault lock, sats: the P2TR/P2WSH dust limit
/// (the same 330 `release.rs` already enforced for seizure
/// outputs, and nowhere else). Until 2026-12-13 a 1-cent mint
/// built valid terms locking 38 sats -- an output no standard
/// relay policy carries, so the vault could never be funded.
/// Relay-standardness floor, not an economic minimum. Mirrors
/// `ledger.py::MIN_VAULT_LOCK_SATS`.
pub const MIN_VAULT_LOCK_SATS: u64 = 330;
/// Ceiling for a vault lock, sats: Bitcoin's MAX_MONEY (21M BTC).
/// The dust floor's mirror image -- until 2026-12-13 there was no
/// ceiling, so a large mint at a low BTC price built terms locking
/// many times the total supply, and `lock_sats` truncated its u128
/// result into u64, so the Rust terms could name a different lock
/// amount than the Python ledger for the same inputs. Mirrors
/// `ledger.py::MAX_VAULT_LOCK_SATS`.
pub const MAX_VAULT_LOCK_SATS: u64 = 21_000_000 * SATS_PER_BTC;

/// BTC to lock, in satoshis, for a mint of `minted_value_usd_cents`
/// at collateral ratio `cr_bps` when BTC trades at
/// `btc_price_usd_cents` per BTC.
///
/// Mirrors `simulate.py`'s `btc_to_lock(value_usd, cr) =
/// value_usd * cr / BTC_USD`, rounded to the nearest satoshi
/// (ties round up). All intermediate math is `u128`, so no
/// overflow for any realistic mint size.
fn lock_sats_u128(minted_value_usd_cents: u64, cr_bps: u32, btc_price_usd_cents: u64) -> u128 {
    assert!(btc_price_usd_cents > 0, "BTC price must be positive");
    let num = minted_value_usd_cents as u128 * cr_bps as u128 * SATS_PER_BTC as u128;
    let den = BPS_DENOM as u128 * btc_price_usd_cents as u128;
    // Round half up: (num + den/2) / den.
    (num + den / 2) / den
}

pub fn lock_sats(minted_value_usd_cents: u64, cr_bps: u32, btc_price_usd_cents: u64) -> u64 {
    let lock = lock_sats_u128(minted_value_usd_cents, cr_bps, btc_price_usd_cents);
    // Never truncate: a lock above MAX_MONEY cannot exist as an
    // output, and wrapping it into u64 would silently name a
    // different (fundable-looking) amount. VaultTerms::new turns
    // the same condition into an Err instead of panicking.
    assert!(
        lock <= MAX_VAULT_LOCK_SATS as u128,
        "required lock {lock} sats exceeds MAX_MONEY ({MAX_VAULT_LOCK_SATS} sats)"
    );
    lock as u64
}

/// BTC released on burn, in satoshis: the lock minus the redeem fee
/// (`redeem_fee_bps`, default [`REDEEM_FEE_BPS`]), rounded to the
/// nearest satoshi. The vault address is never reused, so the
/// release goes to the user's address in full (PHASE1_PLAN.md WP2).
pub fn release_sats(lock_sats: u64, redeem_fee_bps: u32) -> u64 {
    assert!(redeem_fee_bps < BPS_DENOM as u32, "fee must be below 100%");
    let num = lock_sats as u128 * (BPS_DENOM as u128 - redeem_fee_bps as u128);
    let den = BPS_DENOM as u128;
    ((num + den / 2) / den) as u64
}

/// Collateral ratio after a BTC move and a mirrored-asset move, in
/// basis points. Mirrors `simulate.py`'s
/// `cr_after(cr0, btc_move, asset_move) = cr0 * (1 + btc_move) /
/// (1 + asset_move)`. Moves are signed basis points
/// (e.g. BTC -25% = -2500, asset +10% = +1000).
///
/// WHITEPAPER.md section 3.4 rows: a 200% position after BTC -25%
/// flat is exactly 150% (the liquidation line); after BTC -50% with
/// the asset +10% it is 90.91% (undercollateralized).
pub fn cr_after_bps(cr0_bps: u32, btc_move_bps: i32, asset_move_bps: i32) -> u32 {
    let btc_factor = BPS_DENOM as i128 + btc_move_bps as i128;
    let asset_factor = BPS_DENOM as i128 + asset_move_bps as i128;
    assert!(btc_factor > 0, "BTC move below -100% is impossible");
    assert!(asset_factor > 0, "asset move below -100% is impossible");
    let num = cr0_bps as i128 * btc_factor;
    // Round half up.
    ((num + asset_factor / 2) / asset_factor) as u32
}

/// Largest flat-asset BTC drop, in basis points, a position at
/// `cr_bps` survives before hitting the liquidation line
/// `liq_bps`. Mirrors `simulate.py`'s
/// `max_survivable_btc_drop(cr0, liq) = 1 - liq / cr0`.
/// A 180% position against a 150% line survives a 16.67% drop.
pub fn max_survivable_drop_bps(cr_bps: u32, liq_bps: u32) -> u32 {
    assert!(
        cr_bps > liq_bps,
        "collateral ratio must exceed the liquidation line"
    );
    let num = BPS_DENOM as u128 * (cr_bps as u128 - liq_bps as u128);
    ((num + (cr_bps as u128) / 2) / cr_bps as u128) as u32
}

/// Domain separator for the canonical vault-id encoding. The Python
/// ledger (`prototype/ledger.py::derive_vault_id`) uses the identical
/// bytes; a golden-vector test in each language pins the agreement,
/// so one id names the Rust vault terms and the ledger row (WP5).
pub const VAULT_ID_DOMAIN: &[u8] = b"SATOSHI-MIRROR/VAULT-ID/v1";
/// Length of the per-vault uniqueness nonce, in bytes. Two otherwise
/// identical proposals in the same second must not collide (and must
/// never silently overwrite each other in the ledger), so the nonce
/// is part of the terms, chosen by the proposer and recorded with
/// the vault; 16 random bytes make accidental reuse negligible.
pub const VAULT_NONCE_BYTES: usize = 16;

/// Derive the canonical vault id:
/// `sha256(domain || user_pubkey:33 || u8(asset_len) || asset ||
/// minted_value_usd_cents:u64be || collateral_ratio_bps:u32be ||
/// btc_price_usd_cents:u64be || lock_sats:u64be ||
/// created_at_unix:u64be || nonce:16)`.
///
/// Every term field is bound — the earlier encoding omitted the
/// collateral ratio, BTC price and lock amount, so two economically
/// different vaults could share an id — and the asset is
/// length-prefixed so field boundaries cannot shift. The lock amount
/// is derived from value/ratio/price, so binding it is redundant
/// arithmetic but makes the id commit to the exact satoshis locked.
#[allow(clippy::too_many_arguments)]
pub fn derive_vault_id(
    user_pubkey: &[u8; 33],
    asset: &str,
    minted_value_usd_cents: u64,
    collateral_ratio_bps: u32,
    btc_price_usd_cents: u64,
    lock_sats: u64,
    created_at_unix: u64,
    nonce: &[u8; VAULT_NONCE_BYTES],
) -> [u8; 32] {
    let mut hasher = Sha256::new();
    hasher.update(VAULT_ID_DOMAIN);
    hasher.update(user_pubkey);
    hasher.update([asset.len() as u8]);
    hasher.update(asset.as_bytes());
    hasher.update(minted_value_usd_cents.to_be_bytes());
    hasher.update(collateral_ratio_bps.to_be_bytes());
    hasher.update(btc_price_usd_cents.to_be_bytes());
    hasher.update(lock_sats.to_be_bytes());
    hasher.update(created_at_unix.to_be_bytes());
    hasher.update(nonce);
    hasher.finalize().into()
}

/// The terms of one qBTC vault (PHASE1_PLAN.md WP2 step 1).
/// `vault_id` is [`derive_vault_id`] over every field below plus
/// the owner key and nonce.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct VaultTerms {
    /// Deterministic vault identifier (see [`derive_vault_id`]).
    pub vault_id: [u8; 32],
    /// Owner's 33-byte compressed public key.
    pub user_pubkey: [u8; 33],
    /// Per-vault uniqueness nonce (see [`VAULT_NONCE_BYTES`]).
    pub nonce: [u8; VAULT_NONCE_BYTES],
    /// Mirrored asset, e.g. "mSPY" or "mAAPL".
    pub asset: String,
    /// Synthetic value minted, in USD cents.
    pub minted_value_usd_cents: u64,
    /// Target collateral ratio, in basis points.
    pub collateral_ratio_bps: u32,
    /// BTC price at mint time, in USD cents per BTC.
    pub btc_price_usd_cents: u64,
    /// BTC locked, in satoshis (computed from the fields above).
    pub lock_sats: u64,
    /// Unix creation time.
    pub created_at_unix: u64,
}

impl VaultTerms {
    /// Build terms, validating the inputs and deriving `vault_id`
    /// and `lock_sats`. `user_pubkey_hex` must be a 33-byte
    /// compressed public key as 66 hex characters; `nonce_hex` the
    /// 16-byte uniqueness nonce as 32 hex characters.
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        asset: &str,
        minted_value_usd_cents: u64,
        collateral_ratio_bps: u32,
        btc_price_usd_cents: u64,
        created_at_unix: u64,
        user_pubkey_hex: &str,
        nonce_hex: &str,
    ) -> Result<Self, String> {
        if asset.is_empty() || asset.len() > u8::MAX as usize {
            return Err("asset must be 1..=255 bytes".to_string());
        }
        if minted_value_usd_cents == 0 {
            return Err("minted value must be positive".to_string());
        }
        if btc_price_usd_cents == 0 {
            return Err("BTC price must be positive".to_string());
        }
        // The Class A target is a floor, not a suggestion: both
        // Phase 1 assets are Class A (WHITEPAPER.md section 3.4,
        // 180% target / 150% line). Until 2026-12-12 any ratio
        // above the line built valid terms, so a 151% vault
        // locked 31,789 sats for the US$ 10 demo mint instead of
        // 37,895 -- a 1-point buffer the class pricing never
        // agreed to. Mirrors ledger.py::Ledger::propose; a
        // higher ratio stays legal (the WP6 demo uses 200%).
        if collateral_ratio_bps < CLASS_A_TARGET_CR_BPS {
            return Err(format!(
                "collateral ratio {collateral_ratio_bps} bps is below the Class A target {CLASS_A_TARGET_CR_BPS} bps (WHITEPAPER.md section 3.4); Phase 1 assets are Class A and the buffer is not negotiable at propose time"
            ));
        }
        let pubkey_bytes =
            hex::decode(user_pubkey_hex).map_err(|e| format!("user pubkey is not hex: {e}"))?;
        if pubkey_bytes.len() != 33 || !matches!(pubkey_bytes[0], 0x02 | 0x03) {
            return Err(format!(
                "user pubkey must be 33 compressed bytes (02/03 prefix), got {} bytes",
                pubkey_bytes.len()
            ));
        }
        let mut user_pubkey = [0u8; 33];
        user_pubkey.copy_from_slice(&pubkey_bytes);
        let nonce_bytes =
            hex::decode(nonce_hex).map_err(|e| format!("vault nonce is not hex: {e}"))?;
        if nonce_bytes.len() != VAULT_NONCE_BYTES {
            return Err(format!(
                "vault nonce must be {VAULT_NONCE_BYTES} bytes, got {}",
                nonce_bytes.len()
            ));
        }
        let mut nonce = [0u8; VAULT_NONCE_BYTES];
        nonce.copy_from_slice(&nonce_bytes);
        let lock_u128 = lock_sats_u128(
            minted_value_usd_cents,
            collateral_ratio_bps,
            btc_price_usd_cents,
        );
        if lock_u128 > MAX_VAULT_LOCK_SATS as u128 {
            return Err(format!(
                "required lock {lock_u128} sats exceeds Bitcoin's MAX_MONEY ({MAX_VAULT_LOCK_SATS} sats, 21M BTC); no output can ever fund this vault (mint a smaller value)"
            ));
        }
        let lock = lock_u128 as u64;
        if lock < MIN_VAULT_LOCK_SATS {
            return Err(format!(
                "required lock {lock} sats is below the {MIN_VAULT_LOCK_SATS}-sat P2TR/P2WSH dust floor; a dust vault output is non-standard to relay, so this vault could never be funded (mint a larger value)"
            ));
        }
        let vault_id = derive_vault_id(
            &user_pubkey,
            asset,
            minted_value_usd_cents,
            collateral_ratio_bps,
            btc_price_usd_cents,
            lock,
            created_at_unix,
            &nonce,
        );
        Ok(Self {
            vault_id,
            user_pubkey,
            nonce,
            asset: asset.to_string(),
            minted_value_usd_cents,
            collateral_ratio_bps,
            btc_price_usd_cents,
            lock_sats: lock,
            created_at_unix,
        })
    }

    /// BTC released when this vault's position is burned, in
    /// satoshis (lock minus the 10 bps redeem fee).
    pub fn release_sats(&self) -> u64 {
        release_sats(self.lock_sats, REDEEM_FEE_BPS)
    }

    /// Collateral ratio after a move, in basis points, for this
    /// vault's target ratio.
    pub fn cr_after_bps(&self, btc_move_bps: i32, asset_move_bps: i32) -> u32 {
        cr_after_bps(self.collateral_ratio_bps, btc_move_bps, asset_move_bps)
    }

    /// Largest flat-asset BTC drop, in basis points, this vault
    /// survives before liquidation.
    pub fn max_survivable_drop_bps(&self) -> u32 {
        max_survivable_drop_bps(self.collateral_ratio_bps, LIQUIDATION_CR_BPS)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    // BTC/USD 47,500.00, the live level used by simulate.py section (i).
    const BTC_USD_CENTS: u64 = 4_750_000;
    // A fixed compressed test public key (generator point).
    const TEST_PUBKEY_HEX: &str =
        "0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798";
    // Fixed test nonce 00 01 .. 0f (golden vault-id vector below).
    const TEST_NONCE_HEX: &str = "000102030405060708090a0b0c0d0e0f";

    #[test]
    fn canonical_mint_locks_37894737_sats() {
        // simulate.py: btc_to_sats(btc_to_lock(10_000.0, 1.80)) == 37_894_737
        assert_eq!(lock_sats(1_000_000, 18_000, BTC_USD_CENTS), 37_894_737);
    }

    #[test]
    fn demo_mints_match_simulate_py() {
        // US$ 10 demo mint: 37,895 sats; US$ 100: 378,947 sats.
        assert_eq!(lock_sats(1_000, 18_000, BTC_USD_CENTS), 37_895);
        assert_eq!(lock_sats(10_000, 18_000, BTC_USD_CENTS), 378_947);
    }

    #[test]
    fn one_whole_share_locks_match_simulate_py() {
        // 1 mSPY at the live 8 Dec close (US$ 724.36): 2,744,943 sats.
        assert_eq!(lock_sats(72_436, 18_000, BTC_USD_CENTS), 2_744_943);
        // 1 mAAPL (US$ 354.05): 1,341,663 sats.
        assert_eq!(lock_sats(35_405, 18_000, BTC_USD_CENTS), 1_341_663);
    }

    #[test]
    fn generic_200_percent_example() {
        // WHITEPAPER.md section 3.5: US$ 10,000 at 200% locks 0.421053 BTC.
        assert_eq!(lock_sats(1_000_000, 20_000, BTC_USD_CENTS), 42_105_263);
    }

    #[test]
    fn survival_rows_match_whitepaper_3_4() {
        // 200% after BTC -25% flat: exactly 150% (the line).
        assert_eq!(cr_after_bps(20_000, -2_500, 0), 15_000);
        // 200% after BTC -50% with the asset +10%: 90.91%.
        assert_eq!(cr_after_bps(20_000, -5_000, 1_000), 9_091);
        // A 200% position survives a 25% flat BTC drop.
        assert_eq!(max_survivable_drop_bps(20_000, 15_000), 2_500);
        // A 180% position survives a 16.67% flat BTC drop.
        assert_eq!(max_survivable_drop_bps(18_000, 15_000), 1_667);
    }

    #[test]
    fn redeem_fee_is_10_bps() {
        // Demo mint release: 37,895 sats minus 10 bps = 37,857 sats.
        assert_eq!(release_sats(37_895, REDEEM_FEE_BPS), 37_857);
        // Canonical mint release: 37,894,737 minus 10 bps = 37,856,842 sats.
        assert_eq!(release_sats(37_894_737, REDEEM_FEE_BPS), 37_856_842);
    }

    #[test]
    fn vault_terms_derive_lock_and_id() {
        let terms = VaultTerms::new(
            "mSPY",
            1_000,
            18_000,
            BTC_USD_CENTS,
            1_766_000_000,
            TEST_PUBKEY_HEX,
            TEST_NONCE_HEX,
        )
        .expect("valid terms");
        assert_eq!(terms.lock_sats, 37_895);
        assert_eq!(terms.release_sats(), 37_857);
        assert_eq!(terms.cr_after_bps(-2_500, 0), 13_500);
        assert_eq!(terms.max_survivable_drop_bps(), 1_667);
        // Same inputs -> same id; different asset -> different id.
        let same = VaultTerms::new(
            "mSPY",
            1_000,
            18_000,
            BTC_USD_CENTS,
            1_766_000_000,
            TEST_PUBKEY_HEX,
            TEST_NONCE_HEX,
        )
        .expect("valid terms");
        assert_eq!(terms.vault_id, same.vault_id);
        let other = VaultTerms::new(
            "mAAPL",
            1_000,
            18_000,
            BTC_USD_CENTS,
            1_766_000_000,
            TEST_PUBKEY_HEX,
            TEST_NONCE_HEX,
        )
        .expect("valid terms");
        assert_ne!(terms.vault_id, other.vault_id);
        // Golden vector: the Python ledger's derive_vault_id pins
        // the identical hex for these exact terms (demo mint,
        // generator pubkey, nonce 00..0f), so the two languages
        // cannot drift apart silently.
        assert_eq!(
            hex::encode(terms.vault_id),
            "64e16ceac59e5875e4301afe90b3846f01747c62187636dfe7917bd7b8e16e1f"
        );
    }

    #[test]
    fn vault_id_binds_every_term_and_the_nonce() {
        let base = VaultTerms::new(
            "mSPY",
            1_000,
            18_000,
            BTC_USD_CENTS,
            1_766_000_000,
            TEST_PUBKEY_HEX,
            TEST_NONCE_HEX,
        )
        .expect("valid terms");
        // One field changed at a time — including the collateral
        // ratio and BTC price the old encoding omitted, and the
        // nonce that keeps identical same-second proposals distinct.
        let variants = [
            VaultTerms::new(
                "mSPY",
                1_000,
                20_000,
                BTC_USD_CENTS,
                1_766_000_000,
                TEST_PUBKEY_HEX,
                TEST_NONCE_HEX,
            ),
            VaultTerms::new(
                "mSPY",
                1_000,
                18_000,
                4_800_000,
                1_766_000_000,
                TEST_PUBKEY_HEX,
                TEST_NONCE_HEX,
            ),
            VaultTerms::new(
                "mSPY",
                1_000,
                18_000,
                BTC_USD_CENTS,
                1_766_000_000,
                TEST_PUBKEY_HEX,
                "0f0e0d0c0b0a09080706050403020100",
            ),
            // Same x-coordinate, odd-y owner key: a different owner.
            VaultTerms::new(
                "mSPY",
                1_000,
                18_000,
                BTC_USD_CENTS,
                1_766_000_000,
                "0379be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798",
                TEST_NONCE_HEX,
            ),
        ];
        for variant in variants {
            let variant = variant.expect("valid variant terms");
            assert_ne!(variant.vault_id, base.vault_id);
        }
        // Malformed nonce / non-compressed-prefix key are refused.
        assert!(VaultTerms::new(
            "mSPY",
            1_000,
            18_000,
            BTC_USD_CENTS,
            0,
            TEST_PUBKEY_HEX,
            "00"
        )
        .is_err());
        assert!(VaultTerms::new(
            "mSPY",
            1_000,
            18_000,
            BTC_USD_CENTS,
            0,
            "0479be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798",
            TEST_NONCE_HEX
        )
        .is_err());
    }

    #[test]
    fn vault_terms_reject_bad_inputs() {
        assert!(VaultTerms::new(
            "",
            1_000,
            18_000,
            BTC_USD_CENTS,
            0,
            TEST_PUBKEY_HEX,
            TEST_NONCE_HEX
        )
        .is_err());
        assert!(VaultTerms::new(
            "mSPY",
            0,
            18_000,
            BTC_USD_CENTS,
            0,
            TEST_PUBKEY_HEX,
            TEST_NONCE_HEX
        )
        .is_err());
        assert!(
            VaultTerms::new("mSPY", 1_000, 18_000, 0, 0, TEST_PUBKEY_HEX, TEST_NONCE_HEX).is_err()
        );
        // At the liquidation line: no buffer, rejected.
        assert!(VaultTerms::new(
            "mSPY",
            1_000,
            15_000,
            BTC_USD_CENTS,
            0,
            TEST_PUBKEY_HEX,
            TEST_NONCE_HEX
        )
        .is_err());
        // Above the line but below the Class A target: the
        // 180% target is a floor (a 151% vault would lock
        // 31,789 sats for the demo mint instead of 37,895).
        for cr in [15_100, 17_999] {
            assert!(VaultTerms::new(
                "mSPY",
                1_000,
                cr,
                BTC_USD_CENTS,
                0,
                TEST_PUBKEY_HEX,
                TEST_NONCE_HEX
            )
            .is_err());
        }
        // At the target and above it (WP6 uses 200%) is fine.
        for cr in [CLASS_A_TARGET_CR_BPS, 20_000] {
            assert!(VaultTerms::new(
                "mSPY",
                1_000,
                cr,
                BTC_USD_CENTS,
                0,
                TEST_PUBKEY_HEX,
                TEST_NONCE_HEX
            )
            .is_ok());
        }
        // Dust lock rejected: a 1-cent mint at the demo BTC price
        // locks 38 sats, below the P2TR/P2WSH dust floor -- an
        // output no standard relay policy carries.
        let err = VaultTerms::new(
            "mSPY",
            1,
            18_000,
            BTC_USD_CENTS,
            0,
            TEST_PUBKEY_HEX,
            TEST_NONCE_HEX,
        )
        .expect_err("dust lock must be refused");
        assert!(err.contains("dust floor"), "{err}");
        // MAX_MONEY ceiling, the dust floor's mirror image: at
        // BTC US$ 1,800,000 and 180% CR each minted cent locks
        // exactly 1 sat, so MAX_MONEY builds and MAX_MONEY + 1
        // refuses instead of truncating into u64.
        let at_ceiling = VaultTerms::new(
            "mSPY",
            MAX_VAULT_LOCK_SATS,
            18_000,
            180_000_000,
            0,
            TEST_PUBKEY_HEX,
            TEST_NONCE_HEX,
        )
        .expect("MAX_MONEY lock is the boundary");
        assert_eq!(at_ceiling.lock_sats, MAX_VAULT_LOCK_SATS);
        let err = VaultTerms::new(
            "mSPY",
            MAX_VAULT_LOCK_SATS + 1,
            18_000,
            180_000_000,
            0,
            TEST_PUBKEY_HEX,
            TEST_NONCE_HEX,
        )
        .expect_err("over-MAX_MONEY lock must be refused");
        assert!(err.contains("MAX_MONEY"), "{err}");
        // Uncompressed (65-byte) key rejected.
        let uncompressed = "04".to_string()
            + &"79be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798".repeat(2);
        assert!(VaultTerms::new(
            "mSPY",
            1_000,
            18_000,
            BTC_USD_CENTS,
            0,
            &uncompressed,
            TEST_NONCE_HEX
        )
        .is_err());
    }
}
