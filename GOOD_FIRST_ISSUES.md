# Good First Issues

Bite-size, self-contained issues for new contributors. Each one is
small enough to finish in one sitting, and each one makes the design
stronger. Comment on the issue before starting, so two people do not
do the same one.

## 1. Add the BTC −40% row to the survival table

**Problem:** WHITEPAPER.md §3.4 shows BTC −10%, −25%, −33% and −50%,
but not −40% — a realistic crash size (BTC has done −40% corrections
inside bull markets). A reader cannot see what the tiers do there
without running the code.

**Do:** add the −40% row (flat asset, and +10% asset) to the table in
WHITEPAPER.md §3.4, add the scenario to
`simulate.py` with asserts, and add one unit test in
`tests/test_simulate.py`.

**Skills:** arithmetic, Markdown, Python.

## 2. Write the mNVDA volatility watch rule as a formula ✅ DONE (8 Dec 2026)

**Problem:** ASSET_REGISTRY.md says mNVDA moves from Class A to
Class B if its 90-day realized volatility "exceeds the Class A band
for two consecutive reviews" — but the band is never defined as a
number.

**Do:** propose a numeric band (e.g. Class A requires 90-day realized
volatility below X% annualized — justify X from the §3.4 survival
table), write it into ASSET_REGISTRY.md and WHITEPAPER.md §6.2, and
add a worked check to `simulate.py` (e.g. "a Class A asset with 90-day
realized vol of Y% has a Z% chance of a 10% weekly move" — state your
assumptions).

**Done:** band set at 40% annualized 90-day realized vol
(ASSET_REGISTRY.md §5), justified by measured vols — SPY 15.2%,
AAPL 24.65% inside, NVDA 42.16% / 53.3% outside — rather than from
the survival table; `class_for_vol()` in `simulate.py` section (g)
plus 7 tests; mNVDA reclassified to Class B (ASSET_REGISTRY.md §7,
WHITEPAPER.md §3.2 and §6.2 updated).

**Skills:** statistics, Markdown, Python.

## 3. Draft the emergency-pause trigger policy for qBTC

**Problem:** QUANTUM_WRAP_SPEC.md §6 says the trigger criteria for
the emergency pause — who attests a "credibly demonstrated" quantum
computer — "need a written policy, not a vibe". Nobody has written it.

**Do:** draft a one-page policy: what evidence counts (e.g. a
peer-reviewed demonstration of Shor's algorithm factoring a key of
stated size, or a NIST/NSA advisory), who attests (oracle vote
threshold? an independent committee?), and what happens step by step
when the pause triggers. Put it in QUANTUM_WRAP_SPEC.md §6 and link
it from WHITEPAPER.md §14.

**Skills:** research, clear writing. No code needed.

## 4. Price the listing bond: is 0.01 BTC right?

**Problem:** the 0.01 BTC proposal bond (WHITEPAPER.md §6.1) is a
guess. At BTC/USD US$ 47,500 it is US$ 475 — possibly too high for a
small community proposing a FII, possibly too low to deter spam.

**Do:** research listing bonds / spam deposits in comparable protocols
(Synthetix, UMA, prediction markets), propose a number with reasons
(flat vs scaled by asset class, refundable vs partially burned), and
write the proposal into WHITEPAPER.md §6.1 and §14. If the number
changes, update `simulate.py` only if it contains the figure (it does
not today — say so in the PR).

**Skills:** research, clear writing.

## 5. Add a second worked cost comparison: US$ 10,000 of AAPL

**Problem:** WHITEPAPER.md §9.2 proves the cost case for R$ 10,000 of
PETR4 on B3. International readers need the same proof for a US
stock: US$ 10,000 of AAPL via a US broker vs mAAPL.

**Do:** research a US broker's realistic all-in cost (commission,
exchange fees, and any withholding on the gain — label every figure
illustrative, dated, and sourced), compute the Mirror side from the
0.10%/0.05% fees, add the comparison table to WHITEPAPER.md §9.2 and
and verify every number in `simulate.py` with asserts
plus one unit test. Keep the honest-caveat paragraph: if the broker
is cheaper on any line, say so.

**Skills:** research, arithmetic, Python.

## 6. Write the mMXRF11 price-only worked example

**Problem:** WHITEPAPER.md §5.4 says the mirror pays no income, but
no worked example shows what a real FII holder receives that a
mirror holder does not.

**Do:** take a recent MXRF11 monthly distribution (public data, cite
the source and date, label the figures illustrative), walk through
the mirror: distribution per quota, the price drop on the ex-date,
what the real holder received per quota, and what the mirror holder
received — zero. Show the cumulative drag over 12 months on a
R$ 10,000 position. Add it to WHITEPAPER.md §5.4, and verify the
arithmetic in `simulate.py`.

**Skills:** research, arithmetic, Python.
