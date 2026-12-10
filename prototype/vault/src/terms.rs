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

/// BTC to lock, in satoshis, for a mint of `minted_value_usd_cents`
/// at collateral ratio `cr_bps` when BTC trades at
/// `btc_price_usd_cents` per BTC.
///
/// Mirrors `simulate.py`'s `btc_to_lock(value_usd, cr) =
/// value_usd * cr / BTC_USD`, rounded to the nearest satoshi
/// (ties round up). All intermediate math is `u128`, so no
/// overflow for any realistic mint size.
pub fn lock_sats(minted_value_usd_cents: u64, cr_bps: u32, btc_price_usd_cents: u64) -> u64 {
    assert!(btc_price_usd_cents > 0, "BTC price must be positive");
    let num = minted_value_usd_cents as u128 * cr_bps as u128 * SATS_PER_BTC as u128;
    let den = BPS_DENOM as u128 * btc_price_usd_cents as u128;
    // Round half up: (num + den/2) / den.
    ((num + den / 2) / den) as u64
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

/// The terms of one qBTC vault (PHASE1_PLAN.md WP2 step 1).
///
/// `vault_id = sha256(user_pubkey || asset || minted_value ||
/// created_at)` over the canonical byte encoding: 33-byte compressed
/// user public key, asset symbol bytes, minted value in USD cents
/// as big-endian u64, creation time as big-endian u64.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct VaultTerms {
    /// Deterministic vault identifier (see above).
    pub vault_id: [u8; 32],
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
    /// compressed public key as 66 hex characters.
    pub fn new(
        asset: &str,
        minted_value_usd_cents: u64,
        collateral_ratio_bps: u32,
        btc_price_usd_cents: u64,
        created_at_unix: u64,
        user_pubkey_hex: &str,
    ) -> Result<Self, String> {
        if asset.is_empty() {
            return Err("asset must not be empty".to_string());
        }
        if minted_value_usd_cents == 0 {
            return Err("minted value must be positive".to_string());
        }
        if btc_price_usd_cents == 0 {
            return Err("BTC price must be positive".to_string());
        }
        if collateral_ratio_bps <= LIQUIDATION_CR_BPS {
            return Err(format!(
                "collateral ratio {collateral_ratio_bps} bps must exceed the liquidation line {LIQUIDATION_CR_BPS} bps"
            ));
        }
        let pubkey =
            hex::decode(user_pubkey_hex).map_err(|e| format!("user pubkey is not hex: {e}"))?;
        if pubkey.len() != 33 {
            return Err(format!(
                "user pubkey must be 33 compressed bytes, got {}",
                pubkey.len()
            ));
        }
        let lock = lock_sats(
            minted_value_usd_cents,
            collateral_ratio_bps,
            btc_price_usd_cents,
        );
        let mut hasher = Sha256::new();
        hasher.update(pubkey);
        hasher.update(asset.as_bytes());
        hasher.update(minted_value_usd_cents.to_be_bytes());
        hasher.update(created_at_unix.to_be_bytes());
        let vault_id: [u8; 32] = hasher.finalize().into();
        Ok(Self {
            vault_id,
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
        )
        .expect("valid terms");
        assert_ne!(terms.vault_id, other.vault_id);
    }

    #[test]
    fn vault_terms_reject_bad_inputs() {
        assert!(VaultTerms::new("", 1_000, 18_000, BTC_USD_CENTS, 0, TEST_PUBKEY_HEX).is_err());
        assert!(VaultTerms::new("mSPY", 0, 18_000, BTC_USD_CENTS, 0, TEST_PUBKEY_HEX).is_err());
        assert!(VaultTerms::new("mSPY", 1_000, 18_000, 0, 0, TEST_PUBKEY_HEX).is_err());
        // At the liquidation line: no buffer, rejected.
        assert!(VaultTerms::new("mSPY", 1_000, 15_000, BTC_USD_CENTS, 0, TEST_PUBKEY_HEX).is_err());
        // Uncompressed (65-byte) key rejected.
        let uncompressed = "04".to_string()
            + &"79be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798".repeat(2);
        assert!(VaultTerms::new("mSPY", 1_000, 18_000, BTC_USD_CENTS, 0, &uncompressed).is_err());
    }
}
