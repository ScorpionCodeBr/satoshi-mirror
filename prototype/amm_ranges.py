#!/usr/bin/env python3
"""Emulated per-LP range positions for the mASSET/qBTC AMM.

Phase 2 slice after ``amm.py`` (ROADMAP.md "per-LP AMM
ranges"): the shared-range, auto-recentring pool of ``amm.py``
answers "what does the documented design do"; this module
emulates the alternative the whitepaper leaves open --
LP-chosen concentrated-liquidity ranges (the Uniswap v3
shape) -- so the two can be compared on the same fee, depeg
guard and circuit-breaker rules instead of argued about.

Model, in exact Fraction arithmetic (no floats near money):
price is quoted through its square root ``s`` (qBTC per
mASSET is ``s**2``), supplied by callers as int/Fraction so
every amount stays rational. A position is
``(owner, s_lower, s_upper, liquidity L)`` and holds, at
spot ``s``:

- ``s <= s_lower``: all mASSET, ``x = L*(1/s_lower - 1/s_upper)``;
- ``s >= s_upper``: all qBTC, ``y = L*(s_upper - s_lower)``;
- between: ``x = L*(1/s - 1/s_upper)``, ``y = L*(s - s_lower)``.

Only positions whose range contains the spot are *active*:
they alone supply swap depth and earn the LP fee share,
pro-rata by ``L`` over each swap step. A position the price
has left earns nothing and sits single-sided until the price
returns or the owner withdraws -- that asymmetry (narrow
range = more fees per unit capital while in range, zero
while out, full conversion at the boundary) is exactly what
auto-recentring in ``amm.py`` trades away, and it is now
measurable. Swaps walk boundary to boundary; crossing a
stretch with no active liquidity moves the price to the next
boundary for free (the v3 gap behaviour, kept honest rather
than papered over), and running out of boundaries refuses
the whole swap with state unchanged.

Fee tiers and tick grid (the v3 pairing, emulated): a pool is
created at one fee tier -- 1, 5 (the documented 0.05%
default), 30 or 100 bps -- and the tier fixes the tick
spacing (1/10/50/200 grid units, coarser for dearer tiers
-- 50 where v3 uses 60, so the linear grid divides a unit
sqrt price exactly instead of stranding integer bounds
off-grid,
so a high-fee pool cannot be sliced into dust ranges).
Position bounds must sit on the grid: exact multiples of
``spacing / 10000`` in sqrt price. That grid is linear in
sqrt price, not v3's logarithmic ``1.0001**tick`` -- the
log grid's sqrt bounds are irrational and this module keeps
every amount an exact Fraction; the linear grid preserves
the property that matters here (bounds are discrete,
tier-coarsened, and snappable) and the difference is a
recorded emulation limit, not a hidden one. ``snap_down`` /
``snap_up`` map a desired bound to the nearest grid point
so an LP widens, never narrows, by rounding. The tier is a
pool-creation parameter for comparison; which tier any
asset launches at is not decided here.

Rules carried over unchanged from ``amm.py``: swap fee
rounded up, split 80% to (active) LPs / 20% to the insurance
accumulator (the skim is 20% of the exact pre-ceil fee with
the sub-unit residue carried per input token, so slicing a
swap cannot floor the insurance share to zero); the 1%
depeg guard is a protocol cap -- the caller's
``max_deviation_bps`` may only tighten it, never loosen it
-- refusing trades that push the price further from the
oracle while always allowing corrective arbitrage; the section 5.3 circuit breaker
latches a halt on any of its three triggers -- an
uncorroborated >10% oracle move, oracle disagreement
over 1% (exactly 100 bps passes), or a settlement fix
unpublished beyond its declared window (exactly at the
window's end passes; corroboration overrides only the
price move) -- trading and deposits stop, withdrawal
never does -- and
the halt lifts only after two consecutive clean oracle
rounds reported through ``report_oracle_round`` (spread
strictly under 100 bps with a second source
corroborating) or a 7-of-11 vote through
``lift_breaker_halt`` once the halt has lasted strictly
more than 60 minutes, exactly as in ``amm.py`` (judges in
``decisions.py``). An accepted oracle update while halted
moves the oracle price but never lifts the halt and never
counts as a clean round. One rule deliberately differs: a
corroborated oracle move does NOT recentre anything -- LP
ranges are the LPs' choice, the spot only moves by trading,
and a pool whose ranges no longer cover the oracle simply
has no depth there until someone adds it. Deposits are
rounded up to integer minor units and swap output floored,
so rounding favours the pool; fee claims accumulate as exact
Fractions and collect floored, the sub-unit remainder
staying owed.

Honest limits -- emulation, not deployment: one pool, the
tick grid is linear in sqrt price (not v3's log grid; see
above), fee tiers are per-pool creation parameters
(routing across tiers lives in ``amm_router.py``), no
rollup/token contracts/MEV model, no
timestamps (TWAP and breaker windows are caller inputs),
insurance collection has no authorisation model, positions
are not transferable/NFTs, throwaway amounts only.
"""

import re
from dataclasses import dataclass, field
from fractions import Fraction

from amm import (
    BPS,
    CIRCUIT_BREAKER_BPS,
    DEFAULT_MAX_DEVIATION_BPS,
    PROTOCOL_MAX_DEVIATION_BPS,
    SWAP_FEE_BPS,
    AmmError,
    BreakerHaltMixin,
    _depeg_guard_refuses,
    _deviation_bps,
    _effective_max_deviation_bps,
    _insurance_skim,
    _require_int,
    _require_price,
)

# fullmatch below: "$" would also accept a trailing newline,
# respelling one asset as a second pool identity.
_SYMBOL = re.compile(r"m[A-Z0-9]{2,12}")

# Fee tier (bps) -> tick spacing in grid units, the v3
# pairing: dearer tiers get coarser grids.
FEE_TIERS = {1: 1, 5: 10, 30: 50, 100: 200}
GRID_UNIT = Fraction(1, 10_000)  # sqrt-price grid quantum


def _require_sqrt(value, label):
    return _require_price(value, label)


def _ceil(frac):
    return -(-frac.numerator // frac.denominator)


def _floor(frac):
    return frac.numerator // frac.denominator


@dataclass
class Position:
    position_id: int
    owner: str
    sqrt_lower: Fraction
    sqrt_upper: Fraction
    liquidity: int
    fees_owed_m: Fraction = Fraction(0)
    fees_owed_q: Fraction = Fraction(0)

    def amounts_at(self, sqrt_price):
        """Exact (m, q) principal this position holds at a spot."""
        s = sqrt_price
        lo, hi, liq = self.sqrt_lower, self.sqrt_upper, self.liquidity
        if s <= lo:
            return liq * (1 / lo - 1 / hi), Fraction(0)
        if s >= hi:
            return Fraction(0), liq * (hi - lo)
        return liq * (1 / s - 1 / hi), liq * (s - lo)

    def is_active(self, sqrt_price):
        return self.sqrt_lower <= sqrt_price < self.sqrt_upper


@dataclass(frozen=True)
class RangeQuote:
    direction: str            # "q_to_m" or "m_to_q"
    amount_in: int
    fee: int
    insurance_fee: int
    lp_fee: int
    amount_out: int
    price_before: Fraction    # qBTC per mASSET, marginal
    price_after: Fraction
    deviation_after_bps: Fraction
    boundaries_crossed: int
    fee_tier_bps: int = SWAP_FEE_BPS
    # Internal execution plan: (sqrt_after, net_consumed,
    # active position ids) per step, for fee attribution.
    insurance_residue_after: Fraction = Fraction(0)
    _steps: tuple = field(default=(), repr=False, compare=False)
    _sqrt_after: Fraction = field(default=Fraction(0), repr=False,
                                   compare=False)


class RangePool(BreakerHaltMixin):
    """One mASSET/qBTC pool of per-LP range positions."""

    def __init__(self, symbol, oracle_sqrt_price,
                 fee_tier_bps=SWAP_FEE_BPS,
                 systemic_btc_halt=None):
        if not isinstance(symbol, str) or not _SYMBOL.fullmatch(symbol):
            raise AmmError(f"bad asset symbol {symbol!r}")
        # int only: 5.0 and Fraction(5) are "in" FEE_TIERS by
        # equality, but a float tier took deposits and then
        # crashed every quote inside the exact skim arithmetic.
        if isinstance(fee_tier_bps, bool) \
                or not isinstance(fee_tier_bps, int) \
                or fee_tier_bps not in FEE_TIERS:
            raise AmmError(
                f"fee tier must be one of {sorted(FEE_TIERS)} bps, "
                f"got {fee_tier_bps!r}")
        self.symbol = symbol
        self.fee_tier_bps = fee_tier_bps
        self._oracle_sqrt = _require_sqrt(
            oracle_sqrt_price, "oracle sqrt price")
        self._sqrt_price = self._oracle_sqrt
        self.positions = {}
        self._next_id = 1
        self.reserve_m = 0
        self.reserve_q = 0
        self.insurance_m = 0
        self.insurance_q = 0
        self._insurance_residue_m = Fraction(0)
        self._insurance_residue_q = Fraction(0)
        self._init_breaker_halt(systemic_btc_halt)

    # -- views -------------------------------------------------------

    @property
    def oracle_price(self):
        return self._oracle_sqrt ** 2

    @property
    def sqrt_price(self):
        return self._sqrt_price

    def spot_price(self):
        return self._sqrt_price ** 2

    def deviation_bps(self):
        return _deviation_bps(self.spot_price(), self.oracle_price)

    @property
    def tick_spacing(self):
        return FEE_TIERS[self.fee_tier_bps]

    @property
    def grid_step(self):
        """Smallest allowed distance between sqrt bounds."""
        return self.tick_spacing * GRID_UNIT

    def on_grid(self, sqrt_value):
        value = _require_sqrt(sqrt_value, "sqrt bound")
        return (value / self.grid_step).denominator == 1

    def snap_down(self, sqrt_value):
        """Largest grid point <= value (widen a lower bound)."""
        value = _require_sqrt(sqrt_value, "sqrt bound")
        units = value / self.grid_step
        snapped = (units.numerator // units.denominator) \
            * self.grid_step
        if snapped <= 0:
            raise AmmError(
                f"no positive grid point at or below {value} on "
                f"the {self.fee_tier_bps} bps tier grid "
                f"(step {self.grid_step})")
        return snapped

    def snap_up(self, sqrt_value):
        """Smallest grid point >= value (widen an upper bound)."""
        value = _require_sqrt(sqrt_value, "sqrt bound")
        return _ceil(value / self.grid_step) * self.grid_step

    def active_liquidity(self, sqrt_price=None):
        s = self._sqrt_price if sqrt_price is None \
            else _require_sqrt(sqrt_price, "sqrt price")
        return sum(p.liquidity for p in self.positions.values()
                   if p.is_active(s))

    def _active_at(self, s, up=True):
        # Boundary ownership is direction-aware: at s == upper
        # a position is exhausted going up but fully active
        # coming back down, and vice versa at s == lower.
        if up:
            return [p for p in self.positions.values() if p.is_active(s)]
        return [p for p in self.positions.values()
                if p.sqrt_lower < s <= p.sqrt_upper]

    # -- liquidity ---------------------------------------------------

    @staticmethod
    def _check_owner(owner):
        # Positions are keyed on the raw owner string, so a
        # padded spelling was a second LP identity for the same
        # party and a blank " " was an LP at all (amendments
        # 11/14/15 closed this in the derivatives, perp, AMM,
        # wrap and listing engines; the range pool still had
        # it, reproduced 2027-01-01). Non-blank, no surrounding
        # whitespace, exactly as in amm.py's _check_provider.
        if not isinstance(owner, str) or not owner.strip() \
                or owner != owner.strip():
            raise AmmError(
                "owner must be a non-blank name with no "
                "surrounding whitespace")

    def add_position(self, owner, sqrt_lower, sqrt_upper, liquidity):
        """Open a range position; returns (position_id, m, q owed).

        The deposit is whatever the range holds at the current
        spot -- two-sided in range, single-sided out of it --
        rounded up per side. There is no oracle-ratio test as
        in ``amm.py``: choosing a range away from the oracle
        is the LP's right, and its cost (no fees until the
        price arrives) is the LP's too.
        """
        if self.halted:
            raise AmmError(f"pool halted: {self.halt_reason}")
        self._check_owner(owner)
        lo = _require_sqrt(sqrt_lower, "sqrt_lower")
        hi = _require_sqrt(sqrt_upper, "sqrt_upper")
        if lo >= hi:
            raise AmmError("sqrt_lower must be below sqrt_upper")
        for label, bound in (("sqrt_lower", lo), ("sqrt_upper", hi)):
            if not self.on_grid(bound):
                raise AmmError(
                    f"{label} {bound} is off the "
                    f"{self.fee_tier_bps} bps tier grid "
                    f"(step {self.grid_step}); snap_down/snap_up "
                    "widen to the nearest grid point")
        _require_int(liquidity, "liquidity")
        position = Position(self._next_id, owner, lo, hi, liquidity)
        exact_m, exact_q = position.amounts_at(self._sqrt_price)
        amount_m, amount_q = _ceil(exact_m), _ceil(exact_q)
        self.positions[position.position_id] = position
        self._next_id += 1
        self.reserve_m += amount_m
        self.reserve_q += amount_q
        return position.position_id, amount_m, amount_q

    def _owned(self, owner, position_id):
        # True and 1.0 hash to position 1; an id is an int.
        self._check_owner(owner)
        _require_int(position_id, "position_id")
        position = self.positions.get(position_id)
        if position is None:
            raise AmmError(f"no position {position_id}")
        if position.owner != owner:
            raise AmmError(f"position {position_id} is not {owner}'s")
        return position

    def collect_fees(self, owner, position_id):
        """Pay out accrued LP fees, floored; remainder stays owed."""
        position = self._owned(owner, position_id)
        out_m = _floor(position.fees_owed_m)
        out_q = _floor(position.fees_owed_q)
        if out_m > self.reserve_m or out_q > self.reserve_q:
            raise AmmError("fee claim exceeds reserves (invariant broken)")
        position.fees_owed_m -= out_m
        position.fees_owed_q -= out_q
        self.reserve_m -= out_m
        self.reserve_q -= out_q
        return out_m, out_q

    def remove_position(self, owner, position_id):
        """Close a position: principal at spot plus fees, floored.

        Never halted: exit is always open (section 5.3
        asymmetry), including single-sided out-of-range exits.
        """
        position = self._owned(owner, position_id)
        exact_m, exact_q = position.amounts_at(self._sqrt_price)
        out_m = _floor(exact_m + position.fees_owed_m)
        out_q = _floor(exact_q + position.fees_owed_q)
        if out_m > self.reserve_m or out_q > self.reserve_q:
            raise AmmError("position claim exceeds reserves "
                           "(invariant broken)")
        del self.positions[position_id]
        self.reserve_m -= out_m
        self.reserve_q -= out_q
        return out_m, out_q

    def collect_insurance(self):
        # Carried sub-unit skim residue stays owed to insurance.
        collected = (self.insurance_m, self.insurance_q)
        self.insurance_m = 0
        self.insurance_q = 0
        return collected

    # -- oracle / circuit breaker ------------------------------------

    def update_oracle(self, new_sqrt_price, corroborated=False,
                      minute=None, oracle_spread_bps=None,
                      fix_delay_minutes=None,
                      fix_window_minutes=None,
                      btc_usd_cents=None, btc_corroborated=False,
                      btc_spread_bps=None):
        """Accept an oracle update, or trip the circuit breaker.

        Any section 5.3 trigger latches the halt and keeps
        the last good oracle (returns False): a move over
        10% without corroboration, reported oracle
        disagreement over 1% (exactly 100 bps passes), or a
        settlement fix reported still unpublished beyond its
        declared window (exactly at the window's end
        passes; the two fix inputs together or not at all).
        Corroboration overrides only the price move.
        ``minute`` is the caller's logical
        minute for the vote-lift clock, or None when the
        caller supplied no clock (clean rounds can still lift
        the halt; a vote lift then fails closed). While
        halted, an accepted update still moves the oracle
        price -- section 5.3 halts trading, not oracle
        ingestion -- but it never lifts the halt and never
        counts as a clean round: trading reopens only
        through ``report_oracle_round`` (two consecutive
        clean rounds) or ``lift_breaker_halt`` (7-of-11 after
        more than 1 hour).

        Unlike ``amm.py`` nothing recentres: ranges belong to
        the LPs and the spot moves only by trading, so a
        corroborated jump can leave the pool with no active
        liquidity at the new oracle -- visible in
        ``active_liquidity()``, not hidden by a re-solve.
        """
        new_sqrt = _require_sqrt(new_sqrt_price, "new oracle sqrt price")
        move_bps = abs(_deviation_bps(new_sqrt ** 2, self.oracle_price))
        trips = self._judge_oracle_update(
            move_bps, corroborated, minute,
            oracle_spread_bps=oracle_spread_bps,
            fix_delay_minutes=fix_delay_minutes,
            fix_window_minutes=fix_window_minutes,
            btc_usd_cents=btc_usd_cents,
            btc_corroborated=btc_corroborated,
            btc_spread_bps=btc_spread_bps)
        if trips:
            return self._latch_trips(trips, minute,
                                     btc_usd_cents)
        self._accept_btc_print(btc_usd_cents)
        self._oracle_sqrt = new_sqrt
        return True

    # -- swaps ---------------------------------------------------------

    def quote(self, direction, amount_in):
        if direction not in ("q_to_m", "m_to_q"):
            raise AmmError(f"bad direction {direction!r}")
        _require_int(amount_in, "amount_in")
        if not self.positions:
            raise AmmError("empty pool cannot quote")
        fee = -(-amount_in * self.fee_tier_bps // BPS)  # ceil
        residue = (self._insurance_residue_q if direction == "q_to_m"
                   else self._insurance_residue_m)
        insurance_fee, residue_after = _insurance_skim(
            amount_in, self.fee_tier_bps, residue)
        lp_fee = fee - insurance_fee
        net_in = Fraction(amount_in - fee)
        if net_in <= 0:
            raise AmmError("amount is all fee (dust)")
        up = direction == "q_to_m"  # buying m pushes the price up
        s = self._sqrt_price
        remaining = net_in
        out_exact = Fraction(0)
        steps = []
        crossed = 0
        # Each iteration either consumes the rest, lands on a
        # boundary, or jumps an empty stretch to one; the
        # boundary count bounds the loop.
        for _ in range(2 * len(self.positions) + 2):
            if remaining == 0:
                break
            active = self._active_at(s, up=up)
            liquidity = sum(p.liquidity for p in active)
            bounds = [b for p in self.positions.values()
                      for b in (p.sqrt_lower, p.sqrt_upper)
                      if (b > s if up else b < s)]
            boundary = (min(bounds) if up else max(bounds)) if bounds \
                else None
            if liquidity == 0:
                if boundary is None:
                    raise AmmError(
                        "range exhausted: no liquidity beyond the "
                        "last boundary in that direction")
                # Empty stretch: price jumps to the next
                # boundary consuming nothing (v3 gap behaviour).
                s = boundary
                crossed += 1
                continue
            if up:
                target = s + remaining / liquidity
                if boundary is not None and target > boundary:
                    consumed = liquidity * (boundary - s)
                    out_exact += liquidity * (1 / s - 1 / boundary)
                    s = boundary
                    crossed += 1
                else:
                    consumed = remaining
                    out_exact += liquidity * (1 / s - 1 / target)
                    s = target
            else:
                target = 1 / (1 / s + remaining / liquidity)
                if boundary is not None and target < boundary:
                    consumed = liquidity * (1 / boundary - 1 / s)
                    out_exact += liquidity * (s - boundary)
                    s = boundary
                    crossed += 1
                else:
                    consumed = remaining
                    out_exact += liquidity * (s - target)
                    s = target
            steps.append((consumed,
                          tuple(p.position_id for p in active)))
            remaining -= consumed
        if remaining > 0:
            raise AmmError("range exhausted: swap larger than all "
                           "ranges in that direction")
        amount_out = _floor(out_exact)
        if amount_out <= 0:
            raise AmmError("amount too small to buy one minor unit (dust)")
        reserve_out = self.reserve_m if up else self.reserve_q
        # Strictly over only: landing exactly on the last
        # boundary legitimately buys the whole principal on
        # that side (the curve output never exceeds it, so
        # equality means no fee or dust claim is touched);
        # refusing ">=" made a fully funded range unconsumable
        # to its own documented boundary.
        if amount_out > reserve_out:
            raise AmmError(
                "range exhausted: swap would drain the real reserve")
        price_after = s ** 2
        return RangeQuote(
            direction=direction, amount_in=amount_in, fee=fee,
            insurance_fee=insurance_fee, lp_fee=lp_fee,
            amount_out=amount_out, price_before=self.spot_price(),
            price_after=price_after,
            deviation_after_bps=_deviation_bps(
                price_after, self.oracle_price),
            boundaries_crossed=crossed,
            fee_tier_bps=self.fee_tier_bps,
            insurance_residue_after=residue_after,
            _steps=tuple(steps), _sqrt_after=s)

    def swap(self, direction, amount_in, min_out=1,
             max_deviation_bps=DEFAULT_MAX_DEVIATION_BPS):
        if self.halted:
            raise AmmError(f"pool halted: {self.halt_reason}")
        _require_int(min_out, "min_out")
        limit_bps = _effective_max_deviation_bps(max_deviation_bps)
        quote = self.quote(direction, amount_in)
        if quote.amount_out < min_out:
            raise AmmError(
                f"slippage: {quote.amount_out} out is below "
                f"min_out {min_out}")
        # Signed guard shared with amm.py (2026-12-18): the
        # absolute-value rule let a pool 481.9 bps under the
        # oracle be bought in one swap to 294.4 bps *over* it
        # -- the corrective exemption was a licence to flip
        # the peg. Crossing is allowed only landing in-cap.
        after = abs(quote.deviation_after_bps)
        if _depeg_guard_refuses(self.deviation_bps(),
                                quote.deviation_after_bps,
                                limit_bps):
            raise AmmError(
                f"depeg guard: post-trade deviation "
                f"{float(after):.1f} bps exceeds "
                f"{limit_bps} bps (protocol cap "
                f"{PROTOCOL_MAX_DEVIATION_BPS} bps; caller limit "
                f"{max_deviation_bps} bps can only tighten it) "
                "and worsens the peg; "
                "use the mint/redeem backstop or a smaller size")
        # Attribute the LP fee over steps pro-rata by net input
        # consumed, within a step pro-rata by active liquidity:
        # out-of-range positions earn exactly nothing.
        net_total = sum(consumed for consumed, _ in quote._steps)
        for consumed, active_ids in quote._steps:
            step_fee = Fraction(quote.lp_fee) * consumed / net_total
            step_liquidity = sum(
                self.positions[i].liquidity for i in active_ids)
            for i in active_ids:
                share = step_fee * self.positions[i].liquidity \
                    / step_liquidity
                if direction == "q_to_m":
                    self.positions[i].fees_owed_q += share
                else:
                    self.positions[i].fees_owed_m += share
        if direction == "q_to_m":
            self.reserve_q += amount_in - quote.insurance_fee
            self.reserve_m -= quote.amount_out
            self.insurance_q += quote.insurance_fee
            self._insurance_residue_q = quote.insurance_residue_after
        else:
            self.reserve_m += amount_in - quote.insurance_fee
            self.reserve_q -= quote.amount_out
            self.insurance_m += quote.insurance_fee
            self._insurance_residue_m = quote.insurance_residue_after
        self._sqrt_price = quote._sqrt_after
        return quote
