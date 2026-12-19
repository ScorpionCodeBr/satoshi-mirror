#!/usr/bin/env python3
"""Emulated first AMM pools deployment (Phase 2 testnet slice).

ROADMAP.md Phase 2: "First AMM pools live: mSPY/qBTC,
mAAPL/qBTC, mPETR4/qBTC. Public testnet, bug bounty." Under the
owner's "only us and code" rule the deployment itself is
emulated: this module is the registry a testnet deployment
would instantiate -- several ``amm.AmmPool`` instances behind
one surface, with the cross-pool behaviour a single pool
cannot express:

- **Halt isolation, systemic BTC halt.** The section 5.3
  circuit breaker is per-asset: any of its three triggers in mPETR4 (an
  uncorroborated >10% oracle move, oracle disagreement
  over 1%, or a settlement fix unpublished beyond its
  declared window) halts that pool's trading and
  deposits, never the other
  pools', and never LP withdrawal anywhere. One bad feed must
  not freeze the whole venue. The halt latches: an accepted
  oracle update never lifts it -- only two consecutive clean
  rounds (``report_oracle_round``) or a 7-of-11 vote after
  more than 1 hour (``lift_breaker_halt``) reopen that pool.
  The one exception is the BTC/USD leg (ORACLE_SPEC section
  7): every deployed pool shares the venue's systemic halt
  state (the books' shared state may be passed to the
  constructor), so a BTC trip reported through any pool
  halts trading/deposits in all of them -- and in wired
  books -- until two clean BTC rounds or a 7-of-11 vote
  reported once to the venue; exits never halt.
- **Atomic two-hop routing.** mSPY -> qBTC -> mAAPL executes
  both legs or neither: if the second leg refuses (halted,
  depeg guard, slippage, exhausted range) the first leg is
  rolled back exactly, reserves and insurance accumulators
  included. A half-executed cross trade would strand the
  trader in qBTC they never asked to hold.  ``quote_cross``
  runs the same two legs on shallow copies (a swap assigns
  only scalar fields), so the quote is the execution, not an
  approximation of it, and its cost does not grow with the
  LP count.
- **One insurance sweep.** Each pool skims its 20% fee share
  into its own accumulator (``amm.py``); the deployment
  sweeps all pools in one call and reports per-symbol amounts
  plus the qBTC total, so the fund's income is one auditable
  number. The fund is per-class (owner decision 2026-12-16):
  per-symbol amounts book into that symbol's class sub-fund;
  the total is reporting only, never a pooled draw source.
- **Success-criterion measurement.** Phase 2 succeeds on "no
  depeg >1% for >1 hour on any asset". The caller supplies a
  logical tick (one tick = one observation; mapping ticks to
  wall-clock hours is the caller's stated convention, not a
  clock invented here) and ``observe(tick)`` records each
  seeded pool's absolute deviation; ``depeg_report`` returns
  the longest consecutive stretch above 100 bps per pool and
  whether any stretch exceeds the caller's tick budget. A
  halted pool still observes: trading cannot correct its
  spot, and an uncorrected off-peg spot is exactly the depeg
  the criterion exists to catch. Ticks must not run backwards, and a skipped tick
  breaks a stretch and fails the criterion outright
  (unobserved time proves nothing, in any position).

- **Wave-gated expansion to the first six.** The roadmap's
  next Phase 2 step is the first six assets live (mSPY,
  mAAPL, mPETR4, mVALE3, mMSFT, mQQQ), with mMXRF11 second
  as the FII and corporate-action proof. ``deploy_expansion_
  pools`` adds mVALE3/mMSFT/mQQQ atomically, but only once
  every launch pool is deployed *and seeded* -- "live"
  means depth exists, so expanding over an empty venue is
  refused; ``deploy_second_wave`` adds mMXRF11 only once
  all six are seeded. A halted pool still counts as seeded
  (its depth and withdrawal path exist; the breaker is a
  feed event, not an absence). ``waves()`` reports each
  wave's deployed/seeded counts and the next wave owed, so
  the venue's rollout state is one auditable answer instead
  of a pool list the reader must interpret. Cross routing,
  halt isolation, the insurance sweep and depeg measurement
  cover every deployed pool unchanged -- an expansion pool
  left unseeded or unobserved fails the success criterion
  exactly like a launch pool would.

Honest limits -- emulation, not deployment: no rollup, no
token contracts, no public testnet, no bug bounty (all
post-v1.0 / external-actor items under the owner's rule), no
MEV/ordering model, oracle prices are caller inputs, amounts
are throwaway minor units, never real funds. The wave
symbols are the roadmap's; the generic ``deploy`` still
allows an arbitrary pool (the listing flow that would gate
it on testnet is a later Phase 2 slice), so wave gating
binds the named rollout path, not the registry's uniqueness
rule -- a pool deployed off-wave shows in ``waves()`` as
``off_wave`` rather than silently counting toward a wave.
"""

import copy
from dataclasses import dataclass
from fractions import Fraction

from amm import AmmError, AmmPool, SystemicBtcHalt

LAUNCH_SYMBOLS = ("mSPY", "mAAPL", "mPETR4")
EXPANSION_SYMBOLS = ("mVALE3", "mMSFT", "mQQQ")
FIRST_SIX_SYMBOLS = LAUNCH_SYMBOLS + EXPANSION_SYMBOLS
SECOND_WAVE_SYMBOLS = ("mMXRF11",)
WAVES = (("launch", LAUNCH_SYMBOLS),
         ("expansion", EXPANSION_SYMBOLS),
         ("second_wave", SECOND_WAVE_SYMBOLS))
DEPEG_LIMIT_BPS = 100  # 1%, the Phase 2 success criterion


@dataclass(frozen=True)
class CrossQuote:
    from_symbol: str
    to_symbol: str
    amount_in: int          # mASSET minor units of from_symbol
    qbtc_mid: int           # qBTC minor units between the legs
    amount_out: int         # mASSET minor units of to_symbol
    leg1_fee: int
    leg2_fee: int


class AmmTestnet:
    """Registry of emulated mASSET/qBTC pools (one per symbol)."""

    def __init__(self, systemic_btc_halt=None):
        # One systemic BTC halt for the whole venue (ORACLE
        # section 7), wired into every deployed pool; the
        # caller may pass the books' shared state so a BTC
        # trip halts pools and books together.
        if systemic_btc_halt is None:
            systemic_btc_halt = SystemicBtcHalt()
        elif not isinstance(systemic_btc_halt, SystemicBtcHalt):
            raise AmmError(
                "systemic_btc_halt must be a "
                "decisions.SystemicBtcHalt")
        self._systemic_btc_halt = systemic_btc_halt
        self.pools = {}
        self._observations = {}   # symbol -> list[(tick, abs_dev_bps)]
        self._last_tick = None
        self._first_tick = None

    @property
    def systemic_btc_halt(self):
        return self._systemic_btc_halt

    def btc_breaker_halt(self):
        record = self._systemic_btc_halt.record
        return dict(record) if record is not None else None

    # -- deployment --------------------------------------------------

    def deploy(self, symbol, oracle_price, concentration=10):
        if not isinstance(symbol, str):
            raise AmmError(f"bad asset symbol {symbol!r}")
        if symbol in self.pools:
            raise AmmError(
                f"pool {symbol} already deployed; a second pool for "
                "one asset would split depth and the depeg record")
        pool = AmmPool(symbol, oracle_price,
                       concentration=concentration,
                       systemic_btc_halt=self._systemic_btc_halt)
        self.pools[symbol] = pool
        self._observations[symbol] = []
        return pool

    def deploy_launch_pools(self, oracle_prices, concentration=10):
        """Deploy the roadmap's three first pools atomically.

        ``oracle_prices`` maps each launch symbol to its qBTC
        price (Fraction/int). All three or none: a partial
        launch set is refused before anything is deployed.
        """
        if not isinstance(oracle_prices, dict):
            raise AmmError("oracle_prices must be a dict")
        missing = [s for s in LAUNCH_SYMBOLS if s not in oracle_prices]
        extra = [s for s in oracle_prices if s not in LAUNCH_SYMBOLS]
        if missing or extra:
            raise AmmError(
                f"launch set is exactly {LAUNCH_SYMBOLS}; "
                f"missing={missing} extra={extra}")
        for symbol in LAUNCH_SYMBOLS:
            if symbol in self.pools:
                raise AmmError(f"pool {symbol} already deployed")
        # Construct all three first so a bad price deploys none.
        built = {s: AmmPool(s, oracle_prices[s],
                            concentration=concentration,
                            systemic_btc_halt=self._systemic_btc_halt)
                 for s in LAUNCH_SYMBOLS}
        for symbol, pool in built.items():
            self.pools[symbol] = pool
            self._observations[symbol] = []
        return dict(built)

    def _deploy_wave(self, wave, symbols, requires_seeded,
                     oracle_prices, concentration):
        """Deploy one named wave atomically behind its gate.

        The gate is the previous waves being live: every
        symbol in ``requires_seeded`` deployed and seeded
        (halted counts -- depth exists). The wave's own set
        is exact, all or none, constructed before any pool
        is registered so a bad price deploys nothing.
        """
        unseeded = [s for s in requires_seeded
                    if s not in self.pools
                    or self.pools[s].total_shares == 0]
        if unseeded:
            raise AmmError(
                f"{wave} wave is gated on the previous pools "
                f"being live (deployed and seeded); not live: "
                f"{unseeded}")
        if not isinstance(oracle_prices, dict):
            raise AmmError("oracle_prices must be a dict")
        missing = [s for s in symbols if s not in oracle_prices]
        extra = [s for s in oracle_prices if s not in symbols]
        if missing or extra:
            raise AmmError(
                f"{wave} set is exactly {symbols}; "
                f"missing={missing} extra={extra}")
        for symbol in symbols:
            if symbol in self.pools:
                raise AmmError(f"pool {symbol} already deployed")
        built = {s: AmmPool(s, oracle_prices[s],
                            concentration=concentration,
                            systemic_btc_halt=self._systemic_btc_halt)
                 for s in symbols}
        for symbol, pool in built.items():
            self.pools[symbol] = pool
            self._observations[symbol] = []
        return dict(built)

    def deploy_expansion_pools(self, oracle_prices,
                               concentration=10):
        """First six live: add mVALE3/mMSFT/mQQQ atomically.

        Gated on all three launch pools being seeded; the
        expansion set is exact (all three or none).
        """
        return self._deploy_wave(
            "expansion", EXPANSION_SYMBOLS, LAUNCH_SYMBOLS,
            oracle_prices, concentration)

    def deploy_second_wave(self, oracle_prices, concentration=10):
        """mMXRF11 second, as the FII/corporate-action proof.

        Gated on all six first assets being seeded.
        """
        return self._deploy_wave(
            "second_wave", SECOND_WAVE_SYMBOLS, FIRST_SIX_SYMBOLS,
            oracle_prices, concentration)

    def waves(self):
        """Rollout state per wave plus the next wave owed.

        A wave is ``live`` when every symbol is deployed and
        seeded. ``next_wave`` is the first wave not yet live
        (``None`` once all are). Pools deployed off-wave via
        the generic ``deploy`` are named in ``off_wave`` and
        count toward no wave.
        """
        report = {}
        next_wave = None
        for name, symbols in WAVES:
            deployed = [s for s in symbols if s in self.pools]
            seeded = [s for s in deployed
                      if self.pools[s].total_shares > 0]
            live = len(seeded) == len(symbols)
            report[name] = {
                "symbols": list(symbols),
                "deployed": deployed,
                "seeded": seeded,
                "live": live,
            }
            if not live and next_wave is None:
                next_wave = name
        wave_symbols = {s for _, symbols in WAVES for s in symbols}
        report["off_wave"] = sorted(
            s for s in self.pools if s not in wave_symbols)
        report["next_wave"] = next_wave
        return report

    def pool(self, symbol):
        if not isinstance(symbol, str):
            raise AmmError(f"bad asset symbol {symbol!r}")
        try:
            return self.pools[symbol]
        except KeyError:
            raise AmmError(
                f"no pool deployed for {symbol!r}; deployed: "
                f"{sorted(self.pools)}") from None

    # -- per-pool passthroughs ----------------------------------------

    def add_liquidity(self, symbol, provider, amount_m, amount_q):
        return self.pool(symbol).add_liquidity(
            provider, amount_m, amount_q)

    def remove_liquidity(self, symbol, provider, shares):
        return self.pool(symbol).remove_liquidity(provider, shares)

    def swap(self, symbol, direction, amount_in, min_out=1):
        return self.pool(symbol).swap(direction, amount_in,
                                      min_out=min_out)

    def update_oracle(self, symbol, new_price, corroborated=False,
                      minute=None, oracle_spread_bps=None,
                      fix_delay_minutes=None,
                      fix_window_minutes=None,
                      btc_usd_cents=None, btc_corroborated=False,
                      btc_spread_bps=None):
        """Per-asset breaker for this pool; BTC leg for the venue.

        All three section 5.3 triggers pass through for
        this pool alone, while a BTC-leg trip (uncorroborated
        >10% BTC/USD move from the pool's last accepted
        print, or BTC disagreement over 1%) latches the
        shared systemic halt and stops trading/deposits in
        every pool (ORACLE_SPEC section 7); exits never
        halt. An accepted update never lifts a latched halt;
        use ``report_oracle_round`` / ``lift_breaker_halt``
        for the symbol halt and ``report_btc_oracle_round``
        / ``lift_btc_breaker_halt`` for the systemic one.
        """
        return self.pool(symbol).update_oracle(
            new_price, corroborated=corroborated, minute=minute,
            oracle_spread_bps=oracle_spread_bps,
            fix_delay_minutes=fix_delay_minutes,
            fix_window_minutes=fix_window_minutes,
            btc_usd_cents=btc_usd_cents,
            btc_corroborated=btc_corroborated,
            btc_spread_bps=btc_spread_bps)

    def report_oracle_round(self, symbol, spread_bps, corroborated):
        """One oracle round against one pool's latched halt."""
        return self.pool(symbol).report_oracle_round(
            spread_bps, corroborated)

    def lift_breaker_halt(self, symbol, attesting_operators, minute):
        """7-of-11 vote lift for one pool's latched halt."""
        return self.pool(symbol).lift_breaker_halt(
            attesting_operators, minute)

    def report_btc_oracle_round(self, spread_bps, corroborated):
        """One BTC round against the venue-wide systemic halt.

        Reported once to the shared state, however many
        pools are deployed: two consecutive clean rounds
        lift it for every pool.
        """
        try:
            result = self._systemic_btc_halt.report_round(
                spread_bps, corroborated)
        except ValueError as exc:
            raise AmmError(str(exc)) from exc
        return {"kind": "btc_oracle_round",
                "spread_bps": spread_bps,
                "corroborated": corroborated, **result}

    def lift_btc_breaker_halt(self, attesting_operators, minute):
        """7-of-11 vote lift for the systemic halt, after >1h."""
        try:
            result = self._systemic_btc_halt.vote_lift(
                attesting_operators, minute)
        except ValueError as exc:
            raise AmmError(str(exc)) from exc
        return {"kind": "btc_breaker_halt_lift",
                "attesting_operators": attesting_operators,
                "minute": minute, **result}

    # -- atomic two-hop routing ---------------------------------------

    def _cross_pools(self, from_symbol, to_symbol):
        if from_symbol == to_symbol:
            raise AmmError(
                "cross trade needs two different assets; use swap() "
                "for a single pool")
        return self.pool(from_symbol), self.pool(to_symbol)

    def quote_cross(self, from_symbol, to_symbol, amount_in):
        """Exact two-hop quote on deep copies; state untouched."""
        src, dst = self._cross_pools(from_symbol, to_symbol)
        # Shallow copies, not deep: a swap assigns only scalar
        # pool fields (reserves, insurance, residues) and never
        # mutates the shares dict or the shared halt, so copying
        # every LP on every quote was pure hostile cost --
        # measured 2026-12-18, 50,000 LPs/pool: ~276 ms per
        # quote_cross against ~0.6 ms at 10 LPs, for a quote
        # that touches no LP at all.
        src, dst = copy.copy(src), copy.copy(dst)
        leg1 = src.swap("m_to_q", amount_in)
        leg2 = dst.swap("q_to_m", leg1.amount_out)
        return CrossQuote(
            from_symbol=from_symbol, to_symbol=to_symbol,
            amount_in=amount_in, qbtc_mid=leg1.amount_out,
            amount_out=leg2.amount_out,
            leg1_fee=leg1.fee, leg2_fee=leg2.fee)

    def swap_cross(self, from_symbol, to_symbol, amount_in, min_out=1):
        """mASSET -> qBTC -> mASSET, both legs or neither.

        Any refusal in either leg (halt, depeg guard, slippage
        against ``min_out``, exhausted range) restores both
        pools to their exact pre-trade state.
        """
        src, dst = self._cross_pools(from_symbol, to_symbol)
        if isinstance(min_out, bool) or not isinstance(min_out, int) \
                or min_out < 1:
            raise AmmError(f"min_out must be an integer >= 1, "
                           f"got {min_out!r}")
        # Snapshot exactly the fields a swap can assign --
        # reserves, insurance accumulators, skim residues.
        # Deep-copying both pools (the pre-2026-12-18 rollback)
        # made every cross trade cost O(LPs) twice (~240 ms at
        # 50,000 LPs/pool, measured) and risked decoupling
        # shared state; shares, offsets, oracle and the shared
        # systemic halt are never touched by a swap.
        fields = ("reserve_m", "reserve_q", "insurance_m",
                  "insurance_q", "_insurance_residue_m",
                  "_insurance_residue_q")
        snapshot = [tuple(getattr(pool, f) for f in fields)
                    for pool in (src, dst)]
        try:
            leg1 = src.swap("m_to_q", amount_in)
            leg2 = dst.swap("q_to_m", leg1.amount_out,
                            min_out=min_out)
        except AmmError:
            for pool, values in zip((src, dst), snapshot):
                for f, value in zip(fields, values):
                    setattr(pool, f, value)
            raise
        return CrossQuote(
            from_symbol=from_symbol, to_symbol=to_symbol,
            amount_in=amount_in, qbtc_mid=leg1.amount_out,
            amount_out=leg2.amount_out,
            leg1_fee=leg1.fee, leg2_fee=leg2.fee)

    # -- insurance -----------------------------------------------------

    def sweep_insurance(self):
        """Collect every pool's skimmed fees in one call.

        Returns ``{"per_symbol": {symbol: (m, q)}, "total_q": q}``:
        per-symbol amounts book into each symbol's class sub-fund
        (per-class fund, owner decision 2026-12-16); ``total_q``
        is a reporting total only, not a pooled fund.
        """
        per_symbol = {}
        total_q = 0
        for symbol in sorted(self.pools):
            collected = self.pools[symbol].collect_insurance()
            per_symbol[symbol] = collected
            total_q += collected[1]
        return {"per_symbol": per_symbol, "total_q": total_q}

    # -- success-criterion measurement ---------------------------------

    def observe(self, tick):
        """Record every seeded pool's |deviation| at ``tick``.

        Unseeded pools have no spot and are skipped (no depth,
        no depeg claim either way). Ticks must strictly
        increase; re-observing a tick would double-count it.
        """
        if isinstance(tick, bool) or not isinstance(tick, int):
            raise AmmError(f"tick must be an integer, got {tick!r}")
        if self._last_tick is not None and tick <= self._last_tick:
            raise AmmError(
                f"tick {tick} does not advance past "
                f"{self._last_tick}; observations are append-only")
        self._last_tick = tick
        if self._first_tick is None:
            self._first_tick = tick
        recorded = {}
        for symbol, pool in self.pools.items():
            if pool.total_shares == 0:
                continue
            deviation = abs(pool.deviation_bps())
            self._observations[symbol].append((tick, deviation))
            recorded[symbol] = deviation
        return recorded

    def depeg_report(self, max_stretch_ticks):
        """Longest >1% stretch per pool vs the caller's budget.

        A stretch is consecutive ticks (no gaps) with absolute
        deviation above 100 bps. ``criterion_met`` is True only
        if every deployed pool was observed at *every* tick of
        the venue window and no stretch exceeds
        ``max_stretch_ticks``. Silence proves nothing in any
        position (2026-12-18 probe): before this, a pool
        9,950 bps off peg at every observation passed a
        1-tick budget by being observed only on even ticks,
        and a pool seeded late or drained early passed on the
        slice it happened to cover. ``missing_ticks`` names
        the uncovered ticks per pool; the longest *observed*
        stretch is still reported as measured.
        """
        if isinstance(max_stretch_ticks, bool) \
                or not isinstance(max_stretch_ticks, int) \
                or max_stretch_ticks < 0:
            raise AmmError("max_stretch_ticks must be an integer >= 0")
        per_symbol = {}
        criterion_met = bool(self.pools)
        for symbol in sorted(self.pools):
            longest = current = 0
            previous_tick = None
            for tick, deviation in self._observations[symbol]:
                if deviation > DEPEG_LIMIT_BPS:
                    if previous_tick is not None \
                            and tick == previous_tick + 1:
                        current += 1
                    else:
                        current = 1
                    longest = max(longest, current)
                else:
                    current = 0
                previous_tick = tick
            observed = len(self._observations[symbol])
            window = (0 if self._first_tick is None else
                      self._last_tick - self._first_tick + 1)
            missing = window - observed
            per_symbol[symbol] = {
                "observed_ticks": observed,
                "longest_depeg_stretch": longest,
                "missing_ticks": missing,
            }
            if (observed == 0 or missing > 0
                    or longest > max_stretch_ticks):
                criterion_met = False
        return {"per_symbol": per_symbol,
                "max_stretch_ticks": max_stretch_ticks,
                "criterion_met": criterion_met}

    # -- status ---------------------------------------------------------

    def status(self):
        pools = {}
        for symbol in sorted(self.pools):
            pool = self.pools[symbol]
            pools[symbol] = {
                "seeded": pool.total_shares > 0,
                "halted": pool.halted,
                "halt_reason": pool.halt_reason,
                "breaker_halt": pool.breaker_halt(),
                "btc_breaker_halt": pool.btc_breaker_halt(),
                "reserve_m": pool.reserve_m,
                "reserve_q": pool.reserve_q,
                "insurance_m": pool.insurance_m,
                "insurance_q": pool.insurance_q,
                "deviation_bps": (pool.deviation_bps()
                                  if pool.total_shares else None),
            }
        return {"pools": pools,
                "btc_breaker_halt": self.btc_breaker_halt(),
                "waves": self.waves(),
                "halted": sorted(s for s, p in self.pools.items()
                                 if p.halted)}


def launch_prices_from_usd(usd_prices, btc_usd):
    """qBTC-per-mASSET oracle prices from USD closes and BTC/USD.

    Exact Fraction division -- the registry's USD closes
    (ASSET_REGISTRY.md) over the BTC/USD TWAP, no floats.
    """
    if isinstance(btc_usd, bool) \
            or not isinstance(btc_usd, (int, Fraction)) \
            or Fraction(btc_usd) <= 0:
        raise AmmError(f"btc_usd must be a positive int/Fraction, "
                       f"got {btc_usd!r}")
    prices = {}
    for symbol, usd in usd_prices.items():
        if isinstance(usd, bool) \
                or not isinstance(usd, (int, Fraction)) \
                or Fraction(usd) <= 0:
            raise AmmError(f"USD price for {symbol} must be a "
                           f"positive int/Fraction, got {usd!r}")
        prices[symbol] = Fraction(usd) / Fraction(btc_usd)
    return prices
