//! ML-DSA-65 hybrid authorisation half (PHASE1_PLAN.md WP2 step 4).
//!
//! Satoshi Mirror mints and burns are authorised by two signatures:
//! a Schnorr/MuSig2 signature, which L1 can verify, and an ML-DSA-65
//! signature (NIST FIPS 204), which in Phase 1 is generated and
//! verified **off-chain** by the CLI and recorded alongside the mint
//! — no L1 spend can verify it until Bitcoin adopts a post-quantum
//! signature opcode (see `research/sota-quantum-custody.md` §2.5 and
//! QUANTUM_WRAP_SPEC.md §4). The ledger refuses a mint without a
//! valid ML-DSA-65 signature even though L1 cannot check it yet; the
//! rollup verifies it in Phase 2.
//!
//! The implementation is the RustCrypto `ml-dsa` 0.1.3 crate (FIPS 204
//! ML-DSA-65: 32-byte seed, 1,952-byte public key, 3,309-byte
//! signature). It is pinned against the independent Wycheproof test
//! vectors (`mldsa_65_sign_seed_test.json`, C2SP/Wycheproof): the
//! keygen and deterministic signing of this module reproduce vector
//! tcId 1 exactly (seed `2a…2a`, message `"Hello world"`).
//!
//! Key handling: a keypair is fully determined by its 32-byte seed
//! (FIPS 204 Algorithm 6 keygen). The seed is the portable secret —
//! the CLI stores it, the verifying key is derived from it, and the
//! signing key is rebuilt from it whenever a signature is needed.
//! Test keys in this file use fixed public seeds; they hold no value.
//!
//! The signed message is a 32-byte SHA-256 digest of a canonical
//! encoding of the vault terms, so a verifier recomputes the message
//! from the terms alone and the signature binds every term field:
//! minting a different asset, value, collateral ratio, BTC price, or
//! lock amount needs a different signature. The burn authorisation
//! binds the vault id and the release amount; the release destination
//! is bound separately by the Schnorr signature over the BIP 341
//! sighash of the release transaction (`release.rs`), not by this
//! message.

use ml_dsa::signature::{SignatureEncoding, Signer, Verifier};
use ml_dsa::{Keypair, MlDsa65, Signature, SigningKey, VerifyingKey};
use sha2::{Digest, Sha256};

use crate::terms::VaultTerms;

/// ML-DSA-65 public-key size, in bytes (FIPS 204 Table 2).
pub const ML_DSA_65_PUBLIC_KEY_BYTES: usize = 1952;
/// ML-DSA-65 signature size, in bytes (FIPS 204 Table 2).
pub const ML_DSA_65_SIGNATURE_BYTES: usize = 3309;
/// ML-DSA-65 seed size, in bytes — the whole keypair derives from it
/// (FIPS 204 Algorithm 6).
pub const ML_DSA_65_SEED_BYTES: usize = 32;

/// Domain separator for the mint authorisation message.
const MINT_DOMAIN: &[u8] = b"SATOSHI-MIRROR/ML-DSA-65/MINT/v1";
/// Domain separator for the burn authorisation message.
const BURN_DOMAIN: &[u8] = b"SATOSHI-MIRROR/ML-DSA-65/BURN/v1";

/// An ML-DSA-65 keypair, held by its 32-byte seed.
///
/// The seed is the secret: `SigningKey::from_seed` (FIPS 204
/// Algorithm 6) derives the signing key deterministically from it,
/// and the verifying key derives from the signing key. There is no
/// separate stored private key — rebuilding from the seed gives the
/// same keypair every time.
#[derive(Clone)]
pub struct PqcKeypair {
    signing_key: SigningKey<MlDsa65>,
}

impl PqcKeypair {
    /// Build the keypair from a 32-byte seed (FIPS 204 keygen).
    pub fn from_seed(seed: &[u8; ML_DSA_65_SEED_BYTES]) -> Self {
        Self {
            signing_key: SigningKey::<MlDsa65>::from_seed(&(*seed).into()),
        }
    }

    /// The seed this keypair derives from. This is key material:
    /// anyone holding it can sign as this keypair.
    pub fn seed_bytes(&self) -> [u8; ML_DSA_65_SEED_BYTES] {
        let seed = self.signing_key.as_seed();
        let mut out = [0u8; ML_DSA_65_SEED_BYTES];
        out.copy_from_slice(seed.as_slice());
        out
    }

    /// The verifying (public) key for this keypair.
    pub fn verifying_key(&self) -> PqcVerifyingKey {
        PqcVerifyingKey {
            verifying_key: self.signing_key.verifying_key(),
        }
    }

    /// Sign a message deterministically (FIPS 204 deterministic
    /// signing, empty context — the same key and message always give
    /// the same signature, which is what the Wycheproof vector pins).
    pub fn sign(&self, message: &[u8]) -> PqcSignature {
        let signature = self.signing_key.sign(message);
        PqcSignature::from_encoded(signature)
    }
}

/// An ML-DSA-65 verifying (public) key.
#[derive(Clone, Debug, PartialEq)]
pub struct PqcVerifyingKey {
    verifying_key: VerifyingKey<MlDsa65>,
}

impl PqcVerifyingKey {
    /// Decode a verifying key from its 1,952-byte FIPS 204 encoding.
    ///
    /// The crate's decode enforces the length (via the array type)
    /// but does not validate the key contents — a malformed key
    /// simply fails every verification, which is the check that
    /// matters here.
    pub fn from_bytes(bytes: &[u8; ML_DSA_65_PUBLIC_KEY_BYTES]) -> Self {
        let encoded = ml_dsa::EncodedVerifyingKey::<MlDsa65>::try_from(bytes.as_slice())
            .expect("1952-byte slice is a valid encoded verifying key");
        Self {
            verifying_key: VerifyingKey::<MlDsa65>::decode(&encoded),
        }
    }

    /// The 1,952-byte FIPS 204 encoding of this key.
    pub fn as_bytes(&self) -> [u8; ML_DSA_65_PUBLIC_KEY_BYTES] {
        let encoded = self.verifying_key.encode();
        let mut out = [0u8; ML_DSA_65_PUBLIC_KEY_BYTES];
        out.copy_from_slice(encoded.as_slice());
        out
    }

    /// Verify a signature over a message. Returns false for a bad
    /// signature, a bad message, or a key that is not this one.
    pub fn verify(&self, message: &[u8], signature: &PqcSignature) -> bool {
        self.verifying_key.verify(message, &signature.inner).is_ok()
    }
}

/// An ML-DSA-65 signature (3,309 bytes, FIPS 204).
#[derive(Clone, Debug, PartialEq)]
pub struct PqcSignature {
    inner: Signature<MlDsa65>,
}

impl PqcSignature {
    fn from_encoded(signature: Signature<MlDsa65>) -> Self {
        Self { inner: signature }
    }

    /// Decode a signature from its 3,309-byte FIPS 204 encoding.
    /// Returns `None` if the encoding is invalid (out-of-range
    /// coefficients or a malformed hint).
    pub fn from_bytes(bytes: &[u8; ML_DSA_65_SIGNATURE_BYTES]) -> Option<Self> {
        let encoded = ml_dsa::EncodedSignature::<MlDsa65>::try_from(bytes.as_slice()).ok()?;
        let inner = Signature::<MlDsa65>::decode(&encoded)?;
        Some(Self { inner })
    }

    /// The 3,309-byte FIPS 204 encoding of this signature.
    pub fn as_bytes(&self) -> [u8; ML_DSA_65_SIGNATURE_BYTES] {
        let encoded = self.inner.to_bytes();
        let mut out = [0u8; ML_DSA_65_SIGNATURE_BYTES];
        out.copy_from_slice(encoded.as_slice());
        out
    }
}

/// The mint authorisation message for a vault: the SHA-256 digest of
/// the canonical encoding
/// `domain || u8(asset_len) || asset || minted_value_usd_cents:u64be
/// || collateral_ratio_bps:u32be || btc_price_usd_cents:u64be
/// || lock_sats:u64be || created_at_unix:u64be`,
/// prefixed by the vault id (32 bytes) right after the domain.
///
/// A signature over this digest binds the vault id and every term
/// field: changing any of them changes the message, so the signature
/// no longer verifies.
pub fn mint_authorisation_message(terms: &VaultTerms) -> [u8; 32] {
    let mut hasher = Sha256::new();
    hasher.update(MINT_DOMAIN);
    hasher.update(terms.vault_id);
    hasher.update([terms.asset.len() as u8]);
    hasher.update(terms.asset.as_bytes());
    hasher.update(terms.minted_value_usd_cents.to_be_bytes());
    hasher.update(terms.collateral_ratio_bps.to_be_bytes());
    hasher.update(terms.btc_price_usd_cents.to_be_bytes());
    hasher.update(terms.lock_sats.to_be_bytes());
    hasher.update(terms.created_at_unix.to_be_bytes());
    hasher.finalize().into()
}

/// The burn authorisation message for a vault: the SHA-256 digest of
/// `domain || vault_id || release_sats:u64be`.
///
/// It binds the vault and the exact amount the burn releases. It
/// deliberately does not bind the release destination — that is
/// bound by the Schnorr signature over the BIP 341 sighash of the
/// release transaction (`release.rs`), which covers the outputs.
pub fn burn_authorisation_message(terms: &VaultTerms) -> [u8; 32] {
    let mut hasher = Sha256::new();
    hasher.update(BURN_DOMAIN);
    hasher.update(terms.vault_id);
    hasher.update(terms.release_sats().to_be_bytes());
    hasher.finalize().into()
}

/// Authorise a mint: sign the vault's mint authorisation message
/// with the ML-DSA-65 keypair. The signature is recorded alongside
/// the mint (PHASE1_PLAN.md WP2 step 4).
pub fn authorize_mint(keypair: &PqcKeypair, terms: &VaultTerms) -> PqcSignature {
    keypair.sign(&mint_authorisation_message(terms))
}

/// Verify a mint authorisation: recompute the message from the terms
/// and check the signature against the verifying key. A mint whose
/// terms differ from the signed ones — or whose signature is from
/// another key — fails here and must be refused by the ledger.
pub fn verify_mint_authorisation(
    verifying_key: &PqcVerifyingKey,
    terms: &VaultTerms,
    signature: &PqcSignature,
) -> bool {
    verifying_key.verify(&mint_authorisation_message(terms), signature)
}

/// Authorise a burn: sign the vault's burn authorisation message.
pub fn authorize_burn(keypair: &PqcKeypair, terms: &VaultTerms) -> PqcSignature {
    keypair.sign(&burn_authorisation_message(terms))
}

/// Verify a burn authorisation.
pub fn verify_burn_authorisation(
    verifying_key: &PqcVerifyingKey,
    terms: &VaultTerms,
    signature: &PqcSignature,
) -> bool {
    verifying_key.verify(&burn_authorisation_message(terms), signature)
}

#[cfg(test)]
mod tests {
    use super::*;

    // BTC/USD 47,500.00, the live level used by simulate.py section (i).
    const BTC_USD_CENTS: u64 = 4_750_000;
    // A fixed compressed test public key (generator point), as in terms.rs.
    const TEST_PUBKEY_HEX: &str =
        "0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798";
    // Fixed test nonce 00 01 .. 0f (golden vault-id vector below).
    const TEST_NONCE_HEX: &str = "000102030405060708090a0b0c0d0e0f";

    fn demo_terms() -> VaultTerms {
        VaultTerms::new(
            "mSPY",
            1_000,
            18_000,
            BTC_USD_CENTS,
            1_766_000_000,
            TEST_PUBKEY_HEX,
            TEST_NONCE_HEX,
        )
        .expect("valid demo terms")
    }

    fn test_keypair() -> PqcKeypair {
        // Fixed public test seed — no value, deterministic across runs.
        PqcKeypair::from_seed(&[0x42; ML_DSA_65_SEED_BYTES])
    }

    #[test]
    fn fips204_sizes_are_pinned() {
        // FIPS 204 Table 2, ML-DSA-65: pk 1,952 bytes, sig 3,309 bytes.
        assert_eq!(ML_DSA_65_PUBLIC_KEY_BYTES, 1952);
        assert_eq!(ML_DSA_65_SIGNATURE_BYTES, 3309);
        assert_eq!(ML_DSA_65_SEED_BYTES, 32);
        // The crate's encoded types agree with the FIPS sizes.
        let keypair = test_keypair();
        assert_eq!(keypair.verifying_key().as_bytes().len(), 1952);
        assert_eq!(keypair.sign(b"probe").as_bytes().len(), 3309);
    }

    #[test]
    fn wycheproof_mldsa65_seed_vector() {
        // Wycheproof mldsa_65_sign_seed_test.json, group 0, tcId 1
        // (C2SP/Wycheproof, fetched 2026-12-11): seed 0x2a * 32,
        // message "Hello world", empty context, result valid.
        // This pins keygen AND deterministic signing against an
        // independent standard vector set — not just against itself.
        let seed_hex = "2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a";
        let pubkey_hex = "f5408337d0fee65c28851226a5fa81b58464632c78e2a9bef70d330f2e3a5f74d9cf676aedd1067c91a5dd5d4edc46f868a93ffec9f44e254e44f682a153aeadf228e8db7c5fcfed30cc3408e261ab896876bee56660d2a7c1d7eac20c5754255206a178f7156295065ce7876f90c48f44bc37f3a00e32eefd3a4bb1e298fe283d106eaef92a33a594253a2a0790976a1d04636f8672d28c06c852ea8bb43b84bff512996e7616963d5b9a2906466a152c7ea9be178be35405683b44367af85d2daad87630c1e21ba5490154f0141780f5ed0407cb0b975dd56d5930f9b26413b843b83f3693304b0038bd3e4bb398868060ea18c9c67099376470a50deb052e4056743fbcdf0341b192663bd1c21ba3b3d5666e0d0e29c4e1ed0759ab0bd9d1d355011b94e0ff0c049b03ddb7138640667144fcacd7265f55a07e5387f1abd30c037cf14d436aa855f827049215440d8007f61460500d943f57ffb6bfee6fedd2fcec52882d7d8da1aab29e892c8beac3df3234b4a7d2eca3a45c6623c52bbdd07c1c94314b706988a52029f8f8b06e874b741d72926652c78c6ace2cfd8864eadb2e4b39cafe6e03e4edbafa2747db9bc42f92af8b031e3e380846b1bfd15ade88c285d6a6fffe91eafc8b17de6cbc68575f323cc09fc20e49e8efd76f9568bec486b78df4245428d8d0d5f53873e11de65fda4c770b521a8c67f5c51d48cc26358954514447881fd9a42e5891dac7e1db5249d7861b322111e5fb929bee9ff5e9d5a2667ba93e63fc03040d2e82648f89e89dec1d1d2dfb9efeceb7940f7dcbebeb5a239cc1c54d8f7d52cba220d0634e15df46a58280bc5a48840bd39274cfde150f9ad9a40f6398d715350925f0e0501944409f32331a362bdaaafb3d8ce71c964332d6afb7e684f99951246d88081c86744ae68133f22c53a4b5ae258f230a98491d2d43a79a6d0f4d54a3b62013965ac7c82d0507125a38a0277f81cbc1d46cef2a131c6f51b88ec0baae0c82a6a0e72831cb06f9116cff5111d597e01057d32805a008f52c9aec3311139bfb35982789ff83bdd0c31e9f1080e8ed8eb99fde66bafb29e3357389fe3785b60c78e229ef073e1b65e34d848bd4d8a4f251551e2d38d2546afbc205d3c6dab34d2b962b1afb44f1d22fc10c6744fcd6b636afd3cb414b16c2e0d708fe9f51ff19120bde693b028b6d1e6dbe37b4b8b3bc7c6f7a842701603869d3ded572500f085502efc8d3cc62b30e5cdbcb5e86d9c0d42973bf755df539cc0aea58f9148386db67bd2bf70cd12ccd96d5c66fb271416b772465228dc44b079178f9b766370b66a79b871faca246ca6f8f63be9f0668297ac446cad5cf4a83318b1b00ecbd283f0eecee60a9a37a27abdbdbe382e307970002837dfc0bd3934ebd008918fd4bd383c02c9d37f694996e989a49075767ebc4a2981ef5275455e026cb0bd70946cdd1fadaf251381d324f9efbb860d1b280c29685bab97d010676273b45cca12ac3966aae342c84e2357eccf252577743b8787967b40b07ef2d3d9e6c1a3bcb059cba0fdb7f0d4f815c242b8e14acd3375e608e9230ba3cf8718f43882a3e1e661a2bbe81830d34741f33473e263b3790abe67acf29f5df44865b2ffbc96975fd62738a64112deda5a2534fb0a23b3b3024df986391badf9041c593c313a7ca1e1fcffcb65b07b9a99337b4a4acf616cbe1553eb9541f38aa6247342905995233a28172ca13396b2a9662970120f82b92a213f43de7a232ccca3268265c9ce042d50915430a6c455f32277da42f9962fb9163b623231ebc080fa7b8e9f9021fcf85b98f9c483e4d2226b9326a5bcb2e7449ef029ae142d3a0f0c28bd4f7e9c51a12e1336f24dfacbc3f808a8f7dd683027bc948763b808fb0037394b8b41bc9b2ec7887e67584e03d11b15ca203b2bcb43f8881638c4e4eee7f846d09c7f89b7739df22b2c3acc235032ba8f7ae27b5b9d25733143e80a4cdde6770719c1e66ec2ce683612233e88fafff84c0745a98aa1254c8219c6c556348c2b5d1beeb61532d6bf7bde153271dc647460beb65fe0055b33fd6480dcbb9d7d471952cfa5be260c39721a8c5c89b9e966ae2dc9036451ec9f2c49433b2225e13f23e20c2bfba81a7b3a555883449238f7d48213e9f10ce19e76f1bdcfc73ee5524bd7d8be0a4b46784e238233c04fb99383ec7726f9717e1179dd14fba9ad6c2ebd1699f0ab0e57e6cad23875b029e89cfda06f51266ecd2eed4edafb51e82f2a506d57ba74da611774ca5fa2fff4a976519de425885e7d09219cf815b1767d4fc5a72c18918991a285086a6a766614a4d245387da50f28dd778fb33ab88c0918feba3768c55bb1f07aec33cfeed33d6faa4d34fd7227b365533c1e67dbc89f0b20195cf1cbd480d333ade1c9bb28308085b72ced430268c1492a27050c43668adc9cf8b8509447cfcd3c8f8d8eb554f704101786aa9ebca86991d250776a37a1f56fbf7d08e591f978da49c3870625879f70e2418aec5cba32fa8c346fa9038baebc35ad0068a4d03537aee14c2e71570a87490377fa8dd66f995aa044a522f0c7025a7ab2dd5ad30a64268dc112b7f9fa156df64d631f55f1d6edc55cec570a9c7372e29e02c8d4867bae249431dcf6ed2794a0183f0f7501201feca4a81d334c642fc8d38e9a90fa77429665e09e214797dfa455ff47c4f219d3a2cb0176bc2236455123c1c5da714ad29d580fb194f87173a18dc";
        let msg_hex = "48656c6c6f20776f726c64";
        let sig_hex = "69da5aec6d5f58fbf29439c520bd68b966e3dd2ca633b68351c2862344713a1e9c086a44f9a870a3ccc14de62d6c12b278c354d7197c4d6d7f83d1422b29b250f5ee3fec118311d905e5db2b4b8b23b8d542202d6652f6dc3f9d7ed51f2463082d3f145cfd0fa7ac548a47e91c1ccb1a55b215e90ab355bfc6d67154287b1dfae0fb530264dbb841a7684b396e5ca0459d795216416a9d232bc89b32e0f9461f53107c78e66c8e876554e8ddd501867b55dcfc1fb33f102e03373cdd192640f1027a08ce277b468f6ed0fe80a9d6cd2d6b2f7a3738c8325d95b0ccc6e7b9fb000c923b92298e0867d4a9f6dd5513e8001033c633bb1641ee66349487224dd43386c7fcc29916332066a868100d46e2c5b8354c28f087a024cba27694afc4c1665e0d72b37686919ad55052cc63a144febe4e2a0c9ae416e064e289f9f69cbb883665d1130826b7b74e30c94a2b98b67b471663e3d66326db3b43bebf958e8665b68eda90e8c5d9494b0c7c9ec48800910dd6d906b1fcd47a0aac462ac87b126d21b5ba150df61f752257ddf5a063b4a5b150371d625535e3b2874b9fe548960ff67931cd6c12496e8213e2ace6fff48e6bdc60310e49389f62579db26b92ad73e9d3f23942cab51784f48b3660b6450caecbb0df2aa4c8e56577f5ea450d2f7f51aacc0b304a62250bf2cae7b99dcd955b6596625d06da1c67f730b706fdba630f00fd891830d251484640b7258ab364d6fd9986878fffa69b7c44b92e43143affae8b098e1d27716850f37553bf266cdfb561abbcdbfeb80752b364434e64b80429b54cc88693ce03dc0fa147f0741b215f0728499bdc25140aafc976ac99e910ba8a8a50d21b7bddaa28626b3b90a93fd44077068357c81d36e735eda4362930adead4951a0baa104f384fc70e842a9f329e1868b07b455e9cc3fecd54805c9052e70f88c3b92fe0fc6a4d7dda18cf5694e5398860e439a1e19d5a66f2fbc0aacdd1a498711bb16054796c015a715395ef6174e37b04eda589b673c4d5dda737817fb52f392caf7a72d7a3e84b2180cb5b75bc8af065bdc05c3e4040435a1b160081352ac43e09cbf2ead6e09c2b0be0e37894888fe2812f68806f957c13fce6ff167bcee21d4f412ec95a4847f3db7bf441223a4d4ca9ed69adb4de8a4b5b01c775f2721226e6c59ff26fc38e1bb78a384b30e7b55f082e264d8f25e31518619ddd6b6a9faf8aa6cdb5eab75ed59a33825d5ef8b93bde5d120ada773fcc0852b918f4f03e2d2a543b15363adb823eb1f6c533b98d940411e1f5c1cf521f9f63d5454697608326625fffe01bf87f44187dad631df2898effd2c291d98222e564abe3b042b75e90c9c54667842fa8ebb68a1244bf8e0c3ae3ee5f97d5ddeefd986c4bd3f99d877c2cc2381a89abdc61713d38cee58bf69805a485c288d21b15843147066b4a74c69dc25de878e21d35fdfe6746feb4c166606bf3219e42cf63581e7e6bd6570f40f8fae590cedf5106fe57037ccb2324b74fca6500f6ed3d0736cdcc67d04f8fa9e80054a5bd7c8459fc1abb1c4c78677d7f6b325af94a0e5c9c7db0a748e12c5265e8724947d9b5c4bab1a8b6faec827cc41ec115ef3c2d7348cddabddfbc8436f3b41765e13f3762b3b45ed23156f085831e726a55d4b83848b3d1d3352aab9edcc0ac2388f2383f6301ad813b917ee3f23734e057832ae4cf65e668c9ddd0bdd0f9d8b6693254649668aa91a1fa5eb7c59859bb6ddd36c25f4a2223f5d688b480d0388fa307ea69298f9bf7737f6b3dbfda87b331affd75cd8d88f0460e98ebc2890b217bd6d11000a3a088cd837f4f8859a43f76afaaab05a0c3007a149d4d6b9155cadc2c9b55003efdec5012b6272b87183694c505f0446ede55f35b8ab201f9eda974ff840eccb0f004fa3acf753acd0613f66e2a6ac82e322199d37b4af83cbb3d98371c31be79bb42331e819644cbad2ce27a04e4c517998692cd8331552892e199a01a6922bda4d38ac4c01f708809e529c3216eaab399ef25b350ea213ba47126f278140e17391ca7139bd13c56f415e6b74aed8dbfbf38c95dc6db366fd72aa863a27fa1ebf198716400b978a3709e35039731930406588ebdffd35fa230a9b75fce41d7acd214ca4f0029896c137495eade0cf4d10fe621c73f01061acb077de72177ff5dbc6f0c5bec681aa34668ca4fcdd727525068b0b0e9072971b84ef6ce11d5c3c6024da40966703dcc2b33ae04f677677635a55db508f34f1403cdbe37960c8577dac3d848b29f3b5c5c6c56fb74f34c8f4634c04b8cce9b218f1760ca00e6de87efd14087c633469c892bf3e319443336733bb60cfb44941bfa25229aa24384d812db90fe74e0f93fda005eea87400736cabc036f71421b6657b1674d4a8f76cbbf3a8b1c0af82f72973927752257c532db439d96762ad64f102551a9d03f9ce3d8cc850c393c128bf8054bb55bb92ea31ec0706f083a9cf90424c617f8ad2a21225d1913c30e8f47a6b7131304d536a85596ebfd987b64b6bf3c51638d6c839214b53c3c10aa52bd9c6eb77fcf80b5e3b724dec1381d0e02207a6adc73ff53d9d1ffcee1c4a28fa5445ce518eee937074ff7a402f5bbcb362ff090415f9dbd93b62ee56dc8c50e4d2e34c6c621650c0dffe311484e95d68de77170c909c815828946aeeec7ede56bcf433e22fc63a33f764ced1f9242f3d26dc7558686e471f30fbe9304d3d56af8b23e72a4088970b24b2f7e968c1d0392eeeb0b0f0ac8c176547a5383d948ed15484b79e21314a1f28ed624f61e5aaecf2269e5b027e1910ffddede52fad4e8da224e8a10b079548fa7cd44172f4991adfd7623d13e5a19c812824bcf990c07c9721ded9093be6ce7bc7da3ac8c932133a64396b822be92b088844991596df893625a4ef24543bf75a10d7d17ff70350ef62ce3a7758aebbf9b3977b08becb9ea28376082f607965f2cded28bbdb39dab7e00833b0488370d221742b66e27d9ee2d9dd07f401bc22a62c8a9d8d3a290c63804991496aafa47a32578f583cfb53d0c2199055973440d7535e0da6cb2957f4e04002ecea68f9c3ff76cade27ed15fd7835989d0abb197fe32f68636139a42710644bb25860ff33f539200e3ccb8a7738422ca0fa0c744b4c19d15c5d4a3cb082e20a78e20b5a4965b043595cbcacad500b5adbb6cd597e6a4b9c5ea6a1f2e653b5474da277f1818048094ac9e0e1e0b20068d1c1ce5a114a4db7195057a6ce4d221c336fdc29190fee8ff855cae8b7f7c02eec21f972c827066d9c6dcc4a4179bc44ea9b88abe5124bf78b071e09e9af43f739a6e1030091fc091e73edc447f25c68bf84b8df7aa8f091ab42662b93e02c27003afc7b0ca69efcfa60bd53d4d78ceb7c4d2c8fd5ed7e8b35024de849e06400ad145fdb28348d22b317ccec704c401f88db1af2a5348223f5cefd914e404c9d73805d0de77211881486f1bf4aadacadd3ae2588f0db7b5e6957fed50a374f541cfe5e4e923c82ec47e5b3d2c70ad6760c79cd5080b490bdc75f9ef5e1d17f0978b1e8770775f902b9463e6980e1683b2454751ba2dad4a2e6460924bd60ff49b03230cb11fcd04a0388e60874c35d3f6cfc4dd487665e1b16578751eaea89e126bf58044596e3188c7a9631017be1f2dcd7d612331832ff8755460dc496aa99a61ea053c78e72607a18213ff9ef4bb880903b91e9a43e0b1f0ed1511b2eca2f4253fcfbd7d0faebf3680fbf0a45df231544882c9c46505c726d56905d02fd046c1652d8fd06d15286a1a8f8b69fbd825ca421fd80f5e9ba1a23f924937ad049adeec60c78fea1adf9b1ef7e8ac4d1ded18f1a801b0bda8fe9a88098825ff3eef5c1fc68cbea143310b39543293f3f5fbcf4773b02054c0bc79f00554947c7604b36389c0c45f597a88f3713456b4cfd83b30cb6520b624aa09c812066a8cd542dc67e19e4c92b562b4e0f6799fe57d9d4f4f3e0b6fabff4b1fc190bf1e78775ebcbe3655d370ca6c08f48decf6153a4989eeab6921f8475f85197f51d651e563994257df57977e5f219b4879751de57ab0374b407a21adb4ba520bb35e7b7508675bf49f4e432190451423cbd529fc79b22baae9cb1d8660c3a49c456ac03bc06c0ef3b02f7d8acd40919315206fb38e715139c9bd6f89a58634fe683df03f5bda719764f6c38131bc5ba1c53244472ef73834ade04b86ca08dd753141ac0a9a230e246735060a044018bc9b75d50134b20e6219c13f8325b5a0201e9453f6f012fe72e829ee1c637fe30037a9212a31c6e713726a6cd4cf2dd66ffdba77f1e2800e717940f231d04aa2e4e88dea084754947d848c0271856bfe659922408449858a81fa6583f062d96898d18ec53664f0067eb9b9c40ad2579ba9802abd8d1bf287e49d94ae397e784db14b5f7010ee4fc42e6e3c8ba80370afc188fcecaf466ea830d7b16362e5c9329980b981decc7174f3ff70a35d8a180ee12ed0cbffd4e8d14eb503387e4959f702d4293109e922eb561371f9ab21475821f8555d92f0aa1c3d841a6f1eabd4e663993636c754ce2b3c3f6a6b6d0b161e777b8296d7dce7fd162970496494d4f60716244a5a7fb7cee40e1d565e6566697e8f9300000000000000000000000005101318212b";
        let seed_vec = hex::decode(seed_hex).expect("seed hex");
        let seed: [u8; 32] = seed_vec.try_into().expect("32-byte seed");
        let keypair = PqcKeypair::from_seed(&seed);
        let expected_pubkey = hex::decode(pubkey_hex).expect("pubkey hex");
        assert_eq!(
            keypair.verifying_key().as_bytes().as_slice(),
            expected_pubkey
        );
        let msg = hex::decode(msg_hex).expect("msg hex");
        let signature = keypair.sign(&msg);
        let expected_sig = hex::decode(sig_hex).expect("sig hex");
        assert_eq!(signature.as_bytes().as_slice(), expected_sig);
        // And the vector signature verifies under the vector key.
        let vk = PqcVerifyingKey::from_bytes(
            &expected_pubkey
                .clone()
                .try_into()
                .expect("1952-byte pubkey"),
        );
        assert!(vk.verify(&msg, &signature));
        // Decode round trip on the vector signature.
        let decoded =
            PqcSignature::from_bytes(&expected_sig.clone().try_into().expect("3309-byte sig"))
                .expect("vector signature decodes");
        assert_eq!(decoded, signature);
    }

    #[test]
    fn signing_is_deterministic() {
        let keypair = test_keypair();
        let message = mint_authorisation_message(&demo_terms());
        let first = keypair.sign(&message);
        let second = keypair.sign(&message);
        assert_eq!(first, second);
        // A different message signs differently.
        let other = keypair.sign(b"a different message");
        assert_ne!(first, other);
    }

    #[test]
    fn keypair_rebuilds_from_seed() {
        let first = test_keypair();
        let second = PqcKeypair::from_seed(&[0x42; ML_DSA_65_SEED_BYTES]);
        assert_eq!(first.seed_bytes(), second.seed_bytes());
        assert_eq!(
            first.verifying_key().as_bytes(),
            second.verifying_key().as_bytes()
        );
        // A different seed gives a different key.
        let other = PqcKeypair::from_seed(&[0x43; ML_DSA_65_SEED_BYTES]);
        assert_ne!(
            first.verifying_key().as_bytes(),
            other.verifying_key().as_bytes()
        );
    }

    #[test]
    fn mint_authorisation_round_trip_and_tamper() {
        let keypair = test_keypair();
        let terms = demo_terms();
        let signature = authorize_mint(&keypair, &terms);
        assert!(verify_mint_authorisation(
            &keypair.verifying_key(),
            &terms,
            &signature
        ));
        // Tamper with the signature bytes: verification fails.
        let mut bad_sig_bytes = signature.as_bytes();
        bad_sig_bytes[0] ^= 0x01;
        let bad_sig =
            PqcSignature::from_bytes(&bad_sig_bytes).expect("single-bit flip still decodes");
        assert!(!verify_mint_authorisation(
            &keypair.verifying_key(),
            &terms,
            &bad_sig
        ));
        // Tamper with the terms (minted value): the message changes,
        // so the original signature no longer verifies.
        let tampered = VaultTerms::new(
            "mSPY",
            1_001,
            18_000,
            BTC_USD_CENTS,
            1_766_000_000,
            TEST_PUBKEY_HEX,
            TEST_NONCE_HEX,
        )
        .expect("valid terms");
        assert!(!verify_mint_authorisation(
            &keypair.verifying_key(),
            &tampered,
            &signature
        ));
        // A signature from another key does not verify here.
        let other_keypair = PqcKeypair::from_seed(&[0x43; ML_DSA_65_SEED_BYTES]);
        let other_sig = authorize_mint(&other_keypair, &terms);
        assert!(!verify_mint_authorisation(
            &keypair.verifying_key(),
            &terms,
            &other_sig
        ));
    }

    #[test]
    fn mint_authorisation_binds_every_term_field() {
        let keypair = test_keypair();
        let terms = demo_terms();
        let base_message = mint_authorisation_message(&terms);
        let signature = authorize_mint(&keypair, &terms);
        // One field changed at a time: each variant fails the
        // original signature and has its own message.
        let variants = [
            VaultTerms::new(
                "mAAPL",
                1_000,
                18_000,
                BTC_USD_CENTS,
                1_766_000_000,
                TEST_PUBKEY_HEX,
                TEST_NONCE_HEX,
            ),
            VaultTerms::new(
                "mSPY",
                2_000,
                18_000,
                BTC_USD_CENTS,
                1_766_000_000,
                TEST_PUBKEY_HEX,
                TEST_NONCE_HEX,
            ),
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
                1_766_000_001,
                TEST_PUBKEY_HEX,
                TEST_NONCE_HEX,
            ),
        ];
        for variant in variants {
            let variant = variant.expect("valid variant terms");
            assert_ne!(mint_authorisation_message(&variant), base_message);
            assert!(!verify_mint_authorisation(
                &keypair.verifying_key(),
                &variant,
                &signature
            ));
            // And each variant authorises fine under its own signature.
            let own_sig = authorize_mint(&keypair, &variant);
            assert!(verify_mint_authorisation(
                &keypair.verifying_key(),
                &variant,
                &own_sig
            ));
        }
    }

    #[test]
    fn burn_authorisation_binds_release_and_differs_from_mint() {
        let keypair = test_keypair();
        let terms = demo_terms();
        let mint_sig = authorize_mint(&keypair, &terms);
        let burn_sig = authorize_burn(&keypair, &terms);
        // Mint and burn messages differ for the same vault.
        assert_ne!(
            mint_authorisation_message(&terms),
            burn_authorisation_message(&terms)
        );
        // A mint signature is not a burn authorisation.
        assert!(!verify_burn_authorisation(
            &keypair.verifying_key(),
            &terms,
            &mint_sig
        ));
        // The burn authorisation verifies under its own signature.
        assert!(verify_burn_authorisation(
            &keypair.verifying_key(),
            &terms,
            &burn_sig
        ));
        // A vault locking more (different release amount) has a
        // different burn message and the old signature fails.
        let bigger = VaultTerms::new(
            "mSPY",
            2_000,
            18_000,
            BTC_USD_CENTS,
            1_766_000_000,
            TEST_PUBKEY_HEX,
            TEST_NONCE_HEX,
        )
        .expect("valid terms");
        assert_ne!(
            burn_authorisation_message(&bigger),
            burn_authorisation_message(&terms)
        );
        assert!(!verify_burn_authorisation(
            &keypair.verifying_key(),
            &bigger,
            &burn_sig
        ));
    }

    #[test]
    fn verifying_key_encode_decode_round_trip() {
        let keypair = test_keypair();
        let vk = keypair.verifying_key();
        let encoded = vk.as_bytes();
        let decoded = PqcVerifyingKey::from_bytes(&encoded);
        assert_eq!(decoded, vk);
        let signature = authorize_mint(&keypair, &demo_terms());
        assert!(verify_mint_authorisation(
            &decoded,
            &demo_terms(),
            &signature
        ));
    }

    #[test]
    fn invalid_signature_encoding_is_rejected() {
        // All-0xFF bytes: the z coefficients decode out of range, so
        // FIPS 204 Algorithm 27 rejects the encoding.
        let garbage = [0xFFu8; ML_DSA_65_SIGNATURE_BYTES];
        assert!(PqcSignature::from_bytes(&garbage).is_none());
        // All-zero bytes: the hint encoding is invalid, so decode
        // rejects them too.
        let zeros = [0u8; ML_DSA_65_SIGNATURE_BYTES];
        assert!(PqcSignature::from_bytes(&zeros).is_none());
        // A valid signature with one flipped byte still decodes but
        // never verifies.
        let keypair = test_keypair();
        let signature = keypair.sign(b"anything");
        let mut flipped = signature.as_bytes();
        flipped[100] ^= 0x01;
        let decoded = PqcSignature::from_bytes(&flipped).expect("flipped signature decodes");
        assert!(!keypair.verifying_key().verify(b"anything", &decoded));
    }

    #[test]
    fn demo_mint_authorisation_numbers() {
        // The US$ 10 demo mint (37,895 sats locked, 37,857 released)
        // authorises and verifies end to end.
        let terms = demo_terms();
        assert_eq!(terms.lock_sats, 37_895);
        assert_eq!(terms.release_sats(), 37_857);
        let keypair = test_keypair();
        let mint_sig = authorize_mint(&keypair, &terms);
        let burn_sig = authorize_burn(&keypair, &terms);
        assert!(verify_mint_authorisation(
            &keypair.verifying_key(),
            &terms,
            &mint_sig
        ));
        assert!(verify_burn_authorisation(
            &keypair.verifying_key(),
            &terms,
            &burn_sig
        ));
    }
}
