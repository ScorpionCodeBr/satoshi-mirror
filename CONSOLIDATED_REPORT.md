# Satoshi Mirror — consolidated v1.0 report (2026-12-17)

## Status — closed 2026-12-17

This report consolidates the closed 20-slice v1.0 ruler in
[V1_RULER.md](V1_RULER.md). **All 20 slices are closed with
evidence (20/20)** as of 2026-12-17.

- Full-suite result: **green, chunked with durable logs** —
  `tests/test_ledger.py` 254/254 (62 classes, 4 parallel workers,
  none failed) and the other 33 modules reverified the same day,
  946/946, none failed; `python3 simulate.py` exit 0 in a clean
  copy. The 72 Rust vault tests were not re-run in the closure
  round (cargo was not on that machine's PATH); the Python suite
  was slice 19's stated criterion, and the shock-demo leg claims
  the documentation fix, not a green demo run (section 5).
- Total tests: **1,200 Python tests in 34 modules (946 + 254),
  all passing 2026-12-17**, plus 72 Rust tests in the vault crate
  (not re-run at closure; see the dated maintenance amendment in
  section 5, which re-ran them and the shock demo the same day).

## Mandatory honest label

All 20 slices closed with evidence, so the claim is exactly
this and nothing more:

> **100% of design/engine/simulations on the closed ruler in
> V1_RULER.md — NOT a product.** Adoption is zero. There is no live
> rollup, no live operator set, no deployed token, and no way to
> hold real money in it. Real peg and stability are unproven. The
> L1 backing is not quantum-protected (QUANTUM_WRAP_SPEC.md §5.1).
> The design is judged by post-v1.0 observation (section 7 below).
> Never real money, never mainnet, without a separate express
> owner decision.

## 1. What this is

A synthetic mirror of any asset whose price is public, minted
against bitcoin locked on Bitcoin L1. No underlying asset is
bought or custodied; the synthetic tracks the public price only
(no dividends, rents, coupons or interest — nobody holds the
underlying, so there is nothing to pass on) and settles in bitcoin.

Flow, in one line:

```
lock BTC in L1 vault  ->  mint qBTC 1:1  ->  mint mASSET against qBTC
burn mASSET           ->  redeem qBTC    ->  burn qBTC -> release BTC
```

Collateral targets / liquidation lines by class: A 180% / 150%,
B 210% / 170%, C 250% / 200%. Worked example (verified by
`simulate.py`, illustrative prices dated 8 December 2026,
BTC/USD US$ 47,500): US$ 10,000 mAAPL at 200% locks 0.421053 BTC;
R$ 10,000 mPETR4 at 200% locks 0.074129 BTC. A 200% position
survives a 25% bitcoin fall (exactly the 150% line), not a 50%
one (90.91% if the asset also rises 10% — the class insurance
sub-fund pays the gap, and only up to what it holds).

Settled tribunal decisions (2026-12-15/16, DECISIONS.md): no
native token; dedicated Mirror Chain rollup with hash-based
proofs; leverage caps 2x for classes A/B and 1x for C; gated
launch order mSPY -> mAAPL -> mPETR4 -> mMXRF11; insurance
sub-funds **per asset class**, separate for spot and perp books
with no cross-draw; narrow 72-hour qBTC pause; class-tiered
listing bond (US$ 500 / 1,000 / 2,500). These are decided, not
pending.

## 2. The 20 slices and their evidence

Source of truth: V1_RULER.md. Calendar/world gates (30 clean days
per asset, months of live testnet, audits, adoption, mainnet) are
post-v1.0 observation, never v1.0 traps; their emulated forms are
slices below, labelled emulation wherever they are emulation.

| # | Slice | Evidence | State at drafting |
|---|-------|----------|-------------------|
| 1 | Spec + simulation verified against the paper | `simulate.py` exit 0; `tests/test_simulate.py` | closed |
| 2 | Asset registry, classes, launch order, price-only rule | `ASSET_REGISTRY.md`, DECISIONS §4 | closed |
| 3 | L1 vaults: Taproot MuSig2, P2WSH variant, delay+clawback | `prototype/vault/`, Signet acceptances 2026-12-15 | closed |
| 4 | WP5 Signet round trips mSPY + mAAPL (lock/mint/burn/release) | blocks 335285/335286, RUNBOOK §6 (section 3 below) | closed |
| 5 | qBTC wrap token engine | `prototype/qbtc_wrap.py`, 25 tests (section 4) | closed |
| 6 | Single oracle: fetch, attestation, dispersion/freshness gates | `prototype/oracle_fetch.py`, ledger attestation | closed |
| 7 | Threshold oracle: FROST, ChillDKG, ROAST, resharing, authenticated transport, bulletin board | `prototype/frost_oracle.py` et al. | closed |
| 8 | Circuit breaker + systemic BTC halt (ORACLE_SPEC §5.3/§7) in spot, perp, AMM pools, Phase 2 driver | `prototype/decisions.py` judges, wired 2026-12-17 | closed |
| 9 | Mirror Chain spot engine: mint/redeem/inverse short/top-up/auto-liquidation | `prototype/mirror_chain.py` | closed |
| 10 | Insurance per class: seeding gate, supply caps, overflow sweep, wind-down, emergency closure, dust reserve | `prototype/mirror_chain.py`, DECISIONS §5 | closed |
| 11 | AMM pools, ranges, tier router, emulated testnet deployment + launch waves | `prototype/amm*.py` | closed |
| 12 | Perpetuals emulation: margin, funding, liquidation, caps 2x/1x | `prototype/perps.py`, DECISIONS §3 | closed |
| 13 | Derivatives emulation: forwards/options, rolling expiry | `prototype/derivatives.py` | closed |
| 14 | Listing flow: bond, 7-day challenge, oracle-diversity review, adjudication | `prototype/listing.py`, DECISIONS §7 | closed |
| 15 | Criterion runs: Phase 2 success judge, composed spot/perp/derivative run, shock scenarios | `prototype/phase2_run.py`, `criterion_run.py` | closed |
| 16 | Tribunal parameters wired as executable judges | `prototype/decisions.py`, DECISIONS.md | closed |
| 17 | Fresh adversarial pass with numbers; real flaws fixed + reverified | F1–F7, section 5 below | closed |
| 18 | Hidden rigorous clients (manual-only, rigorous technician, hurried) + fixes | grades 6/7/4, section 5 below | closed |
| 19 | Acceptance from zero by the docs + full test suite green (chunked, durable logs) | 1,200/1,200 Python tests 2026-12-17 (ledger 254/254 + 33 modules 946/946, durable chunk logs); clean-copy acceptance, section 5 | closed |
| 20 | Consolidated report with honest label; README/ROADMAP/panel consistent | this file; README/ROADMAP/V1_RULER checked | closed |

A slice reopens if an adversarial or hidden-client pass finds a
real flaw in it, and closes again only after the fix is
reverified. Percentage is closed slices / 20, always against this
denominator.

## 3. What ran for real: WP5 on Signet (test coins only)

Both round trips closed on Bitcoin Signet on 2026-12-15
(`prototype/RUNBOOK.md`, status header and §6). Coins arrived
2026-12-14 in block 335210 (37,895 sats per wallet). Each leg
minted US$ 9 at the 180% Class A target, with a pre-signed
timelocked refund recorded before broadcast.

- Both locks confirmed in **block 335285**; both releases in
  **block 335286**.
- mSPY: locked 35,673 sats, paid 34,647 sats back (release 35,637
  after the 10 bps redeem fee, minus the 990-sat on-chain fee).
- mAAPL: locked 35,408 sats, paid 34,383 sats (release 35,373,
  same fees).
- Mint/burn ran the full hybrid authorisation (Schnorr + ML-DSA-65
  verified) against live oracle attestations (official closes
  mSPY US$ 697.43 / mAAPL US$ 332.67, fresh BTC/USD TWAP at mint).
- Honest limit, kept in the runbook: bitcoin drifted between
  propose and mint, so mint-time collateral ratios were 179.11%
  (mSPY) and 177.78% (mAAPL) — below the 180% target, above the
  150% liquidation line, flagged in `status`. Both vaults closed
  RELEASED.

What this proves: the lock/mint/burn/release mechanics, hybrid
authorisation and ledger accounting work against a real (test)
chain at demo size. What it does not prove: peg stability,
liquidity, operator honesty, or anything at scale. Everything
beyond Phase 1 (threshold oracle set, AMM, perps, derivatives,
Mirror Chain) is labelled emulation in local code, not a network.

## 4. qBTC — precision about what the proof proves

`prototype/qbtc_wrap.py` (25 tests): mint 1:1 only against a
verified lock, no replay, fresh vault per lock, burn -> release,
conservation asserted, narrow 72-hour pause, 7-day forced exit,
pro-rata haircut if backing is lost.

Quantum scope, stated exactly (QUANTUM_WRAP_SPEC.md §5.1): ML-DSA-65
authorisations protect **who may authorise** mint/burn on the
rollup layer. They do **not** protect the L1 vault itself — a
Taproot vault's aggregate key is public from lock time, so a
cryptographically relevant quantum computer attacks the backing
directly. A fresh address per lock limits a break to one vault;
it hides nothing. The wrap is quantum-resistant; the L1 backing
is not. Migration waits on Bitcoin itself adopting post-quantum
addresses. This design is never sold beyond that sentence.

## 5. Quality gates: adversarial pass and hidden clients

### Adversarial pass (2026-12-17, slice 17) — real flaws, fixed

- **F1 — value creation on partial redeem.** A partial redeem
  under 100% collateral created qBTC. Fixed to pro-rata: on the
  probe vector the payout fell from US$ 289.71 to US$ 173.71, the
  amount actually backed.
- **F2 — unbacked perp profit.** A perp winner could withdraw
  profit its insolvent counterparties could not pay. Fixed:
  insolvent counterparties liquidate first; probe payout
  US$ 479.80 -> US$ 409.80, unallocated haircut zero.
- **F3 — symbol/class confusion.** A symbol now pins its asset
  class; it cannot be re-registered into a cheaper class.
- **F4 — exit prints repriced the book.** Exit prints no longer
  reprice supply, sweep or cap calculations.
- **F5 — atomicity and strict types** on multi-step state changes.
- **F6 — AMM cap and skim residue.** The deviation cap is
  protocol-level, not pool-optional; the insurance skim carries
  its residue, so slicing a swap yields the same 80q total instead
  of leaking rounding dust.
- **F7 — funding clock.** Funding charges elapsed intervals, not
  one interval per call; strict types enforced.

Regression tests for F1–F7 live in the mirror_chain/perps/amm/
decisions test modules. The lesson is recorded plainly: the
engine had critical value-creation flaws until this pass found
them, which is exactly why no 100% is declared without it — and
why an independent audit remains a post-v1.0 gate before any real
value, ever.

### Hidden rigorous clients (2026-12-17, slice 18)

Three personas, manual only: **manual-only user 6/10, rigorous
technician 7/10, hurried user 4/10.** Fixes applied and
reverified: RUNBOOK made copy-paste executable with a data-flow
test (`tests/test_runbook.py` checks commands against the real
CLIs), decided decisions marked decided, stale numbers fixed,
quickstart added. The 4/10 is the honest signal: this is still an
operator/researcher artifact, not a consumer product.

### Acceptance from zero (slice 19, documentation leg)

Run 2026-12-17 in a clean `git archive` copy, following only the
README quickstart and `prototype/RUNBOOK.md` §1:

- `python3 simulate.py` — exit 0, under a second; all rows match
  the whitepaper sections it names.
- `python3 -m unittest tests.test_runbook tests.test_simulate` —
  exit 0, 93 tests in about 7 seconds.
- `python3 prototype/wp6_shock_demo.py` — **exit 1 in a clean
  copy**: the demo refuses to record an unverified ML-DSA-65
  authorisation without the Rust `mirror-mldsa` binary, and the
  quickstart did not say to build it first. The error message
  itself gives the exact build command. Documentation defect,
  fixed the same day in README.md and prototype/README.md
  (build step added; cargo commands pinned to `prototype/`, where
  `Cargo.toml` lives). The demo was not re-run after a cargo build
  in that acceptance copy, so this leg claims the doc fix, not a
  green demo run.

Full suite: green 2026-12-17 — test_ledger 254/254 in 62 class
chunks and the other 33 modules 946/946, durable logs;
1,200/1,200 Python tests. Rust vault tests not re-run at closure.

**Maintenance amendment, 2026-12-17 (after closure, same day).**
The two legs left unclaimed above were run and are green, with
durable logs kept by the operator: `cargo test` in `prototype/`
passed **72/72 Rust vault tests** (0 failed, 0 ignored), and in a
fresh clean `git archive` copy the corrected quickstart worked
exactly as written — `(cd prototype && cargo build --bin
mirror-mldsa)` exit 0, then `python3 prototype/wp6_shock_demo.py`
exit 0, ending "WP6 demo OK: draw visible, haircut recorded,
matches simulate.py section (d)", with the shocked vault DEFAULTED
as designed. (The build used the local cargo cache, `--offline`;
a first-time user downloads the crates instead, which this run did
not test.) This amendment changes no slice count — 20/20 was
already closed on the Python criterion — and does not change the
mandatory label: not a product, adoption zero, real peg unproven.

**Maintenance amendment 2, 2026-12-17 (same day, later).** The
first-time-user leg the amendment above left untested is now run:
in a fresh clean clone with an **empty `CARGO_HOME`** (no local
cache, network on, `cargo test --locked` in `prototype/`), cargo
updated the crates.io index, downloaded the 70 crates pinned in
`Cargo.lock`, compiled from scratch and passed **72/72 Rust vault
tests** (0 failed, 0 ignored, exit 0; Rust 1.100.1). In that same
clean copy `python3 simulate.py` exited 0, `(cd prototype &&
cargo build --locked --bin mirror-mldsa)` exited 0 and
`python3 prototype/wp6_shock_demo.py` exited 0, ending "WP6 demo
OK: draw visible, haircut recorded, matches simulate.py section
(d)". Honest limits of this leg: one machine, one toolchain
(Rust 1.100.1, Python 3.12.3), Linux only; it proves the pinned
crates are fetchable and build today, not that they will stay
available, and an older toolchain is untested (no `rust-version`
floor is declared, because none has been verified — the verified
version is stated in the README quickstart instead). No slice
count changes; the mandatory label stands.

**Maintenance amendment 3, 2026-12-17 (adversarial qBTC probe).**
Two real flaws in `prototype/qbtc_wrap.py`, both reproduced with
numbers before any fix. (1) **Minting into an impaired wrap
transferred value**: after a recorded vault loss left 100,000 qBTC
sats backed by 50,000, a new minter locking 100,000 fresh sats
received qBTC redeemable for only 75,000 at once — the old holders
gained the other 25,000, silently. Mint is now refused while
backing is below circulation, even by 1 sat; burns and forced
exits never halt, so an impaired wrap winds down, and mint reopens
only once nothing impaired circulates (any flooring residue left
in backing stays locked, stated in the module, claimable by no
operation). (2) **One evidence hash extended the emergency pause
forever**: DECISIONS.md section 6 requires renewed anchored
evidence per 72-hour extension, and the asset halt in
`decisions.py` enforced it, but the wrap accepted the declaration's
own hash three times running (72 -> 288 hours). Any hash already
used in the episode is now refused. Three regression tests
(qBTC wrap 28 tests; suite 1,203 Python tests, the 1,200 above
being the closure-day count). No slice count changes — slice 5
reopened on these flaws and closed again on the reverified fix;
the mandatory label stands: not a product, adoption zero, real peg
unproven, L1 backing not quantum-protected.

**Maintenance amendment 4, 2026-12-17 (adversarial listing +
derivatives probe).** Slices 13-14 had not been in the F1-F7 pass;
every flaw below was reproduced with numbers before any fix.
Listing (`prototype/listing.py`): (1) one below-threshold day
replayed 30 times opened a delisting review, froze minting and
trapped the US$ 500 second half -- now one reading per day; (2)
30 readings spaced 10 days apart (290-day span) counted as "30
consecutive days" -- an unrecorded gap now restarts the streak,
since missing days prove nothing; (3) declared `conflicts` were
stored and never checked, so two conflicted operators could
supply the margin of a 9-of-11 fraud confiscation -- they may
recuse, never vote; (4) a delisting review on day 300
retroactively blocked a second half earned over clean days
107-197 -- only a review inside the 90-day window blocks it,
while minting still freezes; (5) adjudicating through the
proposal left a rejected symbol "live" forever -- the registry
syncs rejections and gained `adjudicate`; (6) `"  FEED-A "` and
`"feed-a"` counted as two independent sources -- identities are
normalised, not spellings; (7) a refused call advanced the
logical clock, so a bad-bond challenge on day 106 made the
legitimate day-105 challenge "run backwards" -- validation now
precedes any mutation. Derivatives (`prototype/derivatives.py`):
(8) a contract expiring day 30 could settle on day 10,000 at
that day's cap price, wiping the short -- a free lookback option
for whoever calls settle; the fix is bound to the expiry day
(`fix_day`), late execution of the expiry fix stays allowed, and
the honest limit stands that emulation cannot verify a
caller-supplied fix is the true oracle attestation; (9) float
units/cents, a boolean strike and a negative start day were
accepted -- strict integer cents/days, exact int/Fraction
units/premiums; (10) one symbol could trade as two asset classes
and a party could contract with itself -- class pinned, parties
distinct. Ten regression tests (suite 1,213 Python tests);
listing/derivatives 48/48 and the neighbouring derivative-run,
criterion, decisions and qBTC modules 74/74 re-run green. The
full slow suite was not re-run for this amendment, so no
full-suite claim is made here. No slice count changes -- slices
13-14 reopened on these flaws and closed again on the reverified
fix; the mandatory label stands: not a product, adoption zero,
real peg unproven, L1 backing not quantum-protected, price-only.

**Maintenance amendment 5, 2026-12-18 (adversarial oracle-board +
AMM ranges/router + evidence-machinery probe, three disjoint
fronts).** Every flaw was reproduced with numbers before any fix;
27 regression tests, all failing on the original code (suite
1,240 Python tests discovered).

Oracle board/transport (`dkg_board`, `bulletin_board`,
`auth_transport`): (1) a fully rushed ceremony -- transcripts and
openings at signed sequences 0-5, commitments only at 6-8 -- still
verified as commit-then-reveal, and the abort report called it
complete with no culprits; order is now read from the signed
sequences and early revealers are named culprits. (2) A transcript
leaked under an arbitrary slot did not close the commitment phase;
the barrier now keys on what the board shows, any slot or author.
(3) A negated public key (same x, other parity) let one secret speak
as two participants; duplicate x is refused. (4) A spoofed public
key could poison the board forever because `post` never verified
its own signature against the roster pin; it does now, atomically.
(5) A deadline policy without a clock enforced no deadline. (6)
Off-curve points encoded and decoded to a different point under
the same public hash. Plus absurd parameters (`n=0` "complete"),
malformed commitments hiding their dealer, non-atomic reveals,
identity not bound to dealer, swapped roster ids, and type
confusion. Honest limit kept: a replayed first hello to a fresh
responder is state DoS only (different session, no secret), inside
the stated liveness limits; no replay cache is claimed.

AMM ranges/router: (1) one empty or dust tier erased a servable
route -- three funded tiers serve 270,000 as 90,000+90,000+90,000
(out 67,116), adding an empty fourth tier answered "no route";
equal splits now try every subset of 3+ live tiers. (2) A fully
funded range could not be consumed exactly to its last boundary
(`>=` refused the documented v3 conversion); exact landing is
allowed, one unit more still refuses whole, conservation to the
unit. (3) A float fee tier (`5.0 in FEE_TIERS`) took deposits and
then crashed every quote. (4) `"mSPY\n"` was a second identity
(ranges and the shared pool in `amm.py`), `True`/`1.0` hashed to
position/tier 1. (5) `snap_down` could return the invalid bound 0.
Held under fuzz: explicit conservation over 300 pools / 1,351
swaps, 3,481 refused calls mutating nothing, round trips never
profiting (best 0.999292 of input), split never beating single in
one pool, self-LP never gaining both tokens. Quantified, not
silently changed: a corrective trade may overshoot past the oracle
under the explicit "no worse than before" rule (+7,778 bps to
-927 bps in the probe); tightening that is a design decision, not
a maintenance fix.

Evidence machinery (`price_path`, `criterion_run`): the gravest
finding. A hand-made flat 2,160-hour path -- constant BTC and
assets, no crash, no liquidation -- injected into the extended
criterion returned `pass`, indistinguishable from the published
stressed seeded run. Paths are now verified by regeneration from
recorded seed/window/symbols/parameters; an unverifiable path can
fail or stay incomplete, never pass, and a divergent seed is
refused. The judge also trusted its producers: ten mutated records
passed before (500,000-cent spot haircut with no draw, "pass" with
100 observed hours and a 99-bucket depeg stretch, unknown status,
a fail laundered by the reason filter, vacuous derivative book,
conservation as the string "yes", and more); every leg is now
re-judged from its record. **No published verdict changes:** the
default run still passes with identical numbers (BTC final
7,238,000, 15,096 swaps, 27 liquidations, 0 draws/haircut).
Remaining honest limits, stated in code: conservation booleans and
record-internal honesty still come from the drivers (the judge
recomputes verdicts, it does not re-execute books), path accessors
have no temporal guard, and one published seed is not a
pre-registered seed set -- seed shopping is a design decision
still open, not a solved problem.

Reverified this round: `simulate.py` exit 0; amm 41, ranges 39,
router 17, systemic halt 13, bulletin 15, dkg board 40, auth
transport 28, auth reshare 13, price path 34, criterion 12,
ChillDKG 12, perp run 6 -- all green. The full slow suite was not
re-run, so no full-suite claim is made here. Slices 7, 11 and 15
reopened on these flaws and closed again on the reverified fixes;
20/20 unchanged. Mandatory label stands: design/engine/simulations,
not a product, adoption zero, no live rollup or operators, real
peg/stability unproven, L1 backing not quantum-protected.

**Maintenance amendment 6, 2026-12-18 (adversarial ledger +
oracle-fetch/decisions + Signet/watcher/ML-DSA probe, three
disjoint fronts, one sequential integrator).** Every flaw was
reproduced with numbers before any fix: 28 flaws (5 ledger,
6 oracle/decisions, 17 Signet/watcher/ML-DSA), 32 regression
tests (suite 1,272 Python tests discovered, up from 1,240).
No assertion was weakened and no published constant moved.

Ledger (`ledger.py`): (1) `release_verified` never read
`confirmations` -- 0, -5, missing, 2.0, True or 10**18 booked
RELEASED as chain-checked and passed the release-record audit;
refund/seizure also accepted 10**18. One gate now demands an
integer in 1..MAX_CONFIRMATIONS for every settlement, and the
audit re-judges a recorded count. (2) A negative miner fee
decomposed perfectly: 40,000 sats seized from a 37,895-sat lock
(fee -2,105), float/bool fees too; the fee is judged, not just
summed, in both seizure legs. (3) `bytes.fromhex` whitespace was
stored verbatim -- a spaced user key passed every audit yet could
never mint or burn, a spaced oracle pin refused the canonical key
forever; library hex is now one token or a refusal. (4) The
MAX_NOW_UNIX ceiling lived only in the CLI, so a direct-API booking
at now=10**18 poisoned the monotonic floor for good; the ceiling
now sits at every booking entry point and the transition backstop.
(5) A vault below the exact liquidation line whose debt rounded to
0 cents (US$ 10 minted at 72,436 cents, asset and BTC both attested
at 1 cent, exact ratio ~274 bps) crashed before the line test and
could never be liquidated; the recorded ratio is now the exact
rational figure at zero rounded debt, re-derived identically by the
audit.

Oracle fetch and decisions (`oracle_fetch.py`, `decisions.py`):
(1) The gravest: a Nasdaq feed stuck on the prior session attested
that close whenever Yahoo still carried the old day, even with a
newer completed session in the same series (Nasdaq 72,436 cents on
8 Dec, Yahoo also printing 9 Dec at 68,800 -- a 25-hour-old close
attested 5.28% over the latest). A completed newer session in the
corroborating series now refuses the stale primary. Consequence,
stated plainly: between a session close and the primary feed
publishing it, the producer refuses rather than signing yesterday's
close as the latest; today's intraday bar stays legal. (2) A
future-dated Yahoo bar refuses. (3) The spread gate crashed
uncaught on (0, 0) and returned floats for float cents; it refuses
non-positive or non-integer cents. (4) Operator discipline floored
basis points: 4,321 missed of 43,200 minutely rounds (10.0023%) was
paid, 10,801 (25.0023%) forfeited pay instead of removal by reshare;
the ratio is now exact cross-multiplication, exactly 10%/25% still
not crossing. (5) A breaker halt latched without a clock kept
`since_minute` None forever, so the 7-of-11 vote lift stayed dead
(refused even at minute 100,000); the first clocked re-trip now
supplies a lower-bound start, never an early lift. (6) Asset-halt
evidence kept only the latest hash, so A, then B, then A again
reached the full 216 hours on two pieces of evidence, and a lift
let the original A re-halt at once; the episode now keeps every
hash, as the qBTC pause already did. Consumers re-verified: Mirror
Chain and perps store the returned record unchanged, and a
pre-history record degrades to its one stored hash.

Signet, watcher and ML-DSA (`signet.py`, `wp2c_final_watcher.py`,
`mldsa.py`): raw validators decoded payees without judging shape --
a signed release paying 36,747 sats to a witness-v16 2-byte
anyone-can-spend program validated cleanly, as did payouts back to
the vault/staging source, a clawback trigger staging into plain
P2WPKH, a 1-sat seizure output under the dust floor, and a funding
tx burning its 62,105-sat change into a positive OP_RETURN; an
"unspent" payload also naming a spender booked unspent; and any
script ending 0xae read as bare multisig, so the 1-in-256
P2TR/P2WSH/P2WPKH programs ending in that byte derived no address
and genuine locks were refused. The final watcher took truthy
spellings as chain facts (`{"confirmed": "false"}` wrote a result
claiming confirmation with null height and hash; a trigger height
of `true` or NaN passed the delay check 142 blocks early; a final
"confirmed" 64,672 blocks above the tip ended the watch; `spent:
true` naming nobody aborted as a clawback win; any 200 -- a
different tx, an error JSON, an HTML page -- read as "known"),
while one maintenance page (non-digit tip, redirect, oversized
body) killed it for good; malformed answers are now a retryable
poll failure, chain facts are judged exactly as `signet.py` judges
them, the tx answer must bind the asked txid, and the poll interval
must be a positive int (0 busy-looped the API, negative crashed).
ML-DSA: a bare-name pin was validated in the working directory but
executed through PATH -- the file judged and the file run were
different binaries, and verify returned True from the wrong one;
pins are now returned absolute. A binary that closed stdin unread
and exited 0 verified True, and sign returned its hex for a
40,000-byte message it never saw; no verdict is now read from
undelivered input, and a full pipe is no longer marked sent.
5,001-digit integers crashed refusals with the string-limit
ValueError, an int subclass digested 999 as 0, and a released
memoryview crashed instead of refusing.

Flagged limits, honestly kept and not silently changed. These are
emulation, trust or design limits, not an open named fix queue: each
either states what the emulation cannot prove, names a trusted input
a live system must source elsewhere, or needs a design decision
maintenance must not make alone -- none is a plain in-scope bug with
a uniquely correct fix. Round identity can be replayed inside the
emulation; the logical clock is a trusted input; the equity calendar
does not model early closes (the stale-primary gate above refuses
rather than mis-signs in that window); the watcher settles on
1 confirmation from a single API; an ML-DSA binary the operator pins
wrong is unauthenticated -- the pin now runs the file judged, it
cannot judge the operator's choice; the whitepaper section 7.1
fee who-pays versus the Phase-1 ledger accounting is a design
question, not silently reconciled here; and seizure policy (who may
seize, on what mandate) remains unsettled design, while the
accounting can no longer exceed the lock.

Reverified this round by the integrator: `simulate.py` exit 0 and the
full Python suite run module by module with durable logs -- 1,272 of
1,272 tests green in 34 modules (ledger 259, Signet 141, oracle fetch
46, decisions 33, ML-DSA 28, watcher 18, and every consumer, Mirror
Chain 88 and perps 83 included); no integration failure, no file
conflict between fronts. Slices touched reopened on these flaws and
closed again on the reverified fixes; 20/20 unchanged. Mandatory label stands:
design/engine/simulations, not a product, adoption zero, no live
rollup or operators, real peg/stability unproven, L1 backing not
quantum-protected (qBTC protects authorisation, never the L1
vault), price-only.


**Maintenance amendment 7, 2026-12-18 (response speed is quality +
adversarial Mirror Chain/perps + boards/ROAST/reshare).** Three
disjoint fronts, one sequential integrator, no file conflict. Every
flaw reproduced with numbers before its fix; 43 new regression tests
(suite 1,315 Python tests in 35 modules, up from 1,272 in 34); no
assertion weakened. The VM was shared and loaded during timing, so
ratios and scaling are the evidence, not absolutes.

Speed, main paths and hostile cost. Root cause of the slow main path:
every secp256k1 point addition computed its modular inverse by Fermat
(`pow(x, P-2, P)`), a 256-bit exponentiation per addition, ~400 per
scalar multiplication; profiled at 1.795 s of a 1.885 s `status()`.
Replaced by the extended-Euclid inverse, same value: `status()` x3
1.885 s -> 0.283 s at comparable load, ledger suite 259 tests in
~203 s instead of the previous round's 1,634 s (loads differed),
`bip340_verify` 915 ms -> 21 ms, WP6 shock demo 14.6 s -> 1.0 s,
`simulate.py` ~0.1 s. Honest limit in code: neither form is
constant-time and no constant-time claim is made; pure-Python curve
math (~20 ms/verify here) remains the floor, Jacobian coordinates
are a named opportunity not taken this round, and `status()` over a
32 MiB state with no declared vault-count cap is unbounded within
that cap, not "fast". Equivalence: independent Fermat reference in
the test itself, identical points across scalars including N-1.
Hostile quadratics removed, caps judged before expensive work, same
accepted sets: base58 address fold (180k chars 59.5 s -> 0.000 s),
bech32 unmasked accumulator (valid-checksum 180,010 chars 28.5 s ->
0.000 s), Nasdaq duplicate scan (15,000 rows in 645 KB, 35.1 s ->
0.61 s), qBTC drained-prefix rescan and circulation sum (4,000
1-sat burns 10.9 s -> 0.18 s; `conservation_check` recomputes from
balances and now also audits the maintained counter), raw-tx size
cap judged before scanning (20 MB hex 3.6 s -> 0.18 s), watcher
state cap 4 MiB and deep-nesting `RecursionError` turned into the
module's own retryable errors, 5,000-digit ledger JSON int now a
`LedgerError`. No regex touches untrusted input in these modules.
Perps: matched-notional rescan and settle-per-position quadratics
removed (1,000-position `liquidate_all` 9.1 s -> 1.1 s, exact sums
unchanged); board: 32 identical views verified once (38.6 s ->
0.94 s, distinct views still fully verified), DKG delivery snapshot
verified once instead of once per dealer. Named remaining costs:
mirror class sweep is O(N) per mint, settle-on-open O(N); caching
either touches invariants and was not rushed.

Mirror Chain and perps, 5 real flaws. Nobody unpauses an emergency
with zero operators: a 7-of-11 pause could be cleared by re-calling
`set_pause` with an empty attestation and minting reopened; now a
short attestation neither declares nor lifts, resume is 9-of-11,
pause expires in 72 h when a clock is given and fails closed on mint
without one (this call carries no anchored evidence hash -- the qBTC
book requires one; stated in code). A 9-of-11 emergency closure
declared under the wrong class returned `declared=True` and stopped
nothing; symbol/class is now checked on closures, halts, prints and
staleness. A 1/3-cent debt could never close and trapped 80 cents of
collateral forever; redeem accepts exact int/Fraction cents. A
refused perp close/liquidation settled the whole book first (margins
US$ 180/180 -> 190/170, symbol repriced); refusals are now judged on
a pure plan and mutate nothing. The perp driver hid ADL liquidations
(BTC -90% + mSPY +20%: 13 liquidations, zero draws, book one-sided
thereafter); it now reads engine events -- 14/14/14, a 201,097-cent
draw and ~901,571-cent haircut recorded, conservation exact.

Boards, ROAST, reshare, FROST. ROAST liveness was crashable three
ways (unexpected signer exception, session abort sabotage, nonce
theft blaming the victim) and its transcript hash collided across
different exclusion sets because fields were unprefixed; all fixed,
culprits excluded by name, victim signs in the retry, variable
fields length-prefixed. One malformed dealer vetoed whole ceremonies
(string commitments, 300-bit x, `None` PoP, crashing deal hooks);
malformed or crashing dealers are disqualified by name and the honest
finish. PoP is canonical `[0, N)` (`response + N` verified before)
and its challenge now binds threshold and signer count -- **wire
incompatible with previously generated contributions**, fine for
emulation, recorded here; the ROAST transcript-hash encoding changed
likewise. A FROST public package was an unverified claim (degree-1
commitments relabelled 4-of-4 accepted); parameters, commitment count
and on-curve points are enforced, `MAX_SIGNERS=256` declared (a
10^12-signer DKG built its id tuple before any check). Board caps
declared: 1,024 entries, 8 MiB, 64 views (a real 11-dealer ceremony
posts 33 small entries); a one-byte prefix no longer walks a full
transcript past the commit barrier. Auth-reshare transcripts decode
strictly. Limits measured and stated, not fixed by invention:
**resharing does not revoke the old set** -- an old 2-of-4 quorum
still signs under the pinned key after rotation to 3-of-5 (pinned by
regression); only erasure or a new group key ends it. A fake policy
refusal still aborts a ROAST request, the deliberate price of
anti-shopping. Hex/encrypted transcript leaks are undetectable by any
board. Funding applies current composition to elapsed intervals
(already documented); caller clock and prices remain the attestation
boundary of the emulation.

Reverified by the integrator: `simulate.py` exit 0 and the full
Python suite module by module with durable logs -- 1,315 of 1,315
tests green in 35 modules, no integration failure. Rust vault not
re-run this round (untouched). 20/20 unchanged. Mandatory label
stands: design/engine/simulations, not a product, adoption zero, no
live rollup or operators, real peg/stability unproven, L1 backing
not quantum-protected (qBTC protects authorisation, never the L1
vault), price-only. Dated readings 2027-01-17, 2027-03-17,
2027-06-17, executed by the loop, not automatic in code.

**Maintenance amendment 8, 2026-12-18 (adversarial AMM/drivers +
hidden clients; a rigged tax ruler withdrawn).** Three disjoint
fronts, one sequential integrator, no file conflict; one integration
failure found and fixed without weakening an assertion (below).
Every flaw reproduced with numbers before its fix; 35 new regression
tests (suite 1,350 Python tests in 36 modules, up from 1,315 in 35).
The VM was shared and loaded during timing, so ratios and scaling
are the evidence, not absolutes.

AMM core and deployment, 7 real flaws. The corrective exemption was
a licence to flip the peg: the depeg guard compared absolute
deviations, so a pool 476.2 bps under the oracle could be bought in
one swap to +459.8 bps over it and pass. The guard is now signed and
shared (`_depeg_guard_refuses`): beyond the cap a trade must stay on
the same side and end no further out; crossing lands in-cap or
refuses. The integrator found the same absolute rule in the range
pool and the tier router and closed both with the shared guard
(range hand numbers: -481.9 bps, 80,000 q would land +294.4 bps,
now refused state-unchanged; same-side -290.6 and in-cap crossing
+48.6 still pass) -- and one pre-existing range test had been
relying on the flip (200,000 m overshot the oracle to -204.3 bps);
its size is now a same-side correction (+7,778 to +1,429 bps) with
every original assertion intact. The systemic BTC breaker could be
dodged by pool-hopping, because each pool kept its own last accepted
BTC print and a pool's first print cannot trip the move trigger;
wired pools now measure from one print on the shared systemic state.
The router named paths that cannot execute: a mint straight through
a latched section 5.3 breaker (redemption stays open, minting
halts), an AMM quote the guard would refuse, an all-dust size, and a
garbage direction silently priced as a redemption. The depeg
criterion passed on silence: a pool 9,950 bps off peg at every
observation passed a 1-tick budget by being observed only on even
ticks, and a late-seeded or early-drained pool passed on the slice
it covered; every pool must now be observed at every tick of the
venue window, `missing_ticks` names the gaps, and the roadmap line
that claimed otherwise carries a dated amendment. Speed: a cross
trade deep-copied every LP twice (~276 ms per quote at 50,000
LPs/pool, ~0.6 ms at 10, for a quote that touches no LP); shallow
copies and a scalar-field snapshot bring it to ~1.45 ms with exact
rollback, an ordinary swap measures ~0.239 ms, and amounts still
have no declared digit cap -- that is unbounded, not "fast", and is
recorded as such. A dust-depth pool can still satisfy the seeded
gate; no threshold was invented this round, and that limit is named
rather than papered over.

Drivers and simulation. Driver conservation was the engine grading
itself; the Phase 2 and derivative drivers now keep an independent
ledger, and probes that used to pass are caught: an AMM drain of
1,000 qBTC minor units on every one of 328 swaps, a treasury leak,
skipped liquidations, and a skimmed payout. Fake stress is refused
(a zero or day-0 shock that silently cancelled the scheduled move, a
refused scenario reporting stress that never landed), halted buckets
are counted by name instead of lumped into ordinary flow, insurance
draw and haircut are reported split, `review_class` walks the whole
volatility history ([0.42, 0.42, 0.39] from A used to return
"confirmed" after a reclassification had already happened; NaN and
negative prints refuse), `python3 -O simulate.py` refuses instead of
printing byte-identical tables having verified nothing, and driver
caps are declared (MAX_HOURS, MAX_DAYS, seed bounds; the independent
Phase 2 audit costs about 25% more CPU, ~3 ms/hour on a shared VM,
and that price is paid on purpose). Verdicts unchanged: Phase 2
still passes on its stated ruler (final BTC 8,563,869 cents, 15,096
swaps, 7 liquidations, 10.59 bps), and `simulate.py` runs in ~0.25 s.
The tax ruler was rigged and is withdrawn everywhere it appeared
(`simulate.py`, WHITEPAPER.md section 9.2, both READMEs): B3 fees
plus R$ 150 of IR (R$ 156.50) had been compared against Mirror fees
alone (R$ 10-20) and called a win. Same tax both sides, Mirror
totals R$ 160-170, more than the incumbent; the AMM figure is
fee-only, before slippage; and the IR line is conditional -- depending
on total stock sales in the month and the rules then in force, a sale
of this size may even fall under Brazil's small monthly stock-sale
exemption. No tax saving is claimed or measured. Mirror's case is
24/7 access, self-custody and fast settlement, not the fee or tax
line.

Hidden rigorous clients (manual-only 7.5/10, technician 8/10, hurried
user 8/10). The WP6 shock demo's only checks were asserts, so
`python3 -O` printed "WP6 demo OK" over a tampered outcome; it now
checks exact independently recomputed numbers (debt 1,099,992,
collateral 1,000,000, draw 49,950, haircut 50,042 cents, conservation
exact) with plain comparisons, and an engine refusal is a result, not
a traceback. Ledger `status` crashed on shape-corrupt books (stateless
or null vault, vaults as list/string, int or string log) and a string
`seq` exited 0 unflagged; shape-corrupt books now refuse by name while
value-corrupt books (negative, fractional, mismatched accounting)
stay flagged in the audit, never refused. Two documentation
contradictions were decided against the code. Redemption: section 7.1
excepted a "short automatic circuit breaker", but section 5.3 and the
emulation never did -- redeem, top-up and liquidation never consult a
breaker, asset or systemic halt; the wrong sentence is corrected with
a dated note. Mint fee basis: the design pays the 0.10% fee in qBTC
on top of collateral, so the minter receives V and supply = debt = V,
booked exactly so in the Mirror Chain emulation; the Phase 1 local
ledger instead nets the fee out of minted accounting, as its own plan
specified (US$ 10,000 mint: 999,000 cents of supply, gross debt, 5%
target 49,950 on the net supply). That basis is conservative toward
holders and can overstate a liquidation gap by at most the scaled fee
(1,100 cents in the demo); it is now stated in the whitepaper, and
unifying the prototype -- which needs a state migration -- is a
recorded queue item, not a silent difference and not a half-done
change. Prerequisites now say what was true: Linux or macOS (Unix
file locking; Windows via WSL, native Windows untested), and a first
cargo build of minutes and hundreds of megabytes. The runbook pointed
at the after-mint summary for after-shock numbers; "bitcoin gains
value" is labelled speculation, not a design target. Demo and
quickstart were re-run as a user; the ledger state cap is 32 MiB and
`status` is linear within it, with no declared vault-count cap.

Honest residuals, named as queue, none hidden: the spot/perp books
still keep their own BTC breaker references, so pool-to-book hopping
closes only when the systemic state itself carries the reference;
`perp_run.py` still relays the engine's own `conservation_check()`
instead of the independent-ledger pattern the other drivers now use
(ADL and funding flows make it its own slice; not half-done here);
the Phase 2 seeds were not pre-registered (7 seeds, seed-shopping not
excluded by construction); dust-depth seeded pools, no amount-digit
cap, and fee-only AMM figures without slippage in `simulate.py`, as
above; the Phase 1 ledger fee basis awaits its migration.

Reverified by the integrator: `simulate.py` exit 0 and the full
Python suite module by module with durable logs -- all 1,350 tests in
36 modules green. Two honest footnotes: the range module first failed
on the pre-existing peg-flip test described above and was re-run green
after the size fix, and two ledger bounds tests first errored with
"No space left on device" writing 32 MiB fixtures to a 93%-full tmpfs
and passed unchanged with the temporary directory on disk (the other
257 ledger tests were green in the main run). Rust vault not re-run
this round (untouched; its CLI tests ran inside the Python suite).
20/20 unchanged. Mandatory label stands: design/engine/simulations,
not a product, adoption zero, no live rollup or operators, real
peg/stability unproven, L1 backing not quantum-protected (qBTC
protects authorisation, never the L1 vault), price-only. Dated
readings 2027-01-17, 2027-03-17, 2027-06-17, executed by the loop,
not automatic in code.

**Maintenance amendment 9, 2026-12-24 (adversarial probe of the
externally contributed peg monitor/series; declared price caps, an
exact display that cannot overflow, a validated series height).**
The peg monitor and peg series detector that arrived by external
pull request after amendment 8 had never been probed. Four real
flaws, each reproduced with numbers before its fix; 6 new
regression tests (5 fail or error on the pre-amendment code; the
sixth pins preserved behaviour). Suite 1,362 Python tests in 38
modules, up from the 1,350 in 36 recorded at amendment 8 (the
difference is the two peg modules' own tests plus this round's).

Unbounded price magnitude from a tiny string. `parse_exact_price`
fed the raw text straight to `Fraction`, so the 11-character string
"1e1000000" built a 3,321,929-bit numerator in ~0.33 s, with cost
linear in the exponent -- "1e100000000" is minutes and gigabytes
from a 12-byte input, inside every other limit. Prices now carry
declared caps, judged before the expensive construction:
`MAX_PRICE_TEXT_CHARS = 128`, `MAX_PRICE_EXPONENT = 256`, and a
post-parse bound of `MAX_PRICE_BITS = 4096` on numerator and
denominator (which also refuses a direct `10**100000` int input).
The same hostile strings now refuse in ~0.000 s with the cap named.
4096 bits per side also keeps every derived string under Python's
int-to-str digit limit: a deviation multiplies one side by the
other's denominator, so its terms stay below ~2,470 decimal digits.

The bps display crashed on exact arithmetic it had accepted.
`float(dev_bps)` raises a raw `OverflowError` once the deviation
exceeds float range (a 2^4000-to-2^-4000 price pair, both inside
the new caps, still produces one), so `evaluate_asset_peg` died
instead of reporting CIRCUIT_BREAKER. `_format_bps_display` keeps
the historical float formatting wherever a float can represent the
value and otherwise builds the 4-decimal display from the exact
decimal expansion; the snapshot's maximum display uses the same
helper. Deviation classification itself was verified against an
independent boundary oracle (exact warn/crit/breaker edges, both
directions): zero mismatches.

A series height was unvalidated third-party data. `height` flows
into the hash-sealed series report; a `Fraction` height crashed the
detector with a raw `TypeError` from JSON serialisation, and a dict
height was sealed into the report as if it were a block height.
A present height must now be a non-negative int (bool refused);
a missing height still defaults to the sample index.

The snapshot duplicate guard was case-blind. It stripped
whitespace but compared case-sensitively, so "BTC" and "btc" both
entered one snapshot as distinct assets, double-counting what the
guard exists to exclude. The duplicate key is now the stripped,
case-folded symbol; the reported asset name is unchanged.

Speed, measured this round on the shared VM: hostile exponent and
oversize inputs refuse in ~0.000-0.06 s (before: 0.33 s and
unbounded, or a crash); a 200-asset snapshot evaluates in ~9.5 ms;
a 1,000-sample series in ~132 ms; `simulate.py` exit 0. Reverified
by the integrator: the full Python suite module by module with
durable logs -- all 1,362 tests in 38 modules green (the ledger
module's 259 tests re-run isolated after the chunking script's
parser, not the tests, failed on its interleaved output). Rust
vault not re-run (untouched). 20/20 unchanged. Mandatory label
stands: design/engine/simulations, not a product, adoption zero,
no live rollup or operators, real peg/stability unproven, L1
backing not quantum-protected (qBTC protects authorisation, never
the L1 vault), price-only. Dated readings 2027-01-17, 2027-03-17,
2027-06-17, executed by the loop, not automatic in code.

**Maintenance amendment 10, 2026-12-25 (adversarial probe of the
listing flow: type confusion at the proposal boundary, and a
declared-conflict guard a single string could bypass).** The
listing module (slice 14) had not been probed in the recent
rotation. Two real flaw classes, each reproduced with numbers
before its fix; 5 new regression tests, all failing or erroring
on the pre-amendment code and passing after.

Accepted-then-crashing money inputs. The module states "integer
cents throughout", but the constructor judged the bond and the
90-day volume by comparison alone: a float bond contributor
(`50000.0`) passed the exact-sum check, the proposal was
accepted, and `resolve()` then died with a raw `TypeError`
inside the pro-rata allocation, mid-settlement of the escrow.
A string volume or bond crashed the constructor itself with a
raw `TypeError`, a bool contributor (`True` for 1 cent) was
accepted, the logical `day` was never validated at construction
(float, bool, `None` and strings were stored, strings crashing
later at `challenge_closes_day`), a non-mapping price source
crashed with `AttributeError`, a float challenge bond was stored
as a float, and an unhashable adjudication voter crashed with
`TypeError`. Every one of these inputs now refuses at the
boundary with `ListingError`: day, volume, bond and challenge
bond must be non-bool ints, contributors must be named payees
with positive int amounts, sources must be mappings, voter names
must be strings, and a symbol must be a string whose ticker part
is non-blank (`"m "` and `"mTEST "` previously passed).

A declared conflict written as one string disarmed the guard.
`conflicts="op1"` -- the natural way to name a single conflicted
operator -- was stored as the tuple `('o', 'p', '1')`, so the
declared-conflict check in `adjudicate` never matched: op1
supplied the ninth fraud vote and the ballot slashed 100% of a
50,000-cent bond. The same call with `conflicts=("op1",)` was
correctly refused. A single string (for `conflicts` or for any
voter/recusal list) is now refused instead of being split into
characters; the tuple form still refuses the ballot, verified
by regression.

Speed, measured this round on the shared VM: proposal
construction ~0.005 ms CPU, propose + diversity review + listed
resolution ~0.014 ms CPU, 20,000 declared sources checked in
~18 ms, a 20,000-payee allocation in ~12 ms with the total
conserved exactly, the hostile float-bond and string-conflict
inputs refused in under 0.04 ms, `simulate.py` exit 0. No
pathological cost found. Reverified by the integrator: the
touched module's suite, 33/33 green (28 before this round);
`listing` has no consumers outside its own tests, so the full
suite was NOT re-run this round and no full-suite pass is
claimed -- the discovered inventory is 1,367 tests in 38
modules. Rust vault not re-run (untouched). 20/20 unchanged.
Mandatory label stands: design/engine/simulations, not a
product, adoption zero, no live rollup or operators, real
peg/stability unproven, L1 backing not quantum-protected (qBTC
protects authorisation, never the L1 vault), price-only. Dated
readings 2027-01-17, 2027-03-17, 2027-06-17, executed by the
loop, not automatic in code.

**Maintenance amendment 11, 2026-12-25 (adversarial probe of
the derivatives book: whitespace identities bypassing the
symbol-class pin, and contract ids that aliased contract 1).**
The derivatives module (slice 13) had not been probed in the
recent rotation. Two real flaw classes, each reproduced with
numbers before its fix; 3 new regression tests, all failing on
the pre-amendment code and passing after.

Whitespace was a second identity. The book states that a
symbol pins its asset class, but the pin was keyed on the raw
string: after `"mSPY"` was pinned to class A, `"mSPY "`,
`" mSPY"`, `"mSPY\n"` and `"mSPY\t"` each opened a forward in
class C -- the same human asset trading under a second class.
A symbol of pure whitespace (`" "`) was accepted as a name,
non-string parties (a list, a dict, an int) were accepted and
stored, and `"alice "` was accepted as a counterparty distinct
from `"alice"`, so one party could pose as its own other side
by padding its name. Symbols and parties must now be non-blank
strings with no surrounding whitespace, exactly as written.

A bool or float id settled contract 1. `settle` and
`forward_collateral_cents` looked the id up in a dict without
a type check: `True` and `1.0` hash and compare equal to `1`,
so both settled contract 1, while an unhashable id (a list or
dict) crashed with a raw `TypeError` instead of refusing. A
contract id must now be a non-bool positive int; every other
value refuses with `DerivativeError` and settles nothing,
verified by regression (the real id still settles, for the
exact payout).

Speed, measured this round on the shared VM: open + settle of
a forward ~0.030 ms CPU, the hostile whitespace/bool inputs
refused in ~0.005 ms for three, 20,000 opens in ~420 ms with
the 20,000-pot conservation check exact in ~25 ms,
`simulate.py` exit 0. No pathological cost found.
Reverified by the integrator: the touched module's suite,
23/23 green (20 before this round), plus its consumers
(derivative run, criterion run, Phase 2 run) 68/68 green in
the same batch; the full suite was NOT re-run this round and
no full-suite pass is claimed -- the discovered inventory is
1,370 tests in 38 modules. Rust vault not re-run (untouched).
20/20 unchanged. Mandatory label stands:
design/engine/simulations, not a product, adoption zero, no
live rollup or operators, real peg/stability unproven, L1
backing not quantum-protected (qBTC protects authorisation,
never the L1 vault), price-only. Dated readings 2027-01-17,
2027-03-17, 2027-06-17, executed by the loop, not automatic
in code.

**Maintenance amendment 12, 2026-12-31 (adversarial probe of
the formal-verification bridge that landed with the external
Lean 4 work: the Python "property bridge" verified nothing).**
Origin had advanced since amendment 11 with external commits
(Lean 4.15.0 zero-sorry proofs of four core invariants, a
15,000-case Python property bridge mirroring them, CI and
Dependabot hardening; no core engine code changed). The Lean
theorems themselves are honest arithmetic statements. The
Python bridge was not a bridge: its three tests restated the
theorems as pure Python arithmetic over random inputs and
imported no production code at all, so they passed no matter
what the engines did -- circular verification, the failure
mode the project's own rules prohibit. Proven with numbers:
against a deliberately mutated copy of the engines (a
`transfer` that creates 1 sat out of nothing; positions
booked with half their collateral) the old bridge still
passed 3/3, blind to both mutations.

The bridge file is rewritten, in two labelled kinds. The
original seeded loops stay, explicitly as *arithmetic
mirrors* of the statements -- including the tranche theorem,
which has no production counterpart in the prototype and is
now labelled design-only instead of dressed up as a code
check. Added are production bridges whose oracle is the
test's own operation log and the records the engines return,
never the engines' internal formulas: (1) a seeded
300-operation stream over `QbtcWrap` (mint / transfer / burn)
checked after every operation against the test's own balances
and totals, plus a vault-loss scenario -- backing 90,000
against circulation 150,000 refuses new mints (the 2026-12-17
fix, exercised end-to-end) and a 30,000-sat burn releases
exactly 18,000 with a 12,000 haircut; (2) 200 seeded
`MirrorChain` mints across classes A/B/C, each checked from
the position's raw fields: debt at entry prices never exceeds
collateral (the Lean conclusion) and no position is
liquidatable at its entry prices. Teeth verified both ways:
the new bridge fails on the mutated copy (2 failures, one per
engine) and passes 6/6 on the real code. The file also moved
to `unittest` style, so it runs under both the CI pytest
runner and plain unittest (which collected 0 tests from the
old function-style file).

Speed, measured this round on the shared VM: the full bridge
(300 wrap operations with per-operation oracle assertions,
200 chain mints, 15,000 arithmetic cases) runs in ~0.30 s;
`simulate.py` exit 0 in ~0.10 s wall. No pathological cost
found. Reverified by the integrator: bridge 6/6 green (3
before this round), consumers qBTC wrap 28/28 and Mirror
Chain 92/92 green in the same batch; the full suite was NOT
re-run this round and no full-suite pass is claimed -- the
discovered inventory is 1,373 tests in 38 modules. Rust vault
not re-run (untouched). 20/20 unchanged. Mandatory label
stands: design/engine/simulations, not a product, adoption
zero, no live rollup or operators, real peg/stability
unproven, L1 backing not quantum-protected (qBTC protects
authorisation, never the L1 vault), price-only. Dated
readings 2027-01-17, 2027-03-17, 2027-06-17, executed by the
loop, not automatic in code.

**Maintenance amendment 13, 2026-12-31 (independent
conservation oracle for the perp run -- the named queue item
left open by the 2026-12-18 round).** Until this round the
long perp run's only conservation evidence was the engine's
own `conservation_check()`: the producer comparing its own
`_in`/`_out` counters against the holdings it booked. That
check is necessary but circular in one specific way -- a flow
booked consistently at the wrong amount passes it, because
counter and holding move together. The new
`tests/test_perp_run_conservation.py` rebuilds the flow
ledger from outside the counters: inflow from the
`seed_insurance`/`top_up` arguments and from margin + fee
recomputed with the `decisions.py` spec formulas at each
open's BTC price; outflow from `close` return values and,
for liquidations, from the settled margin read off the
position state before `_liquidate_one` runs (never the
keeper/owner split the producer books); held read directly
from final state. The identity oracle-in == held +
oracle-out must hold exactly, and the oracle totals must
equal the engine's counters.

Results, exact Fractions throughout: the default 2,160-hour
run, two further seeds, a -95% BTC gap liquidating all 14
sides, an asset spike drawing the class sub-fund (482,505
cents drawn), and a combined BTC gap + asset spike that
exhausts a sub-fund and lands an 8,813,449-cent haircut on
the winning side -- the identity holds in every scenario,
and the oracle totals match the engine counters exactly.
No flaw found in the engine. Teeth, proven by mutation on a
discarded copy: an engine that books class-C margins with
the class-A spec formula is internally consistent (its own
`conservation_check()` passes, counter and holding wrong
together) and the oracle catches it -- inflow 5.501 qBTC
recomputed against 4.101 qBTC booked. Stated scope limit:
the formal class-closure seed payout (`close_class`) is a
separate outflow path this oracle does not wrap; the driver
never triggers it and no scenario here closes a class, so
that path keeps only the producer's own check -- recorded,
not hidden.

Speed, measured this round on the shared VM: `simulate.py`
exit 0 in ~0.7 s wall; the default 2,160-hour perp run
3.5-4.8 s per run (three runs, shared-VM variance); the new
oracle suite (6 tests, five of them full driver runs) plus
`test_perp_run` 13/13 green in ~13 s; `test_perps` 86/86 and
`test_speed` 12/12 green. No production code changed, so no
before/after optimisation is claimed; no pathological cost
found in the probed paths. The full suite was NOT re-run
this round and no full-suite pass is claimed. 20/20
unchanged. Mandatory label stands: design/engine/
simulations, not a product, adoption zero, no live rollup
or operators, real peg/stability unproven, L1 backing not
quantum-protected (qBTC protects authorisation, never the
L1 vault), price-only. Dated readings 2027-01-17,
2027-03-17, 2027-06-17, executed by the loop, not automatic
in code.

**Maintenance amendment 14, 2027-01-01 (the close_class
oracle gap left open by amendment 13, and whitespace
identities bypassing the symbol-class pin in both engines).**
Two parts, each reproduced with numbers before its fix.

(1) The conservation oracle now wraps ``close_class``. The
wrapper in ``tests/test_perp_run_conservation.py``
recomputes, from the state standing before the call and the
spec rules in the method's docstring, the fee sweep, the
retained dust reserve and every pro-rata payout, and counts
the payouts as outflow in the exact identity. Four new
scenarios pass under it: an ordinary dormant closure with
two recorded seeders plus a legacy unrecorded share (whose
share stays locked, and a repeat closure pays nothing again
-- the oracle's first draft expected a redistribution of the
locked share and was corrected to the documented rule, with
the reason recorded in the wrapper), an emergency closure of
an emptied book, a dust-tail closure whose reserve release
on the second call also balances, and a refused closure (one
hour early) that moves nothing. Teeth, proven by mutation in
place and reverted exactly: an engine paying recorded
seeders in equal shares instead of pro-rata by seed fails
2 of the 4 oracle scenarios.

(2) Whitespace was a second identity in the perp book and
in Mirror Chain -- the flaw class the derivatives book
closed in amendment 11, still open in the other two engines.
The symbol-class pin, the settlement book and the seed
ledger are keyed on the raw string: after ``"mSPY"`` was
pinned to class A, ``"mSPY "`` opened a perp in class C
(class-C margin of 2,500,000 cents booked on a US$ 10,000
notional) and minted on Mirror Chain in class C; ``"alice "``
was accepted as an owner distinct from ``"alice"``, and a
perp closure would have split one seeder's payout between
``"seeder-1"`` and ``"seeder-1 "``. Names (owner, symbol)
in both engines and the perp seeder must now be non-blank
strings with no surrounding whitespace, exactly as written,
matching the derivatives rule. Four new regression tests
(2 per engine) fail on the pre-amendment code and pass
after; no existing test used a padded name.

Speed, measured this round on the shared VM: ``simulate.py``
exit 0 in ~0.11 s wall; 20,000 hostile padded opens refused
in ~92 ms; a ``close_class`` distribution in ~0.05 ms; the
conservation check over a 2,000-position book in ~2 ms. No
pathological cost found in the probed paths; the name check
adds one ``strip()`` comparison per validated name.
Reverified by the integrator: the touched modules and their
consumers (perp run conservation, perps, Mirror Chain, perp
run, Phase 2 run, criterion run, derivative run, Lean
bridge, speed, simulate) 344/344 green in one batch; the
full suite was NOT re-run this round and no full-suite pass
is claimed. Rust vault not re-run (untouched). 20/20
unchanged. Mandatory label stands: design/engine/
simulations, not a product, adoption zero, no live rollup
or operators, real peg/stability unproven, L1 backing not
quantum-protected (qBTC protects authorisation, never the
L1 vault), price-only. Dated readings 2027-01-17,
2027-03-17, 2027-06-17, executed by the loop, not automatic
in code.

**Maintenance amendment 15, 2027-01-01 (whitespace identities
in the three engines amendments 11/14 had not covered: the
AMM, the qBTC wrap and the listing flow).** The rotation
probe extended the amendment-14 question to every remaining
engine that keys state on a party's name. All three still
had the flaw, each reproduced with numbers before its fix.
In the AMM, ``add_liquidity("alice ", ...)`` minted 22,360
shares as an LP distinct from ``"alice"`` and a blank
``" "`` provider was accepted as an LP. In the qBTC wrap,
``"alice "`` minted into a balance apart from ``"alice"``
(100,000 vs 50,000 sats side by side), a blank ``" "`` owner
held 10,000 sats, and a used vault address wearing a
trailing space counted as fresh, defeating the
fresh-address-per-lock rule. In the listing flow, a bond
split across ``"alice"`` (49,999 cents) and ``"alice "``
(1 cent) was accepted as two contributors, a blank ``" "``
contributor could post the whole bond alone, ``"carol "``
could challenge after ``"carol"`` already had (one challenge
per challenger is keyed on the raw string), and -- the
sharpest case -- a padded voter spelling counted as a
distinct operator on the adjudication ballot: 8 distinct
operators wearing 9 spellings (``"op1"`` plus ``"op1 "``)
met the 9-of-11 fraud bar and slashed a listing bond that
only 8 operators had actually condemned. Names are now
non-blank with no surrounding whitespace, exactly as
written, in all three engines: the AMM provider on add and
remove, every name the wrap validates (owner, counterparty,
vault and release addresses), and the listing bond
contributors, declared conflicts, challenger and every
voter/recused operator name. Seven new regression tests
(3 wrap, 1 AMM, 3 listing) fail on the pre-amendment code
and pass after; no existing test used a padded name.

Speed, measured this round on the shared VM: ``simulate.py``
exit 0 in ~0.20 s wall; 20,000 hostile padded mints refused
in ~90 ms and 20,000 hostile padded liquidity adds refused
in ~95 ms -- the guard is one ``strip()`` comparison per
validated name, no pathological cost. Reverified by the
integrator: the touched modules (wrap, AMM, listing) 115/115
green, their consumers (AMM ranges/router/testnet/systemic
halt, speed) 112/112, and the amendment-14 batch (perp run
conservation, perps, Mirror Chain, perp run, Phase 2 run,
criterion run, derivatives) 257/257 plus 10 subtests --
484 tests in total across the round's batches; the full
suite was NOT re-run this round and no full-suite pass is
claimed. Rust vault not re-run (untouched). 20/20
unchanged. Mandatory label stands: design/engine/
simulations, not a product, adoption zero, no live rollup
or operators, real peg/stability unproven, L1 backing not
quantum-protected (qBTC protects authorisation, never the
L1 vault), price-only. Dated readings 2027-01-17,
2027-03-17, 2027-06-17, executed by the loop, not automatic
in code.

**Maintenance amendment 16, 2027-01-01 (declared caps on the
peg monitor's aggregate inputs -- the per-price caps of
amendment 9 left the aggregates unbounded).** The rotation
probe reached the peg monitor/series, the one area the
whitespace and type-confusion rounds had not covered.
Amendment 9 capped the cost of ONE price (text length,
exponent, bit length, judged before construction), but the
aggregate inputs stayed uncapped: a snapshot of 50,000
observations -- third-party data, arriving as a JSON file
the CLI reads whole -- took ~7.3 s of exact evaluation, a
50,000-sample series the same linear cost with no stated
limit, and the CLI loaded a snapshot file of any size into
memory before any check ran. Uncapped is not fast, it is
unbounded (the bulletin board's declared-cap rule). Three
declared caps, each judged BEFORE any evaluation: a
snapshot holds at most 1,024 observations (one per asset,
duplicates already refused; the design's asset universe is
dozens), a series at most 10,000 samples (over a year of
hourly marks, more than 4x the longest 2,160-hour run), and
the CLI refuses a snapshot file above 8 MiB (the bulletin
board's total-payload ceiling) before reading it. Three
new regression tests fail on the pre-amendment code and
pass after; inputs at exactly the caps still evaluate.

Speed, measured this round on the shared VM: the hostile
50,000-observation snapshot and the 50,000-sample series
are now refused in under 0.1 ms each (before: ~7.3 s for
the snapshot); a normal two-asset snapshot's canonical
SHA-256 is unchanged and `simulate.py` exit 0 with output
byte-identical to the pre-amendment run -- the caps refuse
only what no legitimate input reaches. Reverified by the
integrator: the touched modules and their consumers (peg
monitor, peg series, speed, simulate) 109/109 green; the
full suite was NOT re-run this round and no full-suite
pass is claimed. Rust vault not re-run (untouched). 20/20
unchanged. Mandatory label stands: design/engine/
simulations, not a product, adoption zero, no live rollup
or operators, real peg/stability unproven, L1 backing not
quantum-protected (qBTC protects authorisation, never
the L1 vault), price-only. Dated readings 2027-01-17,
2027-03-17, 2027-06-17, executed by the loop, not
automatic in code.

**Maintenance amendment 17, 2027-01-01 (whitespace identities
in the range pool -- the one engine the amendment-15
rotation missed).** The rotation probe returned to the
identity question and checked the per-LP range pool
(``amm_ranges.py``), which amendments 11/14/15 never
covered: its owner check accepted any non-empty string.
Reproduced with numbers before the fix: ``"alice"``,
``"alice "``, ``" "`` and ``"  alice"`` held four positions
side by side in one pool (910 mASSET / 1,000 qBTC each,
reserves 3,640 / 4,000), so a padded spelling was a second
LP identity for the same party and a blank name was an LP
at all -- and ``"alice"`` could not remove the ``"alice "``
position, because ownership compares the raw string. The
neighbouring testnet deployer was checked in the same
probe: its symbols are judged by the AMM pool's fullmatch,
so no padded pool identity opens there. Owners are now
non-blank with no surrounding whitespace, exactly as
written, judged on add and on the ownership check behind
collect/remove -- the same rule as ``amm.py``'s provider
check. One new regression test fails on the pre-amendment
code and passes after; no existing test used a padded
owner.

Speed, measured this round on the shared VM: 20,000 hostile
padded adds, all accepted before (5.75 s, 20,000 positions
created), are now all refused in 0.39 s; ``simulate.py``
exit 0 in ~0.42 s wall with output byte-identical to the
pre-amendment run (SHA-256 071f3c27...). Reverified by the
integrator: the touched module and its consumers (AMM
ranges, AMM router, systemic halt, AMM, speed, simulate)
215/215 green; the full suite was NOT re-run this round
and no full-suite pass is claimed. Rust vault not re-run
(untouched). 20/20 unchanged. Mandatory label stands:
design/engine/simulations, not a product, adoption zero,
no live rollup or operators, real peg/stability unproven,
L1 backing not quantum-protected (qBTC protects
authorisation, never the L1 vault), price-only. Dated
readings 2027-01-17, 2027-03-17, 2027-06-17, executed by
the loop, not automatic in code.

**Maintenance amendment 18, 2027-01-02 (declared cap on the
tier router's split grid -- a caller-sized loop with no
ceiling).** The rotation probe moved to the AMM tier router
(``amm_router.py``), an area the identity and aggregate-cap
rounds had not covered: ``quote()`` judged ``split_steps``
only from below (minimum 2), and the pair-split search then
ran one leg-quote pair per step per tier pair. Reproduced
with numbers before the fix, on a three-tier book quoting
100,000: 20 steps in ~0.18 s, 200 in ~1.3 s, 2,000 in
~10.8 s and 20,000 in ~87.8 s -- linear in the caller's
number, with NO declared ceiling (``split_steps=10**9``
would run for hours), and every grid returning the same
best route (24,897 out, 2 legs): the extra fractions only
re-quote legs a coarser grid already priced. Uncapped is
not flexible, it is unbounded (the bulletin board's rule).
Fix: a declared ``MAX_SPLIT_STEPS = 100`` -- a 1%-of-size
grid, five times the default 20 -- judged in ``quote()``
before any leg is evaluated, so ``swap()``, which quotes
first and mutates only after, is covered by the same gate.
One new regression test fails on the pre-amendment code and
passes after (101, 20,000 and 10**9 steps all refused by
both quote and swap, pool state unchanged; exactly 100
still quotes).

Speed, measured this round on the shared VM: the hostile
grids are now refused in ~0.01 ms each (before: ~87.8 s at
20,000 steps and unbounded beyond); at the cap of 100 the
same book quotes in ~0.21 s with the identical best route
(24,897 out, 2 legs) the uncapped grids produced, and
``simulate.py`` exit 0 with output byte-identical to the
pre-amendment run (SHA-256 071f3c27...). Reverified by the
integrator: the touched module and its consumers (AMM
router, AMM ranges, systemic halt, AMM, speed, simulate)
216/216 green; the full suite was NOT re-run this round
and no full-suite pass is claimed. Rust vault not re-run
(untouched). 20/20 unchanged. Mandatory label stands:
design/engine/simulations, not a product, adoption zero,
no live rollup or operators, real peg/stability unproven,
L1 backing not quantum-protected (qBTC protects
authorisation, never the L1 vault), price-only. Dated
readings 2027-01-17, 2027-03-17, 2027-06-17, executed by
the loop, not automatic in code.

## 6. Who pays: complete fee ledger and honest comparison

Every mechanism names its payer. No yield appears from nowhere;
there is no stability fee and no hedge-provider fee because the
minter posts their own collateral, and the cost of capital is the
opportunity cost of locked bitcoin (WHITEPAPER.md §9.1).

| Line | Rate | Payer | Receiver |
|------|------|-------|----------|
| Mint | 0.10% | minter | 50% that class's insurance sub-fund, 50% treasury half |
| Redeem | 0.10% | redeemer | same split as mint |
| Treasury half | 0.05% of mint/redeem volume | (above) | 70% oracle operators, 20% sequencer/keeper infrastructure, 10% audit/reserve (DECISIONS §1) |
| AMM swap | 0.05% | trader | 80% LPs, 20% that class's insurance sub-fund |
| Perp open / voluntary close | 0.05% of notional, each side | each side | 100% that class's perp sub-fund; overflow above 7.5% sweeps to treasury; liquidation exempt; closing fee capped by released margin, exit never blocked |
| Liquidation keeper bonus | 1.00% of liquidated notional | liquidated position | keeper |
| Insurance seeding | 5% target per class (spot: of class supply; perp: of class open notional) | recorded seeders + fee share | the class sub-fund; no cap rise until the sub-fund holds 5% of the new cap |
| Insurance payout | up to what the sub-fund holds | class sub-fund | holders of that class only; residual is a holder haircut, stated, never socialised across classes |
| Operator bond | US$ 5,000 / 12,500 / 25,000 by secured cap, paid in BTC | operator | slashed 100% only for provable faults, to the affected asset's sub-fund |
| Listing bond | US$ 500 / 1,000 / 2,500 by class, in BTC | proposer | 50% refunded on listing, 50% after 90 clean days; slashed on fraud/spam |
| L1 / rollup transaction fees | real network cost; rollup target under US$ 0.01 | transactor | miners / sequencer |

Coverage arithmetic, in pairs so it cannot be oversold
(`simulate.py`): on US$ 1,000,000 supply with a full 5% fund
(US$ 50,000), a fall to CR 95% is covered exactly (haircut 0.0%);
a fall to CR 90% leaves a **5.0% residual holder haircut**. And
the 5% exists only if seeders actually post it and fees actually
accumulate — at guarded-launch volume the treasury half (0.05% of
volume) cannot pay 11 independent operators, so caps stay guarded
until volume covers costs. No subsidy is invented (DECISIONS §1e).

### Honest comparison rulers

- **Versus the incumbent exchange (fees):** R$ 10,000 round trip,
  illustrative 8 December 2026 — incumbent exchange fees R$ 6.50
  are **lower** than Mirror's R$ 10.00 (AMM) to R$ 20.00
  (mint/redeem). Mirror's case is 24/7 access, self-custody,
  ~2-second settlement and no broker, not the fee line; and an
  on-chain swap does not remove tax or reporting duties where you
  live. Not tax advice.
- **Versus buy-and-hold of the underlying:** the mirror holder
  forgoes all income. On the `simulate.py` vectors: R$ 10,000 of
  mPETR4 forgoes about R$ 966.39/year of distributions, mMXRF11
  about R$ 1,357.39/year, US$ 10,000 of mAAPL about US$ 30.22/year;
  mBOVA11 and mXAU forgo nothing (no distributions / no yield).
  Price-only tracking of a high-yield asset is a structurally
  worse hold than the asset itself, before fees.
- **Versus buy-and-hold of BTC:** minting locks 180–250% of the
  position in bitcoin. The minter keeps bitcoin exposure on the
  collateral and adds synthetic exposure on top; a bitcoin crash
  can liquidate the synthetic leg precisely when the collateral is
  worth least. Doing nothing (holding BTC) has no liquidation, no
  oracle, no operator and no code risk. Mirror must earn its place
  against that ruler, and in v1.0 it has not yet had the chance:
  no live market exists.

## 7. Post-v1.0 limits, dated readings, reopening triggers

These are limits, not blockers, and none is faked as elapsed
proof. Criteria are pre-registered here, before any observation,
so the goalposts cannot move afterwards.

| Limit | Pre-registered criterion | Reading dates | Reopening trigger |
|-------|--------------------------|---------------|-------------------|
| 30 clean days per asset | Per live testnet asset: 30 consecutive days, no insurance draw, no depeg >1% for >1 hour | Counted only from an asset's first live testnet day; existence checked 2027-01-17, 2027-03-17, 2027-06-17 | Any draw or depeg breach resets that asset's clock and reopens slices 8–10 for design review |
| Live testnet / operator set | 3 months of testnet operation, 7-of-11 threshold set of independent operators, no draw, no depeg >1% for >1 hour (ROADMAP Phase 2) | Same checkpoints; if no live network exists, the reading is recorded as "no network", not skipped | Operator collusion, missed-round rates above DECISIONS §1 thresholds, or a halt that blocks redemption reopens slices 7–8 |
| Peg / stability | Depeg measured against the settlement fix per class, fees included; mint/redeem arbitrage must close a >1% gap within 1 hour in live conditions | With each testnet reading above | Persistent gap beyond fees + 1% reopens slices 9 and 11 |
| Adoption | Real independent users and LPs, counted, not assumed; v1.0 adoption is zero | 2027-01-17, 2027-03-17, 2027-06-17 | Zero adoption at 2027-06-17 keeps this a published design, and any expansion needs a fresh owner decision |
| Independent audit + formal verification | 2 independent audits + formal verification of collateral, liquidation and payout formulas before any real BTC (ROADMAP hard gates) | Before any mainnet decision; status noted at each checkpoint | Any critical audit finding reopens the slice it touches until fixed and reverified |
| Perpetuals launch | Spot 6 clean months first; caps 2x A/B, 1x C | Only after the spot clock exists | Any spot insurance draw pauses the perp clock until a public post-mortem |
| Supply cap ladder | US$ 100k -> 1M -> 10M per asset, each step only on 6 clean months and the class sub-fund holding 5% of the new cap | Per asset, from its live start | Any insurance draw stops scaling for that asset until a public post-mortem |
| Quantum backing gap | L1 vaults remain Shor-exposed until Bitcoin adopts post-quantum addresses | Reviewed at each checkpoint against public Bitcoin development | A credibly demonstrated cryptographically relevant quantum computer triggers the narrow 72-hour qBTC pause policy and a vault migration review |
| Mainnet / real money | Separate express owner decision, after audits; never implied by v1.0 | No date | Not applicable — hard boundary |

Failure of a pre-registered criterion reopens design; it is never
explained away by redefining the criterion after the fact.

## 8. Consistency note

Checked 2026-12-17 across README.md, ROADMAP.md and V1_RULER.md:
20/20 at closure (18/20 before slices 19-20), 946 + 254 = 1,200 Python tests in 34 modules, 72 Rust
tests, Signet blocks 335285/335286, adversarial F1/F2 numbers
(US$ 289.71 -> 173.71; US$ 479.80 -> 409.80) and hidden-client
grades 6/7/4 agree everywhere they appear. Fixes made the same
day: quickstart build prerequisite for the shock demo (README.md,
prototype/README.md), cargo working directory, and README's
insurance wording corrected from a single fund to per-class
sub-funds. Slices 19/20 closed from the durable test
logs in the closure round.

## Disclaimer

Design and research code, not an investment offer and not
financial, legal or tax advice. mASSET and qBTC do not exist as
deployed tokens. Nothing here has been independently audited.
Numbers are simulations on stated assumptions or Signet test-coin
runs at demo size. Never send funds to any address claiming to be
mASSET or qBTC.
