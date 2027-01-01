#!/usr/bin/env python3
"""Emulated oracle-centred AMM pool (mASSET/qBTC).

Phase 2 slice (ROADMAP.md "First AMM pools: mSPY/qBTC,
mAAPL/qBTC, mPETR4/qBTC"): the fast path of WHITEPAPER.md
section 7.2, emulated in exact integer/Fraction arithmetic --
no floats anywhere near money.

Model: concentrated liquidity as virtual reserves. Real
reserves are ``x`` (mASSET minor units) and ``y`` (qBTC minor
units); the curve trades against ``(x + a) * (y + b) = k``
where the virtual offsets ``a``/``b`` amplify depth by the
pool's concentration multiplier at the centre and are not
owned by anyone -- they can never be withdrawn, and a swap
that would pay out the last real unit is refused (the range
is exhausted, however much virtual depth remains). The
marginal price is ``(y + b) / (x + a)`` qBTC per mASSET.

- The pool is centred on the oracle price: the first deposit
  must match the oracle ratio (within 1%), and ``recentre``
  re-solves the offsets for a moved oracle while preserving
  real reserves exactly and ``k`` within integer rounding:
  the virtual reserves are rounded to whole minor units, as
  a fixed-point pool would, because exact-rational offsets
  compound denominators across swap/recentre cycles until a
  long run's arithmetic explodes (measured in
  ``phase2_run.py``: hundred-digit fractions within 48
  hourly cycles). Recentring is not magic:
  if the oracle has moved beyond what non-negative offsets
  can express (a factor of roughly multiplier**2 from the
  centre), it refuses -- the pool must first be arbitraged
  back into range or wound down by its LPs. Whether
  auto-recentring (the documented design) beats LP-chosen
  ranges is recorded in ROADMAP.md as an open design
  question this emulation now makes measurable.
- Swap fee is 0.05% (5 bps) of the input, rounded up so a
  swap never trades for free. 80% of the fee stays in the
  reserves for LPs; 20% is skimmed to an insurance
  accumulator in the input token (WHITEPAPER.md section 9.1).
  The skim is 20% of the *exact* (pre-ceil) fee, with the
  sub-unit residue carried per input token across swaps:
  slicing one swap into many therefore yields the same
  insurance total (within the <1-unit residue still carried)
  instead of flooring each slice's skim to zero, and the
  ceil dust of the charged fee goes to LPs. ``fee ==
  insurance_fee + lp_fee`` exactly on every swap; no unit
  is created -- the residue is a claim on future fees, not
  tokens held. Output is floored: rounding always favours
  the pool, and ``k`` never decreases across a swap.
- Depeg guard: a swap whose post-trade price would sit more
  than the protocol cap of 100 bps (the 1% Phase 2 success
  criterion) from the oracle *and* further from it than
  before the trade is refused. The caller's
  ``max_deviation_bps`` may only tighten that cap, never
  loosen it: the effective limit is
  ``min(max_deviation_bps, 100)``, so an inflated parameter
  cannot waive the peg guarantee. A corrective arbitrage
  trade that moves the price back toward the oracle is
  always allowed, however far out the pool starts -- the
  guard must never trap the peg it protects. The exemption
  is signed: beyond the cap the trade must stay on the
  same side and end no further out, so fixing the peg is
  not a licence to flip it almost as far the other way
  (2026-12-18).
- Circuit breaker (WHITEPAPER.md section 5.3, ORACLE_SPEC.md
  section 5): all three triggers latch a halt -- an oracle
  move over 10% without corroboration, oracle disagreement
  over 1% (``oracle_spread_bps`` > 100; exactly 100 passes),
  or a settlement fix still unpublished beyond its declared
  publication window (``fix_delay_minutes`` >
  ``fix_window_minutes``; exactly at the window's end
  passes, and the two fix inputs are reported together or
  not at all). Corroboration overrides only the price-move
  trigger: sources disagreeing by more than 1% leave no
  print to corroborate, and a corroborated TWAP is not the
  fix settlement is written against. A tripping update is
  not taken -- trading and deposits stop, the last good
  oracle is kept, LP withdrawal is never halted (the exit
  asymmetry: holders can always leave). The halt lifts only
  after two consecutive clean oracle rounds reported through
  ``report_oracle_round`` (spread strictly under 100 bps
  with a second source corroborating; exactly 100 bps is
  not clean, any non-clean round or fresh tripping move
  resets the count), or by a 7-of-11 oracle vote through
  ``lift_breaker_halt`` once the halt has lasted strictly
  more than 60 minutes (a halt latched without a clock
  input fails closed for the vote; clean rounds still lift
  it). Reading of the spec: section 5.3 halts minting and
  trading, not oracle ingestion, so an accepted update
  while halted (corroborated, or within 10%) still moves
  the oracle price and recentres -- but it never lifts the
  halt and never counts as a clean round; only the two
  lift paths above reopen trading. Judges live in
  ``decisions.py`` (``oracle_disagreement_tripped`` /
  ``settlement_fix_tripped`` / ``breaker_halt_trip`` /
  ``breaker_halt_round`` / ``breaker_halt_vote_lift``),
  shared with the spot and perp books. Spread and fix
  inputs are caller inputs (``None`` = unreported), as in
  the books; malformed or half-reported inputs refuse
  without latching or mutating anything. The BTC/USD leg
  reaches the pool the same way (``btc_usd_cents`` against
  the last accepted print, ``btc_corroborated``,
  ``btc_spread_bps``): a BTC trip latches the shared
  system-wide halt (ORACLE_SPEC.md section 7,
  ``systemic_btc_halt=`` constructor wiring, private when
  unwired), halting trading/deposits in every wired pool
  and book; ``report_btc_oracle_round`` /
  ``lift_btc_breaker_halt`` lift it for all, symbol rounds
  never do.
- Router (ARCHITECTURE.md): ``quote_router`` compares the
  AMM quote against the mint/redeem backstop (0.10% fee at
  the oracle price) and names the better path with both
  quotes shown; it never silently picks the worse one, nor
  one that cannot execute (guard-refused AMM, mint under a
  section 5.3 halt, all-dust size). This
  is the arbitrage bound that makes the peg real: a pool
  quoting worse than mint/redeem simply loses the flow.

Honest limits -- emulation, not deployment: one pool, one
range, all LPs share it pro-rata (per-LP ranges are emulated
separately in ``amm_ranges.py``; no ticks or fee tiers); no rollup, no token contracts, no MEV/ordering
model, no timestamps (the 5-minute TWAP and the 5-minute
circuit-breaker window are caller inputs, not clocks here);
insurance collection has no authorisation model; throwaway
amounts only, never real funds.
"""

import re
from dataclasses import dataclass
from fractions import Fraction
from math import isqrt

try:
    from prototype import decisions as D
except ImportError:  # running inside prototype/ directly
    import decisions as D

SWAP_FEE_BPS = 5            # 0.05%, WHITEPAPER.md section 9.1
MINT_REDEEM_FEE_BPS = 10    # 0.10% backstop fee
INSURANCE_SHARE_BPS = 2_000  # 20% of the swap fee
BPS = 10_000
CIRCUIT_BREAKER_BPS = D.CIRCUIT_BREAKER_BPS  # >10% uncorroborated
# Shared system-wide BTC/USD halt state (ORACLE_SPEC section 7):
# wire one instance into pools and books to halt them together.
SystemicBtcHalt = D.SystemicBtcHalt
PROTOCOL_MAX_DEVIATION_BPS = 100  # 1% depeg criterion; hard cap
DEFAULT_MAX_DEVIATION_BPS = PROTOCOL_MAX_DEVIATION_BPS
_SYMBOL = re.compile(r"^m[A-Z0-9]{2,12}$")


class AmmError(Exception):
    """Refused pool operation; state is unchanged."""


def _require_int(value, label, minimum=1):
    if isinstance(value, bool) or not isinstance(value, int):
        raise AmmError(f"{label} must be an integer, got {value!r}")
    if value < minimum:
        raise AmmError(f"{label} must be >= {minimum}, got {value}")
    return value


def _require_price(value, label="oracle price"):
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise AmmError(
            f"{label} must be an int or Fraction (no floats near "
            f"money), got {value!r}")
    price = Fraction(value)
    if price <= 0:
        raise AmmError(f"{label} must be positive, got {value}")
    return price


def _deviation_bps(price, oracle):
    """Signed deviation of price from oracle, in bps (Fraction)."""
    return (price - oracle) * BPS / oracle


def _depeg_guard_refuses(before_bps, after_bps, limit_bps):
    """Signed-deviation depeg guard, shared by swap and router.

    Within the limit always passes. Beyond it, only a trade
    that stays on the same side of the oracle and ends no
    further out than it started is corrective. Comparing
    absolute values alone (the pre-2026-12-18 rule) let a
    pool 476 bps under the oracle be bought in one swap to
    460 bps *over* it -- the exemption for fixing the peg
    was a licence to flip it almost as far the other way.
    Crossing the oracle is allowed only when the landing
    spot is itself within the limit.
    """
    if abs(after_bps) <= limit_bps:
        return False
    corrective = (before_bps * after_bps > 0
                  and abs(after_bps) <= abs(before_bps))
    return not corrective


def _effective_max_deviation_bps(requested):
    """Trader limit, tightened to the protocol cap (never loosened)."""
    _require_int(requested, "max_deviation_bps", minimum=0)
    return min(requested, PROTOCOL_MAX_DEVIATION_BPS)


def _insurance_skim(amount_in, fee_bps, residue):
    """(insurance_fee, new_residue) for one swap.

    Exact skim is 20% of the exact fee
    (``amount_in * fee_bps / BPS``); the carried sub-unit
    ``residue`` (a Fraction in [0, 1)) makes the cumulative
    integer skim slicing-invariant: splitting a swap cannot
    floor the insurance share away. The integer part never
    exceeds the ceil-rounded charged fee, so ``lp_fee``
    stays non-negative.
    """
    due = residue + Fraction(
        amount_in * fee_bps * INSURANCE_SHARE_BPS, BPS * BPS)
    insurance_fee = due.numerator // due.denominator
    return insurance_fee, due - insurance_fee


@dataclass(frozen=True)
class Quote:
    direction: str            # "q_to_m" or "m_to_q"
    amount_in: int
    fee: int
    insurance_fee: int
    lp_fee: int
    amount_out: int
    price_before: Fraction    # qBTC per mASSET, marginal
    price_after: Fraction
    deviation_after_bps: Fraction
    # Carried sub-unit skim residue after this swap executes
    # (quote() itself mutates nothing).
    insurance_residue_after: Fraction = Fraction(0)


@dataclass(frozen=True)
class RouterQuote:
    path: str                 # "amm" or "mint" / "redeem"
    amount_out: int
    amm_quote: Quote
    backstop_out: int


class BreakerHaltMixin:
    """Latched halts, shared by both pool shapes.

    Two scopes: the pool's own section 5.3 symbol halt, and
    the system-wide BTC/USD halt (ORACLE_SPEC section 7) --
    one ``decisions.SystemicBtcHalt`` the caller may wire
    into every pool and book, so a BTC-leg trip anywhere
    halts trading/deposits everywhere while exits never
    consult either halt. Unwired pools get a private systemic
    state. ``halted`` / ``halt_reason`` report either scope
    for router/testnet consumers.
    """

    def _init_breaker_halt(self, systemic_btc_halt=None):
        if systemic_btc_halt is None:
            systemic_btc_halt = D.SystemicBtcHalt()
        elif not isinstance(systemic_btc_halt,
                            D.SystemicBtcHalt):
            raise AmmError(
                "systemic_btc_halt must be a "
                "decisions.SystemicBtcHalt")
        self._systemic_btc_halt = systemic_btc_halt
        self._breaker_halt = None
        self._halt_reason = None
        # The last accepted BTC/USD print lives on the shared
        # systemic state (see the property below), not here.
        self._systemic_btc_halt.__dict__.setdefault(
            "_pool_btc_ref_cents", None)

    @property
    def _breaker_btc_ref_cents(self):
        """Last accepted BTC/USD print (cents), or None.

        Stored on the shared systemic halt state, because a
        per-pool reference is a halt bypass by pool-hopping
        (found 2026-12-18): report the pre-crash print
        through one pool, the -20% print through a second
        wired pool with no reference of its own, and the
        system-wide breaker never trips -- the first print a
        pool sees cannot trip the move trigger. Pools wired
        to one systemic state now measure from one print.
        Honest residual: the spot/perp books still keep
        their own references (``mirror_chain.py`` /
        ``perps.py``), so pool-to-book hopping is only
        closed when ``decisions.SystemicBtcHalt`` itself
        carries the reference; unwired pools are private
        by construction.
        """
        return self._systemic_btc_halt.__dict__.get(
            "_pool_btc_ref_cents")

    @_breaker_btc_ref_cents.setter
    def _breaker_btc_ref_cents(self, cents):
        self._systemic_btc_halt.__dict__[
            "_pool_btc_ref_cents"] = cents

    @property
    def systemic_btc_halt(self):
        """The shared section 7 halt state wired into this pool."""
        return self._systemic_btc_halt

    @property
    def halted(self):
        return (self._breaker_halt is not None
                or self._systemic_btc_halt.halted)

    @property
    def halt_reason(self):
        reasons = []
        if self._halt_reason is not None:
            reasons.append(self._halt_reason)
        record = self._systemic_btc_halt.record
        if record is not None:
            reasons.append(
                "system-wide BTC/USD circuit-breaker halt "
                f"({record['trigger']}); trading halted for "
                "every symbol until two consecutive clean BTC "
                "oracle rounds or a 7-of-11 vote after 1 hour "
                "(ORACLE_SPEC.md section 7)")
        return "; also ".join(reasons) if reasons else None

    def breaker_halt(self):
        """Latched section 5.3 symbol halt record, or None."""
        if self._breaker_halt is None:
            return None
        return dict(self._breaker_halt)

    def btc_breaker_halt(self):
        """Latched section 7 systemic halt record, or None."""
        record = self._systemic_btc_halt.record
        return dict(record) if record is not None else None

    def _judge_oracle_update(self, move_bps, corroborated, minute,
                             oracle_spread_bps=None,
                             fix_delay_minutes=None,
                             fix_window_minutes=None,
                             btc_usd_cents=None,
                             btc_corroborated=False,
                             btc_spread_bps=None):
        """Tripped triggers for one oracle update, both scopes.

        Returns a list of ``(trigger, reason)`` in the books'
        order (asset price move, asset disagreement, BTC
        disagreement, settlement fix, BTC price move); the
        caller latches the first symbol trigger and the first
        BTC trigger, so an update tripping both scopes
        latches both. Every input is validated before any
        trigger is judged: a malformed or half-reported input
        raises ``AmmError`` and must never latch a halt or
        mutate state, even when another input would have
        tripped. Corroboration overrides only its own leg's
        price-move trigger. BTC inputs are caller inputs like
        the books' (``btc_usd_cents`` None = unreported; the
        first reported print sets the reference and cannot
        trip the move trigger).
        """
        if not isinstance(corroborated, bool) \
                or not isinstance(btc_corroborated, bool):
            raise AmmError(
                "corroborated and btc_corroborated must be bools")
        if btc_usd_cents is not None and (
                isinstance(btc_usd_cents, bool)
                or not isinstance(btc_usd_cents, int)
                or btc_usd_cents <= 0):
            raise AmmError(
                "btc_usd_cents must be None or a positive "
                "integer number of cents")
        if minute is not None and (
                isinstance(minute, bool)
                or not isinstance(minute, int) or minute < 0):
            raise AmmError(
                "minute must be None or a non-negative integer "
                "number of minutes")
        disagreement = False
        if oracle_spread_bps is not None:
            try:
                disagreement = D.oracle_disagreement_tripped(
                    oracle_spread_bps)
            except ValueError as exc:
                raise AmmError(str(exc)) from exc
        btc_disagreement = False
        if btc_spread_bps is not None:
            try:
                btc_disagreement = \
                    D.oracle_disagreement_tripped(btc_spread_bps)
            except ValueError as exc:
                raise AmmError(str(exc)) from exc
        if (fix_delay_minutes is None) != (fix_window_minutes is None):
            raise AmmError(
                "fix_delay_minutes and fix_window_minutes must "
                "be reported together or not at all")
        fix_tripped = False
        if fix_delay_minutes is not None:
            try:
                fix_tripped = D.settlement_fix_tripped(
                    fix_delay_minutes, fix_window_minutes)
            except ValueError as exc:
                raise AmmError(str(exc)) from exc
        trips = []
        if move_bps > CIRCUIT_BREAKER_BPS and not corroborated:
            trips.append((
                "price_move",
                f"oracle move of {float(move_bps):.0f} bps without "
                "corroboration (WHITEPAPER.md section 5.3)"))
        if disagreement:
            trips.append((
                "oracle_disagreement",
                f"oracle disagreement {oracle_spread_bps} bps "
                "exceeds 1%; circuit breaker halts trading, "
                "exits open (WHITEPAPER.md section 5.3)"))
        if btc_disagreement:
            trips.append((
                "btc_oracle_disagreement",
                f"BTC/USD oracle disagreement {btc_spread_bps} "
                "bps exceeds 1%; system-wide circuit breaker "
                "halts trading for every symbol, exits open "
                "(ORACLE_SPEC.md section 7)"))
        if fix_tripped:
            trips.append((
                "settlement_fix",
                f"settlement fix is {fix_delay_minutes} minutes "
                f"past due, beyond its {fix_window_minutes}-minute "
                "publication window; circuit breaker halts "
                "trading, exits open (WHITEPAPER.md section 5.3)"))
        reference = self._breaker_btc_ref_cents
        if (btc_usd_cents is not None and reference is not None
                and not btc_corroborated
                and D.circuit_breaker_tripped(reference,
                                              btc_usd_cents)):
            trips.append((
                "btc_price_move",
                f"BTC/USD print {btc_usd_cents} cents moved "
                f"more than 10% from the last accepted print "
                f"{reference} cents without corroboration; "
                "system-wide circuit breaker halts trading for "
                "every symbol, exits open "
                "(ORACLE_SPEC.md section 7)"))
        return trips

    def _latch_trips(self, trips, minute, btc_usd_cents=None):
        """Latch first symbol + first BTC trigger; return False.

        The refused asset price is not taken, as in the
        books: an attempt tripping both scopes latches both,
        each lifting independently. The BTC reference is
        the one exception: a BTC leg that did not itself
        trip (clean, or corroborated through a >10% move)
        still advances the reference, because oracle
        ingestion does not halt with trading -- otherwise a
        pool whose asset update was refused during a
        corroborated BTC crash keeps a pre-crash reference,
        and the next true print near the corroborated level
        trips the systemic halt on a stale reference. A BTC
        leg that tripped is never accepted.
        """
        symbol_trips = [t for t in trips if not t[0].startswith(
            "btc_")]
        btc_trips = [t for t in trips if t[0].startswith("btc_")]
        if symbol_trips:
            self._trip_breaker_halt(
                symbol_trips[0][0], symbol_trips[0][1], minute)
        if btc_trips:
            try:
                self._systemic_btc_halt.trip(
                    btc_trips[0][0], minute)
            except ValueError as exc:
                raise AmmError(str(exc)) from exc
        else:
            self._accept_btc_print(btc_usd_cents)
        return False

    def _accept_btc_print(self, btc_usd_cents):
        if btc_usd_cents is not None:
            self._breaker_btc_ref_cents = btc_usd_cents

    def _trip_breaker_halt(self, trigger, reason, minute):
        """Latch (or re-trip) the halt; the price is not taken.

        A re-trip resets the clean-round count but keeps the
        original trigger, start minute and reason, so repeated
        trips cannot postpone the vote-lift clock.
        """
        try:
            record, _result = D.breaker_halt_trip(
                self._breaker_halt, trigger, minute)
        except ValueError as exc:
            raise AmmError(str(exc)) from exc
        if self._breaker_halt is None:
            self._halt_reason = (
                reason + "; halt latched until two consecutive "
                "clean oracle rounds or a 7-of-11 vote after "
                "1 hour (ORACLE_SPEC.md section 5)")
        self._breaker_halt = record
        return False

    def report_oracle_round(self, spread_bps, corroborated):
        """Report one oracle round against a latched halt.

        A clean round (spread strictly under 100 bps -- exactly
        100 does not trip the breaker but is not "back under
        1%" -- and a second source corroborating) advances the
        count; two consecutive clean rounds lift the halt
        automatically. Any non-clean round resets the count.
        With no active halt this is a no-op. Oracle updates
        never count as rounds -- the oracle layer reports
        rounds, a price print cannot lift its own halt.
        Malformed inputs raise ``AmmError`` and mutate nothing.
        """
        try:
            record, result = D.breaker_halt_round(
                self._breaker_halt, spread_bps, corroborated)
        except ValueError as exc:
            raise AmmError(str(exc)) from exc
        self._breaker_halt = record
        if record is None:
            self._halt_reason = None
        return {"kind": "oracle_round", "symbol": self.symbol,
                "spread_bps": spread_bps,
                "corroborated": corroborated, **result}

    def lift_breaker_halt(self, attesting_operators, minute):
        """Lift a latched halt by 7-of-11 vote after >1 hour.

        The escape hatch when the oracle never produces two
        clean rounds; exactly 60 minutes is not enough, and a
        halt latched without a clock input cannot prove its
        age and fails closed. A refused lift mutates nothing;
        malformed inputs raise ``AmmError``.
        """
        try:
            record, result = D.breaker_halt_vote_lift(
                self._breaker_halt, attesting_operators, minute)
        except ValueError as exc:
            raise AmmError(str(exc)) from exc
        self._breaker_halt = record
        if record is None:
            self._halt_reason = None
        return {"kind": "breaker_halt_lift", "symbol": self.symbol,
                "attesting_operators": attesting_operators,
                "minute": minute, **result}

    def report_btc_oracle_round(self, spread_bps, corroborated):
        """Report one BTC oracle round against the systemic halt.

        Two consecutive clean rounds (spread strictly under
        100 bps, second source corroborating) lift it for
        every pool/book sharing the state; symbol rounds
        never lift it and BTC rounds never lift a symbol
        halt. Malformed inputs raise ``AmmError`` and mutate
        nothing.
        """
        try:
            result = self._systemic_btc_halt.report_round(
                spread_bps, corroborated)
        except ValueError as exc:
            raise AmmError(str(exc)) from exc
        return {"kind": "btc_oracle_round", "symbol": self.symbol,
                "spread_bps": spread_bps,
                "corroborated": corroborated, **result}

    def lift_btc_breaker_halt(self, attesting_operators, minute):
        """Lift the systemic halt by 7-of-11 vote after >1 hour."""
        try:
            result = self._systemic_btc_halt.vote_lift(
                attesting_operators, minute)
        except ValueError as exc:
            raise AmmError(str(exc)) from exc
        return {"kind": "btc_breaker_halt_lift",
                "symbol": self.symbol,
                "attesting_operators": attesting_operators,
                "minute": minute, **result}


class AmmPool(BreakerHaltMixin):
    """One mASSET/qBTC pool. Amounts are integer minor units."""

    def __init__(self, symbol, oracle_price, concentration=10,
                 systemic_btc_halt=None):
        if not isinstance(symbol, str) or not _SYMBOL.fullmatch(symbol):  # $ alone admits a trailing newline
            raise AmmError(f"bad asset symbol {symbol!r}")
        _require_int(concentration, "concentration")
        if concentration > 1_000:
            raise AmmError("concentration above 1000 is not emulated")
        self.symbol = symbol
        self.oracle_price = _require_price(oracle_price)
        self.concentration = concentration
        self.reserve_m = 0
        self.reserve_q = 0
        self._offset_m = Fraction(0)
        self._offset_q = Fraction(0)
        self.total_shares = 0
        self.shares = {}
        self.insurance_m = 0
        self.insurance_q = 0
        self._insurance_residue_m = Fraction(0)
        self._insurance_residue_q = Fraction(0)
        self._init_breaker_halt(systemic_btc_halt)

    # -- views -------------------------------------------------------

    @property
    def _virtual_m(self):
        return self.reserve_m + self._offset_m

    @property
    def _virtual_q(self):
        return self.reserve_q + self._offset_q

    @property
    def k(self):
        return self._virtual_m * self._virtual_q

    def spot_price(self):
        if self.total_shares == 0:
            raise AmmError("empty pool has no price")
        return self._virtual_q / self._virtual_m

    def deviation_bps(self):
        return _deviation_bps(self.spot_price(), self.oracle_price)

    # -- liquidity ---------------------------------------------------

    @staticmethod
    def _check_provider(provider):
        # Shares are keyed on the raw provider string, so a
        # padded spelling was a second LP identity for the same
        # party and a blank " " was an LP (the derivatives and
        # perp books closed this in amendments 11 and 14; the
        # AMM still had it). Non-blank, no surrounding whitespace.
        if not isinstance(provider, str) or not provider.strip() \
                or provider != provider.strip():
            raise AmmError(
                "provider must be a non-blank name with no "
                "surrounding whitespace")

    def add_liquidity(self, provider, amount_m, amount_q):
        if self.halted:
            raise AmmError(f"pool halted: {self.halt_reason}")
        self._check_provider(provider)
        _require_int(amount_m, "amount_m")
        _require_int(amount_q, "amount_q")
        if self.total_shares == 0:
            ratio = Fraction(amount_q, amount_m)
            if abs(_deviation_bps(ratio, self.oracle_price)) > 100:
                raise AmmError(
                    "first deposit must match the oracle ratio "
                    "within 1% -- the pool is centred on the oracle, "
                    "not on the first LP's opinion")
            minted = isqrt(amount_m * amount_q)
            if minted == 0:
                raise AmmError("first deposit too small to mint a share")
            self._offset_m = Fraction(amount_m * (self.concentration - 1))
            self._offset_q = Fraction(amount_q * (self.concentration - 1))
        else:
            minted = min(
                amount_m * self.total_shares // self.reserve_m,
                amount_q * self.total_shares // self.reserve_q)
            if minted == 0:
                raise AmmError("deposit too small to mint a share")
            # Refuse imbalanced deposits instead of silently
            # donating the excess side to existing LPs.
            fair_m = Fraction(minted * self.reserve_m, self.total_shares)
            fair_q = Fraction(minted * self.reserve_q, self.total_shares)
            if (amount_m > fair_m * Fraction(101, 100)
                    or amount_q > fair_q * Fraction(101, 100)):
                raise AmmError(
                    "imbalanced deposit: amounts must match the "
                    "pool ratio within 1%")
            scale = Fraction(self.total_shares + minted, self.total_shares)
            self._offset_m *= scale
            self._offset_q *= scale
        self.reserve_m += amount_m
        self.reserve_q += amount_q
        self.total_shares += minted
        self.shares[provider] = self.shares.get(provider, 0) + minted
        return minted

    def remove_liquidity(self, provider, shares):
        # Never halted: exit is always open (section 5.3 asymmetry).
        self._check_provider(provider)
        _require_int(shares, "shares")
        held = self.shares.get(provider, 0)
        if shares > held:
            raise AmmError(f"{provider} holds {held} shares, not {shares}")
        if shares == self.total_shares:
            out_m, out_q = self.reserve_m, self.reserve_q
            self._offset_m = Fraction(0)
            self._offset_q = Fraction(0)
        else:
            out_m = shares * self.reserve_m // self.total_shares
            out_q = shares * self.reserve_q // self.total_shares
            scale = Fraction(self.total_shares - shares, self.total_shares)
            self._offset_m *= scale
            self._offset_q *= scale
        self.reserve_m -= out_m
        self.reserve_q -= out_q
        self.total_shares -= shares
        self.shares[provider] = held - shares
        if self.shares[provider] == 0:
            del self.shares[provider]
        return out_m, out_q

    def collect_insurance(self):
        """Hand the skimmed 20% fees to the insurance fund.

        No authorisation model in the emulation: the caller is
        trusted to be the fund. LP withdrawal never touches this.
        The carried sub-unit skim residue stays: it is owed to
        insurance but is not yet a whole minor unit.
        """
        collected = (self.insurance_m, self.insurance_q)
        self.insurance_m = 0
        self.insurance_q = 0
        return collected

    # -- oracle / circuit breaker ------------------------------------

    def update_oracle(self, new_price, corroborated=False,
                      minute=None, oracle_spread_bps=None,
                      fix_delay_minutes=None,
                      fix_window_minutes=None,
                      btc_usd_cents=None, btc_corroborated=False,
                      btc_spread_bps=None):
        """Accept a TWAP update, or trip the circuit breaker.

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
        caller supplied no clock (the halt still latches and
        clean rounds can lift it, but a vote lift then fails
        closed). Otherwise the oracle updates and the pool
        recentres (returns True); if the move is beyond the
        recentring range the oracle still updates -- the truth
        is the truth -- and the pool stays off-centre until
        arbitraged, with the deviation guard refusing trades
        that push it further out.

        While halted, an accepted update still moves the
        oracle price and recentres -- section 5.3 halts
        trading, not oracle ingestion -- but it never lifts
        the halt and never counts as a clean round: trading
        reopens only through ``report_oracle_round`` (two
        consecutive clean rounds) or ``lift_breaker_halt``
        (7-of-11 after more than 1 hour).
        """
        new_price = _require_price(new_price, "new oracle price")
        move_bps = abs(_deviation_bps(new_price, self.oracle_price))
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
        self.oracle_price = new_price
        if self.total_shares:
            try:
                self.recentre()
            except AmmError:
                pass  # off-centre is a state, not a failure to hide
        return True

    def recentre(self):
        """Re-solve virtual offsets for the current oracle price.

        Preserves real reserves exactly and k within integer
        rounding: virtual reserves are whole minor units
        (virtual_m = round(sqrt(k / p)), virtual_q =
        round(k / virtual_m)), so the spot lands within
        roughly one minor unit of virtual depth from the
        oracle and the arithmetic stays bounded over
        thousands of swap/recentre cycles. Refuses when the
        oracle is beyond the range non-negative offsets can
        express.
        """
        if self.total_shares == 0:
            raise AmmError("empty pool cannot recentre")
        k = self.k
        ratio = k / self.oracle_price
        virtual_m = isqrt(ratio.numerator // ratio.denominator)
        # Round to nearest: (n + 1/2)^2 <= ratio rounds up.
        if (2 * virtual_m + 1) ** 2 * ratio.denominator \
                <= 4 * ratio.numerator:
            virtual_m += 1
        if virtual_m == 0:
            raise AmmError("oracle price beyond recentring range")
        virtual_q_exact = k / virtual_m
        virtual_q = (2 * virtual_q_exact.numerator
                     + virtual_q_exact.denominator) \
            // (2 * virtual_q_exact.denominator)
        offset_m = virtual_m - self.reserve_m
        offset_q = virtual_q - self.reserve_q
        if offset_m < 0 or offset_q < 0:
            raise AmmError(
                "oracle beyond recentring range: arbitrate the "
                "pool back into range or wind it down")
        self._offset_m = Fraction(offset_m)
        self._offset_q = Fraction(offset_q)

    # -- swaps ---------------------------------------------------------

    def quote(self, direction, amount_in):
        if direction not in ("q_to_m", "m_to_q"):
            raise AmmError(f"bad direction {direction!r}")
        _require_int(amount_in, "amount_in")
        if self.total_shares == 0:
            raise AmmError("empty pool cannot quote")
        fee = -(-amount_in * SWAP_FEE_BPS // BPS)  # ceil: never free
        residue = (self._insurance_residue_q if direction == "q_to_m"
                   else self._insurance_residue_m)
        insurance_fee, residue_after = _insurance_skim(
            amount_in, SWAP_FEE_BPS, residue)
        lp_fee = fee - insurance_fee
        net_in = amount_in - fee
        if net_in <= 0:
            raise AmmError("amount is all fee (dust)")
        price_before = self.spot_price()
        if direction == "q_to_m":
            new_virtual_q = self._virtual_q + net_in
            out_exact = self._virtual_m - self.k / new_virtual_q
            reserve_out = self.reserve_m
        else:
            new_virtual_m = self._virtual_m + net_in
            out_exact = self._virtual_q - self.k / new_virtual_m
            reserve_out = self.reserve_q
        amount_out = out_exact.numerator // out_exact.denominator
        if amount_out <= 0:
            raise AmmError("amount too small to buy one minor unit (dust)")
        if amount_out >= reserve_out:
            raise AmmError(
                "range exhausted: swap would drain the real reserve")
        # Post-trade marginal price, LP fee included in reserves.
        if direction == "q_to_m":
            price_after = ((self._virtual_q + amount_in - insurance_fee)
                           / (self._virtual_m - amount_out))
        else:
            price_after = ((self._virtual_q - amount_out)
                           / (self._virtual_m + amount_in - insurance_fee))
        return Quote(
            direction=direction, amount_in=amount_in, fee=fee,
            insurance_fee=insurance_fee, lp_fee=lp_fee,
            amount_out=amount_out, price_before=price_before,
            price_after=price_after,
            deviation_after_bps=_deviation_bps(
                price_after, self.oracle_price),
            insurance_residue_after=residue_after)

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
        before = self.deviation_bps()
        after = abs(quote.deviation_after_bps)
        if _depeg_guard_refuses(before, quote.deviation_after_bps,
                                limit_bps):
            raise AmmError(
                f"depeg guard: post-trade deviation "
                f"{float(after):.1f} bps exceeds "
                f"{limit_bps} bps (protocol cap "
                f"{PROTOCOL_MAX_DEVIATION_BPS} bps; caller limit "
                f"{max_deviation_bps} bps can only tighten it) "
                "and is not a same-side correction; "
                "use the mint/redeem backstop or a smaller size")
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
        return quote


def backstop_out(direction, amount_in, oracle_price):
    """Mint/redeem output at the oracle price, 0.10% fee."""
    if direction not in ("q_to_m", "m_to_q"):
        # Never guess: a garbage direction used to fall into
        # the redeem branch and price a trade nobody named.
        raise AmmError(f"bad direction {direction!r}")
    price = _require_price(oracle_price)
    _require_int(amount_in, "amount_in")
    net = Fraction(amount_in * (BPS - MINT_REDEEM_FEE_BPS), BPS)
    out = net / price if direction == "q_to_m" else net * price
    return out.numerator // out.denominator


def quote_router(pool, direction, amount_in):
    """Best of AMM vs mint/redeem backstop, both quotes shown.

    Never silently picks the worse path (ARCHITECTURE.md), and
    never names a path that cannot execute (2026-12-18 probe):
    an AMM quote the depeg guard would refuse is shown but
    not chosen, however good its output; a halted pool routes
    redemption to the backstop (redemption never halts) but
    minting halts with trading under section 5.3, so a halted
    ``q_to_m`` route is refused instead of quoting a mint the
    breaker forbids; and a size whose every path pays zero is
    dust, not a route. The guard is judged at the protocol
    cap; a caller tightening ``max_deviation_bps`` on the
    swap itself may still refuse a quote routed here.
    """
    backstop = backstop_out(direction, amount_in, pool.oracle_price)
    if pool.halted and direction == "q_to_m":
        raise AmmError(
            "minting halted with trading (WHITEPAPER.md "
            f"section 5.3): {pool.halt_reason}; redemption "
            "stays open")
    try:
        amm = pool.quote(direction, amount_in)
    except AmmError:
        amm = None
    if (amm is not None and not pool.halted
            and not _depeg_guard_refuses(
                pool.deviation_bps(), amm.deviation_after_bps,
                PROTOCOL_MAX_DEVIATION_BPS)
            and amm.amount_out >= backstop):
        return RouterQuote("amm", amm.amount_out, amm, backstop)
    if backstop <= 0:
        raise AmmError(
            "amount too small for any path to pay one minor "
            "unit (dust)")
    path = "mint" if direction == "q_to_m" else "redeem"
    return RouterQuote(path, backstop, amm, backstop)
