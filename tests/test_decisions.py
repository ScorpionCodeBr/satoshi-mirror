"""Pin the 2026-12-15 decision-council parameters (DECISIONS.md)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))
import decisions as D  # noqa: E402


class OperatorEconomics(unittest.TestCase):
    def test_bond_tiers(self):
        self.assertEqual(D.operator_bond_cents(100_000_00), 5_000_00)
        self.assertEqual(D.operator_bond_cents(100_000_01), 12_500_00)
        self.assertEqual(D.operator_bond_cents(10_000_000_00), 25_000_00)

    def test_pay_split_conserves_cents_and_rewards_valid_rounds(self):
        out = D.operator_pay(10_001, {"op1": 3, "op2": 1, "op3": 0})
        total = (sum(out["operators"].values()) + out["infrastructure"]
                 + out["audit_reserve"])
        self.assertEqual(total, 10_001)
        self.assertGreater(out["operators"]["op1"], out["operators"]["op2"])
        self.assertEqual(out["operators"]["op3"], 0)

    def test_liveness_and_slash_only_for_provable_faults(self):
        self.assertEqual(D.operator_month_status(10, 100), "paid")
        self.assertEqual(D.operator_month_status(11, 100),
                         "forfeit_month_pay")
        self.assertEqual(D.operator_month_status(26, 100),
                         "remove_by_reshare")
        self.assertEqual(D.slash_bps("double_sign"), 10_000)
        self.assertEqual(D.slash_bps("honest_outlier"), 0)


class RollupAndLeverage(unittest.TestCase):
    def test_rollup_holds_no_btc_and_has_no_admin_key(self):
        self.assertTrue(D.ROLLUP["dedicated"])
        self.assertFalse(D.ROLLUP["holds_user_btc"])
        self.assertFalse(D.ROLLUP["admin_key"])
        self.assertEqual(D.ROLLUP["forced_exit_days"], 7)

    def test_leverage_caps(self):
        self.assertEqual((D.leverage_cap("A"), D.leverage_cap("B"),
                          D.leverage_cap("C")), (2, 2, 1))
        with self.assertRaises(ValueError):
            D.perp_margin_cents(10_000_00, "A", 3)
        with self.assertRaises(ValueError):
            D.perp_margin_cents(10_000_00, "C", 2)

    def test_perp_margin_math(self):
        # Class A 2x on US$ 10,000: 90% margin, 75% liquidation level.
        self.assertEqual(D.perp_margin_cents(10_000_00, "A", 2), 9_000_00)
        self.assertEqual(
            D.perp_liquidation_level_cents(10_000_00, "A", 2), 7_500_00)
        self.assertEqual(D.perp_margin_cents(10_000_00, "B", 2), 10_500_00)


class LaunchInsurancePauseBond(unittest.TestCase):
    def test_launch_waves_sequence(self):
        flat = [a for wave in D.LAUNCH_WAVES for a in wave]
        self.assertEqual(flat[0], "mSPY")
        self.assertEqual(flat[-1], "mNVDA")
        self.assertEqual(len(flat), len(set(flat)))

    def test_per_class_insurance(self):
        self.assertEqual(D.INSURANCE_SCOPE, "per_class")
        self.assertEqual(D.insurance_target_cents(1_000_000_00), 50_000_00)
        self.assertEqual(D.insurance_draw(50_000_00, 50_000_00), (50_000_00, 0))
        self.assertEqual(D.insurance_draw(50_000_00, 100_000_00),
                         (50_000_00, 50_000_00))
        self.assertEqual(
            D.insurance_overflow_cents(80_000_00, 1_000_000_00), 5_000_00)
        self.assertEqual(
            D.insurance_overflow_cents(50_000_00, 1_000_000_00), 0)

    def test_book_overflow_spot_unchanged_perp_base_is_notional(self):
        # Hand-computed: 7.5% of US$ 1,000,000.00 is US$ 75,000.00,
        # so an US$ 80,000.00 sub-fund sweeps US$ 5,000.00 in
        # either book; at US$ 75,000.00 exactly it sweeps nothing.
        self.assertEqual(
            D.book_insurance_overflow_cents(
                "spot", 80_000_00, 1_000_000_00), 5_000_00)
        self.assertEqual(
            D.book_insurance_overflow_cents(
                "perp", 80_000_00, 1_000_000_00), 5_000_00)
        self.assertEqual(
            D.book_insurance_overflow_cents(
                "perp", 75_000_00, 1_000_000_00), 0)
        # Ceiling floors to whole cents: 7.5% of 101 cents is
        # 7.575, floored to 7, so 10 cents sweeps 3.
        self.assertEqual(
            D.book_insurance_overflow_cents("spot", 10, 101), 3)
        self.assertEqual(
            D.book_insurance_overflow_cents("perp", 10, 101), 3)
        # Exact Fraction cents (the perp engine's unit): 7.5% of
        # 1,000 cents is 75, so 75.5 cents sweeps exactly 0.5.
        from fractions import Fraction
        self.assertEqual(
            D.book_insurance_overflow_cents(
                "perp", Fraction(151, 2), 1_000), Fraction(1, 2))

    def test_book_overflow_zero_base_sweeps_nothing_either_book(self):
        # Dormant-book guard in both books: zero spot supply /
        # zero perp matched notional sweeps nothing, so the
        # sub-fund keeps its cover for reopening instead of a
        # zero ceiling stripping it whole.
        self.assertEqual(
            D.book_insurance_overflow_cents("spot", 50_000_00, 0), 0)
        self.assertEqual(
            D.book_insurance_overflow_cents("spot", 100, 0), 0)
        self.assertEqual(
            D.book_insurance_overflow_cents("perp", 50_000_00, 0), 0)
        self.assertEqual(
            D.book_insurance_overflow_cents("perp", 0, 0), 0)
        self.assertEqual(D.insurance_overflow_cents(100, 0), 0)

    def test_book_overflow_invalid_inputs_rejected(self):
        for bad in (-1, True, False, 1.0, 80_000_00.0, "100", None):
            with self.assertRaises(ValueError):
                D.book_insurance_overflow_cents(
                    "perp", bad, 1_000_000_00)
            with self.assertRaises(ValueError):
                D.book_insurance_overflow_cents(
                    "perp", 80_000_00, bad)
        for bad_book in ("Spot", "perps", "", None, 0):
            with self.assertRaises(ValueError):
                D.book_insurance_overflow_cents(
                    bad_book, 80_000_00, 1_000_000_00)

    def test_supply_cap_seeding_gate_boundary(self):
        # Hand-computed: 5% of a US$ 1,000,000.00 cap is US$ 50,000.00.
        self.assertFalse(D.supply_cap_raise_allowed(49_999_99, 1_000_000_00))
        self.assertTrue(D.supply_cap_raise_allowed(50_000_00, 1_000_000_00))
        self.assertTrue(D.supply_cap_raise_allowed(50_000_01, 1_000_000_00))

    def test_supply_cap_seeding_gate_rounds_target_up(self):
        # Hand-computed ceil cases: 5% of 101 cents is 5.05 -> 6 cents;
        # 5% of 20 cents is exactly 1 cent; 5% of 21 cents is 1.05 -> 2.
        self.assertFalse(D.supply_cap_raise_allowed(5, 101))
        self.assertTrue(D.supply_cap_raise_allowed(6, 101))
        self.assertTrue(D.supply_cap_raise_allowed(1, 20))
        self.assertFalse(D.supply_cap_raise_allowed(1, 21))
        self.assertTrue(D.supply_cap_raise_allowed(2, 21))

    def test_max_supported_cap_is_exact_inverse(self):
        # Hand-computed: US$ 50,000.00 seeds exactly a US$ 1,000,000.00
        # cap; one cent more of cap needs US$ 50,000.01 of sub-fund.
        self.assertEqual(D.max_supported_cap_cents(50_000_00), 1_000_000_00)
        self.assertTrue(D.supply_cap_raise_allowed(50_000_00, 1_000_000_00))
        self.assertFalse(
            D.supply_cap_raise_allowed(50_000_00, 1_000_000_01))
        # Small literals: 1 cent seeds 20 cents of cap, not 21;
        # 6 cents seed 120 cents of cap, not 121 (which needs 7).
        self.assertEqual(D.max_supported_cap_cents(1), 20)
        self.assertEqual(D.max_supported_cap_cents(6), 120)
        self.assertFalse(D.supply_cap_raise_allowed(6, 121))

    def test_supply_cap_gate_zero_and_invalid_inputs(self):
        self.assertTrue(D.supply_cap_raise_allowed(0, 0))
        self.assertFalse(D.supply_cap_raise_allowed(0, 1))
        self.assertEqual(D.max_supported_cap_cents(0), 0)
        for bad in (-1, True, False, 1.0, 50_000_00.0, "100", None):
            with self.assertRaises(ValueError):
                D.supply_cap_raise_allowed(bad, 1_000_000_00)
            with self.assertRaises(ValueError):
                D.supply_cap_raise_allowed(50_000_00, bad)
            with self.assertRaises(ValueError):
                D.max_supported_cap_cents(bad)

    def test_spot_and_perp_subfunds_are_separate(self):
        self.assertEqual(D.INSURANCE_BOOKS, ("spot", "perp"))
        self.assertEqual(D.INSURANCE_SHARING,
                         "separate_per_book_per_class")

    def test_perp_gap_never_draws_spot_subfund(self):
        # Hand-computed, mirroring the perp_run fault injection:
        # class A perp sub-fund US$ 20,000.00 (5% of 4 x US$ 100,000
        # open notional), spot class A sub-fund US$ 50,000.00 (5% of
        # US$ 1,000,000 supply). A US$ 60,000.00 perp shortfall pays
        # the perp sub-fund out exactly and haircuts US$ 40,000.00
        # inside the perp book; the spot sub-fund is untouched.
        subfunds = {("spot", "A"): 50_000_00, ("perp", "A"): 20_000_00,
                    ("spot", "B"): 10_000_00, ("perp", "B"): 10_000_00}
        paid, residual, after = D.insurance_draw_from_subfunds(
            subfunds, "perp", "A", 60_000_00)
        self.assertEqual((paid, residual), (20_000_00, 40_000_00))
        self.assertEqual(after[("perp", "A")], 0)
        self.assertEqual(after[("spot", "A")], 50_000_00)
        self.assertEqual(after[("spot", "B")], 10_000_00)
        self.assertEqual(after[("perp", "B")], 10_000_00)
        self.assertEqual(subfunds[("perp", "A")], 20_000_00)  # no mutation

    def test_book_draw_boundaries_and_spot_direction(self):
        subfunds = {("spot", "C"): 5_000_00, ("perp", "C"): 5_000_00}
        # Exact cap: shortfall equal to the sub-fund, no haircut.
        self.assertEqual(
            D.insurance_draw_from_subfunds(subfunds, "spot", "C",
                                           5_000_00)[:2],
            (5_000_00, 0))
        # One cent over: one cent of haircut, perp sub-fund intact.
        paid, residual, after = D.insurance_draw_from_subfunds(
            subfunds, "spot", "C", 5_000_01)
        self.assertEqual((paid, residual), (5_000_00, 1))
        self.assertEqual(after[("perp", "C")], 5_000_00)
        # Zero shortfall pays and haircuts nothing.
        self.assertEqual(
            D.insurance_draw_from_subfunds(subfunds, "perp", "C", 0),
            (0, 0, subfunds))

    def test_book_cap_gate_and_invalid_inputs(self):
        # Perp class A open-interest cap US$ 400,000.00 needs its own
        # US$ 20,000.00 sub-fund (5%); one cent short refuses.
        self.assertTrue(D.book_cap_raise_allowed(
            "perp", 20_000_00, 400_000_00))
        self.assertFalse(D.book_cap_raise_allowed(
            "perp", 19_999_99, 400_000_00))
        self.assertTrue(D.book_cap_raise_allowed("spot", 0, 0))
        self.assertFalse(D.book_cap_raise_allowed("spot", 0, 1))
        subfunds = {("spot", "A"): 50_000_00}
        for bad_call in (
                lambda: D.book_cap_raise_allowed("derivatives", 0, 0),
                lambda: D.book_cap_raise_allowed("perp", -1, 0),
                lambda: D.book_cap_raise_allowed("perp", True, 0),
                lambda: D.insurance_draw_from_subfunds(
                    subfunds, "derivatives", "A", 1),
                lambda: D.insurance_draw_from_subfunds(
                    subfunds, "spot", "D", 1),
                lambda: D.insurance_draw_from_subfunds(
                    subfunds, "perp", "A", 1),       # missing sub-fund
                lambda: D.insurance_draw_from_subfunds(
                    subfunds, "spot", "A", -1),
                lambda: D.insurance_draw_from_subfunds(
                    subfunds, "spot", "A", 1.0),
                lambda: D.insurance_draw_from_subfunds(
                    {("spot", "A"): -1}, "spot", "A", 1),
                lambda: D.insurance_draw_from_subfunds(
                    {("spot", "A"): True}, "spot", "A", 1),
                lambda: D.insurance_draw_from_subfunds(
                    {"spot-A": 1}, "spot", "A", 1),
                lambda: D.insurance_draw_from_subfunds(
                    [("spot", "A")], "spot", "A", 1)):
            with self.assertRaises(ValueError):
                bad_call()

    def test_perp_fee_and_refill_turnovers(self):
        # Hand-computed: 0.05% of US$ 10,000.00 is US$ 5.00;
        # 0.05% of US$ 100,000.00 is US$ 50.00, so one full
        # turnover (both sides open+close) credits US$ 200.00,
        # 0.20% of matched open notional. Refilling a fully
        # drawn 5% target (US$ 5,000.00) takes 25 turnovers;
        # half that deficit takes 13 (12.5 rounded up).
        self.assertEqual(D.PERP_FEE_BPS, 5)
        self.assertEqual(D.perp_fee_cents(10_000_00), 5_00)
        self.assertEqual(D.perp_fee_cents(100_000_00), 50_00)
        self.assertEqual(D.perp_fee_cents(0), 0)
        self.assertEqual(D.perp_fee_cents(1), 1)  # ceil to a cent
        self.assertEqual(
            D.perp_turnovers_to_refill(5_000_00, 100_000_00), 25)
        self.assertEqual(
            D.perp_turnovers_to_refill(2_500_00, 100_000_00), 13)
        self.assertEqual(D.perp_turnovers_to_refill(0, 100_000_00), 0)
        with self.assertRaises(ValueError):
            D.perp_fee_cents(-1)
        with self.assertRaises(ValueError):
            D.perp_turnovers_to_refill(100, 0)

    def test_pause_never_halts_exits(self):
        out = D.pause_decision("ec_break_demonstrated", 7)
        self.assertTrue(out["paused"])
        self.assertEqual(out["hours"], 72)
        for action in ("redeem", "burn", "forced_exit"):
            self.assertIn(action, out["never_halts"])
            self.assertNotIn(action, out["halts"])
        self.assertFalse(D.pause_decision("ec_break_demonstrated", 6)["paused"])
        # Unknown trigger is refused outright, never a silent
        # "not paused" -- and operator validation is not
        # skipped on the way there.
        with self.assertRaises(ValueError):
            D.pause_decision("rumour", 11)
        with self.assertRaises(ValueError):
            D.pause_decision("bogus", 999)

    def test_strict_integer_types_no_bool_float_coercion(self):
        # Operators: int 0..11 only (7.5 must not pause).
        for bad in (7.5, 7.0, True, "7", None, -1, 12):
            with self.assertRaises(ValueError):
                D.pause_decision("ec_break_demonstrated", bad)
        # Cents: int only, no bool/float, in margin/liquidation.
        for bad in (100.5, 100.0, True, "100", None, -1):
            with self.assertRaises(ValueError):
                D.perp_margin_cents(bad, "A", 1)
            with self.assertRaises(ValueError):
                D.perp_liquidation_level_cents(bad, "A", 1)
        # Leverage: int only, no bool/float.
        for bad in (True, 1.0, 1.5, "1", None, 0):
            with self.assertRaises(ValueError):
                D.perp_margin_cents(100_00, "A", bad)
        # Other cents helpers refuse bool/float too.
        for call in (
                lambda: D.insurance_target_cents(100.0),
                lambda: D.insurance_target_cents(True),
                lambda: D.insurance_overflow_cents(100.0, 1_000),
                lambda: D.insurance_overflow_cents(100, True),
                lambda: D.insurance_draw(100, 50.5),
                lambda: D.operator_bond_cents(100.0),
                lambda: D.operator_pay(100.0, {"op": 1}),
                lambda: D.operator_pay(100, {"op": 1.5}),
                lambda: D.operator_month_status(1.5, 100),
                lambda: D.listing_bond_sats("A", 50_000_00.0),
                lambda: D.listing_bond_sats("A", True)):
            with self.assertRaises(ValueError):
                call()

    def test_emergency_closure_needs_nine_and_evidence(self):
        evidence = "c" * 64
        out = D.closure_decision("oracle_dead", 9, evidence)
        self.assertTrue(out["declared"])
        self.assertEqual(out["threshold"], 9)
        for action in ("redeem", "perp_close", "liquidation",
                       "forced_exit"):
            self.assertIn(action, out["never_halts"])
            self.assertNotIn(action, out["halts"])
        # 7-of-11 pauses for 72h; it cannot kill a class.
        self.assertFalse(
            D.closure_decision("oracle_dead", 7, evidence)["declared"])
        self.assertFalse(
            D.closure_decision("oracle_dead", 8, evidence)["declared"])
        self.assertFalse(
            D.closure_decision("rumour", 11, evidence)["declared"])
        for bad in ("", "xyz", "C" * 64):
            with self.assertRaises(ValueError):
                D.closure_decision("oracle_dead", 9, bad)
        with self.assertRaises(ValueError):
            D.closure_decision("oracle_dead", True, evidence)
        with self.assertRaises(ValueError):
            D.closure_decision("oracle_dead", 12, evidence)

    def test_asset_halt_seven_of_eleven_capped_extensions(self):
        # Hand literals: declared at hour 100 -> until 172; two
        # renewed-evidence extensions -> 244, then 316 (216 hours
        # total); a third is refused however fresh the evidence.
        rec, out = D.asset_halt_transition(
            None, "oracle_dead", 7, "a" * 64, 100)
        self.assertTrue(out["declared"])
        self.assertEqual(out["until_hour"], 172)
        for action in ("redeem", "perp_close", "liquidation"):
            self.assertIn(action, out["never_halts"])
            self.assertNotIn(action, out["halts"])
        # Same evidence cannot extend; 6-of-11 cannot declare.
        rec2, out = D.asset_halt_transition(
            rec, "oracle_dead", 11, "a" * 64, 150)
        self.assertFalse(out["declared"])
        self.assertIs(rec2, rec)
        self.assertFalse(D.asset_halt_transition(
            None, "oracle_dead", 6, "a" * 64, 0)[1]["declared"])
        self.assertFalse(D.asset_halt_transition(
            None, "rumour", 11, "a" * 64, 0)[1]["declared"])
        rec, out = D.asset_halt_transition(
            rec, "oracle_dead", 7, "b" * 64, 150)
        self.assertEqual((out["until_hour"], out["extensions"]),
                         (244, 1))
        rec, out = D.asset_halt_transition(
            rec, "oracle_dead", 7, "c" * 64, 200)
        self.assertEqual((out["until_hour"], out["extensions"]),
                         (316, 2))
        rec2, out = D.asset_halt_transition(
            rec, "oracle_dead", 11, "d" * 64, 250)
        self.assertFalse(out["declared"])
        self.assertIs(rec2, rec)
        # Cooldown: re-halt at 350 (inside 316+72) still counts
        # against the cap; at 388 a fresh episode may start.
        self.assertFalse(D.asset_halt_transition(
            rec, "oracle_dead", 11, "d" * 64, 350)[1]["declared"])
        rec, out = D.asset_halt_transition(
            rec, "oracle_dead", 7, "d" * 64, 388)
        self.assertEqual((out["until_hour"], out["extensions"]),
                         (460, 0))
        # Lift needs the same 7; immediate re-halt is an
        # extension of the lifted episode, not a fresh 216h.
        rec2, out = D.asset_halt_lift(rec, 6, "e" * 64, 400)
        self.assertFalse(out["lifted"])
        self.assertIs(rec2, rec)
        rec, out = D.asset_halt_lift(rec, 7, "e" * 64, 400)
        self.assertTrue(out["lifted"])
        rec, out = D.asset_halt_transition(
            rec, "oracle_dead", 7, "f" * 64, 410)
        self.assertEqual((out["until_hour"], out["extensions"]),
                         (482, 1))
        with self.assertRaises(ValueError):
            D.asset_halt_transition(None, "oracle_dead", 7, "x", 0)
        with self.assertRaises(ValueError):
            D.asset_halt_transition(None, "oracle_dead", 7,
                                    "a" * 64, -1)

    def test_oracle_staleness_ninety_days(self):
        # Hand literals: last print hour 100 -> stale at 2,260
        # (100 + 90 x 24); hour 2,259 is one hour short.
        out = D.oracle_staleness_decision(100, 2_259)
        self.assertFalse(out["declared"])
        self.assertEqual(out["stale_since_hour"], 2_260)
        out = D.oracle_staleness_decision(100, 2_260)
        self.assertTrue(out["declared"])
        for action in ("redeem", "perp_close", "liquidation"):
            self.assertIn(action, out["never_halts"])
            self.assertNotIn(action, out["halts"])
        # No recorded print proves nothing, however late.
        self.assertFalse(
            D.oracle_staleness_decision(None, 10**9)["declared"])
        with self.assertRaises(ValueError):
            D.oracle_staleness_decision(100, -1)
        with self.assertRaises(ValueError):
            D.oracle_staleness_decision(True, 2_260)

    def test_listing_bond_tiers_and_slash(self):
        # At BTC US$ 50,000 the Class A bond is exactly 0.01 BTC.
        self.assertEqual(D.listing_bond_sats("A", 50_000_00), 1_000_000)
        self.assertEqual(D.listing_bond_sats("C", 50_000_00), 5_000_000)
        self.assertEqual(D.listing_slash_cents("B", "fraud"), 1_000_00)
        self.assertEqual(D.listing_slash_cents("B", "spam_or_incomplete"),
                         250_00)
        self.assertEqual(D.listing_slash_cents("B", "good_faith_no_list"), 0)
        self.assertEqual(D.challenge_bond_cents("A"), 50_00)


class BreakerHaltLifting(unittest.TestCase):
    """ORACLE_SPEC section 5 halt-lifting judges, hand literals:
    clean is spread strictly under 100 bps with corroboration;
    two consecutive clean rounds lift; a 7-of-11 vote lifts
    only after strictly more than 60 minutes."""

    def test_clean_round_boundary(self):
        self.assertTrue(D.breaker_round_clean(99, True))
        self.assertTrue(D.breaker_round_clean(0, True))
        # Exactly 100 does not trip the breaker but is not
        # clean ("back under 1%"); 101 trips and is not clean.
        self.assertFalse(D.breaker_round_clean(100, True))
        self.assertFalse(D.breaker_round_clean(101, True))
        # No second source, no clean round, however tight.
        self.assertFalse(D.breaker_round_clean(99, False))
        self.assertFalse(D.breaker_round_clean(0, False))
        for bad in (-1, True, 1.5, "wide", None):
            with self.assertRaises(ValueError):
                D.breaker_round_clean(bad, True)
        for bad in (1, "yes", None):
            with self.assertRaises(ValueError):
                D.breaker_round_clean(99, bad)

    def test_two_consecutive_clean_rounds_lift_dirty_resets(self):
        record, out = D.breaker_halt_trip(
            None, "oracle_disagreement", 1_000)
        self.assertTrue(out["halted"])
        self.assertFalse(out["already_halted"])
        record, out = D.breaker_halt_round(record, 99, True)
        self.assertEqual(out["clean_rounds"], 1)
        self.assertFalse(out["lifted"])
        # A dirty round resets the count to zero.
        record, out = D.breaker_halt_round(record, 101, True)
        self.assertEqual(out["clean_rounds"], 0)
        record, out = D.breaker_halt_round(record, 99, True)
        self.assertFalse(out["lifted"])
        # Exactly 100 bps is not clean and resets again.
        record, out = D.breaker_halt_round(record, 100, True)
        self.assertEqual(out["clean_rounds"], 0)
        record, out = D.breaker_halt_round(record, 50, True)
        self.assertFalse(out["lifted"])
        record, out = D.breaker_halt_round(record, 50, True)
        self.assertTrue(out["lifted"])
        self.assertFalse(out["halted"])
        self.assertIsNone(record)
        # Rounds with no halt are a no-op, not an error.
        record, out = D.breaker_halt_round(None, 50, True)
        self.assertIsNone(record)
        self.assertFalse(out["lifted"])

    def test_vote_lift_needs_seven_and_more_than_an_hour(self):
        record, _ = D.breaker_halt_trip(None, "price_move", 1_000)
        # 6 of 11 never lifts, however old the halt.
        kept, out = D.breaker_halt_vote_lift(record, 6, 10_000)
        self.assertFalse(out["lifted"])
        self.assertIs(kept, record)
        # Exactly 60 minutes is not "more than 1 hour".
        kept, out = D.breaker_halt_vote_lift(record, 7, 1_060)
        self.assertFalse(out["lifted"])
        self.assertIs(kept, record)
        # 61 minutes with 7 of 11 lifts.
        gone, out = D.breaker_halt_vote_lift(record, 7, 1_061)
        self.assertTrue(out["lifted"])
        self.assertIsNone(gone)
        # No halt, no lift; malformed votes raise.
        gone, out = D.breaker_halt_vote_lift(None, 11, 10_000)
        self.assertFalse(out["lifted"])
        for bad in (-1, 12, True, 1.5):
            with self.assertRaises(ValueError):
                D.breaker_halt_vote_lift(record, bad, 2_000)
        with self.assertRaises(ValueError):
            D.breaker_halt_vote_lift(record, 7, -1)

    def test_unknown_age_and_retrip_keep_original_clock(self):
        # Latched without a clock: vote fails closed, clean
        # rounds still lift.
        record, _ = D.breaker_halt_trip(None, "settlement_fix",
                                        None)
        kept, out = D.breaker_halt_vote_lift(record, 11, 10**9)
        self.assertFalse(out["lifted"])
        self.assertIs(kept, record)
        record, _ = D.breaker_halt_round(record, 99, True)
        record, out = D.breaker_halt_round(record, 99, True)
        self.assertTrue(out["lifted"])
        # A re-trip resets clean rounds but keeps the first
        # trigger and start minute, so trips cannot postpone
        # the vote clock.
        record, _ = D.breaker_halt_trip(None, "price_move", 1_000)
        record, _ = D.breaker_halt_round(record, 99, True)
        record, out = D.breaker_halt_trip(
            record, "oracle_disagreement", 1_050)
        self.assertTrue(out["already_halted"])
        self.assertEqual(record["trigger"], "price_move")
        self.assertEqual(record["since_minute"], 1_000)
        self.assertEqual(record["clean_rounds"], 0)
        gone, out = D.breaker_halt_vote_lift(record, 7, 1_061)
        self.assertTrue(out["lifted"])
        with self.assertRaises(ValueError):
            D.breaker_halt_trip(None, "bad_trigger", 0)
        with self.assertRaises(ValueError):
            D.breaker_halt_trip(None, "price_move", -1)


class Maintenance20261218(unittest.TestCase):
    def test_operator_month_exact_ratio_not_floored_bps(self):
        # 43,200 minutely rounds: 4,320 missed is exactly 10%
        # (paid), 4,321 is 10.0023% -- floored bps read it as
        # 1,000 and paid anyway. Same at 25%: 10,800 forfeits,
        # 10,801 (25.0023%) removes by reshare.
        self.assertEqual(D.operator_month_status(4_320, 43_200),
                         "paid")
        self.assertEqual(D.operator_month_status(4_321, 43_200),
                         "forfeit_month_pay")
        self.assertEqual(D.operator_month_status(10_800, 43_200),
                         "forfeit_month_pay")
        self.assertEqual(D.operator_month_status(10_801, 43_200),
                         "remove_by_reshare")

    def test_clockless_halt_adopts_first_clocked_retrip(self):
        # Latched with no clock, re-tripped at minute 1,000: the
        # halt provably existed then, so the vote opens strictly
        # after 1,060 -- before the fix a vote at 100,000 still
        # refused ("halt start minute unknown").
        record, _ = D.breaker_halt_trip(None, "price_move", None)
        record, out = D.breaker_halt_trip(
            record, "oracle_disagreement", 1_000)
        self.assertEqual(record["since_minute"], 1_000)
        self.assertEqual(out["since_minute"], 1_000)
        self.assertEqual(record["trigger"], "price_move")
        self.assertFalse(
            D.breaker_halt_vote_lift(record, 7, 1_060)[1]["lifted"])
        self.assertTrue(
            D.breaker_halt_vote_lift(record, 7, 1_061)[1]["lifted"])
        # A clockless re-trip adopts nothing; a later clocked
        # re-trip never postpones an adopted start.
        record, _ = D.breaker_halt_trip(None, "price_move", None)
        record, _ = D.breaker_halt_trip(record, "price_move", None)
        self.assertIsNone(record["since_minute"])
        record, _ = D.breaker_halt_trip(record, "price_move", 500)
        record, _ = D.breaker_halt_trip(record, "price_move", 900)
        self.assertEqual(record["since_minute"], 500)

    def test_asset_halt_evidence_new_to_episode_not_just_last(self):
        # A -> B -> A reached the full 216 hours on two pieces of
        # evidence; a lift overwriting the stored hash also let
        # the original A re-halt at once.
        a, b, c, e = "a" * 64, "b" * 64, "c" * 64, "e" * 64
        rec, _ = D.asset_halt_transition(None, "oracle_dead", 7, a, 100)
        rec, _ = D.asset_halt_transition(rec, "oracle_dead", 7, b, 150)
        kept, out = D.asset_halt_transition(
            rec, "oracle_dead", 7, a, 200)
        self.assertFalse(out["declared"])
        self.assertIs(kept, rec)
        rec, out = D.asset_halt_transition(
            rec, "oracle_dead", 7, c, 200)
        self.assertEqual((out["until_hour"], out["extensions"]),
                         (316, 2))
        rec, _ = D.asset_halt_transition(None, "oracle_dead", 7, a, 100)
        rec, _ = D.asset_halt_lift(rec, 7, e, 120)
        for reused in (a, e):
            self.assertFalse(D.asset_halt_transition(
                rec, "oracle_dead", 7, reused, 130)[1]["declared"])
        # A fresh episode after the cooldown resets the history.
        rec, out = D.asset_halt_transition(
            rec, "oracle_dead", 7, a, 120 + 72)
        self.assertTrue(out["declared"])
        self.assertEqual(out["extensions"], 0)


if __name__ == "__main__":
    unittest.main()
