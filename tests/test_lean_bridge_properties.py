#!/usr/bin/env python3
"""Bridge tests for `formal/SatoshiMirrorInvariants.lean`.

Two kinds of test live here, and the difference matters:

* Arithmetic mirrors (``ArithmeticMirrors``): the original
  seeded loops. They restate each Lean theorem as plain Python
  arithmetic over random inputs. They check the *statement* is
  coherent; they touch no production code, so on their own they
  prove nothing about the engines -- a conservation bug in
  ``qbtc_wrap.py`` would leave them green. They are kept,
  labelled as mirrors, never as verification of the code.
* Production bridges (``QbtcWrapProductionBridge``,
  ``MirrorChainProductionBridge``): seeded operation streams
  driven through the real engines, checked against an oracle
  the test keeps itself -- its own operation log and the
  records the engine returns (release authorisations, position
  fields), never the engine's internal formulas. This is the
  part that can actually fail when the code breaks.

Coverage per theorem:

1. ``frost_quorum_overlap`` -- arithmetic mirror only. The
   threshold rule it states (t = 2n/3 + 1) is a design constant;
   no production function computes an overlap from (n, t).
2. ``qwrap_supply_conservation`` -- production bridge over
   ``QbtcWrap``: mint / transfer / burn / vault loss, with the
   impaired-wrap mint refusal of the 2026-12-17 fix exercised.
3. ``mirror_tranche_conservation`` -- arithmetic mirror only.
   No tranche book exists in the prototype; the theorem is a
   design statement, and this file says so instead of dressing
   an identity up as a code check.
4. ``synthetic_mint_cap`` -- production bridge over
   ``MirrorChain`` long mints: after every accepted mint, debt
   priced from the position's raw fields is at most the
   collateral priced the same way (the Lean conclusion), and
   the position is not liquidatable at its entry prices.
"""

import os
import random
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

import mirror_chain as MC  # noqa: E402
import qbtc_wrap as W  # noqa: E402


class ArithmeticMirrors(unittest.TestCase):
    """The Lean statements restated as arithmetic. Mirrors only."""

    def test_frost_quorum_overlap_5000_cases(self):
        rng = random.Random(20261230_11)
        for _ in range(5_000):
            n = rng.randint(1, 50)
            t = (2 * n) // 3 + 1
            q1 = rng.randint(t, n)
            q2 = rng.randint(t, n)
            overlap = q1 + q2 - n
            self.assertGreater(3 * overlap, n)
            self.assertGreaterEqual(overlap, 1)

    def test_qwrap_supply_and_mirror_tranche_conservation_5000_cases(self):
        rng = random.Random(20261230_12)
        for _ in range(5_000):
            locked = rng.randint(0, 10_000_000_000)
            mint_amt = rng.randint(0, 1_000_000_000)
            burn_amt = rng.randint(0, locked + mint_amt)
            final_locked = locked + mint_amt - burn_amt
            final_qwrap = locked + mint_amt - burn_amt
            self.assertEqual(final_locked, final_qwrap)

            pool = rng.randint(1, 10_000_000_000)
            tranche_a = rng.randint(0, pool)
            tranche_b = pool - tranche_a
            self.assertEqual(tranche_a + tranche_b, pool)

    def test_synthetic_mint_cap_5000_cases(self):
        rng = random.Random(20261230_13)
        for _ in range(5_000):
            collateral = rng.randint(0, 10_000_000_000)
            ratio_bps = rng.randint(10_000, 30_000)
            max_mint = (collateral * 10_000) // ratio_bps
            self.assertLessEqual(max_mint * ratio_bps,
                                 collateral * 10_000)


class QbtcWrapProductionBridge(unittest.TestCase):
    """Drive the real wrap; the oracle is this test's own log."""

    def test_seeded_stream_conserves_against_independent_oracle(self):
        rng = random.Random(20261231_21)
        wrap = W.QbtcWrap()
        owners = ["alice", "bob", "carol", "dora"]
        balances = {o: 0 for o in owners}
        minted = burned = released = locked = 0
        seq = 0
        for _ in range(300):
            action = rng.choice(["mint", "mint", "transfer", "burn"])
            if action == "mint" or all(v == 0 for v in balances.values()):
                owner = rng.choice(owners)
                sats = rng.randint(1, 500_000)
                seq += 1
                wrap.mint(owner, f"{seq:064x}", 0, sats,
                          f"vault-{seq}")
                balances[owner] += sats
                minted += sats
                locked += sats
            elif action == "transfer":
                src = rng.choice([o for o in owners if balances[o] > 0])
                dst = rng.choice([o for o in owners if o != src])
                sats = rng.randint(1, balances[src])
                wrap.transfer(src, dst, sats)
                balances[src] -= sats
                balances[dst] += sats
            else:
                src = rng.choice([o for o in owners if balances[o] > 0])
                sats = rng.randint(1, balances[src])
                auth = wrap.burn(src, sats, f"release-{src}-{seq}")
                # No loss recorded in this stream: a burn releases
                # exactly what it burns, per the returned record.
                self.assertEqual(auth["release_sats"], sats)
                self.assertEqual(auth["haircut_sats"], 0)
                balances[src] -= sats
                burned += sats
                released += auth["release_sats"]
            self.assertEqual(wrap.circulation(), minted - burned)
            self.assertEqual(wrap.backing(), locked - released)
            for o in owners:
                self.assertEqual(wrap.balance(o), balances[o])
            self.assertTrue(wrap.conservation_check())

    def test_vault_loss_refuses_mint_and_haircuts_burns(self):
        wrap = W.QbtcWrap()
        wrap.mint("alice", f"{1:064x}", 0, 100_000, "vault-a")
        wrap.mint("bob", f"{2:064x}", 0, 50_000, "vault-b")
        wrap.record_vault_loss(f"{1:064x}", 0, 60_000)
        # Backing 90,000 < circulation 150,000: minting 1:1 into
        # the impaired wrap is refused (2026-12-17 fix), state
        # unchanged.
        with self.assertRaises(W.QbtcWrapError):
            wrap.mint("carol", f"{3:064x}", 0, 1_000, "vault-c")
        self.assertEqual(wrap.circulation(), 150_000)
        self.assertEqual(wrap.backing(), 90_000)
        # Burns never halt; the release is the pro-rata share
        # judged against the pre-burn circulation, computed here
        # from the test's own numbers: 30,000 * 90,000 / 150,000.
        auth = wrap.burn("alice", 30_000, "release-alice")
        self.assertEqual(auth["release_sats"], 18_000)
        self.assertEqual(auth["haircut_sats"], 12_000)
        self.assertEqual(wrap.circulation(), 120_000)
        self.assertEqual(wrap.backing(), 72_000)
        self.assertTrue(wrap.conservation_check())
        # Burn the wrap empty; with nothing impaired circulating,
        # mint reopens.
        wrap.burn("alice", 70_000, "release-alice-2")
        wrap.burn("bob", 50_000, "release-bob")
        self.assertEqual(wrap.circulation(), 0)
        wrap.mint("carol", f"{3:064x}", 0, 1_000, "vault-c")
        self.assertEqual(wrap.circulation(), 1_000)
        self.assertTrue(wrap.conservation_check())


class MirrorChainProductionBridge(unittest.TestCase):
    """Drive the real chain; debt/collateral from raw fields."""

    def test_seeded_mints_never_open_above_the_lean_cap(self):
        rng = random.Random(20261231_22)
        chain = MC.MirrorChain()
        classes = ["A", "B", "C"]
        for i in range(200):
            asset_class = rng.choice(classes)
            btc = rng.randint(1_000_000, 9_000_000)      # cents
            asset = rng.randint(1_000, 200_000)          # cents
            value = rng.randint(10_000, 5_000_000)       # cents
            # The seeded stream is a corroborated oracle feed:
            # uncorroborated >10% jumps between prints would
            # (correctly) trip the section 5.3 breakers instead.
            pid = chain.mint(f"owner-{i % 5}", f"mB{i}", asset_class,
                             value, btc, asset, corroborated=True,
                             btc_corroborated=True)
            pos = chain.positions[pid]
            # Independent pricing from the position's raw fields:
            # a long's debt is its units at the entry asset price,
            # its collateral is its qBTC at the entry BTC price.
            debt = pos.debt_units * asset
            collateral = pos.collateral * btc
            self.assertIsInstance(debt, Fraction)
            # The Lean conclusion: debt <= collateral.
            self.assertLessEqual(debt, collateral)
            # Stronger, against the decided liquidation lines:
            # collateral / debt >= the class liquidation ratio,
            # so the position is not liquidatable at entry.
            self.assertFalse(chain.liquidatable(pos, btc, asset))
        chain.conservation_check()


if __name__ == "__main__":
    unittest.main()
