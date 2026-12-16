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

    def test_pause_never_halts_exits(self):
        out = D.pause_decision("ec_break_demonstrated", 7)
        self.assertTrue(out["paused"])
        self.assertEqual(out["hours"], 72)
        for action in ("redeem", "burn", "forced_exit"):
            self.assertIn(action, out["never_halts"])
            self.assertNotIn(action, out["halts"])
        self.assertFalse(D.pause_decision("ec_break_demonstrated", 6)["paused"])
        self.assertFalse(D.pause_decision("rumour", 11)["paused"])

    def test_listing_bond_tiers_and_slash(self):
        # At BTC US$ 50,000 the Class A bond is exactly 0.01 BTC.
        self.assertEqual(D.listing_bond_sats("A", 50_000_00), 1_000_000)
        self.assertEqual(D.listing_bond_sats("C", 50_000_00), 5_000_000)
        self.assertEqual(D.listing_slash_cents("B", "fraud"), 1_000_00)
        self.assertEqual(D.listing_slash_cents("B", "spam_or_incomplete"),
                         250_00)
        self.assertEqual(D.listing_slash_cents("B", "good_faith_no_list"), 0)
        self.assertEqual(D.challenge_bond_cents("A"), 50_00)


if __name__ == "__main__":
    unittest.main()
