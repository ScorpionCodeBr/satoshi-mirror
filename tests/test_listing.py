#!/usr/bin/env python3
"""Emulated listing proposal flow (prototype/listing.py)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))

import decisions  # noqa: E402
import listing  # noqa: E402
from listing import ListingError, ListingRegistry  # noqa: E402

SOURCES = [
    {"name": "exchange-close", "upstream_feed": "exchange-auction",
     "public": True},
    {"name": "vendor-tape", "upstream_feed": "consolidated-tape",
     "public": True},
]


def proposal_kwargs(**overrides):
    kwargs = dict(
        symbol="mTEST", ticker_or_isin="TEST", market="equity_etf",
        asset_class="B", sources=[dict(s) for s in SOURCES],
        corporate_action_source="exchange-actions",
        avg_daily_volume_cents=2_000_000_00, settlement_fix="official close",
        bond_contributors={"alice": 600_00, "bob": 400_00}, day=100)
    kwargs.update(overrides)
    return kwargs


def listed_proposal(registry=None):
    registry = registry or ListingRegistry()
    proposal = registry.propose(**proposal_kwargs())
    proposal.oracle_diversity_review(day=107)
    registry.resolve("mTEST", day=107, outcome="listed")
    return registry, proposal


class TestProposalGate(unittest.TestCase):
    def test_two_front_ends_for_one_feed_are_one_source(self):
        sources = [dict(SOURCES[0]),
                   {"name": "mirror-site", "upstream_feed": "exchange-auction",
                    "public": True}]
        with self.assertRaises(ListingError):
            ListingRegistry().propose(**proposal_kwargs(sources=sources))

    def test_volume_threshold_by_market(self):
        with self.assertRaises(ListingError):
            ListingRegistry().propose(**proposal_kwargs(
                avg_daily_volume_cents=999_999_99))
        # The B3 threshold is R$ 500k/day, in its own currency.
        proposal = ListingRegistry().propose(**proposal_kwargs(
            market="b3", avg_daily_volume_cents=500_000_00))
        self.assertEqual(proposal.symbol, "mTEST")
        with self.assertRaises(ListingError):
            ListingRegistry().propose(**proposal_kwargs(
                market="b3", avg_daily_volume_cents=499_999_99))

    def test_insider_pricing_and_missing_evidence_refused(self):
        for overrides in ({"insider_only_pricing": True},
                          {"ticker_or_isin": ""},
                          {"corporate_action_source": ""},
                          {"settlement_fix": ""},
                          {"sources": [dict(SOURCES[0], public=False),
                                       dict(SOURCES[1])]}):
            with self.assertRaises(ListingError, msg=str(overrides)):
                ListingRegistry().propose(**proposal_kwargs(**overrides))

    def test_bond_must_be_exactly_the_class_tier(self):
        self.assertEqual(decisions.LISTING_BOND_CENTS["B"], 1_000_00)
        for contributors in ({"alice": 999_99}, {"alice": 1_000_01},
                             {"alice": 1_000_00, "bob": 0}, {}):
            with self.assertRaises(ListingError, msg=str(contributors)):
                ListingRegistry().propose(**proposal_kwargs(
                    bond_contributors=contributors))

    def test_one_live_proposal_per_symbol(self):
        registry = ListingRegistry()
        registry.propose(**proposal_kwargs())
        with self.assertRaises(ListingError):
            registry.propose(**proposal_kwargs())


class TestChallengeAndResolution(unittest.TestCase):
    def test_challenge_window_and_bond(self):
        proposal = ListingRegistry().propose(**proposal_kwargs())
        with self.assertRaises(ListingError):  # wrong bond (10% of B)
            proposal.challenge("carol", 99_99, day=101)
        proposal.challenge("carol", 100_00, day=106)
        with self.assertRaises(ListingError):  # window closed at day 107
            proposal.challenge("dave", 100_00, day=107)
        with self.assertRaises(ListingError):  # no early resolution
            proposal.resolve(day=106, outcome="fraud", challenge_upheld=True)

    def test_listing_needs_diversity_review_after_challenge(self):
        registry = ListingRegistry()
        proposal = registry.propose(**proposal_kwargs())
        with self.assertRaises(ListingError):  # review too early
            proposal.oracle_diversity_review(day=106)
        with self.assertRaises(ListingError):  # list without review
            registry.resolve("mTEST", day=107, outcome="listed")
        review = proposal.oracle_diversity_review(day=107)
        self.assertEqual(review["independent"], 2)
        state = registry.resolve("mTEST", day=107, outcome="listed")
        self.assertTrue(state["minting_open"])
        self.assertTrue(state["redemption_open"])
        self.assertEqual(state["diversity_recheck_due_day"], 107 + 365)

    def test_failed_challenge_pays_proposer_and_bond_halves(self):
        registry = ListingRegistry()
        proposal = registry.propose(**proposal_kwargs())
        proposal.challenge("carol", 100_00, day=101)
        proposal.oracle_diversity_review(day=107)
        state = registry.resolve("mTEST", day=107, outcome="listed",
                                 challenge_upheld=False)
        # 50% of the bond back now (pro-rata 60/40) plus carol's bond.
        self.assertEqual(state["payouts"], {"alice": 360_00, "bob": 240_00})
        self.assertEqual(state["locked_cents"], 500_00)
        with self.assertRaises(ListingError):  # 90 clean days not elapsed
            proposal.release_second_half(day=107 + 89)
        state = proposal.release_second_half(day=107 + 90)
        self.assertEqual(state["payouts"], {"alice": 660_00, "bob": 440_00})
        self.assertEqual(state["locked_cents"], 0)

    def test_fraud_slashes_all_and_returns_challenge_bond(self):
        registry = ListingRegistry()
        proposal = registry.propose(**proposal_kwargs())
        proposal.challenge("carol", 100_00, day=101)
        state = registry.resolve("mTEST", day=107, outcome="fraud",
                                 challenge_upheld=True)
        self.assertEqual(state["slashed_cents"], 1_000_00)
        self.assertEqual(state["payouts"], {"carol": 100_00})
        self.assertEqual(state["locked_cents"], 0)
        # A rejected symbol may be proposed again with a fresh bond.
        registry.propose(**proposal_kwargs(day=108))
        self.assertEqual(registry.history(),
                         [{"symbol": "mTEST", "outcome": "fraud",
                           "resolved_day": 107}])

    def test_spam_slashes_quarter_good_faith_slashes_nothing(self):
        registry = ListingRegistry()
        registry.propose(**proposal_kwargs())
        state = registry.resolve("mTEST", day=107,
                                 outcome="spam_or_incomplete")
        self.assertEqual(state["slashed_cents"], 250_00)
        self.assertEqual(state["payouts"], {"alice": 450_00, "bob": 300_00})

        registry = ListingRegistry()
        proposal = registry.propose(**proposal_kwargs())
        proposal.challenge("carol", 100_00, day=101)
        state = registry.resolve("mTEST", day=107,
                                 outcome="good_faith_no_list",
                                 challenge_upheld=True)
        self.assertEqual(state["slashed_cents"], 0)
        self.assertEqual(state["payouts"],
                         {"alice": 600_00, "bob": 400_00, "carol": 100_00})

    def test_verdict_must_cohere_with_outcome(self):
        registry = ListingRegistry()
        proposal = registry.propose(**proposal_kwargs())
        proposal.challenge("carol", 100_00, day=101)
        proposal.oracle_diversity_review(day=107)
        for outcome, upheld in (("listed", True), ("fraud", False),
                                ("listed", None)):
            with self.assertRaises(ListingError, msg=outcome):
                registry.resolve("mTEST", day=107, outcome=outcome,
                                 challenge_upheld=upheld)
        # The failed resolutions changed nothing.
        state = registry.resolve("mTEST", day=107, outcome="listed",
                                 challenge_upheld=False)
        self.assertEqual(state["outcome"], "listed")

    def test_cents_conserved_under_awkward_crowdfund(self):
        contributors = {"a": 333_33, "b": 333_33, "c": 333_34}
        registry = ListingRegistry()
        proposal = registry.propose(**proposal_kwargs(
            bond_contributors=contributors))
        proposal.challenge("carol", 100_00, day=101)
        proposal.oracle_diversity_review(day=107)
        state = registry.resolve("mTEST", day=107, outcome="listed",
                                 challenge_upheld=False)
        paid = sum(state["payouts"].values())
        self.assertEqual(paid + state["locked_cents"] + state["slashed_cents"],
                         1_000_00 + 100_00)
        state = proposal.release_second_half(day=197)
        self.assertEqual(sum(state["payouts"].values()), 1_100_00)


class TestListedLife(unittest.TestCase):
    def test_thirty_below_threshold_days_open_delisting_review(self):
        _, proposal = listed_proposal()
        day = 108
        for _ in range(29):
            state = proposal.record_daily_volume(day, 10_00)
            day += 1
        self.assertIsNone(state["delisting_review_day"])
        # One healthy day resets the streak: it must be consecutive.
        proposal.record_daily_volume(day, 2_000_000_00)
        day += 1
        for _ in range(30):
            state = proposal.record_daily_volume(day, 10_00)
            day += 1
        self.assertIsNotNone(state["delisting_review_day"])
        # Delisting freezes minting, never redemption.
        self.assertFalse(state["minting_open"])
        self.assertTrue(state["redemption_open"])
        # And the locked half no longer releases on schedule.
        with self.assertRaises(ListingError):
            proposal.release_second_half(day=107 + 90 + 100)

    def test_source_loss_opens_delisting_review_same_day(self):
        _, proposal = listed_proposal()
        state = proposal.record_source_loss(day=120, sources=[SOURCES[0]])
        self.assertEqual(state["delisting_review_day"], 120)
        self.assertFalse(state["minting_open"])
        self.assertTrue(state["redemption_open"])

    def test_days_do_not_run_backwards(self):
        proposal = ListingRegistry().propose(**proposal_kwargs())
        proposal.challenge("carol", 100_00, day=105)
        with self.assertRaises(ListingError):
            proposal.challenge("dave", 100_00, day=104)


if __name__ == "__main__":
    unittest.main()
