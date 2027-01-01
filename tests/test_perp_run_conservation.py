#!/usr/bin/env python3
"""Independent conservation oracle for the perp book and driver.

``PerpEngine.conservation_check`` compares the engine's own
``_in``/``_out`` counters against held state -- necessary, but
the counters and the holdings are booked by the same code, so a
flow booked consistently at the wrong amount (the spec margin
formula applied to the wrong class, say) passes it. This file
rebuilds the flow ledger from OUTSIDE the counters:

- inflow: ``seed_insurance``/``top_up`` qBTC arguments, and for
  ``open`` the margin + fee recomputed from the ``decisions.py``
  spec formulas at the call's BTC price;
- outflow: ``close`` return values, and for liquidations
  ``max(settled margin, 0)`` read off the position state BEFORE
  ``_liquidate_one`` runs -- never the keeper/owner split the
  producer books;
- held: final state read directly (position margins +
  insurance + treasury - unallocated haircut).

The identity ``oracle_in == held + oracle_out`` must hold
exactly, and the oracle totals must equal the engine's own
counters. Teeth are proven in the maintenance amendment that
introduced this file (CONSOLIDATED_REPORT amendment 13): a
mutant engine booking class-C margins with the class-A formula
-- internally consistent, so ``conservation_check`` passes --
is caught by this oracle (inflow 5.501 vs 4.101 qBTC booked).

Scope limit, stated honestly: the formal class-closure seed
payout (``close_class``) is a separate outflow path this oracle
does not wrap; the driver never triggers it, and no scenario
below closes a class.
"""

import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

import decisions as D  # noqa: E402
import perp_run  # noqa: E402
from perps import PerpEngine  # noqa: E402


class OracleEngine(PerpEngine):
    """PerpEngine that rebuilds the flow ledger independently."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.o_in = Fraction(0)
        self.o_out = Fraction(0)
        OracleEngine.last = self

    def seed_insurance(self, asset_class, qbtc, seeder=None, hour=None):
        result = super().seed_insurance(
            asset_class, qbtc, seeder=seeder, hour=hour)
        self.o_in += qbtc
        return result

    def top_up(self, pid, qbtc):
        result = super().top_up(pid, qbtc)
        self.o_in += qbtc
        return result

    def open(self, owner, symbol, asset_class, side, notional_cents,
             leverage, btc_usd_cents, asset_usd_cents, **kwargs):
        pid = super().open(owner, symbol, asset_class, side,
                           notional_cents, leverage, btc_usd_cents,
                           asset_usd_cents, **kwargs)
        margin = Fraction(D.perp_margin_cents(
            notional_cents, asset_class, leverage))
        fee = Fraction(D.perp_fee_cents(notional_cents))
        self.o_in += (margin + fee) / btc_usd_cents
        return pid

    def close(self, pid, btc_usd_cents, asset_usd_cents, hour=None):
        paid = super().close(pid, btc_usd_cents, asset_usd_cents,
                             hour=hour)
        self.o_out += paid
        return paid

    def _liquidate_one(self, pos, btc_usd_cents, asset_usd_cents,
                       hour):
        settled_margin = pos.margin
        result = super()._liquidate_one(pos, btc_usd_cents,
                                        asset_usd_cents, hour)
        if settled_margin > 0:
            self.o_out += settled_margin
        return result


def held_of(engine):
    return (sum((p.margin for p in engine.positions.values()),
                Fraction(0))
            + sum(engine.insurance.values(), Fraction(0))
            + engine.treasury
            - engine.unallocated_haircut)


class OracleAssertions:
    def assert_oracle_conservation(self, engine):
        self.assertEqual(engine.o_in, held_of(engine) + engine.o_out)
        self.assertEqual(engine.o_in, engine._in)
        self.assertEqual(engine.o_out, engine._out)


class TestDriverConservation(OracleAssertions, unittest.TestCase):
    def run_driver(self, **kwargs):
        original = perp_run.PerpEngine
        perp_run.PerpEngine = OracleEngine
        try:
            result = perp_run.run_emulated_perps(**kwargs)
        finally:
            perp_run.PerpEngine = original
        engine = OracleEngine.last
        self.assertTrue(result["conservation_ok"])
        self.assert_oracle_conservation(engine)
        return result

    def test_default_run(self):
        self.run_driver()

    def test_other_seeds(self):
        self.run_driver(hours=720, seed=7)
        self.run_driver(hours=720, seed=99)

    def test_btc_gap_liquidates_all_sides(self):
        result = self.run_driver(hours=300, btc_shock=(10, -9_500))
        self.assertEqual(result["liquidations"], 14)

    def test_asset_spike_draws_insurance(self):
        result = self.run_driver(
            hours=400, seed=5, asset_shock=(20, "mSPY", -9_500))
        self.assertGreater(result["insurance_draw_total_cents"], 0)

    def test_combined_gap_draws_and_haircuts(self):
        # BTC gap plus an asset spike: the class sub-fund is
        # exhausted and the residual lands as a haircut on the
        # winning side -- the deepest outflow path the driver
        # can produce, checked by the independent ledger.
        result = self.run_driver(
            hours=300, seed=11, btc_shock=(5, -9_000),
            asset_shock=(5, "mQQQ", 9_900))
        self.assertGreater(result["insurance_draw_total_cents"], 0)
        self.assertGreater(result["haircut_total_cents"], 0)


class TestDirectEngineConservation(OracleAssertions,
                                    unittest.TestCase):
    def test_open_settle_close_and_top_up(self):
        engine = OracleEngine()
        btc = 10_000_000
        engine.seed_insurance("C", Fraction(5_000_000, btc))
        long_pid = engine.open(
            "o1", "mMXRF11", "C", "long", 10_000_000, 1, btc, 1_900,
            hour=0, corroborated=True, btc_corroborated=True)
        short_pid = engine.open(
            "o2", "mMXRF11", "C", "short", 10_000_000, 1, btc, 1_900,
            hour=0, corroborated=True, btc_corroborated=True)
        engine.top_up(long_pid, Fraction(1, 10))
        engine.settle("mMXRF11", btc, 2_100)
        paid = engine.close(short_pid, btc, 2_100, hour=1)
        self.assertGreater(paid, 0)
        self.assert_oracle_conservation(engine)


if __name__ == "__main__":
    unittest.main()
