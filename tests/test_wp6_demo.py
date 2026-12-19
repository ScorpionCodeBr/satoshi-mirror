"""WP6 shock demo honesty: the demo must fail when it should.

Hidden-client round 2026-12-18: the demo really exercises the
ledger (mutating the shock changes the numbers, a shock above
the liquidation line is refused), but its only outcome checks
were ``assert`` statements, so ``python3 -O`` stripped them and
a wrong outcome still printed "WP6 demo OK" with exit 0; the
printed percent was a literal "(90.91%)" beside whatever bps
the engine measured; an engine refusal escaped as a traceback;
and "matches simulate.py section (d)" overclaimed (that section
is a US$ 1M supply at CR 95%/90%, a different scenario).
"""

import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__),
                                "..", "prototype"))

import wp6_shock_demo as demo  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _liq(**over):
    liq = {k: v for k, v in demo.EXPECTED.items() if k != "state"}
    liq.update(over)
    return liq


class TestCheckOutcome(unittest.TestCase):
    def test_exact_outcome_passes_and_conserves(self):
        self.assertEqual(demo.check_outcome("DEFAULTED", _liq()), [])
        e = demo.EXPECTED
        self.assertEqual(e["debt_cents"], e["collateral_cents"]
                         + e["fund_draw_cents"] + e["haircut_cents"])

    def test_independent_recomputation(self):
        # Not the ledger's code: +10% print floors, debt scales
        # gross minted value, fund is 5% of net supply.
        print_cents = 72_436 * 110 // 100
        self.assertEqual(print_cents, 79_679)
        debt = (1_000_000 * print_cents * 2 + 72_436) // (2 * 72_436)
        self.assertEqual(debt, demo.EXPECTED["debt_cents"])
        self.assertEqual(999_000 * 5 // 100,
                         demo.EXPECTED["fund_draw_cents"])

    def test_every_tamper_is_caught(self):
        for key in ("cr_bps", "debt_cents", "collateral_cents",
                    "fund_draw_cents", "haircut_cents"):
            problems = demo.check_outcome(
                "DEFAULTED", _liq(**{key: demo.EXPECTED[key] + 1}))
            self.assertTrue(any(key in p for p in problems), key)
        self.assertTrue(demo.check_outcome("LIQUIDATED", _liq()))
        self.assertTrue(demo.check_outcome("DEFAULTED", {}))

    def test_no_assert_carries_the_verdict(self):
        with open(os.path.join(ROOT, "prototype",
                               "wp6_shock_demo.py")) as fh:
            src = fh.read()
        code = [l for l in src.splitlines()
                if l.strip().startswith("assert ")]
        self.assertEqual(code, [])


def _mldsa_binary():
    for profile in ("release", "debug"):
        path = os.path.join(ROOT, "prototype", "target", profile,
                            "mirror-mldsa")
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return os.environ.get("SATOSHI_MIRROR_MLDSA_BIN")


@unittest.skipUnless(_mldsa_binary(), "mirror-mldsa not built")
class TestDemoEndToEnd(unittest.TestCase):
    def run_demo(self, *flags):
        return subprocess.run(
            [sys.executable, *flags,
             os.path.join("prototype", "wp6_shock_demo.py")],
            cwd=ROOT, capture_output=True, text=True, timeout=120)

    def test_demo_ok_normal_and_optimized(self):
        for flags in ((), ("-O",)):
            proc = self.run_demo(*flags)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("CR 9091 bps (90.91%)", proc.stdout)
            self.assertIn("fund draw 49950 cents, "
                          "haircut 50042 cents", proc.stdout)
            self.assertIn("WP6 demo OK", proc.stdout)
            self.assertNotIn("matches simulate.py section (d)",
                             proc.stdout)


if __name__ == "__main__":
    unittest.main()
