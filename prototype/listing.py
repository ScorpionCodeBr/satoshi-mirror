#!/usr/bin/env python3
"""Emulated Phase 2 listing proposal flow (WHITEPAPER.md section 6.1,
DECISIONS.md section 7, ASSET_REGISTRY.md sections 3-4).

Permissionless proposal, not permissionless listing: anyone may
propose an asset, but no asset lists itself. A proposal must show a
public ticker/ISIN, at least two genuinely independent public price
sources (not two front-ends for the same feed -- ORACLE_SPEC.md
section 2), public corporate-action data, 90-day average daily volume
above the market threshold, and no insider-only pricing. The proposer
posts the class-tiered listing bond (crowdfundable, refunded pro-rata:
50% on listing, 50% after 90 clean days; slashed 100% on fraud, 25%
on spam/incomplete, 0% on a good-faith proposal that does not list).
A 7-day challenge period follows -- a challenger posts 10% of the
listing bond, returned if the challenge succeeds and paid to the
proposer if it fails, so griefing is not free -- then an
oracle-diversity review confirms the sources are independent before
the asset lists. A listed asset whose volume stays below threshold
for 30 consecutive days, or that loses its second independent source,
enters delisting review: minting freezes, redemption never does.

Emulation only, logical day ticks supplied by the caller, integer
cents throughout. Who adjudicates is settled (DECISIONS.md section 7
addendum): the 11 operators judge, conflicted operators recused,
fraud needs 9-of-11 and spam 7-of-11 with anchored evidence, and
silence past 14 days defaults to no slash -- ``adjudicate`` derives
the verdict from named votes and settles the escrow; ``resolve``
remains the escrow settlement given a verdict. Honest limit: votes
are named inputs here, not verified signatures; binding them to
operator keys belongs to the oracle/operator layer. Source
independence is checked over declared upstream feed identities; a
proposer who lies about an upstream feed is exactly the fraud case,
caught by challenge/adjudication, not by this check. No bond here is
real money; nothing touches a chain.
"""

import decisions

CHALLENGE_DAYS = 7
CLEAN_DAYS_FOR_SECOND_HALF = 90
DELISTING_VOLUME_DAYS = 30
DIVERSITY_RECHECK_DAYS = 365

# 90-day average daily volume thresholds (WHITEPAPER.md section 6.1),
# in cents of the market's own currency: US$ 1,000,000/day for
# equities/ETFs, R$ 500,000/day for B3 stocks and FIIs.
VOLUME_THRESHOLD_CENTS = {"equity_etf": 1_000_000_00, "b3": 500_000_00}

OUTCOMES = ("listed", "fraud", "spam_or_incomplete", "good_faith_no_list")


class ListingError(ValueError):
    pass


def _check_person_name(value):
    """A padded or blank name is a second identity, not a name.

    Bond payouts, the one-challenge-per-challenger rule and the
    adjudication ballot are all keyed on the raw string, so
    "alice " split a bond payout across two spellings, challenged
    twice, and a padded voter spelling counted as a distinct
    operator toward the 9-of-11 / 7-of-11 bars (the derivatives
    and perp books closed this in amendments 11 and 14; the
    listing flow still had it). Non-blank, no surrounding
    whitespace, as written.
    """
    return isinstance(value, str) and bool(value.strip()) \
        and value == value.strip()


def _allocate(total_cents, weights):
    """Split total_cents pro-rata by weights, conserving every cent.

    Largest-remainder allocation, ties broken by payee name so the
    split is deterministic and reproducible by any observer.
    """
    if isinstance(total_cents, bool) or not isinstance(total_cents, int) \
            or total_cents < 0 or not weights or any(
                isinstance(w, bool) or not isinstance(w, int) or w <= 0
                for w in weights.values()):
        raise ListingError("allocation needs a non-negative integer total "
                           "and positive integer weights")
    total_weight = sum(weights.values())
    shares = {name: total_cents * w // total_weight
              for name, w in weights.items()}
    remainder = total_cents - sum(shares.values())
    by_fraction = sorted(
        weights,
        key=lambda n: (-(total_cents * weights[n] % total_weight), n))
    for name in by_fraction[:remainder]:
        shares[name] += 1
    return shares


def _check_sources(sources):
    """Validate declared price sources; return the independent count.

    Each source is a dict with name, upstream_feed (the feed it
    republishes, itself if first-party) and public (bool). Two
    front-ends for one feed are one source, however many names they
    wear.
    """
    if not sources:
        raise ListingError("a proposal needs price sources")
    names = set()
    upstreams = set()
    for source in sources:
        if not isinstance(source, dict):
            raise ListingError("each source must be a mapping with a "
                               "name and an upstream_feed identity")
        name = source.get("name")
        upstream = source.get("upstream_feed")
        if not name or not upstream:
            raise ListingError("each source needs a name and an "
                               "upstream_feed identity")
        # Identities, not spellings: " FEED-A " and "feed-a" are
        # one feed wearing two coats of paint.
        name = str(name).strip().casefold()
        upstream = str(upstream).strip().casefold()
        if not name or not upstream:
            raise ListingError("each source needs a name and an "
                               "upstream_feed identity")
        if name in names:
            raise ListingError(f"duplicate source name: {name!r}")
        if not source.get("public"):
            raise ListingError(f"source {name!r} is not public; "
                               "insider-only pricing cannot be mirrored")
        names.add(name)
        upstreams.add(upstream)
    return len(upstreams)


class Proposal:
    """One listing proposal and its bond escrow, in logical days."""

    def __init__(self, symbol, ticker_or_isin, market, asset_class,
                 sources, corporate_action_source, avg_daily_volume_cents,
                 settlement_fix, bond_contributors, day,
                 insider_only_pricing=False, conflicts=()):
        if not isinstance(symbol, str) or symbol != symbol.strip() \
                or not symbol.startswith("m") or len(symbol) < 2 \
                or not symbol[1:].strip():
            raise ListingError(f"symbol must look like m<TICKER>: {symbol!r}")
        if isinstance(day, bool) or not isinstance(day, int):
            raise ListingError("logical day must be an integer")
        if not ticker_or_isin:
            raise ListingError("a public ticker / ISIN is required")
        if market not in VOLUME_THRESHOLD_CENTS:
            raise ListingError(f"unknown market: {market!r}")
        if asset_class not in decisions.CLASSES:
            raise ListingError(f"unknown asset class: {asset_class!r}")
        if insider_only_pricing:
            raise ListingError("insider-only pricing cannot be mirrored")
        if not corporate_action_source:
            raise ListingError("public corporate-action data is required "
                               "(splits and ex-dates, WHITEPAPER 6.1)")
        if not settlement_fix:
            raise ListingError("a settlement fix is required")
        if isinstance(avg_daily_volume_cents, bool) \
                or not isinstance(avg_daily_volume_cents, int):
            raise ListingError(
                "90-day average daily volume must be integer cents")
        if avg_daily_volume_cents < VOLUME_THRESHOLD_CENTS[market]:
            raise ListingError(
                "90-day average daily volume below the "
                f"{market} threshold")
        self.independent_sources = _check_sources(sources)
        if self.independent_sources < 2:
            raise ListingError(
                "at least 2 independent public price sources are "
                "required; two front-ends for the same feed are one")
        bond = decisions.LISTING_BOND_CENTS[asset_class]
        if not isinstance(bond_contributors, dict) \
                or not bond_contributors or any(
                    not _check_person_name(name)
                    or isinstance(v, bool) or not isinstance(v, int)
                    or v <= 0
                    for name, v in bond_contributors.items()):
            raise ListingError("bond contributors must post positive "
                               "integer cent amounts under named payees")
        if isinstance(conflicts, (str, bytes)):
            raise ListingError("conflicts must be a collection of "
                               "operator names, not a single string")
        try:
            conflicts = tuple(conflicts)
        except TypeError:
            raise ListingError("conflicts must be a collection of "
                               "operator names") from None
        if any(not _check_person_name(c) for c in conflicts):
            raise ListingError("conflicts must be a collection of "
                               "operator names")
        if sum(bond_contributors.values()) != bond:
            raise ListingError(
                f"listing bond for class {asset_class} is {bond} cents; "
                f"contributors posted {sum(bond_contributors.values())}")
        self.symbol = symbol
        self.ticker_or_isin = ticker_or_isin
        self.market = market
        self.asset_class = asset_class
        self.sources = [dict(s) for s in sources]
        self.corporate_action_source = corporate_action_source
        self.avg_daily_volume_cents = avg_daily_volume_cents
        self.settlement_fix = settlement_fix
        self.bond_contributors = dict(bond_contributors)
        self.bond_cents = bond
        self.conflicts = tuple(conflicts)
        self.proposed_day = day
        self._last_day = day
        self.challenges = {}          # challenger -> bond cents
        self.diversity_review = None  # {"day":..., "independent": int}
        self.outcome = None
        self.resolved_day = None
        self.payouts = {}             # payee -> cents paid out
        self.slashed_cents = 0        # to treasury
        self.locked_cents = bond      # proposer bond still in escrow
        self.second_half_released = False
        self.delisting_review_day = None
        self._below_threshold_streak = 0
        self._last_volume_day = None

    # -- sequencing -------------------------------------------------
    def _tick(self, day):
        """Validate the logical day without mutating anything.

        A refused call must leave no trace: advancing the clock
        before validation let one bad-bond challenge on day 106
        make the legitimate day-105 challenge "run backwards".
        Callers commit the day with ``_commit_day`` only once
        every check has passed.
        """
        if isinstance(day, bool) or not isinstance(day, int):
            raise ListingError("logical day must be an integer")
        if day < self._last_day:
            raise ListingError("logical days do not run backwards")

    def _commit_day(self, day):
        self._last_day = day

    @property
    def challenge_closes_day(self):
        return self.proposed_day + CHALLENGE_DAYS

    def challenge(self, challenger, bond_cents, day):
        """Contest the proposal inside the 7-day window, bond posted."""
        self._tick(day)
        if self.outcome is not None:
            raise ListingError("proposal already resolved")
        if day >= self.challenge_closes_day:
            raise ListingError("the 7-day challenge period has closed")
        if not _check_person_name(challenger) \
                or challenger in self.challenges:
            raise ListingError("each challenger challenges once")
        if isinstance(bond_cents, bool) or not isinstance(bond_cents, int):
            raise ListingError("challenge bond must be integer cents")
        required = decisions.challenge_bond_cents(self.asset_class)
        if bond_cents != required:
            raise ListingError(
                f"challenge bond is 10% of the listing bond: "
                f"{required} cents")
        self._commit_day(day)
        self.challenges[challenger] = bond_cents

    def oracle_diversity_review(self, day):
        """Confirm source independence after the challenge period.

        Recomputed from the declared sources, never taken on the
        proposer's word; the verdict is recorded with its day so the
        annual re-check (ORACLE_SPEC.md section 2) has an anchor.
        """
        self._tick(day)
        if self.outcome is not None:
            raise ListingError("proposal already resolved")
        if day < self.challenge_closes_day:
            raise ListingError(
                "diversity review follows the 7-day challenge period")
        independent = _check_sources(self.sources)
        if independent < 2:
            raise ListingError("sources are not genuinely independent")
        self._commit_day(day)
        self.diversity_review = {"day": day, "independent": independent}
        return dict(self.diversity_review)

    # -- resolution -------------------------------------------------
    def _pay(self, payee, cents):
        if cents:
            self.payouts[payee] = self.payouts.get(payee, 0) + cents

    def _pay_contributors(self, total_cents):
        for name, cents in _allocate(total_cents,
                                     self.bond_contributors).items():
            self._pay(name, cents)

    def resolve(self, day, outcome, challenge_upheld=None):
        """Settle the escrow under an adjudicated outcome.

        `challenge_upheld` is required whenever a challenge exists and
        must cohere with the outcome: a listing means the challenge
        failed; a fraud/spam finding means it succeeded. A good-faith
        no-list may go either way -- the challenge may have shown an
        honest shortfall, or failed while the proposal still did not
        list for another reason.
        """
        self._tick(day)
        if self.outcome is not None:
            raise ListingError("proposal already resolved")
        if outcome not in OUTCOMES:
            raise ListingError(f"unknown outcome: {outcome!r}")
        if day < self.challenge_closes_day:
            raise ListingError(
                "no resolution inside the 7-day challenge period")
        if self.challenges:
            if challenge_upheld is None:
                raise ListingError(
                    "a challenged proposal resolves with an explicit "
                    "challenge verdict")
            if outcome == "listed" and challenge_upheld:
                raise ListingError(
                    "an upheld challenge cannot end in a listing")
            if outcome in ("fraud", "spam_or_incomplete") \
                    and not challenge_upheld:
                raise ListingError(
                    "a fraud/spam finding means the challenge succeeded")
        elif challenge_upheld is not None:
            raise ListingError("no challenge exists to uphold or reject")
        if outcome == "listed" and self.diversity_review is None:
            raise ListingError(
                "no asset lists without its oracle-diversity review")

        self._commit_day(day)
        challenge_bonds = sum(self.challenges.values())
        if outcome == "listed":
            first_half = self.bond_cents // 2
            self._pay_contributors(first_half)
            self.locked_cents = self.bond_cents - first_half
            # Failed challenges pay the proposer: griefing is not free.
            if challenge_bonds:
                self._pay_contributors(challenge_bonds)
        else:
            slash = decisions.listing_slash_cents(self.asset_class, outcome)
            self.slashed_cents = slash
            self._pay_contributors(self.bond_cents - slash)
            self.locked_cents = 0
            if challenge_bonds:
                if challenge_upheld:
                    for challenger, cents in self.challenges.items():
                        self._pay(challenger, cents)
                else:
                    self._pay_contributors(challenge_bonds)
        self.outcome = outcome
        self.resolved_day = day
        return self.state()

    def adjudicate(self, day, fraud_voters=(), spam_voters=(),
                   recused_operators=(), evidence_hash=None):
        """Derive the verdict from operator votes and settle.

        Voters are named operators; a bond contributor or a
        challenger voting on their own proposal is a conflict
        and the whole ballot is refused, not quietly trimmed.
        Recused operators are named too, so the pool arithmetic
        is auditable. A pending verdict settles nothing and
        mutates nothing. On ``no_slash`` (deadline default or a
        failed challenge) the asset lists if its diversity
        review is done, else it is a good-faith no-list; either
        way the challenge bonds pay the proposer, as a failed
        challenge always did.
        """
        self._tick(day)
        if self.outcome is not None:
            raise ListingError("proposal already resolved")
        if day < self.challenge_closes_day:
            raise ListingError(
                "no adjudication inside the 7-day challenge period")
        for group in (fraud_voters, spam_voters, recused_operators):
            if isinstance(group, (str, bytes)):
                raise ListingError(
                    "voter and recusal lists must be collections of "
                    "operator names, not a single string")
        try:
            fraud_voters = tuple(fraud_voters)
            spam_voters = tuple(spam_voters)
            recused_operators = tuple(recused_operators)
        except TypeError:
            raise ListingError(
                "voter and recusal lists must be collections of "
                "operator names") from None
        if any(not _check_person_name(v)
               for v in fraud_voters + spam_voters + recused_operators):
            raise ListingError(
                "each operator name must be a non-blank string "
                "with no surrounding whitespace")
        ballot = fraud_voters + spam_voters + recused_operators
        if len(set(ballot)) != len(ballot) or not all(ballot):
            raise ListingError(
                "each operator votes or recuses at most once")
        # Declared conflicts (beyond contributor/challenger) may
        # recuse -- that is what recusal is for -- but a vote from
        # one refuses the whole ballot, exactly as a contributor
        # vote does. Stored-but-never-checked was a hole: two
        # declared-conflicted operators could supply the margin
        # of a 9-of-11 fraud confiscation.
        declared = set(self.conflicts) & set(fraud_voters + spam_voters)
        if declared:
            raise ListingError(
                "declared-conflicted operators cannot vote on "
                f"this proposal (recusal is open to them): "
                f"{sorted(declared)}")
        conflicted = (set(self.bond_contributors)
                      | set(self.challenges)) & set(ballot)
        if conflicted:
            raise ListingError(
                "conflicted operators cannot vote or recuse on "
                f"their own proposal: {sorted(conflicted)}")
        try:
            decision = decisions.listing_adjudication_decision(
                len(fraud_voters), len(spam_voters),
                len(recused_operators), evidence_hash,
                day - self.challenge_closes_day)
        except ValueError as exc:
            raise ListingError(str(exc)) from exc
        verdict = decision["verdict"]
        if verdict == "pending":
            raise ListingError(
                "adjudication pending: neither the 9-of-11 fraud "
                "nor the 7-of-11 spam bar is met and the 14-day "
                "deadline has not passed")
        if verdict == "no_slash":
            outcome = ("listed" if self.diversity_review is not None
                       else "good_faith_no_list")
            upheld = False if self.challenges else None
        else:
            outcome = verdict
            upheld = True if self.challenges else None
        # An unchallenged fraud/spam finding still slashes: the
        # operators need no challenger to act on anchored proof.
        return self.resolve(day, outcome, challenge_upheld=upheld)

    def release_second_half(self, day):
        """Refund the locked half after 90 clean days listed.

        Clean means no delisting review was triggered in the window.
        If one was, the half stays locked pending adjudication --
        this module does not invent a cure policy the design has not
        adopted.
        """
        self._tick(day)
        if self.outcome != "listed" or self.second_half_released:
            raise ListingError("no locked second half to release")
        if day < self.resolved_day + CLEAN_DAYS_FOR_SECOND_HALF:
            raise ListingError("90 clean days have not elapsed")
        # Only a review inside the 90-day window breaks "clean".
        # One triggered after the window closed (say day 300 of a
        # day-107 listing) cannot retroactively confiscate a half
        # already earned; delisting still freezes minting.
        if self.delisting_review_day is not None and \
                self.delisting_review_day < \
                self.resolved_day + CLEAN_DAYS_FOR_SECOND_HALF:
            raise ListingError(
                "a delisting review was triggered inside the "
                "90 clean days; the second half stays locked "
                "pending adjudication")
        self._commit_day(day)
        self._pay_contributors(self.locked_cents)
        self.locked_cents = 0
        self.second_half_released = True
        return self.state()

    # -- listed life ------------------------------------------------
    def record_daily_volume(self, day, volume_cents):
        """Feed one day's volume; 30 straight below threshold opens
        a delisting review (ASSET_REGISTRY.md section 4)."""
        self._tick(day)
        if self.outcome != "listed":
            raise ListingError("only a listed asset records volume")
        if isinstance(volume_cents, bool) or \
                not isinstance(volume_cents, int) or volume_cents < 0:
            raise ListingError("volume must be non-negative integer cents")
        if self._last_volume_day is not None and \
                day <= self._last_volume_day:
            raise ListingError(
                "one volume reading per day: replaying one bad day "
                "30 times is not 30 consecutive days")
        self._commit_day(day)
        if volume_cents < VOLUME_THRESHOLD_CENTS[self.market]:
            # Consecutive means consecutive. An unrecorded gap
            # proves nothing about the missing days, so the streak
            # restarts at this reading instead of bridging it
            # (30 readings spaced 10 days apart once opened a
            # review over a 290-day span).
            if self._last_volume_day is not None and \
                    day == self._last_volume_day + 1:
                self._below_threshold_streak += 1
            else:
                self._below_threshold_streak = 1
        else:
            self._below_threshold_streak = 0
        self._last_volume_day = day
        if self._below_threshold_streak >= DELISTING_VOLUME_DAYS \
                and self.delisting_review_day is None:
            self.delisting_review_day = day
        return self.state()

    def record_source_loss(self, day, sources):
        """Re-declare the live sources; dropping below two independent
        ones opens a delisting review the same day."""
        self._tick(day)
        if self.outcome != "listed":
            raise ListingError("only a listed asset records source loss")
        independent = _check_sources(sources)
        self._commit_day(day)
        self.independent_sources = independent
        self.sources = [dict(s) for s in sources]
        if self.independent_sources < 2 \
                and self.delisting_review_day is None:
            self.delisting_review_day = day
        return self.state()

    def diversity_recheck_due_day(self):
        if self.diversity_review is None:
            return None
        return self.diversity_review["day"] + DIVERSITY_RECHECK_DAYS

    def state(self):
        listed = self.outcome == "listed"
        in_review = self.delisting_review_day is not None
        return {
            "symbol": self.symbol,
            "asset_class": self.asset_class,
            "outcome": self.outcome,
            "challenge_closes_day": self.challenge_closes_day,
            "challenges": dict(self.challenges),
            "diversity_review": (dict(self.diversity_review)
                                 if self.diversity_review else None),
            "diversity_recheck_due_day": self.diversity_recheck_due_day(),
            "payouts": dict(self.payouts),
            "slashed_cents": self.slashed_cents,
            "locked_cents": self.locked_cents,
            "delisting_review_day": self.delisting_review_day,
            # Delisting freezes minting, never redemption.
            "minting_open": listed and not in_review,
            "redemption_open": listed,
        }


class ListingRegistry:
    """All proposals, one live proposal or listing per symbol.

    A rejected symbol may be proposed again with a fresh bond; a
    symbol under challenge or already listed may not be proposed
    twice, so two escrows never compete for one name.
    """

    def __init__(self):
        self._live = {}       # symbol -> Proposal (proposed or listed)
        self._history = []    # resolved rejections, in order

    def _sync(self):
        """Move resolved rejections out of the live book.

        A proposal can resolve through its own ``adjudicate`` /
        ``resolve``, not only through this registry; without the
        sync a fraud verdict left the symbol "live" forever and
        no fresh-bond proposal could ever replace it.
        """
        for symbol, proposal in list(self._live.items()):
            if proposal.outcome is not None and \
                    proposal.outcome != "listed":
                del self._live[symbol]
                self._history.append(proposal)

    def propose(self, **kwargs):
        self._sync()
        symbol = kwargs.get("symbol")
        if not isinstance(symbol, str):
            raise ListingError(
                f"symbol must look like m<TICKER>: {symbol!r}")
        if symbol in self._live:
            raise ListingError(
                f"{symbol} already has a live proposal or listing")
        proposal = Proposal(**kwargs)
        self._live[symbol] = proposal
        return proposal

    def resolve(self, symbol, day, outcome, challenge_upheld=None):
        self._sync()
        proposal = self._live.get(symbol)
        if proposal is None:
            raise ListingError(f"no live proposal for {symbol!r}")
        state = proposal.resolve(day, outcome, challenge_upheld)
        self._sync()
        return state

    def adjudicate(self, symbol, day, **kwargs):
        self._sync()
        proposal = self._live.get(symbol)
        if proposal is None:
            raise ListingError(f"no live proposal for {symbol!r}")
        state = proposal.adjudicate(day, **kwargs)
        self._sync()
        return state

    def get(self, symbol):
        self._sync()
        return self._live.get(symbol)

    def listed(self):
        self._sync()
        return sorted(s for s, p in self._live.items()
                      if p.outcome == "listed")

    def history(self):
        self._sync()
        return [{"symbol": p.symbol, "outcome": p.outcome,
                 "resolved_day": p.resolved_day} for p in self._history]
