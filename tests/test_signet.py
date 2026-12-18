"""WP4 slice 2 tests: Signet lock verification (prototype/signet.py).

Fixtures are in the mempool.space Signet API's exact shape. The demo
lock is the canonical Phase 1 figure: US$ 10 mSPY at 180% with BTC
at US$ 47,500 locks 37,895 sats.
"""

import hashlib
import io
import json
import os
import sys
import unittest
import urllib.error

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

import ledger as L  # noqa: E402
import signet as S  # noqa: E402

NOW = 1_766_000_000
TXID = "ab" * 32
VAULT = "tb1pzyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zygsda6mr6"
# ^ checksum-valid P2TR (program 0x11*32); until 2026-12-15 this
# fixture was "tb1p"+"q"*58, which no checksum accepts -- the JSON
# verifiers judged the prefix alone and never noticed.
OTHER = "tb1q34z3l6739aqqfeuqvcfhtha7hp7zw35pn7g4cj"  # mirror-user
# Payout addresses bound to USER_PUBKEY (generator point, secret 1):
# P2WPKH is the BIP 173 / `mirror-vault pubkey` output for secret 1,
# P2TR its BIP 341 tweaked form. Since 2026-12-11 the ledger refuses
# release evidence paying any other address, so chain-path release
# fixtures must pay one of these.
OWNER_PAYOUT_P2WPKH = "tb1qw508d6qejxtdg4y5r3zarvary0c5xw7kxpjzsx"
OWNER_PAYOUT_P2TR = \
    "tb1pmfr3p9j00pfxjh0zmgp99y8zftmd3s5pmedqhyptwy6lm87hf5ssk79hv2"
REQUIRED = 37_895
USER_PUBKEY = ("0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28"
               "d959f2815b16f81798")  # generator point, test fixture
TIP = 334_714                      # live Signet tip, 11 Dec 2026
HP_PUBKEY = ("02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac"
             "09b95c709ee5")       # 2G, test fixture
# MuSig2(G, 2G) Taproot address; pinned against the Rust
# `mirror-vault address` output in tests/test_ledger.py. Chain-path
# ledger tests must lock to THIS address: since 2026-12-11 the
# ledger refuses lock evidence paying any other address.
BOUND_VAULT = "tb1p405nwnnqu3gcl77xrxcde0vw26jc5ffae540a50cm6cffcxxstkqnrc39g"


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


def record_refund_for(led, vault, lock_txid, vout=1, locked=REQUIRED):
    """Book the pre-signed refund chain-path funding now requires."""
    return led.record_refund(vault["vault_id"], {
        "kind": "refund", "locktime_unix": NOW + 7 * 86_400,
        "txid": "34" * 32, "lock_txid": lock_txid,
        "lock_vout_index": vout, "vault_address": BOUND_VAULT,
        "user_address": OWNER_PAYOUT_P2WPKH, "locked_sats": locked,
        "expected_release_sats": locked, "paid_sats": locked - 990,
        "redeem_fee_sats": 0, "onchain_fee_sats": 990,
        "miner_fee_sats": 990, "signature_verified": True,
        "broadcast": False}, NOW)


def lock_tx(value=REQUIRED, address=VAULT, script_type="v1_p2tr",
            confirmed=True, block_height=TIP - 2, extra_vouts=(),
            txid=TXID):
    return {
        "txid": txid,
        "vout": [
            {"scriptpubkey_address": OTHER, "scriptpubkey_type": "v0_p2wpkh",
             "value": 62_105},
            {"scriptpubkey_address": address,
             "scriptpubkey_type": script_type, "value": value},
            *extra_vouts,
        ],
        "status": {"confirmed": confirmed, "block_height": block_height,
                   "block_hash": "00" * 32},
    }


def _dsha(data):
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


def synthetic_block(txids, pos, height):
    """(proof, header_hex, block_hash) for txids[pos] in a fake block.

    Builds the real Bitcoin Merkle tree (odd levels duplicate the
    last hash) and an 80-byte header committing to its root, so the
    proof verifies by the same math a live Signet block would.
    """
    level = [bytes.fromhex(t)[::-1] for t in txids]
    branch = []
    index = pos
    while len(level) > 1:
        if len(level) % 2:
            level = level + [level[-1]]
        branch.append(level[index ^ 1][::-1].hex())
        level = [_dsha(level[i] + level[i + 1])
                 for i in range(0, len(level), 2)]
        index //= 2
    header = (b"\x00\x00\x00\x20" + b"\x11" * 32 + level[0]
              + NOW.to_bytes(4, "little") + b"\xff\xff\x00\x1d"
              + b"\x00\x00\x00\x00")
    assert len(header) == 80
    proof = {"block_height": height, "merkle": branch, "pos": pos}
    return proof, header.hex(), _dsha(header)[::-1].hex()


def chain_opener(tx, proof, header_hex, block_hash, tip=TIP,
                 raw_hex=None):
    """Offline opener serving tx, tip, raw hex, proof, height, header."""
    def opener(request, timeout=None):
        url = request.full_url
        if url.endswith("/blocks/tip/height"):
            body = str(tip).encode()
        elif url.endswith("/hex"):
            body = (raw_hex or "00").encode()
        elif url.endswith("/merkle-proof"):
            body = json.dumps(proof).encode()
        elif "/block-height/" in url:
            body = block_hash.encode()
        elif url.endswith("/header"):
            body = header_hex.encode()
        else:
            body = json.dumps(tx).encode()
        return io.BytesIO(body)
    return opener


def json_matching_raw(raw_hex, status):
    """Mempool-shaped tx JSON whose contents match the raw bytes.

    Built from the parsed raw tx the way the real API builds it,
    so fetch tests exercise the raw-content binding against a
    consistent pair -- and can then tamper with one field.
    """
    parsed = S.parse_raw_tx(raw_hex)
    vouts = []
    for out in parsed["vout"]:
        script = bytes.fromhex(out["scriptpubkey"])
        script_type, address = S._script_type_and_address(script)
        vout = {"scriptpubkey": out["scriptpubkey"],
                "scriptpubkey_type": script_type,
                "value": out["value"]}
        if address is not None:
            vout["scriptpubkey_address"] = address
        vouts.append(vout)
    return {
        "txid": parsed["txid"], "version": parsed["version"],
        "locktime": parsed["locktime"],
        "vin": [dict(vin) for vin in parsed["vin"]],
        "vout": vouts, "status": status,
    }


class TestVerifyLockTx(unittest.TestCase):
    def test_demo_lock_verifies_with_derived_confirmations(self):
        ev = S.verify_lock_tx(lock_tx(), TIP, VAULT, REQUIRED,
                              expected_txid=TXID)
        self.assertEqual(ev["locked_sats"], 37_895)
        self.assertEqual(ev["vout_index"], 1)
        self.assertEqual(ev["confirmations"], 3)  # tip - height + 1
        self.assertEqual(ev["source"], "mempool.space-signet")

    def test_p2wsh_vault_shape_accepted(self):
        # A real P2WSH address (program 0x22*32): until 2026-12-15
        # this passed the P2TR VAULT address with a v0_p2wsh type
        # string, a pairing no raw output can carry.
        p2wsh = "tb1qyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3q57y8z2"
        ev = S.verify_lock_tx(
            lock_tx(address=p2wsh, script_type="v0_p2wsh"),
            TIP, p2wsh, REQUIRED)
        self.assertEqual(ev["script_type"], "v0_p2wsh")

    def test_overpayment_accepted_underpayment_refused(self):
        ev = S.verify_lock_tx(lock_tx(value=40_000), TIP, VAULT, REQUIRED)
        self.assertEqual(ev["locked_sats"], 40_000)
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(lock_tx(value=REQUIRED - 1), TIP, VAULT, REQUIRED)

    def test_unconfirmed_refused(self):
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(lock_tx(confirmed=False), TIP, VAULT, REQUIRED)

    def test_min_confirmations_enforced(self):
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(lock_tx(block_height=TIP), TIP, VAULT,
                             REQUIRED, min_confirmations=3)

    def test_confirmed_tx_must_name_its_block(self):
        # Until 2026-12-15 status.block_hash was copied into
        # the evidence unjudged: a saved --tx-json payload with
        # the hash missing or malformed verified cleanly, and
        # the missing pin then silently disabled the ledger's
        # same-block lock-unspent recheck (both reproduced).
        # The hash is the pin; no pin, no evidence. Uppercase
        # hex still verifies, recorded lowercase.
        for bad in (None, "", "not-a-hash", "ab" * 31, 335_210):
            tx = lock_tx()
            tx["status"]["block_hash"] = bad
            with self.assertRaisesRegex(S.SignetError, "block_hash"):
                S.verify_lock_tx(tx, TIP, VAULT, REQUIRED)
        tx = lock_tx()
        del tx["status"]["block_hash"]
        with self.assertRaisesRegex(S.SignetError, "block_hash"):
            S.verify_lock_tx(tx, TIP, VAULT, REQUIRED)
        tx = lock_tx()
        tx["status"] = "confirmed"
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(tx, TIP, VAULT, REQUIRED)
        tx = lock_tx()
        tx["status"]["block_hash"] = "AB" * 32
        ev = S.verify_lock_tx(tx, TIP, VAULT, REQUIRED)
        self.assertEqual(ev["block_hash"], "ab" * 32)

    def test_lock_value_and_threshold_domains(self):
        # Same pass: the vault output was the one value checked
        # with bare isinstance (bool slipped the type check)
        # and had no MAX_MONEY ceiling on the JSON leg, and a
        # float/bool min_confirmations verified as a policy.
        with self.assertRaisesRegex(S.SignetError, "MAX_MONEY"):
            S.verify_lock_tx(lock_tx(value=10**30), TIP, VAULT,
                             REQUIRED)
        for bad_min in (1.5, True, "3"):
            with self.assertRaises(S.SignetError):
                S.verify_lock_tx(lock_tx(), TIP, VAULT, REQUIRED,
                                 min_confirmations=bad_min)

    def test_confirmed_means_the_boolean_true(self):
        # verify_lock_unspent already required confirmed is
        # True, but _confirmed took any truthy value: a saved
        # payload with confirmed: "false" (or 1) booked as a
        # confirmed lock (reproduced 2026-12-15). Settlement
        # rests on this field; only the boolean Esplora sends
        # counts. Same pass: a non-string expected_txid crashed
        # with AttributeError, and a required lock above
        # MAX_MONEY was judged only by the value comparison.
        for bad in ("false", "true", 1, [True]):
            tx = lock_tx()
            tx["status"]["confirmed"] = bad
            with self.assertRaisesRegex(S.SignetError,
                                        "not confirmed"):
                S.verify_lock_tx(tx, TIP, VAULT, REQUIRED)
        with self.assertRaisesRegex(S.SignetError, "expected txid"):
            S.verify_lock_tx(lock_tx(), TIP, VAULT, REQUIRED,
                             expected_txid=123)
        with self.assertRaisesRegex(S.SignetError, "MAX_MONEY"):
            S.verify_lock_tx(lock_tx(), TIP, VAULT,
                             S.MAX_MONEY_SATS + 1)

    def test_absurd_tip_height_refused(self):
        # Until 2026-12-14 _confirmed had no ceiling: a
        # caller-supplied --tip-height of 10^18 derived ~10^18
        # confirmations and booked them verbatim into the
        # evidence (reproduced).
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(lock_tx(), S.MAX_TIP_HEIGHT + 1,
                             VAULT, REQUIRED)
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(
                lock_tx(block_height=S.MAX_TIP_HEIGHT + 1),
                S.MAX_TIP_HEIGHT + 1, VAULT, REQUIRED)

    def test_tip_height_one_canonical_spelling(self):
        # The plain-text tip was converted with a bare int():
        # "+334714", "0334714" and "334_714" all parsed silently
        # (reproduced), and a 5000-digit body crashed int()
        # itself past Python's conversion limit, surfacing as a
        # generic fetch failure. One canonical spelling now,
        # digit count bounded before conversion; a trailing
        # newline (the endpoint's own framing) still parses.
        def opener_for(body):
            def opener(request, timeout=None):
                if request.full_url.endswith("/blocks/tip/height"):
                    return io.BytesIO(body)
                return io.BytesIO(json.dumps(lock_tx()).encode())
            return opener
        for body in (b"+334714", b"0334714", b"334_714", b"-5",
                     b"", b"9" * 5000):
            with self.assertRaisesRegex(
                    S.SignetError, "not a canonical decimal"):
                S.fetch_lock_evidence(
                    TXID, VAULT, REQUIRED, opener=opener_for(body),
                    require_merkle_proof=False, require_raw_tx=False)
        ev = S.fetch_lock_evidence(
            TXID, VAULT, REQUIRED,
            opener=opener_for(b"334714\n"),
            require_merkle_proof=False, require_raw_tx=False)
        self.assertEqual(ev["confirmations"], 3)

    def test_fee_cap_judged_before_fetch(self):
        # A negative/huge fee cap must refuse before the
        # network is touched, not after live evidence arrives.
        calls = []
        def opener(request, timeout=None):
            calls.append(request)
            raise AssertionError("fetch must not happen")
        for cap in (-1, S.MAX_FEE_CAP_SATS + 1):
            with self.assertRaises(S.SignetError):
                S.fetch_release_evidence(
                    TXID, TXID, 1, VAULT, REQUIRED, OTHER,
                    REQUIRED - 1_110, cap, opener=opener)
            with self.assertRaises(S.SignetError):
                S.fetch_seizure_evidence(
                    TXID, TXID, 1, VAULT, REQUIRED, cap,
                    opener=opener)
        self.assertEqual(calls, [])

    def test_tip_below_block_refused(self):
        # Inconsistent chain views (or a reorg in flight): trust neither.
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(lock_tx(block_height=TIP + 1), TIP, VAULT,
                             REQUIRED)

    def test_wrong_txid_refused(self):
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(lock_tx(), TIP, VAULT, REQUIRED,
                             expected_txid="cd" * 32)

    def test_no_output_to_vault_refused(self):
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(lock_tx(address=OTHER), TIP, VAULT, REQUIRED)

    def test_split_lock_refused_not_summed(self):
        # Two UTXOs to the vault would strand one outside the 1-input
        # release spend, even though they sum past the requirement.
        split = lock_tx(value=20_000, extra_vouts=[{
            "scriptpubkey_address": VAULT, "scriptpubkey_type": "v1_p2tr",
            "value": 20_000}])
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(split, TIP, VAULT, REQUIRED)

    def test_wrong_script_type_refused(self):
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(lock_tx(script_type="v0_p2wpkh"), TIP, VAULT,
                             REQUIRED)

    def test_mainnet_address_refused(self):
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(lock_tx(), TIP, "bc1p" + "q" * 58, REQUIRED)


class TestFetchAndLedger(unittest.TestCase):
    def _opener(self, tx, tip=TIP):
        def opener(request, timeout=None):
            url = request.full_url
            body = (str(tip).encode() if url.endswith("/blocks/tip/height")
                    else json.dumps(tx).encode())
            return io.BytesIO(body)
        return opener

    def test_fetch_verifies_end_to_end_offline(self):
        raw = raw_lock(vault_address=BOUND_VAULT)
        txid = S.parse_raw_tx(raw)["txid"]
        proof, header, block_hash = synthetic_block(
            ["01" * 32, txid, "02" * 32], pos=1, height=TIP - 2)
        tx = json_matching_raw(raw, {
            "confirmed": True, "block_height": TIP - 2,
            "block_hash": block_hash})
        ev = S.fetch_lock_evidence(
            txid, BOUND_VAULT, REQUIRED,
            opener=chain_opener(tx, proof, header, block_hash,
                                raw_hex=raw))
        self.assertEqual(ev["confirmations"], 3)
        self.assertTrue(ev["merkle_proof"]["proof_verified"])
        self.assertEqual(ev["merkle_proof"]["block_hash"], block_hash)
        self.assertTrue(ev["raw_tx"]["contents_verified"])
        self.assertEqual(ev["raw_tx"]["txid"], txid)

    def test_fetch_refuses_forged_merkle_proof(self):
        # The API invents a confirmed lock but cannot fold its txid
        # to the header root it also serves: refused, nothing kept.
        raw = raw_lock(vault_address=BOUND_VAULT)
        txid = S.parse_raw_tx(raw)["txid"]
        proof, header, block_hash = synthetic_block(
            ["01" * 32, "03" * 32], pos=1, height=TIP - 2)
        tx = json_matching_raw(raw, {
            "confirmed": True, "block_height": TIP - 2,
            "block_hash": block_hash})
        with self.assertRaises(S.SignetError):
            S.fetch_lock_evidence(
                txid, BOUND_VAULT, REQUIRED,
                opener=chain_opener(tx, proof, header, block_hash,
                                    raw_hex=raw))

    def test_fetch_refuses_fabricated_contents_under_real_txid(self):
        # Regression (2026-12-13): the Merkle proof binds the txid,
        # not the JSON contents. A lying API could take any
        # confirmed txid, fabricate JSON saying it pays the vault
        # the required lock, attach the genuine proof, and mint
        # against backing that never existed. The raw bytes here
        # pay only the change address; the JSON claims a vault
        # lock under the raw tx's real txid, with a valid proof.
        raw = raw_lock(vault_address=OTHER)
        txid = S.parse_raw_tx(raw)["txid"]
        proof, header, block_hash = synthetic_block(
            [txid], pos=0, height=TIP - 2)
        tx = lock_tx(address=BOUND_VAULT, txid=txid)
        tx["version"] = 2
        tx["locktime"] = 0
        tx["vin"] = [{"txid": TXID, "vout": 0,
                      "sequence": 0xFFFFFFFE, "is_coinbase": False}]
        for vout in tx["vout"]:
            vout["scriptpubkey"] = S.script_pubkey_for_address(
                vout["scriptpubkey_address"]).hex()
        tx["status"]["block_hash"] = block_hash
        with self.assertRaises(S.SignetError):
            S.fetch_lock_evidence(
                txid, BOUND_VAULT, REQUIRED,
                opener=chain_opener(tx, proof, header, block_hash,
                                    raw_hex=raw))

    def test_fetch_failure_is_signet_error(self):
        def broken(request, timeout=None):
            raise OSError("network down")
        with self.assertRaises(S.SignetError):
            S.fetch_lock_evidence(TXID, VAULT, REQUIRED, opener=broken)

    def test_ledger_lock_verified_records_evidence(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, 4_750_000, NOW, USER_PUBKEY,
                            hp_pubkey_hex=HP_PUBKEY)
        self.assertEqual(vault["required_lock_sats"], REQUIRED)
        self.assertEqual(vault["vault_address"], BOUND_VAULT)
        ev = S.verify_lock_tx(lock_tx(address=BOUND_VAULT), TIP,
                              BOUND_VAULT, REQUIRED)
        record_refund_for(led, vault, ev["txid"], ev["vout_index"])
        out = led.lock_verified(vault["vault_id"], ev, NOW)
        self.assertEqual(out["state"], "LOCKED")
        self.assertEqual(out["locked_sats"], REQUIRED)
        self.assertEqual(out["lock_evidence"]["confirmations"], 3)
        self.assertTrue(out["lock_chain_verified"])
        self.assertEqual(led.status()["unverified_lock_vaults"], [])

    def test_ledger_refuses_evidence_for_smaller_lock(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, 4_750_000, NOW, USER_PUBKEY,
                            hp_pubkey_hex=HP_PUBKEY)
        ev = S.verify_lock_tx(lock_tx(value=10_000,
                                      address=BOUND_VAULT),
                              TIP, BOUND_VAULT, 10_000)
        with self.assertRaises(L.LedgerError):
            led.lock_verified(vault["vault_id"], ev, NOW)
        self.assertEqual(led._vault(vault["vault_id"])["state"], "PROPOSED")


class TestMerkleProof(unittest.TestCase):
    def test_odd_level_duplicate_last_verifies(self):
        # 3 txs: the last one's level-0 sibling is itself
        # (duplicated), a legitimate Bitcoin shape, not a forgery.
        proof, header, block_hash = synthetic_block(
            ["01" * 32, "02" * 32, TXID], pos=2, height=TIP)
        ev = S.verify_merkle_proof(TXID, proof, header,
                                   expected_block_hash=block_hash,
                                   expected_block_height=TIP)
        self.assertTrue(ev["proof_verified"])
        self.assertEqual(ev["pos"], 2)
        self.assertEqual(ev["branch_length"], 2)

    def test_wrong_txid_and_tampered_branch_refused(self):
        proof, header, _ = synthetic_block(
            ["01" * 32, TXID], pos=1, height=TIP)
        with self.assertRaises(S.SignetError):
            S.verify_merkle_proof("03" * 32, proof, header)
        tampered = dict(proof, merkle=["04" * 32])
        with self.assertRaises(S.SignetError):
            S.verify_merkle_proof(TXID, tampered, header)

    def test_header_hash_and_height_pins_enforced(self):
        proof, header, block_hash = synthetic_block(
            [TXID], pos=0, height=TIP)
        with self.assertRaises(S.SignetError):
            S.verify_merkle_proof(TXID, proof, header,
                                  expected_block_hash="05" * 32)
        with self.assertRaises(S.SignetError):
            S.verify_merkle_proof(TXID, proof, header,
                                  expected_block_height=TIP + 1)
        with self.assertRaises(S.SignetError):
            S.verify_merkle_proof(TXID, proof, header[:-2])  # 79 bytes

    def test_malformed_proof_refused(self):
        proof, header, _ = synthetic_block([TXID], pos=0, height=TIP)
        for bad in (dict(proof, pos=1),          # pos beyond branch
                    dict(proof, pos=-1),
                    dict(proof, merkle=["zz" * 32]),
                    dict(proof, merkle=["01" * 32] * 33),
                    dict(proof, block_height="soon"),
                    dict(proof, block_height=-1),
                    # The _confirmed ceiling applies here too:
                    # a proof for block 10**12 is not evidence.
                    dict(proof, block_height=S.MAX_TIP_HEIGHT + 1),
                    "not-a-dict"):
            with self.assertRaises(S.SignetError):
                S.verify_merkle_proof(TXID, bad, header)

    def test_fetch_refuses_mainnet_base_pre_network(self):
        def opener(request, timeout=None):
            raise AssertionError("network must not be touched")
        with self.assertRaises(S.SignetError):
            S.fetch_merkle_proof_evidence(
                TXID, opener=opener,
                api_base="https://mempool.space/api")
        with self.assertRaises(S.SignetError):
            S.fetch_lock_evidence(
                TXID, VAULT, REQUIRED, opener=opener,
                api_base="https://mempool.space/api")


RELEASE_TXID = "cd" * 32
NOMINAL = 37_857          # release_sats(37_895), 10 bps redeem fee
PAID = 36_747             # NOMINAL - 111 vB * 10 sat/vB (release.rs)
MAX_FEE = 1_110


def release_tx(paid=PAID, user=OWNER_PAYOUT_P2WPKH, lock_txid=TXID, lock_vout=1,
               prevout_value=REQUIRED, prevout_address=VAULT,
               confirmed=True, block_height=TIP - 1, extra_vins=(),
               extra_vouts=(), txid=RELEASE_TXID):
    return {
        "txid": txid,
        "vin": [{
            "txid": lock_txid, "vout": lock_vout, "is_coinbase": False,
            "prevout": {"scriptpubkey_address": prevout_address,
                        "scriptpubkey_type": "v1_p2tr",
                        "value": prevout_value},
        }, *extra_vins],
        "vout": [{"scriptpubkey_address": user,
                  "scriptpubkey_type": "v0_p2wpkh", "value": paid},
                 *extra_vouts],
        "status": {"confirmed": confirmed, "block_height": block_height,
                   "block_hash": "11" * 32},
    }


def verify_release(tx, **over):
    args = dict(lock_txid=TXID, lock_vout_index=1, vault_address=VAULT,
                locked_sats=REQUIRED, user_address=OWNER_PAYOUT_P2WPKH,
                expected_release_sats=NOMINAL,
                max_onchain_fee_sats=MAX_FEE)
    args.update(over)
    return S.verify_release_tx(tx, TIP, **args)


class TestVerifyReleaseTx(unittest.TestCase):
    def test_demo_release_verifies_with_fee_decomposition(self):
        ev = verify_release(release_tx(), expected_txid=RELEASE_TXID)
        self.assertEqual(ev["paid_sats"], 36_747)
        self.assertEqual(ev["redeem_fee_sats"], 38)
        self.assertEqual(ev["onchain_fee_sats"], 1_110)
        self.assertEqual(ev["miner_fee_sats"], 1_148)  # 38 + 1,110
        self.assertEqual(ev["confirmations"], 2)
        self.assertEqual(ev["source"], "mempool.space-signet")

    def test_zero_fee_release_pays_nominal(self):
        ev = verify_release(release_tx(paid=NOMINAL))
        self.assertEqual(ev["onchain_fee_sats"], 0)

    def test_wrong_lock_utxo_refused(self):
        for tx in (release_tx(lock_txid="ef" * 32),
                   release_tx(lock_vout=0),
                   release_tx(prevout_value=REQUIRED - 1),
                   release_tx(prevout_address=OTHER)):
            with self.assertRaises(S.SignetError):
                verify_release(tx)

    def test_extra_input_or_change_output_refused(self):
        # The release.rs shape is 1-in/1-out; anything else is not
        # this vault's release, however plausible the amounts look.
        extra_in = release_tx(extra_vins=[{
            "txid": "ef" * 32, "vout": 0, "is_coinbase": False,
            "prevout": {"scriptpubkey_address": OTHER, "value": 5_000}}])
        change = release_tx(extra_vouts=[{
            "scriptpubkey_address": VAULT, "scriptpubkey_type": "v1_p2tr",
            "value": 38}])
        for tx in (extra_in, change):
            with self.assertRaises(S.SignetError):
                verify_release(tx)

    def test_wrong_recipient_and_mainnet_refused(self):
        with self.assertRaises(S.SignetError):
            verify_release(release_tx(user=VAULT))
        with self.assertRaises(S.SignetError):
            verify_release(release_tx(), user_address="bc1q" + "q" * 38)

    def test_overpayment_and_fee_above_cap_refused(self):
        with self.assertRaises(S.SignetError):
            verify_release(release_tx(paid=NOMINAL + 1))
        with self.assertRaises(S.SignetError):
            verify_release(release_tx(paid=PAID - 1))  # fee 1,111 > cap

    def test_spend_reference_judged_in_raw_tx_terms(self):
        # The JSON spend verifiers bounded neither the locked
        # amount (above MAX_MONEY verified) nor the output
        # index (past u32 verified), and JSON equality let
        # vout: true match lock index 1, a float prevout value
        # match the lock, and locktime false/0.0 pass as a
        # seizure's zero locktime (all reproduced 2026-12-15).
        # Evidence must name a UTXO a raw spend can spend, in
        # the types a raw transaction carries.
        huge = S.MAX_MONEY_SATS + 1
        with self.assertRaisesRegex(S.SignetError, "MAX_MONEY"):
            verify_release(
                release_tx(prevout_value=huge, paid=huge - 1_148),
                locked_sats=huge, expected_release_sats=huge - 38)
        with self.assertRaisesRegex(S.SignetError, "MAX_MONEY"):
            verify_refund(refund_tx(prevout_value=huge,
                                    paid=huge - 990),
                          locked_sats=huge)
        with self.assertRaisesRegex(S.SignetError, "MAX_MONEY"):
            verify_seizure(
                seizure_tx(outputs=[(FUND, huge - 990)],
                           prevout_value=huge),
                locked_sats=huge)
        for verify, tx in ((verify_release, release_tx()),
                           (verify_refund, refund_tx()),
                           (verify_seizure, seizure_tx(
                               outputs=[(FUND, REQUIRED - 990)]))):
            with self.assertRaisesRegex(S.SignetError, "vout index"):
                verify(tx, lock_vout_index=S.MAX_VOUT_INDEX + 1)
        with self.assertRaisesRegex(S.SignetError, "vout index"):
            S.verify_lock_unspent(
                {"spent": False},
                {"confirmed": True, "block_height": TIP - 2,
                 "block_hash": "00" * 32},
                TXID, S.MAX_VOUT_INDEX + 1)
        with self.assertRaises(S.SignetError):
            verify_release(release_tx(lock_vout=True))
        with self.assertRaises(S.SignetError):
            verify_release(release_tx(prevout_value=float(REQUIRED)))
        tx = release_tx()
        tx["vin"][0]["is_coinbase"] = 0
        with self.assertRaisesRegex(S.SignetError, "is_coinbase"):
            verify_release(tx)
        with self.assertRaises(S.SignetError):
            verify_refund(refund_tx(locktime=float(NOW + 7 * 86_400)))
        with self.assertRaises(S.SignetError):
            verify_refund(refund_tx(sequence=float(0xFFFFFFFE)))
        for bad_locktime in (False, 0.0):
            with self.assertRaisesRegex(S.SignetError, "locktime"):
                verify_seizure(seizure_tx(
                    outputs=[(FUND, REQUIRED - 990)],
                    locktime=bad_locktime))

    def test_unconfirmed_and_lock_tx_itself_refused(self):
        with self.assertRaises(S.SignetError):
            verify_release(release_tx(confirmed=False))
        with self.assertRaises(S.SignetError):
            verify_release(release_tx(txid=TXID))

    def test_fetch_release_end_to_end_offline(self):
        raw = raw_release()
        txid = S.parse_raw_tx(raw)["txid"]
        proof, header, block_hash = synthetic_block(
            [txid], pos=0, height=TIP - 1)
        tx = json_matching_raw(raw, {
            "confirmed": True, "block_height": TIP - 1,
            "block_hash": block_hash})
        tx["vin"][0]["prevout"] = {
            "scriptpubkey_address": VAULT_TAPROOT,
            "scriptpubkey_type": "v1_p2tr", "value": REQUIRED}
        ev = S.fetch_release_evidence(
            txid, TXID, 1, VAULT_TAPROOT, REQUIRED,
            OWNER_PAYOUT_P2TR, NOMINAL,
            MAX_FEE,
            opener=chain_opener(tx, proof, header, block_hash,
                                raw_hex=raw))
        self.assertEqual(ev["paid_sats"], PAID)
        self.assertTrue(ev["merkle_proof"]["proof_verified"])
        self.assertEqual(ev["merkle_proof"]["branch_length"], 0)
        self.assertTrue(ev["raw_tx"]["contents_verified"])


class TestLedgerReleaseVerified(unittest.TestCase):
    def _burned_vault(self, led):
        vault = led.propose("mSPY", 1_000, 4_750_000, NOW, USER_PUBKEY,
                            hp_pubkey_hex=HP_PUBKEY)
        record_refund_for(led, vault, TXID, 1)
        led.lock_verified(
            vault["vault_id"],
            S.verify_lock_tx(lock_tx(address=BOUND_VAULT), TIP,
                             BOUND_VAULT, REQUIRED),
            NOW)
        # Mint/burn are covered in test_ledger.py; this class isolates
        # the release transition, so set the state directly.
        vault["state"] = "BURNED"
        book_authorisation_records(led, vault)
        return vault

    def test_release_verified_books_amount_actually_paid(self):
        led = L.Ledger()
        vault = self._burned_vault(led)
        out = led.release_verified(
            vault["vault_id"],
            verify_release(release_tx(prevout_address=BOUND_VAULT),
                           vault_address=BOUND_VAULT), NOW)
        self.assertEqual(out["state"], "RELEASED")
        self.assertEqual(out["released_sats"], PAID)  # not NOMINAL
        self.assertEqual(out["release_evidence"]["miner_fee_sats"], 1_148)
        self.assertTrue(out["release_chain_verified"])
        self.assertEqual(led.status()["unverified_release_vaults"], [])

    def test_tampered_evidence_refused_state_unchanged(self):
        led = L.Ledger()
        vault = self._burned_vault(led)
        ev = verify_release(release_tx(prevout_address=BOUND_VAULT),
                            vault_address=BOUND_VAULT)
        ev["paid_sats"] = NOMINAL  # decomposition no longer sums
        with self.assertRaises(L.LedgerError):
            led.release_verified(vault["vault_id"], ev, NOW)
        self.assertEqual(vault["state"], "BURNED")

    def test_other_vaults_release_refused(self):
        led = L.Ledger()
        vault = self._burned_vault(led)
        ev = verify_release(
            release_tx(lock_txid="ef" * 32,
                       prevout_address=BOUND_VAULT),
            lock_txid="ef" * 32, vault_address=BOUND_VAULT)
        with self.assertRaises(L.LedgerError):
            led.release_verified(vault["vault_id"], ev, NOW)
        self.assertEqual(vault["state"], "BURNED")

    def test_plain_lock_cannot_release_chain_checked(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, 4_750_000, NOW, USER_PUBKEY)
        led.lock(vault["vault_id"], TXID, REQUIRED, 1, NOW)
        vault["state"] = "BURNED"
        with self.assertRaises(L.LedgerError):
            led.release_verified(
                vault["vault_id"],
                verify_release(release_tx(prevout_address=BOUND_VAULT),
                               vault_address=BOUND_VAULT), NOW)
        self.assertEqual(vault["state"], "BURNED")


if __name__ == "__main__":
    unittest.main()


# ------------------------------------------------- WP4 slice 2d: broadcast

def _bech32_encode(hrp, version, program):
    charset = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
    acc = bits = 0
    data = [version]
    for byte in program:
        acc = (acc << 8) | byte
        bits += 8
        while bits >= 5:
            bits -= 5
            data.append((acc >> bits) & 31)
    if bits:
        data.append((acc << (5 - bits)) & 31)
    hrp_expand = [ord(c) >> 5 for c in hrp] + [0] + \
        [ord(c) & 31 for c in hrp]
    const = 1 if version == 0 else 0x2BC830A3
    polymod = S._bech32_polymod(hrp_expand + data + [0] * 6) ^ const
    checksum = [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]
    return hrp + "1" + "".join(charset[d] for d in data + checksum)


VAULT_PROGRAM = bytes.fromhex(
    "79be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798")
VAULT_TAPROOT = _bech32_encode("tb", 1, VAULT_PROGRAM)   # secret key 1
USER_TAPROOT = OWNER_PAYOUT_P2TR  # owner key, BIP 341 tweaked
PAID = 36_747            # 37,857 nominal - 1,110 on-chain fee (111 vB)
NOMINAL = 37_857


def _bip340_sign(secret, message):
    import hashlib
    tagged = lambda tag, msg: hashlib.sha256(  # noqa: E731
        hashlib.sha256(tag.encode()).digest() * 2 + msg).digest()
    point = L._point_mul(L._G, secret)
    d = secret if point[1] % 2 == 0 else L._N - secret
    pubkey = point[0].to_bytes(32, "big")
    t = bytes(a ^ b for a, b in zip(
        d.to_bytes(32, "big"), tagged("BIP0340/aux", b"\x00" * 32)))
    k0 = int.from_bytes(
        tagged("BIP0340/nonce", t + pubkey + message), "big") % L._N
    r_point = L._point_mul(L._G, k0)
    k = k0 if r_point[1] % 2 == 0 else L._N - k0
    e = int.from_bytes(tagged(
        "BIP0340/challenge",
        r_point[0].to_bytes(32, "big") + pubkey + message), "big") % L._N
    return r_point[0].to_bytes(32, "big") + \
        ((k + e * d) % L._N).to_bytes(32, "big")


def raw_release(paid=PAID, prev_txid=TXID, prev_vout=1,
                user_address=USER_TAPROOT, sequence=0xFFFFFFFF,
                signature=None, version=2, locktime=0):
    user_script = S.script_pubkey_for_address(user_address)
    sighash = S.release_sighash(
        (version, bytes.fromhex(prev_txid)[::-1], prev_vout, sequence,
         paid, user_script, locktime),
        REQUIRED, S.script_pubkey_for_address(VAULT_TAPROOT))
    if signature is None:
        signature = _bip340_sign(1, sighash)
    raw = (
        version.to_bytes(4, "little") + b"\x00\x01"
        + b"\x01" + bytes.fromhex(prev_txid)[::-1]
        + prev_vout.to_bytes(4, "little") + b"\x00"
        + sequence.to_bytes(4, "little")
        + b"\x01" + paid.to_bytes(8, "little")
        + bytes([len(user_script)]) + user_script
        + b"\x01" + bytes([len(signature)]) + signature
        + locktime.to_bytes(4, "little"))
    return raw.hex()


def validate(raw, **overrides):
    args = dict(lock_txid=TXID, lock_vout_index=1,
                vault_address=VAULT_TAPROOT, locked_sats=REQUIRED,
                user_address=USER_TAPROOT,
                expected_release_sats=NOMINAL, max_onchain_fee_sats=1_110,
                schnorr_verifier=L.bip340_verify)
    args.update(overrides)
    return S.validate_raw_release_tx(raw, **args)


class TestRawReleaseBroadcast(unittest.TestCase):
    def test_demo_release_validates_with_verified_signature(self):
        ev = validate(raw_release())
        self.assertEqual(ev["paid_sats"], PAID)
        self.assertEqual(ev["onchain_fee_sats"], 1_110)
        self.assertEqual(ev["redeem_fee_sats"], 38)
        self.assertEqual(ev["miner_fee_sats"], 1_148)
        self.assertEqual(ev["vsize"], 111)
        self.assertTrue(ev["signature_verified"])
        self.assertFalse(ev["broadcast"])

    def test_wrong_prevout_refused(self):
        with self.assertRaises(S.SignetError):
            validate(raw_release(prev_txid="cd" * 32))
        with self.assertRaises(S.SignetError):
            validate(raw_release(prev_vout=0))

    def test_wrong_destination_refused(self):
        other = _bech32_encode("tb", 1, b"\x22" * 32)
        with self.assertRaises(S.SignetError):
            validate(raw_release(user_address=other))

    def test_fee_above_cap_and_overpayment_refused(self):
        with self.assertRaises(S.SignetError):
            validate(raw_release(paid=PAID - 1))
        with self.assertRaises(S.SignetError):
            validate(raw_release(paid=NOMINAL + 1))

    def test_dust_payout_refused_boundary_validates(self):
        # A release whose fee leaves dust is non-standard to
        # relay; the floor itself validates.
        with self.assertRaises(S.SignetError):
            validate(raw_release(paid=S.MIN_VAULT_OUTPUT_SATS - 1),
                     max_onchain_fee_sats=100_000)
        ev = validate(raw_release(paid=S.MIN_VAULT_OUTPUT_SATS),
                      max_onchain_fee_sats=100_000)
        self.assertEqual(ev["paid_sats"], S.MIN_VAULT_OUTPUT_SATS)

    def test_invalid_signature_refused(self):
        with self.assertRaises(S.SignetError):
            validate(raw_release(signature=b"\x00" * 64))

    def test_rbf_sequence_and_trailing_bytes_refused(self):
        with self.assertRaises(S.SignetError):
            validate(raw_release(sequence=0xFFFFFFFD))
        with self.assertRaises(S.SignetError):
            validate(raw_release() + "00")

    def test_address_checksum_and_mainnet_refused(self):
        bad = USER_TAPROOT[:-1] + ("q" if USER_TAPROOT[-1] != "q" else "p")
        with self.assertRaises(S.SignetError):
            S.decode_signet_address(bad)
        with self.assertRaises(S.SignetError):
            S.decode_signet_address(_bech32_encode("bc", 1, b"\x11" * 32))

    def test_broadcast_posts_once_and_echo_must_match(self):
        raw = raw_release()
        seen = {}

        def opener(request, timeout=None):
            seen["url"] = request.full_url
            seen["body"] = request.data.decode()
            return io.BytesIO(validate(raw)["txid"].encode())

        ev = S.broadcast_release_tx(
            raw, TXID, 1, VAULT_TAPROOT, REQUIRED, USER_TAPROOT,
            NOMINAL, 1_110, schnorr_verifier=L.bip340_verify,
            opener=opener)
        self.assertTrue(ev["broadcast"])
        self.assertEqual(seen["url"],
                         "https://mempool.space/signet/api/tx")
        self.assertEqual(seen["body"], raw)

    def test_broadcast_refuses_mainnet_base_and_no_verifier(self):
        raw = raw_release()
        calls = []
        with self.assertRaises(S.SignetError):
            S.broadcast_release_tx(
                raw, TXID, 1, VAULT_TAPROOT, REQUIRED, USER_TAPROOT,
                NOMINAL, 1_110, schnorr_verifier=L.bip340_verify,
                opener=lambda *a, **k: calls.append(a),
                api_base="https://mempool.space/api")
        with self.assertRaises(S.SignetError):
            S.broadcast_release_tx(
                raw, TXID, 1, VAULT_TAPROOT, REQUIRED, USER_TAPROOT,
                NOMINAL, 1_110,
                opener=lambda *a, **k: calls.append(a))
        self.assertEqual(calls, [])   # refused before any network call

    def test_ledger_records_broadcast_stays_burned(self):
        ledger = L.Ledger()
        vault = ledger.propose("mSPY", 1_000, 4_750_000, NOW,
                               USER_PUBKEY, nonce_hex="00" * 16)
        vid = vault["vault_id"]
        # Isolate the broadcast recording: the raw-release fixture
        # spends the secret-1 Taproot address, which is not a
        # MuSig2 bound address, so book its lock evidence directly
        # (lock binding itself is covered in test_ledger).
        vault["state"] = "BURNED"   # mint/burn covered in test_ledger
        vault["lock_txid"] = TXID
        vault["locked_sats"] = REQUIRED
        vault["lock_evidence"] = {"vout_index": 1,
                                  "vault_address": VAULT_TAPROOT}
        book_authorisation_records(ledger, vault)
        ev = validate(raw_release())
        ev["broadcast"] = True
        ledger.record_release_broadcast(vid, ev, NOW)
        self.assertEqual(vault["state"], "BURNED")
        ledger.record_release_broadcast(vid, ev, NOW)   # idempotent
        other = dict(ev, txid="ef" * 32)
        with self.assertRaises(L.LedgerError):
            ledger.record_release_broadcast(vid, other, NOW)


# -------------------------------------- WP2b: P2WSH release broadcast

P2WSH_KEYS = sorted([bytes.fromhex(USER_PUBKEY),
                     bytes.fromhex(HP_PUBKEY)])
P2WSH_SCRIPT = (b"\x52\x21" + P2WSH_KEYS[0] + b"\x21" + P2WSH_KEYS[1]
                + b"\x52\xae")
P2WSH_VAULT = _bech32_encode(
    "tb", 0, hashlib.sha256(P2WSH_SCRIPT).digest())
P2WSH_PAID = 36_477   # 37,857 nominal - 1,380 fee (138 vB at 10)


def _der_int(value):
    chunk = value.to_bytes((value.bit_length() + 7) // 8, "big")
    if chunk[0] & 0x80:
        chunk = b"\x00" + chunk
    return b"\x02" + bytes([len(chunk)]) + chunk


def _ecdsa_sign(secret, sighash, k=0xC0FFEE):
    """Test-only ECDSA sign (fixed k, secrets 1/2 fixtures)."""
    r = S._ec_mul(S._EC_G, k)[0] % S._EC_N
    z = int.from_bytes(sighash, "big")
    s = pow(k, S._EC_N - 2, S._EC_N) * (z + r * secret) % S._EC_N
    if s > S._EC_N // 2:
        s = S._EC_N - s
    body = _der_int(r) + _der_int(s)
    return b"\x30" + bytes([len(body)]) + body + b"\x01"


def raw_p2wsh_release(paid=P2WSH_PAID, dummy=b"", script=P2WSH_SCRIPT,
                      sequence=0xFFFFFFFF, locktime=0, sigs=None,
                      prev_txid=TXID, prev_vout=1):
    user_script = S.script_pubkey_for_address(OWNER_PAYOUT_P2WPKH)
    sighash = S.p2wsh_release_sighash(
        2, bytes.fromhex(prev_txid)[::-1], prev_vout, sequence,
        paid, user_script, locktime, REQUIRED, script)
    if sigs is None:
        secret_of = {bytes.fromhex(USER_PUBKEY): 1,
                     bytes.fromhex(HP_PUBKEY): 2}
        sigs = [_ecdsa_sign(secret_of[script[2:35]], sighash),
                _ecdsa_sign(secret_of[script[36:69]], sighash,
                            k=0xBADDCAFE)]
    witness = [dummy, sigs[0], sigs[1], script]
    raw = (2).to_bytes(4, "little") + b"\x00\x01"
    raw += (b"\x01" + bytes.fromhex(prev_txid)[::-1]
            + prev_vout.to_bytes(4, "little") + b"\x00"
            + sequence.to_bytes(4, "little"))
    raw += (b"\x01" + paid.to_bytes(8, "little")
            + bytes([len(user_script)]) + user_script)
    raw += bytes([len(witness)])
    for item in witness:
        raw += bytes([len(item)]) + item
    raw += locktime.to_bytes(4, "little")
    return raw.hex()


def validate_p2wsh(raw, **overrides):
    args = dict(lock_txid=TXID, lock_vout_index=1,
                vault_address=P2WSH_VAULT, locked_sats=REQUIRED,
                user_address=OWNER_PAYOUT_P2WPKH,
                expected_release_sats=NOMINAL,
                max_onchain_fee_sats=1_380,
                expected_pubkeys=[USER_PUBKEY, HP_PUBKEY])
    args.update(overrides)
    return S.validate_raw_p2wsh_release_tx(raw, **args)


class TestRawP2wshReleaseBroadcast(unittest.TestCase):
    def test_demo_release_validates_both_signatures(self):
        ev = validate_p2wsh(raw_p2wsh_release())
        self.assertEqual(ev["kind"], "p2wsh_release")
        self.assertEqual(ev["paid_sats"], P2WSH_PAID)
        self.assertEqual(ev["onchain_fee_sats"], 1_380)
        self.assertEqual(ev["miner_fee_sats"], 1_418)
        self.assertTrue(ev["signature_verified"])
        self.assertFalse(ev["broadcast"])
        self.assertEqual(ev["script_pubkeys"],
                         [k.hex() for k in P2WSH_KEYS])

    def test_wrong_prevout_fee_and_destination_refused(self):
        with self.assertRaises(S.SignetError):
            validate_p2wsh(raw_p2wsh_release(prev_txid="cd" * 32))
        with self.assertRaises(S.SignetError):
            validate_p2wsh(raw_p2wsh_release(paid=P2WSH_PAID - 1))
        with self.assertRaises(S.SignetError):
            validate_p2wsh(raw_p2wsh_release(),
                           user_address=OTHER)

    def test_taproot_vault_and_wrong_named_keys_refused(self):
        with self.assertRaises(S.SignetError):
            validate_p2wsh(raw_p2wsh_release(),
                           vault_address=VAULT_TAPROOT)
        with self.assertRaises(S.SignetError):
            validate_p2wsh(raw_p2wsh_release(),
                           expected_pubkeys=[USER_PUBKEY, USER_PUBKEY])

    def test_dummy_script_and_signature_tampering_refused(self):
        with self.assertRaises(S.SignetError):
            validate_p2wsh(raw_p2wsh_release(dummy=b"\x00"))
        # Same keys, swapped (non-BIP-67) script order: the
        # script no longer hashes to the vault and is refused.
        swapped = (b"\x52\x21" + P2WSH_KEYS[1] + b"\x21"
                   + P2WSH_KEYS[0] + b"\x52\xae")
        with self.assertRaises(S.SignetError):
            validate_p2wsh(raw_p2wsh_release(script=swapped))
        raw = raw_p2wsh_release()
        # Flip the last sighash byte of the second signature:
        # witness layout ends ... sig2 || 0x47 script || locktime.
        pos = len(raw) - 8 - 2 * 71 - 2 - 2
        tampered = raw[:pos] + "02" + raw[pos + 2:]
        with self.assertRaises(S.SignetError):
            validate_p2wsh(tampered)

    def test_rbf_sequence_locktime_trailing_refused(self):
        with self.assertRaises(S.SignetError):
            validate_p2wsh(raw_p2wsh_release(sequence=0xFFFFFFFD))
        with self.assertRaises(S.SignetError):
            validate_p2wsh(raw_p2wsh_release(locktime=1))
        with self.assertRaises(S.SignetError):
            validate_p2wsh(raw_p2wsh_release() + "00")

    def test_broadcast_posts_once_and_refuses_mainnet_base(self):
        raw = raw_p2wsh_release()
        seen = {}

        def opener(request, timeout=None):
            seen["url"] = request.full_url
            seen["body"] = request.data.decode()
            return io.BytesIO(validate_p2wsh(raw)["txid"].encode())

        ev = S.broadcast_p2wsh_release_tx(
            raw, TXID, 1, P2WSH_VAULT, REQUIRED,
            OWNER_PAYOUT_P2WPKH, NOMINAL, 1_380,
            expected_pubkeys=[HP_PUBKEY, USER_PUBKEY], opener=opener)
        self.assertTrue(ev["broadcast"])
        self.assertEqual(seen["url"],
                         "https://mempool.space/signet/api/tx")
        self.assertEqual(seen["body"], raw)
        calls = []
        with self.assertRaises(S.SignetError):
            S.broadcast_p2wsh_release_tx(
                raw, TXID, 1, P2WSH_VAULT, REQUIRED,
                OWNER_PAYOUT_P2WPKH, NOMINAL, 1_380,
                opener=lambda *a, **k: calls.append(a),
                api_base="https://mempool.space/api")
        self.assertEqual(calls, [])


# -------------------------------------- WP2c: delay-plus-clawback broadcast

def _compressed(point):
    return (b"\x02" if point[1] % 2 == 0 else b"\x03") \
        + point[0].to_bytes(32, "big")


RECOVERY_KEY = _compressed(S._ec_mul(S._EC_G, 3))  # secret 3 fixture
STAGING_DELAY = 144
STAGING_SCRIPT = (
    b"\x63\x02\x90\x00\xb2\x75\x52\x21" + P2WSH_KEYS[0]
    + b"\x21" + P2WSH_KEYS[1] + b"\x52\xae\x67\x21"
    + RECOVERY_KEY + b"\xac\x68")
STAGING_ADDR = _bech32_encode(
    "tb", 0, hashlib.sha256(STAGING_SCRIPT).digest())
STAGING_SATS = 36_395   # trigger pays this at 10 sat/vB (150 vB)
ANCHOR_SCRIPT = (
    b"\x51" + b"".join(
        b"\x21" + k for k in sorted(
            [P2WSH_KEYS[0], P2WSH_KEYS[1], RECOVERY_KEY]))
    + b"\x53\xae")
ANCHOR_SCRIPT_PUBKEY = b"\x00\x20" + hashlib.sha256(
    ANCHOR_SCRIPT).digest()
# 173 vB at 10 sat/vB (the anchor output adds 43 vB), anchor
# carved out of the payout: 36,395 - 1,730 - 330.
CLAWBACK_PAID = 34_335
FINAL_PAID = 34_905     # 149 vB at 10 sat/vB


def raw_staging_spend(path="clawback", paid=None, sequence=None,
                      selector=None, script=STAGING_SCRIPT,
                      destination=OWNER_PAYOUT_P2WPKH, sigs=None,
                      prev_txid=TXID, anchor_sats=330,
                      anchor_script_pubkey=ANCHOR_SCRIPT_PUBKEY):
    if paid is None:
        paid = CLAWBACK_PAID if path == "clawback" else FINAL_PAID
    if sequence is None:
        sequence = 0xFFFFFFFF if path == "clawback" \
            else STAGING_DELAY
    dest_script = S.script_pubkey_for_address(destination)
    extra = [(anchor_sats, anchor_script_pubkey)] \
        if path == "clawback" and anchor_sats is not None else []
    sighash = S.p2wsh_release_sighash(
        2, bytes.fromhex(prev_txid)[::-1], 0, sequence, paid,
        dest_script, 0, STAGING_SATS, script,
        extra_outputs=extra)
    secret_of = {bytes.fromhex(USER_PUBKEY): 1,
                 bytes.fromhex(HP_PUBKEY): 2, RECOVERY_KEY: 3}
    if path == "clawback":
        if sigs is None:
            sigs = [_ecdsa_sign(3, sighash, k=0xFEED)]
        witness = [sigs[0], b"" if selector is None else selector,
                   script]
    else:
        if sigs is None:
            # Script keys sit at fixed offsets in the staging
            # script (delay push is 3 bytes in this fixture).
            sigs = [_ecdsa_sign(secret_of[script[8:41]], sighash),
                    _ecdsa_sign(secret_of[script[42:75]], sighash,
                                k=0xBADDCAFE)]
        witness = [b"", sigs[0], sigs[1],
                   b"\x01" if selector is None else selector, script]
    raw = (2).to_bytes(4, "little") + b"\x00\x01"
    raw += (b"\x01" + bytes.fromhex(prev_txid)[::-1]
            + (0).to_bytes(4, "little") + b"\x00"
            + sequence.to_bytes(4, "little"))
    outputs = [(paid, dest_script)] + extra
    raw += bytes([len(outputs)])
    for value, out_script in outputs:
        raw += (value.to_bytes(8, "little")
                + bytes([len(out_script)]) + out_script)
    raw += bytes([len(witness)])
    for item in witness:
        raw += bytes([len(item)]) + item
    raw += (0).to_bytes(4, "little")
    return raw.hex()


def validate_staging(raw, path="clawback", **overrides):
    args = dict(trigger_txid=TXID, staging_address=STAGING_ADDR,
                staging_sats=STAGING_SATS,
                destination_address=OWNER_PAYOUT_P2WPKH,
                delay_blocks=STAGING_DELAY, path=path,
                max_onchain_fee_sats=1_800,
                expected_pubkeys=[USER_PUBKEY, HP_PUBKEY],
                expected_recovery_pubkey=RECOVERY_KEY.hex())
    args.update(overrides)
    return S.validate_raw_staging_spend_tx(raw, **args)


class TestRawStagingSpendBroadcast(unittest.TestCase):
    def test_clawback_and_final_validate(self):
        ev = validate_staging(raw_staging_spend("clawback"))
        self.assertEqual(ev["kind"], "staging_clawback")
        self.assertEqual(ev["paid_sats"], CLAWBACK_PAID)
        self.assertEqual(ev["anchor_sats"], 330)
        self.assertEqual(ev["anchor_vout"], 1)
        # The fee cap judges only what miners keep: the anchor
        # is excluded from the fee.
        self.assertEqual(ev["onchain_fee_sats"], 1_730)
        self.assertEqual(ev["delay_blocks"], STAGING_DELAY)
        self.assertEqual(ev["recovery_pubkey"],
                         RECOVERY_KEY.hex())
        ev = validate_staging(raw_staging_spend("final"),
                              path="final")
        self.assertEqual(ev["kind"], "staging_final")
        self.assertEqual(ev["paid_sats"], FINAL_PAID)
        self.assertEqual(ev["anchor_sats"], 0)
        self.assertIsNone(ev["anchor_vout"])
        self.assertTrue(ev["signature_verified"])

    def test_wrong_path_shape_refused(self):
        # A clawback witness judged as final (and the reverse)
        # must not pass: the selector and sequence bind the path.
        with self.assertRaises(S.SignetError):
            validate_staging(raw_staging_spend("clawback"),
                             path="final")
        with self.assertRaises(S.SignetError):
            validate_staging(raw_staging_spend("final"),
                             path="clawback")
        with self.assertRaises(S.SignetError):
            validate_staging(
                raw_staging_spend("clawback", selector=b"\x01"))
        with self.assertRaises(S.SignetError):
            validate_staging(
                raw_staging_spend("final", selector=b""),
                path="final")
        with self.assertRaises(S.SignetError):
            validate_staging(
                raw_staging_spend("final", sequence=6),
                path="final")
        with self.assertRaises(S.SignetError):
            validate_staging(
                raw_staging_spend("clawback",
                                  sequence=STAGING_DELAY))

    def test_delay_fee_destination_and_keys_refused(self):
        with self.assertRaises(S.SignetError):
            validate_staging(raw_staging_spend(),
                             delay_blocks=143)
        with self.assertRaises(S.SignetError):
            validate_staging(raw_staging_spend(),
                             delay_blocks=5)
        with self.assertRaises(S.SignetError):
            validate_staging(raw_staging_spend(paid=CLAWBACK_PAID - 1),
                             max_onchain_fee_sats=1_300)
        with self.assertRaises(S.SignetError):
            validate_staging(raw_staging_spend(),
                             destination_address=OTHER)
        with self.assertRaises(S.SignetError):
            validate_staging(
                raw_staging_spend(),
                expected_recovery_pubkey=USER_PUBKEY)
        with self.assertRaises(S.SignetError):
            validate_staging(raw_staging_spend(prev_txid="cd" * 32))

    def test_recovery_key_equal_to_vault_key_refused(self):
        # Same script shape, but the recovery key is a vault
        # key: the clawback path collapses into one holder.
        script = (
            b"\x63\x02\x90\x00\xb2\x75\x52\x21" + P2WSH_KEYS[0]
            + b"\x21" + P2WSH_KEYS[1] + b"\x52\xae\x67\x21"
            + P2WSH_KEYS[0] + b"\xac\x68")
        addr = _bech32_encode(
            "tb", 0, hashlib.sha256(script).digest())
        with self.assertRaises(S.SignetError):
            validate_staging(
                raw_staging_spend(script=script),
                staging_address=addr,
                expected_recovery_pubkey=P2WSH_KEYS[0].hex())

    def test_nonminimal_delay_push_refused(self):
        # 144 spelled in 3 bytes instead of the minimal 2.
        script = (
            b"\x63\x03\x90\x00\x00\xb2\x75\x52\x21" + P2WSH_KEYS[0]
            + b"\x21" + P2WSH_KEYS[1] + b"\x52\xae\x67\x21"
            + RECOVERY_KEY + b"\xac\x68")
        addr = _bech32_encode(
            "tb", 0, hashlib.sha256(script).digest())
        with self.assertRaises(S.SignetError):
            validate_staging(
                raw_staging_spend(script=script),
                staging_address=addr)

    def test_trigger_is_full_lock_to_staging(self):
        # The trigger is the WP2b spend paying the staging
        # address the full lock minus its own fee, no redeem fee.
        raw = raw_p2wsh_release(paid=STAGING_SATS)
        # raw_p2wsh_release pays OWNER_PAYOUT; rebuild paying
        # staging via the same fixture shape.
        staging_script = S.script_pubkey_for_address(STAGING_ADDR)
        sighash = S.p2wsh_release_sighash(
            2, bytes.fromhex(TXID)[::-1], 1, 0xFFFFFFFF,
            STAGING_SATS, staging_script, 0, REQUIRED,
            P2WSH_SCRIPT)
        secret_of = {bytes.fromhex(USER_PUBKEY): 1,
                     bytes.fromhex(HP_PUBKEY): 2}
        sigs = [_ecdsa_sign(secret_of[P2WSH_SCRIPT[2:35]], sighash),
                _ecdsa_sign(secret_of[P2WSH_SCRIPT[36:69]], sighash,
                            k=0xBADDCAFE)]
        witness = [b"", sigs[0], sigs[1], P2WSH_SCRIPT]
        raw_bytes = (2).to_bytes(4, "little") + b"\x00\x01"
        raw_bytes += (b"\x01" + bytes.fromhex(TXID)[::-1]
                      + (1).to_bytes(4, "little") + b"\x00"
                      + (0xFFFFFFFF).to_bytes(4, "little"))
        raw_bytes += (b"\x01" + STAGING_SATS.to_bytes(8, "little")
                      + bytes([len(staging_script)])
                      + staging_script)
        raw_bytes += bytes([len(witness)])
        for item in witness:
            raw_bytes += bytes([len(item)]) + item
        raw_bytes += (0).to_bytes(4, "little")
        ev = S.validate_raw_clawback_trigger_tx(
            raw_bytes.hex(), TXID, 1, P2WSH_VAULT, REQUIRED,
            STAGING_ADDR, 1_500,
            expected_pubkeys=[USER_PUBKEY, HP_PUBKEY])
        self.assertEqual(ev["kind"], "clawback_trigger")
        self.assertEqual(ev["staging_sats"], STAGING_SATS)
        self.assertEqual(ev["redeem_fee_sats"], 0)
        # Paying anyone else is not a trigger.
        with self.assertRaises(S.SignetError):
            S.validate_raw_clawback_trigger_tx(
                raw, TXID, 1, P2WSH_VAULT, REQUIRED,
                STAGING_ADDR, 1_500)

    def test_clawback_anchor_judged_exactly(self):
        # No anchor: the bump hook is gone, a stuck clawback
        # cannot be fee-bumped while the delay runs out.
        with self.assertRaises(S.SignetError):
            validate_staging(raw_staging_spend(anchor_sats=None))
        # Wrong value: dust below 330, a tax above it.
        for bad in (329, 331):
            with self.assertRaises(S.SignetError):
                validate_staging(
                    raw_staging_spend(anchor_sats=bad))
        # Anchor paying someone else's script: the bump hook
        # must belong to the three holders.
        foreign = b"\x00\x20" + hashlib.sha256(
            b"\x51").digest()
        with self.assertRaises(S.SignetError):
            validate_staging(raw_staging_spend(
                anchor_script_pubkey=foreign))

    def test_broadcast_posts_once_and_refuses_mainnet_base(self):
        raw = raw_staging_spend("clawback")
        seen = {}

        def opener(request, timeout=None):
            seen["url"] = request.full_url
            seen["body"] = request.data.decode()
            return io.BytesIO(validate_staging(raw)["txid"].encode())

        ev = S.broadcast_staging_spend_tx(
            raw, TXID, STAGING_ADDR, STAGING_SATS,
            OWNER_PAYOUT_P2WPKH, STAGING_DELAY, "clawback",
            1_800, opener=opener)
        self.assertTrue(ev["broadcast"])
        self.assertEqual(seen["url"],
                         "https://mempool.space/signet/api/tx")
        self.assertEqual(seen["body"], raw)
        calls = []
        with self.assertRaises(S.SignetError):
            S.broadcast_staging_spend_tx(
                raw, TXID, STAGING_ADDR, STAGING_SATS,
                OWNER_PAYOUT_P2WPKH, STAGING_DELAY, "clawback",
                1_800, opener=lambda *a, **k: calls.append(a),
                api_base="https://mempool.space/api")
        self.assertEqual(calls, [])


# ------------------------------------------------- WP4 slice 2e: lock broadcast

def raw_lock(locked=REQUIRED, vault_address=VAULT_TAPROOT,
             change=62_105, sequence=0xFFFFFFFE, witness=b"\x30" * 71,
             extra_vault_output=False, duplicate_input=False,
             coinbase_input=False, zero_output=False):
    vault_script = S.script_pubkey_for_address(vault_address)
    change_script = S.script_pubkey_for_address(OTHER)
    prev = b"\x00" * 32 if coinbase_input else bytes.fromhex(TXID)[::-1]
    inputs = [(prev, 0), (prev, 0)] if duplicate_input else [(prev, 0)]
    outputs = [(change, change_script), (locked, vault_script)]
    if extra_vault_output:
        outputs.append((locked, vault_script))
    if zero_output:
        outputs.append((0, b"\x6a\x04test"))
    raw = (2).to_bytes(4, "little") + b"\x00\x01"
    raw += bytes([len(inputs)])
    for prev_txid, prev_vout in inputs:
        raw += (prev_txid + prev_vout.to_bytes(4, "little") + b"\x00"
                + sequence.to_bytes(4, "little"))
    raw += bytes([len(outputs)])
    for value, script in outputs:
        raw += (value.to_bytes(8, "little")
                + bytes([len(script)]) + script)
    for _ in inputs:
        raw += b"\x01" + bytes([len(witness)]) + witness
    raw += (0).to_bytes(4, "little")
    return raw.hex()


REFUND_LOCKTIME = 1_893_456_000  # 2030-01-01, timestamp-form


def raw_refund(paid=REQUIRED - 1_110, sequence=0xFFFFFFFE,
               locktime=REFUND_LOCKTIME, **kw):
    return raw_release(paid=paid, sequence=sequence,
                       locktime=locktime, **kw)


def validate_refund(raw, **overrides):
    args = dict(lock_txid=TXID, lock_vout_index=1,
                vault_address=VAULT_TAPROOT, locked_sats=REQUIRED,
                user_address=USER_TAPROOT,
                expected_locktime_unix=REFUND_LOCKTIME,
                max_onchain_fee_sats=1_110,
                schnorr_verifier=L.bip340_verify)
    args.update(overrides)
    return S.validate_raw_refund_tx(raw, **args)


class TestRawRefundValidation(unittest.TestCase):
    """Pre-signed timelocked refund (research/sota-dlc.md R3)."""

    def test_demo_refund_validates_full_lock_no_redeem_fee(self):
        ev = validate_refund(raw_refund())
        self.assertEqual(ev["kind"], "refund")
        self.assertEqual(ev["locktime_unix"], REFUND_LOCKTIME)
        self.assertEqual(ev["paid_sats"], REQUIRED - 1_110)
        self.assertEqual(ev["redeem_fee_sats"], 0)
        self.assertEqual(ev["onchain_fee_sats"], 1_110)
        self.assertEqual(ev["miner_fee_sats"], 1_110)
        self.assertTrue(ev["signature_verified"])
        self.assertFalse(ev["broadcast"])

    def test_release_shape_is_not_a_refund(self):
        # Locktime 0 / sequence MAX is the cooperative release;
        # accepting it as a refund would erase the timelock.
        with self.assertRaises(S.SignetError):
            validate_refund(raw_release())
        with self.assertRaises(S.SignetError):
            validate_refund(raw_refund(sequence=0xFFFFFFFF))
        with self.assertRaises(S.SignetError):
            validate_refund(raw_refund(locktime=REFUND_LOCKTIME - 86_400))

    def test_height_form_locktime_refused_before_parsing(self):
        for bad in (0, 334_758, S.MIN_TIMESTAMP_LOCKTIME - 1):
            with self.assertRaises(S.SignetError):
                validate_refund(raw_refund(),
                                expected_locktime_unix=bad)

    def test_fee_above_cap_and_overpayment_refused(self):
        with self.assertRaises(S.SignetError):
            validate_refund(raw_refund(paid=REQUIRED - 1_111))
        with self.assertRaises(S.SignetError):
            validate_refund(raw_refund(paid=REQUIRED + 1))


REFUND_TXID = "34" * 32
REFUND_PAID = REQUIRED - 990   # full lock minus the recorded fee


def refund_tx(paid=REFUND_PAID, user=OWNER_PAYOUT_P2WPKH,
              lock_txid=TXID, lock_vout=1, prevout_value=REQUIRED,
              prevout_address=BOUND_VAULT, confirmed=True,
              block_height=TIP - 1, txid=REFUND_TXID,
              locktime=NOW + 7 * 86_400, sequence=0xFFFFFFFE):
    tx = release_tx(paid=paid, user=user, lock_txid=lock_txid,
                    lock_vout=lock_vout, prevout_value=prevout_value,
                    prevout_address=prevout_address,
                    confirmed=confirmed, block_height=block_height,
                    txid=txid)
    tx["locktime"] = locktime
    tx["vin"][0]["sequence"] = sequence
    return tx


def verify_refund(tx, **over):
    args = dict(lock_txid=TXID, lock_vout_index=1,
                vault_address=BOUND_VAULT, locked_sats=REQUIRED,
                user_address=OWNER_PAYOUT_P2WPKH,
                expected_locktime_unix=NOW + 7 * 86_400,
                max_onchain_fee_sats=MAX_FEE)
    args.update(over)
    return S.verify_refund_tx(tx, TIP, **args)


class TestRefundSettlement(unittest.TestCase):
    """R3 third slice: broadcast at maturity + chain settlement.

    Regression: the refund could be recorded and required before
    funding, but nothing could broadcast it or book its
    confirmation -- a stalled pre-mint vault stayed LOCKED in the
    ledger forever, even after the user recovered the collateral.
    """

    def _locked_vault(self, led):
        vault = led.propose("mSPY", 1_000, 4_750_000, NOW,
                            USER_PUBKEY, hp_pubkey_hex=HP_PUBKEY)
        record_refund_for(led, vault, TXID, 1)
        led.lock_verified(
            vault["vault_id"],
            S.verify_lock_tx(lock_tx(address=BOUND_VAULT), TIP,
                             BOUND_VAULT, REQUIRED),
            NOW)
        return vault

    def test_chain_refund_verifies_full_lock_no_redeem_fee(self):
        ev = verify_refund(refund_tx(), expected_txid=REFUND_TXID)
        self.assertEqual(ev["kind"], "refund")
        self.assertEqual(ev["paid_sats"], REFUND_PAID)
        self.assertEqual(ev["redeem_fee_sats"], 0)
        self.assertEqual(ev["miner_fee_sats"], 990)
        self.assertEqual(ev["confirmations"], 2)

    def test_release_shape_and_wrong_timelock_refused_on_chain(self):
        # Locktime 0 / sequence MAX is the cooperative release;
        # booking it as a refund would erase the timelock.
        for tx in (refund_tx(locktime=0),
                   refund_tx(sequence=0xFFFFFFFF),
                   refund_tx(locktime=NOW + 6 * 86_400),
                   refund_tx(paid=REQUIRED + 1),
                   refund_tx(paid=REQUIRED - MAX_FEE - 1),
                   refund_tx(confirmed=False)):
            with self.assertRaises(S.SignetError):
                verify_refund(tx)

    def test_fetch_refund_end_to_end_offline(self):
        raw = raw_refund()
        txid = S.parse_raw_tx(raw)["txid"]
        proof, header, block_hash = synthetic_block(
            [txid], pos=0, height=TIP - 1)
        tx = json_matching_raw(raw, {
            "confirmed": True, "block_height": TIP - 1,
            "block_hash": block_hash})
        tx["vin"][0]["prevout"] = {
            "scriptpubkey_address": VAULT_TAPROOT,
            "scriptpubkey_type": "v1_p2tr", "value": REQUIRED}
        ev = S.fetch_refund_evidence(
            txid, TXID, 1, VAULT_TAPROOT, REQUIRED,
            OWNER_PAYOUT_P2TR, REFUND_LOCKTIME, MAX_FEE,
            opener=chain_opener(tx, proof, header, block_hash,
                                raw_hex=raw))
        self.assertEqual(ev["paid_sats"], REQUIRED - MAX_FEE)
        self.assertTrue(ev["merkle_proof"]["proof_verified"])
        self.assertTrue(ev["raw_tx"]["contents_verified"])

    def test_broadcast_refuses_immature_before_network(self):
        raw = raw_refund()
        calls = []
        with self.assertRaises(S.SignetError):
            S.broadcast_refund_tx(
                raw, TXID, 1, VAULT_TAPROOT, REQUIRED, USER_TAPROOT,
                REFUND_LOCKTIME, 1_110, REFUND_LOCKTIME - 1,
                schnorr_verifier=L.bip340_verify,
                opener=lambda *a, **k: calls.append(a))
        self.assertEqual(calls, [])
        # At maturity it posts once and the echo must match.
        seen = {}

        def opener(request, timeout=None):
            seen["url"] = request.full_url
            return io.BytesIO(validate_refund(raw)["txid"].encode())

        ev = S.broadcast_refund_tx(
            raw, TXID, 1, VAULT_TAPROOT, REQUIRED, USER_TAPROOT,
            REFUND_LOCKTIME, 1_110, REFUND_LOCKTIME,
            schnorr_verifier=L.bip340_verify, opener=opener)
        self.assertTrue(ev["broadcast"])
        self.assertEqual(seen["url"],
                         "https://mempool.space/signet/api/tx")

    def test_ledger_settles_locked_to_refunded_supply_untouched(self):
        led = L.Ledger()
        vault = self._locked_vault(led)
        out = led.refund_verified(
            vault["vault_id"], verify_refund(refund_tx()),
            NOW + 7 * 86_400)
        self.assertEqual(out["state"], "REFUNDED")
        self.assertEqual(out["refunded_sats"], REFUND_PAID)
        self.assertTrue(out["refund_chain_verified"])
        self.assertEqual(led.status()["synthetic_supply_cents"], 0)
        # Terminal: no longer flagged as a matured open vault.
        self.assertEqual(
            led.status(now_unix=NOW + 8 * 86_400)
            ["refund_matured_open_vaults"], [])

    def test_different_spend_than_recorded_refund_refused(self):
        led = L.Ledger()
        vault = self._locked_vault(led)
        ev = verify_refund(refund_tx(txid="56" * 32))
        with self.assertRaises(L.LedgerError):
            led.refund_verified(vault["vault_id"], ev,
                                NOW + 7 * 86_400)
        self.assertEqual(vault["state"], "LOCKED")

    def test_minted_vault_refund_is_incident_not_clean_close(self):
        led = L.Ledger()
        vault = self._locked_vault(led)
        vault["state"] = "MINTED"   # mint covered in test_ledger
        with self.assertRaises(L.LedgerError):
            led.refund_verified(
                vault["vault_id"], verify_refund(refund_tx()),
                NOW + 7 * 86_400)
        self.assertEqual(vault["state"], "MINTED")

    def test_ledger_records_broadcast_stays_locked(self):
        led = L.Ledger()
        vault = self._locked_vault(led)
        ev = dict(vault["refund_evidence"], broadcast=True)
        with self.assertRaises(L.LedgerError):
            led.record_refund_broadcast(vault["vault_id"], ev, NOW)
        led.record_refund_broadcast(
            vault["vault_id"], ev, NOW + 7 * 86_400)
        self.assertEqual(vault["state"], "LOCKED")
        led.record_refund_broadcast(
            vault["vault_id"], ev, NOW + 7 * 86_400)  # idempotent


class TestRawLockBroadcast(unittest.TestCase):
    def test_demo_lock_validates(self):
        ev = S.validate_raw_lock_tx(raw_lock(), VAULT_TAPROOT, REQUIRED)
        self.assertEqual(ev["locked_sats"], REQUIRED)
        self.assertEqual(ev["vout_index"], 1)
        self.assertEqual(ev["change_sats"], 62_105)
        self.assertFalse(ev["rbf_signaling"])
        self.assertFalse(ev["signatures_verified"])  # prevouts unknown
        self.assertFalse(ev["broadcast"])

    def test_p2wsh_vault_accepted_p2wpkh_vault_refused(self):
        p2wsh = _bech32_encode("tb", 0, b"\x33" * 32)
        ev = S.validate_raw_lock_tx(
            raw_lock(vault_address=p2wsh), p2wsh, REQUIRED)
        self.assertEqual(ev["locked_sats"], REQUIRED)
        with self.assertRaises(S.SignetError):
            S.validate_raw_lock_tx(raw_lock(vault_address=OTHER),
                                   OTHER, REQUIRED)

    def test_split_underpaid_and_wrong_destination_refused(self):
        with self.assertRaises(S.SignetError):
            S.validate_raw_lock_tx(
                raw_lock(extra_vault_output=True), VAULT_TAPROOT, REQUIRED)
        with self.assertRaises(S.SignetError):
            S.validate_raw_lock_tx(
                raw_lock(locked=REQUIRED - 1), VAULT_TAPROOT, REQUIRED)
        other = _bech32_encode("tb", 1, b"\x22" * 32)
        with self.assertRaises(S.SignetError):
            S.validate_raw_lock_tx(raw_lock(), other, REQUIRED)

    def test_unsigned_duplicate_coinbase_zero_and_trailing_refused(self):
        for raw in (raw_lock(witness=b""),
                    raw_lock(duplicate_input=True),
                    raw_lock(coinbase_input=True),
                    raw_lock(zero_output=True),
                    raw_lock() + "00"):
            with self.assertRaises(S.SignetError):
                S.validate_raw_lock_tx(raw, VAULT_TAPROOT, REQUIRED)

    def test_dust_lock_refused_boundary_validates(self):
        with self.assertRaises(S.SignetError):
            S.validate_raw_lock_tx(
                raw_lock(locked=S.MIN_VAULT_OUTPUT_SATS - 1),
                VAULT_TAPROOT, S.MIN_VAULT_OUTPUT_SATS - 1)
        ev = S.validate_raw_lock_tx(
            raw_lock(locked=S.MIN_VAULT_OUTPUT_SATS),
            VAULT_TAPROOT, S.MIN_VAULT_OUTPUT_SATS)
        self.assertEqual(ev["locked_sats"], S.MIN_VAULT_OUTPUT_SATS)

    def test_rbf_signal_recorded_not_trusted(self):
        ev = S.validate_raw_lock_tx(
            raw_lock(sequence=0xFFFFFFFD), VAULT_TAPROOT, REQUIRED)
        self.assertTrue(ev["rbf_signaling"])

    def test_broadcast_posts_once_and_echo_must_match(self):
        raw = raw_lock()
        seen = {}

        def opener(request, timeout=None):
            seen["url"] = request.full_url
            seen["body"] = request.data.decode()
            txid = S.validate_raw_lock_tx(
                raw, VAULT_TAPROOT, REQUIRED)["txid"]
            return io.BytesIO(txid.encode())

        ev = S.broadcast_lock_tx(raw, VAULT_TAPROOT, REQUIRED,
                                 opener=opener)
        self.assertTrue(ev["broadcast"])
        self.assertEqual(seen["url"],
                         "https://mempool.space/signet/api/tx")
        self.assertEqual(seen["body"], raw)
        with self.assertRaises(S.SignetError):
            S.broadcast_lock_tx(
                raw, VAULT_TAPROOT, REQUIRED,
                opener=lambda *a, **k: io.BytesIO(b"ef" * 32))

    def test_broadcast_refuses_mainnet_base_pre_network(self):
        calls = []
        with self.assertRaises(S.SignetError):
            S.broadcast_lock_tx(
                raw_lock(), VAULT_TAPROOT, REQUIRED,
                opener=lambda *a, **k: calls.append(a),
                api_base="https://mempool.space/api")
        self.assertEqual(calls, [])

    def _http_error_opener(self, code, body):
        import urllib.error

        def opener(request, timeout=None):
            raise urllib.error.HTTPError(
                request.full_url, code, "Bad Request", {},
                io.BytesIO(body))
        return opener

    def test_rebroadcast_already_known_records_broadcast(self):
        # Re-sending the same signed lock after an unknown-outcome
        # POST is the documented resolution, but Core answers a
        # tx it already has with HTTP 400 (mempool:
        # txn-already-in-mempool; confirmed: RPC -27). That used
        # to surface as unknown forever, body discarded.
        for body in (
                b'sendrawtransaction RPC error: {"code":-26,'
                b'"message":"txn-already-in-mempool"}',
                b'sendrawtransaction RPC error: {"code":-27,'
                b'"message":"Transaction outputs already in '
                b'utxo set"}',
                b"txn-already-known",
                b"Transaction already in block chain"):
            ev = S.broadcast_lock_tx(
                raw_lock(), VAULT_TAPROOT, REQUIRED,
                opener=self._http_error_opener(400, body),
                api_base="https://blockstream.info/signet/api")
            self.assertTrue(ev["broadcast"])
            self.assertEqual(ev["source"],
                             "blockstream.info-signet")

    def test_definitive_rejection_stays_unknown_with_reason(self):
        # A real rejection is still an unknown outcome (a proxy
        # could answer after acceptance), but the node's reason
        # must reach the operator, not a bare "HTTP Error 400";
        # and an already-known text on a non-400 answer (a 5xx
        # proxy page quoting it) records nothing.
        with self.assertRaises(
                S.SignetBroadcastUnknownError) as caught:
            S.broadcast_lock_tx(
                raw_lock(), VAULT_TAPROOT, REQUIRED,
                opener=self._http_error_opener(
                    400, b'sendrawtransaction RPC error: '
                    b'{"code":-26,"message":'
                    b'"bad-txns-inputs-missingorspent"}'))
        self.assertIn("bad-txns-inputs-missingorspent",
                      str(caught.exception))
        with self.assertRaises(S.SignetBroadcastUnknownError):
            S.broadcast_lock_tx(
                raw_lock(), VAULT_TAPROOT, REQUIRED,
                opener=self._http_error_opener(
                    502, b"txn-already-in-mempool"))

    def test_already_known_behind_long_error_prefix(self):
        # The marker search must cover the whole capped error
        # body, not a 300-char display snippet, and an oversized
        # body is truncated at the cap instead of refused: a long
        # proxy/HTML prefix before Core's already-known answer
        # used to hide it (outcome-unknown forever), and a body
        # past the 4 KiB cap discarded the answer entirely.
        for body in (
                b"x" * 400 + b" txn-already-in-mempool",
                b"x" * 4_000 + b" txn-already-known"
                + b" y" * 2_000):
            ev = S.broadcast_lock_tx(
                raw_lock(), VAULT_TAPROOT, REQUIRED,
                opener=self._http_error_opener(400, body),
                api_base="https://blockstream.info/signet/api")
            self.assertTrue(ev["broadcast"])
        # A definitive rejection behind a long prefix still
        # reports only a bounded snippet to the operator.
        with self.assertRaises(
                S.SignetBroadcastUnknownError) as caught:
            S.broadcast_lock_tx(
                raw_lock(), VAULT_TAPROOT, REQUIRED,
                opener=self._http_error_opener(
                    400, b"z" * 2_000
                    + b" bad-txns-inputs-missingorspent"))
        self.assertLess(len(str(caught.exception)), 600)

    def test_unknown_tx_404_names_the_state_not_a_bare_error(self):
        # *-chain before the broadcast lands (or before this API
        # sees it) is an expected WP5 state, but Esplora's 404
        # surfaced as a bare "HTTP Error 404" -- indistinguishable
        # from a broken endpoint, inviting the one dangerous move
        # (signing a replacement). The refusal must name the
        # state and the safe resolution, and stay fail-closed.
        txid = "ab" * 32
        with self.assertRaises(S.SignetError) as caught:
            S.fetch_lock_evidence(
                txid, VAULT_TAPROOT, REQUIRED,
                opener=self._http_error_opener(
                    404, b"Transaction not found"))
        message = str(caught.exception)
        self.assertIn("does not know tx " + txid, message)
        self.assertIn("do not sign a replacement", message)
        # The mint-time unspent re-check gets the same naming,
        # with advice that fits a booked lock.
        with self.assertRaises(S.SignetError) as caught:
            S.fetch_lock_unspent_evidence(
                txid, 0,
                opener=self._http_error_opener(
                    404, b"Transaction not found"))
        self.assertIn("does not know tx " + txid,
                      str(caught.exception))
        self.assertIn("cannot be re-checked",
                      str(caught.exception))
        # A non-404 tx lookup and a 404 on the tip endpoint keep
        # the generic message: a broken endpoint must never be
        # mislabelled as an unknown transaction.
        with self.assertRaises(S.SignetError) as caught:
            S.fetch_lock_evidence(
                txid, VAULT_TAPROOT, REQUIRED,
                opener=self._http_error_opener(500, b"boom"))
        self.assertNotIn("does not know tx",
                         str(caught.exception))

        def tip_404(request, timeout=None):
            if request.full_url.endswith("/blocks/tip/height"):
                raise urllib.error.HTTPError(
                    request.full_url, 404, "Not Found", {},
                    io.BytesIO(b"nope"))
            return io.BytesIO(b"{}")

        with self.assertRaises(S.SignetError) as caught:
            S.fetch_lock_evidence(
                txid, VAULT_TAPROOT, REQUIRED, opener=tip_404)
        self.assertNotIn("does not know tx",
                         str(caught.exception))

    def test_later_tx_lookups_404_name_the_state_too(self):
        # The first lookup naming the state is not enough: each
        # flow asks the API about the same tx again (raw hex
        # after the tx JSON, status after the outspend, the
        # Merkle proof after confirmation), and a 404 on those
        # later legs surfaced as the same bare "HTTP Error 404"
        # (reproduced) -- the operator mid-resolution could not
        # tell an inconsistent API view from a broken endpoint.
        # Every tx-scoped lookup now names the state, with
        # advice that fits the leg, still fail-closed.
        txid = "ab" * 32

        def hex_404(request, timeout=None):
            url = request.full_url
            if url.endswith("/blocks/tip/height"):
                return io.BytesIO(str(TIP).encode())
            if url.endswith("/hex"):
                raise urllib.error.HTTPError(
                    url, 404, "Not Found", {},
                    io.BytesIO(b"Transaction not found"))
            return io.BytesIO(b"{}")

        with self.assertRaises(S.SignetError) as caught:
            S.fetch_lock_evidence(
                txid, VAULT_TAPROOT, REQUIRED, opener=hex_404)
        message = str(caught.exception)
        self.assertIn("does not know tx " + txid, message)
        self.assertIn("inconsistent API views", message)
        self.assertIn("do not sign a replacement", message)

        def status_404(request, timeout=None):
            url = request.full_url
            if "/outspend/" in url:
                return io.BytesIO(
                    json.dumps({"spent": False}).encode())
            raise urllib.error.HTTPError(
                url, 404, "Not Found", {},
                io.BytesIO(b"Transaction not found"))

        with self.assertRaises(S.SignetError) as caught:
            S.fetch_lock_unspent_evidence(
                txid, 0, opener=status_404)
        message = str(caught.exception)
        self.assertIn("does not know tx " + txid, message)
        self.assertIn("cannot be re-checked", message)

        with self.assertRaises(S.SignetError) as caught:
            S.fetch_merkle_proof_evidence(
                txid,
                opener=self._http_error_opener(
                    404, b"Transaction not found"))
        message = str(caught.exception)
        self.assertIn("does not know tx " + txid, message)
        self.assertIn("cannot be proven", message)

    def _proposed(self):
        ledger = L.Ledger()
        vault = ledger.propose("mSPY", 1_000, 4_750_000, NOW,
                               USER_PUBKEY, nonce_hex="00" * 16,
                               hp_pubkey_hex=HP_PUBKEY)
        return ledger, vault

    def test_ledger_records_broadcast_stays_proposed(self):
        ledger, vault = self._proposed()
        ev = S.validate_raw_lock_tx(
            raw_lock(vault_address=BOUND_VAULT), BOUND_VAULT, REQUIRED)
        ev["broadcast"] = True
        record_refund_for(ledger, vault, ev["txid"], ev["vout_index"],
                          ev["locked_sats"])
        ledger.record_lock_broadcast(vault["vault_id"], ev, NOW)
        self.assertEqual(vault["state"], "PROPOSED")
        ledger.record_lock_broadcast(vault["vault_id"], ev, NOW)
        with self.assertRaises(L.LedgerError):
            ledger.record_lock_broadcast(
                vault["vault_id"], dict(ev, txid="ef" * 32), NOW)

    def test_lock_verified_must_match_broadcast(self):
        ledger, vault = self._proposed()
        vid = vault["vault_id"]
        ev = S.validate_raw_lock_tx(
            raw_lock(vault_address=BOUND_VAULT), BOUND_VAULT, REQUIRED)
        ev["broadcast"] = True
        record_refund_for(ledger, vault, ev["txid"], ev["vout_index"],
                          ev["locked_sats"])
        ledger.record_lock_broadcast(vid, ev, NOW)
        # A different confirmed funding tx (replacement) is refused.
        other = S.verify_lock_tx(
            lock_tx(address=BOUND_VAULT), TIP, BOUND_VAULT,
            REQUIRED, expected_txid=TXID)
        with self.assertRaises(L.LedgerError):
            ledger.lock_verified(vid, other, NOW)
        self.assertEqual(vault["state"], "PROPOSED")
        with self.assertRaises(L.LedgerError):
            ledger.lock(vid, TXID, REQUIRED, 3, NOW)
        # The broadcast tx itself, confirmed, locks the vault.
        confirmed = S.verify_lock_tx(
            lock_tx(address=BOUND_VAULT, txid=ev["txid"]), TIP,
            BOUND_VAULT, REQUIRED, expected_txid=ev["txid"])
        out = ledger.lock_verified(vid, confirmed, NOW)
        self.assertEqual(out["state"], "LOCKED")
        self.assertEqual(out["lock_txid"], ev["txid"])


# ------------------------------------------------- seized collateral

SEIZURE_TXID = "56" * 32
FUND = "tb1qfcd449mq4jzglm9ess9ykqjhua4f7npzrymrmd"


def seizure_tx(outputs=None, locktime=0, **over):
    tx = release_tx(txid=SEIZURE_TXID, **over)
    tx["locktime"] = locktime
    if outputs is not None:
        def script_type(address):
            try:
                return S._script_type_for(
                    *S.decode_signet_address(address))
            except S.SignetError:
                return "v0_p2wpkh"
        tx["vout"] = [{"scriptpubkey_address": address,
                       "scriptpubkey_type": script_type(address),
                       "value": value}
                      for address, value in outputs]
    return tx


def verify_seizure(tx, **over):
    args = dict(lock_txid=TXID, lock_vout_index=1, vault_address=VAULT,
                locked_sats=REQUIRED, max_onchain_fee_sats=MAX_FEE)
    args.update(over)
    return S.verify_seizure_tx(tx, TIP, **args)


def raw_seizure(outputs=None, prev_txid=TXID, prev_vout=1,
                sequence=0xFFFFFFFF, locktime=0, signature=None):
    """Signed cooperative seizure spending the secret-1 vault.

    Default split: 5,000 to FUND, residual to the owner payout;
    two P2WPKH outputs = 130 vB, fee 1,300 at 10 sat/vB, so the
    residual is REQUIRED - 5,000 - 1,300.
    """
    if outputs is None:
        outputs = [(FUND, 5_000),
                   (OWNER_PAYOUT_P2WPKH, REQUIRED - 5_000 - 1_300)]
    scripts = [(value, S.script_pubkey_for_address(address))
               for address, value in outputs]
    sighash = S.vault_spend_sighash(
        2, bytes.fromhex(prev_txid)[::-1], prev_vout, sequence,
        scripts, locktime, REQUIRED,
        S.script_pubkey_for_address(VAULT_TAPROOT))
    if signature is None:
        signature = _bip340_sign(1, sighash)
    raw = (
        (2).to_bytes(4, "little") + b"\x00\x01"
        + b"\x01" + bytes.fromhex(prev_txid)[::-1]
        + prev_vout.to_bytes(4, "little") + b"\x00"
        + sequence.to_bytes(4, "little")
        + bytes([len(scripts)])
        + b"".join(value.to_bytes(8, "little")
                   + bytes([len(script)]) + script
                   for value, script in scripts)
        + b"\x01" + bytes([len(signature)]) + signature
        + locktime.to_bytes(4, "little"))
    return raw.hex()


def validate_seizure(raw, **overrides):
    args = dict(lock_txid=TXID, lock_vout_index=1,
                vault_address=VAULT_TAPROOT, locked_sats=REQUIRED,
                schnorr_verifier=L.bip340_verify)
    args.update(overrides)
    return S.validate_raw_seizure_tx(raw, **args)


class TestRawSeizureBroadcast(unittest.TestCase):
    """Cooperative seizure signing/broadcast: until this path
    existed the unsettled flag could only clear via an
    externally crafted tx -- nothing in the prototype could
    build, sign, validate or send the disposition."""

    def test_split_seizure_validates_with_verified_signature(self):
        ev = validate_seizure(raw_seizure())
        self.assertEqual(ev["kind"], "seizure")
        self.assertEqual(ev["outputs"], [
            {"address": FUND, "sats": 5_000},
            {"address": OWNER_PAYOUT_P2WPKH,
             "sats": REQUIRED - 6_300}])
        self.assertEqual(ev["seized_sats"], REQUIRED - 1_300)
        self.assertEqual(ev["miner_fee_sats"], 1_300)
        self.assertEqual(ev["vsize"], 130)
        self.assertTrue(ev["signature_verified"])
        self.assertFalse(ev["broadcast"])

    def test_refund_shape_vault_output_and_wrong_utxo_refused(self):
        # Timelocked / locktime-enabled sequence = refund shape.
        with self.assertRaises(S.SignetError):
            validate_seizure(raw_seizure(locktime=NOW + 86_400))
        with self.assertRaises(S.SignetError):
            validate_seizure(raw_seizure(sequence=0xFFFFFFFE))
        # Paying the vault itself is not a disposition.
        with self.assertRaises(S.SignetError):
            validate_seizure(raw_seizure(
                outputs=[(VAULT_TAPROOT, REQUIRED - 990)]))
        with self.assertRaises(S.SignetError):
            validate_seizure(raw_seizure(prev_txid="cd" * 32))
        with self.assertRaises(S.SignetError):
            validate_seizure(raw_seizure(signature=b"\x00" * 64))

    def test_fee_cap_default_is_rate_times_vsize(self):
        # Fee 1,301 on a 130 vB tx exceeds the default
        # 10 sat/vB cap; an explicit higher cap admits it.
        raw = raw_seizure(outputs=[
            (FUND, 5_000),
            (OWNER_PAYOUT_P2WPKH, REQUIRED - 5_000 - 1_301)])
        with self.assertRaises(S.SignetError):
            validate_seizure(raw)
        ev = validate_seizure(raw, max_onchain_fee_sats=2_000)
        self.assertEqual(ev["miner_fee_sats"], 1_301)
        # Outputs above the lock are refused at any cap.
        with self.assertRaises(S.SignetError):
            validate_seizure(
                raw_seizure(outputs=[(FUND, REQUIRED + 1)]),
                max_onchain_fee_sats=10 ** 9)

    def test_broadcast_posts_once_and_echo_must_match(self):
        raw = raw_seizure()
        seen = {}

        def opener(request, timeout=None):
            seen["url"] = request.full_url
            seen["body"] = request.data.decode()
            return io.BytesIO(validate_seizure(raw)["txid"].encode())

        ev = S.broadcast_seizure_tx(
            raw, TXID, 1, VAULT_TAPROOT, REQUIRED,
            schnorr_verifier=L.bip340_verify, opener=opener)
        self.assertTrue(ev["broadcast"])
        self.assertEqual(seen["url"],
                         "https://mempool.space/signet/api/tx")
        self.assertEqual(seen["body"], raw)
        # Fail-closed: no verifier / mainnet base, no network.
        calls = []
        with self.assertRaises(S.SignetError):
            S.broadcast_seizure_tx(
                raw, TXID, 1, VAULT_TAPROOT, REQUIRED,
                opener=lambda *a, **k: calls.append(a))
        with self.assertRaises(S.SignetError):
            S.broadcast_seizure_tx(
                raw, TXID, 1, VAULT_TAPROOT, REQUIRED,
                schnorr_verifier=L.bip340_verify,
                opener=lambda *a, **k: calls.append(a),
                api_base="https://mempool.space/api")
        self.assertEqual(calls, [])


class TestVerifySeizureTx(unittest.TestCase):
    """Disposition of a liquidated vault's lock UTXO: outputs are
    recorded verbatim (destination policy unsettled), but the
    spend must be this vault's lock, untimelocked, fee-capped,
    and must actually leave the vault."""

    def test_split_outputs_verify_verbatim(self):
        ev = verify_seizure(seizure_tx(outputs=[
            (FUND, REQUIRED - 5_990),
            (OWNER_PAYOUT_P2WPKH, 5_000)]),
            expected_txid=SEIZURE_TXID)
        self.assertEqual(ev["kind"], "seizure")
        self.assertEqual(ev["seized_sats"], REQUIRED - 990)
        self.assertEqual(ev["miner_fee_sats"], 990)
        self.assertEqual(ev["outputs"], [
            {"address": FUND, "sats": REQUIRED - 5_990},
            {"address": OWNER_PAYOUT_P2WPKH, "sats": 5_000}])
        self.assertEqual(ev["confirmations"], 2)

    def test_refund_shape_and_vault_output_refused(self):
        # Timelocked spend = the pre-signed refund shape, never a
        # seizure (booking it would launder double recovery).
        with self.assertRaises(S.SignetError):
            verify_seizure(seizure_tx(
                outputs=[(OWNER_PAYOUT_P2WPKH, REQUIRED - 990)],
                locktime=NOW + 7 * 86_400))
        # Paying the vault itself is not a disposition.
        with self.assertRaises(S.SignetError):
            verify_seizure(seizure_tx(
                outputs=[(VAULT, REQUIRED - 990)]))

    def test_sequence_must_spell_the_seizure(self):
        # The raw seizure shape is sequence MAX; the JSON leg
        # judged locktime only, so the refund's locktime-enabled
        # sequence (timelock zeroed), an RBF signal, and non-int
        # spellings all booked cleanly (reproduced 2026-12-15).
        for sequence in (0xFFFFFFFE, 0, -1, "max", True):
            tx = seizure_tx(outputs=[(FUND, REQUIRED - 990)])
            tx["vin"][0]["sequence"] = sequence
            with self.assertRaises(S.SignetError):
                verify_seizure(tx)
        tx = seizure_tx(outputs=[(FUND, REQUIRED - 990)])
        tx["vin"][0]["sequence"] = 0xFFFFFFFF
        self.assertEqual(verify_seizure(tx)["seized_sats"],
                         REQUIRED - 990)

    def test_fee_cap_and_wrong_utxo_refused(self):
        with self.assertRaises(S.SignetError):  # fee above cap
            verify_seizure(seizure_tx(
                outputs=[(FUND, REQUIRED - MAX_FEE - 1)]))
        with self.assertRaises(S.SignetError):  # outputs > lock
            verify_seizure(seizure_tx(
                outputs=[(FUND, REQUIRED + 1)]))
        with self.assertRaises(S.SignetError):  # wrong lock UTXO
            verify_seizure(seizure_tx(
                outputs=[(FUND, REQUIRED - 990)],
                lock_txid="ef" * 32))
        with self.assertRaises(S.SignetError):  # mainnet output
            verify_seizure(seizure_tx(
                outputs=[("bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4",
                          REQUIRED - 990)]))


class TestJsonAddressAndScriptJudged(unittest.TestCase):
    """The JSON verifiers judged addresses by the tb1 prefix alone
    until 2026-12-15: a checksum-invalid vault address, a P2WPKH
    single-signature address claiming v1_p2tr, an OP_RETURN
    scriptpubkey beside the vault address string, and a seizure
    output to tb1garbage!!! all verified cleanly (reproduced).
    Addresses are now decoded and payload script fields, when
    present, must name the address they sit beside."""

    def test_lock_refuses_checksum_invalid_vault(self):
        fake = "tb1p" + "q" * 58
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(lock_tx(address=fake), TIP, fake, REQUIRED)

    def test_lock_refuses_p2wpkh_claiming_p2tr(self):
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(lock_tx(address=OWNER_PAYOUT_P2WPKH), TIP,
                             OWNER_PAYOUT_P2WPKH, REQUIRED)

    def test_lock_refuses_scriptpubkey_not_the_vault_script(self):
        tx = lock_tx()
        tx["vout"][1]["scriptpubkey"] = "6a04deadbeef"  # OP_RETURN
        with self.assertRaises(S.SignetError):
            S.verify_lock_tx(tx, TIP, VAULT, REQUIRED)
        tx["vout"][1]["scriptpubkey"] = \
            S.script_pubkey_for_address(VAULT).hex()
        ev = S.verify_lock_tx(tx, TIP, VAULT, REQUIRED)
        self.assertEqual(ev["locked_sats"], REQUIRED)

    def test_release_refuses_garbage_user_and_script_mismatch(self):
        with self.assertRaises(S.SignetError):
            verify_release(release_tx(user="tb1garbage!!!"),
                           user_address="tb1garbage!!!")
        tx = release_tx()
        tx["vout"][0]["scriptpubkey_type"] = "v1_p2tr"
        with self.assertRaises(S.SignetError):
            verify_release(tx)
        tx = release_tx()
        tx["vin"][0]["prevout"]["scriptpubkey"] = "6a04deadbeef"
        with self.assertRaises(S.SignetError):
            verify_release(tx)

    def test_seizure_refuses_garbage_output_address(self):
        with self.assertRaises(S.SignetError):
            verify_seizure(seizure_tx(
                outputs=[("tb1garbage!!!", REQUIRED - 990)]))


class TestLockUnspentRecheck(unittest.TestCase):
    """Mint-time recheck: lock-chain proved the UTXO at booking
    time; supply must not issue after the backing has left."""

    BLOCK = "00" * 32
    STATUS = {"confirmed": True, "block_height": TIP - 2,
              "block_hash": BLOCK, "block_time": NOW}

    def test_unspent_and_confirmed_verifies(self):
        ev = S.verify_lock_unspent(
            {"spent": False}, self.STATUS, TXID, 1,
            expected_block_hash=self.BLOCK)
        self.assertEqual(ev["kind"], "lock_unspent")
        self.assertIs(ev["spent"], False)
        self.assertEqual(ev["vout_index"], 1)
        self.assertEqual(ev["block_hash"], self.BLOCK)

    def test_spent_lock_refused_and_spender_named(self):
        spender = "cd" * 32
        with self.assertRaises(S.SignetError) as ctx:
            S.verify_lock_unspent(
                {"spent": True, "txid": spender, "vin": 0,
                 "status": {"confirmed": True}},
                self.STATUS, TXID, 1)
        self.assertIn(spender, str(ctx.exception))

    def test_reorg_erased_lock_refused(self):
        # An outspend lookup for an output no known tx holds also
        # reads unspent; the status leg catches the erased lock.
        with self.assertRaises(S.SignetError):
            S.verify_lock_unspent(
                {"spent": False}, {"confirmed": False}, TXID, 1)
        with self.assertRaises(S.SignetError):
            S.verify_lock_unspent(
                {"spent": False},
                dict(self.STATUS, block_hash="11" * 32), TXID, 1,
                expected_block_hash=self.BLOCK)

    def test_malformed_payloads_refused(self):
        for outspend, status in (
                ({}, self.STATUS),
                ({"spent": "no"}, self.STATUS),
                ({"spent": False}, {}),
                ({"spent": False},
                 {"confirmed": True, "block_height": "x",
                  "block_hash": self.BLOCK}),
                # Same ceiling _confirmed puts on the lock's
                # own block: the pinned hash at an absurd
                # height is an inconsistent API view, not a
                # re-check to book.
                ({"spent": False},
                 dict(self.STATUS,
                      block_height=S.MAX_TIP_HEIGHT + 1)),
                ({"spent": False},
                 dict(self.STATUS, block_height=-1))):
            with self.assertRaises(S.SignetError):
                S.verify_lock_unspent(outspend, status, TXID, 1)

    def test_fetch_end_to_end_offline_and_fail_closed(self):
        def opener(request, timeout=None):
            url = request.full_url
            if url.endswith(f"/tx/{TXID}/outspend/1"):
                body = json.dumps({"spent": False}).encode()
            elif url.endswith(f"/tx/{TXID}/status"):
                body = json.dumps(self.STATUS).encode()
            else:
                raise AssertionError(f"unexpected fetch {url}")
            return io.BytesIO(body)

        ev = S.fetch_lock_unspent_evidence(
            TXID, 1, expected_block_hash=self.BLOCK, opener=opener)
        self.assertIs(ev["spent"], False)

        def broken(request, timeout=None):
            raise OSError("network down")

        with self.assertRaises(S.SignetError):
            S.fetch_lock_unspent_evidence(TXID, 1, opener=broken)
        # Mainnet base refused before any network call.
        calls = []
        with self.assertRaises(S.SignetError):
            S.fetch_lock_unspent_evidence(
                TXID, 1, opener=lambda *a, **k: calls.append(a),
                api_base="https://mempool.space/api")
        self.assertEqual(calls, [])

    def test_duplicate_key_payloads_refused(self):
        # Regression (2026-12-13): the default JSON parser keeps
        # the last duplicate key, so {"spent": true, "spent":
        # false} read as an unspent lock and {"confirmed": false,
        # "confirmed": true, ...} as confirmed -- minting against
        # a spent/reorg-erased lock on ambiguous endpoint bytes.
        status = json.dumps(self.STATUS)
        cases = (
            ('{"spent": true, "spent": false}', status),
            ('{"spent": false}',
             '{"confirmed": false, "confirmed": true, '
             f'"block_height": {TIP - 2}, '
             f'"block_hash": "{self.BLOCK}"}}'),
            ('{"spent": false, "vin": NaN}', status),
        )
        for outspend_body, status_body in cases:
            def opener(request, timeout=None,
                       outspend_body=outspend_body,
                       status_body=status_body):
                if "/outspend/" in request.full_url:
                    return io.BytesIO(outspend_body.encode())
                return io.BytesIO(status_body.encode())

            with self.assertRaises(S.SignetError):
                S.fetch_lock_unspent_evidence(TXID, 1, opener=opener)


    def test_deeply_nested_payload_refused_not_crash(self):
        # Regression (2026-12-14): a body inside the 8 MiB cap
        # can nest arrays millions deep; the JSON scanner's
        # RecursionError escaped fetch_lock_unspent_evidence as
        # a traceback on the mint recheck instead of the
        # fail-closed SignetError every other refusal raises.
        deep = ("[" * 100_000 + "]" * 100_000).encode()
        with self.assertRaises(S.SignetError):
            S.fetch_lock_unspent_evidence(
                TXID, 1,
                opener=lambda req, timeout=None: io.BytesIO(deep))

    def test_api_base_must_be_exact_canonical_signet_base(self):
        # Regression (2026-12-13): the base check accepted any
        # string ending in /signet/api, so a query/fragment suffix
        # left the request path on the mainnet /api, http:// was a
        # MITM evidence channel, userinfo hid the real host, and
        # file:// passed -- all recorded as mempool.space-signet.
        calls = []
        for base in (
                "https://mempool.space/api?next=/signet/api",
                "https://mempool.space/api#/signet/api",
                "http://mempool.space/signet/api",
                "https://mempool.space@attacker.example/signet/api",
                "https://attacker.example/signet/api",
                "file:///signet/api",
                "https://mempool.space:8443/signet/api",
                "https://mempool.space/signet/api//",
                "HTTPS://mempool.space/signet/api",
                "https://mempool.space/signet/api?x=1",
                None, 42):
            with self.assertRaises(S.SignetError, msg=repr(base)):
                S.fetch_lock_unspent_evidence(
                    TXID, 1, opener=lambda *a, **k: calls.append(a),
                    api_base=base)
        self.assertEqual(calls, [])
        # The one tolerated spelling: a single trailing slash,
        # still requesting the canonical URLs.
        urls = []

        def opener(request, timeout=None):
            urls.append(request.full_url)
            if "/outspend/" in request.full_url:
                return io.BytesIO(b'{"spent": false}')
            return io.BytesIO(json.dumps(self.STATUS).encode())

        ev = S.fetch_lock_unspent_evidence(
            TXID, 1, opener=opener,
            api_base="https://mempool.space/signet/api/")
        self.assertIs(ev["spent"], False)
        self.assertTrue(all(
            u.startswith("https://mempool.space/signet/api/tx/")
            for u in urls))

    def test_blockstream_second_canonical_base_labelled(self):
        # 2026-12-14: mempool.space was unreachable on WP5
        # acceptance night; blockstream.info is the second
        # canonical Esplora-shaped base. Evidence must name the
        # channel that answered, and lookalikes still refuse
        # before any network call.
        urls = []

        def opener(request, timeout=None):
            urls.append(request.full_url)
            if "/outspend/" in request.full_url:
                return io.BytesIO(b'{"spent": false}')
            return io.BytesIO(json.dumps(self.STATUS).encode())

        ev = S.fetch_lock_unspent_evidence(
            TXID, 1, opener=opener,
            api_base="https://blockstream.info/signet/api")
        self.assertEqual(ev["source"], "blockstream.info-signet")
        self.assertTrue(all(
            u.startswith("https://blockstream.info/signet/api/tx/")
            for u in urls))
        calls = []
        for base in (
                "http://blockstream.info/signet/api",
                "https://blockstream.info/api",
                "https://blockstream.info@attacker.example/signet/api",
                "https://blockstream.info/signet/api?x=1",
                "https://blockstream.info:8443/signet/api"):
            with self.assertRaises(S.SignetError, msg=base):
                S.fetch_lock_unspent_evidence(
                    TXID, 1, opener=lambda *a, **k: calls.append(a),
                    api_base=base)
        self.assertEqual(calls, [])
        # A source label naming no canonical channel refuses.
        with self.assertRaises(S.SignetError):
            S.verify_lock_unspent(
                {"spent": False}, self.STATUS, TXID, 1,
                source="attacker.example-signet")
        # Broadcast evidence names its channel too.
        raw = raw_lock()
        txid = S.validate_raw_lock_tx(
            raw, VAULT_TAPROOT, REQUIRED)["txid"]
        ev = S.broadcast_lock_tx(
            raw, VAULT_TAPROOT, REQUIRED,
            opener=lambda *a, **k: io.BytesIO(txid.encode()),
            api_base="https://blockstream.info/signet/api/")
        self.assertEqual(ev["source"], "blockstream.info-signet")
        self.assertTrue(ev["broadcast"])

    def test_redirected_response_refused_fetch_and_broadcast(self):
        # A redirect must not move evidence or a broadcast off the
        # pinned Signet endpoint (mainnet API, plain HTTP, other
        # host); the default opener refuses to follow, and a
        # response whose final URL differs is refused here.
        class Redirected(io.BytesIO):
            def geturl(self):
                return "https://mempool.space/api/tx/" + TXID

        def opener(request, timeout=None):
            return Redirected(b'{"spent": false}')

        with self.assertRaises(S.SignetError):
            S.fetch_lock_unspent_evidence(TXID, 1, opener=opener)
        raw = raw_lock()
        txid = S.validate_raw_lock_tx(
            raw, VAULT_TAPROOT, REQUIRED)["txid"]
        with self.assertRaises(S.SignetError):
            S.broadcast_lock_tx(
                raw, VAULT_TAPROOT, REQUIRED,
                opener=lambda *a, **k: Redirected(txid.encode()))


class TestRawContentBinding(unittest.TestCase):
    """JSON contents bound to raw bytes (2026-12-13).

    Regression: fetched evidence trusted the API's JSON for every
    field the verifiers consume; only the txid was proven (Merkle).
    Fabricated contents under a genuine confirmed txid booked as
    a chain-checked lock.
    """

    def _pair(self):
        raw = raw_lock(vault_address=BOUND_VAULT)
        tx = json_matching_raw(raw, {
            "confirmed": True, "block_height": TIP - 2,
            "block_hash": "00" * 32})
        return raw, tx

    def test_consistent_pair_binds(self):
        raw, tx = self._pair()
        ev = S.verify_raw_tx_matches(tx, raw)
        self.assertTrue(ev["contents_verified"])
        self.assertEqual(ev["txid"], tx["txid"])
        self.assertEqual(ev["size_bytes"], len(bytes.fromhex(raw)))

    def test_tampered_or_omitted_fields_refused(self):
        raw, tx = self._pair()
        import copy
        for mutate in (
                lambda t: t["vout"][1].update(value=REQUIRED + 1),
                lambda t: t["vout"][1].update(
                    scriptpubkey_address=OTHER),
                lambda t: t["vout"][1].update(
                    scriptpubkey_type="v0_p2wsh"),
                lambda t: t["vout"][1].pop("scriptpubkey"),
                lambda t: t["vin"][0].update(sequence=0xFFFFFFFF),
                lambda t: t["vin"][0].update(vout=9),
                lambda t: t.update(locktime=123),
                lambda t: t.pop("vin"),
                lambda t: t["vout"].pop(),
        ):
            tampered = copy.deepcopy(tx)
            mutate(tampered)
            with self.assertRaises(S.SignetError):
                S.verify_raw_tx_matches(tampered, raw)

    def test_raw_of_a_different_tx_refused(self):
        raw, tx = self._pair()
        other_raw = raw_lock(vault_address=BOUND_VAULT,
                             locked=REQUIRED + 1)
        with self.assertRaises(S.SignetError):
            S.verify_raw_tx_matches(tx, other_raw)

    def test_legacy_raw_tx_parses_and_binds(self):
        # Non-SegWit funding tx with a P2PKH change output: the
        # address is derived (base58check, testnet prefix) and a
        # JSON claim must match it.
        script = (b"\x76\xa9\x14" + b"\x11" * 20 + b"\x88\xac")
        raw = ((1).to_bytes(4, "little") + b"\x01"
               + bytes.fromhex(TXID)[::-1]
               + (0).to_bytes(4, "little") + b"\x00"
               + (0xFFFFFFFF).to_bytes(4, "little")
               + b"\x01" + (50_000).to_bytes(8, "little")
               + bytes([len(script)]) + script
               + (0).to_bytes(4, "little")).hex()
        tx = json_matching_raw(raw, {
            "confirmed": True, "block_height": TIP,
            "block_hash": "00" * 32})
        self.assertEqual(tx["vout"][0]["scriptpubkey_type"], "p2pkh")
        self.assertTrue(
            tx["vout"][0]["scriptpubkey_address"].startswith(("m", "n")))
        self.assertTrue(
            S.verify_raw_tx_matches(tx, raw)["contents_verified"])
        tx["vout"][0]["scriptpubkey_address"] = OTHER
        with self.assertRaises(S.SignetError):
            S.verify_raw_tx_matches(tx, raw)

    def test_status_flags_unproven_chain_evidence(self):
        led = L.Ledger()
        vault = led.propose("mSPY", 1_000, 4_750_000, NOW,
                            USER_PUBKEY, hp_pubkey_hex=HP_PUBKEY)
        vid = vault["vault_id"]
        self.assertEqual(
            led.status()["unproven_chain_evidence_vaults"], [])
        # --tx-json-shaped evidence: no Merkle proof, no raw binding.
        vault["lock_evidence"] = {"txid": TXID, "vout_index": 1}
        self.assertEqual(
            led.status()["unproven_chain_evidence_vaults"], [vid])
        # Merkle alone is not enough: contents were still trusted.
        vault["lock_evidence"]["merkle_proof"] = {
            "proof_verified": True}
        self.assertEqual(
            led.status()["unproven_chain_evidence_vaults"], [vid])
        vault["lock_evidence"]["raw_tx"] = {
            "contents_verified": True}
        self.assertEqual(
            led.status()["unproven_chain_evidence_vaults"], [])


class TestApiResponseBounds(unittest.TestCase):
    """API bodies are size- and time-bounded before evidence.

    Every evidence gate ran after ``response.read()`` buffered
    the whole stream, so a compromised/broken API could exhaust
    memory with an unbounded body, the per-recv socket timeout
    let a slow drip hold a mint/burn/liquidate recheck open
    indefinitely, and the broadcast echo (one 64-hex txid) was
    read unbounded and quoted whole in the refusal (all
    reproduced with a 5 MiB fixture body). Same gate as
    oracle_fetch.py; the 8 MiB evidence cap covers any
    standard-size transaction JSON/raw hex with headroom.
    """

    def test_oversized_evidence_answer_refused(self):
        big = b"x" * (S.MAX_API_RESPONSE_BYTES + 1)
        with self.assertRaises(S.SignetError):
            S.fetch_lock_unspent_evidence(
                TXID, 1,
                opener=lambda req, timeout=None: io.BytesIO(big))

    def test_slow_drip_refused_by_total_deadline(self):
        now = [0.0]

        class Drip:
            def read1(self, size=-1):
                now[0] += S.FETCH_DEADLINE_SECS / 2 + 1
                return b"x"

        with self.assertRaises(S.SignetError):
            S._read_bounded(Drip(), "https://api.example/",
                            S.MAX_API_RESPONSE_BYTES,
                            _clock=lambda: now[0])

    def test_oversized_broadcast_echo_refused_outcome_unknown(self):
        raw = raw_lock()
        big = b"x" * (S.MAX_BROADCAST_ECHO_BYTES + 1)
        with self.assertRaises(S.SignetError) as ctx:
            S.broadcast_lock_tx(
                raw, VAULT_TAPROOT, REQUIRED,
                opener=lambda req, timeout=None: io.BytesIO(big))
        # The refusal names the bound, not the unbounded body,
        # and keeps the check-before-retrying warning: the tx
        # may well have been accepted.
        self.assertIn("outcome unknown", str(ctx.exception))
        self.assertLess(len(str(ctx.exception)), 500)
        self.assertIsInstance(ctx.exception,
                              S.SignetBroadcastUnknownError)

    def test_broadcast_post_failure_is_unknown_not_refusal(self):
        # Acceptance can precede the failure (timeout after the
        # node took the tx), so a failed POST is a distinct
        # unknown-outcome type carrying the txid to check --
        # never a plain refusal an operator reads as "nothing
        # left" before signing a different spend.
        raw = raw_lock()
        txid = S.validate_raw_lock_tx(
            raw, VAULT_TAPROOT, REQUIRED)["txid"]

        def timeout(request, timeout=None):
            raise TimeoutError("timed out")

        with self.assertRaises(
                S.SignetBroadcastUnknownError) as ctx:
            S.broadcast_lock_tx(raw, VAULT_TAPROOT, REQUIRED,
                                opener=timeout)
        self.assertEqual(ctx.exception.txid, txid)
        with self.assertRaises(
                S.SignetBroadcastUnknownError) as ctx:
            S.broadcast_lock_tx(
                raw, VAULT_TAPROOT, REQUIRED,
                opener=lambda *a, **k: io.BytesIO(b"ef" * 32))
        self.assertEqual(ctx.exception.txid, txid)

    def test_body_at_cap_still_reads(self):
        body = b"x" * S.MAX_BROADCAST_ECHO_BYTES
        self.assertEqual(
            S._read_bounded(io.BytesIO(body), "https://a.example/",
                            S.MAX_BROADCAST_ECHO_BYTES),
            body)


class TestJsonWholePayloadJudged(unittest.TestCase):
    """The JSON verifiers judged only the fields they consumed
    until 2026-12-15: a lock payload with version "two",
    locktime -5, fee -999, size 0, weight 10**12, a negative
    or above-MAX_MONEY change output, or a coinbase input
    verified cleanly beside a good vault output; a release
    with a timelock/RBF sequence (the refund's shape) or a
    fee field contradicting its own amounts booked cleanly;
    and verify_raw_tx_matches let version: true / locktime:
    false / vout: true / a float value match the raw bytes
    by JSON equality (all reproduced). Present fields are
    now judged in raw-tx domains, the whole lock payload is
    judged, and a spend's fee field must equal the fee its
    amounts imply."""

    def test_lock_refuses_absurd_header_fields(self):
        for over in ({"version": "two"}, {"version": 0},
                     {"version": True}, {"locktime": -5},
                     {"locktime": 2**32}, {"fee": -999},
                     {"fee": 10**30}, {"size": 0},
                     {"size": 100, "weight": 401},
                     {"size": 100, "weight": 99}):
            tx = lock_tx()
            tx.update(over)
            with self.assertRaises(S.SignetError, msg=repr(over)):
                S.verify_lock_tx(tx, TIP, VAULT, REQUIRED)

    def test_lock_with_full_esplora_header_verifies(self):
        tx = lock_tx()
        tx.update(version=2, locktime=0, fee=1_530, size=153,
                  weight=612)
        tx["vin"] = [{"txid": "cd" * 32, "vout": 0,
                      "sequence": 0xFFFFFFFF,
                      "is_coinbase": False}]
        ev = S.verify_lock_tx(tx, TIP, VAULT, REQUIRED)
        self.assertEqual(ev["locked_sats"], REQUIRED)

    def test_lock_refuses_impossible_sibling_outputs(self):
        for value in (-50_000, 0, 10**30, 37_895.0, True):
            tx = lock_tx(extra_vouts=[{
                "scriptpubkey_address": OTHER,
                "scriptpubkey_type": "v0_p2wpkh",
                "value": value}])
            with self.assertRaises(S.SignetError, msg=repr(value)):
                S.verify_lock_tx(tx, TIP, VAULT, REQUIRED)

    def test_lock_refuses_coinbase_or_duplicate_inputs(self):
        coinbase = lock_tx()
        coinbase["vin"] = [{"txid": "00" * 32,
                            "vout": 0xFFFFFFFF,
                            "is_coinbase": True}]
        duplicate = lock_tx()
        duplicate["vin"] = [
            {"txid": "cd" * 32, "vout": 0, "is_coinbase": False},
            {"txid": "cd" * 32, "vout": 0, "is_coinbase": False}]
        for tx in (coinbase, duplicate):
            with self.assertRaises(S.SignetError):
                S.verify_lock_tx(tx, TIP, VAULT, REQUIRED)

    def test_lock_prevouts_and_sibling_outputs_judged(self):
        # The vault output was judged, but the change output
        # and every input prevout were not: inputs holding
        # 1 satoshi beside 100,000 sats of outputs, a prevout
        # above MAX_MONEY, an OP_RETURN script beside the
        # change address, and a mainnet change label all
        # verified cleanly (reproduced 2026-12-15).
        impossible = lock_tx()
        impossible.update(fee=1_530)
        impossible["vin"] = [{
            "txid": "cd" * 32, "vout": 0, "is_coinbase": False,
            "prevout": {"scriptpubkey_address": OTHER,
                        "scriptpubkey_type": "v0_p2wpkh",
                        "value": 1}}]
        absurd_prevout = lock_tx()
        absurd_prevout["vin"] = [{
            "txid": "cd" * 32, "vout": 0, "is_coinbase": False,
            "prevout": {"scriptpubkey_address": OTHER,
                        "scriptpubkey_type": "v1_p2tr",
                        "scriptpubkey": "6a04deadbeef",
                        "value": 10**30}}]
        sibling_script = lock_tx()
        sibling_script["vout"][0]["scriptpubkey"] = "6a04deadbeef"
        sibling_script["vout"][0]["scriptpubkey_type"] = "v1_p2tr"
        sibling_mainnet = lock_tx()
        sibling_mainnet["vout"][0]["scriptpubkey_address"] = \
            "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"
        fee_lie = lock_tx()
        fee_lie.update(fee=0)
        fee_lie["vin"] = [{
            "txid": "cd" * 32, "vout": 0, "is_coinbase": False,
            "prevout": {"scriptpubkey_address": OTHER,
                        "scriptpubkey_type": "v0_p2wpkh",
                        "value": 101_530}}]
        for tx in (impossible, absurd_prevout, sibling_script,
                   sibling_mainnet, fee_lie):
            with self.assertRaises(S.SignetError):
                S.verify_lock_tx(tx, TIP, VAULT, REQUIRED)
        # The honest full payload closes: 101,530 in =
        # 100,000 out + 1,530 fee, scripts naming addresses.
        honest = lock_tx()
        honest.update(version=2, locktime=0, fee=1_530,
                      size=153, weight=612)
        honest["vin"] = [{
            "txid": "cd" * 32, "vout": 0,
            "sequence": 0xFFFFFFFF, "is_coinbase": False,
            "prevout": {
                "scriptpubkey_address": OTHER,
                "scriptpubkey_type": "v0_p2wpkh",
                "scriptpubkey":
                    S.script_pubkey_for_address(OTHER).hex(),
                "value": 101_530}}]
        honest["vout"][0]["scriptpubkey"] = \
            S.script_pubkey_for_address(OTHER).hex()
        honest["vout"][1]["scriptpubkey"] = \
            S.script_pubkey_for_address(VAULT).hex()
        self.assertEqual(
            S.verify_lock_tx(honest, TIP, VAULT, REQUIRED)
            ["locked_sats"], REQUIRED)
        # A legacy Signet change address stays legal: the
        # funding wallet's shape is its own choice.
        legacy = lock_tx()
        legacy["vout"][0] = {
            "scriptpubkey_address":
                S._base58check_encode(b"\x6f" + b"\x22" * 20),
            "scriptpubkey_type": "p2pkh",
            "scriptpubkey":
                (b"\x76\xa9\x14" + b"\x22" * 20
                 + b"\x88\xac").hex(),
            "value": 62_105}
        self.assertEqual(
            S.verify_lock_tx(legacy, TIP, VAULT, REQUIRED)
            ["locked_sats"], REQUIRED)

    def test_release_refuses_refund_shape_and_fee_lie(self):
        timelocked = release_tx()
        timelocked["locktime"] = NOW + 7 * 86_400
        rbf = release_tx()
        rbf["vin"][0]["sequence"] = 0xFFFFFFFD
        fee_lie = release_tx()
        fee_lie["fee"] = 0
        for tx in (timelocked, rbf, fee_lie):
            with self.assertRaises(S.SignetError):
                verify_release(tx)
        honest = release_tx()
        honest.update(version=2, locktime=0, fee=1_148,
                      size=111, weight=444)
        honest["vin"][0]["sequence"] = 0xFFFFFFFF
        self.assertEqual(
            verify_release(honest)["miner_fee_sats"], 1_148)

    def test_refund_and_seizure_fee_field_must_agree(self):
        refund = refund_tx()
        refund["fee"] = 0
        with self.assertRaises(S.SignetError):
            verify_refund(refund)
        seizure = seizure_tx()
        seizure["fee"] = 0
        with self.assertRaises(S.SignetError):
            verify_seizure(seizure)

    def test_raw_match_refuses_bool_and_float_spellings(self):
        # A minimal raw lock-shaped tx via the release fixture
        # path: reuse json_matching_raw on a known raw spend.
        raw = raw_release()
        status = {"confirmed": True, "block_height": TIP - 1,
                  "block_hash": "11" * 32}
        good = json_matching_raw(raw, status)
        S.verify_raw_tx_matches(good, raw)
        for mutate in (
                lambda tx: tx.update(version=True),
                lambda tx: tx.update(locktime=False),
                lambda tx: tx["vin"][0].update(vout=True),
                lambda tx: tx["vout"][0].update(
                    value=float(tx["vout"][0]["value"]))):
            tx = json_matching_raw(raw, status)
            mutate(tx)
            with self.assertRaises(S.SignetError):
                S.verify_raw_tx_matches(tx, raw)


class TestAdversarial20261218(unittest.TestCase):
    """Regressions reproduced 2026-12-18 (see signet.py notes)."""

    def test_segwit_program_ending_ae_is_not_multisig(self):
        # 1-in-256 programs end in 0xae (OP_CHECKMULTISIG's
        # byte); each shape derived ('multisig', None) and a
        # genuine 37,895-sat lock was refused.
        cases = [(1, b"\x11" * 31 + b"\xae", "v1_p2tr"),
                 (0, b"\x22" * 31 + b"\xae", "v0_p2wsh"),
                 (0, b"\x33" * 19 + b"\xae", "v0_p2wpkh")]
        for version, program, shape in cases:
            address = S.encode_signet_address(version, program)
            self.assertEqual(
                S._script_type_and_address(
                    S.script_pubkey_for_address(address)),
                (shape, address))
        # A real bare multisig script still reads as multisig.
        self.assertEqual(S._script_type_and_address(P2WSH_SCRIPT),
                         ("multisig", None))
        vault = S.encode_signet_address(1, b"\x11" * 31 + b"\xae")
        tx = lock_tx(address=vault)
        for vout in tx["vout"]:
            vout["scriptpubkey"] = S.script_pubkey_for_address(
                vout["scriptpubkey_address"]).hex()
        self.assertEqual(
            S.verify_lock_tx(tx, TIP, vault, REQUIRED)["locked_sats"],
            REQUIRED)
        raw = raw_lock(vault_address=vault)
        bound = json_matching_raw(raw, {
            "confirmed": True, "block_height": TIP - 2,
            "block_hash": "00" * 32})
        self.assertTrue(
            S.verify_raw_tx_matches(bound, raw)["contents_verified"])

    def test_future_witness_payout_refused_before_broadcast(self):
        # A v16 2-byte / v2 32-byte payee validated raw (36,747
        # sats) while the JSON chain leg refused to book it.
        for future in (S.encode_signet_address(16, b"\xab\xcd"),
                       S.encode_signet_address(2, b"\x44" * 32)):
            with self.assertRaisesRegex(S.SignetError, "P2WPKH"):
                validate(raw_release(user_address=future),
                         user_address=future)
            with self.assertRaisesRegex(S.SignetError, "P2WPKH"):
                validate_p2wsh(raw_p2wsh_release(),
                               user_address=future)
            with self.assertRaisesRegex(S.SignetError, "P2WPKH"):
                validate_staging(
                    raw_staging_spend("clawback",
                                      destination=future),
                    destination_address=future)

    def test_trigger_staging_must_be_p2wsh(self):
        raw = raw_p2wsh_release(paid=REQUIRED - 1_380)
        with self.assertRaisesRegex(S.SignetError, "staging"):
            S.validate_raw_clawback_trigger_tx(
                raw, TXID, 1, P2WSH_VAULT, REQUIRED,
                OWNER_PAYOUT_P2WPKH, 1_380,
                expected_pubkeys=[USER_PUBKEY, HP_PUBKEY])

    def test_payout_back_to_vault_refused(self):
        tx = release_tx(user=VAULT)
        tx["vout"][0]["scriptpubkey_type"] = "v1_p2tr"
        with self.assertRaisesRegex(S.SignetError, "itself"):
            verify_release(tx, user_address=VAULT)
        with self.assertRaisesRegex(S.SignetError, "itself"):
            validate(raw_release(user_address=VAULT_TAPROOT),
                     user_address=VAULT_TAPROOT)

    def test_seizure_dust_output_refused_boundary_validates(self):
        for dust in (1, S.MIN_VAULT_OUTPUT_SATS - 1):
            with self.assertRaisesRegex(S.SignetError, "dust"):
                validate_seizure(
                    raw_seizure(outputs=[
                        (FUND, dust),
                        (OWNER_PAYOUT_P2WPKH,
                         REQUIRED - dust - 1_300)]),
                    max_onchain_fee_sats=2_000)
        ev = validate_seizure(
            raw_seizure(outputs=[
                (FUND, S.MIN_VAULT_OUTPUT_SATS),
                (OWNER_PAYOUT_P2WPKH,
                 REQUIRED - S.MIN_VAULT_OUTPUT_SATS - 1_300)]),
            max_onchain_fee_sats=2_000)
        self.assertEqual(ev["outputs"][0]["sats"], 330)

    def test_positive_op_return_lock_refused(self):
        # 62,105 sats of change burned into OP_RETURN beside a
        # good 37,895-sat vault output validated cleanly.
        outputs = [(62_105, b"\x6a\x04test"),
                   (REQUIRED,
                    S.script_pubkey_for_address(VAULT_TAPROOT))]
        raw = ((2).to_bytes(4, "little") + b"\x00\x01\x01"
               + bytes.fromhex(TXID)[::-1]
               + (0).to_bytes(4, "little") + b"\x00"
               + (0xFFFFFFFE).to_bytes(4, "little") + bytes([2])
               + b"".join(v.to_bytes(8, "little")
                          + bytes([len(s)]) + s
                          for v, s in outputs)
               + b"\x01\x47" + b"\x30" * 71
               + (0).to_bytes(4, "little"))
        with self.assertRaisesRegex(S.SignetError, "OP_RETURN"):
            S.validate_raw_lock_tx(raw.hex(), VAULT_TAPROOT,
                                   REQUIRED)

    def test_unspent_payload_naming_a_spender_refused(self):
        status = {"confirmed": True, "block_height": TIP - 2,
                  "block_hash": "00" * 32}
        for extra in ({"txid": "cd" * 32}, {"vin": 0},
                      {"status": {"confirmed": True}}):
            with self.assertRaisesRegex(S.SignetError, "spender"):
                S.verify_lock_unspent(
                    dict(spent=False, **extra), status, TXID, 1,
                    expected_block_hash="00" * 32)
        self.assertFalse(S.verify_lock_unspent(
            {"spent": False}, status, TXID, 1,
            expected_block_hash="00" * 32)["spent"])
