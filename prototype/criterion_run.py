#!/usr/bin/env python3
"""Extended success-criterion run: spot + perp + derivative books.

The Phase 2 criterion (``phase2_run.py``) judges the spot book
alone: 3 months, no insurance-fund draw, no depeg >1% for
>1 hour. Since then the perp book (``perp_run.py``) and the
forward/option book (``derivative_run.py``) each got their own
90-day emulated run. This module is the composed judge: it runs
all three books over the same 90-day / 2,160-hour window shape
and returns one extended verdict.

Extended pass requires ALL of:

- spot: the Phase 2 verdict itself passes (2,160 contiguous
  hourly buckets, no depeg stretch over budget, no spot
  insurance draw), and the modelled-position chain conserves;
- perp: the book ran the full window with zero insurance draw
  and zero haircut, and conserves;
- derivative: the book ran the full window (days x 24 = the
  hourly window), conserves, and every opened contract is
  accounted for -- settled, or still open at the horizon.

Any insurance draw, haircut, accounting break or conservation
failure in any book fails the extended verdict, with a named
reason per book, even if the window is short: no later hour can
undo a draw. A clean window shorter than 2,160 hours is
``incomplete`` -- not a pass, and not a fail. A coverage
mismatch between the books (derivative days x 24 != hours, or
a window that is not a whole number of days) is refused before
anything runs, never silently judged.

Cap hits and wipeouts in the derivative book do NOT fail the
criterion. That book is fully collateralised at inception and
has no insurance fund by design: the settlement cap is an
agreed contract term both parties accepted, and a wipeout is
a collateral poster losing exactly its own posted pot share.
Nobody else's money covers it, so there is no draw to record.
They are reported in the summary (and named in the reasons
when they occur) because they measure how hard the agreed
terms bound -- but treating an agreed term binding as a
criterion failure would punish the book for the contract
working as written.

All three books run on ONE shared seeded price path
(``price_path.py``): generated once from ``seed`` for the
window (or injected via ``price_path=``), fed to the spot
and perp books at hourly marks and sampled by the derivative
book at day marks (hourly mark ``day * 24``). The same BTC
crash, recovery and asset jump therefore hit every book at
the same price, so cross-book correlation of losses is
modelled by the path itself, not only by a shared schedule.
Per-book fault injections transform that book's copy of the
path from the shock on; the shared path object is unchanged.

Honest framing -- what this composition is not:

- The shared path is a seeded model, not market data: its
  hourly returns decompose into two independent common
  factors -- crypto and equity, each shared by BTC and
  every symbol with per-series (crypto, equity) loadings --
  plus idiosyncratic noise, so ordinary hours correlate
  across series and books with equity-equity correlation
  above BTC-equity correlation -- but it is a two-factor
  simplification with constant assumed loadings (not
  estimated from market data); scheduled BTC moves land
  exactly on BTC and propagate to every asset through its
  small crypto loading, and a scheduled equity crash
  (-1000 bps at hour 1300, +600 bps recovery at 1350;
  assumed stress, not market data) propagates through
  the equity loadings to every series, BTC included --
  a scheduled crash doubles the effective beta (capped
  at 1.00, the assumed crash-correlation step) while
  recoveries use the calm beta -- and each crash opens a
  two-step post-crash cluster (ordinary moves x2 for
  24h, x3/2 for the next 24h -- volatility up -- and
  ordinary-hour loadings amplified inside it -- the
  crashed factor's loading x3/2 then x5/4, capped at
  1.00, with directionally asymmetric partial
  cross-factor spillover -- an equity crash spills 2/3
  of its excess into crypto (x4/3 then x7/6; a broad
  risk-off / liquidity shock, crypto a high-beta risk
  asset), a crypto crash 1/3 into equity (x7/6 then
  x13/12; the narrower, crypto-market-specific shock),
  assumed fractions averaging to 1/2 and the same in
  both windows -- correlation up; assumed parameters,
  scheduled crash/recovery hours exempt),
  while scheduled asset jumps land exactly and do not
  propagate. The spot AMM oracle follows the path's
  asset/BTC ratio normalised to each pool's seeded ratio
  (constant unit scale per symbol), and the perp funding
  mark premium and
  spot uncorroborated-print halts remain book/feed events
  in their drivers, not prices on the path.
- Spot and perp insurance sub-funds are separate here, each
  seeded and drawn on independently -- and that is now the
  production rule too, not just the emulation shape: six
  sub-funds (spot A/B/C at 5% of class supply, perp A/B/C at
  5% of class open notional), no cross-draw in either
  direction (tribunal 2026-12-16, DECISIONS.md section 5;
  coded as ``insurance_draw_from_subfunds`` in
  ``decisions.py``). A perp draw can never drain what spot
  relies on, or vice versa; the residual haircut stays in
  the book and class that booked the loss.
- Nothing here launches anything: the perp launch gate (no
  perps before spot has 6 clean months) and the Phase 4-5
  forwards/options gates are unchanged. This is a judge over
  emulations, so every limit of the three drivers applies
  (seeded paths are not market data, same-bucket liquidation,
  replacement entrants/counterparties always arrive, agreed
  cap/premium/clamp inputs are not decided parameters).

Maintenance amendment (2026-12-18, adversarial probe): the
judge no longer takes the producers or the path on trust.
Measured before the fix, a hand-built FLAT 2,160-hour path
(no crash, no jump, zero liquidations) passed the extended
criterion with reasons indistinguishable from the seeded
stressed run, and inconsistent book records -- a spot
haircut with no draw, a "pass" spot verdict over 100
observed hours with gaps and a 99-bucket depeg stretch, a
recorded perp draw totalling zero, a derivative book with
zero contracts or with settled > opened balanced by a
negative open count -- all passed too. Now: a pass requires
the path to reproduce exactly from its recorded seed and
parameters (``price_path.verify_generated_path``; a
hand-built or transformed path can fail or stay incomplete,
never pass, and an injected path whose seed differs from
the run seed is refused), and each leg is re-judged from
its record (coverage, gaps, depeg stretches, draws,
haircuts of either sign, non-negative non-vacuous contract
counts, conservation flags exactly ``True``) rather than
from a status string. What still rests on the drivers: the
conservation booleans themselves and the records' internal
honesty -- the judge recomputes verdicts from records, it
does not re-run the books.

Fault injections pass through to each driver (spot
``shortfall`` / ``btc_shock``, perp ``btc_shock`` /
``asset_shock``, derivative ``btc_shock`` / ``asset_shock``)
so tests can prove each leg can fail -- or, for the derivative
cap, pointedly cannot. Exact int/Fraction arithmetic via the
drivers, throwaway amounts, never real funds or mainnet.
"""

from fractions import Fraction

from derivative_run import run_emulated_derivatives
from perp_run import run_emulated_perps
from phase2_run import ALL_SYMBOLS, REQUIRED_HOURS, run_emulated_phase2
from price_path import (
    PricePathError, check_price_path, generate_price_path,
    verify_generated_path)

REQUIRED_DAYS = REQUIRED_HOURS // 24     # 90 days
DEFAULT_SEED = 20261216


class CriterionRunError(ValueError):
    """Refused composed-run input; nothing has run."""


def _require_int(value, label, minimum=None):
    if isinstance(value, bool) or not isinstance(value, int):
        raise CriterionRunError(
            f"{label} must be an integer, got {value!r}")
    if minimum is not None and value < minimum:
        raise CriterionRunError(
            f"{label} must be >= {minimum}, got {value}")
    return value


def _check_shock(shock, label, limit, unit, with_symbol):
    """Validate a fault-injection shock before any book runs.

    Mirrors the drivers' own checks (they re-validate); doing
    it here means a refused input runs no book at all, instead
    of discovering a bad perp shock after the spot book ran.
    ``limit`` is exclusive for hourly shocks (hour < hours)
    and inclusive for daily ones (day <= days, matching
    ``derivative_run``), hence ``unit`` carrying the bound.
    """
    if shock is None:
        return None
    try:
        if with_symbol:
            at, symbol, bps = shock
        else:
            at, bps = shock
            symbol = None
    except (TypeError, ValueError):
        shape = f"({unit}, symbol, bps)" if with_symbol \
            else f"({unit}, bps)"
        raise CriterionRunError(
            f"{label} must be {shape}, got {shock!r}") from None
    _require_int(at, f"{label} {unit}", minimum=0)
    if at > limit:
        raise CriterionRunError(
            f"{label} {unit} {at} is outside the run "
            f"(last valid {unit} is {limit})")
    if with_symbol and symbol not in ALL_SYMBOLS:
        raise CriterionRunError(
            f"{label} symbol {symbol!r} is not one of "
            f"{list(ALL_SYMBOLS)}")
    _require_int(bps, f"{label} bps")
    if not -9_999 < bps < 100_000:
        raise CriterionRunError(
            f"{label} bps {bps} outside (-9999, 100000)")
    return shock


def _usd(cents):
    """Exact Fraction cents as a display dollar string.

    Reasons are for humans; the summary dict keeps the exact
    Fraction. Rounding is half up to the nearest cent, in
    integers -- no float near money even for display.
    """
    rounded = (2 * cents.numerator + cents.denominator) \
        // (2 * cents.denominator)
    sign = "-" if rounded < 0 else ""
    dollars, rest = divmod(abs(rounded), 100)
    return f"{sign}US$ {dollars:,}.{rest:02d}"


def _check_shortfall(shortfall, hours):
    if shortfall is None:
        return None
    try:
        hour, symbol, amount = shortfall
    except (TypeError, ValueError):
        raise CriterionRunError(
            "spot_shortfall must be (hour, symbol, amount_q), "
            f"got {shortfall!r}") from None
    _require_int(hour, "spot_shortfall hour", minimum=0)
    if hour >= hours:
        raise CriterionRunError(
            f"spot_shortfall hour {hour} is outside the "
            f"{hours}-hour run")
    if symbol not in ALL_SYMBOLS:
        raise CriterionRunError(
            f"spot_shortfall symbol {symbol!r} is not one of "
            f"{list(ALL_SYMBOLS)}")
    _require_int(amount, "spot_shortfall amount_q", minimum=1)
    return shortfall


def run_extended_criterion(hours=REQUIRED_HOURS, seed=DEFAULT_SEED,
                           derivative_days=None, price_path=None,
                           spot_shortfall=None, spot_btc_shock=None,
                           perp_btc_shock=None, perp_asset_shock=None,
                           derivative_btc_shock=None,
                           derivative_asset_shock=None):
    """Run all three books over one window; return the verdict.

    ``hours`` is the shared window (default 2,160 = 90 days);
    it must be a whole number of days so the derivative book's
    daily coverage can match it exactly. ``derivative_days``
    exists only so a mismatch can be stated and refused: when
    given it must equal ``hours // 24``. ``price_path``
    optionally injects the one shared ``price_path.PricePath``
    all three books run on; by default it is generated from
    ``seed`` for the window. An injected path whose length or
    symbols do not match the window is refused before any
    book runs. The remaining arguments are fault injections
    passed to the drivers; each transforms only that book's
    copy of the shared path.
    """
    _require_int(hours, "hours", minimum=1)
    _require_int(seed, "seed")
    if hours % 24 != 0:
        raise CriterionRunError(
            f"hours {hours} is not a whole number of days; the "
            "derivative book covers whole days, so the books "
            "could not cover the same window")
    days = hours // 24
    if derivative_days is not None:
        _require_int(derivative_days, "derivative_days", minimum=1)
        if derivative_days != days:
            raise CriterionRunError(
                f"coverage mismatch: derivative book would cover "
                f"{derivative_days} days ({derivative_days * 24} "
                f"hours) against a {hours}-hour window; refusing "
                "to judge books over different windows")
    spot_shortfall = _check_shortfall(spot_shortfall, hours)
    spot_btc_shock = _check_shock(
        spot_btc_shock, "spot_btc_shock", hours - 1, "hour", False)
    perp_btc_shock = _check_shock(
        perp_btc_shock, "perp_btc_shock", hours - 1, "hour", False)
    perp_asset_shock = _check_shock(
        perp_asset_shock, "perp_asset_shock", hours - 1, "hour", True)
    derivative_btc_shock = _check_shock(
        derivative_btc_shock, "derivative_btc_shock", days, "day",
        False)
    derivative_asset_shock = _check_shock(
        derivative_asset_shock, "derivative_asset_shock", days,
        "day", True)
    if price_path is None:
        path = generate_price_path(hours, seed)
        path_verified = True
    else:
        try:
            path = check_price_path(price_path, hours, ALL_SYMBOLS)
        except PricePathError as exc:
            raise CriterionRunError(str(exc)) from None
        if path.seed != seed:
            raise CriterionRunError(
                f"price_path seed {path.seed} differs from the "
                f"run seed {seed}; the verdict would report a "
                "seed the prices never came from")
        # Recorded parameters are a claim; reproduction is
        # the evidence (see verify_generated_path). An
        # unverified path still runs -- fault injections and
        # hand-built probes are legitimate -- but it cannot
        # carry a pass, below.
        path_verified = verify_generated_path(path)

    spot = run_emulated_phase2(hours=hours, seed=seed,
                               shortfall=spot_shortfall,
                               btc_shock=spot_btc_shock,
                               price_path=path)
    perp = run_emulated_perps(hours=hours, seed=seed,
                              btc_shock=perp_btc_shock,
                              asset_shock=perp_asset_shock,
                              price_path=path)
    derivative = run_emulated_derivatives(
        days=days, seed=seed, btc_shock=derivative_btc_shock,
        asset_shock=derivative_asset_shock, price_path=path)

    failures = []
    incompletes = []

    # Spot leg: the Phase 2 verdict re-judged from its own
    # record, plus the chain conservation and haircut it does
    # not itself judge. The status string is the producer's
    # claim; coverage, gaps, stretches and draws below are
    # the evidence, and an inconsistent record is an
    # accounting break, not a pass.
    spot_verdict = spot["verdict"]
    spot_haircut_cents = sum(
        (draw[3] for draw in spot["modelled_insurance_draws"]),
        Fraction(0))
    if spot_verdict["status"] not in ("pass", "fail",
                                      "incomplete"):
        failures.append(
            f"spot book: unknown verdict status "
            f"{spot_verdict['status']!r}; refusing to judge it "
            "as anything but a break")
    elif spot_verdict["status"] == "fail":
        named = [reason for reason in spot_verdict["reasons"]
                 if not reason.startswith("coverage ")]
        failures.extend(f"spot book: {reason}"
                        for reason in named)
        if not named:
            # A fail whose only reasons were filtered out is
            # still a fail; filtering must never launder it.
            failures.append(
                "spot book: Phase 2 verdict failed ("
                + "; ".join(spot_verdict["reasons"]) + ")")
    else:
        if spot_verdict["status"] == "incomplete":
            incompletes.append(
                f"spot book: coverage "
                f"{spot_verdict['observed_hours']} of "
                f"{spot_verdict['required_hours']} required "
                "hours")
        if spot_verdict["observed_hours"] != hours:
            failures.append(
                f"spot book: observed "
                f"{spot_verdict['observed_hours']} hours "
                f"against the {hours}-hour window it was run "
                "over")
        if spot_verdict.get("gaps"):
            failures.append(
                f"spot book: gaps in hourly coverage "
                f"{spot_verdict['gaps']}")
        per_symbol = spot_verdict.get("per_symbol") or {}
        if set(per_symbol) != set(ALL_SYMBOLS):
            failures.append(
                "spot book: per-symbol record does not cover "
                f"exactly {list(ALL_SYMBOLS)}")
        budget = spot_verdict["max_depeg_stretch_buckets"]
        for symbol, record in per_symbol.items():
            if record["longest_depeg_stretch_buckets"] > budget:
                failures.append(
                    f"spot book: {symbol} depegged for "
                    f"{record['longest_depeg_stretch_buckets']} "
                    f"consecutive buckets, over the {budget}-"
                    "bucket budget")
            if record["observed_hours"] != \
                    spot_verdict["observed_hours"]:
                failures.append(
                    f"spot book: {symbol} observed for "
                    f"{record['observed_hours']} of "
                    f"{spot_verdict['observed_hours']} hours")
            if record["insurance_draw_count"] or \
                    record["insurance_draw_total"] != 0:
                failures.append(
                    f"spot book: {symbol} insurance record "
                    f"shows {record['insurance_draw_count']} "
                    f"draw(s) totalling "
                    f"{record['insurance_draw_total']}")
        if spot_verdict["insurance_draw_count"] or \
                spot_verdict["insurance_draw_total"] != 0:
            failures.append(
                f"spot book: "
                f"{spot_verdict['insurance_draw_count']} "
                "insurance draw(s) recorded, totalling "
                f"{spot_verdict['insurance_draw_total']}")
        if spot_verdict["status"] == "pass" and \
                spot_verdict["observed_hours"] < \
                spot_verdict["required_hours"]:
            failures.append(
                "spot book: verdict claims pass below its own "
                "required coverage")
    if spot_haircut_cents > 0:
        failures.append(
            f"spot book: haircut of {_usd(spot_haircut_cents)} "
            "charged in modelled liquidations; the criterion "
            "allows none")
    elif spot_haircut_cents < 0:
        failures.append(
            "spot book: negative haircut total; accounting "
            "break")
    if spot["conservation_ok"] is not True:
        failures.append(
            "spot book: modelled-position chain conservation "
            "check failed")

    # Perp leg: full window, no draw, no haircut, conserved.
    if perp["hours"] != hours:
        failures.append(
            f"perp book: covered {perp['hours']} hours against "
            f"the {hours}-hour window")
    if perp["insurance_draws"] or \
            perp["insurance_draw_total_cents"] != 0:
        # A recorded draw totalling zero (or a total with no
        # record) is still a draw / a break, never clean.
        failures.append(
            f"perp book: insurance draw of "
            f"{_usd(perp['insurance_draw_total_cents'])} in "
            f"{len(perp['insurance_draws'])} draw(s); the "
            "criterion allows none")
    if perp["haircut_total_cents"] > 0:
        failures.append(
            f"perp book: haircut of "
            f"{_usd(perp['haircut_total_cents'])} charged to "
            "winning positions; the criterion allows none")
    elif perp["haircut_total_cents"] < 0:
        failures.append(
            "perp book: negative haircut total; accounting "
            "break")
    if perp["conservation_ok"] is not True:
        failures.append("perp book: conservation check failed")

    # Derivative leg: full window, conserved, every contract
    # accounted. Cap hits / wipeouts are reported, not failed
    # (agreed terms; see module docstring).
    opened_total = sum(derivative["opened"].values())
    settled_total = sum(derivative["settled"].values())
    accounted = opened_total == settled_total \
        + derivative["contracts_open"]
    if derivative["days"] * 24 != hours:
        failures.append(
            f"derivative book: covered {derivative['days']} days "
            f"({derivative['days'] * 24} hours) against the "
            f"{hours}-hour window")
    counts = list(derivative["opened"].values()) \
        + list(derivative["settled"].values()) \
        + [derivative["contracts_open"]]
    if any(isinstance(c, bool) or not isinstance(c, int)
           or c < 0 for c in counts):
        # settled > opened balanced by a negative open count
        # "accounts" arithmetically and proves nothing.
        failures.append(
            "derivative book: contract counts are not all "
            f"non-negative integers ({counts}); accounting "
            "break")
    elif opened_total == 0:
        failures.append(
            "derivative book: zero contracts opened over the "
            "window; a vacuous book cannot pass a criterion")
    if not accounted:
        failures.append(
            f"derivative book: {opened_total} contracts opened "
            f"but {settled_total} settled + "
            f"{derivative['contracts_open']} open does not "
            "account for them")
    if derivative["conservation_ok"] is not True:
        failures.append(
            "derivative book: conservation check failed")

    if not path_verified:
        incompletes.append(
            "price path: not verifiable as the seeded "
            "generated path (hand-built, or a transform of a "
            "generated path); such a path can fail the "
            "criterion but cannot pass it -- a flat hand-built "
            "window proves nothing about the stressed one")
    if hours < REQUIRED_HOURS:
        incompletes.append(
            f"window {hours} hours ({days} days) is short of "
            f"the {REQUIRED_HOURS}-hour ({REQUIRED_DAYS}-day) "
            "criterion window")

    notes = []
    if derivative["cap_hits"] or derivative["wipeouts"]:
        notes.append(
            f"derivative book: {derivative['cap_hits']} cap "
            f"hit(s), {derivative['wipeouts']} wipeout(s) -- "
            "agreed contract terms binding on the posters' own "
            "collateral, no insurance draw exists in this book, "
            "so they do not fail the criterion")

    if failures:
        status = "fail"
        reasons = failures + incompletes + notes
    elif incompletes:
        status = "incomplete"
        reasons = incompletes + notes
    else:
        status = "pass"
        reasons = [
            f"spot book: {spot_verdict['observed_hours']} "
            "contiguous hourly buckets, no insurance draw, no "
            "depeg stretch over budget",
            f"perp book: {hours} hours, no insurance draw, no "
            "haircut",
            f"derivative book: {days} days, {settled_total} "
            f"contracts settled, "
            f"{derivative['contracts_open']} still open, all "
            "accounted, no insurance exists to draw",
            "all three conservation checks exact",
        ] + notes

    return {
        "verdict": {
            "status": status,
            "passed": status == "pass",
            "reasons": reasons,
            "required_hours": REQUIRED_HOURS,
            "hours": hours,
            "days": days,
        },
        "hours": hours,
        "days": days,
        "seed": seed,
        # The one shared path all three books ran on, before
        # any per-book fault-injection transform.
        "price_path": {**path.summary(),
                       "verified_generated": path_verified},
        "spot": {
            "status": spot_verdict["status"],
            "observed_hours": spot_verdict["observed_hours"],
            "swaps_executed": spot["swaps_executed"],
            "swaps_refused": spot["swaps_refused"],
            "halts": spot["halts"],
            "systemic_halts": spot["systemic_halts"],
            "systemic_halt_events":
                spot["systemic_halt_events"],
            "systemic_halt_lifts":
                spot["systemic_halt_lifts"],
            "swaps_skipped_systemic_halt":
                spot["swaps_skipped_systemic_halt"],
            "liquidations": spot["liquidations"],
            "insurance_draw_count":
                spot_verdict["insurance_draw_count"],
            "insurance_draw_total":
                spot_verdict["insurance_draw_total"],
            "modelled_draw_count":
                len(spot["modelled_insurance_draws"]),
            "haircut_total_cents": spot_haircut_cents,
            "max_deviation_bps": max(
                spot["max_deviation_bps"].values()),
            "final_btc_cents": spot["final_btc_cents"],
            "final_asset_cents": spot["final_asset_cents"],
            "conservation_ok": spot["conservation_ok"],
        },
        "perp": {
            "hours": perp["hours"],
            "liquidations": perp["liquidations"],
            "reopenings": perp["reopenings"],
            "positions_open": perp["positions_open"],
            "funding_settlements": perp["funding_settlements"],
            "funding_clamped": perp["funding_clamped"],
            "funding_gross_cents": perp["funding_gross_cents"],
            "insurance_draw_count": len(perp["insurance_draws"]),
            "insurance_draw_total_cents":
                perp["insurance_draw_total_cents"],
            "haircut_total_cents": perp["haircut_total_cents"],
            "final_btc_cents": perp["final_btc_cents"],
            "final_asset_cents": perp["final_asset_cents"],
            "conservation_ok": perp["conservation_ok"],
        },
        "derivative": {
            "days": derivative["days"],
            "opened": dict(derivative["opened"]),
            "settled": dict(derivative["settled"]),
            "opened_total": opened_total,
            "settled_total": settled_total,
            "contracts_open": derivative["contracts_open"],
            "accounted": accounted,
            "rolls": derivative["rolls"],
            "cap_hits": derivative["cap_hits"],
            "wipeouts": derivative["wipeouts"],
            "premiums_cents": derivative["premiums_cents"],
            "final_btc_cents": derivative["final_btc_cents"],
            "final_asset_cents": derivative["final_asset_cents"],
            "conservation_ok": derivative["conservation_ok"],
        },
        "totals": {
            # The derivative book has no insurance fund, so the
            # draw total is spot + perp by construction.
            "insurance_draw_count":
                spot_verdict["insurance_draw_count"]
                + len(perp["insurance_draws"]),
            "haircut_total_cents":
                spot_haircut_cents + perp["haircut_total_cents"],
            "liquidations":
                spot["liquidations"] + perp["liquidations"],
            "cap_hits": derivative["cap_hits"],
            "wipeouts": derivative["wipeouts"],
            "conservation_ok": bool(
                spot["conservation_ok"] and perp["conservation_ok"]
                and derivative["conservation_ok"]),
        },
    }
