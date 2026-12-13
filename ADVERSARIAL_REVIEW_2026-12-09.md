# Adversarial Review — Satoshi Mirror Exchange v0.1

**Date:** 9 December 2026
**Reviewer role:** adversarial — this document tries to break the design, not to praise it.
**Scope:** WHITEPAPER.md, ARCHITECTURE.md, ORACLE_SPEC.md, QUANTUM_WRAP_SPEC.md,
ASSET_REGISTRY.md, RISKS.md, ROADMAP.md, README.md, SECURITY.md, `simulate.py` and
`tests/test_simulate.py`. No code is deployed; there is nothing to audit except the
design and its simulation.
**Method:** read every file, recomputed the survival table and the stress cases
independently, ran `simulate.py` and the test suite (54 tests, all passing).

## Verdict

The arithmetic is correct and the document is unusually honest about its own
weaknesses — the survival table, the quantum gap, the price-only rule and the
tax caveat are all stated rather than hidden. That honesty is the design's
best feature, and it is also what makes the verdict harsh: **the numbers are
right, but two load-bearing mechanisms are undefined, and several of the
headline claims depend on assumptions the paper itself disclaims.** The peg
has no specified counterparty (nobody can say whose collateral pays a
third-party redeemer), and the insurance fund cannot be seeded from the fees
that are supposed to fund it. Either defect alone means the system as
specified cannot do what the whitepaper says it does. The rest — the
unanchored weekend market, the halt-and-redeem drain, the oracle-lag mint,
the short-side income windfall, the governance vacuum, and the quantum
overclaim in the name `qBTC` — are serious but fixable. Fix the redemption
accounting and the fund seeding first; everything else is secondary.

---

## Critical findings

### C1. The peg has no counterparty — redemption is undefined (WHITEPAPER §7.1, ARCHITECTURE §5a)

The whitepaper's central enforcement claim is: *"Redemption is the guarantee
that makes the peg real: if mASSET ever trades below its oracle value on the
AMM, arbitrageurs buy it and redeem it for the full value until the gap
closes"* (§7.1). ARCHITECTURE §5a repeats it: the mint/redeem router "is
also the arbitrage bound."

But vaults are per-minter. A minter locks BTC in their own vault for their
own position (ARCHITECTURE §1: "One vault family per asset. Vaults are
independent"). The design never says **whose collateral pays a third-party
redeemer**. Two readings are possible, and each breaks a core claim:

- **Reading 1 — redemption draws pro-rata from all vaults of that asset.**
  Then a minter's collateral ratio falls when *other people* redeem. A
  minter who minted at 180% can be pushed toward liquidation by redemptions
  they did not make, and a redemption wave during a crash drains the
  collateral of every minter at once. No rule for this draw is specified,
  and the whitepaper's claim that "liquidation is the penalty for
  inattention, not for bad luck alone" (§3.4) becomes false.
- **Reading 2 — only the minter can redeem their own position.**
  Then an AMM buyer cannot redeem at all, the arbitrage bound does not
  exist, and the AMM price can depeg freely. The peg claim in §7.1 is
  false.

There is no third reading in the documents. The insurance fund (§10.2) is
described only as paying *liquidation shortfalls*, not as the redemption
counterparty, and at 5% of supply it could not absorb sustained redemption
anyway. This is not a missing detail; it is the mechanism on which the
entire peg rests, and it is unspecified. **Until the redemption
counterparty and its accounting are specified — aggregate vault, pro-rata
draw, redemption queue, or something else — "the peg is enforced by
mint/redeem" is a slogan, not a mechanism.**

### C2. The insurance fund cannot be seeded from the stated fees (WHITEPAPER §9.1, §10.2, §13)

The fund's target is 5% of supply, funded by 50% of mint/redeem fees and
20% of AMM swap fees. Mint fee is 0.10%, so the fund receives **0.05% of
minted value per mint** (and the same per redeem). To seed 5% of supply
from mint fees alone requires cumulative mint volume of **100× supply**:

- At US$ 1,000,000 supply: **US$ 100,000,000** of mints to seed a US$ 50,000 fund.
- At the Phase 3 cap of US$ 100,000 per asset: **US$ 10,000,000** of mints
  to seed a US$ 5,000 fund.

Swap fees contribute 0.01% of swap volume — worse. No other seeding source
is specified anywhere: no treasury grant, no initial capital, no minter
contribution. And the seeding rule is a hard gate: *"supply caps do not
rise until the fund holds its 5% target for the new cap"* (§10.2, ROADMAP
gates). The design therefore has exactly two futures: the fund never
reaches its target and **no cap ever rises past Phase 3**, or the fund
launches underfunded and the gate is ignored. In the underfunded case the
realistic outcome is the one the paper does not print: the §3.4 worst case
(BTC −50%, asset +10%) takes a Class A position to **81.82%** — a shortfall
of **18.18% of supply**, of which the 5% fund covers 5 points and holders
eat a **13.18% haircut**. The worked examples in §10.2 show only CR 95%
(haircut 0%) and CR 90% (haircut 5.0%); the Class A worst case is nearly
three times the second example and is never stated. (Class B's worst case
is 95.45%, fully covered; Class C never goes under 100% in that scenario —
the gap is a Class A and generic-200% problem, i.e. the launch classes.)

---

## Major findings

### M1. The peg is unanchored ~80% of the time (WHITEPAPER §1, §5.1, §7.2)

The headline promise is 24/7 trading of market-hours assets: *"a Brazilian
can buy the mirror of Apple at 3 a.m. on a Sunday."* But the oracle only
produces a live price while the underlying market is open. NYSE trades
6.5 hours × 5 days = 32.5 of 168 hours a week — **19.3%**; B3 is ~21%.
For ~80% of the week the TWAP is stale, and the AMM re-centres on a stale
price with no arbitrage bound except mint/redeem *at the stale price* —
which is no bound at all, because minting and redeeming at a stale price
cannot correct a price that has moved on real news. During the weekend the
mASSET price is set by a thin pool trading against a Friday print. When
the market opens Monday, the asset can gap — and the §5.3 circuit breaker
(>10% in 5 minutes) will halt minting and trading on a **legitimate gap
open**, treating normal market behaviour as an attack. The design never
addresses weekend gaps, overnight news, or the fact that the synthetic's
price discovery is unanchored most of the time. 24/7 trading of a
market-hours asset is a real feature; 24/7 *pegging* to a market-hours
price is not achieved by this design.

### M2. Redemption at the last good TWAP during a halt is an adverse-selection drain (WHITEPAPER §5.3, §7.1; ORACLE_SPEC §5)

The circuit breaker halts minting and trading but *"redemption never halts
for a circuit breaker alone: a holder can always exit at the last good
TWAP."* That asymmetry is presented as holder protection. It is also a
free exit at a stale price. When the oracle halts because prices are
moving fast or sources disagree, the last good TWAP is by definition
behind the market. In a falling market, informed redeemers exit at the
stale high price and the loss falls on minters' collateral — the same
collateral the system is supposed to protect. The drain is bounded by the
move size during the halt, but in a crash that is 5–10% of the position,
and the halt itself is the signal that tells redeemers the price is
stale. Worse, the halt can be *triggered*: a single bad source report
(>1% from the median) during a volatile day trips the disagreement rule,
and the ensuing halt hands every holder a stale-price exit. Either
redemption must pause or take a haircut during oracle halts, or the
"last good TWAP" must be replaced by something that cannot be arbitraged
— the current rule cannot stand as written.

### M3. Oracle-lag mint/redeem: the 1-minute TWAP is thin protection in a fast crash (ORACLE_SPEC §3; WHITEPAPER §5.1)

Mint and redeem execute at the 1-minute TWAP (5-minute for illiquid).
In a BTC flash crash — BTC has fallen 20–30% inside an hour more than
once — the TWAP lags the live price by roughly half the move. Two
exploits follow:

- **Mint at a stale BTC/USD:** if BTC/USD has fallen but the TWAP is
  still high, a minter locks fewer real dollars of collateral than the
  protocol credits them for. The position is born undercollateralized.
- **Redeem at a stale asset price:** if the asset has fallen but the
  TWAP is still high, a redeemer extracts more qBTC than the synthetic
  is worth.

No freshness bound is specified: no maximum deviation between the TWAP
and the live price, no staleness check, no widening of fees during
high-volatility minutes. The 1-minute TWAP resists a *single* bad print;
it does not resist a fast, genuine move, which is exactly when the
protection is needed. The survival table (§3.4) is computed on
instantaneous price moves; the liquidation that is supposed to enforce
it runs on a lagging average. In a fast crash the system liquidates
late, and the gap between the TWAP and the market is where the money
leaks.

### M4. Oracle trust reduces to 7-of-11 named parties — collusion defeats both filters (ORACLE_SPEC §1, §2, §5)

The defences are: 7-of-11 threshold, 1% outlier rejection, 1%
disagreement halt. All three fail against the same attack: **seven
operators reporting the same corrupted price**. The median then *is* the
corrupted price, so the outlier rule discards the honest minority
instead of the attackers; and because the colluders agree with each
other, disagreement is 0% and the circuit breaker never trips. The
7-of-11 threshold is the only real defence, and it reduces to "trust 7
of 11 named parties not to collude" — a multisig with extra steps.
Nothing in the design selects, pays, or Sybil-proofs the operators:
"different organizations, infrastructure, and jurisdictions" is
asserted, not enforced by any mechanism. Who appoints the 11? Who pays
them? What stops one entity from running seven of them behind different
names? What stops seven operators in the same jurisdiction from being
compelled together? These questions have no answer in any file — see M7.

### M5. The price-only rule subsidizes shorts on income assets (WHITEPAPER §5.4, §5.5)

The income-drag numbers are correct (verified in `simulate.py` §(h)):
mSPY forgoes US$ 104.64/year per US$ 10,000; mAAPL US$ 30.22;
mPETR4 R$ 966.39 (9.66%); mVALE3 R$ 957.76 (9.58%); mMXRF11
R$ 1,357.39 (13.57%). What the paper does not draw out is the other
side of the same coin: **a short collects every ex-date price drop
without paying the distribution.** The mirror short of mMXRF11 gains
~1% a month from distributions alone — a **13.57%/yr tailwind**, 3.57×
over ten years reinvested — while the long pays the same 13.57%/yr
headwind. For mPETR4 the tailwind is 9.66%/yr (2.51× over ten years).
The §5.5 fairness analysis is correct as far as it goes (charging the
hedge provider or the collateral pool is indeed a pure loss), but it
misses that the price-only rule is not neutral: it is a systematic
transfer from longs to shorts on every income asset. No rational holder
buys mMXRF11 long; the only natural participants are shorts and
day-traders. Yet mMXRF11 is listed as a launch asset and "the FII
proof". The honest conclusion the design avoids: **price-only mirrors of
high-yield assets are trading instruments, not holdings** — and for
mMXRF11, the long side is structurally unviable.

### M6. The cost advantage depends on a tax assumption the paper disclaims (WHITEPAPER §9.2; README)

The headline comparison — B3 R$ 156.50 vs Mirror R$ 10–20 on a R$ 10,000
PETR4 trade with a R$ 1,000 gain — is built on R$ 150 of IR that B3
levies and Mirror supposedly does not. The paper itself says this is
not guaranteed: *"an on-chain swap levies no brokerage withholding, but
it does NOT remove tax or reporting duties where you live."* If mirror
trades are taxed at the same 15% as B3 trades — the likely treatment for
crypto-to-crypto swaps in Brazil, where such swaps are taxable events —
the comparison reverses: Mirror costs R$ 10–20 in fees against B3's
R$ 6.50, and the R$ 150 "saving" never existed. On fees alone, Mirror
is *more expensive* than B3, a fact the paper states in one sentence
(§9.2) while the README and §1 lead with the tax saving as a core
advantage ("a 15% withholding tax on the gain at sale — before the trade
even has a chance to be profitable"). The economic pitch is built on its
least certain premise. The comparison should be presented with the tax
as a scenario ("if untaxed"), not as the headline.

### M7. Governance vacuum: "no admin key" and nobody to decide anything (SECURITY.md; WHITEPAPER §6, §13, §14; ORACLE_SPEC §1)

SECURITY.md: *"No admin key, no upgrade proxy, no pause controlled by a
company — in the design."* But the design requires administrative
decisions constantly: adjudicating listing challenges (who decides a
proposal is spam or fraud, and on what evidence?); removing an oracle
operator that misses >5% of rounds; conducting the oracle-diversity
review at listing and annually; amending a structural classification
(ASSET_REGISTRY §5: "needs a framework amendment, not a measurement" —
by whom?); delisting an asset; attesting that a quantum computer has
been "credibly demonstrated" (the emergency-pause trigger, WHITEPAPER
§14.5: "need a written policy, not a vibe" — the policy does not exist).
No decision-maker is named for any of these. A system with no admin and
no governance is not trust-minimized; it is ungoverned. Either name the
governance body and its trust assumptions, or admit that the "no admin"
claim is aspirational and the protocol cannot operate without one.

### M8. Liquidation execution is unspecified (WHITEPAPER §10.1; ARCHITECTURE §1, §4)

Partial liquidation "closes just enough of the position to restore the
ratio to target" and the keeper receives a 1.00% bonus on the liquidated
notional. But the design never says **how** a position is closed: does
the keeper sell the synthetic on the AMM (moving the price down and
triggering more liquidations), burn it against the vault, or buy it with
their own qBTC? Where does the 1% bonus come from — the position's
collateral? What capital does a keeper need, and what happens when no
keeper has enough capital in a crash — the exact moment liquidations
matter most? Keeper competition is assumed, keeper capital is never
modeled, and the liquidation cascade (liquidation sales depressing the
AMM price, which triggers more liquidations) is never simulated.
`simulate.py` verifies the CR arithmetic of liquidation; it does not
model liquidation at all. In a fast crash, the gap between "a keeper
may liquidate" and "a keeper does liquidate, at a price, with capital,
without cascading" is where systems die.

### M9. Quantum: the PQC L1 claims are unenforceable, and the spec contradicts itself (QUANTUM_WRAP_SPEC §4, §5, §5.1; WHITEPAPER §4.3)

Credit where due: the L1 backing gap is stated honestly and prominently
— the design does not hide that a CRQC spends the Taproot vault
directly and the PQC rollup is never consulted. Three problems remain:

1. **SPHINCS+ "long-term vault keys" cannot authorize an L1 spend.**
   Bitcoin script cannot verify a SPHINCS+ signature. The only way to
   spend a Bitcoin vault today is ECDSA/Schnorr. The table in §4 lists
   SPHINCS+ for "the vault's long-term authorization keys" as if it
   were an enforceable layer; on L1 it is not a layer at all. The only
   construction that could enforce it — a BitVM2 PQC-gated vault — is
   explicitly "unproven at production scale and a research item."
2. **Internal contradiction.** QUANTUM_WRAP_SPEC §5, "What the design
   buys today," point 1: *"No public key is ever exposed before it must
   be (fresh addresses)."* The same document's §2 strikes exactly that
   sentence as wrong for Taproot, and WHITEPAPER §4.3 says the same.
   The struck claim survives in the summary list — the place most
   readers will read.
3. **The emergency pause cannot work.** Minting pauses "on oracle
   attestation" that a CRQC has been credibly demonstrated. A CRQC
   attacker does not announce itself; it silently drains vaults. The
   pause triggers only after vaults are being drained — when pausing
   new minting is useless — and the trigger's attestor is the same
   7-of-11 oracle set whose trust is already the residual risk.
   Relatedly, the P2WSH mitigation is weaker than presented: hiding
   the key until spend does not help, because *every legitimate exit
   exposes the key in the mempool*, and a quantum attacker monitoring
   the mempool can derive the key and front-run the release with a
   higher fee. Hiding buys nothing once spends begin.

### M10. mMXRF11 violates its own listing rule (WHITEPAPER §6.1; ORACLE_SPEC §6; ASSET_REGISTRY §6.7)

Listing criterion 2 requires *"at least 2 independent public price
sources."* The design admits mMXRF11 has **"no cross-market oracle
leg"** — a single source (B3). The violation is not resolved; it is
reframed as a "structural" reason for Class B, as if a higher
collateral ratio compensated for a missing price source. It does not:
collateral protects against price *moves*, not against a price that is
wrong, stale, or manipulated — and with one source there is no
cross-check at all. Either the two-source rule is a real listing gate
(in which case mMXRF11 cannot list) or it is aspirational (in which
case say so, and say what the single-source failure mode is).

### M11. Class A is liquidated by routine BTC moves (WHITEPAPER §3.4)

Class A's maximum survivable flat-asset BTC drop is **16.67%** — 4.4σ
at 60% annualized volatility, but BTC's distribution is fat-tailed and
it has printed single-day falls larger than that several times since
2020 (March 2020, May 2021, June 2022). Class A positions will
liquidate repeatedly in normal market history, not only in tail events.
The paper frames this as "these ratios buy hours and days, not
invulnerability," which is honest, but the operational consequence is
unstated: Class A minters must watch positions and top up several
times a year, and every one of those events runs through the
unspecified liquidation machinery of M8. The tier that is supposed to
be "large-cap liquid, safe" is the tier most likely to be liquidated
by the collateral's own ordinary volatility.

### M12. The AMM fee claim ignores slippage (WHITEPAPER §7.2; README)

*"The fee is the same percentage at US$ 50 as at US$ 5 million."*
That is true of the fee; it is false of the cost. A US$ 5 million swap
against a finite concentrated-liquidity pool has price impact that
dwarfs 0.05%. `simulate.py`'s `amm_swap` is pure fee arithmetic —
`amount * (1 - 0.0005)` — with no pool depth, no concentrated-liquidity
math, no price impact at all. There is no pool-depth model anywhere in
the repo, no minimum-liquidity rule for listing a pool, and no
slippage bound in the router (ARCHITECTURE §5b says the router "shows
the quote" — it does not say it enforces one). The 0.05% claim is
meaningless without a depth assumption, and at launch — when pools are
thinnest — slippage will be the dominant cost.

---

## Minor findings

- **m1. Self-contradiction in §3.4.** "A 200% position *survives* a 25%
  bitcoin fall — exactly at the liquidation line… The line is
  inclusive: a position sitting on it is *liquidated*." It does not
  survive; it is liquidated. The table marks the row "at the line"
  while the text calls it survival.
- **m2. Undefined term.** §7.1: "Redemption never pauses except the
  short automatic circuit breaker after an extreme oracle move." §5.3
  says redemption never halts for a circuit breaker alone. "Short
  automatic circuit breaker" is defined nowhere.
- **m3. Perp leverage label.** "3x leverage" requires 60% margin
  (US$ 6,000 per US$ 10,000 notional, Class A) — the liquidation
  trigger for perps is never defined in CR terms, only as static
  dollar levels. The worked example is arithmetic, not a liquidation
  rule.
- **m4. Band review lag.** Reclassification needs two consecutive
  quarterly prints above 40%, so an asset can sit in Class A for up
  to ~6 months while its volatility is above the band — and the two
  prints are overlapping 90-day windows, not independent evidence.
- **m5. Shorts and the fund.** Whether short open interest counts
  toward "total synthetic supply" for the 5% fund target, and whether
  a short liquidation gap draws the fund, is undefined.
- **m6. Force-exit trust.** A 7-day force-exit to L1 "still needs the
  oracle signature and the vault script conditions" (ARCHITECTURE).
  If the oracle set is the censoring party, force-exit fails; the
  trust assumption is unstated.
- **m7. Stale constants.** The illustrative prices in `simulate.py`
  (SPY US$ 680, AAPL US$ 270, PETR4 R$ 38.50, USD/BRL 5.68) are
  stale against the live 8 Dec closes (US$ 724.36, US$ 354.05,
  R$ 40.59, 5.71). The registry notes this; sections (a)–(f) still
  run on the stale constants.
- **m8. Correlation asymmetry.** The long killer (BTC down + asset
  up) is the rare pattern; the short killer (BTC down + asset down)
  is the common crash pattern — shorts are systematically more
  exposed, and the tiers do not distinguish long/short risk.
- **m9. CRI/CRA baskets.** Priced from ANBIMA/B3 reference data that
  updates daily or weekly — a 24/7 mirror against a stale,
  manager-computed valuation repeats the MXRF11 NAV-opacity problem
  at larger scale.

---

## False or overstated claims

| Claim | Where | Status |
|---|---|---|
| "Redemption is the guarantee that makes the peg real" | WHITEPAPER §7.1 | Unproven — counterparty undefined (C1) |
| "0.05% fee, the same percentage at US$ 50 as at US$ 5 million" | WHITEPAPER §7.2, README | False as a cost claim — ignores slippage (M12) |
| "Bitcoin becomes the collateral of everything" / the self-referential loop | WHITEPAPER §1 | Marketing — the loop runs in reverse in a crash, when collateral value falls exactly as it is needed |
| "No admin key, no upgrade proxy" | SECURITY.md, ARCHITECTURE §4 | Aspirational — governance decisions are required everywhere (M7) |
| "Quantum-resistant wrapped BTC" (the name qBTC) | Throughout | Invites the misreading the paper warns against — the backing is not quantum-resistant; the honest scope is in the body, the overclaim is in the name |
| Cost comparison headline (B3 R$ 156.50 vs Mirror R$ 10–20) | WHITEPAPER §9.2, README | Depends on an unguaranteed tax assumption (M6) |
| "A 200% position survives a 25% bitcoin fall" | WHITEPAPER §3.4 | It is liquidated at the line (m1) |
| "The fund covers the shortfall so redeemers are still made whole" | WHITEPAPER §10.2 | Only up to 5% of supply; Class A worst case leaves a 13.18% haircut (C2) |
| "No public key is ever exposed before it must be" | QUANTUM_WRAP_SPEC §5 point 1 | False for Taproot; contradicted by the same document's §2 (M9) |

---

## Attacks that succeed

1. **Weekend unanchored market (M1):** trade mAAPL against a stale
   Friday oracle all weekend; the Monday gap open trips the circuit
   breaker or liquidates positions at the open.
2. **Halt-and-redeem (M2):** wait for (or trigger) an oracle halt,
   redeem at the last good TWAP while the true price has moved.
3. **Oracle-lag mint (M3):** mint during a BTC flash crash at a stale
   TWAP; the position is born undercollateralized.
4. **Seven-operator collusion (M4):** seven identical corrupted
   reports defeat the median, the outlier rule, and the disagreement
   halt simultaneously.
5. **Short the income asset (M5):** short mMXRF11 and collect ~1% a
   month from ex-date drops, ~13.57%/yr, with no distribution to pay.
6. **Starve the fund (C2):** the 5% fund never seeds from fees, so
   either scaling never happens or the fund is underfunded when the
   first gap arrives.
7. **Silent quantum drain (M9):** a CRQC spends Taproot vaults
   directly; no pause, no PQC signature, and no announcement is
   needed.

## Attacks that fail — and why

- **Minting unbacked synthetics:** fails. Minting requires an L1 lock
  proof; there is no admin mint path in the design. (This assumes the
  vault code is correct — it is unaudited, and the claim is only as
  strong as code that does not exist yet.)
- **Breaking the collateral arithmetic:** fails. I recomputed every
  row of the survival table and the stress cases independently; the
  CR formula, the mint examples, the cost comparison, the insurance
  math, the AMM swap and the perp margins are all arithmetically
  correct, and `simulate.py` (54 tests) passes. The flaws are in the
  assumptions and the unspecified mechanisms, not the arithmetic.
- **The income/CFD analysis (§5.5):** the fairness argument is
  correct. Charging the hedge provider or the collateral pool for a
  dividend they did not receive is a pure loss, and the matched-legs
  cap is the right bound. The retirement is justified — it is the
  *short-side windfall* (M5) the analysis misses, not the CFD logic.
- **The quantum gap admission:** the design's honesty here is a
  strength. The L1 gap is stated in the whitepaper, the wrap spec,
  and the risk register — not hidden. The remaining problems are the
  name and the unenforceable PQC L1 claims (M9), not a cover-up.
- **Single-oracle-operator compromise:** fails. 7-of-11 tolerates four
  bad operators, and the 1% outlier rule catches a lone dissenter.
  The failure mode is *coordinated* corruption (M4), not a single bad
  actor.
- **The Mirror Protocol comparison:** the exogenous-collateral lesson
  is correctly applied. Bitcoin cannot crash *because* a synthetic was
  minted. The residual risk is correlation in a crash, not
  self-reference.

---

## What must change before the thesis is credible

1. **Specify the redemption counterparty and accounting (C1).** This
   is the single most important fix. Aggregate vault per asset?
   Pro-rata draw? Redemption queue? Per-position only, with the AMM
   peg claim dropped? Any answer is better than none; without one
   the peg is a slogan.
2. **Specify insurance-fund seeding (C2).** Who seeds the 5%, with
   what, before launch — or drop the target to something fee-fundable
   and restate coverage honestly, including the Class A worst-case
   13.18% haircut.
3. **Name the governance (M7).** Who selects, pays, and removes
   oracle operators; who adjudicates listing challenges; who amends
   structural classifications. If the answer is a committee, say so
   and state its trust assumptions; "no admin" cannot coexist with
   these decisions.
4. **Fix the halt/redemption asymmetry (M2) and add a TWAP freshness
   bound (M3).** Redemption during an oracle halt must pause or take
   a haircut; mint/redeem must check TWAP-vs-live deviation.
5. **Address closed-market trading honestly (M1).** Restrict
   mint/redeem to market hours, widen off-hours fees/spreads, or
   state plainly that off-hours prices are unanchored AMM prices.
6. **Fix the quantum claims (M9).** Remove the SPHINCS+ L1 claim,
   fix the §5 point-1 contradiction, and qualify the name qBTC
   everywhere it appears — or rename it. The emergency-pause trigger
   needs a workable definition or should be dropped.
7. **Model the short-side income windfall (M5).** Either exclude
   high-yield assets from long listings or disclose that income
   mirrors are trading instruments, not holdings.
8. **Restate the cost comparison (M6)** with the tax as an explicit
   scenario, not the headline.
9. **Model AMM depth and slippage (M12)** in `simulate.py` and drop
   the "$5 million, same fee" claim.
10. **Specify liquidation execution (M8)** — who sells what to whom,
    with whose capital, and what happens in a cascade.

---

## Resumo em português

O cálculo está certo — conferi a tabela de sobrevivência e os casos de
estresse, e os 54 testes passam. O problema não é a aritmética, e sim
dois mecanismos que sustentam tudo e não estão definidos: **o resgate
não tem contraparte especificada** (ninguém diz de qual colateral sai
o bitcoin de quem resgata um sintético comprado no AMM — e cada uma
das duas leituras possíveis quebra uma promessa central), e **o fundo
de seguro de 5% não pode ser formado com as taxas previstas**
(precisaria de US$ 100 milhões em mints para formar US$ 50 mil de
fundo). Além disso: o preço fica sem âncora ~80% do tempo (a bolsa
só abre ~19% da semana), resgatar durante uma parada do oráculo
permite sair a preço defasado, sete operadores em conluio derrotam
todos os filtros do oráculo, o short de ativo de renda (mMXRF11)
ganha 13,57% ao ano só com as quedas de ex-data, não existe
governança para decidir nada apesar do "sem admin", e o nome qBTC
promete resistência quântica que o próprio documento admite não
existir no lastro. A honestidade do documento — ele declara a lacuna
quântica, a regra de preço apenas e a ressalva fiscal — é o seu maior
mérito. Mas antes de a tese ser crível, é preciso definir quem paga
o resgate e quem forma o fundo de seguro.
