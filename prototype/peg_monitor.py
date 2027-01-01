#!/usr/bin/env python3
"""Monitor determinístico de divergência entre preço de pool e oráculo (peg).

Fiel à invariante central do Satoshi Mirror: **nenhum ``float`` perto de
dinheiro**. Todos os preços e desvios em basis points (bps) são avaliados
com aritmética exata (``int`` / ``Fraction``) reutilizando as constantes e
validações de ``amm.py`` (``PROTOCOL_MAX_DEVIATION_BPS = 100`` bps = 1%,
``CIRCUIT_BREAKER_BPS`` = 1000 bps = 10%).

Classificação por ativo (fail-closed):
- ``OK``: ``|desvio_bps| <= warn_bps``
- ``WARN``: ``warn_bps < |desvio_bps| <= crit_bps``
- ``BREACH``: ``crit_bps < |desvio_bps| <= CIRCUIT_BREAKER_BPS``
- ``CIRCUIT_BREAKER``: ``|desvio_bps| > CIRCUIT_BREAKER_BPS``
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any

try:
    from prototype.amm import (
        BPS,
        CIRCUIT_BREAKER_BPS,
        PROTOCOL_MAX_DEVIATION_BPS,
        AmmError,
        _deviation_bps,
        _require_price,
    )
except ImportError:  # pragma: no cover - quando prototype/ está em sys.path
    from amm import (  # type: ignore[no-redef]
        BPS,
        CIRCUIT_BREAKER_BPS,
        PROTOCOL_MAX_DEVIATION_BPS,
        AmmError,
        _deviation_bps,
        _require_price,
    )

DEFAULT_WARN_BPS = 50
DEFAULT_CRIT_BPS = PROTOCOL_MAX_DEVIATION_BPS

# Declared caps on price inputs (maintenance amendment 9, 2026-12-24):
# a price is a short exact literal, never an unbounded integer factory.
# Before this cap, the 11-character string "1e1000000" built a
# 3,321,929-bit numerator in ~0.33 s (cost linear in the exponent, so
# "1e100000000" would take minutes and gigabytes), and "1e4000" already
# crashed evaluate_asset_peg with a raw OverflowError in the float
# display. The caps are judged BEFORE the expensive construction:
# text length and exponent magnitude first, result bit length after.
MAX_PRICE_TEXT_CHARS = 128
MAX_PRICE_EXPONENT = 256
# 4096 bits per side keeps every derived string under Python's
# int->str digit limit: a deviation multiplies one side by the other's
# denominator, so its numerator/denominator stay below ~2^8206
# (~2,470 decimal digits < 4,300).
MAX_PRICE_BITS = 4096

# Declared caps on aggregate inputs (maintenance amendment 16,
# 2027-01-01): amendment 9 capped the cost PER price, but the
# snapshot list, and the CLI file behind it, stayed uncapped --
# a 50,000-observation snapshot took ~7.3 s of exact evaluation
# and a giant snapshot file was read whole before any refusal.
# One observation per asset is the snapshot contract (duplicates
# are refused), and the asset universe of this design is dozens,
# so 1,024 is generous headroom, judged before any evaluation.
# The file cap matches the bulletin board's declared 8 MiB
# total-payload ceiling (bulletin_board.py, 2026-12-18).
MAX_SNAPSHOT_OBSERVATIONS = 1024
MAX_SNAPSHOT_FILE_BYTES = 8 * 1024 * 1024

_SEVERITY_ORDER = {
    "OK": 0,
    "WARN": 1,
    "BREACH": 2,
    "CIRCUIT_BREAKER": 3,
}


class PegMonitorError(ValueError):
    """Entrada inválida ou fora do contrato exato (sem floats)."""


def parse_exact_price(raw: Any, label: str = "price") -> Fraction:
    """Converte ``int``, ``Fraction`` ou string racional/decimal em ``Fraction`` exata.

    Recusa explicitamente ``bool``, ``float``, strings vazias, ``NaN``/``inf``
    e valores não positivos.
    """
    if isinstance(raw, bool) or isinstance(raw, float):
        raise PegMonitorError(
            f"{label} não aceita bool nem float (use int, Fraction ou string exata): {raw!r}"
        )
    if isinstance(raw, (int, Fraction)):
        value = raw
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            raise PegMonitorError(f"{label} vazio")
        if len(text) > MAX_PRICE_TEXT_CHARS:
            raise PegMonitorError(
                f"{label} excede o teto declarado de {MAX_PRICE_TEXT_CHARS} "
                f"caracteres para um literal de preço: {len(text)}"
            )
        if "/" not in text:
            mantissa, sep, exponent = text.lower().partition("e")
            if sep:
                try:
                    exp_value = int(exponent.replace("_", ""))
                except ValueError as exc:
                    raise PegMonitorError(f"{label} inválido: {raw!r}") from exc
                if abs(exp_value) > MAX_PRICE_EXPONENT:
                    raise PegMonitorError(
                        f"{label} com expoente {exp_value} fora do teto "
                        f"declarado ±{MAX_PRICE_EXPONENT}"
                    )
        try:
            value = Fraction(text)
        except (ValueError, ZeroDivisionError) as exc:
            raise PegMonitorError(f"{label} inválido: {raw!r}") from exc
    else:
        raise PegMonitorError(f"{label} com tipo não suportado: {type(raw).__name__}")

    try:
        value = _require_price(value, label=label)
    except AmmError as exc:
        raise PegMonitorError(str(exc)) from exc
    if (
        value.numerator.bit_length() > MAX_PRICE_BITS
        or value.denominator.bit_length() > MAX_PRICE_BITS
    ):
        raise PegMonitorError(
            f"{label} excede o teto declarado de {MAX_PRICE_BITS} bits "
            "para numerador/denominador de preço"
        )
    return value


def _validate_band(bps: Any, label: str) -> int:
    if isinstance(bps, bool) or not isinstance(bps, int) or bps < 0:
        raise PegMonitorError(f"{label} deve ser inteiro >= 0, obtido {bps!r}")
    return bps


def _format_bps_display(value: Fraction) -> str:
    """Display de bps com 4 casas; exato mesmo fora do alcance de float.

    O caminho float é o histórico (idêntico para qualquer desvio que um
    float representa). Acima disso, ``float(Fraction)`` levanta
    OverflowError cru — o display é então montado da expansão decimal
    exata, arredondando a 4ª casa, sem nunca tocar em float.
    """
    try:
        return f"{float(value):.4f}"
    except OverflowError:
        scaled = abs(value) * 10000
        quotient, remainder = divmod(scaled.numerator, scaled.denominator)
        if 2 * remainder >= scaled.denominator:
            quotient += 1
        digits = str(quotient).rjust(5, "0")
        sign = "-" if value < 0 else ""
        return f"{sign}{digits[:-4]}.{digits[-4:]}"


def _canonical_sha256(payload: dict[str, Any]) -> str:
    raw = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def evaluate_asset_peg(
    asset: str,
    pool_price: int | Fraction | str,
    oracle_price: int | Fraction | str,
    *,
    warn_bps: int = DEFAULT_WARN_BPS,
    crit_bps: int = DEFAULT_CRIT_BPS,
) -> dict[str, Any]:
    """Avalia o desvio exato (em bps) de um único ativo sintético."""
    if not isinstance(asset, str) or not asset.strip():
        raise PegMonitorError("asset deve ser uma string não vazia")
    warn = _validate_band(warn_bps, "warn_bps")
    crit = _validate_band(crit_bps, "crit_bps")
    if warn > crit:
        raise PegMonitorError(
            f"warn_bps ({warn}) não pode exceder crit_bps ({crit})"
        )
    if crit > PROTOCOL_MAX_DEVIATION_BPS:
        raise PegMonitorError(
            f"crit_bps ({crit}) não pode afrouxar o teto do protocolo "
            f"({PROTOCOL_MAX_DEVIATION_BPS})"
        )

    pool_f = parse_exact_price(pool_price, label=f"{asset}.pool_price")
    oracle_f = parse_exact_price(oracle_price, label=f"{asset}.oracle_price")
    dev_bps = _deviation_bps(pool_f, oracle_f)
    abs_dev = abs(dev_bps)

    if abs_dev > CIRCUIT_BREAKER_BPS:
        status = "CIRCUIT_BREAKER"
    elif abs_dev > crit:
        status = "BREACH"
    elif abs_dev > warn:
        status = "WARN"
    else:
        status = "OK"

    if dev_bps > 0:
        direction = "ABOVE_PEG"
    elif dev_bps < 0:
        direction = "BELOW_PEG"
    else:
        direction = "AT_PEG"

    return {
        "asset": asset.strip(),
        "status": status,
        "direction": direction,
        "pool_price": str(pool_f),
        "oracle_price": str(oracle_f),
        "deviation_bps_exact": f"{dev_bps.numerator}/{dev_bps.denominator}",
        "deviation_bps_display": _format_bps_display(dev_bps),
        "abs_deviation_bps_exact": f"{abs_dev.numerator}/{abs_dev.denominator}",
        "warn_bps": warn,
        "crit_bps": crit,
        "protocol_cap_bps": PROTOCOL_MAX_DEVIATION_BPS,
        "circuit_breaker_bps": CIRCUIT_BREAKER_BPS,
    }


def evaluate_peg_snapshot(
    observations: list[dict[str, Any]],
    *,
    default_warn_bps: int = DEFAULT_WARN_BPS,
    default_crit_bps: int = DEFAULT_CRIT_BPS,
) -> dict[str, Any]:
    """Avalia um conjunto de ativos sintéticos e produz relatório determinístico."""
    if not isinstance(observations, list) or not observations:
        raise PegMonitorError("observations deve ser uma lista não vazia")
    if len(observations) > MAX_SNAPSHOT_OBSERVATIONS:
        raise PegMonitorError(
            f"observations excede o teto declarado de "
            f"{MAX_SNAPSHOT_OBSERVATIONS} observações: "
            f"{len(observations)}"
        )

    results: list[dict[str, Any]] = []
    seen_assets: set[str] = set()
    worst_abs = Fraction(-1)
    worst_asset = ""
    overall_status = "OK"

    for idx, obs in enumerate(observations):
        if not isinstance(obs, dict):
            raise PegMonitorError(f"observação #{idx} deve ser um objeto dict")
        asset = obs.get("asset")
        if isinstance(asset, str) and asset.strip().casefold() in seen_assets:
            raise PegMonitorError(f"ativo duplicado no snapshot: {asset.strip()!r}")
        item = evaluate_asset_peg(
            asset=obs.get("asset", ""),
            pool_price=obs.get("pool_price"),
            oracle_price=obs.get("oracle_price"),
            warn_bps=obs.get("warn_bps", default_warn_bps),
            crit_bps=obs.get("crit_bps", default_crit_bps),
        )
        seen_assets.add(item["asset"].casefold())
        results.append(item)

        abs_dev = Fraction(item["abs_deviation_bps_exact"])
        if abs_dev > worst_abs:
            worst_abs = abs_dev
            worst_asset = item["asset"]
        if _SEVERITY_ORDER[item["status"]] > _SEVERITY_ORDER[overall_status]:
            overall_status = item["status"]

    counts = {k: 0 for k in _SEVERITY_ORDER}
    for r in results:
        counts[r["status"]] += 1

    core = {
        "schema_version": 1,
        "bps_scale": BPS,
        "overall_status": overall_status,
        "worst_asset": worst_asset,
        "max_abs_deviation_bps_exact": f"{worst_abs.numerator}/{worst_abs.denominator}",
        "max_abs_deviation_bps_display": _format_bps_display(worst_abs),
        "counts": counts,
        "assets": results,
    }
    return {**core, "sha256": _canonical_sha256(core)}


def render_markdown(report: dict[str, Any]) -> str:
    """Formata o relatório de peg em Markdown."""
    lines = [
        "# Relatório de Monitoramento de Peg — Satoshi Mirror",
        "",
        f"- **Status geral:** `{report['overall_status']}`",
        f"- **Maior desvio absoluto:** `{report['max_abs_deviation_bps_display']} bps` "
        f"(ativo: `{report['worst_asset']}`)",
        f"- **SHA-256 canônico:** `{report['sha256']}`",
        "",
        "| Ativo | Status | Direção | Pool | Oráculo | Desvio (bps) |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    lines.extend(
        f"| {item['asset']} | {item['status']} | {item['direction']} | "
        f"{item['pool_price']} | {item['oracle_price']} | "
        f"{item['deviation_bps_display']} |"
        for item in report["assets"]
    )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Avalia divergências de peg vs oráculo com aritmética exata (sem floats)."
    )
    parser.add_argument(
        "snapshot",
        type=Path,
        help="Arquivo JSON contendo lista de observações ou {'observations': [...]}",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Formato de saída (padrão: markdown).",
    )
    args = parser.parse_args(argv)

    try:
        if args.snapshot.stat().st_size > MAX_SNAPSHOT_FILE_BYTES:
            raise PegMonitorError(
                f"arquivo de snapshot excede o teto declarado de "
                f"{MAX_SNAPSHOT_FILE_BYTES} bytes"
            )
        raw = json.loads(args.snapshot.read_text(encoding="utf-8"))
        observations = (
            raw["observations"]
            if isinstance(raw, dict) and "observations" in raw
            else raw
        )
        report = evaluate_peg_snapshot(observations)
    except (OSError, UnicodeDecodeError, ValueError, PegMonitorError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(render_markdown(report))
    return 0 if report["overall_status"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
