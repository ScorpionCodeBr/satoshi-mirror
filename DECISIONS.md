# Satoshi Mirror — Decision council record (2026-12-15)

Design only. No mainnet, no real money, no custodied underlying, price-only
(no dividends, rents, coupons or interest), settlement in BTC/qBTC.
Each item below records a proponent, an adversary, and the consensus that
now governs the design. Parameters are implemented as pure, testable
functions in `prototype/decisions.py` and pinned by
`tests/test_decisions.py`. Emulation only: nothing here depends on physical
hardware, a supplier, a regulator, or any external actor.

## 1. Operator economics

- **Proponent:** Pay the 11 oracle operators from protocol fees, require a
  BTC bond, slash provable faults. No native token, no inflation: the
  collateral and the fee asset are BTC, so a governance token would add a
  second, endogenous risk asset (the exact failure the whitepaper rejects
  for collateral).
- **Adversary:** At guarded-launch volume the treasury half of the 0.10%
  mint/redeem fee (0.05% of volume) cannot pay 11 independent operators;
  a large bond centralizes the set to the wealthy; slashing for "bad
  prices" punishes honest disagreement and is not provable.
- **Consensus:** (a) Revenue split of the treasury half of mint/redeem
  fees: 70% oracle operators, 20% sequencer/keeper infrastructure, 10%
  audit/reserve. AMM fees keep their split (80% LPs, 20% insurance);
  keeper liquidation bonus stays 1.00% of liquidated notional.
  (b) Operator pay is pro-rata to *valid* rounds only: a round counts if
  the operator's report was inside the 1% median band and part of an
  accepted threshold attestation. Missing more than 10% of rounds in a
  month forfeits that month's pay; missing more than 25% triggers
  removal by resharing. (c) Bond is USD-denominated, paid in BTC at the
  TWAP, tiered by the total supply cap it secures: US$ 5,000 up to a
  US$ 100,000 cap, US$ 12,500 up to US$ 1,000,000, US$ 25,000 above.
  Testnet/emulation bond is a nominal 0.01 BTC. (d) Slashing only for
  provable faults — double-signing conflicting attestations for the same
  round, or signing an attestation that contradicts the operator's own
  published source data — 100% of bond, paid to the affected asset's
  insurance sub-fund. Honest outliers lose pay for the round, never bond.
  (e) Honest limit, stated not hidden: until fee volume covers operator
  costs, caps stay at the guarded level; the formula distributes revenue,
  it does not promise an income. No subsidy is invented.

## 2. Rollup

- **Proponent:** Build the dedicated Mirror Chain: 2-second blocks,
  batch settlement to L1 every 10 minutes, hybrid post-quantum accounts
  from genesis, hash-based (STARK/FRI) proofs only, forced exit to L1
  within 7 days, and the rollup holds accounting only — never user BTC.
- **Adversary:** A new chain is a new thing to secure; adopting an
  existing general-purpose rollup would be faster, and a dispute-based
  bridge design would avoid building a prover.
- **Consensus:** Dedicated Mirror Chain with hash-based proofs. Existing
  general-purpose rollups are rejected for this design because their
  proof systems and account layers are pairing/elliptic-curve based
  (Shor-exposed, QUANTUM_WRAP_SPEC.md §5.1) and their governance, fee
  market and upgrade path answer to someone else; retrofitting 3.3 kB
  post-quantum signatures is the hard part, not the easy part. A
  dispute-based bridge is rejected as the primary path because, as built
  today, that family verifies pairing-based proofs and cannot verify a
  post-quantum signature. Parameters: 2 s blocks, 10 min L1 batches,
  fees under US$ 0.01, forced-exit window 7 days, no admin key, no
  upgrade proxy. Sequencer rotates among bonded operators (§1); a
  censoring sequencer is bypassed by the forced exit, not trusted.
  Emulated sequencer/prover behaviour counts toward v1.0; a production
  prover, independent audit and any mainnet step are post-v1.0 limits
  requiring a separate express decision.

## 3. Leverage cap

- **Proponent:** 3x for Classes A/B and 2x for Class C (whitepaper §8
  draft): capital efficiency attracts volume, and the tiered CRs already
  scale margin by leverage.
- **Adversary:** The survival table (§3.4) shows even 1x Class A
  liquidates on a BTC −25% move; leverage divides the buffer, draws the
  insurance fund sooner, and gives the oracle less time to be right.
  Class C assets are volatile by definition.
- **Consensus:** Hard cap **2x for Classes A and B, 1x (no leverage) for
  Class C**, perpetuals only in Phase 3 after spot has 6 clean months.
  Required margin = notional × CR_target / leverage; liquidation when
  margin value reaches notional × CR_liquidation / leverage (Class A 2x:
  90% margin, 75% liquidation level; Class B 2x: 105% / 85%). Funding
  every 8 hours, longs and shorts. Raising any cap above 2x requires a
  new decision backed by a stress simulation against the §3.4 table and
  6 clean months of perpetual operation with the insurance sub-funds at
  target — it is not a parameter tweak.

## 4. Launch order of assets

- **Proponent:** Launch the three audiences at once: one US index, one
  US mega-cap, one B3 mega-cap (mSPY + mAAPL + mPETR4), then the FII
  proof (mMXRF11).
- **Adversary:** Three assets triple the oracle, fix and corporate-action
  surface on day one; the B3 leg adds market-hours, FX and a volatility
  watch flag (ASSET_REGISTRY.md §8) before the US leg is proven.
- **Consensus:** Same assets, sequenced by gate, not simultaneous.
  Wave 0 (Phase 1): mSPY alone. Wave 1: mAAPL, then mPETR4 — each only
  after the previous asset has 30 clean days (no insurance draw, no
  circuit-breaker halt beyond one session, sub-fund at its 5% target).
  Wave 2: mMXRF11 (price-only FII proof, Class B), then mXAU.
  Wave 3: mMSFT, mQQQ, mBOVA11, mVALE3, mITUB4, mEWZ, and mNVDA last of
  the first twelve (Class B on measured volatility). Every asset still
  needs its own oracle-diversity review and listing process (§7); the
  order is a risk sequence, not a promise of dates.

## 5. Insurance fund

- **Proponent:** One pooled fund (whitepaper v0.1 draft): deeper, simpler,
  and a shock in one asset is covered by fees from all.
- **Adversary:** Pooling socializes a Class C blow-up onto Class A
  holders and breaks the per-asset vault independence the architecture
  promises; per-class funds isolate classes but still mix assets.
- **Consensus:** **Per-class sub-funds, not one pooled fund** (owner
  decision 2026-12-16, confirming the council's separate-sub-funds
  direction at class granularity). Each asset class (A/B/C) has its own
  sub-fund targeting 5% of that class's aggregate synthetic supply,
  funded by that class's fee share (50% of its assets' mint/redeem
  fees, 20% of their AMM swap fees), and paying only that class's
  shortfalls — a Class C blow-up never draws on Class A holders.
  Supply caps for a class do not rise until its sub-fund holds 5% of
  the new class cap (seeding gate, per class). The gate is coded in
  `prototype/decisions.py` (`supply_cap_raise_allowed`, with
  `max_supported_cap_cents` as its exact inverse). Wired 2026-12-17
  in `prototype/mirror_chain.py`: per-class supply caps are enforced
  at mint (long and short; exactly at the cap mints, one cent over
  refuses with state unchanged), a finite cap rises only through
  `set_supply_cap` once the class sub-fund holds 5% of the new cap
  (valued at the caller's BTC price, floored to whole cents; 51
  mint/full-redeem cycles of US$ 100,000 credit US$ 5,100.00, seeding
  a US$ 102,000 cap and not one cent more), removing a cap is refused
  as a raise to infinity, and lowering a cap needs no seeding and
  forces no exit -- positions above a lowered or
  price-appreciated-over cap are grandfathered, exits never
  cap-blocked. Genesis caps are deployment parameters (a class left
  uncapped is an explicit emulation choice for the stress runs).
  The perp open-interest cap mirror wired 2026-12-17 in
  `prototype/perps.py` on the same terms: genesis per-class caps
  on matched open interest counted once, an open that would grow
  matched interest above the cap refused with state unchanged
  (unmatched interest grows nothing until matched, and the
  matching open is judged then; grandfathered interest above a
  lowered or price-appreciated-over cap blocks only growth, never
  exits or top-ups), a finite cap rising only through
  `set_oi_cap` once the class perp sub-fund -- never the spot
  book's -- holds 5% of the new cap (US$ 510.00 seeded supports
  US$ 10,200.00, not a cent more), cap removal refused. Overflow above 7.5% of
  class supply sweeps to the treasury split (§1) so the fund does not
  hoard. Wired 2026-12-16 in `prototype/mirror_chain.py`: each
  mint/redeem fee credit sweeps the excess above 7.5% of current
  class supply (open debt at last known prices, opening mint
  counted) to the treasury in exact qBTC; zero class supply
  sweeps nothing, the same dormant-book guard as the perp book
  (a zero ceiling would strip the cover and 5%-of-new-cap
  seeding reopening relies on); a permanently dead spot class
  is released by the spot wind-down/closure rule below.
  Price moves alone never sweep. If a class sub-fund is exhausted, the residual haircut is
  pro-rata among that class's holders only — transparent, pre-stated,
  never printed away. Any draw pauses scaling for that class until a
  public post-mortem. Coverage math is unchanged: at 95% class ratio
  the 5% fund covers exactly; at 90% the residual haircut is 5%.
- **Spot vs perp sharing (tribunal, 2026-12-16; closes the open
  question recorded in `prototype/criterion_run.py` and WHITEPAPER.md
  §8): separate sub-funds per book and class — six in all (spot
  A/B/C, perp A/B/C), no cross-draw in either direction.** Spot
  targets 5% of class supply; perp targets 5% of class open
  notional (matched open interest counted once, as `perp_run.py`
  seeds it), and a perp open-interest cap rises only once the perp
  sub-fund holds 5% of the new cap, mirroring the spot seeding gate
  (`book_cap_raise_allowed`, `insurance_draw_from_subfunds` in
  `prototype/decisions.py`). Alternatives weighed: (a) one shared
  sub-fund per class — capital-efficient only as diversification,
  since a combined 5%-of-supply-plus-notional target locks the same
  total as the separate pair, and the diversification is weakest in
  the tail that matters: on the shared price path the same crash
  hits both books at once, and the measured gaps are large against
  either fund (perp fault injection, mSPY +150% in one bucket: the
  short's ~US$ 60,448 shortfall on US$ 100,000 notional exhausts the
  whole US$ 20,056 class A perp sub-fund and still haircuts
  ~US$ 40,393; spot Class A at BTC −50% / asset +10% gaps to 81.8%
  CR, an 18.2%-of-supply shortfall against a 5% fund). Sharing
  would let the later, leveraged book (Phase 4, after 6 clean spot
  months, with no decided perp fee stream to replenish what it
  draws) spend cover that spot holders' fees built and that spot
  holders never consented to risk — the same socialisation the
  per-class decision rejected between classes. (b) Separate with
  capped cross-draw from the donor's overflow only — bounded, since
  the donor never falls below target, but the most it can ever move
  is the 2.5% of supply between the 5% target and the 7.5% overflow
  sweep, small against the 18–60% tail shortfalls above, while
  adding coupling and audit surface between books. Rejected for
  v1.0; revisitable only after a decided perp fee and clean perp
  history, by a new decision. Residual haircuts stay where the
  loss was booked: spot holders of that class, or the perp winning
  side of that class — never the other book. Forwards/options keep
  no insurance fund at all (fully collateralised, §8).
- **Perp sub-fund replenishment (tribunal, 2026-12-16; closes the
  open question left by the spot/perp separation above): a 0.05%
  fee on opening and on voluntary closing notional, each side
  paying its own, credited in full to that class's perp sub-fund**
  (overflow above 7.5% of class open notional sweeps to the
  treasury split as with spot; liquidation is exempt — the 1%
  keeper bonus already prices that exit; the closing fee is taken
  from released margin, capped by the margin that exists with the
  remainder forgiven, so exit is never blocked and the fee never
  creates a shortfall). The rate matches the AMM swap fee, so no
  book is the cheap way around another. Numbers: one full turnover
  of matched open interest (both sides open and close) credits
  0.20% of that notional — US$ 200 on US$ 100,000 — so refilling a
  fully drawn 5% target takes 25 turnovers at constant open
  interest (`perp_fee_cents`, `perp_turnovers_to_refill` in
  `prototype/decisions.py`, wired into `prototype/perps.py`).
  The overflow sweep is wired in the same place: each fee credit
  sweeps that class's excess above 7.5% of its current matched
  open notional (counted once) to the tracked treasury
  (`book_insurance_overflow_cents`), capped at the class's
  cumulative credited fees less prior sweeps so seeded principal
  is never swept — without the cap, the first pair to open in a
  multi-symbol class would sweep seed posted for symbols not yet
  open. Zero matched open notional sweeps nothing: a zero
  ceiling would strip the dormant book's cover and cap seeding
  before reopening, so the sweep resumes against the
  then-current matched notional on the next fee credit; a
  permanently closed book strands its sub-fund until a wind-down
  rule is decided. Seeding, liquidation, funding and price moves
  never trigger a sweep, and a sweep never blocks opening,
  closing or liquidation.
  Alternatives weighed: (a) skimming a share of funding — rejected:
  funding is the peg mechanism, paid peer-to-peer by premium sign;
  a skim taxes whichever side the premium already charges, is zero
  exactly when the peg is perfect, and makes refill depend on
  mispricing. (b) A flat levy per 8 hours on open notional —
  rejected: it charges passive holders for time, interacts with
  liquidation levels, and punishes the long-held hedge the book
  exists for. (c) Confiscating liquidation surplus beyond the
  keeper bonus — rejected: margin above the bonus is the owner's,
  and taking it would punish topping up. (d) Splitting the fee
  50/50 with the treasury as mint/redeem does — rejected for the
  perp book: it doubles refill to 50 turnovers to pay operators
  from a book whose first duty is its own cover; operators are
  paid from spot fees and from perp overflow sweeps. Honest limit:
  25 turnovers is a formula, not a schedule — turnover frequency
  is market behaviour, a drawn sub-fund may stay below target for
  a long time in a quiet book, and the open-interest cap gate
  (no cap rise until the sub-fund holds 5% of the new cap) is
  what bounds the risk meanwhile.
- **Perp sub-fund wind-down (tribunal 2026-12-16, three votes,
  unanimous on the core; closes the stranded-sub-fund limit
  above): after 4,320 hours (180 days) with no open position
  in the class, anyone may sweep only the unconsumed fee layer
  to the treasury split; seeded principal is never swept for
  dormancy.** Numbers (US$ 100,000 matched notional, US$ 5,000
  seed at the 5% target, 25 turnovers crediting US$ 5,000 of
  fees of which US$ 2,500 already swept as overflow): wind-down
  sweeps the remaining US$ 2,500 fee layer and leaves the
  US$ 5,000 seed, so the class reopens supporting the same
  US$ 100,000 cap under the seeding gate. Sweeping everything
  was rejected 3-0: the seeder is not identified in the old
  code, so taking principal would confiscate up to 3x the fee
  layer, pay operators 70% of it for letting the book die, and
  make reopening need a fresh seed the gate cannot bootstrap
  from fees alone (25 turnovers at a cap of zero). Never
  sweeping was rejected 3-0: fee income of a dead book is
  exactly the hoarding the 7.5% overflow rule exists to
  release. Accounting correction the tribunal required, now
  coded: the fee layer is tracked explicitly
  (`_fee_balance` in `prototype/perps.py`) -- credits add,
  sweeps subtract, and an insurance draw consumes the fee
  layer before principal -- because fees-minus-sweeps
  overstates what remains after a draw (seed 5,000 + fees 400
  - draw 5,200 leaves 200, not 400 of sweepable fees); the
  in-life overflow sweep cap uses the same layer. The sweep is
  in qBTC with no price input, so no oracle print can enlarge
  it; a class that never opened, is live, or emptied without a
  recorded hour cannot prove dormancy and is refused;
  reopening resets the clock. Dissents recorded: two votes
  would let a dust position (aggregate entry notional under
  US$ 100-1,000) not block dormancy, and one would also retain
  a reserve of 5% of peak matched notional (protecting
  reopening cover when seed was partial and fees filled the
  target); the adopted rule keeps zero-open-positions for
  safety and simplicity -- a dust holder blocking the sweep
  captures nothing, since principal is never swept and the
  fee layer goes to the treasury, not to whoever closes.
  Principal itself moves only under a formal class closure,
  never dormancy: seeders are now recorded prospectively
  (`seed_ledger`) so that act can return principal pro-rata;
  the closure act itself is modelled in the bullet below and
  legacy unrecorded seed stays put -- a named limit bounded
  to principal, with the fee layer released.
- **Formal perp class closure (tribunal 2026-12-16; closes the
  unmodelled-closure limit above): the same provable
  4,320-hour dormancy as wind-down, then the fee layer sweeps
  to the treasury and the remaining principal returns
  pro-rata to the seeders recorded in `seed_ledger`; closure
  is terminal and idempotent.** Numbers: seeders posting
  US$ 3,000 + US$ 2,000 with US$ 5.00 of unconsumed fees
  standing receive exactly US$ 3,000 and US$ 2,000, the
  US$ 5.00 sweeping as in wind-down; after a draw that ate
  US$ 190.00 into a US$ 400.00 principal (US$ 300 recorded,
  US$ 100 legacy), the recorded seeder receives
  US$ 210.00 x 3/4 = US$ 157.50 -- principal losses are
  shared in proportion to seed posted, never made whole from
  another class, book or future fees, and nobody receives
  more than the class still holds. The legacy unrecorded
  share (US$ 52.50 in that example) stays locked in the
  sub-fund: sweeping it to the treasury was rejected on the
  same ground as sweep-everything wind-down (operators paid
  70% of someone else's principal for the book's death), and
  paying it to recorded seeders was rejected as a windfall
  beyond their share. Requiring the wind-down dormancy proof
  -- rather than a bare governance call -- means closure can
  never strip cover from a live book or strand an open
  position; a class that must die while live first empties
  through close/liquidation, then waits out the same clock
  (the emergency fast-close and closure-governance limits
  this left are closed by the emergency-closure bullet
  below). A closed class
  refuses new opens and new seed permanently, so returned
  principal cannot be re-pledged into a zombie book, and a
  second closure pays nothing again (`close_class` in
  `prototype/perps.py`).
- **Spot sub-fund wind-down and formal closure (tribunal
  2026-12-16; closes the stranded-spot-sub-fund limit above,
  mirroring the perp sequence): the same provable 4,320-hour
  dormancy, then the sub-fund sweeps to the treasury split;
  formal closure on the same proof is terminal.** The spot
  engine takes no seeded principal -- its sub-fund is fee
  income only (50% of mint/redeem fees) -- so the whole
  remaining balance is the fee layer: sweeping it confiscates
  nothing owed to a seeder, which is exactly the ground on
  which sweep-everything was rejected for the perp book.
  Numbers: one US$ 10,000 mint/full-redeem cycle credits
  US$ 10.00 to the sub-fund; wind-down at empty-hour + 4,320
  sweeps that US$ 10.00 (treasury then holds US$ 20.00 with its
  fee halves), is idempotent, and the class may reopen --
  restarting its sub-fund from zero, with the seeding gate
  bounding its supply cap until fees rebuild cover (honest
  limit: at 0.05% of mint volume to the sub-fund, rebuilding
  a 5% target takes 100x the capped supply in mint volume, so
  a reopened class scales slowly by design). Retaining a
  reserve for reopening was rejected: with no principal to
  protect it would re-strand fee income the overflow rule
  exists to release, and the cap gate already bounds the risk
  of a thin sub-fund. Dormancy must be provable from recorded
  logical hours (optional ``hour`` on mint/redeem/liquidate);
  a class that never opened, is live, or emptied without a
  recorded hour is refused, and reopening resets the clock.
  ``close_class`` sweeps identically and then refuses new
  mints (long and short) permanently; a second closure pays
  nothing (`wind_down` / `close_class` in
  `prototype/mirror_chain.py`).
- **Emergency closure of a live class/symbol (tribunal
  2026-12-16, three votes, unanimous on the core; closes the
  emergency fast-close and closure-governance limits above):
  9-of-11 operators, a qualifying trigger (`oracle_dead`,
  `asset_delisted`, `listing_fraud`) and an anchored evidence
  hash declare terminal settlement mode.** Scope follows the
  trigger: symbol-scoped when the failure is the symbol's (one
  delisting must not kill its whole tier -- healthy tier-mates
  keep minting/opening), class-wide for class-wide failure.
  New mints/opens in scope halt permanently; redeem, perp
  close, top-up, liquidation and forced exit never halt;
  perp funding halts in scope so a stale premium cannot bleed
  margin 8-hourly; nothing is force-settled at a print -- the
  print is exactly what died or lied (a 20% stale print on a
  US$ 1M book would transfer ~US$ 200,000 between sides,
  dwarfing any fee layer). A class-wide declaration also
  freezes the overflow sweep during runoff (fund at the 7.5%
  ceiling, half the book redeems: unfrozen, ~US$ 3,750 of a
  US$ 7,500 fund on US$ 100,000 supply would sweep ahead of
  the remaining holders, raising their haircut in the
  documented 18.2% gap from 3.2% to 10.7%) and refuses new
  seed; once the book is empty, `close_class` runs
  immediately -- the declaration substitutes for the 4,320h
  dormancy wait, never for emptiness, so live cover still
  cannot be stripped and the sweep/principal return happen
  last, after draws. Threshold: 9, not the pause trigger's 7
  -- closure is irreversible with no resume, so it sits at
  the pause extend/resume bar; 7-of-11 would make killing a
  class permanently easier than resuming a 72-hour pause.
  Operators barely profit from declaring: the sweep is the
  fee layer only, split 70/20/10 (US$ 2,500 on US$ 100,000
  matched perp notional pays all 11 operators ~US$ 1,750
  combined against US$ 5,000-25,000 bonds each), principal
  returns to seeders, and declaring forfeits the ongoing fee
  stream. Rejected: 7-of-11 (above); permissionless
  oracle-staleness trigger (staleness is attacker-influenceable
  and normal over weekends/holidays, and delisting/fraud are
  not on-chain provable -- a 90-day staleness fallback if
  operators themselves die was proposed and is recorded, not
  adopted); forced settlement after a grace period (above);
  status quo (a dead/fraudulent class keeps minting to new
  entrants, diluting existing cover -- another US$ 100,000
  minted against a US$ 5,000 fund halves cover to 2.5% -- and
  seeder principal sits locked 180 days after emptying).
  Dissents recorded: a reversible 7-of-11 asset-scoped halt
  as stage one (the global pause already halts minting at 7
  while a closure vote assembles); forced settlement for
  delisting at an official final price only. Honest limits:
  the declaration is irreversible and its announcement can be
  self-fulfilling; triggers are attestations the evidence
  hash makes auditable, not true; 9-of-11 assumes operator
  independence. Coded in `prototype/decisions.py`
  (`closure_decision`) and both engines
  (`declare_emergency_closure` in `prototype/mirror_chain.py`
  and `prototype/perps.py`).
- **Dust-tail reserve (tribunal 2026-12-16, adopting the
  emergency-closure round's recorded dissent as the next named
  slice): after 4,320 hours in class-wide settlement, an
  aggregate remaining tail of at most US$ 1,000 -- spot debt
  at last known prices, perp gross notional likewise -- no
  longer strands the whole sub-fund behind a dust or lost-key
  position.** Formal closure then retains 100% of that tail
  in qBTC (converted at the closure BTC price, capped by what
  the sub-fund holds) as a reserve claimable indefinitely:
  only the excess distributes (spot fee layer to the treasury;
  perp fee layer above the reserve to the treasury, principal
  above the reserve pro-rata to seeders -- neither operators
  nor seeders are paid ahead of the dust claim), dust redeem /
  perp close / liquidation never halt and draws still pay from
  the reserve, and once the book finally empties a further
  `close_class` releases the unspent reserve the same way
  (dust exit fees booked meanwhile join it). Numbers: spot
  US$ 10 dust debt against a 1,075-cent sub-fund retains
  1,000 cents and sweeps 75; perp US$ 800 gross dust notional
  against US$ 5,000 seeded retains US$ 800 and returns
  US$ 4,200 principal 60/40, releasing the US$ 800 (plus
  US$ 0.40 of dust closing fees) when the tail exits. Above
  the cap, before the wait, symbol-scoped only, or with no
  recorded declaration hour, closure still requires an empty
  book -- a declaration without an hour proves no wait until
  re-declared with one (first recorded hour wins, so the wait
  cannot be backdated). Rejected: retaining only the 5%
  target share of the tail (a gap draw on a lost-key position
  can reach the whole debt; 100% costs at most US$ 1,000 of
  delayed distribution); sweeping everything and letting dust
  claim against the treasury (recreates the confiscation the
  wind-down rules rejected). Honest limits: the tail measure
  uses last known prices, so a dead oracle's print can
  understate it, and the reserve conversion uses the closure
  BTC print -- the US$ 1,000 cap and 100% retention bound
  both, neither is eliminated; a tail that never exits keeps
  at most its reserve locked, which is the point. Coded in
  both engines (`close_class(..., btc_usd_cents=...)` in
  `prototype/mirror_chain.py` and `prototype/perps.py`,
  parameters in `prototype/decisions.py`).

- **Reversible asset halt, stage one (tribunal 2026-12-16,
  adopting the emergency-closure round's recorded dissent):
  7-of-11 operators, a qualifying trigger (the closure
  triggers) and an anchored evidence hash halt one symbol --
  spot mints (long and short), perp opens and perp funding --
  for 72 logical hours while a 9-of-11 closure vote
  assembles.** The gap it closes: before it, the only 7-of-11
  instrument was the section 6 global pause, so stopping one
  fraudulent or dead-oracle symbol from minting to new
  entrants meant halting every asset's minting, and the only
  symbol-scoped instrument was irreversible closure at 9.
  Scope is the symbol only: tier-mates keep minting/opening,
  redeem, perp close, top-up, liquidation and forced exit
  never halt, and nothing is force-settled. Reversibility is
  symmetric: the same 7-of-11 lifts it early (a false alarm
  must not need a higher bar to undo than to declare, unlike
  the quantum pause whose resume bar is 9), expiry is
  automatic at 72 hours with no vote, and at most two
  extensions with renewed evidence are allowed -- 216 hours
  per episode at most, with a re-halt inside the 72-hour
  cooldown after expiry or a lift counting as an extension,
  so 7 operators can never keep a symbol halted indefinitely
  by re-declaring: past the cap the choice is 9-of-11 closure
  or the halt lapses. Numbers: declared at hour 100, the halt
  runs to 172, extensions to 244 and 316, a third declaration
  at 250 or a cooldown re-halt at 350 is refused, and a fresh
  episode may start at 388. Rejected: resume at 9 (above);
  unlimited 7-of-11 extensions (a permanent censorship switch
  at the lower bar); class-scoped stage one (the global pause
  already covers the all-mint case, and halting healthy
  tier-mates is the harm being removed); halting exits or
  funding-free perp opens (funding halts with opens, as in
  settlement, so a stale premium cannot bleed margin while
  the symbol is suspect). Honest limits: triggers are
  attestations the evidence hash makes auditable, not true;
  a mint call without a logical hour cannot prove expiry and
  fails closed for that symbol only; the halt buys vote time,
  it does not repair a dead oracle. Coded in
  `prototype/decisions.py` (`asset_halt_transition` /
  `asset_halt_lift`) and both engines
  (`declare_asset_halt` / `lift_asset_halt`).

- **Oracle-staleness fallback (tribunal 2026-12-16, adopting
  the emergency-closure round's remaining recorded dissent):
  after 90 days (2,160 logical hours) with no verified oracle
  print recorded for a symbol, anyone may declare that symbol
  in staleness settlement -- spot mints, perp opens and perp
  funding halt, exits never halt, nothing is force-settled or
  distributed.** The operators themselves may be the dead
  part, so no vote can be required; that is the gap the 7-of-11
  halt and 9-of-11 closure cannot cover. Narrower than the
  permissionless trigger rejected above, which is why it is
  now safe to adopt: symbol-scoped only (tier-mates keep
  going), no fund moves and no class closes, and a fresh
  verified print lifts it automatically -- so censoring an
  oracle for 90 days cannot kill a class or confiscate cover,
  it only stops new activity against a dead print, which is
  the protection holders need. Caller-supplied prices in
  mint/open/redeem/close never reset the clock (minting on a
  stale print must not prove its own freshness); only the
  oracle layer's verified-print ingestion does, prints must
  move forward, and no recorded print proves nothing --
  unknown is not stale. A fresh print never lifts a 9-of-11
  emergency settlement or a 7-of-11 halt. Numbers: last print
  at hour 100, declaration refused at 2,259, accepted at
  2,260, lifted by a print at 2,263. Rejected: irreversible
  staleness closure (censorship would become a kill switch);
  class-wide scope (one dead feed must not halt its tier);
  counting caller prices as prints (above). Honest limits:
  `record_oracle_print` models verified quorum ingestion --
  attestation and freshness gates live in the oracle layer,
  and a replayed print that passed them would lift the
  settlement until re-declared; the fallback stops new
  activity, it does not repair a dead oracle or settle the
  book. Coded in `prototype/decisions.py`
  (`oracle_staleness_decision`) and both engines
  (`record_oracle_print` /
  `declare_oracle_staleness_settlement`). No recorded dissent
  from the emergency-closure round remains open.

## 6. qBTC emergency pause

- **Proponent:** Give the operator set a pause switch for a quantum
  emergency: stop new qBTC minting before backing can be stolen.
- **Adversary:** A pause switch is a censorship switch; a false or
  manufactured trigger could trap users, and a pause cannot un-steal
  bitcoin already locked (the L1 backing gap is real).
- **Consensus:** A narrow, time-boxed, exit-preserving pause.
  Triggers (any one): (a) a reproducible public demonstration breaking
  the elliptic-curve signature scheme used by the L1 vaults, attested
  by 7-of-11 operators with the evidence hash anchored on L1; (b) an
  unexplained spend from a vault; (c) a demonstrated forgery against
  the post-quantum signature parameters in use. Effect: new qBTC mint
  and new mASSET mint halt; **redeem, burn, top-up, liquidation and
  forced exit never halt** for a pause. Duration: 72 hours automatic;
  extension requires 9-of-11 plus renewed anchored evidence, in 72-hour
  increments. Resume requires 9-of-11. No single operator, and no
  company, can pause or extend alone. The pause buys migration time; it
  does not claim to protect already-exposed backing, and migration
  policy stays as in QUANTUM_WRAP_SPEC.md §6.

## 7. Listing bond

- **Proponent:** Flat 0.01 BTC bond (whitepaper draft): simple, and
  slashing deters spam and fraudulent proposals.
- **Adversary:** A BTC-denominated bond doubles in cost when BTC doubles;
  flat size over-charges a liquid Class A proposal and under-charges a
  risky Class C one; a full slash for an incomplete proposal punishes
  small communities, not fraudsters.
- **Consensus:** USD-denominated, class-tiered, paid in BTC at the TWAP:
  Class A US$ 500, Class B US$ 1,000, Class C US$ 2,500. The bond may be
  crowdfunded by multiple contributors, refunded pro-rata: 50% on
  listing, 50% after 90 clean days. Slash: 100% for fraud (fake ticker,
  fabricated volume or sources), 25% for spam/incomplete proposals that
  fail the challenge period, 0% for a good-faith proposal that simply
  does not list. A challenger posts 10% of the listing bond, returned if
  the challenge succeeds and paid to the proposer if it fails, so
  griefing is not free. The 7-day challenge period and oracle-diversity
  review are unchanged.

### Addendum (2026-12-17, internal tribunal): who adjudicates

- **Proponent:** The listing flow settled escrow given a verdict,
  but who decides fraud vs spam vs good faith was an open
  governance question. Let the 11 operators judge, reusing the
  thresholds the design already trusts.
- **Adversary:** Operators judging listings they may profit from
  is a conflict; a low bar lets 7 operators confiscate a bond;
  a high bar or silent operators trap the bond forever; a
  token-holder vote is impossible (no native token, section 1)
  and a bonded external jury is a new actor with no bond at
  stake in this system.
- **Consensus:** Operators judge, conflicted operators (bond
  contributor or challenger on that proposal) are recused and
  a ballot naming one is refused whole. Thresholds are absolute
  of 11, so recusal never lowers the bar: **fraud 9-of-11**
  (100% slash is irreversible confiscation, the emergency-
  closure bar), **spam/incomplete 7-of-11** (25% slash, the
  reversible-halt bar), both requiring an anchored evidence
  hash. No verdict within **14 days** of the challenge close
  defaults to **no slash**: the asset lists if its diversity
  review is done, else good-faith no-list, and failed challenge
  bonds pay the proposer as before. Silence can delay a listing
  by at most 14 days; it can never slash or trap a bond. An
  unchallenged proposal can still be slashed on anchored proof
  -- no challenger is needed for the operators to act. Numbers:
  a Class B fraud verdict confiscates US$ 1,000 only with 9
  named operators and evidence; 8 fraud votes plus 3 recusals
  confiscate nothing. Rejected: flat 7-of-11 for fraud (7
  operators could confiscate on a contested reading), unanimity
  (one holdout shields fraud), external jury (unbonded new
  actor). Honest limits: votes are named inputs in emulation,
  not verified operator signatures; evidence truth is attested,
  not proven, exactly as in sections 5-6. Coded in
  `prototype/decisions.py` (`listing_adjudication_decision`)
  and `prototype/listing.py` (`Proposal.adjudicate`).
