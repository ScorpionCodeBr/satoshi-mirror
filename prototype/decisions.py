#!/usr/bin/env python3
"""Decision-council parameters (DECISIONS.md, 2026-12-15).

Pure functions, integer cents/sats/basis points (the book-aware
overflow helper also accepts exact ``Fraction`` cents, as the perp
engine accounts in Fractions), no I/O, no network.
Emulation/design only: nothing here moves real money or touches mainnet.
"""

from fractions import Fraction

BPS = 10_000
CLASSES = ("A", "B", "C")
CR_TARGET_BPS = {"A": 18_000, "B": 21_000, "C": 25_000}
CR_LIQUIDATION_BPS = {"A": 15_000, "B": 17_000, "C": 20_000}

# 1. Operator economics: treasury-half split, bond tiers, slash rules.
TREASURY_SPLIT_BPS = {"operators": 7_000, "infrastructure": 2_000,
                      "audit_reserve": 1_000}
OPERATOR_BOND_TIERS = ((100_000_00, 5_000_00), (1_000_000_00, 12_500_00),
                       (None, 25_000_00))  # (cap cents, bond cents)
OPERATOR_TESTNET_BOND_SATS = 1_000_000  # nominal 0.01 BTC, emulation only
PROVABLE_FAULTS = ("double_sign", "contradicts_own_source")

# 2. Rollup.
ROLLUP = {"dedicated": True, "proof_system": "hash-based STARK/FRI",
          "block_seconds": 2, "l1_batch_minutes": 10,
          "max_fee_cents": 1, "forced_exit_days": 7,
          "holds_user_btc": False, "admin_key": False}

# 3. Leverage cap (Phase 3 perpetuals only, after 6 clean spot months).
LEVERAGE_CAP = {"A": 2, "B": 2, "C": 1}

# 4. Launch order, gated wave by wave (30 clean days + class sub-fund at target).
LAUNCH_WAVES = (("mSPY",), ("mAAPL", "mPETR4"), ("mMXRF11", "mXAU"),
                ("mMSFT", "mQQQ", "mBOVA11", "mVALE3", "mITUB4",
                 "mEWZ", "mNVDA"))
LAUNCH_GATE_CLEAN_DAYS = 30

# 5. Insurance: per-class sub-funds (owner decision 2026-12-16), not pooled,
# and separate per book (tribunal 2026-12-16, DECISIONS.md section 5):
# spot and perp never share a sub-fund and never draw across books.
INSURANCE_SCOPE = "per_class"    # one sub-fund per asset class A/B/C
INSURANCE_BOOKS = ("spot", "perp")
INSURANCE_SHARING = "separate_per_book_per_class"  # six sub-funds, no cross-draw
INSURANCE_TARGET_BPS = 500       # 5% of class supply (spot) / open notional (perp)
# Circuit breaker (WHITEPAPER.md section 5.3): a price move of more
# than 10% without corroboration from a second independent source
# halts minting/trading for that asset; redemption never halts.
CIRCUIT_BREAKER_BPS = 1_000      # strictly more than 10% trips
ORACLE_DISAGREEMENT_BPS = 100    # section 5.3: spread exceeding 1% halts
# Halt-lifting rule (ORACLE_SPEC.md section 5): a tripped section
# 5.3 trigger latches a per-symbol halt -- any of the three
# triggers, the uncorroborated >10% move included, because the
# spec's "a halt" follows the full trigger list and a later
# corroborated print is exactly what clean rounds exist to
# prove. The halt lifts automatically after two consecutive
# clean oracle rounds (disagreement back UNDER 1% -- strictly
# below 100 bps, so exactly 100 does not count as clean even
# though it does not trip -- with a second source
# corroborating), or by a 7-of-11 oracle vote once the halt has
# lasted more than 1 hour (strictly: exactly 60 minutes is not
# enough). Exits never halt.
BREAKER_HALT_TRIGGERS = ("price_move", "btc_price_move",
                         "oracle_disagreement",
                         "btc_oracle_disagreement",
                         "settlement_fix")
BREAKER_HALT_CLEAN_ROUNDS = 2
BREAKER_HALT_VOTE_THRESHOLD = 7      # of 11, as the asset halt
BREAKER_HALT_VOTE_AFTER_MINUTES = 60  # strictly more than 1 hour
INSURANCE_OVERFLOW_BPS = 750     # sweep above 7.5% to treasury
# Perp replenishment (tribunal 2026-12-16, DECISIONS.md section 5):
# 0.05% on opening and on voluntary closing notional, each side
# paying its own, credited in full to that class's perp sub-fund
# (overflow above 7.5% sweeps as above). Liquidation is exempt --
# the 1% keeper bonus already prices that exit.
PERP_FEE_BPS = 5                 # 0.05%, same rate as the AMM swap fee
PERP_FEE_DESTINATION = "perp_subfund_of_class"
# Perp sub-fund wind-down (tribunal 2026-12-16, DECISIONS.md
# section 5): after 180 days with no open position in the class,
# only the unconsumed fee layer sweeps to the treasury; seeded
# principal is never swept for dormancy.
PERP_WIND_DOWN_DORMANT_HOURS = 180 * 24   # 4,320 logical hours
PERP_WIND_DOWN_SWEEPS = "fee_layer_only"
# Spot sub-fund wind-down/closure (tribunal 2026-12-16,
# DECISIONS.md section 5): same 180-day dormancy proof. The spot
# engine takes no seeded principal -- its sub-fund is fee income
# only -- so the whole remaining balance is the fee layer and
# sweeps; formal closure is terminal for the class.
SPOT_WIND_DOWN_DORMANT_HOURS = 180 * 24   # 4,320 logical hours
SPOT_WIND_DOWN_SWEEPS = "fee_layer_all_no_seeded_principal"
# Emergency closure of a live class/symbol (tribunal 2026-12-16,
# DECISIONS.md section 5): 9-of-11 operators plus a qualifying
# trigger and an anchored evidence hash declare terminal
# settlement mode -- new mints/opens halt permanently, exits
# never halt, no forced settlement at a print. 9, not the pause
# trigger's 7: closure is irreversible, so it sits at the
# pause extend/resume bar, never below it.
EMERGENCY_CLOSURE_TRIGGERS = ("oracle_dead", "asset_delisted",
                              "listing_fraud")
EMERGENCY_CLOSURE_THRESHOLD = 9      # of 11, irreversible act
EMERGENCY_CLOSURE_HALTS = ("masset_mint", "perp_open",
                           "insurance_seed", "perp_funding",
                           "insurance_overflow_sweep")
EMERGENCY_CLOSURE_NEVER_HALTS = ("redeem", "burn", "perp_close",
                                 "top_up", "liquidation",
                                 "forced_exit")
# Dust-tail reserve (tribunal 2026-12-16, DECISIONS.md section 5;
# the recorded dissent of the emergency-closure round, adopted as
# the next named slice): after 4,320 hours in class-wide
# settlement, a remaining aggregate spot debt / perp gross
# notional of at most US$ 1,000 no longer strands the whole
# sub-fund -- the class formally closes retaining 100% of that
# dust amount (in qBTC at the closure BTC price, capped by what
# the sub-fund holds) as a reserve claimable indefinitely: dust
# exits never halt, draws still pay from the reserve, and only
# when the book is finally empty does the unspent reserve
# release (spot: to the treasury; perp: fee layer to the
# treasury, principal pro-rata to seeders). Above the cap, or
# before the wait, closure still requires an empty book.
DUST_TAIL_SETTLEMENT_HOURS = 180 * 24   # 4,320 logical hours
DUST_TAIL_MAX_CENTS = 1_000_00          # US$ 1,000 aggregate
DUST_TAIL_RESERVE_BPS = 10_000          # retain 100% of the dust
# Reversible asset halt, stage one (tribunal 2026-12-16, adopting
# the emergency-closure round's recorded dissent): 7-of-11 plus a
# qualifying trigger and anchored evidence halt ONE symbol for
# 72 hours while a 9-of-11 closure vote assembles -- unlike the
# section 6 pause, tier-mates keep minting/opening. The same
# 7-of-11 lifts it (a false alarm must not need a higher bar to
# undo than to declare), expiry is automatic, and at most two
# extensions with renewed evidence are allowed, so 7 operators
# can never halt a symbol for more than 216 hours in one episode
# (a re-halt inside the 72-hour cooldown after expiry or a lift
# counts as an extension, not a fresh episode): beyond that the
# choice is 9-of-11 closure or the halt lapses. Exits never halt.
ASSET_HALT_THRESHOLD = 7        # of 11, to declare or lift
ASSET_HALT_HOURS = 72
ASSET_HALT_MAX_EXTENSIONS = 2   # 72 + 2 x 72 = 216 hours at most
ASSET_HALT_COOLDOWN_HOURS = 72
ASSET_HALT_HALTS = ("masset_mint", "perp_open", "perp_funding")
ASSET_HALT_NEVER_HALTS = EMERGENCY_CLOSURE_NEVER_HALTS
# Oracle-staleness fallback (tribunal 2026-12-16, adopting the
# emergency-closure round's remaining recorded dissent): if no
# verified oracle print for a symbol has been recorded for 90
# days, anyone may declare that symbol in staleness settlement
# -- the operators themselves may be dead, so no vote can be
# required. Narrower than the rejected permissionless trigger:
# symbol-scoped only, exits never halt, nothing is force-settled
# or distributed, and a fresh verified print lifts it, so 90
# days of censorship cannot kill a class or move funds; it only
# stops new minting/opening/funding against a dead print. No
# recorded print proves nothing (unknown is not stale).
ORACLE_STALENESS_HOURS = 90 * 24        # 2,160 logical hours
ORACLE_STALENESS_HALTS = ASSET_HALT_HALTS
ORACLE_STALENESS_NEVER_HALTS = EMERGENCY_CLOSURE_NEVER_HALTS

# 6. qBTC emergency pause.
PAUSE_TRIGGERS = ("ec_break_demonstrated", "unexplained_vault_spend",
                  "pqc_forgery_demonstrated")
PAUSE_HALTS = ("qbtc_mint", "masset_mint")
PAUSE_NEVER_HALTS = ("redeem", "burn", "top_up", "liquidation",
                     "forced_exit")
PAUSE_HOURS = 72
PAUSE_ATTEST_THRESHOLD = 7       # of 11, to trigger
PAUSE_EXTEND_THRESHOLD = 9       # of 11, to extend or resume

# 7. Listing bond: USD-denominated by class, paid in BTC at the TWAP.
LISTING_BOND_CENTS = {"A": 500_00, "B": 1_000_00, "C": 2_500_00}
LISTING_SLASH_BPS = {"fraud": 10_000, "spam_or_incomplete": 2_500,
                     "good_faith_no_list": 0}
CHALLENGE_BOND_BPS = 1_000       # 10% of the listing bond
# Listing adjudication (DECISIONS.md section 7 addendum): the 11
# operators judge, conflicted operators recused, thresholds absolute
# of 11 so recusal never lowers the bar. Fraud confiscates 100% of
# the bond -- an irreversible act, so 9-of-11 like emergency
# closure; spam slashes 25%, so 7-of-11 like the reversible halt.
# No verdict inside 14 days of the challenge close defaults to no
# slash: silence must never confiscate.
LISTING_ADJUDICATORS = 11
LISTING_FRAUD_THRESHOLD = 9
LISTING_SPAM_THRESHOLD = 7
LISTING_ADJUDICATION_DAYS = 14


def _check_class(asset_class):
    if asset_class not in CLASSES:
        raise ValueError(f"unknown asset class: {asset_class!r}")


def _check_nonneg_cents(name, value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer number "
                         f"of cents, got {value!r}")


def _check_int(name, value, minimum=None, maximum=None):
    """Strict int (bool/float/Fraction refused) within bounds."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer, got {value!r}")
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} must be <= {maximum}, got {value}")
    return value


def _check_operators(attesting_operators):
    return _check_int("attesting operators", attesting_operators,
                      minimum=0, maximum=11)


def _cents_to_sats(cents, btc_usd_cents):
    _check_nonneg_cents("cents", cents)
    _check_int("btc_usd_cents", btc_usd_cents, minimum=1)
    return -(-cents * 100_000_000 // btc_usd_cents)  # ceil: bond never short


def operator_bond_cents(total_supply_cap_cents):
    _check_nonneg_cents("total_supply_cap_cents",
                        total_supply_cap_cents)
    for cap, bond in OPERATOR_BOND_TIERS:
        if cap is None or total_supply_cap_cents <= cap:
            return bond
    raise AssertionError("unreachable")


def operator_pay(treasury_cents, valid_rounds):
    """Split treasury revenue; operators paid pro-rata to valid rounds.

    Returns dict with infrastructure/audit shares and per-operator cents.
    Rounding remainder goes to audit_reserve so cents are conserved.
    """
    _check_nonneg_cents("treasury_cents", treasury_cents)
    if not isinstance(valid_rounds, dict):
        raise ValueError("valid_rounds must be a dict of "
                         "operator -> valid round count")
    for operator, rounds in valid_rounds.items():
        _check_int(f"valid_rounds[{operator!r}]", rounds, minimum=0)
    pool = treasury_cents * TREASURY_SPLIT_BPS["operators"] // BPS
    infra = treasury_cents * TREASURY_SPLIT_BPS["infrastructure"] // BPS
    total_rounds = sum(valid_rounds.values())
    per_operator = {op: (pool * rounds // total_rounds if total_rounds else 0)
                    for op, rounds in valid_rounds.items()}
    audit = treasury_cents - infra - sum(per_operator.values())
    return {"operators": per_operator, "infrastructure": infra,
            "audit_reserve": audit}


def operator_month_status(missed_rounds, total_rounds):
    _check_int("missed_rounds", missed_rounds, minimum=0)
    _check_int("total_rounds", total_rounds, minimum=1)
    if missed_rounds > total_rounds:
        raise ValueError("invalid round counts")
    # Exact cross-multiplication, never floored bps: until
    # 2026-12-18 the floor read 4,321 missed of 43,200 minutely
    # rounds (10.0023%) as 1,000 bps and paid the month, and
    # 10,801 of 43,200 (25.0023%) as 2,500, forfeiting pay
    # instead of removing by reshare -- "more than 10% / 25%"
    # (DECISIONS.md section 1) is a ratio, not a rounded print
    # of one. Exactly 10% / 25% still does not cross.
    if missed_rounds * BPS > 2_500 * total_rounds:
        return "remove_by_reshare"
    if missed_rounds * BPS > 1_000 * total_rounds:
        return "forfeit_month_pay"
    return "paid"


def slash_bps(fault):
    """Only provable faults slash; honest outliers lose the round's pay."""
    return 10_000 if fault in PROVABLE_FAULTS else 0


def leverage_cap(asset_class):
    _check_class(asset_class)
    return LEVERAGE_CAP[asset_class]


def _check_perp_inputs(notional_cents, asset_class, leverage):
    _check_class(asset_class)
    _check_nonneg_cents("notional_cents", notional_cents)
    _check_int("leverage", leverage, minimum=1,
               maximum=LEVERAGE_CAP[asset_class])


def perp_margin_cents(notional_cents, asset_class, leverage):
    _check_perp_inputs(notional_cents, asset_class, leverage)
    return -(-notional_cents * CR_TARGET_BPS[asset_class]
             // (BPS * leverage))


def perp_liquidation_level_cents(notional_cents, asset_class, leverage):
    _check_perp_inputs(notional_cents, asset_class, leverage)
    return (notional_cents * CR_LIQUIDATION_BPS[asset_class]
            // (BPS * leverage))


def insurance_target_cents(asset_supply_cents):
    _check_nonneg_cents("asset_supply_cents", asset_supply_cents)
    return -(-asset_supply_cents * INSURANCE_TARGET_BPS // BPS)


def supply_cap_raise_allowed(subfund_cents, new_cap_cents):
    """Seeding gate (DECISIONS.md section 5), per class.

    A class supply cap may rise to ``new_cap_cents`` only once that
    class's insurance sub-fund already holds 5% of the new cap, with
    the target rounded up to whole cents (never short).
    """
    _check_nonneg_cents("subfund_cents", subfund_cents)
    _check_nonneg_cents("new_cap_cents", new_cap_cents)
    return subfund_cents >= insurance_target_cents(new_cap_cents)


def max_supported_cap_cents(subfund_cents):
    """Largest class cap the seeding gate allows for this sub-fund.

    Exact inverse of ``supply_cap_raise_allowed``: the ceil-rounded 5%
    target fits in the sub-fund iff cap * 500 <= subfund * 10_000, so
    the largest such cap is floor(subfund * 10_000 / 500) cents.
    """
    _check_nonneg_cents("subfund_cents", subfund_cents)
    return subfund_cents * BPS // INSURANCE_TARGET_BPS


def circuit_breaker_tripped(reference_cents, new_cents):
    """Section 5.3 breaker judge, exact integer arithmetic.

    True iff ``new_cents`` moved strictly more than 10% from the
    last accepted reference print: exactly +10% / -10% does not
    trip ("more than 10%"), one cent beyond does. Corroboration
    is the caller's input (a second independent source, or an
    ex-date distribution drop the oracle reports, which section
    5.4 says must never trip the breaker); this judge only
    measures the move.
    """
    if isinstance(reference_cents, bool) \
            or not isinstance(reference_cents, int) \
            or reference_cents <= 0:
        raise ValueError("reference_cents must be a positive "
                         "integer number of cents")
    if isinstance(new_cents, bool) \
            or not isinstance(new_cents, int) or new_cents <= 0:
        raise ValueError("new_cents must be a positive integer "
                         "number of cents")
    return (abs(new_cents - reference_cents) * BPS
            > CIRCUIT_BREAKER_BPS * reference_cents)


def oracle_disagreement_tripped(spread_bps):
    """Section 5.3 second trigger: oracle disagreement over 1%.

    ``spread_bps`` is the spread between the highest and lowest
    accepted oracle reports, in basis points, as measured by the
    oracle layer (caller input in the emulation, like
    corroboration). Exactly 100 bps does not trip ("exceeds 1%");
    101 does. Corroboration of a price move never overrides this
    trigger: if the sources disagree by more than 1%, there is no
    print to corroborate. ``None`` means the caller reported no
    spread and is refused here -- callers that accept an
    unreported spread must say so explicitly, never silently.
    """
    if isinstance(spread_bps, bool) \
            or not isinstance(spread_bps, int) or spread_bps < 0:
        raise ValueError("spread_bps must be a non-negative "
                         "integer number of basis points")
    return spread_bps > ORACLE_DISAGREEMENT_BPS


def settlement_fix_tripped(minutes_since_due, window_minutes):
    """Section 5.3 third trigger: missing/delayed settlement fix.

    ``minutes_since_due`` is how long ago the asset's settlement
    fix was due to publish and has not (a missing fix's delay
    grows until it publishes); ``window_minutes`` is that fix's
    declared publication window. The window is per fix -- a B3
    closing auction, a NYSE official close and the LBMA PM fix
    publish on different schedules declared at listing -- so it
    is an input, never a universal constant invented here.
    Exactly at the window's end does not trip ("beyond its
    publication window"); one minute beyond does. Corroboration
    of a price move never overrides this trigger: a corroborated
    TWAP is not the fix settlement is written against.
    """
    for name, value in (("minutes_since_due", minutes_since_due),
                        ("window_minutes", window_minutes)):
        if isinstance(value, bool) or not isinstance(value, int) \
                or value < 0:
            raise ValueError(f"{name} must be a non-negative "
                             "integer number of minutes")
    return minutes_since_due > window_minutes


def _check_minute(name, value, allow_none=False):
    if value is None and allow_none:
        return
    if isinstance(value, bool) or not isinstance(value, int) \
            or value < 0:
        raise ValueError(f"{name} must be a non-negative integer "
                         "number of minutes")


def breaker_halt_trip(record, trigger, minute):
    """Latch (or re-trip) a section 5.3 circuit-breaker halt.

    ``record`` is None or the dict a previous transition
    returned (``trigger``, ``since_minute``, ``clean_rounds``).
    ``minute`` is the caller's logical minute, or None when the
    caller supplied no clock -- then the halt still latches and
    clean rounds can lift it, but a vote lift can never prove
    the halt lasted more than 1 hour and fails closed. A
    re-trip while halted resets the clean-round count (the
    tripping attempt is itself a dirty round) but keeps the
    original trigger and start minute, so repeated trips
    cannot postpone the vote-lift clock. The one exception: a
    halt latched without a clock adopts the first clocked
    re-trip's minute -- the halt provably already existed
    then, so that minute is a lower bound on its age, never
    an early lift. Until 2026-12-18 such a halt kept
    ``since_minute`` None forever, so the 7-of-11 escape hatch
    stayed dead (vote at minute 100,000 refused, "halt start
    minute unknown") precisely when the oracle never produced
    two clean rounds. Returns ``(new_record, result)``.
    """
    if trigger not in BREAKER_HALT_TRIGGERS:
        raise ValueError(f"unknown breaker trigger: {trigger!r}")
    _check_minute("minute", minute, allow_none=True)
    if record is None:
        new = {"trigger": trigger, "since_minute": minute,
               "clean_rounds": 0}
        return new, {"halted": True, "already_halted": False,
                     "trigger": trigger, "since_minute": minute,
                     "clean_rounds": 0}
    new = dict(record, clean_rounds=0)
    if new["since_minute"] is None and minute is not None:
        new["since_minute"] = minute
    return new, {"halted": True, "already_halted": True,
                 "trigger": trigger,
                 "since_minute": new["since_minute"],
                 "clean_rounds": 0}


def breaker_round_clean(spread_bps, corroborated):
    """Whether an oracle round counts as clean (ORACLE_SPEC 5).

    Clean means disagreement back under 1% -- strictly below
    100 bps; exactly 100 does not trip the breaker but is not
    clean either, so a symbol hovering at the boundary cannot
    lift its halt -- and a second independent source
    corroborating. Both inputs are the oracle layer's report
    (caller inputs in the emulation).
    """
    if isinstance(spread_bps, bool) \
            or not isinstance(spread_bps, int) or spread_bps < 0:
        raise ValueError("spread_bps must be a non-negative "
                         "integer number of basis points")
    if not isinstance(corroborated, bool):
        raise ValueError("corroborated must be a bool")
    return spread_bps < ORACLE_DISAGREEMENT_BPS and corroborated


def breaker_halt_round(record, spread_bps, corroborated):
    """One reported oracle round against a latched halt.

    Two consecutive clean rounds lift the halt automatically;
    any non-clean round resets the count to zero. With no
    active halt the round is a no-op (it neither pre-arms a
    future lift nor is it an error). Returns
    ``(new_record_or_None, result)``.
    """
    clean = breaker_round_clean(spread_bps, corroborated)
    if record is None:
        return None, {"halted": False, "clean": clean,
                      "clean_rounds": 0, "lifted": False,
                      "reason": "no active halt"}
    if not clean:
        new = dict(record, clean_rounds=0)
        return new, {"halted": True, "clean": False,
                     "clean_rounds": 0, "lifted": False,
                     "reason": None}
    count = record["clean_rounds"] + 1
    if count >= BREAKER_HALT_CLEAN_ROUNDS:
        return None, {"halted": False, "clean": True,
                      "clean_rounds": count, "lifted": True,
                      "reason": None}
    new = dict(record, clean_rounds=count)
    return new, {"halted": True, "clean": True,
                 "clean_rounds": count, "lifted": False,
                 "reason": None}


def breaker_halt_vote_lift(record, attesting_operators, minute):
    """Lift a latched halt by 7-of-11 vote after more than 1 hour.

    The vote is the escape hatch for a halt whose oracle never
    produces two clean rounds; the 1-hour wait (strictly more
    than 60 minutes from the trip) keeps it from becoming the
    routine path that bypasses the clean-round proof. The
    operator count follows the codebase's attestation pattern
    (a count of distinct operators, 0..11, as in the asset
    halt). A halt latched without a clock cannot prove its
    age and fails closed. Returns ``(new_record_or_None,
    result)``; a refused lift returns the record unchanged.
    """
    if isinstance(attesting_operators, bool) \
            or not isinstance(attesting_operators, int) \
            or not 0 <= attesting_operators <= 11:
        raise ValueError("attesting operators must be 0..11")
    _check_minute("minute", minute)
    result = {"lifted": False, "halted": record is not None,
              "threshold": BREAKER_HALT_VOTE_THRESHOLD,
              "reason": None}
    if record is None:
        result["reason"] = "no active halt"
        return None, result
    if attesting_operators < BREAKER_HALT_VOTE_THRESHOLD:
        result["reason"] = "below 7-of-11"
        return record, result
    if record["since_minute"] is None:
        result["reason"] = "halt start minute unknown"
        return record, result
    if minute - record["since_minute"] \
            <= BREAKER_HALT_VOTE_AFTER_MINUTES:
        result["reason"] = "halt has not lasted more than 1 hour"
        return record, result
    result.update(lifted=True, halted=False)
    return None, result


class SystemicBtcHalt:
    """Shared system-wide BTC/USD halt state (ORACLE_SPEC section 7).

    One instance is the single source of truth for every book
    wired to it: a BTC-leg trip latched through the spot book
    halts perp opening too (and vice versa), because the
    collateral/margin leg is common to the whole system, not
    to one book. Books constructed without one get a private
    instance, preserving standalone-emulation behaviour. Only
    BTC-leg triggers may latch it; asset-leg triggers stay
    per symbol in each book. Transitions reuse the judges
    above, so the clean-round and vote rules cannot drift
    between books.
    """

    def __init__(self):
        self.record = None

    @property
    def halted(self):
        return self.record is not None

    def trip(self, trigger, minute):
        if trigger not in ("btc_price_move",
                           "btc_oracle_disagreement"):
            raise ValueError(
                f"not a BTC-leg trigger: {trigger!r}")
        self.record, result = breaker_halt_trip(
            self.record, trigger, minute)
        return result

    def report_round(self, spread_bps, corroborated):
        self.record, result = breaker_halt_round(
            self.record, spread_bps, corroborated)
        return result

    def vote_lift(self, attesting_operators, minute):
        record, result = breaker_halt_vote_lift(
            self.record, attesting_operators, minute)
        if result["lifted"]:
            self.record = record
        return result


def insurance_overflow_cents(subfund_cents, asset_supply_cents):
    """Amount above 7.5% of supply that sweeps to the treasury split.

    Zero supply sweeps nothing (dormant-book guard, as in the
    perp book): a zero ceiling would strip the whole sub-fund
    exactly when the class is dormant, destroying the cover
    the next mint relies on. The sweep resumes against the
    then-current supply once supply is non-zero; releasing a
    permanently closed class's balance is the wind-down
    rule's job, never this helper's.
    """
    _check_nonneg_cents("subfund_cents", subfund_cents)
    _check_nonneg_cents("asset_supply_cents", asset_supply_cents)
    if asset_supply_cents == 0:
        return 0
    ceiling = asset_supply_cents * INSURANCE_OVERFLOW_BPS // BPS
    return max(0, subfund_cents - ceiling)


def insurance_draw(subfund_cents, shortfall_cents):
    """Pay only this asset's shortfall from its own sub-fund.

    Returns (paid, residual_haircut) in cents; the residual is shared
    pro-rata by that asset's holders only.
    """
    _check_nonneg_cents("subfund_cents", subfund_cents)
    _check_nonneg_cents("shortfall_cents", shortfall_cents)
    paid = min(subfund_cents, shortfall_cents)
    return paid, shortfall_cents - paid


def _check_book(book):
    if book not in INSURANCE_BOOKS:
        raise ValueError(f"unknown insurance book: {book!r}")


def _check_nonneg_exact_cents(name, value):
    if (isinstance(value, bool)
            or not isinstance(value, (int, Fraction)) or value < 0):
        raise ValueError(f"{name} must be a non-negative exact number "
                         f"of cents, got {value!r}")


def book_insurance_overflow_cents(book, subfund_cents, base_cents):
    """Amount above 7.5% of the book's base that sweeps to treasury.

    Spot base is class supply, perp base is class matched open
    notional (matched interest counted once). The ceiling is floored
    to whole cents, as in ``insurance_overflow_cents``, so the
    sub-fund never retains above 7.5%. A zero base sweeps
    nothing in either book (spot zero supply included, as in
    ``insurance_overflow_cents``): a zero ceiling would strip
    the whole sub-fund exactly when the book is dormant,
    destroying the cover (and the 5%-of-new-cap seeding) the
    next mint/opening relies on. The sweep resumes, against
    the then-current base, on the next fee credit with a
    non-zero base; a permanently closed book's fee layer is
    released by the wind-down rule (180 dormant days, fee
    layer only -- ``PERP_WIND_DOWN_DORMANT_HOURS`` /
    ``SPOT_WIND_DOWN_DORMANT_HOURS``), never by this sweep.
    Exact ``Fraction`` cents are accepted (the perp engine's
    unit) and returned exactly; floats, bools and negatives are
    refused.
    """
    _check_book(book)
    _check_nonneg_exact_cents("subfund_cents", subfund_cents)
    _check_nonneg_exact_cents("base_cents", base_cents)
    if base_cents == 0:
        return subfund_cents * 0
    ceiling = base_cents * INSURANCE_OVERFLOW_BPS // BPS
    return max(subfund_cents * 0, subfund_cents - ceiling)


def book_cap_raise_allowed(book, subfund_cents, new_cap_cents):
    """Seeding gate for either book's own sub-fund, per class.

    Spot: a class supply cap rises only once the spot sub-fund holds
    5% of the new cap. Perp: a class open-interest cap rises only
    once the perp sub-fund holds 5% of the new cap (matched open
    interest counted once). Neither book's sub-fund can seed the
    other's cap: the balance passed in must be that book's own.
    """
    _check_book(book)
    return supply_cap_raise_allowed(subfund_cents, new_cap_cents)


def insurance_draw_from_subfunds(subfunds, book, asset_class,
                                 shortfall_cents):
    """Draw a shortfall from its own (book, class) sub-fund only.

    ``subfunds`` maps ``(book, asset_class)`` to integer cents.
    Returns ``(paid, residual_haircut, new_subfunds)``; the input
    mapping is not mutated and every other sub-fund -- the other
    book's included -- is returned untouched, however large the
    residual. A perp gap therefore haircuts the perp book, never
    spot holders, and a spot gap never reaches perp margin money.
    """
    _check_book(book)
    _check_class(asset_class)
    _check_nonneg_cents("shortfall_cents", shortfall_cents)
    if not isinstance(subfunds, dict):
        raise ValueError("subfunds must be a dict keyed by "
                         "(book, asset_class)")
    for key, value in subfunds.items():
        if (not isinstance(key, tuple) or len(key) != 2
                or key[0] not in INSURANCE_BOOKS
                or key[1] not in CLASSES):
            raise ValueError(f"unknown sub-fund key: {key!r}")
        _check_nonneg_cents(f"subfunds[{key!r}]", value)
    key = (book, asset_class)
    if key not in subfunds:
        raise ValueError(f"missing sub-fund: {key!r}")
    paid, residual = insurance_draw(subfunds[key], shortfall_cents)
    new_subfunds = dict(subfunds)
    new_subfunds[key] = subfunds[key] - paid
    return paid, residual, new_subfunds


def pause_decision(trigger, attesting_operators):
    """Whether a trigger halts minting; exits are never halted.

    Strict inputs: ``attesting_operators`` must be an int in
    0..11 (7.5, True and "7" are refused, never rounded or
    coerced) and ``trigger`` must be a qualifying pause
    trigger -- an unknown trigger raises ``ValueError``
    instead of silently returning "not paused", so a typo'd
    trigger can never masquerade as a judged non-event, and
    operator validation is never skipped.
    """
    _check_operators(attesting_operators)
    if trigger not in PAUSE_TRIGGERS:
        raise ValueError(f"unknown pause trigger: {trigger!r}")
    paused = attesting_operators >= PAUSE_ATTEST_THRESHOLD
    return {"paused": paused,
            "halts": PAUSE_HALTS if paused else (),
            "never_halts": PAUSE_NEVER_HALTS,
            "hours": PAUSE_HOURS if paused else 0,
            "extend_or_resume_threshold": PAUSE_EXTEND_THRESHOLD}


def closure_decision(trigger, attesting_operators, evidence_hash):
    """Whether an emergency closure declaration is valid.

    Terminal settlement mode (DECISIONS.md section 5) needs a
    qualifying trigger, at least 9 of 11 operators attesting,
    and the evidence hash anchored as in the section 6 pause --
    a bare assertion is a governance kill switch. Malformed
    inputs raise; an unknown trigger or a short attestation
    simply does not declare. Exits are never halted.
    """
    if isinstance(attesting_operators, bool) \
            or not isinstance(attesting_operators, int) \
            or not 0 <= attesting_operators <= 11:
        raise ValueError("attesting operators must be 0..11")
    if not isinstance(evidence_hash, str) \
            or len(evidence_hash) != 64 \
            or any(c not in "0123456789abcdef" for c in evidence_hash):
        raise ValueError("evidence hash must be 64 lowercase hex")
    declared = trigger in EMERGENCY_CLOSURE_TRIGGERS \
        and attesting_operators >= EMERGENCY_CLOSURE_THRESHOLD
    return {"declared": declared,
            "halts": EMERGENCY_CLOSURE_HALTS if declared else (),
            "never_halts": EMERGENCY_CLOSURE_NEVER_HALTS,
            "threshold": EMERGENCY_CLOSURE_THRESHOLD}


def _check_operators_and_evidence(attesting_operators, evidence_hash):
    if isinstance(attesting_operators, bool) \
            or not isinstance(attesting_operators, int) \
            or not 0 <= attesting_operators <= 11:
        raise ValueError("attesting operators must be 0..11")
    if not isinstance(evidence_hash, str) \
            or len(evidence_hash) != 64 \
            or any(c not in "0123456789abcdef" for c in evidence_hash):
        raise ValueError("evidence hash must be 64 lowercase hex")


def asset_halt_transition(record, trigger, attesting_operators,
                          evidence_hash, hour):
    """One reversible asset-halt declaration against prior state.

    ``record`` is None or the dict a previous transition returned
    (``until_hour``, ``extensions``, ``evidence_hash``). Returns
    ``(new_record, result)``; a refused declaration returns the
    record unchanged. Extensions need renewed evidence and are
    capped (see the constants above), so a 7-of-11 halt can
    never become permanent by re-declaration: escalate to the
    9-of-11 closure or let it lapse.
    """
    _check_operators_and_evidence(attesting_operators, evidence_hash)
    if isinstance(hour, bool) or not isinstance(hour, int) or hour < 0:
        raise ValueError("hour must be a non-negative integer")
    result = {"declared": False, "extension": False,
              "until_hour": None if record is None
              else record["until_hour"],
              "extensions": 0 if record is None
              else record["extensions"],
              "halts": (), "never_halts": ASSET_HALT_NEVER_HALTS,
              "threshold": ASSET_HALT_THRESHOLD, "reason": None}
    if trigger not in EMERGENCY_CLOSURE_TRIGGERS:
        result["reason"] = "unknown trigger"
        return record, result
    if attesting_operators < ASSET_HALT_THRESHOLD:
        result["reason"] = "below 7-of-11"
        return record, result
    if record is not None and hour < record["until_hour"] \
            + ASSET_HALT_COOLDOWN_HOURS:
        # Still halted, or inside the cooldown after expiry/lift:
        # this is an extension of the same episode.
        if record["extensions"] >= ASSET_HALT_MAX_EXTENSIONS:
            result["reason"] = "extension cap reached; escalate " \
                "to 9-of-11 closure or let the halt lapse"
            return record, result
        # Renewed means new to the episode, not merely unlike
        # the last hash: until 2026-12-18 only the latest hash
        # was kept, so declaring on A, extending on B and
        # extending on A again reached the full 216 hours on
        # two pieces of evidence (and a lift, which overwrote
        # the stored hash, let the original A re-halt at once)
        # -- the symmetric hole the qBTC pause closed by keeping
        # every hash. A pre-history record degrades to its one
        # stored hash.
        history = tuple(record.get(
            "evidence_hashes", (record["evidence_hash"],)))
        if evidence_hash in history:
            result["reason"] = "extension needs renewed evidence"
            return record, result
        until = max(record["until_hour"], hour) + ASSET_HALT_HOURS
        new = {"until_hour": until,
               "extensions": record["extensions"] + 1,
               "evidence_hash": evidence_hash,
               "evidence_hashes": history + (evidence_hash,),
               "trigger": trigger}
        result.update(declared=True, extension=True,
                      until_hour=until,
                      extensions=new["extensions"],
                      halts=ASSET_HALT_HALTS)
        return new, result
    new = {"until_hour": hour + ASSET_HALT_HOURS, "extensions": 0,
           "evidence_hash": evidence_hash,
           "evidence_hashes": (evidence_hash,), "trigger": trigger}
    result.update(declared=True, until_hour=new["until_hour"],
                  extensions=0, halts=ASSET_HALT_HALTS)
    return new, result


def asset_halt_lift(record, attesting_operators, evidence_hash, hour):
    """Lift a reversible asset halt early; same 7-of-11 bar.

    The record is kept with ``until_hour`` moved to the lift
    hour, so an immediate re-halt counts against the episode's
    extension cap instead of starting a fresh 216 hours.
    Returns ``(new_record, result)``.
    """
    _check_operators_and_evidence(attesting_operators, evidence_hash)
    if isinstance(hour, bool) or not isinstance(hour, int) or hour < 0:
        raise ValueError("hour must be a non-negative integer")
    result = {"lifted": False,
              "until_hour": None if record is None
              else record["until_hour"],
              "never_halts": ASSET_HALT_NEVER_HALTS,
              "threshold": ASSET_HALT_THRESHOLD, "reason": None}
    if record is None or hour >= record["until_hour"]:
        result["reason"] = "no active halt"
        return record, result
    if attesting_operators < ASSET_HALT_THRESHOLD:
        result["reason"] = "below 7-of-11"
        return record, result
    history = tuple(record.get(
        "evidence_hashes", (record["evidence_hash"],)))
    if evidence_hash not in history:
        history = history + (evidence_hash,)
    new = dict(record, until_hour=hour, evidence_hash=evidence_hash,
               evidence_hashes=history)
    result.update(lifted=True, until_hour=hour)
    return new, result


def oracle_staleness_decision(last_print_hour, hour):
    """Whether a symbol's oracle is provably 90 days stale.

    ``last_print_hour`` is the logical hour of the last verified
    oracle print recorded for the symbol, or None if none was
    ever recorded -- then staleness is unprovable and nothing
    declares. Permissionless by design (the operators may be
    the dead part); the engines scope it to the symbol, keep
    exits open, and lift it on a fresh verified print.
    """
    if isinstance(hour, bool) or not isinstance(hour, int) \
            or hour < 0:
        raise ValueError("hour must be a non-negative integer")
    if last_print_hour is not None and (
            isinstance(last_print_hour, bool)
            or not isinstance(last_print_hour, int)
            or last_print_hour < 0):
        raise ValueError("last print hour must be None or a "
                         "non-negative integer")
    stale_since = None if last_print_hour is None \
        else last_print_hour + ORACLE_STALENESS_HOURS
    declared = stale_since is not None and hour >= stale_since
    return {"declared": declared,
            "stale_since_hour": stale_since,
            "halts": ORACLE_STALENESS_HALTS if declared else (),
            "never_halts": ORACLE_STALENESS_NEVER_HALTS,
            "reason": None if declared else
            ("no recorded oracle print" if last_print_hour is None
             else "oracle print is not 90 days stale")}


def listing_bond_sats(asset_class, btc_usd_cents):
    _check_class(asset_class)
    return _cents_to_sats(LISTING_BOND_CENTS[asset_class], btc_usd_cents)


def listing_slash_cents(asset_class, outcome):
    _check_class(asset_class)
    if outcome not in LISTING_SLASH_BPS:
        raise ValueError(f"unknown listing outcome: {outcome!r}")
    return LISTING_BOND_CENTS[asset_class] * LISTING_SLASH_BPS[outcome] // BPS


def challenge_bond_cents(asset_class):
    _check_class(asset_class)
    return LISTING_BOND_CENTS[asset_class] * CHALLENGE_BOND_BPS // BPS


def listing_adjudication_decision(fraud_votes, spam_votes,
                                  recused_operators, evidence_hash,
                                  days_since_challenge_close):
    """Derive a listing verdict from operator votes (section 7).

    Pure judge: counts in, verdict out. A fraud verdict needs
    9-of-11, a spam verdict 7-of-11, both with an anchored
    evidence hash -- a bare assertion confiscates nothing.
    Recused (conflicted) operators shrink the voting pool but
    never the thresholds. Below both bars the verdict is
    ``pending`` until 14 days after the challenge close, then
    ``no_slash`` by default: operator silence or deadlock can
    delay a listing by at most that window, never slash a bond
    or trap it forever. Fraud outranks spam when both bars are
    met (9 fraud votes already imply the graver finding).
    """
    for name, value in (("fraud_votes", fraud_votes),
                        ("spam_votes", spam_votes),
                        ("recused_operators", recused_operators)):
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 0 <= value <= LISTING_ADJUDICATORS:
            raise ValueError(f"{name} must be 0..11")
    if fraud_votes + spam_votes + recused_operators \
            > LISTING_ADJUDICATORS:
        raise ValueError("votes plus recusals exceed the 11 operators")
    if isinstance(days_since_challenge_close, bool) \
            or not isinstance(days_since_challenge_close, int) \
            or days_since_challenge_close < 0:
        raise ValueError("days since challenge close must be >= 0")
    if fraud_votes or spam_votes:
        if not isinstance(evidence_hash, str) \
                or len(evidence_hash) != 64 \
                or any(c not in "0123456789abcdef"
                       for c in evidence_hash):
            raise ValueError("evidence hash must be 64 lowercase hex")
    if fraud_votes >= LISTING_FRAUD_THRESHOLD:
        verdict = "fraud"
    elif spam_votes >= LISTING_SPAM_THRESHOLD:
        verdict = "spam_or_incomplete"
    elif days_since_challenge_close >= LISTING_ADJUDICATION_DAYS:
        verdict = "no_slash"
    else:
        verdict = "pending"
    return {"verdict": verdict,
            "fraud_threshold": LISTING_FRAUD_THRESHOLD,
            "spam_threshold": LISTING_SPAM_THRESHOLD,
            "adjudication_days": LISTING_ADJUDICATION_DAYS}


def perp_fee_cents(notional_cents):
    """Opening/voluntary-closing perp fee: 0.05% of notional.

    Rounded up to whole cents so the sub-fund is never short a
    fraction; US$ 10,000 notional pays exactly US$ 5.00.
    """
    _check_nonneg_cents("notional_cents", notional_cents)
    return -(-notional_cents * PERP_FEE_BPS // BPS)


def perp_turnovers_to_refill(deficit_cents, matched_open_notional_cents):
    """Full turnovers of matched open interest to refill a deficit.

    One turnover is both sides opening and voluntarily closing:
    four fees on the matched notional, all credited to the perp
    sub-fund, i.e. 0.20% of matched open notional per turnover.
    Refilling a fully drawn 5% target therefore takes 25 turnovers
    at constant open interest -- a formula, not a time promise:
    turnover frequency is market behaviour, not a protocol term.
    Returns 0 when there is no deficit.
    """
    _check_nonneg_cents("deficit_cents", deficit_cents)
    _check_nonneg_cents("matched_open_notional_cents",
                        matched_open_notional_cents)
    if deficit_cents == 0:
        return 0
    per_turnover = 4 * perp_fee_cents(matched_open_notional_cents)
    if per_turnover == 0:
        raise ValueError("matched open notional too small to refill")
    return -(-deficit_cents // per_turnover)
