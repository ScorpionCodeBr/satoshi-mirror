# Decentralized Oracles — State of the Art (December 2026)

Research note for Satoshi Mirror Exchange (Design v0.1). Local only; no
oracle is deployed, no mainnet, no audit yet.

**Scope:** threshold-signature oracle schemes, oracle networks and dispute
mechanisms, TWAP design and manipulation resistance, and settlement-price
sourcing for the assets in the registry (NYSE/Nasdaq equities and ETFs,
B3 stocks/FIIs/ETFs, gold, and — Phase 2 — CRI/CRA baskets and bonds).

**How to read this note.** Section 1 states what the state of the art is,
with dated sources. Section 2 maps it onto the project's current design
(ORACLE_SPEC.md v0.1: 11 operators, 7-of-11 threshold, 1-minute TWAP for
liquid assets / 5-minute for illiquid and B3 after-hours, at least two
independent sources per asset, circuit breaker at >10% in 5 minutes
uncorroborated or >1% oracle disagreement) and says plainly where the
design agrees with it and where it does not. Section 3 ranks concrete
recommendations by impact. Section 4 lists the questions only the project owner can
decide.

**Evidence standard.** Facts taken from primary documents (RFCs, BIPs,
exchange methodologies, protocol documentation) are stated as verified.
Numbers from secondary explainers and self-reported protocol metrics are
labelled as such; where two sources disagree, both are shown. One source
used here (the Q2 2026 flash-crash benchmark) comes from an unknown
publisher and its numbers are treated as indicative, not verified.

---

## 1. The state of the art today

### 1.1 Threshold signatures: FROST is the direction, MuSig2 is the production reality

**FROST** (Flexible Round-Optimized Schnorr Threshold, Komlo–Goldberg,
SAC 2020) is a true t-of-n threshold Schnorr scheme: any t of n signers
can produce a standard 64-byte BIP-340 Schnorr signature that is
indistinguishable on-chain from a single signer's. It was standardised
as **RFC 9591 in June 2024**. The Bitcoin-specific adaptation is still
in draft: **BIP-445** (FROST Signing Protocol for Bitcoin) was assigned
its number on **30 January 2026**, and the companion **ChillDKG**
distributed-key-generation protocol (Blockstream Research) is also in
draft. The Zcash Foundation's `frost` Rust crate reached v1.0.0 with a
full audit, and is the most mature reference implementation. As of
mid-2026, **no production Bitcoin wallet had deployed FROST on
mainnet** (Spark comparison, 2026).

**MuSig2** (BIP-327) is the scheme actually deployed in production:
`libsecp256k1` merged its MuSig2 module in October 2024; LND graduated
MuSig2 Simple Taproot Channels to production in v0.21 (June 2026);
BitGo deployed it for Taproot multisig hot wallets (reporting ~30% fee
savings per input); Ledger added support in Bitcoin app v2.4.0 (April
2025). MuSig2 is n-of-n — every signer must cooperate — so it cannot
express a 7-of-11 threshold by itself.

**ROAST** (Ruffing et al., ACM CCS 2022) is the piece that makes FROST
deployable. It is not a new signature scheme but a coordination wrapper
around any semi-interactive threshold scheme with identifiable aborts:
it runs multiple FROST sessions in parallel through a coordinator, so
each disruptive signer can stall at most one session, and guarantees
that a signature completes as long as t honest signers remain active,
even under fully asynchronous network conditions. This matters because
vanilla FROST has **identifiable aborts but no liveness**: a single
disruptive signer — or one that simply goes silent between the two
rounds — can stall a signing session indefinitely, and must be excluded
and the session restarted with fresh nonces. Blockstream's research
prototype demonstrated ROAST completing signatures within seconds under
a 67-of-100 threshold with 33 actively malicious signers distributed
across continents. The target deployment is the Liquid Network
federation (currently 11-of-15 multisig). As of mid-2026, ROAST remains
at the research-prototype stage with no widely deployed production
implementation (Spark comparison, 2026).

Threshold Network's tBTC is the most visible migration in progress:
in its August 2026 recap it described replacing threshold ECDSA with
Schnorr FROST as an active engineering priority, with the stated aim of
scaling signer sets from the current 51-of-100 model toward 501-of-1,000
while keeping signing failures attributable.

**Bottom line for December 2026:** FROST + ChillDKG + ROAST is the
state-of-the-art stack for a t-of-n oracle set, but it is a 2026-draft
stack, not a production stack. MuSig2 is production today and is the
correct fallback for any n-of-n leg (the vault already uses it).

### 1.2 Oracle networks: push vs pull, first-party vs third-party

The market has converged on two delivery models and two sourcing models,
and the leading networks now offer both.

**Chainlink** remains the largest network: Data Feeds (push-based,
aggregated, updated on deviation threshold or heartbeat) plus Data
Streams (pull-based, sub-second, the current flagship for perps and
derivatives). As of Q1 2026, Data Streams includes 24/5 US equity and
ETF streams alongside 24/7 FX and commodities. Aggregation runs through
Decentralized Oracle Networks (DONs) of independent node operators using
Off-Chain Reporting (OCR): nodes fetch from multiple sources, agree
off-chain, and a single signed aggregate goes on-chain. Chainlink
self-reports $110 billion total value secured (Q2 2026 review, cited
December 2026); DefiLlama's figure for the same period is far lower
(~$39.4 billion, August 2026 snapshot) — the two methodologies count
different things, and neither should be quoted without the other. The
**Chainlink Runtime Environment (CRE)** is now the orchestration layer;
Functions and Automation were sunset on 30 June and 31 July 2026
respectively, and new work is directed to CRE. SWIFT announced a
production CCIP rollout at Sibos in September 2025, connecting 11,000+
banks.

**Pyth** is the leading first-party network: 120+ publishers (Cboe,
Jane Street, Wintermute, Binance, Two Sigma, Virtu, and others) submit
their own trading prices directly, rather than node operators scraping
public APIs. Each publisher submits a price with a confidence interval;
aggregation gives every publisher three votes (price, price + interval,
price − interval), takes the median as the aggregate, and derives the
aggregate confidence from the distance to the 25th and 75th percentiles
— so no single publisher can set the aggregate and fewer than a quarter
of bad publishers cannot move it. Every submission and aggregate is
signed and time-stamped. Feeds cover 1,300+ instruments across crypto,
equities, FX, commodities and rates, updating every 400 ms on Solana
and delivered cross-chain by Wormhole pull. **Pyth Pro** (formerly
Pyth Lazer, launched 24 September 2025) offers 1 ms updates for
institutions; **Pyth Indices** launched June 2026 with MarketVector.
In September 2025 Pyth partnered with Blue Ocean Technologies
(SEC-registered ATS) to publish overnight US equity prices on-chain,
and on 18 August 2026 a CFTC-registered exchange (Kalshi) named Pyth as
the settlement source for a copper futures contract. Two structural
changes in 2026 matter: Oracle Integrity Staking had its reward rate
set to zero in April 2026 (OP-PIP-103) — and across the programme's
whole life **no slashing proposal was ever submitted to the DAO** — and
Pythnet is being retired under OP-PIP-100, with Lazer/Pro and a data
marketplace as the successor infrastructure.

**RedStone** (modular: Core pull under 10 seconds, Classic push, and a
hybrid for perps/options with front-running protection) requires
multiple independent data providers to agree before a price is
accepted, and has integrated EigenLayer restaking so providers stake
assets slashable for inaccurate data. **API3** takes first-party
sourcing to its end: the data provider itself runs an Airnode and signs
its data directly on-chain; its dAPIs aggregate several such signed
first-party sources, and it pioneered OEV (oracle extractable value)
recapture, auctioning the right to update a feed and returning the
proceeds to the consuming protocol. **Tellor** is the optimistic
counterpoint: reporters stake TRB and submit data; anyone can dispute
by paying a fee; token-holder vote resolves; a wrong reporter is
slashed and the stake goes to the disputer.

### 1.3 Dispute mechanisms: the optimistic model is now the reference design

**UMA's Optimistic Oracle** (OOv2/OOv3) is the reference dispute
mechanism, and its largest user is Polymarket. The flow is: any proposer
posts an answer with a bond (typically $500–$750 USDC for Polymarket
markets, higher for high-volume ones) → a **2-hour liveness window** in
which anyone can dispute by posting a matching bond → if undisputed,
the answer finalises automatically; if disputed, it escalates to the
Data Verification Mechanism (DVM), a commit-reveal Schelling-point vote
by staked UMA holders in fixed 48-hour rounds. Over **99.8% of
assertions finalise without dispute**. The security invariant is stated
explicitly: **Cost of Corruption must exceed Profit from Corruption
(CoC > PfC)**, with CoC defined as 50% of UMA's market capitalisation.
Prediction markets had their breakout year in 2026: combined volume
across major venues hit $44.8 billion in June 2026, and Polymarket
cleared around $14 billion in monthly volume at the World Cup peak.

The lesson generalises beyond UMA: the optimistic pattern — *assume the
report is true, pay people to catch lies, escalate only on dispute* —
is now the standard way to settle anything that is not a continuous
price, and increasingly the way to settle contested prices too.
Tellor applies the same pattern to raw data reporting. The common
weakness is also documented: the system is only as strong as the layer
disputes escalate to, and a bond prices the cost of forcing a dispute,
not the value of the market being settled.

### 1.4 TWAPs: the protection is proportional to depth and window — and the mean matters

The modern understanding of TWAP manipulation, consolidated in 2026
analyses of Uniswap v2/v3, is quantitative:

- **Uniswap v2 (arithmetic mean).** A 15× spot spike held for one
  12-second block shifts a 30-minute TWAP by 9.3%:
  `(15P × 12 + P × 1,788) / 1,800 = 1.093P`. The round-trip cost of
  spiking a constant-product pool by factor f is
  `(T/2) × (√f + 1/√f − 2)` where T is pool TVL. On the Uniswap v2
  WETH/USDC pool on 22 June 2026 ($16.84M TVL), a 15× spike cost
  $18.1M — more than the pool's TVL, yet profitable against a $1B
  lending market at 80% LTV, where a 9.3% inflation unlocks $74.4M
  of over-borrowing. **Pool depth must scale with protocol TVL.**
- **Uniswap v3 (geometric mean).** v3 accumulates the *tick*
  (log-price), so the TWAP is a geometric mean. The same 15× spike
  for 12 seconds moves a 30-minute geometric TWAP by only
  `15^(12/1800) − 1 ≈ 1.8%`. To move a 30-minute geometric TWAP by
  20% in a single block, the spot price would have to move ~750
  billion times; holding the distortion for 5 blocks still needs a
  ~237× move. The residual vector is consecutive-block proposers
  under proof of stake, who can hold a manipulated tick across slots
  without arbitrageurs intervening.
- **The flip side is lag.** A 30-minute TWAP of a token that really
  falls 40% in five minutes still reports a much higher price — its
  own route to bad debt. Averaging buys manipulation resistance by
  selling reaction speed, and the exchange rate is set by the window.

The key distinction for this project: an on-chain AMM TWAP's security
comes from *pool depth and time*; an oracle-set TWAP over
operator-reported prices has no pool, so its security comes from the
*threshold and the source diversity*, and the window's job is only to
smooth single bad prints. The two must not be confused when borrowing
TWAP arguments from DeFi.

### 1.5 Settlement fixes: the anchor is the auction, and the auctions just got longer hours

Settlement practice across every venue in the registry is the same:
the settlement price is the **official closing auction price**, not the
last trade.

- **NYSE / Nasdaq.** The official closing price is set by the 4:00
  p.m. ET closing auction (Nasdaq Closing Cross; NYSE closing
  auction). This did **not** change when, on **6 December 2026**,
  Nasdaq and NYSE Arca launched overnight sessions (9 p.m.–4 a.m.
  ET), creating ~23-hour trading, 5 days a week ("23/5"). The
  official close is still the 4 p.m. ET auction, and it anchors the
  overnight sessions; overnight trading uses static price bands of
  20% around reference prices (the official close and the
  consolidated last sale as of 7:30 p.m.). (Sullivan & Cromwell
  client memo, November 2026; Nasdaq/NYSE Arca announcements,
  December 2026.)
- **B3.** Cash equities trade 10:00–17:55 Brasília time with a
  **closing call 17:55–18:00** (B3 Circular 050/2026-VNC, in force
  since 3 November 2026; previously 16:55–17:00). There is no normal
  after-market for stocks under the new timetable.
- **Gold.** The LBMA Gold Price is set twice daily (10:30 and 15:00
  London time) in an electronic auction run by ICE Benchmark
  Administration: 30-second rounds, imbalance tolerance normally
  10,000 troy ounces, 15 direct participants as of May 2026
  (methodology dated January 2026). It is a snapshot benchmark for
  unallocated gold — not a continuous price.
- **Bonds / CRI / CRA.** No exchange auction exists; the state of
  the art is end-of-day evaluated pricing from at least two
  independent vendors (the design already says this), and for
  Brazilian receivables the ANBIMA reference data. This leg is the
  weakest in the registry and has no fix to anchor to — it must be
  treated as a different, slower settlement class.

### 1.6 What failed in 2025–2026, and what it teaches

- **Chainlink, late 2025.** A deUSD feed on Avalanche printed $1.028
  (reportedly a VWAP reacting to an outlier trade), triggering
  $532,000 of liquidations on Euler; the triggering Ethereum trade
  had occurred ~25 minutes earlier. Separately, a Chainlink feed
  malfunction valued $0.02 of collateral at $5.8 million in a
  $1 million Moonwell exploit. Lesson: even the largest network
  misprices thin assets, and feed *configuration* (which assets,
  which thresholds) matters as much as the network.
- **Pyth, 22 May 2026.** An outage hit Pythnet and Hermes, halting
  core and sponsored feeds for four to six hours; Pyth Pro/Lazer
  stayed operational. Lesson: a single delivery path is a single
  point of failure even inside a decentralised network; the pull
  model needs a fallback path. (Pyth's 2021 BTC/USD flash print at
  $5,402 remains the textbook case for never ignoring the confidence
  interval.)
- **Synthetix cross-chain relay failures.** The relay carrying
  Chainlink data from Ethereum to Optimism/Base deployments fails
  (liveness, misconfiguration, congestion); destination markets stop
  receiving fresh prices, circuit breakers halt trading and freeze
  positions, and under-collateralised positions cannot be closed
  while bad debt accumulates. Lesson: cross-chain delivery is its
  own failure mode, distinct from the feed itself.
- **Dormant-market accounting attacks, November 2026.** HARD Lend
  (Kava) lost ~$3.8 million and MORE Markets (Flow EVM) a smaller
  sum — not by corrupting a price feed, but by corrupting the
  protocol's own internal accounting of what a position was worth
  (a dormant BUSD market). The write-up's conclusion is worth
  quoting in substance: classic oracle manipulation is now the most
  *frequent* cause of lending-protocol hacks and one of the
  *smallest* in dollars. Lesson: the oracle is not the only price
  that can lie; internal accounting needs the same adversarial
  review as the feed.
- **Flash-crash benchmark, Q2 2026** (indicative source, see evidence
  standard above): Chainlink deviations under 0.3% with 98.2% of
  updates within 30 seconds; Pyth under 0.5% at ~12 seconds; slower
  oracles correlated with 23% higher liquidation rates. Directionally
  consistent with the incident record: latency is a risk factor, not
  a convenience.

---

## 2. What this means for the project's 7-of-11 design

### 2.1 What the design already gets right

- **Threshold + median + outlier rule** is the standard shape. The
  1% discard rule and the "fewer than 2 sources → skip the round"
  rule match the industry's median-and-discard practice.
- **Settlement by fix, not by TWAP** is correct and is now the
  universal practice (see §1.5). The "fix fixes the amount owed; a
  live quote moves the money" rule is well founded.
- **Redemption never halts** is the right instinct — trapping holders
  is worse than a stale price — but see §2.3: as specified it is also
  the largest remaining hole.
- **BTC/USD as the common leg with the strongest diversity
  requirement** is correct. A corrupted BTC/USD corrupts every
  asset at once, and the design says so explicitly.

### 2.2 The adversarial review's "unanchored 80% of the time" claim is now out of date

The 2026-12-09 review computed that the NYSE is open 19.3% of the
week (32.5 of 168 hours), so the peg is unanchored ~80% of the time.
That arithmetic was correct on 9 December and is **no longer correct**:
since 6 December 2026, Nasdaq and NYSE Arca trade ~23 hours a day, 5
days a week, so a US equity has live, exchange-traded prices for
roughly **115 of 168 hours (~68% of the week)**. The official close is
still the 4 p.m. ET auction, so the *settlement* anchor is unchanged —
but the *live-price* anchor is now most of the week, not a fifth of it.

Three qualifications, all material:

1. **Overnight prices are thin and banded.** Static 20% bands, low
   volume, and no opening auction mean overnight prints are a weaker
   anchor than regular-session prints. They should be used, but with
   a wider disagreement tolerance and a lower weight than the
   regular session — not treated as equal to it.
2. **B3 did not follow.** Brazilian stocks still trade only
   10:00–17:55 BRT with no overnight session. The anchoring problem
   the review identified is still fully true for mPETR4, mVALE3,
   mITUB4, mBOVA11 and mMXRF11 — roughly half the registry.
3. **Gold never had the problem.** Spot gold trades near-continuously;
   the LBMA fix is a twice-daily settlement snapshot, not the live
   anchor. mXAU's anchoring is the strongest in the registry.

The review's conclusion should therefore be restated per asset class,
not retired: US assets are now anchored ~68% of the week (up from
19%), B3 assets remain anchored ~33% of the week (39 of 168 hours
including the closing call), gold is anchored continuously.

### 2.3 Where the design contradicts the state of the art — stated plainly

**1. There is no economic security at all.** The design's entire
defence against 7 colluding operators is that they are "independent
organizations, in different jurisdictions." Every production oracle
network in §1 secures honesty with money, not with adjectives:
Chainlink stakes LINK, Pyth stakes PYTH (even though its reward rate
is now zero and no slashing ever happened — which is itself a warning
that staking without enforcement is theatre), RedStone uses EigenLayer
restaking, Tellor and UMA use bonds plus slashing. A 7-of-11 threshold
with no stake, no slashing and no dispute path is *cryptographically*
sound and *economically* undefended: 7 operators who agree to lie
produce a valid threshold signature on a false price, and the median,
outlier rule, circuit breaker and halt all accept it, because all of
them trust the same 7 signatures. The adversarial review's collusion
finding stands, and the state of the art says the fix is economic,
not cryptographic — a bigger threshold (e.g. 9-of-13) only raises the
bribe price; it does not change the game.

**2. The TWAP is underspecified in the one place that matters.** The
spec fixes windows (1 minute liquid, 5 minutes illiquid) but not the
mean. An arithmetic mean over operator-reported prices inherits the
Uniswap v2 weakness: a short, extreme print moves the average linearly
(§1.4). A geometric mean over log-prices bounds that influence, as
Uniswap v3 demonstrated. With a 1-minute window the difference is
small in normal conditions and decisive in an attack: a single
corrupted round is 1/1 of a 1-minute arithmetic TWAP. The window is
also too short to do the job TWAPs are for — a 1-minute TWAP over
off-chain reports is a smoothing filter, not manipulation resistance.
The manipulation resistance in this design comes from the threshold
and the sources, and the spec should say that instead of implying the
TWAP provides it.

**3. The halt-and-redeem drain is real and unresolved.** The spec
halts minting and trading on a breaker but lets redemption continue
"at the last good TWAP." If the price is stale because the market
moved (not because the oracle lied), redeeming at the last good TWAP
lets holders exit at a price the market no longer supports, and the
loss lands on the collateral pool — the exact drain the review
identified. No production system in §1 allows unlimited exit at a
stale price: UMA's answer is a dispute window before settlement
finalises; Pyth's answer is a confidence interval that widens until
consumers refuse the price. The design needs one of these, not a
blanket "redemption never halts."

**4. The 1% disagreement rule is a binary version of a confidence
interval.** Pyth publishes price *and* dispersion, and consumers use
the width to decide how much to trust the price. The Mirror's rule
discards a source beyond 1% and halts above 1% disagreement — a cliff
edge. In a real crash, honest sources legitimately disagree by more
than 1% (different venues, different latencies), so the breaker will
fire exactly when the price matters most, and redemption at the last
good TWAP will be most wrong. A dispersion-aware rule (widen the
tolerance as dispersion rises, and degrade — e.g. raise collateral
requirements — instead of halting) matches the state of the art.

**5. "Two independent sources" is below the state of the art.** Chainlink
DONs aggregate many providers per feed; Pyth has 120+ publishers;
even RedStone requires multiple providers to agree. Two sources, one
of which can be a reseller of the other's feed, is a single point of
failure wearing a disguise. The spec's definition of independence is
good ("not two front-ends for the same feed") but the *number* is
thin, and there is no requirement that any source be first-party
(the exchange or market maker itself) rather than a second-hand API.

**6. FROST is labelled correctly but its liveness gap is not in the
spec.** ORACLE_SPEC.md says "FROST-style threshold Schnorr." That is
honest as a design label. What is missing is the ROAST wrapper: under
vanilla FROST a single disruptive operator can stall a signing round
indefinitely (§1.1), and the spec's operator-removal rule (misses >5%
of rounds in a quarter) is far too slow to catch a live liveness
attack — a stalled oracle set halts minting within minutes. The
key-generation ceremony is also unspecified: without ChillDKG or an
equivalent, the design implicitly trusts a dealer.

### 2.4 What the design should keep

- 7-of-11 is a defensible threshold *once* economic security exists;
  tBTC's 51-of-100 shows the direction of travel, but 11 operators is
  a reasonable Phase 1 size. Do not raise the threshold as a
  substitute for staking.
- The per-asset settlement fixes (§4 of the spec) are correct and
  should not change, except to add the new 23/5 overnight nuance for
  US assets (§2.2) and the B3 timetable change (§1.5).
- The 5-minute TWAP for illiquid assets and B3 after-hours is the
  right instinct; it needs a staleness bound (maximum age of the last
  good price) to go with it.

---

## 3. Recommendations, ranked by impact

### R1 — Add economic security: stake, slash, and a dispute path (highest impact)

This is the single largest gap, and the only one that addresses the
collusion finding. Concretely: each operator posts a bond in BTC,
slashable on proof of a false report (a report that disagrees with
the eventual settlement fix by more than a stated bound, or that the
operator set later contradicts); a dispute window (UMA's 2 hours is
the proven calibration) during which anyone can challenge a price by
posting a matching bond; escalation to a vote of the non-disputing
operators or to an external adjudicator. Size the bond so that
corrupting 7 operators costs more than the largest single-asset
exposure the system will carry (the CoC > PfC invariant, §1.3), and
publish the calculation. Without this, every other recommendation is
polish on an undefended threshold.

### R2 — Re-anchor the peg per asset class, using the new 23/5 reality

Replace the single "peg unanchored" framing with per-asset anchoring
rules: for US equities/ETFs, treat overnight-session prices (Nasdaq
Night Session, NYSE Arca overnight, or Chainlink Data Streams 24/5 /
Pyth Blue Ocean overnight feeds) as a live anchor with a wider
tolerance and lower weight than the regular session; for B3 assets,
keep the 5-minute TWAP plus last-fix anchoring and state the ~33%
anchored share honestly; for gold, use continuous spot with the LBMA
PM fix as settlement. This single change retires the review's most
alarming number for the US half of the registry while keeping the
honest warning for the Brazilian half.

### R3 — Specify the TWAP precisely and bound staleness

(a) Define the TWAP as a **geometric mean over log-prices** (Uniswap
v3 style), not an arithmetic mean. (b) Tie the window to the asset's
liquidity instead of a flat 1/5 minutes — the window's job is to make
manipulation cost more than the value at risk, so the window and the
collateral at risk must be sized together. (c) Add a **maximum age**
for the last good price (e.g. no mint/redeem on a price older than N
minutes, N set per asset class) and define redemption during a stale
period: redeem at the last good TWAP **minus a time-decaying haircut**,
or against the optimistic-dispute path of R1 — not at full value
indefinitely. This closes the halt-and-redeem drain.

### R4 — Replace the fixed 1% rule with a dispersion-aware rule

Publish price **and** dispersion (a confidence interval, Pyth-style:
median plus interquartile distance) in every oracle round. Scale the
response to dispersion: narrow dispersion → normal operation; widening
dispersion → raise the effective collateral requirement and widen the
halt threshold; extreme dispersion → halt minting (not redemption,
which follows R3's haircut rule). This stops the breaker from firing
on honest disagreement during real crashes, which is when the current
cliff-edge rule is most dangerous.

### R5 — Raise source diversity and require a first-party leg

Minimum **three** independent sources per asset (not two), with
independence defined to include ownership, infrastructure, and data
licensing — two APIs reselling the same vendor feed count as one
source. Where a first-party source exists (the listing exchange, a
market maker, or a feed like Pyth/Chainlink Data Streams that is
itself first-party), at least one of the three must be first-party.
For BTC/USD, keep the four-exchange median and add a staleness check
per exchange. This is the cheapest recommendation and should be done
first in implementation order, even though it ranks fifth in impact.

### Implementation order (cheapest first)

R5 (source rules — a spec edit) → R3 (TWAP definition — a spec edit
plus simulation changes) → R4 (dispersion — a spec edit plus a new
field in the price report) → R2 (anchoring rules — a spec edit plus
new overnight source legs) → R1 (economic security — the only change
that needs a mechanism design and a governance decision; do it last,
but do not ship Phase 2 without it).

---

## 4. Open questions only the project owner can decide

1. **Who stakes what, and who judges?** Operator bond size in BTC,
   slashing conditions, and the adjudicator for disputes: a vote of
   the non-disputing operators, a token-holder vote (UMA-style), or
   an external adjudicator? This is a governance decision, not a
   technical one, and it determines whether R1 is real or theatre —
   Pyth's zero slashing proposals in the entire life of its staking
   programme (§1.2) is the cautionary tale.
2. **Build the oracle set, or rent a leg of it?** Use Chainlink Data
   Streams and/or Pyth as one of the three sources per asset, or
   keep the set fully independent? Renting buys battle-tested
   infrastructure and 24/5 overnight coverage immediately; it also
   imports those networks' failure modes (§1.6) and their licensing
   costs, and it weakens the "no trusted third party" story.
3. **Are overnight prices first-class or indicative only?** For US
   assets, the 23/5 sessions give live prices ~68% of the week — but
   thin, banded, and without an opening auction. Treating them as
   equal to regular-session prices overstates their quality;
   treating them as indicative leaves the anchoring gain on the
   table. The weighting and tolerance for the night session need a
   decision.
4. **Redemption during a halt: never, or bounded?** The current rule
   ("redemption never halts") protects holders and creates the drain.
   The alternatives are a bounded pause, a time-decaying haircut
   (R3), or redemption against the dispute path (R1). Each trades
   holder protection against pool solvency differently, and the
   choice is a product decision.
5. **Threshold-signing stack: FROST + ROAST now, or MuSig2 first?**
   FROST + ChillDKG + ROAST is the state of the art but draft-stage
   (BIP-445, January 2026); MuSig2 is production today but n-of-n.
   The prototype can carry both — MuSig2 for the vault (already the
   case) and FROST/ROAST for the oracle set — but the spec should
   state which one the Phase 1 prototype actually implements, and
   what "FROST-style" means in code.

---

## Sources

Dated sources consulted 11 December 2026. Primary documents first;
secondary explainers labelled as such.

- Komlo, C. & Goldberg, I. — FROST: Flexible Round-Optimized Schnorr
  Threshold Signatures (SAC 2020); RFC 9591, June 2024.
- BIP-445 (FROST Signing Protocol for Bitcoin), draft, BIP number
  assigned 30 January 2026; ChillDKG BIP draft (Blockstream Research),
  in development. Via Spark, "Bitcoin Threshold Signatures: FROST vs
  ROAST vs MuSig2", spark.money/tools/bitcoin-threshold-signature-comparison
  (accessed 11 Dec 2026).
- Ruffing, T. et al. — ROAST: Robust Asynchronous Schnorr Threshold
  Signatures, ACM CCS 2022. Via Spark (above) and
  blog.malosdaf.tech/notes/threshold-and-mpc/threshold-signatures/roast/
  (accessed 11 Dec 2026).
- Threshold Network, "August 2026 Recap: Securing the Next Phase of
  tBTC", threshold.network/blog/august-2026-recap-tbtc-verifiable-bitcoin
  (accessed 11 Dec 2026).
- Chainlink Data Streams / Data Feeds / CRE. Via tiingo.com/blog/chainlink-oracle
  (Q1 2026: 24/5 US equity and ETF streams) and
  hivebook.wiki/wiki/chainlink-decentralized-oracle-network-for-smart-contracts
  (verified 6 Sep 2026: Functions/Automation sunset 30 Jun / 31 Jul 2026).
  TVS: Chainlink self-reported $110bn (Q2 2026 review) vs DefiLlama
  ~$39.4bn (Aug 2026 snapshot), via cryptocoinshow.com/learn/chainlink-vs-pyth/
  (updated 5 Dec 2026).
- Pyth Network. Via cryptoeconomics.com/institutions/pyth-network/
  (Oracle Integrity Staking reward set to zero April 2026, OP-PIP-103;
  no slashing proposal ever submitted; Pythnet retirement OP-PIP-100;
  Kalshi copper contract, 18 Aug 2026) and szyma.co/en/blog/companies/pyth/
  (24 Sep 2026: 120+ publishers, Pyth Pro/Lazer, Pyth Indices June 2026,
  Blue Ocean overnight equities Sep 2025).
- UMA Optimistic Oracle / DVM. Via tierzero.dev/blog/uma-optimistic-oracle-dispute-resolution-explained
  (2-hour liveness, $500–$750 bond, 48-hour commit-reveal rounds,
  99.8% undisputed) and chainvaluation.com/blogs/project-library/uma-protocol-dossier-optimistic-oracle-architecture-polymarket-settlement-economic-game-theory
  (CoC > PfC invariant; $44.8bn combined prediction-market volume,
  June 2026).
- RedStone / API3 / Tellor. Via blocksize.info/blog/how-oracle-price-feeds-work/
  (RedStone Core/Classic/hybrid, EigenLayer restaking; API3 Airnode
  dAPIs, OEV recapture; Tellor optimistic staking/dispute) and
  chainstack.com/learn/compare/defi-oracle-tools-comparison/ (accessed
  11 Dec 2026).
- Uniswap v2/v3 TWAP manipulation. Via blokz.dev/articles/the-accumulated-lie-twap-oracle-manipulation-and-the-cost-of-moving-time
  (30-minute arithmetic TWAP, 15× spike → 9.3% shift; cost formula;
  WETH/USDC pool, 22 Jun 2026) and orcacrypto.io/learn/advanced/oracles/
  (geometric mean; 750-billion-times single-block figure; PoS
  consecutive-proposer vector).
- LBMA Gold Price. Via goldwithus.com/how-is-the-gold-price-set/
  (IBA methodology, January 2026: 30-second rounds, 10,000 oz
  tolerance) and goldiew.com/guide/gold-spot-price-london-fix-methodology/
  (updated 2 Dec 2026: 15 direct participants as of May 2026).
- NYSE/Nasdaq official close and 23/5 trading. Via
  sullcrom.com/insights/memo/2026/November/Preparing-Issuers-23-5-Trading
  (overnight sessions from 6 Dec 2026; 4:00 p.m. ET closing auction
  unchanged; static 20% overnight bands) and
  cardanocapital.substack.com/p/23-hour-stock-trading-starts-dec
  (9 Dec 2026).
- B3 trading hours. Via calendarhours.com/b3-stock-exchange-hours/
  (reviewed 11 Dec 2026: closing call 17:55–18:00 from 3 Nov 2026,
  Circular 050/2026-VNC) and b3.com.br/en_us/solutions/platforms/puma-trading-system/for-members-and-traders/trading-hours/organized-otc/
  (official B3 timetable).
- Oracle incidents 2025–2026. Via cryptocoinshow.com/learn/chainlink-vs-pyth/
  (deUSD $1.028, late 2025; Moonwell; Pyth outage 22 May 2026, 4–6h;
  Pyth 2021 $5,402 flash print), ainvest.com/news/chainlink-oracle-error-triggers-532-000-liquidations-avalanche-2505/
  (deUSD, $532,000 Euler liquidations), chainscorelabs.com/protocol/synthetix/incidents-and-security-advisories/synthetix-cross-chain-oracle-relay-failures
  (relay liveness), hoge.gg/oracle-manipulation-dormant-market-accounting-2026/
  (HARD Lend/Kava, 14 Nov 2026, ~$3.8M; MORE Markets), and
  kyady.com/en/blog/defi-oracle-flash-crash-benchmark-analysis
  (Q2 2026 flash-crash benchmark — indicative source, see evidence
  standard above).

---

*Written 11 December 2026. Design v0.1 only — no oracle is deployed,
no mainnet, no real funds. This note changes no project file; it is
research input for the next ORACLE_SPEC.md revision.*
