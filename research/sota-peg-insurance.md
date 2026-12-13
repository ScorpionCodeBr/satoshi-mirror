# Synthetic peg + insurance fund: state of the art (December 2026)

Research note for Satoshi Mirror (Design v0.1). Written 2026-12-11.
Local only; no real money, no mainnet, no real trading.

## The two defects this research addresses

From the project's adversarial review of 2026-12-09 (local, not pushed):

- **C1 — the peg has no counterparty.** WHITEPAPER §7.1 claims redemption is
  the guarantee that makes the peg real, but vaults are per-minter and the
  design never says whose collateral pays a third-party redeemer. Two
  readings exist and each breaks a core claim: (Reading 1) redemption draws
  pro-rata from all vaults of that asset, so a minter's collateral ratio
  falls when other people redeem; (Reading 2) only the minter can redeem
  their own position, so an AMM buyer cannot redeem at all and the arbitrage
  bound does not exist.
- **C2 — the insurance fund cannot be seeded from the stated fees.** The
  target is 5% of supply, funded by 50% of mint/redeem fees (0.05% of
  minted value per mint) and 20% of AMM swap fees (0.01% of swap volume).
  Seeding 5% of supply from mint fees alone requires cumulative mint volume
  of **100x supply** (US$ 100,000,000 of mints for a US$ 50,000 fund on
  US$ 1,000,000 supply). No other seeding source is specified anywhere.
  The §10.2 hard gate ("supply caps do not rise until the fund holds its
  5% target for the new cap") therefore has exactly two futures: no cap
  ever rises, or the gate is ignored and the fund launches underfunded.
- **The unstated worst case.** The §3.4 simultaneous shock (BTC −50%,
  asset +10%) takes a Class A position to **81.82%** collateralization —
  a shortfall of 18.18% of supply, of which the 5% fund covers 5 points
  and holders eat a **13.18% haircut**. The worked examples in §10.2 show
  only CR 95% (haircut 0%) and CR 90% (haircut 5.0%). The Class A worst
  case is nearly three times the second example and is never stated.
  (Class B's worst case is 95.45%, fully covered; Class C never goes under
  100% in that scenario. The gap is a Class A and generic-200% problem —
  i.e. the launch classes.)

This note answers: how do live protocols solve (a) redemption accounting
and (b) fund seeding, and what should Satoshi Mirror adopt?

---

## 1. State of the art, December 2026

### 1.1 Redemption accounting: who pays the redeemer

There are only three patterns in production. Every live system uses one
of them, and the choice determines whether the peg claim is real.

**Pattern A — the redeemer is paid out of the borrower's own position
(Liquity v1/v2).** A redemption burns the stablecoin and takes collateral
from specific borrowers' troves: in v1, lowest collateral ratio first;
in v2, lowest *interest rate* first within each collateral branch, with
the redemption split across branches by "outside debt" (branch debt minus
that branch's Stability Pool deposits). Crucially, a redemption reduces
the affected borrower's debt *and* collateral together, so the borrower
loses exposure but is not pushed toward liquidation by someone else's
redemption — the redemption is a forced partial close at face value, not
a raid on collateral alone. (Liquity v2 went live on Ethereum mainnet
19 May 2025; redemption routing and the outside-debt split are described
in the v2 documentation and independent deep dives, e.g. Leviathan News,
"Liquity, Explained", and the v2 whitepaper rev. 0.3, November 2024.)
The Stability Pool is a separate mechanism: BOLD depositors' funds cancel
a liquidated trove's debt in exchange for its collateral at a discount
(up to ~5% liquidation gain). Liquidation and redemption are different
operations with different counterparties, and the design says so.

**Pattern B — the redeemer is paid out of a global debt pool
(Synthetix v2, and v3 pools).** Every staker owes a pro-rata share of the
*global* debt pool, not the specific synths they minted. A redeemer (or a
staker buying back cheap sUSD to burn) is paid out of the shared pool, so
there is no "whose vault" question at all — but the cost is that every
staker is the collective counterparty to every holder. Synthetix's own
history is the cautionary case for this pattern: the peg was defended for
years by the *personal* incentive — each staker carried their own debt,
so a staker bought sUSD below $1 and burned it to close their own
position at a discount. SIP-420 (2025) moved nearly all individual debt
into a single protocol-owned "420 Pool" at a 200% issuance ratio (down
from ~750%) with a "debt jubilee" forgiving historical debt over 12
months. Debt stopped being personal, the repeg incentive died, sUSD slid
to ~$0.664 in April 2025 and to an all-time low near $0.21 in August
2025. Demand-side repairs (420-pool lockups, a ratcheting staking
requirement, fee-funded buybacks, $2M of Treasury buying) got it back to
~$0.96 but never durably to $1.00. In June 2026 Synthetix passed SIP-423
and retired legacy sUSD outright: the token was frozen, a holder snapshot
taken, and holders repaid in vested SNX at 4 SNX per sUSD. The lesson is
sharp and directly relevant: **a pooled redemption backstop works only
while someone's own balance sheet is at stake; socialize the debt
without a personal redemption obligation and the peg dies, even with no
hack and no insolvency.** Synthetix V3's other lesson is isolation: when
a V3 pool became under-collateralized, the pool auto-froze and halted
withdrawals, quarantining the loss to that pool's LPs — but remediation
then required a manual, multi-step governance process (Spartan Council
recapitalization/socialization plan), leaving LPs in limbo.

**Pattern C — there is no redeemer; the pool itself is the counterparty
(GMX, Hyperliquid).** GMX has no traditional insurance fund and no
redemption: traders open positions against the GLP/GM pool, the pool
takes the opposite side, and bad debt is absorbed by the pool as negative
PnL to LPs. Solvency then depends entirely on timely keeper
liquidations and on governance-set exposure caps (max open interest,
position caps, fee curves). Hyperliquid is the same shape with a named
backstop: the HLP vault (~$150M, public API data 12 Nov 2026) inherits
liquidated positions the order book cannot close, and earns
market-making spread, liquidation inheritances, 1% of fees, and lending
yield. In March 2025 an inherited position cost HLP ~$4M in one day, and
validators later voted to delist the market and switch on an ADL
liquidator loss cap. On 3 December 2026, during a $2.19B liquidation
cascade, HLP backstop vaults absorbed only $34.6M — 1.5% of the Bitcoin
flow — because the live order book took the rest. The pattern works, but
only because the backstop is a large, yield-earning, *pre-funded* pool,
not a fee trickle.

**The closest historical analogue — Mirror Protocol (Terra, 2020–2022) —
used per-minter CDPs (Reading 2).** A user locked UST/LUNA collateral
and minted mAssets against their own position; only the minter could burn
to unlock their own collateral. The AMM peg relied on minters
arbitraging, not on third-party redemption. When UST de-pegged in May
2022 the collateral base died with it, and a separate $90M oracle
exploit (a LUNA/LUNA Classic price misconfiguration, undetected from
October 2021 to May 2022) finished the protocol. Mirror is a double
warning for Satoshi Mirror: per-minter CDPs plus a collateral asset
correlated with the system itself, plus oracle failure, equals total
loss. (Note the irony: Satoshi Mirror's ticker scheme `mASSET` and its
synthetic-stocks premise consciously echo Mirror; the design must not
echo its accounting gap.)

**Summary of Pattern A vs B vs C for Mirror.** Pattern A (Liquity) is
the only production design in which a third-party redeemer is paid from
identifiable positions *without* socializing the loss onto uninvolved
parties: the redemption is a forced partial close of the cheapest
positions, debt and collateral together. Pattern B (Synthetix) answers
"whose collateral" with "everyone's", which works only while the
redemption incentive is personal. Pattern C (GMX/Hyperliquid) avoids the
question by having no redemption at all — the pool eats the loss — which
requires a large pre-funded backstop and means LPs, not a fund, are the
insurance.

### 1.2 Insurance-fund seeding: where the capital comes from

No live protocol seeds a 5%-of-supply fund from 0.05%-of-mint fees.
Every funded backstop in production is seeded by one (or more) of four
mechanisms, all of which put capital in *before* the risk grows:

1. **A genesis allocation / treasury grant.** Ethena's Reserve Fund
   (the USDe insurance fund) was seeded by direct transfers, not by a
   fee drip: the sUSDe Payout Fund sent it $35,665,296.40 in 20 transfers
   from 2 February to 12 December 2024, and a second Safe plus two other
   addresses sent $23,240,242.66. As of 12 October 2026 the fund held
   $62,096,266.02 — 1.31% of USDe supply (4.749B USDe) — 85.85% of it in
   USDtb (Ethena's own BlackRock-BUIDL-backed stablecoin) held directly
   and through a Curve pool. No asset arrived after 3 November 2025.
   (On-chain review by ethenadash.com, 12 October 2026.) Note the scale:
   even Ethena, the largest synthetic-dollar issuer, runs at ~1.3%
   coverage, not 5% — and its own V1 stress test said the fund depletes
   in ~33 days at a sustained −10% funding rate on $6.5B supply.
   In February 2026 Ethena changed the methodology (V2) to a 24-hour
   unwind horizon, cutting the required reserve to $17–23M and
   reclassifying the $62M fund as "oversized" (9x the requirement) —
   which in practice ended further contributions. The ENA fee switch,
   activated after late-2025 prerequisites were met, now diverts part of
   protocol revenue away from the reserve fund to staked ENA holders.
   **Lesson: a fee-funded reserve is pro-cyclical and governance will
   cap it the moment the methodology allows; the fund's size is a
   political choice, not a mathematical one.**
2. **A share of ongoing revenue large enough to matter.** Binance's
   SAFU takes 10% of trading fees (and held ~6,230 BTC as of early
   2026). dYdX v4 directs 100% of liquidation fees into its on-chain
   insurance fund. MakerDAO's Surplus Buffer accumulates from stability
   fees (borrower interest) plus liquidation penalties — i.e. a
   *recurring* revenue stream proportional to outstanding debt, not a
   one-off mint fee. The buffer absorbs liquidation shortfalls first;
   only if it is exhausted does the protocol mint MKR/SKY in debt
   auctions (diluting token holders). The buffer target is a
   governance-set parameter, and the sizing rule used by risk teams is
   explicit: **the buffer must absorb the largest plausible single-event
   loss** (largest single vault / correlated cluster), not an arbitrary
   percentage of supply. Sky's buffer was ~$80M in mid-2026 reporting.
   **Lesson: seeding works when the funding rate is a percentage of
   outstanding debt per unit of time (interest), not a percentage of
   one-off flow (mint fees).**
3. **Slashable staked capital (the backstop is other people's locked
   money, paid to take the risk).** Aave's Safety Module (launched
   September 2020) lets users stake AAVE for yield, slashable up to 30%
   (reduced to 20% after Umbrella launched 5 June 2025). Umbrella
   (June 2025) stakes yield-bearing aTokens and GHO directly, with
   *automated* slashing when bad debt in an asset exceeds a threshold,
   and held >$250M in staked assets at launch. But Umbrella's first real
   test exposed the failure mode of this pattern: in April 2026 an
   exploit of the KelpDAO rsETH bridge left ~$177–200M of bad debt in
   Aave's WETH pool while Umbrella held ~$50M — and ~80% of the WETH
   reserve had already entered its 20-day cooldown as depositors
   withdrew before slashing could trigger. **Lesson: a slashable
   backstop is only as good as its exit rules. If stakers can leave
   during a crisis (cooldown, unstaking window), the coverage evaporates
   exactly when it is needed. Slashing must be instant or exits must be
   gated on fund health.**
4. **The LPs themselves are the fund (no separate fund at all).**
   GMX and Hyperliquid (Pattern C above) do not maintain a separate
   insurance fund; the liquidity pool absorbs losses and is compensated
   with fees (GMX: 70% of trading fees to GLP; HLP: spread + 1% of fees
   + lending). dYdX's $9M fund breach in November 2023 (YFI market
   manipulation) shows the residual risk even of a fee-funded on-chain
   fund: a single manipulated market can drain it.

**The arithmetic that kills fee-only seeding, stated generally.** A fund
target of X% of supply funded at f% of flow reaches target only after
cumulative flow of (X/f) × supply. Mirror's numbers are X=5, f=0.05
(mint) → 100× supply. The same formula at other protocols' parameters:
a 1% mint fee reaches 5% after 5× supply of mints; a 2% fee after 2.5×.
Ethena's reserve reached 1.3% only because ~$59M was transferred in as
capital, not because fees compounded. No protocol in the survey funds a
first-loss buffer from sub-0.1% flow fees.

### 1.3 Related mechanisms worth borrowing

- **UMA's bonded dispute model.** A proposer posts a bond with an
  answer; a disputer posts a matching bond; the loser forfeits, the
  winner gets their bond back plus half the loser's (the other half goes
  to UMA's Store), and DVM voters who vote wrong or abstain are slashed
  0.1% of stake. Resolution needs a 65% supermajority of staked UMA
  (raised from 50% in 2025). Dispute rate is low: a September 2026 study
  of oracle history counted 1,604 disputes among 159,447 proposals
  (~1%). The transferable idea is not the oracle but the *bonded role*:
  any party whose failure costs the system (keeper, oracle operator,
  minter) posts a bond that is forfeited on failure and pays the party
  that catches it.
- **Redemption delay as an anti-drain device.** Liquity v2 redemptions
  are two-step: commit, then confirm within a permitted window. That
  delay is what lets the protocol route a redemption across branches
  without giving the redeemer a free option on a stale price. It is the
  direct answer to the review's M2 finding (redemption at the last good
  TWAP during an oracle halt is an adverse-selection drain).
- **Per-asset / per-branch isolation.** Liquity v2 branches and
  Synthetix V3 pools both isolate losses: a liquidation or redemption in
  one branch/pool does not touch another's collateral. Mirror's §10.2
  leaves pooled-vs-per-class as open decision #4; the industry has
  converged on isolation, because pooled funds create cross-asset
  contagion and political fights over whose losses the fund covers.

---

## 2. What Satoshi Mirror should adopt

### 2.1 Redemption accounting (fix C1)

**Adopt Pattern A, Liquity-style, with an aggregate vault.** The
cleanest specification that keeps the §7.1 peg claim true:

1. **One aggregate vault per asset, not per-minter vaults.** Minters
   hold *shares* of the asset's aggregate position (collateral and debt),
   not individual vaults. A minter's collateral ratio is then a property
   of their share, and the system CR is the aggregate CR.
2. **Redemption retires a pro-rata slice of the aggregate position.**
   When a third party redeems V of mASSET, the protocol burns the
   mASSET, pays the redeemer V worth of qBTC from the aggregate vault,
   and reduces every minter's collateral *and* debt by the same
   proportion. Because debt and collateral shrink together, **no
   minter's collateral ratio moves** — this is the property that makes
   Reading 1 survivable, and it is exactly what Liquity does when a
   redemption reduces a borrower's debt and collateral together. The
   review's objection to Reading 1 ("a minter can be pushed toward
   liquidation by redemptions they did not make") disappears by
   construction, provided the draw is debt-and-collateral pro-rata and
   never collateral-only. This must be stated as an invariant and tested:
   `redeem(V)` preserves every remaining minter's CR.
3. **Redemption ordering within the aggregate.** If the design keeps any
   per-minter distinction (e.g. different entry CRs), redeem from the
   lowest-CR positions first (Liquity v1) or from the positions that
   have held longest / paid least — but never from a single minter's
   vault alone, and never in a way that changes any survivor's CR. The
   simplest correct rule is pure pro-rata; ordering is an optimization,
   not a requirement.
4. **Redemption is the peg mechanism; the AMM is only the fast path.**
   Say explicitly that the AMM price is bounded by mint/redeem *because*
   any holder can redeem at TWAP from the aggregate vault. If aggregate
   redemption is ever paused, the whitepaper must say the AMM peg is
   suspended too — the Synthetix lesson is that a peg claim that
   survives the death of its redemption mechanism is a lie the market
   eventually prices.

What changes in the design: WHITEPAPER §7.1 (rewrite the redeem bullet
to name the aggregate vault and the pro-rata debt-and-collateral draw),
ARCHITECTURE §1 and §5a (replace "vaults are independent" with the
aggregate-vault share model), `simulate.py` (add a redemption-preserves-CR
invariant test and a redemption-wave test: 50% of supply redeemed during
a crash leaves every survivor's CR unchanged), ASSET_REGISTRY (note the
change per asset — none, since the rule is per-asset aggregate).

### 2.2 Insurance-fund seeding (fix C2)

No single source in the survey solves this; every funded protocol uses a
stack. Mirror should adopt a stack of three, in this order:

1. **Genesis seed before the first public mint (largest, one-off).**
   The fund must hold its target *before* supply exists, not after.
   Candidates: a genesis allocation from the protocol treasury / founder
   (Ethena pattern), or a minter bond (see §2.3). The honest version of
   the existing hard gate is to *invert* it: the supply cap is
   20 × current fund size, so the cap can only grow as the fund grows,
   and the gate can never be "ignored" — it is arithmetic, not policy.
   With a 5% target, a US$ 100,000 Phase 3 cap per asset needs a
   US$ 5,000 fund *in the vault before the cap is set*.
2. **A bootstrap fee schedule, not a flat 0.10%.** Charge a higher mint
   fee until the fund reaches target, then step down: e.g. 2.00% mint fee
   while the fund is below target (reaches 5% after 2.5× supply of
   mints), 1.00% while below half-target, 0.10% thereafter. The fee must
   be *stated as a seeding schedule with a sunset*, so minters know the
   high fee is temporary and the protocol cannot quietly keep it. (A
   1.00% flat mint fee reaches 5% after 5× supply of mints; the current
   0.10% needs 100×. Swap fees at 0.01% of volume are rounding error and
   should not be presented as a seeding source at all.)
3. **A recurring revenue stream proportional to outstanding supply.**
   MakerDAO's lesson: a fund is maintained by interest on debt, not by
   flow fees. Mirror has no borrower interest (minting is not borrowing
   in the design), so the analogue is a small *carrying fee* on open
   synthetic supply — e.g. 0.5–1.0% per year on outstanding mASSET,
   routed to the fund — or a share of AMM LP fees redirected while the
   fund is below target. This is a design change with real UX cost
   (holders pay to hold), so it needs the project owner's decision; without it,
   the fund can only shrink after launch, never regrow after a draw.

What changes in the design: WHITEPAPER §9.1 (fee table gains the
bootstrap schedule and the carrying fee, if adopted) and §10.2 (replace
the seeding paragraph with the three-source stack and the inverted
cap rule: cap = 20 × fund), §13 (the gate becomes arithmetic),
`simulate.py` (add a fund-seeding simulation: months-to-target at
assumed mint volume, for each fee schedule; assert the gate cannot be
violated), ROADMAP (Phase 1 gains a "fund seeded before first public
mint" milestone).

### 2.3 The backstop layer (optional but recommended)

**Slashable minter stake (Aave Umbrella pattern, adapted).** Each minter
posts an additional slashable stake — e.g. 5% of their position in qBTC
— into a per-asset backstop pool. It is first-loss capital: liquidation
shortfalls hit the backstop pool before the insurance fund, and the
insurance fund before holders. Stakers earn a share of mint/redeem fees.
Two hard rules, learned from Aave's April 2026 failure: **slashing is
instant and automatic** (no governance vote, no cooldown that lets
stakers exit during the crisis), and **exits are gated on fund health**
(a minter cannot withdraw stake while the backstop pool is below its
target or while a shortfall event is open). This layer is what lets the
fund target stay at 5% instead of rising to cover the 18.18% Class A
worst case: the backstop absorbs the first 5–10 points of a gap.

What changes in the design: new WHITEPAPER §10.3 (backstop pool), new
parameters (stake rate, fee share, exit gate), `simulate.py` (backstop
draw order test), and a governance decision (who can trigger a slash —
ideally automatic on liquidation shortfall, never discretionary).

### 2.4 Size the fund to the worst case, and print the haircut

Adopt MakerDAO's sizing rule: **the fund (plus backstop) must absorb the
largest plausible single-event loss**. For Mirror that is the Class A
§3.4 shock: 18.18% of supply. The honest options are: (a) raise the
fund target for Class A assets to ~18% (expensive, slow to seed);
(b) keep 5% and add a ~13% backstop layer (§2.3); (c) raise the Class A
target CR from 180% so the worst case stays above 95% (check: at 250%
target the BTC −50% / asset +10% shock lands at 113.64% — no gap at
all); or (d) accept the 13.18% worst-case haircut and print it in §10.2
next to the 0% and 5% examples, with the cap-gate tied to it. The
current paper does (d) silently — it shows only the two benign examples.
Whichever is chosen, the §10.2 worked examples must include the Class A
worst case, and the per-class fund targets must be stated separately
(§10.2 decision #4, pooled vs per-class: the industry answer is
per-class/per-asset isolation, Liquity branches and Synthetix V3 pools).

### 2.5 Fix the halt asymmetry while touching redemption (review M2)

Redemption at the last good TWAP during an oracle halt is a stale-price
drain: informed redeemers exit at the stale high price and the loss
falls on minters' collateral. Adopt Liquity v2's two-step redemption
(commit, then confirm inside a window) for halt periods, or price
halt-period redemptions at the *reopening* TWAP, or pause redemption
during a halt with a stated maximum halt length. Do not keep "redemption
never halts" alongside a TWAP that can be stale — the two rules together
are the drain.

---

## 3. Recommendations, ranked by impact

### R1 — Specify aggregate-vault redemption with a pro-rata debt-and-collateral draw (fixes C1)
*Impact: highest. Without this, the peg claim is false.*
- Change WHITEPAPER §7.1, ARCHITECTURE §1/§5a: one aggregate vault per
  asset; minters hold shares; redemption retires a pro-rata slice of
  collateral *and* debt, preserving every survivor's CR by construction.
- Add to `simulate.py`: `redeem(V)` preserves every minter's CR; a 50%
  redemption wave during a crash changes no survivor's CR; a redemption
  cannot push any minter to the liquidation line.
- Cost: a rewrite of the vault model, not a parameter tweak. The
  per-minter vault language must be removed everywhere it implies
  Reading 2.

### R2 — Seed the fund before launch with genesis capital + an inverted cap rule (fixes C2)
*Impact: highest. Without this, the fund never exists and the §13 gate
is fiction.*
- Genesis seed (treasury/founder/minter bond) puts the 5% target in the
  vault before the first public mint; supply cap = 20 × current fund, so
  the cap grows only as the fund grows.
- Change WHITEPAPER §10.2, §13, ROADMAP Phase 1 milestone ("fund
  seeded before first public mint").
- Add to `simulate.py`: a seeding simulation showing months-to-target at
  stated mint volume, and an assertion that the cap rule cannot be
  violated.
- Open question for the project owner: whose capital seeds it (see §4, Q1).

### R3 — Replace the flat 0.10% mint fee with a bootstrap fee schedule
*Impact: high. This is the only fee-only path that reaches the target in
a human lifetime.*
- 2.00% mint fee while the fund is below target, 1.00% below
  half-target, 0.10% at target — with a published sunset so the high fee
  cannot become permanent rent.
- Numbers: 2% reaches 5% after 2.5× supply of mints; 1% after 5×; the
  current 0.10% needs 100×. Stop presenting 20% of AMM swap fees
  (0.01% of volume) as a seeding source.
- Change WHITEPAPER §9.1, §10.2; add a fee-schedule test to `simulate.py`.

### R4 — Add a slashable minter backstop pool (Aave Umbrella pattern)
*Impact: high. This is what lets a 5% fund survive the 18.18% Class A
worst case.*
- Minters post ~5% of position in qBTC as first-loss capital, earn a
  fee share, slashing is instant/automatic on liquidation shortfall, and
  exits are gated on fund health (the Aave April 2026 lesson: cooldowns
  let stakers flee before slashing).
- New WHITEPAPER §10.3, new parameters, backstop draw-order tests.
- This is the largest new mechanism; it can ship in Phase 2 while R1–R3
  ship in Phase 1.

### R5 — Print the honest haircut table and size per class, with per-asset isolation
*Impact: medium-high. Cheap to do, and it is the difference between an
honest paper and a misleading one.*
- §10.2 worked examples must include the Class A worst case (CR 81.82%,
  shortfall 18.18%, residual haircut 13.18% after the 5% fund) next to
  the 0% and 5% examples; state per-class fund targets; adopt
  per-asset/per-class funds (Liquity branches, Synthetix V3 pools)
  instead of one pooled fund, so an mPETR4 gap never haircuts mAAPL
  holders.
- Also fix M2 in the same pass: two-step redemption or reopening-TWAP
  pricing during oracle halts.
- Change WHITEPAPER §10.2, §5.3, §7.1, RISKS.md; add the worst-case
  rows to `simulate.py`'s survival table.

---

## 4. Open questions only the project owner can decide

1. **Whose capital seeds the fund?** Genesis treasury/founder capital,
   a minter bond paid by the first minters, or a bootstrap fee paid by
   early users (R3)? Each assigns the cost to a different party, and
   the choice is political, not technical. A minter bond also answers
   "who is the counterparty" in a second way — the bonders are.
2. **Pooled fund or per-asset funds?** The industry has converged on
   isolation (Liquity branches, Synthetix V3 pools), but a pooled fund
   is simpler and the whitepaper currently leaves it open (decision #4).
   Per-asset funds mean an mPETR4 gap never touches mAAPL holders —
   but also that a small asset's fund may never reach its target.
3. **Is a carrying fee on open supply acceptable?** A 0.5–1.0%/yr fee
   on outstanding mASSET is the MakerDAO-style answer to regrowing the
   fund after a draw, but holders pay to hold, which changes the product
   pitch ("holds the price, costs nothing to hold" dies).
4. **Class A: raise the target CR, raise the fund, or accept the
   13.18% worst-case haircut?** At 250% target CR the §3.4 shock leaves
   113.64% — no gap at all — but capital efficiency falls and the
   launch pitch weakens. The three options cannot all be true.
5. **Who governs the fund, and who triggers a slash?** Automatic
   on-chain rules (preferred, and the only version that survives the
   Aave April 2026 lesson) versus a multisig/council (Ethena's 4-of-10
   Risk Committee model) versus token-holder governance (Synthetix's
   Spartan Council model — which also produced the SIP-420 depeg).
   Slashing by discretionary vote is a governance-capture risk; slashing
   by automatic rule needs the rule to be exactly right.
6. **Does the backstop pool (R4) belong in Phase 1 or Phase 2?** It is
   the largest new mechanism. Shipping R1–R3 in Phase 1 and R4 in Phase
   2 is viable only if the Phase 1 fund target is raised (or the Class A
   cap lowered) to cover the gap until R4 lands.

---

## 5. What the state of the art contradicts in the current design

- **§7.1 "Redemption is the guarantee that makes the peg real."**
  False as written: with per-minter vaults and no specified draw, there
  is no redemption counterparty. Liquity and Synthetix both specify
  exactly who pays; Mirror specifies no one. (R1 fixes this.)
- **§10.2 "Funded by 50% of mint/redeem fees and 20% of AMM swap
  fees" + the §13 hard gate.** Mutually incompatible: at those rates the
  fund reaches 5% only after 100× supply of mint volume, so the gate
  either never opens or is ignored. Every funded protocol in §1 seeds
  with capital first and treats fees as maintenance. (R2, R3 fix this.)
- **§10.2 "Target: 5% of total synthetic supply."** A flat percentage
  is not how the industry sizes a buffer. MakerDAO sizes to the largest
  plausible single-event loss; Ethena's own stress test is expressed in
  days-of-burn, not percent-of-supply. Mirror's own worst case is
  18.18% for Class A — a 5% target covers less than a third of it.
  (R5 fixes this.)
- **§10.2 "If the fund is exhausted, the shortfall is shared pro-rata
  by holders of the affected assets."** The phrase "of the affected
  assets" already implies per-asset isolation, but §13 decision #4
  leaves pooled-vs-per-class open. The sentence and the open decision
  contradict each other; pick one. (R5 picks per-asset.)
- **§5.3/§7.1 "Redemption never halts."** Combined with a stale TWAP
  it is an adverse-selection drain (review M2). Liquity v2's two-step
  redemption exists precisely to close this. (R5 fixes this.)

---

## Sources

Accessed 2026-12-11. Where a source is a secondary aggregator or an
opinionated research outlet, that is noted; on-chain reviews and primary
governance documents are preferred where available.

- Ethena Reserve Fund holdings and history, 12 Oct 2026 (on-chain
  review): https://ethenadash.com/research/ethena-reserve-fund-2026-10-12/
- Ethena risk analysis (Hindenrank, updated 11 Jun 2026; bearish
  research outlet — treat its framing as opinionated, its reserve-fund
  figures as consistent with the on-chain review above):
  https://hindenrank.com/blog/how-does-ethena-work and
  https://hindenrank.com/blog/posts/ethena-short-thesis
- Ethena USDe review 2026 (Cryptensive, Nov 2026):
  https://www.cryptensive.com/projects/reviews/ethena-usde/
- Synthetix sUSD / SIP-420 case study (Pharos, published 15 Jun 2026):
  https://pharos.watch/learn/case-studies/susd-sip420-2025/
- SIP-423: sUSD Retirement & Staking Reform (Synthetix governance):
  https://sips.synthetix.io/sips/sip-423
- Synthetix, "The Repeggening" (official blog, June 2025):
  https://blog.synthetix.io/the-repeggening/
- Synthetix history and analysis (Onchain Atlas):
  https://www.onchainatlas.org/synthetix/history/
- Synthetix V3 pool insolvency and isolation events (Chainscore Labs):
  https://chainscorelabs.com/protocol/synthetix/incidents-and-security-advisories/synthetix-v3-pool-level-insolvency-and-isolation-events
- Synthetix emergency shutdown and unwind procedures (Chainscore Labs):
  https://chainscorelabs.com/protocol/synthetix/incidents-and-security-advisories/synthetix-emergency-shutdown-and-unwind-procedures
- Liquity v2 deep dive (whitepaper rev. 0.3, Nov 2024; V2 live 19 May
  2025): https://rya-sge.github.io/access-denied/2026/10/22/liquity-v2-bold-user-set-interest-rates/
  and http://leviathan.news/atlas/liquity
- GMX keeper network and liquidation solvency (Chainscore Labs):
  https://chainscorelabs.com/protocol/gmx/implementation-and-integration-patterns/keeper-network-integration-for-gmx-liquidations
- GMX mechanics, oracle and risks (DexNewsHub): https://gmx.dexnewshub.com/
- Hyperliquid HLP backstop mechanics (public API data 12 Nov 2026;
  March 2025 ~$4M event; 3 Dec 2026 cascade): reported via Capital
  Delta / Hypercall Insights, Dec 2026 (social-video summaries of
  public data — directional, not audited figures).
- MakerDAO / Sky Surplus Buffer adequacy (Chainscore Labs):
  https://chainscorelabs.com/protocol/makerdao-and-sky/risks-and-controversies/surplus-buffer-adequacy-and-first-loss-capital-modeling
- Aave Safety Module and Umbrella (launched 5 Jun 2025; April 2026
  rsETH incident): https://nuri.com/glossary/safety-module ,
  https://www.spark.money/glossary/safety-module ,
  https://www.spark.money/glossary/insurance-fund
- UMA Optimistic Oracle history and dispute economics (Onchain Atlas):
  https://www.onchainatlas.org/uma-optimistic-oracle/history/
- Mirror Protocol history (Terra, 2020–2022; $90M oracle exploit):
  https://www.onchainatlas.org/mirror-protocol-terra/history/
- Satoshi Mirror internal sources (local, Design v0.1):
  `WHITEPAPER.md` §3.4, §5.3, §7.1, §9.1, §10.2, §13;
  `ADVERSARIAL_REVIEW_2026-12-09.md` C1, C2, M2; `RISKS.md`.

## Confidence notes

- Figures from on-chain reviews (Ethena reserve fund) and primary
  governance documents (SIP-420/423) are treated as verified.
- Figures from secondary/aggregator sources (HLP size, Umbrella
  holdings, SAFU BTC balance) are directional; they are consistent
  across multiple outlets but were not independently re-verified
  on-chain for this note.
- The April 2026 Aave rsETH incident figures (~$177–200M bad debt,
  ~$50M Umbrella) come from secondary reporting (The Defiant, Forbes
  via aggregators) and are stated as reported, not verified.
- All protocol mechanisms are described as of December 2026; several
  of these protocols change parameters by governance vote, so any
  parameter cited here (fee splits, slash caps, buffer targets) should
  be re-checked against the protocol's current docs before being
  written into the whitepaper as fact.
