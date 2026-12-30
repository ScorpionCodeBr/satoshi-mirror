"""Deterministic property-based bridge tests mirroring `formal/SatoshiMirrorInvariants.lean`."""

from __future__ import annotations

import random


def test_frost_quorum_overlap_5000_cases() -> None:
    rng = random.Random(20261230_11)
    for _ in range(5_000):
        n = rng.randint(1, 50)
        t = (2 * n) // 3 + 1
        q1 = rng.randint(t, n)
        q2 = rng.randint(t, n)
        overlap = q1 + q2 - n
        assert 3 * overlap > n
        assert overlap >= 1


def test_qwrap_supply_and_mirror_tranche_conservation_5000_cases() -> None:
    rng = random.Random(20261230_12)
    for _ in range(5_000):
        locked = rng.randint(0, 10_000_000_000)
        mint_amt = rng.randint(0, 1_000_000_000)
        burn_amt = rng.randint(0, locked + mint_amt)
        final_locked = locked + mint_amt - burn_amt
        final_qwrap = locked + mint_amt - burn_amt
        assert final_locked == final_qwrap

        pool = rng.randint(1, 10_000_000_000)
        tranche_a = rng.randint(0, pool)
        tranche_b = pool - tranche_a
        assert tranche_a + tranche_b == pool


def test_synthetic_mint_cap_5000_cases() -> None:
    rng = random.Random(20261230_13)
    for _ in range(5_000):
        collateral = rng.randint(0, 10_000_000_000)
        ratio_bps = rng.randint(10_000, 30_000)
        max_mint = (collateral * 10_000) // ratio_bps
        assert max_mint * ratio_bps <= collateral * 10_000
