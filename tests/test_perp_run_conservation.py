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
payout (``close_class``) was a separate outflow path this
oracle did not wrap when it was introduced (amendment 13);
amendment 14 wraps it -- see ``OracleEngine.close_class`` and
``TestClassClosureConservation`` below, which recompute the
fee sweep, the retained dust reserve and every pro-rata
payout from the pre-closure state, outside the producer's
distribution code.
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

    def close_class(self, asset_class, hour, btc_usd_cents=None):
        # Independent expectation, recomputed from the state
        # standing BEFORE the call and the spec rules in the
        # close_class docstring (fee layer sweeps to treasury;
        # principal above any retained dust reserve returns
        # pro-rata by recorded seed; the legacy unrecorded
        # share stays locked) -- never from the producer's
        # _distribute_closure arithmetic.
        insurance_before = self.insurance[asset_class]
        fee_before = self._fee_balance[asset_class]
        dust_before = self._dust_reserve[asset_class]
        seed_before = list(self.seed_ledger)
        live_before = [p for p in self.positions.values()
                       if not p.closed
                       and p.asset_class == asset_class]
        result = super().close_class(
            asset_class, hour, btc_usd_cents=btc_usd_cents)
        if result.get("dust_tail"):
            dust = sum(
                (p.units * self._last_asset_cents[p.symbol]
                 for p in live_before), Fraction(0))
            retained = min(
                insurance_before,
                dust * D.DUST_TAIL_RESERVE_BPS / D.BPS
                / btc_usd_cents)
            if result["dust_reserve_qbtc"] != retained:
                raise AssertionError(
                    f"dust reserve: oracle {retained} != "
                    f"producer {result['dust_reserve_qbtc']}")
        else:
            retained = Fraction(0)
        if result["already_closed"] and dust_before == 0:
            # Terminal idempotence: with no dust reserve left
            # to release, a repeat closure pays nothing again
            # -- the locked legacy share stays locked, it is
            # NOT redistributed to the recorded seeders.
            fee_expected = Fraction(0)
            principal = Fraction(0)
        else:
            fee_expected = min(
                fee_before, max(insurance_before - retained,
                                Fraction(0)))
            principal = insurance_before - fee_expected - retained
        recorded = {}
        total_seed = Fraction(0)
        for cls, seeder, qbtc, _hour in seed_before:
            if cls != asset_class:
                continue
            total_seed += qbtc
            if seeder is not None:
                recorded[seeder] = (recorded.get(
                    seeder, Fraction(0)) + qbtc)
        payouts_expected = {}
        if principal > 0 and total_seed > 0:
            for seeder, seeded in recorded.items():
                payouts_expected[seeder] = (
                    principal * seeded / total_seed)
        if result["fee_swept_qbtc"] != fee_expected:
            raise AssertionError(
                f"fee swept: oracle {fee_expected} != "
                f"producer {result['fee_swept_qbtc']}")
        if result["payouts"] != payouts_expected:
            raise AssertionError(
                f"payouts: oracle {payouts_expected} != "
                f"producer {result['payouts']}")
        if result["locked_qbtc"] != self.insurance[asset_class]:
            raise AssertionError("locked != remaining insurance")
        self.o_out += sum(result["payouts"].values(),
                          Fraction(0))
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


class TestClassClosureConservation(OracleAssertions,
                                   unittest.TestCase):
    """close_class under the independent oracle (amendment 14).

    Every scenario asserts the exact identity with the closure
    payouts counted as outflow, on top of the wrapper's own
    recomputation of fee sweep, reserve and payouts.
    """

    BTC = 4_750_000
    SPY = 68_000
    VALUE = 1_000_000
    EVIDENCE = "a" * 64

    def pair(self, engine, notional=None):
        notional = self.VALUE if notional is None else notional
        long_pid = engine.open(
            "alice", "mSPY", "A", "long", notional, 2,
            self.BTC, self.SPY)
        short_pid = engine.open(
            "bob", "mSPY", "A", "short", notional, 2,
            self.BTC, self.SPY)
        return long_pid, short_pid

    def test_ordinary_dormant_closure(self):
        engine = OracleEngine()
        engine.seed_insurance(
            "A", Fraction(300_000, self.BTC), seeder="seeder-1",
            hour=0)
        engine.seed_insurance(
            "A", Fraction(200_000, self.BTC), seeder="seeder-2",
            hour=0)
        engine.seed_insurance(
            "A", Fraction(100_000, self.BTC), hour=0)  # legacy
        long_pid, short_pid = self.pair(engine)
        engine.close(long_pid, self.BTC, self.SPY, hour=10)
        engine.close(short_pid, self.BTC, self.SPY, hour=10)
        result = engine.close_class("A", 10 + 4_320)
        self.assertFalse(result["already_closed"])
        # Legacy sixth of the principal has no owner: locked.
        self.assertGreater(result["locked_qbtc"], 0)
        self.assert_oracle_conservation(engine)
        # Idempotent: a second closure pays nothing again.
        again = engine.close_class("A", 10 + 4_320)
        self.assertTrue(again["already_closed"])
        self.assertEqual(again["payouts"], {})
        self.assert_oracle_conservation(engine)

    def test_emergency_empty_closure(self):
        engine = OracleEngine()
        engine.seed_insurance(
            "A", Fraction(300_000, self.BTC), seeder="seeder-1",
            hour=0)
        long_pid, short_pid = self.pair(engine)
        engine.declare_emergency_closure(
            "A", "oracle_dead", 9, self.EVIDENCE, hour=2)
        engine.close(long_pid, self.BTC, self.SPY, hour=10)
        engine.close(short_pid, self.BTC, self.SPY, hour=10)
        result = engine.close_class("A", 11)
        self.assertTrue(result["emergency"])
        self.assertEqual(engine.insurance["A"], 0)
        self.assert_oracle_conservation(engine)

    def test_dust_tail_closure_and_reserve_release(self):
        engine = OracleEngine()
        engine.seed_insurance(
            "A", Fraction(300_000, self.BTC), seeder="seeder-1",
            hour=0)
        engine.seed_insurance(
            "A", Fraction(200_000, self.BTC), seeder="seeder-2",
            hour=0)
        long_pid, short_pid = self.pair(engine, notional=40_000)
        engine.declare_emergency_closure(
            "A", "oracle_dead", 9, self.EVIDENCE, hour=10)
        result = engine.close_class(
            "A", 10 + 4_320, btc_usd_cents=self.BTC)
        self.assertTrue(result["dust_tail"])
        self.assertGreater(result["dust_reserve_qbtc"], 0)
        self.assert_oracle_conservation(engine)
        engine.close(long_pid, self.BTC, self.SPY, hour=5_000)
        engine.close(short_pid, self.BTC, self.SPY, hour=5_000)
        release = engine.close_class("A", 5_001)
        self.assertTrue(release["already_closed"])
        self.assertEqual(engine.insurance["A"], 0)
        self.assert_oracle_conservation(engine)

    def test_refused_closure_moves_nothing(self):
        engine = OracleEngine()
        engine.seed_insurance(
            "A", Fraction(300_000, self.BTC), seeder="seeder-1",
            hour=0)
        long_pid, short_pid = self.pair(engine)
        engine.close(long_pid, self.BTC, self.SPY, hour=10)
        engine.close(short_pid, self.BTC, self.SPY, hour=10)
        in_before, out_before = engine.o_in, engine.o_out
        insurance_before = engine.insurance["A"]
        with self.assertRaises(Exception):
            engine.close_class("A", 10 + 4_319)  # one hour early
        self.assertEqual(engine.o_in, in_before)
        self.assertEqual(engine.o_out, out_before)
        self.assertEqual(engine.insurance["A"], insurance_before)
        self.assert_oracle_conservation(engine)


if __name__ == "__main__":
    unittest.main()
