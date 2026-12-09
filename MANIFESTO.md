# The Satoshi Mirror Manifesto

**Every asset on Earth has a public price. No broker should own the right to trade it.**

*Version 0.1 — 8 December 2026 — American English.*

---

## 1. The market is the world's, the access is a club's

The world's listed equities are worth roughly US$ 115 trillion, bonds
about US$ 140 trillion, and the funds, commodities and real estate
built on top of them trillions more. That wealth is, in principle,
anyone's to own a piece of.

In practice, owning it means: an account with a broker, in a country
whose market you are allowed to trade, during the hours that market is
open, at the prices that broker shows you, with settlement two days
later, custody somewhere you cannot see, and a tax withheld at sale
before you ever touch the gain.

A Brazilian who wants Apple must open an international account. An
American who wants Petrobras must find a broker that lists B3. A
person who wants a real-estate fund in São Paulo, a gold position, and
an S&P 500 position holds three accounts in three systems that never
talk to each other — and none of them trade on a Sunday.

The assets are public. The prices are public. The access is private,
gated, and priced by size. That is the gap this project exists to close.

## 2. What we build instead: a mirror, not a copy

**Satoshi Mirror Exchange** does not buy Apple, Petrobras, or gold. It
does not need to. It builds a synthetic — mAAPL, mPETR4, mXAU — that
is worth what the public price says it is worth, backed by bitcoin,
redeemable for bitcoin, living in your wallet.

1. **Any asset with a public price.** A stock, an ETF, an FII, a CRI,
   a CRA, a bond, a commodity, an index. If it has a ticker, two
   independent price sources, and public corporate-action data, anyone
   can propose it. The listing rule is evidence, not connections.
2. **Bitcoin is the collateral, not the product.** Every synthetic
   minted locks bitcoin away. The more the market grows, the more
   bitcoin is locked as its foundation — bitcoin becomes the reserve
   asset of a market far larger than itself, and that market makes
   bitcoin more valuable as collateral. The mirror and the collateral
   strengthen each other.
3. **24/7/365.** Bitcoin does not close. The mirror does not close.
   Saturday at 3 a.m. is a trading hour.
4. **Atomic settlement.** A swap completes in one transaction in
   about 2 seconds, or it does not complete at all. There is no
   two-day window in which a counterparty can fail.
5. **Self-custody.** Your mASSET is in your wallet, your bitcoin is
   in a vault whose rules are code. No broker can halt your account,
   no custodian can freeze your position, no state can de-bank you at
   the protocol level.
6. **Short without borrowing.** A short is an inverse mint: lock the
   same collateral, gain when the asset falls. No borrow fee, no
   recall, no squeeze driven by lendable supply.
7. **No spread extracted by an intermediary.** The protocol charges a
   0.05% swap fee and a 0.10% mint/redeem fee. There is no broker, no
   custody fee, no weekend widening. What your own jurisdiction taxes
   when you convert to fiat in a bank is a matter between you and your
   tax law — the protocol does not collect it, and this manifesto is
   not tax advice.
8. **Wrapped for speed, hardened for the future.** Bitcoin is wrapped
   as qBTC — quantum-resistant, hybrid post-quantum signatures — so
   the collateral of the next decade is not broken by the computers of
   the next decade.

## 3. Principles

1. **The price is public, so the market is public.** An asset whose
   price only insiders can know cannot be mirrored. Public information
   is the listing criterion and the trust anchor at once.
2. **Collateral must be exogenous.** Never collateralize a system with
   its own token. Mirror Protocol on Terra died with UST for exactly
   that reason, and every mAsset died with it. Bitcoin is outside the
   system — that is why it can hold the system up.
3. **Overcollateralize, and show the maths.** 180–250% by class,
   liquidation lines in the open, a survival table anyone can check.
   A ratio you cannot verify is a promise; a ratio in a table is a
   fact.
4. **Redemption never closes.** Mint can pause if liquidity dries up.
   Redeem stays open. A token you cannot redeem is not money.
5. **Failure is transparent.** If the insurance fund is exhausted in
   a gap crash, the haircut is pro-rata, public, and stated in
   advance. No hidden bailout, no promise beyond the math.
6. **Small trades count.** A US$ 50 swap and a US$ 5 million swap pay
   the same percentage fee. The market is not priced for size.
7. **Leverage waits.** Spot first, proven, then perpetuals — at most
   3x, fully collateralized, after six clean months. A market that
   offers leverage before it has proven spot is a casino with a chart.
8. **We do not pretend to be trustless.** A public price is external
   data. The oracle set is the residual trust, minimized to 7-of-11
   independent signers and stated plainly. Anyone who claims a mirror
   with zero trust is selling something.

## 4. Why now

Three facts converged:

- **Bitcoin finally has the primitives.** Taproot vaults, FROST
  threshold signatures, ZK rollups anchored to Bitcoin, and forced
  exits did not exist together five years ago. They do now — and
  post-quantum signatures (ML-DSA, ML-KEM, SPHINCS+) are NIST
  standards, not research papers.
- **The demand is already proven, and already betrayed.** Synthetix
  proved on-chain synths work. Mirror Protocol proved the appetite
  for mirroring any asset — and proved, by dying, that the collateral
  must be exogenous. Tokenised stocks (Ondo, Backed xStocks) proved
  people want Apple as a token — and proved the custodied,
  permissioned version is just the old market with a new wrapper.
- **The alternatives are permissioned or unbacked.** Every live
  version is either custodied (a company holds the real share and can
  freeze your token), permissioned (KYC, market hours), or
  collateralized by its own token. None is bitcoin-backed,
  permissionless, and self-custodied at once. That gap is the project.

## 5. What this is not

- **Not a bank.** There is no account, no deposit, no fiat reserve.
- **Not a claim on the real asset.** mAAPL is not an Apple share. It
  is a synthetic worth what Apple is worth, redeemable in bitcoin.
  If you want voting rights and dividends from Apple itself, buy the
  share. If you want its price, 24/7, in your wallet, the mirror is
  for you.
- **Not an income asset.** The mirror pays no dividends, no rents,
  no coupons. You gain when the price rises — or when it falls, if
  you are short — and that is all. If the income is the point, buy
  the asset itself.
- **Not a promise to evade law.** Holding and swapping tokens
  on-chain does not erase tax or reporting duties where you live. We
  build a neutral market; how you use it under your law is your
  responsibility.
- **Not live.** There is no deployed token, no mainnet, no audit yet.
  This repo is a manifesto, a paper, and a simulation. Do not send
  funds to any address claiming to be mASSET or qBTC.
- **Not a get-rich token.** There is no Mirror governance token to
  speculate on. The value is the market working, not a token pumping.

## 6. The invitation

If you are a developer, check the math in `WHITEPAPER.md` and break
it — the survival table in §3.4 is the place to start. If you are a
Brazilian who wants Apple at 3 a.m., or an American who wants
Petrobras without a B3 account, tell us which asset you need first
and what your broker charges you today. If you are an oracle operator,
a keeper, or a rollup builder, the design needs you — a mirror is only
as strong as its price feeds and its liquidators. And if you hold an
asset the world has never bothered to list for foreigners — a FII, a
CRI, a small-cap with a public price — propose it. The listing rule is
evidence, and evidence is something anyone can bring.

**Every public asset, backed by bitcoin. Every market, tradable at
3 a.m. on a Sunday. Every holder, their own bank.**

— *ScorpionCodeBr, 8 December 2026*
