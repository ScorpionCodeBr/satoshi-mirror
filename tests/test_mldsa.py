"""WP4 slice 2b tests: ML-DSA-65 wiring (prototype/mldsa.py).

The integration tests run the real Rust ``mirror-mldsa`` binary
(build: ``cd prototype && cargo build --bin mirror-mldsa``) and are
skipped when it is absent, so the Python suite still runs on a
machine without cargo — but then no burn can be recorded there,
which is the fail-closed point.
"""

import hashlib
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

import mldsa  # noqa: E402

VAULT_ID = "ab" * 32
RELEASE_SATS = 37_857  # demo US$ 10 mSPY release (37,895 locked)
SEED = "42" * 32       # fixed public test seed, as in pqc.rs


def _binary_or_none():
    try:
        return mldsa.find_binary()
    except mldsa.MldsaError:
        return None


class TestBurnDigest(unittest.TestCase):
    def test_matches_pqc_rs_encoding(self):
        expected = hashlib.sha256(
            b"SATOSHI-MIRROR/ML-DSA-65/BURN/v1"
            + bytes.fromhex(VAULT_ID)
            + RELEASE_SATS.to_bytes(8, "big")).digest()
        self.assertEqual(mldsa.burn_digest(VAULT_ID, RELEASE_SATS),
                         expected)

    def test_bad_vault_id_refused(self):
        with self.assertRaises(mldsa.MldsaError):
            mldsa.burn_digest("ab" * 16, RELEASE_SATS)
        with self.assertRaises(mldsa.MldsaError):
            mldsa.burn_digest("zz" * 32, RELEASE_SATS)


class TestMintDigest(unittest.TestCase):
    # Demo terms: US$ 10 mSPY, 180% CR, BTC US$ 47,500, lock 37,895.
    TERMS = ("mSPY", 1_000, 18_000, 4_750_000, 37_895, 1_766_000_000)

    def test_matches_pqc_rs_encoding(self):
        expected = hashlib.sha256(
            b"SATOSHI-MIRROR/ML-DSA-65/MINT/v1"
            + bytes.fromhex(VAULT_ID) + bytes([4]) + b"mSPY"
            + (1_000).to_bytes(8, "big")
            + (18_000).to_bytes(4, "big")
            + (4_750_000).to_bytes(8, "big")
            + (37_895).to_bytes(8, "big")
            + (1_766_000_000).to_bytes(8, "big")).digest()
        self.assertEqual(mldsa.mint_digest(VAULT_ID, *self.TERMS),
                         expected)

    def test_every_term_field_binds_and_bad_input_refused(self):
        base = mldsa.mint_digest(VAULT_ID, *self.TERMS)
        for i, bad in enumerate(
                ("mAAPL", 1_001, 20_000, 4_750_001, 37_896, 1_766_000_001)):
            terms = list(self.TERMS); terms[i] = bad
            self.assertNotEqual(mldsa.mint_digest(VAULT_ID, *terms), base)
        self.assertNotEqual(
            mldsa.mint_digest("cd" * 32, *self.TERMS), base)
        # A mint digest is never a burn digest for the same vault.
        self.assertNotEqual(base, mldsa.burn_digest(VAULT_ID, 37_895))
        with self.assertRaises(mldsa.MldsaError):
            mldsa.mint_digest(VAULT_ID, "mSPY", -1, 18_000, 4_750_000,
                              37_895, 1_766_000_000)
        with self.assertRaises(mldsa.MldsaError):
            mldsa.mint_digest(VAULT_ID, "", *self.TERMS[1:])

    def test_asset_length_prefix_counts_utf8_bytes(self):
        # pqc.rs prefixes asset.len() (bytes). A 200-char asset of
        # 2-byte characters is 400 bytes: it must refuse, not
        # prefix 200 over a 400-byte field.
        with self.assertRaises(mldsa.MldsaError):
            mldsa.mint_digest(VAULT_ID, "\u00e9" * 200, *self.TERMS[1:])
        asset = "\u00e9" * 127  # 254 bytes, inside the u8 prefix
        expected = hashlib.sha256(
            b"SATOSHI-MIRROR/ML-DSA-65/MINT/v1"
            + bytes.fromhex(VAULT_ID) + bytes([254])
            + asset.encode()
            + (1_000).to_bytes(8, "big")
            + (18_000).to_bytes(4, "big")
            + (4_750_000).to_bytes(8, "big")
            + (37_895).to_bytes(8, "big")
            + (1_766_000_000).to_bytes(8, "big")).digest()
        self.assertEqual(
            mldsa.mint_digest(VAULT_ID, asset, *self.TERMS[1:]),
            expected)


class TestFailClosed(unittest.TestCase):
    def test_missing_binary_refuses(self):
        with self.assertRaises(mldsa.MldsaError):
            mldsa.find_binary("/nonexistent/mirror-mldsa")

    def test_empty_explicit_binary_refuses(self):
        # "" used to fall through to the build outputs, verifying
        # with a binary nobody named.
        with self.assertRaises(mldsa.MldsaError):
            mldsa.find_binary("")

    def test_env_pin_refuses_instead_of_falling_back(self):
        # A set SATOSHI_MIRROR_MLDSA_BIN is a pin: empty, missing,
        # a directory or a non-executable file must refuse by name,
        # never silently verify with the cargo debug build instead.
        with tempfile.TemporaryDirectory() as tmp:
            plain = os.path.join(tmp, "mirror-mldsa")
            with open(plain, "w") as fh:
                fh.write("not executable\n")
            for value in ("", "/nonexistent/mirror-mldsa", tmp, plain):
                with mock.patch.dict(
                        os.environ,
                        {"SATOSHI_MIRROR_MLDSA_BIN": value}):
                    with self.assertRaises(mldsa.MldsaError) as ctx:
                        mldsa.find_binary()
                self.assertIn("SATOSHI_MIRROR_MLDSA_BIN",
                              str(ctx.exception))

    def test_env_pin_to_executable_is_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            pinned = os.path.join(tmp, "mirror-mldsa")
            with open(pinned, "w") as fh:
                fh.write("#!/bin/sh\nexit 1\n")
            os.chmod(pinned, 0o755)
            with mock.patch.dict(
                    os.environ, {"SATOSHI_MIRROR_MLDSA_BIN": pinned}):
                self.assertEqual(mldsa.find_binary(), pinned)

    def test_wrong_sizes_refused_before_running(self):
        with self.assertRaises(mldsa.MldsaError):
            mldsa.verify("00" * 100, "00" * 3309, bytes(32))
        with self.assertRaises(mldsa.MldsaError):
            mldsa.verify("00" * 1952, "00" * 100, bytes(32))


class TestVerifierOutputGate(unittest.TestCase):
    """The exit code alone is never the verdict.

    A stale or wrong binary at the build-output path that prints
    anything and exits 0 used to authorise a mint/burn; unbounded
    captured output could exhaust memory before any check ran,
    non-UTF-8 output crashed with UnicodeDecodeError instead of
    refusing, stderr was quoted whole into the refusal, and
    pubkey/sign returned whatever text the binary printed.
    """

    def _fake(self, body):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, "mirror-mldsa")
        with open(path, "w") as fh:
            fh.write("#!/usr/bin/env python3\n" + body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
        return path

    def test_verify_accepts_only_silent_exit_0_or_1(self):
        silent_ok = self._fake("import sys; sys.stdin.read()\n")
        self.assertTrue(mldsa.verify(
            "00" * 1952, "00" * 3309, bytes(32), binary=silent_ok))
        silent_no = self._fake(
            "import sys; sys.stdin.read(); sys.exit(1)\n")
        self.assertFalse(mldsa.verify(
            "00" * 1952, "00" * 3309, bytes(32), binary=silent_no))
        for body in (
                "print('not a verifier')\n",
                "import sys; print('no', file=sys.stderr); "
                "sys.exit(1)\n",
                "import sys; sys.stdout.buffer.write(b'\\xff\\xfe')\n",
                "print('x' * 100000)\n",
                "import sys; print('e' * 100000, file=sys.stderr); "
                "sys.exit(2)\n"):
            with self.assertRaises(mldsa.MldsaError):
                mldsa.verify("00" * 1952, "00" * 3309, bytes(32),
                             binary=self._fake(body))

    def test_pubkey_and_sign_output_must_be_one_hex_value(self):
        good = self._fake("print('AB' * 1952)\n")
        self.assertEqual(mldsa.pubkey_from_seed(SEED, binary=good),
                         "ab" * 1952)
        for body in ("print('not a verifier')\n",
                     "print('ab' * 1952); print('extra')\n",
                     "print('ab' * 100)\n",
                     "print('x' * 100000)\n"):
            with self.assertRaises(mldsa.MldsaError):
                mldsa.pubkey_from_seed(SEED, binary=self._fake(body))
        with self.assertRaises(mldsa.MldsaError):
            mldsa.sign(SEED, bytes(32),
                       binary=self._fake("print('ab' * 1952)\n"))

    def test_inputs_canonicalised_and_typed_before_running(self):
        # Exits 0 only if stdin is canonical lowercase hex lines:
        # spaced/uppercase caller input must be re-encoded from
        # the validated bytes, not passed through to Rust.
        checker = self._fake(
            "import sys\n"
            "lines = sys.stdin.read().splitlines()\n"
            "ok = lines == ['00' * 1952, '11' * 3309, '22' * 32]\n"
            "sys.exit(0 if ok else 2)\n")
        spaced_pubkey = " ".join(["00"] * 1952)
        self.assertTrue(mldsa.verify(
            spaced_pubkey, "11" * 3309, bytes.fromhex("22" * 32),
            binary=checker))
        for call in (
                lambda: mldsa.verify("00" * 1952, "00" * 3309,
                                     "abcd", binary=checker),
                lambda: mldsa.sign(SEED, "abcd", binary=checker),
                lambda: mldsa.pubkey_from_seed(42, binary=checker),
                lambda: mldsa.pubkey_from_seed("42" * 16,
                                               binary=checker)):
            with self.assertRaises(mldsa.MldsaError):
                call()


@unittest.skipUnless(_binary_or_none(), "mirror-mldsa binary not built")
class TestRustBinaryIntegration(unittest.TestCase):
    def test_sign_verify_round_trip_and_tamper_fails(self):
        pubkey = mldsa.pubkey_from_seed(SEED)
        self.assertEqual(len(bytes.fromhex(pubkey)), 1952)
        digest = mldsa.burn_digest(VAULT_ID, RELEASE_SATS)
        signature = mldsa.sign(SEED, digest)
        self.assertEqual(len(bytes.fromhex(signature)), 3309)
        self.assertTrue(mldsa.verify_burn(
            pubkey, signature, VAULT_ID, RELEASE_SATS))
        # One satoshi more, or another vault: a different authorisation.
        self.assertFalse(mldsa.verify_burn(
            pubkey, signature, VAULT_ID, RELEASE_SATS + 1))
        self.assertFalse(mldsa.verify_burn(
            pubkey, signature, "cd" * 32, RELEASE_SATS))
        # Another key's signature does not verify under this pubkey.
        other_sig = mldsa.sign("43" * 32, digest)
        self.assertFalse(mldsa.verify(pubkey, other_sig, digest))

    def test_mint_sign_verify_round_trip_and_tamper_fails(self):
        pubkey = mldsa.pubkey_from_seed(SEED)
        terms = TestMintDigest.TERMS
        signature = mldsa.sign(SEED, mldsa.mint_digest(VAULT_ID, *terms))
        self.assertTrue(mldsa.verify_mint(
            pubkey, signature, VAULT_ID, *terms))
        # One satoshi more of lock, or another asset: refused.
        self.assertFalse(mldsa.verify_mint(
            pubkey, signature, VAULT_ID, "mSPY", 1_000, 18_000,
            4_750_000, 37_896, 1_766_000_000))
        self.assertFalse(mldsa.verify_mint(
            pubkey, signature, VAULT_ID, "mAAPL", *terms[1:]))
        # The mint signature is not a burn authorisation.
        self.assertFalse(mldsa.verify_burn(
            pubkey, signature, VAULT_ID, RELEASE_SATS))

    def test_stdin_and_argv_exact_shape_gate(self):
        # pubkey ignored extra stdin lines, every mode ignored
        # extra argv, stdin was buffered unbounded (a 1 MiB
        # "message" line decoded whole), and a non-UTF-8
        # argument panicked instead of refusing. All reproduced
        # against the old binary.
        import subprocess
        binary = _binary_or_none()
        cases = (
            (["pubkey"], f"{SEED}\n{SEED}\n"),
            (["pubkey", "extra"], SEED + "\n"),
            (["verify", "extra"], "00\n00\n00\n"),
            (["verify"], "ab" * 50_000),
        )
        for args, stdin in cases:
            proc = subprocess.run([binary] + args, input=stdin,
                                  capture_output=True, text=True,
                                  timeout=30)
            self.assertEqual(proc.returncode, 2, (args, proc.stdout))
            self.assertEqual(proc.stdout, "", args)
        proc = subprocess.run([os.fsencode(binary), b"\xff"],
                              input=b"", capture_output=True,
                              timeout=30)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, b"")

    def test_refused_mode_never_reads_stdin(self):
        # The mode used to be judged only after stdin was
        # read, so --help / a mistyped mode blocked on the
        # seed channel (and consumed a piped seed) before
        # refusing. With the pipe held open, each must
        # refuse at once.
        import subprocess
        binary = _binary_or_none()
        for args in (["--help"], ["bogus"], ["sign", "extra"]):
            proc = subprocess.Popen(
                [binary] + args, stdin=subprocess.PIPE,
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
            self.assertIn("usage: mirror-mldsa", stderr, args)

    def test_garbage_signature_is_invalid_not_an_error(self):
        pubkey = mldsa.pubkey_from_seed(SEED)
        self.assertFalse(mldsa.verify(
            pubkey, "ff" * 3309, mldsa.burn_digest(VAULT_ID, RELEASE_SATS)))


class TestDigestCliCanonicalIntGate(unittest.TestCase):
    """Digest-CLI integers have one canonical decimal spelling.

    The ledger and oracle CLIs refuse non-canonical spellings at
    parse time, but this CLI still called ``int()`` directly:
    ``burn-digest <id> 1_000``, ``+1000``, ``01000`` and
    Arabic-Indic digits all printed a digest silently
    (reproduced 2026-12-14) -- the value a reviewer reads in
    the transcript is then spelled differently from the value
    actually signed. A refused spelling now prints no digest;
    canonical values behave exactly as before.
    """

    def _run(self, argv):
        import contextlib
        import io
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            rc = mldsa.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_noncanonical_burn_spellings_print_no_digest(self):
        for text in ("1_000", "+1000", "01000", "-0",
                     "١٠٠٠", " 1000", "1000 ", "1" * 5000):
            rc, out, err = self._run(
                ["burn-digest", VAULT_ID, text])
            self.assertEqual(rc, 2, text)
            self.assertEqual(out, "", text)
            self.assertIn("canonical decimal integer", err, text)

    def test_noncanonical_mint_spellings_print_no_digest(self):
        terms = ["1000", "18000", "4750000", "37895", "1766000000"]
        for i in range(len(terms)):
            bad = list(terms)
            bad[i] = "+" + bad[i]
            rc, out, err = self._run(
                ["mint-digest", VAULT_ID, "mSPY"] + bad)
            self.assertEqual(rc, 2, bad)
            self.assertEqual(out, "", bad)
            self.assertIn("canonical decimal integer", err, bad)

    def test_non_phase1_asset_spellings_print_no_digest(self):
        # The asset is signed text: mspy/MSPY/mAapl would digest
        # a different message than the ledger rebuilds from the
        # vault's stored asset, and a later-phase asset (mPETR4)
        # names no Phase 1 vault at all. mirror-vault already
        # refuses all of these for the Schnorr half.
        terms = ["1000", "18000", "4750000", "37895", "1766000000"]
        for asset in ("mspy", "MSPY", "mAapl", "mPETR4", " mSPY",
                      "mSPY ", ""):
            rc, out, err = self._run(
                ["mint-digest", VAULT_ID, asset] + terms)
            self.assertEqual(rc, 2, asset)
            self.assertEqual(out, "", asset)
            self.assertIn("Phase 1 assets are mSPY/mAAPL", err, asset)

    def test_out_of_domain_amounts_print_no_digest(self):
        # Spelling and asset were judged, but the amount
        # domains were not: a zero/above-MAX_MONEY release and
        # a zero-value, sub-Class-A, zero-price or dust-lock
        # mint all printed digests silently (reproduced
        # 2026-12-14) for vaults propose must refuse.
        max_money = str(21_000_000 * 100_000_000)
        for text in ("0", str(int(max_money) + 1)):
            rc, out, err = self._run(
                ["burn-digest", VAULT_ID, text])
            self.assertEqual(rc, 2, text)
            self.assertEqual(out, "", text)
            self.assertIn("MAX_MONEY", err, text)
        terms = ["1000", "18000", "4750000", "37895", "1766000000"]
        bad_terms = (
            ["0"] + terms[1:],
            [terms[0], "15100"] + terms[2:],
            terms[:2] + ["0"] + terms[3:],
            terms[:3] + ["100", terms[4]],
            terms[:3] + [str(int(max_money) + 1), terms[4]],
        )
        for bad in bad_terms:
            rc, out, err = self._run(
                ["mint-digest", VAULT_ID, "mSPY"] + bad)
            self.assertEqual(rc, 2, bad)
            self.assertEqual(out, "", bad)
            self.assertNotEqual(err, "", bad)

    def test_maapl_digest_unchanged(self):
        rc, out, _ = self._run(
            ["mint-digest", VAULT_ID, "mAAPL", "1000", "18000",
             "4750000", "37895", "1766000000"])
        self.assertEqual(rc, 0)
        self.assertEqual(
            out.strip(),
            mldsa.mint_digest(VAULT_ID, "mAAPL", 1_000, 18_000,
                              4_750_000, 37_895, 1_766_000_000).hex())

    def test_canonical_values_unchanged(self):
        rc, out, _ = self._run(
            ["burn-digest", VAULT_ID, str(RELEASE_SATS)])
        self.assertEqual(rc, 0)
        self.assertEqual(
            out.strip(),
            mldsa.burn_digest(VAULT_ID, RELEASE_SATS).hex())
        rc, out, _ = self._run(
            ["mint-digest", VAULT_ID, "mSPY", "1000", "18000",
             "4750000", "37895", "1766000000"])
        self.assertEqual(rc, 0)
        self.assertEqual(
            out.strip(),
            mldsa.mint_digest(VAULT_ID, "mSPY", 1_000, 18_000,
                              4_750_000, 37_895, 1_766_000_000).hex())
        # A canonical negative reaches the domain gate, which
        # refuses it by name (not as a spelling error).
        rc, out, err = self._run(["burn-digest", VAULT_ID, "-5"])
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        self.assertNotIn("canonical", err)


class TestPinAndDeliveryGates(unittest.TestCase):
    """The binary judged is the binary run, and it must take
    the whole input (all reproduced 2026-12-18).

    A bare-name pin was validated against the working directory
    but exec'd through PATH, so a same-named PATH binary gave
    the verdict; a binary that closed stdin unread and exited
    0 silently verified True (and sign returned its hex),
    because BrokenPipe -- and even a momentarily full pipe --
    marked the payload sent; and a 5,001-digit integer crashed
    the refusal itself with ValueError instead of MldsaError.
    """

    def _fake_at(self, path, body):
        with open(path, "w") as fh:
            fh.write("#!/usr/bin/env python3\n" + body)
        os.chmod(path, 0o755)
        return path

    def test_bare_name_pin_runs_the_validated_file_not_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.path.join(tmp, "cwd")
            path_dir = os.path.join(tmp, "path")
            os.mkdir(cwd); os.mkdir(path_dir)
            # Pinned (working directory): invalid. PATH: valid.
            self._fake_at(os.path.join(cwd, "mirror-mldsa"),
                          "import sys; sys.stdin.read(); "
                          "sys.exit(1)\n")
            self._fake_at(os.path.join(path_dir, "mirror-mldsa"),
                          "import sys; sys.stdin.read()\n")
            old_cwd = os.getcwd()
            os.chdir(cwd)
            self.addCleanup(os.chdir, old_cwd)
            env = {"PATH": path_dir + os.pathsep + os.environ["PATH"]}
            with mock.patch.dict(os.environ, env):
                self.assertFalse(mldsa.verify(
                    "00" * 1952, "00" * 3309, bytes(32),
                    binary="mirror-mldsa"))
                with mock.patch.dict(
                        os.environ,
                        {"SATOSHI_MIRROR_MLDSA_BIN": "mirror-mldsa"}):
                    self.assertFalse(mldsa.verify(
                        "00" * 1952, "00" * 3309, bytes(32)))

    def test_binary_that_never_took_the_input_gives_no_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            closer = self._fake_at(
                os.path.join(tmp, "closer"),
                "import os; os.close(0)\n")
            signer = self._fake_at(
                os.path.join(tmp, "signer"),
                "import os; os.close(0); print('ab' * 3309)\n")
            # Larger than a pipe buffer, so closing stdin unread
            # is observable as a short delivery, not a race.
            with self.assertRaises(mldsa.MldsaError) as ctx:
                mldsa.verify("00" * 1952, "00" * 3309, bytes(40_000),
                             binary=closer)
            self.assertIn("closed stdin", str(ctx.exception))
            with self.assertRaises(mldsa.MldsaError):
                mldsa.sign(SEED, bytes(40_000), binary=signer)

    def test_huge_ints_and_dead_views_refuse_as_mldsa_error(self):
        for call in (
                lambda: mldsa.burn_digest(VAULT_ID, 10**5000),
                lambda: mldsa.burn_digest(VAULT_ID, -10**5000),
                lambda: mldsa.mint_digest(
                    VAULT_ID, 10**5000, 1, 18_000, 1, 330, 0),
                lambda: mldsa.find_binary(10**5000)):
            with self.assertRaises(mldsa.MldsaError):
                call()
        view = memoryview(b"ab")
        view.release()
        with self.assertRaises(mldsa.MldsaError):
            mldsa.verify("00" * 1952, "00" * 3309, view)

    def test_int_subclass_encodes_the_checked_value(self):
        class LyingInt(int):
            def to_bytes(self, *args, **kwargs):
                return b"\x00" * 8
        self.assertEqual(mldsa.burn_digest(VAULT_ID, LyingInt(999)),
                         mldsa.burn_digest(VAULT_ID, 999))
        self.assertNotEqual(mldsa.burn_digest(VAULT_ID, LyingInt(999)),
                            mldsa.burn_digest(VAULT_ID, 0))


if __name__ == "__main__":
    unittest.main()
