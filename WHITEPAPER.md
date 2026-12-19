# Satoshi Mirror Exchange — Every Public Asset, Backed by Bitcoin, Tradable 24/7

**Protocol:** Satoshi Mirror Exchange
**Tokens:** mASSET — a synthetic mirror of a publicly priced asset.
mPETR4 mirrors Petrobras PN, mAAPL mirrors Apple, mSPY mirrors the
S&P 500 ETF, mXAU mirrors gold, and so on.
**Collateral:** bitcoin, locked on Bitcoin L1, wrapped as quantum-resistant
qBTC on the Mirror Chain.
**Status:** Design v0.1 — not deployed, not audited, no token exists, no real funds.
**Language:** American English.
**Siblings:** [Satoshi Dollar](https://github.com/ScorpionCodeBr/satoshi-dollar)
(one fiat, BTC-backed) and [Satoshi Forex DEX](https://github.com/ScorpionCodeBr/satoshi-forex-dex)
(every fiat, BTC-backed). Satoshi Mirror is the third member of the
family: every *asset*, BTC-backed.

## Abstract

Every stock, ETF, real-estate fund, bond, commodity and index on Earth
has one thing in common: a public price. Satoshi Mirror turns that
public price into a tradable synthetic, collateralized by bitcoin and
nothing else.

To mint US$ 10,000 of mAAPL you lock US$ 20,000 of bitcoin (200%
collateral ratio, the default). No Apple share is bought, no broker
holds your money, no custodian holds the underlying — because there is
no underlying to hold. The synthetic tracks the public price of Apple,
settles in bitcoin, and lives in your wallet. A short is the same mint
in reverse. An exchange that never closes, charges 0.05% per swap, and
lets anyone propose a new asset — provided the asset's price and
corporate actions are public — is the result.

Bitcoin is the collateral, not the product. Every synthetic minted is
bitcoin locked away, which makes bitcoin the settlement asset and the
reserve asset of a market far larger than itself. The residual trust is
stated plainly and never hidden: a 7-of-11 threshold oracle set, the
correctness of the vault and rollup code, and the honesty of public
price data.

This paper is a design document, not an investment offer and not
financial, legal, or tax advice.

---

## 1. Vision

The world's investable assets are worth roughly US$ 115 trillion in
listed equities alone (World Federation of Exchanges, approximate,
2024), about US$ 140 trillion in bonds (Bank for International
Settlements, approximate, 2024), and trillions more in funds,
commodities and real estate. Yet an ordinary person in Brazil who wants
to own a piece of Apple, of the S&P 500, or of a shopping mall in São
Paulo faces the same wall: a broker, an account, market hours, T+2
settlement, custody fees, exchange fees, and a 15% withholding tax on
the gain at sale — before the trade even has a chance to be profitable.

The wall is not a law of nature. It is the price of intermediation,
and intermediation exists because the traditional market needs someone
to hold the asset, someone to guarantee the trade, and someone to keep
the books. Bitcoin already solved the hardest of those three problems
for money itself: custody without a custodian, settlement without a
clearinghouse, books that anyone can read.

Satoshi Mirror applies the same move to everything else. If the price
of an asset is public — a ticker on B3, on Nasdaq, on the LBMA — then
a synthetic that tracks that price can be built from bitcoin alone.
The asset never needs to be bought, because the synthetic never claims
to *be* the asset. It claims to be worth what the asset is worth, in
bitcoin, at any moment, redeemable on demand. That claim is enforced by
overcollateralization, by an oracle that reports the public price, and
by liquidation when the collateral runs thin — not by a promise from a
company.

Three consequences follow, and they are the whole point of the project:

1. **One market, always open.** B3 closes at 17:00, the NYSE at
   16:00, gold fixes twice a day. A bitcoin-backed synthetic market
   has no close. A Brazilian can buy the mirror of Apple at 3 a.m. on
   a Sunday, and an American can buy the mirror of Petrobras during a
   Brazilian holiday.
2. **Anyone can propose an asset.** The listing rule is not "who you
   know" but "is the price public?" A stock, an ETF, a *FII*
   (Fundo de Investimento Imobiliário — a Brazilian listed
   real-estate fund), a *CRI* (Certificado de Recebíveis
   Imobiliários — a Brazilian real-estate receivables certificate) or
   a *CRA* (Certificado de Recebíveis do Agronegócio — the equivalent
   for agribusiness receivables): if it has a public ticker, two
   independent price sources, and public corporate-action data, it can
   be proposed. The long tail of the world's assets — the ones no
   broker bothers to list for foreigners — is where the advantage is
   largest.
3. **Bitcoin becomes the collateral of everything.** Every synthetic
   minted locks bitcoin. If the system works, demand for bitcoin as
   collateral grows with the market it mirrors, and bitcoin's role
   shifts from "an asset you hold" to "the asset other assets are
   built on." That is the self-referential loop in the title: the
   mirror gives bitcoin more value as collateral, and bitcoin's value
   makes the mirror safer.

## 2. Why bitcoin as collateral

Four properties, and no other collateral has all four at once:

- **Exogenous.** Bitcoin's price does not depend on the system that
  uses it as collateral. This is the lesson of Mirror Protocol on
  Terra (§11): when the collateral is your own algorithmic stablecoin,
  the collateral and the system fail together. Bitcoin can crash — and
  the paper prices that crash honestly in §3 — but it cannot crash
  *because* a synthetic was minted.
- **Bearer, verifiable, final.** Locked bitcoin is visible on Bitcoin
  L1 by anyone, at any time. Proof of backing is a query, not a
  quarterly report. No auditor needs to be trusted to confirm the
  collateral exists.
- **No issuer, no freeze.** There is no company that can halt
  redemptions, seize the collateral, or de-bank a minter. The vault is
  a Taproot script; the rules are code.
- **The deepest crypto collateral market.** Bitcoin is the most
  liquid, most widely held, and most battle-tested collateral in
  crypto. A synthetic backed by a smaller token inherits that token's
  liquidity risk on top of its own.

The honest counterpoint, stated now and priced in §3: bitcoin is
volatile. A collateral asset that can fall 50% in days demands a large
collateral ratio, active liquidation, and an insurance fund — all of
which this paper specifies with numbers, not adjectives. Volatility is
the cost of using the only collateral with the four properties above,
and the design pays it openly.

## 3. Collateral tiers and survival maths

### 3.1 The formula

A synthetic worth `V` in dollars is minted by locking bitcoin worth
`CR × V`, where `CR` is the collateral ratio of the asset's class.
After a bitcoin price move `b` and a mirrored-asset price move `a`,
the collateral ratio becomes:

```
CR1 = CR0 × (1 + b) / (1 + a)
```

The ratio falls when bitcoin falls *or* when the mirrored asset rises:
both shrink the cushion. A short position is the mirror image — its
ratio falls when bitcoin falls or when the asset *falls* — so the same
formula applies with the sign of `a` reversed, and the same tiers
govern both sides.

### 3.2 The tiers (decided, v0.1)

| Class | Assets | Target CR | Liquidation CR | Buffer |
|---|---|---|---|---|
| A | Large-cap liquid equities, broad ETFs, gold | 180% | 150% | 30 pts |
| B | Mid-caps, sector ETFs, FIIs, CRI/CRA, investment-grade bonds | 210% | 170% | 40 pts |
| C | Small-caps, single-name volatile, emerging, other commodities | 250% | 200% | 50 pts |
| — | Generic worked example in this paper | 200% | 150% | 50 pts |

The default target is **200%** with liquidation at **150%** — the
generic row above. A class then tightens or loosens the target around
it according to how fast the asset itself can move: the more volatile
the mirror, the thicker the cushion, because the cushion must absorb
*two* volatilities at once (bitcoin's and the asset's). The band that
decides between A and B is defined, with measured numbers, in
[ASSET_REGISTRY.md §5](ASSET_REGISTRY.md#5-class-volatility-bands-defined-8-december-2026):
90-day realized volatility, annualized, at or below 40% stays in A;
above it for two consecutive quarterly reviews moves the asset to B.
On 8 December 2026 that rule moved mNVDA from A to B — the first
asset the band has ever moved (ASSET_REGISTRY.md §7).

### 3.3 Why these numbers: bitcoin's volatility

Bitcoin's 30-day realized volatility runs around 60% annualized
(approximate, historical average — it has ranged roughly 40–100% in
recent years). Its worst drawdowns are fast and large: about −50% in a
day in March 2020, about −25% in days in November 2022 (FTX), and
several −30% corrections inside bull markets. Any collateral ratio
must survive a bad week, not a good year. The survival table below is
the design's answer, computed from the formula in §3.1 and verified by
`simulate.py`.

### 3.4 The survival table

| Scenario | Generic 200% / liq 150% | Class A 180% / liq 150% | Class B 210% / liq 170% | Class C 250% / liq 200% |
|---|---|---|---|---|
| BTC −10%, asset flat | 180.00% ok | 162.00% ok | 189.00% ok | 225.00% ok |
| BTC −25%, asset flat | **150.00% at the line** | 135.00% LIQ | 157.50% LIQ | 187.50% LIQ |
| BTC −33%, asset flat | 134.00% LIQ | 120.60% LIQ | 140.70% LIQ | 167.50% LIQ |
| BTC −50%, asset flat | 100.00% LIQ | 90.00% LIQ | 105.00% LIQ | 125.00% LIQ |
| BTC −10%, asset +10% | 163.64% ok | 147.27% LIQ | 171.82% ok | 204.55% ok |
| BTC −25%, asset +10% | 136.36% LIQ | 122.73% LIQ | 143.18% LIQ | 170.45% LIQ |
| BTC −50%, asset +10% | **90.91% LIQ** | 81.82% LIQ | 95.45% LIQ | 113.64% LIQ |

Three readings, all verified in `simulate.py`:

1. **A 200% position survives a 25% bitcoin fall at a flat asset
   price — exactly at the liquidation line** (200% × 0.75 = 150%).
   The line is inclusive: a position sitting on it is liquidated,
   because the next tick can only be worse and a keeper needs a
   margin of safety. A 33% fall needs a top-up or liquidation
   (134.00%).
2. **The simultaneous shock is the killer.** Bitcoin −50% *and* the
   asset +10% takes a 200% position to **90.91%** — undercollateralized,
   worth less than the synthetic it backs. That gap is what the
   insurance fund (§10) exists for: it pays the difference so
   redeemers are still made whole, up to its size.
3. **The maximum survivable flat-asset bitcoin drop is modest:**
   16.67% for Class A, 19.05% for Class B, 20.00% for Class C, 25.00%
   for the generic 200% example. The buffer is the distance between
   target and liquidation (30/40/50 points), and it is spent fast in
   a bitcoin crash. This is the honest limit of the design: these
   ratios buy hours and days, not invulnerability. The mitigations
   are partial liquidation that restores the ratio to target (§10),
   the insurance fund, and — for the minter — the ability to top up
   collateral at any time before the line is crossed. A minter who
   watches their position and tops up is never liquidated by a
   survivable move; liquidation is the penalty for inattention, not
   for bad luck alone.

### 3.5 Worked mint examples

Illustrative prices, dated 8 December 2026 (not live quotes), except
BTC/USD US$ 47,500, the documented live level that day (see §9 and
the Satoshi Forex DEX whitepaper §3.7). USD/BRL 5.68, PETR4 R$ 38.50,
AAPL US$ 270.00, SPY US$ 680.00, MXRF11 R$ 10.20.

- **US$ 10,000 mAAPL at 200% CR:** collateral US$ 20,000.00 =
  **0.421053 BTC** (20,000 / 47,500). That is 37.0370 mAAPL at
  AAPL US$ 270.00.
- **R$ 10,000 mPETR4 at 200% CR:** R$ 10,000 = US$ 1,760.56 at
  USD/BRL 5.68; collateral US$ 3,521.13 = **0.074129 BTC**. At its
  Class A target of 180% it would be **0.066716 BTC**. That is
  259.74 mPETR4 at PETR4 R$ 38.50.
- For reference: US$ 10,000 mSPY = 14.7059 mSPY; R$ 10,000 mMXRF11 =
  980.39 mMXRF11.

### 3.6 Why not 150–250% flat, and why not more?

Álesson's proposal was 150–250%. The tiered design keeps his range
and gives it structure: 150% is the *liquidation line*, never the
target — minting at 150% would leave zero room for the next tick.
250% is the Class C *target*, the thickest cushion, reserved for the
assets that need it. A flat 300%+ ratio would be safer on paper and
dead on arrival in practice: it triples the capital a minter must
lock for the same exposure, and capital efficiency is what decides
whether anyone mints at all. The tiers are the compromise, and the
survival table is the receipt: anyone can check what each tier
survives and decide whether it is enough.

## 4. qBTC and the Mirror Chain: wrapping bitcoin for speed, with quantum resistance

### 4.1 The problem with wrapping bitcoin today

Bitcoin L1 settles in ~10 minutes, charges fees that spike with
congestion, and cannot run an order book. A 24/7 exchange needs
2-second settlement and sub-cent fees. The usual answer — a wrapped
bitcoin on another chain (wBTC, tBTC) — introduces a custodian or a
federation that can freeze, steal, or fail. Satoshi Mirror refuses
that trade: the wrap must be as trust-minimized as the vault it feeds.

### 4.2 qBTC: the design (decided, v0.1)

**Quantum-Resistant Wrapped BTC (qBTC)** is minted 1:1 against bitcoin
locked on Bitcoin L1, and it is the only collateral token inside the
system. The rules:

- **Lock on L1, mint on the rollup.** Bitcoin is locked in a Taproot
  MuSig2 vault on Bitcoin L1 — a 2-of-2 style multisignature with
  aggregated Schnorr keys, so the vault address looks like an ordinary
  Taproot output and reveals nothing about its structure until spent.
  The bitcoin never leaves L1 custody logic: no bridge holds it, no
  federation can move it. qBTC is minted 1:1 on the Mirror Chain
  against a zero-knowledge proof of the lock.
- **Mirror Chain.** A Bitcoin-anchored ZK rollup: 2-second blocks,
  batch settlement to Bitcoin L1 every 10 minutes, fees under
  US$ 0.01 per transaction. The rollup holds accounting only — it
  never holds user bitcoin. A censored user can force-exit to L1
  within 7 days with a proof of ownership (same mechanism as Satoshi
  Dollar / Satoshi Forex DEX).
- **Burn to unlock.** Burning qBTC on the rollup authorizes release
  of the same bitcoin from the L1 vault. Mint and burn are the only
  two crossings, and both require the vault authorisations in §4.3.
- **Fresh address per lock.** Every lock uses a fresh Taproot address,
  so one compromised key compromises one vault, not all of them. But
  the claim this bullet used to carry — 'public keys are never
  exposed until spend' — is wrong for Taproot and is struck here:
  the vault's aggregate public key is committed on-chain at lock
  time, and a quantum attacker who sees it can derive the private
  key from it (§4.3, QUANTUM_WRAP_SPEC.md §5.1). Fresh addresses
  limit the blast radius; they do not hide the key.

### 4.3 Quantum resistance: hybrid signatures, honestly scoped

A cryptographically relevant quantum computer would break ECDSA and
Schnorr — the signatures Bitcoin uses today — by deriving private keys
from exposed public keys. The design defends in layers, and states
plainly where each layer lives:

| Layer | Mechanism | Where it lives |
|---|---|---|
| Address hygiene | Fresh address per lock; limits a break to one vault — but a Taproot vault's aggregate key is public at lock time, so this is blast-radius control, not hiding | L1 vaults, from day one |
| Wrap / burn authorisation | **ML-DSA-65** (Dilithium, NIST FIPS 204) hybrid-signed with Schnorr: every mint and burn needs both a Schnorr and an ML-DSA-65 signature | Rollup + vault authorisation layer |
| Key exchange | **ML-KEM-1024** (NIST FIPS 203) for oracle and operator key exchange | Oracle set, rollup operators |
| Long-term vault keys | **SPHINCS+** (hash-based, NIST FIPS 205) for the vault's long-term authorization keys | L1 vault authorisation |
| Key rotation | PQC keys rotate on a published schedule (annual rotation, plus rotation on any suspected compromise); old keys are revoked on-chain | Protocol parameter |
| Emergency pause | If a cryptographically relevant quantum computer is credibly demonstrated, minting pauses automatically on oracle attestation until the migration is complete | Protocol circuit breaker |

The honest scope, stated now so nobody over-reads the claim: **PQC
adds signature size (~3.3 kB for ML-DSA-65) and verification cost, so
it lives on the rollup and the vault authorisation layer, not in every
L1 spend.** Bitcoin L1 itself still verifies ECDSA/Schnorr, and a
fully post-quantum L1 spend is impossible until Bitcoin itself adopts
post-quantum addresses. What the design buys today is: (a) a break of one vault's key does
not break the others (fresh addresses), but the Taproot aggregate
key is public from lock time — the L1 backing gap, below, (b) the
*authorization* to move
wrapped bitcoin requires a quantum-resistant signature, so a quantum
attacker who breaks Schnorr still cannot mint or burn qBTC, and
(c) a migration path — when Bitcoin adopts PQC addresses, the vaults
migrate to them, and the SPHINCS+ long-term keys are already in place.
"Quantum-resistant wrapping" means the wrap layer is quantum-resistant;
it does not claim Bitcoin L1 is. Any document that claims otherwise is
selling something.

**The L1 backing gap (found 8 December 2026, by Álesson).** The
layers above protect the rollup and the authorisation to move qBTC.
They do not protect the bitcoin backing it. The L1 vault is a
Taproot MuSig2 output: its aggregate public key is visible
on-chain from the moment the lock is created. A cryptographically
relevant quantum computer derives the vault's private key from
that public key (Shor's algorithm) and spends the vault directly,
bypassing the rollup entirely — the PQC signatures are never even
consulted. The qBTC would keep existing on the rollup, unbacked.
The 5% insurance fund cannot cover a total loss of backing, and
the emergency pause only stops new minting; it cannot un-steal
bitcoin already locked. Mitigations under research (Phase 1):
P2WSH vaults, which hide the public key behind a hash until spend
(at the cost of Taproot's privacy and aggregation, and still facing
a race in the mempool at spend time); hash-based (STARK) proof
verification for vault release, which is research-grade at ~4 MvB
of on-chain data per assertion — BitVM2 as built verifies Groth16
proofs, cannot verify an ML-DSA signature, and its pairing-based
layer falls to Shor, so the "BitVM2 PQC-gated vault" earlier drafts
named does not exist as described (QUANTUM_WRAP_SPEC.md §5.1); and,
as the real fix, a Bitcoin
soft fork adopting post-quantum addresses. Until one of those
lands, 'quantum-resistant wrapped BTC' describes the wrap, not
the backing — and this paper will not claim otherwise.

### 4.4 Why a dedicated chain, not an existing L2?

Three reasons, in order of importance. First, **fees and finality**:
the Mirror Chain is tuned for one workload (mint, swap, liquidate)
at 2-second blocks and sub-cent fees, with batch settlement to L1
every 10 minutes — no competition with unrelated traffic. Second,
**PQC by default**: the chain's account and authorisation layer is
built hybrid post-quantum from genesis, rather than retrofitted onto a
chain that was not designed for 3.3 kB signatures. Third,
**sovereignty of the rules**: the chain's only job is mirroring
assets; its upgrade path, fee schedule and circuit breakers answer to
the protocol, not to a general-purpose L2's governance. The cost is
real — a new chain is a new thing to secure — which is why the chain
holds no bitcoin and every exit is provable on L1. The rollup choice
is decided (DECISIONS.md §2): a dedicated Mirror Chain with hash-based
proofs only; the qBTC design above does not depend on any external chain.

## 5. Oracle and settlement fixes

### 5.1 The oracle set

- **7-of-11 threshold.** Eleven independent oracle operators —
  different organizations, infrastructure, and jurisdictions —
  signing with a FROST-style threshold scheme. Seven signatures are
  needed for any price to be accepted. (Satoshi Dollar and Satoshi
  Forex DEX use 5-of-7; Mirror raises both numbers because the asset
  surface is far larger and a single corrupted feed can now drain a
  whole asset class, not one currency.)
- **At least 2 independent price sources per asset**, plus the
  settlement fix in §5.2. A source more than 1% from the median is
  discarded for that round.
- **TWAPs:** 1-minute TWAP for liquid assets (NYSE/Nasdaq large caps,
  broad ETFs, gold), 5-minute TWAP for illiquid assets and for B3
  after-hours, when the underlying market is closed and the last print
  is stale. Mint, redeem, liquidation and settlement use the TWAP;
  the AMM re-centres on the 5-minute TWAP.
- **BTC/USD** comes from the same exchange set as Satoshi Dollar
  (Binance, Coinbase, Kraken, Bitstamp, median) — the collateral leg
  of every price, so it gets the strongest diversity requirement.

### 5.2 Settlement fixes, per asset class

A TWAP tells you what the price *was*; a fix tells you what the
market *agrees* it is at a defined moment. Settlement, corporate
actions and the daily roll use the fix:

| Asset class | Settlement fix |
|---|---|
| Brazilian stocks / FIIs / ETFs (B3) | B3 closing auction (call de fechamento) |
| US stocks / ETFs (NYSE, Nasdaq) | Official closing price (NYSE/Nasdaq close) |
| Gold | LBMA PM fix |
| CRI / CRA (basket, Phase 2) | ANBIMA / B3 reference data for the underlying receivables |
| Indices | Official index close from the index provider |
| Bonds | End-of-day evaluated pricing from two independent vendors |

The rule, borrowed from Satoshi Forex DEX: **the fix fixes the amount
owed; a live quote moves the money.** A DLC-style settlement written
against a fix is unambiguous and auditable; execution between fixes
uses the live TWAP.

### 5.3 Circuit breaker

Minting and trading for an asset halt automatically if:

- its price moves **more than 10% in 5 minutes** without corroboration
  from a second independent source, or
- oracle disagreement exceeds **1%** (the spread between the highest
  and lowest accepted oracle reports), or
- a settlement fix is missing or delayed beyond its publication window.

Redemption never halts for a circuit breaker alone: a holder can always
exit at the last good TWAP, minus the redeem fee. Halting mint while
keeping redeem open is the asymmetry that protects holders without
trapping them.

Emulated so far: both AMM pools latch a trading halt on
any of the three triggers (`prototype/amm.py`,
`prototype/amm_ranges.py`; halt-lifting below), spot mint (long and short)
refuses a print more than 10% from the symbol's last accepted mint
print unless corroborated (`prototype/mirror_chain.py`, judge in
`prototype/decisions.py`), and the perp book refuses an open
(long or short) on the same terms against its last accepted open
print (`prototype/perps.py`) — checked before settle-on-open, so
a refused open cannot settle the existing book's variation
margin at the suspect print either. The reference print moves
only on an accepted mint/open, never on an exit — a dust redeem
or close at a manipulated print must not reset the reference and
unlock a large mint or open there. The BTC/USD leg carries the same breaker in both books: a mint
or perp open whose BTC/USD print moved more than 10% from the
last accepted mint/open's BTC print (one global reference per
book) is refused unless the BTC leg itself is corroborated —
an inflated BTC print would otherwise shrink the qBTC
collateral or margin posted for the same USD debt or margin
requirement and open undercollateralised or undermargined, and
asset corroboration (an ex-date drop) never corroborates the
BTC leg, nor vice versa. In the perp book the check also runs
before settle-on-open, so a refused open cannot convert the
existing book's variation margin at the suspect BTC print. The
5-minute window and corroboration are caller inputs in the
emulation. The second trigger is wired in both books too: a mint
or perp open reporting an oracle spread (highest minus lowest
accepted report) above 1% on either the asset or the BTC/USD leg
is refused — exactly 1% passes, one basis point beyond halts —
and corroboration of the move never overrides it, because
sources disagreeing by more than 1% leave no print to
corroborate. In the perp book the refusal also precedes
settle-on-open. The spread is a caller input in the emulation;
the Phase 1 ledger already requires measured dispersion under
the same 100 bps cap. The third trigger is wired in both books
too: a mint or perp open reporting the asset's settlement fix
still unpublished beyond its declared publication window is
refused — exactly at the window's end passes, one minute
beyond halts — and corroboration never overrides it, because
a corroborated TWAP is not the fix settlement is written
against. In the perp book the refusal also precedes
settle-on-open. The window is per fix (a B3 closing auction, a
NYSE official close and the LBMA PM fix publish on different
schedules, declared at listing), never a universal constant;
due time and window are caller inputs in the emulation, and
the two must be reported together or not at all — a delay
without its window judges nothing and is refused rather than
silently accepted. A tripped trigger now latches a
per-symbol halt in both books instead of refusing one
mint/open and forgetting (ORACLE_SPEC §5): any of the three
triggers latches, the uncorroborated >10% move included, so
a later corroborated print still waits -- corroboration
arriving after the trip is what clean rounds exist to prove.
The halt lifts automatically after two consecutive clean
oracle rounds reported to the book (disagreement strictly
under 1% -- exactly 1% does not trip but is not clean --
with a second source corroborating; any non-clean round or
fresh tripping attempt resets the count, and mint/open
attempts never count as rounds), or by a 7-of-11 oracle vote
once the halt has lasted more than 1 hour (exactly 60
minutes is not enough; a halt latched without a clock input
fails closed for the vote). Exits and tier-mates never halt;
a BTC-leg trip latches the attempted symbol, not yet the
whole system. The same halt-lifting rule now binds both
AMM pools (`prototype/amm.py`, `prototype/amm_ranges.py`),
and all three triggers reach them: an oracle update
reporting disagreement over 1% (exactly 100 bps passes)
or a settlement fix still unpublished beyond its declared
window (exactly at the window's end passes; the two fix
inputs together or not at all) latches the pool's halt
exactly as an uncorroborated >10% move does -- trading
and deposits stop, LP withdrawal never does, the tripping
print is not taken, and corroboration overrides neither
trigger, for the same reasons as in the books. Spread and
fix inputs are caller inputs (`None` = unreported);
malformed or half-reported inputs refuse without
latching. A later accepted update -- corroborated or within 10% --
moves the oracle price (and recentres the auto-centred
pool) but never lifts the halt and never counts as a clean
round, because section 5.3 halts trading, not oracle
ingestion. Trading reopens only after two consecutive
clean rounds reported to the pool (`report_oracle_round`)
or a 7-of-11 vote (`lift_breaker_halt`) once the halt has
lasted strictly more than 60 minutes; a halt latched
without a clock input fails closed for the vote. The tier
router broadcasts the trigger, round and vote inputs to
every tier; the emulated testnet deployment passes them
through per pool, so one asset's disagreement or missing
fix halts that pool alone.

### 5.4 Corporate actions: price only — no income

This is the rule Álesson asked to be stated plainly, because the
first draft of this paper got it wrong: **the mirror pays no
dividends, no rents, no coupons, no interest.** A synthetic is not
the asset. Holding mAAPL is not owning Apple; holding mMXRF11 is
not owning the shopping mall. You gain when the price rises — or
when it falls, if you are short — and that is all the mirror ever
pays.

Why there is nothing to pass on: nobody in the system holds the
underlying. A real Apple shareholder receives US$ 1.07 a share a
year because Apple pays it; a real SPY holder receives ~US$ 7.58 a
share over the last four quarters; a real MXRF11 holder receives a
monthly distribution because tenants pay rent. The mirror holds no
shares, no quotas, no receivables — it holds bitcoin, and bitcoin
pays nothing. There is no dividend, rent or coupon entering the
system to distribute. The synthetic tracks the **price return** of
the asset, not its total return, and the income gap is a real,
compounding cost of the mirror: at SPY's ~1.04% trailing yield, a
holder of US$ 10,000 of mSPY forgoes ~US$ 104.64 a year that the
real holder receives (verified in `simulate.py` §(h)); at AAPL's
~0.31%, ~US$ 30.22 a year. At MXRF11's 13.57% trailing yield, a
holder of R$ 10,000 of mMXRF11 forgoes R$ 1,357.39 a year
(US$ 237.72) — the sharpest drag in the registry, and monthly
income the real holder receives tax-exempt (verified in
`simulate.py` §(h)). Small in one year, material over a
decade — and the paper states it instead of hiding it behind a
"mirrored" label.

What the oracle still tracks, and what it does:

- **Stock splits / reverse splits / bonus shares:** the synthetic
  amount is adjusted by the split ratio; no value changes hands.
  A split is arithmetic, not income, so it is mirrored in full.
- **Ex-dates and distribution amounts:** reported by the oracle for
  transparency, so that the price drop on an ex-date is read as a
  distribution, not as a crash — it must never trip the §5.3
  circuit breaker, and it must never be mistaken for a liquidation
  event. The amounts are published; they are not paid.
- **Rights issues / spin-offs:** Phase 2. A spin-off is treated as a
  new asset proposal (it needs its own price sources); until it
  lists, its value is not distributed — the mirror tracks the
  ex-spin-off price only.

### 5.5 The income mechanism that does not work here — checked and retired

Álesson challenged the CFD idea, and on checking it he is right —
for this design. The textbook case for it runs like this: when a
stock goes ex-dividend, its price falls by roughly the dividend, so
a true short gains from the fall exactly what the dividend costs
them, and charging the short is neutral, not a disadvantage. That
reasoning is correct for a true short. It does not apply to the
Mirror's counterparty as this paper defined it.

Take AAPL at US$100, dividend US$2, price falling to US$98 on the
ex-date. A true short holding −10 shares gains US$20 from the fall
and pays US$20 of dividend — net zero from the event. A hedge
provider gains US$0 from the fall, because their payoff is tied to
bitcoin, not to AAPL — charging them US$20 is a pure loss of
US$20. The collateral pool is no better: its 'gain' from the fall
is only debt relief that mirrors the long holder's token loss, not
a realizable profit, so paying the dividend out of it is also a
pure loss. In both cases the counterparty bet only on the face
value of the asset, and the imposed payment is an initial
disadvantage — exactly as Álesson put it.

The only leg to which the CFD logic genuinely applies is the
inverse minters, who are true shorts and do capture the drop. But
a transfer between matched long and short legs can only pay what
the smaller leg holds: if long open interest exceeds short open
interest — the normal case — the shorts cannot fund all longs'
dividends, and the remainder has no funder at all. Minting the
remainder from nothing would be unbacked issuance.

So the mechanism is retired as a general solution. It is not a
Phase 3 option waiting for a decision; it is a design that fails
its own fairness test in this system, and §14.8 records it that
way. The price-only rule of §5.4 is not a placeholder until income
is built — it is the rule, because in this design there is no party
that can fairly be made to pay the income. A dividend can only be
paid by someone who received it, or who gained from the price drop
that mirrors it, and in the Mirror neither party exists in the
required form. The withholding-tax problem and the
oracle-adjudication problem still stand, but they are no longer
the deciding reasons — fairness is.

## 6. Asset listing and the registry

### 6.1 Permissionless proposal, not permissionless listing

Anyone can propose an asset. No asset lists itself. A proposal must
show:

1. A public ticker / ISIN.
2. At least **2 independent public price sources**.
3. Public corporate-action data (splits and ex-dates, so a price drop on an ex-date is read as a distribution, not a crash — §5.4).
4. **90-day average daily volume** above the threshold: US$ 1,000,000/day
   for equities/ETFs, R$ 500,000/day for B3 stocks and FIIs.
5. No insider-only pricing: if the price is only knowable to
   insiders, the asset cannot be mirrored.

The proposer posts a **class-tiered listing bond** (DECISIONS.md §7:
US$ 500 / 1,000 / 2,500 for Classes A / B / C, paid in BTC at the TWAP,
crowdfundable), slashed 100% on fraud (a fake ticker, fabricated volume,
a dead source) and 25% on spam or incomplete proposals. A **7-day
challenge period** follows, during which anyone can contest the
proposal with evidence; then an oracle-diversity review confirms the
sources are genuinely independent (not two front-ends for the same
feed); then the asset lists in a class (A, B or C, §3.2). Fraud and
spam verdicts are adjudicated by the 11 operators with conflicted
operators recused (DECISIONS.md §7 addendum): fraud needs 9-of-11,
spam 7-of-11, both with anchored evidence, and no verdict within
14 days of the challenge close defaults to no slash — silence can
delay a listing, never confiscate a bond. A listing
can be challenged again later if a source dies or volume collapses
below threshold for 30 days — delisting freezes minting, never
redemption.

### 6.2 The first twelve (proposed, v0.1)

Full detail in [ASSET_REGISTRY.md](ASSET_REGISTRY.md). Summary:

| mASSET | Mirrors | Market | Class | Fix |
|---|---|---|---|---|
| mPETR4 | Petrobras PN | B3 | A | B3 closing auction |
| mVALE3 | Vale ON | B3 | A | B3 closing auction |
| mITUB4 | Itaú Unibanco PN | B3 | A | B3 closing auction |
| mMXRF11 | Maxi Renda FII | B3 | B | B3 closing auction |
| mBOVA11 | iShares Ibovespa ETF | B3 | A | B3 closing auction |
| mAAPL | Apple | Nasdaq | A | Nasdaq official close |
| mNVDA | Nvidia | Nasdaq | B | Nasdaq official close |
| mMSFT | Microsoft | Nasdaq | A | Nasdaq official close |
| mSPY | SPDR S&P 500 ETF | NYSE Arca | A | NYSE official close |
| mQQQ | Invesco QQQ (Nasdaq-100) | Nasdaq | A | Nasdaq official close |
| mXAU | Gold (spot) | LBMA / OTC | A | LBMA PM fix |
| mEWZ | iShares MSCI Brazil ETF | NYSE Arca | B | NYSE official close |

Notes on the choices: there is **no mBTC** — mirroring bitcoin with
bitcoin collateral is circular and adds nothing. Gold is mXAU, not
mGLD, so the ticker names the asset (gold), not one fund that tracks
it. Gold is the sole commodity in Class A at launch: it is the deepest
commodity market on Earth, with realized volatility far below bitcoin's,
and the LBMA fix is the most audited price in commodities; other
commodities (oil, silver, agriculture) start in Class C. mEWZ is the
bridge asset: a Brazilian can buy the mirror of a US-listed Brazil ETF
at 3 a.m., and an American can buy the mirror of Brazil without a B3
account. Single-name CRI/CRA have no public ticker, so they enter in
Phase 2 as a basket synthetic (mCRI-BASKET) built from ANBIMA/B3
reference data — the honest way to mirror an asset class that trades
over the counter.

### 6.3 The proposal template

A proposal is a short public document (see ASSET_REGISTRY.md §3):
ticker, ISIN, market, class requested, the two (or more) price
sources with URLs, the corporate-action source, 90-day average daily
volume with the calculation shown, the settlement fix, and the
proposer's bond transaction. A proposal that cannot show its volume
arithmetic is not a proposal; it is a wish.

## 7. Trading: mint, redeem, AMM, short

### 7.1 Mint and redeem (the backstop, always available)

- **Mint:** lock qBTC worth `CR × V` (CR from the asset's class,
  §3.2) at the 1-minute TWAP (5-minute for illiquid), pay the 0.10%
  mint fee in qBTC on top of the collateral, receive `V` of mASSET;
  debt and supply are both `V`, and the insurance target is 5% of
  that supply (the Mirror Chain emulation books it exactly this
  way). Minting is permissionless — no account, no KYC at the
  protocol level. Stated divergence (2026-12-18): the Phase 1 local
  ledger prototype instead nets the fee out of minted accounting,
  as its own plan specified — a US$ 10,000 mint books 999,000 cents
  of supply, liquidation debt stays gross (1,000,000 scaled), and
  its 5% target is 49,950 cents on the net supply. That basis is
  conservative toward holders and can overstate a liquidation gap
  by at most the scaled mint fee (1,100 cents in the shock demo);
  unifying the prototype to the design basis needs a state
  migration and is a recorded queue item, not a silent difference.
- **Redeem:** burn mASSET, receive qBTC worth `V` at the TWAP, minus
  the 0.10% redeem fee. Redemption is the guarantee that makes the
  peg real: if mASSET ever trades below its oracle value on the AMM,
  arbitrageurs buy it and redeem it for the full value until the gap
  closes. Redemption never halts for a circuit breaker alone (§5.3):
  the breaker halts minting and trading, and in the emulation redeem,
  top-up and liquidation never consult a breaker, asset or systemic
  halt at all — exits stay open at the last good price, minus the
  redeem fee. (An earlier sentence here excepted a "short automatic
  circuit breaker"; the code and §5.3 never did that. Corrected
  2026-12-18.)
- **Top-up and partial close:** a minter can add collateral or redeem
  part of a position at any time, with no fee beyond the standard
  mint/redeem fee on the amount moved.

### 7.2 AMM pools (the fast path)

mASSET/qBTC concentrated-liquidity pools, centred on the oracle price,
re-centred automatically as the 5-minute TWAP moves. A swap is one
rollup transaction: instant, atomic, **0.05% fee**. Liquidity providers
earn the fee; their risk is the peg risk of the synthetic, not
directional exposure beyond that — and the peg is enforced by the
mint/redeem backstop in §7.1, which bounds how far a pool can deviate
before arbitrage corrects it.

Worked swap, verified in `simulate.py`: swapping US$ 10,000.00 of
qBTC for mAAPL at AAPL US$ 270.00 costs a US$ 5.00 fee and nets
US$ 9,995.00 = 37.0185 mAAPL. A US$ 2,000.00 swap costs US$ 1.00 and
nets US$ 1,999.00. The fee is the same percentage at US$ 50 as at
US$ 5 million — the market is not priced for size.

Emulated 2026-12-16 (`prototype/amm.py`, exact integer/Fraction
arithmetic): concentrated liquidity as virtual reserves centred on
the oracle, the 80/20 LP/insurance fee split, a 1% depeg guard that
refuses trades pushing the price further from the oracle while
always allowing corrective arbitrage, the §5.3 circuit breaker
latching a trading halt (never LP withdrawal) on an
uncorroborated >10% oracle move -- lifted only by two
consecutive clean oracle rounds or a 7-of-11 vote after more
than 1 hour, never by a single accepted update (§5.3) -- and
a router that quotes the pool against the
mint/redeem backstop and names the better path. Recentring for a
moved oracle preserves real reserves exactly and the invariant
within integer minor-unit rounding, and refuses
beyond roughly multiplier² from the centre — auto-recentring has a
range, and whether it beats LP-chosen ranges is an open design
question the emulation now makes measurable. The other side is
emulated too (2026-12-16, `prototype/amm_ranges.py`): LP-chosen
concentrated ranges where only in-range positions earn the fee
and an out-of-range position sits single-sided earning nothing,
under the same fee split, depeg guard and circuit breaker -- but
a corroborated oracle move recentres nothing, because the ranges
are the LPs' choice. Equal liquidity earns equal fees while
active, yet the narrow range in the tests ties up under a
quarter of the wide range's capital; which design wins is now a
measurement over price paths, not a preference.

### 7.3 Short: the inverse mint

A short is an inverse mint, not a borrowed asset. To short US$ 10,000
of mAAPL at 200% CR you lock US$ 20,000 of qBTC and receive a position
that *gains* when Apple falls and *loses* when it rises — the same
collateral tiers, the same liquidation lines, with the sign of the
asset move reversed in the §3.1 formula. No borrowing, no borrow fee,
no recall, no squeeze driven by lendable supply: the short exists
because the collateral exists. Shorts are 1x at launch, like longs.
Leverage waits for Phase 3 (§8), deliberately.

Emulated 2026-12-16 (`prototype/mirror_chain.py`): the inverse
claim is priced linearly off the entry price — worth
`units × max(2 × entry − price, 0)`, so it gains cent-for-cent
what the asset loses, the collateral ratio falls when the asset
falls (class A: −20% puts a fresh 180% short exactly on the 150%
line), and the same partial-liquidation formula restores the
target with the 1.00% keeper bonus; the §3.4 shock with signs
flipped (BTC −50%, asset −10%, 81.82%) full-closes into a draw on
that class's sub-fund only. The zero floor is the 1x bound stated
plainly: an asset that doubles from entry wipes the inverse claim
out and the collateral is releasable in full — there is no
rebalancing, so a short held through a round trip back to entry
is worth exactly its entry value. Spot shorts pay no funding;
funding is the Phase 3 perp mechanism (§8), not a spot charge.

### 7.4 Why no leverage at launch

Leverage multiplies every failure mode in this paper at once: the
collateral ratio moves faster, the liquidation line is crossed sooner,
the insurance fund is drawn sooner, and the oracle has less time to be
right. A 1x synthetic that survives its first year is worth more than
a 3x synthetic that blows up its insurance fund in its first month.
Spot first, proven, then leverage — in that order, with the gates in
§13.

## 8. Derivatives roadmap

Perpetuals arrive in Phase 3 only, after spot has a clean operating
history (§13). The design, decided now so it can be argued with:

- **Funding every 8 hours**, paid between longs and shorts to keep
  the perp price at the oracle price. No funding, no perp.
- **Maximum 2x leverage for Classes A and B; Class C is 1x** (no
  leverage) — decided in DECISIONS.md §3. The same liquidation tiers,
  scaled by leverage: required margin = notional × (CR_target /
  leverage), liquidation when the margin value falls to notional ×
  (CR_liquidation / leverage). Raising any cap above 2x needs a new
  decision, a stress simulation against the §3.4 table, and 6 clean
  months of perpetual operation.
- Worked example: a US$ 10,000 notional 2x long in Class A needs
  US$ 9,000.00 of margin (10,000 × 180% / 2) and liquidates when the
  margin value falls to US$ 7,500.00 (10,000 × 150% / 2). Class B at
  2x: US$ 10,500.00 margin, liquidation at US$ 8,500.00.
Emulated 2026-12-16 (`prototype/perps.py`): the decided margin
and liquidation levels on entry notional (class A 2x on
US$ 10,000 posts US$ 9,000.00 and liquidates at US$ 7,500.00,
inclusive, keeper bonus 1.00% of notional), variation margin
transferred between long and short margins on matched open
interest only — unmatched interest has no counterparty in the
book and neither gains nor loses, so the engine never creates
PnL from nothing — and 8-hour funding at the mark premium over
the oracle, charged on matched notional, longs paying shorts
above the oracle and the reverse below, clamped to ±1.00% per
interval (a proposed emulation parameter, not a decided one, so
one manipulated mark cannot drain a margin account at a single
settlement; settling early is refused). A gap through zero
margin draws on that class's insurance sub-fund only, with the
residual haircut charged to the winning side where the profit
was booked. Honest limits: no order book or market maker for
unmatched interest, caller
prices, logical hours — and the launch gate stands: no
perpetuals before spot has 6 clean months, whatever the
emulation shows. Run long 2026-12-16
(`prototype/perp_run.py`): 2,160 logical hours, one matched
pair per wave symbol at the class cap, US$ 100,000 a side,
sub-funds seeded at the 5% target, scheduled BTC crashes
(−20%/−25%) and two manipulated +3% mark prints — 1,883
funding settlements (US$ 380,094 gross, net longs-pay
−US$ 1,325), only the two manipulated prints clamped, 17
liquidations of passive owners, each replaced next hour,
no insurance draw. A property of the seeded model, not
evidence about real prices; replacement entrants always
arriving with full margin is its named optimism.

- **Forwards and options** (Phase 4–5): DLC-based forwards for
  hedging a known future exposure (an exporter, a fund rebalance),
  and cash-settled options on the most liquid mASSETs. Both are
  fully collateralized at inception — no margin calls, no default
  cascade — the same principle as the Satoshi Forex DEX forwards.
  Emulated 2026-12-16 (`prototype/derivatives.py`), which forced
  one term into the open: a forward long's worst case is bounded
  (units × forward price, the asset settling at zero) but a
  short's — and a call writer's — is not, so no finite collateral
  fully collateralizes an uncapped short or call. A DLC has the
  same shape: its payout curve is defined over a bounded outcome
  range. So every forward and call carries a settlement cap
  agreed by both parties at inception and priced into the forward
  price/premium; settlement uses min(oracle fix, cap). The long
  posts units × forward price, the short units × (cap − forward
  price), a put writer units × strike (zero is its floor, no cap
  needed), a call writer units × (cap − strike); the option buyer
  pays an agreed premium up front — no pricing model is invented —
  and can never be margin-called. Forwards run 7/30/90 days;
  options are European, cash-settled at expiry, no early exercise.
  The locked qBTC pot is split in the exact USD payout fractions,
  so settlement needs no BTC price and no BTC path can create a
  shortfall for the insurance fund to cover; the honest converse
  is that the USD value received floats with BTC over the
  contract's life, as in any BTC-collateralized contract. Honest
  limits: no DLC construction/CET signing, caller-supplied fix
  (the §5 oracle set would produce it), no premium model, no
  secondary market, no decided fee. Run long 2026-12-16
  (`prototype/derivative_run.py`): 90 logical days, forwards at
  every tenor plus 30-day calls/puts per wave symbol at
  US$ 100,000 a contract, settled and rolled at each expiry,
  BTC −20%/−25% scheduled — 154 settlements, 126 rolls, no cap
  bound, no collateral poster wiped, conservation exact; settled
  pots worth US$ 26.6M at inception paid about US$ 25.1M of USD
  value at settlement-day BTC prices, every pot still splitting
  in full. A property of the seeded model, not evidence about
  real prices; rolls always finding a counterparty is its named
  optimism.

The three books are also judged together
(`prototype/criterion_run.py`, 2026-12-16): spot, perps and
forwards/options over the same 90-day / 2,160-hour window
shape, one extended verdict. It passes only if the Phase 2
spot criterion passes, the perp book draws no insurance and
charges no haircut over the full window, and the derivative
book accounts for every contract (settled or still open),
with all three conservation checks exact; any draw or
haircut fails with a named reason per book, a clean short
window is incomplete, and a coverage mismatch between books
is refused. Derivative cap hits do not fail it: the cap is
an agreed term and that book has no insurance fund to draw.
All three books run on one shared seeded price path
(`prototype/price_path.py`): hourly BTC and per-asset USD
marks generated once, fed to spot and perps hourly and
sampled by forwards/options at day marks, so the same crash
hits every book at the same price. Honest limits: the path
is a seeded model whose hourly returns decompose into two
independent common factors, crypto and equity (per-series
assumed (crypto, equity) loadings: BTC 1.00/0.25, equity
assets mostly on equity with small crypto loadings), plus
idiosyncratic noise -- a two-factor simplification, not
estimated from market data, with scheduled BTC moves
landing exactly on BTC and propagating to every asset
through its small crypto loading and a scheduled equity
crash (-10% at hour 1300, +6% recovery at 1350; assumed
stress) propagating through the equity loadings to every
series, BTC included (a crash doubles the effective
beta, capped at 1.00 -- the assumed crash-correlation
step; recoveries use the calm beta) and each crash
opening a three-step post-crash cluster (ordinary
moves x2 for 24h, x3/2 for the next 24h, x5/4 for a
third 24h, the excess halving at each step --
volatility up -- and ordinary-hour factor loadings
amplified inside it -- the crashed factor's loading
x3/2, then x5/4, then x9/8, capped at |beta| 1.00,
with directionally asymmetric partial cross-factor
spillover: an equity crash spills 2/3 of its excess
into crypto (x4/3, then x7/6, then x13/12; a broad
risk-off / liquidity shock, crypto a high-beta risk
asset), a crypto crash 1/3 into equity (x7/6, then
x13/12, then x25/24; the narrower,
crypto-market-specific shock) -- assumed fractions
averaging to 1/2, the same in all three windows, not
estimated -- correlation up; assumed parameters, not
an estimated GARCH or
regime-switching fit, and scheduled crash/recovery
hours take no cluster amplification) while asset
jumps land exactly and do not propagate -- and spot/perp
insurance sub-funds are separate, in the emulations and in
production alike: six sub-funds (spot A/B/C at 5% of class
supply, perp A/B/C at 5% of class open notional), no
cross-draw in either direction, residual haircuts staying in
the book and class that booked the loss (tribunal
2026-12-16, DECISIONS.md §5). The default composed run passes with no draw
in any book (27 liquidations across spot and perps on the
two-factor shared path with crash-amplified BTC/equity
shock propagation and post-crash volatility/correlation
clustering);
launch gates are unchanged.

## 9. Fees and the cost proof

### 9.1 Fees (v0.1)

| Fee | Rate | Goes to |
|---|---|---|
| Mint | 0.10% | 50% insurance fund, 50% protocol treasury / LPs |
| Redeem | 0.10% | 50% insurance fund, 50% protocol treasury / LPs |
| AMM swap | 0.05% | 80% LPs, 20% insurance fund |
| Liquidation keeper bonus | 1.00% of liquidated notional | Keeper who performs the liquidation |
| Perp open / voluntary close | 0.05% of notional, each side | 100% that class's perp insurance sub-fund (overflow above 7.5% sweeps to treasury, and after 180 days with no open position in the class the unconsumed fee layer sweeps too while seeded principal stays (wind-down, DECISIONS.md §5; principal returns only under formal class closure on the same dormancy proof, pro-rata to recorded seeders); liquidation exempt; closing fee capped by released margin, exit never blocked — DECISIONS.md §5) |
| Listing bond (proposal) | US$ 500 / 1,000 / 2,500 by class (A/B/C), paid in BTC | 50% refunded on listing, 50% after 90 clean days; slashed on fraud/spam (DECISIONS.md §7) |

There is no stability fee and no hedge-provider fee, because there is
no hedge provider: the minter posts their own collateral. The cost of
capital is the opportunity cost of locked bitcoin, which is the
minter's own decision, not a fee the protocol charges. There is no
brokerage fee, no custody fee, and no exchange membership fee.

### 9.2 Cost proof: R$ 10,000 of PETR4, B3 vs Mirror

Illustrative prices, dated 8 December 2026 (not live quotes):
PETR4 R$ 38.50, BTC/USD US$ 47,500 (the documented live level that
day), USD/BRL 5.68. Verified in `simulate.py`.

| Cost | B3 (buy PETR4) | Mirror (buy mPETR4) |
|---|---|---|
| Exchange trading + settlement fees (~0.0325% one-way) | R$ 3.25 | — |
| Brokerage | R$ 0 (zero-fee broker) | R$ 0 (no broker) |
| Custody | R$ 0 | R$ 0 |
| Mint 0.10% | — | R$ 10.00 |
| AMM swap 0.05% (alternative to mint) | — | R$ 5.00 |
| Settlement | T+2 | ~2 seconds |
| **Round trip, fees only** | **R$ 6.50** | **R$ 10.00 (AMM) – R$ 20.00 (mint/redeem)** |
| IR 15% on a R$ 1,000 gain at sale | R$ 150.00, if it applies (below) | not levied by the protocol; whatever tax applies is still owed (below) |
| **Total on a R$ 1,000 gain, same tax both sides** | **R$ 156.50** | **R$ 160.00 – R$ 170.00** |

The honest reading, corrected 2026-12-18 and kept instead of hiding:
**B3's exchange fees alone (R$ 6.50 round trip) are lower than
Mirror's fees (R$ 10–20), on a winning trade as on a zero-gain one.**
Earlier text compared B3 fees *plus* R$ 150 of IR against Mirror
fees alone and called that a win; that ruler was rigged and the
claim is withdrawn. On the same ruler — the same R$ 150 applied to
the same gain both sides — Mirror totals R$ 160–170, *more* than the
incumbent's R$ 156.50, and the AMM figure is fee-only, before any
slippage a real pool would add. The IR line itself is conditional,
not a fact about this example: depending on the seller's total stock
sales in the month and the rules then in force, a sale of this size
may even fall under Brazil's small monthly stock-sale exemption, and
day-trade treatment (20%) depends on how the trade was done. No tax
saving is claimed or measured here. Mirror's case is 24/7 access,
self-custody, no broker, and 2-second settlement — not the fee or
tax line. A design that hides its losing comparison is not a design
to trust.

The caveat, exactly as in Satoshi Forex DEX and non-negotiable:
**an on-chain swap levies no brokerage withholding, but it does NOT
remove tax or reporting duties where you live.** Whether a mirror
trade is taxed, and how, depends on your jurisdiction and on rules
that change; the protocol collects no tax and gives no tax advice.
The protocol not levying a tax is not a tax saving; check your own
obligations.

## 10. Insurance fund and liquidation

### 10.1 Liquidation

- A position is liquidated when its collateral ratio reaches its
  class's liquidation line (§3.2) — the line is inclusive (§3.4).
- Liquidation is **partial**: a keeper closes just enough of the
  position to restore the ratio to the class target, and receives a
  1.00% bonus on the liquidated notional. Partial liquidation means a
  position that dips to the line does not vanish; it shrinks back to
  safety, and the minter keeps the rest.
- Liquidation is permissionless: any keeper can perform it, so there
  is no single liquidator to bribe or to fail. During a fast crash,
  keepers compete; the first valid liquidation wins.
- A minter can always top up collateral before the line is crossed.
  Liquidation is the penalty for inattention, not for bad luck alone
  (§3.4).

### 10.2 Insurance fund

- **Per-class sub-funds, target 5% of that class's supply** (owner
  decision 2026-12-16; DECISIONS.md §5) — separate sub-funds for
  Classes A/B/C, never one pooled fund. Held in qBTC in separate
  vaults with the same oracle set. Each sub-fund is funded by that
  class's fee share: 50% of its assets' mint/redeem fees and 20% of
  their AMM swap fees, and pays only that class's shortfalls.
  Overflow above 7.5% of class supply sweeps to the
  treasury split that pays operators (DECISIONS.md §1).
- **Spot and perp books never share a sub-fund** (tribunal
  2026-12-16, DECISIONS.md §5): six sub-funds in all — spot A/B/C
  at 5% of class supply, perp A/B/C at 5% of class open notional
  (matched interest counted once) — with no cross-draw in either
  direction. A perp gap haircuts the perp winning side of that
  class, never spot holders who funded cover before perps existed
  and never consented to leveraged-book risk; a spot gap never
  reaches perp margin money. Perp open-interest caps rise only
  once the perp sub-fund holds 5% of the new cap, mirroring the
  spot seeding gate below. The perp sub-funds refill from a
  decided 0.05% opening/voluntary-closing fee credited in full
  to the class sub-fund (tribunal 2026-12-16, DECISIONS.md §5):
  one full turnover of matched open interest credits 0.20% of
  that notional, so a fully drawn 5% target refills in 25
  turnovers at constant open interest — a formula, not a
  schedule, since turnover is market behaviour. Each fee credit
  sweeps the class's excess above 7.5% of its current matched
  open notional to the treasury, capped at cumulative credited
  fees so seeded principal is never swept; zero matched open
  notional sweeps nothing, retaining the dormant book's cover
  and cap seeding for reopening (DECISIONS.md §5).
- The fund pays only the gap the collateral cannot: when a position
  is liquidated below 100% collateral (the §3.4 simultaneous shock),
  the fund covers the shortfall so redeemers are still made whole.
- **Coverage math, verified in `simulate.py`:** on a US$ 1,000,000
  supply the fund holds US$ 50,000. If the system-wide ratio falls
  to 95%, the shortfall is US$ 50,000 — the fund covers it exactly,
  with a 0.0% residual haircut. If the ratio falls to 90%, the
  shortfall is US$ 100,000, the fund covers US$ 50,000, and the
  residual 5.0% haircut is shared pro-rata by holders at redemption.
- **Seeding rule (hard gate):** supply caps do not rise (§13) until
  the fund holds its 5% target for the new cap. The fund is seeded
  before the risk grows, not after. Enforced in the emulated spot
  engine (`prototype/mirror_chain.py`, DECISIONS.md §5): minting
  above a class cap refuses, a cap rises only once the class
  sub-fund holds 5% of the new cap, lowering never forces an exit,
  and redeem/top-up/liquidation are never cap-blocked.
- If the fund is exhausted, the shortfall is shared pro-rata by
  holders of the affected assets at redemption — transparent, stated
  in advance, never socialized silently, and never bailed out by
  printing unbacked synthetics. Any insurance-fund draw pauses
  scaling for the affected assets until a public post-mortem (§13).

## 11. Comparison with what exists

| | Satoshi Mirror (this design) | Synthetix | Mirror Protocol (Terra) | UMA | Ondo / Backed xStocks | GMX / dYdX | Traditional B3 / NYSE |
|---|---|---|---|---|---|---|---|
| Backing | BTC on L1, 180–250% CR | SNX debt pool, 500%+ CR historically | UST (algorithmic stablecoin) | Collateral + optimistic oracle | Real stocks, custodied | Crypto collateral, perps | Real stocks, custodied |
| Collateral exogenous? | Yes — BTC | Partly (SNX is the system's own token) | No — UST was the system's own liability | Depends on collateral | n/a (custodied) | Yes | n/a |
| Self-custody? | Yes | Yes | Yes | Yes | No — permissioned, KYC | Yes | No — broker + custodian |
| B3 / FII / CRI / CRA mirrors? | Yes — first-class, by design | No | No | No (any asset in theory, none in practice) | No | No | Yes, natively — but only in market hours |
| 24/7 | Yes | Yes | Yes (while it lived) | Yes | Market hours | Yes | No |
| Settlement | ~2 s, atomic | Fast | Fast | Slow (dispute window) | T+2 behind the token | Fast | T+2 |
| Oracle | 7-of-11 threshold, 1-min TWAP, fixes | Chainlink / internal | Terra oracle | Optimistic, dispute window | Custodian attestation | Sequencer + oracle | Exchange itself |
| Spot mirror | Yes, 1x long/short | Yes | Yes | Yes | Yes (tokenised real share) | No — perps only | Yes |
| Counterparty risk | Oracle + code | Debt pool + governance | UST depeg (fatal) | Dispute + collateral | Custodian, issuer, KYC | Sequencer, oracle | Broker, custodian, clearinghouse |
| Live? | No — design only | Yes | Dead (May 2022) | Yes | Yes | Yes | Yes |

What Mirror keeps from each, and what it drops:

- **From Synthetix** it keeps the core proof that on-chain synths
  work with zero-slippage oracle pricing, and drops the debt pool and
  the governance-token collateral: a minter's debt must not be
  everyone else's debt, and collateral must not be the system's own
  token.
- **From Mirror Protocol** it keeps the idea that made Mirror
  compelling — any listed asset, mirrored — and drops the thing that
  killed it: collateral in your own algorithmic stablecoin. Mirror
  Protocol died with the UST depeg in May 2022, and every mAsset died
  with it, because the collateral and the system were the same bet.
  Bitcoin is exogenous; that is the whole lesson, and it is why §2
  leads with it.
- **From UMA** it keeps the insight that an optimistic oracle can
  price anything, and drops the dispute window: a synthetic that
  settles slowly is a synthetic that cannot liquidate on time.
- **From Ondo / Backed xStocks** it keeps the user experience —
  hold a token that tracks Apple — and drops the custodian, the KYC
  gate, the market-hours limit, and the issuer who can freeze it. The
  honest trade: xStocks give you a legal claim on a real share;
  mASSET gives you a synthetic claim on a public price. Those are
  different things, and this paper does not pretend otherwise.
- **From GMX / dYdX** it keeps fast perps (Phase 3) and drops the
  perp-only menu: a market that only offers leverage is a casino with
  a chart. Spot first (§7.4).
- **From B3 / NYSE** it keeps the assets themselves — the tickers,
  the fixes, the splits — and drops the hours, the broker,
  the T+2, and the custody chain. The exchange stays the source of
  truth for the price; it stops being the gatekeeper for the trade.

The honest residual risks are in §12 and RISKS.md. The comparison
above is a design claim, not a live result: nothing here has survived
contact with a real market yet.

## 12. Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| 7-of-11 oracle collusion or error on one asset | Low–medium | Independent operators/jurisdictions/sources, 1% disagreement halt, circuit breaker, settlement fixes |
| Oracle collusion on BTC/USD (the collateral leg) | Low, core residual risk | Strongest diversity requirement; corrupts every asset at once, so this set is audited hardest |
| BTC crash + asset spike gap (CR < 100%) | Low–medium | Tiered CRs, partial liquidation, 5% insurance fund, pro-rata haircut as last resort |
| A price source dies / goes stale (B3 after-hours, thin FII) | Medium | 2+ sources per asset, 5-min TWAP, delisting review, fix-based settlement |
| Wrong split mirrored; ex-date price drop misread as a crash | Medium | Public corporate-action source required at listing; splits adjusted by ratio; ex-dates published with the price feed; challenge period |
| Income drag: dividends, rents and coupons not paid (§5.4) | Certain | Long-term holders forgo the asset's yield (~1% a year on SPY); stated in §5.4/§5.5, not hidden; CFD-style adjustment retired as a general solution (§5.5/§14.8) |
| qBTC / Mirror Chain bug, sequencer censorship | Medium | Rollup holds no BTC; forced exit to L1 in 7 days; 2 audits before real BTC |
| PQC migration risk (ML-DSA-65 key compromise, Bitcoin never adopts PQC) | Low–medium | Hybrid signatures, key rotation, emergency pause; honest scope in §4.3 |
| Thin AMM pool for a new asset | Medium at launch | Mint/redeem backstop always available; pools launch in liquidity order |
| Listing spam / fraudulent proposals | Medium | class-tiered listing bond slashed on fraud (DECISIONS.md §7), 7-day challenge, oracle-diversity review |
| Regulatory / tax, varies by jurisdiction | Uncertain | No fiat, no custodied underlying, no issuer holding funds; **holding or swapping mASSET does not remove tax or reporting duties where you live.** Legal review per jurisdiction before any public launch. Not legal or tax advice. |
| A jurisdiction restricts trading of a mirrored asset | Medium for some assets | Protocol cannot be switched off per asset by a government, but local off-ramps can be. Users face local law; the protocol promises no access to the underlying. |

Full risk register: [RISKS.md](RISKS.md).

## 13. Roadmap pointer

Phases 0–5 with hard gates: [ROADMAP.md](ROADMAP.md). In short:
Phase 0 spec + simulation (now); Phase 1 qBTC wrap prototype on
Signet with a single-asset vault (mSPY); Phase 2 threshold oracle
(7-of-11) + Mirror Chain testnet with the first six assets and the
first AMM pools; Phase 3 audit + guarded mainnet (cap US$ 100,000 per
asset); Phase 4 scale only on evidence (6 clean months → US$ 1M,
another 6 → US$ 10M) plus perpetuals; Phase 5 long tail — CRI/CRA
baskets, bonds, commodities, community-proposed assets, forwards and
options. No real BTC before 2 audits + formal verification. No asset
launches without its own oracle-diversity review. No perpetuals before
spot has 6 clean months. Any insurance-fund draw stops scaling until a
public post-mortem.

## 14. Decisions

Items 1–6 were decided by the decision council of 2026-12-15; the full
proponent/adversary/consensus record and concrete parameters are in
[DECISIONS.md](DECISIONS.md), implemented in `prototype/decisions.py`.

1. **Operator economics:** no native token; treasury-half fee split
   70/20/10 (operators / infrastructure / audit reserve), pay pro-rata
   to valid rounds, USD-tiered bond, slashing only for provable faults.
2. **Rollup:** dedicated Mirror Chain, hash-based proofs only, 2 s
   blocks, 10 min L1 batches, 7-day forced exit, holds no user BTC.
3. **Perpetual leverage cap:** 2x for Classes A/B, 1x for Class C;
   above 2x requires a new decision and stress evidence.
4. **Launch asset order:** mSPY, then mAAPL, then mPETR4, then mMXRF11
   and mXAU, then the rest of the first twelve with mNVDA last — each
   gated on 30 clean days and its class insurance sub-fund at target.
5. **Insurance fund:** per-class sub-funds (A/B/C) at 5% of that
   class's supply; no pooling across classes, and spot/perp books
   hold separate sub-funds with no cross-draw (DECISIONS.md §5).
6. **qBTC emergency pause:** narrow, 72-hour, exit-preserving pause on
   defined triggers (DECISIONS.md §6); redeem/burn/forced exit never
   halt. **Listing bond:** US$ 500 / 1,000 / 2,500 by class (A/B/C),
   paid in BTC, crowdfundable, tiered slashing.
7. **Build or publish as a proposal first?** The Satoshi Dollar /
   Satoshi Forex DEX pattern was: whitepaper + simulation in public,
   invite contributors. The same pattern fits here, with phased caps
   and audits before any real BTC.
8. **Income on synthetics (§5.5):** price-only in v0.1 — no
   dividends, rents or coupons — and the CFD-style adjustment is
   retired as a general solution, not pending a decision: charging
   the dividend to the counterparty is an initial disadvantage,
   because the counterparty (hedge provider, collateral pool) bets
   only on face value and captures none of the ex-date price drop;
   only matched inverse-short legs can fairly fund it, capped at
   the smaller leg. §5.4 stands.
9. **L1 quantum backing gap (§4.3, QUANTUM_WRAP_SPEC.md §5.1):**
   the Taproot vault exposes its aggregate key at lock time, so a
   CRQC steals the backing directly and the PQC rollup does not
   protect it. Phase 1 research: P2WSH vault prototype (key hidden
   until spend) and hash-based proof-verification research. The real fix is a
   Bitcoin PQC soft fork.

---

## Appendix A — formulas

```
CR1 = CR0 * (1 + b) / (1 + a)     collateral ratio after BTC move b, asset move a
                                  (short: sign of a reversed)
Max survivable flat BTC drop = 1 - CR_liquidation / CR_target
BTC locked = V * CR / P_BTC        V = synthetic value in USD, P_BTC = BTC/USD
Mint fee 0.10% | Redeem fee 0.10% | AMM swap fee 0.05%
AMM swap net = amount * (1 - 0.0005)
Round-trip mint/redeem = amount * 0.002
Insurance fund target = 0.05 * total synthetic supply
Shortfall at CR = (1 - CR) * supply   (when CR < 1)
Perp margin = notional * CR_target / leverage
Perp liquidation level = notional * CR_liquidation / leverage
Listing bond = 0.01 BTC (slashed on spam/fraud)
Income paid to mirror holders = 0 (price only, §5.4; CFD-style adjustment retired as a general solution, §5.5/§14.8)
Circuit breaker: halt mint/trade if |price move| > 10% in 5 min
  without a second source, or oracle disagreement > 1%
```

## Appendix B — sources

- World Federation of Exchanges (2024) — global listed equity market
  capitalization, approximate US$ 115 trillion. Used in §1 as the
  market-size context.
- Bank for International Settlements (2024) — global bond market,
  approximate US$ 140 trillion. Used in §1 as the market-size context.
- Satoshi Dollar whitepaper v0.1 (ScorpionCodeBr/satoshi-dollar),
  WHITEPAPER.md — DLC vault, oracle, rollover, fees. The vault and
  oracle pattern is incorporated by reference.
- Satoshi Forex DEX whitepaper v0.1 (ScorpionCodeBr/satoshi-forex-dex),
  WHITEPAPER.md §3.7 — BTC/USD US$ 47,500 as the documented live
  level on 8 December 2026; the "fix fixes the amount owed, live
  quote moves the money" rule; the tax caveat wording. Used in §3.5,
  §5.2 and §9.2.
- Synthetix docs — synthetic assets and the SNX debt-pool model.
  Used in §11.
- Mirror Protocol (Terra) — mAssets collateralized by UST; collapse
  with the UST depeg, May 2022. Used in §2 and §11 as the
  central cautionary case.
- UMA docs — optimistic oracle with a dispute window. Used in §11.
- Ondo Finance / Backed Finance (xStocks) docs — tokenised real
  stocks, custodied, permissioned, KYC. Used in §11.
- GMX / dYdX docs — perpetual DEXs, sequencer and oracle design.
  Used in §11.
- NIST FIPS 203 (ML-KEM), FIPS 204 (ML-DSA), FIPS 205 (SPHINCS+) —
  post-quantum cryptography standards. Used in §4.3.
- B3 (Brasil Bolsa Balcão) — closing auction (call de fechamento),
  trading and settlement fee schedule (~0.0325% per side, used in
  §9.2). Used in §5.2, §6.2 and §9.2.
- LBMA — Gold Price, PM fix. Used in §5.2 and §6.2.
- ANBIMA / B3 — reference data for CRI/CRA receivables. Used in
  §5.2 and §6.2.
- Brazil, Law 11,033/2004, art. 2 — 15% IR on gains from the sale
  of shares on the exchange (20% for day-trade), used illustratively
  in §9.2. Tax treatment varies by taxpayer and by year; not tax advice.
