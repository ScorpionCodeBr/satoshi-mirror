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


EVIDENCE = "ab" * 32
OPERATORS = [f"op{i}" for i in range(1, 12)]


def challenged_proposal(review=True):
    proposal = ListingRegistry().propose(**proposal_kwargs())
    proposal.challenge("carol", 100_00, day=105)
    if review:
        proposal.oracle_diversity_review(day=107)
    return proposal


class TestAdjudication(unittest.TestCase):
    """DECISIONS.md section 7 addendum, hand-computed literals.

    Class B bond US$ 1,000 (alice 600 / bob 400), challenge bond
    US$ 100, proposed day 100, challenge closes day 107.
    """

    def test_fraud_needs_nine_of_eleven(self):
        proposal = challenged_proposal()
        with self.assertRaises(ListingError):
            proposal.adjudicate(day=108, fraud_voters=OPERATORS[:8],
                                evidence_hash=EVIDENCE)
        self.assertIsNone(proposal.outcome)
        self.assertEqual(proposal.payouts, {})
        state = proposal.adjudicate(day=109,
                                    fraud_voters=OPERATORS[:9],
                                    evidence_hash=EVIDENCE)
        self.assertEqual(state["outcome"], "fraud")
        self.assertEqual(state["slashed_cents"], 1_000_00)
        # Challenger's US$ 100 back; contributors get nothing.
        self.assertEqual(state["payouts"], {"carol": 100_00})
        self.assertEqual(state["locked_cents"], 0)

    def test_spam_needs_seven_and_slashes_a_quarter(self):
        proposal = challenged_proposal()
        state = proposal.adjudicate(day=108,
                                    spam_voters=OPERATORS[:7],
                                    evidence_hash=EVIDENCE)
        self.assertEqual(state["outcome"], "spam_or_incomplete")
        self.assertEqual(state["slashed_cents"], 250_00)
        # US$ 750 back pro-rata 60/40, challenger refunded.
        self.assertEqual(state["payouts"],
                         {"alice": 450_00, "bob": 300_00,
                          "carol": 100_00})

    def test_silence_past_deadline_defaults_to_no_slash(self):
        proposal = challenged_proposal()
        with self.assertRaises(ListingError):
            proposal.adjudicate(day=120, spam_voters=OPERATORS[:6],
                                evidence_hash=EVIDENCE)
        state = proposal.adjudicate(day=121,
                                    spam_voters=OPERATORS[:6],
                                    evidence_hash=EVIDENCE)
        self.assertEqual(state["outcome"], "listed")
        self.assertEqual(state["slashed_cents"], 0)
        # First half US$ 500 (300/200) plus failed challenger's
        # US$ 100 pro-rata (60/40); second half stays locked.
        self.assertEqual(state["payouts"],
                         {"alice": 360_00, "bob": 240_00})
        self.assertEqual(state["locked_cents"], 500_00)

    def test_recusal_never_lowers_the_bar(self):
        proposal = challenged_proposal()
        with self.assertRaises(ListingError):
            proposal.adjudicate(day=108, fraud_voters=OPERATORS[:8],
                                recused_operators=OPERATORS[8:],
                                evidence_hash=EVIDENCE)
        self.assertIsNone(proposal.outcome)

    def test_conflicted_or_duplicate_ballot_refused(self):
        proposal = challenged_proposal()
        with self.assertRaises(ListingError):
            proposal.adjudicate(day=108,
                                fraud_voters=["alice"] + OPERATORS[:8],
                                evidence_hash=EVIDENCE)
        with self.assertRaises(ListingError):
            proposal.adjudicate(day=108,
                                spam_voters=OPERATORS[:6]
                                + [OPERATORS[0]],
                                evidence_hash=EVIDENCE)
        with self.assertRaises(ListingError):
            proposal.adjudicate(day=108, spam_voters=OPERATORS[:7])
        self.assertIsNone(proposal.outcome)
        self.assertEqual(proposal.payouts, {})

    def test_unchallenged_spam_still_slashes(self):
        proposal = ListingRegistry().propose(**proposal_kwargs())
        state = proposal.adjudicate(day=108,
                                    spam_voters=OPERATORS[:7],
                                    evidence_hash=EVIDENCE)
        self.assertEqual(state["outcome"], "spam_or_incomplete")
        self.assertEqual(state["slashed_cents"], 250_00)
        self.assertEqual(state["payouts"],
                         {"alice": 450_00, "bob": 300_00})


class TestAdversarialMaintenance20261217(unittest.TestCase):
    """Flaws reproduced with numbers before the fix (amendment 4)."""

    def test_one_bad_day_replayed_is_not_thirty_days(self):
        _, proposal = listed_proposal()
        proposal.record_daily_volume(108, 10_00)
        with self.assertRaises(ListingError):
            proposal.record_daily_volume(108, 10_00)
        self.assertIsNone(proposal.state()["delisting_review_day"])
        self.assertTrue(proposal.state()["minting_open"])

    def test_gaps_do_not_bridge_a_consecutive_streak(self):
        _, proposal = listed_proposal()
        for i in range(30):  # 30 readings, 290-day span
            state = proposal.record_daily_volume(108 + i * 10, 10_00)
        self.assertIsNone(state["delisting_review_day"])
        # 29 more truly consecutive bad days after the last one do.
        last = 108 + 29 * 10
        for day in range(last + 1, last + 30):
            state = proposal.record_daily_volume(day, 10_00)
        self.assertEqual(state["delisting_review_day"], last + 29)

    def test_declared_conflicts_cannot_vote_but_may_recuse(self):
        proposal = ListingRegistry().propose(
            **proposal_kwargs(conflicts=("op1", "op2")))
        proposal.oracle_diversity_review(day=107)
        with self.assertRaises(ListingError):
            proposal.adjudicate(day=108, fraud_voters=OPERATORS[:9],
                                evidence_hash=EVIDENCE)
        self.assertIsNone(proposal.outcome)
        # Recused, the remaining 9 can still meet the absolute bar.
        state = proposal.adjudicate(
            day=108, fraud_voters=OPERATORS[2:11],
            recused_operators=OPERATORS[:2], evidence_hash=EVIDENCE)
        self.assertEqual(state["outcome"], "fraud")

    def test_review_after_clean_window_keeps_earned_half(self):
        _, proposal = listed_proposal()  # listed day 107
        proposal.record_source_loss(day=300, sources=[SOURCES[0]])
        state = proposal.release_second_half(day=301)
        self.assertEqual(state["locked_cents"], 0)
        self.assertEqual(sum(state["payouts"].values()), 1_000_00)
        self.assertFalse(state["minting_open"])  # delisting still bites

    def test_direct_adjudication_frees_the_symbol(self):
        registry = ListingRegistry()
        proposal = registry.propose(**proposal_kwargs())
        proposal.adjudicate(day=108, spam_voters=OPERATORS[:7],
                            evidence_hash=EVIDENCE)
        self.assertIsNone(registry.get("mTEST"))
        self.assertEqual(registry.history()[0]["outcome"],
                         "spam_or_incomplete")
        again = registry.propose(**proposal_kwargs(day=200))
        self.assertIsNone(again.outcome)

    def test_respelled_feed_is_the_same_feed(self):
        sources = [dict(SOURCES[0]),
                   {"name": "other", "upstream_feed": "  EXCHANGE-AUCTION ",
                    "public": True}]
        with self.assertRaises(ListingError):
            ListingRegistry().propose(**proposal_kwargs(sources=sources))

    def test_refused_call_leaves_no_clock_trace(self):
        proposal = ListingRegistry().propose(**proposal_kwargs())
        with self.assertRaises(ListingError):
            proposal.challenge("carol", 1, day=106)  # wrong bond
        proposal.challenge("carol", 100_00, day=105)  # still open
        self.assertEqual(proposal.challenges, {"carol": 100_00})

    def test_float_bond_is_refused_before_it_can_crash_settlement(self):
        # Regression (2026-12-25 probe): a float bond passed the
        # sum check, was accepted, and resolve() then died with a
        # raw TypeError inside _allocate mid-settlement. Integer
        # cents throughout means the proposal itself is refused.
        with self.assertRaises(ListingError):
            ListingRegistry().propose(**proposal_kwargs(
                bond_contributors={"alice": 60000.0, "bob": 400_00}))
        with self.assertRaises(ListingError):
            ListingRegistry().propose(**proposal_kwargs(
                bond_contributors={"alice": True, "bob": 999_99}))
        with self.assertRaises(ListingError):
            ListingRegistry().propose(**proposal_kwargs(
                bond_contributors={"alice": "60000", "bob": 400_00}))

    def test_constructor_rejects_non_integer_day_and_volume(self):
        for bad_day in (100.5, "100", True, None):
            with self.assertRaises(ListingError):
                ListingRegistry().propose(**proposal_kwargs(day=bad_day))
        for bad_volume in (2_000_000_00.0, "200000000"):
            with self.assertRaises(ListingError):
                ListingRegistry().propose(**proposal_kwargs(
                    avg_daily_volume_cents=bad_volume))

    def test_conflicts_as_single_string_cannot_bypass_the_guard(self):
        # Regression (2026-12-25 probe): conflicts="op1" was stored
        # as ('o', 'p', '1'), so the declared-conflict guard never
        # matched and op1 supplied a fraud vote that slashed the
        # whole bond. A single string is refused, not char-split.
        with self.assertRaises(ListingError):
            ListingRegistry().propose(**proposal_kwargs(conflicts="op1"))
        proposal = ListingRegistry().propose(
            **proposal_kwargs(conflicts=("op1",)))
        with self.assertRaises(ListingError):
            proposal.adjudicate(
                day=108,
                fraud_voters=[f"op{i}" for i in range(1, 10)],
                evidence_hash="a" * 64)
        self.assertIsNone(proposal.outcome)
        self.assertEqual(proposal.slashed_cents, 0)

    def test_non_mapping_source_and_blank_ticker_symbol_refused(self):
        with self.assertRaises(ListingError):
            ListingRegistry().propose(**proposal_kwargs(
                sources=["exchange-close", dict(SOURCES[1])]))
        with self.assertRaises(ListingError):
            ListingRegistry().propose(**proposal_kwargs(symbol="m "))
        with self.assertRaises(ListingError):
            ListingRegistry().propose(**proposal_kwargs(symbol=123))
        with self.assertRaises(ListingError):
            ListingRegistry().propose(**proposal_kwargs(symbol="mTEST "))

    def test_float_challenge_bond_and_unhashable_voter_refused(self):
        proposal = ListingRegistry().propose(**proposal_kwargs())
        with self.assertRaises(ListingError):
            proposal.challenge("carol", 100_00.0, day=101)
        self.assertEqual(proposal.challenges, {})
        with self.assertRaises(ListingError):
            proposal.adjudicate(day=108, fraud_voters=[["op1"]])
        with self.assertRaises(ListingError):
            proposal.adjudicate(day=108, fraud_voters="op1")


class TestWhitespaceIdentities(unittest.TestCase):
    """Amendment 15: padded/blank names are not second identities.

    Bond payouts, the one-challenge-per-challenger rule and the
    adjudication ballot are all keyed on raw strings, so
    "alice " split a bond payout, challenged twice, and padded
    voter spellings counted as distinct operators toward the
    9-of-11 / 7-of-11 bars.
    """

    def test_padded_and_blank_bond_contributor_refused(self):
        for bad in ("alice ", " alice", " "):
            with self.assertRaises(ListingError):
                ListingRegistry().propose(**proposal_kwargs(
                    bond_contributors={bad: 1_000_00}))

    def test_padded_challenger_cannot_challenge_twice(self):
        proposal = ListingRegistry().propose(**proposal_kwargs())
        proposal.challenge("carol", 100_00, day=101)
        with self.assertRaises(ListingError):
            proposal.challenge("carol ", 100_00, day=102)
        self.assertEqual(list(proposal.challenges), ["carol"])

    def test_padded_voter_spelling_cannot_reach_the_fraud_bar(self):
        # 8 distinct operators wearing 9 spellings: "op1 " is
        # op1 again, not a ninth operator. Without the guard this
        # ballot met the 9-of-11 fraud bar and slashed the bond.
        proposal = challenged_proposal()
        ballot = OPERATORS[:8] + ["op1 "]
        with self.assertRaises(ListingError):
            proposal.adjudicate(day=108, fraud_voters=ballot,
                                evidence_hash=EVIDENCE)
        self.assertIsNone(proposal.outcome)
        self.assertEqual(proposal.payouts, {})


if __name__ == "__main__":
    unittest.main()
