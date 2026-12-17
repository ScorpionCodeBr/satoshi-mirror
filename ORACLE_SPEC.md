# Satoshi Mirror Exchange — Oracle Specification (v0.1)

Design only. No oracle is deployed, no mainnet, no audit yet.

## 1. The oracle set

- **11 independent operators**, different organizations,
  infrastructure, and jurisdictions. Operator identities, public keys
  and data feeds are public.
- **7-of-11 threshold** (FROST-style threshold Schnorr) for any price
  to be accepted. Satoshi Dollar and Satoshi Forex DEX use 5-of-7;
  Mirror raises both numbers because the asset surface is far larger
  and a single corrupted feed can drain a whole asset class.
  Implementation status (2026-12-15): the threshold signing
  protocol is emulated in `prototype/frost_oracle.py` -- Shamir
  sharing with Feldman VSS commitments, two-round FROST signing
  with binding factors and identifiable aborts, aggregating to a
  plain BIP 340 signature that the existing attestation verifier
  accepts pinned to the group x-only key. Emulation limits,
  stated in the module: no transport, throwaway keys only. Key generation no longer needs
  a trusted dealer: `prototype/chilldkg.py` (2026-12-15) emulates
  the ChillDKG shape -- every participant deals its own polynomial
  with Feldman commitments and a Schnorr proof of possession,
  bad/missing dealers are disqualified by name, fewer than 7
  qualified dealers aborts, and the summed shares sign through
  the same FROST session. Still emulation: simulated share
  delivery (no encryption/transport/complaint deadlines), no
  wire-compatibility claim (ChillDKG/BIP-445 are drafts).
  Liveness no longer stalls on one disruptive operator:
  `prototype/roast.py` (2026-12-15) emulates the ROAST
  coordinator -- each attempt is a fresh FROST session (nonces
  never reused), silent/bad-share/aborting signers are excluded
  by name and replaced, the request succeeds whenever at least
  7 honest responsive signers exist and fails closed otherwise,
  an honest signer's policy refusal aborts the whole request
  (the coordinator cannot shop for a subset approving a
  substituted attestation), and every attempt is recorded in a
  hash-chained transcript. Still emulation: synchronous
  in-process calls (silence is a returned None, not a network
  timeout), no parallel sessions, no authenticated transport,
  exclusion is per-request. Operator rotation no longer needs
  a new pinned key: `prototype/reshare.py` (2026-12-15)
  emulates resharing -- a quorum of old operators deals its
  Lagrange-weighted contributions to a new t'-of-n' set, each
  dealer's constant-term commitment publicly pinned to
  lambda_i * Y_i from the old commitments, a faulty or silent
  dealer named, excluded and replaced by re-dealing with a
  fresh quorum, the group key preserved exactly (resharing to
  the same parameters is the proactive-refresh special case).
  Still emulation: simulated subshare delivery, abstract
  operator indices, old-share erasure is an operational duty.
  Share delivery now has its authenticated channel:
  `prototype/auth_transport.py` (2026-12-15) emulates the
  transport resharing and DKG delivery presuppose -- a roster
  pins one Schnorr identity key per participant, peers run a
  mutual handshake (ephemeral ECDH plus both identity
  signatures binding roster hash, context, ids, roles and
  ephemerals), per-direction encrypt-then-MAC keys come from
  HKDF, frames carry no sender field (identity is derived
  from the handshake, never asserted), and strict sequencing
  makes replay, reordering, tampering, truncation and
  cross-session injection fail closed without advancing
  receiver state; there is no unauthenticated fallback. The
  ChillDKG adapter delivers private shares only over these
  channels and the result signs through the same FROST
  session. Still emulation: in-process only, not Noise/TLS
  or sockets, no wire claim, the roster is only as
  trustworthy as whoever built it, per-handshake forward
  secrecy only, a dropped frame stalls the channel until
  re-handshake (fail-closed on purpose). Resharing subshares
  now cross that channel: `prototype/auth_reshare.py`
  (2026-12-16) delivers every subshare over a roster-pinned
  authenticated channel (operator ids distinct from share
  indices; a continuing operator's self-subshare crosses no
  channel), each payload bound to the session and to a hash of
  the public transcript including the dealing quorum, dealer
  faults named/excluded/re-dealt as in reshare.py and transport
  faults aborting the ceremony with no output. The common
  view those transcripts need now exists in emulation:
  `prototype/bulletin_board.py` (2026-12-16) is an append-only
  hash-chained board of roster-signed, write-once-slot entries;
  equivocation is refused with both signed entries as
  roster-verifiable evidence, snapshots re-verify from the
  roster alone, and gossiped snapshots must be
  prefix-compatible or the fork sequence is named. Resharing
  posts each valid dealer's transcript to the board before
  delivery and recipients check subshares against the
  board-derived hash. The DKG ceremony does the same:
  `prototype/dkg_board.py` (2026-12-16) posts every dealer's
  public transcript (commitments + proof of possession)
  write-once before any share is delivered, recipients check
  shares against the board-derived hash, and bad-PoP or
  bad-share dealers are disqualified by name with their
  faulty transcript auditable on the board. Commit-then-reveal
  rounds (`run_commit_reveal_dkg`, 2026-12-16) close the
  rushing window: every dealer posts a salted, roster-bound
  hash commitment to its transcript first, reveals open only
  once all dealers have committed, and a reveal that does not
  open its commitment is refused before posting -- no dealer
  can adapt its polynomial to another's commitments. Still
  emulation: in-process channels and board, no consensus or
  deadlines (the phase barrier is logical, so a non-revealer
  stalls fail-closed and abort bias is not prevented; a real
  ceremony needs deadlines plus identifiable-abort/penalty or
  a robust DKG), and a board can withhold or fork (fork
  detectable only via compared snapshots).
  The operator set
  itself -- identities, bonds, removal votes, rotation
  schedule -- is not built.
- **Rotation:** operators are reviewed annually; an operator that
  misses more than 5% of rounds in a quarter, or that signs a price
  more than 1% from the median twice in a quarter, is removed.
- **Key exchange:** ML-KEM-1024 (NIST FIPS 203) between operators.
  Oracle signatures on price reports are hybrid: Schnorr + ML-DSA-65
  (see QUANTUM_WRAP_SPEC.md).

## 2. Price sources

- **At least 2 independent price sources per asset.** "Independent"
  means genuinely independent: not two front-ends for the same feed.
  The oracle-diversity review at listing checks this, and re-checks
  it annually.
- **A source more than 1% from the median is discarded** for that
  round. If fewer than 2 sources remain, the round is skipped and the
  last good TWAP is used, with the circuit breaker (§5) watching.
- **US equities (Phase 1: mSPY, mAAPL):** the Nasdaq official
  close corroborated against Yahoo Finance's unadjusted close
  for the identical session (implemented 12 Dec 2026; live
  agreement to the cent on the 11 Dec closes). The Nasdaq
  print is attested as-is -- an official close has one
  definition, and a vendor mean would be a price neither
  published -- with the spread in `confidence_bps`; >1%
  disagreement or a missing session skips the round. Honest
  limit: both vendors report the same primary-exchange
  auction / consolidated tape, so this is independence of
  vendor path, not yet of price formation; the listing
  diversity review must still find a genuinely independent
  second source before Phase 2.
  The consumer enforces this provenance too (implemented
  12 Dec 2026): mint and liquidation refuse any attestation
  whose (kind, source) is not exactly the Phase 1 two-source
  path above (`official_close`/`nasdaq-yahoo` for equities,
  `twap`/`kraken-coinbase` for BTC/USD), so a single-vendor
  print claiming a tight `confidence_bps`, or an equity TWAP
  no Phase 1 feed produces, cannot price supply or a seizure.
  A compromised signer can still lie in the slug; the check
  makes the provenance claim explicit, recorded, and auditable
  (`status` flags pre-guard records as `wrong_source_vaults`).
- **BTC/USD** (the collateral leg of every price): median of Binance,
  Coinbase, Kraken, Bitstamp spot. Strongest diversity requirement —
  a corrupted BTC/USD feed corrupts every asset at once. Phase 1
  implements two of the four venues (Kraken VWAP TWAP + Coinbase
  close TWAP over the same window, mean attested, spread published
  as `confidence_bps`); with two sources there is no median to
  discard an outlier against, so disagreement over 1% skips the
  round entirely rather than attesting either venue.

## 3. TWAPs

| Use | TWAP | Why |
|---|---|---|
| Mint / redeem / liquidation, liquid assets | 1 minute | Fast enough to track, slow enough to resist a single print |
| Mint / redeem / liquidation, illiquid assets and B3 after-hours | 5 minutes | The underlying market is closed or thin; the last print is stale |
| AMM re-centring | 5 minutes | A pool cannot be dragged by a single print |
| Settlement / corporate actions | Settlement fix (§4), not a TWAP | A fix is unambiguous and auditable |

## 4. Settlement fixes, per asset class

| Asset class | Settlement fix |
|---|---|
| Brazilian stocks / FIIs / ETFs (B3) | B3 closing auction (call de fechamento) |
| US stocks / ETFs (NYSE, Nasdaq) | Official closing price (NYSE/Nasdaq close) |
| Gold | LBMA PM fix |
| CRI / CRA basket (Phase 2) | ANBIMA / B3 reference data for the underlying receivables |
| Indices | Official index close from the index provider |
| Bonds | End-of-day evaluated pricing from two independent vendors |

Rule (borrowed from Satoshi Forex DEX): **the fix fixes the amount
owed; a live quote moves the money.** A settlement written against a
fix is unambiguous; execution between fixes uses the live TWAP.

Freshness is kind-aware (implemented in the Phase 1 prototype,
2026-12-11; a flat max age cannot serve both kinds): a TWAP
attestation is usable for its window plus 5 minutes of delivery
grace (1-minute TWAP: 6 minutes from window end), while an
official close is usable for 96 hours — a Friday close is ~65.5h
old at Monday's open and 96h old at Tuesday's close after a Monday
holiday, and the signer's expiry is the same 96h so policy and
expiry agree. A holiday stretch longer than 96h fails both:
minting waits for a live quote. BTC/USD has no official close
(24/7 market), so the collateral leg is TWAP-only and an
official-close BTC/USD attestation is refused outright. The TWAP
window itself is capped at the §3 maximum, 300 seconds, in both
the signer and the verifier (2026-12-12): because the usable age
is window plus grace, an uncapped window would stretch the
freshness budget with it — a 30-day "TWAP" would make a month-old
average usable for a month. The kind-aware budget is also the
widest a caller may ask for (2026-12-12): an explicit max-age
policy may tighten it, never widen it, in both the Python ledger
and the Rust signer/verifier — before that, a caller passing the
equity leg's 96h budget verified a days-old BTC TWAP as fresh,
because a long signer-chosen expiry does not bound age.
Acceptance is also monotonic per asset (implemented 2026-12-12):
freshness is a window, not an ordering, so mint and liquidation
refuse any print older than one the ledger already accepted for
that asset. Without this, a vault minted on the current close
could be liquidated on an older, higher close still inside its
96h window (or shielded by an older, lower one) -- a favourable
signed print selected from the past. Equal timestamps stay legal
(one close can mint several vaults; a liquidation may mark to
the mint close), and `status` flags pre-guard records as
`replayed_attestation_vaults`. The guard is per-ledger: it cannot
know about a newer print no transition has presented yet, which
is why the Phase 2 format needs a round/sequence identifier the
consumer can compare against the published round, not only
against its own history. Phase 1
compromise, stated plainly: with no TWAP feed yet, the close is
also the execution price; Phase 2 execution uses the TWAP above
and the fix returns to settlement only.

## 5. Circuit breaker

Minting and trading for an asset halt automatically if any of these
holds:

- Its price moves **more than 10% in 5 minutes** without
  corroboration from a second independent source.
- Oracle disagreement exceeds **1%** (spread between the highest and
  lowest accepted oracle reports).
- A settlement fix is missing or delayed beyond its publication window.

Implemented in the Phase 1 prototype (2026-12-12): the 1%
disagreement halt is enforced at the consumer, not only by the
producer emitting nothing -- mint and liquidation refuse any
attestation (either leg) whose published `confidence_bps` is
unknown (0) or over 100 bps, and the cap may be tightened by
policy but never widened past 1%. Publishing dispersion the
consumer ignores would trust the price precisely when the
oracle flags it untrustworthy.

All three triggers are wired in the emulated spot and perp
books and both AMM pools (2026-12-17): the >10% uncorroborated move (asset and
BTC/USD legs), disagreement over 1% on either leg, and a
settlement fix still unpublished beyond its declared
publication window (exactly at the window's end passes, one
minute beyond halts; the window is per fix, declared at
listing, and due time/window are caller inputs reported
together or not at all). Corroboration overrides only the
first trigger. Exits never halt.

**Redemption never halts for a circuit breaker alone:** a holder can
always exit at the last good TWAP, minus the redeem fee. Halting mint
while keeping redeem open protects holders without trapping them.

A halt is lifted automatically when two consecutive clean rounds pass
(disagreement back under 1%, second source corroborating), or by a
7-of-11 oracle vote if the halt lasts more than 1 hour.

Wired in the emulated spot and perp books (2026-12-17): a
tripped trigger latches a per-symbol halt -- any of the three
triggers, the uncorroborated >10% move included, because "a
halt" above follows the full trigger list and a later
corroborated print is exactly what clean rounds exist to
prove -- so later mints/opens for that symbol are refused
however clean they look until the halt lifts. A clean round
is reported to the book (`report_oracle_round`): spread
strictly under 100 bps (exactly 100 does not trip, but is not
"back under 1%" and does not count as clean) with a second
source corroborating; any non-clean round, or a fresh
tripping attempt, resets the count, and mint/open attempts
never count as rounds. The vote (`lift_breaker_halt`) needs
7-of-11 and strictly more than 60 minutes since the trip
(exactly 60 is not enough); a halt latched without a clock
input cannot prove its age and fails closed for the vote,
while clean rounds still lift it. A BTC/USD-leg trip -- uncorroborated
move over 10% or disagreement over 1% on the BTC leg --
latches the system-wide BTC halt of section 7 instead of
the attempted symbol: minting/opening stops for every
symbol in the book, because the collateral/margin leg is
common to all, until two consecutive clean BTC oracle
rounds or a 7-of-11 vote after more than 1 hour. Symbol
rounds never lift the BTC halt and BTC rounds never lift
a symbol halt; an attempt tripping both scopes latches
both, and each lifts independently. Exits never halt.
Rounds, votes and the clock are caller inputs in the
emulation. Symbol halts latch per book, but the system-wide
BTC halt is one shared state (`decisions.SystemicBtcHalt`,
wired 2026-12-17): when the same instance is wired into the
spot and perp books, a BTC trip in either halts
minting/opening in both, and rounds or a vote reported to
either lift it for both -- the collateral leg is common to
the system, not to one book. Unwired books keep a private
halt (standalone emulation). The AMM pools take the same
BTC/USD leg inputs on `update_oracle` (wired 2026-12-17):
one shared state wired into pools and books halts trading,
deposits, minting and opening together, exits never halt,
and the tier router / emulated testnet deployment report
each BTC round once per shared state, never once per pool.
The Phase 2 driver feeds the BTC leg on every pool oracle
update (wired 2026-12-17): the print that reprices its
modelled positions, corroborated for scheduled crashes,
gap injections and shared-path moves, plus scheduled
uncorroborated +/-12% BTC bad prints that latch the
systemic halt venue-wide for one bucket (skipped flow
counted) and lift the next hour on the corroborated true
print plus two clean BTC rounds. A BTC leg that did not
itself trip advances a pool's BTC reference even when the
asset leg trips and the asset price is refused -- oracle
ingestion does not halt with trading, and a stale
pre-crash reference would otherwise trip the systemic
halt on the next true print; a tripping BTC leg is never
accepted as reference.

The same halt-lifting rule binds both AMM pools
(`prototype/amm.py`, `prototype/amm_ranges.py`, wired
2026-12-17), and all three triggers reach them: an oracle
update reporting disagreement over 1% (exactly 100 bps
passes) or a settlement fix still unpublished beyond its
declared window (exactly at the window's end passes; the
two fix inputs together or not at all) latches the pool's
halt exactly as an uncorroborated >10% oracle move does
(trading and deposits stop; LP withdrawal never does),
keeping the last good oracle -- the tripping print is not
taken, and corroboration overrides neither trigger.
Spread and fix inputs are caller inputs (`None` =
unreported); malformed or half-reported inputs refuse
without latching or mutating state, even beside a
tripping price move. A later accepted update
-- corroborated, or within 10% -- moves the oracle price
(and recentres the auto-centred pool) but never lifts the
halt and never counts as a clean round: the breaker halts
trading, not oracle ingestion, and a print cannot lift its
own halt. Trading reopens only through the two lift paths
above (`report_oracle_round` / `lift_breaker_halt` on the
pool; the tier router broadcasts the trigger, round and
vote inputs to every tier, the emulated testnet deployment
passes them per symbol, so one asset's disagreement or
missing fix halts that pool alone). A fresh tripping
update while halted -- any trigger -- resets the
clean-round count but keeps the original trigger and
start minute, so re-trips cannot postpone the vote.

## 6. Corporate-action oracle

Corporate actions (splits, ex-dates, FII distributions, CRI
amortisation) are reported by the same oracle set, from the public
corporate-action source declared at listing (see ASSET_REGISTRY.md).
A corporate-action report needs the same 7-of-11 threshold. A split
that is not corroborated by the declared source is not applied.
Ex-dates and distribution amounts are reported for transparency —
so the price drop on an ex-date is read as a distribution, not as a
crash — but they are not paid: the mirror is price-only
(WHITEPAPER.md §5.4). Nothing is credited in qBTC on a payment
date. Live example: on 8 December 2026 PETR4 went ex-dividend
(R$ 1.2104 a share, 2.87% of the prior close) and closed −3.77%,
with Brent crude up that day — most of the "crash" was the
distribution leaving the price (ASSET_REGISTRY.md §6.3).

Monthly payers are the sharpest case of this rule. An FII
distributes every month — twelve ex-dates a year, each worth
~1% of the price — so the oracle must carry a distribution-
adjusted price series for the volatility print as well as for
the settlement read: the raw 90-day vol print for mMXRF11
(21.38%) overstates risk by 1.59 points against the adjusted
print (19.79%), the largest adjustment gap in the registry
(ASSET_REGISTRY.md §6.7). The worst day in the mMXRF11 window
(−4.62% on 3 November 2026) is itself an ex-date: the oracle
must separate the mechanical ~1.07% (the R$ 0.095 distribution)
from the real ~−3.55% move on the same day, not read the whole
day as either a crash or a distribution. Fund-share NAVs are a
second leg, not a settlement source: the NAV is a manager
computation from illiquid valuations, published monthly, so it
checks the price with a lag and cannot settle a round. Share
issuances (mMXRF11's 12th, +23% of the share count in July
2026) are corporate actions the oracle tracks — they change the
share count and the NAV per share, never the price per share.

## 7. Failure modes

- **One operator compromised:** 7-of-11 tolerates 4 malicious or
  failed operators. A single bad price is discarded by the 1%
  outlier rule.
- **One price source dies:** the second source carries the round;
  the asset enters a delisting review if a second source is not
  restored within 30 days.
- **All sources for an asset die:** minting halts, redemption
  continues at the last good TWAP, delisting review opens.
- **BTC/USD feed corrupted:** the whole system halts minting (the
  collateral leg is common to every asset). This is the core residual
  risk, stated in WHITEPAPER.md §12 — which is why BTC/USD gets the
  strongest diversity requirement.
  Wired in the emulated spot and perp books and both AMM
  pool shapes (2026-12-17): a BTC-leg breaker trip latches
  the system-wide halt above, and one shared halt state
  wired into books and pools halts minting, opening,
  trading and deposits together; exits never halt.
