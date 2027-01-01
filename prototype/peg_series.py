#!/usr/bin/env python3
"""Detector determinístico de desvio persistente de peg ao longo de vários blocos.

Complementa ``peg_monitor.evaluate_asset_peg`` detectando quando um ativo
permanece fora da banda de alerta (``WARN``/``BREACH``/``CIRCUIT_BREAKER``) por
``min_consecutive`` observações seguidas — distinguindo um pico transitório
(1 bloco) de um desvio persistente que exige atenção.

Aritmética exata (``Fraction``/``int``), zero floats perto de dinheiro.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

try:
    from peg_monitor import (
        DEFAULT_CRIT_BPS,
        DEFAULT_WARN_BPS,
        PegMonitorError,
        evaluate_asset_peg,
    )
except ImportError:  # pragma: no cover
    from prototype.peg_monitor import (  # type: ignore[no-redef]
        DEFAULT_CRIT_BPS,
        DEFAULT_WARN_BPS,
        PegMonitorError,
        evaluate_asset_peg,
    )


# Declared cap on aggregate input (maintenance amendment 16,
# 2027-01-01): the series stayed uncapped after amendment 9
# capped the per-price cost in peg_monitor.py -- evaluation is
# linear per sample, so an unbounded list is an unbounded cost.
# 10,000 hourly samples is over a year of continuous marks and
# more than 4x the longest run in this design (2,160 hours);
# the cap is judged before any sample is evaluated.
MAX_SERIES_SAMPLES = 10_000


def _canonical_sha256(payload: dict[str, Any]) -> str:
    raw = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def evaluate_peg_series(
    asset: str,
    samples: list[dict[str, Any]],
    *,
    warn_bps: int = DEFAULT_WARN_BPS,
    crit_bps: int = DEFAULT_CRIT_BPS,
    min_consecutive: int = 3,
) -> dict[str, Any]:
    """Avalia uma série temporal de observações de peg para um único ativo."""
    if not isinstance(samples, list) or not samples:
        raise PegMonitorError("samples deve ser uma lista não vazia")
    if len(samples) > MAX_SERIES_SAMPLES:
        raise PegMonitorError(
            f"samples excede o teto declarado de "
            f"{MAX_SERIES_SAMPLES} amostras: {len(samples)}"
        )
    if isinstance(min_consecutive, bool) or not isinstance(min_consecutive, int) or min_consecutive <= 0:
        raise PegMonitorError("min_consecutive deve ser inteiro positivo")

    current_streak = 0
    max_streak = 0
    evaluated: list[dict[str, Any]] = []

    for idx, sample in enumerate(samples):
        if not isinstance(sample, dict):
            raise PegMonitorError(f"amostra #{idx} deve ser um dict")
        height = sample.get("height", idx)
        if isinstance(height, bool) or not isinstance(height, int) or height < 0:
            raise PegMonitorError(
                f"amostra #{idx} com height inválido (inteiro >= 0): {height!r}"
            )
        ev = evaluate_asset_peg(
            asset,
            sample.get("pool_price"),
            sample.get("oracle_price"),
            warn_bps=warn_bps,
            crit_bps=crit_bps,
        )
        if ev["status"] != "OK":
            current_streak += 1
            if current_streak > max_streak:
                max_streak = current_streak
        else:
            current_streak = 0
        evaluated.append({
            "height": height,
            "status": ev["status"],
            "direction": ev["direction"],
            "deviation_bps_exact": ev["deviation_bps_exact"],
            "deviation_bps_display": ev["deviation_bps_display"],
            "consecutive_off_peg": current_streak,
        })

    persistent = max_streak >= min_consecutive
    core: dict[str, Any] = {
        "schema_version": 1,
        "asset": asset.strip(),
        "total_samples": len(evaluated),
        "min_consecutive": min_consecutive,
        "max_consecutive_off_peg": max_streak,
        "current_consecutive_off_peg": current_streak,
        "persistent_depeg_alert": persistent,
        "series": evaluated,
    }
    return {**core, "sha256": _canonical_sha256(core)}
