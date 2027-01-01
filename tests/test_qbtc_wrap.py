"""Pin the emulated qBTC wrap engine (prototype/qbtc_wrap.py).

QUANTUM_WRAP_SPEC.md sections 1-2, 7; DECISIONS.md section 2
(forced exit within 7 days) and section 6 (narrow 72-hour pause:
burn/redeem/forced exit never halt). Expected values are
independent literals, not recomputed through the engine.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))
import qbtc_wrap as W  # noqa: E402

TX1 = "aa" * 32
TX2 = "bb" * 32
TX3 = "cc" * 32
EVIDENCE = "dd" * 32
EVIDENCE2 = "ee" * 32
EVIDENCE3 = "ff" * 32


def funded():
    """Alice locks 100_000 sats, Bob locks 50_000 sats."""
    wrap = W.QbtcWrap()
    wrap.mint("alice", TX1, 0, 100_000, "vault-alice-1", hour=0)
    wrap.mint("bob", TX2, 1, 50_000, "vault-bob-1", hour=0)
    return wrap


class MintOneToOne(unittest.TestCase):
    def test_mint_credits_exactly_the_locked_sats(self):
        wrap = W.QbtcWrap()
        out = wrap.mint("alice", TX1, 0, 37_895, "vault-1", hour=0)
        self.assertEqual(out["minted_sats"], 37_895)
        self.assertEqual(wrap.balance("alice"), 37_895)
        self.assertEqual(wrap.circulation(), 37_895)
        self.assertEqual(wrap.backing(), 37_895)
        self.assertEqual(wrap.backing_ratio_bps(), 10_000)
        self.assertTrue(wrap.conservation_check())

    def test_malformed_evidence_refused_state_unchanged(self):
        wrap = W.QbtcWrap()
        for args in [("alice", "xyz", 0, 100, "vault-1"),
                     ("alice", TX1, -1, 100, "vault-1"),
                     ("alice", TX1, 0, 0, "vault-1"),
                     ("alice", TX1, 0, -5, "vault-1"),
                     ("alice", TX1, 0, True, "vault-1"),
                     ("", TX1, 0, 100, "vault-1"),
                     ("alice", TX1, 0, 100, "")]:
            with self.assertRaises(W.QbtcWrapError):
                wrap.mint(*args, hour=0)
        self.assertEqual(wrap.circulation(), 0)
        self.assertTrue(wrap.conservation_check())

    def test_duplicate_and_replay_refused_forever(self):
        wrap = funded()
        # Same evidence, different owner/vault: still replay.
        with self.assertRaises(W.QbtcWrapError):
            wrap.mint("carol", TX1, 0, 100_000, "vault-carol-1", hour=1)
        # Even after Alice burns everything and the sats release.
        wrap.burn("alice", 100_000, "alice-l1", hour=2)
        with self.assertRaises(W.QbtcWrapError):
            wrap.mint("alice", TX1, 0, 100_000, "vault-alice-2", hour=3)
        self.assertEqual(wrap.circulation(), 50_000)
        self.assertTrue(wrap.conservation_check())

    def test_same_tx_different_vout_is_a_different_lock(self):
        wrap = W.QbtcWrap()
        wrap.mint("alice", TX1, 0, 10_000, "vault-1", hour=0)
        wrap.mint("alice", TX1, 1, 20_000, "vault-2", hour=0)
        self.assertEqual(wrap.balance("alice"), 30_000)
        self.assertTrue(wrap.conservation_check())

    def test_fresh_address_per_lock_never_reused(self):
        wrap = funded()
        with self.assertRaises(W.QbtcWrapError):
            wrap.mint("carol", TX3, 0, 1_000, "vault-alice-1", hour=1)
        # Not even after the vault's lock is fully released.
        wrap.burn("alice", 100_000, "alice-l1", hour=2)
        with self.assertRaises(W.QbtcWrapError):
            wrap.mint("carol", TX3, 0, 1_000, "vault-alice-1", hour=3)
        self.assertEqual(wrap.circulation(), 50_000)


class BurnAndConservation(unittest.TestCase):
    def test_burn_authorises_same_sats_and_conserves(self):
        wrap = funded()
        out = wrap.burn("alice", 40_000, "alice-l1", hour=5)
        self.assertEqual(out["burned_sats"], 40_000)
        self.assertEqual(out["release_sats"], 40_000)
        self.assertEqual(out["haircut_sats"], 0)
        self.assertEqual(wrap.balance("alice"), 60_000)
        # Circulation == locked - released: 150_000 - 40_000.
        self.assertEqual(wrap.circulation(), 110_000)
        self.assertEqual(wrap.backing(), 110_000)
        self.assertTrue(wrap.conservation_check())

    def test_burn_more_than_balance_refused(self):
        wrap = funded()
        with self.assertRaises(W.QbtcWrapError):
            wrap.burn("alice", 100_001, "alice-l1", hour=5)
        self.assertEqual(wrap.balance("alice"), 100_000)
        self.assertTrue(wrap.conservation_check())

    def test_release_to_a_vault_address_refused(self):
        wrap = funded()
        with self.assertRaises(W.QbtcWrapError):
            wrap.burn("alice", 1_000, "vault-bob-1", hour=5)
        self.assertEqual(wrap.balance("alice"), 100_000)

    def test_transfer_moves_qbtc_and_conserves(self):
        wrap = funded()
        wrap.transfer("alice", "carol", 25_000)
        self.assertEqual(wrap.balance("alice"), 75_000)
        self.assertEqual(wrap.balance("carol"), 25_000)
        self.assertEqual(wrap.circulation(), 150_000)
        with self.assertRaises(W.QbtcWrapError):
            wrap.transfer("carol", "alice", 25_001)
        self.assertTrue(wrap.conservation_check())

    def test_full_round_trip_returns_to_zero(self):
        wrap = funded()
        wrap.burn("alice", 100_000, "alice-l1", hour=5)
        wrap.burn("bob", 50_000, "bob-l1", hour=6)
        summary = wrap.summary()
        self.assertEqual(summary["circulation_sats"], 0)
        self.assertEqual(summary["backing_sats"], 0)
        self.assertEqual(summary["total_locked_sats"], 150_000)
        self.assertEqual(summary["total_released_sats"], 150_000)
        self.assertIsNone(wrap.backing_ratio_bps())
        self.assertTrue(wrap.conservation_check())


class Haircut(unittest.TestCase):
    def test_vault_loss_then_pro_rata_burns(self):
        wrap = funded()
        # 30_000 of Alice's vault sats are spent out from under
        # the wrap: backing 120_000 against circulation 150_000.
        out = wrap.record_vault_loss(TX1, 0, 30_000, hour=10)
        self.assertEqual(out["backing_sats"], 120_000)
        self.assertEqual(out["circulation_sats"], 150_000)
        self.assertEqual(out["backing_ratio_bps"], 8_000)
        # Alice burns 50_000: release floor(50_000 * 120/150).
        burn = wrap.burn("alice", 50_000, "alice-l1", hour=11)
        self.assertEqual(burn["release_sats"], 40_000)
        self.assertEqual(burn["haircut_sats"], 10_000)
        # Ratio preserved for Bob: backing 80_000, circ 100_000.
        self.assertEqual(wrap.backing(), 80_000)
        self.assertEqual(wrap.circulation(), 100_000)
        self.assertEqual(wrap.backing_ratio_bps(), 8_000)
        # Bob burns all 50_000: 40_000 out, 10_000 haircut.
        burn = wrap.burn("bob", 50_000, "bob-l1", hour=12)
        self.assertEqual(burn["release_sats"], 40_000)
        self.assertEqual(burn["haircut_sats"], 10_000)
        self.assertTrue(wrap.conservation_check())

    def test_first_burner_cannot_drain_ahead_of_the_rest(self):
        wrap = funded()
        wrap.record_vault_loss(TX1, 0, 75_000, hour=10)
        # Backing 75_000, circulation 150_000 (50%). Alice burning
        # everything gets half, never the whole remaining backing.
        burn = wrap.burn("alice", 100_000, "alice-l1", hour=11)
        self.assertEqual(burn["release_sats"], 50_000)
        self.assertEqual(wrap.backing(), 25_000)
        self.assertEqual(wrap.redemption_value(50_000), 25_000)

    def test_total_loss_burn_releases_zero_but_completes(self):
        wrap = W.QbtcWrap()
        wrap.mint("alice", TX1, 0, 10_000, "vault-1", hour=0)
        wrap.record_vault_loss(TX1, 0, 10_000, hour=1)
        self.assertEqual(wrap.backing_ratio_bps(), 0)
        burn = wrap.burn("alice", 10_000, "alice-l1", hour=2)
        self.assertEqual(burn["release_sats"], 0)
        self.assertEqual(burn["haircut_sats"], 10_000)
        self.assertEqual(wrap.circulation(), 0)
        self.assertTrue(wrap.conservation_check())

    def test_loss_beyond_lock_backing_refused(self):
        wrap = funded()
        with self.assertRaises(W.QbtcWrapError):
            wrap.record_vault_loss(TX1, 0, 100_001, hour=10)
        with self.assertRaises(W.QbtcWrapError):
            wrap.record_vault_loss(TX3, 0, 1, hour=10)
        self.assertEqual(wrap.backing(), 150_000)
        self.assertTrue(wrap.conservation_check())

    def test_dust_burn_under_haircut_floors_to_zero(self):
        wrap = W.QbtcWrap()
        wrap.mint("alice", TX1, 0, 3, "vault-1", hour=0)
        wrap.record_vault_loss(TX1, 0, 1, hour=1)
        # Backing 2, circulation 3: 1-sat burn releases floor(2/3).
        self.assertEqual(wrap.redemption_value(1), 0)
        burn = wrap.burn("alice", 1, "alice-l1", hour=2)
        self.assertEqual(burn["release_sats"], 0)
        self.assertEqual(burn["haircut_sats"], 1)
        self.assertTrue(wrap.conservation_check())


class EmergencyPause(unittest.TestCase):
    def test_pause_halts_mint_only_for_72_hours(self):
        wrap = funded()
        out = wrap.declare_pause("unexplained_vault_spend", 7,
                                 EVIDENCE, hour=100)
        self.assertTrue(out["declared"])
        self.assertEqual(out["until_hour"], 172)
        self.assertIn("qbtc_mint", out["halts"])
        for never in ("redeem", "burn", "forced_exit"):
            self.assertIn(never, out["never_halts"])
        with self.assertRaises(W.QbtcWrapError):
            wrap.mint("carol", TX3, 0, 1_000, "vault-carol-1", hour=171)
        # No hour cannot prove expiry: fails closed for mint.
        with self.assertRaises(W.QbtcWrapError):
            wrap.mint("carol", TX3, 0, 1_000, "vault-carol-1")
        # Burn and transfer run during the pause.
        burn = wrap.burn("alice", 10_000, "alice-l1", hour=110)
        self.assertEqual(burn["release_sats"], 10_000)
        wrap.transfer("bob", "carol", 5_000)
        # Expiry is automatic at hour 172, no vote needed.
        wrap.mint("carol", TX3, 0, 1_000, "vault-carol-1", hour=172)
        self.assertEqual(wrap.balance("carol"), 6_000)
        self.assertTrue(wrap.conservation_check())

    def test_short_attestation_or_unknown_trigger_does_not_declare(self):
        wrap = funded()
        out = wrap.declare_pause("unexplained_vault_spend", 6,
                                 EVIDENCE, hour=100)
        self.assertFalse(out["declared"])
        with self.assertRaises(W.QbtcWrapError):
            wrap.declare_pause("bad_vibes", 11, EVIDENCE, hour=100)
        wrap.mint("carol", TX3, 0, 1_000, "vault-carol-1", hour=100)
        self.assertEqual(wrap.balance("carol"), 1_000)

    def test_malformed_pause_inputs_raise(self):
        wrap = funded()
        with self.assertRaises(W.QbtcWrapError):
            wrap.declare_pause("unexplained_vault_spend", 12,
                               EVIDENCE, hour=100)
        with self.assertRaises(W.QbtcWrapError):
            wrap.declare_pause("unexplained_vault_spend", 7,
                               "not-hex", hour=100)

    def test_extend_and_resume_need_nine_of_eleven(self):
        wrap = funded()
        wrap.declare_pause("ec_break_demonstrated", 7, EVIDENCE,
                           hour=0)
        with self.assertRaises(W.QbtcWrapError):
            wrap.extend_pause(8, EVIDENCE2, hour=10)
        out = wrap.extend_pause(9, EVIDENCE2, hour=10)
        self.assertEqual(out["until_hour"], 144)
        with self.assertRaises(W.QbtcWrapError):
            wrap.resume_pause(8, hour=20)
        # Still paused at hour 100 (past the first 72).
        with self.assertRaises(W.QbtcWrapError):
            wrap.mint("carol", TX3, 0, 1_000, "vault-carol-1", hour=100)
        wrap.resume_pause(9, hour=101)
        wrap.mint("carol", TX3, 0, 1_000, "vault-carol-1", hour=101)
        self.assertEqual(wrap.balance("carol"), 1_000)

    def test_redeclare_over_active_pause_refused(self):
        wrap = funded()
        wrap.declare_pause("pqc_forgery_demonstrated", 11, EVIDENCE,
                           hour=0)
        with self.assertRaises(W.QbtcWrapError):
            wrap.declare_pause("pqc_forgery_demonstrated", 11,
                               EVIDENCE2, hour=10)
        self.assertEqual(wrap.pause_state(hour=10)["until_hour"], 72)


class ForcedExit(unittest.TestCase):
    def test_executable_after_seven_days_not_before(self):
        wrap = funded()
        req = wrap.request_forced_exit("alice", 60_000, "alice-l1",
                                       hour=0)
        self.assertEqual(req["executable_hour"], 168)
        self.assertEqual(wrap.balance("alice"), 40_000)
        self.assertEqual(wrap.escrowed("alice"), 60_000)
        # Escrow still circulates and is still backed.
        self.assertEqual(wrap.circulation(), 150_000)
        with self.assertRaises(W.QbtcWrapError):
            wrap.execute_forced_exit(req["forced_exit_id"], hour=167)
        out = wrap.execute_forced_exit(req["forced_exit_id"], hour=168)
        self.assertEqual(out["via"], "forced_exit")
        self.assertEqual(out["burned_sats"], 60_000)
        self.assertEqual(out["release_sats"], 60_000)
        self.assertEqual(wrap.circulation(), 90_000)
        self.assertTrue(wrap.conservation_check())
        # Second execution is replay: refused.
        with self.assertRaises(W.QbtcWrapError):
            wrap.execute_forced_exit(req["forced_exit_id"], hour=200)

    def test_forced_exit_never_halts_under_pause(self):
        wrap = funded()
        wrap.declare_pause("unexplained_vault_spend", 7, EVIDENCE,
                           hour=0)
        req = wrap.request_forced_exit("bob", 50_000, "bob-l1", hour=10)
        # Pause extended across the whole window; exit still runs.
        wrap.extend_pause(9, EVIDENCE2, hour=20)
        wrap.extend_pause(9, EVIDENCE3, hour=30)
        out = wrap.execute_forced_exit(req["forced_exit_id"], hour=178)
        self.assertEqual(out["release_sats"], 50_000)
        self.assertTrue(wrap.conservation_check())

    def test_cancel_returns_escrow_owner_only(self):
        wrap = funded()
        req = wrap.request_forced_exit("alice", 60_000, "alice-l1",
                                       hour=0)
        with self.assertRaises(W.QbtcWrapError):
            wrap.cancel_forced_exit(req["forced_exit_id"], "bob")
        out = wrap.cancel_forced_exit(req["forced_exit_id"], "alice")
        self.assertEqual(out["returned_sats"], 60_000)
        self.assertEqual(wrap.balance("alice"), 100_000)
        with self.assertRaises(W.QbtcWrapError):
            wrap.execute_forced_exit(req["forced_exit_id"], hour=168)
        self.assertTrue(wrap.conservation_check())

    def test_forced_exit_under_haircut_uses_burn_rules(self):
        wrap = funded()
        req = wrap.request_forced_exit("alice", 100_000, "alice-l1",
                                       hour=0)
        wrap.record_vault_loss(TX1, 0, 30_000, hour=10)
        # Backing 120_000 / circulation 150_000 at execution.
        out = wrap.execute_forced_exit(req["forced_exit_id"], hour=168)
        self.assertEqual(out["release_sats"], 80_000)
        self.assertEqual(out["haircut_sats"], 20_000)
        self.assertTrue(wrap.conservation_check())

    def test_unknown_forced_exit_refused(self):
        wrap = funded()
        with self.assertRaises(W.QbtcWrapError):
            wrap.execute_forced_exit(999, hour=999)
        with self.assertRaises(W.QbtcWrapError):
            wrap.request_forced_exit("alice", 100_001, "alice-l1",
                                     hour=0)


class ImpairedWrapAndRenewedEvidence(unittest.TestCase):
    """Maintenance fixes, 2026-12-17, both reproduced first.

    (1) Minting 1:1 into a wrap with a recorded vault loss
    transferred value at once: 100,000 sats locked into a
    50%-backed 100,000-sat wrap redeemed for 75,000, the old
    holders gaining 25,000. (2) One anchored evidence hash
    extended the emergency pause indefinitely, although
    DECISIONS.md section 6 requires renewed evidence (the asset
    halt in decisions.py already enforced it).
    """

    def test_mint_refused_while_backing_below_circulation(self):
        wrap = W.QbtcWrap()
        wrap.mint("old", TX1, 0, 100_000, "vault-1", hour=0)
        wrap.record_vault_loss(TX1, 0, 50_000, hour=1)
        with self.assertRaises(W.QbtcWrapError):
            wrap.mint("new", TX2, 0, 100_000, "vault-2", hour=2)
        # State unchanged; the refused evidence is not burned.
        self.assertEqual(wrap.circulation(), 100_000)
        self.assertEqual(wrap.backing(), 50_000)
        self.assertEqual(wrap.balance("new"), 0)
        self.assertTrue(wrap.conservation_check())
        # Exits never halt: the impaired wrap winds down.
        out = wrap.burn("old", 100_000, "old-l1", hour=3)
        self.assertEqual(out["release_sats"], 50_000)
        self.assertEqual(out["haircut_sats"], 50_000)
        self.assertEqual(wrap.circulation(), 0)
        # Nothing impaired circulates: the same evidence mints now.
        out = wrap.mint("new", TX2, 0, 100_000, "vault-2", hour=4)
        self.assertEqual(out["minted_sats"], 100_000)
        self.assertEqual(wrap.redemption_value(100_000), 100_000)
        self.assertTrue(wrap.conservation_check())

    def test_one_sat_loss_also_halts_mint(self):
        wrap = W.QbtcWrap()
        wrap.mint("old", TX1, 0, 10_000, "vault-1", hour=0)
        wrap.record_vault_loss(TX1, 0, 1, hour=1)
        with self.assertRaises(W.QbtcWrapError):
            wrap.mint("new", TX2, 0, 10_000, "vault-2", hour=2)

    def test_extension_needs_renewed_evidence(self):
        wrap = funded()
        wrap.declare_pause("unexplained_vault_spend", 7, EVIDENCE,
                           hour=0)
        # The declaration's own hash cannot extend it.
        with self.assertRaises(W.QbtcWrapError):
            wrap.extend_pause(9, EVIDENCE, hour=10)
        out = wrap.extend_pause(9, EVIDENCE2, hour=10)
        self.assertEqual(out["until_hour"], 144)
        # Neither can any hash already used in the episode (A-B-A).
        for reused in (EVIDENCE, EVIDENCE2):
            with self.assertRaises(W.QbtcWrapError):
                wrap.extend_pause(9, reused, hour=20)
        self.assertEqual(wrap.pause_state(hour=20)["until_hour"], 144)
        out = wrap.extend_pause(9, EVIDENCE3, hour=20)
        self.assertEqual(out["until_hour"], 216)
        self.assertEqual(out["extensions"], 2)


class TestWhitespaceIdentities(unittest.TestCase):
    """Amendment 15: a padded or blank name is not a second identity.

    The perp book (amendment 14) and the derivatives book
    (amendment 11) already refuse this; the wrap keyed balances,
    the fresh-vault-address set and release addresses on the raw
    string, so "alice " held a separate balance and a used vault
    address wearing a trailing space counted as fresh.
    """

    def test_padded_and_blank_owner_refused_at_mint(self):
        wrap = W.QbtcWrap()
        for bad in ("alice ", " alice", " ", ""):
            with self.assertRaises(W.QbtcWrapError):
                wrap.mint(bad, TX1, 0, 100_000, "vault-1", hour=0)
        self.assertEqual(wrap.circulation(), 0)

    def test_padded_vault_address_does_not_recycle_a_used_one(self):
        wrap = funded()
        with self.assertRaises(W.QbtcWrapError):
            wrap.mint("carol", TX3, 0, 10_000, "vault-alice-1 ", hour=0)
        self.assertEqual(wrap.balance("carol"), 0)

    def test_padded_transfer_counterparty_refused(self):
        wrap = funded()
        with self.assertRaises(W.QbtcWrapError):
            wrap.transfer("alice", "bob ", 1_000)
        self.assertEqual(wrap.balance("alice"), 100_000)
        self.assertEqual(wrap.balance("bob"), 50_000)


if __name__ == "__main__":
    unittest.main()
