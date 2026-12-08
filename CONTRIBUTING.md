# Contributing

Satoshi Mirror Exchange is a design-first open-source project. The
most valuable contribution right now is breaking the design — with
numbers.

## How to contribute

1. Read `WHITEPAPER.md` and run
   `python3 simulate.py`. If a number in the paper does not match the
   simulation, that is a bug: file an issue.
2. Pick an issue from `GOOD_FIRST_ISSUES.md`, or propose your own.
3. Write in American English.
4. Every number in the whitepaper must appear in `simulate.py` with
   an assert, or be explicitly labelled illustrative / estimated.
   No invented live quotes: label every price illustrative, dated
   8 December 2026, except BTC/USD US$ 47,500, the documented live
   level that day.
5. Small, tested batches. A pull request that changes one section
   with its simulation rows is better than one that rewrites the paper.

## What we need most

- **Break the survival table** (WHITEPAPER.md §3.4): scenarios the
  tiers do not survive that the paper should disclose.
- **Better oracles:** cheaper, faster, or more diverse price feeds
  per asset class — especially for B3 after-hours and for CRI/CRA.
- **PQC review:** the quantum wrap spec (QUANTUM_WRAP_SPEC.md) needs
  cryptographers to check the hybrid design and the migration policy.
- **New asset proposals:** use the template in ASSET_REGISTRY.md §3.
  Show the volume arithmetic.

## Ground rules

- No real money, no mainnet, no real trading — this is a design repo
  until Phase 3, and even then only under the roadmap's hard gates.
- No promises about tax. The tax caveat in WHITEPAPER.md §9.2 is
  non-negotiable: an on-chain swap does not remove tax or reporting
  duties where you live, and this project gives no tax advice.
- Be direct and specific. "This is wrong" is not a contribution;
  "this is wrong because at BTC −40% Class A falls to 108%, below
  its 150% line, and the paper's §3.4 does not show that row" is.
