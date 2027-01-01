#!/usr/bin/env python3
"""Emulated Phase 3 perpetuals: margin, 8-hour funding, liquidation.

WHITEPAPER.md section 8 / DECISIONS.md section 3, decided
parameters only: maximum 2x leverage for Classes A and B, 1x (no
leverage) for Class C; required margin = notional x CR_target /
leverage; liquidation when the margin value falls to notional x
CR_liquidation / leverage (both on the entry notional, so the
worked example is exact: class A 2x on US$ 10,000 needs
US$ 9,000.00 and liquidates at US$ 7,500.00); funding every
8 hours paid between longs and shorts. Perpetuals launch only in
Phase 4, after spot has 6 clean months -- this module is the
emulation that makes the design measurable before that gate, not
a launch.

Mechanics modelled:

- Variation margin between matched sides. A price move transfers
  PnL from the losing side's margin to the winning side's, pro
  rata by units, but only on the matched open interest
  (min(long units, short units)): unmatched interest has no
  counterparty in this book, so it neither gains nor loses --
  the engine never creates PnL from nothing, and
  ``conservation_check`` proves it. A real book needs a market
  maker / LP vault to take the unmatched side; that is a named
  limit below, not silently assumed away.
- Funding. Every 8 hours (logical hours, caller-supplied), the
  premium (mark - oracle) / oracle is charged on the matched
  notional at the oracle price: mark above oracle, longs pay
  shorts; below, shorts pay longs. Pro rata by units on each
  side, net zero across the book. The rate is clamped to
  +/-1.00% per interval -- an emulation parameter proposed here,
  not an owner decision -- so one manipulated mark print cannot
  drain a margin account in a single interval. The clock is
  anchored, never reset by delay: a symbol's accrual anchor is
  the 8-hour grid boundary at or before the first open of a live
  episode (the standard funding-timestamp convention, so a
  first interval may be partly held), each settlement charges
  every whole interval elapsed since the anchor at the current
  premium and advances the anchor by exactly those intervals
  (the remainder keeps its phase), and settling with no whole
  interval elapsed on a live book is refused. Delaying a
  settlement is therefore never free: a first settlement at
  hour 8,000 on a book opened at hour 0 charges 1,000 intervals,
  not one. Reopening after the book emptied skips the empty
  intervals (anchor jumps to the grid boundary at or before the
  reopening hour, never backwards). Honest limit: the current
  premium and current book composition are applied to all
  elapsed intervals; past premiums and departed positions are
  not reconstructed.
- Liquidation. Permissionless, at or below the liquidation level
  (inclusive, as in the spot engine): prices settle first, then
  the keeper takes the 1.00% bonus on entry notional from the
  remaining margin and the owner keeps the rest. A gap through
  zero margin is a modelled draw on that class's insurance
  sub-fund only (per-class, owner decision 2026-12-16); the
  residual is that class's haircut, never socialised across
  classes. The haircut is charged to the opposite side of the
  same symbol and class pro rata by units, capped at each
  winner's margin with the remainder redistributed to winners
  still holding margin (water-filling): a haircut never pushes
  a winner below zero, and only a residual no winner's margin
  can absorb stays as named ``unallocated_haircut``. In a gap
  the keeper bonus is capped by what exists (zero when margin is
  negative), mirroring the spot engine.
- Close releases the margin balance after settling at the
  current price; a negative-margin position cannot close
  voluntarily, it must be liquidated. Top-up is always allowed.
  No payout leaves ahead of an insolvent counterparty: before a
  close (or a liquidation payout) releases anything, every
  other negative-margin position in the same symbol and class
  is liquidated first at the same print -- insurance draw, then
  haircut on the winners including the exiting position -- so
  closing first cannot socialise a gap the haircut would have
  allocated. Worked vector (BTC US$ 100,000): seed US$ 50.00,
  long and short US$ 100.00 notional at 1x post US$ 180.00
  margin each plus US$ 0.05 opening fees, inflow US$ 410.10;
  the asset quadruples, long margin US$ 480.00, short margin
  -US$ 120.00. Closing the long first liquidates the short:
  draw US$ 50.00 (the seed; both opening fees were already
  swept to the treasury as overflow above the 7.5% ceiling),
  haircut US$ 70.00 charged to the long, margin US$ 410.00,
  closing fee US$ 0.20, paid US$ 409.80, sub-fund left holding
  the US$ 0.20 closing fee and treasury the US$ 0.10 swept
  fees, ``unallocated_haircut`` zero -- paid plus held equals
  the US$ 410.10 that entered, where paying the winner first
  would have released US$ 479.80 against that inflow and
  stranded a US$ 70.00 unallocated haircut. Liquidating the
  short first and then closing pays exactly the same.
- Symbol/class binding and input contract. A symbol's class is
  fixed by its first accepted open; a later open (or a
  symbol-scoped halt/closure/oracle print) naming a different
  class is refused with state unchanged, and settlement,
  funding and haircuts only ever group positions of the pinned
  class -- the class is never the caller's per-call choice, so
  caps and per-class insurance cannot be shopped between
  classes. Every input is type-checked before any mutation
  (integer cents and hours, bool never an integer, qBTC amounts
  exact ``Fraction``/int, names non-empty strings): a refused
  open/close/liquidation/funding/top-up/seed moves no margin,
  including third parties' margin via settle-on-open. The one
  deliberate exception is the section 5.3 breaker: a
  well-formed tripping open latches its halt (audit event)
  while refusing, as documented below; malformed inputs never
  latch.
- Overflow sweep. Each opening/closing fee credit is followed
  immediately by a sweep of whatever that class's perp sub-fund
  holds above 7.5% of the class's current matched open notional
  (matched interest counted once, at each symbol's last known
  price; the opening position counts, the closing position still
  counts) into the tracked ``treasury`` balance, exact Fraction
  qBTC, so the sub-fund cannot hoard fee income unboundedly
  (DECISIONS.md section 5). The sweep is capped at the class's
  cumulative credited fees less what already swept: it
  distributes fee income, never seeded principal. Without the
  cap, the first pair to open in a multi-symbol class would
  sweep seed posted for symbols not yet open down to 7.5% of
  that one pair, defeating the cap seeding gate. Only fee
  credits trigger it: seeding (deliberate cover for the
  open-interest cap gate), liquidation, funding and price moves
  never sweep, and the sweep never blocks opening, closing or
  liquidation. Zero matched open notional sweeps nothing -- a
  zero ceiling would strip the whole sub-fund while the book is
  dormant, destroying the cover and cap seeding the next
  opening relies on; the sweep resumes against the then-current
  matched notional on the next fee credit with matched interest
  open. Wind-down (tribunal 2026-12-16, DECISIONS.md section
  5): after 4,320 logical hours (180 days) with no open
  position in the class, ``wind_down`` sweeps only the
  unconsumed fee layer to the treasury -- seeded principal is
  never swept for dormancy, so a dormant book reopens with its
  seed (and cap seeding) intact. The fee layer is tracked
  explicitly (``_fee_balance``): fee credits add, overflow and
  wind-down sweeps subtract, and an insurance draw consumes
  the fee layer before principal, so fees already spent on
  cover are never swept twice. Seed principal itself only
  moves under a formal class closure (``close_class``,
  tribunal 2026-12-16, DECISIONS.md section 5): the same
  4,320-hour provable dormancy wind-down requires, then the
  fee layer sweeps to the treasury and the remaining
  principal returns pro-rata to the seeders recorded in
  ``seed_ledger`` -- draws that ate into principal are shared
  pro-rata too, so a seeder can receive less than seeded,
  never more than the class still holds. The share of
  legacy unrecorded seed stays locked in the sub-fund (no
  owner to return to; sweeping it would pay operators for a
  book's death, the confiscation wind-down rejected). A
  closed class refuses new opens and new seed permanently;
  closure is idempotent. Emergency closure (tribunal
  2026-12-16, DECISIONS.md section 5) mirrors the spot book:
  9-of-11 operators, a qualifying trigger and an anchored
  evidence hash declare terminal settlement mode, symbol- or
  class-scoped -- new opens (and, class-wide, new seed) halt
  permanently, funding halts so a stale premium cannot bleed
  margin 8-hourly, the class-wide overflow sweep freezes
  during runoff, and close/top-up/liquidation never halt.
  Nothing is force-settled at a print. Once a class-wide
  settlement book is empty, ``close_class`` runs immediately
  (fee sweep + pro-rata principal return as above) instead
  of waiting out 4,320 dormant hours. Dust-tail reserve
  (DECISIONS.md section 5) mirrors the spot book: after 4,320
  hours in class-wide settlement, aggregate remaining gross
  notional at last known prices of at most US$ 1,000 closes
  retaining 100% of that notional in qBTC (at the closure BTC
  price, capped by the balance) claimable indefinitely -- fee
  layer and principal above the reserve distribute as above,
  dust close/liquidation never halt, and once the book finally
  empties a further ``close_class`` releases the unspent
  reserve the same way. Honest limits: the declaration is
  irreversible, triggers are attestations the evidence hash
  makes auditable but not true, the dust measure uses last
  known prices (bounded by the US$ 1,000 cap and 100%
  reserve, not eliminated), and a declaration recorded
  without an hour cannot prove the wait until re-declared
  with one. Reversible asset halt, stage one (tribunal
  2026-12-16, DECISIONS.md section 5): 7-of-11 plus a trigger
  and evidence halt one symbol's opens and funding for 72
  hours (tier-mates keep trading) while a closure vote
  assembles; the same 7-of-11 lifts it, at most two renewed-
  evidence extensions (216 hours per episode), exits never
  halt.

- Open-interest cap (DECISIONS.md section 5, mirroring the spot
  supply cap): genesis per-class caps on matched open interest
  counted once; an open that would push matched interest above
  the cap is refused with state unchanged (unmatched interest
  grows nothing until matched, and the matching open is judged
  then); a finite cap rises only through ``set_oi_cap`` once the
  class perp sub-fund holds 5% of the new cap; cap removal is
  refused; lowering or price appreciation grandfathers open
  positions, exits never cap-blocked.
- Circuit breaker (WHITEPAPER.md section 5.3, mirroring the spot
  book and the AMM pool): an open (long or short) whose asset
  print moved strictly more than 10% from the symbol's last
  accepted open print is refused unless the caller corroborates
  it (``corroborated=True``: a second independent source, the
  5-minute window elapsed, or an ex-date distribution drop,
  which section 5.4 says must never trip the breaker). The
  check runs before settle-on-open, so a refused open cannot
  settle the existing book's variation margin at the suspect
  print either -- a newcomer must not be the lever that moves
  other people's margin at a manipulated price. The reference
  print moves only on an accepted open, never on
  close/liquidation/funding/settlement, or a dust exit at a
  manipulated print would reset it and unlock a large open
  there. Exits are never breaker-blocked, a refused open
  mutates nothing, tier-mates are unaffected, and a symbol's
  first open has no reference and is accepted (its print is
  the oracle layer's attestation problem, not the breaker's).
  Honest limits: the 5-minute window and corroboration are
  caller inputs, as in ``amm.py`` and the spot book; funding's
  mark premium keeps its own proposed +/-1% clamp instead.
- BTC/USD circuit breaker (same section 5.3, the margin leg,
  mirroring the spot book): the asset print is only half the
  open price -- an inflated BTC/USD print shrinks the qBTC
  margin (and fee) posted for the same USD margin requirement,
  opening undermargined, and settle-on-open would convert the
  existing book's variation margin at that suspect print. An
  open (long or short) whose BTC/USD print moved strictly more
  than 10% from the last accepted open's BTC print (one global
  reference, not per symbol) is refused before settle-on-open
  unless the caller corroborates the BTC leg itself
  (``btc_corroborated=True``). Asset corroboration (e.g. an
  ex-date drop) never corroborates the BTC leg, and vice
  versa. The reference moves only on an accepted open, never
  on close/liquidation/funding/settlement; exits are never
  breaker-blocked; a refused open mutates nothing; the first
  open has no reference. Honest limits: window/corroboration
  are caller inputs.

- Oracle-disagreement breaker (section 5.3, second trigger,
  mirroring the spot book): an open reporting an oracle spread
  above 1% on either leg (``oracle_spread_bps`` /
  ``btc_spread_bps`` > 100; exactly 100 opens) is refused before
  settle-on-open with state unchanged, and corroboration never
  overrides it. Exits never halt. Honest limit: the spread is a
  caller input (``None`` = unreported).

- Settlement-fix breaker (section 5.3, third trigger, mirroring
  the spot book): an open reporting the asset's settlement fix
  still unpublished beyond its declared publication window
  (``fix_delay_minutes`` > ``fix_window_minutes``; exactly at
  the window's end opens) is refused before settle-on-open
  with state unchanged, and corroboration never overrides it.
  The two inputs must be reported together or not at all.
  Exits never halt. Honest limit: due time and window are
  caller inputs (both ``None`` = unreported); the window is
  per fix, declared at listing.
- Halt-lifting rule (ORACLE_SPEC.md section 5, mirroring the
  spot book): a tripped section 5.3 trigger -- any of the
  three, the uncorroborated >10% move included -- latches a
  per-symbol halt instead of refusing one open and forgetting:
  later opens (long or short) for that symbol are refused
  before settle-on-open, however clean they look, until the
  halt lifts. It lifts automatically after two consecutive
  clean oracle rounds reported through ``report_oracle_round``
  (spread strictly under 100 bps -- exactly 100 is not clean
  -- with a second source corroborating; any non-clean round,
  or a fresh tripping attempt, resets the count), or by a
  7-of-11 oracle vote (``lift_breaker_halt``) once the halt
  has lasted more than 1 hour. The trip minute is the open's
  ``minute`` input, else ``hour`` x 60. A BTC-leg trip
  (uncorroborated >10% BTC/USD move, or BTC disagreement
  over 1%) latches the system-wide BTC halt of ORACLE_SPEC
  section 7 instead of the attempted symbol: opening stops
  for every symbol -- the margin leg is common to all --
  until two consecutive clean BTC oracle rounds
  (``report_btc_oracle_round``) or a 7-of-11 vote after
  1 hour (``lift_btc_breaker_halt``); symbol rounds never
  lift it and BTC rounds never lift a symbol halt. An
  attempt tripping both scopes latches both. Close, top-up,
  liquidation, settlement and funding never consult either
  halt. Judges in ``decisions.py``.
  Honest limits: rounds, votes and the clock are caller
  inputs; symbol halts are per book, while the system-wide
  BTC halt is one shared state
  (``decisions.SystemicBtcHalt``) when the caller wires the
  same instance into several books -- a BTC trip in any
  wired book then halts minting/opening in all of them, and
  rounds or a vote reported to any wired book lift it for
  all. Unwired books keep a private halt.

All amounts are exact ``Fraction`` qBTC; prices are integer USD
cents. Honest limits -- emulation only: no rollup or L1 movement,
caller-supplied mark/oracle/BTC prices with no attestation
verification, no order book or market maker for unmatched
interest, the decided 0.05% opening/voluntary-closing fee credited in
full to the class perp sub-fund (tribunal 2026-12-16,
DECISIONS.md section 5; liquidation exempt, closing fee capped
by the margin that exists so exit is never blocked) with the
overflow above 7.5% of matched open notional swept to the
tracked treasury on each fee credit (zero matched interest
sweeps nothing, above),
the funding clamp is proposed, not decided, logical hours not
wall-clock, keeper latency/gas unmodelled (a real gap could draw
where same-call settlement does not). Nothing here moves real
money or touches mainnet.
"""

from fractions import Fraction

try:
    from prototype import decisions as D
except ImportError:  # running inside prototype/ directly
    import decisions as D

FUNDING_INTERVAL_HOURS = 8
# Proposed emulation parameter, not an owner decision: bound on
# one interval's funding rate so a manipulated mark cannot drain
# margin in a single settlement.
MAX_FUNDING_BPS = 100          # +/-1.00% per 8 hours
KEEPER_BONUS_BPS = 100         # 1.00% of notional (section 9.1)


class PerpError(Exception):
    pass


class PerpPosition:
    __slots__ = ("pid", "owner", "symbol", "asset_class", "side",
                 "leverage", "units", "entry_asset_cents",
                 "entry_notional_cents", "margin", "last_asset_cents",
                 "opened_hour", "closed")

    def __init__(self, pid, owner, symbol, asset_class, side, leverage,
                 units, entry_asset_cents, entry_notional_cents, margin,
                 opened_hour):
        self.pid = pid
        self.owner = owner
        self.symbol = symbol
        self.asset_class = asset_class
        self.side = side                  # "long" or "short"
        self.leverage = leverage
        self.units = units                # Fraction
        self.entry_asset_cents = entry_asset_cents
        self.entry_notional_cents = entry_notional_cents
        self.margin = margin              # qBTC, Fraction (may go < 0)
        self.last_asset_cents = entry_asset_cents
        self.opened_hour = opened_hour
        self.closed = False


class PerpEngine:
    """One emulated perp book: positions, per-class insurance."""

    def __init__(self, oi_caps_cents=None, systemic_btc_halt=None):
        # System-wide BTC halt state (ORACLE_SPEC section 7):
        # shared when the caller wires one instance into
        # several books, private otherwise. A trip in any
        # wired book halts minting/opening in all of them.
        if systemic_btc_halt is None:
            systemic_btc_halt = D.SystemicBtcHalt()
        elif not isinstance(systemic_btc_halt,
                            D.SystemicBtcHalt):
            raise PerpError(
                "systemic_btc_halt must be a "
                "decisions.SystemicBtcHalt")
        self._systemic_btc_halt = systemic_btc_halt
        # Genesis per-class open-interest caps in cents (matched
        # open interest counted once); None = uncapped (explicit
        # emulation choice). Raises after genesis go through
        # set_oi_cap and its seeding gate, mirroring the spot book.
        self.oi_caps = {c: None for c in D.CLASSES}
        if oi_caps_cents is not None:
            if not isinstance(oi_caps_cents, dict):
                raise PerpError(
                    "oi_caps_cents must be a dict of class to "
                    "cap cents")
            for asset_class, cap in oi_caps_cents.items():
                D._check_class(asset_class)
                self._check_cap(cap, allow_none=True)
                self.oi_caps[asset_class] = cap
        self.positions = {}
        self._next_pid = 1
        self.insurance = {c: Fraction(0) for c in D.CLASSES}  # qBTC
        self.treasury = Fraction(0)    # qBTC, overflow sweeps only
        self._fees_credited = {c: Fraction(0) for c in D.CLASSES}
        self._overflow_swept = {c: Fraction(0) for c in D.CLASSES}
        # Unconsumed fee layer per class (qBTC): the only part of
        # a sub-fund any sweep may take. Draws consume it first.
        self._fee_balance = {c: Fraction(0) for c in D.CLASSES}
        # Logical hour the class last became empty (no open
        # position), or None while live / never opened / unknown
        # (closed without an hour): wind-down needs proof.
        self._empty_since = {c: None for c in D.CLASSES}
        self.seed_ledger = []  # (class, seeder, qbtc, hour)
        self._closed_classes = set()  # formally closed, terminal
        # Emergency settlement mode (terminal open halt, exits
        # open): class-wide scopes and (class, symbol) scopes.
        self._settlement_classes = set()
        self._settlement_symbols = set()
        # Logical hour each class-wide settlement was declared
        # (first recorded hour wins) and the dust-tail reserve
        # retained at a dust closure, qBTC.
        self._settlement_since = {}
        # Reversible 7-of-11 asset halts (stage one):
        # (class, symbol) -> decisions halt record.
        self._asset_halts = {}
        # Oracle-staleness fallback: (class, symbol) -> logical
        # hour of last verified oracle print, and symbols in
        # staleness settlement (lifted by a fresh print; the
        # 9-of-11 emergency settlement above is separate and
        # terminal). Caller-supplied prices never move this clock.
        self._last_oracle_print_hour = {}
        self._staleness_settlement_symbols = set()
        self._dust_reserve = {c: Fraction(0) for c in D.CLASSES}
        self.events = []
        # Symbol -> class, fixed by the first accepted open;
        # a divergent class is refused with state unchanged.
        self._symbol_class = {}
        # Symbol -> funding accrual anchor (logical hour, on
        # the 8-hour grid): the last settled boundary, or the
        # boundary at/before the live episode's first open.
        self._funding_anchor_hour = {}
        self._last_asset_cents = {}    # symbol -> last known price
        # Circuit-breaker reference: symbol -> last accepted open
        # print. Exits/settlement never move it (module docstring).
        self._breaker_ref_cents = {}
        # BTC/USD breaker reference: last accepted open's BTC
        # print, global across symbols. Exits never move it.
        self._breaker_btc_ref_cents = None
        # Latched section 5.3 circuit-breaker halts:
        # symbol -> decisions halt record (trigger, since_minute,
        # clean_rounds). Exits never consult this.
        self._breaker_halts = {}
        # System-wide BTC/USD halt (ORACLE_SPEC section 7):
        # one record or None. A BTC-leg trip latches this,
        # not the attempted symbol -- the collateral leg is
        # common to every asset, so every symbol's opening
        # stops until it lifts. Exits never consult it.
        self.unallocated_haircut = Fraction(0)  # qBTC, see liquidate
        self._in = Fraction(0)
        self._out = Fraction(0)

    # -- helpers --------------------------------------------------
    # Every public entry point validates all inputs through
    # these before any mutation: integer cents/hours (bool is
    # never an integer), exact Fraction/int qBTC, non-empty
    # string names. A refused call moves no margin at all.
    @staticmethod
    def _check_int(name, value, minimum=None):
        if isinstance(value, bool) or not isinstance(value, int):
            raise PerpError(f"{name} must be an integer")
        if minimum is not None and value < minimum:
            raise PerpError(f"{name} must be at least {minimum}")
        return value

    @staticmethod
    def _check_prices(*prices):
        if any(isinstance(p, bool) or not isinstance(p, int)
               or p <= 0 for p in prices):
            raise PerpError("prices must be positive cents")

    @staticmethod
    def _check_hour(hour, allow_none=False):
        if hour is None and allow_none:
            return hour
        if isinstance(hour, bool) or not isinstance(hour, int) \
                or hour < 0:
            raise PerpError("hour must be a non-negative integer")
        return hour

    @staticmethod
    def _check_name(name, value):
        # A name carrying surrounding whitespace is a second
        # identity for the same human name: the symbol-class
        # pin, the settlement book and the seed ledger are all
        # keyed on the raw string, so "mSPY " traded as a new
        # symbol outside the class "mSPY" was pinned to (the
        # derivatives book closed this in amendment 11; the
        # perp book still had it). Names must be non-blank
        # strings with no surrounding whitespace, as written.
        if not isinstance(value, str) or not value.strip() \
                or value != value.strip():
            raise PerpError(
                f"{name} must be a non-blank name with no "
                "surrounding whitespace")
        return value

    @staticmethod
    def _check_qbtc(name, value):
        if isinstance(value, bool) \
                or not isinstance(value, (int, Fraction)) \
                or value <= 0:
            raise PerpError(
                f"{name} must be a positive exact Fraction/int "
                "qBTC amount")
        return Fraction(value)

    def _check_symbol_class(self, symbol, asset_class):
        """Refuse a class diverging from the symbol's pinned one."""
        pinned = self._symbol_class.get(symbol)
        if pinned is not None and pinned != asset_class:
            raise PerpError(
                f"{symbol} is pinned to class {pinned} by its "
                f"first open; class {asset_class} refused")

    def _open(self, pid):
        if isinstance(pid, bool) or not isinstance(pid, int):
            raise PerpError("position id must be an integer")
        pos = self.positions.get(pid)
        if pos is None or pos.closed:
            raise PerpError(f"no open position {pid}")
        return pos

    def _book(self, symbol, asset_class=None):
        return [p for p in self.positions.values()
                if not p.closed and p.symbol == symbol
                and (asset_class is None
                     or p.asset_class == asset_class)]

    def _pinned_book(self, symbol):
        """Open positions of a symbol, pinned class only.

        Settlement, funding and haircuts group through here so
        classes can never mix even if a position somehow exists
        outside the pin.
        """
        return self._book(symbol,
                          self._symbol_class.get(symbol))

    def matched_open_notional_cents(self, asset_class):
        """Class matched open notional, counted once, in cents.

        Per symbol, min(long, short) units at the symbol's last
        known price, summed over the class's symbols. Unmatched
        interest contributes nothing: it has no counterparty to
        gap against in this book.
        """
        D._check_class(asset_class)
        # One pass over the book, not one full scan per symbol:
        # this runs on every fee credit, so a per-symbol rescan
        # made opening into a many-symbol class quadratic in
        # symbols x positions for the same exact sum.
        units = {}
        for pos in self.positions.values():
            if pos.closed or pos.asset_class != asset_class:
                continue
            sides = units.setdefault(
                pos.symbol, [Fraction(0), Fraction(0)])
            sides[0 if pos.side == "long" else 1] += pos.units
        return sum((min(long_units, short_units)
                    * self._last_asset_cents[symbol]
                    for symbol, (long_units, short_units)
                    in units.items()), Fraction(0))

    @staticmethod
    def _check_cap(cap_cents, allow_none=False):
        if cap_cents is None and allow_none:
            return
        if isinstance(cap_cents, bool) \
                or not isinstance(cap_cents, int) or cap_cents < 0:
            raise PerpError(
                "open-interest cap must be a non-negative integer "
                "of cents")

    def set_oi_cap(self, asset_class, new_cap_cents, btc_usd_cents):
        """Move one class's open-interest cap under the seeding gate.

        Mirrors the spot supply cap (DECISIONS.md section 5):
        lowering (or setting a first finite cap on an uncapped
        class) never needs seeding and never forces an exit --
        matched interest above the new cap is grandfathered and
        only opens that would grow matched interest wait. Raising
        a finite cap requires this class's perp sub-fund (never
        the spot book's) to already hold 5% of the new cap, valued
        at ``btc_usd_cents`` and floored to whole cents. Removing
        a cap (``None``) is a raise to infinity, which no sub-fund
        seeds, so it is refused. A refused move mutates nothing.
        Returns a result dict.
        """
        D._check_class(asset_class)
        if asset_class in self._closed_classes:
            raise PerpError(
                f"class {asset_class} is formally closed")
        if new_cap_cents is None:
            raise PerpError(
                "removing an open-interest cap is a raise to "
                "infinity; no sub-fund seeds it")
        self._check_cap(new_cap_cents)
        if isinstance(btc_usd_cents, bool) \
                or not isinstance(btc_usd_cents, int) \
                or btc_usd_cents <= 0:
            raise PerpError("prices must be positive cents")
        old_cap = self.oi_caps[asset_class]
        subfund_cents = int(self.insurance[asset_class]
                            * btc_usd_cents)  # floor: never round up
        if old_cap is not None and new_cap_cents > old_cap \
                and not D.book_cap_raise_allowed(
                    "perp", subfund_cents, new_cap_cents):
            raise PerpError(
                f"class {asset_class} open-interest cap cannot "
                f"rise to {new_cap_cents} cents: perp sub-fund "
                f"holds {subfund_cents} cents, seeding gate allows "
                f"at most {D.max_supported_cap_cents(subfund_cents)}")
        self.oi_caps[asset_class] = new_cap_cents
        result = {"kind": "oi_cap", "class": asset_class,
                  "old_cap_cents": old_cap,
                  "new_cap_cents": new_cap_cents,
                  "subfund_cents": subfund_cents,
                  "max_supported_cap_cents":
                      D.max_supported_cap_cents(subfund_cents)}
        self.events.append(result)
        return result

    def _projected_matched_cents(self, asset_class, symbol, side,
                                 notional_cents, asset_usd_cents):
        """Class matched notional if this open lands, in cents.

        This symbol is repriced at the open's print, tier-mates at
        their last known prints. Only the matched part counts:
        opening into an unmatched side grows nothing until a
        counterparty arrives, and that counterparty's open is the
        one the cap then judges.
        """
        book = [p for p in self._book(symbol)
                if p.asset_class == asset_class]
        long_units = sum((p.units for p in book
                          if p.side == "long"), Fraction(0))
        short_units = sum((p.units for p in book
                           if p.side == "short"), Fraction(0))
        matched_before = min(long_units, short_units)
        new_units = Fraction(notional_cents) / asset_usd_cents
        if side == "long":
            long_units += new_units
        else:
            short_units += new_units
        matched_after = min(long_units, short_units)
        total = self.matched_open_notional_cents(asset_class)
        if symbol in self._last_asset_cents and book:
            total -= matched_before * self._last_asset_cents[symbol]
        return total + matched_after * asset_usd_cents

    def _sweep_overflow(self, asset_class, btc_usd_cents):
        """Sweep this class's sub-fund excess over 7.5% to treasury.

        Called only after an opening/closing fee credit to that
        class. Exact Fraction qBTC: sub-fund plus treasury is
        unchanged by the sweep. Capped at cumulative credited
        fees less prior sweeps, so seeded principal is never
        swept (see module docstring). Zero matched open notional
        sweeps nothing. Frozen while the class is in emergency
        settlement: runoff must not sweep cover ahead of the
        positions that remain. Returns cents swept.
        """
        if asset_class in self._settlement_classes:
            return Fraction(0)
        overflow_cents = D.book_insurance_overflow_cents(
            "perp", self.insurance[asset_class] * btc_usd_cents,
            self.matched_open_notional_cents(asset_class))
        sweepable_qbtc = self._fee_balance[asset_class]
        swept_qbtc = min(overflow_cents / btc_usd_cents,
                         sweepable_qbtc)
        if swept_qbtc > 0:
            self.insurance[asset_class] -= swept_qbtc
            self.treasury += swept_qbtc
            self._overflow_swept[asset_class] += swept_qbtc
            self._fee_balance[asset_class] -= swept_qbtc
        return swept_qbtc * btc_usd_cents

    def _refresh_empty(self, asset_class, hour):
        live = any(not p.closed and p.asset_class == asset_class
                   for p in self.positions.values())
        if live:
            self._empty_since[asset_class] = None
        elif hour is not None and self._empty_since[asset_class] is None:
            self._empty_since[asset_class] = hour

    def _require_dormant(self, asset_class, hour):
        """Provable dormancy gate shared by wind-down and closure."""
        D._check_class(asset_class)
        if isinstance(hour, bool) or not isinstance(hour, int) or hour < 0:
            raise PerpError("hour must be a non-negative integer")
        empty_since = self._empty_since[asset_class]
        if empty_since is None:
            raise PerpError(
                f"class {asset_class} is not provably dormant")
        if hour - empty_since < D.PERP_WIND_DOWN_DORMANT_HOURS:
            raise PerpError(
                f"class {asset_class} dormant since hour "
                f"{empty_since}; wind-down at hour "
                f"{empty_since + D.PERP_WIND_DOWN_DORMANT_HOURS}")
        return empty_since

    def declare_emergency_closure(self, asset_class, trigger,
                                  attesting_operators, evidence_hash,
                                  symbol=None, hour=None):
        """Declare terminal settlement mode for a symbol or class.

        Valid only under ``decisions.closure_decision``: a
        qualifying trigger, 9-of-11 operators and an anchored
        evidence hash. ``symbol`` scopes the open/funding halt
        to that symbol (its tier-mates keep trading); without
        it the whole class enters settlement, new seed and the
        overflow sweep halt too, and formal closure needs no
        dormancy wait once the book empties. Close, top-up and
        liquidation are never halted and nothing is
        force-settled. An invalid declaration mutates nothing;
        re-declaring the same scope is idempotent.
        """
        D._check_class(asset_class)
        if hour is not None and (isinstance(hour, bool)
                                 or not isinstance(hour, int)
                                 or hour < 0):
            raise PerpError("hour must be a non-negative integer")
        if symbol is not None and (not isinstance(symbol, str)
                                   or not symbol):
            raise PerpError("symbol must be a non-empty name")
        if symbol is not None:
            self._check_symbol_class(symbol, asset_class)
        if asset_class in self._closed_classes:
            raise PerpError(f"class {asset_class} is formally closed")
        try:
            decision = D.closure_decision(trigger,
                                          attesting_operators,
                                          evidence_hash)
        except ValueError as exc:
            raise PerpError(str(exc)) from exc
        result = {"kind": "emergency_closure", "class": asset_class,
                  "symbol": symbol, "trigger": trigger,
                  "attesting_operators": attesting_operators,
                  "evidence_hash": evidence_hash, "hour": hour,
                  "declared": decision["declared"],
                  "already_declared": False}
        if not decision["declared"]:
            return result
        if symbol is None:
            result["already_declared"] = \
                asset_class in self._settlement_classes
            self._settlement_classes.add(asset_class)
            if hour is not None and \
                    asset_class not in self._settlement_since:
                self._settlement_since[asset_class] = hour
        else:
            result["already_declared"] = \
                (asset_class, symbol) in self._settlement_symbols
            self._settlement_symbols.add((asset_class, symbol))
        if not result["already_declared"]:
            self.events.append(result)
        return result


    def _asset_halted(self, asset_class, symbol, hour):
        """Whether a reversible halt covers this symbol now.

        A missing hour cannot prove expiry, so it fails closed
        for new opening only; exits never consult this.
        """
        record = self._asset_halts.get((asset_class, symbol))
        return record is not None and \
            (hour is None or hour < record["until_hour"])

    def declare_asset_halt(self, asset_class, symbol, trigger,
                           attesting_operators, evidence_hash, hour):
        """Stage-one reversible halt of one symbol (7-of-11).

        Halts new opening for this symbol only for 72 logical
        hours (tier-mates keep going, unlike the global pause)
        while a 9-of-11 closure vote assembles; at most two
        extensions with renewed evidence (216 hours per episode,
        cooldown re-halts count), then closure or lapse. Exits
        never halt. A refused declaration mutates nothing.
        """
        D._check_class(asset_class)
        if not isinstance(symbol, str) or not symbol:
            raise PerpError("symbol must be a non-empty name")
        self._check_symbol_class(symbol, asset_class)
        if asset_class in self._closed_classes:
            raise PerpError(f"class {asset_class} is formally closed")
        key = (asset_class, symbol)
        try:
            record, decision = D.asset_halt_transition(
                self._asset_halts.get(key), trigger,
                attesting_operators, evidence_hash, hour)
        except ValueError as exc:
            raise PerpError(str(exc)) from exc
        result = {"kind": "asset_halt", "class": asset_class,
                  "symbol": symbol, "trigger": trigger,
                  "attesting_operators": attesting_operators,
                  "evidence_hash": evidence_hash, "hour": hour,
                  **decision}
        if decision["declared"]:
            self._asset_halts[key] = record
            self.events.append(result)
        return result

    def lift_asset_halt(self, asset_class, symbol,
                        attesting_operators, evidence_hash, hour):
        """Lift a reversible asset halt early (same 7-of-11 bar)."""
        D._check_class(asset_class)
        if not isinstance(symbol, str) or not symbol:
            raise PerpError("symbol must be a non-empty name")
        self._check_symbol_class(symbol, asset_class)
        key = (asset_class, symbol)
        try:
            record, decision = D.asset_halt_lift(
                self._asset_halts.get(key), attesting_operators,
                evidence_hash, hour)
        except ValueError as exc:
            raise PerpError(str(exc)) from exc
        result = {"kind": "asset_halt_lift", "class": asset_class,
                  "symbol": symbol,
                  "attesting_operators": attesting_operators,
                  "evidence_hash": evidence_hash, "hour": hour,
                  **decision}
        if decision["lifted"]:
            self._asset_halts[key] = record
            self.events.append(result)
        return result

    @property
    def systemic_btc_halt(self):
        """The shared system-wide BTC halt state object.

        Pass this to another book's constructor to wire both
        books to one halt (ORACLE_SPEC section 7).
        """
        return self._systemic_btc_halt

    @property
    def _btc_breaker_halt(self):
        return self._systemic_btc_halt.record

    @_btc_breaker_halt.setter
    def _btc_breaker_halt(self, record):
        self._systemic_btc_halt.record = record

    def breaker_halt(self, symbol):
        """Latched section 5.3 halt record for a symbol, or None."""
        record = self._breaker_halts.get(symbol)
        return None if record is None else dict(record)

    def btc_breaker_halt(self):
        """Latched system-wide BTC halt record, or None."""
        record = self._btc_breaker_halt
        return None if record is None else dict(record)

    def _latch_breaker(self, symbol, trigger, minute):
        """Latch one tripped trigger at its own scope.

        Asset-leg triggers latch the symbol; BTC-leg triggers
        latch the system-wide BTC halt (ORACLE_SPEC section 7)
        instead of the attempted symbol, so lifting it reopens
        every symbol at once and no symbol carries a second,
        redundant halt for a collateral-leg fault.
        """
        if trigger in ("btc_price_move", "btc_oracle_disagreement"):
            result = self._systemic_btc_halt.trip(trigger, minute)
            self.events.append({"kind": "btc_breaker_halt",
                                "symbol": symbol, **result})
        else:
            record, result = D.breaker_halt_trip(
                self._breaker_halts.get(symbol), trigger, minute)
            self._breaker_halts[symbol] = record
            self.events.append({"kind": "breaker_halt",
                                "symbol": symbol, **result})

    def _trip_breakers(self, symbol, trips, minute):
        """Latch every tripped scope, audit, refuse the open.

        All scopes latch, not only the first trigger's: an
        attempt tripping both an asset trigger and a BTC-leg
        trigger leaves both halts standing, so lifting one
        never silently clears the other. The refusal names
        the first trigger, as before.
        """
        for trigger, _message in trips:
            self._latch_breaker(symbol, trigger, minute)
        raise PerpError(
            trips[0][1] + "; halt latched until two consecutive "
            "clean oracle rounds or a 7-of-11 vote after "
            "1 hour (ORACLE_SPEC.md section 5)")

    def report_btc_oracle_round(self, spread_bps, corroborated):
        """Report one BTC/USD oracle round against the BTC halt.

        Same clean rule as a symbol round (spread strictly
        under 100 bps, second source corroborating); two
        consecutive clean BTC rounds lift the system-wide
        halt. A symbol's rounds never lift it, and BTC rounds
        never lift a symbol halt. No active halt: no-op.
        """
        was_halted = self._systemic_btc_halt.halted
        try:
            result = self._systemic_btc_halt.report_round(
                spread_bps, corroborated)
        except ValueError as exc:
            raise PerpError(str(exc)) from exc
        if was_halted:
            self.events.append({"kind": "btc_oracle_round",
                                "spread_bps": spread_bps,
                                "corroborated": corroborated,
                                **result})
        return {"kind": "btc_oracle_round",
                "spread_bps": spread_bps,
                "corroborated": corroborated, **result}

    def lift_btc_breaker_halt(self, attesting_operators, minute):
        """Lift the system-wide BTC halt by 7-of-11 after >1h.

        Same vote rule as a symbol halt; a refused lift
        mutates nothing.
        """
        try:
            result = self._systemic_btc_halt.vote_lift(
                attesting_operators, minute)
        except ValueError as exc:
            raise PerpError(str(exc)) from exc
        out = {"kind": "btc_breaker_halt_lift",
               "attesting_operators": attesting_operators,
               "minute": minute, **result}
        if result["lifted"]:
            self.events.append(out)
        return out

    def report_oracle_round(self, symbol, spread_bps, corroborated):
        """Report one oracle round against a latched halt.

        A clean round (spread strictly under 100 bps and a
        second source corroborating) advances the count; two
        consecutive clean rounds lift the halt automatically.
        Any non-clean round resets the count. With no active
        halt this is a no-op. Open attempts never count as
        rounds -- the oracle layer reports rounds, a minter
        cannot lift its own halt by trying.
        """
        if not isinstance(symbol, str) or not symbol:
            raise PerpError("symbol must be a non-empty name")
        try:
            record, result = D.breaker_halt_round(
                self._breaker_halts.get(symbol), spread_bps,
                corroborated)
        except ValueError as exc:
            raise PerpError(str(exc)) from exc
        if symbol in self._breaker_halts:
            if record is None:
                del self._breaker_halts[symbol]
            else:
                self._breaker_halts[symbol] = record
            self.events.append({"kind": "oracle_round",
                                "symbol": symbol,
                                "spread_bps": spread_bps,
                                "corroborated": corroborated,
                                **result})
        return {"kind": "oracle_round", "symbol": symbol,
                "spread_bps": spread_bps,
                "corroborated": corroborated, **result}

    def lift_breaker_halt(self, symbol, attesting_operators, minute):
        """Lift a latched halt by 7-of-11 vote after >1 hour.

        The escape hatch when the oracle never produces two
        clean rounds; exactly 60 minutes is not enough, and a
        halt latched without a clock cannot prove its age. A
        refused lift mutates nothing.
        """
        if not isinstance(symbol, str) or not symbol:
            raise PerpError("symbol must be a non-empty name")
        try:
            record, result = D.breaker_halt_vote_lift(
                self._breaker_halts.get(symbol),
                attesting_operators, minute)
        except ValueError as exc:
            raise PerpError(str(exc)) from exc
        out = {"kind": "breaker_halt_lift", "symbol": symbol,
               "attesting_operators": attesting_operators,
               "minute": minute, **result}
        if result["lifted"]:
            del self._breaker_halts[symbol]
            self.events.append(out)
        return out

    def record_oracle_print(self, asset_class, symbol, hour):
        """Record a verified oracle print; lifts staleness settlement.

        Models ingestion of a fresh quorum-attested print (the
        attestation/freshness gates live in the oracle layer);
        caller-supplied prices in mint/open/redeem/close never
        reset this clock, or minting on a stale print would
        prove its own freshness. Prints must move forward: a
        backdated or duplicate hour records nothing. A fresh
        print lifts staleness settlement for the symbol -- the
        oracle is demonstrably alive -- but never lifts a
        9-of-11 emergency settlement or a 7-of-11 asset halt.
        """
        D._check_class(asset_class)
        if not isinstance(symbol, str) or not symbol:
            raise PerpError("symbol must be a non-empty name")
        self._check_symbol_class(symbol, asset_class)
        if isinstance(hour, bool) or not isinstance(hour, int) \
                or hour < 0:
            raise PerpError("hour must be a non-negative integer")
        key = (asset_class, symbol)
        last = self._last_oracle_print_hour.get(key)
        if last is not None and hour <= last:
            raise PerpError(
                f"oracle print hour {hour} does not move past "
                f"last recorded print hour {last}")
        self._last_oracle_print_hour[key] = hour
        lifted = key in self._staleness_settlement_symbols
        self._staleness_settlement_symbols.discard(key)
        result = {"kind": "oracle_print", "class": asset_class,
                  "symbol": symbol, "hour": hour,
                  "staleness_settlement_lifted": lifted}
        self.events.append(result)
        return result

    def declare_oracle_staleness_settlement(self, asset_class,
                                            symbol, hour):
        """Permissionless 90-day oracle-staleness fallback.

        Anyone may declare once no verified print for the
        symbol has been recorded for 2,160 logical hours: the
        operators themselves may be dead, so no vote can be
        required. Symbol-scoped only (tier-mates keep going),
        exits never halt, nothing is force-settled or
        distributed, and a fresh verified print lifts it -- so
        censoring the oracle for 90 days cannot kill a class
        or move funds, it only stops new activity against a
        dead print. No recorded print proves nothing.
        Idempotent; a refused declaration mutates nothing.
        """
        D._check_class(asset_class)
        if not isinstance(symbol, str) or not symbol:
            raise PerpError("symbol must be a non-empty name")
        self._check_symbol_class(symbol, asset_class)
        if asset_class in self._closed_classes:
            raise PerpError(f"class {asset_class} is formally closed")
        key = (asset_class, symbol)
        try:
            decision = D.oracle_staleness_decision(
                self._last_oracle_print_hour.get(key), hour)
        except ValueError as exc:
            raise PerpError(str(exc)) from exc
        result = {"kind": "oracle_staleness_settlement",
                  "class": asset_class, "symbol": symbol,
                  "hour": hour,
                  "last_print_hour":
                      self._last_oracle_print_hour.get(key),
                  "already_declared":
                      key in self._staleness_settlement_symbols,
                  **decision}
        if decision["declared"] and not result["already_declared"]:
            self._staleness_settlement_symbols.add(key)
            self.events.append(result)
        return result

    def wind_down(self, asset_class, hour):
        """Release a dormant class's fee layer to the treasury.

        Permissionless and idempotent. Refused unless the class
        has had no open position for at least
        ``PERP_WIND_DOWN_DORMANT_HOURS`` logical hours (a class
        that never opened, is still live, or emptied without a
        recorded hour cannot prove dormancy). Sweeps exactly
        the unconsumed fee layer in qBTC -- no price is needed,
        so no oracle print can enlarge it -- and leaves seeded
        principal in place for reopening. Returns qBTC swept.
        """
        empty_since = self._require_dormant(asset_class, hour)
        swept = self._fee_balance[asset_class]
        if swept > 0:
            self.insurance[asset_class] -= swept
            self.treasury += swept
            self._overflow_swept[asset_class] += swept
            self._fee_balance[asset_class] = Fraction(0)
        self.events.append({"kind": "wind_down", "class": asset_class,
                            "hour": hour, "empty_since": empty_since,
                            "swept_qbtc": swept,
                            "remaining_qbtc":
                                self.insurance[asset_class]})
        return swept

    def _distribute_closure(self, asset_class, retained_qbtc):
        """Sweep fee layer + return principal above a retention.

        ``retained_qbtc`` (the dust-tail reserve, zero for an
        ordinary closure) stays in the sub-fund: the fee layer
        sweeps only above it and principal returns pro-rata by
        recorded seed only above what remains retained, so
        neither operators nor seeders are paid ahead of a dust
        claim. Legacy unrecorded seed's share stays locked as
        before. Returns (fee_swept_qbtc, payouts).
        """
        distributable = self.insurance[asset_class] - retained_qbtc
        fee_swept = min(self._fee_balance[asset_class],
                        max(distributable, Fraction(0)))
        if fee_swept > 0:
            self.insurance[asset_class] -= fee_swept
            self.treasury += fee_swept
            self._overflow_swept[asset_class] += fee_swept
            self._fee_balance[asset_class] -= fee_swept
        principal = self.insurance[asset_class] - retained_qbtc
        recorded = {}
        total_seed = Fraction(0)
        for cls, seeder, qbtc, _hour in self.seed_ledger:
            if cls != asset_class:
                continue
            total_seed += qbtc
            if seeder is not None:
                recorded[seeder] = recorded.get(seeder, Fraction(0)) + qbtc
        payouts = {}
        if principal > 0 and total_seed > 0:
            for seeder, seeded in recorded.items():
                payouts[seeder] = principal * seeded / total_seed
        paid = sum(payouts.values(), Fraction(0))
        self.insurance[asset_class] -= paid
        self._out += paid
        return fee_swept, payouts

    def close_class(self, asset_class, hour, btc_usd_cents=None):
        """Formally close a dormant class and return its principal.

        The only act that moves seeded principal (tribunal
        2026-12-16, DECISIONS.md section 5). Requires the same
        provable 4,320-hour dormancy as ``wind_down``, so live
        cover can never be stripped and no position can be
        stranded without its sub-fund -- or, after a class-wide
        emergency declaration, an empty book closes immediately:
        the 9-of-11 declaration substitutes for the dormancy
        wait, never for emptiness. Dust-tail exception
        (DECISIONS.md section 5): after 4,320 hours in class-wide
        settlement, aggregate remaining gross notional at last
        known prices of at most US$ 1,000 closes retaining 100%
        of that notional in qBTC (converted at
        ``btc_usd_cents``, capped by the balance) as a reserve
        claimable indefinitely; fee layer and principal above
        the reserve distribute as below, dust close and
        liquidation never halt, and once the book finally
        empties a further call releases the unspent reserve the
        same way. The unconsumed fee layer otherwise sweeps to
        the treasury exactly as in wind-down; the remaining
        principal is shared pro-rata by recorded seed
        (``seed_ledger``), so principal already consumed by
        insurance draws is a loss the class's seeders share in
        proportion to what each posted -- nobody receives more
        than the class still holds, and no other class or book
        is touched. The share attributable to legacy unrecorded
        seed (``seeder=None``) stays locked in the sub-fund:
        there is no owner to return it to, and sweeping it to
        the treasury would pay operators for the book's death.
        Closure is terminal and idempotent: a closed class
        refuses new opens and new seed, and a second call pays
        nothing again while dust remains open. Returns a dict
        with per-seeder ``payouts`` (qBTC), ``fee_swept_qbtc``
        and ``locked_qbtc``.
        """
        D._check_class(asset_class)
        if asset_class in self._closed_classes:
            if isinstance(hour, bool) or not isinstance(hour, int) \
                    or hour < 0:
                raise PerpError(
                    "hour must be a non-negative integer")
            live = any(not p.closed and p.asset_class == asset_class
                       for p in self.positions.values())
            fee_swept, payouts = Fraction(0), {}
            if not live and self._dust_reserve[asset_class] > 0:
                fee_swept, payouts = self._distribute_closure(
                    asset_class, Fraction(0))
                self._dust_reserve[asset_class] = Fraction(0)
            result = {"kind": "class_closure", "class": asset_class,
                      "hour": hour, "already_closed": True,
                      "emergency": asset_class
                      in self._settlement_classes,
                      "dust_tail": False,
                      "payouts": payouts,
                      "fee_swept_qbtc": fee_swept,
                      "locked_qbtc": self.insurance[asset_class]}
            if fee_swept or payouts:
                self.events.append(result)
            return result
        emergency = asset_class in self._settlement_classes
        dust_cents = None
        reserve = Fraction(0)
        if emergency:
            if isinstance(hour, bool) or not isinstance(hour, int) \
                    or hour < 0:
                raise PerpError(
                    "hour must be a non-negative integer")
            live = [p for p in self.positions.values()
                    if not p.closed and p.asset_class == asset_class]
            empty_since = self._empty_since[asset_class]
            if live:
                since = self._settlement_since.get(asset_class)
                dust_cents = sum(
                    (p.units * self._last_asset_cents[p.symbol]
                     for p in live), Fraction(0))
                if btc_usd_cents is None or since is None \
                        or hour - since \
                        < D.DUST_TAIL_SETTLEMENT_HOURS \
                        or dust_cents > D.DUST_TAIL_MAX_CENTS:
                    raise PerpError(
                        f"class {asset_class} in emergency "
                        "settlement still has open positions "
                        f"(dust-tail closure needs "
                        f"{D.DUST_TAIL_SETTLEMENT_HOURS} settlement "
                        f"hours, aggregate notional at most "
                        f"US$ {D.DUST_TAIL_MAX_CENTS // 100} and a "
                        "BTC price)")
                if isinstance(btc_usd_cents, bool) \
                        or not isinstance(btc_usd_cents, int) \
                        or btc_usd_cents <= 0:
                    raise PerpError(
                        "btc price must be positive cents")
                reserve = min(
                    self.insurance[asset_class],
                    dust_cents * D.DUST_TAIL_RESERVE_BPS / D.BPS
                    / btc_usd_cents)
            else:
                dust_cents = None
        else:
            empty_since = self._require_dormant(asset_class, hour)
        fee_swept, payouts = self._distribute_closure(
            asset_class, reserve)
        self._dust_reserve[asset_class] = reserve
        self._closed_classes.add(asset_class)
        result = {"kind": "class_closure", "class": asset_class,
                  "hour": hour, "empty_since": empty_since,
                  "already_closed": False, "emergency": emergency,
                  "dust_tail": dust_cents is not None,
                  "dust_notional_cents": dust_cents,
                  "dust_reserve_qbtc": reserve,
                  "payouts": payouts,
                  "fee_swept_qbtc": fee_swept,
                  "locked_qbtc": self.insurance[asset_class]}
        self.events.append(result)
        return result

    def margin_value_cents(self, pos, btc_usd_cents):
        """Settled margin balance valued in cents at the BTC price."""
        return pos.margin * btc_usd_cents

    def liquidation_level_cents(self, pos):
        return Fraction(D.perp_liquidation_level_cents(
            pos.entry_notional_cents, pos.asset_class, pos.leverage))

    def liquidatable(self, pos, btc_usd_cents):
        """At/below the level on settled margin (call settle first)."""
        if pos.closed:
            return False
        return (self.margin_value_cents(pos, btc_usd_cents)
                <= self.liquidation_level_cents(pos))

    # -- lifecycle ------------------------------------------------
    def open(self, owner, symbol, asset_class, side, notional_cents,
             leverage, btc_usd_cents, asset_usd_cents, hour=0,
             corroborated=False, btc_corroborated=False,
             oracle_spread_bps=None, btc_spread_bps=None,
             fix_delay_minutes=None, fix_window_minutes=None,
             minute=None):
        """Post decided margin and open a long/short perp.

        Margin is supplied from outside and booked as inflow.
        Leverage above the class cap (2x A/B, 1x C) is refused.
        ``corroborated`` is the section 5.3 breaker input for
        the asset leg (second independent source / window
        elapsed / ex-date drop); ``btc_corroborated`` is the
        same input for the BTC/USD margin leg. Both must be
        bools, a truthy string must not silently disable a
        breaker. ``minute`` is the logical minute a tripped
        breaker latches its halt at (else ``hour`` x 60).
        Returns the new position id.

        Every input is validated before any mutation -- a
        refused open never settles the existing book, never
        latches a halt on a malformed input and never pins a
        symbol's class; the first accepted open pins it.
        """
        # Validate everything first: types, names, hour, fee.
        self._check_name("owner", owner)
        self._check_name("symbol", symbol)
        D._check_class(asset_class)
        if side not in ("long", "short"):
            raise PerpError(f"unknown side: {side!r}")
        self._check_int("notional_cents", notional_cents,
                        minimum=1)
        self._check_int("leverage", leverage)
        self._check_prices(btc_usd_cents, asset_usd_cents)
        self._check_hour(hour)
        if not isinstance(corroborated, bool) \
                or not isinstance(btc_corroborated, bool):
            raise PerpError(
                "corroborated and btc_corroborated must be bools")
        if minute is not None:
            self._check_int("minute", minute, minimum=0)
        try:
            margin_cents = D.perp_margin_cents(
                notional_cents, asset_class, leverage)
            fee_cents = D.perp_fee_cents(notional_cents)
        except ValueError as exc:
            raise PerpError(str(exc)) from exc
        # Class pinning precedes every halt/breaker judgement:
        # a divergent class refuses with state unchanged and
        # must not latch a halt either.
        self._check_symbol_class(symbol, asset_class)
        if asset_class in self._closed_classes:
            raise PerpError(f"class {asset_class} is formally closed")
        if asset_class in self._settlement_classes \
                or (asset_class, symbol) in self._settlement_symbols:
            raise PerpError(
                f"{symbol} is in emergency settlement; "
                "opening halted permanently, exits open")
        if self._asset_halted(asset_class, symbol, hour):
            raise PerpError(
                f"{symbol} is under a reversible asset halt; "
                "opening halted until hour "
                f"{self._asset_halts[(asset_class, symbol)]['until_hour']}, "
                "exits open")
        if (asset_class, symbol) \
                in self._staleness_settlement_symbols:
            raise PerpError(
                f"{symbol} is in oracle-staleness settlement; "
                "opening halted until a fresh verified oracle "
                "print, exits open")
        # Breaker inputs were validated above; judging triggers
        # now: a malformed spread/fix input refuses the open
        # but must never latch a halt (trips latch only after
        # every trigger is judged). A well-formed tripping
        # input latches the symbol's halt (ORACLE_SPEC
        # section 5), before settle-on-open.
        trip_minute = minute if minute is not None else hour * 60
        trips = []
        for trigger, label, spread in (
                ("oracle_disagreement", "oracle",
                 oracle_spread_bps),
                ("btc_oracle_disagreement", "BTC/USD oracle",
                 btc_spread_bps)):
            if spread is None:
                continue
            try:
                tripped = D.oracle_disagreement_tripped(spread)
            except ValueError as exc:
                raise PerpError(str(exc)) from exc
            if tripped:
                trips.append((
                    trigger,
                    f"{label} disagreement {spread} bps exceeds "
                    f"1%; circuit breaker halts opening, exits "
                    f"open (WHITEPAPER.md section 5.3)"))
        if (fix_delay_minutes is None) \
                != (fix_window_minutes is None):
            raise PerpError(
                "fix_delay_minutes and fix_window_minutes must "
                "be reported together or not at all")
        if fix_delay_minutes is not None:
            try:
                fix_tripped = D.settlement_fix_tripped(
                    fix_delay_minutes, fix_window_minutes)
            except ValueError as exc:
                raise PerpError(str(exc)) from exc
            if fix_tripped:
                trips.append((
                    "settlement_fix",
                    f"{symbol} settlement fix is "
                    f"{fix_delay_minutes} minutes past due, "
                    f"beyond its {fix_window_minutes}-minute "
                    "publication window; circuit breaker halts "
                    "opening, exits open "
                    "(WHITEPAPER.md section 5.3)"))
        reference = self._breaker_ref_cents.get(symbol)
        if reference is not None and not corroborated:
            try:
                tripped = D.circuit_breaker_tripped(
                    reference, asset_usd_cents)
            except ValueError as exc:
                raise PerpError(str(exc)) from exc
            if tripped:
                trips.append((
                    "price_move",
                    f"{symbol} print {asset_usd_cents} cents "
                    "moved more than 10% from the last accepted "
                    f"open print {reference} cents without "
                    "corroboration; circuit breaker halts "
                    "opening, exits open "
                    "(WHITEPAPER.md section 5.3)"))
        btc_reference = self._breaker_btc_ref_cents
        if btc_reference is not None and not btc_corroborated:
            try:
                btc_tripped = D.circuit_breaker_tripped(
                    btc_reference, btc_usd_cents)
            except ValueError as exc:
                raise PerpError(str(exc)) from exc
            if btc_tripped:
                trips.append((
                    "btc_price_move",
                    f"BTC/USD print {btc_usd_cents} cents moved "
                    "more than 10% from the last accepted open "
                    f"print {btc_reference} cents without "
                    "corroboration; circuit breaker halts "
                    "opening, exits open "
                    "(WHITEPAPER.md section 5.3)"))
        if trips:
            self._trip_breakers(symbol, trips, trip_minute)
        halt = self._breaker_halts.get(symbol)
        if halt is not None:
            raise PerpError(
                f"{symbol} is under a latched circuit-breaker "
                f"halt ({halt['trigger']}); opening halted until "
                "two consecutive clean oracle rounds or a "
                "7-of-11 vote after 1 hour, exits open "
                "(ORACLE_SPEC.md section 5)")
        if self._btc_breaker_halt is not None:
            raise PerpError(
                "system-wide BTC/USD circuit-breaker halt "
                f"({self._btc_breaker_halt['trigger']}); opening "
                "halted for every symbol until two consecutive "
                "clean BTC oracle rounds or a 7-of-11 vote "
                "after 1 hour, exits open "
                "(ORACLE_SPEC.md section 7)")
        cap = self.oi_caps[asset_class]
        if cap is not None:
            projected = self._projected_matched_cents(
                asset_class, symbol, side, notional_cents,
                asset_usd_cents)
            # Grandfathered interest above a lowered or
            # price-appreciated-over cap does not block an open
            # that grows matched interest by nothing (an unmatched
            # side); only growth past the cap is refused.
            baseline = self._projected_matched_cents(
                asset_class, symbol, side, 0, asset_usd_cents)
            if projected > cap and projected > baseline:
                raise PerpError(
                    f"open would take class {asset_class} matched "
                    f"open interest to {projected} cents, above "
                    f"its cap of {cap} cents")
        # Settle the existing book at this print before the new
        # position joins it: otherwise the newcomer would share
        # variation margin from before it existed and the last
        # known price would jump unsettled (conservation break
        # reproduced 2026-12-17). After every refusal check
        # (validation, pin, halts, breaker, cap), so a refused
        # open still mutates nothing.
        book_was_empty = not self._book(symbol, asset_class)
        if not book_was_empty:
            self.settle(symbol, btc_usd_cents, asset_usd_cents)
        margin = Fraction(margin_cents) / btc_usd_cents
        # Opening fee (0.05% of notional) is paid on top of margin,
        # never counted toward it, and credited in full to this
        # class's perp sub-fund -- the replenishment stream.
        # fee_cents was computed during validation, before any
        # mutation, so it cannot fail here after settle-on-open.
        fee_qbtc = Fraction(fee_cents) / btc_usd_cents
        self.insurance[asset_class] += fee_qbtc
        self._fees_credited[asset_class] += fee_qbtc
        self._fee_balance[asset_class] += fee_qbtc
        self._in += margin + fee_qbtc
        pid = self._next_pid
        self._next_pid += 1
        self.positions[pid] = PerpPosition(
            pid, owner, symbol, asset_class, side, leverage,
            Fraction(notional_cents) / asset_usd_cents,
            asset_usd_cents, notional_cents, margin, hour)
        self._last_asset_cents[symbol] = asset_usd_cents
        self._breaker_ref_cents[symbol] = asset_usd_cents
        self._breaker_btc_ref_cents = btc_usd_cents
        # Accepted open pins the symbol's class (a refused open
        # pins nothing) and, when it starts a live episode,
        # anchors the funding clock at the 8-hour grid boundary
        # at or before the opening hour -- skipping intervals
        # the book sat empty, never moving the anchor backwards.
        self._symbol_class[symbol] = asset_class
        if book_was_empty:
            boundary = (hour // FUNDING_INTERVAL_HOURS) \
                * FUNDING_INTERVAL_HOURS
            anchor = self._funding_anchor_hour.get(symbol)
            if anchor is None or boundary > anchor:
                self._funding_anchor_hour[symbol] = boundary
        # Fee credited above; sweep any excess over 7.5% of the
        # class's matched open notional, this position included.
        swept_cents = self._sweep_overflow(asset_class, btc_usd_cents)
        self._refresh_empty(asset_class, hour)
        self.events.append({"kind": "open", "pid": pid, "symbol": symbol,
                            "class": asset_class, "side": side,
                            "leverage": leverage,
                            "notional_cents": Fraction(notional_cents),
                            "margin_cents": Fraction(margin_cents),
                            "fee_cents": Fraction(fee_cents),
                            "overflow_swept_cents": swept_cents})
        return pid

    def top_up(self, pid, qbtc):
        pos = self._open(pid)
        qbtc = self._check_qbtc("top-up", qbtc)
        pos.margin += qbtc
        self._in += qbtc
        self.events.append({"kind": "top_up", "pid": pid,
                            "symbol": pos.symbol, "qbtc": qbtc})

    def seed_insurance(self, asset_class, qbtc, seeder=None,
                       hour=None):
        """Book insurance sub-fund inflow (seeding, in a live system).

        Deliberately no overflow sweep here: seed is cover posted
        ahead of open interest for the cap gate, and sweeping it
        against today's smaller matched notional would defeat the
        gate. The next fee credit sweeps any excess then standing.
        """
        D._check_class(asset_class)
        qbtc = self._check_qbtc("insurance seed", qbtc)
        if seeder is not None and (not isinstance(seeder, str)
                                   or not seeder.strip()
                                   or seeder != seeder.strip()):
            raise PerpError(
                "seeder must be a non-blank name with no "
                "surrounding whitespace, or None")
        self._check_hour(hour, allow_none=True)
        if asset_class in self._closed_classes:
            raise PerpError(f"class {asset_class} is formally closed")
        if asset_class in self._settlement_classes:
            raise PerpError(
                f"class {asset_class} is in emergency settlement; "
                "new seed refused")
        self.insurance[asset_class] += qbtc
        self._in += qbtc
        # Recorded prospectively so a formal class closure can
        # return principal to its owners; dormancy alone never
        # moves it (wind-down sweeps the fee layer only).
        self.seed_ledger.append((asset_class, seeder, qbtc, hour))

    def close(self, pid, btc_usd_cents, asset_usd_cents, hour=None):
        """Settle at the current price and release the margin.

        Refused when the settled margin is negative: that position
        belongs to liquidation (and possibly the insurance draw),
        not to a voluntary exit that walks away from the gap.
        Before anything is paid out, every other negative-margin
        position in the same symbol and class is liquidated at
        this print (insurance draw, then haircut on the winners
        including this position), so a winner cannot withdraw
        unbacked profit ahead of an insolvent counterparty and
        strand the gap as unallocated haircut -- closing first
        pays exactly what liquidating the insolvent first pays
        (module docstring vector). Inputs are validated before
        settlement, so a malformed close settles nothing.
        Returns qBTC paid to the owner.
        """
        pos = self._open(pid)
        self._check_prices(btc_usd_cents, asset_usd_cents)
        self._check_hour(hour, allow_none=True)
        _book, deltas, _m, _t = self._settle_plan(
            pos.symbol, btc_usd_cents, asset_usd_cents)
        if pos.margin + deltas.get(pos.pid, Fraction(0)) < 0:
            raise PerpError("negative margin: liquidate, do not close")
        self.settle(pos.symbol, btc_usd_cents, asset_usd_cents)
        adl = self._resolve_insolvent(pos, btc_usd_cents,
                                      asset_usd_cents, hour)
        # Voluntary-closing fee: 0.05% of current notional, taken
        # from the released margin and credited in full to this
        # class's perp sub-fund. Capped by the margin that exists
        # (remainder forgiven, recorded): exit is never blocked
        # and the fee never creates a shortfall or an insurance
        # draw. Liquidation pays no closing fee.
        notional_cents = pos.units * asset_usd_cents
        fee_due_cents = notional_cents * D.PERP_FEE_BPS / D.BPS
        fee_cents = min(fee_due_cents,
                        pos.margin * btc_usd_cents)
        fee_qbtc = fee_cents / btc_usd_cents
        self.insurance[pos.asset_class] += fee_qbtc
        self._fees_credited[pos.asset_class] += fee_qbtc
        self._fee_balance[pos.asset_class] += fee_qbtc
        # Sweep before marking closed, so the ceiling is measured
        # against the matched notional this fee was charged on,
        # closing position included. The sweep touches only the
        # sub-fund excess; the owner's payout below is unaffected.
        swept_cents = self._sweep_overflow(pos.asset_class,
                                           btc_usd_cents)
        paid = pos.margin - fee_qbtc
        pos.margin = Fraction(0)
        pos.closed = True
        self._refresh_empty(pos.asset_class, hour)
        self._out += paid
        self.events.append({"kind": "close", "pid": pid,
                            "symbol": pos.symbol, "paid_qbtc": paid,
                            "fee_cents": fee_cents,
                            "fee_forgiven_cents":
                                fee_due_cents - fee_cents,
                            "overflow_swept_cents": swept_cents,
                            "adl_liquidated_pids":
                                [r["pid"] for r in adl]})
        return paid

    # -- variation margin -----------------------------------------
    def _settle_plan(self, symbol, btc_usd_cents, asset_usd_cents):
        """The settlement ``settle`` would book, mutating nothing.

        Returns (book, {pid: qBTC margin delta}, matched units,
        cents to longs). Close and liquidation judge their
        refusal on this plan first, so a refused exit moves no
        margin -- the module contract -- instead of settling
        the whole book (and repricing the symbol's last known
        price, which caps, sweeps and the dust tail measure)
        at a print whose exit was then refused.
        """
        book = self._pinned_book(symbol)
        long_units = sum((p.units for p in book if p.side == "long"),
                         Fraction(0))
        short_units = sum((p.units for p in book if p.side == "short"),
                          Fraction(0))
        matched = min(long_units, short_units)
        to_longs = Fraction(0)
        deltas = {}
        for pos in book:
            delta = asset_usd_cents - pos.last_asset_cents
            side_units = long_units if pos.side == "long" else short_units
            pnl_cents = Fraction(0)
            if matched and side_units:
                pnl_cents = (pos.units * delta * matched / side_units)
                if pos.side == "short":
                    pnl_cents = -pnl_cents
                if pos.side == "long":
                    to_longs += pnl_cents
            deltas[pos.pid] = pnl_cents / btc_usd_cents
        return book, deltas, matched, to_longs

    def settle(self, symbol, btc_usd_cents, asset_usd_cents):
        """Transfer PnL since each position's last settled price.

        Only matched open interest settles: longs collectively
        gain/lose on min(long, short) units, shorts the opposite,
        each side pro rata by units, within the symbol's pinned
        class only. Net zero by construction. Returns total
        cents transferred to longs (negative: longs paid shorts).
        """
        self._check_name("symbol", symbol)
        self._check_prices(btc_usd_cents, asset_usd_cents)
        book, deltas, matched, to_longs = self._settle_plan(
            symbol, btc_usd_cents, asset_usd_cents)
        for pos in book:
            pos.margin += deltas[pos.pid]
            pos.last_asset_cents = asset_usd_cents
        if book:
            self._last_asset_cents[symbol] = asset_usd_cents
            self.events.append({"kind": "settle", "symbol": symbol,
                                "asset_cents": asset_usd_cents,
                                "matched_units": matched,
                                "to_longs_cents": to_longs})
        return to_longs

    # -- funding ----------------------------------------------------
    def funding_due_hour(self, symbol):
        """Next hour a funding settlement can charge, or None.

        The anchor plus one interval; None before the symbol's
        first open (or first empty-book settlement) anchors it.
        """
        self._check_name("symbol", symbol)
        anchor = self._funding_anchor_hour.get(symbol)
        return None if anchor is None \
            else anchor + FUNDING_INTERVAL_HOURS

    def settle_funding(self, symbol, btc_usd_cents, oracle_cents,
                       mark_cents, hour):
        """Settle every elapsed 8-hour funding interval.

        Per-interval rate = clamp((mark - oracle) / oracle,
        +/-MAX_FUNDING_BPS), charged on the matched notional at
        the oracle price, within the symbol's pinned class only.
        Positive rate: longs pay shorts. The accrual anchor (the
        grid boundary at or before the live episode's first
        open, then the last settled boundary) never resets on
        delay: ``intervals`` whole intervals have elapsed since
        it, all of them charge at the current premium, and the
        anchor advances by exactly ``intervals`` intervals, so
        the sub-interval remainder keeps its phase and delaying
        settlement is never free. Refused on a live book before
        one whole interval has elapsed, and halted in emergency
        settlement so a stale premium cannot bleed margin while
        the book runs off. An empty book charges nothing and
        only syncs the anchor forward to the current grid
        boundary. Inputs are validated before anything moves.
        Returns a result dict (``rate`` is the per-interval rate
        as an exact Fraction of notional; ``longs_pay_cents``
        covers all ``intervals``).
        """
        self._check_name("symbol", symbol)
        self._check_prices(btc_usd_cents, oracle_cents, mark_cents)
        self._check_hour(hour)
        book = self._pinned_book(symbol)
        if any(p.asset_class in self._settlement_classes
               or (p.asset_class, symbol)
               in self._settlement_symbols for p in book):
            raise PerpError(
                f"{symbol} is in emergency settlement; "
                "funding halted")
        if any(self._asset_halted(p.asset_class, symbol, hour)
               for p in book):
            raise PerpError(
                f"{symbol} is under a reversible asset halt; "
                "funding halted, exits open")
        if any((p.asset_class, symbol)
               in self._staleness_settlement_symbols for p in book):
            raise PerpError(
                f"{symbol} is in oracle-staleness settlement; "
                "funding halted, exits open")
        anchor = self._funding_anchor_hour.get(symbol)
        if anchor is None and book:
            # Positions without an anchor (defensive; open()
            # anchors every live episode): anchor at the grid
            # boundary at or before the earliest opening.
            anchor = (min(p.opened_hour for p in book)
                      // FUNDING_INTERVAL_HOURS) \
                * FUNDING_INTERVAL_HOURS
            self._funding_anchor_hour[symbol] = anchor
        raw_rate = Fraction(mark_cents - oracle_cents, oracle_cents)
        cap = Fraction(MAX_FUNDING_BPS, D.BPS)
        rate = max(-cap, min(cap, raw_rate))
        if not book:
            boundary = (hour // FUNDING_INTERVAL_HOURS) \
                * FUNDING_INTERVAL_HOURS
            if anchor is None or boundary > anchor:
                anchor = boundary
                self._funding_anchor_hour[symbol] = anchor
            result = {"kind": "funding", "symbol": symbol,
                      "hour": hour, "intervals": 0, "rate": rate,
                      "raw_rate": raw_rate,
                      "clamped": rate != raw_rate,
                      "matched_units": Fraction(0),
                      "longs_pay_cents": Fraction(0),
                      "anchor_hour": anchor,
                      "next_due_hour":
                          anchor + FUNDING_INTERVAL_HOURS}
            self.events.append(result)
            return result
        intervals = (hour - anchor) // FUNDING_INTERVAL_HOURS \
            if hour >= anchor else 0
        if intervals < 1:
            raise PerpError(
                f"funding for {symbol} not due until hour "
                f"{anchor + FUNDING_INTERVAL_HOURS}")
        long_units = sum((p.units for p in book if p.side == "long"),
                         Fraction(0))
        short_units = sum((p.units for p in book
                           if p.side == "short"), Fraction(0))
        matched = min(long_units, short_units)
        # Total cents longs pay shorts over all elapsed
        # intervals (negative: shorts pay longs).
        total_cents = rate * intervals * matched * oracle_cents
        for pos in book:
            side_units = long_units if pos.side == "long" \
                else short_units
            if not matched or not side_units:
                continue
            share = total_cents * pos.units / side_units
            if pos.side == "long":
                pos.margin -= share / btc_usd_cents
            else:
                pos.margin += share / btc_usd_cents
        anchor += intervals * FUNDING_INTERVAL_HOURS
        self._funding_anchor_hour[symbol] = anchor
        result = {"kind": "funding", "symbol": symbol, "hour": hour,
                  "intervals": intervals, "rate": rate,
                  "raw_rate": raw_rate,
                  "clamped": rate != raw_rate,
                  "matched_units": matched,
                  "longs_pay_cents": total_cents,
                  "anchor_hour": anchor,
                  "next_due_hour": anchor + FUNDING_INTERVAL_HOURS}
        self.events.append(result)
        return result

    # -- liquidation ------------------------------------------------
    def _charge_haircut(self, pos, haircut_cents, btc_usd_cents):
        """Charge a gap residual to the winning side, capped.

        Opposite side of the same symbol and pinned class only,
        pro rata by units, but never more than a winner's margin:
        a winner floored at zero drops out and the remainder is
        redistributed among winners still holding margin
        (water-filling), so a haircut cannot manufacture a new
        insolvent. Returns cents actually allocated; the caller
        records any remainder as named unallocated haircut.
        """
        remaining = haircut_cents
        winners = [w for w in self._book(pos.symbol,
                                         pos.asset_class)
                   if w.pid != pos.pid and w.side != pos.side
                   and w.margin > 0]
        while remaining > 0 and winners:
            total_units = sum((w.units for w in winners),
                              Fraction(0))
            capped = [w for w in winners
                      if remaining * w.units / total_units
                      >= w.margin * btc_usd_cents]
            if not capped:
                for w in winners:
                    w.margin -= (remaining * w.units / total_units
                                 / btc_usd_cents)
                remaining = Fraction(0)
                break
            for w in capped:
                remaining -= w.margin * btc_usd_cents
                w.margin = Fraction(0)
                winners.remove(w)
        return haircut_cents - remaining

    def _liquidate_one(self, pos, btc_usd_cents, asset_usd_cents,
                       hour):
        """Liquidate one settled, liquidatable position.

        Keeper bonus 1.00% of entry notional, capped by the
        margin that exists; owner keeps any remainder; a
        negative margin draws on the class sub-fund only, the
        residual haircut charged to the winning side by
        ``_charge_haircut``. Callers settle and check the level
        first; ``liquidate``/``close`` resolve other insolvents
        before any payout through ``_resolve_insolvent``.
        """
        equity_cents = self.margin_value_cents(pos, btc_usd_cents)
        bonus_cents = (Fraction(pos.entry_notional_cents)
                       * KEEPER_BONUS_BPS / D.BPS)
        draw_cents = Fraction(0)
        haircut_cents = Fraction(0)
        allocated_cents = Fraction(0)
        if equity_cents >= 0:
            keeper_cents = min(equity_cents, bonus_cents)
            owner_cents = equity_cents - keeper_cents
        else:
            keeper_cents = Fraction(0)
            owner_cents = Fraction(0)
            shortfall = -equity_cents
            fund_cents = self.insurance[pos.asset_class] \
                * btc_usd_cents
            draw_cents = min(fund_cents, shortfall)
            haircut_cents = shortfall - draw_cents
            self.insurance[pos.asset_class] -= \
                draw_cents / btc_usd_cents
            # Draw consumes the fee layer before principal, so a
            # later sweep cannot take fees already spent on cover.
            draw_qbtc = draw_cents / btc_usd_cents
            self._fee_balance[pos.asset_class] -= min(
                self._fee_balance[pos.asset_class], draw_qbtc)
            # The draw funds the book, cancelling the negative
            # margin the winning side was already credited
            # against; it is not paid out twice. The residual
            # haircut is charged to that winning side, so the
            # loss lands where the profit was booked -- this
            # class's counterparties, never another class.
            if haircut_cents:
                allocated_cents = self._charge_haircut(
                    pos, haircut_cents, btc_usd_cents)
                unallocated_cents = haircut_cents - allocated_cents
                if unallocated_cents:
                    # No winner margin left to charge: the
                    # deficit stays on the book, named, instead
                    # of vanishing from conservation. Payouts
                    # ahead of an insolvent are resolved before
                    # release (close/liquidate), so this is a
                    # residual no margin could absorb, never a
                    # gap a winner escaped by exiting first.
                    self.unallocated_haircut += \
                        unallocated_cents / btc_usd_cents
        self._out += (keeper_cents + owner_cents) / btc_usd_cents
        pos.margin = Fraction(0)
        pos.closed = True
        self._refresh_empty(pos.asset_class, hour)
        result = {"kind": "liquidation", "pid": pos.pid,
                  "symbol": pos.symbol, "class": pos.asset_class,
                  "side": pos.side,
                  "equity_cents": equity_cents,
                  "keeper_cents": keeper_cents,
                  "owner_cents": owner_cents,
                  "draw_cents": draw_cents,
                  "haircut_cents": haircut_cents,
                  "haircut_allocated_cents": allocated_cents,
                  "haircut_unallocated_cents":
                      haircut_cents - allocated_cents}
        self.events.append(result)
        return result

    def _resolve_insolvent(self, pos, btc_usd_cents,
                           asset_usd_cents, hour):
        """Liquidate other negative-margin positions first.

        Same symbol and class as ``pos``, at the already-settled
        print, before ``pos`` is paid anything: insurance draw,
        then haircut on the winners including ``pos``. A
        negative margin is always at/below its liquidation
        level, so each is a permissionless liquidation any
        keeper could have run; doing it before the payout is
        what stops a winner withdrawing unbacked profit and
        stranding the gap. Haircuts are capped at winner
        margins, so resolution creates no new insolvent and
        ``pos`` can be floored at zero but never pushed
        negative. Returns the liquidation results.
        """
        results = []
        while True:
            insolvent = [p for p in self._book(pos.symbol,
                                               pos.asset_class)
                         if p.pid != pos.pid and p.margin < 0]
            if not insolvent:
                return results
            results.append(self._liquidate_one(
                insolvent[0], btc_usd_cents, asset_usd_cents, hour))

    def liquidate(self, pid, btc_usd_cents, asset_usd_cents, hour=None):
        """Permissionless liquidation at/below the decided level.

        Settles variation margin first. A position above its
        level is refused with nothing settled: the refusal is
        judged on the settlement plan, so a refused liquidation
        cannot move the book's margin or last known price at a
        suspect print (module contract). Before the keeper/owner
        payout, other
        negative-margin positions in the same symbol and class
        are liquidated first, exactly as in ``close``, so a
        liquidation payout cannot leave ahead of an insolvent
        counterparty either. Inputs are validated before
        settlement. Returns the liquidation result dict, with
        ``adl_liquidated_pids`` naming any positions resolved
        first.
        """
        pos = self._open(pid)
        self._check_prices(btc_usd_cents, asset_usd_cents)
        self._check_hour(hour, allow_none=True)
        _book, deltas, _m, _t = self._settle_plan(
            pos.symbol, btc_usd_cents, asset_usd_cents)
        settled_margin = pos.margin + deltas.get(pos.pid, Fraction(0))
        if settled_margin * btc_usd_cents \
                > self.liquidation_level_cents(pos):
            raise PerpError("position is above its liquidation level")
        self.settle(pos.symbol, btc_usd_cents, asset_usd_cents)
        return self._liquidate_settled(pos, btc_usd_cents,
                                       asset_usd_cents, hour)

    def _liquidate_settled(self, pos, btc_usd_cents,
                           asset_usd_cents, hour):
        """ADL + liquidation for a book already settled at print."""
        adl = self._resolve_insolvent(pos, btc_usd_cents,
                                      asset_usd_cents, hour)
        result = self._liquidate_one(pos, btc_usd_cents,
                                     asset_usd_cents, hour)
        result["adl_liquidated_pids"] = [r["pid"] for r in adl]
        return result

    def liquidate_all(self, prices):
        """Liquidate every position at/below its level.

        ``prices`` maps symbol -> (btc_usd_cents, asset_usd_cents).
        All prices are validated before anything settles, so a
        malformed entry cannot leave earlier symbols settled
        and later ones refused.
        """
        if not isinstance(prices, dict):
            raise PerpError(
                "prices must map symbol to (btc_cents, asset_cents)")
        for symbol, pair in prices.items():
            self._check_name("symbol", symbol)
            if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                raise PerpError(
                    "prices must map symbol to "
                    "(btc_cents, asset_cents)")
            self._check_prices(pair[0], pair[1])
        # Settle each symbol once, not once per position (plus
        # again inside every liquidation): the old loop rescanned
        # and re-settled the whole book per pid, quadratic in
        # book size with a zero-delta settle event per pass. The
        # liquidations, amounts and order are unchanged; only
        # the redundant zero-delta settle events are gone.
        results = []
        settled = set()
        for pid in sorted(self.positions):
            pos = self.positions[pid]
            if pos.closed or pos.symbol not in prices:
                continue
            btc, asset = prices[pos.symbol]
            if pos.symbol not in settled:
                self.settle(pos.symbol, btc, asset)
                settled.add(pos.symbol)
            if not pos.closed and self.liquidatable(pos, btc):
                results.append(
                    self._liquidate_settled(pos, btc, asset, None))
        return results

    # -- accounting -------------------------------------------------
    def open_interest_units(self, symbol, side):
        self._check_name("symbol", symbol)
        if side not in ("long", "short"):
            raise PerpError(f"unknown side: {side!r}")
        return sum((p.units for p in self._pinned_book(symbol)
                    if p.side == side), Fraction(0))

    def conservation_check(self):
        """Inflow == held + outflow, exactly. Raises if not.

        Held includes negative margins (a gapped position owes the
        book until liquidation draws insurance against it).
        """
        held = (sum((p.margin for p in self.positions.values()),
                    Fraction(0))
                + sum(self.insurance.values(), Fraction(0))
                + self.treasury
                - self.unallocated_haircut)
        if self._in != held + self._out:
            raise PerpError(
                f"conservation broken: in={self._in} held={held} "
                f"out={self._out}")
        return True
