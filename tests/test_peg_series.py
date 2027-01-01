#!/usr/bin/env python3
"""Testes unitários para prototype/peg_series.py."""
from __future__ import annotations

import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

from peg_monitor import PegMonitorError  # noqa: E402
from peg_series import evaluate_peg_series  # noqa: E402


class PegSeriesTests(unittest.TestCase):
    def test_pico_transitorio_nao_dispara_alerta_persistente(self) -> None:
        samples = [
            {"height": 1, "pool_price": "100", "oracle_price": "100"},
            {"height": 2, "pool_price": "101.5", "oracle_price": "100"},
            {"height": 3, "pool_price": "100.1", "oracle_price": "100"},
        ]
        res = evaluate_peg_series("mSPY", samples, min_consecutive=3)
        self.assertFalse(res["persistent_depeg_alert"])
        self.assertEqual(res["max_consecutive_off_peg"], 1)
        self.assertEqual(res["current_consecutive_off_peg"], 0)

    def test_desvio_consecutivo_dispara_alerta_deterministico(self) -> None:
        samples = [
            {"height": 10, "pool_price": "99", "oracle_price": "100"},
            {"height": 11, "pool_price": "98.8", "oracle_price": "100"},
            {"height": 12, "pool_price": "98.5", "oracle_price": "100"},
        ]
        r1 = evaluate_peg_series("mPETR4", samples, min_consecutive=3)
        r2 = evaluate_peg_series("mPETR4", samples, min_consecutive=3)
        self.assertTrue(r1["persistent_depeg_alert"])
        self.assertEqual(r1["max_consecutive_off_peg"], 3)
        self.assertEqual(r1["sha256"], r2["sha256"])

        with self.assertRaises(PegMonitorError):
            evaluate_peg_series("mPETR4", [], min_consecutive=3)
        with self.assertRaises(PegMonitorError):
            evaluate_peg_series("mPETR4", samples, min_consecutive=0)


class PegSeriesAmendment9Tests(unittest.TestCase):
    """Regressão da emenda 9: height é dado de terceiro que entra no
    relatório assinado por hash — height não-inteiro derrubava a série
    com TypeError cru (Fraction) ou entrava sem sentido (dict)."""

    def test_height_invalido_recusado_com_erro_do_contrato(self) -> None:
        base = {"pool_price": "100", "oracle_price": "100"}
        for bad_height in (Fraction(1, 3), {"a": 1}, -1, True, "12", 1.5):
            with self.assertRaises(PegMonitorError, msg=f"height={bad_height!r}"):
                evaluate_peg_series("mSPY", [{**base, "height": bad_height}])

    def test_height_ausente_usa_indice_e_zero_e_valido(self) -> None:
        res = evaluate_peg_series(
            "mSPY",
            [
                {"pool_price": "100", "oracle_price": "100"},
                {"height": 0, "pool_price": "100", "oracle_price": "100"},
            ],
        )
        self.assertEqual([s["height"] for s in res["series"]], [0, 0])


class PegSeriesAmendment16Tests(unittest.TestCase):
    """Regressão da emenda 16 (2027-01-01): a série seguia sem teto
    de amostras — custo linear sem limite declarado. Falha no
    código pré-emenda."""

    def test_serie_acima_do_teto_recusada(self) -> None:
        from peg_series import MAX_SERIES_SAMPLES

        samples = [
            {"pool_price": "100", "oracle_price": "100"}
            for _ in range(MAX_SERIES_SAMPLES + 1)
        ]
        with self.assertRaises(PegMonitorError):
            evaluate_peg_series("mSPY", samples)
        res = evaluate_peg_series(
            "mSPY", samples[:MAX_SERIES_SAMPLES])
        self.assertEqual(res["total_samples"], MAX_SERIES_SAMPLES)


if __name__ == "__main__":
    unittest.main()
