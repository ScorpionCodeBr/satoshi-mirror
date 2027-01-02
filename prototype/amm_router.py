#!/usr/bin/env python3
"""Emulated multi-tier routing across same-asset range pools.

Phase 2 slice after the fee tiers in ``amm_ranges.py``: once
one asset can have pools at several fee tiers (1/5/30/100
bps), a trader should not have to guess which pool is best
for a given size. A small trade belongs in the cheapest
tier; a large one may do better split across tiers, paying
a dearer fee on part of the size to buy shallower price
impact -- and a split can even stay inside the 1% depeg
guard on every leg where any single pool would breach it.
This module makes that comparison measurable instead of
argued, the same way ``amm_ranges.py`` made ranges vs
auto-recentring measurable.

``TierRouter`` holds one ``RangePool`` per tier for a single
symbol, all created against the same oracle price.
``quote`` evaluates, without mutating anything:

- every single pool, whole size;
- every pair split at a coarse grid of fractions
  (``split_steps`` equal steps, endpoints excluded -- those
  are the single-pool candidates);
- an equal split across every subset of three or more live
  pools (there are at most four tiers, so this is cheap; an
  empty or dust tier must not poison the equal split of the
  funded ones -- with only the all-pools split tried, a
  three-way route inside the depeg guard was reported as
  "no route" the moment a fourth, unusable tier existed).

A leg is eligible only if its pool is not halted, quotes
successfully, and passes the same depeg guard ``swap``
enforces (post-trade deviation within the caller's budget,
or no worse than before -- corrective arbitrage is never
refused). The winner is the highest total output; ties go
to fewer legs, then lower total fee, then lower tiers, so
the choice is deterministic. The quote also reports the
best single-pool output and the split gain over it (zero
when a single pool wins), and why each refused tier was
refused, so "no route" is explained, not silent.

``swap`` executes the quoted legs atomically: every leg
must deliver at least its quoted output, and any failure
restores every pool byte-for-byte (positions, reserves,
fees owed, halt state) before the error propagates -- a
half-executed route never exists. ``update_oracle``
broadcasts one oracle update to every tier so the pools
cannot drift onto different oracle prices through the
router; each pool's section 5.3 breaker still decides for
itself, and an accepted update never lifts a latched halt.
``report_oracle_round`` and ``lift_breaker_halt`` broadcast
the halt-lifting inputs the same way (two consecutive clean
rounds, or a 7-of-11 vote after more than 1 hour); each
tier's halt record still lifts on its own count.

Honest limits -- emulation, not deployment: the split
search is a coarse grid over pairs (at most
``MAX_SPLIT_STEPS`` steps, amendment 18) plus equal splits,
not a proven-optimal continuous allocation across all
tiers (a finer optimiser can only improve on the quoted
output, never invalidate it); pools are independent, so
leg quotes compose exactly, but there is no cross-asset
routing here (``amm_testnet.py`` owns two-hop), no MEV or
ordering model, no rollup/token contracts, throwaway
amounts only. Which tiers an asset actually launches at
remains a launch parameter not decided here.
"""

import copy
from dataclasses import dataclass
from itertools import combinations

from amm import (DEFAULT_MAX_DEVIATION_BPS, PROTOCOL_MAX_DEVIATION_BPS,
                 AmmError, _depeg_guard_refuses, _require_int)
from amm_ranges import RangePool

# Declared cap on the pair-split grid (maintenance amendment 18,
# 2027-01-02): split_steps was judged only from below (minimum
# 2), so a caller's grid grew without bound -- measured before
# this cap, 20 steps quoted in ~0.18 s, 200 in ~1.3 s, 2,000
# in ~10.8 s and 20,000 in ~87.8 s, every grid returning the
# SAME best route for the same book (the extra fractions only
# re-quote legs the coarser grid already priced). Uncapped is
# not flexible, it is unbounded (the bulletin board's rule).
# 100 steps is a 1%-of-size grid, five times the default 20,
# judged in quote() before any leg is evaluated, so swap() --
# which quotes first, before any mutation -- is covered too.
MAX_SPLIT_STEPS = 100


@dataclass(frozen=True)
class RouteLeg:
    fee_tier_bps: int
    amount_in: int
    quote: object  # RangeQuote for this leg


@dataclass(frozen=True)
class RouteQuote:
    direction: str            # "q_to_m" or "m_to_q"
    amount_in: int
    legs: tuple               # RouteLeg, ascending tier
    amount_out: int
    total_fee: int
    best_single_tier_bps: int  # None if no single pool was eligible
    best_single_out: int       # 0 if no single pool was eligible
    split_gain: int            # amount_out - best_single_out, >= 0
    refused: tuple             # (tier_bps, reason) per refused pool


class TierRouter:
    """Best-route quotes/execution across one asset's tier pools."""

    def __init__(self, pools):
        pools = list(pools)
        if not pools:
            raise AmmError("router needs at least one pool")
        for pool in pools:
            if not isinstance(pool, RangePool):
                raise AmmError(f"not a RangePool: {pool!r}")
        symbols = {p.symbol for p in pools}
        if len(symbols) != 1:
            raise AmmError(
                f"router pools must share one symbol, got {symbols}")
        tiers = [p.fee_tier_bps for p in pools]
        if len(set(tiers)) != len(tiers):
            raise AmmError(f"duplicate fee tier in {sorted(tiers)}")
        oracle_prices = {p.oracle_price for p in pools}
        if len(oracle_prices) != 1:
            raise AmmError(
                "router pools must start on one oracle price, "
                f"got {sorted(oracle_prices)}")
        self.symbol = pools[0].symbol
        self._pools = {p.fee_tier_bps: p for p in pools}

    @property
    def tiers(self):
        return tuple(sorted(self._pools))

    def pool(self, fee_tier_bps):
        _require_int(fee_tier_bps, "fee_tier_bps")  # True is not 1 bps
        try:
            return self._pools[fee_tier_bps]
        except KeyError:
            raise AmmError(
                f"no {fee_tier_bps} bps pool for {self.symbol}") from None

    def update_oracle(self, new_sqrt_price, corroborated=False,
                      minute=None, oracle_spread_bps=None,
                      fix_delay_minutes=None,
                      fix_window_minutes=None,
                      btc_usd_cents=None, btc_corroborated=False,
                      btc_spread_bps=None):
        """Broadcast an oracle update; returns {tier: accepted}.

        All three section 5.3 triggers broadcast with the
        update (disagreement and settlement-fix inputs
        included), so every tier latches on the same report.
        Malformed or half-reported inputs raise ``AmmError``
        before any tier mutates (the first pool refuses the
        same inputs every tier would). An accepted update
        never lifts a latched halt -- see
        ``report_oracle_round`` / ``lift_breaker_halt``.
        """
        return {
            tier: self._pools[tier].update_oracle(
                new_sqrt_price, corroborated=corroborated,
                minute=minute,
                oracle_spread_bps=oracle_spread_bps,
                fix_delay_minutes=fix_delay_minutes,
                fix_window_minutes=fix_window_minutes,
                btc_usd_cents=btc_usd_cents,
                btc_corroborated=btc_corroborated,
                btc_spread_bps=btc_spread_bps)
            for tier in self.tiers
        }

    def report_oracle_round(self, spread_bps, corroborated):
        """Broadcast one oracle round; returns {tier: result}.

        Two consecutive clean rounds (spread strictly under
        100 bps, second source corroborating) lift each
        tier's latched halt; malformed inputs raise
        ``AmmError`` before any tier mutates (the first pool
        refuses the same inputs every tier would).
        """
        return {
            tier: self._pools[tier].report_oracle_round(
                spread_bps, corroborated)
            for tier in self.tiers
        }

    def lift_breaker_halt(self, attesting_operators, minute):
        """Broadcast a 7-of-11 vote lift; returns {tier: result}."""
        return {
            tier: self._pools[tier].lift_breaker_halt(
                attesting_operators, minute)
            for tier in self.tiers
        }

    def _broadcast_btc(self, method, *args):
        # Tiers wired to one shared systemic halt must see
        # one round/vote, not one per tier: a broadcast clean
        # round counted per tier would lift the halt on a
        # single round. Tiers sharing a state report the
        # first tier's result.
        results, seen = {}, {}
        for tier in self.tiers:
            pool = self._pools[tier]
            key = id(pool.systemic_btc_halt)
            if key not in seen:
                seen[key] = getattr(pool, method)(*args)
            results[tier] = seen[key]
        return results

    def report_btc_oracle_round(self, spread_bps, corroborated):
        """Broadcast one BTC round; returns {tier: result}.

        Deduplicated per shared systemic halt (see
        ``_broadcast_btc``): two broadcasts of clean rounds
        lift, never one broadcast counted per tier.
        """
        return self._broadcast_btc(
            "report_btc_oracle_round", spread_bps, corroborated)

    def lift_btc_breaker_halt(self, attesting_operators, minute):
        """Broadcast a BTC 7-of-11 vote lift; {tier: result}."""
        return self._broadcast_btc(
            "lift_btc_breaker_halt", attesting_operators, minute)

    # -- quoting -----------------------------------------------------

    def _leg_quote(self, pool, direction, amount_in, max_deviation_bps):
        """(quote, None) if eligible, else (None, refusal reason)."""
        if pool.halted:
            return None, f"halted: {pool.halt_reason}"
        try:
            quote = pool.quote(direction, amount_in)
        except AmmError as exc:
            return None, str(exc)
        # Signed guard shared with amm.py (2026-12-18): a leg
        # that flips the peg to the other side beyond the cap
        # is ineligible here exactly as swap() refuses it, so
        # the router never quotes a leg execution would reject.
        after = abs(quote.deviation_after_bps)
        if _depeg_guard_refuses(pool.deviation_bps(),
                                quote.deviation_after_bps,
                                max_deviation_bps):
            return None, (
                f"depeg guard: post-trade deviation "
                f"{float(after):.1f} bps exceeds "
                f"{max_deviation_bps} bps and worsens the peg")
        return quote, None

    def quote(self, direction, amount_in,
              max_deviation_bps=DEFAULT_MAX_DEVIATION_BPS,
              split_steps=20):
        if direction not in ("q_to_m", "m_to_q"):
            raise AmmError(f"bad direction {direction!r}")
        _require_int(amount_in, "amount_in")
        _require_int(max_deviation_bps, "max_deviation_bps", minimum=0)
        _require_int(split_steps, "split_steps", minimum=2)
        if split_steps > MAX_SPLIT_STEPS:
            raise AmmError(
                f"split_steps {split_steps} exceeds the declared "
                f"cap of {MAX_SPLIT_STEPS} (a 1%-of-size grid, "
                "five times the default); a finer grid only "
                "re-quotes legs a coarser one already priced")
        # Caller limit only tightens the protocol cap (amm.py); the
        # quote must never promise a leg execution would refuse.
        max_deviation_bps = min(max_deviation_bps,
                                PROTOCOL_MAX_DEVIATION_BPS)

        candidates = []   # (legs tuple of RouteLeg)
        refused = {}
        singles = {}
        for tier in self.tiers:
            quote, reason = self._leg_quote(
                self._pools[tier], direction, amount_in,
                max_deviation_bps)
            if quote is None:
                refused[tier] = reason
            else:
                leg = RouteLeg(tier, amount_in, quote)
                singles[tier] = leg
                candidates.append((leg,))

        def try_split(parts):
            """parts: [(tier, amount)] with every amount > 0."""
            legs = []
            for tier, part in parts:
                quote, _ = self._leg_quote(
                    self._pools[tier], direction, part,
                    max_deviation_bps)
                if quote is None:
                    return
                legs.append(RouteLeg(tier, part, quote))
            candidates.append(tuple(legs))

        live_tiers = [t for t in self.tiers
                       if not self._pools[t].halted]
        for tier_a, tier_b in combinations(live_tiers, 2):
            seen = set()
            for step in range(1, split_steps):
                part_a = amount_in * step // split_steps
                part_b = amount_in - part_a
                if part_a <= 0 or part_b <= 0 \
                        or (part_a, part_b) in seen:
                    continue
                seen.add((part_a, part_b))
                try_split([(tier_a, part_a), (tier_b, part_b)])
        # Equal split per subset of 3+ live tiers, not only
        # all of them: try_split drops a candidate whole when
        # any leg is ineligible, so one empty/dust/exhausted
        # tier used to erase the funded tiers' equal split.
        for size in range(3, len(live_tiers) + 1):
            for subset in combinations(live_tiers, size):
                base, extra = divmod(amount_in, size)
                parts = [(tier, base + (1 if i < extra else 0))
                         for i, tier in enumerate(subset)]
                if all(part > 0 for _, part in parts):
                    try_split(parts)

        if not candidates:
            detail = "; ".join(
                f"{tier} bps: {refused[tier]}" for tier in self.tiers
                if tier in refused)
            raise AmmError(
                f"no route for {amount_in} {direction} on "
                f"{self.symbol} ({detail})")

        def rank(legs):
            return (
                sum(leg.quote.amount_out for leg in legs),
                -len(legs),
                -sum(leg.quote.fee for leg in legs),
                tuple(-leg.fee_tier_bps for leg in legs),
            )

        best = max(candidates, key=rank)
        best_single = max(
            singles.values(),
            key=lambda leg: (leg.quote.amount_out, -leg.quote.fee,
                             -leg.fee_tier_bps),
            default=None)
        amount_out = sum(leg.quote.amount_out for leg in best)
        return RouteQuote(
            direction=direction,
            amount_in=amount_in,
            legs=tuple(sorted(best, key=lambda leg: leg.fee_tier_bps)),
            amount_out=amount_out,
            total_fee=sum(leg.quote.fee for leg in best),
            best_single_tier_bps=(
                best_single.fee_tier_bps if best_single else None),
            best_single_out=(
                best_single.quote.amount_out if best_single else 0),
            split_gain=amount_out - (
                best_single.quote.amount_out if best_single else 0),
            refused=tuple((tier, refused[tier]) for tier in self.tiers
                          if tier in refused),
        )

    # -- execution ---------------------------------------------------

    def swap(self, direction, amount_in, min_out=1,
             max_deviation_bps=DEFAULT_MAX_DEVIATION_BPS,
             split_steps=20):
        """Execute the best route atomically; returns RouteQuote."""
        _require_int(min_out, "min_out")
        route = self.quote(
            direction, amount_in,
            max_deviation_bps=max_deviation_bps,
            split_steps=split_steps)
        if route.amount_out < min_out:
            raise AmmError(
                f"slippage: {route.amount_out} out is below "
                f"min_out {min_out}")
        snapshots = {tier: copy.deepcopy(pool.__dict__)
                     for tier, pool in self._pools.items()}
        # Rollback must not decouple a pool from the shared
        # systemic halt state: restore the same object, not
        # the deep copy (a swap never trips it, so its record
        # cannot have moved during the route).
        for tier, pool in self._pools.items():
            snapshots[tier]["_systemic_btc_halt"] = \
                pool.systemic_btc_halt
        try:
            for leg in route.legs:
                executed = self._pools[leg.fee_tier_bps].swap(
                    direction, leg.amount_in,
                    min_out=leg.quote.amount_out,
                    max_deviation_bps=max_deviation_bps)
                if executed.amount_out != leg.quote.amount_out:
                    raise AmmError(
                        "leg executed away from its quote "
                        f"({executed.amount_out} != "
                        f"{leg.quote.amount_out}); route rolled back")
        except Exception:
            for tier, pool in self._pools.items():
                pool.__dict__.clear()
                pool.__dict__.update(snapshots[tier])
            raise
        return route
