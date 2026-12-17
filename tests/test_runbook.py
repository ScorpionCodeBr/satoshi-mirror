"""WP7 runbook drift guard: prototype/RUNBOOK.md vs the real CLIs.

A runbook that names a renamed command or a stale amount is worse
than none -- the operator discovers it mid-acceptance-run. These
tests pin every command the runbook tells the operator to run to
a subcommand/mode that actually exists, and every reference amount
to the ledger math that produces it.
"""

import os
import re
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

import ledger as L  # noqa: E402
import mldsa  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
with open(os.path.join(ROOT, "prototype", "RUNBOOK.md")) as fh:
    RUNBOOK = fh.read()
with open(os.path.join(ROOT, "prototype", "ledger.py")) as fh:
    LEDGER_SRC = fh.read()


class TestRunbookCommandsExist(unittest.TestCase):
    def test_every_ledger_command_named_exists(self):
        real = set(re.findall(r'add_parser\("([a-z-]+)"\)', LEDGER_SRC))
        named = set(re.findall(r"ledger\.py ([a-z][a-z-]+)", RUNBOOK))
        self.assertTrue(named, "runbook names no ledger commands")
        self.assertEqual(named - real, set())

    def test_full_round_trip_sequence_is_documented(self):
        for cmd in ("propose", "refund-record", "lock-broadcast",
                    "lock-chain", "mint",
                    "burn", "release-broadcast", "release-chain",
                    "status"):
            self.assertIn(f"ledger.py {cmd}", RUNBOOK)

    def test_rust_binary_modes_named_exist(self):
        for binary, modes in (
                ("mirror-vault", ("pubkey", "address", "lock-sign", "mint-sign",
                                  "burn-sign", "release-sign",
                                  "clawback-presign",
                                  "refund-sign", "seizure-sign")),
                ("mirror-mldsa", ("pubkey", "sign"))):
            with open(os.path.join(
                    ROOT, "prototype", "vault", "src", "bin",
                    f"{binary}.rs")) as fh:
                src = fh.read()
            for mode in modes:
                self.assertIn(f"{binary} {mode}", RUNBOOK)
                self.assertIn(f'"{mode}"', src)

    def test_oracle_and_demo_commands_documented(self):
        self.assertIn("oracle_fetch.py mSPY", RUNBOOK)
        self.assertIn("oracle_fetch.py BTCUSD", RUNBOOK)
        self.assertIn("wp6_shock_demo.py", RUNBOOK)
        self.assertIn("mldsa.py burn-digest", RUNBOOK)
        self.assertIn("mldsa.py mint-digest", RUNBOOK)


class TestRunbookDataFlow(unittest.TestCase):
    """Copy-paste executability: every shell variable a bash
    block uses must be assigned by an earlier documented
    command, and every *-tx.hex file a later command reads
    must be created by an earlier redirect. Command existence
    alone let the 2026-12-17 hidden-client run fail at
    section 2 (unassigned $USER_PK) and section 3 step 8
    (release-tx.hex never created)."""

    ENV_VARS = {"HOME", "PATH"}  # provided by the shell itself

    def bash_lines(self):
        blocks = re.findall(r"```bash\n(.*?)```", RUNBOOK, re.S)
        self.assertTrue(blocks, "runbook has no bash blocks")
        lines = []
        for block in blocks:
            # Join backslash continuations into one logical line.
            lines.extend(block.replace("\\\n", " ").splitlines())
        return lines

    def test_every_variable_assigned_before_use(self):
        assigned = set(self.ENV_VARS)
        for line in self.bash_lines():
            code = line.split("#", 1)[0]
            for name in re.findall(r"\$(?:\{)?([A-Z][A-Z0-9_]*)", code):
                self.assertIn(
                    name, assigned,
                    f"${name} used before any documented "
                    f"assignment: {line.strip()!r}")
            m = re.match(r"\s*(?:export\s+)?([A-Z][A-Z0-9_]*)=", code)
            if m:
                assigned.add(m.group(1))

    def test_tx_hex_files_created_before_read(self):
        created = set()
        for line in self.bash_lines():
            code = line.split("#", 1)[0]
            for name in re.findall(r"([\w-]*-tx\.hex)\b", code):
                if re.search(r">\s*" + re.escape(name) + r"\b", code):
                    created.add(name)
                else:
                    self.assertIn(
                        name, created,
                        f"{name} read before any documented "
                        f"redirect creates it: {line.strip()!r}")

    def test_release_sign_output_redirected(self):
        self.assertIn("> release-sign.out", RUNBOOK)
        self.assertIn("head -1 release-sign.out > release-tx.hex",
                      RUNBOOK)


class TestRunbookAmounts(unittest.TestCase):
    def test_reference_amounts_match_ledger_math(self):
        locked = L.lock_sats(1000, L.CLASS_A_TARGET_CR_BPS, 4_750_000)
        self.assertEqual(locked, 37_895)
        self.assertIn("37,895", RUNBOOK)
        released = L.release_sats(locked)
        self.assertEqual(released, 37_857)
        self.assertIn("37,857", RUNBOOK)
        # P2WPKH user: 99 vB at 10 sat/vB; P2TR user: 111 vB.
        self.assertIn(f"{released - 990:,}", RUNBOOK)
        self.assertIn(f"{released - 1_110:,}", RUNBOOK)


class TestMldsaDigestCli(unittest.TestCase):
    """The operator surface the runbook needs for the ML-DSA half."""

    def run_cli(self, args):
        return subprocess.run(
            [sys.executable,
             os.path.join(ROOT, "prototype", "mldsa.py")] + args,
            capture_output=True, text=True, timeout=30)

    def test_digest_matches_library(self):
        vault_id = "ab" * 32
        proc = self.run_cli(["burn-digest", vault_id, "37857"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(),
                         mldsa.burn_digest(vault_id, 37_857).hex())

    def test_mint_digest_matches_library(self):
        vault_id = "ab" * 32
        proc = self.run_cli(["mint-digest", vault_id, "mSPY", "1000",
                             "18000", "4750000", "37895", "1766000000"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), mldsa.mint_digest(
            vault_id, "mSPY", 1000, 18000, 4750000, 37895,
            1766000000).hex())

    def test_bad_input_refused(self):
        for args in (["burn-digest", "xyz", "1"],
                     ["burn-digest", "ab" * 32, "-1"],
                     ["burn-digest", "ab" * 32],
                     ["mint-digest", "ab" * 32, "mSPY", "1000"],
                     ["mint-digest", "ab" * 32, "mSPY", "-1", "18000",
                      "4750000", "37895", "1766000000"],
                     ["sign", "ab" * 32, "1"]):
            proc = self.run_cli(args)
            self.assertEqual(proc.returncode, 2, args)
            self.assertEqual(proc.stdout, "")


class TestNoArgumentEntryPoints(unittest.TestCase):
    """simulate.py and the WP6 demo take no arguments.

    Until 2026-12-14 both silently ignored every argument:
    ``--help`` ran the full simulation/demo and exited 0, and a
    script passing a flag it believed selected a scenario, a
    rehearsal or a ledger path held the default run instead.
    """

    def run_script(self, relpath, args):
        return subprocess.run(
            [sys.executable, os.path.join(ROOT, relpath)] + args,
            capture_output=True, text=True, timeout=30)

    def test_simulate_help_prints_usage_only(self):
        proc = self.run_script("simulate.py", ["--help"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("usage: simulate.py (no arguments)",
                      proc.stdout)
        self.assertNotIn("survival table", proc.stdout)

    def test_simulate_refuses_arguments(self):
        proc = self.run_script("simulate.py", ["--scenario", "crash"])
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("takes no arguments", proc.stderr)

    def test_wp6_help_prints_usage_only(self):
        proc = self.run_script(
            os.path.join("prototype", "wp6_shock_demo.py"),
            ["--help"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("usage: wp6_shock_demo.py (no arguments)",
                      proc.stdout)
        self.assertNotIn("after mint", proc.stdout)

    def test_wp6_refuses_arguments(self):
        proc = self.run_script(
            os.path.join("prototype", "wp6_shock_demo.py"),
            ["--dry-run"])
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("takes no arguments", proc.stderr)


if __name__ == "__main__":
    unittest.main()
