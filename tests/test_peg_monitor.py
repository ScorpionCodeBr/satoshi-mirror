#!/usr/bin/env python3
"""Testes unitários do monitor de divergência de peg (prototype/peg_monitor.py)."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

from peg_monitor import (  # noqa: E402
    PegMonitorError,
    evaluate_asset_peg,
    evaluate_peg_snapshot,
    main,
    render_markdown,
)


class PegMonitorTests(unittest.TestCase):
    def test_classifica_ok_warn_breach_e_circuit_breaker_com_exatidao(self) -> None:
        ok = evaluate_asset_peg("mSPY", Fraction(10025, 100), Fraction(100))
        self.assertEqual(ok["status"], "OK")
        self.assertEqual(ok["direction"], "ABOVE_PEG")
        self.assertEqual(ok["deviation_bps_exact"], "25/1")

        warn = evaluate_asset_peg("mGOLD", "99.25", "100")
        self.assertEqual(warn["status"], "WARN")
        self.assertEqual(warn["direction"], "BELOW_PEG")
        self.assertEqual(warn["deviation_bps_exact"], "-75/1")

        breach = evaluate_asset_peg("mPETR4", "101.5", "100")
        self.assertEqual(breach["status"], "BREACH")
        self.assertEqual(breach["deviation_bps_exact"], "150/1")

        cb = evaluate_asset_peg("mVALE3", "88", "100")
        self.assertEqual(cb["status"], "CIRCUIT_BREAKER")
        self.assertEqual(cb["deviation_bps_exact"], "-1200/1")

    def test_recusa_floats_booleans_duplicatas_e_afrouxamento_de_teto(self) -> None:
        with self.assertRaises(PegMonitorError):
            evaluate_asset_peg("mSPY", 100.5, 100)
        with self.assertRaises(PegMonitorError):
            evaluate_asset_peg("mSPY", True, 100)
        with self.assertRaises(PegMonitorError):
            evaluate_asset_peg("mSPY", "100", "100", crit_bps=150)
        with self.assertRaises(PegMonitorError):
            evaluate_asset_peg("mSPY", "100", "100", warn_bps=80, crit_bps=50)
        with self.assertRaises(PegMonitorError):
            evaluate_peg_snapshot([
                {"asset": "mSPY", "pool_price": "100", "oracle_price": "100"},
                {"asset": "mSPY", "pool_price": "100", "oracle_price": "100"},
            ])

    def test_snapshot_e_deterministico_e_identifica_pior_ativo(self) -> None:
        obs = [
            {"asset": "mSPY", "pool_price": "100.1", "oracle_price": "100"},
            {"asset": "mPETR4", "pool_price": "98.5", "oracle_price": "100"},
        ]
        r1 = evaluate_peg_snapshot(obs)
        r2 = evaluate_peg_snapshot(obs)
        self.assertEqual(r1["sha256"], r2["sha256"])
        self.assertEqual(r1["overall_status"], "BREACH")
        self.assertEqual(r1["worst_asset"], "mPETR4")
        self.assertEqual(r1["max_abs_deviation_bps_exact"], "150/1")

        md = render_markdown(r1)
        self.assertIn("mPETR4", md)
        self.assertIn(r1["sha256"], md)

    def test_cli_retorna_codigos_0_1_e_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p_ok = Path(tmp) / "ok.json"
            p_ok.write_text(
                json.dumps([{"asset": "mSPY", "pool_price": "100", "oracle_price": "100"}]),
                encoding="utf-8",
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_ok = main([str(p_ok), "--format", "json"])
            self.assertEqual(rc_ok, 0)
            self.assertEqual(json.loads(buf.getvalue())["overall_status"], "OK")

            p_alert = Path(tmp) / "alert.json"
            p_alert.write_text(
                json.dumps([{"asset": "mSPY", "pool_price": "102", "oracle_price": "100"}]),
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                rc_alert = main([str(p_alert)])
            self.assertEqual(rc_alert, 1)

            p_bad = Path(tmp) / "bad.json"
            p_bad.write_text(
                json.dumps([{"asset": "mSPY", "pool_price": 100.25, "oracle_price": 100}]),
                encoding="utf-8",
            )
            rc_bad = main([str(p_bad)])
            self.assertEqual(rc_bad, 2)


if __name__ == "__main__":
    unittest.main()
