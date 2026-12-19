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
  address (`tb1p…` on Signet) from the MuSig2 aggregate.
- Release spend DONE 10 Dec 2026 (`prototype/vault/src/release.rs`,
  7 new Rust tests, 22 total, clippy + fmt clean): the 1-in/1-out
  Taproot key-path spend of the vault UTXO is built and signed
  offline — output = lock − 10 bps redeem fee − on-chain fee
  measured from the real 111 vB signed shape (demo 37,895 locked →
  **36,747 sats** to the user at 10 sat/vB; canonical 37,894,737 →
  **37,855,732 sats**); the two-party MuSig2 session signs the
  BIP 341 key-spend sighash under the TapTweak-applied aggregate,
  and the signature verifies against the Taproot output key but
  not the untweaked aggregate; the sighash binds the output (a
  1-satoshi change invalidates the signature). The lock
  transaction's *broadcast* is still gated on faucet coins, but
  the spend path is fully built, signed, and verified offline.
- P2WSH vault variant DONE 11 Dec 2026 (`prototype/vault/src/p2wsh.rs`,
  7 new Rust tests, 29 total, clippy + fmt clean) — the WP2b answer
  to the §5.1 backing gap, built and verified offline; on-Signet
  funding/release still gated on the same faucet coins. Key finding:
  SegWit v0 has no Schnorr, so the variant is a plain 2-of-2 ECDSA
  multisig (`OP_2 <pk1> <pk2> OP_2 OP_CHECKMULTISIG`, 71-byte witness
  script, keys BIP 67 sorted), not a MuSig2 vault — a MuSig2 Schnorr
  signature would fail consensus in a P2WSH script. The `tb1q…`
  funding address commits only to `sha256(script)` and the tests pin
  that neither key appears in the scriptPubKey, while the Taproot
  scriptPubKey embeds its output key directly. The BIP 143 sighash
  is computed two ways (the `bitcoin` crate and a manual
  implementation) and the tests require them to agree; each ECDSA
  signature verifies against its own party's key and no other.
  Measured cost of the switch at 10 sat/vB: the signed release is
  149–150 vB (fee measured at the 72-byte DER ceiling) vs the Taproot
  111 vB, so the demo release is 36,357 sats to the user instead of
  36,747 (−390 sats) and the canonical release 37,855,342 instead of
  37,855,732. Honest limit stated in the docs: at spend time the keys
  appear in the mempool, so hiding buys time, not immunity — the
  delay-plus-clawback path is the answer to that race, not this
  variant. Making P2WSH the default vault is the project owner's decision and
  is not taken here.
  ML-DSA-65 half DONE 2026-12-11 (this run, local only):
  `prototype/vault/src/pqc.rs`, 10 new Rust tests, 39 total — the
  hybrid authorisation half of WP2 step 4, built on the RustCrypto
  `ml-dsa` 0.1.3 crate (FIPS 204 ML-DSA-65: 32-byte seed, 1,952-byte
  public key, 3,309-byte signature). Keygen and deterministic signing
  reproduce the independent Wycheproof vector exactly (seed `2a`×32,
  message "Hello world", tcId 1) — the implementation is pinned
  against a standard vector set, not just against itself. The signed
  message is the SHA-256 digest of a canonical encoding of the vault
  terms (domain + vault id + asset + minted value + collateral ratio
  + BTC price + lock + created time), so a signature binds every term
  field: changing any one field invalidates it, and a mint signature
  is not a burn authorisation (the burn message binds vault id +
  release amount; the release destination is bound by the Schnorr
  signature over the BIP 341 sighash, not by this message). The
  keypair is fully determined by its 32-byte seed, so the CLI stores
  the seed and rebuilds the keypair from it. Invalid signature
  encodings are rejected at decode (all-0xFF out-of-range
  coefficients, all-zero malformed hint). Honest limit stated in the
  docs: the ML-DSA-65 half is generated and verified off-chain in
  Phase 1 — no L1 spend can verify it until Bitcoin adopts a
  post-quantum signature opcode.
  WP3 first slice DONE 2026-12-11 (this run, local only):
  `prototype/vault/src/oracle.rs`, 9 new Rust tests, 48 total —
  the single-oracle attestation format, signing, and verification.
  Canonical JSON (keys sorted, no whitespace, integer USD cents,
  schema string as domain separator) signed with plain BIP 340
  Schnorr over its SHA-256, so the format is threshold-ready: a
  Phase 2 FROST signature verifies through the same code, only
  the pinned key changes. Bounded staleness and published
  dispersion (research/sota-oracles.md R3/R4) are in the payload
  now: observed/expires timestamps with signer- and
  verifier-side freshness gates, and `confidence_bps` where 0 =
  unknown (single source) fails any capped-dispersion policy.
  Premise corrected: the oracle does not refuse prices that would
  liquidate a position (that veto belongs to no price source);
  liquidation is the ledger's decision on a verified attestation.
  Verification pinned against BIP 340 test vector 0. The 1%
  corroboration check (ORACLE_SPEC.md sections 2/5) is
  implemented as integer deviation math. Not yet: the live fetch
  of SPY/AAPL closes (WP3 second slice) — no live attestation
  produced yet.
  WP4 first slice DONE 2026-12-11 (this run, local only):
  `prototype/ledger.py` + `tests/test_ledger.py`, 12 new Python
  tests (90 total, all passing; `simulate.py` exit 0) — the CLI
  lifecycle driver and local ledger. One vault moves through exactly
  PROPOSED -> LOCKED -> MINTED -> BURNED -> RELEASED, with
  LIQUIDATED / DEFAULTED reachable only from MINTED by the manual
  liquidation command; every other transition is refused with state
  unchanged. Integer sat/cent/bps math matches `terms.rs` (demo
  US$ 10 mSPY lock 37,895 sats, release 37,857 after the 10 bps
  redeem fee; canonical lock 37,894,737). Mint and liquidation
  verify the oracle attestation in Python before proceeding: the
  canonical JSON is byte-identical to `oracle.rs`, checked with a
  pure-Python BIP 340 verifier pinned against test vector 0, with
  the same freshness and dispersion gates. Liquidation is gated by
  the math, not the operator: refused at or above the 150% line;
  the WP6 shock row reproduces on the ledger (200% position, BTC
  -50%, asset +10% -> CR 9,091 bps, gap drawn from the insurance
  fund first, remainder recorded as a haircut, vault DEFAULTED not
  settled). Honest limits stated in the module: the burn's Schnorr
  half is verified, the ML-DSA-65 half is length-checked and
  recorded with `mldsa_verified: false` until WP4 slice 2 wires the
  Rust `pqc.rs` verifier; lock confirmations and the release txid
  are recorded inputs, not chain queries or broadcasts yet.
  Next: WP3 live fetch and WP4 slice 2 (Signet confirmation check
  via public API + ML-DSA-65 verification wiring); on-Signet
  funding stays gated on faucet coins.
  WP4 slice 2a DONE 2026-12-11 (this run, local only):
  `prototype/signet.py` + `tests/test_signet.py`, 15 new Python
  tests (105 total, all passing; `simulate.py` exit 0) — the lock
  is now chain-checked through the public Signet API while the
  shared node is unsynced (CLI `lock-chain`, live fetch or saved
  `--tx-json`). Confirmations are derived from the tip
  (`tip - block_height + 1`), never taken from the caller; a tip
  below the lock's block (inconsistent views / reorg) is refused.
  Exactly one output may pay the vault address — a split lock is
  refused, not summed, because the release spend is 1-input and a
  second UTXO would be stranded outside it. Value, script type
  (`v1_p2tr` or `v0_p2wsh`), txid and confirmed status are all
  checked, and a mainnet `bc1...` vault address is refused loudly.
  Verified against the live chain the same run: Signet tip 334,714
  and a real P2TR output in that block (99,286,300 sats) passes
  `verify_lock_tx` as a 1-confirmation lock. Honest limit stated
  in the module: a public API is a trusted third party — the
  evidence records `source: mempool.space-signet`, and Phase 2
  must use a self-hosted node or header/Merkle proofs. Still
  open in slice 2: ML-DSA-65 verification wiring and release
  broadcast; on-Signet funding stays gated on faucet coins.
  WP3 second slice DONE 2026-12-11 (this run, local only) — WP3
  complete: `prototype/oracle_fetch.py` + `tests/test_oracle_fetch.py`,
  12 new Python tests (117 total, all passing; `simulate.py`
  exit 0). The oracle now fetches the live SPY/AAPL official
  closes, signs the `oracle.rs` payload (pure-Python BIP 340
  signing, pinned against test vector 0 — secret 3, aux 0
  reproduces the published signature exactly), and verifies
  through the ledger's independent verifier before emitting the
  JSON `ledger.py mint` consumes. Source finding: Finnhub needs
  a key this machine does not have and Stooq's CSV endpoint now
  answers with a JavaScript bot-wall, so the source is the Nasdaq
  historical-quote API and the payload slug says `nasdaq`; its
  8 Dec 2026 closes (SPY US$ 724.36, AAPL US$ 354.05) match
  ASSET_REGISTRY.md exactly. First live attestations 11 Dec 2026:
  10 Dec closes mSPY US$ 703.50 and mAAPL US$ 341.43, observed
  14.2h before fetch, `confidence_bps: 0` (single source — a
  capped-dispersion policy refuses them, by design). Premise
  finding: `observed_at_unix` is the 16:00 ET close, never the
  fetch time, so a Friday close is ~65.5h old at Monday's open
  and the ledger's flat 24h `max_age_secs` refuses every
  official-close attestation from Saturday morning to Monday's
  close — freshness policy must become kind-aware before WP5.
  Oracle test key lives outside the repo
  (`~/.config/satoshi-mirror-oracle/`, mode 0600; a
  group/other-readable key file is refused). Next: WP4 slice 2
  remainder (ML-DSA-65 verification wiring, release broadcast);
  on-Signet funding stays gated on faucet coins.
  Kind-aware freshness DONE 2026-12-11 (this run, local only):
  the flat 24h gate above is replaced by `default_max_age_secs`
  in both `prototype/ledger.py` and `prototype/vault/src/oracle.rs`
  — official close 96h (= signer expiry; Friday close mints
  Monday, >96h holiday stretch fails), TWAP window + 300s grace,
  BTCUSD official-close refused in both (24/7 collateral leg must
  be a live TWAP). Python field validation now matches the Rust
  signer's construction rules exactly. 2 new Python tests (119
  total), 1 new Rust test (49 total), clippy + fmt clean,
  `simulate.py` exit 0. Policy recorded in ORACLE_SPEC.md
  section 4, including the Phase 1 compromise (execution on the
  close until a TWAP feed exists). Next: WP4 slice 2 remainder
  (ML-DSA-65 verification wiring, release broadcast); faucet
  coins still gate on-Signet funding.
  WP4 slice 2b DONE 2026-12-11 (this run, local only):
  ML-DSA-65 verification is wired into the ledger — a burn is now
  recorded only with BOTH halves of the hybrid authorisation
  verified. Python delegates to a new Rust binary
  (`prototype/vault/src/bin/mirror-mldsa.rs`, verify/pubkey/sign,
  hex over stdin so seeds never hit argv) wrapping the same
  `pqc.rs` verifier pinned against Wycheproof, via
  `prototype/mldsa.py`, which computes the canonical burn digest
  byte-identically to `pqc.rs` (domain || vault_id || release
  u64be) and fails closed: no binary, no pinned ML-DSA-65 pubkey,
  or a bad signature refuses the burn with state unchanged; the
  record now carries `mldsa_verified: true` plus the pubkey
  SHA-256 fingerprint. 7 new Python tests (126 total, incl. a
  cross-language round trip against the real binary: sign with
  seed `42`x32, verify, +1 satoshi / other vault / other key all
  fail; garbage signature is invalid, not an error), 49 Rust
  tests, clippy + fmt clean, `simulate.py` exit 0. Divergence
  found and recorded in `mldsa.py`, not hidden: the ledger's
  `vault_id` derivation differs from `terms.rs`, so one id does
  not yet name both the on-chain vault and the ledger row —
  unify before WP5. Next: release broadcast (still gated on
  faucet coins for a real spend) and the vault_id unification.
  Vault-id unification DONE 2026-12-11 (this run, local only):
  one canonical `derive_vault_id` in `terms.rs` and `ledger.py` —
  domain-separated, length-prefixed asset, every term bound (owner
  key, asset, value, collateral ratio, BTC price, lock sats,
  creation time) plus a 16-byte proposer nonce, golden-vector
  pinned in both languages (`64e16cea…e1f` for the demo terms).
  Premise finding: neither old encoding could win as-is — the Rust
  id omitted ratio/price/lock and had no uniqueness term, so
  identical same-second proposals would collide and silently
  overwrite a live ledger record; the ledger id had no owner.
  `propose` now requires the owner's compressed pubkey (nonce
  random unless `--nonce`, always recorded), duplicate ids are
  refused with state unchanged, and burn refuses a valid Schnorr
  signature from any key but the recorded owner. 5 new Python
  tests (131 total), 1 new Rust test (50 total), clippy + fmt
  clean, `simulate.py` exit 0. Next: release broadcast, still
  gated on faucet coins for a real spend.
  Release chain-verification DONE 2026-12-11 (next loop run, local
  only): `verify_release_tx` / `fetch_release_evidence` in
  `prototype/signet.py`, `Ledger.release_verified` + CLI
  `release-chain` in `prototype/ledger.py`. Premise finding: the
  lock was chain-checked but the release was not — any 64-hex
  txid closed a burned vault, and the ledger booked the nominal
  release (37,857 sats demo) rather than what the user receives
  after the on-chain fee (36,747). Now the release must spend
  this vault's lock UTXO (txid/vout/prevout value/address match
  the lock evidence) in the exact 1-in/1-out `release.rs` shape,
  pay the user's Signet address, and decompose exactly: paid +
  capped on-chain fee (default cap 1,110 sats = 111 vB at
  10 sat/vB) = nominal release; evidence records the redeem-fee
  (38) vs miner-fee (1,148) split and the ledger books the paid
  amount. Chain-checked release refuses without chain-checked
  lock evidence. 12 new Python tests (143 total), `simulate.py`
  exit 0. Broadcast itself still gated on faucet coins.
- **Release broadcast DONE 11 Dec 2026** (local only, upload
  freeze): WP4 slice 2d — the raw signed Taproot release is
  validated locally before sending (exact shape, lock UTXO, user
  script via checksum-verified bech32/bech32m, exact fee
  decomposition, witness signature verified over the BIP 341
  sighash), POSTed only to a Signet API base with the echoed txid
  required to match the locally computed one; `--dry-run`
  validates and sends nothing. The ledger records the broadcast
  and stays BURNED until `release-chain` confirms that same txid;
  a different second release txid is refused. 10 new Python tests
  (153 total), `simulate.py` exit 0. Real broadcast still needs
  faucet coins. WP4 slice 2e (same day, local, upload freeze):
  lock broadcast — the signed funding tx is validated locally
  (exactly one vault output at/above the required lock, split
  locks and unsigned txs refused, funding signatures honestly
  not verified), POSTed only to a Signet API base; the ledger
  stays PROPOSED and `lock-chain` must confirm that same
  txid/vout/value. 9 new Python tests (162 total),
  `simulate.py` exit 0. WP4 slice 2f (same day, local, upload
  freeze): Merkle proof-of-lock — fetched lock/release evidence
  must carry an Electrum-format inclusion proof folded locally
  to the Merkle root of the 80-byte block header, header hash
  pinned to the tx-status hash and cross-checked against the
  height lookup, so the public API can no longer invent a
  confirmed lock; remaining trust (which header is in the best
  chain) stated honestly. Verified live against Signet block
  334,758 (388 txs, positions 0/194/387). 6 new Python tests
  (168 total), `simulate.py` exit 0. WP6 DONE (same day, local,
  upload freeze): fee split fixed to the whitepaper table (50% of
  mint/redeem fees to the insurance fund — the ledger routed 0%,
  the adversarial review's refill finding), `wp6_shock_demo.py`
  runs the shock end to end (fund at 5% target draws US$ 499.50,
  haircut US$ 500.42, DEFAULTED; mint fee alone contributes
  US$ 5.00, so a young fund needs seeding). 5 new Python tests
  (173 total), `simulate.py` exit 0. Operator CLI built (same
  day, local): the vault library could derive the funding address
  and sign the release but no command exposed either, so WP5 was
  un-runnable even with faucet coins. New Rust binary
  `mirror-vault` (`pubkey` / `address` / `burn-sign` /
  `release-sign`; secrets on stdin only, fresh /dev/urandom nonce
  seeds, mainnet user address refused, signature self-verified
  before emitting) — its release passes the ledger's own
  `validate_raw_release_tx` with signature verification, and its
  burn signature verifies under the ledger's BIP 340 rules.
  6 new Python tests (179 total), `simulate.py` exit 0. Remaining
  WP5 blocker is only the faucet coins (the lock-transaction
  builder gap found writing the runbook was closed the same
  day: `mirror-vault lock-sign`, 153 vB, change to the funding
  address, dust/insufficient/mainnet/self refused, validated by
  the ledger's own lock validator; 6 new tests, 192 total). WP7 runbook DONE (same
  day, local, upload freeze): `prototype/RUNBOOK.md` — full
  mSPY/mAAPL operator sequence, fresh keys per vault, expected
  amounts, limitations, Phase 2 handover; writing it exposed
  that nothing printed the ML-DSA-65 burn digest to sign, fixed
  via `mldsa.py burn-digest`; `tests/test_runbook.py` drift-checks
  every runbook command/amount against the real CLIs and ledger
  math. 7 new Python tests (186 total at that point), `simulate.py` exit 0.
  Mint hybrid authorisation DONE (same day, local, upload freeze):
  premise check found `Ledger.mint` verified neither hybrid half —
  `pqc.rs` claimed the ledger refused a mint without ML-DSA-65, but
  an attestation alone minted against anyone's locked vault. Mint
  now requires owner Schnorr (`mirror-vault mint-sign` over
  `ledger.mint_message`) + ML-DSA-65 over every term field
  (`mldsa.py mint-digest`, byte-identical to `pqc.rs`), fail-closed
  like burn, recorded as `mint_authorisation`; WP6 demo uses the
  real Rust ML-DSA-65 binary. 6 new tests (198 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet coins.
  Unverified-provenance guard DONE (same day, local, upload
  freeze): premise check found the plain CLI lock/release booked
  any 64-hex txid with caller-supplied numbers, indistinguishable
  in `status()` from a chain-checked WP5 round trip. Plain
  lock/release now need an explicit `--unverified-offline`
  acknowledgement, are recorded `lock/release_chain_verified:
  false` (legacy bare txids count unverified, recorded evidence
  counts verified), and `status()` lists
  `unverified_lock/release_vaults` — non-empty means the ledger
  is not WP5 evidence for those vaults. 3 new tests (201 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet coins.
  Vault-address binding DONE (same day, local, upload freeze):
  premise check found the ledger never recorded the HP key, so
  `lock-chain` accepted a confirmed payment of the right amount
  to ANY `tb1p...` address — a single-signature wallet the user
  controls alone would have minted like a 2-of-2 vault lock.
  `propose` now requires both party keys on the CLI, derives the
  funding address itself (pure-Python BIP 327 MuSig2 KeyAgg +
  BIP 341 TapTweak + bech32m, pinned against the Rust
  `mirror-vault address` golden for the secret-1/secret-2 keys),
  and `lock-chain` / `lock-broadcast` refuse any other address
  (pre-network on the CLI) and refuse HP-less vaults
  (`unbound_vaults` in `status()`). 5 new tests (206 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet coins.
  Payout-address binding DONE (same day, local, upload freeze):
  the symmetric hole — the burn authorisation binds the release
  amount, not its destination, and `release-chain` /
  `release-broadcast` accepted ANY `tb1...` address as "the user
  was paid", the HP's own wallet included; worse, the CLI
  broadcast first and only the booking would have been refused.
  `propose` now derives the owner's own payout addresses from the
  recorded owner key (P2WPKH BIP 173 + P2TR BIP 341/350, pure
  Python incl. a RIPEMD-160 fallback for OpenSSL builds without
  the legacy provider, pinned against the BIP 173 / Rust
  `mirror-vault pubkey` secret-1 output), records them, and both
  release paths plus the CLI (pre-network, before any broadcast)
  refuse any other destination; a tampered stored list refuses,
  pre-binding records re-derive from the owner key. 4 new tests
  (210 total), `simulate.py` exit 0. WP5 still blocked only on
  faucet coins. UTXO-uniqueness guard DONE (same day, local,
  upload freeze): premise check found the same confirmed lock
  output could be booked against a second vault (same party
  keys, fresh nonce) and minted against twice -- supply backed
  by sats counted twice. One `(txid, vout)` now backs one vault
  across booked locks, chain evidence and broadcast reservations
  (a different output of the same tx stays legal; a plain
  caller-supplied lock names no vout, so its whole tx is spoken
  for), one release tx closes one vault, and a tx booked as one
  vault's lock cannot be booked as another's release or vice
  versa. `status()` flags `duplicate_lock_utxos` /
  `duplicate_release_txids` for pre-guard or hand-edited state.
  3 new tests (213 total), `simulate.py` exit 0. WP5 still
  blocked only on faucet coins. Pre-signed timelocked refund
  DONE 12 Dec 2026 (research/sota-dlc.md R3, first slice; local,
  upload freeze): premise check -- the 2-of-2 key-path-only
  vault had no exit if the operator/oracle stalled, so the
  collateral could brick forever. `build_refund_tx` +
  `mirror-vault refund-sign` pre-sign a refund of the FULL lock
  (no redeem fee; demo 36,905 paid / 990 fee to P2WPKH at
  10 sat/vB) before the lock broadcasts (lock txid is known
  pre-broadcast), timestamp-form locktime only, sequence
  0xFFFFFFFE, CLI refuses locktimes under 6h ahead;
  `signet.validate_raw_refund_tx` re-checks it offline with the
  BIP 341 signature. Honest limit recorded: the chain cannot
  see the mint and positions have no expiry term yet, so a
  refund maturing on an open position would return collateral
  while the synthetic is outstanding -- ledger recording/gating
  plus an expiry term are the next slice, and the mainnet
  locktime policy stays an open question (R3/Q6). 219 Python
  tests (+6), 54 Rust (+4), clippy/fmt clean, `simulate.py`
  exit 0. WP5 still blocked only on faucet coins. Mint collateral check DONE 12 Dec 2026
  (extraordinary round, local, upload freeze): premise check --
  mint verified only the asset leg while the lock was sized from
  the operator-supplied propose-time BTC price, so a 10x
  inflated propose price minted US$ 10 backed at 18% CR.
  `Ledger.mint` now requires a fresh BTCUSD TWAP attestation,
  re-prices the locked sats, and refuses below the 150%
  liquidation line (never born liquidatable); mints between line
  and the 180% target are flagged `thin_mint_vaults` in
  `status()`. `oracle_fetch.py BTCUSD` produces the leg (signed
  5-minute TWAP, single source, live US$ 47,398.12 on 12 Dec
  2026); RUNBOOK step 6 fetches it right before minting. 7 new
  tests (226 total), `simulate.py` exit 0. WP5 still blocked only
  on faucet coins. Refund recording/gating DONE 12 Dec 2026
  (research/sota-dlc.md R3, second slice; local, upload
  freeze): premise check -- the pre-signed refund existed but
  the ledger neither recorded nor gated on it, so funding
  without a unilateral exit was operator discipline only.
  `Ledger.record_refund` / CLI `refund-record` book the
  validated refund (full lock, bound payout, verified
  signature, locktime >= 6h ahead; a second different refund
  refused, the earlier locktime governs), `lock-broadcast`
  (checked pre-POST on the CLI) and `lock_verified` refuse a
  lock UTXO no recorded refund spends, mint refuses a
  chain-locked vault with no refund or a matured locktime,
  and `status()` flags `no_refund_vaults` /
  `refund_matured_open_vaults`. 6 new tests (232 total),
  `simulate.py` exit 0. Remaining R3 work: an expiry term /
  mainnet locktime policy (open question Q6, the project owner's).
  WP5 still blocked only on faucet coins. Refund settlement
  DONE 12 Dec 2026 (research/sota-dlc.md R3, third slice;
  local, upload freeze): premise check -- the recorded refund
  gated funding but nothing could broadcast it at maturity or
  book its confirmation, so a stalled pre-mint vault stayed
  LOCKED forever even after the user recovered the collateral.
  `refund-broadcast` refuses an immature locktime pre-POST and
  accepts only the recorded txid; `refund-chain` verifies the
  exact locktime/sequence on chain (a cooperative release
  cannot book as a refund) and closes LOCKED -> REFUNDED,
  full lock minus miner fee, supply untouched. A refund
  settling against a MINTED/BURNED vault is refused as an
  incident, not a clean close. 8 new tests (240 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet coins.
  Fresh-address enforcement DONE 12 Dec 2026 (local, upload
  freeze): premise check -- "fresh address per lock" was runbook
  discipline only, and the MuSig2 aggregate is a pure function of
  the two party keys, so re-proposing with the same key pair (in
  either role order, for either asset) silently reused the vault
  address, linking both locks on chain. `propose` now refuses a
  vault address this ledger already knows, whatever state the
  first vault is in (a released vault's address stays burned),
  and `status()` flags `reused_vault_addresses` for pre-guard or
  hand-edited state. 2 new tests (242 total), `simulate.py`
  exit 0. WP5 still blocked only on faucet coins.
  Liquidation-collateral guard DONE 12 Dec 2026 (local, upload
  freeze): premise check -- liquidation/default is accounting
  only and moves no sats, yet `status()` neither flagged the
  seized collateral as unsettled nor counted LIQUIDATED/
  DEFAULTED in `refund_matured_open_vaults`, so a matured
  pre-signed refund could return the full lock on top of the
  written-off synthetic (double recovery) invisibly.
  `liquidate` now records `collateral_sats_unsettled`, `status()`
  flags `liquidation_collateral_unsettled_vaults` until a
  disposition is booked, and the matured-refund flag covers
  liquidated/defaulted vaults. 2 new tests (244 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet coins;
  a seized-collateral settlement path remains future work.
  Seized-collateral booking DONE 12 Dec 2026 (local, upload
  freeze): premise check -- the unsettled flag could never clear
  through the ledger and the matured-refund flag never stood
  down, so a correctly disposed lock read as unsettled forever.
  `signet.verify_seizure_tx` / CLI `seizure-chain` book the
  confirmed spend of a LIQUIDATED/DEFAULTED vault's lock UTXO:
  outputs recorded verbatim (destination split -- fund, user
  residual, keeper -- is unsettled policy, not judged), but a
  timelocked spend (the refund shape), an output back to the
  vault address, an over-cap miner fee, and the recorded refund
  txid itself are refused; booking clears both flags and keeps
  the LIQUIDATED/DEFAULTED distinction. Signing/broadcasting
  the seizure spend remains future work. 6 new tests (250
  total), `simulate.py` exit 0. WP5 still blocked only on
  faucet coins.
  Seizure signing/broadcast DONE 12 Dec 2026 (local, upload
  freeze): premise check -- booking existed but nothing in the
  prototype could build, sign, validate or send the
  disposition, so the unsettled flag could only clear via an
  externally crafted tx. `build_seizure_tx` +
  `mirror-vault seizure-sign` build the cooperative spend
  (fixed outputs exact + residual last, full lock minus only
  the miner fee, dust/overcommit/>8 outputs/vault-address/
  mainnet refused; demo split 5,000 + 31,595, fee 1,300 =
  130 vB at 10 sat/vB), `signet.validate_raw_seizure_tx` /
  `broadcast_seizure_tx` re-check it offline (BIP 341 sighash
  over every output; default fee cap 10 sat/vB x vsize, not
  the flat 1-output 1,110), and CLI `seizure-broadcast` runs
  every ledger refusal before the POST and records the
  broadcast without settling -- `status` flags
  `seizure_broadcast_unconfirmed_vaults` and the collateral
  stays unsettled until `seizure-chain` confirms the same
  txid (a different confirmed spend is refused). Honest
  limit recorded everywhere: signing needs BOTH keys, so a
  liquidated user who refuses cannot be seized against
  cooperatively; the non-cooperative path is the DLC
  CET/adaptor machinery (research/sota-dlc.md), still future
  work. 7 new Python tests (257 total), 3 new Rust tests
  (57 total), clippy/fmt clean, `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
  Oracle-key pinning DONE 12 Dec 2026 (local, upload freeze):
  premise check -- the "pinned" oracle key was supplied per
  call and the runbook told the operator to read it from the
  attestation JSON itself, so the signer pinned itself: any
  fresh key could sign a fake SPY/BTC price, mint
  undercollateralised supply or liquidate a healthy vault,
  and verification would agree the signer matched the "pin"
  (`$ORACLE_PK` was also never set anywhere in the runbook).
  The pin now lives in ledger state (`pin-oracle`, key read
  out of band from the oracle key file via
  `oracle_fetch.py --pubkey-only`); CLI mint/liquidate refuse
  with no pin recorded and refuse any other key, re-pinning a
  different key is refused (rotation = new ledger / Phase 2
  threshold set), the mint/liquidation oracle key is recorded
  on the vault, and `status()` flags
  `oracle_unpinned_vaults` / `oracle_key_mismatch_vaults` so a
  library/demo or hand-edited ledger cannot pass as WP5
  evidence. WP6 demo pins its demo oracle. 6 new tests (263
  total), `simulate.py` exit 0. WP5 still blocked only on
  faucet coins.
  ML-DSA-65 key binding DONE 12 Dec 2026 (local, upload
  freeze): premise check -- the symmetric hole to oracle
  pinning. The "pinned" ML-DSA-65 verifying key was supplied
  per mint/burn call and the runbook claimed mint/burn checked
  against the pinned file, but nothing recorded it: any fresh
  keypair signed and pinned itself, so whoever held (or
  quantum-broke) the owner Schnorr key needed no ML-DSA seed
  and the hybrid authorisation was one signature in two
  costumes. `propose` now binds the key's SHA-256 fingerprint
  to the vault (CLI requires the key file; wrong-size/non-hex
  refused before funding), mint/burn refuse any other key,
  the CLI refuses vaults with no bound key, and `status()`
  flags `mldsa_unpinned_vaults` / `mldsa_key_mismatch_vaults`.
  WP6 demo binds its real ML-DSA-65 key at propose. 4 new
  tests (267 total), `simulate.py` exit 0. WP5 still blocked
  only on faucet coins.
  Refund-lead-at-mint DONE 12 Dec 2026 (local, upload freeze):
  premise check -- the refund's 6h minimum lead was checked
  only when the refund was recorded, while mint refused only
  an already-matured locktime, so a vault could mint a minute
  before maturity and the supply was born against collateral
  the user could spend alone almost immediately. Mint now
  re-checks the same `REFUND_MIN_LEAD_SECS` lead at issuance
  (refused state-unchanged inside the lead; exactly at the
  lead mints, same boundary as `record_refund`). The runbook's
  7-day locktime is unaffected. 1 new test (268 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
  Lock-unspent recheck at mint DONE 12 Dec 2026 (local, upload
  freeze): premise check -- `lock-chain` proved the lock UTXO
  at booking time, but mint could come hours or days later and
  nothing re-asked the chain, so a cooperative spend, a
  matured refund, or a reorg between booking and mint issued
  supply against backing that had already left, undetectable
  until the release failed to confirm. The CLI mint now
  re-fetches the output's spend status plus the lock tx's
  confirmation status (`signet.fetch_lock_unspent_evidence`;
  the status leg catches a reorg-erased lock, whose outspend
  lookup also reads unspent), fail-closed on API failure, and
  refuses a lock that was never chain-checked at all. The
  evidence is recorded on the vault and `status()` flags
  chain-locked mints without it
  (`mint_lock_unspent_unchecked_vaults`). 9 new tests (277
  total), `simulate.py` exit 0. WP5 still blocked only on
  faucet coins; burn/liquidate do not re-check the UTXO yet.
  Lock-unspent recheck at burn/liquidate DONE 12 Dec 2026
  (local, upload freeze): premise check -- the mint recheck
  closed issuance, but both exits still trusted mint-time
  state, so a lock spent since mint (matured refund,
  cooperative spend, reorg) burned cleanly (supply destroyed,
  redeem fee charged, release impossible, claim record erased)
  and liquidated against phantom collateral (draw/haircut
  sized from `locked_sats`, understating the loss). One shared
  `_require_lock_unspent` now gates mint/burn/liquidate; the
  CLI fetches fresh evidence fail-closed at all three and
  refuses a never-chain-checked lock pre-network; a spent lock
  refuses state-unchanged as an incident, never a clean exit.
  Evidence recorded (`burn_lock_unspent_evidence`, liquidation
  record); `status()` flags unchecked chain-locked exits
  (`burn_lock_unspent_unchecked_vaults`,
  `liquidation_lock_unspent_unchecked_vaults`). 4 new tests
  (281 total), `simulate.py` exit 0. WP5 still blocked only on
  faucet coins.
  TWAP-window cap DONE 12 Dec 2026 (local, upload freeze):
  premise check -- ORACLE_SPEC.md section 3 defines 60s and 300s
  TWAPs only, but both implementations accepted any positive
  window, and the freshness budget is window + 300s grace, so a
  30-day "TWAP" observed 29 days ago verified as fresh: a stale
  average laundered into an execution price by relabelling its
  window. `MAX_TWAP_WINDOW_SECS = 300` now caps construction in
  `oracle.rs`, re-checked at Rust verification (public fields can
  bypass `Attestation::new`) and in `ledger.verify_attestation`;
  300s verifies, 301s and the 30-day case refuse correctly
  signed. 1 new Python test (282 total), 1 new Rust test (58
  total), clippy/fmt clean, `simulate.py` exit 0. WP5 still
  blocked only on faucet coins.
  BTCUSD two-venue leg DONE 12 Dec 2026 (local, upload
  freeze): premise check -- ORACLE_SPEC.md section 2 gives
  BTC/USD the strongest diversity requirement, but the
  producer read Kraken alone with `confidence_bps: 0`, so one
  venue's bad print re-priced every vault's collateral.
  `oracle_fetch.py BTCUSD` now combines Kraken VWAP TWAP and
  Coinbase close TWAP over the same five completed minutes
  (mean attested, spread published as `confidence_bps`,
  floored at 1), and emits nothing on >1% venue disagreement
  (no median to discard against with two sources -- the
  round is skipped). Live: US$ 48,128.97, spread 3 bps; the
  first live attempt caught Coinbase serving ~4-minute-stale
  candles without an explicit start/end window, now sent.
  Equity leg stays single-source. 2 new tests (284 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
  Equity two-source corroboration DONE 12 Dec 2026 (local,
  upload freeze): the symmetric gap -- the mSPY/mAAPL leg was
  Nasdaq alone with `confidence_bps: 0`, refused by any
  capped-dispersion policy, so one vendor's bad print priced
  every mint. The close is now corroborated against Yahoo
  Finance's unadjusted close for the identical session
  (session date read in America/New_York, `adjclose` never
  read, wrong symbol/currency/null/missing session refuse);
  the Nasdaq official print is attested as-is (a vendor mean
  would be a price neither published), spread published as
  `confidence_bps` floored at 1, >1% disagreement emits
  nothing. Live: 11 Dec closes agreed to the cent (SPY
  US$ 705.29, AAPL US$ 338.65, confidence 1 bp). Honest
  limit: both vendors report the same auction/tape --
  independence of vendor path, not of price formation;
  ORACLE_SPEC.md section 2 updated to say so. 2 new tests
  (286 total), `simulate.py` exit 0. WP5 still blocked only
  on faucet coins.
  Dispersion cap enforced at the consumer DONE 12 Dec 2026
  (local, upload freeze): premise check -- both legs now publish
  measured dispersion and the producer emits nothing on >1%
  disagreement, but nothing consumed it: mint defaulted
  `max_confidence_bps` to None (no cap), the CLI never passed
  one, and liquidate accepted none, so a correctly signed
  attestation with `confidence_bps` 5000 -- or 0, unknown /
  single-source -- minted and liquidated exactly like a tight
  one (the unchecked-confidence failure mode: the price is
  trusted precisely when the oracle flags it untrustworthy).
  `MAX_CONFIDENCE_BPS = 100` (ORACLE_SPEC.md sections 2/5) now
  applies by default on both legs at mint and liquidate; a
  caller may tighten it, never widen it; burn/redemption takes
  no price and never halts on dispersion. The producer
  self-verifies under the same cap, the WP6 demo publishes
  measured dispersion, and `status()` flags
  `wide_dispersion_vaults` for pre-guard/hand-edited records.
  5 new tests (291 total), `simulate.py` exit 0. WP5 still
  blocked only on faucet coins.
  Class A target floor DONE 12 Dec 2026 (local, upload
  freeze): premise check -- the 180% Class A target was a
  default, not a floor: `propose` (and Rust `VaultTerms::new`)
  accepted any target above the 150% liquidation line, so a
  151% vault locked 31,789 sats for the US$ 10 demo mint
  instead of 37,895, supply born with a 1-point buffer the
  class pricing never agreed to, and `thin_mint_vaults`
  compared against the vault's own lowered target so nothing
  flagged it. Targets below 18,000 bps now refuse in both
  implementations (higher stays legal; WP6 proposes 200%),
  and the thin-mint flag floors at the Class A target so a
  pre-guard/hand-edited low-target vault still flags.
  1 new Python test (292 total), Rust assertions extended
  (58 total), clippy/fmt clean, `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
  Freshness budget cannot widen DONE 12 Dec 2026 (local,
  upload freeze): premise check -- the kind-aware max age was
  documented as the widest policy, but an explicit
  `max_age_secs` overrode it in both implementations, and
  `liquidate` shares one budget across both legs, so the
  equity leg's 96h verified a 3-day-old BTCUSD TWAP as fresh
  (a long signer-chosen expiry does not bound age) and a
  365-day budget verified a month-old official close. The
  budget may now only tighten the kind-aware default
  (`_effective_max_age_secs` in `ledger.py`, capped in
  `oracle.rs::check_fresh`, so signing a stale price under a
  wide budget refuses too); `status()` flags
  `stale_attestation_vaults` for pre-guard/hand-edited records,
  aged at consumption time. 1 new Python test (293 total),
  1 new Rust test (59 total), clippy/fmt clean,
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
  Attestation provenance bound at the consumer DONE 12 Dec
  2026 (local, upload freeze): premise check -- ORACLE_SPEC.md
  section 2 requires two sources per leg and both producer
  legs emit the two-source slug, but mint/liquidate checked
  only the slug's shape, so a correctly signed single-vendor
  print (`nasdaq` / `kraken`) claiming `confidence_bps` 1, or
  an equity TWAP from a hand-typed source (no such Phase 1
  feed), minted exactly like the spec'd print (reproduced).
  Mint/liquidate now require the exact Phase 1 (kind, source)
  path per leg (`official_close`/`nasdaq-yahoo`,
  `twap`/`kraken-coinbase`); `status()` flags
  `wrong_source_vaults` for pre-guard/hand-edited records.
  Honest limit: a compromised signer can lie in the slug --
  the check makes the provenance claim explicit and auditable,
  it does not verify the vendors were read. 2 new Python
  tests (295 total), `simulate.py` exit 0, WP6 demo OK. WP5
  still blocked only on faucet coins.
  Attestation replay refused DONE 12 Dec 2026 (local, upload
  freeze): premise check -- freshness is a window, not an
  ordering, so a vault minted on the current close could be
  liquidated on an older, higher close still inside its 96h
  window (reproduced: debt doubled, healthy 180% vault
  DEFAULTED), shielded by an older low close, or priced on an
  older BTCUSD print inside the TWAP window. Acceptance is now
  monotonic per asset in the ledger (high-water mark derived
  from recorded attestations, so pre-guard state files gain the
  guard on load; equal timestamps stay legal), and `status()`
  flags `replayed_attestation_vaults` for pre-guard/hand-edited
  records. Honest limit: per-ledger only -- a newer print no
  transition has presented is invisible, so Phase 2 needs a
  round/sequence id. 2 new Python tests (297 total),
  `simulate.py` exit 0, WP6 demo OK. WP5 still blocked only on
  faucet coins.
  Inclusive liquidation line, exact comparison DONE 12 Dec 2026
  (local, upload freeze): premise check -- WHITEPAPER.md
  sections 3.4/10.1 and simulate.py make the 150% line
  inclusive ("LIQ = at or below"), but the ledger compared the
  rounded bps and got the boundary backwards on both sides
  (reproduced: 40,000 sats at BTC US$ 37,500 = exactly 1,500
  cents against the US$ 10 demo mint minted at 15,000 bps --
  born liquidatable -- and the same position then refused
  liquidation; collateral of 1,499.6 cents rounds to 1,500 /
  15,000 bps, so a below-line position minted and could not be
  liquidated). `_at_or_below_liquidation_line` cross-multiplies
  the exact rationals (sats x BTC price vs minted value at
  mint; vs minted x asset / mint price at liquidation), so no
  cent/bps rounding gates either transition; 1 satoshi over
  the exact line mints thin / refuses liquidation even though
  the recorded rounded bps still reads 15,000. 2 new Python
  tests (299 total), `simulate.py` exit 0, WP6 demo OK. WP5
  still blocked only on faucet coins.
  Negated party key refused DONE 12 Dec 2026 (local, upload
  freeze): premise check -- identical user/HP keys were refused
  as a 1-of-1 in 2-of-2 costume, but a key paired with its
  negation (same x-coordinate, 02/03 prefix flipped) passed in
  both implementations (reproduced: G + -G proposed in the
  ledger and derived Taproot + P2WSH addresses in the Rust
  CLI), yet whoever knows one secret knows its negation, so a
  single party held both shares and could spend the lock alone
  while supply was outstanding. Distinct now means distinct
  x-coordinates in `ledger.musig2_aggregate_xonly`, Rust
  `key_agg_context` (covering the CLI address/sign paths and
  release signing) and both CLI party checks; `status()` flags
  `single_secret_party_key_vaults` for pre-guard/hand-edited
  state. 2 new Python tests (301 total), 1 new Rust test (60
  total), clippy/fmt clean, `simulate.py` exit 0, WP6 demo OK.
  WP5 still blocked only on faucet coins.
  Ledger file lock DONE 12 Dec 2026 (local, upload freeze):
  premise check -- every CLI command is load -> dispatch ->
  save, dispatch can sit on a network fetch for seconds, and
  nothing serialised two overlapping commands, so the second
  save silently erased the first command's transition
  (reproduced: insurance fund funded 500 cents, a stale save
  -- `status` saves too -- took it back to 0; the same shape
  erases a mint or a broadcast record after the sats moved).
  The CLI now holds an exclusive advisory flock on
  `<ledger>.lock` for the whole command, broadcast POST
  included, and `save` uses a per-process tmp file with fsync
  before/after the atomic replace, so a crash leaves the old
  state or the new one, never a torn acceptance record.
  Advisory only: hand-editing the JSON still bypasses it,
  which is what the `status()` audit flags exist for.
  2 new Python tests (303 total), `simulate.py` exit 0.
  WP5 still blocked only on faucet coins.
  Broadcast refused before the POST DONE 12 Dec 2026 (local,
  upload freeze): premise check -- seizure-broadcast ran every
  ledger refusal before sending, but lock/release-broadcast
  checked only the bound address (and the recorded refund)
  before the POST, so release-broadcast on a MINTED vault
  posted the cooperative spend -- collateral returned while
  the synthetic was outstanding -- and only the booking was
  refused (reproduced with a faked network: POST, then
  refusal); a second, different signed release and a re-run
  lock-broadcast on a LOCKED vault (a second funding UTXO
  stranded outside the 1-input release) posted first too.
  `_require_lock_broadcastable` /
  `_require_release_broadcastable` now hold every locally
  decidable refusal, shared by `record_*` and the CLI, which
  validates the raw tx, runs them, and only then broadcasts
  (dry-run surfaces the same refusal); the refund settlement
  check likewise refuses a txid another vault claims before
  the POST. 2 new Python tests (305 total), `simulate.py`
  exit 0. WP5 still blocked only on faucet coins.
  Raw-content binding DONE 13 Dec 2026 (local, upload freeze):
  premise check -- the Merkle proof binds the txid to a block,
  but every field the chain verifiers consume (input identity,
  output values/scripts/addresses, locktime, sequence) came
  from the API's JSON, so a lying API could take any confirmed
  txid, fabricate JSON saying it pays the vault the required
  lock, attach the genuine proof, and mint against backing
  that never existed (reproduced). The four fetchers
  (lock/release/refund/seizure) now also fetch the raw
  transaction, parse it locally, recompute its txid from the
  stripped serialization, and require every consumed JSON
  field to match the bytes before recording evidence
  (`raw_tx.contents_verified` + sha256/size in the evidence);
  `status()` flags `unproven_chain_evidence_vaults` for booked
  evidence lacking the Merkle proof or the raw binding
  (`--tx-json` fixtures, pre-guard records). Honest limits:
  prevout value/address are not in the spending transaction
  (checked against the raw-bound lock evidence; the input
  identity spending that UTXO is in the bytes), and
  confirmation/tip/header-chain remain API assertions narrowed
  by the Merkle proof. Live API check attempted this run and
  timed out; binding is verified offline against fixtures in
  the API's exact shape, incl. a legacy P2PKH raw tx.
  6 new Python tests (311 total), `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
  Integer-domain guard DONE 13 Dec 2026: premise check -- the
  Rust side gets integer cents/sats from its u64 types, Python
  did not: `fund_insurance(10.5)` booked fractional cents into
  the insurance fund (and from there into liquidation draws and
  haircuts), `propose` with a float or string amount crashed
  with AttributeError/TypeError instead of refusing, and an
  attestation price typed as the string "72436" crashed the
  verifier -- its canonical JSON formats identically to the
  integer, so only the type check separates the payload the
  Rust signer can produce from one it cannot (all reproduced).
  `_require_int` now guards every public money/sats/timestamp
  entry point (`propose`, `lock`, `fund_insurance`, the math
  helpers, `derive_vault_id`'s fixed-width packing, and every
  numeric attestation field; `bool` refused -- `True` is not
  one cent), refusals are `LedgerError` with state unchanged,
  and `status()` flags `non_integer_accounting_fields` for
  pre-guard or hand-edited books. 5 new Python tests (316
  total), `simulate.py` exit 0. WP5 still blocked only on
  faucet coins.
  Dust floor DONE 13 Dec 2026: premise check -- the 330-sat
  P2TR/P2WSH dust limit was enforced only on seizure outputs,
  so a 1-cent mint proposed valid terms in both implementations
  locking 38 sats (reproduced), an output no standard relay
  policy carries: the vault could never be funded, and its
  release/refund payout after fees would have been dust too --
  for the pre-signed refund, discovered exactly when the
  unilateral exit is needed. `MIN_VAULT_LOCK_SATS = 330` now
  refuses dust locks at `Ledger.propose` and Rust
  `VaultTerms::new`, `mirror-vault lock-sign` and
  `validate_raw_lock_tx` refuse a dust funding output, and the
  Taproot/P2WSH spend builders plus `validate_raw_release_tx` /
  `validate_raw_refund_tx` refuse a dust payout (boundary 330
  builds/validates everywhere); `status()` flags
  `dust_lock_vaults` for pre-guard or hand-edited records.
  Honest limit: a relay-standardness floor, not an economic
  minimum -- a 330-sat lock still cannot pay a release fee and
  leave a non-dust output, which the builders refuse at signing
  time; chain verifiers still book a dust output that somehow
  confirmed, recording what the chain did. 4 new Python tests
  (320 total), 2 new Rust tests (62 total), clippy/fmt clean,
  `simulate.py` exit 0. WP5 still blocked only on faucet coins.
  MAX_MONEY ceiling DONE 13 Dec 2026: premise check -- the dust
  floor had no mirror image, so propose accepted a required lock
  of 85x the total BTC supply (reproduced: US$ 10M mint at a
  1-cent BTC price locking 1.8e17 sats), as unfundable as a dust
  lock at the other end, and the Rust `lock_sats` truncated its
  u128 result into u64 so the two implementations could disagree
  on the lock amount itself. `MAX_VAULT_LOCK_SATS` (21M BTC) now
  refuses over-ceiling locks at `Ledger.propose`, the plain
  `lock`, and Rust `VaultTerms::new` (boundary exactly MAX_MONEY
  builds/proposes, +1 sat refuses); `lock_sats` asserts instead
  of truncating; `status()` flags `over_max_money_lock_vaults`.
  3 new Python tests (323 total), Rust assertions extended (62
  total), clippy/fmt clean, `simulate.py` exit 0. WP5 still
  blocked only on faucet coins.
  Integer-domain guard, second half DONE 13 Dec 2026: premise
  check -- the first pass guarded only propose/lock/
  fund_insurance and the attestation fields, so `mint` with a
  fractional `now_unix` still minted and wrote a float into the
  transition log (the WP5 evidence record), `pin_oracle` did
  the same, and the fee/collateral/CR helpers still returned
  floats (all reproduced). `_require_int` now guards every
  `now_unix` entry point (mint/burn/liquidate/release, the
  record/verified chain paths, `verify_attestation`,
  `pin_oracle`, `status`), `_transition` re-checks as a
  backstop so no path can stamp the log with a non-integer
  time, the math helpers refuse non-integer inputs, and
  `status()` flags `non_integer_log_timestamps` for pre-guard
  or hand-edited logs. 3 new Python tests (326 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet coins.
  Monotonic vault time DONE 13 Dec 2026: premise check --
  every time gate (attestation freshness/expiry, the refund
  6h lead at record and mint, refund maturity) is evaluated
  against the caller-supplied `now_unix`, and nothing tied it
  to the vault's own history, so a lock booked a year before
  its proposal was accepted (reproduced) and backdating made
  a soon-maturing refund pass its lead check and a stale
  attestation verify as fresh. `_require_monotonic_vault_time`
  now refuses any transition or record stamped before the
  vault's last logged event (creation time included; equal
  timestamps stay legal), checked in `_transition` as a
  backstop and before every non-transition record mutates;
  `status()` flags `out_of_order_log_vaults`. Honest limit:
  this bounds backdating to the last recorded event, it does
  not prove the clock -- Phase 2 needs a trusted clock /
  chain-time anchor. 3 new Python tests (329 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet coins.
  Accounting conservation DONE 13 Dec 2026: premise check --
  the books were audited for integer type but not sign or
  conservation, so a negative insurance fund passed
  `status()` clean and liquidation booked a negative draw
  (haircut inflated by the deficit, fund "repaid" by the
  sign flip; reproduced). Mint/burn/liquidate refuse to
  book on non-integer or negative accounting fields, and
  `status()` flags `negative_accounting_fields` /
  `accounting_mismatch_fields` (supply vs MINTED vaults net
  of mint fee, draws/haircuts vs liquidation records, fee
  split vs fees collected). 4 new Python tests (333 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet coins.
  Fee/fund conservation DONE 13 Dec 2026: premise check -- the
  previous audit checked only that the fee split sums to fees
  collected, so a hand-inflated insurance fund, or fees and
  both split halves inflated consistently, passed `status()`
  clean and liquidation drew against coverage that never
  existed (reproduced); `fund_insurance` also booked onto
  corrupt books (negative deepened, fractional booked, string
  crashed). Fees now re-derive from the recorded per-vault
  mint/redeem fee records (missing/misplaced/mis-sized records
  flag), each split half from its share of those fees, and
  the fund from the logged `INSURANCE_FUNDED` seeding plus
  the insurance fee share minus recorded draws -- seeding is
  operator input, but logged input (pre-split unsplit legacy
  still exempt); `fund_insurance` refuses corrupt books.
  4 new Python tests (337 total), `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
  Audit-as-gate DONE 13 Dec 2026: premise check -- the
  conservation audit only flagged mismatches in `status()`;
  mint/burn/liquidate/`fund_insurance` checked only
  non-negative integers, so a hand-inflated fund still
  liquidated and drew the full gap from phantom coverage
  with a zero haircut (reproduced). `_require_sane_books`
  now refuses every booking transition while any audit
  identity fails, state unchanged. 2 new Python tests
  (339 total), `simulate.py` exit 0. WP5 still blocked only
  on faucet coins.
  Vault-identity re-derivation DONE 13 Dec 2026: premise
  check -- the vault id binds every term at propose but was
  never re-derived, so editing the minted value +10% after
  the lock minted 1,099 cents against collateral sized for
  1,000 with a clean conservation audit, and a cloned
  MINTED record under a second key double-counted supply
  (both reproduced). Key, recorded id and re-derived id
  must now agree (required lock re-derives too, terms must
  be propose-legal); `status()` flags
  `vault_identity_mismatch_vaults` and mint/burn/
  liquidate/`fund_insurance` refuse while any exist. 2 new
  Python tests (341 total), `simulate.py` exit 0. WP5 still
  blocked only on faucet coins.
  Vault-address re-derivation DONE 13 Dec 2026: premise
  check -- the vault address is bound at propose, but the
  chain paths read it back from the stored string, so
  editing `vault_address` to the owner's single-signature
  P2TR payout booked a confirmed payment there as 2-of-2
  backing (reproduced), the exact hole the binding closed
  one hand-edit later; the payout binding already
  re-derived on every check, the vault binding did not.
  Aggregate key, output key and address must now re-derive
  from the recorded party keys at lock/refund/broadcast and
  on the release/refund/seizure exit paths (legacy unbound
  records keep their leniency and flag); `status()` flags
  `vault_address_mismatch_vaults`. 2 new Python tests
  (343 total), `simulate.py` exit 0. WP5 still blocked only
  on faucet coins.
  Duplicate-claim gate DONE 13 Dec 2026: premise check -- the
  booking paths refuse one lock UTXO backing two vaults, one
  release tx closing two, and one tx as both lock and another
  vault's release, but a pre-guard/hand-edited duplicate was
  only flagged in `status()`, so copying a lock txid onto a
  second LOCKED record minted both (1,998 cents of supply
  against one 37,895-sat lock, reproduced). `_claim_conflicts`
  mirrors the booking rules (vout overlap, unnamed vout covers
  the tx; different named outputs of one tx stay legal) and
  `_require_sane_books` now refuses mint/burn/liquidate/
  `fund_insurance` while any conflict exists, state unchanged.
  2 new Python tests (345 total), `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
  State/log consistency gate DONE 13 Dec 2026: premise check --
  every audit derived from the stored `state` field, which was
  never checked against the transition log, so editing a
  LIQUIDATED vault back to MINTED (supply restored to match)
  passed conservation and identity clean and a second
  liquidation drew another 99,992 cents from the insurance
  fund for the same position (reproduced; the same
  resurrection re-burns or re-mints a closed vault).
  `_state_log_mismatches` replays each vault's log through
  `LEGAL_TRANSITIONS` (self-loops for non-transition records)
  and requires landing exactly on the recorded state -- missing
  creation, wrong `from`, illegal jump, unknown-vault entry
  and rewound state all flag `state_log_mismatch_vaults`;
  `_require_sane_books` refuses mint/burn/liquidate/
  `fund_insurance` while any exist, state unchanged. Honest
  limit: an editor who rewrites state and log consistently
  still passes -- the log is evidence, not a signature; Phase 2
  needs the log anchored (hash chain / rollup). 2 new Python
  tests (347 total), `simulate.py` exit 0. WP5 still blocked
  only on faucet coins.
  Liquidation-record re-derivation DONE 13 Dec 2026: premise
  check -- the conservation audit summed recorded draws and
  haircuts but never re-derived the record, so moving a
  LIQUIDATED vault's whole 99,992-cent draw into its haircut
  (totals and fund edited to match) passed every audit clean
  and restored the insurance fund to its pre-liquidation
  balance, coverage the next liquidation would draw a second
  time (reproduced). `_liquidation_record_mismatches` now
  re-derives debt, collateral, CR, gap, the DEFAULTED/haircut
  correspondence and unsettled sats from the recorded
  attestations and booked lock, and the draw as
  `min(gap, fund)` with the fund reconstructed at that point
  in the log (seedings and insurance fee shares before the
  entry, minus earlier draws; later seeding cannot cover an
  earlier gap, and flipping state+log to DEFAULTED does not
  launder a zero draw); `status()` flags
  `liquidation_record_mismatch_vaults` and
  `_require_sane_books` refuses mint/burn/liquidate/
  `fund_insurance` while any exist. 2 new Python tests (349
  total), `simulate.py` exit 0. WP5 still blocked only on
  faucet coins.
  Mint-record re-derivation DONE 13 Dec 2026: premise check --
  the liquidation audit re-derives debt from the recorded mint
  attestation, but nothing checked that record itself (the
  stored attestation carries no signature), so editing the
  mint price 10x up shrank the debt basis 10x and a vault at a
  real 60% CR after a BTC crash presented as 600%, with
  liquidation refusing a position deep below the line and no
  status flag firing (reproduced). `_mint_record_mismatches`
  now requires the record present exactly on minted vaults,
  both legs claiming Phase 1 provenance inside the dispersion
  cap and fresh/unexpired at the logged mint time, collateral
  and CR re-derived from the booked lock above the liquidation
  line, and the mint log entry naming the same fee, prices,
  source, collateral and CR; `status()` flags
  `mint_record_mismatch_vaults` and `_require_sane_books`
  refuses mint/burn/liquidate/`fund_insurance` while any
  exist. Honest limit: rewriting record and log consistently
  still passes -- Phase 2 needs the signed envelope stored and
  re-verified, or the log anchored. 2 new Python tests (351
  total), `simulate.py` exit 0. WP5 still blocked only on
  faucet coins.
  Lock-record re-derivation DONE 13 Dec 2026: premise check --
  `locked_sats` is the collateral basis mint re-prices, burn
  sizes the release from and liquidation sizes the draw from,
  but nothing checked it before mint (the mint-record audit
  catches the edit only after mint), so editing it 10x up
  while LOCKED minted after a BTC crash at a presented 600%
  CR against a real 60%, defeating the born-liquidatable
  gate (reproduced, no status flag). `_lock_record_mismatches`
  now requires the record absent exactly on PROPOSED vaults;
  on locked vaults an integer amount between the required
  lock and MAX_MONEY under a 64-hex txid, named identically
  by the PROPOSED -> LOCKED log entry, with no recorded
  lock/broadcast/refund evidence naming a different UTXO or
  amount (partial legacy evidence judged on the fields it
  carries); `status()` flags `lock_record_mismatch_vaults`
  and `_require_sane_books` refuses mint/burn/liquidate/
  `fund_insurance` while any exist. 2 new Python tests (353
  total), `simulate.py` exit 0. WP5 still blocked only on
  faucet coins.
  Release-record re-derivation DONE 13 Dec 2026: premise
  check -- `released_sats` is the round trip's closing
  figure, but nothing checked it after booking, so editing
  it 10x up and flipping `release_chain_verified` on a
  caller-supplied release passed every audit, dropped the
  vault from `unverified_release_vaults` and booked further
  transitions on top (reproduced). `_release_record_mismatches`
  now requires the record absent exactly on non-RELEASED
  vaults (a recorded broadcast legal only while BURNED or
  after the release it names); on RELEASED vaults a 64-hex
  txid and an amount in 1..nominal named identically by
  the BURNED -> RELEASED log entry, provenance consistent
  both ways -- plain path exactly nominal/unverified/no
  evidence, chain path the evidence's paid amount with the
  decomposition summing to nominal and the verified flag
  true only with that evidence present (partial legacy
  evidence judged on the fields it carries, txid + paid
  required); `status()` flags
  `release_record_mismatch_vaults` and `_require_sane_books`
  refuses mint/burn/liquidate/`fund_insurance` while any
  exist. 2 new Python tests (355 total), `simulate.py`
  exit 0. WP5 still blocked only on faucet coins.
  Authorisation-record re-derivation DONE 13 Dec 2026:
  premise check -- mint/burn verify both hybrid halves
  before booking, but the stored record carries only flags
  and nothing re-read them, so deleting
  `mint_authorisation` from a MINTED vault passed every
  audit and burned cleanly, and flipping
  `burn_authorisation` to unverified under a foreign key
  still released the collateral (reproduced; the ML-DSA
  status flags only inspect records that are present).
  `_authorisation_record_mismatches` now requires each
  record present exactly on the vaults whose transition it
  authorised (mint: every state past LOCKED; burn:
  BURNED/RELEASED), exactly the fields the verifier
  writes, the recorded owner as signer, both halves
  verified at full ML-DSA-65 signature size, and one
  ML-DSA-65 fingerprint across mint and burn (the
  propose-time pin when one exists), with the burn record
  matching the MINTED -> BURNED log entry's release amount
  and verified claim; `status()` flags
  `authorisation_record_mismatch_vaults`,
  `_require_sane_books` refuses mint/burn/liquidate/
  `fund_insurance` while any exist, and the release paths
  (plain, broadcast pre-POST, chain-checked) refuse on a
  mismatched vault. Honest limit: the flags are evidence
  the check ran, not the signatures -- a record fabricated
  consistently with the log still passes; Phase 2 needs
  the signed envelope stored. 2 new Python tests (357
  total), `simulate.py` exit 0. WP5 still blocked only on
  faucet coins.
  Oracle-pin re-derivation DONE 13 Dec 2026: premise check
  -- the pinned oracle key was trusted as recorded in the
  `pinned_oracle_pubkey` field, and nothing re-read the
  `ORACLE_PINNED` log entry that recorded the out-of-band
  decision, so editing the field to an attacker's key (log
  still naming the real oracle) minted on attacker-signed
  prices with no status flag -- the signer-mismatch audit
  compares the mint signer against the edited field -- and
  deleting the field let `pin_oracle` silently re-pin a
  different key over the logged pin (both reproduced).
  `_oracle_pin_mismatches` now holds the field to exactly
  the key the single log entry named: field with no entry,
  entry with a deleted/different field, a second entry, or
  a malformed key on either side all mismatch; `status()`
  flags `oracle_pin_mismatches`, and pin/mint/liquidate
  plus `_require_sane_books` refuse while any exist.
  Honest limit: editing field and log entry together still
  passes -- the log is evidence, not a signature. 2 new
  Python tests (359 total), `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
- Refund-record gate DONE 2026-12-13 (this run): premise
  check on the WP5 bottleneck (width frozen, no new asset).
  `record_refund` validated the pre-signed refund before
  booking and the mint gate re-read the stored locktime, but
  nothing held the stored record to the log entry written
  when it booked: editing `locktime_unix` a year into the
  future (log still naming the real locktime 6h out) minted
  a minute before the actual refund matured with no status
  flag, and deleting the record let a different refund be
  recorded over the logged one, hiding the earlier locktime
  that still governs on chain (both reproduced).
  `_refund_record_mismatches` now requires exactly one log
  entry naming the record identically (txid, lock UTXO,
  paid of locked sats, payout address, locktime), booked
  while PROPOSED/LOCKED/MINTED with the 6h lead holding at
  record time, and every field `record_refund` gated on
  still satisfied, including agreement with any
  broadcast/booked lock; absent record + absent entry stays
  the ordinary unfunded/offline vault. `status()` flags
  `refund_record_mismatch_vaults`; mint/burn/liquidate/fund
  (sane-books gate) and the funding, refund-settlement and
  seizure paths refuse while any exist. Honest limit:
  rewriting record and log consistently still passes -- the
  log is evidence, not a signature. 2 new Python tests
  (361 total), `simulate.py` exit 0. WP5 still blocked only
  on faucet coins.
- Seizure-record gate DONE 2026-12-13 (this run): premise
  check on the WP5 bottleneck (width frozen, no new asset).
  The seizure booking paths validated the disposition before
  booking and zeroed `collateral_sats_unsettled` -- the field
  that stands the unsettled and matured-refund flags down --
  but nothing held the stored record to the log entries
  written when it booked: hand-writing `seizure_txid` /
  `seized_sats` / `seizure_chain_verified` and zeroing the
  unsettled sats (no log entry, no chain evidence) cleared
  both flags and presented collateral still sitting in the
  2-of-2 vault, refund maturing against it, as recovered,
  and deleting a booked record let a second, different
  disposition book over the logged one (both reproduced).
  `_seizure_record_mismatches` now requires exactly one log
  entry per record (broadcast and/or booked) naming it
  identically (txid, every output destination and amount,
  miner fee, confirmations on the booked entry), every field
  the booking paths gated on still satisfied -- agreement
  with the booked lock, the chain-checked lock evidence and
  any broadcast record, never the pre-signed refund -- and
  the unsettled sats zero exactly when a seizure is booked,
  the whole lock otherwise; absent records + absent entries
  stays the ordinary unsettled liquidation. `status()` flags
  `seizure_record_mismatch_vaults`; mint/burn/liquidate/fund
  (sane-books gate) and the seizure broadcast/booking paths
  refuse while any exist. Honest limit: rewriting record and
  log consistently still passes -- the log is evidence, not
  a signature. 2 new Python tests (363 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- Lock-unspent-record gate DONE 2026-12-13 (this run):
  premise check on the WP5 bottleneck (width frozen, no new
  asset). Mint/burn/liquidate re-check the lock UTXO on
  chain and record the evidence, the log entry carrying a
  re-checked-unspent suffix exactly when evidence was
  supplied -- but `status()` judged the stored records by
  presence alone, so hand-writing
  `mint_lock_unspent_evidence` (spent, naming another UTXO)
  cleared the unchecked flag and presented a mint whose
  backing was never re-checked as WP5 evidence, no mismatch
  flag firing, further transitions booking on top, and
  deleting a booked record silently downgraded a checked
  transition (both reproduced).
  `_lock_unspent_record_mismatches` now requires each of
  the three records present exactly when its transition's
  single log entry carries the suffix, the vault in a state
  that transition can have reached, and every field the
  booking gate checked still satisfied (kind, unspent,
  confirmed, this vault's lock UTXO against the
  chain-checked lock evidence, the pinned block); absent
  record + absent suffix stays the ordinary unchecked
  library/demo path. `status()` flags
  `lock_unspent_record_mismatch_vaults`; mint/burn/
  liquidate/fund (sane-books gate) refuse while any exist.
  Honest limit: rewriting record and log consistently
  still passes -- the log is evidence, not a signature.
  2 new Python tests (365 total), `simulate.py` exit 0.
  WP5 still blocked only on faucet coins.
- Broadcast-record gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): the lock/release/refund broadcast
  records were trusted as stored -- deleting
  `release_broadcast` after booking let a second, different
  signed release pass the pre-POST gate (the
  existing-broadcast refusal read the deleted field) and
  reach the network, deleting `lock_broadcast` erased the
  funding evidence its log entry still claimed, and
  hand-writing any of the three with no log entry
  reserved/blocked a UTXO on fabricated evidence, with no
  status flag firing (all reproduced).
  `_broadcast_record_mismatches` now requires exactly one
  log entry naming each record identically (txid, amounts,
  addresses, fee decomposition), a state that broadcast can
  have reached, and every field the booking path gated on
  still satisfied, including agreement with the booked
  lock, the recorded refund and any settled txid;
  `status()` flags `broadcast_record_mismatch_vaults`;
  mint/burn/liquidate/fund (sane-books gate) and the lock,
  release and refund paths refuse while any exist, so the
  refusal lands before any POST. The plain offline
  `release` also refuses a txid that is not the broadcast
  release. Honest limit: rewriting record and log
  consistently still passes -- the log is evidence, not a
  signature. 3 new Python tests (368 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- Binding-record gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): the propose-time bindings were
  trusted as stored -- the creation log entry named only
  asset, value and required lock, so editing `hp_pubkey`
  plus the derived aggregate/output/address to an
  attacker's key before funding booked a confirmed lock to
  a 2-of-2 vault the operator does not co-sign as this
  vault's backing, and editing `mldsa_pubkey_sha256`
  replaced the post-quantum half mint/burn verify against,
  with no status flag firing (both reproduced; every later
  audit compares records against the edited fields). The
  creation entry now names the HP key, vault address,
  ML-DSA-65 pin and payout addresses, and
  `_binding_record_mismatches` requires exactly one
  creation entry naming the stored bindings identically,
  the vault binding re-derived from the party keys, the
  payout list re-derived from the owner key, and HP/pin
  fields `propose` would have written (legacy entries
  naming no bindings flag); `status()` flags
  `binding_record_mismatch_vaults`; mint/burn/liquidate/
  fund (sane-books gate) and the chain paths refuse while
  any exist. Honest limit: rewriting record and log
  consistently still passes -- the log is evidence, not a
  signature. 2 new Python tests (370 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- Lock-provenance gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): `lock_chain_verified` was read back
  as stored -- flipping it True on a caller-supplied lock
  (log entry still naming it UNVERIFIED, no evidence
  recorded) dropped the vault from
  `unverified_lock_vaults` with no status flag firing, and
  flipping it False on a chain-checked lock minted with
  no recorded refund, defeating the unilateral-exit gate
  that keys on the flag (both reproduced).
  `_lock_record_mismatches` now holds provenance
  consistent both ways: chain-verified only with a
  non-UNVERIFIED log entry and recorded evidence naming
  the booked txid and amount, unverified only with the
  UNVERIFIED entry and no evidence, pre-flag legacy
  records judged by entry and evidence; `status()` flags
  `lock_record_mismatch_vaults` and mint/burn/liquidate/
  fund (sane-books gate) refuse while any exist. Honest
  limit: rewriting record and log consistently still
  passes -- the log is evidence, not a signature. 1 new
  Python test (371 total), `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
- Refund-settlement-record gate DONE 2026-12-13 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). The pre-signed
  refund record and its broadcast were held to their log
  entries, but the booked settlement was not: editing
  `refunded_sats` 10x up and deleting
  `refund_settlement_evidence` on a REFUNDED vault passed
  every audit and booked further transitions on top, and
  flipping `refund_chain_verified` off hid that the
  unilateral exit was ever chain-checked (both
  reproduced). `_refund_settlement_record_mismatches` now
  requires the settlement absent exactly on non-REFUNDED
  vaults, and on REFUNDED vaults exactly one LOCKED ->
  REFUNDED log entry naming txid, paid amount, payout,
  full lock, miner fee and confirmations identically,
  with evidence still satisfying every field
  `refund_verified` gated on (the recorded refund's txid
  and locktime, this lock UTXO, paid + miner fee = full
  lock, redeem fee zero, bound payout, confirmed);
  `status()` flags
  `refund_settlement_record_mismatch_vaults`,
  mint/burn/liquidate/fund (sane-books gate) and the
  refund broadcast/settlement paths refuse while any
  exist. Honest limit: rewriting record and log
  consistently still passes -- the log is evidence, not
  a signature. 2 new Python tests (373 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- Liquidation-attestation gate DONE 2026-12-13 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). The liquidation
  audit re-derived the arithmetic but not the attestation
  legs it priced from: editing a leg to a single-vendor
  source, 50% dispersion or a day-old BTC print lit the
  wrong-source / wide-dispersion / stale status flags yet
  still booked further transitions on top, and the log
  detail naming the booked figures was never read back
  (reproduced). `_liquidation_record_mismatches` now also
  requires both legs to claim the Phase 1 provenance with
  dispersion inside the cap, fresh and unexpired at the
  logged liquidation time, not predating the mint legs
  they revalue, the recorded oracle key to be the pinned
  key (well-formed otherwise), and exactly one liquidation
  entry naming CR/debt/collateral/draw/haircut identically;
  the mint audit likewise re-derives `mint_oracle_pubkey`
  against the pin. Honest limit: rewriting record and log
  consistently still passes -- the log is evidence, not a
  signature; the stored legs carry no signature to
  re-verify. 2 new Python tests (375 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- Log-chronology gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The timeline audits were
  flags only -- editing the lock log entry a second before
  the proposal lit `out_of_order_log_vaults`, and a
  fractional stamp (silently skipped by the monotonic-time
  floor, lowering the earliest legal now) lit
  `non_integer_log_timestamps`, yet further transitions
  still booked on a timeline whose freshness and
  refund-lead gates may have been evaluated against a
  backdated now (both reproduced).
  `_log_chronology_mismatches` now requires every entry's
  stamp to be a non-negative integer and each vault's
  entries to never run backwards in log order (ledger-level
  entries held on stamp shape only; interleaved vaults may
  go backwards against each other, so order is per vault,
  never global); `status()` flags
  `log_chronology_mismatch_vaults`; mint/burn/liquidate/
  fund (sane-books gate) refuse while any exist. Honest
  limit: rewriting the whole timeline consistently still
  passes -- the log is evidence, not a signature. 2 new
  Python tests (377 total), `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
- Reused-address gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). Fresh address per lock was
  enforced only at `propose` and flagged in `status()`
  (`reused_vault_addresses`) for pre-guard state -- but each
  record's binding re-derives cleanly on its own, so a
  second vault bound to the first vault's address (same
  party keys, its own creation entry naming them) passed
  the binding audit and still booked, both vaults' locks
  linked on chain and their funding indistinguishable by
  address and amount (reproduced).
  `_reused_address_vaults` now names every record sharing
  a bound address (released vaults included, unbound
  legacy records never count); `status()` flags
  `reused_address_mismatch_vaults`; mint/burn/liquidate/
  fund (sane-books gate) and the chain paths (binding
  gate) refuse while any exist. 1 new Python test (378
  total), `simulate.py` exit 0. WP5 still blocked only on
  faucet coins.
- Attestation-replay gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). Mint/liquidate refuse a print
  older than one already accepted, but a pre-guard/hand-edited
  record was only flagged in `status()`
  (`replayed_attestation_vaults`) -- editing a second vault's
  mint leg a day backwards (still fresh inside the 96h
  official-close window, price unchanged, mint-record audit
  clean) lit the flag yet still booked further transitions,
  and the same held for a liquidation leg edited back past
  another vault's newer mint print (both reproduced).
  `_replayed_attestation_vaults` now re-derives the ordering
  from the log (equal timestamps stay legal; a liquidation
  leg predating its own mint leg flags even without the mint
  entry); `status()` flags it and mint/burn/liquidate/fund
  (sane-books gate) refuse while any exist. Honest limit:
  rewriting every leg and the log consistently still passes.
  2 new Python tests (380 total), `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
- Chain-claim category gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The claim maps exempted the
  same vault and omitted the pre-signed refund record (and
  the plain refund/seizure txid fields), so a vault's own
  lock txid booked as its cooperative release -- RELEASED
  while the lock UTXO sat unspent, no status flag firing --
  and a refund recorded with txid == lock_txid named a spend
  of itself (both reproduced). Spend claims are now
  category-aware (release/refund/seizure; broadcast,
  evidence and booked records of one category stay one
  event): no spend txid may be any vault's lock txid, its
  own included, nor two categories of one vault; the
  pre-signed refund claims its txid at record time and
  refuses its own lock txid; `status()` flags
  `chain_claim_conflicts`; booking paths refuse before any
  POST and mint/burn/liquidate/fund refuse while any exist.
  2 new Python tests (382 total), `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
- Dust-lock booking gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). `propose` refuses a required
  lock below the 330-sat dust floor and `status()` flags
  `dust_lock_vaults`, but a consistent pre-guard record --
  1-cent mint, 38-sat required lock, id/bindings/creation
  entry all re-deriving -- still locked its 38 sats and
  minted supply against an output no standard relay policy
  carries (reproduced): the identity audit re-derived the
  dust amount faithfully without asking whether `propose`
  would have written it, and `lock()` had the MAX_MONEY
  ceiling but no dust floor. The identity audit now holds
  the required lock between the dust floor and MAX_MONEY,
  the lock-record audit refuses a booked lock below the
  floor, and `lock()` refuses to book one; mint/burn/
  liquidate/fund refuse while any exist (sane-books gate),
  and a lock at exactly 330 sats still books. 2 new Python
  tests (384 total), `simulate.py` exit 0. WP5 still
  blocked only on faucet coins.
- Exact-shape record gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). Every re-derivation audit
  checks the fields it knows, so a field no writer writes --
  a hand-added "beneficiary" or "private_key" on a minted
  vault, a "memo" on a log entry, an "operator_note" beside
  the books -- passed every audit and `status()` with no
  flag and still booked insurance seeding (reproduced):
  unaudited content, secrets included, could ride inside
  the state file that serves as WP5 evidence. Records now
  count only in their exact writer shape (vault record =
  propose fields + lifecycle fields, legacy records may
  lack later fields but never carry extra ones; log entry
  = the five appended fields; state = books, pin, replay
  marks, vaults, log); `status()` flags
  `unaudited_field_mismatches` and mint/burn/liquidate/fund
  refuse while any exist (sane-books gate). 2 new Python
  tests (386 total), `simulate.py` exit 0. WP5 still
  blocked only on faucet coins.
- Strict state-load gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The audits judge the parsed
  state, but the parser itself was permissive: a state file
  with a duplicate `"vaults"` key loaded with the last value
  silently winning (a minted vault hidden from this reader,
  visible to first-wins/duplicate-rejecting readers), a file
  containing `[]`/`null`/`0` loaded as a fresh empty ledger
  whose next save overwrote it, and `NaN`/`Infinity` tokens
  parsed into floats no strict JSON reader accepts (all
  reproduced). `Ledger.load` now parses strictly (duplicate
  keys at any depth and non-JSON constants refuse, malformed
  JSON refuses as `LedgerError`), requires a JSON object
  carrying the core books (legacy-optional fields still
  backfill), and only a missing file is a fresh ledger;
  `save` refuses to write non-JSON floats, leaving the
  previous file untouched, and operator JSON arguments
  (attestations, tx dumps) parse through the same strict
  reader. 6 new Python tests (392 total), `simulate.py`
  exit 0. WP5 still blocked only on faucet coins.
- Stale-writer gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The CLI file lock
  serialises CLI commands, but the write path around it
  was open three ways (all reproduced): a direct-API
  writer or hand edit between load and save was silently
  erased by the stale save (fund 500 saved, stale fund
  700 saved over it, books read 700 -- a mint, broadcast
  or refund booking in between would vanish the same
  way); `seq` was carried in the state since the first
  slice, never written and never audited, so any value
  rode forward; the predictable `<path>.tmp.<pid>` tmp
  name was opened with plain "w", following a pre-planted
  symlink and truncating its target; and `--led <path>`
  locked the default ledger's lock file while booking
  against `<path>`, because argparse accepts unambiguous
  long-option prefixes and the lock peek did not. A save
  now replaces only the exact bytes its ledger loaded
  (sha256 recorded at load; changed, deleted or
  created-meanwhile files refuse, file untouched), `seq`
  is the generation every save bumps by one (a corrupt
  seq refuses), the tmp file is created `O_EXCL` with an
  unguessable suffix at 0o600, and the lock peek mirrors
  argparse prefixes before the subcommand. Honest limit:
  check-then-replace is not atomic against a writer
  racing in the same instant; the CLI lock is that
  defence. 3 new Python tests (395 total), `simulate.py`
  exit 0. WP5 still blocked only on faucet coins.
- Nested exact-shape gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The exact-shape record gate
  stopped at the vault record's top level, so an extra field
  one level down -- a "private_key" inside the stored mint
  attestation, a "beneficiary" inside the liquidation record,
  a replay mark for an asset Phase 1 does not price -- passed
  every audit and `status()` clean and still booked insurance
  seeding (reproduced). The attestation case is the sharp
  one: the canonical JSON the oracle signs names only eight
  fields, so the extra field was unsigned content stored as
  attested evidence, and `verify_attestation` accepted it at
  booking time too. Nested records this module defines now
  count only in their exact writer shape (attestations,
  authorisation records, lock-unspent evidence, the
  liquidation record and its attestations, replay marks only
  for priced assets); `verify_attestation` and the
  lock-unspent gate refuse extra fields before anything
  books, `status()` flags `unaudited_field_mismatches`, and
  mint/burn/liquidate/fund refuse while any exist. Honest
  limit: chain evidence and broadcast records keep their
  signet.py-defined nested shapes; that slice is still open.
  3 new Python tests (398 total), `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
- Chain-evidence exact-shape gate DONE 2026-12-13 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset), closing the
  previous round's stated honest limit. The nested gate
  covered only the records ledger.py defines, so the
  signet.py-defined chain evidence and broadcast records
  still accepted fields no writer writes -- a "private_key"
  inside the stored lock evidence, a "memo" inside its
  Merkle proof, a "seed" inside its raw-tx binding and a
  "beneficiary" inside the recorded refund all booked
  clean, passed `status()` with no flag and still booked
  insurance seeding (reproduced). Every evidence/broadcast
  record now counts only in its exact signet.py writer
  shape (lock/release/refund-settlement/seizure evidence,
  the recorded refund and all four broadcast records,
  Merkle-proof/raw-tx sub-records and seizure output
  entries included); all nine booking paths refuse extra
  fields before storing anything, `status()` flags
  `unaudited_field_mismatches`, and mint/burn/liquidate/
  fund refuse while any exist. Test fixtures that conflated
  the broadcast and chain-evidence shapes (required_sats/
  rbf_signaling on lock evidence, signature_verified on
  release/refund-settlement evidence) were corrected to
  the writer shapes. 2 new Python tests (400 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- Strict network-JSON gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The strict-JSON gate covered
  the state file and operator-supplied evidence, but every
  payload fetched over the network still parsed last-wins:
  an outspend answer ``{"spent": true, "spent": false}`` read
  as an unspent lock and a status ``{"confirmed": false,
  "confirmed": true, ...}`` as confirmed, so the mint-time
  recheck would issue supply against a spent or reorg-erased
  lock on one endpoint's ambiguous bytes; a Nasdaq row with
  two closes attested the second print (all reproduced).
  Every fetched JSON answer now parses strictly -- Signet tx,
  Merkle proof, outspend and status in ``signet.py``; Nasdaq,
  Yahoo, Kraken and Coinbase in ``oracle_fetch.py`` --
  duplicate keys at any depth and ``NaN``/``Infinity``
  constants refuse, and a non-object venue payload refuses
  instead of crashing. 2 new Python tests (402 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- Exact API-base gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The Signet API base check
  accepted any string ending in ``/signet/api``, so
  ``https://mempool.space/api?next=/signet/api`` and the
  fragment spelling passed while the request path was the
  mainnet ``/api``, ``http://`` downgraded evidence to a MITM
  channel, userinfo hid the real host, another host and even
  ``file:///signet/api`` passed -- every answer still recorded
  as ``source: mempool.space-signet`` (all reproduced), and
  urllib's default opener would follow a redirect off the
  Signet endpoint entirely. The base must now be the exact
  canonical HTTPS Signet base (one trailing slash tolerated),
  refused pre-network on every fetch/broadcast path; the
  default opener refuses redirects and a response whose final
  URL is not the requested Signet URL is refused. 2 new
  Python tests (404 total), `simulate.py` exit 0. WP5 still
  blocked only on faucet coins.
- Venue-redirect gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The exact API-base gate closed
  redirects on the Signet evidence path, but the oracle legs
  still fetched through urllib's redirect-following default:
  a 30x from (or injected in front of) Nasdaq/Kraken to another
  host serving a plausible print attested as ``nasdaq-yahoo`` /
  ``kraken-coinbase`` (reproduced) -- the 1% spread cap bounds
  how far a redirected leg can move the price, but the source
  slug is a provenance claim and it was false. Venue fetches
  now use a no-redirect opener and refuse any answer whose
  final URL is not the pinned venue URL; verified live the
  same run that none of the four venue URLs redirects and the
  Kraken leg still fetches through the new opener. 2 new
  Python tests (406 total), `simulate.py` exit 0. WP5 still
  blocked only on faucet coins.
- Venue print-identity gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The redirect gate pinned
  *where* a venue answer comes from, but not *what* it
  prices: the equity legs pin their symbol in-payload while
  the Kraken leg accepted any single series, so an XETHZUSD
  answer attested as BTCUSD at the ETH price (only the 1%
  Coinbase spread cap stood in the way), and every parser
  let row order pick between duplicate prints -- a duplicated
  latest Nasdaq session attested 72436 or 100 cents by order,
  duplicated Yahoo/Kraken/Coinbase prints kept first/last
  (all reproduced). The Kraken series must now arrive under
  ``XXBTZUSD``, and a session/minute printed twice refuses
  in all four parsers. Verified live the same run: Kraken
  answers under ``XXBTZUSD`` (721 unique minutes) and the
  Coinbase/Yahoo/Nasdaq answers carry no duplicates. 2 new
  Python tests (408 total), `simulate.py` exit 0. WP5 still
  blocked only on faucet coins.
- Venue payload-shape gate DONE 2026-12-13 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The print-identity gate pinned
  *which* instrument and *how many* prints, but every venue
  parser still skipped malformed rows -- so a Nasdaq answer
  whose newest row carried close ``"N/A"`` attested the
  previous session as the latest (Yahoo corroborating that
  older day exactly, inside the 96-hour freshness window), a
  malformed second Kraken/Coinbase/Yahoo print vanished behind
  the duplicate gate, ``"NaN"``/``"Infinity"`` string prices
  crashed the producer with an uncaught ``InvalidOperation``,
  and wrong-typed containers crashed with ``AttributeError``
  (all reproduced). No row is skipped now: every row a venue
  serves must carry its documented shape (Nasdaq string
  date/close, Yahoo integer stamps and numeric-or-null closes,
  Kraken 8-field rows with string VWAPs, Coinbase 6-field
  numeric rows, finite positive prices throughout) or the
  round refuses with ``OracleError`` and nothing is attested.
  3 new Python tests (411 total), `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
- Response-bounds gate DONE 2026-12-14 (Mirror loop, auto-upload
  regime): premise check on the WP5 bottleneck (width frozen,
  no new asset). Every venue/API content gate ran *after*
  ``response.read()`` buffered the whole stream, so a
  compromised or broken endpoint could exhaust memory with an
  unbounded body before any parser saw it, the per-recv socket
  timeout let a slow drip hold the oracle producer (and the
  mint/burn/liquidate lock-unspent recheck) open indefinitely,
  and the broadcast echo -- one 64-hex txid -- was read
  unbounded and quoted whole in the refusal (all reproduced
  with a 5 MiB fixture body returned intact by both fetchers).
  Bodies are now read in chunks under a size cap and a total
  deadline: venue answers 1 MiB / 60 s (live answers measured
  14 Dec 2026 all under 60 KB), Signet evidence 8 MiB / 40 s
  (any standard-size transaction JSON/raw hex with headroom),
  broadcast echo 4 KiB; oversized or slow-dripped answers
  refuse with nothing attested or recorded, and invalid UTF-8
  from a venue refuses instead of being replacement-decoded
  into a parseable print. 8 new Python tests (419 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet coins.
- Parser-totality gate DONE 2026-12-14 (Mirror loop, auto-upload
  regime): premise check on the WP5 bottleneck (width frozen, no
  new asset). The response-bounds gate capped body size and time,
  but a body inside the cap could still crash every parser
  instead of refusing: arrays nested ~100k deep raised the JSON
  scanner's ``RecursionError`` out of the venue parsers, the
  Signet evidence fetch (the mint/burn/liquidate lock-unspent
  recheck), ``Ledger.load`` and even ``Ledger.save`` on a
  hand-built state, and a finite-but-astronomical venue price
  (``"1e999999"`` is a finite ``Decimal``) crashed the cents
  quantize with ``decimal.Overflow`` (all reproduced). A crash is
  not fail-closed -- it is a traceback with nothing attested,
  recorded or booked either way, and on the recheck path it
  bypasses the refusal the operator is trained to read. All
  three strict JSON loaders now refuse over-deep nesting as
  their domain error, ``save`` refuses an over-deep state with
  seq restored and the previous file untouched, and venue prices
  are bounded at US$ 1 trillion (absurd headroom over SPY ~US$ 724
  / BTC ~US$ 47k; the spread cap still judges plausibility).
  5 new Python tests (424 total), `simulate.py` exit 0. WP5 still
  blocked only on faucet coins.
- Verifier-output gate DONE 2026-12-14 (Mirror loop, auto-upload
  regime): premise check on the WP5 bottleneck (width frozen, no
  new asset). The ML-DSA-65 half of every mint/burn trusted the
  `mirror-mldsa` exit code alone: a stale or wrong binary at the
  build-output path that printed anything and exited 0 authorised
  the operation, captured output was buffered unbounded before
  any check ran, non-UTF-8 output crashed with
  `UnicodeDecodeError` instead of refusing, stderr was quoted
  whole into the refusal, `pubkey`/`sign` returned whatever text
  the binary printed (multi-line garbage included), spaced hex
  Python validated was passed raw to a Rust decoder that rejects
  it, a string message or non-text seed crashed with
  `AttributeError`/`TypeError`, and the mint-digest asset prefix
  counted characters where `pqc.rs` counts bytes (all
  reproduced with fake binaries). `verify` now accepts only the
  real binary's exact protocol -- silence on both streams, exit
  0 or 1 -- both pipes drain under size caps (stdout 16 KiB,
  stderr 4 KiB) inside one deadline, undecodable output refuses
  as `MldsaError`, `pubkey`/`sign` output must be exactly one
  hex value of the right size, inputs are canonicalised from the
  validated bytes and typed before the binary runs, and the
  asset prefix counts UTF-8 bytes. 4 new Python tests (428
  total), `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- CLI stdin/argv exact-shape gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The verifier-output gate bounded
  what the Python side accepts from `mirror-mldsa`, but both
  Rust signing binaries still read stdin unbounded and inexact:
  `read_to_string` buffered whatever was piped in (a 1 MiB
  "message" line decoded whole before refusing), read errors
  including invalid UTF-8 were discarded and surfaced as a
  misleading "needs the secret key" refusal, single-secret
  modes took `lines.first()` so piping the two-secret file
  into mint-sign silently signed with the first key,
  pubkey/address and every `mirror-mldsa` mode ignored extra
  argv, and a non-Unicode argument panicked via `env::args`
  instead of refusing (all reproduced). Stdin is now read
  under a hard cap (vault 4 KiB, mldsa 16 KiB -- the largest
  legitimate verify input is 10,589 bytes) with read/UTF-8
  errors refused by name, single-secret modes require exactly
  one line, extra argv refuses everywhere, and arguments are
  decoded from `args_os` without panicking. 2 new Python
  tests (430 total), 62 Rust tests, clippy/fmt clean,
  `simulate.py` exit 0. WP5 still blocked only on faucet coins.
- CLI file-input bounds gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The stdin/argv gate bounded
  what the Rust signing binaries read, but the Python CLI
  still buffered every operator-supplied argument file whole
  (`fh.read().strip()` on the ML-DSA pubkey/signature and raw
  tx hex files, unbounded JSON for attestations/tx dumps), so
  a padded or wrong file was loaded entire before any length
  check refused it, and a missing or non-UTF-8 hex file
  escaped `main()` as a FileNotFoundError/UnicodeDecodeError
  traceback instead of the documented `refused:` exit (all
  reproduced). Argument files are now read under hard caps
  sized to the largest legitimate payload (fixed-size ML-DSA
  hex, the 100,000-byte lock tx as hex, 8 MiB JSON matching
  the Signet fetch cap), read errors refuse by name, and a
  hex file must be one token (one trailing newline, as the
  runbook writers emit, tolerated). 3 new Python tests
  (433 total), `simulate.py` exit 0. WP5 still blocked only
  on faucet coins.
- State-file bounds gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The CLI file-input gate
  bounded every operator argument file, but the ledger state
  file itself -- read on every command -- was still buffered
  whole by `load()` before any gate ran, a directory at the
  state path escaped as an `IsADirectoryError` traceback, a
  FIFO there blocked the open forever, the stale-writer
  re-read buffered the whole file again just to hash it, and
  `save()` wrote a state of any size (all reproduced,
  including a 20 MB state saving and loading without
  complaint). The state file is now opened non-blocking,
  must be a regular file, and is read under a 32 MiB cap
  (thousands of Phase 1 vault records, far past the
  two-vault demo); the stale check streams the hash under
  the same cap, and `save()` refuses a serialised state
  over the cap with the generation rolled back and the
  previous file untouched, so the books can never be
  stranded in a file the next command refuses to open.
  3 new Python tests (436 total), `simulate.py` exit 0.
  WP5 still blocked only on faucet coins.
- Operator-file regular gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The state-file gate covered
  the books, but the remaining operator opens still trusted
  the path: a FIFO at a CLI argument path blocked the plain
  `open()` forever while the command held the ledger lock,
  the lock file itself followed a pre-planted symlink --
  point it at the state file and `save()`'s atomic replace
  swaps the inode under the held flock, so a second command
  locks the new inode and both run at once, re-opening the
  lost-update race -- and the oracle key file buffered
  whole before its length check, blocked forever on a FIFO,
  escaped as an `IsADirectoryError` traceback on a 0700
  directory, and judged permissions on a `stat()` that could
  name a different inode than the `open()` read (all
  reproduced). CLI argument files and the oracle key now
  open non-blocking and must be regular files, the key is
  read under a 4 KiB cap with its mode judged on the opened
  descriptor, a creation race loads the winner's key instead
  of crashing, and the lock file is created `O_NOFOLLOW`
  0600 and must be regular or the command refuses by name.
  3 new Python tests (439 total), `simulate.py` exit 0.
  WP5 still blocked only on faucet coins.
- State-path symlink gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The lock file refused a
  symlink, but the state path itself still followed one on
  read while `save()`'s atomic replace swapped the link
  itself for a regular file -- the target's books stayed
  stale beside the new ones, two divergent individually
  valid ledgers with a booking made through one invisible
  in the other, and a dangling link loaded as a fresh
  ledger and was silently replaced the same way (all
  reproduced: fund 700 via the link, 500 via the target).
  The state file now opens `O_NOFOLLOW` and `save()`
  refuses a symlinked path before the generation bumps,
  link and target untouched; a symlinked parent directory
  is unaffected. 3 new Python tests (442 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- State hard-link gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The symlink gate closed
  the visible second name, but a hard link is the same
  divergence with nothing to see: two names share one
  inode until `save()`'s atomic replace gives the saved
  name a fresh inode and strands the other name on the
  old books -- two divergent individually valid ledgers,
  and a link created between load and save passed the
  stale-hash check because inode and bytes were unchanged
  (all reproduced: fund 700 via one name, 500 via the
  other). Load now refuses a state with `st_nlink > 1`
  judged on the opened descriptor, and `save()` refuses
  a multiply-named path before the generation bumps,
  both names untouched; a backup must copy the state,
  not hard-link it. 3 new Python tests (445 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- State save-target gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). Load refused a
  FIFO/directory at the state path, but a ledger never
  loaded from that path reached `save()`'s atomic replace
  directly -- a FIFO was silently destroyed (another
  process's pipe became the books), a directory escaped
  as an `IsADirectoryError` traceback, and a missing
  parent directory as a `FileNotFoundError` traceback
  (all reproduced). `save()` now refuses a non-regular
  existing target before the generation bumps, object
  untouched, and write-side OS errors refuse by name as
  `LedgerError` with the previous file untouched. 3 new
  Python tests (448 total), `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
- State save durability-report gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). The directory
  fsync after save()'s atomic replace escaped as a raw
  OSError traceback -- the new books were already on disk
  (reproduced with a failing directory fsync: fund 500 at
  generation 1, the command reporting a crash), so an
  operator re-running the apparently-failed command booked
  it twice. Save now records the landed hash before the
  directory fsync and reports that failure as
  saved-but-durability-unconfirmed, generation bumped to
  match the disk, telling the operator not to re-run and
  to reload instead. 3 new Python tests (451 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- Landed-broadcast report gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). Every refusal that can be
  decided locally runs before the broadcast POST, but a failure
  AFTER an accepted POST -- recording the broadcast, or saving
  the books -- reported as a plain "refused: cannot save ..."
  with no txid and nothing recorded (reproduced: lock POST
  accepted, save failed), so an operator could sign and
  broadcast a second, different spend believing the first
  never left. Each broadcast branch now records what landed
  the moment the POST returns, and any later failure reports
  the landed kind/txid, that the sats moved unrecorded, and
  the *-chain command that books it. The saved-but-durability-
  unconfirmed save is now a distinct error type
  (`LedgerSavedDurabilityError`), so that path still reports
  saved / do not re-run -- there the record is on disk.
  3 new Python tests (454 total), `simulate.py` exit 0.
  WP5 still blocked only on faucet coins (both Signet wallets
  re-checked this run: 0 sats).
- Unknown-outcome broadcast report gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). The landed-broadcast
  gate covered failures after an accepted POST, but a POST that
  itself failed -- timeout, dropped connection, garbled or
  oversized echo -- reported as a plain "refused: ... outcome
  unknown" with no chain command and no do-not-sign warning
  (reproduced), although acceptance can precede the failure and
  the sats may already have moved. A failed POST is now a
  distinct unknown-outcome error type carrying the txid
  (`SignetBroadcastUnknownError`, preserved through the CLI
  conversion), each broadcast branch records the attempt before
  the POST, and the CLI reports outcome unknown with the
  kind/txid, the *-chain command that books it, and
  only-ever-re-broadcast-this-same-transaction. 2 new Python
  tests (456 total), `simulate.py` exit 0. WP5 still blocked
  only on faucet coins.
- Write-ahead broadcast attempt gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). The landed and
  unknown-outcome gates named the txid only on stderr, so a
  process killed mid-POST -- or a lost terminal message --
  left the books silent about a spend that may already have
  moved the sats, and a different signed spend passed the
  pre-POST gate. Each broadcast branch now records
  `broadcast_attempt` (kind + txid) and saves durably BEFORE
  the POST (a failed attempt save sends nothing); while the
  attempt is unresolved a different broadcast of any kind,
  chain-booking a different txid, and mint over a pending
  refund attempt all refuse, and recording or
  chain-confirming the same txid resolves it. The attempt is
  held to its log entry like every other record
  (`broadcast_attempt_mismatch_vaults`), and `status()` flags
  `broadcast_attempt_unresolved_vaults`. 2 new Python tests
  (458 total), `simulate.py` exit 0. WP5 still blocked only
  on faucet coins.
- Settled-seizure broadcast re-run gate DONE 2026-12-14
  (Mirror loop, auto-upload regime): premise check on the
  WP5 bottleneck (width frozen, no new asset). Seizure
  settlement keeps the LIQUIDATED/DEFAULTED state, so unlike
  lock/release/refund the state could not stop a re-run of
  `seizure-broadcast` after `seizure-chain`: it passed the
  pre-POST gate, wrote a fresh `broadcast_attempt` for the
  already-booked txid -- a pending field the audit flags as
  a mismatch (reproduced) -- and POSTed a confirmed spend,
  wedging the vault. Recording an attempt for a settled
  txid is now a no-op (a different settled txid refuses),
  broadcasting a booked seizure refuses before the POST,
  and books already holding a resolved pending attempt
  recover by re-booking the same txid, which clears the
  field. 2 new Python tests (460 total), `simulate.py`
  exit 0. WP5 still blocked only on faucet coins.
- Immature-refund broadcast attempt gate DONE 2026-12-14
  (Mirror loop, auto-upload regime): premise check on the
  WP5 bottleneck (width frozen, no new asset). Refund
  maturity is decidable locally, but the only gate sat
  inside `broadcast_refund_tx` -- after the CLI recorded
  and saved the write-ahead attempt -- so an immature
  `refund-broadcast` reported a plain "wait for maturity"
  refusal while leaving an unresolved attempt on disk
  (reproduced), pinning the vault and blocking mint over
  a POST that provably never happened. The CLI now checks
  maturity against the recorded locktime before recording
  any attempt (dry-run included); a mature refund still
  broadcasts and clears the attempt. 2 new Python tests
  (462 total), `simulate.py` exit 0. WP5 still blocked
  only on faucet coins.
- Dry-run records-nothing gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). The runbook
  promises a broadcast `--dry-run` "sends and records
  nothing", but the CLI still ran its unconditional final
  save after a dry-run, so every rehearsal rewrote the
  state file and bumped the `seq` generation (reproduced:
  lock and refund dry-runs each advanced `seq` by one) --
  mutating the WP5 evidence books it was only validating
  against, and a save failure could turn a passed
  validation into a refusal. A dry-run now skips the save
  entirely and leaves the books byte-identical; the real
  broadcast still records and saves. 2 new Python tests
  (464 total), `simulate.py` exit 0. WP5 still blocked
  only on faucet coins.
- Status read-only gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). `status` is a pure read,
  but the CLI's unconditional final save rewrote the state
  file and bumped the `seq` generation on every look
  (reproduced: fund -> `seq` 1, one `status` -> `seq` 2,
  bytes changed) -- mutating the WP5 evidence books it was
  only auditing. Worse, a mistyped `--ledger` path loaded
  as a fresh empty ledger, reported healthy empty books,
  and the save created that file, so the typo looked like
  a real, empty ledger. `status` now skips the save
  (books byte-identical) and refuses a missing state file
  by name, creating nothing; only a writing command
  starts the books. 2 new Python tests (466 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- Oracle pin-value read-only gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset).
  `oracle_fetch.py --pubkey-only` prints the out-of-band
  value the operator pins in the ledger, and the pin is
  one-shot -- a different key can never be pinned over it.
  But it loaded through `load_or_create_key`, so a mistyped
  `--key` path silently created a fresh key file
  (directories included) and printed that key's pubkey
  (reproduced); pinning it would brick the ledger's oracle
  pin, with the real oracle's attestations refused forever.
  `--pubkey-only` now reads the existing key only
  (`load_existing_key`) and refuses a missing file by name,
  creating nothing; only a fetch -- the act that signs --
  creates the key on first use. 1 new Python test (467
  total), `simulate.py` exit 0. WP5 still blocked only on
  faucet coins.
- Parse-before-lock gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The status/dry-run gates
  promised reads and rehearsals leave the books untouched
  and a mistyped `--ledger` path creates nothing, but
  `main()` took the ledger lock -- creating
  `<ledger>.lock` -- before argparse ran, so a bogus
  command, a bad integer and the mistyped-path status all
  left a lock file beside books that do not exist
  (reproduced: the typo directory held `typo.json.lock`).
  Parsing is side-effect free and now runs first (argparse
  owns `--help` and every `--led` prefix spelling, so the
  hand-rolled lock peek and its divergence risk are
  deleted), and a status/dry-run against a missing state
  file refuses before the lock is created, creating
  nothing at all; a present-but-wrong object (dangling
  symlink, FIFO) still reaches the load gates that refuse
  it by name. 2 new Python tests (469 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- Oracle clock gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). `oracle_fetch.py --now`
  was never judged before use: a huge value escaped as a
  `ValueError` traceback from `datetime.fromtimestamp`
  (equity leg), a negative value fetched live venue data
  before refusing (BTC leg) -- and `main` created the
  oracle key file, directories included, before either
  refusal, so a mistyped invocation minted a fresh key at
  whatever `--key` path it carried (reproduced), the same
  pin-bricking hazard the `--pubkey-only` gate closed
  from the read side. `now` is now judged first
  (`_require_now_unix`: integer, 0..MAX_NOW_UNIX, the last
  instant whose lookback/window/expiry derivations stay
  representable), before the key file in `main` and before
  any network call in `fetch_signed_attestation`; a
  refused fetch creates nothing and touches no venue.
  2 new Python tests (471 total), `simulate.py` exit 0.
  WP5 still blocked only on faucet coins.
- Ledger clock gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). The oracle's `--now` gate
  left its sibling open: `ledger.py --now` was judged only
  inside each dispatch branch (`>= 0`, no ceiling), so a
  refused negative clock still created `<ledger>.lock`
  before refusing, a chain command fetched live evidence
  before refusing it, and a huge clock was booked verbatim
  into the transition log (reproduced:
  `--now 999999999999999999 fund` booked an unrepresentable
  `at_unix`, poisoning the WP5 evidence timeline). The
  clock is now judged first (`_require_now_unix`,
  0..MAX_NOW_UNIX mirroring the oracle's bound), before
  the lock file in `main` and before the books load / any
  network call in dispatch; a refused clock creates and
  books nothing. 3 new Python tests (474 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- Chain-evidence argument gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). The `--now` gate
  left its siblings open: `--tx-json`/`--tip-height` pairing
  and the `--max-onchain-fee-sats` range were judged only
  deep in dispatch -- after `<ledger>.lock`, the books load
  and, with a real vault, a live chain fetch -- and
  `--tip-height` without `--tx-json` was silently ignored
  while the command fetched the live tip the operator
  believed they had pinned offline (all reproduced). Worse,
  `_confirmed` had no height ceiling, so an offline
  `--tip-height 1000000000000000000` derived ~10^18
  confirmations and booked them verbatim into the WP5
  evidence. Pairing and ranges are now judged first
  (`_require_chain_cli_args`, before the lock and any
  network call), tip/block heights are capped at
  MAX_TIP_HEIGHT (10,000,000, ~year 2200 at target spacing),
  and the fee cap is judged before every fetch with a
  ceiling of all the sats there will ever be (a larger cap
  caps nothing -- a typo disarming the gate). 7 new Python
  tests (481 total), `simulate.py` exit 0. WP5 still
  blocked only on faucet coins.
- Insurance-fund amount gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). `fund_insurance` was the
  one cent amount with no ceiling: a 38-digit seeding
  booked a balance no liquidation gap could ever draw
  against, and a refused amount still created
  `<ledger>.lock` (both reproduced). Worse, both status
  audits re-parsed the seeding detail ("+<cents> cents")
  with `int()` behind `isdigit()`, so a hand-edited detail
  with 5,000 digits -- or a Unicode digit `isdigit()`
  accepts but `int()` refuses -- crashed `status()` with
  a ValueError instead of flagging the books (reproduced).
  Seedings now live in the u64 cent domain every other
  term uses (`MAX_INSURANCE_FUND_CENTS`, cumulative
  balance included), the CLI judges the amount before the
  lock like `--now`, and one shared parser
  (`_insurance_seeding_cents`: ASCII digits, at most 20,
  in range) makes both audits flag malformed details
  without raising. 4 new Python tests (485 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- Positional-argument gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). `--now`, the chain-evidence
  arguments and `fund` were judged before the lock, but the
  positional numerics were not: a refused `propose`/`lock`/
  `refund-record` still created `<ledger>.lock` (propose read
  the ML-DSA key file first), and `lock()` booked a caller-
  supplied 10^18 confirmations verbatim into the log detail
  (both reproduced) -- the offline twin of the tip-height
  hole closed earlier today. Positional amounts now live in
  their record domains and are judged first
  (`_require_positional_cli_args`): propose cents in u64,
  locked sats within MAX_MONEY, confirmations capped at
  `MAX_CONFIRMATIONS` (tallest derivable chain + 1, also
  enforced in `lock()` for direct-API callers), refund vout
  within u32 minus the coinbase sentinel and locktime within
  u32 nLockTime. 3 new Python tests (488 total),
  `simulate.py` exit 0. WP5 still blocked only on faucet
  coins.
- Local-inputs-before-chain gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). The numeric
  gates judged amounts before the lock, but mint/burn/
  liquidate still fetched live lock-unspent evidence
  before reading their local attestation JSONs and ML-DSA
  hex files, and hex shapes (party/oracle keys, nonce,
  Schnorr signature) were judged only deep in dispatch --
  so a mistyped local path or a garbage signature still
  touched the network, and the chain's answer masked the
  local typo (all reproduced with a stubbed fetch). Hex
  shapes are now judged first (`_require_hex_cli_args`,
  before the lock; a refused key/nonce/signature creates
  nothing), and dispatch reads every local input before
  the chain fetch, which valid inputs still reach. 2 new
  Python tests (490 total), `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
- Id/address argument gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). The numeric
  and hex gates judged amounts and keys before the lock,
  but vault_id/txid/lock_txid and vault/user addresses
  were still judged only deep in dispatch -- a garbage
  lock-chain created `<ledger>.lock` beside books that
  may not exist, loaded the books and reported only
  "unknown vault", masking that every identifier was
  malformed, and a mainnet bc1 address (the one string
  this prototype must never act on) was judged only by
  the bound-address check (all reproduced). Shapes are
  now judged first (`_require_id_cli_args`, after the
  numeric/hex gates): ids are 64 hex, addresses must
  decode as checksum-valid Signet tb1; a refused
  identifier creates nothing, and well-formed shapes
  still reach dispatch. 2 new Python tests (492 total),
  `simulate.py` exit 0. WP5 still blocked only on
  faucet coins.
- File-argument gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). The id/address
  gate judged every scalar positional before the lock,
  but the hex/JSON argument files (ML-DSA key/signature,
  raw tx, attestations, --tx-json) were still read only
  deep in dispatch -- a mistyped path created
  `<ledger>.lock` beside books that may not exist, loaded
  the books before refusing, and a --dry-run rehearsal
  against existing books left a lock file behind (all
  reproduced). Contents are now read before the lock
  exactly when a refusal would create that file from
  nothing -- no books yet, or a read-only rehearsal
  (`_read_cli_file_args`, same caps/labels/read order,
  stashed for dispatch; after the read-only missing-books
  refusal so status/--dry-run still name the books
  first) -- while existing books + a writing command
  keep dispatch's pinned books-first precedence (an
  unverified lock names itself before any local typo).
  A refused or garbage file creates nothing in the
  gated cases; valid files still reach dispatch. 4 new Python tests
  (496 total), `simulate.py` exit 0. WP5 still blocked
  only on faucet coins.
- Acknowledgement-argument gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). Every scalar
  and file argument was judged before the lock, but the
  `--unverified-offline` acknowledgement was not: a plain
  lock/release without the flag was refused only deep in
  dispatch, still creating `<ledger>.lock` beside books
  that may not exist and loading the books first (both
  reproduced) -- the one invocation that must never book
  caller-supplied numbers left a lock file behind as if
  it had started work. The acknowledgement is now judged
  before the lock (`_require_acknowledgement_cli_args`,
  after the amount/hex/id gates so malformed arguments
  still name themselves first; dispatch re-judges). A
  missing flag creates nothing; the acknowledged path
  still reaches dispatch. 2 new Python tests (498
  total), `simulate.py` exit 0. WP5 still blocked only
  on faucet coins.
- Oracle mode gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). The ledger
  gates judged every argument before the lock, but the
  oracle CLI still silently ignored fetch arguments
  beside `--pubkey-only`: an asset and/or `--now` next to
  the pin-value read did nothing (reproduced:
  `mSPY --pubkey-only --now -5` printed the pubkey,
  exit 0, the refused clock never judged), so an
  operator who believed they had fetched an attestation
  held only the pin value. The mode is now exclusive:
  `--pubkey-only` with an asset or `--now` refuses by
  name before the key file is read or created; the plain
  pin read and the plain fetch are unchanged. 2 new
  Python tests (500 total), `simulate.py` exit 0. WP5
  still blocked only on faucet coins.
- No-argument entry-point gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). Every ledger,
  oracle, ML-DSA and Rust CLI argument was judged, but the
  two no-argument entry points silently ignored theirs:
  `simulate.py --help` and `wp6_shock_demo.py --help` ran
  the full simulation/demo and exited 0 (both reproduced),
  so a script passing a flag it believed selected a
  scenario, a rehearsal or a ledger path held the default
  run instead. Both now refuse any argument by name
  (exit 2, nothing run) and print usage for `-h`/`--help`;
  the plain runs are unchanged. 4 new Python tests
  (504 total), `simulate.py` exit 0. WP5 still blocked
  only on faucet coins.
- Ledger path-shape gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). Every CLI
  argument was judged before the lock, but the
  `--ledger` path itself was not: a directory, FIFO,
  symlink or hard-linked state file was refused only by
  load(), after `main()` had already created
  `<ledger>.lock` beside it (all reproduced, `status`
  and `fund` alike) -- a read-only status against a
  mistyped directory left a lock file behind as if it
  had started work. The shape is now judged by one
  `lstat` before the lock (`_require_ledger_path_shape`,
  after the argument files so a rehearsal's refused
  file still names itself first), with load()'s own
  messages; load() re-judges under the lock. A refused
  path creates nothing; regular and missing paths are
  unchanged. Both Mirror Signet wallets re-checked
  0 sats (blockstream.info, tip 335,169;
  mempool.space timed out). 2 new Python tests
  (506 total), `simulate.py` exit 0. WP5 still blocked
  only on faucet coins.
- Rust stdin-order gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). Every Python
  CLI argument was judged before its side effect, but
  both Rust binaries read stdin -- the secret channel --
  before judging argv: `mirror-vault --help`, a mistyped
  mode, a short `lock-sign` and `mirror-mldsa bogus` all
  blocked on stdin (all reproduced) and consumed a piped
  secret/seed before refusing. Mode and arity are now
  judged before the read in both binaries
  (`require_argv_shape` in mirror-vault, same usage
  strings; per-branch checks stay as second judge), so a
  refused invocation never touches stdin. 2 new Python
  tests (508 total), `simulate.py` exit 0. WP5 still
  blocked only on faucet coins.
- ML-DSA binary-pin gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). Every CLI
  argument was judged before its side effect, but the
  one environment pin was not: a set
  `SATOSHI_MIRROR_MLDSA_BIN` that was empty, missing, a
  directory or not executable silently fell through to
  the cargo debug build (all reproduced), so an operator
  who pinned a specific verifier binary got ML-DSA-65
  authorisations checked by a different binary than the
  one named; an empty explicit path fell through the
  same way. A named binary is now a pin, not a hint:
  both refuse by name, only an unset variable with no
  explicit path reaches the build outputs. Both Mirror
  Signet wallets re-checked 0 sats (blockstream.info,
  tip 335,170). 3 new Python tests (511 total),
  `simulate.py` exit 0. WP5 still blocked only on
  faucet coins.
- Repeated-option gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). Every CLI
  argument was judged before its side effect, but a
  repeated value option was not: argparse keeps the last
  occurrence silently, so `--ledger intended --ledger
  typo fund 500` booked into the typo books and
  `oracle_fetch.py --pubkey-only --key intended --key
  typo` read the typo key (both reproduced) -- the
  pin-bricking hazard reached by repeating the flag
  instead of mistyping its value, and a composed command
  line could likewise override `--now` or raise the
  `--max-onchain-fee-sats` cap. Every value option in
  both CLIs now refuses a second occurrence at parse
  time, in every spelling argparse accepts (prefix
  abbreviations, `--opt=value`), before any lock, key
  file or network call; boolean flags stay repeatable.
  2 new Python tests (513 total), `simulate.py` exit 0.
  WP5 still blocked only on faucet coins.
- Default-ledger anchor DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). Every named
  path was judged before its side effect, but the unnamed
  default was cwd-relative: ``prototype/ledger-state.json``
  opened different books from different directories
  (reproduced: ``fund 500`` from one directory holding a
  ``prototype/`` folder was invisible to ``status`` from
  another, and a writing command there would have started
  a second, divergent ledger -- a second oracle pin, a
  second supply -- while believing it continued the
  first; the runbook's own ``cd prototype`` build step
  makes a drifted cwd ordinary). The default is now
  anchored beside ``ledger.py``
  (``DEFAULT_LEDGER_PATH``), like the oracle key path and
  the ML-DSA binary search already were; an explicit
  ``--ledger`` path stays exactly as named. 1 new Python
  test (514 total), `simulate.py` exit 0. WP5 still
  blocked only on faucet coins.
- Canonical-integer gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). Every CLI
  argument was judged before its side effect, but the
  spelling of every integer was not: argparse ``type=int``
  is Python's ``int()``, so ``fund 1_000`` and ``fund`` with
  Arabic-Indic digits both booked silently (reproduced),
  as did ``+500``, ``0500``, ``-0`` and padded values --
  the command line, the transcript and the booked detail
  disagreeing in spelling, a composed command line carrying
  a value a reviewer reads as a different (or no) number.
  Both Python CLIs now share one canonical spelling
  (``_canonical_int``: ASCII digits, optional leading
  ``-`` so domain gates still refuse negatives and
  over-domain magnitudes by name, no leading zeros),
  refused at parse time
  before any lock, key file or network call. 3 new Python
  tests (517 total), ``simulate.py`` exit 0. WP5 still
  blocked only on faucet coins.
- Digest-CLI canonical-integer gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). The
  canonical-integer gate covered the ledger and oracle CLIs,
  but the third Python entry point -- the ML-DSA digest CLI
  the runbook signs from -- still called ``int()`` directly:
  ``burn-digest <id> 1_000``, ``+1000``, ``01000`` and
  Arabic-Indic digits all printed a digest silently (all
  reproduced), so the amount a reviewer reads in the
  transcript could be spelled differently from the value
  actually signed. It now shares the one canonical spelling
  (``_canonical_cli_int`` in ``mldsa.py``, duplicated because
  the ledger imports that module; canonical negatives still
  reach the domain gate and refuse by name), and a refused
  spelling prints no digest. 3 new Python tests (520 total),
  ``simulate.py`` exit 0. WP5 still blocked only on faucet
  coins.
- Vault-CLI canonical-integer gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). The canonical
  spelling covered every Python entry point, but the Rust
  signing binary still parsed with ``.parse()``, which accepts
  a leading ``+`` and leading zeros: ``mint-sign <id> mSPY
  +1000 037895`` and ``burn-sign <id> mSPY 01000 37895`` both
  signed silently (reproduced) -- in the one binary whose
  whole job is signing amounts, the transcript could spell the
  signed value differently from the value signed. Every
  integer position of every mode (vout, sats, fee rate,
  locktime, seizure fixed-output sats) now shares the one
  canonical spelling (``parse_canonical_uint``; ``0`` stays
  legal for vout), judged with mode/arity before stdin is
  read, so a refused spelling never consumes the secret
  channel; out-of-range refuses by name at the same gate.
  2 new Python tests (522 total), ``simulate.py`` exit 0.
  WP5 still blocked only on faucet coins.
- Signed-id canonical-spelling gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). Amounts now have
  one spelling in every CLI, but the vault id mint-sign/
  burn-sign sign enters the message as text
  (``satoshi-mirror/mint/v1|<vault_id>|...``) while
  ``hex::decode`` accepts uppercase: an uppercase or
  mixed-case id signed silently over a different message
  than the ledger rebuilds from its lowercase derived id
  (reproduced) -- a valid signature the books must refuse,
  indistinguishable in the transcript from the real
  authorisation. (A txid/address spelling canonicalises to
  the same bytes/script either way; the signed id does
  not.) The id now refuses unless it is 64 lowercase hex
  characters (``require_canonical_vault_id``), judged with
  mode/arity/integer spelling before stdin is read, so a
  refused spelling never consumes the secret channel; the
  branch re-judges as the second judge. 2 new Python tests
  (524 total), ``simulate.py`` exit 0. WP5 still blocked
  only on faucet coins.
- Digest-CLI asset-spelling gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). The signed vault
  id now has one spelling in the Schnorr signer, but the
  other text field entering a signed message -- the asset
  in the ML-DSA mint digest -- had no gate in the digest
  CLI the runbook signs from: ``mint-digest <id> mspy ...``
  printed a digest silently (reproduced), as did ``MSPY``
  and later-phase ``mPETR4``, so the post-quantum half
  could be signed over a message the ledger, rebuilding
  from the vault's stored ``mSPY``, must refuse -- while
  ``mirror-vault`` already refuses every non-Phase-1
  spelling for the Schnorr half. The digest CLI now speaks
  Phase 1 only (``mSPY``/``mAAPL``, same refusal wording);
  the library encoding stays general, as ``pqc.rs`` is.
  2 new Python tests (526 total), ``simulate.py`` exit 0.
  WP5 faucet gate resolved 2026-12-14 (Babylon drip;
  distribution to the Mirror wallets scheduled the same
  evening), so the Signet mint/burn round trip is next.
- Rust argv-values-before-stdin gate DONE 2026-12-14 (Mirror
  loop, auto-upload regime): premise check on the WP5
  bottleneck (width frozen, no new asset). Mode/arity,
  integer spelling and the vault id were judged before the
  secret channel, but every other ``mirror-vault`` argv
  value was judged only inside its branch, after stdin had
  been read: a mistyped asset (``mint-sign <id> mspy ...``),
  a mainnet vault/user/residual/fixed-output address, a
  garbage txid, a zero/dust lock and a past refund locktime
  all blocked on stdin and consumed a piped secret before
  refusing (all reproduced). Every argv value decidable
  without the secret is now judged first
  (``require_argv_values``, same refusal wording; branches
  re-judge as second judge), so a refused invocation never
  touches the secret channel. 2 new Python tests (528
  total), ``simulate.py`` exit 0. WP5 faucet gate resolved
  2026-12-14 (Babylon drip; distribution to the Mirror
  wallets scheduled the same evening), so the Signet
  mint/burn round trip is next.
- Signing amount-domain gate DONE 2026-12-14 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  (width frozen, no new asset). Spelling, shape and asset
  were judged before signing, but the amount domains were
  not: ``mint-sign <id> mSPY 0 0``, a required lock above
  MAX_MONEY, ``burn-sign ... 0``, a zero-fee release (a
  pre-signed refund at 0 sat/vB would never relay), a
  release of more sats than will ever exist and a spend of
  the coinbase sentinel vout all signed silently (all
  reproduced), and the ML-DSA digest CLI printed digests
  for the same out-of-domain amounts plus a sub-Class-A
  collateral target and a zero BTC price -- authorisations
  for vaults the ledger must refuse, indistinguishable in
  the transcript from the real ones. Both signing surfaces
  now judge the propose/lock domains first (positive value
  cents, locks between the dust floor and MAX_MONEY,
  positive fee rate, real vout, seizure caps; Class A
  floor on the digest CLI), before stdin in ``mirror-vault``.
  2 new Python tests (530 total), ``simulate.py`` exit 0.
  WP5 distribution to the Mirror wallets was scheduled
  2026-12-14 evening; both wallets still read 0 sats at
  tip 335206 this round, so the Signet mint/burn round
  trip remains next once the coins land.
- WP5 coins landed + acceptance prep DONE 2026-12-14
  (Mirror loop, auto-upload regime): the distribution
  confirmed in Signet block 335210 (tx
  `ae84d4d20491b1736d1bd938610ab491ffc6730b59edce96a423ae98e384fccf`):
  `mirror-user` holds 37,895 sats (vout 2) and `mirror-hp`
  37,895 sats (vout 3) -- the faucet blocker is gone.
  Sizing check against the live BTCUSD TWAP (US$ 45,601.52,
  kraken-coinbase, confidence_bps=3): the US$ 10 demo lock
  at 180% is now 39,472 sats, more than either wallet
  holds before fees, so each round trip is sized at US$ 9
  (lock 35,525 sats; lock fee 1,530 sats at 10 sat/vB;
  change 840 sats) unless the wallets are topped up or BTC
  rises -- the Phase 1 exit criteria fix the round trip,
  not the demo dollar size. Acceptance keys are prepared
  outside the repo per RUNBOOK.md section 2 (fresh user/HP
  keys and ML-DSA-65 seeds per asset; funding keys derived
  from the Core descriptor wallets at m/84h/1h/0h/0/0 and
  verified to reproduce the funded addresses; secrets
  never printed or committed). The round trip itself waits
  on the equity oracle leg: Nasdaq's latest session is
  2026-12-14 but Yahoo's close for that session is still
  null, and `oracle_fetch.py` refuses an uncorroborated
  close by design rather than attesting the older session
  -- re-run the fetch when Yahoo prints, then execute
  RUNBOOK.md section 3 for mSPY, then mAAPL.
- WP5 acceptance started + second Signet API base DONE
  2026-12-14 (Mirror loop, auto-upload regime): Yahoo printed
  the 2026-12-14 close (mSPY US$ 697.43 corroborated,
  confidence_bps=1), so the mSPY round trip began: oracle pinned,
  US$ 9 proposed at BTCUSD TWAP US$ 45,411.95 (lock 35,673 sats,
  vault `tb1p62vgy7vqyxc3xkefysuvw0qypgtqduu2v78v5nzjcv68rmv7c89sf76raw`),
  refund pre-signed (7-day locktime) and recorded, lock signed
  (txid `5400ac14252539af7c8bd05ac41d35cb99d1c49d11e360d8559fc493bd2b8f34`,
  fee 1,530 sats, change 692). Premise finding: the single
  canonical evidence/broadcast endpoint is a single point of
  failure -- mempool.space timed out repeatedly from the operator
  machine that night while blockstream.info answered the same
  Esplora endpoints in the same shape. `signet.py` now has two
  canonical bases (`SIGNET_API_BASES`), the operator picks one
  per command (`ledger.py --signet-api {mempool,blockstream}`,
  default mempool, never mixed within a command), evidence
  `source` names the channel that answered, lookalike bases and
  non-canonical source labels refuse before any network call.
  Broadcast itself is pending operator-machine approval for the
  blockstream.info endpoint; the ledger write-ahead attempt
  names the signed lock txid and re-running `lock-broadcast`
  with the same lock resolves it. Next: broadcast + lock-chain,
  mint, burn, release for mSPY, then mAAPL.
- Idempotent re-broadcast DONE 2026-12-15 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck while
  the mSPY lock broadcast waits on operator-machine approval
  (width frozen, no new asset). Re-sending the same signed
  transaction is the documented resolution after an
  unknown-outcome POST, but Bitcoin Core answers a transaction
  it already has with HTTP 400 (`txn-already-in-mempool` in the
  mempool, RPC -27 once confirmed) and `_post_broadcast`
  discarded the error body, so the resolution path itself
  surfaced as outcome-unknown forever and a definitive rejection
  (`bad-txns-inputs-missingorspent`, `min relay fee not met`)
  hid behind a bare "HTTP Error 400" (reproduced). An HTTP 400
  carrying a Core already-known answer now records the broadcast
  (the node has this exact txid; settlement still requires the
  `*-chain` confirmation, so a lying channel can record a
  broadcast but never settle a vault), an already-known text on
  a non-400 answer records nothing, and every other failure
  stays outcome-unknown with the node's bounded reason in the
  report. Applies to lock/release/refund/seizure broadcasts
  alike (one `_post_broadcast`). 2 new Python tests (533 total),
  `simulate.py` exit 0. Next unchanged: broadcast + lock-chain,
  mint, burn, release for mSPY, then mAAPL.
- Already-known behind a long error prefix DONE 2026-12-15
  (Mirror loop, auto-upload regime): premise check on the WP5
  bottleneck while the mSPY lock broadcast waits on
  operator-machine approval (re-attempted this round: the POST
  was not performed, and `lock-chain` via blockstream.info
  confirms the signed lock txid is not on chain yet; width
  frozen, no new asset). The idempotent re-broadcast searched
  only a 300-char display snippet of the HTTP 400 body, and a
  body past the 4 KiB cap was refused whole, so a long
  proxy/HTML prefix before Core's already-known answer hid it
  and the resolution path surfaced as outcome-unknown again
  (both reproduced). Error bodies are now truncated at the cap
  instead of refused, the marker search covers the whole capped
  text, and only the operator report is shortened to 300 chars;
  the total deadline still applies. 1 new Python test (534
  total), `simulate.py` exit 0. Next unchanged: broadcast +
  lock-chain, mint, burn, release for mSPY, then mAAPL.
- Unknown-tx 404 naming DONE 2026-12-15 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  while the mSPY lock broadcast waits on operator-machine
  approval (re-attempted this round: the POST was not
  performed, and `lock-chain` via blockstream.info again
  confirms the signed lock txid is not on chain yet; width
  frozen, no new asset). That confirmation surfaced as a bare
  "HTTP Error 404" -- indistinguishable from a broken
  endpoint, inviting the one dangerous move (signing a
  replacement lock) -- although an unknown txid is an
  expected state in the resolution loop. A 404 on a tx-scoped
  lookup (`*-chain`, mint-time unspent re-check) now refuses
  naming the state (not broadcast yet, not yet propagated to
  this API, or wrong txid) and the safe resolution, still
  fail-closed; a 404 on the tip endpoint and non-404 tx
  failures keep the generic message, so a broken endpoint is
  never mislabelled as an unknown transaction. 1 new Python
  test (535 total), `simulate.py` exit 0. Next unchanged:
  broadcast + lock-chain, mint, burn, release for mSPY, then
  mAAPL.
- Later-lookup 404 naming DONE 2026-12-15 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck
  while the mSPY lock broadcast still waits on operator-machine
  approval (card pending since 2026-12-14 23:49 -03;
  `lock-chain` via blockstream.info again confirms the signed
  lock txid is not on chain yet; width frozen, no new asset).
  The unknown-tx naming covered only the first lookup of each
  flow: a 404 on the raw-hex leg after the tx JSON answered,
  on the status leg after the outspend answered, or on the
  Merkle-proof leg after confirmation surfaced as the same
  bare "HTTP Error 404" (all three reproduced) -- mid-
  resolution, an inconsistent API view was indistinguishable
  from a broken endpoint. Every tx-scoped lookup now goes
  through `_fetch_known_tx` and names the state with advice
  fitted to the leg, still fail-closed; tip/block 404s keep
  the generic message. 1 new Python test (536 total),
  `simulate.py` exit 0. Next unchanged: broadcast +
  lock-chain, mint, burn, release for mSPY, then mAAPL.
- Tip-height canonical-spelling gate DONE 2026-12-15 (Mirror
  loop, auto-upload regime): premise check on the WP5 bottleneck
  while the mSPY lock broadcast still waits on operator-machine
  approval (re-attempted this round: the POST was not performed,
  and `lock-chain` via blockstream.info again confirms the signed
  lock txid is not on chain yet; width frozen, no new asset).
  Every amount and id now has one spelling, but the plain-text
  tip height confirmations are derived from was still converted
  with a bare `int()`: `+335210`, `0335210` and `335_210` all
  parsed silently, and a 5000-digit body crashed `int()` itself
  past Python's conversion limit, surfacing as a generic fetch
  failure instead of a malformed tip (all reproduced). The tip
  body must now be the one canonical decimal spelling
  (`_parse_tip_height`; surrounding whitespace tolerated, digit
  count bounded by `MAX_TIP_HEIGHT` before conversion, the value
  ceiling still `_confirmed`'s judgement), still fail-closed.
  1 new Python test (537 total), `simulate.py` exit 0. Next
  unchanged: broadcast + lock-chain, mint, burn, release for
  mSPY, then mAAPL.
- Lock-unspent height ceiling + pinned-height cross-check DONE
  2026-12-15 (Mirror loop, auto-upload regime): premise check on
  the WP5 bottleneck while the mSPY lock broadcast still waits on
  operator-machine approval (re-attempted this round: the POST
  was not performed, and `lock-chain` via blockstream.info again
  confirms the signed lock txid is not on chain yet; width
  frozen, no new asset). Every height evidence derives
  confirmations from was ceilinged (`_confirmed`, tip spelling),
  but the mint/burn/liquidation lock-unspent recheck had no
  ceiling and the ledger never cross-checked its height against
  the block lock-chain pinned: a status naming the pinned hash
  at block 10**12 -- or simply a different height -- verified
  cleanly and booked verbatim (reproduced), an inconsistent API
  view minting supply instead of refusing. The recheck and the
  Merkle proof now carry the same `MAX_TIP_HEIGHT` ceiling (the
  proof height is judged before it enters a URL), and the ledger
  gate + record audit require the recheck height to equal the
  pinned block's height when lock-chain recorded one. 1 new
  Python test (538 total), `simulate.py` exit 0. Next unchanged:
  broadcast + lock-chain, mint, burn, release for mSPY, then
  mAAPL.
- Block-hash pin judged at the source + booking DONE
  2026-12-15 (Mirror loop, auto-upload regime): premise check on
  the WP5 bottleneck while the mSPY lock broadcast still waits
  on operator-machine approval (re-attempted this round: the
  POST was not performed; width frozen, no new asset). The
  heights were ceilinged and cross-checked, but the block hash
  they pin to was copied into evidence unjudged: a saved
  `--tx-json` payload with `status.block_hash` missing or
  malformed booked cleanly on all four `verify_*` paths, and a
  missing pin silently disabled the lock-unspent recheck's
  same-block comparison downstream (`if pinned_block` skipped
  it), so a pre-guard or hand-edited record rechecked against
  any block the API named (both reproduced). `_confirmed` now
  judges the hash with the height and returns it lowercased,
  all four ledger booking paths refuse pin-less evidence
  (`_require_block_pin`), and the recheck refuses a lock whose
  pin was never recorded instead of passing unchecked. Same
  sweep: lock value above MAX_MONEY, and float/bool
  `required_sats` / `min_confirmations` thresholds, refuse in
  the JSON leg like everywhere else. 3 new Python tests (541
  total), `simulate.py` exit 0. Next unchanged: broadcast +
  lock-chain, mint, burn, release for mSPY, then mAAPL.
- Confirmed means true; spend reference in raw-tx terms DONE
  2026-12-15 (Mirror loop, auto-upload regime): premise check on
  the WP5 bottleneck while the mSPY lock broadcast still waits on
  operator-machine approval (re-attempted this round: the POST
  was not performed, HTTP 403 policy_denied, and `lock-chain`
  via blockstream.info again confirms the signed lock txid is
  not on chain yet; width frozen, no new asset). The
  lock-unspent recheck already required `confirmed is True`, but
  `_confirmed` took any truthy value, so a saved `--tx-json`
  payload with `confirmed: "false"` or `confirmed: 1` booked as
  a confirmed lock/release/refund/seizure (reproduced). The
  JSON spend verifiers also bounded neither the locked amount
  (above MAX_MONEY verified) nor the output index (past u32
  verified -- an outpoint no raw spend can name), and JSON
  equality let `vout: true` match lock index 1, a float
  prevout value match the lock, and `locktime: false`/`0.0`
  pass as a seizure's zero locktime (all reproduced); a
  non-string `expected_txid` crashed with AttributeError
  instead of refusing. `_confirmed` now requires the boolean,
  one `_require_lock_reference` judges lock txid/index/amount
  for the JSON and raw spend verifiers alike (index ceiling
  `MAX_VOUT_INDEX`, amount ceiling MAX_MONEY, also on the
  lock-unspent recheck and the required lock), one
  `_require_spend_vin` judges the spend input in raw-tx types
  (boolean `is_coinbase`, int `vout`/prevout value), refund
  locktime/sequence and seizure locktime must be ints, and
  `expected_txid` / the recheck's expected block hash refuse
  malformed instead of crashing. 2 new Python tests (543
  total), `simulate.py` exit 0. Next unchanged: broadcast +
  lock-chain, mint, burn, release for mSPY, then mAAPL.
- JSON address + script judged DONE 2026-12-15 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck while
  the mSPY lock broadcast still waits on operator-machine
  approval (re-attempted this round: the POST was not performed,
  HTTP 403 policy_denied, and `lock-chain` via blockstream.info
  again confirms the signed lock txid is not on chain yet; width
  frozen, no new asset). The raw validators always decoded
  addresses checksum-first, but the JSON `verify_*` paths judged
  them by the `tb1` prefix alone and read neither
  `scriptpubkey` nor (beyond the lock's type string)
  `scriptpubkey_type`: a checksum-invalid vault address, a
  P2WPKH single-signature address claiming `v1_p2tr`, an
  OP_RETURN scriptpubkey beside the vault address string, and a
  seizure output to `tb1garbage!!!` all verified cleanly from a
  saved payload (all reproduced -- the test fixture's own vault
  address was checksum-invalid and nothing had noticed). Every
  JSON verifier now decodes its addresses (vault = the two
  vault shapes only; payout/seizure = P2WPKH/P2WSH/P2TR) and any
  payload script field present must name the address it sits
  beside, prevout included. 5 new Python tests (548 total),
  `simulate.py` exit 0. Next unchanged: broadcast + lock-chain,
  mint, burn, release for mSPY, then mAAPL.
- JSON whole payload judged DONE 2026-12-15 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck while
  the mSPY lock broadcast still waits on operator-machine
  approval (re-attempted this round: the broadcast session
  ended without a result and `lock-chain` via blockstream.info
  again confirms the signed lock txid is not on chain yet;
  width frozen, no new asset). The JSON verifiers judged only
  the fields they consumed: a lock payload with `version:
  "two"`, `locktime: -5`, `fee: -999`, `size: 0`, `weight:
  10**12`, a negative/zero/above-MAX_MONEY sibling output, or
  a coinbase/duplicate input verified cleanly beside a good
  vault output; a release carrying a timelock or RBF sequence
  (the refund's shape) or a `fee` field contradicting its own
  amounts booked cleanly; and `verify_raw_tx_matches` let
  `version: true`, `locktime: false`, `vout: true` and a float
  value match the raw bytes by JSON equality (all reproduced).
  Present header fields are now judged in raw-tx domains
  (`_require_tx_header`: version 1-3, u32 locktime, fee within
  MAX_MONEY, BIP 141 size/weight identity), the whole lock
  payload is judged like the raw lock validator judges it, a
  spend's `fee` must equal the miner fee its amounts imply
  (`_require_tx_fee`), release locktime/sequence must spell
  the release shape, and the raw-match binding requires ints.
  7 new Python tests (555 total), `simulate.py` exit 0. Next
  unchanged: broadcast + lock-chain, mint, burn, release for
  mSPY, then mAAPL.
- Lock prevouts + sibling outputs judged DONE 2026-12-15
  (Mirror loop, auto-upload regime): premise check on the WP5
  bottleneck while the mSPY lock broadcast still waits on
  operator-machine approval (re-attempted this round: HTTP 403
  policy_denied, action not performed, and `lock-chain` via
  blockstream.info confirms the signed lock is still not on
  chain; width frozen, no new asset). The whole-payload round
  judged sibling output values and input outpoints, but not
  the prevout each input spends or the sibling outputs'
  address/script claims: inputs holding 1 satoshi beside
  100,000 sats of outputs with a 1,530-sat fee field, a
  prevout above MAX_MONEY carrying an OP_RETURN script beside
  a P2WPKH address, a change output with that same script
  mismatch, and a mainnet change label all verified cleanly
  (all reproduced). A present prevout is now judged like any
  output (value in 1..MAX_MONEY, address/script/type in
  agreement, legacy Signet change still legal), every lock
  output's present fields must agree, and when every input
  carries a prevout the amounts must close: inputs within
  MAX_MONEY, at least the outputs, and a present `fee` equal
  to inputs minus outputs. 1 new Python test (556 total),
  `simulate.py` exit 0. Next unchanged: broadcast +
  lock-chain, mint, burn, release for mSPY, then mAAPL.
- Seizure sequence judged DONE 2026-12-15 (Mirror loop,
  auto-upload regime): premise check on the WP5 bottleneck while
  the mSPY lock broadcast still waits on operator-machine
  approval (re-attempted this round: HTTP 403 policy_denied,
  POST not performed, and `lock-chain` via blockstream.info
  confirms the signed lock is still not on chain; width frozen,
  no new asset). The JSON seizure verifier judged locktime 0
  but not the input sequence, while the raw seizure validator
  requires sequence MAX: a locktime-enabled sequence
  (0xFFFFFFFE, the refund's shape with the timelock zeroed), an
  RBF-signaling sequence, and non-int spellings all booked
  cleanly as a seizure (all reproduced) -- a disposition the
  raw leg would never broadcast, replaceable after booking. A
  present sequence must now spell 0xffffffff, as in
  `verify_release_tx`; absent stays absent on saved fixtures.
  1 new Python test (557 total), `simulate.py` exit 0. Next
  unchanged: broadcast + lock-chain, mint, burn, release for
  mSPY, then mAAPL.
- BTC collateral leg unblocked + mAAPL leg prepared DONE
  2026-12-15 (Mirror loop, auto-upload regime): the mSPY lock
  broadcast still waits on operator-machine approval
  (re-attempted: HTTP 403 policy_denied, POST not performed,
  signed lock 5400ac14 still not on chain), so the next
  attackable WP5 step ran instead. Preparing it exposed a
  live blocker: `oracle_fetch.py BTCUSD` refused outright --
  Kraken prints VWAP 0.0 for a zero-volume minute and
  returns ~720 candles, and the parser judged every candle's
  VWAP, so one tradeless minute hours before the 5-minute
  TWAP window (minute 1797322620) killed the collateral leg
  mint depends on. Only window minutes are priced, so only
  their values are judged now (Kraken VWAP and Coinbase
  close alike; shape/epoch/duplicate checks still cover
  every row, a zero inside the window still refuses); the
  leg then attested live (US$ 45,752.63, 6 bps spread).
  With it, the mAAPL round trip is prepared offline: US$ 9
  proposed at that TWAP (lock 35,408 sats, vault
  tb1p4d0f...0al4), lock signed (txid f357cea7...3fff,
  change 957, fee 1,530), 7-day timelocked refund pre-signed
  and recorded (signature verified), lock-broadcast dry-run
  clean. Both locks now wait only on the same approval.
  1 new Python test (558 total), `simulate.py` exit 0. Next
  unchanged: broadcast + lock-chain, mint, burn, release for
  mSPY, then mAAPL.
- WP5 round trips CLOSED on Signet DONE 2026-12-15 (Mirror
  loop, auto-upload regime): the operator-machine approval
  cleared and both prepared locks broadcast via
  blockstream.info, confirming in block 335285 (mSPY
  5400ac14..., 35,673 sats; mAAPL f357cea7..., 35,408 sats;
  US$ 9 each at the 180% Class A target). Mint and burn ran
  the full hybrid authorisation (Schnorr + ML-DSA-65
  verified, lock-unspent re-checked on chain at both
  transitions) against live attestations (official closes
  mSPY US$ 697.43 / mAAPL US$ 332.67; fresh BTCUSD TWAP
  US$ 45,198.90 / US$ 45,178.30 at mint), and both releases
  confirmed in block 335286 (mSPY 49163633..., paid 34,647
  sats; mAAPL 5d85eabc..., paid 34,383 sats; release =
  lock minus 10 bps redeem fee minus 990-sat on-chain fee,
  exact). Both vaults RELEASED, every `status` audit list
  empty except `thin_mint_vaults`: BTC drift between propose
  and mint put mint-time CR at 179.11% / 177.78%, below the
  180% target and above the 150% liquidation line — recorded
  honestly, not topped up (Phase 1 has no top-up). RUNBOOK
  status + section 6 evidence table filled. 558 Python tests
  pass, `simulate.py` exit 0. Phase 1 WP5 is complete; next
  Phase 1 remainder is the emergency-pause trigger decision
  (owner's) and the L1 backing-gap research, then Phase 2
  (threshold oracle + Mirror Chain testnet) behind the
  owner's rollup choice.
- WP2b P2WSH release signable from the operator CLI DONE
  2026-12-15 (Mirror loop, auto-upload regime): the P2WSH
  backing-gap variant was built offline (`p2wsh.rs`) but the
  CLI could only print its address, so it could not fund or
  release on Signet. New `mirror-vault p2wsh-release-sign
  <lock_txid> <vout> <locked_sats> <user_signet_address>
  <fee_rate_sat_vb>` mirrors `release-sign` exactly (same
  argv order, two secret hex lines on stdin, stdout
  raw_tx_hex/txid/paid_sats/onchain_fee_sats, same pre-stdin
  argv/amount-domain gates and mainnet/dust/fee-consumes/
  identical-or-negated-key refusals), signing the BIP 143
  sighash with both ECDSA keys in BIP 67 script order
  whatever order stdin used, each signature verified and
  the finished witness [dummy, sig, sig, script] re-verified
  from the witness bytes before emitting. Demo lock 37,895
  sats to a P2WPKH user at 10 sat/vB pays 36,477 (138 vB at
  the 72-byte DER ceiling, fee 1,380 -- 390 sats more than
  the Taproot release to the same user). 3 new Python tests
  (561 total; witness parsed and both signatures checked by
  pure-Python ECDSA over an independently computed BIP 143
  sighash, script hash pinned to the `address` mode P2WSH
  address, key-order independence, refusal table), 62 Rust
  tests, clippy + fmt clean, `simulate.py` exit 0. Next WP2b
  step, not done here: fund the P2WSH vault on Signet and
  release it on chain; making P2WSH the default vault stays
  the owner's decision.
- WP2b P2WSH acceptance DONE on Signet 2026-12-15 (Mirror
  loop, auto-upload regime): the checked broadcast path the
  acceptance needed did not exist -- the raw-spend validator
  refused v0 vaults by name -- so `signet.py` gained
  `validate_raw_p2wsh_release_tx` / `broadcast_p2wsh_release_tx`:
  exact witness [dummy, sig, sig, script], script OP_2 <key>
  <key> OP_2 OP_CHECKMULTISIG in BIP 67 order hashing to the
  vault address, optional named user/HP key binding, strict-DER
  low-S SIGHASH_ALL signatures both ECDSA-verified in pure
  Python over the BIP 143 sighash, same fee decomposition as
  the Taproot release, no verifier callback to forget. With it,
  a fresh-key P2WSH vault (tb1qaavpd4...) was funded with
  20,000 sats (lock e689355a..., change 13,882, fee 765 at
  5 sat/vB) and released back to the user (494b4822..., paid
  19,290 = 20,000 - 20 redeem fee - 690 on-chain fee, exact);
  both confirmed in Signet block 335295 and re-verified from
  chain evidence (Merkle proof + raw-content binding, lock
  outspend names the release). 6 new Python tests (567 total),
  `simulate.py` exit 0. Honest limits: this was a vault
  fund/release round trip, not a mint/burn -- the ledger still
  books Taproot vaults only, so P2WSH has no ledger lifecycle
  yet; making P2WSH the default vault stays the owner's
  decision. Phase 1 remainder: the emergency-pause trigger
  decision (owner's) and BitVM2 PQC-gated vault research, then
  Phase 2 behind the owner's rollup choice.
- BitVM2 PQC-gate claim corrected + migration target named DONE
  2026-12-15 (Mirror loop, auto-upload regime): the Phase 1
  remainder's research item was built on a false premise -- the
  spec's "BitVM2 PQC-gated vault" (L1 spend presents an ML-DSA
  signature verified through BitVM challenge-response) does not
  exist as described: BitVM2 as built optimistically verifies
  Groth16 proofs over BN254, cannot verify an ML-DSA signature,
  and the pairing-based layer falls to Shor (SOTA memo R3,
  research/sota-quantum-custody.md §2.8; re-verified against
  current sources this round). QUANTUM_WRAP_SPEC §5.1 now names
  the real research item -- hash-based STARK proof verification
  for vault release, ~3.93 MvB in 41 transactions per assertion,
  ruled out as a per-vault gate, tracked not built -- and §4/§3
  state the rollup's own ZK proof system as part of the quantum
  surface (hash-based STARK/FRI only; a Groth16 lock proof could
  be forged to mint unbacked qBTC), a requirement any rollup
  candidate must satisfy while the choice stays the owner's.
  §6 names the migration target (R4): BIP-360 P2MR container
  first (Draft, no activation timeline), then a SHRINCS
  signature leaf. §5's struck "no public key is ever exposed"
  claim, still live in the numbered list, is fixed to
  blast-radius control. WHITEPAPER, RISKS, ARCHITECTURE and the
  Phase 1 list below carry the same correction; 8 new tests
  (575 total) pin it so the false mechanism cannot drift back.
  `simulate.py` exit 0. Phase 1 remainder: the emergency-pause
  trigger decision and the P2WSH-default-vault decision (both
  the owner's, already known), delay+clawback vault (R2/WP2c,
  clawback leg of the on-Signet acceptance closed, final leg
  waiting out its delay -- entry below),
  then Phase 2 behind the rollup choice.
- Delay-plus-clawback vault built offline (WP2c) DONE 2026-12-15
  (Mirror loop, auto-upload regime): the mempool race WP2b leaves
  open now has its answer in code -- `prototype/vault/src/
  clawback.rs` pre-signs the trigger/clawback/final chain at
  vault creation (Bishop/Revault pattern, no soft fork): a
  withdrawal triggers into a staging output (114-byte script at
  a 144-block delay) whose final 2-of-2 path is BIP 68-delayed
  and whose clawback path a single recovery key sweeps
  immediately to a cold address, so a theft attempt sits visible
  and reversible for the whole delay. Measured at 10 sat/vB on
  the 37,895-sat demo vault: trigger 150 vB pays 36,395,
  clawback 130 vB pays 35,095, final 149 vB pays 34,905 --
  recovering is cheaper than completing (superseded by the
  CPFP anchor entry below). 8 new Rust tests (70
  total, clippy/fmt clean) pin script shape, delay bounds
  (6-block floor, BIP 68 cap), chain linkage, sequences, branch
  selectors and per-path signature validity. The delay length
  and watcher duty stay the owner's decisions (SOTA memo
  section 6.2/6.3); pre-signed fees are fixed and there is no
  CPFP anchor yet (recorded limit).
- Delay-plus-clawback operator surface + clawback leg on Signet
  (WP2c) DONE 2026-12-15 (Mirror loop, auto-upload regime):
  `mirror-vault clawback-presign` pre-signs the whole chain
  (user+HP+recovery secrets on stdin; a recovery key sharing
  an x-coordinate with a vault key is refused; every signature
  self-verified from the finished witness bytes) and
  `signet.broadcast_clawback_trigger_tx` /
  `signet.broadcast_staging_spend_tx` judge the staging
  script, branch selector, sequence, minimal delay push and
  every ECDSA signature locally before the POST (7 new Python
  tests, 582 total; `simulate.py` exit 0). Acceptance run, two
  fresh 12,000-sat vaults at 2 sat/vB, 6-block delay floor as
  a test parameter (not the owner's chosen value), both
  chains pre-signed before their locks broadcast: clawback
  leg closed -- lock 0c0a740f... block 335322, trigger
  da0647bb... paid 11,700 to staging and clawback 1797a42c...
  paid 11,440 to recovery, both block 335323, six blocks
  before the final path could become valid. Final leg in
  flight: lock c368c7bc... block 335322, trigger e4e454b1...
  paid 11,700 to staging block 335323, presigned final
  2d76d272... (pays 11,402) broadcasts once the delay
  elapses; WP2c acceptance closes when it confirms. The
  delay length and watcher duty stay the owner's decisions.
- CPFP anchor on the WP2c clawback DONE 2026-12-15 (Mirror
  loop, auto-upload regime): the recorded no-anchor limit is
  closed where it matters. Pre-signed fees are fixed at
  creation; a slow trigger only lengthens the window and a
  slow final only delays completion, but a clawback stuck in
  a fee spike while the delay runs out loses the race it
  exists to win -- so the clawback, and only the clawback,
  now carries a 330-sat anchor output (vout 1, P2WSH of a
  1-of-3 script over the vault and recovery keys, BIP 67
  sorted): any holder can spend it with a high-fee child and
  pull the clawback into a block, without bringing the cold
  recovery key online and without an anyone-can-spend output
  a griefer could burn to consume the bump hook. Cost stated
  plainly: the anchor is carved out of every recovery and
  makes the clawback the dearer hop (173 vB pays 34,335 plus
  the 330 anchor, vs final 149 vB pays 34,905, on the
  37,895-sat demo vault at 10 sat/vB). The CLI self-check and
  stdout carry the anchor; the checked broadcast validator
  judges its value and script exactly and excludes it from
  the fee cap. 2 new Rust tests (72 total, clippy/fmt clean),
  1 new Python test (583 total), CLI output cross-validated
  against the Python validator offline; `simulate.py` exit
  0. The acceptance final leg still waits out its delay
  (Signet tip 335323, needs 335328; watcher running); the
  delay length and watcher duty stay the owner's decisions.
- WP2c final-leg watcher in-repo DONE 2026-12-15 (Mirror
  loop, auto-upload regime): the acceptance run's throwaway
  watcher had died on a network timeout, leaving the
  presigned final with nobody to broadcast it when the
  delay elapsed. `prototype/wp2c_final_watcher.py` replaces
  it: validates the presigned final offline before any
  network call, broadcasts through the checked path once
  the tip reaches trigger block + delay - 1, polls to
  confirmation and writes a result file; network failure
  retries with capped backoff (never fatal), a staging
  output spent by any other tx aborts, a known final is
  never rebroadcast. Live check caught the API quirk that
  would have broken it: `/tx/:txid/status` answers
  `{"confirmed": false}` for unknown txids too, so
  existence is judged by `/tx/:txid` (404 when unknown).
  8 new Python tests (591 total), `simulate.py` exit 0.
  Watcher relaunched on the acceptance final leg and
  closed it the same run: broadcast at tip 335328, final
  2d76d272... confirmed in block 335329 paying 11,402
  sats to the destination -- WP2c acceptance is closed,
  both legs confirmed on Signet (clawback inside the
  delay, final after it). Delay length and watcher duty
  stay the owner's decisions.
- qBTC mint/burn on Signet: Taproot MuSig2 vault, ZK proof of lock,
  hybrid Schnorr + ML-DSA-65 authorisation, fresh address per lock.
- Single-asset vault: mSPY only, single-oracle, manual liquidation,
  no real value.
- Success criterion: every row in WHITEPAPER.md §3.4 and §3.5
  reproduces on Signet, and a qBTC mint/burn round trip completes
  with the PQC authorisation verified.
- Open decision to settle in this phase: the emergency-pause trigger
  policy (who attests a "credibly demonstrated" quantum computer).
- L1 backing-gap research (QUANTUM_WRAP_SPEC.md §5.1): P2WSH vault prototype (key hidden until spend; acceptance closed on Signet 2026-12-15) and hash-based STARK proof-verification research (corrected 2026-12-15: BitVM2 as built verifies Groth16/BN254, cannot gate a spend on ML-DSA, and falls to Shor; ~3.93 MvB per assertion rules it out as a per-vault gate — tracked, not built). Migration target named: BIP-360 P2MR container, then a SHRINCS signature leaf. The Taproot vault exposes its aggregate key at lock time, so the PQC rollup does not protect the backing.

## Phase 2 — Threshold oracle + Mirror Chain testnet

- 7-of-11 FROST oracle with BTC/USD and the first asset prices,
  auto-liquidation, mint/redeem on a Mirror Chain testnet.
- Emulated FROST oracle signing DONE 2026-12-15 (Mirror loop,
  auto-upload regime): first Phase 2 slice, attacked because
  Phase 1's remainder is owner decisions only.
  `prototype/frost_oracle.py` (Python stdlib only): trusted-dealer
  Shamir sharing, 7-of-11 parameterised, with Feldman VSS
  commitments (a corrupted share is detected; each signer's
  verification share is derivable from the commitments);
  two-round signing with hiding + binding nonce commitments,
  binding factors over the group key, message hash and commitment
  list, the BIP 340 challenge with even-y adjustments on both the
  group key and the group commitment, and per-share verification
  so a bad share is an identifiable abort naming the signer and
  aggregation refuses. Sessions are single-use with fresh CSPRNG
  nonces and no injection/export/reuse API. The aggregate is a
  plain 64-byte BIP 340 signature: a threshold-signed mSPY
  attestation verifies through the existing
  `ledger.verify_attestation` pinned to the group x-only key --
  no verifier change, only the pinned key, which is the
  threshold-ready property oracle.rs was built for. Six signers
  cannot sign (the session refuses below threshold; six shares do
  not reconstruct the secret); a different 7-subset and a
  9-signer superset also verify. Honest limits, recorded in the
  module: trusted dealer (the dealer knows the group secret --
  emulation only; ChillDKG is a later slice, not built), no ROAST
  coordinator or liveness guarantee, no network transport, no
  operator set/bonds/rotation, the binding-factor hash is local
  domain separation in the RFC 9591 shape (no wire-compatibility
  claim; BIP-445 is still a draft), Python curve math is not
  constant-time, throwaway keys only. 19 new Python tests
  (610 total), `simulate.py` exit 0.
- Emulated ChillDKG-style DKG DONE 2026-12-15 (Mirror loop):
  `prototype/chilldkg.py` removes the trusted dealer -- each of
  the 11 participants deals its own degree-6 polynomial with
  Feldman commitments and a Schnorr proof of possession bound to
  its index and commitments (rogue-key defence: a swapped C_0
  without knowledge of its log fails the PoP and is
  disqualified); a dealer whose share to any recipient fails its
  commitments, whose PoP fails, or who is missing is disqualified
  by name and the key forms only from qualified dealers; fewer
  than 7 qualified dealers aborts (those few would know the whole
  secret -- proceeding would silently degrade 7-of-11); final
  shares/commitments are coefficient-wise sums and sign through
  the existing FROST session and `ledger.verify_attestation`
  unchanged; transcript hash binds the qualified set. Honest
  limits in the module: simulated share delivery (no encryption,
  authenticated channel, complaint deadlines, or rushing/bias
  protection beyond the PoP), Feldman not hiding, no wire claim
  (ChillDKG/BIP-445 drafts), no operator set/bonds/resharing,
  not constant-time, throwaway keys. 12 new Python tests.
  Next Phase 2 slice was the ROAST coordinator (below);
  operator economics remain the owner's decisions.
- Emulated ROAST coordinator DONE 2026-12-15 (Mirror loop):
  `prototype/roast.py` turns FROST's identifiable aborts into
  liveness -- every attempt is a fresh `SigningSession`
  (nonces never reused across retries), silent (emulated
  timeout), bad-share and aborting signers are excluded by
  name and replaced from the remaining pool, each failed
  attempt excludes at least one signer so a request terminates
  within n-t+1 attempts, succeeding whenever at least 7 honest
  responsive signers exist (4 disruptions absorbed at 7-of-11)
  and failing closed with an auditable transcript otherwise.
  The coordinator is untrusted for safety: aggregation still
  verifies every share, honest signers carry an approval
  predicate over the exact bytes, and a policy refusal aborts
  the whole request instead of letting the coordinator shop
  for a subset approving a substituted attestation (refusal is
  never recorded as disruption). Attempts are hash-chained
  (signer set, nonce-commitment hash, exclusions, outcome).
  End-to-end: ChillDKG key + ROAST over disruptive signers
  signs an mSPY attestation the existing ledger verifier
  accepts. Honest limits in the module: synchronous in-process
  emulation (no transport, timeouts, parallel sessions or
  signer authentication), per-request exclusion only (bonds,
  reputation, removal are the owner's economic layer), a
  coordinator can delay but not forge or redirect. 14 new
  Python tests.
- Emulated resharing / operator rotation DONE 2026-12-15
  (Mirror loop): `prototype/reshare.py` moves the group secret
  to a new t'-of-n' operator set without changing the group
  key and without reconstructing the secret -- a quorum of old
  signers deals its Lagrange-weighted contribution
  lambda_i * share_i under a fresh polynomial, each dealer's
  constant-term commitment publicly pinned to lambda_i * Y_i
  from the old Feldman commitments (no proof of possession
  needed; a substituted constant fails a check anyone can
  run), subshares verified per recipient. A faulty/silent
  dealer cannot be dropped mid-quorum (the constants would no
  longer sum to the secret), so the coordinator names,
  excludes and re-deals with a fresh quorum, succeeding
  whenever at least t honest old signers remain and failing
  closed otherwise. Same-parameter resharing is proactive
  refresh: new shares are fresh and old-epoch shares do not
  verify against the new commitments. End-to-end: ChillDKG
  7-of-11 rotated to a fresh 7-of-11 set signs an mSPY
  attestation the existing verifier accepts under the
  original pinned key. Honest limits in the module: simulated
  subshare delivery (no encryption/transport/deadlines),
  abstract operator indices (identities/bonds/removal are the
  owner's layer), old-share erasure operational, not
  constant-time, throwaway keys. 12 new Python tests.
- Emulated authenticated oracle transport DONE 2026-12-15
  (Mirror loop): `prototype/auth_transport.py` is the channel
  DKG share delivery (and, next, resharing subshares)
  presupposes -- roster-pinned Schnorr identity keys, mutual
  handshake (ephemeral ECDH + both identity signatures
  binding roster hash, context, ids, roles, ephemerals),
  per-direction HKDF encrypt-then-MAC keys, sender identity
  derived from the handshake (frames carry no sender field),
  strict sequencing so replay/reorder/tamper/truncation/
  cross-session injection fail closed without advancing
  receiver state, no unauthenticated fallback, adversarial
  relay (drop/duplicate/hold/tamper) in tests. End-to-end:
  ChillDKG shares delivered only over authenticated peer
  channels sign an mSPY attestation the existing verifier
  accepts; impersonated/non-participant dealers and
  session/recipient substitution abort. Honest limits in
  the module: in-process emulation, not Noise/TLS/sockets,
  no wire claim, roster trust/operator selection is the
  operational layer, per-handshake forward secrecy only, a
  dropped frame stalls until re-handshake, not
  constant-time, throwaway keys. 25 new Python tests.
- Emulated authenticated resharing delivery DONE 2026-12-16
  (Mirror loop): `prototype/auth_reshare.py` closes the loop the
  transport was built for -- every resharing subshare crosses a
  mutually authenticated, roster-pinned channel (a continuing
  operator's subshare to itself crosses none), operator ids are
  distinct from share indices so the same numeric index in two
  epochs never silently means the same person and one operator
  cannot hold two shares of one epoch, and each payload binds
  the session, dealer/recipient indices and a hash of the public
  transcript (old group point and parameters, dealing quorum --
  the Lagrange weights depend on it -- new parameters, dealer
  commitments), so a subshare dealt for one quorum or transcript
  is refused in another. Dealer faults keep the reshare.py
  semantics (named, excluded, re-dealt over fresh channels);
  transport faults (impersonation, substitution, replay, wrong
  session) abort with no output, never retried around by
  excluding a dealer the evidence does not name. End-to-end:
  rotation to a fully replaced operator set signs an mSPY
  attestation the existing verifier accepts under the original
  pinned key. Honest limits in the module: in-process channels,
  public transcript assumed a common view (authenticated
  broadcast bulletin board is a later slice), no complaint
  deadlines, old-share erasure operational, throwaway keys.
  13 new Python tests.
- Emulated authenticated bulletin board DONE 2026-12-16
  (Mirror loop): `prototype/bulletin_board.py` removes the
  common-view assumption above -- public ceremony material is
  posted to an append-only hash-chained board where every
  entry is signed by a roster-pinned operator identity and
  binds the roster hash (ceremony context), sequence, author,
  write-once slot, payload and previous entry hash. Identical
  re-post is an idempotent retry; a different payload under
  the same slot is equivocation, refused with both signed
  entries as evidence verifiable against the roster pin
  alone. Snapshots are portable bytes, re-verified from the
  roster (contiguity, chain, pins, signatures, slot
  uniqueness), and `check_common_view` requires gossiped
  snapshots to be prefix-compatible, naming the first
  diverging sequence as fork evidence. Wired into resharing:
  `run_authenticated_reshare(board=...)` posts each valid
  dealer's public transcript write-once before delivery and
  recipients check subshares against the board-derived
  transcript hash, so a pre-posted conflicting transcript
  aborts the ceremony with no output; a faulty dealer's
  invalid transcript is never posted and a re-deal posts
  under fresh-quorum slots. End-to-end: rotation over the
  board signs an mSPY attestation the existing verifier
  accepts under the original pinned key. Honest limits in
  the module: in-process board, no consensus/replication/
  timestamps/deadlines, a board can withhold (fail-closed
  stall) or fork views (detectable only when participants
  gossip and compare snapshots; no canonical-fork rule),
  roster trust operational, throwaway keys. 13 new Python
  tests. Next attackable was first AMM pools emulated
  (mSPY/qBTC), done below.
- Emulated AMM pool DONE 2026-12-16 (Mirror loop):
  `prototype/amm.py` is the section 7.2 fast path in exact
  integer/Fraction arithmetic (no floats near money) --
  concentrated liquidity as virtual reserves
  `(x + a)(y + b) = k`, centred on the oracle (first deposit
  must match the oracle ratio within 1%), 0.05% swap fee
  rounded up, split 80% to LPs (stays in reserves) / 20% to
  an insurance accumulator, output floored so `k` never
  decreases. Recentring re-solves the offsets for a moved
  oracle preserving real reserves and `k`, and refuses beyond
  the range non-negative offsets can express (about
  multiplier**2 from the centre) -- auto-recentring is not
  magic, and whether it beats LP-chosen ranges is now a
  measurable open design question, not an assumption. A
  depeg guard refuses swaps that push the price more than
  1% from the oracle and further out, while always allowing
  corrective arbitrage back toward it; the section 5.3
  circuit breaker halts trading on an uncorroborated >10%
  oracle move, keeps the last good oracle, and never halts
  LP withdrawal. The router quotes AMM vs the mint/redeem
  backstop (0.10% at the oracle) and names the better path
  with both quotes shown -- a thin, depegged or halted pool
  loses flow to the backstop, which is the arbitrage bound
  that makes the peg real. Honest limits in the module: one
  pool, one shared range (no per-LP ranges/ticks/fee tiers),
  no rollup/token contracts/MEV model, TWAP windows are
  caller inputs not clocks, insurance collection has no
  authorisation model. 22 new Python tests. Next attackable
  was DKG transcripts on the bulletin board (done below) or
  per-LP ranges.
- Emulated DKG transcripts on the bulletin board DONE
  2026-12-16 (Mirror loop): `prototype/dkg_board.py` removes
  the last common-view assumption in the oracle ceremony --
  every dealer's public transcript (Feldman commitments +
  proof of possession) is posted write-once to the bulletin
  board before any share is delivered, recipients check
  shares against the hash derived from the board entry
  (`run_authenticated_dkg` gained `expected_public_hashes`),
  and a conflicting pre-posted transcript aborts as
  roster-verifiable equivocation with no output. Dealer
  value faults keep chilldkg semantics: bad proof of
  possession or shares not matching the posted commitments
  disqualify by name in finalisation, faulty transcript
  auditable on the board; only a shape-malformed transcript
  (wrong commitment count, non-point, out-of-range PoP
  response) aborts, before any post. End-to-end: board-fixed
  ceremony signs an mSPY attestation the existing verifier
  accepts. Honest limits in the module: in-process
  board/channels, generation order not enforced so
  rushing/abort bias is not prevented beyond the PoP (a real
  ceremony needs commit-then-reveal with deadlines), forked
  board views detectable only via compared snapshots,
  throwaway keys. 14 new Python tests. Next attackable was
  per-LP AMM ranges, or commit-then-reveal DKG rounds (done
  below).
- Emulated commit-then-reveal DKG rounds DONE 2026-12-16
  (Mirror loop): `run_commit_reveal_dkg` in
  `prototype/dkg_board.py` closes the rushing window the
  plain board ceremony left open -- every dealer first posts
  a salted hash commitment to its transcript (roster-bound,
  hiding: no commitment point leaks, another salt is
  unlinkable), and the reveal phase opens only when ALL
  dealers have committed, so no transcript is visible while
  anyone can still choose a polynomial. A reveal whose
  transcript and salt do not open the commitment is refused
  before anything is posted (an adapted polynomial cannot
  be swapped in after the barrier), a commitment posted
  after reveals begin is refused, a transcript already on
  the board before phase 1 aborts the ceremony, an identical
  pre-posted commitment is an idempotent retry and a
  conflicting one is roster-verifiable equivocation, and
  `verify_commit_reveal` re-checks the whole board naming
  any dealer that committed but never revealed. Dealer value
  faults keep chilldkg semantics (bad PoP disqualifies by
  name, auditable on the board). Honest limits in the
  module: the barrier is logical, not a clock -- no
  deadlines, so a non-revealer stalls fail-closed and abort
  bias is not prevented (a real ceremony needs deadlines
  plus identifiable-abort/penalty or a robust DKG);
  in-process board/channels, throwaway keys. 11 new Python
  tests. Next attackable was per-LP AMM ranges, or DKG
  deadlines with identifiable abort (done below).
- Emulated DKG deadlines with identifiable abort DONE
  2026-12-16 (Mirror loop): `DeadlinePolicy(commit_by,
  reveal_by)` in `prototype/dkg_board.py` turns the logical
  commit-then-reveal barrier into a caller-supplied logical
  tick clock -- a first commitment after `commit_by` or a
  first reveal after `reveal_by` is refused as
  `IdentifiableAbort` naming the dealer (identical re-posts
  stay idempotent retries), a reveal attempted while
  committers are missing past `commit_by` blames the
  missing committers, not the revealer, and `abort_report`
  classifies the signed board at any tick: pending before a
  deadline, culprits after it, faulty openings (signed
  transcript/opening that does not open the commitment)
  identifiable immediately, and nobody blamed for not
  revealing while the barrier rightly kept reveals closed.
  `run_commit_reveal_dkg` takes the policy plus a clock
  callable checked before every post and refused if it runs
  backwards. Honest limits in the module: ticks are emulated
  (board entries carry no time, so the report proves who is
  missing at a stated tick, not when anyone posted), abort
  bias is attributable, not prevented -- penalty/exclusion
  of named culprits and a robust DKG remain operational /
  future work. 9 new Python tests. Next attackable was
  per-LP AMM ranges (done below).
- Emulated per-LP AMM ranges DONE 2026-12-16 (Mirror loop):
  `prototype/amm_ranges.py` emulates the alternative the
  shared-range pool left open -- LP-chosen concentrated
  ranges (Uniswap v3 shape) in exact Fraction arithmetic
  over sqrt price, so auto-recentring vs LP ranges is a
  measurable comparison, not an argument. Only in-range
  positions supply depth and earn the 80% LP fee share
  (pro-rata by liquidity over each boundary-to-boundary
  swap step); an out-of-range position earns exactly
  nothing and sits single-sided, fully converted at its
  boundary. Same rules as `amm.py` where they should be
  same (0.05% fee rounded up, 80/20 insurance split, 1%
  depeg guard with corrective arbitrage always allowed,
  section 5.3 breaker halting trading/deposits but never
  withdrawal, router quotes it against the mint/redeem
  backstop) and one deliberate difference: a corroborated
  oracle move recentres nothing -- ranges are the LPs'
  choice, spot moves only by trading, and a pool with no
  range covering the new oracle visibly has no depth there.
  Empty stretches between ranges jump for free (the v3 gap
  behaviour, kept honest); running out of ranges refuses
  the swap unchanged. Measured in tests: equal liquidity
  earns equal fees while active, but the narrow range ties
  up under a quarter of the wide range's capital -- and
  earns zero the moment price leaves it. Honest limits in
  the module: no tick grid/fee tiers, no rollup/MEV model,
  positions not transferable, throwaway amounts. 15 new
  Python tests. Next attackable: first AMM pools live on
  testnet (below), or fee tiers / tick grid if the design
  comparison needs them.
- Emulated first-pools deployment DONE 2026-12-16 (Mirror
  loop): `prototype/amm_testnet.py` is the registry a testnet
  deployment would instantiate -- the roadmap's three first
  pools (mSPY/qBTC, mAAPL/qBTC, mPETR4/qBTC) deployed
  atomically (exact launch set, all three or none) behind one
  surface, with the cross-pool behaviour a single pool cannot
  express. Halt isolation: the section 5.3 breaker is
  per-asset, so an uncorroborated >10% move halts only that
  pool's trading/deposits, never the venue's, and never LP
  withdrawal anywhere. Atomic two-hop routing
  (mSPY -> qBTC -> mAAPL): both legs execute or the first is
  rolled back exactly, reserves and insurance accumulators
  included; `quote_cross` runs the same legs on deep copies,
  so the quote is the execution. One insurance sweep collects
  every pool's 20% skim reporting per-symbol amounts plus the
  qBTC total, reported per symbol so it can be booked into the
  per-class sub-funds (owner decision 2026-12-16: per-class,
  not pooled). Success-criterion
  measurement: caller-supplied logical ticks record each
  seeded pool's |deviation| (halted pools still observe -- a
  frozen off-peg spot is the depeg the criterion catches;
  skipped ticks break a stretch; unobserved pools cannot pass
  by silence), and `depeg_report` returns the longest >1%
  stretch per pool against the caller's tick budget. Dated
  amendment 2026-12-18: that silence claim was only half true --
  a pool 9,950 bps off peg at every observation passed a 1-tick
  budget by being observed only on even ticks, and a pool seeded
  late or drained early passed on the slice it covered. The
  criterion now requires every pool observed at every tick of
  the venue window (`missing_ticks` names the gaps); the longest
  observed stretch is still reported as measured.
  `launch_prices_from_usd` derives exact qBTC oracle prices
  from registry USD closes over BTC/USD. Honest limits in the
  module: no rollup/token contracts/public testnet/bug bounty
  (external-actor items, post-v1.0 under the owner's rule), no
  MEV model, oracle prices are caller inputs. 15 new Python
  tests. Next attackable was first six assets emulated live
  (done below), or fee tiers / tick grid if the design
  comparison needs them.
- Emulated first-six rollout DONE 2026-12-16 (Mirror loop):
  wave-gated expansion in `prototype/amm_testnet.py` --
  `deploy_expansion_pools` adds mVALE3/mMSFT/mQQQ atomically
  (exact set, constructed before registering, bad price
  deploys none) only once every launch pool is deployed
  *and seeded*, so "first six live" means depth exists and
  expanding over an empty venue is refused; a halted launch
  pool still counts as live (depth and withdrawal exist).
  `deploy_second_wave` adds mMXRF11, the FII and
  corporate-action proof, only once all six are seeded.
  `waves()` reports each wave's deployed/seeded/live state
  and the next wave owed; a pool deployed off-wave via the
  generic `deploy` is named `off_wave` and counts toward
  no wave. Cross routing, halt isolation, the insurance
  sweep and depeg measurement cover the expansion pools
  unchanged -- an unseeded expansion pool fails the Phase 2
  success criterion exactly like a launch pool. Honest
  limits unchanged: emulation, no rollup/contracts/public
  testnet/bug bounty (external actors, post-v1.0), no MEV.
  7 new Python tests. Next attackable: listing proposal
  flow emulated (bond, 7-day challenge, oracle-diversity
  review), or fee tiers / tick grid.
- First AMM pools live on a public testnet with a bug bounty
  (external actors; post-v1.0 limit under the owner's rule,
  the emulated deployment above is the v1.0 form).
- First six assets live on testnet (mSPY, mAAPL, mPETR4, mVALE3,
  mMSFT, mQQQ); mMXRF11 second, as the FII and corporate-action
  proof (external-actor form; the emulated wave-gated rollout
  above is the v1.0 form).
- Emulated listing proposal flow DONE 2026-12-16 (Mirror loop):
  `prototype/listing.py` -- permissionless proposal gated on a
  public ticker/ISIN, at least 2 genuinely independent public
  price sources (two front-ends for one upstream feed count as
  one), public corporate-action data, 90-day average daily
  volume above the market threshold (US$ 1M/day equities/ETFs,
  R$ 500k/day B3) and no insider-only pricing. Class-tiered
  bond escrow per DECISIONS.md section 7: crowdfundable,
  exact-cent pro-rata refunds (50% on listing, 50% after 90
  clean days), slash 100% fraud / 25% spam-incomplete / 0%
  good-faith. Seven-day challenge window, challenger bond 10%
  of the listing bond (returned if upheld, paid to the proposer
  if it fails, so griefing is not free); oracle-diversity
  review after the window and before any listing, annual
  re-check anchored to the review day. Listed life: 30
  consecutive below-threshold days or loss of the second
  independent source opens a delisting review -- minting
  freezes, redemption never does -- and locks the second bond
  half pending adjudication. One live proposal per symbol;
  rejected symbols may be re-proposed with a fresh bond.
  Honest limits: emulation with logical day ticks; the verdicts
  (fraud/spam/good faith, challenge upheld) are inputs from an
  adjudication layer that is not built -- who adjudicates
  remains an open governance question, recorded not assumed;
  source independence is checked over declared upstream feeds,
  so a lying declaration is the fraud case for challenge, not
  something this check catches; no real bond, no chain.
  15 new Python tests. Next attackable: fee tiers / tick grid
  for the AMM ranges, or the Phase 2 success-criterion
  measurement over a longer emulated run.
- Emulated AMM fee tiers / tick grid DONE 2026-12-16 (Mirror
  loop): `RangePool` in `prototype/amm_ranges.py` is now
  created at one fee tier -- 1, 5 (the documented 0.05%
  default, unchanged), 30 or 100 bps -- and the tier fixes
  the tick spacing (1/10/50/200 grid units of 1/10000 in
  sqrt price; 50 where Uniswap v3 uses 60, so the linear
  grid divides a unit sqrt price exactly). Position bounds
  must sit on the tier grid -- a dearer pool cannot be
  sliced into dust ranges, and bounds legal at 5 bps are
  refused at 100 bps with state unchanged -- and
  `snap_down`/`snap_up` widen a desired bound to the
  nearest grid point, never narrowing the LP's range. The
  80/20 LP/insurance split, depeg guard, breaker and
  router behaviour are tier-invariant, and the tier is
  measurable end-to-end: a 100 bps pool loses routing to
  the 10 bps mint/redeem backstop on fee alone. Honest
  limits: the grid is linear in sqrt price, not v3's
  logarithmic `1.0001**tick` (its sqrt bounds are
  irrational; this module keeps exact Fractions), no
  multi-pool routing across tiers, and which tier any
  asset launches at is a launch parameter not decided
  here. 8 new Python tests. Next attackable: the Phase 2
  success-criterion measurement over a longer emulated
  run, or multi-tier routing comparison.
- Emulated multi-tier routing DONE 2026-12-16 (Mirror
  loop): `prototype/amm_router.py` -- one `RangePool` per
  fee tier for a single symbol, all on one oracle price.
  `quote` compares every single pool, every pair split on
  a coarse fraction grid and an equal split across all
  live tiers, mutating nothing; a leg is eligible only if
  its pool is unhalted, quotes and passes the 1% depeg
  guard, so a split routes inside the guard where any
  single pool breaches it, and the quote reports the best
  single pool, the split gain over it and each refused
  tier's reason (no route is explained, never silent).
  Winner: highest output, ties to fewer legs / lower fee /
  lower tiers. `swap` executes the legs atomically at
  their quoted outputs -- any leg failure restores every
  pool byte-for-byte -- and `update_oracle` broadcasts to
  all tiers so they cannot drift onto different oracle
  prices through the router. Honest limits: coarse
  pair-split grid plus equal split, not a proven-optimal
  continuous allocation (a finer optimiser can only
  improve the quoted output); no cross-asset routing
  (amm_testnet two-hop owns that), no MEV/rollup model;
  which tiers an asset launches at is not decided here.
  12 new Python tests. Next attackable: the Phase 2
  success-criterion measurement over a longer emulated
  run.
- Emulated Phase 2 success-criterion run DONE 2026-12-16
  (Mirror loop): `prototype/phase2_run.py` -- the criterion
  ("3 months of testnet operation with no insurance-fund
  draw and no depeg >1% for >1 hour on any asset") finally
  has a judge. `Phase2Criterion` states its conventions:
  3 months = 90 x 24 = 2,160 hourly buckets, each bucket
  one observation, so >1% for more than 1 consecutive
  bucket fails and exactly 100 bps never counts; coverage
  must be contiguous (a gap fails -- unobserved time
  proves nothing), the observed set must be exactly the
  expected symbols, and any insurance draw above zero
  fails however clean the peg; the verdict distinguishes
  pass / fail / incomplete with reasons, and a failure on
  record is a fail before the duration elapses because no
  later hour undoes it. The deterministic driver runs all
  seven wave pools (launch, expansion, mMXRF11) for 2,160
  logical hours: seeded exact-Fraction oracle walk,
  scheduled stress (4 corroborated few-percent jumps, 3
  uncorroborated +12% halts corroborated the next hour, 3
  oversized swaps refused by the depeg guard and counted),
  alternating-direction swaps, daily insurance sweep.
  Default run passes: 15,117 swaps executed, 3 refused
  (the oversized attempts), 113,843 qBTC minor units swept
  to insurance over 90 sweeps, worst deviation 10.63 bps
  (mMSFT), longest depeg stretch 0 buckets, no draw --
  auto-recentring plus the guard keep the emulated peg far
  inside the limit, which is a property of the model, not
  evidence about real prices. Two premise findings fixed
  on the way: exact-rational recentring compounded
  denominators until fractions ran to hundreds of digits
  within 48 hourly cycles, so `amm.py` now rounds virtual
  reserves to whole minor units (reserves exact, `k`
  within integer rounding); and swaps sized by each leg's
  own token reserve drifted the real reserves single-sided
  until the guard refused a third of the flow, so legs are
  sized by equal qBTC value. Fault injection
  (`shortfall=`) records a modelled draw and fails the
  verdict, proving the draw leg is live. Honest limits:
  logical hours, seeded oracle path (not market data), no
  rollup/testnet/bug bounty, a draw is an input event --
  the liquidation engine that would produce one is not
  modelled. (Insurance-fund scope decided 2026-12-16:
  per-class sub-funds, not pooled.) 14 new Python tests (13 criterion/run,
  1 bounded-recentring). Next attackable: the emulated
  auto-liquidation / mint-redeem Mirror Chain slice, which
  is what would turn insurance draws from inputs into
  modelled events.
- Emulated auto-liquidation / mint-redeem DONE 2026-12-16
  (Mirror loop): `prototype/mirror_chain.py` is the engine the
  criterion judge was missing -- mint locks target-CR collateral
  (A 180% / B 210% / C 250%) with the 0.10% fee split 50% to the
  class insurance sub-fund (per-class, owner decision 2026-12-16)
  and 50% treasury; partial redeem releases exactly the redeemed
  value less fee (ratio can only rise), full redeem releases all
  collateral less fee; top-up anytime; emergency pause halts
  minting only, never redeem/top-up/liquidation. Liquidation is
  permissionless at or below the class line (inclusive) and
  partial by design: the keeper burns notional
  x = (T*D - C) / (T - 1.01) and receives 1.01x of collateral
  (1.00% bonus), restoring the survivor to exactly target --
  verified at BTC -25% flat (135% -> 180%, no draw). When x would
  meet the whole debt the position closes in full and any gap
  below 100% is a modelled draw on that class's sub-fund only,
  residual recorded as that class's haircut: the WHITEPAPER.md
  section 3.4 simultaneous shock (BTC -50%, asset +10%, class A
  at 81.82%) now produces its draw from the engine instead of
  fault injection, and an exhausted sub-fund leaves the haircut
  with the class, never another class. Exact Fraction qBTC
  accounting with a conservation proof (inflow = held + outflow)
  checked in every test. Honest limits: emulation only -- no
  rollup/L1 movement, caller-supplied prices (no attestation
  verification), no keeper market/gas, no short positions yet.
  15 new Python tests (866 total). Next attackable: wire the
  engine into the Phase 2 long run so the 2,160-hour criterion
  is judged over modelled positions (mint/top-up/liquidation
  flow), not only AMM pools with an injected draw.
- Engine wired into the Phase 2 long run DONE 2026-12-16
  (Mirror loop): `run_emulated_phase2` now also opens one
  passive `mirror_chain` position per symbol at its class
  target ratio ($1M notional each; class assignment an
  emulation assumption -- broad ETFs/large caps A, Brazilian
  cyclicals B, the FII C -- not a registry classification)
  and reprices hourly: BTC/USD on its own seeded walk with
  scheduled corroborated crashes (-20% at hour 1000, -25%
  at hour 1700, partial recoveries after), each asset USD
  price on an independent seeded walk taking the scheduled
  corroborated jumps. Keepers liquidate every hour at/below
  the class line, and any shortfall the engine produces is
  recorded into the criterion as an observed draw (qBTC),
  fund payment plus class haircut -- draws are modelled
  events now, not only the `shortfall=` fault injection.
  Default 2,160-hour run still passes, now earned over
  modelled positions: 7 partial liquidations from the
  crashes, 0 full closes, 0 draws, all 7 positions open,
  conservation exact. A `btc_shock=` fault injection proves
  the other leg: a single-bucket -60% BTC gap full-closes
  the class A/B positions under 100%, the engine books the
  draw + haircut, and the verdict fails on observed events.
  Honest limits: passive owners (no top-ups), same-bucket
  liquidation (no keeper latency/gas -- a real gap could
  draw where this run does not), seeded price paths are not
  market data. 2 new Python tests. Next attackable: short
  positions (WHITEPAPER section 3.1 sign-flipped twin) in
  the emulated engine, then perps/funding.
- Short positions (inverse mint) DONE 2026-12-16 (Mirror
  loop): `mint_short` in `prototype/mirror_chain.py` is the
  section 3.1 sign-flipped twin -- same target-CR collateral,
  0.10% fee split and liquidation lines as a long, but the
  debt is the linear inverse claim
  `units x max(2 x entry_price - price, 0)`: it gains
  cent-for-cent what the asset loses, the ratio falls when
  the asset falls (class A fresh short: asset -20% lands
  exactly on the 150% line, +20% sits at 225%), partial
  liquidation restores the target by the same
  x = (T*D - C) / (T - 1.01) formula (asset -25% flat:
  144% -> 180%, no draw), and the sign-flipped section 3.4
  shock (BTC -50%, asset -10%, 81.82%) full-closes into a
  modelled draw on that class's sub-fund only, residual
  haircut never socialised. The zero floor is the 1x bound:
  an asset doubling from entry wipes the claim out, nothing
  is liquidatable against zero debt even if BTC halves, and
  the collateral releases in full (redeem 0, fee on the
  released value). Emergency pause halts short minting too,
  never redeem; class supply counts the short claim at its
  current inverse value for the 5% insurance target. Honest
  limits: linear payoff with no rebalancing (round trip to
  entry restores entry value exactly), no funding on spot
  shorts (Phase 3 perp mechanism), caller-supplied prices,
  emulation only. 8 new Python tests (874 total). Next
  attackable: perps/funding in the emulated engine
  (section 8: 8-hour funding, leverage caps per
  DECISIONS.md section 3).
- Perps/funding in the emulated engine DONE 2026-12-16 (Mirror
  loop): `prototype/perps.py` implements section 8 under the
  DECISIONS.md section 3 caps (2x A/B, 1x C; above-cap refused)
  -- margin = notional x CR_target / leverage and liquidation
  at notional x CR_liquidation / leverage on entry notional
  (class A 2x US$ 10,000: US$ 9,000.00 margin, US$ 7,500.00
  level, inclusive; BTC -20% flat also triggers at US$ 7,200),
  keeper bonus 1.00% of notional, owner keeps the remainder,
  top-up rescues, negative margin cannot close voluntarily.
  Variation margin settles PnL between long/short margins pro
  rata on matched open interest only -- unmatched interest
  neither gains nor loses, no PnL is created from nothing,
  conservation exact in every test. Funding every 8 logical
  hours at the mark premium over the oracle on matched
  notional (mark +0.50%: longs pay shorts US$ 50.00 on
  US$ 10,000; discount reverses; early settlement refused),
  clamped to +/-1.00% per interval as a proposed emulation
  parameter, not an owner decision. A -95% gap draws the class
  sub-fund only (US$ 300 of a US$ 500 shortfall), residual
  US$ 200 haircut charged to the winning side; other classes
  untouched. Also fixed stale pre-decision caps: `simulate.py`
  section (f) and the Phase 3 line below still showed the old
  3x/2x draft. Honest limits: no order book/market maker for
  unmatched interest, no decided perp fee, caller prices,
  logical hours, launch gate unchanged (no perps before 6
  clean spot months). 18 new Python tests (892 total). Next
  attackable: forwards/options fully-collateralised emulation
  (section 8, Phase 4-5 design) or wiring perps into a long
  funding/liquidation run.
- Forwards/options fully-collateralised emulation DONE
  2026-12-16 (Mirror loop): `prototype/derivatives.py`
  implements section 8 Phase 4-5 -- 7/30/90-day cash-settled
  forwards (long posts units x forward price, short units x
  (cap - forward price)) and European cash-settled options
  (put writer units x strike, call writer units x
  (cap - strike), buyer pays an agreed premium up front, no
  pricing model invented). The settlement cap is a contract
  term both parties agree, because an uncapped short/call has
  no finite full collateral (the DLC payout-curve bound);
  uncapped calls and capped puts are refused. The locked qBTC
  pot splits in the exact USD payout fractions at expiry, so
  settlement needs no BTC price and no BTC path creates an
  insurance draw; the USD value received floats with BTC over
  the contract's life, stated as the honest converse. Worst
  cases exact (fix 0 / fix above cap wipe one side, never
  more than the pot), no early or double settlement. Honest
  limits: no DLC/CET construction, caller fix, no premium
  model, no secondary market, no decided fee, launch gates
  unchanged. 17 new Python tests (909 total). Next attackable:
  wiring perps into a long funding/liquidation run, or the
  Phase 2 success-criterion run extended with derivatives
  books.
- Perps wired into a long funding/liquidation run DONE
  2026-12-16 (Mirror loop): `prototype/perp_run.py` runs one
  matched long/short pair per wave symbol at the decided
  class cap (2x A/B, 1x C), US$ 100,000 a side, per-class
  sub-funds seeded at the 5% target, for 2,160 logical
  hours: seeded BTC/asset walks, scheduled BTC crashes
  (-20% h1000, -25% h1700, partial recoveries), hourly
  variation-margin settlement, funding every 8 hours at a
  seeded mark premium with two scheduled manipulated +3%
  mark prints, hourly keeper liquidation, passive owners
  (no top-ups) and a liquidated side replaced next hour by
  a new entrant at full margin, counted -- the book cannot
  look calm by emptying. Default run: 1,883 funding
  settlements, US$ 380,094 gross funding (net longs-pay
  -US$ 1,325), only the two manipulated prints hit the
  proposed +/-1% clamp, 17 liquidations and 17 reopenings,
  14 positions open at the end, no insurance draw, sub-funds
  untouched, conservation exact. Fault injections prove the
  other legs: a -30% BTC gap liquidates all 14 sides with
  no draw (margins stay positive), an mSPY +150% bucket
  gaps the short through zero, exhausts the class A
  sub-fund and haircuts the winning long, other classes
  untouched. Two premise findings fixed on the way: flooring
  bps moves on cheap assets biased prices down to a few
  cents until a 1-cent mark tick alone breached the funding
  clamp (round half up now), and unquantised BTC cent prices
  compounded exact-Fraction margin denominators without
  bound (BTC quantised to a US$ 10 grid, as phase2_run
  quantises oracle prices). Honest limits: seeded paths are
  not market data, same-hour liquidation (no keeper
  latency/gas), replacement entrants always arrive (a real
  post-crash book may stay one-sided), clamp proposed not
  decided, no decided perp fee so sub-funds only deplete,
  launch gate unchanged. 6 new Python tests (915 total).
  Next attackable: the Phase 2 success-criterion run
  extended with derivatives books.
- Forwards/options settled inside a long rolling run DONE
  2026-12-16 (Mirror loop): `prototype/derivative_run.py`
  runs 90 logical days over the seven wave symbols at
  US$ 100,000 a contract -- forwards at every tenor
  (7/30/90 days) plus 30-day European calls and puts,
  each settled at expiry and immediately rolled at the
  then-current price (cap twice inception price and a 2%
  premium are agreed-term emulation inputs, not decided
  parameters). Seeded walks with BTC -20% (day 42) and
  -25% (day 71): 154 settlements (112 forwards, 21 calls,
  21 puts), 126 rolls, no cap bound, no collateral poster
  wiped, conservation exact, premiums US$ 84,000. The
  BTC-float converse is numeric: settled pots worth
  US$ 26.6M at inception paid out about US$ 25.1M of USD
  value at settlement-day BTC prices, yet every pot split
  in full -- no shortfall for any fund to cover. Fault
  injections: an asset +150% gap binds the cap three
  times and wipes exactly the shorts/writers' own
  collateral; a -99.9% crash and a BTC -60% crash settle
  with conservation intact. Honest limits: seeded paths
  are not market data, rolls always find a counterparty,
  cap/premium are agreed terms, no DLC/CET construction,
  no decided fee, Phase 4-5 launch gates unchanged.
  7 new Python tests (922 total). Next attackable: the
  Phase 2 success-criterion run extended with derivatives
  books.
- Phase 2 success-criterion run extended with derivatives
  books DONE 2026-12-16 (Mirror loop):
  `prototype/criterion_run.py` composes the spot
  (`phase2_run.py`), perp (`perp_run.py`) and forward/option
  (`derivative_run.py`) books over the same 90-day /
  2,160-hour window shape and returns one extended verdict.
  Pass requires all of: the Phase 2 verdict itself passes
  (contiguous coverage, no depeg stretch, no spot draw) with
  chain conservation; the perp book ran the full window with
  zero insurance draw and zero haircut; the derivative book
  ran the full window (days x 24 = hours), conserves, and
  every opened contract is settled or still open (accounted).
  Any draw, haircut, accounting break or conservation
  failure fails with a named reason per book, even in a short
  window; a clean short window is incomplete, never a pass;
  a coverage mismatch between books is refused before
  anything runs. Derivative cap hits and wipeouts are
  reported but do not fail: that book is fully collateralised
  with no insurance fund by design, the cap is an agreed
  contract term, and a wipeout loses only the poster's own
  pot share. Default run passes: spot 15,117 swaps (3
  refused, 3 halts, 7 liquidations, worst deviation under
  11 bps, no draw), perps 1,883 funding settlements (2
  clamped, 17 liquidations/reopenings, no draw, no haircut),
  derivatives 161 contracts opened, 154 settled, 7 open,
  126 rolls, no cap bound; 24 liquidations in total, all
  three conservation checks exact. Fault injections prove
  each leg: spot shortfall and spot BTC gap fail, an mSPY
  +150% perp gap fails on draw plus haircut, and an mSPY
  +150% derivative gap binds the cap 4 times and wipes 4
  posters yet the full-window verdict still passes, cap hits
  named in the reasons. Honest limits: the books run on
  their own seeded streams with the same schedule shape, NOT
  one shared price path, and spot/perp sub-funds are separate
  emulations -- whether they share sub-funds in production
  is an open design question this run does not decide; perp
  and Phase 4-5 launch gates unchanged, nothing launches.
  9 new Python tests (933 total by test-loader count; the
  previous bullet's 922 understated the loader count by 2).
  Next attackable: one shared seeded price path feeding all
  three books, so cross-book loss correlation is modelled by
  the path and not only by the shared schedule.
- One shared seeded price path across all three books DONE
  2026-12-16 (Mirror loop): `prototype/price_path.py` --
  one deterministic hourly path (BTC/USD + per-symbol USD,
  exact integer cents, hours+1 marks, mark 0 at inception,
  seeded +/-25 bps walk with the scheduled corroborated
  stress: BTC -20% h1000 / +12% h1100 / -25% h1700 / +15%
  h1800, asset jumps mSPY +320 bps h10, mPETR4 -280 h720,
  mQQQ +350 h1440, mMXRF11 -300 h2000) generated once and
  fed to all three books, replacing the recorded limit that
  each book walked its own seeded stream. Spot and perp
  drivers accept `price_path=` and settle/reprice at hourly
  marks (spot AMM oracle = path asset/BTC ratio normalised
  to each pool's seeded ratio, so a BTC crash reprices every
  pool's qBTC oracle and recentres; halts remain
  uncorroborated bad prints corroborated back to the path);
  the derivative driver samples the hourly path at day
  marks (mark day x 24, intraday moves invisible to it).
  Standalone driver defaults are unchanged (own seeded
  streams, same numbers); the composed criterion run now
  generates the shared path from its seed by default (or
  takes an injected one), and a malformed or
  length/symbol-mismatched path is refused before any book
  runs. Per-book fault injections (`spot_btc_shock`,
  `perp_*_shock`, `derivative_*_shock`, `spot_shortfall`)
  transform only that book's copy of the path as a
  persistent level shift and still fail/pass their legs as
  before. Default composed run still passes on the shared
  path, with changed counts: spot 15,117 swaps (3 refused,
  3 halts, 11 liquidations, worst deviation 10.23 bps, no
  draw), perps 1,883 funding settlements (2 clamped, 23
  liquidations/reopenings, no draw, no haircut), derivatives
  161 opened / 154 settled / 7 open, 126 rolls, no cap
  bound; 34 liquidations in total, final BTC US$ 68,830 in
  every book, all conservation exact. A -60% BTC shock
  injected into the shared path itself moves all three
  books at once (spot draws, all 14 perp sides liquidate,
  derivative marks the same crashed BTC). Honest limits:
  seeded path is not market data, per-asset walks are
  independent (no factor model -- stress correlation comes
  only from scheduled crashes/jumps landing everywhere at
  once), perp funding premium and spot halts stay book/feed
  events, spot/perp sub-fund sharing across books remains
  an open design question not decided here, launch gates
  unchanged. 10 new Python tests (943 total).
- Factor/correlation model on the shared price path DONE
  2026-12-16 (Mirror loop): `prototype/price_path.py`
  hourly returns now decompose into one common market
  factor shared by BTC and every symbol (seeded uniform
  +/-20 bps draw per hour, per-series beta in integer
  hundredths: BTC 1.00, mSPY 0.60, mAAPL 0.75, mPETR4
  0.85, mVALE3 0.80, mMSFT 0.70, mQQQ 0.90, mMXRF11 0.15)
  plus per-series idiosyncratic noise (uniform +/-15 bps),
  composed as round-half-away(beta x factor +
  idiosyncratic) exact integer bps on integer cents,
  replacing the recorded independent-walk limit.
  Calibration keeps BTC hourly variance where the old
  +/-25 bps walk put it (220 vs 216.7 bps^2); measured on
  the default seed over 2,160 hours (scheduled hours
  skipped), mSPY/mQQQ hourly-return correlation is about
  0.46 against about 0.02 with the factor switched off,
  BTC/mQQQ about 0.59, sign agreement about 0.65 against
  0.50. Scheduled stress still replaces the affected
  series' move exactly (same hours/magnitudes, proven
  under +/-100 bps factor/idiosyncratic bounds), draws are
  consumed schedule-independently, `factor_bps=0` recovers
  independent walks and `idiosyncratic_bps=0` a pure
  factor path, malformed factor parameters (float/bool/
  out-of-range bounds or betas, missing/extra loadings,
  partial factor record) are refused, and the path records
  its factor parameters in `summary()`. Default composed
  criterion run still passes on the factored path, counts
  changed with the path: spot 15,117 swaps (3 refused, 3
  halts, 7 liquidations, worst deviation 10.27 bps, no
  draw), perps 1,883 funding settlements (2 clamped, 14
  liquidations/reopenings, no draw, no haircut),
  derivatives 161 opened / 154 settled / 7 open, 126
  rolls, no cap bound; 21 liquidations in total, final
  BTC US$ 85,620 in every book, all conservation exact.
  Honest limits: seeded emulation, not market data;
  single-factor simplification (one factor conflates the
  crypto and equity markets, constant betas assumed and
  ordered by cyclicality, not estimated, uniform draws
  with no volatility clustering or crash correlation
  regime, scheduled crashes land as exact replacements
  rather than factor shocks propagating through betas);
  spot/perp sub-fund sharing across books remains an open
  design question not decided here, launch gates
  unchanged. 6 new Python tests (949 total).
- Second factor (crypto + equity) on the shared price path
  DONE 2026-12-16 (Mirror loop): `prototype/price_path.py`
  hourly returns now decompose into two independent seeded
  factors, crypto and equity (uniform +/-22 bps each),
  plus per-series idiosyncratic noise (uniform +/-10 bps),
  composed as round-half-away(crypto_beta x crypto_factor
  + equity_beta x equity_factor + idiosyncratic) exact
  integer bps on integer cents. Assumed (crypto, equity)
  loadings in integer hundredths, illustrative and not
  estimated: BTC (1.00, 0.25), mSPY (0.10, 0.60), mAAPL
  (0.15, 0.75), mPETR4 (0.15, 0.85), mVALE3 (0.12, 0.80),
  mMSFT (0.12, 0.70), mQQQ (0.20, 0.90), mMXRF11 (0.03,
  0.15). Calibration keeps BTC hourly variance at about
  216 bps^2 (168.7 + 0.0625 x 168.7 + 36.7), against 220
  single-factor and 216.7 for the legacy +/-25 bps walk.
  This fixes the single factor's backwards ordering -- it
  conflated the crypto and equity markets: measured on
  the default seed over 2,160 hours (scheduled hours
  skipped), mSPY/mQQQ hourly-return correlation is 0.70
  against BTC/mQQQ 0.36 and -0.00 with both factors off,
  sign agreement 0.79 against 0.51, so equity-equity
  correlation now materially exceeds BTC-equity
  correlation and mMXRF11 is calmer. Pure-factor paths
  prove the loadings: crypto-only moves BTC far more than
  mSPY/mMXRF11, equity-only moves mQQQ more than BTC.
  Zeroing both factor bounds recovers independent walks,
  zeroing one factor plus idiosyncratic noise gives a
  pure single-factor path, draws are consumed
  schedule-independently (crypto, equity, BTC, then symbol
  order; prefix property preserved), scheduled BTC moves
  and asset jumps still replace the affected series
  exactly (proven under +/-100 bps bounds) while other
  series take their two-factor move, malformed parameters
  (float/bool/out-of-range bounds, missing/extra/scalar/
  wrong-length loadings, either beta beyond +/-3.00,
  partial factor record) are refused, and the path records
  both factor bounds and per-series loadings in
  `summary()`. Default composed criterion run still
  passes on the two-factor path, counts changed with the
  path: spot 15,117 swaps (3 refused, 3 halts, 12
  liquidations, worst deviation 10.03 bps, no draw),
  perps 1,883 funding settlements (2 clamped, 18
  liquidations/reopenings, no draw, no haircut),
  derivatives 161 opened / 154 settled / 7 open, 126
  rolls, no cap bound; 30 liquidations in total, final
  BTC US$ 73,960 in every book, all conservation exact.
  Honest limits: seeded emulation, not market data; two
  factors are still a simplification, loadings constant
  and assumed rather than estimated, uniform draws with
  no volatility clustering or crash-correlation regime,
  and scheduled crashes still land as exact replacements
  rather than factor shocks propagating through the
  loadings -- propagating a scheduled crypto crash
  through the small crypto loadings is the named next
  step, now well-posed; spot/perp sub-fund sharing across
  books remains an open design question not decided here,
  launch gates unchanged. 1 net new Python test (950
  total).
- Scheduled-crash propagation through crypto loadings
  DONE 2026-12-16 (Mirror loop): a scheduled BTC move on
  the shared path is now a crypto-factor shock -- BTC
  still lands exactly (-20% at hour 1000, +12% at 1100,
  -25% at 1700, +15% at 1800), and every asset takes an
  additive round-half-away(crypto_beta x scheduled_bps)
  on top of its ordinary two-factor plus idiosyncratic
  move that hour (mQQQ 0.20 takes an extra -400 bps in
  the -20% crash and +240 bps in the recovery; mSPY 0.10
  takes -200/+120; mMXRF11 0.03 takes -60/+36). Scheduled
  asset jumps stay exact and asset-specific (no
  propagation), a stated zero crypto loading takes no
  propagation, and draws remain schedule-independent.
  Default composed criterion run still passes, counts
  changed with the path: spot 15,117 swaps (3 refused, 3
  halts, 9 liquidations, worst deviation 10.03 bps, no
  draw), perps 1,883 funding settlements (2 clamped, 17
  liquidations/reopenings, no draw, no haircut),
  derivatives 161 opened / 154 settled / 7 open, 126
  rolls, no cap bound; 26 liquidations in total (was 30
  before propagation -- the asset dip in a BTC crash
  helps shorts and hurts longs, so the fall is a path
  effect, not a safety proof), final BTC US$ 73,960 in
  every book, all conservation exact. Honest limits:
  propagation is linear at constant assumed betas with
  no crash-regime amplification or volatility clustering;
  spot/perp sub-fund sharing remains an open design
  question, launch gates unchanged. 2 new Python tests
  (952 total).
- Post-crash volatility clustering on the shared path
  DONE 2026-12-16 (Mirror loop): a scheduled BTC crash
  (move <= -10%; -20% at hour 1000, -25% at 1700) now
  opens a two-step vol regime -- ordinary composed moves
  (two-factor plus idiosyncratic, every series) scale x2
  for the next 24 hours and x3/2 for the 24 after that,
  exact Fractions rounded half away from zero, largest
  scale wins if clusters overlap; scheduled moves, asset
  jumps and crash propagation are never scaled, and the
  +12%/+15% recoveries open no cluster. Default composed
  criterion run still passes, counts moved with the
  rougher path: spot 15,117 swaps (3 refused, 3 halts, 11
  liquidations, worst deviation about 10.03 bps, no
  draw), perps 1,883 funding settlements (2 clamped, 18
  liquidations/reopenings, no draw, no haircut),
  derivatives 154 settled / 7 open; 29 liquidations in
  total (was 26 without clustering -- the cluster bites,
  as intended), final BTC US$ 73,730 in every book, all
  conservation exact. Honest limits: a two-step assumed
  regime, not an estimated GARCH fit; loadings still
  constant with no crash-regime amplification of the
  betas themselves; spot/perp sub-fund sharing remains
  an open design question, launch gates unchanged. 1 new
  Python test (953 total).
- Crash-correlation amplification on the shared path
  DONE 2026-12-16 (Mirror loop): a scheduled BTC crash
  (move <= -10%) now propagates through an amplified
  crypto loading -- effective beta doubled, capped at
  |beta| 1.00 -- because correlations spike in a crash:
  mQQQ (calm 0.20, crash 0.40) takes -800 bps in the
  -20% crash (was -400 at the calm beta), mSPY
  (0.10 -> 0.20) -400, mMXRF11 (0.03 -> 0.06) -120, and
  the -25% crash passes -150 bps to mMXRF11. Recoveries
  and sub-crash scheduled moves propagate at the calm
  beta (+12% recovery still +240 bps to mQQQ): the
  regime is asymmetric, as crash correlation is, and a
  zero loading stays immune. Default composed criterion
  run still passes, counts moved with the path: spot
  15,117 swaps (3 refused, 3 halts, 8 liquidations,
  worst deviation about 10.03 bps, no draw), perps
  1,883 funding settlements (2 clamped, 16
  liquidations/reopenings, no draw, no haircut),
  derivatives 154 settled / 7 open; 24 liquidations in
  total (was 29 with clustering alone -- the deeper
  crash-hour asset fall helps shorts and hurts longs,
  a path effect, not a safety proof), final BTC
  US$ 73,730 in every book, all conservation exact.
  Honest limits: one assumed amplification step (x2,
  cap 1.00), not an estimated regime-switching fit; the
  equity loading and ordinary-hour factor loadings are
  not amplified; spot/perp sub-fund sharing remains an
  open design question, launch gates unchanged. No new
  Python test (953 total; propagation and criterion
  pins updated).
- Scheduled equity-crash propagation on the shared path
  DONE 2026-12-16 (Mirror loop): the named honest limit
  from the amplification round is closed -- a scheduled
  equity-factor shock now propagates through the equity
  loadings, symmetric to the BTC/crypto shock: an equity
  crash of -1000 bps (-10%, at the crash threshold) at
  hour 1300 and a +600 bps recovery at hour 1350 (assumed
  stress magnitudes, not market data; hours overlap
  neither the BTC schedule nor the asset jumps).
  Propagation is additive on top of each series' ordinary
  composed move for every series, BTC included, with the
  same crash amplification (effective equity beta x2,
  capped at |beta| 1.00) and calm beta on recovery: mSPY
  (0.60, capped at 1.00) and mQQQ (0.90, capped) each take
  -1000 bps in the crash, mMXRF11 (0.15 -> 0.30) -300,
  BTC (0.25 -> 0.50) -500; the recovery passes +360 bps
  to mSPY, +150 to BTC, +90 to mMXRF11. A zero equity
  loading stays immune, asset jumps still land exactly
  and take no propagation, BTC scheduled hours are
  unchanged, and the equity crash opens the same
  post-crash volatility cluster (x2 for 24h, x3/2 for the
  next 24h; the recovery opens none). Draws are still
  consumed schedule-independently. Default composed
  criterion run still passes, counts moved with the
  path: spot 15,117 swaps (3 refused, 3 halts, 7
  liquidations, worst deviation about 10.03 bps, no
  draw), perps 1,883 funding settlements (2 clamped, 19
  liquidations/reopenings, no draw, no haircut),
  derivatives 154 settled / 7 open; 26 liquidations in
  total (was 24 before the equity shock -- the equity
  crash bites the perp book harder than the spot book, a
  path effect, not a safety proof), final BTC
  US$ 72,110 in every book, all conservation exact.
  Honest limits: ordinary-hour factor loadings are still
  not amplified outside scheduled shocks; the equity
  schedule is one assumed stress step, not market data
  or an estimated regime-switching fit; spot/perp
  sub-fund sharing remains an open design question,
  launch gates unchanged. 2 new Python tests (955
  total).
- Post-crash cluster loading amplification on the shared
  path DONE 2026-12-16 (Mirror loop): the named honest
  limit from the equity-shock round is closed --
  correlation now stays elevated through the post-crash
  cluster, not only in the scheduled crash hour. On
  ordinary hours inside the cluster (no scheduled BTC
  or equity move that hour) both factor loadings of
  every series amplify x3/2 for the first 24h and x5/4
  for the next 24h (assumed parameters, not estimated;
  the excess over the calm loading halves at the second
  step, as the volatility excess does, and both sit
  below the crash hour's x2 peak), effective |beta|
  capped at 1.00: mSPY equity 0.60 -> 0.90 -> 0.75,
  mQQQ 0.90 caps at 1.00 in both steps, mMXRF11
  0.15 -> 0.225 -> 0.1875, BTC equity 0.25 -> 0.375 ->
  0.3125 (crypto already at cap), zero loading immune.
  The two cluster effects are distinct and both apply:
  loading amplification raises the common-factor share
  against idiosyncratic noise (correlation up, the
  idiosyncratic draw itself unamplified), then the
  existing volatility scale (x2, then x3/2) scales the
  whole composed move (volatility up) -- factor
  coefficient x3 then x15/8 against calm before cap and
  rounding, idiosyncratic only x2 then x3/2. Precedence
  is explicit: a scheduled crash or recovery hour takes
  no cluster amplification even inside an earlier
  cluster, so the crash hour keeps exactly its x2
  propagation rule with nothing stacked on it,
  recoveries and calm hours are unchanged, propagation
  and asset jumps are never cluster-amplified (jumps
  still land exactly), overlapping clusters take the
  largest multiplier, and draws are still consumed
  schedule-independently. Default composed criterion
  run still passes, counts moved with the path: spot
  15,117 swaps (3 refused, 3 halts, 8 liquidations,
  worst deviation about 10.03 bps, no draw), perps
  1,883 funding settlements (2 clamped, 19
  liquidations/reopenings, no draw, no haircut),
  derivatives 154 settled / 7 open; 27 liquidations in
  total (was 26 before cluster loading amplification --
  one more spot liquidation on the more correlated
  cluster path, a path effect, not a safety proof),
  final BTC US$ 72,230 in every book, all conservation
  exact. Honest limits: assumed two-step parameters,
  not an estimated regime-switching/GARCH fit; both
  factors amplify equally whichever factor crashed, and
  the 1.00 cap binds the high equity loadings in both
  steps, compressing their ordering; spot/perp sub-fund
  sharing remains an open design question, launch gates
  unchanged. 2 new Python tests (957 total).
- Factor-specific post-crash cluster loading amplification
  on the shared path DONE 2026-12-16 (Mirror loop): the
  named honest limit from the cluster round is closed --
  ordinary hours inside a post-crash cluster now amplify
  only the crashed factor's loading (x3/2 for the first
  24h, x5/4 for the next 24h, effective |beta| capped at
  1.00; assumed parameters, not estimated), while the
  other factor's loading stays at its calm value: in a
  BTC crash's cluster mQQQ crypto 0.20 -> 0.30 -> 0.25
  and mMXRF11 0.03 -> 0.045 -> 0.0375 with equity
  loadings calm, in an equity crash's cluster mSPY
  equity 0.60 -> 0.90 -> 0.75, mQQQ 0.90 capped at 1.00
  in both steps, BTC equity 0.25 -> 0.375 -> 0.3125 with
  crypto loadings calm, zero loading immune, sign
  preserved. If clusters from both factors overlap, each
  factor takes its own largest multiplier independently
  (crypto second window x5/4 with equity first window
  x3/2 at the same hour; never compounding within a
  factor -- the default schedules never overlap, so the
  overlap rule is exercised with stated test schedules).
  Precedence is unchanged: a scheduled crash or recovery
  hour takes no cluster amplification even inside an
  earlier cluster, propagation and asset jumps are never
  cluster-amplified (jumps still land exactly), the
  factor-blind volatility scale (x2, then x3/2, largest
  wins) is unchanged, and draws are still consumed
  schedule-independently. Default composed criterion run
  still passes, counts moved with the path: spot 15,117
  swaps (3 refused, 3 halts, 7 liquidations, worst
  deviation about 10.03 bps, no draw), perps 1,883
  funding settlements (2 clamped, 19
  liquidations/reopenings, no draw, no haircut),
  derivatives 154 settled / 7 open; 26 liquidations in
  total (was 27 when both factors amplified whichever
  crashed -- one fewer spot liquidation on the less
  correlated cluster path, a path effect, not a safety
  proof), final BTC US$ 72,220 in every book, all
  conservation exact. Honest limits: assumed two-step
  parameters, not an estimated regime-switching/GARCH
  fit; cross-factor spillover of the correlation
  elevation is now zero by assumption, and the 1.00 cap
  binds the high equity loadings in both steps of an
  equity cluster, compressing their ordering; spot/perp
  sub-fund sharing remains an open design question,
  launch gates unchanged. 2 new Python tests (959
  total).
- Partial cross-factor spillover of post-crash cluster loading
  amplification on the shared path DONE 2026-12-16 (Mirror
  loop): the named honest limit from the factor-specific
  round is closed -- ordinary hours inside a post-crash
  cluster now give the other factor half the crashed
  factor's excess: the crashed factor amplifies x3/2 for the
  first 24h and x5/4 for the next 24h, the other factor x5/4
  then x9/8, effective |beta| capped at 1.00; formally each
  factor's multiplier is max(own direct multiplier, 1 +
  (other factor's direct multiplier - 1) / 2). In a BTC
  crash's cluster the multipliers run (crypto x3/2, equity
  x5/4) then (x5/4, x9/8): mQQQ crypto 0.20 -> 0.30 -> 0.25
  with equity 0.90 capped at 1.00 in both windows on
  spillover alone, mSPY equity 0.60 -> 0.75 -> 0.675, BTC
  equity 0.25 -> 0.3125 -> 0.28125. In an equity crash's
  cluster they run (crypto x5/4, equity x3/2) then (x9/8,
  x5/4): mSPY equity 0.60 -> 0.90 -> 0.75 with crypto 0.10
  -> 0.125 -> 0.1125, mQQQ crypto 0.20 -> 0.25 -> 0.225 with
  equity capped at 1.00 in both steps, zero loading immune,
  sign preserved. If clusters from both factors overlap,
  each factor takes that maximum independently, never
  compounding (crypto second window with equity first window
  gives x5/4 / x3/2, the crypto direct step and the
  spillover coinciding; the default schedules never overlap,
  so the overlap rule is exercised with stated test
  schedules). Precedence is unchanged: a scheduled crash or
  recovery hour takes no cluster amplification at all, (1,
  1), even inside an earlier cluster, propagation and asset
  jumps are never cluster-amplified (jumps still land
  exactly), the factor-blind volatility scale (x2, then
  x3/2, largest wins) is unchanged, and draws are still
  consumed schedule-independently. Before cap and rounding,
  in a single-factor cluster the crashed factor's
  coefficient against calm is x3 then x15/8, the spillover-
  only other factor's x5/2 then x27/16, the idiosyncratic
  component's only the volatility scale. Default composed
  criterion run still passes, counts moved with the path:
  spot 15,117 swaps (3 refused, 3 halts, 8 liquidations,
  worst deviation about 10.03 bps, no draw), perps 1,883
  funding settlements (2 clamped, 19
  liquidations/reopenings, no draw, no haircut), derivatives
  154 settled / 7 open; 27 liquidations in total (was 26
  under zero spillover -- one more spot liquidation on the
  more correlated cluster path, a path effect, not a safety
  proof), final BTC US$ 72,230 in every book, all
  conservation exact. Honest limits: the half-excess
  spillover fraction is assumed, the same in both directions
  and both windows, not estimated and not an estimated
  regime-switching/GARCH fit; the 1.00 cap binds the high
  equity loadings in both steps of an equity cluster and on
  spillover alone in a BTC cluster, compressing their
  ordering; spot/perp sub-fund sharing remains an open
  design question, launch gates unchanged. 1 new Python test
  (960 total).
- Directionally asymmetric cross-factor spillover of
  post-crash cluster loading amplification on the shared
  path DONE 2026-12-16 (Mirror loop): the symmetric
  half-excess spillover is replaced by two assumed
  fractions averaging to 1/2, the same in both windows
  and not estimated -- an equity crash spills 2/3 of its
  excess into the crypto loading (a broad risk-off /
  liquidity shock, crypto a high-beta risk asset), a
  crypto crash spills 1/3 into the equity loading (the
  narrower, crypto-market-specific shock). The crashed
  factor still amplifies x3/2 for the first 24h and x5/4
  for the next 24h, effective |beta| capped at 1.00;
  formally the crypto multiplier is max(crypto direct,
  1 + (equity direct - 1) x 2/3) and the equity
  multiplier max(equity direct, 1 + (crypto direct - 1)
  x 1/3). In a BTC crash's cluster the multipliers run
  (crypto x3/2, equity x7/6) then (x5/4, x13/12): mQQQ
  crypto 0.20 -> 0.30 -> 0.25 with equity 0.90 capped at
  1.00 in the first window on spillover alone (1.05
  uncapped), then 0.975, mSPY equity 0.60 -> 0.70 ->
  0.65, BTC equity 0.25 -> 7/24 -> 13/48. In an equity
  crash's cluster they run (crypto x4/3, equity x3/2)
  then (x7/6, x5/4): mSPY equity 0.60 -> 0.90 -> 0.75
  with crypto 0.10 -> 2/15 -> 7/60, mQQQ crypto 0.20 ->
  4/15 -> 7/30 with equity capped at 1.00 in both steps,
  mMXRF11 crypto 0.03 -> 0.04 -> 0.035, zero loading
  immune, sign preserved. If clusters from both factors
  overlap, each factor takes that maximum independently,
  never compounding (crypto second window with equity
  first window gives crypto max(x5/4, x4/3) = x4/3, the
  equity spillover beating its own direct step, and
  equity max(x3/2, x13/12) = x3/2; the default schedules
  never overlap, so the overlap rule is exercised with
  stated test schedules). Precedence is unchanged: a
  scheduled crash or recovery hour takes no cluster
  amplification at all, (1, 1), even inside an earlier
  cluster, propagation and asset jumps are never
  cluster-amplified (jumps still land exactly), the
  factor-blind volatility scale (x2, then x3/2, largest
  wins) is unchanged, and draws are still consumed
  schedule-independently. Before cap and rounding, in a
  single-factor cluster the crashed factor's coefficient
  against calm is x3 then x15/8; the spillover-only
  other factor's is x7/3 then x13/8 in a BTC cluster and
  x8/3 then x7/4 in an equity cluster; the idiosyncratic
  component's is only the volatility scale. Default
  composed criterion run still passes, counts unchanged
  from the symmetric half-excess path: spot 15,117 swaps
  (3 refused, 3 halts, 8 liquidations, worst deviation
  about 10.03 bps, no draw), perps 1,883 funding
  settlements (2 clamped, 19 liquidations/reopenings, no
  draw, no haircut), derivatives 154 settled / 7 open;
  27 liquidations in total (the same 8/19 split as under
  symmetric spillover -- a path effect, not a safety
  proof), final BTC US$ 72,110 in every book, all
  conservation exact. Honest limits: the 2/3 and 1/3
  spillover fractions are assumed, not estimated and not
  an estimated regime-switching/GARCH fit; the 1.00 cap
  binds the high equity loadings in both steps of an
  equity cluster and in the first window of a BTC
  cluster on spillover alone, compressing their
  ordering; spot/perp sub-fund sharing remains an open
  design question, launch gates unchanged. 1 new Python
  test (961 total).
- Third post-crash cluster decay window on the shared
  path DONE 2026-12-16 (Mirror loop): the two-window
  cluster no longer returns abruptly to calm at hour
  crash+49. A third 24h window (ages 49-72) continues
  the same geometric excess-halving on both cluster
  effects: the volatility scale runs x2, then x3/2,
  then x5/4 (excess 1 -> 1/2 -> 1/4) and the crashed
  factor's direct loading multiplier x3/2, then x5/4,
  then x9/8 (excess 1/2 -> 1/4 -> 1/8), effective
  |beta| still capped at 1.00. The directionally
  asymmetric spillover fractions are unchanged (2/3
  equity-to-crypto, 1/3 crypto-to-equity, averaging to
  1/2, the same in all three windows), so in a BTC
  crash's cluster the multipliers run (crypto x3/2,
  equity x7/6), then (x5/4, x13/12), then (x9/8,
  x25/24) -- mQQQ crypto 0.20 -> 0.30 -> 0.25 ->
  0.225 with equity 0.90 capped at 1.00 in the first
  window on spillover alone (1.05 uncapped), then
  0.975, then 0.9375, mSPY equity 0.60 -> 0.70 ->
  0.65 -> 0.625, BTC equity 0.25 -> 7/24 -> 13/48 ->
  25/96 -- and in an equity crash's cluster (crypto
  x4/3, equity x3/2), then (x7/6, x5/4), then (x13/12,
  x9/8) -- mSPY equity 0.60 -> 0.90 -> 0.75 -> 0.675
  with crypto 0.10 -> 2/15 -> 7/60 -> 13/120, mQQQ
  crypto 0.20 -> 4/15 -> 7/30 -> 13/60 with equity
  capped at 1.00 in all three steps (1.35, 1.125 and
  1.0125 uncapped), mMXRF11 crypto 0.03 -> 0.04 ->
  0.035 -> 0.0325, zero loading immune, sign
  preserved. Overlap and precedence are unchanged:
  overlapping clusters take the maximum per factor and
  per volatility scale, never compounding (a factor in
  its third window against the other in its first
  still takes that maximum, so the first-window
  spillover can beat the third-window direct step); a
  scheduled crash or recovery hour takes no cluster
  loading amplification at all, (1, 1), even inside an
  earlier cluster, propagation and asset jumps are
  never cluster-amplified (jumps still land exactly),
  and draws are still consumed schedule-independently.
  The volatility scale keeps its existing rule with no
  scheduled-hour exemption -- it scales the ordinary
  composed component of every hour inside the cluster
  -- so the +600 bps equity recovery at hour 1350 (age
  50) now sits inside the third window: its ordinary
  component is vol-scaled x5/4 at calm loadings while
  its propagation stays the calm, unscaled rule.
  Before cap and rounding, in a single-factor cluster
  the crashed factor's coefficient against calm is x3,
  then x15/8, then x45/32; the spillover-only other
  factor's is x7/3, then x13/8, then x125/96 in a BTC
  cluster and x8/3, then x7/4, then x65/48 in an
  equity cluster; the idiosyncratic component's is
  only the volatility scale (x2, then x3/2, then
  x5/4). Default composed criterion run still passes,
  counts unchanged from the two-window path: spot
  15,117 swaps (3 refused, 3 halts, 8 liquidations,
  worst deviation about 10.03 bps, no draw), perps
  1,883 funding settlements (2 clamped, 19
  liquidations/reopenings, no draw, no haircut),
  derivatives 154 settled / 7 open; 27 liquidations in
  total (the same 8/19 split as under the two-window
  cluster -- a path effect, not a safety proof), final
  BTC US$ 72,380 in every book (was US$ 72,110), all
  conservation exact. Honest limits: the three decay
  steps and the 2/3 and 1/3 spillover fractions are
  assumed, not estimated and not an estimated
  regime-switching/GARCH fit; the 1.00 cap binds the
  high equity loadings in all three steps of an equity
  cluster and in the first window of a BTC cluster on
  spillover alone, compressing their ordering;
  spot/perp sub-fund sharing remains an open design
  question, launch gates unchanged. 2 new Python tests
  (963 total).
- Spot/perp insurance sub-fund sharing CLOSED 2026-12-16
  (Mirror loop, tribunal recorded in DECISIONS.md section 5):
  the open question carried by the criterion entries above is
  decided -- separate sub-funds per book and class, six in all
  (spot A/B/C at 5% of class supply, perp A/B/C at 5% of class
  open notional, matched interest counted once), no cross-draw
  in either direction, residual haircuts staying in the book
  and class that booked the loss. Numbers behind it: the perp
  fault injection (mSPY +150% in one bucket) leaves a
  ~US$ 60,448 shortfall on US$ 100,000 notional, exhausting the
  US$ 20,056 class A perp sub-fund and haircutting ~US$ 40,393;
  spot Class A at BTC -50% / asset +10% gaps to 81.8% CR, an
  18.2%-of-supply shortfall against a 5% fund -- so a shared
  fund's diversification is weakest exactly in the correlated
  tail, a combined target locks the same total as the separate
  pair, and sharing would let the Phase 4 leveraged book, with
  no decided fee stream to replenish draws, spend cover spot
  holders' fees built before perps existed. Capped cross-draw
  from overflow was weighed and rejected for v1.0: it can move
  at most the 2.5% of supply between the 5% target and the 7.5%
  overflow sweep, small against those tail shortfalls, for
  real coupling/audit cost; revisitable only after a decided
  perp fee and clean perp history, by a new decision. Coded in
  `prototype/decisions.py` (`INSURANCE_BOOKS`,
  `INSURANCE_SHARING`, `book_cap_raise_allowed` -- perp
  open-interest caps gated on the perp sub-fund holding 5% of
  the new cap, mirroring the spot seeding gate -- and
  `insurance_draw_from_subfunds`, which leaves every other
  sub-fund untouched however large the residual); WHITEPAPER.md
  sections 8/10.2 and the `criterion_run.py` framing updated --
  the emulations already ran separate, so no run counts change.
  Honest limits: the 5% perp target is the seeded emulation
  convention now adopted as the rule, not a measured optimum;
  no perp fee is decided, so how the perp sub-funds refill
  after a draw is still open; launch gates unchanged. 4 new
  Python tests (971 total).
- Perp sub-fund replenishment CLOSED 2026-12-16 (Mirror loop,
  tribunal recorded in DECISIONS.md section 5): the open
  question left by the separation above is decided -- a 0.05%
  fee on opening and on voluntary closing notional, each side
  paying its own, credited in full to that class's perp
  sub-fund (overflow above 7.5% of class open notional sweeps
  to the treasury split; liquidation exempt, the 1% keeper
  bonus already prices that exit; closing fee taken from
  released margin, capped by the margin that exists with the
  remainder forgiven and recorded, so exit is never blocked
  and the fee never creates a shortfall or a draw). The rate
  matches the AMM swap fee. Numbers: one full turnover of
  matched open interest credits 0.20% of that notional
  (US$ 200 on US$ 100,000), so a fully drawn 5% target
  refills in 25 turnovers at constant open interest.
  Rejected with reasons in DECISIONS.md: skimming funding
  (taxes the peg mechanism, zero when the peg is perfect), a
  flat 8-hour levy on open notional (charges passive holders
  for time, interacts with liquidation levels), confiscating
  liquidation surplus beyond the keeper bonus (the owner's
  margin), and a 50/50 treasury split (doubles refill to 50
  turnovers). Coded in `prototype/decisions.py`
  (`PERP_FEE_BPS`, `perp_fee_cents`,
  `perp_turnovers_to_refill`) and wired into
  `prototype/perps.py` (opening fee on top of margin, never
  counted toward it; the fault-injection run now shows the
  replacement opening fee refilling a drawn class A sub-fund,
  and untouched classes holding seed plus opening fees).
  Honest limits: 25 turnovers is a formula, not a schedule --
  turnover frequency is market behaviour and a quiet book may
  sit below target a long time, bounded meanwhile by the
  open-interest cap gate; launch gates unchanged. 3 new
  Python tests (974 total).
- Perp sub-fund overflow sweep wired (2026-12-16): the decided
  sweep above 7.5% of class open notional (DECISIONS.md
  section 5) existed only as a spot-supply helper, so perp fee
  income could grow a sub-fund unbounded. Now each
  opening/closing fee credit in `prototype/perps.py` sweeps
  that class's excess above 7.5% of its current matched open
  notional (matched interest counted once, at last known
  prices; opening position counts, closing position still
  counts) into a tracked treasury balance, exact Fraction
  qBTC, conservation including the treasury
  (`book_insurance_overflow_cents` in
  `prototype/decisions.py`; spot behaviour unchanged, ceiling
  floored to whole cents). Two guard rules, documented in code
  and DECISIONS.md: the sweep is capped at the class's
  cumulative credited fees less prior sweeps, so seeded
  principal is never swept (the first pair to open in a
  multi-symbol class cannot sweep seed posted for symbols not
  yet open -- visible in `perp_run.py`, whose class B sub-fund
  now ends the fault-injection run at 0.1005 qBTC after
  US$ 150 of fee-capped sweeps, treasury reported in the run
  summary); and zero matched open notional sweeps nothing, so
  a dormant book keeps its cover and cap seeding for
  reopening instead of being stripped by a zero ceiling.
  Seeding, liquidation, funding and price moves never trigger
  a sweep; a sweep never blocks opening, closing or
  liquidation. Honest limits: a permanently closed book
  strands its sub-fund until a wind-down rule is decided, and
  excess created by price moves alone sits until the next fee
  credit in that class; launch gates unchanged. 10 new Python
  tests (984 total).
- Perp sub-fund wind-down decided and wired (2026-12-16,
  tribunal 3-0 on the core, DECISIONS.md section 5): the
  stranded dormant sub-fund limit above is closed for the fee
  layer -- after 4,320 logical hours with no open position in
  the class, permissionless `wind_down` sweeps exactly the
  unconsumed fee layer to the treasury in qBTC (no price
  input), seeded principal stays for reopening (US$ 100,000
  matched / US$ 5,000 seed / 25 turnovers: sweeps US$ 2,500,
  leaves the seed supporting the same cap). The fee layer is
  now tracked explicitly and draws consume it before
  principal, fixing fees-minus-sweeps double-counting after a
  draw in both wind-down and the in-life overflow cap;
  seeders recorded prospectively (`seed_ledger`) for a future
  formal-closure return of principal, which dormancy alone
  never moves. Dissents (dust-position threshold, peak-
  notional reserve) and the unmodelled formal closure are
  recorded in DECISIONS.md. 3 new Python tests (987 total).
- Formal perp class closure modelled (2026-12-16, tribunal,
  DECISIONS.md section 5): closes the unmodelled-closure limit
  above -- `close_class` requires the same provable 4,320-hour
  dormancy as wind-down (live cover can never be stripped),
  sweeps the unconsumed fee layer to the treasury, and returns
  the remaining principal pro-rata to recorded seeders
  (US$ 3,000 + US$ 2,000 seed returns exactly that; a draw
  eating US$ 190.00 into US$ 400.00 principal leaves the
  US$ 300 recorded seeder US$ 157.50, losses shared by seed
  share, never made whole from another class). The legacy
  unrecorded share stays locked (no owner; sweeping it would
  pay operators for the book's death). Closure is terminal --
  a closed class refuses new opens and seed -- and idempotent.
  Honest limits: no emergency fast-close while live, and who
  may declare closure in a live system is undecided governance.
  3 new Python tests (990 total).
- Spot insurance overflow sweep wired (2026-12-16): the decided
  7.5%-of-class-supply sweep (DECISIONS.md section 5) existed
  only as a helper, so the spot engine's sub-fund could hoard
  fee income unbounded as supply shrank. Now each mint/redeem
  fee credit in `prototype/mirror_chain.py` sweeps the excess
  above 7.5% of current class supply (open debt at last known
  prices, opening mint counted) to the treasury, exact qBTC,
  conservation intact; churn literals: 76 mint/full-redeem
  cycles of US$ 10,000 credit US$ 760.00, of which US$ 5.00
  swept at the 76th mint and US$ 10.00 at the next, leaving the
  sub-fund at the US$ 750.00 ceiling. Zero class supply sweeps
  nothing (dormant-book guard as on the perp book); price moves
  alone never sweep. 2 new Python tests (992 total).
- Spot sub-fund wind-down and formal closure decided and wired
  (2026-12-16, DECISIONS.md section 5, mirroring the perp
  sequence): after 4,320 provably dormant hours (recorded
  logical hours; never-opened, live or hour-less-empty classes
  refused) permissionless `wind_down` in
  `prototype/mirror_chain.py` sweeps the whole remaining
  sub-fund to the treasury in qBTC -- the spot engine takes no
  seeded principal, so the balance is fee layer only and
  nothing owed to a seeder is taken; the class may reopen with
  its sub-fund restarting from zero under the seeding gate.
  `close_class` on the same proof sweeps identically and is
  terminal and idempotent (new mints refused permanently).
  Honest limits: slow cover rebuild on reopening (100x capped
  supply in mint volume to a 5% target), no emergency
  fast-close, closure governance undecided. 3 new Python tests
  (995 total).
- Emergency closure of a live class/symbol decided and wired
  (2026-12-16, tribunal 3-0 on the core, DECISIONS.md section
  5): closes the emergency fast-close / closure-governance
  limits above -- 9-of-11 operators, a qualifying trigger
  (`oracle_dead` / `asset_delisted` / `listing_fraud`) and an
  anchored evidence hash declare terminal settlement mode,
  symbol-scoped when the failure is the symbol's, class-wide
  otherwise. Mints/opens in scope halt permanently, perp
  funding halts, exits never halt, nothing is force-settled
  at a print; a class-wide declaration freezes the overflow
  sweep during runoff and refuses new seed, and an empty
  settlement book closes immediately instead of waiting
  4,320 dormant hours (spot literals: sub-fund at the
  US$ 750.00 ceiling, half redeemed, cover stays US$ 752.50
  where the unfrozen sweep would have taken US$ 377.50; perp:
  closing fees US$ 10.00 stay, principal US$ 3,000 + US$ 2,000
  returns at hour 11). 9-of-11, not the pause's 7: closure is
  irreversible, so it sits at the extend/resume bar.
  Honest limits: declaration irreversible, triggers are
  attestations, dust/lost-key tail still strands the
  sub-fund (dust-tail reserve is the next named slice),
  90-day oracle-staleness fallback and reversible 7-of-11
  asset halt recorded as dissents, not adopted. 6 new Python
  tests (1,001 total).
- Dust-tail reserve decided and wired (2026-12-16, tribunal
  adopting the emergency-closure dissent, DECISIONS.md section
  5): after 4,320 hours in class-wide settlement, aggregate
  remaining spot debt / perp gross notional at last known
  prices of at most US$ 1,000 closes formally retaining 100%
  of the tail in qBTC (closure BTC price, capped by the
  balance) claimable indefinitely -- only the excess
  distributes, dust exits never halt, draws pay from the
  reserve, and the unspent reserve releases when the book
  finally empties (spot literals: US$ 10 dust, 1,075-cent
  sub-fund, 1,000 retained / 75 swept, 1,000.5 released after
  the dust redeem; perp: US$ 800 gross dust against
  US$ 5,000 seed, US$ 800 retained, US$ 4,200 principal
  returned 60/40, then US$ 800 principal + US$ 0.40 fees
  released). Above the cap, before the wait, symbol-scoped
  only, or no recorded declaration hour: empty book still
  required. Honest limits: last-known-price tail measure and
  closure BTC print can understate (bounded by the cap and
  100% retention, not eliminated). 5 new Python tests
  (1,006 total).
- Reversible asset halt, stage one (2026-12-16, tribunal
  adopting the emergency-closure dissent, DECISIONS.md section
  5): 7-of-11 operators, a qualifying trigger and anchored
  evidence halt ONE symbol's spot mints / perp opens and perp
  funding for 72 logical hours while a 9-of-11 closure vote
  assembles -- tier-mates keep minting/opening, unlike the
  global pause, and redeem/close/top-up/liquidation never
  halt. The same 7-of-11 lifts it early, expiry is automatic,
  and at most two extensions with renewed evidence are allowed
  (216 hours per episode; a re-halt inside the 72-hour
  cooldown after expiry or a lift counts as an extension), so
  7 operators can never make a halt permanent: escalate to
  9-of-11 closure or let it lapse. Honest limits: triggers are
  attestations, and a mint call without a logical hour cannot
  prove expiry, so it fails closed for that symbol only.
  4 new Python tests (1,010 total).
- Oracle-staleness fallback decided and wired (2026-12-16,
  tribunal adopting the emergency-closure round's remaining
  recorded dissent, DECISIONS.md section 5): after 2,160
  logical hours with no verified oracle print recorded for a
  symbol, anyone may declare that symbol in staleness
  settlement -- spot mints, perp opens and perp funding halt,
  tier-mates keep going, exits never halt, nothing is
  force-settled or distributed, and a fresh verified print
  lifts it, so 90 days of oracle censorship cannot kill a
  class or move funds. Caller-supplied prices never reset
  the clock; no recorded print proves nothing; a fresh print
  never lifts 9-of-11 closure or a 7-of-11 halt (spot
  literals: print at hour 100, refused at 2,259, declared at
  2,260, lifted at 2,263). Honest limit: verified-print
  ingestion is modelled, attestation/freshness gates live in
  the oracle layer. 4 new Python tests (1,014 total).
- Listing adjudication decided and wired (2026-12-17, tribunal
  closing the open governance question the listing flow left,
  DECISIONS.md section 7 addendum): the 11 operators judge
  fraud/spam/good-faith, conflicted operators (bond contributor
  or challenger) recused with the ballot refused whole, and
  thresholds absolute of 11 so recusal never lowers the bar --
  fraud 9-of-11 (100% slash is irreversible confiscation, the
  closure bar), spam 7-of-11 (25% slash, the halt bar), both
  with anchored evidence. No verdict within 14 days of the
  challenge close defaults to no slash (lists if the diversity
  review is done, else good-faith no-list; failed challenge
  bonds pay the proposer), so silence delays a listing by at
  most 14 days and can never slash or trap a bond; an
  unchallenged proposal can still be slashed on anchored proof.
  Spot literals: 8 fraud votes pending, 9 confiscate the Class
  B US$ 1,000 bond; 7 spam votes slash US$ 250; day 121 default
  lists with US$ 360/US$ 240 paid and US$ 500 locked. Honest
  limit: votes are named inputs, not verified operator
  signatures. 6 new Python tests (1,020 total).
- Spot supply-cap seeding gate wired (2026-12-17): the decided
  per-class cap + 5% seeding gate (DECISIONS.md section 5) existed
  only as pure helpers (`supply_cap_raise_allowed` /
  `max_supported_cap_cents`), so the spot engine minted unbounded
  supply against an unseeded sub-fund. Now `MirrorChain` takes
  genesis per-class caps, mint (long and short) refuses one cent
  above the cap with state unchanged, `set_supply_cap` raises a
  finite cap only once the sub-fund holds 5% of the new cap
  (floored cents; 51 US$ 100,000 cycles credit US$ 5,100.00,
  seeding US$ 102,000 and not a cent more), cap removal refuses,
  and lowering/price appreciation grandfathers open positions with
  exits never blocked. Honest limits: genesis caps are deployment
  parameters and uncapped classes remain an explicit emulation
  choice for the stress runs. 7 new Python tests (1,027 total).
- Perp open-interest cap mirror wired (2026-12-17): the same
  gate now binds the perp book in `prototype/perps.py` -- genesis
  per-class caps on matched open interest counted once, opens
  that would grow matched interest above the cap refused with
  state unchanged (unmatched interest is judged when matched;
  grandfathered interest above a lowered or appreciated-over cap
  blocks only growth, never exits/top-ups), `set_oi_cap` raising
  a finite cap only once the class perp sub-fund holds 5% of the
  new cap (US$ 510.00 seeded supports US$ 10,200.00, not a cent
  more), cap removal refused. Honest limits unchanged: genesis
  caps are deployment parameters, uncapped classes an explicit
  emulation choice. 7 new Python tests, plus a settle-on-open fix the cap scenario exposed (opening at a new print now settles the existing book first, so a newcomer never shares prior variation margin; conservation regression test) -- 8 new tests (1,035 total).
- Spot circuit breaker wired (2026-12-17): the section 5.3
  breaker existed only in the AMM pool, so the spot engine
  minted at any print, however far from the last one. Now a
  mint (long or short) whose asset print moved strictly more
  than 10% from the symbol's last accepted mint print is
  refused with state unchanged unless the caller corroborates
  it (second independent source, 5-minute window elapsed, or
  an ex-date distribution drop, which section 5.4 says must
  never trip the breaker); exactly +/-10% mints, one cent
  beyond trips (reference US$ 500.00: 55,000 mints, 55,001
  refused, 45,000 mints, 44,999 refused). The reference moves
  only on an accepted mint, never on redeem/liquidation, so a
  dust exit at a manipulated print cannot reset it and unlock
  a large mint there; exits are never breaker-blocked and
  tier-mates are unaffected. Honest limits: window and
  corroboration are caller inputs as in `amm.py`, a symbol's
  first mint has no reference, the BTC/USD leg has no breaker
  here, and the perp book's mirror is the next named slice.
  6 new Python tests (1,041 total).
- Perp circuit breaker mirror wired (2026-12-17): the same
  section 5.3 breaker now binds the perp book in
  `prototype/perps.py` -- an open (long or short) whose print
  moved strictly more than 10% from the symbol's last accepted
  open print is refused with state unchanged unless corroborated
  (exactly +/-10% opens, one cent beyond trips, same US$ 500.00
  reference literals as spot). The check runs before
  settle-on-open, so a refused open cannot settle the existing
  book's variation margin at the suspect print -- a newcomer is
  not a lever on other people's margin. The reference moves
  only on an accepted open, never on close/liquidation/funding,
  so a dust exit at a manipulated print cannot reset it; exits
  are never breaker-blocked, tier-mates are unaffected, and a
  non-bool `corroborated` is refused rather than silently
  disabling the breaker. The long perp run's driver opens at
  verified hourly marks (5-minute window long elapsed) and now
  says so explicitly. Honest limits unchanged: window and
  corroboration are caller inputs, a symbol's first open has no
  reference, the BTC/USD leg has no breaker here, funding's
  mark premium keeps its own proposed clamp. 6 new Python
  tests (1,047 total).
- Spot BTC/USD circuit breaker wired (2026-12-17): the asset
  print is only half the mint price -- an inflated BTC/USD
  print shrinks the qBTC collateral a mint posts for the same
  USD debt, opening undercollateralised against the section 3
  target, and neither spot nor perp breaker judged that leg.
  Now a spot mint (long or short) whose BTC/USD print moved
  strictly more than 10% from the last accepted mint's BTC
  print (one global reference, not per symbol) is refused with
  state unchanged unless the caller corroborates the BTC leg
  itself (`btc_corroborated=True`); asset corroboration never
  corroborates the BTC leg and vice versa. Exactly +/-10%
  mints, one cent beyond trips (reference US$ 47,500.00:
  5,225,000 mints, 5,225,001 refused, 4,275,000 mints,
  4,274,999 refused). The reference moves only on an accepted
  mint, never on redeem/liquidation; exits are never
  breaker-blocked; non-bool corroboration inputs are refused.
  Honest limits: window/corroboration are caller inputs, the
  first mint has no reference, and the perp book's BTC leg is
  the next named slice. 6 new Python tests (1,053 total).
- Perp BTC/USD circuit breaker wired (2026-12-17): the spot
  book's BTC-leg breaker now binds the perp book too -- an open
  (long or short) whose BTC/USD print moved strictly more than
  10% from the last accepted open's BTC print (one global
  reference, not per symbol) is refused with state unchanged
  unless the caller corroborates the BTC leg itself
  (`btc_corroborated=True`); an inflated BTC print would
  otherwise shrink the qBTC margin and fee posted for the same
  USD margin requirement and open undermargined. Asset
  corroboration never corroborates the BTC leg and vice versa.
  Exactly +/-10% opens, one cent beyond trips (reference
  US$ 47,500.00: 5,225,000 opens, 5,225,001 refused, 4,275,000
  opens, 4,274,999 refused). The check runs before
  settle-on-open, so a refused open cannot convert the existing
  book's variation margin at the suspect BTC print; the
  reference moves only on an accepted open, never on
  close/liquidation/funding/settlement; exits are never
  breaker-blocked; non-bool corroboration inputs are refused.
  The long perp run's driver opens at verified hourly marks
  and now corroborates both legs explicitly. Honest limits:
  window/corroboration are caller inputs, the first open has
  no reference, funding's mark premium keeps its own proposed
  clamp. 6 new Python tests (1,059 total).
- Oracle-disagreement breaker wired (2026-12-17): section 5.3's
  second trigger bound neither book -- a mint/open could proceed
  on a print whose oracle reports disagreed by any amount. Now
  a spot mint or perp open reporting a spread above 1% on
  either leg (`oracle_spread_bps` / `btc_spread_bps` > 100;
  exactly 100 passes) is refused with state unchanged (perp:
  before settle-on-open), and corroboration never overrides it.
  Judge in `prototype/decisions.py`
  (`oracle_disagreement_tripped`); exits never halt. Honest
  limits: spread is a caller input (`None` = unreported); the
  third section 5.3 trigger (missing/delayed settlement fix) is
  the next named slice. 5 new Python tests (1,064 total).
- Settlement-fix breaker wired (2026-12-17): section 5.3's
  third and last trigger bound neither book -- a mint/open
  could proceed while the asset's settlement fix was missing
  or delayed past its publication window. Now a spot mint or
  perp open reporting the fix still unpublished beyond its
  declared window (`fix_delay_minutes` > `fix_window_minutes`;
  exactly at the window's end passes, one minute beyond
  refuses) is refused with state unchanged (perp: before
  settle-on-open), and corroboration never overrides it: a
  corroborated TWAP is not the fix settlement is written
  against. Judge in `prototype/decisions.py`
  (`settlement_fix_tripped`); the two inputs must be reported
  together or not at all; exits never halt. Honest limits:
  due time and window are caller inputs (both `None` =
  unreported), the window is per fix declared at listing --
  no universal constant invented -- and the halt-lifting rule
  (two consecutive clean rounds, ORACLE_SPEC section 5) is
  the next named slice. 5 new Python tests (1,069 total).
- Halt-lifting rule wired (2026-12-17): a tripped section 5.3
  trigger refused one mint/open and was forgotten -- the next
  clean-looking attempt proceeded, so the "halt" never halted
  anything beyond a single call. Now any of the three
  triggers (uncorroborated >10% move on either leg, >1%
  disagreement on either leg, fix beyond its window) latches
  a per-symbol halt in each emulated book: later mints/opens
  for that symbol are refused (perp: before settle-on-open)
  however clean they look, exits and tier-mates never halt.
  The halt lifts automatically after two consecutive clean
  oracle rounds reported to the book (`report_oracle_round`:
  spread strictly under 100 bps -- exactly 100 does not trip
  but is not clean -- with a second source corroborating; any
  non-clean round or fresh tripping attempt resets the count,
  mint/open attempts never count as rounds), or by a 7-of-11
  oracle vote (`lift_breaker_halt`) once the halt has lasted
  strictly more than 60 minutes (trip minute from the
  mint/open `minute` input, else `hour` x 60, else unknown
  and the vote fails closed). Judges in
  `prototype/decisions.py` (`breaker_halt_trip` /
  `breaker_halt_round` / `breaker_halt_vote_lift`);
  malformed inputs refuse without latching. Existing breaker
  tests that tripped then minted/opened now lift the halt
  first -- the semantics change is the slice. Honest limits:
  rounds, votes and the clock are caller inputs, each book
  latches separately, a BTC-leg trip latches the attempted
  symbol (the system-wide BTC halt, ORACLE_SPEC section 7, is
  not wired), and the AMM pool still unhalts on a single
  accepted oracle update -- the next named slice. 14 new
  Python tests (1,083 total).
- AMM halt-lifting wired (2026-12-17): the named slice
  above. Both pools (`prototype/amm.py`,
  `prototype/amm_ranges.py`, shared `BreakerHaltMixin`,
  judges in `prototype/decisions.py`) now latch the
  section 5.3 halt on an uncorroborated >10% oracle move
  (trigger / since-minute / clean-round record; trading
  and deposits stop, LP withdrawal never does) instead of
  unhalting on the next accepted update. Reading of
  ORACLE_SPEC.md section 5: the breaker halts trading, not
  oracle ingestion, so an accepted update while halted
  (corroborated or within 10%) moves the oracle price --
  and recentres the auto-centred pool -- but never lifts
  the halt and never counts as a clean round. Trading
  reopens only after two consecutive clean rounds
  (`report_oracle_round`: spread strictly under 100 bps,
  second source corroborating; exactly 100 bps and any
  dirty round reset the count, as does a fresh tripping
  move, which keeps the original start minute) or a
  7-of-11 vote (`lift_breaker_halt`) strictly more than
  60 minutes after the trip (exactly 60 refused; a halt
  latched without a clock input fails closed for the vote
  while clean rounds still lift it). Malformed inputs
  refuse as `AmmError` without mutating state. The tier
  router broadcasts round/vote inputs, the emulated
  testnet deployment passes them per symbol and reports
  the halt record in `status()`, and the Phase 2 driver
  lifts its scheduled halts with two modelled clean rounds
  the hour after corroboration (run numbers unchanged).
  Existing tests that expected a corroborated update to
  clear the halt were renamed and rewritten to the new
  regime. Honest limits: rounds, votes and the clock are
  caller inputs, each pool/tier latches separately, and
  only the price-move trigger reaches the pools (the
  disagreement and settlement-fix triggers bind the spot
  and perp books). 16 new Python tests (1,099 total).
- AMM disagreement + settlement-fix triggers wired
  (2026-12-17): the honest limit above. Both pools now
  take the books' trigger inputs on `update_oracle`
  (`oracle_spread_bps`, `fix_delay_minutes` /
  `fix_window_minutes`, shared judge path in
  `BreakerHaltMixin` reusing `decisions.py`): disagreement
  over 1% (exactly 100 bps passes) or a settlement fix
  still unpublished beyond its declared window (exactly
  at the window's end passes; the two fix inputs together
  or not at all) latches the pool's section 5.3 halt
  exactly as the uncorroborated >10% move does -- trading
  and deposits stop, LP withdrawal never does, the
  tripping print is not taken, corroboration overrides
  neither trigger. Trigger order matches the books
  (price move, disagreement, settlement fix; the first is
  recorded); a re-trip by any trigger resets the
  clean-round count and keeps the original trigger/start
  minute; malformed or half-reported inputs refuse as
  `AmmError` without latching or mutating, even beside a
  tripping price move. The tier router broadcasts the
  trigger inputs to every tier (malformed broadcast
  mutates no tier); the emulated testnet deployment
  passes them per symbol, so one asset's disagreement or
  missing fix halts that pool alone. Honest limits:
  spread, fix due time/window, rounds, votes and the
  clock are caller inputs (`None` = unreported), each
  pool/tier latches separately, and the system-wide BTC
  halt (ORACLE_SPEC section 7) is still not wired -- the
  next named slice. 12 new Python tests (1,111 total).
- System-wide BTC halt wired (ORACLE_SPEC section 7,
  2026-12-17): a BTC-leg trip in the emulated spot or perp
  book -- uncorroborated >10% BTC/USD move or BTC oracle
  disagreement over 1% -- now latches one system-wide halt
  instead of the attempted symbol, so minting/opening stops
  for every symbol in that book (the collateral/margin leg
  is common to all) while exits never halt. It lifts only
  on two consecutive clean BTC oracle rounds
  (`report_btc_oracle_round`; exactly 100 bps is not clean,
  a dirty round resets) or a 7-of-11 vote after more than
  1 hour (`lift_btc_breaker_halt`); symbol rounds never
  lift it and BTC rounds never lift a symbol halt. An
  attempt tripping both scopes latches both, each lifting
  independently -- previously only the first trigger's
  halt stood. Asset-leg disagreement and settlement-fix
  trips stay per symbol. Honest limits: rounds, votes and
  the clock are caller inputs, halts are per book (spot
  BTC halt does not halt the perp book; cross-book wiring
  is a launch integration), and the AMM pools take no
  BTC/USD leg input. 10 new Python tests (1,121 total).
- Cross-book systemic BTC halt wired (2026-12-17): the
  honest limit above. The system-wide BTC halt is now one
  shared state (`decisions.SystemicBtcHalt`): wiring the
  same instance into the spot and perp books (constructor
  `systemic_btc_halt=`, exposed as `book.systemic_btc_halt`)
  makes a BTC-leg trip in either book halt minting/opening
  in both, and clean BTC rounds or a 7-of-11 vote reported
  to either book lift it for both; transitions reuse the
  same judges, so the rules cannot drift between books.
  Symbol halts stay per book, unwired books keep a private
  halt, malformed wiring is refused by both constructors,
  and the shared state rejects asset-leg triggers. Honest
  limits: rounds, votes and the clock are caller inputs,
  and the AMM pools still take no BTC/USD leg input -- the
  next named slice. 8 new Python tests (1,129 total).
- AMM pools wired into the systemic BTC halt (ORACLE_SPEC
  section 7, 2026-12-17): the honest limit above. Both pool
  shapes take the books' BTC/USD leg inputs on
  `update_oracle` (`btc_usd_cents` against the pool's last
  accepted print, `btc_corroborated`, `btc_spread_bps`;
  exactly +10% and exactly 100 bps pass) and accept the
  shared `decisions.SystemicBtcHalt` in their constructors,
  so one state wired into pools, spot and perp halts
  trading, deposits, minting and opening together while
  exits never halt. An update tripping both scopes latches
  both, each lifting independently (symbol rounds never
  lift the BTC halt and vice versa); malformed BTC inputs
  refuse without latching or mutating, even beside a
  tripping asset move. The tier router broadcasts the BTC
  inputs and deduplicates BTC rounds/votes per shared state
  (one broadcast clean round is one round, never one per
  tier); the emulated testnet deployment owns one venue-wide
  state wired into every pool (the books' state may be
  passed in) and reports it in `status()`. Rollback in
  router/testnet restores the same shared halt object, not
  a deep copy that would decouple the pool. Honest limits:
  BTC prints, rounds, votes and the clock are caller inputs
  (`None` = unreported; the first reported print only sets
  the reference), and the Phase 2 driver does not yet feed
  a BTC leg or model a systemic-halt scenario -- the next
  named slice. 12 new Python tests (1,141 total).
- Phase 2 driver feeds the BTC leg + systemic-halt scenario
  (ORACLE_SPEC section 7, 2026-12-17): the honest limit
  above. Every pool oracle update in `phase2_run.py` now
  carries the hour's BTC/USD print -- the same print that
  reprices the modelled positions, corroborated for the
  scheduled -20%/-25% crashes, the `btc_shock` gap and
  shared-path moves, uncorroborated for the small walk --
  plus three scheduled uncorroborated +/-12% BTC bad
  prints (hours 42/1200/1950) that latch the shared halt
  in all seven pools for exactly one bucket: skipped flow
  is counted (21 pool-hours), the next hour's corroborated
  true print plus two clean BTC rounds lift it before
  flow, and a run ending inside the halted bucket reports
  `systemic_halted_at_end` instead of hiding it. The
  composed criterion run surfaces the same fields. Real
  flaw found and fixed at the root: a pool whose asset
  update was refused beside the corroborated +15% BTC
  recovery (hour 1800 symbol halt) kept its pre-recovery
  BTC reference, so the next true print latched the
  systemic halt for 149 buckets on a stale reference --
  now a BTC leg that did not itself trip advances the
  pool reference even when the asset price is refused
  (oracle ingestion does not halt with trading), while a
  tripping BTC leg is never accepted. Default run still
  passes: 15,096 swaps (21 skipped under the systemic
  halt), 3 refused, 7 liquidations, no draw, worst
  deviation 10.59 bps. Honest limits: prints, rounds and
  the clock remain modelled caller inputs; the spot/perp
  books keep their last-accepted-mint/open reference
  semantics (a refused mint does not advance it), so a
  caller there must corroborate the recovery print
  itself. 2 new Python tests (1,143 total).
- Listing proposal flow live on testnet: bond, 7-day challenge,
  oracle-diversity review (external-actor form; the emulated
  flow above is the v1.0 form).
- Success criterion: 3 months of testnet operation with no
  insurance-fund draw and no depeg >1% for >1 hour on any asset.

## Phase 3 — Audit + guarded mainnet

- 2 independent audits + formal verification of the collateral,
  liquidation and payout formulas.
- Supply cap US$ 100,000 equivalent per asset, in immutable code.
- Real BTC, real users, limited. mSPY + mAAPL + mPETR4 first.
- Perpetuals design frozen (funding every 8h, max 2x A/B, 1x C
  per DECISIONS.md section 3; emulated in `prototype/perps.py`),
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

## Hard mode v1.0 (2026-12-17, owner order)

- Closed ruler in `V1_RULER.md`: 20 named slices reachable with
  only us and code; calendar/world gates (30 clean days, audits,
  live operator set, adoption, mainnet) are post-v1.0 observation.
  Ruler closure 15/20; WP5 Signet round trips were already closed
  2026-12-15. This round closed slice 5 (qBTC wrap token engine,
  `prototype/qbtc_wrap.py`: mint 1:1 vs verified lock, no replay,
  fresh vault per lock, narrow 72h pause, 7-day forced exit,
  pro-rata haircut on backing loss, conservation; 25 tests),
  slice 17 (fresh adversarial pass found real critical flaws and
  they were fixed + reverified: partial redeem under 100% CR
  created qBTC -- now pro-rata, US$ 289.71 -> US$ 173.71 on the
  probe vector; perp winner could withdraw unbacked profit --
  insolvent counterparties liquidate first, US$ 479.80 ->
  US$ 409.80, unallocated haircut zero; symbol pins its class;
  exit prints no longer reprice supply/sweep/cap; atomicity and
  strict types; AMM deviation cap is protocol, insurance skim
  carries residue so slicing yields the same 80q; funding clock
  charges elapsed intervals), and slice 18 (hidden clients 6/7/4;
  RUNBOOK made copy-paste executable with a data-flow test,
  decisions marked decided, stale numbers fixed, quickstart).
  **18/20 closed (90%).** Open, honestly: slice 19 full suite
  (33/34 modules green, 946 of 1,200 tests; `test_ledger` 254
  exceeded its 600s chunk -- not a full pass) and slice 20
  consolidated report. No false 100%.
- Closure round (2026-12-17): slice 19 closed -- `test_ledger`
  254/254 in 62 class chunks with durable logs and the other 33
  modules reverified 946/946 (1,200/1,200 Python tests);
  acceptance from zero in a clean copy found and fixed a real
  quickstart defect (shock demo needs the Rust binary built
  first; cargo pinned to `prototype/`; Rust tests not re-run at
  closure). Slice 20 closed with `CONSOLIDATED_REPORT.md`.
  **20/20 on the closed ruler.** Mandatory label: 100% of
  design/engine/simulations on the closed ruler, NOT a product --
  adoption zero, no live rollup/operator set, real peg/stability
  unproven, L1 backing not quantum-protected, judged by
  post-v1.0 observation with pre-registered reopening triggers.
  Never real money or mainnet without a separate express decision.
