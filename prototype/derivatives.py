#!/usr/bin/env python3
"""Emulated Phase 4-5 forwards and options, fully collateralised.

WHITEPAPER.md section 8: DLC-based forwards (7 / 30 / 90 days,
ROADMAP Phase 4) for hedging a known future exposure, and
cash-settled options on the most liquid mASSETs (Phase 5). Both
are fully collateralised at inception -- no margin calls, no
liquidation, no default cascade, and therefore no insurance-fund
draw is even possible in this book. This module is the emulation
that makes that claim measurable before those phases, not a
launch: the launch gates (spot history first) are unchanged.

Why a settlement cap is a contract term, not a policy knob. A
cash-settled forward long can lose at most units x forward price
(the asset cannot settle below zero), but the short's loss is
unbounded as the price rises -- no finite collateral fully
collateralises an uncapped short, and the same holds for a call
writer. A DLC solves this the same way: its contract execution
transactions define a payout curve over a bounded outcome range.
So every forward and every call here carries an explicit
``cap_cents`` agreed by both parties at inception; settlement
uses min(oracle fix, cap). The cap is priced into what the
parties agree (forward price / premium) -- it is their term,
not an owner decision this module invents. A put needs no cap:
the writer's worst case is the asset settling at zero, so
units x strike fully collateralises it.

Collateral and payout, in qBTC. Both sides post qBTC converted
at the BTC price at inception, forming a fixed pot. At expiry
the USD payout split is computed exactly, and the pot is divided
in the same fractions. That is the DLC semantics -- the payout
curve is over the locked coins -- and it is what makes "fully
collateralised" true for every BTC path: a BTC crash between
inception and expiry shrinks the USD value of both shares
together, but neither party can be owed more coins than the pot
holds, so there is never a shortfall to socialise. The honest
converse: the USD value a party receives floats with BTC over
the contract's life. A party who needs a fixed USD amount is
bearing that BTC exposure knowingly, exactly as in any
BTC-collateralised contract; buffering it would mean
over-collateralisation plus liquidation, i.e. margin calls,
which section 8 rules out for these instruments.

Mechanics modelled:

- Forward: long posts units x forward price, short posts
  units x (cap - forward price). Tenor must be 7, 30 or 90 days
  (ROADMAP Phase 4). At/after expiry, settle at the oracle fix
  (capped): long receives its collateral plus
  units x (settlement - forward price), short the rest of the
  pot. Worst cases are exact: fix 0 wipes the long's collateral
  to the short; fix at/above cap wipes the short's to the long.
- Option (European, cash-settled): buyer pays an agreed premium
  to the writer at inception -- the premium is the parties'
  price, no pricing model is invented here (a model would need
  a volatility input nobody has decided to source). Put writer
  posts units x strike; call writer posts units x (cap -
  strike). At/after expiry the buyer is paid
  units x max(strike - fix, 0) (put) or
  units x max(min(fix, cap) - strike, 0) (call), as a fraction
  of the writer's pot; the writer keeps the remainder. The
  buyer's maximum loss is the premium, paid up front, so the
  buyer posts no collateral and can never be margin-called.
- Settlement before expiry is refused, as is settling twice:
  these are expiry instruments, not American exercise. The
  settlement *price* is bound to the expiry day (``fix_day``):
  execution may happen late, as a DLC CET can be broadcast late,
  but a later price is refused -- otherwise whoever calls
  settle holds a free lookback option, waiting years for a fix
  that wipes the other side. The emulation still cannot verify
  that a caller-supplied expiry fix is the true oracle
  attestation; that binding belongs to the section 5 oracle set.
- A symbol pins its asset class in this book, as in the spot
  engine; prices/days are strict integers (no bool, no float
  cents) and units/premiums exact int/Fraction, so no float
  rounding ever enters a pot.

All amounts are exact ``Fraction`` qBTC; prices are integer USD
cents; time is logical days, caller-supplied. Honest limits --
emulation only: no DLC construction or CET signing, no rollup
or L1 movement, caller-supplied oracle fix with no attestation
verification (the section 5 oracle set is what would produce
it), no premium pricing model, no secondary market or early
exit, no fee (none is decided for forwards/options), corporate
actions follow the section 5.4 price-only rule through the fix.
Nothing here moves real money or touches mainnet.
"""

from fractions import Fraction

try:
    from prototype import decisions as D
except ImportError:  # running inside prototype/ directly
    import decisions as D

FORWARD_TENORS_DAYS = (7, 30, 90)   # ROADMAP Phase 4


class DerivativeError(Exception):
    pass


class Contract:
    __slots__ = ("cid", "kind", "symbol", "asset_class", "units",
                 "strike_cents", "cap_cents", "expiry_day",
                 "pot_qbtc", "pot_cents", "party_a", "party_b",
                 "premium_cents", "settled")

    def __init__(self, cid, kind, symbol, asset_class, units,
                 strike_cents, cap_cents, expiry_day, pot_qbtc,
                 pot_cents, party_a, party_b, premium_cents):
        self.cid = cid
        self.kind = kind            # "forward", "call" or "put"
        self.symbol = symbol
        self.asset_class = asset_class
        self.units = units          # Fraction
        self.strike_cents = strike_cents   # forward price / strike
        self.cap_cents = cap_cents         # None for puts
        self.expiry_day = expiry_day
        self.pot_qbtc = pot_qbtc
        self.pot_cents = pot_cents  # pot valued at inception prices
        self.party_a = party_a      # forward long / option buyer
        self.party_b = party_b      # forward short / option writer
        self.premium_cents = premium_cents
        self.settled = False


class DerivativeEngine:
    """One emulated forward/option book. No insurance: by
    construction there is no shortfall for a fund to cover."""

    def __init__(self):
        self.contracts = {}
        self._next_cid = 1
        self.events = []
        self._in = Fraction(0)
        self._out = Fraction(0)
        self._symbol_class = {}

    # -- helpers --------------------------------------------------
    @staticmethod
    def _check_positive(name, value):
        if value <= 0:
            raise DerivativeError(f"{name} must be positive")

    @staticmethod
    def _check_int(name, value, minimum=0):
        if isinstance(value, bool) or not isinstance(value, int) \
                or value < minimum:
            raise DerivativeError(
                f"{name} must be an integer >= {minimum}, "
                f"not {value!r}")

    @staticmethod
    def _check_exact(name, value, allow_zero=False):
        if isinstance(value, bool) or \
                not isinstance(value, (int, Fraction)):
            raise DerivativeError(
                f"{name} must be exact int/Fraction, not {value!r}")
        if value < 0 or (value == 0 and not allow_zero):
            raise DerivativeError(f"{name} must be positive")

    def _check_pin(self, symbol, asset_class, party_a, party_b):
        # A symbol or party name carrying surrounding whitespace
        # is a second identity for the same name: "mSPY " pinned
        # to a different class than "mSPY" would bypass the pin
        # below, and "alice " would let one party pose as the
        # counterparty of "alice". Names are therefore required
        # to be non-blank strings with no surrounding whitespace,
        # exactly as written.
        if not isinstance(symbol, str) or not symbol.strip() \
                or symbol != symbol.strip():
            raise DerivativeError(
                "symbol must be a non-blank string with no "
                "surrounding whitespace")
        for party in (party_a, party_b):
            if not isinstance(party, str) or not party.strip() \
                    or party != party.strip():
                raise DerivativeError(
                    "parties must be non-blank strings with no "
                    "surrounding whitespace")
        if party_a == party_b:
            raise DerivativeError(
                "a contract needs two distinct parties")
        pinned = self._symbol_class.get(symbol)
        if pinned is not None and pinned != asset_class:
            raise DerivativeError(
                f"{symbol} is pinned to class {pinned} in this "
                f"book; it cannot also trade as class {asset_class}")

    def _open(self, cid):
        # Strict int id: True and 1.0 hash and compare equal to 1,
        # so a dict lookup alone would let them settle contract 1,
        # and an unhashable id crashed with a raw TypeError.
        if isinstance(cid, bool) or not isinstance(cid, int) \
                or cid < 1:
            raise DerivativeError(
                f"contract id must be a positive integer, "
                f"not {cid!r}")
        con = self.contracts.get(cid)
        if con is None or con.settled:
            raise DerivativeError(f"no open contract {cid}")
        return con

    def _register(self, kind, symbol, asset_class, units,
                  strike_cents, cap_cents, expiry_day, pot_cents,
                  btc_usd_cents, party_a, party_b, premium_cents):
        self._symbol_class.setdefault(symbol, asset_class)
        pot_qbtc = Fraction(pot_cents) / btc_usd_cents
        self._in += pot_qbtc
        cid = self._next_cid
        self._next_cid += 1
        self.contracts[cid] = Contract(
            cid, kind, symbol, asset_class, units, strike_cents,
            cap_cents, expiry_day, pot_qbtc, Fraction(pot_cents),
            party_a, party_b, Fraction(premium_cents))
        self.events.append(
            {"kind": f"open_{kind}", "cid": cid, "symbol": symbol,
             "class": asset_class, "units": units,
             "strike_cents": strike_cents, "cap_cents": cap_cents,
             "expiry_day": expiry_day, "pot_cents": Fraction(pot_cents),
             "premium_cents": Fraction(premium_cents)})
        return cid

    # -- forwards ---------------------------------------------------
    def open_forward(self, long_owner, short_owner, symbol,
                     asset_class, units, forward_price_cents,
                     cap_cents, tenor_days, btc_usd_cents, day=0):
        """Open a fully collateralised cash-settled forward.

        Long posts units x forward price (its worst case, fix 0);
        short posts units x (cap - forward price) (its worst
        case, fix at/above cap). Returns the contract id.
        """
        D._check_class(asset_class)
        self._check_pin(symbol, asset_class, long_owner, short_owner)
        self._check_exact("units", units)
        self._check_int("forward price", forward_price_cents, 1)
        self._check_int("cap", cap_cents, 1)
        self._check_int("BTC price", btc_usd_cents, 1)
        self._check_int("day", day)
        self._check_int("tenor", tenor_days, 1)
        if cap_cents <= forward_price_cents:
            raise DerivativeError(
                "cap must exceed the forward price, or the short "
                "posts nothing and the contract is one-sided")
        if tenor_days not in FORWARD_TENORS_DAYS:
            raise DerivativeError(
                f"forward tenor must be one of {FORWARD_TENORS_DAYS} "
                "days (ROADMAP Phase 4)")
        units = Fraction(units)
        long_cents = units * forward_price_cents
        short_cents = units * (cap_cents - forward_price_cents)
        return self._register(
            "forward", symbol, asset_class, units,
            forward_price_cents, cap_cents, day + tenor_days,
            long_cents + short_cents, btc_usd_cents,
            long_owner, short_owner, 0)

    def forward_collateral_cents(self, cid):
        """(long, short) collateral in inception cents."""
        con = self._open(cid)
        if con.kind != "forward":
            raise DerivativeError("not a forward")
        long_cents = con.units * con.strike_cents
        return long_cents, con.pot_cents - long_cents

    # -- options ----------------------------------------------------
    def open_option(self, buyer, writer, symbol, asset_class, kind,
                    units, strike_cents, premium_cents,
                    btc_usd_cents, expiry_days, cap_cents=None,
                    day=0):
        """Open a fully collateralised European cash-settled option.

        Buyer pays ``premium_cents`` to the writer at inception
        (booked in and straight out to the writer). Put writer
        posts units x strike; call writer posts
        units x (cap - strike) and a cap above the strike is
        required -- without it no finite collateral covers a
        call. Returns the contract id.
        """
        D._check_class(asset_class)
        if kind not in ("call", "put"):
            raise DerivativeError(f"unknown option kind: {kind!r}")
        self._check_pin(symbol, asset_class, buyer, writer)
        self._check_exact("units", units)
        self._check_int("strike", strike_cents, 1)
        self._check_int("BTC price", btc_usd_cents, 1)
        self._check_int("day", day)
        self._check_exact("premium", premium_cents, allow_zero=True)
        if cap_cents is not None:
            self._check_int("cap", cap_cents, 1)
        self._check_int("expiry", expiry_days, 1)
        units = Fraction(units)
        if kind == "put":
            if cap_cents is not None:
                raise DerivativeError(
                    "a put needs no cap: zero is its floor")
            pot_cents = units * strike_cents
        else:
            if cap_cents is None or cap_cents <= strike_cents:
                raise DerivativeError(
                    "a call needs a cap above the strike, or no "
                    "finite collateral fully collateralises it")
            pot_cents = units * (cap_cents - strike_cents)
        # Premium: in from the buyer, out to the writer, at once.
        premium_qbtc = Fraction(premium_cents) / btc_usd_cents
        self._in += premium_qbtc
        self._out += premium_qbtc
        return self._register(
            kind, symbol, asset_class, units, strike_cents,
            cap_cents, day + expiry_days, pot_cents, btc_usd_cents,
            buyer, writer, premium_cents)

    # -- settlement -------------------------------------------------
    def settle(self, cid, fix_cents, day, fix_day=None):
        """Settle at/after expiry at the oracle fix (integer cents,
        zero allowed: a worthless asset is a real outcome).

        The pot is split in the exact USD payout fractions, so
        the two shares always sum to the pot whatever BTC did
        since inception. Returns a result dict with each party's
        qBTC share and the USD payout the split encodes.
        """
        con = self._open(cid)
        self._check_int("fix", fix_cents)
        self._check_int("day", day)
        if fix_day is None:
            fix_day = con.expiry_day
        self._check_int("fix day", fix_day)
        if fix_day != con.expiry_day:
            raise DerivativeError(
                f"the settlement fix is the expiry-day "
                f"({con.expiry_day}) oracle fix, not day "
                f"{fix_day}'s: a later price would be a free "
                "lookback option for whoever calls settle")
        if day < con.expiry_day:
            raise DerivativeError(
                f"contract {cid} expires on day {con.expiry_day}; "
                "no early exercise/settlement")
        if con.kind == "forward":
            settlement = min(fix_cents, con.cap_cents)
            a_cents = con.units * settlement
            # a_cents is the long's share of the pot: its
            # collateral units x forward price plus PnL
            # units x (settlement - forward price).
        elif con.kind == "put":
            a_cents = con.units * max(con.strike_cents - fix_cents, 0)
        else:  # call
            settlement = min(fix_cents, con.cap_cents)
            a_cents = con.units * max(settlement - con.strike_cents, 0)
        if not (0 <= a_cents <= con.pot_cents):
            raise DerivativeError("payout outside the pot: bug")
        a_qbtc = con.pot_qbtc * a_cents / con.pot_cents
        b_qbtc = con.pot_qbtc - a_qbtc
        con.settled = True
        self._out += con.pot_qbtc
        result = {"kind": f"settle_{con.kind}", "cid": cid,
                  "symbol": con.symbol, "class": con.asset_class,
                  "fix_cents": fix_cents, "day": day,
                  "fix_day": fix_day,
                  "party_a": con.party_a, "party_b": con.party_b,
                  "a_payout_cents": a_cents,
                  "b_payout_cents": con.pot_cents - a_cents,
                  "a_qbtc": a_qbtc, "b_qbtc": b_qbtc}
        self.events.append(result)
        return result

    # -- accounting -------------------------------------------------
    def conservation_check(self):
        """Inflow == held pots + outflow, exactly. Raises if not."""
        held = sum((c.pot_qbtc for c in self.contracts.values()
                    if not c.settled), Fraction(0))
        if self._in != held + self._out:
            raise DerivativeError(
                f"conservation broken: in={self._in} held={held} "
                f"out={self._out}")
        return True
