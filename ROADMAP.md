# Satoshi Mirror Exchange — Roadmap (proposed)

## Phase 0 — Spec + simulation (now)

- Manifesto, whitepaper (American English only), architecture, asset registry,
  oracle spec, quantum wrap spec, risks, roadmap.
- `simulate.py`: collateral survival table + mint examples + cost
  comparison + insurance fund + AMM swaps + perpetual margin math.
  `tests/test_simulate.py`: 31 unit tests. No funds, no testnet.

## Phase 1 — qBTC wrap prototype on Signet

- First asset deep-dives DONE 8 Dec 2026: mSPY + mAAPL reviewed in
  full (ASSET_REGISTRY.md §6) with live 8 Dec 2026 closes, measured
  volatilities and per-asset oracle-diversity reviews; Class A band
  defined at 40% 90-day realized vol (§5) and mNVDA reclassified
  A → B on measured evidence (§7); `simulate.py` section (g) +
  9 new tests (31 total).
- mPETR4 deep-dive DONE 9 Dec 2026 (ASSET_REGISTRY.md §6.3): live
  8 Dec 2026 close R$ 40.59, USD/BRL 5.71, 90-day realized vol
  41.21% (div-adjusted 40.48%) — the first above-band print, so
  mPETR4 stays Class A on watch (§8, new) pending the March 2027
  quarterly review; breach rule implemented as `review_class()` in
  `simulate.py`; sharpest income drag so far (R$ 966.39/year
  forgone on R$ 10,000, 9.66% yield); ADR cross-check
  (PBRA US$ 14.59 implies R$ 41.65, +2.62%) with the FX-fix and
  tolerance pinned as an oracle requirement; 36 tests passing.
  All three launch assets are now deep-dived.
- mVALE3 deep-dive DONE 9 Dec 2026 (ASSET_REGISTRY.md §6.4): live
  8 Dec 2026 close R$ 58.60, USD/BRL 5.71, 90-day realized vol
  31.39% (1-year 30.17%, last-21-session 35.58% and rising) — Class
  A confirmed with no watch entry, the first Brazilian deep dive
  that needs no breach-rule machinery, even though the window is a
  −25.84% slide with a −30.23% drawdown (a grind, not a gap);
  income drag R$ 957.76/year forgone on R$ 10,000 (9.58% yield),
  second-sharpest after mPETR4; ADR cross-check VALE US$ 10.21
  implies R$ 58.30, −0.51% (ratio 1:1, not Petrobras's 2:1 — the
  oracle must pin the ratio per asset); no ex-date fell inside
  the vol window, so the corporate-action rule has no live VALE3
  case yet. `simulate.py` sections (g)+(h) extended + 4 new tests
  (40 total, all passing). Four of the first six Phase 2 assets
  are now deep-dived; mMSFT and mQQQ remain.
- mMSFT + mQQQ deep-dives DONE 9 Dec 2026 (ASSET_REGISTRY.md
  §6.5–6.6): live 8 Dec 2026 closes MSFT US$ 476.88 and QQQ
  US$ 649.73, 90-day realized vols 30.12% and 32.00%
  (dividend-adjusted 30.05% and 32.00% — both ex-dates fall
  inside the vol window, so both prints are adjusted) — Class A
  confirmed for both, no watch entry. QQQ's last-21-session
  print, 41.92%, is above the band on the short window only, so
  the March 2027 quarterly review is a real test; the quarterly
  rule uses the 90-day print, so it is a flag, not a watch entry.
  Income drags US$ 77.80/year (mMSFT, 0.78% yield) and
  US$ 47.56/year (mQQQ, 0.48% yield) on US$ 10,000 — the
  third- and second-smallest in the registry. QQQ's top three
  holdings (NVDA ~8.5%, AAPL ~7.4%, MSFT ~6.0%) are the three
  single names already deep-dived, so its NAV cross-checks
  against them. `simulate.py` sections (g)+(h) extended + 8 new
  tests (48 total, all passing). All six of the first six Phase 2
  assets are now deep-dived; mMXRF11 is next, as the FII and
  corporate-action proof.
- mMXRF11 deep-dive DONE 9 Dec 2026 (ASSET_REGISTRY.md §6.7):
  live 8 Dec 2026 close R$ 8.73, 90-day realized vol 21.38%
  (distribution-adjusted 19.79%, 1-year 13.23%) — inside the
  Class A band on every window, yet mMXRF11 stays Class B on
  structural grounds (§5, new rule): fund-share NAV opacity,
  credit concentration, monthly distribution mechanics, no
  cross-market oracle leg — the first asset whose class the band
  does not decide. Sharpest income drag in the registry
  (R$ 1,357.39/year forgone on R$ 10,000, 13.57% yield, monthly
  since February 2014); the raw vol print overstates risk by
  1.59 points against the adjusted print, the largest adjustment
  gap in the registry; the worst day (−4.62%) is itself an
  ex-date. `simulate.py` sections (g)+(h) extended + 6 new
  tests (54 total, all passing). Seven of the first twelve are
  now deep-dived; mITUB4 is next.
- mITUB4 deep-dive DONE 9 Dec 2026 (ASSET_REGISTRY.md §6.8):
  live 8 Dec 2026 close R$ 39.14, 90-day realized vol 46.20%
  (dividend-adjusted 46.17%, 1-year 32.69%) — the second
  above-band print and the highest 90-day print in the registry,
  so mITUB4 joins mPETR4 on the watch list (§8); the breach is
  driven by the October election round-trip (+10.37% on 5 Oct,
  −13.66% on 26 Oct, the largest single-day fall in the
  registry), not by distributions — the monthly JCP is ~0.045%
  of the price, so the adjustment moves the print by 0.03 points
  only; income drag R$ 737.18/year forgone on R$ 10,000 (7.37%
  yield, dominated by the Dec 2025 extraordinary dividend —
  recurring yield ~1.96%); ADR cross-check ITUB US$ 6.80 implies
  R$ 38.83, −0.80% (ratio 1:1). `simulate.py` sections (g)+(h)
  extended + 6 new tests (60 total, all passing). Eight of the
  first twelve are now deep-dived at that point; mBOVA11 follows below.
- mBOVA11 deep-dive DONE 9 Dec 2026 (ASSET_REGISTRY.md §6.9):
  live 8 Dec 2026 close R$ 165.10, USD/BRL 5.71, 90-day realized vol
  41.04% (Finnhub-only 41.37% through 7 Dec, 1-year 26.74%) — the
  third above-band print and the third asset on the watch list
  (§8), a hair below mPETR4's 41.21%; the breach is the same
  October election round-trip that drives mITUB4's print, and the
  worst day (−14.51% on 26 Oct) is the largest single-day fall in
  the registry. No distribution adjustment exists to rule out:
  BOVA11 distributes nothing, so the raw print IS the adjusted
  print — and the income drag is R$ 0.00 a year on R$ 10,000,
  the first zero-drag asset in the registry (the real holder pays
  only the 0.13% expense ratio through the NAV, ~R$ 13.00 a year,
  which the mirror holder does not pay). Cross-check leg is the
  Ibovespa itself (0.98434 × IBOV/1000 on 8 Dec) plus a NAV that
  tracks the close to +0.02%; top three holdings (VALE3, ITUB4,
  PETR4) are all already deep-dived. `simulate.py` sections (g)+(h)
  extended + 6 new tests (66 total, all passing). Nine of the
  first twelve are now deep-dived; mXAU and mEWZ remain (mNVDA has
  a §7 reclassification record but no full §6 dive yet).
- mXAU deep-dive DONE 9 Dec 2026 (ASSET_REGISTRY.md §6.10):
  live 8 Dec 2026 close US$ 3,758.90, LBMA PM fix US$ 3,782.95
  (the settlement fix — US$ 24.05 above the close, so the oracle
  settles on a price that is not the close, the first fix-vs-close
  case in the registry), 90-day realized vol 24.69% (1-year
  29.06%, 21-session 28.28%) — Class A confirmed, no watch entry,
  even though the window is a −13.70% slide with a −19.63%
  drawdown and gold is down −32.90% from its 52-week intraday
  high (a grind, not a gap); the 90-day print is essentially
  identical to mAAPL's 24.65%, and the window holds 65 sessions,
  not 62, because spot gold trades through US market holidays.
  Second zero-drag asset (US$ 0.00 a year on US$ 10,000 — gold
  pays nothing; a GLD holder pays the 0.40% sponsor fee, ~US$ 40
  a year, and the mirror holder pays none of it). Scale:
  above-ground stock ~224,200 t (~US$ 27.09 trillion at the
  8 Dec close), LBMA clearing US$ 70.5bn a day (Oct 2026),
  gross LBMA trading ~US$ 191bn a day (Q3 2026). Cross-check leg
  is the Shanghai premium (+0.1% on 8 Dec) plus the GLD NAV; no
  corporate-action feed exists for gold. `simulate.py` sections
  (g)+(h) extended + 6 new tests (72 total, all passing). Ten of
  the first twelve are now deep-dived; mEWZ remains.
- Phase 1 plan DONE 10 Dec 2026 (PHASE1_PLAN.md v0.1): 3 provable
  claims, 8 work packages (WP1 shared Signet env, WP2 Taproot MuSig2
  vault, WP2b P2WSH variant, WP3 single-oracle attestation, WP4 CLI +
  local ledger, WP5 acceptance run, WP6 shock demo, WP7 runbook),
  acceptance matrix for WHITEPAPER.md §3.4/§3.5. Funding sized to
  the faucet: the canonical US$ 10,000 mint at Class A 180% locks
  0.378947 BTC (37,894,737 sats — 3,790–37,895 faucet requests,
  unfundable), so the acceptance run mints US$ 10 demo positions
  (37,895 sats each — 4 requests at the 10,000-sat max rate, 1
  Babylon Discord request covers it); `simulate.py` section (i) +
  6 new tests (78 total, all passing). Shared Signet env verified
  green the same run (Bitcoin Core 32.1.0 GPG-verified, Rust 1.100.1,
  node running but stuck at block 0 — VM egress blocks P2P 38333 —
  chain view via mempool.space Signet API, tip 334,546; SATD wallets
  autoload fixed); faucet still blocked on its Turnstile captcha.
- WP2 first slice DONE 10 Dec 2026 (`prototype/`, `mirror-vault`
  crate): `VaultTerms` integer-satoshi mint math + MuSig2 key
  aggregation, 11 Rust tests passing, clippy clean — the lock math
  reproduces `simulate.py` section (i) exactly (canonical
  37,894,737 sats; demo 37,895; 1 mSPY 2,744,943; 1 mAAPL
  1,341,663) and the §3.4 survival rows; library finding:
  `secp256k1` 0.29–0.31 dropped the `musig` feature, so the vault
  uses the standalone `musig2` 0.4 crate, with the wrapper sorting
  keys before aggregating (the crate does not) and rejecting empty
  key sets (the crate panics). WP1 step 1 done the same run:
  Mirror wallets `mirror-user`
  (`tb1q34z3l6739aqqfeuqvcfhtha7hp7zw35pn7g4cj`) and `mirror-hp`
  (`tb1qfcd449mq4jzglm9ess9ykqjhua4f7npzrymrmd`) created on the
  shared node, both unfunded. Taproot tweak + bech32m address DONE
  10 Dec 2026 (`prototype/vault/src/taproot.rs`, 4 new Rust tests,
  15 total, clippy + fmt clean): the `bitcoin` crate (0.32) is
  evaluated — its `TaprootSpendInfo` reproduces the BIP 341 wallet
  test vector exactly (key-path-only case, internal key
  `d6889cb0…a961d` → output key `53a1f6e4…da343`, mainnet address
  `bc1p2wsldez5mud2yam29q22wgfh9439spgduvct83k3pm50fcxa5dps59h4z5`),
  and the tweak is also computed manually (tagged hash `TapTweak`
  + `secp256k1` tweak-add) with the tests requiring both to agree;
  finding: `bitcoin` 0.32 pins `secp256k1` 0.29 while `musig2` 0.4
  wraps 0.31, so the boundary conversion goes through the 32-byte
  x-only serialization. The vault can now derive its funding
  address (`tb1p…` on Signet) from the MuSig2 aggregate. Next:
  the lock transaction — still gated on faucet coins.
- qBTC mint/burn on Signet: Taproot MuSig2 vault, ZK proof of lock,
  hybrid Schnorr + ML-DSA-65 authorisation, fresh address per lock.
- Single-asset vault: mSPY only, single-oracle, manual liquidation,
  no real value.
- Success criterion: every row in WHITEPAPER.md §3.4 and §3.5
  reproduces on Signet, and a qBTC mint/burn round trip completes
  with the PQC authorisation verified.
- Open decision to settle in this phase: the emergency-pause trigger
  policy (who attests a "credibly demonstrated" quantum computer).
- L1 backing-gap research (QUANTUM_WRAP_SPEC.md §5.1): P2WSH vault prototype (key hidden until spend) and BitVM2 PQC-gated vault study — the Taproot vault exposes its aggregate key at lock time, so the PQC rollup does not protect the backing.

## Phase 2 — Threshold oracle + Mirror Chain testnet

- 7-of-11 FROST oracle with BTC/USD and the first asset prices,
  auto-liquidation, mint/redeem on a Mirror Chain testnet.
- First AMM pools: mSPY/qBTC, mAAPL/qBTC, mPETR4/qBTC. Public
  testnet, bug bounty.
- First six assets live on testnet (mSPY, mAAPL, mPETR4, mVALE3,
  mMSFT, mQQQ); mMXRF11 second, as the FII and corporate-action proof.
- Listing proposal flow live on testnet: bond, 7-day challenge,
  oracle-diversity review.
- Success criterion: 3 months of testnet operation with no
  insurance-fund draw and no depeg >1% for >1 hour on any asset.

## Phase 3 — Audit + guarded mainnet

- 2 independent audits + formal verification of the collateral,
  liquidation and payout formulas.
- Supply cap US$ 100,000 equivalent per asset, in immutable code.
- Real BTC, real users, limited. mSPY + mAAPL + mPETR4 first.
- Perpetuals design frozen (funding every 8h, max 3x A/B, 2x C),
  but not launched.

## Phase 4 — Scale only on evidence

- Per asset: 6 months with no insurance-fund draw and no depeg >1%
  for >1 hour → cap US$ 1,000,000 for that asset. Another 6 months
  clean → cap US$ 10,000,000.
- Any insurance draw pauses scaling for that asset until a public
  post-mortem.
- Perpetuals launch in this phase (after spot has 6 clean months),
  then DLC-based forwards (7 / 30 / 90 days) for hedging.
- Insurance fund must hold its 5% target for the new cap before the
  cap rises (seeding rule, WHITEPAPER.md §10.2).

## Phase 5 — Long tail

- CRI/CRA basket synthetics (mCRI-BASKET, mCRA-BASKET) from ANBIMA/B3
  reference data; bonds (mTLT, mAGG); commodities (mXAG, oil);
  country ETFs; community-proposed assets, in liquidity order — each
  with its own cap ladder and its own oracle-diversity review.
- Options on the most liquid mASSETs (cash-settled, fully
  collateralized at inception).
- No further scaling without a second audit after any material change
  to the oracle set, rollup, or vault library.

## Gates (hard stops)

- No real BTC before 2 audits + formal verification.
- No asset launches without its own oracle-diversity review.
- No perpetuals before spot has 6 clean months.
- No cap rise before the insurance fund holds its 5% target.
- Any insurance-fund draw stops scaling for that asset until a public
  post-mortem.
