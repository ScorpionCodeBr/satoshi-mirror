#!/usr/bin/env python3
"""Emulated Mirror Chain mint/redeem + auto-liquidation tests.

Prices are illustrative inputs (BTC US$ 47,500, SPY US$ 680 --
WHITEPAPER.md section 3.5 levels), not live quotes.
"""

import unittest
from fractions import Fraction

from prototype import decisions as D
from prototype.mirror_chain import MirrorChain, MirrorChainError

BTC = 4_750_000      # US$ 47,500 in cents
SPY = 68_000         # US$ 680 in cents
VALUE = 1_000_000    # US$ 10,000 notional in cents

def lift_breaker(book, symbol="mSPY"):
    """Two consecutive clean rounds lift a latched halt."""
    book.report_oracle_round(symbol, 99, True)
    book.report_oracle_round(symbol, 99, True)


def lift_btc_breaker(book):
    """Two consecutive clean BTC rounds lift the systemic halt."""
    book.report_btc_oracle_round(99, True)
    book.report_btc_oracle_round(99, True)



class MintRedeem(unittest.TestCase):
    def setUp(self):
        self.chain = MirrorChain()

    def test_mint_locks_target_cr_and_splits_fee(self):
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        pos = self.chain.positions[pid]
        self.assertEqual(self.chain.ratio_bps(pos, BTC, SPY), 18_000)
        fee_qbtc = Fraction(VALUE) * 10 / 10_000 / BTC
        self.assertEqual(self.chain.insurance["A"], fee_qbtc / 2)
        self.assertEqual(self.chain.treasury, fee_qbtc / 2)
        self.assertEqual(self.chain.insurance["B"], 0)
        self.chain.conservation_check()

    def test_partial_redeem_raises_ratio_and_books_fee(self):
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        # BTC -10%: ratio 162%, still above the 150% line.
        btc = BTC * 9 // 10
        pos = self.chain.positions[pid]
        before = self.chain.ratio_bps(pos, btc, SPY)
        paid = self.chain.redeem(pid, VALUE // 4, btc, SPY)
        self.assertGreater(self.chain.ratio_bps(pos, btc, SPY), before)
        fee = Fraction(VALUE // 4) * 10 / 10_000 / btc
        self.assertEqual(paid, Fraction(VALUE // 4) / btc - fee)
        self.chain.conservation_check()

    def test_full_redeem_releases_all_collateral_minus_fee(self):
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        pos = self.chain.positions[pid]
        collateral = pos.collateral
        paid = self.chain.redeem(pid, VALUE, BTC, SPY)
        fee = Fraction(VALUE) * 10 / 10_000 / BTC
        self.assertEqual(paid, collateral - fee)
        self.assertTrue(pos.closed)
        self.chain.conservation_check()

    def test_redeem_above_debt_refused(self):
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        with self.assertRaises(MirrorChainError):
            self.chain.redeem(pid, VALUE + 1, BTC, SPY)

    def test_pause_halts_mint_never_redeem_topup_liquidation(self):
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        decision = self.chain.set_pause("unexplained_vault_spend", 7)
        self.assertTrue(decision["paused"])
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY)
        self.chain.top_up(pid, Fraction(1, 100))
        self.chain.redeem(pid, VALUE // 10, BTC, SPY)
        # BTC -50% puts the position through the line; liquidation
        # still runs while paused.
        results = self.chain.liquidate_all({"mSPY": (BTC // 2, SPY)})
        self.assertEqual(len(results), 1)
        self.chain.conservation_check()

    def test_pause_below_threshold_does_not_halt(self):
        decision = self.chain.set_pause("ec_break_demonstrated", 6)
        self.assertFalse(decision["paused"])
        self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)


class WhitespaceIdentities(unittest.TestCase):
    """Amendment 14: "mSPY " minted in class C while "mSPY"
    stood pinned to class A -- the same padded-identity flaw
    the perp book had. Names must be non-blank with no
    surrounding whitespace."""

    def test_padded_symbol_cannot_escape_the_pin(self):
        chain = MirrorChain()
        chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        for padded in ("mSPY ", " mSPY", "mSPY\n", "mSPY\t"):
            with self.assertRaises(MirrorChainError):
                chain.mint("alice", padded, "C", VALUE, BTC, SPY)
        self.assertEqual(len(chain.positions), 1)
        chain.conservation_check()

    def test_padded_and_blank_owners_refused(self):
        chain = MirrorChain()
        for bad in ("alice ", " alice", " ", ""):
            with self.assertRaises(MirrorChainError):
                chain.mint(bad, "mSPY", "A", VALUE, BTC, SPY)
        self.assertEqual(chain.positions, {})
        chain.conservation_check()


class Liquidation(unittest.TestCase):
    def setUp(self):
        self.chain = MirrorChain()
        self.pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        self.pos = self.chain.positions[self.pid]

    def test_above_line_refused(self):
        with self.assertRaises(MirrorChainError):
            self.chain.liquidate(self.pid, BTC, SPY)

    def test_line_is_inclusive(self):
        # Class A: 180% -> 150% is asset x 180/150 = x 1.2 exactly.
        spy = SPY * 6 // 5
        self.assertEqual(self.chain.ratio_bps(self.pos, BTC, spy), 15_000)
        self.assertTrue(self.chain.liquidatable(self.pos, BTC, spy))

    def test_partial_liquidation_restores_target_with_bonus(self):
        # BTC -25%, asset flat: ratio 135% (WHITEPAPER.md 3.4).
        btc = BTC * 3 // 4
        result = self.chain.liquidate(self.pid, btc, SPY)
        self.assertFalse(result["full"])
        self.assertEqual(result["draw_cents"], 0)
        self.assertEqual(result["keeper_cents"],
                         result["liquidated_cents"] * Fraction(101, 100))
        self.assertEqual(self.chain.ratio_bps(self.pos, btc, SPY), 18_000)
        self.assertFalse(self.pos.closed)
        self.chain.conservation_check()

    def test_top_up_before_line_avoids_liquidation(self):
        btc = BTC * 3 // 4
        # Restore to target: collateral must be 180% of debt again.
        need_cents = (Fraction(VALUE) * 18_000 / 10_000
                      - self.chain.collateral_cents(self.pos, btc))
        self.chain.top_up(self.pid, need_cents / btc)
        self.assertFalse(self.chain.liquidatable(self.pos, btc, SPY))
        self.chain.conservation_check()

    def test_simultaneous_shock_models_insurance_draw(self):
        # WHITEPAPER.md 3.4 killer: BTC -50%, asset +10% -> class A
        # ratio 180% x 0.5 / 1.1 = 81.82%: below 100%, full close,
        # the gap is a draw on the class A sub-fund only.
        # Seed the sub-fund to its 5% target first via fee income
        # from a second, larger mint that stays healthy.
        big = self.chain.mint("bob", "mAAPL", "A", VALUE * 40, BTC, SPY)
        btc, spy = BTC // 2, SPY * 11 // 10
        fund_before = self.chain.insurance["A"] * btc
        result = self.chain.liquidate(self.pid, btc, spy)
        debt = Fraction(VALUE) * 11 / 10
        coll = Fraction(VALUE) * 18_000 / 10_000 / 2
        shortfall = debt - coll
        self.assertTrue(result["full"])
        self.assertTrue(self.pos.closed)
        self.assertEqual(result["draw_cents"], min(fund_before, shortfall))
        self.assertEqual(result["haircut_cents"],
                         shortfall - result["draw_cents"])
        self.assertEqual(self.chain.insurance["B"], 0)
        self.assertEqual(self.chain.insurance["C"], 0)
        self.assertFalse(self.chain.positions[big].closed)
        self.chain.conservation_check()

    def test_exhausted_subfund_leaves_class_haircut(self):
        # Only this position's own mint fee is in the fund: far
        # below the shock shortfall, so most of it is haircut.
        btc, spy = BTC // 2, SPY * 11 // 10
        result = self.chain.liquidate(self.pid, btc, spy)
        self.assertGreater(result["draw_cents"], 0)
        self.assertGreater(result["haircut_cents"], result["draw_cents"])
        self.assertEqual(self.chain.insurance["A"], 0)
        self.chain.conservation_check()

    def test_liquidate_all_skips_healthy_and_unpriced(self):
        other = self.chain.mint("bob", "mXAU", "A", VALUE, BTC, SPY)
        results = self.chain.liquidate_all({"mSPY": (BTC * 3 // 4, SPY)})
        self.assertEqual([r["pid"] for r in results], [self.pid])
        self.assertFalse(self.chain.positions[other].closed)
        self.chain.conservation_check()

    def test_insurance_target_check(self):
        # One mint's fee share (0.05% of supply) is far below the
        # 5% target: the seeding gate correctly reports unmet.
        self.assertFalse(self.chain.insurance_target_met(
            "A", BTC, {"mSPY": SPY}))
        self.chain.insurance["A"] += Fraction(VALUE) * 5 / 100 / BTC
        self.chain._in += Fraction(VALUE) * 5 / 100 / BTC
        self.assertTrue(self.chain.insurance_target_met(
            "A", BTC, {"mSPY": SPY}))
        self.chain.conservation_check()


class ShortInverseMint(unittest.TestCase):
    """Section 7.3: the sign-flipped twin of section 3.1."""

    def setUp(self):
        self.chain = MirrorChain()
        self.pid = self.chain.mint_short(
            "alice", "mSPY", "A", VALUE, BTC, SPY)
        self.pos = self.chain.positions[self.pid]

    def test_mint_short_same_tiers_fee_and_entry_debt(self):
        self.assertEqual(self.pos.side, "short")
        self.assertEqual(self.chain.ratio_bps(self.pos, BTC, SPY), 18_000)
        self.assertEqual(self.chain.debt_cents(self.pos, SPY), VALUE)
        fee_qbtc = Fraction(VALUE) * 10 / 10_000 / BTC
        self.assertEqual(self.chain.insurance["A"], fee_qbtc / 2)
        self.assertEqual(self.chain.treasury, fee_qbtc / 2)
        self.chain.conservation_check()

    def test_ratio_falls_when_asset_falls_not_when_it_rises(self):
        # Asset -20%: inverse claim is worth 120% of entry, ratio
        # 180/1.2 = 150% exactly -- the class A line, inclusive.
        down = SPY * 4 // 5
        self.assertEqual(self.chain.debt_cents(self.pos, down),
                         Fraction(VALUE) * 6 / 5)
        self.assertEqual(self.chain.ratio_bps(self.pos, BTC, down),
                         15_000)
        self.assertTrue(self.chain.liquidatable(self.pos, BTC, down))
        # Asset +20%: claim worth 80%, ratio 225%, nowhere near.
        up = SPY * 6 // 5
        self.assertEqual(self.chain.ratio_bps(self.pos, BTC, up), 22_500)
        self.assertFalse(self.chain.liquidatable(self.pos, BTC, up))

    def test_partial_liquidation_restores_target(self):
        # Asset -25%, BTC flat: claim 125% of entry, ratio 144%.
        spy = SPY * 3 // 4
        result = self.chain.liquidate(self.pid, BTC, spy)
        self.assertFalse(result["full"])
        self.assertEqual(result["side"], "short")
        self.assertEqual(result["draw_cents"], 0)
        self.assertEqual(result["keeper_cents"],
                         result["liquidated_cents"] * Fraction(101, 100))
        self.assertEqual(self.chain.ratio_bps(self.pos, BTC, spy), 18_000)
        self.assertFalse(self.pos.closed)
        self.chain.conservation_check()

    def test_simultaneous_shock_models_class_draw(self):
        # Short twin of the 3.4 killer: BTC -50%, asset -10% ->
        # claim 110%, collateral 90% of entry, ratio 81.82%.
        big = self.chain.mint("bob", "mAAPL", "A", VALUE * 40, BTC, SPY)
        btc, spy = BTC // 2, SPY * 9 // 10
        fund_before = self.chain.insurance["A"] * btc
        result = self.chain.liquidate(self.pid, btc, spy)
        shortfall = Fraction(VALUE) * 11 / 10 - Fraction(VALUE) * 9 / 10
        self.assertTrue(result["full"])
        self.assertTrue(self.pos.closed)
        self.assertEqual(result["draw_cents"], min(fund_before, shortfall))
        self.assertEqual(result["haircut_cents"],
                         shortfall - result["draw_cents"])
        self.assertEqual(self.chain.insurance["B"], 0)
        self.assertFalse(self.chain.positions[big].closed)
        self.chain.conservation_check()

    def test_doubling_floors_claim_and_releases_collateral(self):
        spy = SPY * 2
        self.assertEqual(self.chain.debt_cents(self.pos, spy), 0)
        self.assertIsNone(self.chain.ratio_bps(self.pos, BTC, spy))
        # Even with BTC halved there is no debt to liquidate.
        self.assertFalse(
            self.chain.liquidatable(self.pos, BTC // 2, spy))
        with self.assertRaises(MirrorChainError):
            self.chain.redeem(self.pid, 1, BTC, spy)
        collateral = self.pos.collateral
        paid = self.chain.redeem(self.pid, 0, BTC, spy)
        fee = collateral * 10 / 10_000
        self.assertEqual(paid, collateral - fee)
        self.assertTrue(self.pos.closed)
        self.chain.conservation_check()

    def test_partial_redeem_burns_inverse_units_and_raises_ratio(self):
        spy = SPY * 9 // 10          # claim worth 110% of entry
        before = self.chain.ratio_bps(self.pos, BTC, spy)
        units_before = self.pos.debt_units
        paid = self.chain.redeem(self.pid, VALUE // 4, BTC, spy)
        fee = Fraction(VALUE // 4) * 10 / 10_000 / BTC
        self.assertEqual(paid, Fraction(VALUE // 4) / BTC - fee)
        # Units burned price at the inverse unit value 1.1 x entry.
        self.assertEqual(units_before - self.pos.debt_units,
                         Fraction(VALUE // 4) / (SPY * 11 // 10))
        self.assertGreater(self.chain.ratio_bps(self.pos, BTC, spy),
                           before)
        self.chain.conservation_check()

    def test_pause_halts_short_mint_never_redeem(self):
        self.chain.set_pause("unexplained_vault_spend", 7)
        with self.assertRaises(MirrorChainError):
            self.chain.mint_short("bob", "mSPY", "A", VALUE, BTC, SPY)
        self.chain.redeem(self.pid, VALUE // 10, BTC, SPY)
        self.chain.conservation_check()

    def test_class_supply_counts_short_claim_at_current_value(self):
        spy = SPY * 4 // 5           # claim worth 120% of entry
        self.assertEqual(
            self.chain.class_supply_cents("A", {"mSPY": spy}),
            Fraction(VALUE) * 6 / 5)


class ClassTiers(unittest.TestCase):
    def test_each_class_mints_at_its_target(self):
        chain = MirrorChain()
        for cls in D.CLASSES:
            # One symbol per class: a symbol's class is fixed by
            # its first accepted mint (class-shopping guard), so
            # the old single-"mX"-in-every-class form is refused.
            pid = chain.mint("alice", f"mX{cls}", cls, VALUE, BTC, SPY)
            self.assertEqual(
                chain.ratio_bps(chain.positions[pid], BTC, SPY),
                D.CR_TARGET_BPS[cls])
        chain.conservation_check()


class DustTailReserve(unittest.TestCase):
    """DECISIONS.md section 5: after 4,320 settlement hours a
    dust tail (aggregate debt <= US$ 1,000) closes retaining
    100% of the dust debt; exits never halt."""

    def setUp(self):
        self.chain = MirrorChain()

    def test_dust_closure_sweeps_only_excess_and_releases(self):
        # US$ 10 dust long; five US$ 10,000 mAAPL cycles plus one
        # live mint leave the sub-fund at 575 cents (overflow
        # sweeps during churn took the rest to the treasury:
        # 10,426 cents). Declaration freezes the sweep, so the
        # big redeem's 500-cent insurance half stays: 1,075.
        dust = self.chain.mint("dust", "mSPY", "A", 1_000, BTC, SPY)
        for _ in range(5):
            pid = self.chain.mint("alice", "mAAPL", "A", VALUE,
                                  BTC, SPY)
            self.chain.redeem(pid, VALUE, BTC, SPY)
        big = self.chain.mint("alice", "mAAPL", "A", VALUE, BTC, SPY)
        self.assertEqual(self.chain.insurance["A"] * BTC, 575)
        self.chain.declare_emergency_closure(
            "A", "oracle_dead", 9, EVIDENCE, hour=100)
        self.chain.redeem(big, VALUE, BTC, SPY, hour=150)
        self.assertEqual(self.chain.insurance["A"] * BTC, 1_075)
        # Too early, and no BTC price: both refused, nothing moves.
        with self.assertRaises(MirrorChainError):
            self.chain.close_class("A", 100 + 4_319,
                                   btc_usd_cents=BTC)
        with self.assertRaises(MirrorChainError):
            self.chain.close_class("A", 100 + 4_320)
        result = self.chain.close_class("A", 100 + 4_320,
                                        btc_usd_cents=BTC)
        self.assertTrue(result["dust_tail"])
        self.assertEqual(result["dust_debt_cents"], 1_000)
        # Reserve is 100% of the US$ 10 dust debt; only the
        # 75-cent excess sweeps.
        self.assertEqual(result["dust_reserve_qbtc"] * BTC, 1_000)
        self.assertEqual(result["fee_swept_qbtc"] * BTC, 75)
        self.assertEqual(self.chain.insurance["A"] * BTC, 1_000)
        # Dust exit never halts, even after formal closure:
        # collateral 1,800 cents less the 1-cent redeem fee.
        paid = self.chain.redeem(dust, 1_000, BTC, SPY, hour=5_000)
        self.assertEqual(paid * BTC, 1_799)
        # Book empty: the unspent reserve (plus the dust redeem
        # fee's insurance half, 0.5 cents) releases.
        release = self.chain.close_class("A", 5_001)
        self.assertTrue(release["already_closed"])
        self.assertEqual(release["fee_swept_qbtc"] * BTC,
                         Fraction(2_001, 2))
        self.assertEqual(self.chain.insurance["A"], 0)
        self.assertEqual(self.chain.treasury * BTC, 12_002)
        # And then closure is idempotent again.
        again = self.chain.close_class("A", 5_002)
        self.assertEqual(again["fee_swept_qbtc"], 0)
        self.chain.conservation_check()

    def test_reserve_capped_by_balance_and_guards(self):
        # Above-cap tail: a live US$ 10,000 position never
        # dust-closes, however long settlement runs.
        self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        self.chain.declare_emergency_closure(
            "A", "listing_fraud", 9, EVIDENCE, hour=0)
        with self.assertRaises(MirrorChainError):
            self.chain.close_class("A", 4_320, btc_usd_cents=BTC)
        self.chain.conservation_check()

    def test_unrecorded_declaration_hour_proves_nothing(self):
        chain = MirrorChain()
        chain.mint("dust", "mSPY", "A", 1_000, BTC, SPY)
        chain.declare_emergency_closure(
            "A", "oracle_dead", 9, EVIDENCE)  # no hour recorded
        with self.assertRaises(MirrorChainError):
            chain.close_class("A", 99_999, btc_usd_cents=BTC)
        # Re-declaring with an hour starts the provable wait.
        chain.declare_emergency_closure(
            "A", "oracle_dead", 9, EVIDENCE, hour=1_000)
        with self.assertRaises(MirrorChainError):
            chain.close_class("A", 1_000 + 4_319,
                              btc_usd_cents=BTC)
        result = chain.close_class("A", 1_000 + 4_320,
                                   btc_usd_cents=BTC)
        self.assertTrue(result["dust_tail"])
        # Sub-fund held only the dust mint's fee half (0.5
        # cents), so the US$ 10 reserve is capped by it and
        # nothing sweeps ahead of the dust claim.
        self.assertEqual(result["dust_reserve_qbtc"] * BTC,
                         Fraction(1, 2))
        self.assertEqual(result["fee_swept_qbtc"], 0)
        chain.conservation_check()


class OracleStalenessFallback(unittest.TestCase):
    """90-day dead oracle: permissionless, symbol-scoped, reversible."""

    def test_staleness_halts_mint_exits_open_fresh_print_lifts(self):
        chain = MirrorChain()
        pid = chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY,
                         hour=0)
        # No recorded print: nothing declares, however late.
        self.assertFalse(chain.declare_oracle_staleness_settlement(
            "A", "mSPY", hour=10**6)["declared"])
        chain.record_oracle_print("A", "mSPY", hour=100)
        # Caller-supplied mint prices do not reset the clock.
        chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY, hour=2_000)
        self.assertFalse(chain.declare_oracle_staleness_settlement(
            "A", "mSPY", hour=2_259)["declared"])
        out = chain.declare_oracle_staleness_settlement(
            "A", "mSPY", hour=2_260)
        self.assertTrue(out["declared"])
        self.assertEqual(out["last_print_hour"], 100)
        with self.assertRaises(MirrorChainError):
            chain.mint("carol", "mSPY", "A", VALUE, BTC, SPY,
                       hour=2_261)
        with self.assertRaises(MirrorChainError):
            chain.mint_short("carol", "mSPY", "A", VALUE, BTC, SPY,
                             hour=2_261)
        # Tier-mate mints; exits never halt.
        chain.mint("carol", "mAAPL", "A", VALUE, BTC, SPY,
                   hour=2_261)
        chain.top_up(pid, Fraction(1, 100))
        self.assertGreater(
            chain.redeem(pid, VALUE, BTC, SPY, hour=2_262), 0)
        # Backdated print records nothing; fresh print lifts.
        with self.assertRaises(MirrorChainError):
            chain.record_oracle_print("A", "mSPY", hour=100)
        out = chain.record_oracle_print("A", "mSPY", hour=2_263)
        self.assertTrue(out["staleness_settlement_lifted"])
        chain.mint("dave", "mSPY", "A", VALUE, BTC, SPY, hour=2_264)
        chain.conservation_check()

    def test_fresh_print_never_lifts_emergency_closure(self):
        chain = MirrorChain()
        chain.record_oracle_print("A", "mSPY", hour=0)
        chain.declare_emergency_closure(
            "A", "oracle_dead", 9, "a" * 64, symbol="mSPY", hour=10)
        chain.record_oracle_print("A", "mSPY", hour=20)
        with self.assertRaises(MirrorChainError):
            chain.mint("a", "mSPY", "A", VALUE, BTC, SPY, hour=21)
        chain.conservation_check()


if __name__ == "__main__":
    unittest.main()


class InsuranceOverflowSweep(unittest.TestCase):
    """DECISIONS.md section 5: excess above 7.5% of class supply
    sweeps to the treasury on each fee credit.

    Hand literals: VALUE = 1,000,000 cents supply, so the ceiling
    is 75,000 cents. Each mint and each full redeem credits
    1,000,000 x 0.10% x 50% = 500 cents to the sub-fund.
    """

    def setUp(self):
        self.chain = MirrorChain()

    def _cycle(self):
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        self.chain.redeem(pid, VALUE, BTC, SPY)

    def test_churn_above_ceiling_sweeps_excess_on_mint(self):
        for _ in range(76):
            self._cycle()
        # Credits total 76 x 1,000 = 76,000 cents, but the 76th
        # mint already stood at 75,500 against the 75,000 ceiling
        # and swept 500; its full redeem (zero supply) swept
        # nothing and added 500 back: 75,500 standing.
        self.assertEqual(self.chain.insurance["A"] * BTC, 75_500)
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        # +500 mint credit = 76,000 against a 75,000 ceiling:
        # exactly 1,000 cents sweep, sub-fund left at the ceiling.
        self.assertEqual(self.chain.insurance["A"] * BTC, 75_000)
        sweeps = [e for e in self.chain.events
                  if e["kind"] == "insurance_overflow_sweep"]
        self.assertEqual([e["swept_qbtc"] * BTC for e in sweeps],
                         [500, 1_000])
        self.assertEqual(self.chain.insurance["B"], 0)
        self.chain.conservation_check()
        self.chain.redeem(pid, VALUE, BTC, SPY)
        self.chain.conservation_check()

    def test_below_ceiling_nothing_sweeps(self):
        self._cycle()
        self.assertEqual(self.chain.insurance["A"] * BTC, 1_000)
        self.assertFalse([e for e in self.chain.events
                          if e["kind"] == "insurance_overflow_sweep"])
        self.chain.conservation_check()


class SpotWindDownClosure(unittest.TestCase):
    """DECISIONS.md section 5: after 4,320 dormant hours the spot
    sub-fund (fee income only, no seeded principal) sweeps to the
    treasury; formal closure is terminal.

    Hand literals: one mint+full-redeem cycle of VALUE credits
    500 + 500 = 1,000 cents to the class A sub-fund and 1,000
    cents to the treasury (each fee 1,000 cents, split 50/50).
    """

    def setUp(self):
        self.chain = MirrorChain()

    def _cycle(self, empty_hour):
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY,
                              hour=max(0, empty_hour - 1))
        self.chain.redeem(pid, VALUE, BTC, SPY, hour=empty_hour)

    def test_wind_down_after_provable_dormancy_sweeps_fee_layer(self):
        self._cycle(empty_hour=100)
        self.assertEqual(self.chain.insurance["A"] * BTC, 1_000)
        with self.assertRaises(MirrorChainError):
            self.chain.wind_down("A", 100 + 4_319)
        swept = self.chain.wind_down("A", 100 + 4_320)
        self.assertEqual(swept * BTC, 1_000)
        self.assertEqual(self.chain.insurance["A"], 0)
        self.assertEqual(self.chain.treasury * BTC, 2_000)
        # Idempotent, and the class may reopen (clock resets).
        self.assertEqual(self.chain.wind_down("A", 100 + 4_320), 0)
        pid = self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY,
                              hour=100 + 4_321)
        with self.assertRaises(MirrorChainError):
            self.chain.wind_down("A", 100 + 4_321 + 4_320)
        self.chain.redeem(pid, VALUE, BTC, SPY, hour=200 + 4_320)
        self.chain.conservation_check()

    def test_close_class_terminal_and_idempotent(self):
        self._cycle(empty_hour=0)
        result = self.chain.close_class("A", 4_320)
        self.assertFalse(result["already_closed"])
        self.assertEqual(result["fee_swept_qbtc"] * BTC, 1_000)
        self.assertEqual(result["locked_qbtc"], 0)
        self.assertEqual(self.chain.insurance["A"], 0)
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY)
        with self.assertRaises(MirrorChainError):
            self.chain.mint_short("bob", "mSPY", "A", VALUE, BTC, SPY)
        again = self.chain.close_class("A", 9_999)
        self.assertTrue(again["already_closed"])
        self.assertEqual(again["fee_swept_qbtc"], 0)
        # Other classes are untouched and still mint.
        self.chain.mint("bob", "mX", "B", VALUE, BTC, SPY)
        self.chain.conservation_check()

    def test_unprovable_dormancy_refused(self):
        # Never opened.
        with self.assertRaises(MirrorChainError):
            self.chain.wind_down("A", 100_000)
        # Emptied without a recorded hour.
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        self.chain.redeem(pid, VALUE, BTC, SPY)
        with self.assertRaises(MirrorChainError):
            self.chain.wind_down("A", 100_000)
        with self.assertRaises(MirrorChainError):
            self.chain.close_class("A", 100_000)
        # Invalid hours refused without mutating balances.
        for bad in (-1, True, 1.5):
            with self.assertRaises(MirrorChainError):
                self.chain.wind_down("A", bad)
        self.assertEqual(self.chain.insurance["A"] * BTC, 1_000)
        self.chain.conservation_check()


EVIDENCE = "a" * 64


class EmergencyClosure(unittest.TestCase):
    """DECISIONS.md section 5 (tribunal 2026-12-16): 9-of-11 +
    qualifying trigger + evidence hash declares terminal
    settlement; exits never halt; no forced settlement."""

    def setUp(self):
        self.chain = MirrorChain()

    def test_invalid_declaration_mutates_nothing(self):
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        # 8-of-11 is the pause bar's neighbourhood, not closure's.
        out = self.chain.declare_emergency_closure(
            "A", "oracle_dead", 8, EVIDENCE, hour=1)
        self.assertFalse(out["declared"])
        out = self.chain.declare_emergency_closure(
            "A", "rumour", 11, EVIDENCE, hour=1)
        self.assertFalse(out["declared"])
        for bad_hash in ("", "xyz", "A" * 64, "a" * 63):
            with self.assertRaises(MirrorChainError):
                self.chain.declare_emergency_closure(
                    "A", "oracle_dead", 9, bad_hash, hour=1)
        with self.assertRaises(MirrorChainError):
            self.chain.declare_emergency_closure(
                "A", "oracle_dead", True, EVIDENCE, hour=1)
        # Nothing halted: mint and redeem still run.
        self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY)
        self.chain.redeem(pid, VALUE, BTC, SPY, hour=2)
        self.chain.conservation_check()

    def test_symbol_scope_halts_only_that_symbol(self):
        spy = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        self.chain.mint("alice", "mAAPL", "A", VALUE, BTC, SPY)
        out = self.chain.declare_emergency_closure(
            "A", "asset_delisted", 9, EVIDENCE, symbol="mSPY",
            hour=10)
        self.assertTrue(out["declared"])
        self.assertFalse(out["already_declared"])
        again = self.chain.declare_emergency_closure(
            "A", "asset_delisted", 11, EVIDENCE, symbol="mSPY",
            hour=11)
        self.assertTrue(again["already_declared"])
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY)
        with self.assertRaises(MirrorChainError):
            self.chain.mint_short("bob", "mSPY", "A", VALUE, BTC, SPY)
        # Tier-mate mints; the dead symbol's exit never halts.
        self.chain.mint("bob", "mAAPL", "A", VALUE, BTC, SPY)
        self.chain.top_up(spy, Fraction(1, BTC))
        self.chain.redeem(spy, VALUE, BTC, SPY, hour=12)
        self.chain.conservation_check()

    def test_class_wide_freezes_sweep_and_closes_when_empty(self):
        # Churn literals as in InsuranceOverflowSweep: after 76
        # cycles plus one mint the sub-fund stands at the 75,000
        # ceiling and the treasury holds 78,000 cents.
        for _ in range(76):
            pid = self.chain.mint("alice", "mSPY", "A", VALUE,
                                  BTC, SPY)
            self.chain.redeem(pid, VALUE, BTC, SPY)
        pid = self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        self.assertEqual(self.chain.insurance["A"] * BTC, 75_000)
        self.assertEqual(self.chain.treasury * BTC, 78_000)
        self.chain.declare_emergency_closure(
            "A", "listing_fraud", 9, EVIDENCE, hour=100)
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mAAPL", "A", VALUE, BTC, SPY)
        # Still live: closure substitutes for the wait, never
        # for emptiness.
        with self.assertRaises(MirrorChainError):
            self.chain.close_class("A", 101)
        # Half redeemed: fee 500, sub-fund +250. Supply halves
        # to 500,000 (ceiling 37,500) but the sweep is frozen,
        # so cover stays 75,250 instead of sweeping 37,750.
        self.chain.redeem(pid, VALUE // 2, BTC, SPY, hour=150)
        self.assertEqual(self.chain.insurance["A"] * BTC, 75_250)
        self.assertEqual(self.chain.treasury * BTC, 78_250)
        self.chain.redeem(pid, VALUE // 2, BTC, SPY, hour=200)
        self.assertEqual(self.chain.insurance["A"] * BTC, 75_500)
        # Empty at hour 200: immediate closure, no 4,320 wait.
        result = self.chain.close_class("A", 201)
        self.assertTrue(result["emergency"])
        self.assertEqual(result["fee_swept_qbtc"] * BTC, 75_500)
        self.assertEqual(self.chain.insurance["A"], 0)
        self.assertEqual(self.chain.treasury * BTC, 154_000)
        self.chain.conservation_check()


class ReversibleAssetHalt(unittest.TestCase):
    """Stage-one 7-of-11 symbol halt: tier-mates mint, exits open."""

    def test_halt_scopes_to_symbol_and_expires(self):
        chain = MirrorChain()
        pid = chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY,
                         hour=0)
        out = chain.declare_asset_halt(
            "A", "mSPY", "oracle_dead", 7, "a" * 64, hour=10)
        self.assertTrue(out["declared"])
        self.assertEqual(out["until_hour"], 82)
        # Halted symbol refuses long and short, with or without
        # an hour (no hour cannot prove expiry); tier-mate mints.
        with self.assertRaises(MirrorChainError):
            chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY, hour=11)
        with self.assertRaises(MirrorChainError):
            chain.mint_short("bob", "mSPY", "A", VALUE, BTC, SPY)
        chain.mint("bob", "mAAPL", "A", VALUE, BTC, SPY, hour=11)
        # Exits never halt: top-up and full redeem during halt.
        chain.top_up(pid, Fraction(1, 100))
        paid = chain.redeem(pid, VALUE, BTC, SPY, hour=12)
        self.assertGreater(paid, 0)
        # 6-of-11 cannot lift; 7-of-11 lifts, minting resumes.
        self.assertFalse(chain.lift_asset_halt(
            "A", "mSPY", 6, "b" * 64, hour=20)["lifted"])
        self.assertTrue(chain.lift_asset_halt(
            "A", "mSPY", 7, "b" * 64, hour=20)["lifted"])
        chain.mint("carol", "mSPY", "A", VALUE, BTC, SPY, hour=21)
        chain.conservation_check()

    def test_expiry_and_escalation_to_closure(self):
        chain = MirrorChain()
        chain.declare_asset_halt("A", "mSPY", "listing_fraud", 7,
                                 "a" * 64, hour=0)
        with self.assertRaises(MirrorChainError):
            chain.mint("a", "mSPY", "A", VALUE, BTC, SPY, hour=71)
        # Automatic expiry at hour 72: no lift vote needed.
        chain.mint("a", "mSPY", "A", VALUE, BTC, SPY, hour=72)
        # Escalation: 9-of-11 closure supersedes a live halt.
        chain.declare_asset_halt("A", "mAAPL", "oracle_dead", 8,
                                 "a" * 64, hour=80)
        out = chain.declare_emergency_closure(
            "A", "oracle_dead", 9, "c" * 64, symbol="mAAPL",
            hour=90)
        self.assertTrue(out["declared"])
        with self.assertRaises(MirrorChainError):
            chain.mint("a", "mAAPL", "A", VALUE, BTC, SPY,
                       hour=10_000)
        chain.conservation_check()


class SupplyCapSeedingGate(unittest.TestCase):
    """DECISIONS.md section 5: caps enforced, rises seeded at 5%.

    Hand-computed literals: VALUE is US$ 10,000 (1,000,000 cents).
    One mint+full-redeem cycle at VALUE credits the class sub-fund
    US$ 5.00 + US$ 5.00 = US$ 10.00 (half of each 0.10% fee); at
    US$ 100,000 notional (10,000,000 cents) a cycle credits
    US$ 100.00 (10,000 cents). 5% of a US$ 102,000 cap is
    US$ 5,100.00; one cent more of cap needs US$ 5,100.01.
    """

    def test_mint_up_to_cap_exactly_then_refused_state_unchanged(self):
        chain = MirrorChain(supply_caps_cents={"A": 2_000_000})
        chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY)  # at cap
        events = len(chain.events)
        with self.assertRaises(MirrorChainError):
            chain.mint("carol", "mSPY", "A", 1, BTC, SPY)
        self.assertEqual(len(chain.positions), 2)
        self.assertEqual(len(chain.events), events)
        # A cap on class A does not bind class B.
        chain.mint("carol", "mMXRF11", "B", VALUE, BTC, SPY)
        chain.conservation_check()

    def test_short_mint_counts_toward_cap(self):
        chain = MirrorChain(supply_caps_cents={"A": VALUE})
        chain.mint_short("alice", "mSPY", "A", VALUE, BTC, SPY)
        with self.assertRaises(MirrorChainError):
            chain.mint("bob", "mSPY", "A", 1, BTC, SPY)
        chain.conservation_check()

    def test_raise_requires_subfund_at_five_percent_of_new_cap(self):
        chain = MirrorChain(supply_caps_cents={"A": 10_000_000})
        # 51 cycles x US$ 100.00 credited = US$ 5,100.00 sub-fund.
        for _ in range(51):
            pid = chain.mint("alice", "mSPY", "A", 10_000_000,
                             BTC, SPY)
            chain.redeem(pid, 10_000_000, BTC, SPY)
        # One cent above the seeded cap is refused, cap unchanged.
        with self.assertRaises(MirrorChainError):
            chain.set_supply_cap("A", 10_200_001, BTC)
        self.assertEqual(chain.supply_caps["A"], 10_000_000)
        out = chain.set_supply_cap("A", 10_200_000, BTC)
        self.assertEqual(out["subfund_cents"], 510_000)
        self.assertEqual(out["max_supported_cap_cents"], 10_200_000)
        self.assertEqual(chain.supply_caps["A"], 10_200_000)
        chain.conservation_check()

    def test_unseeded_raise_and_cap_removal_refused(self):
        chain = MirrorChain(supply_caps_cents={"A": VALUE})
        chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        # Sub-fund holds US$ 5.00; it seeds at most a US$ 100 cap.
        with self.assertRaises(MirrorChainError):
            chain.set_supply_cap("A", VALUE + 1, BTC)
        with self.assertRaises(MirrorChainError):
            chain.set_supply_cap("A", None, BTC)
        self.assertEqual(chain.supply_caps["A"], VALUE)
        chain.conservation_check()

    def test_lowering_grandfathers_positions_exits_never_blocked(self):
        chain = MirrorChain(supply_caps_cents={"A": 2_000_000})
        first = chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        second = chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY)
        # Lowering below open supply needs no seeding, forces no exit.
        chain.set_supply_cap("A", VALUE, BTC)
        with self.assertRaises(MirrorChainError):
            chain.mint("carol", "mSPY", "A", 1, BTC, SPY)
        chain.top_up(first, Fraction(1, 100))
        chain.redeem(first, VALUE, BTC, SPY)
        # Supply now equals the lowered cap: still no room.
        with self.assertRaises(MirrorChainError):
            chain.mint("carol", "mSPY", "A", 1, BTC, SPY)
        chain.redeem(second, VALUE, BTC, SPY)
        chain.mint("carol", "mSPY", "A", VALUE, BTC, SPY)
        chain.conservation_check()

    def test_price_appreciation_over_cap_blocks_mint_not_redeem(self):
        chain = MirrorChain(supply_caps_cents={"A": VALUE})
        pid = chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        # Asset doubles: open debt is now US$ 20,000 against a
        # US$ 10,000 cap. No forced exit; new mints wait.
        with self.assertRaises(MirrorChainError):
            # Corroborated, so the refusal is the cap, not the
            # section 5.3 circuit breaker.
            chain.mint("bob", "mSPY", "A", 1, BTC, SPY * 2,
                       corroborated=True)
        paid = chain.redeem(pid, VALUE, BTC, SPY * 2)
        self.assertGreater(paid, 0)
        chain.conservation_check()

    def test_invalid_caps_refused(self):
        for bad in (-1, True, 1.5, "100"):
            with self.assertRaises(MirrorChainError):
                MirrorChain(supply_caps_cents={"A": bad})
        with self.assertRaises(ValueError):  # decisions._check_class
            MirrorChain(supply_caps_cents={"Z": VALUE})
        chain = MirrorChain()
        with self.assertRaises(MirrorChainError):
            chain.set_supply_cap("A", -1, BTC)
        # Setting a first finite cap on an uncapped class is a
        # tightening: allowed with an empty sub-fund.
        chain.set_supply_cap("A", VALUE, BTC)
        self.assertEqual(chain.supply_caps["A"], VALUE)
        chain.conservation_check()


class CircuitBreaker(unittest.TestCase):
    """WHITEPAPER.md section 5.3 wired into spot mint.

    Hand literals: reference print US$ 500.00 (50,000 cents).
    Exactly +10% is 55,000 and exactly -10% is 45,000; one cent
    beyond either (55,001 / 44,999) is strictly more than 10%.
    """

    REF = 50_000

    def setUp(self):
        self.chain = MirrorChain()
        self.chain.mint("alice", "mSPY", "A", VALUE, BTC, self.REF)

    def test_judge_boundaries_are_exact(self):
        self.assertFalse(D.circuit_breaker_tripped(50_000, 55_000))
        self.assertTrue(D.circuit_breaker_tripped(50_000, 55_001))
        self.assertFalse(D.circuit_breaker_tripped(50_000, 45_000))
        self.assertTrue(D.circuit_breaker_tripped(50_000, 44_999))
        self.assertFalse(D.circuit_breaker_tripped(50_000, 50_000))
        for bad in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                D.circuit_breaker_tripped(bad, 50_000)
            with self.assertRaises(ValueError):
                D.circuit_breaker_tripped(50_000, bad)

    def test_exactly_ten_percent_mints_one_cent_beyond_refused(self):
        self.chain.mint("bob", "mSPY", "A", VALUE, BTC, 55_000)
        # Reference is now 55,000; +10% exactly is 60,500.
        with self.assertRaises(MirrorChainError):
            self.chain.mint("carol", "mSPY", "A", VALUE, BTC, 60_501)
        # The trip latched a halt (ORACLE_SPEC section 5); two
        # clean rounds lift it before the boundary mint.
        lift_breaker(self.chain)
        self.chain.mint("carol", "mSPY", "A", VALUE, BTC, 60_500)
        self.chain.conservation_check()

    def test_refused_mint_mutates_nothing_and_reference_holds(self):
        before = (len(self.chain.positions), self.chain.treasury,
                  self.chain.insurance["A"], len(self.chain.events))
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC, 60_000)
        # No position, fee or reference moved; the one change
        # is the latched halt and its audit event.
        after = (len(self.chain.positions), self.chain.treasury,
                 self.chain.insurance["A"], len(self.chain.events))
        self.assertEqual(before[:3], after[:3])
        self.assertEqual(after[3], before[3] + 1)
        self.assertIsNotNone(self.chain.breaker_halt("mSPY"))
        lift_breaker(self.chain)
        # Still judged against 50,000, not the refused 60,000:
        # 55,000 is exactly +10% and mints.
        self.chain.mint("bob", "mSPY", "A", VALUE, BTC, 55_000)
        self.chain.conservation_check()

    def test_corroborated_move_mints_and_resets_reference(self):
        # +20% with a second source: accepted, reference 60,000.
        self.chain.mint("bob", "mSPY", "A", VALUE, BTC, 60_000,
                        corroborated=True)
        # -10% exactly from 60,000 is 54,000; one cent below trips.
        with self.assertRaises(MirrorChainError):
            self.chain.mint("carol", "mSPY", "A", VALUE, BTC, 53_999)
        lift_breaker(self.chain)
        self.chain.mint("carol", "mSPY", "A", VALUE, BTC, 54_000)
        self.chain.conservation_check()

    def test_exit_at_manipulated_print_never_resets_reference(self):
        # Dust redeem at +20% (exit never halted) must not unlock
        # a large mint at that print.
        pid = next(iter(self.chain.positions))
        self.chain.redeem(pid, 100, BTC, 60_000)
        with self.assertRaises(MirrorChainError):
            self.chain.mint("mallory", "mSPY", "A", VALUE, BTC,
                            60_000)
        self.chain.conservation_check()

    def test_short_mint_gated_and_tier_mate_unaffected(self):
        with self.assertRaises(MirrorChainError):
            self.chain.mint_short("bob", "mSPY", "A", VALUE, BTC,
                                  44_999)
        # A different symbol has its own (empty) reference.
        self.chain.mint("bob", "mAAPL", "A", VALUE, BTC, 999_999)
        self.chain.conservation_check()


class BtcCircuitBreaker(unittest.TestCase):
    """WHITEPAPER.md section 5.3 on the BTC/USD collateral leg.

    Hand literals: seed BTC print US$ 47,500.00 (4,750,000
    cents). Exactly +10% is 5,225,000 and exactly -10% is
    4,275,000; one cent beyond either trips. Asset print held
    at SPY throughout, so only the BTC leg can refuse.
    """

    def setUp(self):
        self.chain = MirrorChain()
        self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)

    def test_exactly_ten_percent_mints_one_cent_beyond_refused(self):
        self.chain.mint("bob", "mSPY", "A", VALUE, 5_225_000, SPY)
        # Reference now 5,225,000; -10% exactly is 4,702,500.
        with self.assertRaises(MirrorChainError):
            self.chain.mint("carol", "mSPY", "A", VALUE,
                            4_702_499, SPY)
        lift_btc_breaker(self.chain)
        self.chain.mint("carol", "mSPY", "A", VALUE, 4_702_500,
                        SPY)
        self.chain.conservation_check()

    def test_inflated_btc_print_refused_and_mutates_nothing(self):
        # +20% BTC print would post 1/1.2 of the target-CR qBTC.
        before = (len(self.chain.positions), self.chain.treasury,
                  self.chain.insurance["A"], len(self.chain.events))
        with self.assertRaises(MirrorChainError):
            self.chain.mint("mallory", "mSPY", "A", VALUE,
                            5_700_000, SPY)
        after = (len(self.chain.positions), self.chain.treasury,
                 self.chain.insurance["A"], len(self.chain.events))
        # Only the latched halt (and its audit event) changed.
        self.assertEqual(before[:3], after[:3])
        self.assertEqual(after[3], before[3] + 1)
        lift_btc_breaker(self.chain)
        # Reference still 4,750,000: exactly +10% mints.
        self.chain.mint("bob", "mSPY", "A", VALUE, 5_225_000, SPY)
        self.chain.conservation_check()

    def test_asset_corroboration_never_corroborates_btc_leg(self):
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, 5_700_000,
                            SPY, corroborated=True)
        # The trip latched a halt: even the BTC leg's own
        # corroboration cannot mint until it lifts.
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, 5_700_000,
                            SPY, btc_corroborated=True)
        lift_btc_breaker(self.chain)
        # Now the BTC leg's own corroboration accepts and
        # resets: -10% exactly from 5,700,000 is 5,130,000.
        self.chain.mint("bob", "mSPY", "A", VALUE, 5_700_000, SPY,
                        btc_corroborated=True)
        with self.assertRaises(MirrorChainError):
            self.chain.mint("carol", "mSPY", "A", VALUE,
                            5_129_999, SPY)
        lift_btc_breaker(self.chain)
        self.chain.mint("carol", "mSPY", "A", VALUE, 5_130_000,
                        SPY)
        self.chain.conservation_check()

    def test_short_gated_and_reference_is_global(self):
        with self.assertRaises(MirrorChainError):
            self.chain.mint_short("bob", "mSPY", "A", VALUE,
                                  4_274_999, SPY)
        # A tier-mate with no asset reference is still judged
        # against the global BTC reference.
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mAAPL", "A", VALUE, 5_700_000,
                            999_999)
        self.chain.conservation_check()

    def test_exit_at_manipulated_btc_print_never_resets(self):
        pid = next(iter(self.chain.positions))
        self.chain.redeem(pid, 100, 5_700_000, SPY)
        with self.assertRaises(MirrorChainError):
            self.chain.mint("mallory", "mSPY", "A", VALUE,
                            5_700_000, SPY)
        self.chain.conservation_check()

    def test_non_bool_corroboration_refused(self):
        for kwargs in ({"corroborated": 1},
                       {"btc_corroborated": "yes"}):
            with self.assertRaises(MirrorChainError):
                self.chain.mint("bob", "mSPY", "A", VALUE, BTC,
                                SPY, **kwargs)
        self.chain.conservation_check()


class OracleDisagreementBreaker(unittest.TestCase):
    """WHITEPAPER.md section 5.3, second trigger: oracle
    disagreement exceeding 1% halts minting; exits never halt.
    Spread literals are hand-set: 100 bps mints, 101 refuses."""

    def setUp(self):
        self.chain = MirrorChain()
        self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)

    def test_exactly_one_percent_mints_one_bp_beyond_refused(self):
        self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY,
                        oracle_spread_bps=100, btc_spread_bps=100)
        before = (len(self.chain.positions),
                  len(self.chain.events))
        for kwargs in ({"oracle_spread_bps": 101},
                       {"btc_spread_bps": 101}):
            with self.assertRaises(MirrorChainError):
                self.chain.mint("carol", "mSPY", "A", VALUE, BTC,
                                SPY, **kwargs)
            with self.assertRaises(MirrorChainError):
                self.chain.mint_short("carol", "mSPY", "A", VALUE,
                                      BTC, SPY, **kwargs)
        # Positions untouched; each tripping attempt appended
        # a halt audit event (the first latches, the rest
        # re-trip).
        self.assertEqual(before[0], len(self.chain.positions))
        self.assertEqual(len(self.chain.events), before[1] + 4)
        self.chain.conservation_check()

    def test_corroboration_never_overrides_disagreement(self):
        # Sources disagreeing by 5% leave no print to corroborate,
        # on either leg, however the move itself is attested.
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY,
                            corroborated=True, btc_corroborated=True,
                            oracle_spread_bps=500)
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY,
                            corroborated=True, btc_corroborated=True,
                            btc_spread_bps=500)
        self.chain.conservation_check()

    def test_bad_spread_refused_and_exit_never_blocked(self):
        for bad in (-1, True, "wide", 1.5):
            with self.assertRaises(MirrorChainError):
                self.chain.mint("bob", "mSPY", "A", VALUE, BTC,
                                SPY, oracle_spread_bps=bad)
        # Redemption takes no spread input and is never halted.
        pid = next(iter(self.chain.positions))
        self.assertGreater(self.chain.redeem(pid, 100, BTC, SPY), 0)
        self.chain.conservation_check()


class SettlementFixBreaker(unittest.TestCase):
    """WHITEPAPER.md section 5.3, third trigger: a settlement fix
    missing/delayed beyond its publication window halts minting;
    exits never halt. Hand-set literals: a 30-minute window mints
    at exactly 30 minutes past due, refuses at 31."""

    def setUp(self):
        self.chain = MirrorChain()
        self.chain.mint("alice", "mSPY", "A", VALUE, BTC, SPY)

    def test_window_end_mints_one_minute_beyond_refused(self):
        self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY,
                        fix_delay_minutes=30, fix_window_minutes=30)
        before = (len(self.chain.positions),
                  len(self.chain.events))
        for mint in (self.chain.mint, self.chain.mint_short):
            with self.assertRaises(MirrorChainError):
                mint("carol", "mSPY", "A", VALUE, BTC, SPY,
                     fix_delay_minutes=31, fix_window_minutes=30)
        self.assertEqual(before[0], len(self.chain.positions))
        self.assertEqual(len(self.chain.events), before[1] + 2)
        self.chain.conservation_check()

    def test_corroboration_never_overrides_missing_fix(self):
        # A corroborated TWAP is not the fix settlement is
        # written against, however the move itself is attested.
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY,
                            corroborated=True, btc_corroborated=True,
                            fix_delay_minutes=600,
                            fix_window_minutes=30)
        self.chain.conservation_check()

    def test_half_reported_or_bad_fix_refused_exit_open(self):
        for kwargs in ({"fix_delay_minutes": 31},
                       {"fix_window_minutes": 30},
                       {"fix_delay_minutes": -1,
                        "fix_window_minutes": 30},
                       {"fix_delay_minutes": 31,
                        "fix_window_minutes": True},
                       {"fix_delay_minutes": "late",
                        "fix_window_minutes": 30},
                       {"fix_delay_minutes": 31.5,
                        "fix_window_minutes": 30}):
            with self.assertRaises(MirrorChainError):
                self.chain.mint("bob", "mSPY", "A", VALUE, BTC,
                                SPY, **kwargs)
        # Redemption takes no fix input and is never halted.
        pid = next(iter(self.chain.positions))
        self.assertGreater(self.chain.redeem(pid, 100, BTC, SPY), 0)
        self.chain.conservation_check()


class BreakerHaltLifting(unittest.TestCase):
    """ORACLE_SPEC section 5: a tripped trigger latches a
    per-symbol halt; two consecutive clean rounds (spread
    strictly under 100 bps, second source corroborating) lift
    it, or a 7-of-11 vote after more than 1 hour. Exits never
    halt; tier-mates keep minting."""

    def setUp(self):
        self.chain = MirrorChain()
        self.pid = self.chain.mint("alice", "mSPY", "A", VALUE,
                                   BTC, SPY)

    def trip_disagreement(self, **kwargs):
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY,
                            oracle_spread_bps=101, **kwargs)

    def test_halt_latches_until_two_clean_rounds(self):
        self.trip_disagreement()
        halt = self.chain.breaker_halt("mSPY")
        self.assertEqual(halt["trigger"], "oracle_disagreement")
        self.assertEqual(halt["clean_rounds"], 0)
        # A clean-looking mint (and short) is still refused,
        # mutating nothing.
        before = (len(self.chain.positions),
                  len(self.chain.events), self.chain.treasury)
        for mint in (self.chain.mint, self.chain.mint_short):
            with self.assertRaises(MirrorChainError):
                mint("bob", "mSPY", "A", VALUE, BTC, SPY,
                     corroborated=True, oracle_spread_bps=0)
        self.assertEqual(before, (len(self.chain.positions),
                                  len(self.chain.events),
                                  self.chain.treasury))
        # One clean round is not enough.
        out = self.chain.report_oracle_round("mSPY", 99, True)
        self.assertEqual(out["clean_rounds"], 1)
        self.assertFalse(out["lifted"])
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY)
        # Exactly 100 bps is not clean: the count resets.
        out = self.chain.report_oracle_round("mSPY", 100, True)
        self.assertEqual(out["clean_rounds"], 0)
        self.chain.report_oracle_round("mSPY", 99, True)
        # No corroboration is not clean either.
        out = self.chain.report_oracle_round("mSPY", 99, False)
        self.assertEqual(out["clean_rounds"], 0)
        self.chain.report_oracle_round("mSPY", 99, True)
        out = self.chain.report_oracle_round("mSPY", 99, True)
        self.assertTrue(out["lifted"])
        self.assertIsNone(self.chain.breaker_halt("mSPY"))
        self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY)
        self.chain.conservation_check()

    def test_exits_and_tier_mates_never_halt(self):
        self.trip_disagreement()
        # Tier-mate mints; the halt is per symbol.
        self.chain.mint("bob", "mAAPL", "A", VALUE, BTC, 999_999)
        # Top-up and redeem run during the halt.
        self.chain.top_up(self.pid, Fraction(1, 100))
        self.assertGreater(
            self.chain.redeem(self.pid, 100, BTC, SPY), 0)
        # Liquidation too: asset doubles, ratio falls to ~90%,
        # below the 150% line, and the keeper can still act.
        out = self.chain.liquidate(self.pid, BTC, SPY * 2)
        self.assertTrue(out["full"])
        self.assertGreater(out["keeper_cents"], 0)
        self.assertIsNotNone(self.chain.breaker_halt("mSPY"))
        self.chain.conservation_check()

    def test_price_move_and_fix_trips_also_latch(self):
        # Uncorroborated +20% print latches; a later corroborated
        # mint at the same print still waits for clean rounds.
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC,
                            SPY * 6 // 5)
        self.assertEqual(self.chain.breaker_halt("mSPY")["trigger"],
                         "price_move")
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC,
                            SPY * 6 // 5, corroborated=True)
        lift_breaker(self.chain)
        self.chain.mint("bob", "mSPY", "A", VALUE, BTC,
                        SPY * 6 // 5, corroborated=True)
        # A missing fix latches the same way.
        with self.assertRaises(MirrorChainError):
            self.chain.mint("carol", "mSPY", "A", VALUE, BTC,
                            SPY * 6 // 5, fix_delay_minutes=31,
                            fix_window_minutes=30)
        self.assertEqual(self.chain.breaker_halt("mSPY")["trigger"],
                         "settlement_fix")
        with self.assertRaises(MirrorChainError):
            self.chain.mint("carol", "mSPY", "A", VALUE, BTC,
                            SPY * 6 // 5)
        lift_breaker(self.chain)
        self.chain.mint("carol", "mSPY", "A", VALUE, BTC,
                        SPY * 6 // 5)
        self.chain.conservation_check()

    def test_vote_lift_after_more_than_an_hour(self):
        self.trip_disagreement(minute=1_000)
        # 6 of 11 never lifts; 7 at exactly +60 does not either.
        out = self.chain.lift_breaker_halt("mSPY", 6, 2_000)
        self.assertFalse(out["lifted"])
        out = self.chain.lift_breaker_halt("mSPY", 7, 1_060)
        self.assertFalse(out["lifted"])
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY)
        out = self.chain.lift_breaker_halt("mSPY", 7, 1_061)
        self.assertTrue(out["lifted"])
        self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY)
        self.chain.conservation_check()

    def test_unknown_age_vote_fails_closed_hour_sets_clock(self):
        # No minute/hour on the trip: age unprovable, vote
        # refused however late; clean rounds still lift.
        self.trip_disagreement()
        out = self.chain.lift_breaker_halt("mSPY", 11, 10**9)
        self.assertFalse(out["lifted"])
        lift_breaker(self.chain)
        # An hour input sets the trip minute (hour 10 = 600).
        self.trip_disagreement(hour=10)
        self.assertEqual(
            self.chain.breaker_halt("mSPY")["since_minute"], 600)
        out = self.chain.lift_breaker_halt("mSPY", 7, 660)
        self.assertFalse(out["lifted"])
        out = self.chain.lift_breaker_halt("mSPY", 7, 661)
        self.assertTrue(out["lifted"])
        self.chain.conservation_check()

    def test_malformed_inputs_never_latch(self):
        for kwargs in ({"oracle_spread_bps": "wide"},
                       {"corroborated": "yes"},
                       {"minute": -1},
                       {"fix_delay_minutes": 31}):
            with self.assertRaises(MirrorChainError):
                self.chain.mint("bob", "mSPY", "A", VALUE, BTC,
                                SPY, **kwargs)
            self.assertIsNone(self.chain.breaker_halt("mSPY"))
        # A round reported with no halt is a no-op.
        out = self.chain.report_oracle_round("mSPY", 99, True)
        self.assertFalse(out["lifted"])
        self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY)
        self.chain.conservation_check()


class SystemicBtcHalt(unittest.TestCase):
    """ORACLE_SPEC.md section 7: a corrupted BTC/USD feed halts
    minting system-wide, not only the attempted symbol.

    Hand literals: seed BTC US$ 47,500 (4,750,000 cents); a
    +20% print is 5,700,000. Clean round spread 99 bps.
    """

    def setUp(self):
        self.chain = MirrorChain()
        self.pid = self.chain.mint("alice", "mSPY", "A", VALUE,
                                   BTC, SPY)

    def test_btc_trip_halts_every_symbol_not_the_symbol_record(self):
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, 5_700_000,
                            SPY)
        self.assertEqual(self.chain.btc_breaker_halt()["trigger"],
                         "btc_price_move")
        self.assertIsNone(self.chain.breaker_halt("mSPY"))
        # A tier-mate at the last good BTC print is refused too:
        # the collateral leg is common to every asset.
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mAAPL", "A", VALUE, BTC, 20_000)
        with self.assertRaises(MirrorChainError):
            self.chain.mint_short("bob", "mPETR4", "B", VALUE, BTC,
                                  1_000)
        # Exits never consult the systemic halt.
        self.assertGreater(
            self.chain.redeem(self.pid, 100, BTC, SPY), 0)
        self.chain.conservation_check()

    def test_btc_disagreement_is_systemic_asset_disagreement_is_not(self):
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY,
                            btc_spread_bps=101)
        self.assertEqual(self.chain.btc_breaker_halt()["trigger"],
                         "btc_oracle_disagreement")
        lift_btc_breaker(self.chain)
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY,
                            oracle_spread_bps=101)
        self.assertIsNone(self.chain.btc_breaker_halt())
        # Asset-leg halt stays per symbol: the tier-mate mints.
        self.chain.mint("bob", "mAAPL", "A", VALUE, BTC, 20_000)
        self.chain.conservation_check()

    def test_symbol_rounds_never_lift_btc_halt_and_vice_versa(self):
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, 5_700_000,
                            SPY)
        lift_breaker(self.chain)
        self.assertIsNotNone(self.chain.btc_breaker_halt())
        # One clean BTC round is not enough; a dirty one resets.
        self.chain.report_btc_oracle_round(99, True)
        self.chain.report_btc_oracle_round(100, True)
        self.assertEqual(
            self.chain.btc_breaker_halt()["clean_rounds"], 0)
        lift_btc_breaker(self.chain)
        self.assertIsNone(self.chain.btc_breaker_halt())
        self.chain.mint("bob", "mAAPL", "A", VALUE, BTC, 20_000)
        self.chain.conservation_check()

    def test_both_scopes_latch_and_lift_independently(self):
        # Asset +20% (81,600 from 68,000) and BTC +20% in one
        # attempt: both halts stand.
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, 5_700_000,
                            81_600)
        self.assertIsNotNone(self.chain.breaker_halt("mSPY"))
        self.assertIsNotNone(self.chain.btc_breaker_halt())
        lift_btc_breaker(self.chain)
        # Systemic lift does not clear the symbol halt...
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY)
        # ...but the tier-mate is free again.
        self.chain.mint("bob", "mAAPL", "A", VALUE, BTC, 20_000)
        lift_breaker(self.chain)
        self.chain.mint("bob", "mSPY", "A", VALUE, BTC, SPY)
        self.chain.conservation_check()

    def test_vote_lift_needs_seven_and_more_than_an_hour(self):
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, 5_700_000,
                            SPY, minute=1_000)
        self.assertFalse(
            self.chain.lift_btc_breaker_halt(6, 2_000)["lifted"])
        self.assertFalse(
            self.chain.lift_btc_breaker_halt(7, 1_060)["lifted"])
        self.assertTrue(
            self.chain.lift_btc_breaker_halt(7, 1_061)["lifted"])
        self.chain.mint("bob", "mAAPL", "A", VALUE, BTC, 20_000)
        self.chain.conservation_check()

    def test_malformed_btc_round_never_lifts(self):
        with self.assertRaises(MirrorChainError):
            self.chain.mint("bob", "mSPY", "A", VALUE, 5_700_000,
                            SPY)
        for args in (("wide", True), (99, "yes"), (-1, True)):
            with self.assertRaises(MirrorChainError):
                self.chain.report_btc_oracle_round(*args)
        self.assertIsNotNone(self.chain.btc_breaker_halt())
        lift_btc_breaker(self.chain)
        self.chain.conservation_check()


class AdversarialFixes20261217(unittest.TestCase):
    """Findings F1/F3(spot)/F4/F5(mirror)/F7(mirror types).

    Hand literals at BTC = US$ 100,000 (10,000,000 cents): a
    US$ 100 class-A mint locks US$ 180 collateral against US$ 100
    debt and credits 5 cents to the sub-fund (half the 10-cent
    mint fee). Expected values below are pro-rata / reference-
    print arithmetic done by hand, not the code's formulas.
    """

    BTC100K = 10_000_000

    def _snapshot(self, chain):
        return (len(chain.positions), len(chain.events),
                dict(chain.insurance), chain.treasury,
                {pid: (p.collateral, p.debt_units, p.closed)
                 for pid, p in chain.positions.items()})

    def test_f1_partial_redeem_underwater_is_pro_rata(self):
        chain = MirrorChain()
        pid = chain.mint("alice", "mSPY", "A", 100_00,
                         self.BTC100K, 100_00)
        # Asset triples: debt US$ 300, collateral US$ 180 (60%).
        # Redeeming US$ 290 releases 180 x 290/300 = US$ 174.00
        # pro-rata, less the 29-cent fee: US$ 173.71 paid (the
        # old code paid US$ 289.71 and left collateral -US$ 110).
        paid = chain.redeem(pid, 290_00, self.BTC100K, 300_00)
        pos = chain.positions[pid]
        self.assertEqual(paid * self.BTC100K, 17_371)
        self.assertEqual(pos.collateral * self.BTC100K, 600)
        self.assertEqual(chain.debt_cents(pos, 300_00), 1_000)
        # Surviving ratio unchanged at 60%, never worsened.
        self.assertEqual(chain.ratio_bps(pos, self.BTC100K, 300_00),
                         6_000)
        # Liquidation of the remainder: keeper takes the US$ 6
        # that exists (never negative), draw is the sub-fund's
        # 5 + 14.5 = 19.5 cents, haircut the rest of the gap.
        result = chain.liquidate(pid, self.BTC100K, 300_00)
        self.assertEqual(result["keeper_cents"], 600)
        self.assertEqual(result["draw_cents"], Fraction(39, 2))
        self.assertEqual(result["haircut_cents"], Fraction(761, 2))
        chain.conservation_check()

    def test_f1_first_exit_cannot_drain_underwater_position(self):
        chain = MirrorChain()
        pid = chain.mint("alice", "mSPY", "A", 100_00,
                         self.BTC100K, 100_00)
        # Debt US$ 300 / collateral US$ 180; redeeming US$ 170
        # releases 170/300 x 180 = US$ 102.00 less 17-cent fee.
        paid = chain.redeem(pid, 170_00, self.BTC100K, 300_00)
        pos = chain.positions[pid]
        self.assertEqual(paid * self.BTC100K, 10_183)
        self.assertEqual(pos.collateral * self.BTC100K, 7_800)
        self.assertEqual(chain.debt_cents(pos, 300_00), 13_000)
        self.assertEqual(chain.ratio_bps(pos, self.BTC100K, 300_00),
                         6_000)
        chain.conservation_check()

    def test_f1_short_partial_redeem_underwater_is_pro_rata(self):
        chain = MirrorChain()
        pid = chain.mint_short("alice", "mSPY", "A", 100_00,
                               self.BTC100K, 100_00)
        # Asset falls to US$ 5: inverse debt US$ 195 against
        # US$ 180 collateral. Redeeming US$ 185 releases
        # 180 x 185/195 = US$ 170.769... less the 18.5-cent fee
        # (old code paid US$ 184.815, collateral -US$ 5).
        paid = chain.redeem(pid, 185_00, self.BTC100K, 5_00)
        pos = chain.positions[pid]
        self.assertEqual(paid * self.BTC100K, Fraction(443_519, 26))
        self.assertEqual(pos.collateral * self.BTC100K,
                         Fraction(12_000, 13))
        self.assertEqual(chain.debt_cents(pos, 5_00), 1_000)
        chain.conservation_check()

    def test_partial_redeem_at_exactly_100_percent_pays_par(self):
        chain = MirrorChain()
        pid = chain.mint("alice", "mSPY", "A", 100_00,
                         self.BTC100K, 100_00)
        # Asset at US$ 180: debt = collateral = US$ 180 exactly,
        # so a US$ 50 partial redeem still releases par less fee.
        paid = chain.redeem(pid, 50_00, self.BTC100K, 180_00)
        pos = chain.positions[pid]
        self.assertEqual(paid * self.BTC100K, 4_995)
        self.assertEqual(pos.collateral * self.BTC100K, 13_000)
        self.assertEqual(chain.debt_cents(pos, 180_00), 13_000)
        chain.conservation_check()

    def test_f3_symbol_class_fixed_by_first_accepted_mint(self):
        chain = MirrorChain()
        chain.mint("eve", "mRISKY", "C", 100_00, self.BTC100K, 100_00)
        before = self._snapshot(chain)
        # Class shopping: the same symbol at class-A terms (180%
        # instead of 250%, draw on the A fund) is refused, long
        # and short, mutating nothing -- even at a print that
        # would trip the breaker, no halt latches.
        for mint in (chain.mint, chain.mint_short):
            with self.assertRaises(MirrorChainError):
                mint("eve", "mRISKY", "A", 100_00, self.BTC100K,
                     100_00)
            with self.assertRaises(MirrorChainError):
                mint("eve", "mRISKY", "A", 100_00, self.BTC100K,
                     999_00)
        self.assertEqual(self._snapshot(chain), before)
        self.assertIsNone(chain.breaker_halt("mRISKY"))
        # Same class still mints.
        chain.mint("eve", "mRISKY", "C", 100_00, self.BTC100K, 100_00)
        chain.conservation_check()

    def test_f3_refused_first_mint_does_not_fix_class(self):
        chain = MirrorChain()
        chain.set_pause("unexplained_vault_spend", 7)
        with self.assertRaises(MirrorChainError):
            chain.mint("eve", "mNEW", "C", 100_00, self.BTC100K,
                       100_00)
        chain.resume_pause(9)  # resume is 9-of-11, section 6
        # The refused attempt squatted nothing: class A is free.
        chain.mint("eve", "mNEW", "A", 100_00, self.BTC100K, 100_00)
        chain.conservation_check()

    def test_f4_dust_exit_print_cannot_drain_insurance(self):
        chain = MirrorChain()
        pid = chain.mint("a", "mAAA", "A", 100_000_00,
                         self.BTC100K, 100_00)
        # Sub-fund US$ 50 against US$ 100,000 supply (ceiling
        # US$ 7,500): no sweep is due at reference prints.
        self.assertEqual(chain.insurance["A"] * self.BTC100K, 5_000)
        # Dust redeem of 1 cent at a 1-cent asset print: the
        # exit settles, but supply stays measured at the mint
        # print, so only the fee's half-cent share moves
        # (old code swept the sub-fund US$ 50 -> US$ 0.74).
        chain.redeem(pid, 1, self.BTC100K, 1)
        self.assertEqual(chain.insurance["A"] * self.BTC100K,
                         Fraction(10_000_001, 2_000))
        self.assertEqual(chain.treasury * self.BTC100K,
                         Fraction(10_000_001, 2_000))
        self.assertFalse([e for e in chain.events
                          if e["kind"] == "insurance_overflow_sweep"])
        chain.conservation_check()

    def test_f4_dust_exit_btc_print_cannot_drain_insurance(self):
        chain = MirrorChain()
        pid = chain.mint("a", "mAAA", "A", 100_000_00,
                         self.BTC100K, 100_00)
        # Same dust exit at a 1000x BTC print: the sweep still
        # values cover at the last accepted mint's BTC print
        # (old code swept US$ 50 -> US$ 7.50 at true prices).
        chain.redeem(pid, 1, self.BTC100K * 1_000, 100_00)
        self.assertEqual(chain.insurance["A"] * self.BTC100K,
                         Fraction(10_000_000_001, 2_000_000))
        self.assertFalse([e for e in chain.events
                          if e["kind"] == "insurance_overflow_sweep"])
        chain.conservation_check()

    def test_f4_dust_exit_cannot_shrink_supply_under_cap(self):
        chain = MirrorChain(supply_caps_cents={"A": 200_00})
        first = chain.mint("a", "mAAA", "A", 100_00,
                           self.BTC100K, 100_00)
        chain.mint("b", "mBBB", "A", 100_00, self.BTC100K, 100_00)
        # Dust redeem at a US$ 1 print burns 0.01 units; measured
        # at the mint print supply is still US$ 199, so a third
        # US$ 99 mint busts the US$ 200 cap and is refused.
        chain.redeem(first, 1, self.BTC100K, 100)
        with self.assertRaises(MirrorChainError):
            chain.mint("c", "mBBB", "A", 99_00, self.BTC100K, 100_00)
        chain.conservation_check()

    def test_f4_liquidation_print_cannot_shrink_supply_under_cap(self):
        chain = MirrorChain(supply_caps_cents={"A": 200_00})
        chain.mint("a", "mAAA", "A", 100_00, self.BTC100K, 100_00)
        small = chain.mint("b", "mAAA", "A", 50_00,
                           self.BTC100K, 100_00)
        # Partial liquidation at a US$ 1 asset print (BTC print
        # crashed to match): settles, but the surviving supply
        # stays measured at the US$ 100 mint print, so the
        # US$ 99 third mint still busts the cap.
        result = chain.liquidate(small, 72_222, 100)
        self.assertFalse(result["full"])
        self.assertGreaterEqual(result["keeper_cents"], 0)
        with self.assertRaises(MirrorChainError):
            chain.mint("c", "mBBB", "A", 99_00, self.BTC100K, 100_00)
        chain.conservation_check()

    def test_f5_full_redeem_collateral_below_fee_still_closes(self):
        chain = MirrorChain()
        pid = chain.mint("alice", "mSPY", "A", 100_00,
                         self.BTC100K, 100_00)
        # BTC falls 10,000x: collateral worth 1.8 cents against
        # a 10-cent nominal fee. The fee is capped at the
        # collateral, paid is zero, the position closes and
        # conservation holds (old code raised after closing,
        # stranding the collateral and breaking conservation).
        paid = chain.redeem(pid, 100_00, self.BTC100K // 10_000,
                            100_00)
        self.assertEqual(paid, 0)
        self.assertTrue(chain.positions[pid].closed)
        # Mint fee half (5 cents at US$ 100k) plus half the
        # capped redeem fee (0.0009 qBTC) on each side.
        self.assertEqual(chain.insurance["A"],
                         Fraction(1_801, 2_000_000))
        self.assertEqual(chain.treasury, Fraction(1_801, 2_000_000))
        chain.conservation_check()
        # Retry cannot double-book: the position is closed and
        # balances do not move again.
        before = self._snapshot(chain)
        with self.assertRaises(MirrorChainError):
            chain.redeem(pid, 100_00, self.BTC100K // 10_000, 100_00)
        self.assertEqual(self._snapshot(chain), before)
        chain.conservation_check()

    def test_f5_f7_malformed_mint_mutates_nothing(self):
        chain = MirrorChain()
        bad_calls = [
            ("alice", "mSPY", "A", 100.5, self.BTC100K, 100_00),
            ("alice", "mSPY", "A", True, self.BTC100K, 100_00),
            ("alice", "mSPY", "A", 100_00, float(self.BTC100K), 100_00),
            ("alice", "mSPY", "A", 100_00, self.BTC100K, 100.0),
            ("alice", 123, "A", 100_00, self.BTC100K, 100_00),
            (None, "mSPY", "A", 100_00, self.BTC100K, 100_00),
            ("", "mSPY", "A", 100_00, self.BTC100K, 100_00),
            ("alice", "", "A", 100_00, self.BTC100K, 100_00),
        ]
        for args in bad_calls:
            for mint in (chain.mint, chain.mint_short):
                with self.assertRaises(MirrorChainError):
                    mint(*args)
        self.assertEqual(self._snapshot(chain),
                         (0, 0, {c: Fraction(0) for c in D.CLASSES},
                          Fraction(0), {}))
        self.assertIsNone(chain.breaker_halt("mSPY"))
        self.assertIsNone(chain.btc_breaker_halt())
        # A valid retry opens exactly one position.
        chain.mint("alice", "mSPY", "A", 100_00, self.BTC100K, 100_00)
        self.assertEqual(len(chain.positions), 1)
        chain.conservation_check()

    def test_f5_f7_malformed_exit_and_topup_mutate_nothing(self):
        chain = MirrorChain()
        pid = chain.mint("alice", "mSPY", "A", 100_00,
                         self.BTC100K, 100_00)
        before = self._snapshot(chain)
        for bad in (0.1, True, "1", 0, -1, Fraction(0)):
            with self.assertRaises(MirrorChainError):
                chain.top_up(pid, bad)
        for args in [(pid, 10.5, self.BTC100K, 100_00),
                     (pid, True, self.BTC100K, 100_00),
                     (pid, 10_00, float(self.BTC100K), 100_00),
                     (pid, 10_00, self.BTC100K, "100"),
                     (True, 10_00, self.BTC100K, 100_00),
                     (1.0, 10_00, self.BTC100K, 100_00)]:
            with self.assertRaises(MirrorChainError):
                chain.redeem(*args)
        with self.assertRaises(MirrorChainError):
            chain.liquidate(pid, float(self.BTC100K), 100_00)
        with self.assertRaises(MirrorChainError):
            chain.liquidate_all({"mSPY": (float(self.BTC100K), 100_00)})
        self.assertEqual(self._snapshot(chain), before)
        # Exact int top-up is accepted and stays exact.
        chain.top_up(pid, 1)
        self.assertIsInstance(chain.positions[pid].collateral,
                              Fraction)
        chain.conservation_check()


class PauseAndScopeAdversarial(unittest.TestCase):
    BTC100K = 10_000_000

    def test_short_attestation_never_resumes_a_standing_pause(self):
        chain = MirrorChain()
        self.assertTrue(chain.set_pause(
            "unexplained_vault_spend", 7)["paused"])
        # Old code: re-calling with 0 (or 6) operators cleared
        # the pause and minting reopened. Resume is 9-of-11.
        for operators in (0, 6):
            self.assertTrue(chain.set_pause(
                "unexplained_vault_spend", operators)["paused"])
            with self.assertRaises(MirrorChainError):
                chain.mint("eve", "mSPY", "A", 100_00,
                           self.BTC100K, 100_00)
        with self.assertRaises(MirrorChainError):
            chain.resume_pause(8)
        chain.resume_pause(9)
        chain.mint("alice", "mSPY", "A", 100_00, self.BTC100K, 100_00)
        with self.assertRaises(MirrorChainError):
            chain.resume_pause(9)  # nothing standing
        chain.conservation_check()

    def test_pause_with_clock_expires_after_72_hours(self):
        chain = MirrorChain()
        out = chain.set_pause("ec_break_demonstrated", 7, hour=10)
        self.assertEqual(out["until_hour"], 82)
        with self.assertRaises(MirrorChainError):
            chain.mint("a", "mSPY", "A", 100_00, self.BTC100K,
                       100_00, hour=81)
        # A fresh 7-of-11 call over the active pause extends nothing.
        self.assertEqual(chain.set_pause(
            "ec_break_demonstrated", 7, hour=80)["until_hour"], 82)
        chain.mint("a", "mSPY", "A", 100_00, self.BTC100K, 100_00,
                   hour=82)
        chain.conservation_check()

    def test_wrong_class_symbol_acts_refused(self):
        chain = MirrorChain()
        chain.mint("a", "mSPY", "A", 100_00, self.BTC100K, 100_00)
        # Old code recorded a 9-of-11 closure of mSPY under class
        # C as declared, and minting in A never consulted it.
        calls = [
            lambda: chain.declare_emergency_closure(
                "C", "oracle_dead", 9, "a" * 64, symbol="mSPY", hour=0),
            lambda: chain.declare_asset_halt(
                "C", "mSPY", "oracle_dead", 7, "a" * 64, hour=0),
            lambda: chain.record_oracle_print("C", "mSPY", 0),
            lambda: chain.declare_oracle_staleness_settlement(
                "C", "mSPY", 5000),
        ]
        for call in calls:
            with self.assertRaises(MirrorChainError):
                call()
        # The pinned class still works, and actually halts.
        self.assertTrue(chain.declare_emergency_closure(
            "A", "oracle_dead", 9, "a" * 64, symbol="mSPY",
            hour=0)["declared"])
        with self.assertRaises(MirrorChainError):
            chain.mint("b", "mSPY", "A", 100_00, self.BTC100K, 100_00)
        chain.conservation_check()

    def test_fractional_cent_debt_can_close_exactly(self):
        chain = MirrorChain()
        pid = chain.mint("a", "mX", "A", 100, self.BTC100K, 300)
        # Units 1/3; at 301 the debt is 301/3 cents. Integer-only
        # redeem left 1/3 cent of debt trapping 80 cents of
        # collateral (100 redeemed at par of 180 locked) forever.
        self.assertEqual(chain.debt_cents(chain.positions[pid], 301),
                         Fraction(301, 3))
        for bad in (100.5, True, "301/3", Fraction(-1, 3)):
            with self.assertRaises(MirrorChainError):
                chain.redeem(pid, bad, self.BTC100K, 301)
        paid = chain.redeem(pid, Fraction(301, 3), self.BTC100K, 301)
        self.assertTrue(chain.positions[pid].closed)
        fee = Fraction(301, 3) * 10 / 10_000 / self.BTC100K
        self.assertEqual(paid, Fraction(180, self.BTC100K) - fee)
        chain.conservation_check()
