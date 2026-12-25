#!/usr/bin/env python3
"""Emulated forward/option tests (WHITEPAPER.md section 8).

Prices are illustrative inputs (BTC US$ 47,500, SPY US$ 680),
not live quotes. 100 units of mSPY unless stated.
"""

import unittest
from fractions import Fraction

from prototype.derivatives import DerivativeEngine, DerivativeError

BTC = 4_750_000      # US$ 47,500 in cents
SPY = 68_000         # US$ 680 in cents
UNITS = 100


def forward(engine, tenor=30, cap=3 * SPY, price=SPY):
    return engine.open_forward("alice", "bob", "mSPY", "A", UNITS,
                               price, cap, tenor, BTC)


class Forwards(unittest.TestCase):
    def setUp(self):
        self.engine = DerivativeEngine()

    def test_collateral_is_each_side_worst_case(self):
        cid = forward(self.engine)
        long_cents, short_cents = \
            self.engine.forward_collateral_cents(cid)
        # Long: 100 x US$ 680. Short: 100 x (US$ 2,040 - US$ 680).
        self.assertEqual(long_cents, 6_800_000)
        self.assertEqual(short_cents, 13_600_000)
        self.engine.conservation_check()

    def test_settle_at_forward_price_returns_collateral(self):
        cid = forward(self.engine)
        result = self.engine.settle(cid, SPY, day=30)
        self.assertEqual(result["a_payout_cents"], 6_800_000)
        self.assertEqual(result["b_payout_cents"], 13_600_000)
        self.engine.conservation_check()

    def test_price_rise_pays_long_cent_for_cent(self):
        cid = forward(self.engine)
        result = self.engine.settle(cid, SPY * 3 // 2, day=31)
        # +50%: long gains 100 x US$ 340 on top of its collateral.
        self.assertEqual(result["a_payout_cents"], 10_200_000)
        self.assertEqual(result["b_payout_cents"], 10_200_000)
        self.engine.conservation_check()

    def test_worst_cases_wipe_exactly_one_side(self):
        cid = forward(self.engine)
        result = self.engine.settle(cid, 0, day=30)
        self.assertEqual(result["a_qbtc"], 0)
        self.assertEqual(result["b_payout_cents"], 20_400_000)

        cid = forward(self.engine)
        # Fix far above the cap settles at the cap: short wiped,
        # long takes the whole pot, nobody owes more than the pot.
        result = self.engine.settle(cid, 100 * SPY, day=30)
        self.assertEqual(result["b_qbtc"], 0)
        self.assertEqual(result["a_payout_cents"], 20_400_000)
        self.engine.conservation_check()

    def test_tenors_are_7_30_90_only(self):
        for tenor in (7, 30, 90):
            forward(self.engine, tenor=tenor)
        for tenor in (0, 14, 365):
            with self.assertRaises(DerivativeError):
                forward(self.engine, tenor=tenor)

    def test_cap_must_exceed_forward_price(self):
        for cap in (SPY, SPY - 1):
            with self.assertRaises(DerivativeError):
                forward(self.engine, cap=cap)

    def test_no_early_or_double_settlement(self):
        cid = forward(self.engine, tenor=7)
        with self.assertRaises(DerivativeError):
            self.engine.settle(cid, SPY, day=6)
        self.engine.settle(cid, SPY, day=7)
        with self.assertRaises(DerivativeError):
            self.engine.settle(cid, SPY, day=8)
        self.engine.conservation_check()


class Options(unittest.TestCase):
    def setUp(self):
        self.engine = DerivativeEngine()

    def put(self, premium=200_000):
        return self.engine.open_option(
            "alice", "bob", "mSPY", "A", "put", UNITS, SPY,
            premium, BTC, expiry_days=90)

    def call(self, premium=200_000, cap=2 * SPY):
        return self.engine.open_option(
            "alice", "bob", "mSPY", "A", "call", UNITS, SPY,
            premium, BTC, expiry_days=90, cap_cents=cap)

    def test_put_writer_posts_strike_times_units(self):
        cid = self.put()
        con = self.engine.contracts[cid]
        self.assertEqual(con.pot_cents, 6_800_000)
        self.engine.conservation_check()

    def test_put_pays_below_strike_only(self):
        cid = self.put()
        result = self.engine.settle(cid, SPY // 2, day=90)
        self.assertEqual(result["a_payout_cents"], 3_400_000)
        self.assertEqual(result["b_payout_cents"], 3_400_000)

        cid = self.put()
        result = self.engine.settle(cid, SPY * 2, day=90)
        self.assertEqual(result["a_qbtc"], 0)
        self.assertEqual(result["b_payout_cents"], 6_800_000)
        self.engine.conservation_check()

    def test_put_at_zero_pays_whole_pot(self):
        cid = self.put()
        result = self.engine.settle(cid, 0, day=90)
        self.assertEqual(result["b_qbtc"], 0)
        self.assertEqual(result["a_payout_cents"], 6_800_000)
        self.engine.conservation_check()

    def test_call_writer_posts_cap_minus_strike(self):
        cid = self.call()
        con = self.engine.contracts[cid]
        self.assertEqual(con.pot_cents, 6_800_000)
        result = self.engine.settle(cid, SPY * 3 // 2, day=90)
        self.assertEqual(result["a_payout_cents"], 3_400_000)
        self.assertEqual(result["b_payout_cents"], 3_400_000)
        self.engine.conservation_check()

    def test_call_above_cap_pays_whole_pot_not_more(self):
        cid = self.call()
        result = self.engine.settle(cid, 100 * SPY, day=90)
        self.assertEqual(result["b_qbtc"], 0)
        self.assertEqual(result["a_payout_cents"], 6_800_000)
        self.engine.conservation_check()

    def test_uncapped_call_refused_put_cap_refused(self):
        with self.assertRaises(DerivativeError):
            self.engine.open_option(
                "a", "b", "mSPY", "A", "call", UNITS, SPY, 0, BTC,
                expiry_days=30)
        with self.assertRaises(DerivativeError):
            self.call(cap=SPY)
        with self.assertRaises(DerivativeError):
            self.engine.open_option(
                "a", "b", "mSPY", "A", "put", UNITS, SPY, 0, BTC,
                expiry_days=30, cap_cents=2 * SPY)

    def test_buyer_max_loss_is_the_premium(self):
        # Premium leaves to the writer at inception; an out-of-the
        # money expiry pays the buyer nothing and asks for nothing
        # more -- no margin call exists in this book.
        cid = self.call(premium=200_000)
        result = self.engine.settle(cid, SPY // 2, day=90)
        self.assertEqual(result["a_qbtc"], 0)
        self.engine.conservation_check()

    def test_no_early_exercise(self):
        cid = self.put()
        with self.assertRaises(DerivativeError):
            self.engine.settle(cid, SPY // 2, day=89)
        self.engine.conservation_check()


class SolvencyUnderBtcCrash(unittest.TestCase):
    def test_pot_split_exact_whatever_btc_does(self):
        # The pot is fixed qBTC; settlement never needs a BTC
        # price, so a BTC crash cannot create a shortfall. Shares
        # are exact fractions of the pot in every outcome.
        engine = DerivativeEngine()
        for fix in (0, SPY // 3, SPY, 2 * SPY, 50 * SPY):
            cid = forward(engine)
            con = engine.contracts[cid]
            result = engine.settle(cid, fix, day=30)
            self.assertEqual(result["a_qbtc"] + result["b_qbtc"],
                             con.pot_qbtc)
            self.assertGreaterEqual(result["a_qbtc"], 0)
            self.assertGreaterEqual(result["b_qbtc"], 0)
        engine.conservation_check()

    def test_fractional_units_exact(self):
        engine = DerivativeEngine()
        cid = engine.open_forward(
            "a", "b", "mSPY", "A", Fraction(1, 3), SPY, 2 * SPY,
            7, BTC)
        result = engine.settle(cid, SPY, day=7)
        self.assertEqual(result["a_payout_cents"],
                         Fraction(SPY, 3))
        engine.conservation_check()


class AdversarialMaintenance20261217(unittest.TestCase):
    """Flaws reproduced with numbers before the fix (amendment 4)."""

    def setUp(self):
        self.engine = DerivativeEngine()

    def test_no_lookback_fix_but_late_execution_is_fine(self):
        cid = forward(self.engine)  # expiry day 30, cap 3 x SPY
        with self.assertRaises(DerivativeError):
            self.engine.settle(cid, 3 * SPY, day=10000, fix_day=10000)
        # The expiry fix itself may be executed late, like a CET.
        result = self.engine.settle(cid, SPY, day=10000, fix_day=30)
        self.assertEqual(result["a_payout_cents"], 6_800_000)
        self.assertEqual(result["fix_day"], 30)
        self.engine.conservation_check()

    def test_strict_types_no_float_or_bool_money(self):
        bad = [
            dict(units=0.1), dict(price=True), dict(price=68_000.5),
        ]
        for over in bad:
            engine = DerivativeEngine()
            with self.assertRaises(DerivativeError):
                engine.open_forward(
                    "a", "b", "mSPY", "A", over.get("units", 1),
                    over.get("price", SPY), 3 * SPY, 30, BTC)
        with self.assertRaises(DerivativeError):
            self.engine.open_forward("a", "b", "mSPY", "A", 1, SPY,
                                     3 * SPY, 30, BTC, day=-1000)
        cid = forward(self.engine)
        with self.assertRaises(DerivativeError):
            self.engine.settle(cid, float(SPY), day=30)
        self.assertFalse(self.engine.contracts[cid].settled)

    def test_symbol_class_pinned_and_parties_distinct(self):
        forward(self.engine)
        with self.assertRaises(DerivativeError):
            self.engine.open_forward("a", "b", "mSPY", "C", 1, SPY,
                                     3 * SPY, 30, BTC)
        with self.assertRaises(DerivativeError):
            self.engine.open_forward("a", "a", "mX", "A", 1, SPY,
                                     3 * SPY, 30, BTC)
        self.engine.conservation_check()


class AdversarialMaintenance20261225(unittest.TestCase):
    """Flaws reproduced with numbers before the fix (amendment 11)."""

    def setUp(self):
        self.engine = DerivativeEngine()

    def test_whitespace_symbol_cannot_bypass_class_pin(self):
        forward(self.engine)  # mSPY pinned to class A
        for sym in ("mSPY ", " mSPY", "mSPY\n", "mSPY\t"):
            with self.assertRaises(DerivativeError):
                self.engine.open_forward(
                    "carol", "dave", sym, "C", 1, SPY, 3 * SPY,
                    30, BTC)
        self.engine.conservation_check()

    def test_blank_symbol_and_nonstring_parties_refused(self):
        for sym in (" ", "   ", "\n"):
            with self.assertRaises(DerivativeError):
                self.engine.open_forward(
                    "alice", "bob", sym, "A", 1, SPY, 3 * SPY,
                    30, BTC)
        for party in (["alice"], {"name": "alice"}, 7, " alice",
                      "alice ", " "):
            with self.assertRaises(DerivativeError):
                self.engine.open_forward(
                    party, "bob", "mSPY", "A", 1, SPY, 3 * SPY,
                    30, BTC)
            with self.assertRaises(DerivativeError):
                self.engine.open_forward(
                    "alice", party, "mSPY", "A", 1, SPY, 3 * SPY,
                    30, BTC)
        # One party cannot pose as its own counterparty by
        # padding its name with a trailing space.
        with self.assertRaises(DerivativeError):
            self.engine.open_forward(
                "alice", "alice ", "mSPY", "A", 1, SPY, 3 * SPY,
                30, BTC)
        self.engine.conservation_check()

    def test_bool_and_float_cid_cannot_settle_contract_1(self):
        cid = forward(self.engine)
        self.assertEqual(cid, 1)
        for fake in (True, 1.0, "1", [1], {"cid": 1}, 0, -1, None):
            with self.assertRaises(DerivativeError):
                self.engine.settle(fake, SPY, day=30)
            with self.assertRaises(DerivativeError):
                self.engine.forward_collateral_cents(fake)
        self.assertFalse(self.engine.contracts[cid].settled)
        result = self.engine.settle(cid, SPY, day=30)
        self.assertEqual(result["a_payout_cents"], 6_800_000)
        self.engine.conservation_check()


if __name__ == "__main__":
    unittest.main()
