#!/usr/bin/env python3
"""Cross-book system-wide BTC halt tests (ORACLE_SPEC.md section 7).

One ``decisions.SystemicBtcHalt`` wired into both emulated books
is the single source of truth: a BTC-leg trip in either book
halts minting/opening in both, and rounds or a vote reported to
either lift it for both. Symbol halts stay per book; unwired
books keep a private halt.

Hand literals: BTC US$ 47,500 (4,750,000 cents), +20% print
5,700,000, SPY US$ 680 (68,000), notional US$ 10,000
(1,000,000 cents), clean round spread 99 bps.
"""

import unittest

from prototype import decisions as D
from prototype.mirror_chain import MirrorChain, MirrorChainError
from prototype.perps import PerpEngine, PerpError

BTC = 4_750_000
SPY = 68_000
VALUE = 1_000_000


def wired_pair():
    spot = MirrorChain()
    perp = PerpEngine(systemic_btc_halt=spot.systemic_btc_halt)
    return spot, perp


class CrossBookSystemicHalt(unittest.TestCase):
    def test_spot_btc_trip_halts_perp_opening(self):
        spot, perp = wired_pair()
        pid = spot.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        with self.assertRaises(MirrorChainError):
            spot.mint("bob", "mSPY", "A", VALUE, 5_700_000, SPY)
        self.assertEqual(perp.btc_breaker_halt()["trigger"],
                         "btc_price_move")
        with self.assertRaises(PerpError):
            perp.open("alice", "mSPY", "A", "long", VALUE, 2,
                      BTC, SPY)
        # Exits in the tripping book never consult the halt.
        self.assertGreater(spot.redeem(pid, 100, BTC, SPY), 0)
        spot.conservation_check()
        perp.conservation_check()

    def test_perp_btc_disagreement_halts_spot_minting(self):
        spot, perp = wired_pair()
        perp.open("alice", "mSPY", "A", "long", VALUE, 2, BTC, SPY)
        with self.assertRaises(PerpError):
            perp.open("bob", "mSPY", "A", "short", VALUE, 2,
                      BTC, SPY, btc_spread_bps=101)
        self.assertEqual(spot.btc_breaker_halt()["trigger"],
                         "btc_oracle_disagreement")
        with self.assertRaises(MirrorChainError):
            spot.mint("bob", "mAAPL", "A", VALUE, BTC, 20_000)
        spot.conservation_check()
        perp.conservation_check()

    def test_rounds_reported_to_other_book_lift_for_both(self):
        spot, perp = wired_pair()
        spot.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        with self.assertRaises(MirrorChainError):
            spot.mint("bob", "mSPY", "A", VALUE, 5_700_000, SPY)
        perp.report_btc_oracle_round(99, True)
        # One clean round is not enough, in either book.
        self.assertIsNotNone(spot.btc_breaker_halt())
        perp.report_btc_oracle_round(99, True)
        self.assertIsNone(spot.btc_breaker_halt())
        self.assertIsNone(perp.btc_breaker_halt())
        spot.mint("bob", "mAAPL", "A", VALUE, BTC, 20_000)
        perp.open("alice", "mSPY", "A", "long", VALUE, 2, BTC, SPY)
        spot.conservation_check()
        perp.conservation_check()

    def test_vote_in_other_book_lifts_for_both(self):
        spot, perp = wired_pair()
        perp.open("alice", "mSPY", "A", "long", VALUE, 2, BTC, SPY)
        with self.assertRaises(PerpError):
            perp.open("bob", "mSPY", "A", "short", VALUE, 2,
                      5_700_000, SPY, minute=1_000)
        self.assertFalse(
            spot.lift_btc_breaker_halt(7, 1_060)["lifted"])
        self.assertTrue(
            spot.lift_btc_breaker_halt(7, 1_061)["lifted"])
        self.assertIsNone(perp.btc_breaker_halt())
        perp.open("bob", "mSPY", "A", "short", VALUE, 2, BTC, SPY)
        spot.conservation_check()
        perp.conservation_check()

    def test_unwired_books_keep_private_halts(self):
        spot = MirrorChain()
        perp = PerpEngine()
        spot.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        with self.assertRaises(MirrorChainError):
            spot.mint("bob", "mSPY", "A", VALUE, 5_700_000, SPY)
        self.assertIsNone(perp.btc_breaker_halt())
        perp.open("alice", "mSPY", "A", "long", VALUE, 2, BTC, SPY)
        perp.conservation_check()

    def test_symbol_halt_is_not_shared(self):
        spot, perp = wired_pair()
        spot.mint("alice", "mSPY", "A", VALUE, BTC, SPY)
        with self.assertRaises(MirrorChainError):
            spot.mint("bob", "mSPY", "A", VALUE, BTC, SPY,
                      oracle_spread_bps=101)
        self.assertIsNotNone(spot.breaker_halt("mSPY"))
        self.assertIsNone(perp.breaker_halt("mSPY"))
        self.assertIsNone(perp.btc_breaker_halt())
        perp.open("alice", "mSPY", "A", "long", VALUE, 2, BTC, SPY)
        perp.conservation_check()

    def test_malformed_wiring_refused_by_both_books(self):
        for bad in (object(), {"trigger": "btc_price_move"}, 7):
            with self.assertRaises(MirrorChainError):
                MirrorChain(systemic_btc_halt=bad)
            with self.assertRaises(PerpError):
                PerpEngine(systemic_btc_halt=bad)

    def test_shared_state_rejects_asset_trigger_and_retrip_keeps_clock(self):
        halt = D.SystemicBtcHalt()
        with self.assertRaises(ValueError):
            halt.trip("oracle_disagreement", 1_000)
        self.assertFalse(halt.halted)
        halt.trip("btc_price_move", 1_000)
        halt.report_round(99, True)
        # A re-trip resets the clean count but keeps the
        # original trigger and start minute, so the vote clock
        # cannot be postponed by repeated trips.
        result = halt.trip("btc_oracle_disagreement", 2_000)
        self.assertTrue(result["already_halted"])
        self.assertEqual(halt.record["trigger"], "btc_price_move")
        self.assertEqual(halt.record["since_minute"], 1_000)
        self.assertEqual(halt.record["clean_rounds"], 0)


if __name__ == "__main__":
    unittest.main()
