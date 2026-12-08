# Security Policy

## Status

Satoshi Mirror Exchange is a **design document (v0.1)**. There is no
deployed token, no mainnet, no testnet, and no real funds. Nothing in
this repo should be trusted with funds.

## Reporting a vulnerability

If you find a flaw in the design — the collateral math, the oracle
rules, the liquidation logic, the qBTC wrap, the PQC scope — open a
GitHub issue in this repo with:

- What the flaw is, in one paragraph.
- The smallest scenario that triggers it (numbers, not adjectives).
- What you think the fix is, if you have one.

Design flaws are welcome in public: the paper is meant to be broken
before any code is trusted. When code exists (Phase 1 onward), the
same issue process applies, and a bug bounty will be published with
the testnet.

## What not to do

- Do not send funds to any address claiming to be mASSET, qBTC, or
  Satoshi Mirror. No such token exists. Any address claiming otherwise
  is a scam.
- Do not run any "Mirror" contract you find outside this repo. There
  is no official deployment.

## Security principles (v0.1)

- No admin key, no upgrade proxy, no pause controlled by a company —
  in the design. If an implementation adds one, that is a deviation
  to be flagged, not a feature.
- The rollup holds no BTC. A payout still needs the oracle signature
  and the vault script conditions.
- Redemption never pauses except the short automatic circuit breaker
  after an extreme oracle move.
- The insurance fund target (5% of supply) is seeded before supply
  caps rise, not after.
