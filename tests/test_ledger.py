"""WP4 slice 1 tests: prototype/ledger.py lifecycle + verification.

The BIP 340 signer below exists only to build test fixtures (fixed
test keys, no value); ledger.py itself is verify-only.
"""

import hashlib
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

import ledger as L  # noqa: E402

NOW = 1_766_000_000
BTC_CENTS = 4_750_000          # US$ 47,500 (simulate.py BTC_USD)
SPY_CENTS = 72_436             # US$ 724.36, 8 Dec 2026 close
TXID = "ab" * 32


def _sign(secret_int, message, aux=b"\x00" * 32):
    """BIP 340 signing, test fixtures only."""
    d0 = secret_int
    point = L._point_mul(L._G, d0)
    d = d0 if point[1] % 2 == 0 else L._N - d0
    pubkey = point[0].to_bytes(32, "big")
    t = (d ^ int.from_bytes(
        L._tagged_hash("BIP0340/aux", aux), "big")).to_bytes(32, "big")
    rand = L._tagged_hash("BIP0340/nonce", t + pubkey + message)
    k0 = int.from_bytes(rand, "big") % L._N
    r_point = L._point_mul(L._G, k0)
    k = k0 if r_point[1] % 2 == 0 else L._N - k0
    r_bytes = r_point[0].to_bytes(32, "big")
    e = int.from_bytes(L._tagged_hash(
        "BIP0340/challenge", r_bytes + pubkey + message), "big") % L._N
    sig = r_bytes + ((k + e * d) % L._N).to_bytes(32, "big")
    return pubkey.hex(), sig.hex()


def signed_attestation(asset, price_cents, secret=3, observed=NOW - 60,
                       confidence_bps=10, kind=None, window_secs=None,
                       source=None, expires=None):
    # BTCUSD has no official close (24/7): default it to a 1-minute
    # TWAP, equities to the official close. Default source is the
    # Phase 1 two-source slug mint/liquidate require
    # (ORACLE_SPEC.md section 2).
    if kind is None:
        kind = "twap" if asset == "BTCUSD" else "official_close"
    if source is None:
        source = ("kraken-coinbase" if asset == "BTCUSD"
                  else "nasdaq-yahoo")
    if window_secs is None:
        window_secs = 60 if kind == "twap" else 0
    att = {
        "asset": asset, "price_usd_cents": price_cents,
        "confidence_bps": confidence_bps, "kind": kind,
        "window_secs": window_secs, "source": source,
        "observed_at_unix": observed,
        "expires_at_unix": (expires if expires is not None
                            else observed + 86_400),
    }
    digest = hashlib.sha256(
        L.attestation_canonical_json(att).encode()).digest()
    pubkey, sig = _sign(secret, digest)
    return {"attestation": att, "oracle_pubkey": pubkey, "signature": sig}


ORACLE_PUBKEY = signed_attestation("mSPY", SPY_CENTS)["oracle_pubkey"]

# Vault owner: secret 7 (test fixture only). Compressed form is what
# propose records; BIP 340 burn signing uses the x-only form.
_USER_POINT = L._point_mul(L._G, 7)
USER_PUBKEY = (bytes([0x02 | (_USER_POINT[1] & 1)])
               + _USER_POINT[0].to_bytes(32, "big")).hex()
# Generator point, for the cross-language golden vault-id vector
# (same key/nonce/terms as terms.rs::vault_terms_derive_lock_and_id).
GENERATOR_PUBKEY = ("0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28"
                    "d959f2815b16f81798")
GOLDEN_NONCE = "000102030405060708090a0b0c0d0e0f"


def mint_auth(vault, secret=7, mldsa_ok=True):
    """Hybrid mint authorisation kwargs (ML-DSA verifier injected;
    the real Rust binary is exercised in tests/test_mldsa.py)."""
    digest = hashlib.sha256(L.mint_message(vault)).digest()
    user_pubkey, sig = _sign(secret, digest)
    return {
        "user_pubkey_hex": user_pubkey,
        "schnorr_signature_hex": sig,
        "mldsa_signature_hex":
            (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex(),
        "mldsa_pubkey_hex": (b"\x02" * 1952).hex(),
        "mldsa_verifier": lambda *a: mldsa_ok,
        # Collateral leg at the propose price: CR exactly target.
        "signed_btc_attestation":
            signed_attestation("BTCUSD", BTC_CENTS),
    }


def book_authorisation_records(led, vault):
    """Mint/burn authorisation records + burn log entry, as the
    real transitions book them. Fixtures that hand-set BURNED to
    isolate the release paths need these since 2026-12-13: the
    release paths refuse a vault whose authorisation record
    does not re-derive."""
    record = {
        "user_pubkey": vault["user_pubkey"][2:],
        "schnorr_verified": True,
        "mldsa_signature_bytes": L.ML_DSA_65_SIGNATURE_BYTES,
        "mldsa_verified": True,
        "mldsa_pubkey_sha256": "ab" * 32,
    }
    vault["mint_authorisation"] = dict(record)
    vault["burn_authorisation"] = dict(record)
    led.state["log"].append({
        "at_unix": NOW, "vault_id": vault["vault_id"],
        "from": "MINTED", "to": "BURNED",
        "detail": f"release {L.release_sats(vault['locked_sats'])} "
                  "sats; hybrid authorisation verified "
                  "(Schnorr + ML-DSA-65)"})


def minted_ledger(value_cents=1_000, cr_bps=L.CLASS_A_TARGET_CR_BPS):
    led = L.Ledger()
    vault = led.propose("mSPY", value_cents, BTC_CENTS, NOW, USER_PUBKEY,
                cr_bps_target=cr_bps)
    led.lock(vault["vault_id"], TXID, vault["required_lock_sats"], 1, NOW)
    led.mint(vault["vault_id"], signed_attestation("mSPY", SPY_CENTS),
             ORACLE_PUBKEY, NOW, **mint_auth(vault))
    return led, vault


# Bound MuSig2 vault + owner payout for the secret-1/secret-2 keys
# (golden values pinned in TestVaultAddressBinding /
# TestPayoutAddressBinding). Chain-path funding now also needs a
# recorded pre-signed refund spending the lock UTXO.
BOUND_VAULT_ADDR = "tb1p405nwnnqu3gcl77xrxcde0vw26jc5ffae540a50cm6cffcxxstkqnrc39g"
OWNER_PAYOUT = "tb1qw508d6qejxtdg4y5r3zarvary0c5xw7kxpjzsx"


def refund_evidence(vault, lock_txid=TXID, vout=1, locked=None,
                    locktime=NOW + 7 * 86_400, **overrides):
    locked = vault["required_lock_sats"] if locked is None else locked
    ev = {"kind": "refund", "locktime_unix": locktime,
          "txid": hashlib.sha256(
              ("refund:" + vault["vault_id"]).encode()).hexdigest(),
          "lock_txid": lock_txid,
          "lock_vout_index": vout,
          "vault_address": vault.get("vault_address")
          or BOUND_VAULT_ADDR,
          "user_address": OWNER_PAYOUT, "locked_sats": locked,
          "expected_release_sats": locked,
          "paid_sats": locked - 990, "redeem_fee_sats": 0,
          "onchain_fee_sats": 990, "miner_fee_sats": 990,
          "signature_verified": True, "broadcast": False}
    ev.update(overrides)
    return ev


def record_refund_for(led, vault, **kw):
    return led.record_refund(vault["vault_id"],
                             refund_evidence(vault, **kw), NOW)


class TestBip340(unittest.TestCase):
    def test_vector_0_verifies_and_tamper_fails(self):
        pubkey = bytes.fromhex(
            "f9308a019258c31049344f85f89d5229b531c845836f99b08601f113bce036f9")
        sig = bytes.fromhex(
            "e907831f80848d1069a5371b402410364bdf1c5f8307b0084c55f1ce2dca8215"
            "25f66a4a85ea8b71e482a74f382d2ce5ebeee8fdb2172f477df4900d310536c0")
        self.assertTrue(L.bip340_verify(pubkey, sig, bytes(32)))
        self.assertFalse(L.bip340_verify(pubkey, sig, bytes(31) + b"\x01"))

    def test_canonical_json_matches_rust_format(self):
        att = signed_attestation("mSPY", SPY_CENTS)["attestation"]
        self.assertEqual(
            L.attestation_canonical_json(att),
            '{"asset":"mSPY","confidence_bps":10,'
            f'"expires_at_unix":{NOW - 60 + 86_400},'
            '"kind":"official_close",'
            f'"observed_at_unix":{NOW - 60},'
            '"price_usd_cents":72436,'
            '"schema":"satoshi-mirror/oracle-attestation/v1",'
            '"source":"nasdaq-yahoo","window_secs":0}')


class TestMath(unittest.TestCase):
    def test_lock_matches_simulate_section_i(self):
        self.assertEqual(L.lock_sats(1_000, 18_000, BTC_CENTS), 37_895)
        self.assertEqual(L.lock_sats(1_000_000, 18_000, BTC_CENTS),
                         37_894_737)
        self.assertEqual(L.lock_sats(72_436, 18_000, BTC_CENTS), 2_744_943)
        self.assertEqual(L.lock_sats(35_405, 18_000, BTC_CENTS), 1_341_663)

    def test_release_matches_terms_rs(self):
        self.assertEqual(L.release_sats(37_895), 37_857)
        self.assertEqual(L.release_sats(37_894_737), 37_856_842)


class TestLifecycle(unittest.TestCase):
    def test_full_demo_cycle(self):
        led, vault = minted_ledger()  # US$ 10 mSPY demo mint
        self.assertEqual(vault["state"], "MINTED")
        self.assertEqual(vault["locked_sats"], 37_895)
        status = led.status()
        self.assertEqual(status["synthetic_supply_cents"], 999)  # -10bps
        self.assertEqual(status["insurance_target_cents"], 50)
        digest = hashlib.sha256(L.burn_message(vault)).digest()
        user_pubkey, sig = _sign(7, digest)
        # ML-DSA-65 verifier injected here; the real Rust binary is
        # exercised end to end in tests/test_mldsa.py.
        led.burn(vault["vault_id"], user_pubkey, sig,
                 (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex(), NOW,
                 mldsa_pubkey_hex=(b"\x02" * 1952).hex(),
                 mldsa_verifier=lambda *a: True)
        self.assertTrue(vault["burn_authorisation"]["mldsa_verified"])
        led.release(vault["vault_id"], "cd" * 32, NOW)
        self.assertEqual(vault["state"], "RELEASED")
        self.assertEqual(vault["released_sats"], 37_857)
        self.assertEqual(led.status()["synthetic_supply_cents"], 0)

    def test_burn_refused_without_verified_mldsa_half(self):
        led, vault = minted_ledger()
        digest = hashlib.sha256(L.burn_message(vault)).digest()
        user_pubkey, sig = _sign(7, digest)
        mldsa_sig = (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex()
        with self.assertRaises(L.LedgerError):  # no pinned pubkey
            led.burn(vault["vault_id"], user_pubkey, sig, mldsa_sig, NOW)
        with self.assertRaises(L.LedgerError):  # verifier says no
            led.burn(vault["vault_id"], user_pubkey, sig, mldsa_sig, NOW,
                     mldsa_pubkey_hex=(b"\x02" * 1952).hex(),
                     mldsa_verifier=lambda *a: False)
        self.assertEqual(vault["state"], "MINTED")  # unchanged
        self.assertEqual(led.status()["synthetic_supply_cents"], 999)

    def test_mint_refused_without_verified_hybrid_authorisation(self):
        # Regression: until 2026-12-11 mint checked neither half, so
        # a fresh oracle attestation alone minted against anyone's
        # locked vault (pqc.rs claimed otherwise).
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY)
        led.lock(vault["vault_id"], TXID, vault["required_lock_sats"],
                 1, NOW)
        att = signed_attestation("mSPY", SPY_CENTS)
        with self.assertRaises(L.LedgerError):  # no authorisation
            led.mint(vault["vault_id"], att, ORACLE_PUBKEY, NOW,
                     signed_btc_attestation=signed_attestation(
                         "BTCUSD", BTC_CENTS))
        with self.assertRaises(L.LedgerError):  # ML-DSA half fails
            led.mint(vault["vault_id"], att, ORACLE_PUBKEY, NOW,
                     **mint_auth(vault, mldsa_ok=False))
        auth = mint_auth(vault)
        del auth["mldsa_pubkey_hex"]
        with self.assertRaises(L.LedgerError):  # no pinned ML-DSA key
            led.mint(vault["vault_id"], att, ORACLE_PUBKEY, NOW, **auth)
        with self.assertRaises(L.LedgerError):  # non-owner Schnorr
            led.mint(vault["vault_id"], att, ORACLE_PUBKEY, NOW,
                     **mint_auth(vault, secret=9))
        # A burn signature is not a mint authorisation.
        auth = mint_auth(vault)
        burn_digest = hashlib.sha256(L.burn_message(
            dict(vault, locked_sats=vault["required_lock_sats"]))).digest()
        _, auth["schnorr_signature_hex"] = _sign(7, burn_digest)
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"], att, ORACLE_PUBKEY, NOW, **auth)
        self.assertEqual(vault["state"], "LOCKED")  # unchanged
        self.assertEqual(led.status()["synthetic_supply_cents"], 0)
        # Both halves verified: mints, and the record says so.
        led.mint(vault["vault_id"], att, ORACLE_PUBKEY, NOW,
                 **mint_auth(vault))
        self.assertEqual(vault["state"], "MINTED")
        self.assertTrue(vault["mint_authorisation"]["schnorr_verified"])
        self.assertTrue(vault["mint_authorisation"]["mldsa_verified"])

    def test_illegal_transitions_refused_and_state_unchanged(self):
        led = L.Ledger()
        vault = led.propose("mAAPL", 1_000, BTC_CENTS, NOW, USER_PUBKEY)
        with self.assertRaises(L.LedgerError):  # mint before lock
            led.mint(vault["vault_id"],
                     signed_attestation("mAAPL", 35_405),
                     ORACLE_PUBKEY, NOW)
        with self.assertRaises(L.LedgerError):  # unconfirmed lock
            led.lock(vault["vault_id"], TXID,
                     vault["required_lock_sats"], 0, NOW)
        with self.assertRaises(L.LedgerError):  # under-locked
            led.lock(vault["vault_id"], TXID,
                     vault["required_lock_sats"] - 1, 1, NOW)
        self.assertEqual(vault["state"], "PROPOSED")
        led.lock(vault["vault_id"], TXID, vault["required_lock_sats"], 1, NOW)
        with self.assertRaises(L.LedgerError):  # double lock
            led.lock(vault["vault_id"], TXID,
                     vault["required_lock_sats"], 1, NOW)
        with self.assertRaises(L.LedgerError):  # burn before mint
            led.burn(vault["vault_id"], "00" * 32, "00" * 64,
                     (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex(), NOW)
        self.assertEqual(vault["state"], "LOCKED")

    def test_non_launch_asset_refused(self):
        with self.assertRaises(L.LedgerError):
            L.Ledger().propose("mEWZ", 1_000, BTC_CENTS, NOW, USER_PUBKEY)


class TestVaultId(unittest.TestCase):
    """One id for Rust terms + ledger row (WP5 prerequisite)."""

    def test_golden_vector_matches_terms_rs(self):
        # Identical terms/key/nonce to the Rust golden test in
        # terms.rs::vault_terms_derive_lock_and_id.
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            GENERATOR_PUBKEY, nonce_hex=GOLDEN_NONCE)
        self.assertEqual(
            vault["vault_id"],
            "64e16ceac59e5875e4301afe90b3846f01747c62187636dfe7917bd7b8e16e1f")
        self.assertEqual(vault["user_pubkey"], GENERATOR_PUBKEY)
        self.assertEqual(vault["vault_nonce"], GOLDEN_NONCE)

    def test_duplicate_id_refused_never_overwritten(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY,
                            nonce_hex=GOLDEN_NONCE)
        led.lock(vault["vault_id"], TXID, vault["required_lock_sats"],
                 1, NOW)
        with self.assertRaises(L.LedgerError):
            led.propose("mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY,
                        nonce_hex=GOLDEN_NONCE)
        # The live (LOCKED) record survived the duplicate proposal.
        self.assertEqual(led._vault(vault["vault_id"])["state"], "LOCKED")
        self.assertEqual(len(led.state["vaults"]), 1)

    def test_same_terms_fresh_nonce_coexist_and_fields_bind(self):
        led = L.Ledger()
        a = led.propose("mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY,
                        nonce_hex=GOLDEN_NONCE)
        b = led.propose("mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY,
                        nonce_hex="ff" * 16)
        self.assertNotEqual(a["vault_id"], b["vault_id"])
        # Collateral ratio / BTC price were omitted by the old Rust
        # encoding; both must change the id now.
        base = L.derive_vault_id(USER_PUBKEY, "mSPY", 1_000, 18_000,
                                 BTC_CENTS, 37_895, NOW, GOLDEN_NONCE)
        self.assertNotEqual(base, L.derive_vault_id(
            USER_PUBKEY, "mSPY", 1_000, 20_000, BTC_CENTS,
            L.lock_sats(1_000, 20_000, BTC_CENTS), NOW, GOLDEN_NONCE))
        self.assertNotEqual(base, L.derive_vault_id(
            USER_PUBKEY, "mSPY", 1_000, 18_000, 4_800_000,
            L.lock_sats(1_000, 18_000, 4_800_000), NOW, GOLDEN_NONCE))

    def test_bad_owner_key_or_nonce_refused(self):
        led = L.Ledger()
        for key, nonce in [("04" + "00" * 32, GOLDEN_NONCE),
                           (USER_PUBKEY[2:], GOLDEN_NONCE),
                           (USER_PUBKEY, "00"),
                           ("zz" * 33, GOLDEN_NONCE)]:
            with self.assertRaises(L.LedgerError):
                led.propose("mSPY", 1_000, BTC_CENTS, NOW, key,
                            nonce_hex=nonce)
        self.assertEqual(led.state["vaults"], {})

    def test_burn_by_non_owner_refused_even_with_valid_signature(self):
        led, vault = minted_ledger()
        digest = hashlib.sha256(L.burn_message(vault)).digest()
        stranger_pubkey, sig = _sign(9, digest)  # valid sig, wrong key
        with self.assertRaises(L.LedgerError):
            led.burn(vault["vault_id"], stranger_pubkey, sig,
                     (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex(), NOW,
                     mldsa_pubkey_hex=(b"\x02" * 1952).hex(),
                     mldsa_verifier=lambda *a: True)
        self.assertEqual(vault["state"], "MINTED")

    def test_edited_terms_cannot_mint(self):
        # Regression: the id binds the terms at propose, but
        # nothing re-derived it, so editing the minted value
        # +10% after the lock minted 1,099 cents against
        # collateral sized for 1,000 and the conservation
        # audit passed clean (the fee re-derived from the
        # edited value).
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            USER_PUBKEY)
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"], 1, NOW)
        self.assertEqual(
            led.status()["vault_identity_mismatch_vaults"], [])
        vault["minted_value_usd_cents"] = 1_100
        self.assertEqual(
            led.status()["vault_identity_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, **mint_auth(vault))
        self.assertEqual(vault["state"], "LOCKED")  # unchanged
        self.assertEqual(led.status()["synthetic_supply_cents"], 0)

    def test_cloned_record_cannot_book(self):
        # A MINTED record cloned under a second key, totals
        # edited to match, double-counted supply with a clean
        # conservation audit; the clone's key is not the id
        # its terms derive, so booking refuses and status
        # flags it. A record stripped of its nonce likewise
        # cannot prove its identity.
        import copy
        led, vault = minted_ledger()
        led.state["vaults"]["ff" * 32] = copy.deepcopy(vault)
        for field in ("synthetic_supply_cents",
                      "fees_collected_cents",
                      "insurance_fees_cents",
                      "treasury_fees_cents"):
            led.state[field] *= 2
        led.state["insurance_fund_cents"] = \
            led.state["insurance_fees_cents"]
        self.assertEqual(
            led.status()["accounting_mismatch_fields"], [])
        self.assertEqual(
            led.status()["vault_identity_mismatch_vaults"],
            ["ff" * 32])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        del led.state["vaults"]["ff" * 32]
        for field in ("synthetic_supply_cents",
                      "fees_collected_cents",
                      "insurance_fees_cents",
                      "treasury_fees_cents"):
            led.state[field] //= 2
        led.state["insurance_fund_cents"] = \
            led.state["insurance_fees_cents"]
        del vault["vault_nonce"]
        self.assertEqual(
            led.status()["vault_identity_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)


class TestAttestationGates(unittest.TestCase):
    def _locked(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY)
        led.lock(vault["vault_id"], TXID, vault["required_lock_sats"], 1, NOW)
        return led, vault

    def test_wrong_signer_stale_and_tampered_refused(self):
        led, vault = self._locked()
        wrong = signed_attestation("mSPY", SPY_CENTS, secret=9)
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"], wrong, ORACLE_PUBKEY, NOW)
        stale = signed_attestation(
            "mSPY", SPY_CENTS, observed=NOW - 97 * 3_600,
            expires=NOW + 3_600)  # unexpired, past the 96h close policy
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"], stale, ORACLE_PUBKEY, NOW)
        tampered = signed_attestation("mSPY", SPY_CENTS)
        tampered["attestation"]["price_usd_cents"] += 1
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"], tampered, ORACLE_PUBKEY, NOW)
        wrong_asset = signed_attestation("mAAPL", 35_405)
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"], wrong_asset, ORACLE_PUBKEY, NOW)
        self.assertEqual(vault["state"], "LOCKED")

    def test_kind_aware_freshness_defaults(self):
        # Policy numbers mirror oracle.rs::default_max_age_secs.
        close = signed_attestation("mSPY", SPY_CENTS)["attestation"]
        self.assertEqual(L.default_max_age_secs(close), 96 * 3_600)
        twap60 = signed_attestation("BTCUSD", BTC_CENTS)["attestation"]
        self.assertEqual(L.default_max_age_secs(twap60), 360)
        twap300 = signed_attestation(
            "mSPY", SPY_CENTS, kind="twap",
            window_secs=300)["attestation"]
        self.assertEqual(L.default_max_age_secs(twap300), 600)
        # Weekend mint: a Friday close 65.5h old mints under the
        # default policy (the flat 24h gate refused it).
        led, vault = self._locked()
        friday_close = signed_attestation(
            "mSPY", SPY_CENTS, observed=NOW - int(65.5 * 3_600),
            expires=NOW - int(65.5 * 3_600) + 96 * 3_600)
        led.mint(vault["vault_id"], friday_close, ORACLE_PUBKEY, NOW,
                 **mint_auth(vault))
        self.assertEqual(vault["state"], "MINTED")
        # A 1-minute TWAP 7 minutes old is stale, though a flat
        # 24h gate would have accepted it.
        old_twap = signed_attestation("BTCUSD", BTC_CENTS,
                                      observed=NOW - 420)
        with self.assertRaises(L.LedgerError):
            L.verify_attestation(old_twap, ORACLE_PUBKEY, NOW)
        # An explicit tighter policy still overrides the default.
        with self.assertRaises(L.LedgerError):
            L.verify_attestation(friday_close, ORACLE_PUBKEY, NOW,
                                 max_age_secs=86_400)

    def test_twap_window_is_capped_at_spec_maximum(self):
        # ORACLE_SPEC.md section 3 defines 60s and 300s TWAPs only.
        # The freshness budget is window + grace, so an uncapped
        # window stretches it: a 30-day "TWAP" observed 29 days ago
        # would verify as fresh. 300s is the boundary and verifies;
        # 301s and the 30-day laundering case refuse, correctly
        # signed though they are.
        at_cap = signed_attestation("BTCUSD", BTC_CENTS, window_secs=300)
        L.verify_attestation(at_cap, ORACLE_PUBKEY, NOW)
        for window, observed in ((301, NOW - 60),
                                 (30 * 86_400, NOW - 29 * 86_400)):
            over = signed_attestation(
                "BTCUSD", BTC_CENTS, window_secs=window,
                observed=observed, expires=NOW + 86_400)
            with self.assertRaises(L.LedgerError) as ctx:
                L.verify_attestation(over, ORACLE_PUBKEY, NOW)
            self.assertIn("exceeds", str(ctx.exception))

    def test_max_age_cannot_widen_past_kind_aware_default(self):
        # The kind-aware default is the widest freshness budget,
        # not a suggestion (ORACLE_SPEC.md section 4). Until
        # 2026-12-12 an explicit max_age_secs overrode it, and
        # liquidate shares one budget across both legs -- so the
        # equity leg's 96h verified a 3-day-old BTCUSD TWAP as
        # fresh (a long signer-chosen expiry does not bound age),
        # and a 365-day budget verified a month-old close.
        old_twap = signed_attestation(
            "BTCUSD", BTC_CENTS, window_secs=300,
            observed=NOW - 3 * 86_400, expires=NOW + 86_400)
        with self.assertRaises(L.LedgerError) as ctx:
            L.verify_attestation(old_twap, ORACLE_PUBKEY, NOW,
                                 max_age_secs=96 * 3_600)
        self.assertIn("never widened", str(ctx.exception))
        old_close = signed_attestation(
            "mSPY", SPY_CENTS, observed=NOW - 30 * 86_400,
            expires=NOW + 86_400)
        with self.assertRaises(L.LedgerError):
            L.verify_attestation(old_close, ORACLE_PUBKEY, NOW,
                                 max_age_secs=365 * 86_400)
        # Non-integer / negative budgets refuse, not silently apply.
        fresh = signed_attestation("BTCUSD", BTC_CENTS)
        for bad in (-1, True, "600", 601):
            with self.assertRaises(L.LedgerError):
                L.verify_attestation(fresh, ORACLE_PUBKEY, NOW,
                                     max_age_secs=bad)
        # At the cap and tighter still verify / tighten.
        L.verify_attestation(fresh, ORACLE_PUBKEY, NOW,
                             max_age_secs=360)
        with self.assertRaises(L.LedgerError):
            L.verify_attestation(fresh, ORACLE_PUBKEY, NOW,
                                 max_age_secs=30)
        # Liquidate end to end: the shared 96h budget no longer
        # freshens the BTC leg, and the vault stays MINTED.
        led, vault = self._locked()
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(vault))
        crashed_btc = signed_attestation(
            "BTCUSD", BTC_CENTS // 2, window_secs=300,
            observed=NOW - 3 * 86_400, expires=NOW + 86_400)
        with self.assertRaises(L.LedgerError):
            led.liquidate(vault["vault_id"], crashed_btc,
                          signed_attestation("mSPY", SPY_CENTS),
                          ORACLE_PUBKEY, NOW,
                          max_age_secs=96 * 3_600)
        self.assertEqual(vault["state"], "MINTED")
        self.assertEqual(led.status()["stale_attestation_vaults"], [])
        # Pre-guard / hand-edited state that did consume a stale
        # print is flagged, aged at consumption time.
        vault["mint_btc_attestation"] = dict(
            vault["mint_btc_attestation"],
            observed_at_unix=NOW - 3 * 86_400)
        self.assertEqual(led.status()["stale_attestation_vaults"],
                         [vault["vault_id"]])

    def test_format_validation_matches_rust_signer(self):
        # Payloads oracle.rs::Attestation::new cannot produce must
        # not verify in Python either, even correctly signed.
        bad = [
            signed_attestation("BTCUSD", BTC_CENTS,
                               kind="official_close", window_secs=0),
            signed_attestation("mSPY", SPY_CENTS, kind="banana"),
            signed_attestation("mSPY", SPY_CENTS, window_secs=60),
            signed_attestation("mSPY", SPY_CENTS, kind="twap",
                               window_secs=0),
            signed_attestation("mSPY", SPY_CENTS,
                               confidence_bps=10_001),
            signed_attestation("mSPY", SPY_CENTS, source='a"b'),
            signed_attestation("mSPY", SPY_CENTS, source="Finnhub"),
            signed_attestation("mSPY", SPY_CENTS,
                               expires=NOW - 60),  # expiry == observed
        ]
        for signed in bad:
            with self.assertRaises(L.LedgerError, msg=str(signed)):
                L.verify_attestation(signed, ORACLE_PUBKEY, NOW)

    def test_unknown_dispersion_fails_capped_policy(self):
        led, vault = self._locked()
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS,
                                        confidence_bps=0),
                     ORACLE_PUBKEY, NOW, max_confidence_bps=100)


class TestMintCollateralCheck(unittest.TestCase):
    """Mint re-prices collateral against a fresh BTCUSD leg.

    Regression: until 2026-12-12 the lock was sized from the
    operator-supplied propose-time BTC price and mint verified
    only the asset leg, so proposing at 10x the real BTC price
    minted US$ 10 of supply backed at an 18% collateral ratio.
    """

    def _locked(self, btc_price_cents=BTC_CENTS):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, btc_price_cents, NOW,
                            USER_PUBKEY)
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"], 1, NOW)
        return led, vault

    def test_inflated_propose_price_cannot_mint_underbacked(self):
        led, vault = self._locked(btc_price_cents=BTC_CENTS * 10)
        self.assertEqual(vault["required_lock_sats"], 3_789)
        with self.assertRaises(L.LedgerError) as ctx:
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, **mint_auth(vault))
        # 3,789 sats at the real price = 180 cents against 1,000
        # minted: 1,800 bps, far under the 15,000 bps line.
        self.assertIn("1800 bps", str(ctx.exception))
        self.assertEqual(vault["state"], "LOCKED")  # unchanged
        self.assertEqual(led.status()["synthetic_supply_cents"], 0)

    def test_btc_crash_between_propose_and_mint_refused(self):
        led, vault = self._locked()
        auth = mint_auth(vault)
        auth["signed_btc_attestation"] = signed_attestation(
            "BTCUSD", BTC_CENTS * 80 // 100)  # BTC -20%: CR 144%
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, **auth)
        self.assertEqual(vault["state"], "LOCKED")
        self.assertEqual(led.status()["synthetic_supply_cents"], 0)

    def test_thin_mint_above_line_mints_but_is_flagged(self):
        # BTC -10% after propose: CR 162%, above the 150% line,
        # below the 180% target. Phase 1 has no top-up/abort, so
        # the mint proceeds and status() flags the thin buffer.
        led, vault = self._locked()
        auth = mint_auth(vault)
        auth["signed_btc_attestation"] = signed_attestation(
            "BTCUSD", BTC_CENTS * 90 // 100)
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **auth)
        self.assertEqual(vault["state"], "MINTED")
        self.assertEqual(vault["mint_cr_bps"], 16_200)
        self.assertEqual(vault["mint_collateral_cents"], 1_620)
        self.assertEqual(led.status()["thin_mint_vaults"],
                         [vault["vault_id"]])
        # At-target mint is not thin.
        led2, _ = minted_ledger()
        self.assertEqual(led2.status()["thin_mint_vaults"], [])

    def test_mint_at_or_below_inclusive_line_refused_exactly(self):
        # The liquidation line is inclusive (WHITEPAPER.md
        # sections 3.4/10.1; simulate.py "LIQ = at or below"):
        # exactly 150% is liquidatable, so minting there is born
        # liquidatable. Regression: the rounded-bps comparison
        # allowed exactly 15,000 bps, and collateral of 1,499.6
        # cents (rounds to 1,500 / 15,000 bps) minted from below
        # the line. 40,000 sats at BTC US$ 37,500 is exactly
        # 1,500 cents against the 1,000-cent demo mint.
        for btc_cents in (3_750_000, 3_749_000):
            led = L.Ledger()
            vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                                USER_PUBKEY)
            led.lock(vault["vault_id"], TXID, 40_000, 1, NOW)
            self.assertEqual(
                L.collateral_value_cents(40_000, btc_cents), 1_500)
            auth = mint_auth(vault)
            auth["signed_btc_attestation"] = signed_attestation(
                "BTCUSD", btc_cents)
            with self.assertRaises(L.LedgerError):
                led.mint(vault["vault_id"],
                         signed_attestation("mSPY", SPY_CENTS),
                         ORACLE_PUBKEY, NOW, **auth)
            self.assertEqual(vault["state"], "LOCKED")
            self.assertEqual(led.status()["synthetic_supply_cents"], 0)
        # One satoshi over the exact line mints (thin, flagged),
        # even though the rounded mint_cr_bps still reads 15,000:
        # the exact comparison, not the rounded figure, gates.
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY)
        led.lock(vault["vault_id"], TXID, 40_001, 1, NOW)
        auth = mint_auth(vault)
        auth["signed_btc_attestation"] = signed_attestation(
            "BTCUSD", 3_750_000)
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **auth)
        self.assertEqual(vault["state"], "MINTED")
        self.assertEqual(vault["mint_cr_bps"], 15_000)
        self.assertEqual(led.status()["thin_mint_vaults"],
                         [vault["vault_id"]])

    def test_propose_below_class_a_target_refused(self):
        # The 180% Class A target is a floor: a 151% target
        # would lock 31,789 sats for the demo mint instead of
        # 37,895, a 1-point buffer over the liquidation line.
        led = L.Ledger()
        for cr in (15_000, 15_100, 17_999):
            with self.assertRaises(L.LedgerError):
                led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            USER_PUBKEY, cr_bps_target=cr)
        self.assertEqual(led.state["vaults"], {})  # unchanged
        # At the target and above it (WP6 proposes 200%) is fine.
        at = led.propose("mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY,
                         cr_bps_target=L.CLASS_A_TARGET_CR_BPS)
        self.assertEqual(at["required_lock_sats"], 37_895)
        above = led.propose("mAAPL", 1_000, BTC_CENTS, NOW,
                            USER_PUBKEY, cr_bps_target=20_000)
        self.assertGreater(above["required_lock_sats"], 37_895)
        # A pre-guard/hand-edited vault that proposed low and
        # minted above its own target is still thin against
        # the Class A buffer.
        led2, vault = minted_ledger()
        vault["collateral_ratio_bps"] = 15_100
        vault["mint_cr_bps"] = 16_000
        self.assertEqual(led2.status()["thin_mint_vaults"],
                         [vault["vault_id"]])

    def test_missing_wrong_or_stale_btc_leg_refused(self):
        led, vault = self._locked()
        att = signed_attestation("mSPY", SPY_CENTS)
        auth = mint_auth(vault)
        del auth["signed_btc_attestation"]
        with self.assertRaises(L.LedgerError):  # no BTC leg
            led.mint(vault["vault_id"], att, ORACLE_PUBKEY, NOW,
                     **auth)
        auth = mint_auth(vault)
        auth["signed_btc_attestation"] = signed_attestation(
            "mAAPL", 35_405)  # equity leg in the BTC slot
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"], att, ORACLE_PUBKEY, NOW,
                     **auth)
        auth = mint_auth(vault)
        auth["signed_btc_attestation"] = signed_attestation(
            "BTCUSD", BTC_CENTS, observed=NOW - 420)  # stale TWAP
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"], att, ORACLE_PUBKEY, NOW,
                     **auth)
        self.assertEqual(vault["state"], "LOCKED")  # unchanged
        self.assertEqual(led.status()["synthetic_supply_cents"], 0)


class TestFeeSplit(unittest.TestCase):
    """WHITEPAPER.md fee table: 50% of mint/redeem fees to the
    insurance fund. Before 2026-12-11 the ledger routed 0%."""

    def test_split_fee_odd_cent_to_insurance(self):
        self.assertEqual(L.split_fee(1_000), (500, 500))
        self.assertEqual(L.split_fee(1), (1, 0))
        self.assertEqual(L.split_fee(0), (0, 0))

    def test_mint_fee_half_funds_insurance(self):
        led, _ = minted_ledger(value_cents=1_000_000)
        st = led.status()
        self.assertEqual(st["fees_collected_cents"], 1_000)
        self.assertEqual(st["insurance_fees_cents"], 500)
        self.assertEqual(st["treasury_fees_cents"], 500)
        self.assertEqual(st["insurance_fund_cents"], 500)
        self.assertEqual(st["insurance_shortfall_cents"], 49_450)

    def test_pre_split_state_file_backfills(self):
        old = {"vaults": {}, "synthetic_supply_cents": 0,
               "fees_collected_cents": 7, "insurance_fund_cents": 3,
               "insurance_draws_cents": 0, "haircuts_cents": 0,
               "seq": 0, "log": []}
        st = L.Ledger(old).status()
        self.assertEqual(st["insurance_fees_cents"], 0)
        self.assertEqual(st["insurance_fund_cents"], 3)



class TestDispersionCapEnforced(unittest.TestCase):
    """Mint/liquidate enforce the 1% dispersion cap by default.

    Regression: both producer legs publish measured dispersion and
    emit nothing on >1% disagreement (ORACLE_SPEC.md sections 2/5),
    but the consumer never checked it -- mint defaulted
    max_confidence_bps to None, the CLI never passed one, and
    liquidate accepted none, so a correctly signed attestation
    with confidence_bps 5000 (or 0, unknown) minted and liquidated
    like a tight one. Publishing dispersion the consumer ignores
    is the unchecked-confidence failure mode.
    """

    def _locked(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            USER_PUBKEY)
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"], 1, NOW)
        return led, vault

    def test_mint_default_refuses_unknown_and_wide_asset_leg(self):
        for conf in (0, 101, 5_000):
            led, vault = self._locked()
            with self.assertRaises(L.LedgerError, msg=f"conf={conf}"):
                led.mint(vault["vault_id"],
                         signed_attestation("mSPY", SPY_CENTS,
                                            confidence_bps=conf),
                         ORACLE_PUBKEY, NOW, **mint_auth(vault))
            self.assertEqual(vault["state"], "LOCKED")
            self.assertEqual(
                led.status()["synthetic_supply_cents"], 0)

    def test_mint_default_refuses_wide_btc_leg_boundary_mints(self):
        led, vault = self._locked()
        auth = mint_auth(vault)
        auth["signed_btc_attestation"] = signed_attestation(
            "BTCUSD", BTC_CENTS, confidence_bps=101)
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, **auth)
        self.assertEqual(vault["state"], "LOCKED")
        # Exactly at the 1% cap on both legs mints.
        auth["signed_btc_attestation"] = signed_attestation(
            "BTCUSD", BTC_CENTS, confidence_bps=100)
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS,
                                    confidence_bps=100),
                 ORACLE_PUBKEY, NOW, **auth)
        self.assertEqual(vault["state"], "MINTED")
        self.assertEqual(led.status()["wide_dispersion_vaults"], [])

    def test_cap_may_tighten_never_widen(self):
        led, vault = self._locked()
        for bad_cap in (101, 10_000, 0, -1, "100"):
            with self.assertRaises(L.LedgerError, msg=repr(bad_cap)):
                led.mint(vault["vault_id"],
                         signed_attestation("mSPY", SPY_CENTS),
                         ORACLE_PUBKEY, NOW,
                         max_confidence_bps=bad_cap,
                         **mint_auth(vault))
        self.assertEqual(vault["state"], "LOCKED")
        # A tighter cap refuses a 10 bp print the default allows.
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, max_confidence_bps=5,
                     **mint_auth(vault))
        self.assertEqual(vault["state"], "LOCKED")

    def test_liquidate_refuses_unknown_and_wide_either_leg(self):
        led, vault = minted_ledger(value_cents=1_000_000,
                                   cr_bps=20_000)
        good_btc = signed_attestation("BTCUSD", BTC_CENTS // 2)
        good_asset = signed_attestation(
            "mSPY", SPY_CENTS * 110 // 100)
        for btc, asset in (
                (signed_attestation("BTCUSD", BTC_CENTS // 2,
                                    confidence_bps=0), good_asset),
                (good_btc,
                 signed_attestation("mSPY", SPY_CENTS * 110 // 100,
                                    confidence_bps=5_000))):
            with self.assertRaises(L.LedgerError):
                led.liquidate(vault["vault_id"], btc, asset,
                              ORACLE_PUBKEY, NOW)
            self.assertEqual(vault["state"], "MINTED")
        led.liquidate(vault["vault_id"], good_btc, good_asset,
                      ORACLE_PUBKEY, NOW)
        self.assertEqual(vault["state"], "DEFAULTED")
        self.assertEqual(led.status()["wide_dispersion_vaults"], [])

    def test_status_flags_legacy_wide_dispersion(self):
        led, vault = minted_ledger()
        self.assertEqual(led.status()["wide_dispersion_vaults"], [])
        vault["mint_attestation"]["confidence_bps"] = 0
        self.assertEqual(led.status()["wide_dispersion_vaults"],
                         [vault["vault_id"]])


class TestAttestationProvenance(unittest.TestCase):
    """Mint/liquidate require the spec'd two-source provenance.

    Regression: the consumer checked the source slug's shape
    only, so a correctly signed single-vendor print ("nasdaq" /
    "kraken") claiming confidence_bps=1, or an equity TWAP from
    a hand-typed source (no such Phase 1 feed), minted and
    liquidated like the ORACLE_SPEC.md section 2 two-source
    print. The dispersion cap trusts the claimed spread; the
    slug is the only provenance signal in the payload.
    """

    def _locked(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            USER_PUBKEY)
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"], 1, NOW)
        return led, vault

    def test_mint_refuses_single_vendor_and_equity_twap(self):
        cases = (
            # Single-vendor equity close, tight claimed spread.
            (signed_attestation("mSPY", SPY_CENTS, source="nasdaq",
                                confidence_bps=1),
             signed_attestation("BTCUSD", BTC_CENTS)),
            # Single-venue BTC leg.
            (signed_attestation("mSPY", SPY_CENTS),
             signed_attestation("BTCUSD", BTC_CENTS, source="kraken",
                                confidence_bps=1)),
            # Equity TWAP: no such Phase 1 feed exists.
            (signed_attestation("mSPY", SPY_CENTS, kind="twap",
                                window_secs=60,
                                source="nasdaq-yahoo"),
             signed_attestation("BTCUSD", BTC_CENTS)),
        )
        for equity, btc in cases:
            led, vault = self._locked()
            auth = mint_auth(vault)
            auth["signed_btc_attestation"] = btc
            with self.assertRaises(L.LedgerError):
                led.mint(vault["vault_id"], equity,
                         ORACLE_PUBKEY, NOW, **auth)
            self.assertEqual(vault["state"], "LOCKED")
            self.assertEqual(
                led.status()["synthetic_supply_cents"], 0)

    def test_liquidate_refuses_wrong_source_and_status_flags(self):
        led, vault = minted_ledger(value_cents=1_000_000,
                                   cr_bps=20_000)
        self.assertEqual(led.status()["wrong_source_vaults"], [])
        with self.assertRaises(L.LedgerError):
            led.liquidate(
                vault["vault_id"],
                signed_attestation("BTCUSD", BTC_CENTS // 2,
                                   source="kraken"),
                signed_attestation("mSPY", SPY_CENTS * 110 // 100),
                ORACLE_PUBKEY, NOW)
        self.assertEqual(vault["state"], "MINTED")
        # Pre-guard / hand-edited record flags in status().
        vault["mint_btc_attestation"]["source"] = "kraken"
        self.assertEqual(led.status()["wrong_source_vaults"],
                         [vault["vault_id"]])


class TestAttestationReplay(unittest.TestCase):
    """Freshness is a window, not an ordering.

    Regression: an official close stays usable for 96h, so a
    vault minted on the current close could be liquidated on an
    older, higher close -- still fresh, correctly signed, and
    never the current price (reproduced: debt doubled, healthy
    180% vault DEFAULTED). The reverse selection (older low
    close hiding debt) and an older BTCUSD print inside its
    TWAP window are the same hole. Mint/liquidate now refuse
    any print older than one this ledger already accepted for
    that asset; equal timestamps stay legal.
    """

    def test_liquidate_refuses_replayed_older_prints(self):
        led, vault = minted_ledger()
        supply = led.status()["synthetic_supply_cents"]
        # Older equity close at 2x the mint price: would
        # liquidate a healthy vault if accepted.
        with self.assertRaises(L.LedgerError):
            led.liquidate(
                vault["vault_id"],
                signed_attestation("BTCUSD", BTC_CENTS,
                                   observed=NOW - 30),
                signed_attestation("mSPY", SPY_CENTS * 2,
                                   observed=NOW - 86_400,
                                   expires=NOW + 86_400),
                ORACLE_PUBKEY, NOW)
        # Older BTCUSD print (still inside the TWAP freshness
        # window) at half price: same selection on the other leg.
        with self.assertRaises(L.LedgerError):
            led.liquidate(
                vault["vault_id"],
                signed_attestation("BTCUSD", BTC_CENTS // 2,
                                   observed=NOW - 120),
                signed_attestation("mSPY", SPY_CENTS),
                ORACLE_PUBKEY, NOW)
        self.assertEqual(vault["state"], "MINTED")
        self.assertEqual(led.status()["synthetic_supply_cents"],
                         supply)
        self.assertEqual(
            led.status()["replayed_attestation_vaults"], [])
        self.assertEqual(
            led.status()["latest_attestation_observed_at_unix"],
            {"mSPY": NOW - 60, "BTCUSD": NOW - 60})
        # The same-timestamp shock still liquidates: marking to
        # the mint close is not a replay.
        led.liquidate(
            vault["vault_id"],
            signed_attestation("BTCUSD", BTC_CENTS // 2),
            signed_attestation("mSPY", SPY_CENTS * 110 // 100),
            ORACLE_PUBKEY, NOW)
        self.assertEqual(vault["state"], "DEFAULTED")
        # Pre-guard / hand-edited record flags in status().
        vault["liquidation"]["asset_attestation"][
            "observed_at_unix"] = NOW - 86_400
        self.assertEqual(
            led.status()["replayed_attestation_vaults"],
            [vault["vault_id"]])

    def test_mint_refuses_print_older_than_accepted(self):
        led, first = minted_ledger()
        second = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                             USER_PUBKEY)
        led.lock(second["vault_id"], "cd" * 32,
                 second["required_lock_sats"], 1, NOW)
        supply = led.status()["synthetic_supply_cents"]
        with self.assertRaises(L.LedgerError):
            led.mint(second["vault_id"],
                     signed_attestation(
                         "mSPY", SPY_CENTS,
                         observed=NOW - 86_400,
                         expires=NOW + 86_400),
                     ORACLE_PUBKEY, NOW, **mint_auth(second))
        self.assertEqual(second["state"], "LOCKED")
        self.assertEqual(led.status()["synthetic_supply_cents"],
                         supply)
        # The current close mints the second vault fine.
        led.mint(second["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(second))
        self.assertEqual(second["state"], "MINTED")
        self.assertEqual(
            led.status()["replayed_attestation_vaults"], [])

    def test_edited_mint_leg_replay_refuses_further_booking(self):
        # Regression (2026-12-13): the replay flag was not a
        # gate. Editing a second vault's mint leg a day
        # backwards -- still fresh inside the 96h official-
        # close window, price unchanged, so the mint-record
        # audit re-derived clean -- lit
        # replayed_attestation_vaults yet fund_insurance still
        # booked on top of a timeline priced from the past.
        led, first = minted_ledger()
        second = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                             USER_PUBKEY)
        led.lock(second["vault_id"], "cd" * 32,
                 second["required_lock_sats"], 1, NOW)
        # Equal timestamps stay legal: the same close mints
        # the second vault and further booking proceeds.
        led.mint(second["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(second))
        led.fund_insurance(100, NOW)
        fund = led.status()["insurance_fund_cents"]
        second["mint_attestation"]["observed_at_unix"] = \
            NOW - 86_400
        second["mint_attestation"]["expires_at_unix"] = \
            NOW + 86_400
        self.assertEqual(
            led.status()["replayed_attestation_vaults"],
            [second["vault_id"]])
        self.assertEqual(
            led.status()["mint_record_mismatch_vaults"], [])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        self.assertEqual(led.status()["insurance_fund_cents"],
                         fund)

    def test_edited_liquidation_leg_replay_refuses_booking(self):
        # Cross-vault form: a liquidation leg edited backwards
        # past another vault's newer mint print -- still after
        # its own mint leg and fresh at liquidation, so the
        # liquidation-record audit re-derives clean -- must
        # refuse further booking, not only flag.
        led = L.Ledger()
        old = led.propose("mSPY", 1_000, BTC_CENTS, NOW - 3_600,
                          USER_PUBKEY)
        led.lock(old["vault_id"], TXID,
                 old["required_lock_sats"], 1, NOW - 3_600)
        auth = mint_auth(old)
        auth["signed_btc_attestation"] = signed_attestation(
            "BTCUSD", BTC_CENTS, observed=NOW - 3_660)
        led.mint(old["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS,
                                    observed=NOW - 3_660,
                                    expires=NOW + 86_400),
                 ORACLE_PUBKEY, NOW - 3_600, **auth)
        newer = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            USER_PUBKEY)
        led.lock(newer["vault_id"], "cd" * 32,
                 newer["required_lock_sats"], 1, NOW)
        led.mint(newer["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(newer))
        led.liquidate(
            old["vault_id"],
            signed_attestation("BTCUSD", BTC_CENTS // 2),
            signed_attestation("mSPY", SPY_CENTS * 110 // 100),
            ORACLE_PUBKEY, NOW)
        self.assertEqual(
            led.status()["replayed_attestation_vaults"], [])
        old["liquidation"]["asset_attestation"][
            "observed_at_unix"] = NOW - 1_800
        self.assertEqual(
            led.status()["replayed_attestation_vaults"],
            [old["vault_id"]])
        self.assertEqual(
            led.status()["liquidation_record_mismatch_vaults"],
            [])
        fund = led.status()["insurance_fund_cents"]
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        self.assertEqual(led.status()["insurance_fund_cents"],
                         fund)


class TestLiquidation(unittest.TestCase):
    """WP6 shock row: 200% position, BTC -50%, asset +10% -> 90.91%."""

    def _shock(self, fund_cents):
        led, vault = minted_ledger(value_cents=1_000_000, cr_bps=20_000)
        led.fund_insurance(fund_cents, NOW)
        btc = signed_attestation("BTCUSD", BTC_CENTS // 2)
        asset = signed_attestation("mSPY", SPY_CENTS * 110 // 100)
        return led, vault, btc, asset

    def test_shock_gap_draw_and_default(self):
        led, vault, btc, asset = self._shock(fund_cents=40_000)
        led.liquidate(vault["vault_id"], btc, asset, ORACLE_PUBKEY, NOW)
        liq = vault["liquidation"]
        self.assertEqual(liq["cr_bps"], 9_091)          # 90.91%
        # 72,436 * 1.1 floors to 79,679 cents, so debt is 1,099,992
        self.assertEqual(liq["debt_cents"], 1_099_992)
        self.assertEqual(liq["collateral_cents"], 1_000_000)
        # 40,000 seeded + 500 mint-fee share (50% of the 1,000-cent
        # mint fee, WHITEPAPER.md fee table)
        self.assertEqual(liq["fund_draw_cents"], 40_500)
        self.assertEqual(liq["haircut_cents"], 59_492)
        self.assertEqual(vault["state"], "DEFAULTED")    # not settled
        self.assertEqual(led.status()["insurance_fund_cents"], 0)

    def test_fund_covering_gap_liquidates_without_haircut(self):
        led, vault, btc, asset = self._shock(fund_cents=150_000)
        led.liquidate(vault["vault_id"], btc, asset, ORACLE_PUBKEY, NOW)
        self.assertEqual(vault["state"], "LIQUIDATED")
        self.assertEqual(vault["liquidation"]["haircut_cents"], 0)
        self.assertEqual(led.status()["insurance_fund_cents"], 50_508)

    def test_liquidation_collateral_unsettled_flagged(self):
        # Liquidation is accounting only: the lock UTXO does not
        # move, so status must flag the collateral as unsettled
        # rather than letting DEFAULTED read as recovered.
        led, vault, btc, asset = self._shock(fund_cents=40_000)
        self.assertEqual(
            led.status()["liquidation_collateral_unsettled_vaults"], [])
        led.liquidate(vault["vault_id"], btc, asset, ORACLE_PUBKEY, NOW)
        self.assertEqual(vault["liquidation"]["collateral_sats_unsettled"],
                         vault["locked_sats"])
        self.assertEqual(
            led.status()["liquidation_collateral_unsettled_vaults"],
            [vault["vault_id"]])
        # A booked disposition clears the flag.
        vault["release_txid"] = "ab" * 32
        self.assertEqual(
            led.status()["liquidation_collateral_unsettled_vaults"], [])

    def test_matured_refund_after_liquidation_flagged(self):
        # The pre-signed refund matures regardless of ledger
        # state: after liquidation it would return the full lock
        # on top of the written-off synthetic (double recovery),
        # so refund_matured_open_vaults must include LIQUIDATED /
        # DEFAULTED, not only open positions.
        led, vault, btc, asset = self._shock(fund_cents=150_000)
        led.liquidate(vault["vault_id"], btc, asset, ORACLE_PUBKEY, NOW)
        self.assertEqual(vault["state"], "LIQUIDATED")
        vault["refund_evidence"] = {"locktime_unix": NOW - 1}
        self.assertEqual(
            led.status(now_unix=NOW)["refund_matured_open_vaults"],
            [vault["vault_id"]])
        # Without a clock it stays unknown, not "none matured".
        self.assertEqual(
            led.status()["refund_matured_open_vaults"], [])

    def test_wp6_fund_at_target_covers_half_the_gap(self):
        # WP6 acceptance row: fund exactly at the 5% target when the
        # simultaneous shock hits. Supply is 999,000 (value minus
        # mint fee), target 49,950; the mint-fee share contributes
        # 500, the operator seeds the rest -- fees alone (0.05% of
        # minted value per mint) need ~100x supply turnover to reach
        # the target, so a young fund is seeded or it is not at
        # target. Gap 99,992: draw 49,950, haircut 50,042 (5.01% of
        # supply), matching simulate.py section (d): a fall to ~91%
        # CR leaves a ~5% residual haircut after a 5% fund.
        led, vault = minted_ledger(value_cents=1_000_000, cr_bps=20_000)
        target = led.status()["insurance_target_cents"]
        self.assertEqual(target, 49_950)
        led.fund_insurance(target - led.status()["insurance_fund_cents"],
                           NOW)
        self.assertEqual(led.status()["insurance_shortfall_cents"], 0)
        btc = signed_attestation("BTCUSD", BTC_CENTS // 2)
        asset = signed_attestation("mSPY", SPY_CENTS * 110 // 100)
        led.liquidate(vault["vault_id"], btc, asset, ORACLE_PUBKEY, NOW)
        liq = vault["liquidation"]
        self.assertEqual(liq["cr_bps"], 9_091)
        self.assertEqual(liq["fund_draw_cents"], 49_950)
        self.assertEqual(liq["haircut_cents"], 50_042)
        self.assertEqual(vault["state"], "DEFAULTED")
        st = led.status()
        self.assertEqual(st["insurance_fund_cents"], 0)
        self.assertEqual(st["insurance_draws_cents"], 49_950)
        self.assertEqual(st["haircuts_cents"], 50_042)

    def test_shock_cr_matches_simulate(self):
        # simulate.py cr_after(2.00, -0.50, +0.10) = 0.909090...;
        # the ledger's integer row must land on the same bps.
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        import simulate
        self.assertAlmostEqual(simulate.cr_after(2.00, -0.50, 0.10),
                               0.9090909091, places=9)
        led, vault, btc, asset = self._shock(fund_cents=1)  # fund size does not move CR
        led.liquidate(vault["vault_id"], btc, asset, ORACLE_PUBKEY, NOW)
        self.assertEqual(vault["liquidation"]["cr_bps"],
                         round(simulate.cr_after(2.00, -0.50, 0.10)
                               * 10_000))

    def test_healthy_position_refuses_liquidation(self):
        led, vault = minted_ledger()
        btc = signed_attestation("BTCUSD", BTC_CENTS)
        asset = signed_attestation("mSPY", SPY_CENTS)
        with self.assertRaises(L.LedgerError):
            led.liquidate(vault["vault_id"], btc, asset, ORACLE_PUBKEY, NOW)
        self.assertEqual(vault["state"], "MINTED")

    def test_liquidation_at_inclusive_line_exactly(self):
        # Exactly 150% liquidates (inclusive line, WHITEPAPER.md
        # sections 3.4/10.1). Regression: the rounded-bps gate
        # refused ratio >= 15,000, so the boundary position the
        # whitepaper says is liquidated could never be. 40,000
        # sats at BTC US$ 37,500 is exactly 1,500 cents against
        # the flat 1,000-cent debt; no gap, no haircut.
        def minted_with_lock(locked_sats):
            led = L.Ledger()
            vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                                USER_PUBKEY)
            led.lock(vault["vault_id"], TXID, locked_sats, 1, NOW)
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, **mint_auth(vault))
            return led, vault

        led, vault = minted_with_lock(40_000)
        led.liquidate(vault["vault_id"],
                      signed_attestation("BTCUSD", 3_750_000),
                      signed_attestation("mSPY", SPY_CENTS),
                      ORACLE_PUBKEY, NOW)
        self.assertEqual(vault["state"], "LIQUIDATED")
        self.assertEqual(vault["liquidation"]["cr_bps"], 15_000)
        self.assertEqual(vault["liquidation"]["fund_draw_cents"], 0)
        self.assertEqual(vault["liquidation"]["haircut_cents"], 0)
        # One satoshi over the exact line refuses, even though
        # the rounded ratio still reads 15,000 bps.
        led2, vault2 = minted_with_lock(40_001)
        with self.assertRaises(L.LedgerError):
            led2.liquidate(vault2["vault_id"],
                           signed_attestation("BTCUSD", 3_750_000),
                           signed_attestation("mSPY", SPY_CENTS),
                           ORACLE_PUBKEY, NOW)
        self.assertEqual(vault2["state"], "MINTED")



class TestUnverifiedProvenance(unittest.TestCase):
    """Caller-supplied lock/release must never pass as chain-checked.

    Regression: the plain CLI lock/release booked any 64-hex txid
    with invented numbers, indistinguishable in status() from a
    Signet-verified WP5 round trip.
    """

    def test_plain_lock_and_release_recorded_unverified(self):
        led, vault = minted_ledger()
        self.assertFalse(vault["lock_chain_verified"])
        self.assertEqual(led.status()["unverified_lock_vaults"],
                         [vault["vault_id"]])
        digest = hashlib.sha256(L.burn_message(vault)).digest()
        user_pubkey, sig = _sign(7, digest)
        led.burn(vault["vault_id"], user_pubkey, sig,
                 (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex(), NOW,
                 mldsa_pubkey_hex=(b"\x02" * 1952).hex(),
                 mldsa_verifier=lambda *a: True)
        led.release(vault["vault_id"], "cd" * 32, NOW)
        self.assertFalse(vault["release_chain_verified"])
        st = led.status()
        self.assertEqual(st["unverified_release_vaults"],
                         [vault["vault_id"]])
        self.assertIn("UNVERIFIED", led.state["log"][-1]["detail"])

    def test_legacy_records_without_flags(self):
        # Pre-flag state files: recorded evidence counts as verified,
        # a bare txid does not.
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY)
        del vault["lock_chain_verified"], vault["release_chain_verified"]
        vault["lock_txid"] = TXID
        self.assertEqual(led.status()["unverified_lock_vaults"],
                         [vault["vault_id"]])
        vault["lock_evidence"] = {"txid": TXID}
        self.assertEqual(led.status()["unverified_lock_vaults"], [])

    def test_cli_plain_lock_release_need_acknowledgement(self):
        import contextlib
        import io
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ledger.json")
            base = ["--ledger", path, "--now", str(NOW)]
            mldsa_pub = os.path.join(tmp, "mldsa.pub")
            with open(mldsa_pub, "w") as fh:
                fh.write((b"\x02" * 1952).hex() + "\n")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                rc = L.main(base + ["propose", "mSPY", "1000",
                                    str(BTC_CENTS), USER_PUBKEY,
                                    GENERATOR_PUBKEY,  # HP key
                                    mldsa_pub])
            self.assertEqual(rc, 0)
            vid = json.loads(out.getvalue())["vault_id"]
            lock_args = base + ["lock", vid, TXID, "37895", "1"]
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                rc = L.main(lock_args)
            self.assertEqual(rc, 1)
            self.assertIn("lock-chain", err.getvalue())
            # Refusal left the saved state untouched.
            self.assertEqual(
                L.Ledger.load(path).state["vaults"][vid]["state"],
                "PROPOSED")
            with contextlib.redirect_stdout(io.StringIO()):
                rc = L.main(lock_args + ["--unverified-offline"])
            self.assertEqual(rc, 0)
            led = L.Ledger.load(path)
            self.assertEqual(led.status()["unverified_lock_vaults"],
                             [vid])
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                rc = L.main(base + ["release", vid, "cd" * 32])
            self.assertEqual(rc, 1)
            self.assertIn("release-chain", err.getvalue())



class TestVaultAddressBinding(unittest.TestCase):
    """The lock must pay the MuSig2 vault, not any tb1p address.

    Golden values are the Rust `mirror-vault address` output for
    the secret-1 (G) and secret-2 (2G) test keys, so the Python
    derivation is pinned against the other implementation, not
    against itself.
    """

    HP_PUBKEY = ("02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7"
                 "abac09b95c709ee5")  # 2G
    BOUND = "tb1p405nwnnqu3gcl77xrxcde0vw26jc5ffae540a50cm6cffcxxstkqnrc39g"

    def test_derivation_matches_rust_golden_and_is_order_free(self):
        out = L.derive_vault_address(GENERATOR_PUBKEY, self.HP_PUBKEY)
        self.assertEqual(
            out["aggregate_pubkey"],
            "3b46d262d2f610e9038b44beabdfe97ab5a0feb89870acc2264edfb7f63ec2ec")
        self.assertEqual(
            out["taproot_output_key"],
            "abe9374e60e4518ffbc619b0dcbd8e56a58a253dcd2afed1f8deb094e0c682ec")
        self.assertEqual(out["vault_address"], self.BOUND)
        self.assertEqual(
            L.derive_vault_address(self.HP_PUBKEY, GENERATOR_PUBKEY),
            out)

    def test_same_key_twice_and_non_point_refused(self):
        with self.assertRaises(L.LedgerError):
            L.derive_vault_address(GENERATOR_PUBKEY, GENERATOR_PUBKEY)
        with self.assertRaises(L.LedgerError):
            # x = 0 is not on secp256k1 (0 + 7 is a non-residue).
            L.derive_vault_address(GENERATOR_PUBKEY, "02" + "00" * 32)

    def test_negated_party_key_refused_and_flagged_in_status(self):
        # -G differs from G only in the 02/03 prefix; whoever knows
        # secret 1 knows its negation too, so the pair is one
        # secret holding both shares, not a 2-of-2. Until
        # 2026-12-12 this proposed and derived a normal address.
        negated = "03" + GENERATOR_PUBKEY[2:]
        with self.assertRaises(L.LedgerError):
            L.derive_vault_address(GENERATOR_PUBKEY, negated)
        led = L.Ledger()
        with self.assertRaises(L.LedgerError):
            led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                        GENERATOR_PUBKEY, hp_pubkey_hex=negated)
        self.assertEqual(led.state["vaults"], {})
        # Pre-guard / hand-edited state is flagged, never trusted.
        vault = self._bound_vault(led)
        self.assertEqual(
            led.status()["single_secret_party_key_vaults"], [])
        vault["hp_pubkey"] = negated
        self.assertEqual(
            led.status()["single_secret_party_key_vaults"],
            [vault["vault_id"]])

    def _bound_vault(self, led):
        return led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                           GENERATOR_PUBKEY,
                           hp_pubkey_hex=self.HP_PUBKEY)

    def test_propose_binds_address_and_status_lists_unbound(self):
        led = L.Ledger()
        vault = self._bound_vault(led)
        self.assertEqual(vault["vault_address"], self.BOUND)
        self.assertEqual(vault["hp_pubkey"], self.HP_PUBKEY)
        self.assertEqual(led.status()["unbound_vaults"], [])
        legacy = led.propose("mAAPL", 1_000, BTC_CENTS, NOW,
                             GENERATOR_PUBKEY)
        self.assertIsNone(legacy["vault_address"])
        self.assertEqual(led.status()["unbound_vaults"],
                         [legacy["vault_id"]])

    def test_reused_key_pair_refused_fresh_address_per_lock(self):
        # The aggregate is a pure function of the two party keys,
        # so proposing again with the same pair -- even for the
        # other asset, even with the roles swapped -- would reuse
        # the vault address. Fresh address per lock is a design
        # rule; the ledger enforces it, not the operator's memory.
        led = L.Ledger()
        vault = self._bound_vault(led)
        with self.assertRaises(L.LedgerError):
            led.propose("mAAPL", 1_000, BTC_CENTS, NOW,
                        GENERATOR_PUBKEY,
                        hp_pubkey_hex=self.HP_PUBKEY)
        with self.assertRaises(L.LedgerError):
            led.propose("mAAPL", 1_000, BTC_CENTS, NOW,
                        self.HP_PUBKEY,
                        hp_pubkey_hex=GENERATOR_PUBKEY)
        self.assertEqual(list(led.state["vaults"]),
                         [vault["vault_id"]])
        self.assertEqual(led.status()["reused_vault_addresses"], [])

    def test_fresh_hp_key_gets_fresh_address_and_status_flags_reuse(self):
        led = L.Ledger()
        first = self._bound_vault(led)
        point = L._point_mul(L._G, 3)
        hp3 = (bytes([0x02 | (point[1] & 1)])
               + point[0].to_bytes(32, "big")).hex()
        second = led.propose("mAAPL", 1_000, BTC_CENTS, NOW,
                             GENERATOR_PUBKEY, hp_pubkey_hex=hp3)
        self.assertNotEqual(second["vault_address"],
                            first["vault_address"])
        self.assertEqual(led.status()["reused_vault_addresses"], [])
        # A pre-guard / hand-edited record sharing the address is
        # flagged, never silently trusted.
        second["vault_address"] = first["vault_address"]
        self.assertEqual(led.status()["reused_vault_addresses"],
                         [self.BOUND])

    def test_reused_address_refuses_booking_until_fixed(self):
        # The flag alone was not a gate: a pre-guard second
        # vault bound to the first vault's address -- same
        # party keys, its own creation entry naming them, so
        # each binding re-derives cleanly -- lit
        # reused_vault_addresses yet still booked.
        led = L.Ledger()
        first = self._bound_vault(led)
        point = L._point_mul(L._G, 3)
        hp3 = (bytes([0x02 | (point[1] & 1)])
               + point[0].to_bytes(32, "big")).hex()
        second = led.propose("mAAPL", 1_000, BTC_CENTS, NOW,
                             GENERATOR_PUBKEY, hp_pubkey_hex=hp3)
        self.assertEqual(
            led.status()["reused_address_mismatch_vaults"], [])
        saved = {key: second[key] for key in (
            "hp_pubkey", "vault_address", "aggregate_pubkey",
            "taproot_output_key")}
        for key in saved:
            second[key] = first[key]
        for entry in led.state["log"]:
            if entry.get("vault_id") == second["vault_id"] \
                    and entry.get("to") == "PROPOSED":
                entry["detail"] = led._propose_detail(second)
        self.assertEqual(
            led.status()["binding_record_mismatch_vaults"], [])
        self.assertEqual(
            led.status()["reused_address_mismatch_vaults"],
            sorted([first["vault_id"], second["vault_id"]]))
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        self.assertEqual(led.state["insurance_fund_cents"], 0)
        # The chain paths refuse the reused vault too.
        ev = {"txid": TXID,
              "locked_sats": second["required_lock_sats"],
              "confirmations": 3, "block_hash": "00" * 32,
              "vault_address": self.BOUND, "vout_index": 1}
        with self.assertRaises(L.LedgerError):
            led.lock_verified(second["vault_id"], ev, NOW)
        self.assertEqual(second["state"], "PROPOSED")
        # Fixed visibly, booking resumes.
        second.update(saved)
        for entry in led.state["log"]:
            if entry.get("vault_id") == second["vault_id"] \
                    and entry.get("to") == "PROPOSED":
                entry["detail"] = led._propose_detail(second)
        self.assertEqual(
            led.status()["reused_address_mismatch_vaults"], [])
        self.assertEqual(led.fund_insurance(100, NOW), 100)

    def test_lock_to_other_address_refused_state_unchanged(self):
        # A confirmed payment of the exact amount to a different
        # tb1p address (e.g. the user's own single-sig wallet) is
        # not 2-of-2 backing and must not lock the vault.
        led = L.Ledger()
        vault = self._bound_vault(led)
        ev = {"txid": TXID, "locked_sats": vault["required_lock_sats"],
              "confirmations": 3, "block_hash": "00" * 32,
              "vault_address": "tb1p" + "q" * 58, "vout_index": 1}
        with self.assertRaises(L.LedgerError):
            led.lock_verified(vault["vault_id"], ev, NOW)
        self.assertEqual(vault["state"], "PROPOSED")
        ev["vault_address"] = self.BOUND
        record_refund_for(led, vault)
        out = led.lock_verified(vault["vault_id"], ev, NOW)
        self.assertEqual(out["state"], "LOCKED")

    def test_unbound_vault_refused_on_chain_paths(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            GENERATOR_PUBKEY)
        ev = {"txid": TXID, "locked_sats": vault["required_lock_sats"],
              "confirmations": 3, "block_hash": "00" * 32, "vault_address": self.BOUND,
              "vout_index": 1}
        with self.assertRaises(L.LedgerError):
            led.lock_verified(vault["vault_id"], ev, NOW)
        with self.assertRaises(L.LedgerError):
            led.record_lock_broadcast(vault["vault_id"], ev, NOW)
        self.assertEqual(vault["state"], "PROPOSED")
        # Legacy unbound is flagged as unbound, not mismatched.
        self.assertEqual(
            led.status()["vault_address_mismatch_vaults"], [])

    def test_edited_stored_address_refused_and_flagged(self):
        # The binding was read back from the stored string, so
        # editing vault_address to the owner's single-signature
        # P2TR payout booked a payment there as 2-of-2 backing
        # (reproduced 2026-12-13). The chain paths now re-derive
        # the binding from the party keys, like the payout
        # binding always did.
        led = L.Ledger()
        vault = self._bound_vault(led)
        self.assertEqual(
            led.status()["vault_address_mismatch_vaults"], [])
        vault["vault_address"] = vault["user_payout_addresses"][1]
        self.assertEqual(
            led.status()["vault_address_mismatch_vaults"],
            [vault["vault_id"]])
        ev = {"txid": TXID, "locked_sats": vault["required_lock_sats"],
              "confirmations": 3, "block_hash": "00" * 32,
              "vault_address": vault["vault_address"],
              "vout_index": 1}
        with self.assertRaises(L.LedgerError):
            record_refund_for(led, vault)
        with self.assertRaises(L.LedgerError):
            led.lock_verified(vault["vault_id"], ev, NOW)
        with self.assertRaises(L.LedgerError):
            led.record_lock_broadcast(vault["vault_id"], ev, NOW)
        self.assertEqual(vault["state"], "PROPOSED")
        self.assertNotIn("refund_evidence", vault)

    def test_swapped_hp_key_or_aggregate_refused_and_flagged(self):
        # Same hole from the other side: keep the address, swap
        # the recorded HP key (or just the aggregate) after
        # propose -- the stored binding no longer names the
        # recorded parties, so nothing chain-checked may book.
        led = L.Ledger()
        vault = self._bound_vault(led)
        point = L._point_mul(L._G, 3)
        vault["hp_pubkey"] = (
            bytes([0x02 | (point[1] & 1)])
            + point[0].to_bytes(32, "big")).hex()
        self.assertEqual(
            led.status()["vault_address_mismatch_vaults"],
            [vault["vault_id"]])
        ev = {"txid": TXID, "locked_sats": vault["required_lock_sats"],
              "confirmations": 3, "block_hash": "00" * 32, "vault_address": self.BOUND,
              "vout_index": 1}
        with self.assertRaises(L.LedgerError):
            led.lock_verified(vault["vault_id"], ev, NOW)
        self.assertEqual(vault["state"], "PROPOSED")
        vault["hp_pubkey"] = self.HP_PUBKEY
        vault["aggregate_pubkey"] = "00" * 32
        self.assertEqual(
            led.status()["vault_address_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.lock_verified(vault["vault_id"], ev, NOW)
        self.assertEqual(vault["state"], "PROPOSED")


class TestPayoutAddressBinding(unittest.TestCase):
    """The release must pay the owner, not any tb1 address.

    The burn authorisation binds the amount, not the destination,
    so without this binding a release diverted to the HP's own
    wallet would book as a successful round trip. Golden P2WPKH is
    the BIP 173 / Rust `mirror-vault pubkey` output for secret 1.
    """

    HP_PUBKEY = TestVaultAddressBinding.HP_PUBKEY
    BOUND_VAULT = TestVaultAddressBinding.BOUND
    PAYOUTS = ["tb1qw508d6qejxtdg4y5r3zarvary0c5xw7kxpjzsx",
               "tb1pmfr3p9j00pfxjh0zmgp99y8zftmd3s5pmedqhyptwy6lm87"
               "hf5ssk79hv2"]
    HP_WALLET = "tb1qfcd449mq4jzglm9ess9ykqjhua4f7npzrymrmd"

    def test_derivation_golden_and_ripemd160_vectors(self):
        self.assertEqual(
            L.derive_user_payout_addresses(GENERATOR_PUBKEY),
            self.PAYOUTS)
        # Standard RIPEMD-160 vectors pin the pure-Python fallback
        # used when OpenSSL has no legacy provider.
        self.assertEqual(L._ripemd160_pure(b"").hex(),
                         "9c1185a5c5e9fc54612808977ee8f548b2258d31")
        self.assertEqual(L._ripemd160_pure(b"abc").hex(),
                         "8eb208f7e05d987a9b044a8e98c6b087f15a0bfc")
        self.assertEqual(
            L._ripemd160_pure(b"a" * 1_000_000).hex(),
            "52783243c1697bdbe16d37f97f68f08325dc1528")
        with self.assertRaises(L.LedgerError):
            L.derive_user_payout_addresses("02" + "00" * 32)

    def _burned_vault(self, led):
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            GENERATOR_PUBKEY,
                            hp_pubkey_hex=self.HP_PUBKEY)
        locked = vault["required_lock_sats"]
        vault["state"] = "BURNED"  # mint/burn covered elsewhere
        vault["locked_sats"] = locked
        vault["lock_txid"] = TXID
        vault["lock_evidence"] = {"vout_index": 1,
                                  "vault_address": self.BOUND_VAULT}
        book_authorisation_records(led, vault)
        return vault

    def _release_evidence(self, vault, user_address):
        locked = vault["locked_sats"]
        nominal = L.release_sats(locked)
        paid = nominal - 990  # 99 vB at 10 sat/vB, P2WPKH payout
        return {"txid": "cd" * 32, "lock_txid": TXID,
                "lock_vout_index": 1,
                "vault_address": self.BOUND_VAULT,
                "locked_sats": locked,
                "expected_release_sats": nominal,
                "paid_sats": paid, "onchain_fee_sats": 990,
                "miner_fee_sats": locked - paid,
                "redeem_fee_sats": locked - nominal,
                "user_address": user_address, "confirmations": 2, "block_hash": "00" * 32}

    def _release_broadcast_evidence(self, vault, user_address):
        # validate_raw_release_tx shape: signature verified
        # locally, no confirmations yet.
        ev = self._release_evidence(vault, user_address)
        del ev["confirmations"], ev["block_hash"]
        ev.update(kind="release", signature_verified=True,
                  broadcast=True)
        return ev

    def test_propose_binds_payouts(self):
        led = L.Ledger()
        vault = self._burned_vault(led)
        self.assertEqual(vault["user_payout_addresses"], self.PAYOUTS)

    def test_diverted_release_refused_owner_p2tr_accepted(self):
        led = L.Ledger()
        vault = self._burned_vault(led)
        for diverted in (self.HP_WALLET, self.BOUND_VAULT,
                         "tb1q" + "q" * 38):
            with self.assertRaises(L.LedgerError):
                led.release_verified(
                    vault["vault_id"],
                    self._release_evidence(vault, diverted), NOW)
            self.assertEqual(vault["state"], "BURNED")
        out = led.release_verified(
            vault["vault_id"],
            self._release_evidence(vault, self.PAYOUTS[1]), NOW)
        self.assertEqual(out["state"], "RELEASED")

    def test_diverted_broadcast_refused_and_tamper_refused(self):
        led = L.Ledger()
        vault = self._burned_vault(led)
        with self.assertRaises(L.LedgerError):
            led.record_release_broadcast(
                vault["vault_id"],
                self._release_broadcast_evidence(vault, self.HP_WALLET), NOW)
        self.assertNotIn("release_broadcast", vault)
        # A hand-edited stored list naming the HP wallet must not
        # widen the bound set: derivation wins, mismatch refuses.
        vault["user_payout_addresses"] = [self.HP_WALLET]
        with self.assertRaises(L.LedgerError):
            led.record_release_broadcast(
                vault["vault_id"],
                self._release_broadcast_evidence(vault, self.HP_WALLET), NOW)
        # Deleted stored list: the creation entry named the
        # payouts, so the record no longer re-derives and even
        # the owner's own payout refuses until the list is
        # restored visibly (binding-record gate, 2026-12-13).
        del vault["user_payout_addresses"]
        with self.assertRaises(L.LedgerError):
            led.record_release_broadcast(
                vault["vault_id"],
                self._release_broadcast_evidence(vault, self.HP_WALLET), NOW)
        with self.assertRaises(L.LedgerError):
            led.record_release_broadcast(
                vault["vault_id"],
                self._release_broadcast_evidence(vault, self.PAYOUTS[0]), NOW)
        vault["user_payout_addresses"] = list(self.PAYOUTS)
        out = led.record_release_broadcast(
            vault["vault_id"],
            self._release_broadcast_evidence(vault, self.PAYOUTS[0]), NOW)
        self.assertEqual(out["state"], "BURNED")


class TestUtxoUniqueness(unittest.TestCase):
    """One UTXO backs one vault; one release closes one vault.

    Regression: the same confirmed lock output (right bound
    address, right amount) could be booked against a second
    vault with a fresh nonce and minted against twice -- supply
    backed by sats counted twice.
    """

    HP_PUBKEY = TestVaultAddressBinding.HP_PUBKEY
    BOUND = TestVaultAddressBinding.BOUND

    def _bound(self, led, asset="mSPY"):
        # Fresh HP key per vault: propose refuses a reused vault
        # address, and these tests need several live vaults.
        self._hp_secret = getattr(self, "_hp_secret", 1) + 1
        point = L._point_mul(L._G, self._hp_secret)
        hp = (bytes([0x02 | (point[1] & 1)])
              + point[0].to_bytes(32, "big")).hex()
        return led.propose(asset, 1_000, BTC_CENTS, NOW,
                           GENERATOR_PUBKEY, hp_pubkey_hex=hp)

    def _lock_ev(self, vault, txid=TXID, vout=1):
        return {"txid": txid, "locked_sats": vault["required_lock_sats"],
                "confirmations": 3, "block_hash": "00" * 32,
                "vault_address": vault["vault_address"],
                "vout_index": vout}

    def _lock_broadcast_ev(self, vault, txid=TXID, vout=1):
        # validate_raw_lock_tx shape: no confirmations yet.
        return {"txid": txid,
                "locked_sats": vault["required_lock_sats"],
                "required_sats": vault["required_lock_sats"],
                "vault_address": vault["vault_address"],
                "vout_index": vout, "rbf_signaling": False}

    def test_same_lock_utxo_refused_second_vault_other_vout_ok(self):
        led = L.Ledger()
        a, b, c = self._bound(led), self._bound(led), self._bound(led)
        record_refund_for(led, a)
        led.lock_verified(a["vault_id"], self._lock_ev(a), NOW)
        record_refund_for(led, b)
        with self.assertRaises(L.LedgerError):  # same UTXO again
            led.lock_verified(b["vault_id"], self._lock_ev(b), NOW)
        self.assertEqual(b["state"], "PROPOSED")  # unchanged
        # The same tx funding a second vault through a different
        # output is legitimate and stays legal (its refund must
        # spend that output). A fresh vault: b's recorded refund
        # spends vout 1 and cannot be silently replaced -- both
        # refunds would remain valid spends.
        b2 = self._bound(led)
        record_refund_for(led, b2, vout=2)
        led.lock_verified(b2["vault_id"], self._lock_ev(b2, vout=2),
                          NOW)
        self.assertEqual(b2["state"], "LOCKED")
        # A broadcast reserves its UTXO before confirmation.
        record_refund_for(led, c, lock_txid="ef" * 32)
        led.record_lock_broadcast(
            c["vault_id"],
            self._lock_broadcast_ev(c, txid="ef" * 32), NOW)
        d = self._bound(led)
        record_refund_for(led, d, lock_txid="ef" * 32)
        with self.assertRaises(L.LedgerError):
            led.lock_verified(
                d["vault_id"], self._lock_ev(d, txid="ef" * 32), NOW)
        with self.assertRaises(L.LedgerError):
            led.record_lock_broadcast(
                d["vault_id"],
                self._lock_broadcast_ev(d, txid="ef" * 32), NOW)
        self.assertEqual(led.status()["duplicate_lock_utxos"], [])

    def test_plain_lock_txid_cannot_back_or_release_another(self):
        led = L.Ledger()
        a = led.propose("mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY)
        b = led.propose("mAAPL", 1_000, BTC_CENTS, NOW, USER_PUBKEY)
        led.lock(a["vault_id"], TXID, a["required_lock_sats"], 1, NOW)
        # Plain lock names no vout: the whole tx is spoken for.
        with self.assertRaises(L.LedgerError):
            led.lock(b["vault_id"], TXID, b["required_lock_sats"], 1, NOW)
        self.assertEqual(b["state"], "PROPOSED")
        led.lock(b["vault_id"], "cd" * 32, b["required_lock_sats"], 1, NOW)
        # Nor can a's lock tx be booked as b's release, or one
        # release tx close both vaults.
        for vault, asset in ((a, "mSPY"), (b, "mAAPL")):
            led.mint(vault["vault_id"],
                     signed_attestation(
                         asset, SPY_CENTS if asset == "mSPY" else 35_405),
                     ORACLE_PUBKEY, NOW, **mint_auth(vault))
            digest = hashlib.sha256(L.burn_message(vault)).digest()
            pubkey, sig = _sign(7, digest)
            led.burn(vault["vault_id"], pubkey, sig,
                     (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex(), NOW,
                     mldsa_pubkey_hex=(b"\x02" * 1952).hex(),
                     mldsa_verifier=lambda *args: True)
        with self.assertRaises(L.LedgerError):  # a's lock as release
            led.release(b["vault_id"], TXID, NOW)
        led.release(a["vault_id"], "12" * 32, NOW)
        with self.assertRaises(L.LedgerError):  # same release twice
            led.release(b["vault_id"], "12" * 32, NOW)
        self.assertEqual(b["state"], "BURNED")  # unchanged
        led.release(b["vault_id"], "34" * 32, NOW)
        self.assertEqual(led.status()["duplicate_release_txids"], [])

    def test_status_flags_pre_guard_duplicates(self):
        # A hand-edited / pre-guard state file: status must say so
        # instead of presenting double-counted backing as sound.
        led = L.Ledger()
        a, b = self._bound(led), self._bound(led)
        record_refund_for(led, a)
        led.lock_verified(a["vault_id"], self._lock_ev(a), NOW)
        b["lock_txid"] = TXID
        b["lock_evidence"] = self._lock_ev(b)
        b["release_txid"] = "12" * 32
        a["release_txid"] = "12" * 32
        status = led.status()
        self.assertEqual(status["duplicate_lock_utxos"], [f"{TXID}:1"])
        self.assertEqual(status["duplicate_release_txids"], ["12" * 32])

    def test_duplicate_lock_claim_refuses_mint_and_fund(self):
        # Regression: the duplicate above was only flagged in
        # status(); copying one vault's lock txid onto a second
        # LOCKED record minted both -- 1,998 cents of supply
        # against one lock. Booking transitions now refuse while
        # any claim conflict exists, state unchanged.
        led = L.Ledger()
        a = led.propose("mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY)
        b = led.propose("mAAPL", 1_000, BTC_CENTS, NOW, USER_PUBKEY)
        led.lock(a["vault_id"], TXID, a["required_lock_sats"], 1, NOW)
        b["state"] = "LOCKED"
        # Pre-guard record: its log replays to LOCKED and names
        # b's own lock, only the duplicated claim is corrupt
        # (state/log and lock-record gates are separate).
        led.state["log"].append({
            "at_unix": NOW, "vault_id": b["vault_id"],
            "from": "PROPOSED", "to": "LOCKED",
            "detail": f"lock {'cd' * 32} "
                      f"{b['required_lock_sats']} sats (1 conf) "
                      "[UNVERIFIED caller-supplied, not "
                      "chain-checked]"})
        b["lock_txid"] = TXID
        b["locked_sats"] = b["required_lock_sats"]
        for vault, asset, price in ((a, "mSPY", SPY_CENTS),
                                    (b, "mAAPL", 35_405)):
            with self.assertRaises(L.LedgerError):
                led.mint(vault["vault_id"],
                         signed_attestation(asset, price),
                         ORACLE_PUBKEY, NOW, **mint_auth(vault))
            self.assertEqual(vault["state"], "LOCKED")
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        self.assertEqual(led.state["synthetic_supply_cents"], 0)
        self.assertEqual(led.state["insurance_fund_cents"], 0)
        # Fixing the record visibly re-opens the gate.
        b["lock_txid"] = "cd" * 32
        led.mint(a["vault_id"], signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(a))
        self.assertEqual(a["state"], "MINTED")

    def test_lock_release_same_tx_across_vaults_refuses_mint(self):
        # One tx booked as a's lock and b's release is a conflict
        # even though neither duplicate list names it.
        led = L.Ledger()
        a = led.propose("mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY)
        b = led.propose("mAAPL", 1_000, BTC_CENTS, NOW, USER_PUBKEY)
        led.lock(a["vault_id"], TXID, a["required_lock_sats"], 1, NOW)
        b["release_txid"] = TXID
        self.assertEqual(led.status()["duplicate_lock_utxos"], [])
        self.assertEqual(led.status()["duplicate_release_txids"], [])
        with self.assertRaises(L.LedgerError):
            led.mint(a["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, **mint_auth(a))
        self.assertEqual(a["state"], "LOCKED")
        self.assertEqual(led.state["synthetic_supply_cents"], 0)


    def test_own_lock_or_refund_txid_cannot_book_as_release(self):
        # Regression: the claim maps exempted the same vault and
        # omitted the pre-signed refund, so the funding tx
        # itself booked as the cooperative release -- RELEASED
        # while the lock UTXO sat unspent, no flag firing. One
        # tx is one event: not its own spend, not two spend
        # categories.
        led = L.Ledger()
        vault = self._bound(led)
        record_refund_for(led, vault)
        refund_txid = vault["refund_evidence"]["txid"]
        led.lock_verified(vault["vault_id"], self._lock_ev(vault),
                          NOW)
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(vault, secret=1))
        digest = hashlib.sha256(L.burn_message(vault)).digest()
        pubkey, sig = _sign(1, digest)
        led.burn(vault["vault_id"], pubkey, sig,
                 (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex(), NOW,
                 mldsa_pubkey_hex=(b"\x02" * 1952).hex(),
                 mldsa_verifier=lambda *args: True)
        with self.assertRaises(L.LedgerError):  # own lock tx
            led.release(vault["vault_id"], TXID, NOW)
        with self.assertRaises(L.LedgerError):  # own refund tx
            led.release(vault["vault_id"], refund_txid, NOW)
        self.assertEqual(vault["state"], "BURNED")  # unchanged
        led.release(vault["vault_id"], "12" * 32, NOW)
        self.assertEqual(vault["state"], "RELEASED")
        self.assertEqual(led.status()["chain_claim_conflicts"], [])

    def test_refund_txid_claimed_at_record_and_conflicts_flagged(self):
        # The pre-signed refund claims its txid when recorded:
        # it cannot be its own lock tx, a second vault cannot
        # record the same refund tx, and no lock may reuse it.
        # Pre-guard/hand-edited collisions flag in status() and
        # refuse booking transitions.
        led = L.Ledger()
        a, b = self._bound(led), self._bound(led)
        with self.assertRaises(L.LedgerError):  # spends itself
            record_refund_for(led, a, txid=TXID)
        record_refund_for(led, a)
        with self.assertRaises(L.LedgerError):  # same refund tx
            record_refund_for(
                led, b, txid=a["refund_evidence"]["txid"])
        with self.assertRaises(L.LedgerError):  # lock reuses it
            led.lock(a["vault_id"],
                     a["refund_evidence"]["txid"],
                     a["required_lock_sats"], 1, NOW)
        self.assertEqual(a["state"], "PROPOSED")  # unchanged
        # Hand-edited: release booked on the lock tx, seizure
        # booked on the release tx.
        a["lock_txid"] = TXID
        a["release_txid"] = TXID
        a["seizure_txid"] = TXID
        conflicts = led.status()["chain_claim_conflicts"]
        self.assertIn(f"lock/release {TXID}", conflicts)
        self.assertIn(f"spend {TXID}", conflicts)
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        self.assertEqual(led.state["insurance_fund_cents"], 0)


class TestRefundGate(unittest.TestCase):
    """No recorded refund, no funding (research/sota-dlc.md R3).

    Regression: the pre-signed refund existed but the ledger
    neither recorded nor gated on it, so an operator could fund
    the 2-of-2 vault without a unilateral exit and discover the
    bricked collateral only when the operator stalled.
    """

    HP_PUBKEY = TestVaultAddressBinding.HP_PUBKEY

    def _bound(self, led):
        return led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                           GENERATOR_PUBKEY,
                           hp_pubkey_hex=self.HP_PUBKEY)

    def _lock_ev(self, vault, txid=TXID, vout=1):
        return {"txid": txid, "locked_sats": vault["required_lock_sats"],
                "confirmations": 3, "block_hash": "00" * 32, "vault_address": BOUND_VAULT_ADDR,
                "vout_index": vout}

    def _lock_broadcast_ev(self, vault):
        ev = self._lock_ev(vault)
        del ev["confirmations"], ev["block_hash"]
        ev.update(required_sats=vault["required_lock_sats"],
                  rbf_signaling=False)
        return ev

    def test_funding_without_refund_refused_both_paths(self):
        led = L.Ledger()
        vault = self._bound(led)
        with self.assertRaises(L.LedgerError):
            led.record_lock_broadcast(
                vault["vault_id"], self._lock_broadcast_ev(vault),
                NOW)
        with self.assertRaises(L.LedgerError):
            led.lock_verified(vault["vault_id"],
                              self._lock_ev(vault), NOW)
        self.assertEqual(vault["state"], "PROPOSED")
        self.assertNotIn("lock_broadcast", vault)
        # Record the refund spending exactly this UTXO: both
        # paths open, in runbook order.
        record_refund_for(led, vault)
        led.record_lock_broadcast(
            vault["vault_id"], self._lock_broadcast_ev(vault), NOW)
        out = led.lock_verified(vault["vault_id"],
                                self._lock_ev(vault), NOW)
        self.assertEqual(out["state"], "LOCKED")
        self.assertEqual(led.status(now_unix=NOW)["no_refund_vaults"],
                         [])

    def test_refund_for_other_utxo_does_not_open_gate(self):
        led = L.Ledger()
        vault = self._bound(led)
        record_refund_for(led, vault, vout=2)
        with self.assertRaises(L.LedgerError):
            led.lock_verified(vault["vault_id"],
                              self._lock_ev(vault, vout=1), NOW)
        self.assertEqual(vault["state"], "PROPOSED")

    def test_record_refund_refusals_state_unchanged(self):
        led = L.Ledger()
        vault = self._bound(led)
        bad = (
            refund_evidence(vault, signature_verified=False),
            refund_evidence(vault, kind="release"),
            refund_evidence(vault, locktime=NOW + 3_600),
            refund_evidence(vault, locktime=334_758),
            refund_evidence(
                vault,
                user_address="tb1qfcd449mq4jzglm9ess9ykqjhua4f7npzrymrmd"),
            refund_evidence(vault, redeem_fee_sats=38),
            refund_evidence(vault, broadcast=True),
        )
        for ev in bad:
            with self.assertRaises(L.LedgerError):
                led.record_refund(vault["vault_id"], ev, NOW)
            self.assertNotIn("refund_evidence", vault)
        record_refund_for(led, vault)
        # Same refund again: idempotent. A different one (later
        # locktime) is refused: the earlier still spends.
        record_refund_for(led, vault)
        with self.assertRaises(L.LedgerError):
            led.record_refund(
                vault["vault_id"],
                refund_evidence(vault, txid="56" * 32,
                                locktime=NOW + 30 * 86_400), NOW)
        self.assertEqual(vault["refund_evidence"]["txid"],
                         refund_evidence(vault)["txid"])

    def test_mint_refuses_matured_refund_and_status_flags(self):
        led = L.Ledger()
        vault = self._bound(led)
        locktime = NOW + L.REFUND_MIN_LEAD_SECS
        record_refund_for(led, vault, locktime=locktime)
        led.lock_verified(vault["vault_id"], self._lock_ev(vault), NOW)
        # At the locktime the refund has matured: minting would
        # issue supply against collateral the user can already
        # spend alone.
        auth = mint_auth(vault, secret=1)
        auth["signed_btc_attestation"] = signed_attestation(
            "BTCUSD", BTC_CENTS, observed=locktime - 60)
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS,
                                        observed=locktime - 60),
                     ORACLE_PUBKEY, locktime, **auth)
        self.assertEqual(vault["state"], "LOCKED")
        status = led.status(now_unix=locktime)
        self.assertEqual(status["refund_matured_open_vaults"],
                         [vault["vault_id"]])
        self.assertEqual(status["no_refund_vaults"], [])

    def test_mint_refuses_refund_inside_min_lead(self):
        # Regression: the 6h lead was checked only when the
        # refund was recorded, so a vault could mint a minute
        # before the locktime and the supply was born against
        # collateral the user could spend alone almost
        # immediately. The lead must still hold at issuance.
        led = L.Ledger()
        vault = self._bound(led)
        record_refund_for(
            led, vault, locktime=NOW + L.REFUND_MIN_LEAD_SECS)
        led.lock_verified(vault["vault_id"], self._lock_ev(vault), NOW)
        # One second later the remaining lead is inside the
        # minimum: refused.
        auth = mint_auth(vault, secret=1)
        auth["signed_btc_attestation"] = signed_attestation(
            "BTCUSD", BTC_CENTS, observed=NOW - 59)
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS,
                                        observed=NOW - 59),
                     ORACLE_PUBKEY, NOW + 1, **auth)
        self.assertEqual(vault["state"], "LOCKED")
        self.assertEqual(led.state["synthetic_supply_cents"], 0)
        # Exactly at the lead, mint proceeds (same boundary as
        # record_refund).
        out = led.mint(vault["vault_id"],
                       signed_attestation("mSPY", SPY_CENTS),
                       ORACLE_PUBKEY, NOW, **mint_auth(vault, secret=1))
        self.assertEqual(out["state"], "MINTED")

    def test_edited_refund_locktime_cannot_mint(self):
        # Regression: the stored refund record was never held
        # to its log entry, so editing locktime_unix a year out
        # (log still naming the real locktime 6h out) minted a
        # minute before the actual refund matured, no flag.
        led = L.Ledger()
        vault = self._bound(led)
        locktime = NOW + L.REFUND_MIN_LEAD_SECS
        record_refund_for(led, vault, locktime=locktime)
        led.lock_verified(vault["vault_id"], self._lock_ev(vault), NOW)
        self.assertEqual(
            led.status(now_unix=NOW)["refund_record_mismatch_vaults"],
            [])
        vault["refund_evidence"]["locktime_unix"] = NOW + 365 * 86_400
        self.assertEqual(
            led.status(now_unix=NOW)["refund_record_mismatch_vaults"],
            [vault["vault_id"]])
        mint_now = locktime - 60
        auth = mint_auth(vault, secret=1)
        auth["signed_btc_attestation"] = signed_attestation(
            "BTCUSD", BTC_CENTS, observed=mint_now - 60)
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS,
                                        observed=mint_now - 60),
                     ORACLE_PUBKEY, mint_now, **auth)
        self.assertEqual(vault["state"], "LOCKED")
        self.assertEqual(led.state["synthetic_supply_cents"], 0)

    def test_deleted_or_flipped_refund_record_refused(self):
        # Deleting the record must not let a different refund
        # be recorded over the logged one (the earlier locktime
        # still governs on chain), and flipping the verified
        # flag or payout address must flag and refuse funding.
        led = L.Ledger()
        vault = self._bound(led)
        record_refund_for(led, vault)
        del vault["refund_evidence"]
        self.assertEqual(
            led.status(now_unix=NOW)["refund_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            record_refund_for(led, vault, txid="56" * 32,
                              locktime=NOW + 30 * 86_400)
        self.assertNotIn("refund_evidence", vault)
        led2 = L.Ledger()
        vault2 = self._bound(led2)
        record_refund_for(led2, vault2)
        vault2["refund_evidence"]["signature_verified"] = False
        self.assertEqual(
            led2.status(now_unix=NOW)["refund_record_mismatch_vaults"],
            [vault2["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led2.lock_verified(vault2["vault_id"],
                               self._lock_ev(vault2), NOW)
        self.assertEqual(vault2["state"], "PROPOSED")

    def test_status_flags_chain_funded_without_refund(self):
        led = L.Ledger()
        vault = self._bound(led)
        vault["lock_broadcast"] = self._lock_ev(vault)  # legacy
        self.assertEqual(led.status(now_unix=NOW)["no_refund_vaults"],
                         [vault["vault_id"]])


class TestSeizureBooking(unittest.TestCase):
    """Seized-collateral disposition booking (seizure-chain).

    Liquidation is accounting only; until this path existed the
    unsettled flag could never clear through the ledger, and the
    matured-refund flag never stood down. Destination policy is
    deliberately not judged -- outputs are recorded verbatim.
    """

    HP_PUBKEY = TestVaultAddressBinding.HP_PUBKEY
    BOUND = TestVaultAddressBinding.BOUND
    FUND = "tb1qfcd449mq4jzglm9ess9ykqjhua4f7npzrymrmd"

    def _liquidated(self, led, state="LIQUIDATED"):
        # Proposed/recorded a week ago so the recorded refund
        # (locktime NOW - 1) is a consistent record that has
        # already matured at NOW, as the seizure paths require.
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW - 8 * 86_400,
                            GENERATOR_PUBKEY,
                            hp_pubkey_hex=self.HP_PUBKEY)
        led.record_refund(
            vault["vault_id"],
            refund_evidence(vault, locktime=NOW - 1), NOW - 8 * 86_400)
        locked = vault["required_lock_sats"]
        vault["state"] = state  # liquidation covered elsewhere
        vault["locked_sats"] = locked
        vault["lock_txid"] = TXID
        vault["lock_evidence"] = {"vout_index": 1,
                                  "vault_address": self.BOUND}
        vault["liquidation"] = {"collateral_sats_unsettled": locked}
        return vault

    def _evidence(self, vault, **overrides):
        locked = vault["locked_sats"]
        ev = {"kind": "seizure", "txid": "56" * 32,
              "lock_txid": TXID, "lock_vout_index": 1,
              "vault_address": self.BOUND, "locked_sats": locked,
              "outputs": [{"address": self.FUND,
                           "sats": locked - 5_990},
                          {"address": OWNER_PAYOUT, "sats": 5_000}],
              "seized_sats": locked - 990, "miner_fee_sats": 990,
              "onchain_fee_sats": 990, "confirmations": 2, "block_hash": "00" * 32}
        ev.update(overrides)
        return ev

    def test_booking_clears_unsettled_and_matured_flags(self):
        led = L.Ledger()
        vault = self._liquidated(led)
        status = led.status(now_unix=NOW)
        self.assertEqual(
            status["liquidation_collateral_unsettled_vaults"],
            [vault["vault_id"]])
        self.assertEqual(status["refund_matured_open_vaults"],
                         [vault["vault_id"]])
        out = led.seizure_verified(vault["vault_id"],
                                   self._evidence(vault), NOW)
        self.assertEqual(out["state"], "LIQUIDATED")  # distinction kept
        self.assertEqual(out["seized_sats"],
                         vault["locked_sats"] - 990)
        self.assertEqual(
            out["liquidation"]["collateral_sats_unsettled"], 0)
        status = led.status(now_unix=NOW)
        self.assertEqual(
            status["liquidation_collateral_unsettled_vaults"], [])
        # UTXO spent: the matured refund can no longer settle.
        self.assertEqual(status["refund_matured_open_vaults"], [])
        # Idempotent re-book; a different disposition is refused.
        led.seizure_verified(vault["vault_id"],
                             self._evidence(vault), NOW)
        with self.assertRaises(L.LedgerError):
            led.seizure_verified(
                vault["vault_id"],
                self._evidence(vault, txid="78" * 32), NOW)

    def test_settled_seizure_broadcast_rerun_refuses_clean(self):
        # Settlement keeps the LIQUIDATED state, so unlike
        # lock/release/refund the state cannot stop a re-run
        # of seizure-broadcast: until 2026-12-14 it passed the
        # pre-POST gate, wrote a fresh broadcast attempt for
        # the already-booked txid (a pending field the audit
        # flags as a mismatch -- reproduced), and POSTed a
        # confirmed spend. Now the broadcast refuses before
        # any attempt is written, recording an attempt for a
        # settled txid is a no-op, and a different settled
        # txid refuses the attempt outright.
        led = L.Ledger()
        vault = self._liquidated(led)
        ev = self._evidence(vault)
        led.seizure_verified(vault["vault_id"], ev, NOW)
        with self.assertRaises(L.LedgerError):
            led.record_seizure_broadcast(
                vault["vault_id"],
                self._broadcast_evidence(vault), NOW)
        led.record_broadcast_attempt(
            vault["vault_id"], "seizure", ev["txid"], NOW)
        self.assertNotIn("broadcast_attempt", vault)
        self.assertEqual(
            led.status(now_unix=NOW)[
                "broadcast_attempt_mismatch_vaults"], [])
        with self.assertRaises(L.LedgerError):
            led.record_broadcast_attempt(
                vault["vault_id"], "seizure", "78" * 32, NOW)

    def test_resolved_pending_attempt_recovers_by_rebooking(self):
        # Books written before the settled-attempt gate can
        # hold a pending attempt a settled record already
        # resolves: flagged as a mismatch, and every booking
        # refused -- wedged. Re-booking the same seizure tx
        # is the recovery: it clears the field.
        led = L.Ledger()
        vault = self._liquidated(led)
        ev = self._evidence(vault)
        led.seizure_verified(vault["vault_id"], ev, NOW)
        vault["broadcast_attempt"] = {
            "kind": "seizure", "txid": ev["txid"],
            "at_unix": NOW}
        led.state["log"].append({
            "at_unix": NOW, "vault_id": vault["vault_id"],
            "from": "LIQUIDATED", "to": "LIQUIDATED",
            "detail": L.Ledger._broadcast_attempt_detail(
                "seizure", ev["txid"])})
        self.assertEqual(
            led.status(now_unix=NOW)[
                "broadcast_attempt_mismatch_vaults"],
            [vault["vault_id"]])
        led.seizure_verified(vault["vault_id"], ev, NOW)
        self.assertNotIn("broadcast_attempt", vault)
        self.assertEqual(
            led.status(now_unix=NOW)[
                "broadcast_attempt_mismatch_vaults"], [])

    def test_recorded_refund_never_books_as_seizure(self):
        led = L.Ledger()
        vault = self._liquidated(led, state="DEFAULTED")
        with self.assertRaises(L.LedgerError):
            led.seizure_verified(
                vault["vault_id"],
                self._evidence(
                    vault,
                    txid=vault["refund_evidence"]["txid"]), NOW)
        self.assertNotIn("seizure_txid", vault)

    def _broadcast_evidence(self, vault, **overrides):
        ev = self._evidence(vault)
        ev.pop("confirmations"); ev.pop("block_hash")
        ev.update({"signature_verified": True, "broadcast": True,
                   "vsize": 130})
        ev.update(overrides)
        return ev

    def test_broadcast_recorded_but_not_settled_until_chain(self):
        led = L.Ledger()
        vault = self._liquidated(led)
        ev = self._broadcast_evidence(vault)
        led.record_seizure_broadcast(vault["vault_id"], ev, NOW)
        self.assertEqual(vault["state"], "LIQUIDATED")
        self.assertNotIn("seizure_txid", vault)
        status = led.status(now_unix=NOW)
        # Broadcast is not settlement: still unsettled, refund
        # flag still up, and the unconfirmed broadcast is named.
        self.assertEqual(
            status["liquidation_collateral_unsettled_vaults"],
            [vault["vault_id"]])
        self.assertEqual(status["refund_matured_open_vaults"],
                         [vault["vault_id"]])
        self.assertEqual(
            status["seizure_broadcast_unconfirmed_vaults"],
            [vault["vault_id"]])
        led.record_seizure_broadcast(vault["vault_id"], ev, NOW)
        with self.assertRaises(L.LedgerError):  # different spend
            led.record_seizure_broadcast(
                vault["vault_id"],
                self._broadcast_evidence(vault, txid="78" * 32), NOW)
        # Chain confirmation of a different txid is refused;
        # the broadcast txid settles and clears every flag.
        with self.assertRaises(L.LedgerError):
            led.seizure_verified(
                vault["vault_id"],
                self._evidence(vault, txid="78" * 32), NOW)
        led.seizure_verified(vault["vault_id"],
                             self._evidence(vault), NOW)
        status = led.status(now_unix=NOW)
        self.assertEqual(
            status["seizure_broadcast_unconfirmed_vaults"], [])
        self.assertEqual(
            status["liquidation_collateral_unsettled_vaults"], [])

    def test_broadcast_refund_live_and_unsigned_refused(self):
        led = L.Ledger()
        vault = self._liquidated(led)
        for bad in (
                self._broadcast_evidence(
                    vault,
                    txid=vault["refund_evidence"]["txid"]),
                self._broadcast_evidence(
                    vault, signature_verified=False),
                self._broadcast_evidence(
                    vault, outputs=[{"address": self.BOUND,
                                     "sats": vault["locked_sats"]
                                     - 990}])):
            with self.assertRaises(L.LedgerError):
                led.record_seizure_broadcast(
                    vault["vault_id"], bad, NOW)
            self.assertNotIn("seizure_broadcast", vault)
        vault["state"] = "MINTED"
        with self.assertRaises(L.LedgerError):
            led.record_seizure_broadcast(
                vault["vault_id"], self._broadcast_evidence(vault),
                NOW)

    def test_fabricated_seizure_record_flagged_and_refused(self):
        # Regression: the stored seizure record was never held
        # to its log entries, so hand-writing seizure_txid /
        # seized_sats / chain-verified and zeroing the
        # unsettled sats (no entry, no chain evidence) cleared
        # the unsettled and matured-refund flags and presented
        # collateral still in the vault as recovered.
        led = L.Ledger()
        vault = self._liquidated(led)
        self.assertEqual(
            led.status(now_unix=NOW)[
                "seizure_record_mismatch_vaults"], [])
        vault["seizure_txid"] = "56" * 32
        vault["seized_sats"] = vault["locked_sats"] - 990
        vault["seizure_chain_verified"] = True
        vault["liquidation"]["collateral_sats_unsettled"] = 0
        self.assertEqual(
            led.status(now_unix=NOW)[
                "seizure_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.seizure_verified(vault["vault_id"],
                                 self._evidence(vault), NOW)
        with self.assertRaises(L.LedgerError):
            led.record_seizure_broadcast(
                vault["vault_id"],
                self._broadcast_evidence(vault), NOW)
        # Zeroing the unsettled sats alone flags the same way.
        led2 = L.Ledger()
        vault2 = self._liquidated(led2)
        vault2["liquidation"]["collateral_sats_unsettled"] = 0
        self.assertEqual(
            led2.status(now_unix=NOW)[
                "seizure_record_mismatch_vaults"],
            [vault2["vault_id"]])

    def test_deleted_or_edited_seizure_record_refused(self):
        # Deleting a booked seizure must not let a second,
        # different disposition book over the logged one (the
        # lock UTXO spends once), and editing the booked
        # outputs away from the log entry must flag.
        led = L.Ledger()
        vault = self._liquidated(led)
        led.record_seizure_broadcast(
            vault["vault_id"], self._broadcast_evidence(vault),
            NOW)
        led.seizure_verified(vault["vault_id"],
                             self._evidence(vault), NOW)
        self.assertEqual(
            led.status(now_unix=NOW)[
                "seizure_record_mismatch_vaults"], [])
        saved = {key: vault[key] for key in (
            "seizure_txid", "seized_sats",
            "seizure_chain_verified", "seizure_evidence",
            "seizure_broadcast")}
        for key in saved:
            del vault[key]
        vault["liquidation"]["collateral_sats_unsettled"] = \
            vault["locked_sats"]
        self.assertEqual(
            led.status(now_unix=NOW)[
                "seizure_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.seizure_verified(
                vault["vault_id"],
                self._evidence(vault, txid="78" * 32), NOW)
        self.assertNotIn("seizure_txid", vault)
        vault.update(saved)
        vault["liquidation"]["collateral_sats_unsettled"] = 0
        self.assertEqual(
            led.status(now_unix=NOW)[
                "seizure_record_mismatch_vaults"], [])
        vault["seizure_evidence"]["outputs"][0]["address"] = \
            OWNER_PAYOUT
        self.assertEqual(
            led.status(now_unix=NOW)[
                "seizure_record_mismatch_vaults"],
            [vault["vault_id"]])

    def test_live_position_and_tampered_evidence_refused(self):
        led = L.Ledger()
        vault = self._liquidated(led, state="MINTED")
        with self.assertRaises(L.LedgerError):
            led.seizure_verified(vault["vault_id"],
                                 self._evidence(vault), NOW)
        vault["state"] = "DEFAULTED"
        locked = vault["locked_sats"]
        for bad in (
                self._evidence(vault, seized_sats=locked),
                self._evidence(vault, miner_fee_sats=0),
                self._evidence(vault, confirmations=0),
                self._evidence(vault, outputs=[
                    {"address": self.BOUND,
                     "sats": locked - 990}]),
                self._evidence(vault, lock_txid="cd" * 32),
                self._evidence(vault, kind="refund")):
            with self.assertRaises(L.LedgerError):
                led.seizure_verified(vault["vault_id"], bad, NOW)
            self.assertNotIn("seizure_txid", vault)


class TestOraclePinning(unittest.TestCase):
    """The pinned oracle key lives in ledger state, not in the
    attestation: a self-declared signer must not mint/liquidate."""

    FAKE_SECRET = 12345

    def _locked(self, led):
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY)
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"], 1, NOW)
        return vault

    def test_fake_oracle_cannot_mint_once_pinned(self):
        led = L.Ledger()
        led.pin_oracle(ORACLE_PUBKEY, NOW)
        vault = self._locked(led)
        fake = signed_attestation("mSPY", SPY_CENTS,
                                  secret=self.FAKE_SECRET)
        auth = mint_auth(vault)
        auth["signed_btc_attestation"] = signed_attestation(
            "BTCUSD", BTC_CENTS, secret=self.FAKE_SECRET)
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"], fake, fake["oracle_pubkey"],
                     NOW, **auth)
        self.assertEqual(vault["state"], "LOCKED")
        self.assertEqual(led.status()["synthetic_supply_cents"], 0)
        # The real pinned oracle still mints, and is recorded.
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(vault))
        self.assertEqual(vault["mint_oracle_pubkey"], ORACLE_PUBKEY)
        st = led.status()
        self.assertEqual(st["pinned_oracle_pubkey"], ORACLE_PUBKEY)
        self.assertEqual(st["oracle_unpinned_vaults"], [])
        self.assertEqual(st["oracle_key_mismatch_vaults"], [])

    def test_fake_oracle_cannot_liquidate_once_pinned(self):
        led, vault = minted_ledger()
        led.pin_oracle(ORACLE_PUBKEY, NOW)
        btc = signed_attestation("BTCUSD", BTC_CENTS // 2,
                                 secret=self.FAKE_SECRET)
        asset = signed_attestation("mSPY", SPY_CENTS * 110 // 100,
                                   secret=self.FAKE_SECRET)
        with self.assertRaises(L.LedgerError):
            led.liquidate(vault["vault_id"], btc, asset,
                          btc["oracle_pubkey"], NOW)
        self.assertEqual(vault["state"], "MINTED")

    def test_pin_is_idempotent_and_rotation_refused(self):
        led = L.Ledger()
        self.assertFalse(led.pin_oracle(ORACLE_PUBKEY, NOW)
                         ["already_pinned"])
        self.assertTrue(led.pin_oracle(ORACLE_PUBKEY.upper(), NOW)
                        ["already_pinned"])
        fake = signed_attestation("mSPY", SPY_CENTS,
                                  secret=self.FAKE_SECRET)
        with self.assertRaises(L.LedgerError):
            led.pin_oracle(fake["oracle_pubkey"], NOW)
        self.assertEqual(led.state["pinned_oracle_pubkey"],
                         ORACLE_PUBKEY)
        for bad in ("zz" * 32, "ab" * 16, "00" * 32, ""):
            with self.assertRaises(L.LedgerError):
                L.Ledger().pin_oracle(bad, NOW)

    def test_status_flags_unpinned_and_mismatched(self):
        led, vault = minted_ledger()
        st = led.status()
        self.assertIsNone(st["pinned_oracle_pubkey"])
        self.assertEqual(st["oracle_unpinned_vaults"],
                         [vault["vault_id"]])
        led.pin_oracle(ORACLE_PUBKEY, NOW)
        self.assertEqual(led.status()["oracle_unpinned_vaults"], [])
        self.assertEqual(
            led.status()["oracle_key_mismatch_vaults"], [])
        # Hand-edited / pre-guard record: signer no longer matches.
        vault["mint_oracle_pubkey"] = "ab" * 32
        self.assertEqual(
            led.status()["oracle_key_mismatch_vaults"],
            [vault["vault_id"]])
        del vault["mint_oracle_pubkey"]
        self.assertEqual(
            led.status()["oracle_key_mismatch_vaults"],
            [vault["vault_id"]])

    def test_edited_pin_field_cannot_mint_for_attacker_oracle(self):
        # The pin field was trusted as recorded: editing it to
        # an attacker's key (log still naming the real oracle)
        # minted on attacker-signed prices, and the signer
        # audit compared against the edited field, so nothing
        # flagged. The field must re-derive from the single
        # ORACLE_PINNED log entry.
        led = L.Ledger()
        led.pin_oracle(ORACLE_PUBKEY, NOW)
        vault = self._locked(led)
        fake = signed_attestation("mSPY", SPY_CENTS,
                                  secret=self.FAKE_SECRET)
        auth = mint_auth(vault)
        auth["signed_btc_attestation"] = signed_attestation(
            "BTCUSD", BTC_CENTS, secret=self.FAKE_SECRET)
        led.state["pinned_oracle_pubkey"] = fake["oracle_pubkey"]
        self.assertTrue(led.status()["oracle_pin_mismatches"])
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"], fake, fake["oracle_pubkey"],
                     NOW, **auth)
        self.assertEqual(vault["state"], "LOCKED")
        self.assertEqual(led.status()["synthetic_supply_cents"], 0)
        # Even the real oracle cannot mint over a tampered pin.
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, **mint_auth(vault))
        # Restoring the logged pin clears the gate.
        led.state["pinned_oracle_pubkey"] = ORACLE_PUBKEY
        self.assertEqual(led.status()["oracle_pin_mismatches"], [])
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(vault))
        self.assertEqual(vault["state"], "MINTED")

    def test_deleted_or_duplicated_pin_record_refuses(self):
        fake = signed_attestation("mSPY", SPY_CENTS,
                                  secret=self.FAKE_SECRET)
        # Deleting the field used to let pin_oracle re-pin a
        # different key over the logged pin.
        led = L.Ledger()
        led.pin_oracle(ORACLE_PUBKEY, NOW)
        led.state["pinned_oracle_pubkey"] = None
        self.assertTrue(led.status()["oracle_pin_mismatches"])
        with self.assertRaises(L.LedgerError):
            led.pin_oracle(fake["oracle_pubkey"], NOW)
        with self.assertRaises(L.LedgerError):
            led.pin_oracle(ORACLE_PUBKEY, NOW)
        self.assertIsNone(led.state["pinned_oracle_pubkey"])
        # A hand-appended second pin entry flags even when the
        # field still names the first pin.
        led = L.Ledger()
        led.pin_oracle(ORACLE_PUBKEY, NOW)
        led.state["log"].append({
            "at_unix": NOW, "vault_id": None, "from": None,
            "to": "ORACLE_PINNED", "detail": fake["oracle_pubkey"]})
        self.assertTrue(led.status()["oracle_pin_mismatches"])
        vault = self._locked(led)
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, **mint_auth(vault))
        # A pin field with no log entry was never pinned out of
        # band; it flags and cannot mint.
        led = L.Ledger()
        led.state["pinned_oracle_pubkey"] = ORACLE_PUBKEY
        self.assertTrue(led.status()["oracle_pin_mismatches"])
        vault = self._locked(led)
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, **mint_auth(vault))
        # An honest pin (and no pin at all) stays clean.
        led = L.Ledger()
        self.assertEqual(led.status()["oracle_pin_mismatches"], [])
        led.pin_oracle(ORACLE_PUBKEY, NOW)
        self.assertEqual(led.status()["oracle_pin_mismatches"], [])

    def test_cli_refuses_mint_and_liquidate_without_pin(self):
        import json
        import subprocess
        import tempfile
        root = os.path.join(os.path.dirname(__file__), "..")
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "ledger.json")
            att = os.path.join(tmp, "att.json")
            with open(att, "w") as fh:
                json.dump(signed_attestation("mSPY", SPY_CENTS), fh)

            def run(*args):
                return subprocess.run(
                    [sys.executable,
                     os.path.join(root, "prototype", "ledger.py"),
                     "--ledger", state, "--now", str(NOW)] + list(args),
                    capture_output=True, text=True, timeout=30)

            proc = run("liquidate", "ab" * 32, att, att, ORACLE_PUBKEY)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("no oracle key is pinned", proc.stderr)
            proc = run("pin-oracle", ORACLE_PUBKEY)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            fake = signed_attestation("mSPY", SPY_CENTS,
                                      secret=self.FAKE_SECRET)
            proc = run("pin-oracle", fake["oracle_pubkey"])
            self.assertEqual(proc.returncode, 1)
            self.assertIn("already pinned", proc.stderr)
            proc = run("status")
            self.assertEqual(json.loads(proc.stdout)
                             ["pinned_oracle_pubkey"], ORACLE_PUBKEY)


class TestMldsaKeyBinding(unittest.TestCase):
    """The ML-DSA-65 key is bound at propose, not supplied with the
    signature: a fresh keypair must not pin itself (the symmetric
    hole to the oracle pin)."""

    BOUND_KEY = (b"\x02" * 1952).hex()   # mint_auth's key
    FRESH_KEY = (b"\x03" * 1952).hex()

    def _locked(self, led, bound=True):
        vault = led.propose(
            "mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY,
            mldsa_pubkey_hex=self.BOUND_KEY if bound else None)
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"], 1, NOW)
        return vault

    def test_propose_records_fingerprint_and_refuses_bad_key(self):
        led = L.Ledger()
        vault = self._locked(led)
        self.assertEqual(
            vault["mldsa_pubkey_sha256"],
            hashlib.sha256(b"\x02" * 1952).hexdigest())
        for bad in ("zz" * 1952, (b"\x02" * 100).hex(), ""):
            with self.assertRaises(L.LedgerError):
                L.Ledger().propose("mSPY", 1_000, BTC_CENTS, NOW,
                                   USER_PUBKEY,
                                   mldsa_pubkey_hex=bad)

    def test_fresh_mldsa_key_cannot_mint_or_burn(self):
        led = L.Ledger()
        vault = self._locked(led)
        auth = mint_auth(vault)
        auth["mldsa_pubkey_hex"] = self.FRESH_KEY
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, **auth)
        self.assertEqual(vault["state"], "LOCKED")
        self.assertEqual(led.status()["synthetic_supply_cents"], 0)
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(vault))
        digest = hashlib.sha256(L.burn_message(vault)).digest()
        user_pubkey, sig = _sign(7, digest)
        mldsa_sig = (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex()
        with self.assertRaises(L.LedgerError):
            led.burn(vault["vault_id"], user_pubkey, sig, mldsa_sig,
                     NOW, mldsa_pubkey_hex=self.FRESH_KEY,
                     mldsa_verifier=lambda *a: True)
        self.assertEqual(vault["state"], "MINTED")
        led.burn(vault["vault_id"], user_pubkey, sig, mldsa_sig, NOW,
                 mldsa_pubkey_hex=self.BOUND_KEY,
                 mldsa_verifier=lambda *a: True)
        self.assertEqual(vault["state"], "BURNED")
        st = led.status()
        self.assertEqual(st["mldsa_unpinned_vaults"], [])
        self.assertEqual(st["mldsa_key_mismatch_vaults"], [])

    def test_require_pin_refuses_unpinned_vault(self):
        led = L.Ledger()
        vault = self._locked(led, bound=False)
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, require_mldsa_pin=True,
                     **mint_auth(vault))
        self.assertEqual(vault["state"], "LOCKED")
        # Library path without the requirement still mints, but
        # status() flags it: never WP5 evidence.
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(vault))
        self.assertEqual(led.status()["mldsa_unpinned_vaults"],
                         [vault["vault_id"]])
        digest = hashlib.sha256(L.burn_message(vault)).digest()
        user_pubkey, sig = _sign(7, digest)
        with self.assertRaises(L.LedgerError):
            led.burn(vault["vault_id"], user_pubkey, sig,
                     (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex(),
                     NOW, mldsa_pubkey_hex=self.BOUND_KEY,
                     mldsa_verifier=lambda *a: True,
                     require_mldsa_pin=True)
        self.assertEqual(vault["state"], "MINTED")

    def test_status_flags_mismatched_authorisation(self):
        led = L.Ledger()
        vault = self._locked(led)
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(vault))
        self.assertEqual(led.status()["mldsa_key_mismatch_vaults"],
                         [])
        # Hand-edited / pre-guard record.
        vault["mint_authorisation"]["mldsa_pubkey_sha256"] = "ab" * 32
        self.assertEqual(led.status()["mldsa_key_mismatch_vaults"],
                         [vault["vault_id"]])


class TestMintLockUnspentRecheck(unittest.TestCase):
    """Mint re-checks the backing still exists: lock-chain proved
    the UTXO at booking time, not at issuance. A cooperative
    spend, a matured refund, or a reorg between booking and mint
    must not leave supply issued against backing that has left.
    """

    HP_PUBKEY = TestVaultAddressBinding.HP_PUBKEY
    BLOCK = "00" * 32

    def _chain_locked(self, led):
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            GENERATOR_PUBKEY,
                            hp_pubkey_hex=self.HP_PUBKEY)
        record_refund_for(led, vault)
        led.lock_verified(vault["vault_id"], {
            "txid": TXID, "locked_sats": vault["required_lock_sats"],
            "confirmations": 3, "vault_address": BOUND_VAULT_ADDR,
            "vout_index": 1, "block_hash": self.BLOCK}, NOW)
        return vault

    def _unspent_ev(self, **overrides):
        ev = {"kind": "lock_unspent", "txid": TXID, "vout_index": 1,
              "spent": False, "confirmed": True,
              "block_height": 334_712, "block_hash": self.BLOCK,
              "source": "mempool.space-signet"}
        ev.update(overrides)
        return ev

    def _mint(self, led, vault, **kw):
        return led.mint(vault["vault_id"],
                        signed_attestation("mSPY", SPY_CENTS),
                        ORACLE_PUBKEY, NOW,
                        **mint_auth(vault, secret=1), **kw)

    def test_require_refuses_missing_spent_and_mismatched(self):
        led = L.Ledger()
        vault = self._chain_locked(led)
        bad = (
            {},  # no evidence at all
            {"lock_unspent_evidence":
             self._unspent_ev(spent=True)},
            {"lock_unspent_evidence":
             self._unspent_ev(confirmed=False)},
            {"lock_unspent_evidence":
             self._unspent_ev(txid="cd" * 32)},
            {"lock_unspent_evidence":
             self._unspent_ev(vout_index=2)},
            {"lock_unspent_evidence":
             self._unspent_ev(block_hash="11" * 32)},
        )
        for kw in bad:
            with self.assertRaises(L.LedgerError):
                self._mint(led, vault, require_lock_unspent=True,
                           **kw)
            self.assertEqual(vault["state"], "LOCKED")
            self.assertEqual(led.state["synthetic_supply_cents"], 0)
        out = self._mint(
            led, vault, require_lock_unspent=True,
            lock_unspent_evidence=self._unspent_ev())
        self.assertEqual(out["state"], "MINTED")
        self.assertEqual(
            vault["mint_lock_unspent_evidence"]["txid"], TXID)
        self.assertEqual(
            led.status()["mint_lock_unspent_unchecked_vaults"], [])

    def test_missing_block_pin_refuses_booking_and_recheck(self):
        # Until 2026-12-15 lock evidence with no (or a
        # malformed) block_hash booked cleanly, and the
        # recheck's same-block comparison was skipped when the
        # pin was missing (`if pinned_block`), so the mint
        # rechecked against whatever block the API named.
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            GENERATOR_PUBKEY,
                            hp_pubkey_hex=self.HP_PUBKEY)
        record_refund_for(led, vault)
        for bad in (None, "not-a-hash"):
            with self.assertRaisesRegex(L.LedgerError,
                                        "block_hash"):
                led.lock_verified(vault["vault_id"], {
                    "txid": TXID,
                    "locked_sats": vault["required_lock_sats"],
                    "confirmations": 3,
                    "vault_address": BOUND_VAULT_ADDR,
                    "vout_index": 1, "block_hash": bad}, NOW)
            self.assertEqual(vault["state"], "PROPOSED")
        led.lock_verified(vault["vault_id"], {
            "txid": TXID, "locked_sats": vault["required_lock_sats"],
            "confirmations": 3, "vault_address": BOUND_VAULT_ADDR,
            "vout_index": 1, "block_hash": self.BLOCK}, NOW)
        del vault["lock_evidence"]["block_hash"]
        with self.assertRaisesRegex(L.LedgerError, "block_hash"):
            self._mint(led, vault, require_lock_unspent=True,
                       lock_unspent_evidence=self._unspent_ev())
        self.assertEqual(vault["state"], "LOCKED")

    def test_require_refuses_unverified_lock(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            GENERATOR_PUBKEY,
                            hp_pubkey_hex=self.HP_PUBKEY)
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"], 1, NOW)
        with self.assertRaises(L.LedgerError):
            self._mint(led, vault, require_lock_unspent=True,
                       lock_unspent_evidence=self._unspent_ev())
        self.assertEqual(vault["state"], "LOCKED")

    def test_library_mint_without_recheck_is_flagged(self):
        led = L.Ledger()
        vault = self._chain_locked(led)
        self._mint(led, vault)
        self.assertEqual(vault["state"], "MINTED")
        self.assertEqual(
            led.status()["mint_lock_unspent_unchecked_vaults"],
            [vault["vault_id"]])

    def test_cli_mint_refuses_unverified_lock_pre_network(self):
        import json
        import subprocess
        import tempfile
        root = os.path.join(os.path.dirname(__file__), "..")
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "ledger.json")

            def run(*args):
                return subprocess.run(
                    [sys.executable,
                     os.path.join(root, "prototype", "ledger.py"),
                     "--ledger", state, "--now", str(NOW)]
                    + list(args),
                    capture_output=True, text=True, timeout=30)

            mldsa_pub = os.path.join(tmp, "mldsa.pub")
            with open(mldsa_pub, "w") as fh:
                fh.write((b"\x02" * 1952).hex())
            proc = run("pin-oracle", ORACLE_PUBKEY)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            proc = run("propose", "mSPY", "1000", str(BTC_CENTS),
                       GENERATOR_PUBKEY, self.HP_PUBKEY, mldsa_pub)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            vault = json.loads(proc.stdout)
            proc = run("lock", vault["vault_id"], TXID,
                       str(vault["required_lock_sats"]), "1",
                       "--unverified-offline")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            # Mint refuses before reading attestations/signatures
            # or touching the network: no chain-checked lock.
            proc = run("mint", vault["vault_id"], "nope.json",
                       "nope.json", ORACLE_PUBKEY, "00" * 32,
                       "00" * 64, "nope.hex", mldsa_pub)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("chain-checked lock evidence",
                          proc.stderr)


class TestExitLockUnspentRecheck(unittest.TestCase):
    """Burn and liquidate re-check the backing too, not only mint.

    Until 2026-12-12 both trusted the mint-time state: a lock
    spent since mint (matured refund, cooperative spend, reorg)
    still burned cleanly -- supply destroyed, redeem fee
    charged, release impossible -- and still liquidated, with
    the draw/haircut sized against phantom collateral. A spent
    lock at either exit is an incident: refuse, state unchanged.
    """

    HP_PUBKEY = TestMintLockUnspentRecheck.HP_PUBKEY
    BLOCK = TestMintLockUnspentRecheck.BLOCK
    _chain_locked = TestMintLockUnspentRecheck._chain_locked
    _unspent_ev = TestMintLockUnspentRecheck._unspent_ev
    _mint = TestMintLockUnspentRecheck._mint

    def _chain_minted(self, led):
        vault = self._chain_locked(led)
        self._mint(led, vault, require_lock_unspent=True,
                   lock_unspent_evidence=self._unspent_ev())
        return vault

    def _burn(self, led, vault, **kw):
        digest = hashlib.sha256(L.burn_message(vault)).digest()
        user_pubkey, sig = _sign(1, digest)
        return led.burn(
            vault["vault_id"], user_pubkey, sig,
            (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex(), NOW,
            mldsa_pubkey_hex=(b"\x02" * 1952).hex(),
            mldsa_verifier=lambda *a: True, **kw)

    def _liquidate(self, led, vault, **kw):
        btc = signed_attestation("BTCUSD", BTC_CENTS // 2)
        asset = signed_attestation("mSPY", SPY_CENTS * 110 // 100)
        return led.liquidate(vault["vault_id"], btc, asset,
                             ORACLE_PUBKEY, NOW, **kw)

    def test_burn_require_refuses_missing_spent_and_mismatched(self):
        led = L.Ledger()
        vault = self._chain_minted(led)
        supply = led.state["synthetic_supply_cents"]
        bad = (
            {},
            {"lock_unspent_evidence":
             self._unspent_ev(spent=True)},
            {"lock_unspent_evidence":
             self._unspent_ev(confirmed=False)},
            {"lock_unspent_evidence":
             self._unspent_ev(txid="cd" * 32)},
            {"lock_unspent_evidence":
             self._unspent_ev(block_hash="11" * 32)},
        )
        for kw in bad:
            with self.assertRaises(L.LedgerError):
                self._burn(led, vault, require_lock_unspent=True,
                           **kw)
            self.assertEqual(vault["state"], "MINTED")
            self.assertEqual(led.state["synthetic_supply_cents"],
                             supply)
            self.assertNotIn("redeem_fee_cents", vault)
        out = self._burn(
            led, vault, require_lock_unspent=True,
            lock_unspent_evidence=self._unspent_ev())
        self.assertEqual(out["state"], "BURNED")
        self.assertEqual(
            vault["burn_lock_unspent_evidence"]["txid"], TXID)
        self.assertEqual(
            led.status()["burn_lock_unspent_unchecked_vaults"], [])

    def test_liquidate_require_refuses_missing_and_spent(self):
        led = L.Ledger()
        vault = self._chain_minted(led)
        led.fund_insurance(10_000, NOW)
        supply = led.state["synthetic_supply_cents"]
        fund = led.state["insurance_fund_cents"]
        for kw in ({},
                   {"lock_unspent_evidence":
                    self._unspent_ev(spent=True)},
                   {"lock_unspent_evidence":
                    self._unspent_ev(vout_index=2)}):
            with self.assertRaises(L.LedgerError):
                self._liquidate(led, vault,
                                require_lock_unspent=True, **kw)
            self.assertEqual(vault["state"], "MINTED")
            self.assertEqual(led.state["synthetic_supply_cents"],
                             supply)
            self.assertEqual(led.state["insurance_fund_cents"],
                             fund)
            self.assertNotIn("liquidation", vault)
        out = self._liquidate(
            led, vault, require_lock_unspent=True,
            lock_unspent_evidence=self._unspent_ev())
        self.assertIn(out["state"], ("LIQUIDATED", "DEFAULTED"))
        self.assertEqual(
            vault["liquidation"]["lock_unspent_evidence"]["txid"],
            TXID)
        self.assertEqual(
            led.status()[
                "liquidation_lock_unspent_unchecked_vaults"], [])

    def test_library_exits_without_recheck_are_flagged(self):
        led = L.Ledger()
        vault = self._chain_minted(led)
        self._burn(led, vault)
        self.assertEqual(
            led.status()["burn_lock_unspent_unchecked_vaults"],
            [vault["vault_id"]])
        led = L.Ledger()
        vault = self._chain_minted(led)
        self._liquidate(led, vault)
        self.assertEqual(
            led.status()[
                "liquidation_lock_unspent_unchecked_vaults"],
            [vault["vault_id"]])

    def test_lock_unspent_height_judged_against_pinned_block(self):
        # One block hash, one height: evidence naming the
        # pinned hash at a different (or absurd) height is a
        # chain view no chain has, and the height is booked
        # verbatim -- refused at mint, flagged if hand-edited
        # into a booked record.
        led = L.Ledger()
        vault = self._chain_locked(led)
        vault["lock_evidence"]["block_height"] = 334_712
        for bad_height in (334_713, 10**12, -1, True):
            with self.assertRaises(L.LedgerError):
                self._mint(
                    led, vault, require_lock_unspent=True,
                    lock_unspent_evidence=self._unspent_ev(
                        block_height=bad_height))
            self.assertEqual(vault["state"], "LOCKED")
        self._mint(led, vault, require_lock_unspent=True,
                   lock_unspent_evidence=self._unspent_ev())
        self.assertEqual(
            led.status()["lock_unspent_record_mismatch_vaults"],
            [])
        vault["mint_lock_unspent_evidence"]["block_height"] = \
            334_713
        self.assertEqual(
            led.status()["lock_unspent_record_mismatch_vaults"],
            [vault["vault_id"]])

    def test_fabricated_lock_unspent_record_flagged_and_refused(self):
        # Regression: status() judged the re-check records by
        # presence alone, so hand-writing one -- spent, naming
        # another UTXO -- cleared the unchecked flag and
        # presented a mint whose backing was never re-checked
        # as WP5 evidence, with further transitions booking.
        led = L.Ledger()
        vault = self._chain_locked(led)
        self._mint(led, vault)  # no re-check evidence
        self.assertEqual(
            led.status()["lock_unspent_record_mismatch_vaults"],
            [])
        vault["mint_lock_unspent_evidence"] = self._unspent_ev(
            spent=True, txid="cd" * 32, vout_index=9)
        self.assertEqual(
            led.status()["lock_unspent_record_mismatch_vaults"],
            [vault["vault_id"]])
        fund = led.state["insurance_fund_cents"]
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        self.assertEqual(led.state["insurance_fund_cents"], fund)

    def test_deleted_or_edited_lock_unspent_record_refused(self):
        # Deleting a booked re-check record must not silently
        # downgrade a checked transition, and editing it away
        # from the booked lock must flag -- at burn and at
        # liquidation alike.
        led = L.Ledger()
        vault = self._chain_minted(led)
        self._burn(led, vault, require_lock_unspent=True,
                   lock_unspent_evidence=self._unspent_ev())
        self.assertEqual(
            led.status()["lock_unspent_record_mismatch_vaults"],
            [])
        saved = vault.pop("burn_lock_unspent_evidence")
        self.assertEqual(
            led.status()["lock_unspent_record_mismatch_vaults"],
            [vault["vault_id"]])
        vault["burn_lock_unspent_evidence"] = dict(
            saved, block_hash="11" * 32)
        self.assertEqual(
            led.status()["lock_unspent_record_mismatch_vaults"],
            [vault["vault_id"]])
        led = L.Ledger()
        vault = self._chain_minted(led)
        self._liquidate(led, vault, require_lock_unspent=True,
                        lock_unspent_evidence=self._unspent_ev())
        self.assertEqual(
            led.status()["lock_unspent_record_mismatch_vaults"],
            [])
        vault["liquidation"]["lock_unspent_evidence"] = None
        self.assertEqual(
            led.status()["lock_unspent_record_mismatch_vaults"],
            [vault["vault_id"]])

    def test_cli_burn_and_liquidate_refuse_unverified_pre_network(self):
        import json
        import subprocess
        import tempfile
        root = os.path.join(os.path.dirname(__file__), "..")
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "ledger.json")

            def run(*args):
                return subprocess.run(
                    [sys.executable,
                     os.path.join(root, "prototype", "ledger.py"),
                     "--ledger", state, "--now", str(NOW)]
                    + list(args),
                    capture_output=True, text=True, timeout=30)

            mldsa_pub = os.path.join(tmp, "mldsa.pub")
            with open(mldsa_pub, "w") as fh:
                fh.write((b"\x02" * 1952).hex())
            self.assertEqual(
                run("pin-oracle", ORACLE_PUBKEY).returncode, 0)
            proc = run("propose", "mSPY", "1000", str(BTC_CENTS),
                       GENERATOR_PUBKEY, self.HP_PUBKEY, mldsa_pub)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            vault = json.loads(proc.stdout)
            proc = run("lock", vault["vault_id"], TXID,
                       str(vault["required_lock_sats"]), "1",
                       "--unverified-offline")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            # Both exits refuse before reading signatures /
            # attestations or touching the network: no
            # chain-checked lock to re-check against.
            proc = run("burn", vault["vault_id"], "00" * 32,
                       "00" * 64, "nope.hex", mldsa_pub)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("chain-checked lock evidence",
                          proc.stderr)
            proc = run("liquidate", vault["vault_id"], "nope.json",
                       "nope.json", ORACLE_PUBKEY)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("chain-checked lock evidence",
                          proc.stderr)



class TestBroadcastRefusedBeforePost(unittest.TestCase):
    """A broadcast the ledger would refuse to book must not POST.

    Until 2026-12-12 lock/release-broadcast checked only the
    bound address (and, for the lock, the recorded refund) before
    sending: release-broadcast on a MINTED vault posted the
    cooperative spend -- collateral returned while the synthetic
    was outstanding -- and only the booking was refused; a
    second, different signed release and a re-run lock-broadcast
    on a LOCKED vault likewise posted first. The CLI now runs
    the same _require_*_broadcastable checks record_* runs,
    before the POST (the seizure pattern).
    """

    HP_PUBKEY = TestVaultAddressBinding.HP_PUBKEY
    BLOCK = TestMintLockUnspentRecheck.BLOCK

    def _chain_locked(self, led):
        return TestMintLockUnspentRecheck._chain_locked(self, led)

    def _release_evidence(self, vault, txid="cd" * 32):
        nominal = L.release_sats(vault["locked_sats"])
        return {"kind": "release", "txid": txid, "lock_txid": TXID,
                "lock_vout_index": 1,
                "vault_address": vault["vault_address"],
                "user_address": OWNER_PAYOUT,
                "locked_sats": vault["locked_sats"],
                "expected_release_sats": nominal,
                "paid_sats": nominal - 990,
                "onchain_fee_sats": 990,
                "miner_fee_sats": vault["locked_sats"] - nominal + 990,
                "redeem_fee_sats": vault["locked_sats"] - nominal,
                "signature_verified": True, "broadcast": False}

    def _run_cli(self, led, args, validate_name, evidence,
                 broadcast_name):
        """Run one broadcast CLI command with the network faked;
        returns (rc, post_count)."""
        import contextlib
        import io
        import tempfile
        posts = []
        orig_validate = getattr(L._signet, validate_name)
        orig_broadcast = getattr(L._signet, broadcast_name)
        setattr(L._signet, validate_name,
                lambda *a, **k: dict(evidence))

        def fake_broadcast(*a, **k):
            posts.append(True)
            return dict(evidence, broadcast=True)
        setattr(L._signet, broadcast_name, fake_broadcast)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "ledger.json")
                led.save(path)
                raw = os.path.join(tmp, "tx.hex")
                with open(raw, "w") as fh:
                    fh.write("00")
                argv = (["--ledger", path, "--now", str(NOW)]
                        + [raw if a == "RAW" else a for a in args])
                with contextlib.redirect_stdout(io.StringIO()), \
                        contextlib.redirect_stderr(io.StringIO()):
                    rc = L.main(argv)
                reloaded = L.Ledger.load(path)
            return rc, len(posts), reloaded
        finally:
            setattr(L._signet, validate_name, orig_validate)
            setattr(L._signet, broadcast_name, orig_broadcast)

    def test_release_broadcast_on_minted_vault_never_posts(self):
        led = L.Ledger()
        vault = self._chain_locked(led)
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(vault, secret=1))
        args = ["release-broadcast", vault["vault_id"],
                OWNER_PAYOUT, "RAW"]
        rc, posts, _ = self._run_cli(
            led, args, "validate_raw_release_tx",
            self._release_evidence(vault), "broadcast_release_tx")
        self.assertEqual(rc, 1)
        self.assertEqual(posts, 0)
        # After the burn the same command posts exactly once and
        # the broadcast is recorded.
        digest = hashlib.sha256(L.burn_message(vault)).digest()
        user_pubkey, sig = _sign(1, digest)
        led.burn(vault["vault_id"], user_pubkey, sig,
                 (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex(), NOW,
                 mldsa_pubkey_hex=(b"\x02" * 1952).hex(),
                 mldsa_verifier=lambda *a: True)
        rc, posts, reloaded = self._run_cli(
            led, args, "validate_raw_release_tx",
            self._release_evidence(vault), "broadcast_release_tx")
        self.assertEqual(rc, 0)
        self.assertEqual(posts, 1)
        booked = reloaded.state["vaults"][vault["vault_id"]]
        self.assertEqual(booked["release_broadcast"]["txid"],
                         "cd" * 32)
        # A second, different signed release is refused pre-POST.
        rc, posts, _ = self._run_cli(
            reloaded, args, "validate_raw_release_tx",
            self._release_evidence(vault, txid="ef" * 32),
            "broadcast_release_tx")
        self.assertEqual(rc, 1)
        self.assertEqual(posts, 0)

    def test_lock_broadcast_rerun_on_locked_vault_never_posts(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            GENERATOR_PUBKEY,
                            hp_pubkey_hex=self.HP_PUBKEY)
        record_refund_for(led, vault)
        evidence = {"txid": TXID, "vout_index": 1,
                    "vault_address": vault["vault_address"],
                    "locked_sats": vault["required_lock_sats"],
                    "required_sats": vault["required_lock_sats"],
                    "rbf_signaling": False, "broadcast": False}
        args = ["lock-broadcast", vault["vault_id"],
                vault["vault_address"], "RAW"]
        rc, posts, reloaded = self._run_cli(
            led, args, "validate_raw_lock_tx", evidence,
            "broadcast_lock_tx")
        self.assertEqual(rc, 0)
        self.assertEqual(posts, 1)
        # Confirm the lock, then re-run lock-broadcast: the
        # second funding tx must be refused before the POST, not
        # sent and then refused at booking.
        led2 = reloaded
        vault2 = led2.state["vaults"][vault["vault_id"]]
        led2.lock_verified(vault["vault_id"], {
            "txid": TXID, "locked_sats": vault["required_lock_sats"],
            "confirmations": 1,
            "vault_address": vault["vault_address"],
            "vout_index": 1, "block_hash": "00" * 32}, NOW)
        self.assertEqual(vault2["state"], "LOCKED")
        rc, posts, _ = self._run_cli(
            led2, args, "validate_raw_lock_tx", evidence,
            "broadcast_lock_tx")
        self.assertEqual(rc, 1)
        self.assertEqual(posts, 0)


class TestLedgerFileLock(unittest.TestCase):
    """Concurrent CLI commands must not erase each other's writes.

    Every command is load -> dispatch -> save and dispatch can sit
    on a network fetch; without the lock the second save wins with
    stale state (reproduced: funded 500 cents, stale save, 0).
    """

    def test_second_command_refused_while_lock_held(self):
        import contextlib
        import io
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ledger.json")
            with L._ledger_file_lock(path):
                with self.assertRaises(L.LedgerError):
                    with L._ledger_file_lock(path, blocking=False):
                        pass
            # Released: sequential CLI commands run and persist.
            base = ["--ledger", path, "--now", str(NOW)]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(L.main(base + ["fund", "500"]), 0)
                self.assertEqual(L.main(base + ["status"]), 0)
            self.assertEqual(
                L.Ledger.load(path).state["insurance_fund_cents"], 500)

    def test_save_leaves_no_tmp_and_round_trips(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ledger.json")
            led = L.Ledger()
            led.fund_insurance(500, NOW)
            led.save(path)
            self.assertEqual(sorted(os.listdir(tmp)), ["ledger.json"])
            self.assertEqual(
                L.Ledger.load(path).state["insurance_fund_cents"], 500)


class TestIntegerDomain(unittest.TestCase):
    """Cents/sats/timestamps are integer-domain (2026-12-13).

    The Rust side gets this from u64 types; Python did not:
    fund_insurance(10.5) booked fractional cents, propose with a
    float/string amount crashed instead of refusing, and an
    attestation price typed as the string "72436" crashed the
    verifier (its canonical JSON formats identically to the
    integer). All now refuse as LedgerError, state unchanged.
    """

    def test_fractional_and_bool_funding_refused(self):
        led = L.Ledger()
        for bad in (10.5, True, "500", 0, -1):
            with self.assertRaises(L.LedgerError):
                led.fund_insurance(bad, NOW)
        self.assertEqual(led.state["insurance_fund_cents"], 0)
        self.assertEqual(led.fund_insurance(500, NOW), 500)

    def test_propose_refuses_non_integer_terms(self):
        led = L.Ledger()
        for minted, price, now in ((1000.5, BTC_CENTS, NOW),
                                   (True, BTC_CENTS, NOW),
                                   ("1000", BTC_CENTS, NOW),
                                   (1000, 4750000.0, NOW),
                                   (1000, BTC_CENTS, NOW + 0.5)):
            with self.assertRaises(L.LedgerError):
                led.propose("mSPY", minted, price, now,
                            USER_PUBKEY, nonce_hex=GOLDEN_NONCE)
        self.assertEqual(led.state["vaults"], {})

    def test_lock_refuses_fractional_sats(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1000, BTC_CENTS, NOW,
                            USER_PUBKEY, nonce_hex=GOLDEN_NONCE)
        with self.assertRaises(L.LedgerError):
            led.lock(vault["vault_id"], TXID,
                     vault["required_lock_sats"] + 0.5, 1, NOW)
        self.assertEqual(
            led.state["vaults"][vault["vault_id"]]["state"],
            "PROPOSED")

    def test_attestation_string_price_refused_not_crash(self):
        signed = signed_attestation("mSPY", SPY_CENTS)
        signed["attestation"]["price_usd_cents"] = str(SPY_CENTS)
        with self.assertRaises(L.LedgerError):
            L.verify_attestation(signed, ORACLE_PUBKEY, NOW)
        signed = signed_attestation("mSPY", SPY_CENTS)
        signed["attestation"]["confidence_bps"] = True
        with self.assertRaises(L.LedgerError):
            L.verify_attestation(signed, ORACLE_PUBKEY, NOW)

    def test_status_flags_fractional_accounting(self):
        led = L.Ledger()
        led.state["insurance_fund_cents"] = 10.5  # pre-guard state
        self.assertEqual(
            led.status(NOW)["non_integer_accounting_fields"],
            ["insurance_fund_cents"])
        led.state["insurance_fund_cents"] = 10
        self.assertEqual(
            led.status(NOW)["non_integer_accounting_fields"], [])

    def test_fractional_now_refused_at_every_transition(self):
        # Second half of the guard: propose/lock/fund_insurance
        # were covered first, but mint(now + 0.5) still minted
        # and wrote a float into the transition log.
        led = L.Ledger()
        vault = led.propose("mSPY", 1000, BTC_CENTS, NOW,
                            USER_PUBKEY, nonce_hex=GOLDEN_NONCE)
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"], 1, NOW)
        for bad_now in (NOW + 0.5, True, "now", -1):
            with self.assertRaises(L.LedgerError):
                led.mint(vault["vault_id"],
                         signed_attestation("mSPY", SPY_CENTS),
                         ORACLE_PUBKEY, bad_now, **mint_auth(vault))
        self.assertEqual(vault["state"], "LOCKED")
        self.assertEqual(led.state["synthetic_supply_cents"], 0)
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(vault))
        with self.assertRaises(L.LedgerError):
            led.burn(vault["vault_id"], "x", "x", "x", NOW + 0.5)
        self.assertEqual(vault["state"], "MINTED")
        with self.assertRaises(L.LedgerError):
            L.Ledger().pin_oracle(ORACLE_PUBKEY, NOW + 0.5)
        with self.assertRaises(L.LedgerError):
            L.verify_attestation(
                signed_attestation("mSPY", SPY_CENTS),
                ORACLE_PUBKEY, NOW + 0.5)
        with self.assertRaises(L.LedgerError):
            led.status(NOW + 0.5)
        self.assertTrue(all(
            isinstance(e["at_unix"], int)
            for e in led.state["log"]))

    def test_math_helpers_refuse_non_integer_inputs(self):
        for call in (lambda: L.fee_cents(1000.5, 10),
                     lambda: L.fee_cents(1000, 10.5),
                     lambda: L.split_fee(10.5),
                     lambda: L.collateral_value_cents(37_895.5,
                                                      BTC_CENTS),
                     lambda: L.cr_bps(1800.5, 1000),
                     lambda: L.cr_bps(1800, 0)):
            with self.assertRaises(L.LedgerError):
                call()
        self.assertEqual(L.fee_cents(1000, 10), 1)
        self.assertEqual(L.split_fee(1), (1, 0))
        self.assertEqual(
            L.collateral_value_cents(37_895, BTC_CENTS), 1800)

    def test_status_flags_non_integer_log_timestamps(self):
        led, _vault = minted_ledger()
        self.assertEqual(
            led.status(NOW)["non_integer_log_timestamps"], [])
        led.state["log"][0]["at_unix"] = NOW + 0.5  # pre-guard
        self.assertEqual(
            led.status(NOW)["non_integer_log_timestamps"], [0])


class TestDustFloor(unittest.TestCase):
    """Vault outputs below the 330-sat dust floor (2026-12-13).

    The seizure builder already refused dust outputs; nothing
    else did, so a 1-cent mint proposed a 38-sat lock -- an
    output no standard relay policy carries, unfundable as
    recorded, with a dust release/refund behind it.
    """

    def test_propose_refuses_dust_lock_boundary_proposes(self):
        led = L.Ledger()
        with self.assertRaises(L.LedgerError):  # 1 cent -> 38 sats
            led.propose("mSPY", 1, BTC_CENTS, NOW, USER_PUBKEY)
        self.assertEqual(led.state["vaults"], {})
        # Boundary: a BTC price that sizes the lock to exactly
        # the floor proposes; one sat below it refuses.
        vault = led.propose("mSPY", 1_000, 545_454_545, NOW,
                            USER_PUBKEY, nonce_hex=GOLDEN_NONCE)
        self.assertEqual(vault["required_lock_sats"],
                         L.MIN_VAULT_LOCK_SATS)
        with self.assertRaises(L.LedgerError):
            led.propose("mSPY", 1_000, 550_000_000, NOW,
                        USER_PUBKEY, nonce_hex="ff" * 16)

    def test_status_flags_dust_lock_vaults(self):
        led, vault = minted_ledger()
        self.assertEqual(led.status(NOW)["dust_lock_vaults"], [])
        vault["required_lock_sats"] = 38  # pre-guard record
        self.assertEqual(led.status(NOW)["dust_lock_vaults"],
                         [vault["vault_id"]])

    def _dust_vault_ledger(self):
        # A pre-guard dust record propose would refuse today,
        # built consistently (id, bindings, creation entry all
        # re-derive): 1 cent at the demo BTC price sizes a
        # 38-sat required lock.
        led = L.Ledger()
        required = L.lock_sats(1, L.CLASS_A_TARGET_CR_BPS,
                               BTC_CENTS)
        self.assertLess(required, L.MIN_VAULT_LOCK_SATS)
        vid = L.derive_vault_id(
            USER_PUBKEY, "mSPY", 1, L.CLASS_A_TARGET_CR_BPS,
            BTC_CENTS, required, NOW, GOLDEN_NONCE)
        vault = {
            "vault_id": vid, "asset": "mSPY",
            "state": "PROPOSED", "user_pubkey": USER_PUBKEY,
            "hp_pubkey": None, "aggregate_pubkey": None,
            "taproot_output_key": None, "vault_address": None,
            "user_payout_addresses":
                L.derive_user_payout_addresses(USER_PUBKEY),
            "mldsa_pubkey_sha256": None,
            "vault_nonce": GOLDEN_NONCE,
            "minted_value_usd_cents": 1,
            "collateral_ratio_bps": L.CLASS_A_TARGET_CR_BPS,
            "btc_price_usd_cents_at_propose": BTC_CENTS,
            "required_lock_sats": required, "locked_sats": 0,
            "lock_txid": None, "release_txid": None,
            "lock_chain_verified": False,
            "release_chain_verified": False,
            "created_at_unix": NOW}
        led.state["vaults"][vid] = vault
        led.state["log"].append({
            "at_unix": NOW, "vault_id": vid, "from": None,
            "to": "PROPOSED",
            "detail": L.Ledger._propose_detail(vault)})
        return led, vault

    def test_consistent_dust_record_cannot_lock_or_mint(self):
        # Until 2026-12-13 the flag was the whole defence:
        # this record locked its 38 sats and minted supply
        # against an output that could never have relayed.
        led, vault = self._dust_vault_ledger()
        self.assertEqual(led.status(NOW)["dust_lock_vaults"],
                         [vault["vault_id"]])
        self.assertEqual(
            led.status(NOW)["vault_identity_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.lock(vault["vault_id"], TXID,
                     vault["required_lock_sats"], 1, NOW)
        self.assertEqual(vault["state"], "PROPOSED")
        # Hand-booked past the lock gate, mint still refuses
        # on the sane-books audits (identity + lock record).
        vault["state"] = "LOCKED"
        vault["locked_sats"] = vault["required_lock_sats"]
        vault["lock_txid"] = TXID
        led.state["log"].append({
            "at_unix": NOW, "vault_id": vault["vault_id"],
            "from": "PROPOSED", "to": "LOCKED",
            "detail": f"lock {TXID} {vault['locked_sats']} "
                      "sats (1 conf) [UNVERIFIED "
                      "caller-supplied, not chain-checked]"})
        self.assertEqual(
            led.status(NOW)["lock_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, **mint_auth(vault))
        self.assertEqual(vault["state"], "LOCKED")
        self.assertEqual(led.state["synthetic_supply_cents"], 0)

    def test_lock_at_dust_floor_books(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, 545_454_545, NOW,
                            USER_PUBKEY, nonce_hex=GOLDEN_NONCE)
        led.lock(vault["vault_id"], TXID,
                 L.MIN_VAULT_LOCK_SATS, 1, NOW)
        self.assertEqual(vault["state"], "LOCKED")
        self.assertEqual(led.status(NOW)["dust_lock_vaults"], [])


class TestMaxMoneyCeiling(unittest.TestCase):
    """Vault locks above Bitcoin's MAX_MONEY (2026-12-13).

    The dust floor had no mirror image: propose accepted a lock
    of 85x the total BTC supply (unfundable as recorded), the
    plain lock booked any amount above the requirement, and the
    Rust lock_sats truncated u128 into u64 so the two
    implementations could disagree on the lock itself.
    """

    # At BTC US$ 1,800,000 (180,000,000 cents) and 180% CR, each
    # minted cent locks exactly 1 sat, so the boundary is exact.
    PRICE = 180_000_000

    def test_propose_refuses_over_max_money_boundary_proposes(self):
        led = L.Ledger()
        vault = led.propose("mSPY", L.MAX_VAULT_LOCK_SATS,
                            self.PRICE, NOW, USER_PUBKEY,
                            nonce_hex=GOLDEN_NONCE)
        self.assertEqual(vault["required_lock_sats"],
                         L.MAX_VAULT_LOCK_SATS)
        with self.assertRaises(L.LedgerError):  # MAX_MONEY + 1 sat
            led.propose("mSPY", L.MAX_VAULT_LOCK_SATS + 1,
                        self.PRICE, NOW, USER_PUBKEY,
                        nonce_hex="ff" * 16)
        self.assertEqual(len(led.state["vaults"]), 1)

    def test_lock_refuses_over_max_money(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            USER_PUBKEY, nonce_hex=GOLDEN_NONCE)
        with self.assertRaises(L.LedgerError):
            led.lock(vault["vault_id"], "ab" * 32,
                     L.MAX_VAULT_LOCK_SATS + 1, 1, NOW)
        self.assertEqual(vault["state"], "PROPOSED")

    def test_status_flags_over_max_money_lock_vaults(self):
        led, vault = minted_ledger()
        self.assertEqual(
            led.status(NOW)["over_max_money_lock_vaults"], [])
        vault["locked_sats"] = L.MAX_VAULT_LOCK_SATS + 1
        self.assertEqual(
            led.status(NOW)["over_max_money_lock_vaults"],
            [vault["vault_id"]])


class TestMonotonicVaultTime(unittest.TestCase):
    """Vault timelines never run backwards (2026-12-13).

    Every time gate (attestation freshness/expiry, refund 6h
    lead, refund maturity) is evaluated against the
    caller-supplied now_unix, and nothing tied it to the
    vault's history: a lock booked a year before its proposal
    was accepted, and backdating made a soon-maturing refund
    pass its lead check. Equal timestamps stay legal.
    """

    def test_backdated_lock_and_mint_refused_equal_time_ok(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1000, BTC_CENTS, NOW,
                            USER_PUBKEY, nonce_hex=GOLDEN_NONCE)
        with self.assertRaises(L.LedgerError):
            led.lock(vault["vault_id"], TXID,
                     vault["required_lock_sats"], 1,
                     NOW - 365 * 86_400)
        self.assertEqual(vault["state"], "PROPOSED")
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"], 1, NOW)
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW - 1, **mint_auth(vault))
        self.assertEqual(vault["state"], "LOCKED")
        self.assertEqual(led.state["synthetic_supply_cents"], 0)
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(vault))
        self.assertEqual(vault["state"], "MINTED")

    def test_backdated_refund_record_cannot_pass_lead_check(self):
        led = L.Ledger()
        hp_point = L._point_mul(L._G, 2)
        hp_pubkey = (bytes([0x02 | (hp_point[1] & 1)])
                     + hp_point[0].to_bytes(32, "big")).hex()
        vault = led.propose("mSPY", 1000, BTC_CENTS, NOW,
                            GENERATOR_PUBKEY,
                            hp_pubkey_hex=hp_pubkey)
        # Locktime 1h ahead: inside the 6h lead at NOW, but a
        # backdated record time would have made it look fine.
        evidence = refund_evidence(vault, locktime=NOW + 3_600)
        with self.assertRaises(L.LedgerError):
            led.record_refund(vault["vault_id"], evidence,
                              NOW - 86_400)
        self.assertNotIn("refund_evidence", vault)
        with self.assertRaises(L.LedgerError):  # lead check itself
            led.record_refund(vault["vault_id"], evidence, NOW)
        record_refund_for(led, vault)  # proper 7-day refund at NOW
        self.assertIn("refund_evidence", vault)

    def test_status_flags_out_of_order_log_vaults(self):
        led, vault = minted_ledger()
        self.assertEqual(
            led.status(NOW)["out_of_order_log_vaults"], [])
        led.state["log"][1]["at_unix"] = NOW - 1  # pre-guard
        self.assertEqual(
            led.status(NOW)["out_of_order_log_vaults"],
            [vault["vault_id"]])

    def test_out_of_order_log_refuses_booking_until_fixed(self):
        # The flag alone was not a gate: a lock entry edited a
        # second before the proposal lit out_of_order_log_vaults
        # yet further transitions still booked on the rewound
        # timeline.
        led, vault = minted_ledger()
        self.assertEqual(
            led.status(NOW)["log_chronology_mismatch_vaults"], [])
        led.state["log"][1]["at_unix"] = NOW - 1  # hand-edited
        self.assertEqual(
            led.status(NOW)["log_chronology_mismatch_vaults"],
            [vault["vault_id"]])
        fund_before = led.state["insurance_fund_cents"]
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        self.assertEqual(led.state["insurance_fund_cents"],
                         fund_before)
        led.state["log"][1]["at_unix"] = NOW  # fixed visibly
        self.assertEqual(led.fund_insurance(100, NOW),
                         fund_before + 100)

    def test_non_integer_log_stamp_refuses_booking(self):
        # A fractional stamp is skipped by the monotonic floor,
        # so it silently lowered the earliest legal now for the
        # next transition; negative/string stamps likewise.
        for bad in (NOW + 0.5, -1, "now", True):
            led, vault = minted_ledger()
            led.state["log"][1]["at_unix"] = bad  # hand-edited
            self.assertEqual(
                led.status(NOW)["log_chronology_mismatch_vaults"],
                [vault["vault_id"]])
            with self.assertRaises(L.LedgerError):
                led.fund_insurance(100, NOW)


class TestAccountingConservation(unittest.TestCase):
    """Negative / non-conserving books: status flags them and
    mint/burn/liquidate refuse to book on them. A negative
    insurance fund used to pass status clean and liquidation
    booked a negative draw (haircut inflated by the deficit,
    fund "repaid" to zero by the sign flip)."""

    def test_negative_fund_liquidation_refused_state_unchanged(self):
        led, vault = minted_ledger(1_000_000, 20_000)
        led.state["insurance_fund_cents"] = -50_000
        st = led.status(NOW)
        self.assertEqual(st["negative_accounting_fields"],
                         ["insurance_fund_cents"])
        self.assertEqual(st["non_integer_accounting_fields"], [])
        with self.assertRaises(L.LedgerError):
            led.liquidate(
                vault["vault_id"],
                signed_attestation("BTCUSD", BTC_CENTS // 2,
                                   observed=NOW),
                signed_attestation("mSPY", SPY_CENTS * 110 // 100,
                                   observed=NOW),
                ORACLE_PUBKEY, NOW)
        self.assertEqual(vault["state"], "MINTED")
        self.assertNotIn("liquidation", vault)
        self.assertEqual(led.state["insurance_fund_cents"], -50_000)
        self.assertEqual(led.state["insurance_draws_cents"], 0)
        self.assertEqual(led.state["haircuts_cents"], 0)

    def test_corrupt_books_refuse_mint_and_burn(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1000, BTC_CENTS, NOW,
                            USER_PUBKEY, nonce_hex=GOLDEN_NONCE)
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"], 1, NOW)
        led.state["synthetic_supply_cents"] = -1
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, **mint_auth(vault))
        self.assertEqual(vault["state"], "LOCKED")
        led.state["synthetic_supply_cents"] = 0
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(vault))
        led.state["fees_collected_cents"] = 0.5
        with self.assertRaises(L.LedgerError):
            led.burn(vault["vault_id"], "x", "x", "x", NOW)
        self.assertEqual(vault["state"], "MINTED")

    def test_status_flags_supply_no_vault_backs(self):
        led, vault = minted_ledger()
        st = led.status(NOW)
        self.assertEqual(st["negative_accounting_fields"], [])
        self.assertEqual(st["accounting_mismatch_fields"], [])
        led.state["synthetic_supply_cents"] = 999_999
        self.assertEqual(
            led.status(NOW)["accounting_mismatch_fields"],
            ["synthetic_supply_cents"])

    def test_status_flags_draw_haircut_and_fee_mismatch(self):
        led, vault = minted_ledger(1_000_000, 20_000)
        led.fund_insurance(49_950, NOW)
        led.liquidate(
            vault["vault_id"],
            signed_attestation("BTCUSD", BTC_CENTS // 2,
                               observed=NOW),
            signed_attestation("mSPY", SPY_CENTS * 110 // 100,
                               observed=NOW),
            ORACLE_PUBKEY, NOW)
        self.assertEqual(
            led.status(NOW)["accounting_mismatch_fields"], [])
        led.state["haircuts_cents"] += 1
        led.state["treasury_fees_cents"] += 1
        self.assertEqual(
            led.status(NOW)["accounting_mismatch_fields"],
            ["haircuts_cents", "treasury_fees_cents"])

    def test_status_flags_inflated_fund_and_consistent_fees(self):
        # Only the split-sum was checked before: inflating the
        # fund alone, or fees + both split halves + fund
        # consistently, passed clean -- liquidation then drew
        # against coverage that never existed.
        led, _ = minted_ledger(1_000_000)
        led.fund_insurance(10_000, NOW)
        self.assertEqual(
            led.status(NOW)["accounting_mismatch_fields"], [])
        led.state["insurance_fund_cents"] += 1_000_000
        self.assertEqual(
            led.status(NOW)["accounting_mismatch_fields"],
            ["insurance_fund_cents"])
        led.state["insurance_fund_cents"] -= 1_000_000
        led.state["fees_collected_cents"] += 1_000
        led.state["insurance_fees_cents"] += 500
        led.state["treasury_fees_cents"] += 500
        led.state["insurance_fund_cents"] += 500
        self.assertEqual(
            led.status(NOW)["accounting_mismatch_fields"],
            ["fees_collected_cents", "insurance_fees_cents",
             "insurance_fund_cents", "treasury_fees_cents"])

    def test_burn_fees_conserve_and_missing_record_flags(self):
        led, vault = minted_ledger()
        digest = hashlib.sha256(L.burn_message(vault)).digest()
        user_pubkey, sig = _sign(7, digest)
        led.burn(vault["vault_id"], user_pubkey, sig,
                 (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex(), NOW,
                 mldsa_pubkey_hex=(b"\x02" * 1952).hex(),
                 mldsa_verifier=lambda *a: True)
        self.assertEqual(
            led.status(NOW)["accounting_mismatch_fields"], [])
        del vault["redeem_fee_cents"]  # hand-edited record
        self.assertEqual(
            led.status(NOW)["accounting_mismatch_fields"],
            ["fees_collected_cents", "insurance_fees_cents",
             "insurance_fund_cents"])

    def test_fund_insurance_refuses_corrupt_books(self):
        for bad in (-500, 10.5, "100"):
            led = L.Ledger()
            led.state["insurance_fund_cents"] = bad
            with self.assertRaises(L.LedgerError):
                led.fund_insurance(100, NOW)
            self.assertEqual(led.state["insurance_fund_cents"], bad)
            self.assertEqual(led.state["log"], [])

    def test_inflated_fund_liquidation_refused_state_unchanged(self):
        # The audit flagged the inflated fund, but liquidation
        # never consulted it: the phantom coverage drew the
        # full gap and booked a zero haircut (reproduced).
        led, vault = minted_ledger(1_000_000, 20_000)
        led.state["insurance_fund_cents"] += 1_000_000
        self.assertEqual(
            led.status(NOW)["accounting_mismatch_fields"],
            ["insurance_fund_cents"])
        with self.assertRaises(L.LedgerError):
            led.liquidate(
                vault["vault_id"],
                signed_attestation("BTCUSD", BTC_CENTS // 2,
                                   observed=NOW),
                signed_attestation("mSPY", SPY_CENTS * 110 // 100,
                                   observed=NOW),
                ORACLE_PUBKEY, NOW)
        self.assertEqual(vault["state"], "MINTED")
        self.assertNotIn("liquidation", vault)
        self.assertEqual(led.state["insurance_draws_cents"], 0)
        self.assertEqual(led.state["haircuts_cents"], 0)

    def test_mismatched_books_refuse_mint_burn_and_funding(self):
        # Same gate at every booking transition: supply that no
        # vault backs must not mint or burn on top of itself,
        # and seeding must not launder mismatched books.
        led = L.Ledger()
        vault = led.propose("mSPY", 1000, BTC_CENTS, NOW,
                            USER_PUBKEY, nonce_hex=GOLDEN_NONCE)
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"], 1, NOW)
        led.state["synthetic_supply_cents"] = 999_999
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, **mint_auth(vault))
        self.assertEqual(vault["state"], "LOCKED")
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        led.state["synthetic_supply_cents"] = 0
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(vault))
        led.state["fees_collected_cents"] += 1
        with self.assertRaises(L.LedgerError):
            led.burn(vault["vault_id"], "x", "x", "x", NOW)
        self.assertEqual(vault["state"], "MINTED")
        self.assertNotIn("redeem_fee_cents", vault)

    def test_pre_split_legacy_books_not_flagged(self):
        old = {"vaults": {}, "synthetic_supply_cents": 0,
               "fees_collected_cents": 7, "insurance_fund_cents": 3,
               "insurance_draws_cents": 0, "haircuts_cents": 0,
               "seq": 0, "log": []}
        self.assertEqual(
            L.Ledger(old).status(NOW)["accounting_mismatch_fields"],
            [])


class TestStateLogConsistency(unittest.TestCase):
    """Stored state must be where the transition log replays to.

    Regression: every audit derived from the stored ``state``
    field, so editing a LIQUIDATED vault back to MINTED (supply
    restored to match) passed conservation and identity clean
    and a second liquidation drew the insurance fund twice for
    one position (99,992 cents each time, reproduced). The log
    is the evidence record; booking transitions now refuse
    while any vault's state disagrees with its replay.
    """

    def _liquidated(self):
        led, vault = minted_ledger(1_000_000, 20_000)
        led.fund_insurance(200_000, NOW)
        led.liquidate(
            vault["vault_id"],
            signed_attestation("BTCUSD", BTC_CENTS // 2,
                               observed=NOW),
            signed_attestation("mSPY", SPY_CENTS * 110 // 100,
                               observed=NOW),
            ORACLE_PUBKEY, NOW)
        self.assertEqual(vault["state"], "LIQUIDATED")
        self.assertEqual(
            led.status(NOW)["state_log_mismatch_vaults"], [])
        return led, vault

    def test_resurrected_vault_cannot_draw_twice(self):
        led, vault = self._liquidated()
        draws = led.state["insurance_draws_cents"]
        vault["state"] = "MINTED"  # hand-edited resurrection
        led.state["synthetic_supply_cents"] += (
            vault["minted_value_usd_cents"]
            - vault["mint_fee_cents"])
        # The older audits still pass; only the log disagrees.
        self.assertEqual(
            led.status(NOW)["accounting_mismatch_fields"], [])
        self.assertEqual(
            led.status(NOW)["state_log_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.liquidate(
                vault["vault_id"],
                signed_attestation("BTCUSD", BTC_CENTS // 2,
                                   observed=NOW),
                signed_attestation("mSPY", SPY_CENTS * 110 // 100,
                                   observed=NOW),
                ORACLE_PUBKEY, NOW)
        self.assertEqual(led.state["insurance_draws_cents"], draws)
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        # Restoring the recorded state re-opens the gate.
        vault["state"] = "LIQUIDATED"
        led.state["synthetic_supply_cents"] -= (
            vault["minted_value_usd_cents"]
            - vault["mint_fee_cents"])
        led.fund_insurance(100, NOW)

    def test_rewound_and_invented_history_flag(self):
        led, vault = minted_ledger()
        self.assertEqual(
            led.status(NOW)["state_log_mismatch_vaults"], [])
        vault["state"] = "LOCKED"  # rewind: log ends at MINTED
        self.assertEqual(
            led.status(NOW)["state_log_mismatch_vaults"],
            [vault["vault_id"]])
        vault["state"] = "MINTED"
        # An invented jump (MINTED -> RELEASED) in the log flags
        # even though the final state is edited to match it.
        led.state["log"].append({
            "at_unix": NOW, "vault_id": vault["vault_id"],
            "from": "MINTED", "to": "RELEASED",
            "detail": "invented"})
        vault["state"] = "RELEASED"
        self.assertEqual(
            led.status(NOW)["state_log_mismatch_vaults"],
            [vault["vault_id"]])
        # A log entry naming a vault the ledger does not hold.
        led2, _ = minted_ledger()
        led2.state["log"].append({
            "at_unix": NOW, "vault_id": "ff" * 32,
            "from": None, "to": "PROPOSED", "detail": "ghost"})
        self.assertEqual(
            led2.status(NOW)["state_log_mismatch_vaults"],
            ["ff" * 32])


class TestLiquidationRecordRederivation(unittest.TestCase):
    """The liquidation record must re-derive, not just sum.

    Regression: the conservation audit summed recorded
    draws/haircuts but never re-derived the record, so moving
    a LIQUIDATED vault's whole 99,992-cent draw into its
    haircut (totals and fund edited to match) passed every
    audit clean and restored the insurance fund to its
    pre-liquidation balance -- coverage the next liquidation
    would draw a second time (reproduced).
    """

    def _liquidated(self, seed=200_000):
        led, vault = minted_ledger(1_000_000, 20_000)
        led.fund_insurance(seed, NOW)
        led.liquidate(
            vault["vault_id"],
            signed_attestation("BTCUSD", BTC_CENTS // 2,
                               observed=NOW),
            signed_attestation("mSPY", SPY_CENTS * 110 // 100,
                               observed=NOW),
            ORACLE_PUBKEY, NOW)
        self.assertEqual(
            led.status(NOW)["liquidation_record_mismatch_vaults"],
            [])
        return led, vault

    def test_draw_moved_to_haircut_cannot_restore_fund(self):
        led, vault = self._liquidated()
        self.assertEqual(vault["state"], "LIQUIDATED")
        draw = vault["liquidation"]["fund_draw_cents"]
        self.assertGreater(draw, 0)
        vault["liquidation"]["fund_draw_cents"] = 0
        vault["liquidation"]["haircut_cents"] += draw
        led.state["insurance_draws_cents"] -= draw
        led.state["haircuts_cents"] += draw
        led.state["insurance_fund_cents"] += draw
        # Conservation still sums; only re-derivation disagrees.
        self.assertEqual(
            led.status(NOW)["accounting_mismatch_fields"], [])
        self.assertEqual(
            led.status(NOW)["liquidation_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        # Even flipping state + log to DEFAULTED cannot launder
        # it: the fund held enough at that point in the log, so
        # a zero draw with a positive haircut never happened.
        vault["state"] = "DEFAULTED"
        for entry in led.state["log"]:
            if entry.get("to") == "LIQUIDATED":
                entry["to"] = "DEFAULTED"
        self.assertEqual(
            led.status(NOW)["liquidation_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)

    def test_honest_default_and_later_seeding_stay_clean(self):
        # Thin fund: real haircut, DEFAULTED. Seeding after the
        # liquidation must not retroactively flag the draw --
        # the fund is reconstructed at the liquidation's point
        # in the log, not from today's balance.
        led, vault = self._liquidated(seed=1_000)
        self.assertEqual(vault["state"], "DEFAULTED")
        self.assertGreater(
            vault["liquidation"]["haircut_cents"], 0)
        led.fund_insurance(500_000, NOW)
        self.assertEqual(
            led.status(NOW)["liquidation_record_mismatch_vaults"],
            [])
        # An edited debt figure flags even with totals untouched.
        vault["liquidation"]["debt_cents"] += 1
        self.assertEqual(
            led.status(NOW)["liquidation_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)

    def test_edited_liquidation_legs_cannot_book_on_top(self):
        # Regression: only the arithmetic re-derived, so editing
        # a leg to a single-vendor source, wide dispersion or a
        # stale BTC print -- or the recorded oracle key to a
        # foreign one -- lit status flags yet still booked
        # further transitions (reproduced).
        led, vault = self._liquidated()
        led.pin_oracle(ORACLE_PUBKEY, NOW)
        liq = vault["liquidation"]
        edits = (
            ("asset_attestation", "source", "single-vendor"),
            ("btc_attestation", "confidence_bps", 5_000),
            ("btc_attestation", "observed_at_unix", NOW - 86_400),
        )
        for leg, field, value in edits:
            original = liq[leg][field]
            liq[leg][field] = value
            self.assertEqual(
                led.status(NOW)
                ["liquidation_record_mismatch_vaults"],
                [vault["vault_id"]], f"{leg}.{field}")
            with self.assertRaises(L.LedgerError):
                led.fund_insurance(100, NOW)
            liq[leg][field] = original
        liq["oracle_pubkey"] = "ab" * 32
        self.assertEqual(
            led.status(NOW)["liquidation_record_mismatch_vaults"],
            [vault["vault_id"]])
        liq["oracle_pubkey"] = ORACLE_PUBKEY
        # The log detail naming the booked figures is read back:
        # rewriting it to claim a different draw flags too.
        for entry in led.state["log"]:
            if entry.get("to") == "LIQUIDATED":
                entry["detail"] = entry["detail"].replace(
                    f"fund draw {liq['fund_draw_cents']} cents",
                    "fund draw 0 cents")
        self.assertEqual(
            led.status(NOW)["liquidation_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)

    def test_replayed_liquidation_leg_cannot_book_on_top(self):
        # A leg observed before the mint leg it revalues is a
        # replay even when it is still inside its freshness
        # budget (official close: 96h; BTC TWAP: minutes).
        led, vault = self._liquidated()
        vault["liquidation"]["asset_attestation"][
            "observed_at_unix"] = NOW - 3_600
        self.assertEqual(
            led.status(NOW)["liquidation_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)


class TestMintRecordRederivation(unittest.TestCase):
    """The mint record must re-derive, not just be read back.

    Regression: the liquidation audit re-derives debt from the
    recorded mint attestation, but nothing checked that record
    -- editing the mint price 10x up shrank the debt basis 10x,
    so a vault at a real 60% CR after a BTC crash presented as
    600% and liquidation refused it (reproduced, no flag).
    """

    def test_edited_mint_price_cannot_hide_liquidatable_vault(self):
        led, vault = minted_ledger(100_000)
        led.fund_insurance(100_000, NOW)
        self.assertEqual(
            led.status(NOW)["mint_record_mismatch_vaults"], [])
        vault["mint_attestation"]["price_usd_cents"] *= 10
        self.assertEqual(
            led.status(NOW)["mint_record_mismatch_vaults"],
            [vault["vault_id"]])
        # Liquidation now refuses on the corrupt record, not on
        # the flattering ratio the edit manufactured; booking
        # anything else refuses too, state unchanged.
        with self.assertRaises(L.LedgerError):
            led.liquidate(
                vault["vault_id"],
                signed_attestation("BTCUSD", BTC_CENTS // 3,
                                   observed=NOW - 30),
                signed_attestation("mSPY", SPY_CENTS,
                                   observed=NOW - 30),
                ORACLE_PUBKEY, NOW)
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        self.assertEqual(vault["state"], "MINTED")
        # Restoring the recorded price re-opens the gate and
        # the real liquidation books.
        vault["mint_attestation"]["price_usd_cents"] //= 10
        self.assertEqual(
            led.status(NOW)["mint_record_mismatch_vaults"], [])
        led.liquidate(
            vault["vault_id"],
            signed_attestation("BTCUSD", BTC_CENTS // 3,
                               observed=NOW - 30),
            signed_attestation("mSPY", SPY_CENTS,
                               observed=NOW - 30),
            ORACLE_PUBKEY, NOW)
        self.assertIn(vault["state"], ("LIQUIDATED", "DEFAULTED"))
        self.assertEqual(
            led.status(NOW)["mint_record_mismatch_vaults"], [])

    def test_edited_mint_cr_and_misplaced_record_flag(self):
        led, vault = minted_ledger()
        # Inflating the recorded CR hides a thin mint from the
        # thin_mint flag; re-derivation disagrees.
        vault["mint_cr_bps"] += 10_000
        self.assertEqual(
            led.status(NOW)["mint_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        vault["mint_cr_bps"] -= 10_000
        self.assertEqual(
            led.status(NOW)["mint_record_mismatch_vaults"], [])
        # A mint record on a vault that never minted flags too.
        led2 = L.Ledger()
        proposed = led2.propose("mSPY", 1_000, BTC_CENTS, NOW,
                                USER_PUBKEY)
        proposed["mint_attestation"] = dict(
            vault["mint_attestation"])
        self.assertEqual(
            led2.status(NOW)["mint_record_mismatch_vaults"],
            [proposed["vault_id"]])
        # The recorded mint signer re-derives against the pin:
        # swapping it for a foreign key flags and refuses.
        led.pin_oracle(ORACLE_PUBKEY, NOW)
        vault["mint_oracle_pubkey"] = "ab" * 32
        self.assertEqual(
            led.status(NOW)["mint_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)


class TestLockRecordRederivation(unittest.TestCase):
    """The booked lock must re-derive, not just be read back.

    Regression: ``locked_sats`` is the collateral basis mint
    re-prices, but nothing checked it before mint -- editing
    it 10x up while LOCKED minted after a BTC crash at a
    presented 600% ratio against a real 60%, defeating the
    born-liquidatable gate (reproduced, no flag). The
    mint-record audit only catches the edit after mint.
    """

    def test_edited_locked_sats_cannot_mint_born_liquidatable(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            USER_PUBKEY)
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"], 1, NOW)
        self.assertEqual(
            led.status(NOW)["lock_record_mismatch_vaults"], [])
        vault["locked_sats"] *= 10
        self.assertEqual(
            led.status(NOW)["lock_record_mismatch_vaults"],
            [vault["vault_id"]])
        # Even at the crashed BTC price the flattering amount
        # would pass the collateral gate; the record gate
        # refuses first, state unchanged, and booking anything
        # else refuses too.
        auth = mint_auth(vault)
        auth["signed_btc_attestation"] = signed_attestation(
            "BTCUSD", BTC_CENTS // 3, observed=NOW - 30)
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS,
                                        observed=NOW - 30),
                     ORACLE_PUBKEY, NOW, **auth)
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        self.assertEqual(vault["state"], "LOCKED")
        self.assertEqual(led.status()["synthetic_supply_cents"], 0)
        # Restoring the booked amount re-opens the gate and the
        # honest mint at the propose price books.
        vault["locked_sats"] //= 10
        self.assertEqual(
            led.status(NOW)["lock_record_mismatch_vaults"], [])
        led.mint(vault["vault_id"],
                 signed_attestation("mSPY", SPY_CENTS),
                 ORACLE_PUBKEY, NOW, **mint_auth(vault))
        self.assertEqual(vault["state"], "MINTED")
        self.assertEqual(
            led.status(NOW)["lock_record_mismatch_vaults"], [])

    def test_misplaced_lock_and_contradicting_evidence_flag(self):
        # A lock record on a vault that never locked flags.
        led = L.Ledger()
        proposed = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                               USER_PUBKEY)
        proposed["locked_sats"] = proposed["required_lock_sats"]
        proposed["lock_txid"] = TXID
        self.assertEqual(
            led.status(NOW)["lock_record_mismatch_vaults"],
            [proposed["vault_id"]])
        # Evidence naming a different amount than the booked
        # lock flags, and booking refuses while it stands.
        led2, vault = minted_ledger()
        vault["lock_evidence"] = {
            "txid": TXID,
            "locked_sats": vault["locked_sats"] * 2}
        self.assertEqual(
            led2.status(NOW)["lock_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led2.fund_insurance(100, NOW)
        # Evidence hand-written onto a caller-supplied lock
        # flags too: the log entry names that lock UNVERIFIED,
        # so no evidence record can upgrade it after the fact.
        vault["lock_evidence"] = {"txid": TXID}
        self.assertEqual(
            led2.status(NOW)["lock_record_mismatch_vaults"],
            [vault["vault_id"]])
        # A partial legacy evidence record -- pre-flag state,
        # verified log entry -- is judged only on the fields
        # it carries.
        del vault["lock_chain_verified"]
        for entry in led2.state["log"]:
            if entry["to"] == "LOCKED":
                entry["detail"] = entry["detail"].replace(
                    " [UNVERIFIED caller-supplied, "
                    "not chain-checked]", "")
        self.assertEqual(
            led2.status(NOW)["lock_record_mismatch_vaults"], [])

    def test_flipped_lock_provenance_cannot_present_or_mint(self):
        # Regression: lock_chain_verified was read back as
        # stored. Flipping it True on a caller-supplied lock
        # (log still UNVERIFIED, no evidence) dropped the
        # vault from unverified_lock_vaults with no flag;
        # flipping it False on a chain-checked lock minted
        # with no recorded refund, defeating the unilateral-
        # exit gate that keys on the flag.
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            USER_PUBKEY)
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"], 1, NOW)
        vault["lock_chain_verified"] = True
        self.assertEqual(
            led.status(NOW)["lock_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"],
                     signed_attestation("mSPY", SPY_CENTS),
                     ORACLE_PUBKEY, NOW, **mint_auth(vault))
        self.assertEqual(vault["state"], "LOCKED")
        vault["lock_chain_verified"] = False
        self.assertEqual(
            led.status(NOW)["lock_record_mismatch_vaults"], [])
        self.assertEqual(led.status(NOW)["unverified_lock_vaults"],
                         [vault["vault_id"]])

        # The other direction: a chain-checked lock (verified
        # entry + evidence naming txid and amount) flipped
        # unverified must not mint without a refund.
        led2 = L.Ledger()
        vault2 = led2.propose("mSPY", 1_000, BTC_CENTS, NOW,
                              USER_PUBKEY)
        led2.lock(vault2["vault_id"], TXID,
                  vault2["required_lock_sats"], 1, NOW,
                  chain_verified=True)
        vault2["lock_evidence"] = {
            "txid": TXID, "locked_sats": vault2["locked_sats"]}
        self.assertEqual(
            led2.status(NOW)["lock_record_mismatch_vaults"], [])
        vault2["lock_chain_verified"] = False
        self.assertEqual(
            led2.status(NOW)["lock_record_mismatch_vaults"],
            [vault2["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led2.mint(vault2["vault_id"],
                      signed_attestation("mSPY", SPY_CENTS),
                      ORACLE_PUBKEY, NOW, **mint_auth(vault2))
        self.assertEqual(vault2["state"], "LOCKED")
        # Restoring the flag re-opens the record gate; the
        # refund gate itself then refuses the mint, and
        # deleting the evidence under a True flag flags again.
        vault2["lock_chain_verified"] = True
        self.assertEqual(
            led2.status(NOW)["lock_record_mismatch_vaults"], [])
        with self.assertRaises(L.LedgerError):
            led2.mint(vault2["vault_id"],
                      signed_attestation("mSPY", SPY_CENTS),
                      ORACLE_PUBKEY, NOW, **mint_auth(vault2))
        del vault2["lock_evidence"]
        self.assertEqual(
            led2.status(NOW)["lock_record_mismatch_vaults"],
            [vault2["vault_id"]])


class TestReleaseRecordRederivation(unittest.TestCase):
    """The booked release must re-derive, not just be read back.

    Regression: ``released_sats`` is the round trip's closing
    figure, but nothing checked it after booking -- editing it
    10x up and flipping ``release_chain_verified`` on a
    caller-supplied release passed every audit, dropped the
    vault from ``unverified_release_vaults`` and booked further
    transitions on top (reproduced).
    """

    def _released_ledger(self):
        led, vault = minted_ledger()
        digest = hashlib.sha256(L.burn_message(vault)).digest()
        user_pubkey, sig = _sign(7, digest)
        led.burn(vault["vault_id"], user_pubkey, sig,
                 (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex(), NOW,
                 mldsa_pubkey_hex=(b"\x02" * 1952).hex(),
                 mldsa_verifier=lambda *a: True)
        led.release(vault["vault_id"], "cd" * 32, NOW)
        return led, vault

    def test_edited_release_cannot_present_as_chain_checked(self):
        led, vault = self._released_ledger()
        self.assertEqual(
            led.status(NOW)["release_record_mismatch_vaults"], [])
        self.assertEqual(led.status(NOW)["unverified_release_vaults"],
                         [vault["vault_id"]])
        honest = vault["released_sats"]
        vault["released_sats"] *= 10
        vault["release_chain_verified"] = True
        self.assertEqual(
            led.status(NOW)["release_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        # Restoring the booked amount alone does not re-open the
        # gate: the flipped verified flag has no evidence behind
        # it. Restoring provenance too does.
        vault["released_sats"] = honest
        self.assertEqual(
            led.status(NOW)["release_record_mismatch_vaults"],
            [vault["vault_id"]])
        vault["release_chain_verified"] = False
        self.assertEqual(
            led.status(NOW)["release_record_mismatch_vaults"], [])
        led.fund_insurance(100, NOW)

    def test_misplaced_release_and_contradicting_evidence_flag(self):
        # A release record on a vault that never released flags.
        led, vault = minted_ledger()
        vault["release_txid"] = "cd" * 32
        vault["released_sats"] = L.release_sats(vault["locked_sats"])
        self.assertEqual(
            led.status(NOW)["release_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        # Evidence naming a different paid amount than the booked
        # release flags; a partial legacy record carrying only
        # txid + paid amount is judged on those fields.
        led2, vault2 = self._released_ledger()
        nominal = vault2["released_sats"]
        paid = nominal - 990
        vault2["release_chain_verified"] = True
        vault2["released_sats"] = paid
        for entry in led2.state["log"]:
            if entry.get("to") == "RELEASED":
                entry["detail"] = (
                    f"release {'cd' * 32} paid {paid} sats to "
                    f"{OWNER_PAYOUT} (nominal {nominal}, "
                    f"on-chain fee 990, 2 conf, chain-checked)")
        vault2["release_evidence"] = {
            "txid": "cd" * 32, "paid_sats": paid + 1}
        self.assertEqual(
            led2.status(NOW)["release_record_mismatch_vaults"],
            [vault2["vault_id"]])
        vault2["release_evidence"] = {
            "txid": "cd" * 32, "paid_sats": paid}
        self.assertEqual(
            led2.status(NOW)["release_record_mismatch_vaults"], [])


class TestAuthorisationRecordRederivation(unittest.TestCase):
    """The stored hybrid-authorisation flags must re-derive.

    Regression: mint/burn verify both halves before booking,
    but the record kept only flags and nothing re-read them --
    deleting ``mint_authorisation`` from a MINTED vault passed
    every audit and burned cleanly, and flipping
    ``burn_authorisation`` to unverified under a foreign key
    still released the collateral (reproduced).
    """

    def _burn(self, led, vault):
        digest = hashlib.sha256(L.burn_message(vault)).digest()
        user_pubkey, sig = _sign(7, digest)
        led.burn(vault["vault_id"], user_pubkey, sig,
                 (b"\x01" * L.ML_DSA_65_SIGNATURE_BYTES).hex(), NOW,
                 mldsa_pubkey_hex=(b"\x02" * 1952).hex(),
                 mldsa_verifier=lambda *a: True)

    def test_deleted_mint_authorisation_cannot_burn(self):
        led, vault = minted_ledger()
        self.assertEqual(
            led.status(NOW)["authorisation_record_mismatch_vaults"],
            [])
        honest = vault.pop("mint_authorisation")
        self.assertEqual(
            led.status(NOW)["authorisation_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            self._burn(led, vault)
        self.assertEqual(vault["state"], "MINTED")  # unchanged
        # Restoring the record re-opens the gate.
        vault["mint_authorisation"] = honest
        self.assertEqual(
            led.status(NOW)["authorisation_record_mismatch_vaults"],
            [])
        self._burn(led, vault)
        self.assertEqual(vault["state"], "BURNED")

    def test_flipped_burn_authorisation_cannot_release(self):
        led, vault = minted_ledger()
        self._burn(led, vault)
        self.assertEqual(
            led.status(NOW)["authorisation_record_mismatch_vaults"],
            [])
        honest = dict(vault["burn_authorisation"])
        vault["burn_authorisation"].update(
            schnorr_verified=False, mldsa_verified=False,
            user_pubkey="00" * 32, mldsa_signature_bytes=1)
        self.assertEqual(
            led.status(NOW)["authorisation_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.release(vault["vault_id"], "cd" * 32, NOW)
        self.assertEqual(vault["state"], "BURNED")  # unchanged
        # A different ML-DSA-65 fingerprint at burn than at mint
        # flags too: the post-quantum half cannot change keys
        # between issuance and exit.
        vault["burn_authorisation"] = dict(
            honest, mldsa_pubkey_sha256="ab" * 32)
        self.assertEqual(
            led.status(NOW)["authorisation_record_mismatch_vaults"],
            [vault["vault_id"]])
        vault["burn_authorisation"] = honest
        self.assertEqual(
            led.status(NOW)["authorisation_record_mismatch_vaults"],
            [])
        led.release(vault["vault_id"], "cd" * 32, NOW)
        self.assertEqual(vault["state"], "RELEASED")
        # A burn record on a vault that never burned flags.
        led2, vault2 = minted_ledger()
        vault2["burn_authorisation"] = dict(honest)
        self.assertEqual(
            led2.status(NOW)["authorisation_record_mismatch_vaults"],
            [vault2["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led2.fund_insurance(100, NOW)


class TestBroadcastRecordAudit(unittest.TestCase):
    """Broadcast records held to their log entries.

    Regression: deleting ``release_broadcast`` after booking
    let a second, different release pass the pre-POST gate
    (the existing-broadcast refusal read the deleted field),
    and hand-writing any broadcast record with no log entry
    reserved/blocked a UTXO on fabricated evidence -- no
    status flag fired in either case.
    """

    HP_PUBKEY = TestVaultAddressBinding.HP_PUBKEY
    BOUND = TestVaultAddressBinding.BOUND

    def _bound(self, led, at=NOW):
        return led.propose("mSPY", 1_000, BTC_CENTS, at,
                           GENERATOR_PUBKEY,
                           hp_pubkey_hex=self.HP_PUBKEY)

    def _lock_ev(self, vault, txid=TXID):
        return {"txid": txid,
                "locked_sats": vault["required_lock_sats"],
                "required_sats": vault["required_lock_sats"],
                "vault_address": self.BOUND, "vout_index": 1,
                "rbf_signaling": False}

    def test_deleted_or_fabricated_lock_broadcast_refused(self):
        led = L.Ledger()
        vault = self._bound(led)
        record_refund_for(led, vault)
        led.record_lock_broadcast(
            vault["vault_id"], self._lock_ev(vault), NOW)
        self.assertEqual(
            led.status()["broadcast_record_mismatch_vaults"], [])
        saved = vault.pop("lock_broadcast")
        self.assertEqual(
            led.status()["broadcast_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.record_lock_broadcast(
                vault["vault_id"], self._lock_ev(vault), NOW)
        with self.assertRaises(L.LedgerError):
            led.lock_verified(
                vault["vault_id"],
                {"txid": TXID,
                 "locked_sats": vault["required_lock_sats"],
                 "vault_address": self.BOUND, "vout_index": 1,
                 "confirmations": 3, "block_hash": "00" * 32}, NOW)
        self.assertEqual(vault["state"], "PROPOSED")
        # Fabricated with no log entry flags too.
        led2 = L.Ledger()
        vault2 = self._bound(led2)
        vault2["lock_broadcast"] = saved
        self.assertEqual(
            led2.status()["broadcast_record_mismatch_vaults"],
            [vault2["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led2.fund_insurance(100, NOW)

    def test_deleted_release_broadcast_cannot_rebroadcast(self):
        led = L.Ledger()
        vault = self._bound(led)
        locked = vault["required_lock_sats"]
        vault["state"] = "BURNED"  # mint/burn covered elsewhere
        vault["locked_sats"] = locked
        vault["lock_txid"] = TXID
        vault["lock_evidence"] = {"vout_index": 1,
                                  "vault_address": self.BOUND}
        book_authorisation_records(led, vault)
        nominal = L.release_sats(locked)
        paid = nominal - 990
        ev = {"txid": "cd" * 32, "lock_txid": TXID,
              "lock_vout_index": 1, "vault_address": self.BOUND,
              "locked_sats": locked,
              "expected_release_sats": nominal,
              "paid_sats": paid, "onchain_fee_sats": 990,
              "miner_fee_sats": locked - paid,
              "redeem_fee_sats": locked - nominal,
              "user_address": OWNER_PAYOUT,
              "signature_verified": True}
        led.record_release_broadcast(vault["vault_id"], ev, NOW)
        self.assertEqual(
            led.status()["broadcast_record_mismatch_vaults"], [])
        saved = vault.pop("release_broadcast")
        self.assertEqual(
            led.status()["broadcast_record_mismatch_vaults"],
            [vault["vault_id"]])
        # The second, different release must refuse at the
        # pre-POST gate, not post and fail booking.
        with self.assertRaises(L.LedgerError):
            led._require_release_broadcastable(
                vault, dict(ev, txid="ef" * 32))
        with self.assertRaises(L.LedgerError):
            led.release(vault["vault_id"], "ef" * 32, NOW)
        self.assertEqual(vault["state"], "BURNED")
        # Editing the booked record away from its log entry
        # flags the same way.
        vault["release_broadcast"] = dict(saved, paid_sats=paid - 1)
        self.assertEqual(
            led.status()["broadcast_record_mismatch_vaults"],
            [vault["vault_id"]])

    def test_deleted_refund_broadcast_refused(self):
        led = L.Ledger()
        vault = self._bound(led, at=NOW - 8 * 86_400)
        led.record_refund(
            vault["vault_id"],
            refund_evidence(vault, locktime=NOW - 1),
            NOW - 8 * 86_400)
        led.lock_verified(
            vault["vault_id"],
            {"txid": TXID,
             "locked_sats": vault["required_lock_sats"],
             "vault_address": self.BOUND, "vout_index": 1,
             "confirmations": 3, "block_hash": "00" * 32},
            NOW - 8 * 86_400)
        ev = dict(vault["refund_evidence"], broadcast=True)
        led.record_refund_broadcast(vault["vault_id"], ev, NOW)
        self.assertEqual(
            led.status()["broadcast_record_mismatch_vaults"], [])
        del vault["refund_broadcast"]
        self.assertEqual(
            led.status()["broadcast_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.record_refund_broadcast(vault["vault_id"], ev, NOW)
        with self.assertRaises(L.LedgerError):
            settled = dict(ev, confirmations=2, block_hash="00" * 32)
            del settled["signature_verified"], settled["broadcast"]
            led.refund_verified(vault["vault_id"], settled, NOW)
        self.assertEqual(vault["state"], "LOCKED")


class TestBindingRecordAudit(unittest.TestCase):
    """Propose-time bindings held to the creation log entry.

    Regression: the creation entry named only asset, value and
    required lock, so editing ``hp_pubkey`` plus the derived
    binding to an attacker's key before funding booked a lock
    to a 2-of-2 vault the operator does not co-sign, and
    editing ``mldsa_pubkey_sha256`` replaced the post-quantum
    half -- no status flag fired, because every later audit
    compares against the edited fields.
    """

    HP_PUBKEY = TestVaultAddressBinding.HP_PUBKEY
    BOUND = TestVaultAddressBinding.BOUND
    MLDSA_PUBKEY = (b"\x02" * 1952).hex()

    def _bound(self, led):
        return led.propose(
            "mSPY", 1_000, BTC_CENTS, NOW, GENERATOR_PUBKEY,
            hp_pubkey_hex=self.HP_PUBKEY,
            mldsa_pubkey_hex=self.MLDSA_PUBKEY)

    def test_edited_hp_binding_and_pin_refused(self):
        led = L.Ledger()
        vault = self._bound(led)
        self.assertEqual(
            led.status()["binding_record_mismatch_vaults"], [])
        # Attacker HP (the secret-7 key) with the binding
        # re-derived to match, and a replaced ML-DSA-65 pin:
        # internally consistent, but not what propose bound.
        vault["hp_pubkey"] = USER_PUBKEY
        vault.update(L.derive_vault_address(
            GENERATOR_PUBKEY, USER_PUBKEY))
        vault["mldsa_pubkey_sha256"] = L.mldsa_pubkey_fingerprint(
            (b"\x03" * 1952).hex())
        self.assertEqual(
            led.status()["binding_record_mismatch_vaults"],
            [vault["vault_id"]])
        ev = {"txid": TXID,
              "locked_sats": vault["required_lock_sats"],
              "required_sats": vault["required_lock_sats"],
              "vault_address": vault["vault_address"],
              "vout_index": 1, "rbf_signaling": False}
        with self.assertRaises(L.LedgerError):
            led.record_lock_broadcast(vault["vault_id"], ev, NOW)
        with self.assertRaises(L.LedgerError):
            led.lock_verified(
                vault["vault_id"], dict(ev, confirmations=3, block_hash="00" * 32), NOW)
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        self.assertEqual(vault["state"], "PROPOSED")

    def test_edited_payout_deleted_pin_and_legacy_detail_flag(self):
        led = L.Ledger()
        vault = self._bound(led)
        honest_payout = list(vault["user_payout_addresses"])
        vault["user_payout_addresses"] = [OWNER_PAYOUT]
        self.assertEqual(
            led.status()["binding_record_mismatch_vaults"],
            [vault["vault_id"]])
        vault["user_payout_addresses"] = honest_payout
        vault["mldsa_pubkey_sha256"] = None
        self.assertEqual(
            led.status()["binding_record_mismatch_vaults"],
            [vault["vault_id"]])
        # A legacy creation entry naming no bindings cannot
        # prove them, even with the record restored.
        vault["mldsa_pubkey_sha256"] = L.mldsa_pubkey_fingerprint(
            self.MLDSA_PUBKEY)
        self.assertEqual(
            led.status()["binding_record_mismatch_vaults"], [])
        led.state["log"][0]["detail"] = (
            f"mSPY US$ 10.00 requires "
            f"{vault['required_lock_sats']} sats")
        self.assertEqual(
            led.status()["binding_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        # An honest unbound propose (no HP, no ML-DSA key)
        # still re-derives: none is a binding too.
        led2 = L.Ledger()
        led2.propose("mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY)
        self.assertEqual(
            led2.status()["binding_record_mismatch_vaults"], [])


class TestRefundSettlementRecordAudit(unittest.TestCase):
    """Booked refund settlement held to its log entry.

    Regression: editing ``refunded_sats`` 10x up and deleting
    ``refund_settlement_evidence`` on a REFUNDED vault passed
    every audit and booked further transitions on top, and
    flipping ``refund_chain_verified`` hid that the
    unilateral exit was ever chain-checked.
    """

    HP_PUBKEY = TestVaultAddressBinding.HP_PUBKEY
    BOUND = TestVaultAddressBinding.BOUND

    def _settled(self, led):
        vault = led.propose(
            "mSPY", 1_000, BTC_CENTS, NOW - 8 * 86_400,
            GENERATOR_PUBKEY, hp_pubkey_hex=self.HP_PUBKEY)
        led.record_refund(
            vault["vault_id"],
            refund_evidence(vault, locktime=NOW - 1),
            NOW - 8 * 86_400)
        led.lock_verified(
            vault["vault_id"],
            {"txid": TXID,
             "locked_sats": vault["required_lock_sats"],
             "vault_address": self.BOUND, "vout_index": 1,
             "confirmations": 3, "block_hash": "00" * 32},
            NOW - 8 * 86_400)
        return vault

    def _refund(self, led, vault):
        ev = dict(vault["refund_evidence"], confirmations=2, block_hash="00" * 32)
        del ev["signature_verified"], ev["broadcast"]
        led.refund_verified(vault["vault_id"], ev, NOW)
        return ev

    def test_edited_or_deleted_settlement_refused(self):
        led = L.Ledger()
        vault = self._settled(led)
        self._refund(led, vault)
        self.assertEqual(
            led.status()
            ["refund_settlement_record_mismatch_vaults"], [])
        vault["refunded_sats"] *= 10
        del vault["refund_settlement_evidence"]
        self.assertEqual(
            led.status()
            ["refund_settlement_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        # Flipping the verified flag alone flags too.
        led2 = L.Ledger()
        vault2 = self._settled(led2)
        self._refund(led2, vault2)
        vault2["refund_chain_verified"] = False
        self.assertEqual(
            led2.status()
            ["refund_settlement_record_mismatch_vaults"],
            [vault2["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led2.fund_insurance(100, NOW)

    def test_fabricated_settlement_on_locked_refused(self):
        led = L.Ledger()
        vault = self._settled(led)
        ev = dict(vault["refund_evidence"], confirmations=2, block_hash="00" * 32)
        del ev["signature_verified"], ev["broadcast"]
        vault["refund_txid"] = ev["txid"]
        vault["refunded_sats"] = ev["paid_sats"]
        vault["refund_chain_verified"] = True
        vault["refund_settlement_evidence"] = ev
        self.assertEqual(
            led.status()
            ["refund_settlement_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.record_refund_broadcast(
                vault["vault_id"], ev, NOW)
        with self.assertRaises(L.LedgerError):
            led.refund_verified(vault["vault_id"], ev, NOW)
        self.assertEqual(vault["state"], "LOCKED")



class TestUnauditedFieldAudit(unittest.TestCase):
    """Exact record shapes: a field no writer writes must not
    ride inside the evidence record invisibly."""

    def test_extra_vault_field_flags_and_refuses_booking(self):
        led, vault = minted_ledger()
        self.assertEqual(
            led.status()["unaudited_field_mismatches"], [])
        vault["beneficiary"] = "someone-else"
        vault["private_key"] = "deadbeef"
        self.assertEqual(
            led.status()["unaudited_field_mismatches"],
            [vault["vault_id"]])
        fund_before = led.state["insurance_fund_cents"]
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        self.assertEqual(
            led.state["insurance_fund_cents"], fund_before)
        # Removing the unaudited fields restores booking.
        del vault["beneficiary"], vault["private_key"]
        led.fund_insurance(100, NOW)
        self.assertEqual(
            led.state["insurance_fund_cents"], fund_before + 100)

    def test_extra_state_and_log_fields_flag_and_refuse(self):
        led, vault = minted_ledger()
        led.state["operator_note"] = "x"
        self.assertEqual(
            led.status()["unaudited_field_mismatches"],
            ["<state>"])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        del led.state["operator_note"]
        led.state["log"][0]["memo"] = "y"
        self.assertEqual(
            led.status()["unaudited_field_mismatches"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        # A ledger-level entry's extra field names the log.
        del led.state["log"][0]["memo"]
        led.pin_oracle(ORACLE_PUBKEY, NOW)
        led.state["log"][-1]["memo"] = "y"
        self.assertEqual(
            led.status()["unaudited_field_mismatches"], ["<log>"])

    def test_extra_nested_field_flags_and_refuses_booking(self):
        # One level down: the oracle signature binds only the
        # eight canonical attestation fields, so an extra field
        # inside the stored mint attestation is unsigned content
        # riding as attested evidence.
        led, vault = minted_ledger()
        vault["mint_attestation"]["private_key"] = "deadbeef"
        self.assertEqual(
            led.status()["unaudited_field_mismatches"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        del vault["mint_attestation"]["private_key"]
        vault["mint_btc_attestation"]["beneficiary"] = "x"
        self.assertEqual(
            led.status()["unaudited_field_mismatches"],
            [vault["vault_id"]])
        del vault["mint_btc_attestation"]["beneficiary"]
        vault["mint_authorisation"]["memo"] = "y"
        self.assertEqual(
            led.status()["unaudited_field_mismatches"],
            [vault["vault_id"]])
        del vault["mint_authorisation"]["memo"]
        # A replay mark for an asset Phase 1 does not price.
        led.state["latest_attestation_observed_at_unix"]["mEVIL"] \
            = NOW
        self.assertEqual(
            led.status()["unaudited_field_mismatches"], ["<state>"])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        del led.state["latest_attestation_observed_at_unix"][
            "mEVIL"]
        self.assertEqual(
            led.status()["unaudited_field_mismatches"], [])
        led.fund_insurance(100, NOW)

    def test_extra_attestation_field_refused_at_booking(self):
        # The honest path must not store what the audit would
        # flag: an attestation carrying a field the signature
        # does not bind refuses before any supply books.
        signed = signed_attestation("mSPY", SPY_CENTS)
        signed["attestation"]["private_key"] = "deadbeef"
        with self.assertRaises(L.LedgerError):
            L.verify_attestation(signed, ORACLE_PUBKEY, NOW)
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            USER_PUBKEY)
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"], 1, NOW)
        with self.assertRaises(L.LedgerError):
            led.mint(vault["vault_id"], signed, ORACLE_PUBKEY,
                     NOW, **mint_auth(vault))
        self.assertEqual(vault["state"], "LOCKED")
        self.assertNotIn("mint_attestation", vault)

    def test_extra_liquidation_field_flags_and_refuses(self):
        led, vault = minted_ledger(value_cents=1_000_000,
                                   cr_bps=20_000)
        led.liquidate(
            vault["vault_id"],
            signed_attestation("BTCUSD", BTC_CENTS // 2),
            signed_attestation("mSPY", SPY_CENTS * 110 // 100),
            ORACLE_PUBKEY, NOW)
        self.assertEqual(
            led.status()["unaudited_field_mismatches"], [])
        vault["liquidation"]["beneficiary"] = "x"
        self.assertEqual(
            led.status()["unaudited_field_mismatches"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        del vault["liquidation"]["beneficiary"]
        vault["liquidation"]["btc_attestation"]["memo"] = "y"
        self.assertEqual(
            led.status()["unaudited_field_mismatches"],
            [vault["vault_id"]])
        del vault["liquidation"]["btc_attestation"]["memo"]
        self.assertEqual(
            led.status()["unaudited_field_mismatches"], [])

    def _bound(self, led):
        return led.propose(
            "mSPY", 1_000, BTC_CENTS, NOW, GENERATOR_PUBKEY,
            hp_pubkey_hex=TestVaultAddressBinding.HP_PUBKEY)

    def _lock_evidence(self, vault):
        return {"txid": TXID, "vault_address": vault["vault_address"],
                "vout_index": 1,
                "locked_sats": vault["required_lock_sats"],
                "script_type": "v1_p2tr", "block_height": 100,
                "block_hash": "cd" * 32, "confirmations": 3,
                "source": "mempool.space-signet",
                "raw_tx": {"txid": TXID, "size_bytes": 200,
                           "sha256": "ab" * 32,
                           "contents_verified": True},
                "merkle_proof": {"txid": TXID, "block_height": 100,
                                 "block_hash": "cd" * 32,
                                 "merkle_root": "ef" * 32, "pos": 0,
                                 "branch_length": 1,
                                 "proof_verified": True}}

    def test_extra_chain_evidence_field_refused_at_booking(self):
        # signet.py writes these records in one exact shape;
        # an extra field -- in the record, its Merkle proof or
        # its raw-tx binding -- is content no audit reads.
        led = L.Ledger()
        vault = self._bound(led)
        with self.assertRaises(L.LedgerError):
            led.record_refund(
                vault["vault_id"],
                refund_evidence(vault, beneficiary="x"), NOW)
        self.assertNotIn("refund_evidence", vault)
        record_refund_for(led, vault)
        for mutate in (
                lambda ev: ev.update(private_key="deadbeef"),
                lambda ev: ev["merkle_proof"].update(memo="x"),
                lambda ev: ev["raw_tx"].update(seed="y")):
            evidence = self._lock_evidence(vault)
            mutate(evidence)
            with self.assertRaises(L.LedgerError):
                led.lock_verified(vault["vault_id"], evidence, NOW)
            self.assertEqual(vault["state"], "PROPOSED")
            self.assertNotIn("lock_evidence", vault)
        led.lock_verified(vault["vault_id"],
                          self._lock_evidence(vault), NOW)
        self.assertEqual(vault["state"], "LOCKED")
        self.assertEqual(
            led.status()["unaudited_field_mismatches"], [])

    def test_extra_stored_chain_field_flags_and_refuses(self):
        led = L.Ledger()
        vault = self._bound(led)
        record_refund_for(led, vault)
        led.lock_verified(vault["vault_id"],
                          self._lock_evidence(vault), NOW)
        vault["lock_evidence"]["merkle_proof"]["memo"] = "x"
        self.assertEqual(
            led.status()["unaudited_field_mismatches"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(100, NOW)
        del vault["lock_evidence"]["merkle_proof"]["memo"]
        vault["refund_evidence"]["beneficiary"] = "x"
        self.assertEqual(
            led.status()["unaudited_field_mismatches"],
            [vault["vault_id"]])
        del vault["refund_evidence"]["beneficiary"]
        vault["seizure_evidence"] = {
            "outputs": [{"address": OWNER_PAYOUT, "sats": 1,
                         "memo": "x"}]}
        self.assertEqual(
            led.status()["unaudited_field_mismatches"],
            [vault["vault_id"]])
        del vault["seizure_evidence"]
        self.assertEqual(
            led.status()["unaudited_field_mismatches"], [])
        led.fund_insurance(100, NOW)


class TestStrictStateLoad(unittest.TestCase):
    """The state file must mean one thing to every JSON reader:
    duplicate keys, non-JSON constants, a non-object top level or
    missing core books refuse at load instead of silently becoming
    a fresh empty ledger."""

    def _load_text(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            with open(path, "w") as fh:
                fh.write(text)
            return L.Ledger.load(path)

    def test_duplicate_keys_refuse_at_any_depth(self):
        # The second "vaults" used to win silently, hiding the
        # first from this reader while other readers see it.
        with self.assertRaises(L.LedgerError):
            self._load_text(
                '{"vaults": {"a": {}}, "vaults": {},'
                ' "synthetic_supply_cents": 0,'
                ' "fees_collected_cents": 0,'
                ' "insurance_fund_cents": 0,'
                ' "insurance_draws_cents": 0, "haircuts_cents": 0,'
                ' "seq": 0, "log": []}')
        with self.assertRaises(L.LedgerError):
            self._load_text(
                '{"vaults": {}, "synthetic_supply_cents": 0,'
                ' "fees_collected_cents": 0,'
                ' "insurance_fund_cents": 100,'
                ' "insurance_draws_cents": 0, "haircuts_cents": 0,'
                ' "seq": 0, "log": [{"at_unix": 1, "at_unix": 2,'
                ' "vault_id": null, "from": null,'
                ' "to": "INSURANCE_FUNDED",'
                ' "detail": "+100 cents"}]}')

    def test_non_json_constants_and_malformed_refuse(self):
        for text in ('{"vaults": {}, "insurance_fund_cents": NaN}',
                     '{"vaults": {}, "seq": Infinity}',
                     '{"vaults": {}, "seq": -Infinity}',
                     '', '{"vaults": ', 'not json'):
            with self.assertRaises(L.LedgerError, msg=text):
                self._load_text(text)

    def test_non_object_top_level_is_not_a_fresh_ledger(self):
        for text in ('[]', 'null', '0', '"state"', 'true'):
            with self.assertRaises(L.LedgerError, msg=text):
                self._load_text(text)
        for state in ([], 0, "state"):
            with self.assertRaises(L.LedgerError):
                L.Ledger(state)

    def test_missing_core_fields_refuse(self):
        with self.assertRaises(L.LedgerError):
            self._load_text('{}')
        with self.assertRaises(L.LedgerError):
            self._load_text('{"vaults": {}, "log": []}')

    def test_missing_file_fresh_and_saved_state_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            led = L.Ledger.load(path)
            self.assertEqual(led.state["vaults"], {})
            led.fund_insurance(500, NOW)
            led.save(path)
            reloaded = L.Ledger.load(path)
            self.assertEqual(
                reloaded.state["insurance_fund_cents"], 500)
            # A state holding a non-JSON float refuses to save and
            # leaves the previous file byte-identical.
            with open(path) as fh:
                before = fh.read()
            reloaded.state["seq"] = float("nan")
            with self.assertRaises(L.LedgerError):
                reloaded.save(path)
            with open(path) as fh:
                self.assertEqual(fh.read(), before)

    def test_operator_json_argument_is_strict_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "att.json")
            with open(path, "w") as fh:
                fh.write('{"price_usd_cents": 1,'
                         ' "price_usd_cents": 2}')
            with self.assertRaises(L.LedgerError):
                L._load_json_arg(path)
            with open(path, "w") as fh:
                json.dump({"price_usd_cents": 2}, fh)
            self.assertEqual(
                L._load_json_arg(path), {"price_usd_cents": 2})


class TestCliFileInputBoundsGate(unittest.TestCase):
    """Operator CLI files refuse cleanly and bounded.

    Until 2026-12-14 every hex/JSON argument file was buffered
    whole before any length check, and a missing or non-UTF-8
    hex file escaped main() as a traceback instead of the
    documented ``refused:`` exit (both reproduced).
    """

    def test_missing_and_non_ascii_hex_files_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "nope.hex")
            with self.assertRaises(L.LedgerError):
                L._read_hex_cli_file(missing, "hex file", 10)
            path = os.path.join(tmp, "k.hex")
            with open(path, "wb") as fh:
                fh.write(b"\xff\xfe")
            with self.assertRaises(L.LedgerError):
                L._read_hex_cli_file(path, "hex file", 10)
            with self.assertRaises(L.LedgerError):
                L._load_json_arg(missing)

    def test_oversized_and_split_hex_files_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "k.hex")
            with open(path, "w") as fh:
                fh.write(" " * 100_000 + "ab" * 1952 + "\n")
            with self.assertRaises(L.LedgerError):
                L._read_hex_cli_file(
                    path, "ML-DSA pubkey hex file",
                    2 * L.ML_DSA_65_PUBLIC_KEY_BYTES)
            with open(path, "w") as fh:
                fh.write("ab cd\n")
            with self.assertRaises(L.LedgerError):
                L._read_hex_cli_file(path, "hex file", 10)
            with open(path, "w") as fh:
                fh.write("ab" * 1952 + "\n")
            self.assertEqual(
                L._read_hex_cli_file(
                    path, "ML-DSA pubkey hex file",
                    2 * L.ML_DSA_65_PUBLIC_KEY_BYTES),
                "ab" * 1952)

    def test_oversized_json_argument_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "att.json")
            with open(path, "wb") as fh:
                fh.write(b" " * (L.MAX_JSON_ARG_BYTES + 1))
            with self.assertRaises(L.LedgerError):
                L._load_json_arg(path)


class TestParserTotalityGate(unittest.TestCase):
    """Deeply nested JSON refuses as LedgerError, never crashes.

    The strict loader promised malformed JSON refuses as
    LedgerError, not a traceback -- but a file nesting arrays
    past the interpreter limit raised RecursionError out of
    Ledger.load, and a hand-built state nested that deep did
    the same out of save() (both reproduced 14 Dec 2026).
    """

    def test_deeply_nested_state_file_refused(self):
        deep = "[" * 100_000 + "]" * 100_000
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            with open(path, "w") as fh:
                fh.write(deep)
            with self.assertRaises(L.LedgerError):
                L.Ledger.load(path)
            with self.assertRaises(L.LedgerError):
                L._load_json_arg(path)

    def test_deeply_nested_state_refuses_to_save(self):
        deep = current = []
        for _ in range(100_000):
            nxt = []
            current.append(nxt)
            current = nxt
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            led = L.Ledger()
            led.save(path)
            with open(path) as fh:
                before = fh.read()
            seq = led.state["seq"]
            led.state["log"] = deep
            with self.assertRaises(L.LedgerError):
                led.save(path)
            self.assertEqual(led.state["seq"], seq)
            with open(path) as fh:
                self.assertEqual(fh.read(), before)


class TestStaleWriterGate(unittest.TestCase):
    """A save may only replace the bytes its ledger loaded.

    The CLI file lock serialises CLI commands, but a
    direct-API writer or hand edit between load and save was
    silently erased by the stale save (fund 500 saved, stale
    fund 700 saved over it, books read 700), ``seq`` was
    carried unaudited and never written, the predictable
    tmp name followed a pre-planted symlink and truncated
    its target, and ``--led <path>`` locked the default
    ledger's lock while booking against <path> (argparse
    accepts unambiguous long-option prefixes; the lock peek
    did not). All reproduced 2026-12-13.
    """

    def test_stale_save_refuses_and_seq_is_the_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            L.Ledger().save(path)
            self.assertEqual(L.Ledger.load(path).state["seq"], 1)
            first = L.Ledger.load(path)
            stale = L.Ledger.load(path)
            first.fund_insurance(500, NOW)
            first.save(path)
            stale.fund_insurance(700, NOW)
            with self.assertRaises(L.LedgerError):
                stale.save(path)
            reloaded = L.Ledger.load(path)
            self.assertEqual(
                reloaded.state["insurance_fund_cents"], 500)
            self.assertEqual(reloaded.state["seq"], 2)
            # The refused save rolled its generation back, and
            # a hand edit or deletion between load and save
            # refuses the same way, file untouched.
            self.assertEqual(stale.state["seq"], 1)
            edited = L.Ledger.load(path)
            with open(path, "a") as fh:
                fh.write("\n")
            with self.assertRaises(L.LedgerError):
                edited.save(path)
            deleted = L.Ledger.load(path)
            os.unlink(path)
            with self.assertRaises(L.LedgerError):
                deleted.save(path)
            self.assertFalse(os.path.exists(path))
            # Missing at load, created meanwhile: also stale.
            fresh = L.Ledger.load(path)
            L.Ledger().save(path)
            with self.assertRaises(L.LedgerError):
                fresh.save(path)
            # A corrupt generation refuses instead of riding
            # forward unaudited.
            corrupt = L.Ledger.load(path)
            corrupt.state["seq"] = "two"
            with self.assertRaises(L.LedgerError):
                corrupt.save(path)

    def test_save_tmp_is_exclusive_and_operator_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            victim = os.path.join(tmp, "victim.txt")
            with open(victim, "w") as fh:
                fh.write("IMPORTANT")
            os.symlink(victim, f"{path}.tmp.{os.getpid()}")
            L.Ledger().save(path)
            with open(victim) as fh:
                self.assertEqual(fh.read(), "IMPORTANT")
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            leftovers = [name for name in os.listdir(tmp)
                         if ".tmp." in name
                         and not os.path.islink(
                             os.path.join(tmp, name))]
            self.assertEqual(leftovers, [])

    def test_ledger_option_prefix_locks_the_named_file(self):
        # main() parses before locking, so the lock is taken
        # on exactly the path argparse resolved -- every
        # prefix spelling included. Until 2026-12-14 a
        # hand-rolled peek mirrored argparse here and could
        # diverge from it; the parser is now the only
        # resolver, so pin its answers.
        path = os.path.join("some", "ledger.json")
        for argv in (["--ledger", path, "fund", "1"],
                     ["--ledger=" + path, "fund", "1"],
                     ["--led", path, "fund", "1"],
                     ["--l=" + path, "fund", "1"],
                     ["--now", str(NOW), "--led", path,
                      "fund", "1"]):
            self.assertEqual(
                L._build_parser().parse_args(argv).ledger, path,
                msg=str(argv))
        # After the subcommand it is not this option: the
        # stray --led is a parse error, never a silent
        # booking against the default ledger.
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                L._build_parser().parse_args(
                    ["fund", "1", "--led", path])


class TestStateFileBoundsGate(unittest.TestCase):
    """The state file refuses bounded, regular and clean.

    Until 2026-12-14 load() buffered the state whole before
    any gate ran, a directory at the state path escaped as an
    IsADirectoryError traceback, a FIFO blocked the open
    forever, and save() happily wrote a state far past any
    size the next command should buffer (all reproduced).
    """

    def test_oversized_state_refuses_to_load_and_to_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            with open(path, "wb") as fh:
                fh.write(b" " * (L.MAX_LEDGER_STATE_BYTES + 1))
            with self.assertRaises(L.LedgerError):
                L.Ledger.load(path)
            # save() never writes books load() would refuse:
            # the previous file and the generation survive.
            os.unlink(path)
            led = L.Ledger()
            led.save(path)
            with open(path, "rb") as fh:
                before = fh.read()
            seq = led.state["seq"]
            led.state["log"] = ["x" * (L.MAX_LEDGER_STATE_BYTES + 1)]
            with self.assertRaises(L.LedgerError):
                led.save(path)
            self.assertEqual(led.state["seq"], seq)
            with open(path, "rb") as fh:
                self.assertEqual(fh.read(), before)

    def test_non_regular_state_path_refuses_without_hanging(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(L.LedgerError):
                L.Ledger.load(tmp)  # a directory, not a traceback
            fifo = os.path.join(tmp, "state.json")
            os.mkfifo(fifo)
            with self.assertRaises(L.LedgerError):
                L.Ledger.load(fifo)

    def test_stale_check_streams_and_refuses_over_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            L.Ledger().save(path)
            led = L.Ledger.load(path)
            with open(path, "wb") as fh:
                fh.write(b" " * (L.MAX_LEDGER_STATE_BYTES + 1))
            with self.assertRaises(L.LedgerError):
                led.save(path)
            self.assertEqual(
                os.path.getsize(path),
                L.MAX_LEDGER_STATE_BYTES + 1)


class TestOperatorFileRegularGate(unittest.TestCase):
    """Every operator file refuses bounded, regular and clean.

    The state-file gate covered the books, but the remaining
    opens still trusted the path: a FIFO at a CLI argument
    path blocked the plain open() forever (while holding the
    ledger lock), and the lock file itself followed a
    pre-planted symlink -- point it at the state file and
    save()'s atomic replace swaps the inode under the held
    flock, so a second command locks the new inode and both
    run at once (all reproduced 2026-12-14).
    """

    def test_cli_argument_fifo_and_device_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            fifo = os.path.join(tmp, "sig.hex")
            os.mkfifo(fifo)
            with self.assertRaises(L.LedgerError):
                L._read_hex_cli_file(fifo, "signature", 100)
            with self.assertRaises(L.LedgerError):
                L._load_json_arg(fifo)
            with self.assertRaises(L.LedgerError):
                L._read_bounded_cli_file("/dev/null", "x", 100)
            # A regular argument file still reads.
            path = os.path.join(tmp, "ok.hex")
            with open(path, "w") as fh:
                fh.write("ab" * 32 + "\n")
            self.assertEqual(
                L._read_hex_cli_file(path, "signature", 100),
                "ab" * 32)

    def test_lock_symlink_and_fifo_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "state.json")
            with open(state, "w") as fh:
                fh.write("{}")
            os.symlink(state, state + ".lock")
            with self.assertRaises(L.LedgerError):
                with L._ledger_file_lock(state):
                    pass
            os.unlink(state + ".lock")
            os.mkfifo(state + ".lock")
            with self.assertRaises(L.LedgerError):
                with L._ledger_file_lock(state):
                    pass
            os.unlink(state + ".lock")
            with L._ledger_file_lock(state):
                self.assertEqual(
                    os.stat(state + ".lock").st_mode & 0o777,
                    0o600)


class TestStatePathSymlinkGate(unittest.TestCase):
    """The books live at the path named, never through a link.

    load() read a symlinked state path's target while
    save()'s atomic replace swapped the link itself for a
    regular file, leaving the target stale: two divergent,
    individually valid ledgers, a booking made through one
    invisible in the other (reproduced 2026-12-14: fund 700
    via the link, 500 via the target). A dangling link
    loaded as a fresh ledger and was replaced the same way.
    """

    def test_load_symlink_and_dangling_link_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = os.path.join(tmp, "real.json")
            led = L.Ledger()
            led.state["insurance_fund_cents"] = 500
            led.save(real)
            with open(real, "rb") as fh:
                before = fh.read()
            link = os.path.join(tmp, "link.json")
            os.symlink(real, link)
            with self.assertRaises(L.LedgerError):
                L.Ledger.load(link)
            dangling = os.path.join(tmp, "dangling.json")
            os.symlink(os.path.join(tmp, "absent.json"), dangling)
            with self.assertRaises(L.LedgerError):
                L.Ledger.load(dangling)
            with open(real, "rb") as fh:
                self.assertEqual(fh.read(), before)
            self.assertTrue(os.path.islink(link))
            # The real path still loads its books.
            self.assertEqual(
                L.Ledger.load(real).state["insurance_fund_cents"],
                500)

    def test_save_to_symlink_refuses_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = os.path.join(tmp, "real.json")
            led = L.Ledger()
            led.state["insurance_fund_cents"] = 500
            led.save(real)
            link = os.path.join(tmp, "link.json")
            os.symlink(real, link)
            # Fresh ledger, never loaded from the link.
            fresh = L.Ledger()
            fresh.state["insurance_fund_cents"] = 700
            with self.assertRaises(L.LedgerError):
                fresh.save(link)
            self.assertEqual(fresh.state["seq"], 0)
            # Ledger loaded from the real path, saved via link.
            loaded = L.Ledger.load(real)
            loaded.state["insurance_fund_cents"] = 700
            seq = loaded.state["seq"]
            with self.assertRaises(L.LedgerError):
                loaded.save(link)
            self.assertEqual(loaded.state["seq"], seq)
            self.assertTrue(os.path.islink(link))
            self.assertEqual(
                L.Ledger.load(real).state["insurance_fund_cents"],
                500)

    def test_cli_refuses_symlinked_ledger_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = os.path.join(tmp, "real.json")
            L.Ledger().save(real)
            link = os.path.join(tmp, "link.json")
            os.symlink(real, link)
            self.assertEqual(
                L.main(["--ledger", link, "status"]), 1)
            self.assertTrue(os.path.islink(link))
            self.assertEqual(
                L.main(["--ledger", real, "status"]), 0)


class TestStateHardLinkGate(unittest.TestCase):
    """The books have exactly one name.

    A hard link is the symlink divergence without the link
    to see: two names share one inode until save()'s atomic
    replace gives the saved name a fresh inode and strands
    the other name on the old books -- two divergent,
    individually valid ledgers (reproduced 2026-12-14:
    fund 700 via one name, 500 via the other, both loading
    clean). Load and save refuse a multiply-named state.
    """

    def test_load_hard_linked_state_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = os.path.join(tmp, "real.json")
            led = L.Ledger()
            led.state["insurance_fund_cents"] = 500
            led.save(real)
            alias = os.path.join(tmp, "alias.json")
            os.link(real, alias)
            with self.assertRaises(L.LedgerError):
                L.Ledger.load(real)
            with self.assertRaises(L.LedgerError):
                L.Ledger.load(alias)
            # Removing the extra name restores the books.
            os.unlink(alias)
            self.assertEqual(
                L.Ledger.load(real).state["insurance_fund_cents"],
                500)

    def test_save_hard_linked_state_refuses_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = os.path.join(tmp, "real.json")
            led = L.Ledger()
            led.state["insurance_fund_cents"] = 500
            led.save(real)
            with open(real, "rb") as fh:
                before = fh.read()
            alias = os.path.join(tmp, "alias.json")
            os.link(real, alias)
            # Fresh ledger, never loaded from either name.
            fresh = L.Ledger()
            fresh.state["insurance_fund_cents"] = 700
            with self.assertRaises(L.LedgerError):
                fresh.save(real)
            self.assertEqual(fresh.state["seq"], 0)
            # Link created between load and save: same inode,
            # same bytes, so the stale-hash check alone passes.
            os.unlink(alias)
            loaded = L.Ledger.load(real)
            loaded.state["insurance_fund_cents"] = 700
            seq = loaded.state["seq"]
            os.link(real, alias)
            with self.assertRaises(L.LedgerError):
                loaded.save(real)
            self.assertEqual(loaded.state["seq"], seq)
            with open(real, "rb") as fh:
                self.assertEqual(fh.read(), before)
            self.assertEqual(
                os.stat(real).st_ino, os.stat(alias).st_ino)

    def test_cli_refuses_hard_linked_ledger_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = os.path.join(tmp, "real.json")
            L.Ledger().save(real)
            alias = os.path.join(tmp, "alias.json")
            os.link(real, alias)
            self.assertEqual(
                L.main(["--ledger", real, "status"]), 1)
            os.unlink(alias)
            self.assertEqual(
                L.main(["--ledger", real, "status"]), 0)


class TestStateSaveTargetGate(unittest.TestCase):
    """Save replaces a regular file or nothing.

    Load refused a FIFO/directory at the state path, but a
    ledger never loaded from that path reached save()'s
    atomic replace directly: a FIFO was silently destroyed
    (another process's pipe became the books), a directory
    escaped as an IsADirectoryError traceback, and a missing
    parent directory as a FileNotFoundError traceback (all
    reproduced 2026-12-14). Save now refuses by name, the
    existing object and the generation untouched.
    """

    def test_save_onto_fifo_refuses_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            fifo = os.path.join(tmp, "state.json")
            os.mkfifo(fifo)
            led = L.Ledger()
            led.state["insurance_fund_cents"] = 700
            with self.assertRaises(L.LedgerError):
                led.save(fifo)
            self.assertEqual(led.state["seq"], 0)
            self.assertFalse(os.path.isfile(fifo))

    def test_save_onto_directory_refuses_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "state.json")
            os.mkdir(target)
            led = L.Ledger()
            with self.assertRaises(L.LedgerError):
                led.save(target)
            self.assertEqual(led.state["seq"], 0)
            self.assertTrue(os.path.isdir(target))
            self.assertEqual(os.listdir(target), [])

    def test_save_into_missing_parent_refuses_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "absent", "state.json")
            led = L.Ledger()
            with self.assertRaises(L.LedgerError):
                led.save(target)
            self.assertEqual(led.state["seq"], 0)
            self.assertFalse(os.path.exists(
                os.path.join(tmp, "absent")))


class TestStateSaveDurabilityReportGate(unittest.TestCase):
    """A save that landed never reports as not saved.

    The directory fsync after the atomic replace escaped as
    a raw OSError traceback (reproduced 2026-12-14 with a
    failing directory fsync: fund 500 on disk at generation
    1, the command reporting a crash), so re-running the
    apparently-failed command booked it twice. Save now
    records the landed hash before the directory fsync and
    reports that failure as saved-but-unconfirmed, telling
    the operator not to re-run.
    """

    def _fail_directory_fsync(self):
        from unittest import mock
        real_fsync = os.fsync
        calls = []

        def flaky(fd):
            calls.append(fd)
            if len(calls) >= 2:  # tmp file first, directory next
                raise OSError(5, "Input/output error")
            return real_fsync(fd)

        return mock.patch.object(os, "fsync", flaky)

    def test_directory_fsync_failure_reports_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            led = L.Ledger()
            led.state["insurance_fund_cents"] = 500
            with self._fail_directory_fsync():
                with self.assertRaises(L.LedgerError) as ctx:
                    led.save(path)
            self.assertIn("was saved", str(ctx.exception))
            self.assertIn("do not re-run", str(ctx.exception))
            # The books on disk are the new ones, generation
            # bumped in memory to match -- no rollback lie.
            reloaded = L.Ledger.load(path)
            self.assertEqual(
                reloaded.state["insurance_fund_cents"], 500)
            self.assertEqual(reloaded.state["seq"], 1)
            self.assertEqual(led.state["seq"], 1)
            # The landed hash was recorded, so this same
            # ledger can save again instead of refusing stale.
            led.save(path)
            self.assertEqual(L.Ledger.load(path).state["seq"], 2)

    def test_directory_open_failure_reports_saved(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            led = L.Ledger()
            led.state["insurance_fund_cents"] = 500
            real_open = os.open

            def no_dir_open(target, flags, *args):
                if target == tmp:
                    raise OSError(5, "Input/output error")
                return real_open(target, flags, *args)

            with mock.patch.object(os, "open", no_dir_open):
                with self.assertRaises(L.LedgerError) as ctx:
                    led.save(path)
            self.assertIn("was saved", str(ctx.exception))
            self.assertEqual(
                L.Ledger.load(path).state["insurance_fund_cents"],
                500)

    def test_cli_fund_reports_saved_not_crash(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            err = io.StringIO()
            with self._fail_directory_fsync():
                with contextlib.redirect_stderr(err):
                    rc = L.main(
                        ["--ledger", path, "fund", "500"])
            self.assertEqual(rc, 1)
            self.assertIn("was saved", err.getvalue())
            self.assertIn("do not re-run", err.getvalue())
            # Booked exactly once despite the failure report.
            self.assertEqual(
                L.Ledger.load(path).state["insurance_fund_cents"],
                500)


class TestLandedBroadcastReportGate(unittest.TestCase):
    """A broadcast that landed never reports as a plain refusal.

    The POST is the one CLI side effect a later failure cannot
    take back, yet until 2026-12-14 a save failure after an
    accepted lock broadcast reported a plain "refused: cannot
    save ..." with no txid and nothing recorded (reproduced),
    so an operator could sign and broadcast a second, different
    spend believing the first never left. The CLI now names the
    landed txid and the chain command that books it; a
    saved-but-durability-unconfirmed save still reports saved,
    because there the record IS on disk.
    """

    HP_PUBKEY = TestVaultAddressBinding.HP_PUBKEY

    def _run_lock_broadcast(self, tmp, fail):
        import contextlib
        import io
        from unittest import mock
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            GENERATOR_PUBKEY,
                            hp_pubkey_hex=self.HP_PUBKEY)
        record_refund_for(led, vault)
        evidence = {"txid": TXID, "vout_index": 1,
                    "vault_address": vault["vault_address"],
                    "locked_sats": vault["required_lock_sats"],
                    "required_sats": vault["required_lock_sats"],
                    "rbf_signaling": False, "broadcast": False}
        path = os.path.join(tmp, "ledger.json")
        led.save(path)
        raw = os.path.join(tmp, "tx.hex")
        with open(raw, "w") as fh:
            fh.write("00")
        posts = []

        def fake_broadcast(*a, **k):
            posts.append(True)
            if fail == "unknown":
                raise L._signet.SignetBroadcastUnknownError(
                    "Signet broadcast failed (timed out); "
                    f"outcome unknown — check txid {TXID} "
                    "before retrying", TXID)
            return dict(evidence, broadcast=True)

        patches = [
            mock.patch.object(L._signet, "validate_raw_lock_tx",
                              lambda *a, **k: dict(evidence)),
            mock.patch.object(L._signet, "broadcast_lock_tx",
                              fake_broadcast),
        ]
        if fail == "save":
            patches.append(mock.patch.object(
                L.Ledger, "save",
                side_effect=L.LedgerError(
                    "cannot save ledger state: No space left")))
        elif fail == "record":
            patches.append(mock.patch.object(
                L.Ledger, "record_lock_broadcast",
                side_effect=L.LedgerError("record refused")))
        elif fail == "durability":
            patches.append(
                TestStateSaveDurabilityReportGate()
                ._fail_directory_fsync())
        err = io.StringIO()
        for patch in patches:
            patch.start()
        try:
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(err):
                rc = L.main(["--ledger", path, "--now", str(NOW),
                             "lock-broadcast", vault["vault_id"],
                             vault["vault_address"], raw])
        finally:
            for patch in patches:
                patch.stop()
        loaded = L.Ledger.load(path).state["vaults"][
            vault["vault_id"]]
        return (rc, len(posts), err.getvalue(),
                loaded.get("lock_broadcast"),
                loaded.get("broadcast_attempt"))

    def test_save_failure_before_post_sends_nothing(self):
        # Write-ahead: if the attempt cannot be saved, the
        # POST never happens -- there is no landed-but-
        # unrecorded window left to report.
        with tempfile.TemporaryDirectory() as tmp:
            rc, posts, err, booked, attempt = \
                self._run_lock_broadcast(tmp, "save")
        self.assertEqual(rc, 1)
        self.assertEqual(posts, 0)
        self.assertIn("broadcast not sent", err)
        self.assertIn(TXID, err)
        self.assertIsNone(booked)
        self.assertIsNone(attempt)

    def test_record_failure_after_post_names_landed_txid(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc, posts, err, booked, attempt = \
                self._run_lock_broadcast(tmp, "record")
        self.assertEqual(rc, 1)
        self.assertEqual(posts, 1)
        self.assertIn("broadcast landed", err)
        self.assertIn(TXID, err)
        self.assertIsNone(booked)
        # The write-ahead attempt survives on disk.
        self.assertEqual(attempt["kind"], "lock")
        self.assertEqual(attempt["txid"], TXID)

    def test_durability_failure_stops_before_post(self):
        # The attempt save landed but its rename durability is
        # unconfirmed: not durable enough to POST against, so
        # nothing is sent and the same command can be re-run.
        with tempfile.TemporaryDirectory() as tmp:
            rc, posts, err, booked, attempt = \
                self._run_lock_broadcast(tmp, "durability")
        self.assertEqual(rc, 1)
        self.assertEqual(posts, 0)
        self.assertIn("broadcast not sent", err)
        self.assertIsNone(booked)
        self.assertEqual(attempt["txid"], TXID)

    def test_unknown_post_failure_never_reports_as_refusal(self):
        # A POST that times out may have been accepted; until
        # 2026-12-14 it reported as a plain "refused: ...
        # outcome unknown" with no chain command and no
        # do-not-sign warning (reproduced).
        with tempfile.TemporaryDirectory() as tmp:
            rc, posts, err, booked, attempt = \
                self._run_lock_broadcast(tmp, "unknown")
        self.assertEqual(rc, 1)
        self.assertEqual(posts, 1)
        self.assertIn("broadcast outcome unknown", err)
        self.assertIn(TXID, err)
        self.assertIn("lock-chain", err)
        self.assertIn("do not sign", err)
        self.assertNotIn("refused:", err)
        self.assertIsNone(booked)
        self.assertEqual(attempt["kind"], "lock")
        self.assertEqual(attempt["txid"], TXID)


class TestBroadcastAttemptWriteAhead(unittest.TestCase):
    """The attempted txid is in the books before the POST.

    Until 2026-12-14 an unknown-outcome POST named its txid
    only on stderr; losing that message (or the process,
    killed mid-POST) left the books silent about a spend that
    may already have moved the sats, and a different signed
    spend passed the pre-POST gate. The CLI now records and
    saves the attempt first; while it is unresolved a
    different broadcast or booking refuses, and recording or
    chain-confirming the same txid resolves it.
    """

    HP_PUBKEY = TestVaultAddressBinding.HP_PUBKEY
    OTHER_TXID = "cd" * 32

    def _vault_with_attempt(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            GENERATOR_PUBKEY,
                            hp_pubkey_hex=self.HP_PUBKEY)
        record_refund_for(led, vault)
        led.record_broadcast_attempt(
            vault["vault_id"], "lock", TXID, NOW)
        return led, vault

    def _lock_evidence(self, vault, txid):
        return {"txid": txid, "vout_index": 1,
                "vault_address": vault["vault_address"],
                "locked_sats": vault["required_lock_sats"],
                "required_sats": vault["required_lock_sats"],
                "rbf_signaling": False, "broadcast": True}

    def test_attempt_pins_vault_until_resolved(self):
        led, vault = self._vault_with_attempt()
        self.assertEqual(
            led.status()["broadcast_attempt_unresolved_vaults"],
            [vault["vault_id"]])
        self.assertEqual(
            led.status()["broadcast_attempt_mismatch_vaults"], [])
        # Idempotent for the same tx (the safe retry).
        led.record_broadcast_attempt(
            vault["vault_id"], "lock", TXID, NOW)
        # A different lock, and a different kind, both refuse.
        with self.assertRaises(L.LedgerError):
            led.record_broadcast_attempt(
                vault["vault_id"], "lock", self.OTHER_TXID, NOW)
        with self.assertRaises(L.LedgerError):
            led._require_lock_broadcastable(
                vault, self._lock_evidence(vault, self.OTHER_TXID))
        with self.assertRaises(L.LedgerError):
            led.lock(vault["vault_id"], self.OTHER_TXID,
                     vault["required_lock_sats"], 1, NOW)
        # Recording the same broadcast resolves the attempt.
        led.record_lock_broadcast(
            vault["vault_id"],
            self._lock_evidence(vault, TXID), NOW)
        self.assertNotIn("broadcast_attempt", vault)
        self.assertEqual(
            led.status()["broadcast_attempt_unresolved_vaults"],
            [])
        self.assertEqual(
            led.status()["broadcast_attempt_mismatch_vaults"], [])

    def test_deleted_attempt_flags_and_refuses(self):
        led, vault = self._vault_with_attempt()
        del vault["broadcast_attempt"]
        self.assertEqual(
            led.status()["broadcast_attempt_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(L.LedgerError):
            led._require_lock_broadcastable(
                vault, self._lock_evidence(vault, TXID))


class TestImmatureRefundBroadcastGate(unittest.TestCase):
    """An immature refund refuses before the write-ahead attempt.

    Maturity is decidable locally, but until 2026-12-14 the
    only gate sat inside ``broadcast_refund_tx`` -- after the
    CLI had recorded and saved the broadcast attempt -- so an
    immature ``refund-broadcast`` reported a plain "wait for
    maturity" refusal while leaving an unresolved attempt on
    disk (reproduced), pinning the vault and blocking mint
    over a POST that provably never happened.
    """

    HP_PUBKEY = TestVaultAddressBinding.HP_PUBKEY
    BOUND = TestVaultAddressBinding.BOUND

    def _run_refund_broadcast(self, tmp, now):
        import contextlib
        import io
        from unittest import mock
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            GENERATOR_PUBKEY,
                            hp_pubkey_hex=self.HP_PUBKEY)
        record_refund_for(led, vault)
        led.lock_verified(
            vault["vault_id"],
            {"txid": TXID,
             "locked_sats": vault["required_lock_sats"],
             "confirmations": 3, "block_hash": "00" * 32, "vault_address": self.BOUND,
             "vout_index": 1}, NOW)
        evidence = dict(vault["refund_evidence"])
        path = os.path.join(tmp, "ledger.json")
        led.save(path)
        raw = os.path.join(tmp, "tx.hex")
        with open(raw, "w") as fh:
            fh.write("00")
        posts = []

        def fake_broadcast(*a, **k):
            posts.append(True)
            return dict(evidence, broadcast=True)

        err = io.StringIO()
        with mock.patch.object(
                L._signet, "validate_raw_refund_tx",
                lambda *a, **k: dict(evidence)), \
                mock.patch.object(
                    L._signet, "broadcast_refund_tx",
                    fake_broadcast), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            rc = L.main(["--ledger", path, "--now", str(now),
                         "refund-broadcast", vault["vault_id"],
                         OWNER_PAYOUT, raw])
        loaded = L.Ledger.load(path)
        return (rc, len(posts), err.getvalue(),
                loaded.state["vaults"][vault["vault_id"]],
                loaded.status())

    def test_immature_refund_records_no_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc, posts, err, vault, status = \
                self._run_refund_broadcast(tmp, NOW)
        self.assertEqual(rc, 1)
        self.assertEqual(posts, 0)
        self.assertIn("has not matured", err)
        self.assertNotIn("broadcast_attempt", vault)
        self.assertNotIn("refund_broadcast", vault)
        self.assertEqual(
            status["broadcast_attempt_unresolved_vaults"], [])

    def test_mature_refund_still_broadcasts(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc, posts, err, vault, status = \
                self._run_refund_broadcast(
                    tmp, NOW + 7 * 86_400)
        self.assertEqual(rc, 0, err)
        self.assertEqual(posts, 1)
        self.assertIn("refund_broadcast", vault)
        self.assertNotIn("broadcast_attempt", vault)
        self.assertEqual(
            status["broadcast_attempt_unresolved_vaults"], [])


class TestDryRunRecordsNothingGate(unittest.TestCase):
    """A broadcast dry-run leaves the books byte-identical.

    The runbook promises ``--dry-run`` "sends and records
    nothing", but until 2026-12-14 the CLI still ran its
    unconditional final save after a dry-run, so every
    rehearsal rewrote the state file and bumped the ``seq``
    generation (reproduced) -- a validation the operator is
    told is side-effect-free mutated the WP5 evidence books,
    and a save failure could turn a passed validation into
    a refusal. A dry-run now skips the save entirely; the
    real broadcast still records and saves.
    """

    HP_PUBKEY = TestVaultAddressBinding.HP_PUBKEY
    BOUND = TestVaultAddressBinding.BOUND

    def _proposed_with_refund(self, tmp):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            GENERATOR_PUBKEY,
                            hp_pubkey_hex=self.HP_PUBKEY)
        record_refund_for(led, vault)
        path = os.path.join(tmp, "ledger.json")
        led.save(path)
        raw = os.path.join(tmp, "tx.hex")
        with open(raw, "w") as fh:
            fh.write("00")
        with open(path, "rb") as fh:
            before = fh.read()
        return led, vault, path, raw, before

    def test_lock_dry_run_leaves_books_untouched(self):
        import contextlib
        import io
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            led, vault, path, raw, before = \
                self._proposed_with_refund(tmp)
            checked = {
                "txid": TXID,
                "required_sats": vault["required_lock_sats"],
                "locked_sats": vault["required_lock_sats"],
                "vault_address": self.BOUND, "vout_index": 1,
                "broadcast": False}
            posts = []
            err = io.StringIO()
            with mock.patch.object(
                    L._signet, "validate_raw_lock_tx",
                    lambda *a, **k: dict(checked)), \
                    mock.patch.object(
                        L._signet, "broadcast_lock_tx",
                        lambda *a, **k: posts.append(True)), \
                    contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(err):
                rc = L.main(["--ledger", path, "--now", str(NOW),
                             "lock-broadcast", vault["vault_id"],
                             self.BOUND, raw, "--dry-run"])
            with open(path, "rb") as fh:
                after = fh.read()
        self.assertEqual(rc, 0, err.getvalue())
        self.assertEqual(posts, [])
        self.assertEqual(after, before)

    def test_refund_dry_run_leaves_books_untouched(self):
        import contextlib
        import io
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            led, vault, path, raw, before = \
                self._proposed_with_refund(tmp)
            led.lock_verified(
                vault["vault_id"],
                {"txid": TXID,
                 "locked_sats": vault["required_lock_sats"],
                 "confirmations": 3, "block_hash": "00" * 32, "vault_address": self.BOUND,
                 "vout_index": 1}, NOW)
            led.save(path)
            with open(path, "rb") as fh:
                before = fh.read()
            evidence = dict(vault["refund_evidence"])
            posts = []
            err = io.StringIO()
            with mock.patch.object(
                    L._signet, "validate_raw_refund_tx",
                    lambda *a, **k: dict(evidence)), \
                    mock.patch.object(
                        L._signet, "broadcast_refund_tx",
                        lambda *a, **k: posts.append(True)), \
                    contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(err):
                rc = L.main(
                    ["--ledger", path, "--now",
                     str(NOW + 7 * 86_400), "refund-broadcast",
                     vault["vault_id"], OWNER_PAYOUT, raw,
                     "--dry-run"])
            with open(path, "rb") as fh:
                after = fh.read()
        self.assertEqual(rc, 0, err.getvalue())
        self.assertEqual(posts, [])
        self.assertEqual(after, before)

    def test_status_is_read_only(self):
        # status is a pure read, but the CLI's unconditional
        # final save rewrote the state file and bumped the
        # seq generation on every look (reproduced
        # 2026-12-14: fund -> seq 1, one status -> seq 2,
        # bytes changed) -- mutating the WP5 evidence books
        # it was only auditing.
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    L.main(["--ledger", path, "fund", "500"]), 0)
            with open(path, "rb") as fh:
                before = fh.read()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = L.main(["--ledger", path, "status"])
            with open(path, "rb") as fh:
                after = fh.read()
        self.assertEqual(rc, 0)
        self.assertIn('"insurance_fund_cents": 500',
                      out.getvalue())
        self.assertEqual(after, before)

    def test_status_missing_ledger_refuses_and_creates_nothing(self):
        # A mistyped --ledger path loaded as a fresh empty
        # ledger, reported healthy empty books, and the final
        # save created that file -- the typo then looked like
        # a real, empty ledger (reproduced 2026-12-14). Only
        # a writing command may start the books.
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "typo.json")
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(err):
                rc = L.main(["--ledger", path, "status"])
            created = os.listdir(tmp)
            # A writing command still starts fresh books there.
            with contextlib.redirect_stdout(io.StringIO()):
                fund_rc = L.main(["--ledger", path, "fund", "500"])
        self.assertEqual(rc, 1)
        self.assertIn("does not exist", err.getvalue())
        # Nothing at all -- not even the <ledger>.lock file
        # the lock-first main() used to create beside the
        # typo before the refusal (reproduced 2026-12-14).
        self.assertEqual(created, [])
        self.assertEqual(fund_rc, 0)

    def test_invalid_invocation_creates_no_lock_file(self):
        # main() took the ledger lock before argparse ran,
        # so a bogus command or a bad integer created
        # <ledger>.lock beside books that do not exist
        # (reproduced 2026-12-14). Parsing is side-effect
        # free and now runs first; the --led prefix spelling
        # argparse accepts still books against that path.
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            for argv in (["--ledger", path, "bogus"],
                         ["--ledger", path, "fund", "notanint"]):
                with contextlib.redirect_stdout(io.StringIO()), \
                        contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as ctx:
                        L.main(argv)
                self.assertEqual(ctx.exception.code, 2)
            self.assertEqual(os.listdir(tmp), [])
            with contextlib.redirect_stdout(io.StringIO()):
                rc = L.main(["--led", path, "fund", "500"])
            self.assertEqual(rc, 0)
            self.assertTrue(os.path.exists(path))

    def test_repeated_value_option_refuses_and_creates_nothing(self):
        # argparse keeps the last occurrence silently:
        # ``--ledger intended --ledger typo fund 500`` booked
        # into the typo books (reproduced 2026-12-14), and a
        # composed command line could likewise override
        # --now or raise --max-onchain-fee-sats past the cap
        # the operator believed was set. Every value option
        # now refuses a second occurrence, in every spelling
        # argparse accepts (prefix, --opt=value), before the
        # lock: nothing is created.
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            a = os.path.join(tmp, "intended.json")
            b = os.path.join(tmp, "typo.json")
            for argv in (
                    ["--ledger", a, "--ledger", b, "fund", "500"],
                    ["--led", a, f"--ledger={b}", "fund", "500"],
                    ["--ledger", a, "--now", "1700000000",
                     "--now", "1700000001", "fund", "500"],
                    ["--ledger", a, "release-broadcast", "00" * 32,
                     "tb1qexample", "raw.hex",
                     "--max-onchain-fee-sats", "1110",
                     "--max-onchain-fee-sats", "999999"],
                    ["--ledger", a, "lock-chain", "00" * 32,
                     "00" * 32, "tb1qexample",
                     "--tx-json", "a.json", "--tx-json", "b.json",
                     "--tip-height", "1"]):
                err = io.StringIO()
                with contextlib.redirect_stdout(io.StringIO()), \
                        contextlib.redirect_stderr(err):
                    with self.assertRaises(SystemExit) as ctx:
                        L.main(argv)
                self.assertEqual(ctx.exception.code, 2, argv)
                self.assertIn("more than once", err.getvalue(),
                              argv)
            self.assertEqual(os.listdir(tmp), [])

    def test_default_ledger_path_ignores_working_directory(self):
        # The default was the relative
        # ``prototype/ledger-state.json``: the same command
        # opened different books from different directories
        # (reproduced 2026-12-14: fund 500 from one directory
        # holding a prototype/ folder was invisible to status
        # from another, and a writing command there would
        # have started a second, divergent ledger). The
        # unnamed default is anchored beside ledger.py; an
        # explicit --ledger path stays as named.
        import contextlib
        import io
        anchored = os.path.join(
            os.path.dirname(os.path.realpath(L.__file__)),
            "ledger-state.json")
        self.assertEqual(L.DEFAULT_LEDGER_PATH, anchored)
        self.assertEqual(
            L._build_parser().parse_args(["status"]).ledger,
            anchored)
        with tempfile.TemporaryDirectory() as tmp:
            books = os.path.join(tmp, "books.json")
            dirs = []
            for name in ("a", "b"):
                path = os.path.join(tmp, name)
                os.makedirs(os.path.join(path, "prototype"))
                dirs.append(path)
            old_cwd = os.getcwd()
            old_default = L.DEFAULT_LEDGER_PATH
            L.DEFAULT_LEDGER_PATH = books
            try:
                os.chdir(dirs[0])
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(L.main(["fund", "500"]), 0)
                os.chdir(dirs[1])
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rc = L.main(["status"])
            finally:
                os.chdir(old_cwd)
                L.DEFAULT_LEDGER_PATH = old_default
            self.assertEqual(rc, 0)
            self.assertIn('"insurance_fund_cents": 500',
                          out.getvalue())
            # Neither cwd grew its own prototype/ books.
            for path in dirs:
                self.assertEqual(
                    os.listdir(os.path.join(path, "prototype")),
                    [])

    def test_dry_run_missing_ledger_creates_nothing(self):
        # The broadcast dry-run promise is "sends and records
        # nothing"; against a mistyped --ledger path it
        # still created the lock file before refusing on
        # the unknown vault (reproduced 2026-12-14). A
        # rehearsal reads existing books only, like status.
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "typo.json")
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(err):
                rc = L.main(
                    ["--ledger", path, "lock-broadcast",
                     "ab" * 32, OWNER_PAYOUT,
                     os.path.join(tmp, "raw.hex"), "--dry-run"])
            created = os.listdir(tmp)
        self.assertEqual(rc, 1)
        self.assertIn("does not exist", err.getvalue())
        self.assertEqual(created, [])


class TestLedgerClockGate(unittest.TestCase):
    """A refused --now creates nothing and books nothing.

    Until 2026-12-14 the ledger judged ``--now`` only inside
    each dispatch branch (``>= 0``, no ceiling): a negative
    clock still created ``<ledger>.lock`` before refusing
    (reproduced), a chain command fetched live evidence
    before refusing it, and a huge clock was booked verbatim
    into the transition log (reproduced:
    ``--now 999999999999999999 fund`` booked an
    unrepresentable ``at_unix``). The clock is now judged
    first, before the lock file and before any network call,
    mirroring oracle_fetch's gate.
    """

    def _run(self, argv):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            rc = L.main(argv)
        return rc, err.getvalue()

    def test_negative_now_creates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "books.json")
            rc, err = self._run(
                ["--ledger", path, "--now", "-1", "fund", "100"])
            created = os.listdir(tmp)
        self.assertEqual(rc, 1)
        self.assertIn("outside 0..", err)
        self.assertEqual(created, [])

    def test_huge_now_books_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "books.json")
            rc, err = self._run(
                ["--ledger", path, "--now",
                 str(L.MAX_NOW_UNIX + 1), "fund", "100"])
            created = os.listdir(tmp)
        self.assertEqual(rc, 1)
        self.assertIn("outside 0..", err)
        self.assertEqual(created, [])

    def test_max_now_still_books(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "books.json")
            rc, err = self._run(
                ["--ledger", path, "--now",
                 str(L.MAX_NOW_UNIX), "fund", "100"])
            self.assertTrue(os.path.exists(path))
        self.assertEqual(rc, 0, err)


class TestChainCliArgsGate(unittest.TestCase):
    """Refused chain-evidence arguments create nothing.

    Until 2026-12-14 --tx-json/--tip-height pairing and the
    --max-onchain-fee-sats range were judged only deep in
    dispatch, after the ledger lock and the books load (and,
    with a real vault, after a live chain fetch); worse,
    --tip-height without --tx-json was silently ignored while
    the command fetched the live tip the operator believed
    they had pinned offline (reproduced). They are now judged
    before the lock, like --now.
    """

    def _run(self, argv):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            rc = L.main(argv)
        return rc, err.getvalue()

    def _refused_creates_nothing(self, tail, needle):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "books.json")
            rc, err = self._run(["--ledger", path] + tail)
            created = os.listdir(tmp)
        self.assertEqual(rc, 1)
        self.assertIn(needle, err)
        self.assertEqual(created, [])

    def test_tip_height_without_tx_json_refused(self):
        self._refused_creates_nothing(
            ["lock-chain", "v1", TXID, "tb1qxyz",
             "--tip-height", "123"],
            "--tip-height needs --tx-json")

    def test_tx_json_without_tip_height_refused(self):
        self._refused_creates_nothing(
            ["lock-chain", "v1", TXID, "tb1qxyz",
             "--tx-json", "{}"],
            "--tx-json needs --tip-height")

    def test_huge_tip_height_refused(self):
        self._refused_creates_nothing(
            ["lock-chain", "v1", TXID, "tb1qxyz",
             "--tx-json", "{}", "--tip-height",
             str(L._signet.MAX_TIP_HEIGHT + 1)],
            "--tip-height")

    def test_negative_fee_cap_refused(self):
        self._refused_creates_nothing(
            ["release-chain", "v1", TXID, "tb1qxyz",
             "--max-onchain-fee-sats", "-5"],
            "--max-onchain-fee-sats")

    def test_huge_fee_cap_refused(self):
        self._refused_creates_nothing(
            ["release-broadcast", "v1", "tb1qxyz", "raw.hex",
             "--max-onchain-fee-sats",
             str(L._signet.MAX_FEE_CAP_SATS + 1), "--dry-run"],
            "--max-onchain-fee-sats")


class TestInsuranceFundAmountGate(unittest.TestCase):
    """The fund amount is bounded; its audit never crashes.

    Until 2026-12-14 fund_insurance had no ceiling, so a
    38-digit seeding booked a balance no liquidation gap
    could ever draw against (reproduced), and a refused
    amount still created <ledger>.lock. Worse, both status
    audits re-parsed the seeding detail with int() behind
    isdigit(): a hand-edited detail with 5,000 digits (or a
    Unicode digit isdigit() accepts) crashed status() with
    a ValueError instead of flagging the books (reproduced).
    Seedings now live in the u64 cent domain every other
    term uses, judged before the lock, and the audits flag
    malformed details without raising.
    """

    def _run(self, argv):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            rc = L.main(argv)
        return rc, err.getvalue()

    def test_refused_fund_amounts_create_nothing(self):
        for cents in ("0", "-5",
                      str(L.MAX_INSURANCE_FUND_CENTS + 1),
                      "9" * 38):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "books.json")
                rc, err = self._run(
                    ["--ledger", path, "fund", cents])
                created = os.listdir(tmp)
            self.assertEqual(rc, 1, cents)
            self.assertIn("outside 1..", err)
            self.assertEqual(created, [], cents)

    def test_max_fund_amount_still_books(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "books.json")
            rc, err = self._run(
                ["--ledger", path, "fund",
                 str(L.MAX_INSURANCE_FUND_CENTS)])
            self.assertTrue(os.path.exists(path))
        self.assertEqual(rc, 0, err)

    def test_fund_insurance_bounds(self):
        led = L.Ledger()
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(
                L.MAX_INSURANCE_FUND_CENTS + 1, NOW)
        self.assertEqual(
            led.fund_insurance(L.MAX_INSURANCE_FUND_CENTS, NOW),
            L.MAX_INSURANCE_FUND_CENTS)
        # A second seeding cannot push the balance out of
        # the u64 cent domain, and books nothing.
        with self.assertRaises(L.LedgerError):
            led.fund_insurance(1, NOW)
        self.assertEqual(led.state["insurance_fund_cents"],
                         L.MAX_INSURANCE_FUND_CENTS)
        self.assertEqual(len(led.state["log"]), 1)

    def test_malformed_seeding_detail_flags_not_crashes(self):
        for detail in ("+" + "9" * 5000 + " cents",
                       "+\u00b2 cents",
                       "+0 cents",
                       "+" + str(L.MAX_INSURANCE_FUND_CENTS + 1)
                       + " cents",
                       "+100", "100 cents", None, 100):
            led = L.Ledger()
            led.fund_insurance(100, NOW)
            led.state["log"][0]["detail"] = detail
            st = led.status(now_unix=NOW)
            self.assertIn("insurance_fund_cents",
                          st["accounting_mismatch_fields"],
                          repr(detail)[:40])


class TestPositionalCliArgsGate(unittest.TestCase):
    """Positional numeric arguments are judged before the lock.

    Until 2026-12-14 only --now, the chain-evidence arguments
    and fund were: a refused propose/lock/refund-record still
    created <ledger>.lock (propose read the ML-DSA key file
    first), and lock() booked 10**18 caller-supplied
    confirmations verbatim into the log (both reproduced).
    """

    def _run(self, argv):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            rc = L.main(argv)
        return rc, err.getvalue()

    def test_refused_positional_amounts_create_nothing(self):
        cases = [
            ["propose", "mSPY", "0", str(BTC_CENTS),
             USER_PUBKEY, USER_PUBKEY, "/nonexistent"],
            ["propose", "mSPY", str(L.MAX_U64_CENTS + 1),
             str(L.MAX_U64_CENTS + 1),
             USER_PUBKEY, USER_PUBKEY, "/nonexistent"],
            ["lock", "x", TXID, "-5", "1", "--unverified-offline"],
            ["lock", "x", TXID, "37895", str(10**18),
             "--unverified-offline"],
            ["lock", "x", TXID,
             str(L.MAX_VAULT_LOCK_SATS + 1), "1",
             "--unverified-offline"],
            ["refund-record", "x", TXID, "-1", "37895", "tb1q",
             str(NOW + 86_400), "/nonexistent"],
            ["refund-record", "x", TXID, "0", "37895", "tb1q",
             str(L.MAX_LOCKTIME_UNIX + 1), "/nonexistent"],
            ["refund-record", "x", TXID,
             str(L.MAX_LOCK_VOUT_INDEX + 1), "37895", "tb1q",
             str(NOW + 86_400), "/nonexistent"],
        ]
        for argv in cases:
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "books.json")
                rc, err = self._run(["--ledger", path] + argv)
                created = os.listdir(tmp)
            self.assertEqual(rc, 1, argv)
            self.assertIn("outside", err, argv)
            self.assertEqual(created, [], argv)

    def test_lock_confirmations_ceiling_direct_api(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            USER_PUBKEY)
        with self.assertRaises(L.LedgerError):
            led.lock(vault["vault_id"], TXID,
                     vault["required_lock_sats"],
                     L.MAX_CONFIRMATIONS + 1, NOW)
        self.assertEqual(vault["state"], "PROPOSED")
        led.lock(vault["vault_id"], TXID,
                 vault["required_lock_sats"],
                 L.MAX_CONFIRMATIONS, NOW)
        self.assertEqual(vault["state"], "LOCKED")

    def test_propose_u64_ceiling_direct_api(self):
        with self.assertRaises(L.LedgerError):
            L.Ledger().propose("mSPY", L.MAX_U64_CENTS + 1,
                               L.MAX_U64_CENTS + 1, NOW,
                               USER_PUBKEY)


class TestLocalInputsBeforeChainGate(unittest.TestCase):
    """Local refusals never touch the live chain.

    Until 2026-12-14 mint/burn/liquidate fetched lock-unspent
    evidence before reading their local attestation JSONs and
    ML-DSA hex files, and hex shapes (keys, nonce, Schnorr
    signature) were judged only deep in dispatch -- so a
    mistyped local path or a garbage signature still touched
    the network, and the chain's answer masked the local typo
    (all reproduced). Hex shapes are now judged before the
    lock, and dispatch reads every local input before the
    fetch.
    """

    def _run(self, argv):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            rc = L.main(argv)
        return rc, err.getvalue()

    def _books_with_locked_vault(self, tmp):
        led = L.Ledger()
        led.pin_oracle(ORACLE_PUBKEY, NOW)
        vault = led.propose("mSPY", 1_000, BTC_CENTS, NOW,
                            USER_PUBKEY)
        vault["state"] = "LOCKED"
        vault["lock_txid"] = TXID
        vault["locked_sats"] = vault["required_lock_sats"]
        vault["lock_evidence"] = {"vout_index": 0}
        path = os.path.join(tmp, "books.json")
        led.save(path)
        return path, vault["vault_id"]

    def test_missing_local_inputs_fetch_nothing(self):
        calls = []

        def fake_fetch(txid, vout_index,
                       expected_block_hash=None, api_base=None):
            calls.append((txid, api_base))
            raise L._signet.SignetError("CHAIN FETCHED (stub)")

        original = L._signet.fetch_lock_unspent_evidence
        L._signet.fetch_lock_unspent_evidence = fake_fetch
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path, vid = self._books_with_locked_vault(tmp)
                missing = os.path.join(tmp, "nope.json")
                missing_hex = os.path.join(tmp, "nope.hex")
                cases = [
                    ["mint", vid, missing, missing,
                     ORACLE_PUBKEY, USER_PUBKEY[2:], "ab" * 64,
                     missing_hex, missing_hex],
                    ["burn", vid, USER_PUBKEY[2:], "ab" * 64,
                     missing_hex, missing_hex],
                    ["liquidate", vid, missing, missing,
                     ORACLE_PUBKEY],
                ]
                for argv in cases:
                    rc, err = self._run(
                        ["--ledger", path, "--now", str(NOW)]
                        + argv)
                    self.assertEqual(rc, 1, argv)
                    self.assertNotIn("CHAIN FETCHED", err, argv)
                self.assertEqual(calls, [])
                # Valid local inputs still reach the fetch:
                # the gate reorders, it does not skip the
                # chain re-ask.
                att = os.path.join(tmp, "att.json")
                with open(att, "w") as fh:
                    fh.write("{}")
                rc, err = self._run(
                    ["--ledger", path, "--now", str(NOW),
                     "liquidate", vid, att, att, ORACLE_PUBKEY])
                self.assertEqual(rc, 1)
                self.assertIn("CHAIN FETCHED", err)
                self.assertEqual(
                    calls, [(TXID, L._signet.SIGNET_API_BASE)])
        finally:
            L._signet.fetch_lock_unspent_evidence = original

    def test_refused_hex_arguments_create_nothing(self):
        cases = [
            ["propose", "mSPY", "1000", str(BTC_CENTS),
             "zz", USER_PUBKEY, "/nonexistent"],
            ["propose", "mSPY", "1000", str(BTC_CENTS),
             USER_PUBKEY, USER_PUBKEY, "/nonexistent",
             "--nonce", "abcd"],
            ["pin-oracle", "ab" * 16],
            ["mint", "x", "/nonexistent", "/nonexistent",
             ORACLE_PUBKEY, USER_PUBKEY[2:], "zz-not-hex",
             "/nonexistent", "/nonexistent"],
            ["burn", "x", "ab" * 16, "ab" * 64,
             "/nonexistent", "/nonexistent"],
            ["liquidate", "x", "/nonexistent", "/nonexistent",
             "not-hex"],
        ]
        for argv in cases:
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "books.json")
                rc, err = self._run(["--ledger", path] + argv)
                created = os.listdir(tmp)
            self.assertEqual(rc, 1, argv)
            self.assertIn("hex", err, argv)
            self.assertEqual(created, [], argv)


class TestIdCliArgsGate(unittest.TestCase):
    """Vault/tx ids and addresses are judged before the lock.

    Until 2026-12-14 garbage identifiers still created
    <ledger>.lock beside books that may not exist and loaded
    the books before refusing (reproduced), and a mainnet bc1
    address was judged only deep in dispatch. Shapes are
    decidable locally, so they are decided first.
    """

    def _run(self, argv):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            rc = L.main(argv)
        return rc, err.getvalue()

    def test_refused_ids_and_addresses_create_nothing(self):
        vid = "cd" * 32
        cases = [
            (["lock-chain", "not-a-vault", TXID, OWNER_PAYOUT],
             "vault_id"),
            (["lock-chain", vid, "not-a-txid", OWNER_PAYOUT],
             "txid"),
            (["refund-record", vid, "zz" * 32, "0", "37895",
              OWNER_PAYOUT, str(NOW + 86_400), "/nonexistent"],
             "lock_txid"),
            # Mainnet and bad-checksum Signet addresses alike.
            (["release-chain", vid, TXID,
              "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"],
             "user_address"),
            (["lock-broadcast", vid,
              OWNER_PAYOUT[:-1] + "q", "/nonexistent"],
             "vault_address"),
        ]
        for argv, name in cases:
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "books.json")
                rc, err = self._run(["--ledger", path] + argv)
                created = os.listdir(tmp)
            self.assertEqual(rc, 1, argv)
            self.assertIn(name, err, argv)
            self.assertEqual(created, [], argv)

    def test_valid_shapes_still_reach_dispatch(self):
        # The gate judges shape only: a well-formed but unknown
        # vault id still reaches the books and refuses there.
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "books.json")
            rc, err = self._run(
                ["--ledger", path, "lock-chain", "cd" * 32,
                 TXID, OWNER_PAYOUT])
        self.assertEqual(rc, 1)
        self.assertIn("unknown vault", err)


class TestFileCliArgsGate(unittest.TestCase):
    """CLI argument files are read before the lock.

    Until 2026-12-14 the hex/JSON argument files were read
    only deep in dispatch: a mistyped ML-DSA/attestation/
    raw-tx/--tx-json path still created <ledger>.lock
    beside books that may not exist and loaded the books
    before refusing, and a --dry-run rehearsal against
    existing books left a lock file behind (both
    reproduced). They are now read before the lock
    exactly when a refusal would create that file from
    nothing (no books yet, or a read-only rehearsal),
    under the same caps/labels; existing books + a
    writing command keep the pinned books-first
    precedence (unverified lock before local typo).
    """

    def _run(self, argv):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            rc = L.main(argv)
        return rc, err.getvalue()

    def test_refused_file_arguments_create_nothing(self):
        vid = "cd" * 32
        cases = [
            ["propose", "mSPY", "1000", str(BTC_CENTS),
             USER_PUBKEY, USER_PUBKEY, "/nonexistent"],
            ["mint", vid, "/nonexistent", "/nonexistent",
             ORACLE_PUBKEY, USER_PUBKEY[2:], "ab" * 64,
             "/nonexistent", "/nonexistent"],
            ["burn", vid, USER_PUBKEY[2:], "ab" * 64,
             "/nonexistent", "/nonexistent"],
            ["liquidate", vid, "/nonexistent", "/nonexistent",
             ORACLE_PUBKEY],
            ["lock-broadcast", vid, OWNER_PAYOUT,
             "/nonexistent"],
            ["refund-record", vid, TXID, "0", "37895",
             OWNER_PAYOUT, str(NOW + 86_400), "/nonexistent"],
            ["lock-chain", vid, TXID, OWNER_PAYOUT,
             "--tx-json", "/nonexistent", "--tip-height", "1"],
            ["seizure-broadcast", vid, "/nonexistent"],
        ]
        for argv in cases:
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "books.json")
                rc, err = self._run(["--ledger", path] + argv)
                created = os.listdir(tmp)
            self.assertEqual(rc, 1, argv)
            self.assertIn("cannot read", err, argv)
            self.assertEqual(created, [], argv)

    def test_garbage_file_contents_create_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_hex = os.path.join(tmp, "bad.hex")
            with open(bad_hex, "w") as fh:
                fh.write("not hex at all")
            bad_json = os.path.join(tmp, "bad.json")
            with open(bad_json, "w") as fh:
                fh.write("{not json")
            path = os.path.join(tmp, "books.json")
            for argv in (
                    ["propose", "mSPY", "1000", str(BTC_CENTS),
                     USER_PUBKEY, USER_PUBKEY, bad_hex],
                    ["liquidate", "cd" * 32, bad_json, bad_json,
                     ORACLE_PUBKEY]):
                rc, err = self._run(["--ledger", path] + argv)
                self.assertEqual(rc, 1, argv)
                self.assertFalse(os.path.exists(path), argv)
                self.assertFalse(
                    os.path.exists(path + ".lock"), argv)

    def test_dry_run_refused_file_creates_no_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "books.json")
            rc, err = self._run(["--ledger", path, "fund", "500"])
            self.assertEqual(rc, 0, err)
            os.remove(path + ".lock")
            rc, err = self._run(
                ["--ledger", path, "lock-broadcast", "cd" * 32,
                 OWNER_PAYOUT, "/nonexistent", "--dry-run"])
            self.assertEqual(rc, 1)
            self.assertIn("cannot read", err)
            self.assertFalse(os.path.exists(path + ".lock"))

    def test_valid_file_still_reaches_dispatch(self):
        # The gate reads contents only: a well-formed ML-DSA
        # pubkey file still proposes and books the vault.
        with tempfile.TemporaryDirectory() as tmp:
            key = os.path.join(tmp, "mldsa.hex")
            with open(key, "w") as fh:
                fh.write("ab" * L.ML_DSA_65_PUBLIC_KEY_BYTES)
            path = os.path.join(tmp, "books.json")
            rc, err = self._run(
                ["--ledger", path, "--now", str(NOW),
                 "propose", "mSPY", "1000", str(BTC_CENTS),
                 USER_PUBKEY, GENERATOR_PUBKEY, key])
            self.assertEqual(rc, 0, err)
            self.assertTrue(os.path.exists(path))


class TestAcknowledgementCliArgsGate(unittest.TestCase):
    """--unverified-offline is judged before the lock.

    Until 2026-12-14 a plain lock/release without the flag
    was refused only deep in dispatch: it still created
    <ledger>.lock beside books that may not exist and
    loaded the books before refusing (both reproduced).
    The acknowledgement needs no books, so it is decided
    first, after the amount/id gates.
    """

    def _run(self, argv):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            rc = L.main(argv)
        return rc, err.getvalue()

    def test_missing_acknowledgement_creates_nothing(self):
        vid = "cd" * 32
        cases = [
            (["lock", vid, TXID, "37895", "1"], "lock-chain"),
            (["release", vid, TXID], "release-chain"),
        ]
        for argv, needle in cases:
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "books.json")
                rc, err = self._run(["--ledger", path] + argv)
                created = os.listdir(tmp)
            self.assertEqual(rc, 1, argv)
            self.assertIn("--unverified-offline", err, argv)
            self.assertIn(needle, err, argv)
            self.assertEqual(created, [], argv)
        # A malformed argument still names itself first.
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "books.json")
            rc, err = self._run(
                ["--ledger", path, "lock", "not-a-vault",
                 TXID, "37895", "1"])
            created = os.listdir(tmp)
        self.assertEqual(rc, 1)
        self.assertIn("vault_id", err)
        self.assertEqual(created, [])

    def test_acknowledged_still_reaches_dispatch(self):
        # With the flag the gate passes: an unknown vault
        # refuses in dispatch, as before.
        vid = "cd" * 32
        for argv in (
                ["lock", vid, TXID, "37895", "1",
                 "--unverified-offline"],
                ["release", vid, TXID,
                 "--unverified-offline"]):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "books.json")
                rc, err = self._run(["--ledger", path] + argv)
            self.assertEqual(rc, 1, argv)
            self.assertIn("unknown vault", err, argv)


class TestLedgerPathShapeGate(unittest.TestCase):
    """The --ledger path's shape is judged before the lock.

    Until 2026-12-14 every argument was judged before the
    lock, but the path itself was not: a directory, FIFO,
    symlink or hard-linked state file was refused only by
    load(), after main() had created <ledger>.lock beside
    it (all reproduced, status and fund alike) -- a
    read-only status against a mistyped directory left a
    lock file behind as if it had started work.
    """

    def _run(self, argv):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            rc = L.main(argv)
        return rc, err.getvalue()

    def test_unusable_path_creates_no_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = os.path.join(tmp, "dir")
            os.mkdir(directory)
            fifo = os.path.join(tmp, "fifo")
            os.mkfifo(fifo)
            target = os.path.join(tmp, "real.json")
            with open(target, "w") as fh:
                fh.write("{}")
            link = os.path.join(tmp, "link.json")
            os.symlink(target, link)
            hard = os.path.join(tmp, "hard.json")
            os.link(target, hard)
            cases = [
                (directory, "not a regular file"),
                (fifo, "not a regular file"),
                (link, "is a symlink"),
                (hard, "hard links"),
            ]
            for path, needle in cases:
                for argv in (["status"], ["fund", "500"]):
                    rc, err = self._run(
                        ["--ledger", path] + argv)
                    self.assertEqual(rc, 1, (path, argv))
                    self.assertIn(needle, err, (path, argv))
                    self.assertFalse(
                        os.path.lexists(path + ".lock"),
                        (path, argv))

    def test_regular_and_missing_paths_unchanged(self):
        # A regular state file still books and reads; a
        # missing path still starts fresh books on a
        # writing command.
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "books.json")
            rc, _ = self._run(["--ledger", path, "fund", "500"])
            self.assertEqual(rc, 0)
            rc, _ = self._run(["--ledger", path, "status"])
            self.assertEqual(rc, 0)

class TestCanonicalIntCliGate(unittest.TestCase):
    """CLI integers have one canonical decimal spelling.

    argparse's type=int is Python's int(): ``fund 1_000`` and
    ``fund`` with Arabic-Indic digits both booked silently
    (reproduced 2026-12-14), as did ``+500``, ``0500`` and
    ``-0``. A refused spelling now fails at parse time,
    creating no books and no lock; canonical values --
    including a negative, which the domain gate refuses by
    name -- behave exactly as before.
    """

    def _run(self, argv):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            try:
                rc = L.main(argv)
            except SystemExit as exc:
                return exc.code, err.getvalue()
        return rc, err.getvalue()

    def test_noncanonical_spellings_create_nothing(self):
        spellings = ["1_000", "\u0665\u0660\u0660", "+500",
                     "0500", "-0", " 500", "500 ", "5.0",
                     "1" * 5000]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "books.json")
            for text in spellings:
                rc, err = self._run(
                    ["--ledger", path, "fund", text])
                self.assertEqual(rc, 2, text)
                self.assertIn("canonical decimal integer",
                              err, text)
                self.assertEqual(os.listdir(tmp), [], text)
            # Option values live under the same rule.
            rc, err = self._run(
                ["--ledger", path, "--now", "+100", "status"])
            self.assertEqual(rc, 2)
            self.assertIn("canonical decimal integer", err)
            self.assertEqual(os.listdir(tmp), [])

    def test_canonical_values_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "books.json")
            rc, _ = self._run(["--ledger", path, "fund", "500"])
            self.assertEqual(rc, 0)
            # "0" is canonical: it parses, and the domain
            # gate refuses a zero seeding by name.
            rc, err = self._run(["--ledger", path, "fund", "0"])
            self.assertEqual(rc, 1)
            self.assertNotIn("canonical", err)
            # A canonical negative reaches the domain gate,
            # which refuses it by name (rc 1, not a parse error).
            rc, err = self._run(["--ledger", path, "fund", "-5"])
            self.assertEqual(rc, 1)
            self.assertNotIn("canonical", err)


class TestAdversarialMaintenance20261218(unittest.TestCase):
    """Confirmations, seizure fees, hex respelling, the library
    clock and zero-rounded-debt liquidation (all reproduced
    against the pre-fix ledger before fixing)."""

    def _burned(self):
        cls = TestPayoutAddressBinding()
        led = L.Ledger()
        return cls, led, cls._burned_vault(led)

    def test_release_needs_real_confirmations(self):
        # 0/-5/missing/2.0/True/10**18 all booked RELEASED,
        # chain-verified, audit-clean before the gate.
        for conf in (0, -5, None, 2.0, True, 10**18):
            cls, led, vault = self._burned()
            ev = cls._release_evidence(vault, cls.PAYOUTS[0])
            if conf is None:
                del ev["confirmations"]
            else:
                ev["confirmations"] = conf
            with self.assertRaises(L.LedgerError, msg=repr(conf)):
                led.release_verified(vault["vault_id"], ev, NOW)
            self.assertEqual(vault["state"], "BURNED")
        cls, led, vault = self._burned()
        led.release_verified(
            vault["vault_id"],
            cls._release_evidence(vault, cls.PAYOUTS[0]), NOW)
        self.assertEqual(vault["state"], "RELEASED")
        vault["release_evidence"]["confirmations"] = 0
        self.assertEqual(
            led.status()["release_record_mismatch_vaults"],
            [vault["vault_id"]])

    def test_seizure_cannot_exceed_the_lock(self):
        # A -2,105 miner fee booked 40,000 sats seized from a
        # 37,895-sat lock and zeroed the unsettled sats.
        cls, led, vault = self._burned()
        vault["state"] = "LIQUIDATED"
        vault["liquidation"] = {
            "collateral_sats_unsettled": vault["locked_sats"]}
        locked = vault["locked_sats"]
        for fee, seized in ((-2_105, locked + 2_105),
                            (990.0, locked - 990),
                            (True, locked - 1)):
            ev = {"kind": "seizure", "txid": "ef" * 32,
                  "lock_txid": TXID, "lock_vout_index": 1,
                  "vault_address": cls.BOUND_VAULT,
                  "locked_sats": locked,
                  "outputs": [{"address": cls.PAYOUTS[0],
                               "sats": seized}],
                  "seized_sats": seized, "miner_fee_sats": fee,
                  "onchain_fee_sats": fee, "confirmations": 2,
                  "block_hash": "00" * 32}
            with self.assertRaises(L.LedgerError, msg=repr(fee)):
                led.seizure_verified(vault["vault_id"], ev, NOW)
            self.assertEqual(
                vault["liquidation"]["collateral_sats_unsettled"],
                locked)

    def test_whitespace_hex_refused_not_bricked(self):
        spaced = USER_PUBKEY[:2] + " " + USER_PUBKEY[2:]
        with self.assertRaises(L.LedgerError):
            L.Ledger().propose("mSPY", 1_000, BTC_CENTS, NOW, spaced)
        with self.assertRaises(L.LedgerError):
            L.Ledger().propose(
                "mSPY", 1_000, BTC_CENTS, NOW, USER_PUBKEY,
                nonce_hex="00 0102030405060708090a0b0c0d0e0f")
        with self.assertRaises(L.LedgerError):
            L.Ledger().pin_oracle(
                ORACLE_PUBKEY[:10] + " " + ORACLE_PUBKEY[10:], NOW)
        # Non-string identifiers refuse as LedgerError, no crash.
        with self.assertRaises(L.LedgerError):
            L.Ledger().lock(["x"], TXID, 1, 1, NOW)
        led, vault = minted_ledger()
        with self.assertRaises(L.LedgerError):
            led.release(vault["vault_id"], 123, NOW)
        signed = signed_attestation("mSPY", SPY_CENTS)
        signed["signature"] = 123
        with self.assertRaises(L.LedgerError):
            L.verify_attestation(signed, ORACLE_PUBKEY, NOW)

    def test_library_clock_ceiling(self):
        with self.assertRaises(L.LedgerError):
            L.Ledger().fund_insurance(100, 10**18)
        with self.assertRaises(L.LedgerError):
            L.Ledger().propose("mSPY", 1_000, BTC_CENTS, 10**18,
                               USER_PUBKEY)
        with self.assertRaises(L.LedgerError):
            L.Ledger().pin_oracle(ORACLE_PUBKEY, 10**18)
        led = L.Ledger()
        self.assertEqual(
            led.fund_insurance(100, L.MAX_NOW_UNIX), 100)

    def test_liquidation_at_zero_rounded_debt(self):
        # Asset and BTC both at 1 cent: exact debt 0.0138 cents
        # (rounds to 0), collateral 0.00038 cents, 274 bps --
        # below the line, yet cr_bps(0, 0) raised first and the
        # vault could never be liquidated.
        led, vault = minted_ledger()
        out = led.liquidate(
            vault["vault_id"],
            signed_attestation("BTCUSD", 1, observed=NOW),
            signed_attestation("mSPY", 1, observed=NOW),
            ORACLE_PUBKEY, NOW)
        self.assertEqual(out["state"], "LIQUIDATED")
        self.assertEqual(out["liquidation"]["debt_cents"], 0)
        self.assertEqual(out["liquidation"]["cr_bps"], 274)
        self.assertEqual(
            led.status()["liquidation_record_mismatch_vaults"], [])
        self.assertEqual(led.status()["synthetic_supply_cents"], 0)


if __name__ == "__main__":
    unittest.main()
