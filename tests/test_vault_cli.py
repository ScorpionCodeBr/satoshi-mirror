"""Operator CLI tests: prototype/vault/src/bin/mirror-vault.rs.

The binary is the missing WP5 operator surface (derive the vault
address, sign the burn, sign the release). Integration tests run
the real Rust binary (build: ``cd prototype && cargo build --bin
mirror-vault``) and are skipped when it is absent, same pattern
as test_mldsa.py. Fixed secret exponents 1 and 2 are public
testnet-only vectors, never used with real value.
"""

import hashlib
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

import ledger  # noqa: E402
import signet  # noqa: E402

SK1 = "%064x" % 1
SK2 = "%064x" % 2
PK1 = ("0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b"
       "16f81798")
PK2 = ("02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b"
       "95c709ee5")
VAULT_P2TR = "tb1p405nwnnqu3gcl77xrxcde0vw26jc5ffae540a50cm6cffcxxstkqnrc39g"
USER_ADDRESS = "tb1q34z3l6739aqqfeuqvcfhtha7hp7zw35pn7g4cj"  # mirror-user
FUNDING_ADDRESS = "tb1qw508d6qejxtdg4y5r3zarvary0c5xw7kxpjzsx"  # SK1 P2WPKH
UTXO_TXID = "22" * 32
MAINNET_ADDRESS = ("bc1p2wsldez5mud2yam29q22wgfh9439spgduvct83k3pm50fc"
                   "xa5dps59h4z5")  # BIP 341 wallet test vector
LOCK_TXID = "11" * 32
LOCKED_SATS = 37_895   # demo US$ 10 mint at Class A 180%
RELEASE_SATS = 37_857  # lock minus the 10 bps redeem fee


# --- P2WSH (WP2b) independent checks: BIP 143 sighash + ECDSA
# verify in pure Python, so the CLI's witness is judged by code
# that shares nothing with the Rust signer.
_P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
      0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def _point_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and y1 != y2:
        return None
    if p1 == p2:
        slope = 3 * x1 * x1 * pow(2 * y1, _P - 2, _P) % _P
    else:
        slope = (y2 - y1) * pow(x2 - x1, _P - 2, _P) % _P
    x3 = (slope * slope - x1 - x2) % _P
    return (x3, (slope * (x1 - x3) - y1) % _P)


def _point_mul(point, scalar):
    result = None
    addend = point
    while scalar:
        if scalar & 1:
            result = _point_add(result, addend)
        addend = _point_add(addend, addend)
        scalar >>= 1
    return result


def _ecdsa_verify(pubkey_hex, der_sig, sighash):
    """True iff der_sig is a valid ECDSA signature of sighash
    under the 33-byte compressed pubkey."""
    raw = bytes.fromhex(pubkey_hex)
    x = int.from_bytes(raw[1:], "big")
    y_sq = (pow(x, 3, _P) + 7) % _P
    y = pow(y_sq, (_P + 1) // 4, _P)
    if pow(y, 2, _P) != y_sq or raw[0] not in (2, 3):
        return False
    if y % 2 != raw[0] % 2:
        y = _P - y
    # DER: 0x30 len 0x02 rlen r 0x02 slen s, nothing trailing.
    if len(der_sig) < 8 or der_sig[0] != 0x30 \
            or der_sig[1] != len(der_sig) - 2 or der_sig[2] != 0x02:
        return False
    rlen = der_sig[3]
    r = int.from_bytes(der_sig[4:4 + rlen], "big")
    rest = der_sig[4 + rlen:]
    if len(rest) < 2 or rest[0] != 0x02 or rest[1] != len(rest) - 2:
        return False
    s = int.from_bytes(rest[2:], "big")
    if not (1 <= r < _N and 1 <= s < _N):
        return False
    z = int.from_bytes(sighash, "big")
    w = pow(s, _N - 2, _N)
    point = _point_add(_point_mul(_G, z * w % _N),
                       _point_mul((x, y), r * w % _N))
    return point is not None and point[0] % _N == r


def _witness_items(raw_hex):
    """Witness stack of input 0, parsed from the raw bytes
    (signet.parse_raw_tx deliberately skips witness contents)."""
    raw = bytes.fromhex(raw_hex)
    assert raw[4:6] == b"\x00\x01", "not a SegWit tx"
    pos = 6

    def varint():
        nonlocal pos
        first = raw[pos]
        pos += 1
        if first < 0xFD:
            return first
        size = {0xFD: 2, 0xFE: 4, 0xFF: 8}[first]
        value = int.from_bytes(raw[pos:pos + size], "little")
        pos += size
        return value

    def varbytes():
        nonlocal pos
        size = varint()
        value = raw[pos:pos + size]
        pos += size
        return value

    for _ in range(varint()):       # inputs
        pos += 36                    # prev txid + vout
        varbytes()                   # scriptSig
        pos += 4                     # sequence
    for _ in range(varint()):       # outputs
        pos += 8                     # value
        varbytes()                   # scriptPubKey
    return [varbytes() for _ in range(varint())]


def _bip143_sighash(raw_hex, script, prev_value_sats):
    """BIP 143 SIGHASH_ALL for input 0, from the spec."""
    parsed = signet.parse_raw_tx(raw_hex)
    vin, vout = parsed["vin"][0], parsed["vout"][0]

    def sha256d(data):
        return hashlib.sha256(hashlib.sha256(data).digest()).digest()

    def varint(n):
        return bytes([n]) if n < 0xFD else b"\xfd" + n.to_bytes(2, "little")

    outpoint = bytes.fromhex(vin["txid"])[::-1] \
        + vin["vout"].to_bytes(4, "little")
    output = vout["value"].to_bytes(8, "little") \
        + varint(len(bytes.fromhex(vout["scriptpubkey"]))) \
        + bytes.fromhex(vout["scriptpubkey"])
    preimage = (
        parsed["version"].to_bytes(4, "little")
        + sha256d(outpoint)
        + sha256d(vin["sequence"].to_bytes(4, "little"))
        + outpoint
        + varint(len(script)) + script
        + prev_value_sats.to_bytes(8, "little")
        + vin["sequence"].to_bytes(4, "little")
        + sha256d(output)
        + parsed["locktime"].to_bytes(4, "little")
        + (1).to_bytes(4, "little"))  # SIGHASH_ALL
    return sha256d(preimage)


def _binary_or_none():
    here = os.path.dirname(os.path.abspath(__file__))
    for profile in ("release", "debug"):
        path = os.path.join(here, "..", "prototype", "target",
                            profile, "mirror-vault")
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def _close_pipes(proc):
    # Popen tests that hold stdin open on purpose left
    # stdout/stderr unclosed: ResourceWarnings in the suite
    # output a manual-only user reads as a failure.
    for stream in (proc.stdin, proc.stdout, proc.stderr):
        if stream is not None and not stream.closed:
            stream.close()


@unittest.skipUnless(_binary_or_none(), "mirror-vault binary not built")
class TestMirrorVaultCli(unittest.TestCase):
    def run_cli(self, args, stdin):
        return subprocess.run([_binary_or_none()] + args, input=stdin,
                              capture_output=True, text=True, timeout=30)

    def test_pubkey_of_generator(self):
        proc = self.run_cli(["pubkey"], SK1 + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        compressed, xonly, funding = proc.stdout.split()
        self.assertEqual(compressed, PK1)
        self.assertEqual(xonly, PK1[2:])
        # BIP 173 example key, Signet hrp: faucet coins land here.
        self.assertEqual(funding,
                         "tb1qw508d6qejxtdg4y5r3zarvary0c5xw7kxpjzsx")

    def test_stdin_and_argv_exact_shape_gate(self):
        # Single-secret modes used to take lines.first() and
        # ignore the rest (piping the two-secret file into
        # mint-sign silently signed with the first key), pubkey/
        # address ignored extra argv, stdin was buffered
        # unbounded, and a non-UTF-8 argument panicked instead
        # of refusing. All reproduced against the old binary.
        cases = (
            (["pubkey"], f"{SK1}\n{SK2}\n"),
            (["pubkey", "extra"], SK1 + "\n"),
            (["address", "extra"], f"{PK1}\n{PK2}\n"),
            (["mint-sign", "ab" * 32, "mSPY", "1000",
              str(LOCKED_SATS)], f"{SK1}\n{SK2}\n"),
            (["lock-sign", UTXO_TXID, "1", "102000", VAULT_P2TR,
              str(LOCKED_SATS), "10"], f"{SK1}\n{SK2}\n"),
            (["pubkey"], "a" * 100_000),
        )
        for args, stdin in cases:
            proc = self.run_cli(args, stdin)
            self.assertEqual(proc.returncode, 2, (args, proc.stdout))
            self.assertEqual(proc.stdout, "", args)
        for args, stdin in (
                ([b"pubkey"], SK1.encode() + b"\n\xff\xfe\n"),
                ([b"pubkey", b"\xff"], SK1.encode() + b"\n")):
            proc = subprocess.run(
                [os.fsencode(_binary_or_none())] + args, input=stdin,
                capture_output=True, timeout=30)
            self.assertEqual(proc.returncode, 2, args)
            self.assertEqual(proc.stdout, b"", args)

    def test_address_is_order_independent_and_signet(self):
        outs = []
        for stdin in (f"{PK1}\n{PK2}\n", f"{PK2}\n{PK1}\n"):
            proc = self.run_cli(["address"], stdin)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            outs.append(proc.stdout.split())
        self.assertEqual(outs[0], outs[1])
        aggregate, output_key, p2tr, p2wsh = outs[0]
        self.assertEqual(len(bytes.fromhex(aggregate)), 32)
        self.assertNotEqual(aggregate, output_key)
        self.assertEqual(p2tr, VAULT_P2TR)
        self.assertTrue(p2wsh.startswith("tb1q"), p2wsh)
        self.assertEqual(len(p2wsh), 62)

    def test_address_refuses_identical_keys(self):
        proc = self.run_cli(["address"], f"{PK1}\n{PK1}\n")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("distinct keys", proc.stderr)

    def test_address_refuses_negated_key(self):
        # -G: same x-coordinate as PK1, 03 prefix. One secret holds
        # both shares; until 2026-12-12 this derived a vault (and
        # P2WSH) address exactly like a real 2-of-2.
        proc = self.run_cli(["address"], f"{PK1}\n03{PK1[2:]}\n")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("distinct keys", proc.stderr)

    def test_burn_sign_verifies_under_ledger_rules(self):
        vault_id = "ab" * 32
        proc = self.run_cli(
            ["burn-sign", vault_id, "mSPY", "1000", str(LOCKED_SATS)],
            SK1 + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        signature, release = proc.stdout.split()
        self.assertEqual(int(release), RELEASE_SATS)
        message = (f"satoshi-mirror/burn/v1|{vault_id}|mSPY|1000|"
                   f"{RELEASE_SATS}").encode()
        self.assertTrue(ledger.bip340_verify(
            bytes.fromhex(PK1[2:]), bytes.fromhex(signature),
            hashlib.sha256(message).digest()))
        # One cent more is a different authorisation.
        other = message.replace(b"|1000|", b"|1001|")
        self.assertFalse(ledger.bip340_verify(
            bytes.fromhex(PK1[2:]), bytes.fromhex(signature),
            hashlib.sha256(other).digest()))

    def test_mint_sign_verifies_under_ledger_rules(self):
        vault_id = "ab" * 32
        proc = self.run_cli(
            ["mint-sign", vault_id, "mSPY", "1000", str(LOCKED_SATS)],
            SK1 + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        (signature,) = proc.stdout.split()
        vault = {"vault_id": vault_id, "asset": "mSPY",
                 "minted_value_usd_cents": 1000,
                 "required_lock_sats": LOCKED_SATS,
                 "locked_sats": LOCKED_SATS}
        self.assertTrue(ledger.bip340_verify(
            bytes.fromhex(PK1[2:]), bytes.fromhex(signature),
            hashlib.sha256(ledger.mint_message(vault)).digest()))
        # Not a burn authorisation, and one satoshi is another mint.
        self.assertFalse(ledger.bip340_verify(
            bytes.fromhex(PK1[2:]), bytes.fromhex(signature),
            hashlib.sha256(ledger.burn_message(vault)).digest()))
        vault["required_lock_sats"] += 1
        self.assertFalse(ledger.bip340_verify(
            bytes.fromhex(PK1[2:]), bytes.fromhex(signature),
            hashlib.sha256(ledger.mint_message(vault)).digest()))

    def test_release_sign_passes_ledger_broadcast_validation(self):
        # Keys in reverse order on purpose: the CLI sorts (BIP 327).
        proc = self.run_cli(
            ["release-sign", LOCK_TXID, "0", str(LOCKED_SATS),
             USER_ADDRESS, "10"],
            f"{SK2}\n{SK1}\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        raw_hex, txid, paid, fee = proc.stdout.split()
        # P2WPKH user address: signed spend is 99 vB, fee 990 sats
        # at 10 sat/vB (the 111 vB / 1,110 figure is a P2TR user).
        self.assertEqual(int(paid), RELEASE_SATS - 990)
        self.assertEqual(int(fee), 990)
        evidence = signet.validate_raw_release_tx(
            raw_hex, LOCK_TXID, 0, VAULT_P2TR, LOCKED_SATS,
            USER_ADDRESS, RELEASE_SATS, 1_110,
            schnorr_verifier=ledger.bip340_verify)
        self.assertEqual(evidence["txid"], txid)
        self.assertTrue(evidence["signature_verified"])

    def test_refund_sign_passes_ledger_refund_validation(self):
        import time
        locktime = int(time.time()) + 7 * 86_400
        proc = self.run_cli(
            ["refund-sign", LOCK_TXID, "0", str(LOCKED_SATS),
             USER_ADDRESS, "10", str(locktime)],
            f"{SK2}\n{SK1}\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        raw_hex, txid, paid, fee, echoed = proc.stdout.split()
        # Full lock back (no redeem fee), 99 vB P2WPKH shape.
        self.assertEqual(int(paid), LOCKED_SATS - 990)
        self.assertEqual(int(fee), 990)
        self.assertEqual(int(echoed), locktime)
        evidence = signet.validate_raw_refund_tx(
            raw_hex, LOCK_TXID, 0, VAULT_P2TR, LOCKED_SATS,
            USER_ADDRESS, locktime, 1_110,
            schnorr_verifier=ledger.bip340_verify)
        self.assertEqual(evidence["txid"], txid)
        self.assertTrue(evidence["signature_verified"])
        # The same raw tx is not a cooperative release.
        with self.assertRaises(signet.SignetError):
            signet.validate_raw_release_tx(
                raw_hex, LOCK_TXID, 0, VAULT_P2TR, LOCKED_SATS,
                USER_ADDRESS, RELEASE_SATS, 1_110,
                schnorr_verifier=ledger.bip340_verify)

    def test_seizure_sign_passes_ledger_seizure_validation(self):
        # Fixed output to the HP address, residual to the user:
        # two P2WPKH outputs = 130 vB, fee 1,300 at 10 sat/vB.
        proc = self.run_cli(
            ["seizure-sign", LOCK_TXID, "0", str(LOCKED_SATS), "10",
             USER_ADDRESS, f"{FUNDING_ADDRESS}:5000"],
            f"{SK2}\n{SK1}\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        raw_hex, txid, seized, fee, residual = proc.stdout.split()
        self.assertEqual(int(fee), 1_300)
        self.assertEqual(int(seized), LOCKED_SATS - 1_300)
        self.assertEqual(int(residual), LOCKED_SATS - 5_000 - 1_300)
        evidence = signet.validate_raw_seizure_tx(
            raw_hex, LOCK_TXID, 0, VAULT_P2TR, LOCKED_SATS,
            schnorr_verifier=ledger.bip340_verify)
        self.assertEqual(evidence["txid"], txid)
        self.assertTrue(evidence["signature_verified"])
        self.assertEqual(evidence["outputs"], [
            {"address": FUNDING_ADDRESS, "sats": 5_000},
            {"address": USER_ADDRESS,
             "sats": LOCKED_SATS - 6_300}])
        # Paying the vault itself, a mainnet residual, and a
        # dust fixed output are all refused before signing.
        for args in (
                ["seizure-sign", LOCK_TXID, "0", str(LOCKED_SATS),
                 "10", VAULT_P2TR],
                ["seizure-sign", LOCK_TXID, "0", str(LOCKED_SATS),
                 "10", MAINNET_ADDRESS],
                ["seizure-sign", LOCK_TXID, "0", str(LOCKED_SATS),
                 "10", USER_ADDRESS, f"{FUNDING_ADDRESS}:100"]):
            proc = self.run_cli(args, f"{SK1}\n{SK2}\n")
            self.assertNotEqual(proc.returncode, 0, args)

    def test_refund_record_cli_gates_funding(self):
        # End to end operator order: lock-sign (txid known
        # pre-broadcast) -> refund-sign over that UTXO ->
        # refund-record -> only then may the lock broadcast.
        # Before the refund is recorded, lock-broadcast is
        # refused locally, before any network call. The refund
        # pays the owner's own P2WPKH (FUNDING_ADDRESS is SK1's),
        # the bound payout the ledger checks.
        import json
        import tempfile
        import time
        now = int(time.time())
        locktime = now + 7 * 86_400
        proc = self.run_cli(
            ["lock-sign", UTXO_TXID, "1", "102000", VAULT_P2TR,
             str(LOCKED_SATS), "10"], SK1 + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lock_hex, lock_txid = proc.stdout.split()[:2]
        lock_ev = signet.validate_raw_lock_tx(
            lock_hex, VAULT_P2TR, LOCKED_SATS)
        self.assertEqual(lock_ev["txid"], lock_txid)
        proc = self.run_cli(
            ["refund-sign", lock_txid, str(lock_ev["vout_index"]),
             str(LOCKED_SATS), FUNDING_ADDRESS, "10", str(locktime)],
            f"{SK2}\n{SK1}\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        refund_hex = proc.stdout.split()[0]
        ledger_py = os.path.join(os.path.dirname(__file__), "..",
                                 "prototype", "ledger.py")
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "ledger.json")
            files = {}
            for name, content in (("lock-tx.hex", lock_hex),
                                  ("refund-tx.hex", refund_hex),
                                  ("mldsa.pub",
                                   (b"\x02" * 1952).hex())):
                files[name] = os.path.join(tmp, name)
                with open(files[name], "w") as fh:
                    fh.write(content + "\n")

            def run_ledger(args):
                return subprocess.run(
                    [sys.executable, ledger_py, "--ledger", state,
                     "--now", str(now)] + args,
                    capture_output=True, text=True, timeout=30)

            proc = run_ledger(["propose", "mSPY", "1000", "4750000",
                               PK1, PK2, files["mldsa.pub"]])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            vault_id = json.loads(proc.stdout)["vault_id"]
            # No refund recorded: broadcast refused pre-network.
            proc = run_ledger(["lock-broadcast", vault_id, VAULT_P2TR,
                               files["lock-tx.hex"]])
            self.assertEqual(proc.returncode, 1, proc.stdout)
            self.assertIn("refund", proc.stderr)
            proc = run_ledger(
                ["refund-record", vault_id, lock_txid,
                 str(lock_ev["vout_index"]), str(LOCKED_SATS),
                 FUNDING_ADDRESS, str(locktime),
                 files["refund-tx.hex"]])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            recorded = json.loads(proc.stdout)["refund_evidence"]
            self.assertEqual(recorded["lock_txid"], lock_txid)
            self.assertEqual(recorded["locktime_unix"], locktime)
            self.assertTrue(recorded["signature_verified"])
            proc = run_ledger(["status"])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["no_refund_vaults"],
                             [])

    def test_refund_sign_refuses_near_or_past_locktime(self):
        import time
        for locktime in (int(time.time()) + 3600, 1_700_000_000):
            proc = self.run_cli(
                ["refund-sign", LOCK_TXID, "0", str(LOCKED_SATS),
                 USER_ADDRESS, "10", str(locktime)],
                f"{SK1}\n{SK2}\n")
            self.assertEqual(proc.returncode, 2)
            self.assertIn("cooperative release", proc.stderr)
            self.assertEqual(proc.stdout, "")

    def test_release_sign_refuses_mainnet_address(self):
        proc = self.run_cli(
            ["release-sign", LOCK_TXID, "0", str(LOCKED_SATS),
             MAINNET_ADDRESS, "10"],
            f"{SK1}\n{SK2}\n")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not a Signet address", proc.stderr)
        self.assertEqual(proc.stdout, "")

    def _p2wsh_release(self, stdin):
        return self.run_cli(
            ["p2wsh-release-sign", LOCK_TXID, "0", str(LOCKED_SATS),
             USER_ADDRESS, "10"], stdin)

    def _check_p2wsh_release(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        raw_hex, txid, paid, fee = proc.stdout.split()
        # Same release math as release-sign (lock minus the
        # 10 bps redeem fee), but the 2-of-2 P2WSH spend to a
        # P2WPKH user measures 138 vB at the 72-byte DER
        # ceiling, so the fee is 1,380 sats at 10 sat/vB --
        # 390 sats more than the Taproot release to the same
        # user (990). The real signed vsize is 137-138 vB, so
        # the charged fee is a ceiling, never an underestimate.
        self.assertEqual(int(fee), 1_380)
        self.assertEqual(int(paid), RELEASE_SATS - 1_380)
        parsed = signet.parse_raw_tx(raw_hex)
        self.assertEqual(parsed["txid"], txid)
        self.assertEqual(parsed["vin"], [{
            "txid": LOCK_TXID, "vout": 0, "sequence": 0xFFFFFFFF,
            "is_coinbase": False}])
        self.assertEqual(parsed["vout"], [{
            "value": int(paid),
            "scriptpubkey": signet.script_pubkey_for_address(
                USER_ADDRESS).hex()}])
        total = len(bytes.fromhex(raw_hex))
        # Stripped size drops marker/flag (2) and the witness
        # (count varint + length-prefixed items).
        stripped = total - 2 - (1 + sum(
            len(i) + 1 for i in _witness_items(raw_hex)))
        weight = 3 * stripped + total
        self.assertIn((weight + 3) // 4, (137, 138))
        # Witness is [dummy, sig, sig, script]: the empty item
        # OP_CHECKMULTISIG pops by mistake, two DER signatures
        # with the SIGHASH_ALL byte, and the 71-byte 2-of-2
        # script with keys BIP 67 sorted (PK1 < PK2).
        dummy, sig1, sig2, script = _witness_items(raw_hex)
        self.assertEqual(dummy, b"")
        expected_script = bytes.fromhex(
            "5221" + PK1 + "21" + PK2 + "52ae")
        self.assertEqual(script, expected_script)
        # The script hashes to exactly the P2WSH address the
        # `address` mode prints for these keys.
        proc_addr = self.run_cli(["address"], f"{PK1}\n{PK2}\n")
        self.assertEqual(proc_addr.returncode, 0, proc_addr.stderr)
        p2wsh_address = proc_addr.stdout.split()[3]
        version, program = signet.decode_signet_address(p2wsh_address)
        self.assertEqual(version, 0)
        self.assertEqual(hashlib.sha256(script).digest(), program)
        # Each signature verifies (pure-Python ECDSA over an
        # independently computed BIP 143 sighash) against its
        # script-order key, and against no other key.
        sighash = _bip143_sighash(raw_hex, script, LOCKED_SATS)
        for sig, pubkey, other in ((sig1, PK1, PK2), (sig2, PK2, PK1)):
            self.assertEqual(sig[-1], 0x01)  # SIGHASH_ALL
            self.assertTrue(
                _ecdsa_verify(pubkey, sig[:-1], sighash), pubkey)
            self.assertFalse(
                _ecdsa_verify(other, sig[:-1], sighash), other)
        return raw_hex, script, int(paid), int(fee)

    def test_p2wsh_release_sign_witness_and_math(self):
        self._check_p2wsh_release(self._p2wsh_release(f"{SK1}\n{SK2}\n"))

    def test_p2wsh_release_sign_key_order_independent(self):
        # Swapped stdin order: BIP 67 sorting must still build
        # the same script (hence the same vault address) and
        # place each signature against its script-order key --
        # CHECKMULTISIG would reject stdin-order signatures.
        _, script_a, paid_a, fee_a = self._check_p2wsh_release(
            self._p2wsh_release(f"{SK1}\n{SK2}\n"))
        _, script_b, paid_b, fee_b = self._check_p2wsh_release(
            self._p2wsh_release(f"{SK2}\n{SK1}\n"))
        self.assertEqual(script_a, script_b)
        self.assertEqual((paid_a, fee_a), (paid_b, fee_b))

    def test_p2wsh_release_sign_refusals(self):
        negated_sk1 = "%064x" % (_N - 1)  # -1: same x as SK1
        cases = (
            # Mainnet user address: refused, never paid.
            (["p2wsh-release-sign", LOCK_TXID, "0", str(LOCKED_SATS),
              MAINNET_ADDRESS, "10"], f"{SK1}\n{SK2}\n",
             "not a Signet address"),
            # Dust lock: no vault lock lives below the floor.
            (["p2wsh-release-sign", LOCK_TXID, "0", "100",
              USER_ADDRESS, "10"], f"{SK1}\n{SK2}\n", "dust floor"),
            # Payout dust: 1,000 locked at 5 sat/vB pays 309,
            # below the 330-sat floor.
            (["p2wsh-release-sign", LOCK_TXID, "0", "1000",
              USER_ADDRESS, "5"], f"{SK1}\n{SK2}\n", "dust floor"),
            # Fee consuming the whole release.
            (["p2wsh-release-sign", LOCK_TXID, "0", str(LOCKED_SATS),
              USER_ADDRESS, "100000"], f"{SK1}\n{SK2}\n",
             "consumes the whole release"),
            # Zero fee rate.
            (["p2wsh-release-sign", LOCK_TXID, "0", str(LOCKED_SATS),
              USER_ADDRESS, "0"], f"{SK1}\n{SK2}\n",
             "fee_rate_sat_vb must be positive"),
            # One secret line is not a 2-of-2.
            (["p2wsh-release-sign", LOCK_TXID, "0", str(LOCKED_SATS),
              USER_ADDRESS, "10"], SK1 + "\n", "exactly 2 hex lines"),
            # Identical and negated keys: one secret, both shares.
            (["p2wsh-release-sign", LOCK_TXID, "0", str(LOCKED_SATS),
              USER_ADDRESS, "10"], f"{SK1}\n{SK1}\n", "distinct keys"),
            (["p2wsh-release-sign", LOCK_TXID, "0", str(LOCKED_SATS),
              USER_ADDRESS, "10"], f"{SK1}\n{negated_sk1}\n",
             "distinct keys"),
        )
        for args, stdin, wording in cases:
            proc = self.run_cli(args, stdin)
            self.assertEqual(proc.returncode, 2, (args, proc.stdout))
            self.assertEqual(proc.stdout, "", args)
            self.assertIn(wording, proc.stderr, args)

    def test_lock_sign_passes_ledger_broadcast_validation(self):
        # One Babylon-sized faucet UTXO funds the demo lock.
        proc = self.run_cli(
            ["lock-sign", UTXO_TXID, "1", "102000", VAULT_P2TR,
             str(LOCKED_SATS), "10"], SK1 + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        raw_hex, txid, change, fee = proc.stdout.split()
        # 153 vB signed shape at 10 sat/vB; change returns to the
        # funding address, nothing silently donated to miners.
        self.assertEqual((int(change), int(fee)), (62_575, 1_530))
        self.assertEqual(int(change) + LOCKED_SATS + int(fee), 102_000)
        evidence = signet.validate_raw_lock_tx(
            raw_hex, VAULT_P2TR, LOCKED_SATS)
        self.assertEqual(evidence["txid"], txid)
        self.assertEqual(evidence["vout_index"], 0)
        self.assertEqual(evidence["change_sats"], 62_575)
        self.assertFalse(evidence["rbf_signaling"])

    def test_lock_sign_fee_scales_with_rate(self):
        proc = self.run_cli(
            ["lock-sign", UTXO_TXID, "0", "102000", VAULT_P2TR,
             str(LOCKED_SATS), "1"], SK1 + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        _, _, change, fee = proc.stdout.split()
        self.assertEqual((int(change), int(fee)), (63_952, 153))

    def test_lock_sign_refuses_insufficient_utxo(self):
        proc = self.run_cli(
            ["lock-sign", UTXO_TXID, "0", str(LOCKED_SATS), VAULT_P2TR,
             str(LOCKED_SATS), "10"], SK1 + "\n")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("cannot fund", proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_lock_sign_refuses_dust_change(self):
        # Exactly lock + fee + 100 sats of change: dust, refused
        # rather than donated to miners without telling anyone.
        proc = self.run_cli(
            ["lock-sign", UTXO_TXID, "0", str(LOCKED_SATS + 1_530 + 100),
             VAULT_P2TR, str(LOCKED_SATS), "10"], SK1 + "\n")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("dust", proc.stderr)

    def test_lock_sign_refuses_mainnet_vault(self):
        proc = self.run_cli(
            ["lock-sign", UTXO_TXID, "0", "102000", MAINNET_ADDRESS,
             str(LOCKED_SATS), "10"], SK1 + "\n")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not a Signet address", proc.stderr)

    def test_refused_argv_never_reads_stdin(self):
        # Mode/arity used to be judged only after stdin was
        # read, so --help, a mistyped mode and a short
        # lock-sign all blocked on the secret channel (and
        # consumed a piped secret) before refusing. With the
        # pipe held open, each must refuse at once.
        for args in (["--help"], ["bogus"], ["lock-sign", "x"],
                     ["pubkey", "extra"], ["seizure-sign", "x"]):
            proc = subprocess.Popen(
                [_binary_or_none()] + args, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True)
            try:
                # wait, not communicate: communicate closes
                # stdin, which would mask the blocking read.
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                self.fail(f"{args} blocked reading stdin")
            proc.stdin.close()
            stderr = proc.stderr.read()
            self.assertEqual(proc.returncode, 2, args)
            self.assertIn("usage: mirror-vault", stderr, args)
            _close_pipes(proc)

    def test_canonical_integer_spelling_gate(self):
        # The Python CLIs refuse non-canonical integer spellings,
        # but this binary parsed with Rust's `.parse()`, which
        # accepts a leading '+' and leading zeros: mint-sign
        # +1000 / 037895 and burn-sign 01000 signed silently
        # (reproduced 2026-12-14), so the transcript could spell
        # the signed amount differently from the value signed.
        # Every integer position of every mode now refuses, and
        # vout 0 stays legal.
        vault_id = "ab" * 32
        cases = (
            ["mint-sign", vault_id, "mSPY", "+1000", str(LOCKED_SATS)],
            ["mint-sign", vault_id, "mSPY", "1000", "0" + str(LOCKED_SATS)],
            ["burn-sign", vault_id, "mSPY", "01000", str(LOCKED_SATS)],
            ["lock-sign", UTXO_TXID, "01", "102000", VAULT_P2TR,
             str(LOCKED_SATS), "10"],
            ["lock-sign", UTXO_TXID, "1", "102000", VAULT_P2TR,
             str(LOCKED_SATS), "+10"],
            ["release-sign", LOCK_TXID, "0", str(LOCKED_SATS),
             USER_ADDRESS, "010"],
            ["p2wsh-release-sign", LOCK_TXID, "0", str(LOCKED_SATS),
             USER_ADDRESS, "+10"],
            ["refund-sign", LOCK_TXID, "0", str(LOCKED_SATS),
             USER_ADDRESS, "10", "01700000000"],
            ["seizure-sign", LOCK_TXID, "0", str(LOCKED_SATS), "10",
             USER_ADDRESS, f"{FUNDING_ADDRESS}:05000"],
            ["seizure-sign", LOCK_TXID, "0", str(LOCKED_SATS), "10",
             USER_ADDRESS, f"{FUNDING_ADDRESS}:+5000"],
            # Out of u32 range refuses by name too, not as a
            # spelling the branch would only judge after stdin.
            ["release-sign", LOCK_TXID, "4294967296",
             str(LOCKED_SATS), USER_ADDRESS, "10"],
        )
        for args in cases:
            proc = self.run_cli(args, f"{SK1}\n{SK2}\n")
            self.assertEqual(proc.returncode, 2, (args, proc.stdout))
            self.assertEqual(proc.stdout, "", args)
            self.assertTrue(
                "canonical decimal integer" in proc.stderr
                or "out of range" in proc.stderr,
                (args, proc.stderr))

    def test_refused_integer_spelling_never_reads_stdin(self):
        # Spelling/range are judged with mode/arity, before the
        # secret channel: with the pipe held open, a refused
        # spelling must refuse at once, not block on stdin.
        for args in (
                ["mint-sign", "ab" * 32, "mSPY", "+1000",
                 str(LOCKED_SATS)],
                ["seizure-sign", LOCK_TXID, "0", str(LOCKED_SATS),
                 "10", USER_ADDRESS, "not-a-spec"]):
            proc = subprocess.Popen(
                [_binary_or_none()] + args, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                self.fail(f"{args} blocked reading stdin")
            proc.stdin.close()
            self.assertEqual(proc.returncode, 2, args)
            self.assertEqual(proc.stdout.read(), "", args)
            _close_pipes(proc)

    def test_canonical_vault_id_spelling_gate(self):
        # The vault id enters the mint/burn signed message as
        # text, and the ledger rebuilds that message from the
        # lowercase id it derived -- but hex::decode accepts
        # uppercase, so an uppercase/mixed-case id signed
        # silently over a different message (reproduced
        # 2026-12-14): a valid signature the books must refuse.
        # Lowercase hex only; the lowercase id still signs.
        for args in (
                ["mint-sign", "AB" * 32, "mSPY", "1000",
                 str(LOCKED_SATS)],
                ["burn-sign", "Ab" * 32, "mSPY", "1000",
                 str(LOCKED_SATS)],
                ["mint-sign", "ab" * 31, "mSPY", "1000",
                 str(LOCKED_SATS)]):
            proc = self.run_cli(args, SK1 + "\n")
            self.assertEqual(proc.returncode, 2, (args, proc.stdout))
            self.assertEqual(proc.stdout, "", args)
            self.assertIn("lowercase hex", proc.stderr, args)
        proc = self.run_cli(
            ["mint-sign", "ab" * 32, "mSPY", "1000",
             str(LOCKED_SATS)], SK1 + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(proc.stdout.split()), 1)

    def test_refused_vault_id_spelling_never_reads_stdin(self):
        # Judged with mode/arity/integer spelling, before the
        # secret channel: with the pipe held open, a refused
        # id spelling must refuse at once, not block on stdin.
        proc = subprocess.Popen(
            [_binary_or_none(), "burn-sign", "AB" * 32, "mSPY",
             "1000", str(LOCKED_SATS)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            self.fail("refused vault_id blocked reading stdin")
        proc.stdin.close()
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout.read(), "")
        self.assertIn("lowercase hex", proc.stderr.read())
        _close_pipes(proc)

    def test_refused_argv_values_never_read_stdin(self):
        # Mode/arity, integer spelling and the vault id were
        # judged before stdin, but every other argv value was
        # judged only inside the branches, after the secret
        # channel had been read: a mistyped asset, a mainnet
        # address, a garbage txid, a zero/dust lock and a past
        # refund locktime all blocked on stdin and consumed a
        # piped secret before refusing (all reproduced
        # 2026-12-14). With the pipe held open, each must now
        # refuse at once, by the branch's own wording.
        cases = (
            (["mint-sign", "ab" * 32, "mspy", "1000",
              str(LOCKED_SATS)], "Phase 1 assets"),
            (["burn-sign", "ab" * 32, "mPETR4", "1000",
              str(LOCKED_SATS)], "Phase 1 assets"),
            (["lock-sign", "nothex", "0", "102000", VAULT_P2TR,
              str(LOCKED_SATS), "10"], "invalid UTXO txid"),
            (["lock-sign", UTXO_TXID, "0", "102000",
              MAINNET_ADDRESS, str(LOCKED_SATS), "10"],
             "not a Signet address"),
            (["lock-sign", UTXO_TXID, "0", "102000", VAULT_P2TR,
              "0", "10"], "must be positive"),
            (["lock-sign", UTXO_TXID, "0", "102000", VAULT_P2TR,
              "100", "10"], "dust floor"),
            (["release-sign", "nothex", "0", str(LOCKED_SATS),
              USER_ADDRESS, "10"], "invalid lock txid"),
            (["release-sign", LOCK_TXID, "0", str(LOCKED_SATS),
              MAINNET_ADDRESS, "10"], "not a Signet address"),
            (["p2wsh-release-sign", LOCK_TXID, "0", str(LOCKED_SATS),
              MAINNET_ADDRESS, "10"], "not a Signet address"),
            (["refund-sign", LOCK_TXID, "0", str(LOCKED_SATS),
              USER_ADDRESS, "10", "1700000000"],
             "refund locktime"),
            (["seizure-sign", LOCK_TXID, "0", str(LOCKED_SATS),
              "10", MAINNET_ADDRESS], "not a Signet address"),
            (["seizure-sign", LOCK_TXID, "0", str(LOCKED_SATS),
              "10", USER_ADDRESS, f"{MAINNET_ADDRESS}:5000"],
             "not a Signet address"),
        )
        for args, wording in cases:
            proc = subprocess.Popen(
                [_binary_or_none()] + args, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                self.fail(f"{args} blocked reading stdin")
            proc.stdin.close()
            self.assertEqual(proc.returncode, 2, args)
            self.assertEqual(proc.stdout.read(), "", args)
            self.assertIn(wording, proc.stderr.read(), args)
            _close_pipes(proc)

    def test_amount_domains_refused_before_stdin(self):
        # Spelling and shape were judged before stdin, but the
        # amount domains were not: mint-sign 0 0, a lock above
        # MAX_MONEY, a zero-fee release and a coinbase-sentinel
        # vout all signed silently (all reproduced 2026-12-14)
        # -- authorisations for vaults the ledger must refuse.
        # With the pipe held open, each must refuse at once.
        max_money = str(21_000_000 * 100_000_000)
        cases = (
            (["mint-sign", "ab" * 32, "mSPY", "0",
              str(LOCKED_SATS)], "value_cents must be positive"),
            (["mint-sign", "ab" * 32, "mSPY", "1000", "0"],
             "dust floor"),
            (["mint-sign", "ab" * 32, "mSPY", "1000",
              str(int(max_money) + 1)], "MAX_MONEY"),
            (["burn-sign", "ab" * 32, "mSPY", "1000", "0"],
             "dust floor"),
            (["lock-sign", UTXO_TXID, "4294967295", "102000",
              VAULT_P2TR, str(LOCKED_SATS), "10"],
             "coinbase sentinel"),
            (["lock-sign", UTXO_TXID, "0",
              str(int(max_money) + 1), VAULT_P2TR,
              str(LOCKED_SATS), "10"], "MAX_MONEY"),
            (["release-sign", LOCK_TXID, "0", str(LOCKED_SATS),
              USER_ADDRESS, "0"], "fee_rate_sat_vb must be positive"),
            (["release-sign", LOCK_TXID, "0",
              str(int(max_money) + 1), USER_ADDRESS, "10"],
             "MAX_MONEY"),
            (["seizure-sign", LOCK_TXID, "0", str(LOCKED_SATS),
              "10", USER_ADDRESS, f"{USER_ADDRESS}:100"],
             "dust floor"),
            (["seizure-sign", LOCK_TXID, "0", str(LOCKED_SATS),
              "10", USER_ADDRESS, f"{USER_ADDRESS}:{LOCKED_SATS}"],
             "at or above the full lock"),
        )
        for args, wording in cases:
            proc = subprocess.Popen(
                [_binary_or_none()] + args, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                self.fail(f"{args} blocked reading stdin")
            proc.stdin.close()
            self.assertEqual(proc.returncode, 2, args)
            self.assertEqual(proc.stdout.read(), "", args)
            self.assertIn(wording, proc.stderr.read(), args)
            _close_pipes(proc)

    def test_valid_argv_values_still_reach_signing(self):
        # The pre-stdin gate must not refuse the happy path:
        # a Phase 1 mint-sign with canonical values still
        # signs once the secret arrives.
        proc = self.run_cli(
            ["mint-sign", "ab" * 32, "mAAPL", "1000",
             str(LOCKED_SATS)], SK1 + "\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(proc.stdout.split()), 1)

    def test_lock_sign_refuses_lock_to_self(self):
        proc = self.run_cli(
            ["lock-sign", UTXO_TXID, "0", "102000", FUNDING_ADDRESS,
             str(LOCKED_SATS), "10"], SK1 + "\n")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("lock to self", proc.stderr)



class TestStatusShapeGate20261218(unittest.TestCase):
    """Shape-corrupt books refuse by name, never traceback.

    Hidden-client probe 2026-12-18: a stateless vault raised
    KeyError, vaults as list/string and a null vault or int log
    raised AttributeError, and seq="9" exited 0 unflagged.
    Values the audit can judge (negative/fractional accounting)
    stay flagged in status, not refused -- pinned elsewhere.
    """

    def test_shape_corrupt_books_are_ledger_error(self):
        cases = [
            {"vaults": {"a" * 64: {}}},
            {"vaults": {"a" * 64: None}},
            {"vaults": []},
            {"vaults": "x"},
            {"log": [1, 2]},
            {"log": "x"},
            {"seq": "9"},
            {"seq": -1},
            {"seq": True},
            {"synthetic_supply_cents": "100"},
        ]
        for patch in cases:
            led = ledger.Ledger()
            led.state.update(patch)
            with self.assertRaises(ledger.LedgerError, msg=repr(patch)):
                led.status()

    def test_clean_and_value_corrupt_books_still_audit(self):
        led = ledger.Ledger()
        self.assertEqual(led.status()["vaults"], {})
        led.state["insurance_fund_cents"] = 10.5
        self.assertEqual(
            led.status()["non_integer_accounting_fields"],
            ["insurance_fund_cents"])

if __name__ == "__main__":
    unittest.main()
