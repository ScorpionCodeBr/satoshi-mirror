# Phase 1 prototype — qBTC vault on Signet

Rust workspace for the Satoshi Mirror Phase 1 prototype
([PHASE1_PLAN.md](../PHASE1_PLAN.md)). Signet only, no real value,
no mainnet. The Python simulation (`../simulate.py`) stays the
reference implementation of the mint math; the Rust code must
reproduce it within 1 satoshi.

## Layout

| Path | What it is |
|---|---|
| `Cargo.toml` | Workspace (resolver 2) |
| `vault/` | `mirror-vault` crate: terms + MuSig2 funding |
| `vault/src/terms.rs` | `VaultTerms` — integer-satoshi mint math (WP2 step 1) + canonical `derive_vault_id` (domain-separated, every term + owner key + 16-byte nonce bound; byte-identical to `ledger.py`, golden-vector pinned in both languages) |
| `vault/src/musig.rs` | MuSig2 key aggregation for the Taproot 2-of-2 key (WP2 step 2, first slice) |
| `vault/src/taproot.rs` | BIP 341 output-key tweak + bech32m P2TR funding address (WP2 step 2, second slice) |
| `vault/src/release.rs` | Taproot key-path release spend: build the release transaction, BIP 341 sighash, two-party MuSig2 signing under the tweaked aggregate, witness attach (WP2 step 3); plus the timelocked refund builder (research/sota-dlc.md R3): full lock back, no redeem fee, timestamp locktime + sequence 0xFFFFFFFE, pre-signed before the lock broadcasts so a stalled operator cannot brick the 2-of-2 vault |
| `vault/src/p2wsh.rs` | P2WSH 2-of-2 ECDSA multisig vault variant (WP2b): witness script, bech32 funding address, BIP 143 sighash (computed two ways), ECDSA signing/verification, release spend (WP2b) |
| `vault/src/oracle.rs` | Single-oracle price attestation (WP3, first slice): canonical JSON payload, BIP 340 Schnorr over its SHA-256, freshness + dispersion gates, 1% corroboration check; threshold-ready for the Phase 2 FROST set |
| `vault/src/clawback.rs` | WP2c delay-plus-clawback chain (research/sota-quantum-custody.md R2): P2WSH staging output whose final 2-of-2 spend is BIP 68-delayed and whose clawback path a recovery key sweeps immediately; trigger/clawback/final pre-signed at vault creation, clawback carries a 330-sat 1-of-3 CPFP anchor; both legs chain-verified on Signet 2026-12-15 (details under Library decisions) |
| `vault/src/pqc.rs` | ML-DSA-65 hybrid mint/burn authorisation (WP2 step 4): keypair from a 32-byte seed, canonical mint/burn authorisation messages bound to the vault terms, sign/verify, pinned against a Wycheproof test vector |
| `vault/src/lib.rs` | Crate root |
| `ledger.py` | Phase 1 CLI + local ledger (WP4): lifecycle state machine PROPOSED -> LOCKED -> MINTED -> BURNED -> RELEASED (+ LIQUIDATED / DEFAULTED), pure-Python BIP 340 verification of oracle attestations before mint/liquidate, insurance-fund draw/haircut accounting, `lock-chain` chain-checked lock and `release-chain` chain-checked release via `signet.py`. Accounting only — never holds BTC; `release-broadcast` sends the pre-signed Signet release after local validation (see `signet.py`); mint and burn both require both hybrid halves verified (Schnorr in Python, ML-DSA-65 via `mldsa.py` -> Rust `mirror-mldsa` binary, fail-closed; the mint half was wired 2026-12-11 — before that an attestation alone minted) and the Schnorr signer must be the owner recorded at `propose`; duplicate vault ids are refused, never overwritten; a vault address already known to the ledger is refused at `propose` (fresh address per lock, enforced not just documented); funding is gated on a recorded pre-signed timelocked refund (`refund-record` before `lock-broadcast`/`lock-chain`, checked pre-POST; mint refuses a refund locktime less than 6h ahead at issuance) |
| `oracle_fetch.py` | Live official-close fetch + signing (WP3, second slice): Nasdaq historical-quote API corroborated against Yahoo Finance's unadjusted close for the identical session (Nasdaq print attested as-is, spread published as `confidence_bps`, nothing emitted on >1% disagreement or a missing session; Finnhub needs a key; Stooq is bot-walled/timing out), 16:00 ET observed-at (never fetch time), pure-Python BIP 340 signing pinned against test vector 0, verified through the ledger before emitting; oracle test key outside the repo, mode 0600. `oracle_fetch.py BTCUSD` emits the collateral leg: signed 5-minute TWAP from completed 1-minute candles of two public spot venues (Kraken VWAP + Coinbase closes, same window; mean attested, spread published as `confidence_bps`, nothing emitted on >1% disagreement), required by `ledger.py mint` to re-price the locked sats (refused at or below the inclusive 150% liquidation line, exact comparison); venue fetches refuse redirects and any answer whose final URL is not the pinned venue URL, so a print is never signed under a venue that did not serve it; the Kraken series must arrive under `XXBTZUSD` and a session/minute printed twice refuses in all four venue parsers, so row order never picks the attested price; and no venue row is skipped as malformed -- a skipped newest Nasdaq row attested the previous session as the latest, so every row must carry the venue's documented shape or the round refuses; venue bodies are read under a 1 MiB size cap and 60 s total deadline (live answers under 60 KB), so an unbounded or slow-dripped answer refuses before parsing, and invalid UTF-8 refuses instead of being replacement-decoded |
| `frost_oracle.py` | Emulated Phase 2 FROST threshold oracle (2026-12-15): trusted-dealer Shamir sharing 7-of-11 with Feldman VSS commitments, two-round signing (hiding + binding nonce commitments, binding factors, BIP 340 challenge with even-y adjustments), identifiable aborts, single-use sessions with fresh CSPRNG nonces; the aggregate is a plain 64-byte BIP 340 signature verified through `ledger.verify_attestation` pinned to the group x-only key. Emulation only -- trusted-dealer path retained for tests, superseded for key generation by `chilldkg.py`; liveness wrapper in `roast.py`; no transport, throwaway keys; limits recorded in the module docstring |
| `chilldkg.py` | Emulated ChillDKG-style distributed key generation (2026-12-15): each of 11 participants deals a degree-6 polynomial with Feldman commitments + Schnorr proof of possession (rogue-key defence), corrupt-share/bad-PoP/missing dealers disqualified by name, fewer than 7 qualified aborts rather than degrade, summed shares/commitments feed `frost_oracle.py` signing unchanged, transcript hash binds the qualified set. Emulation only -- simulated share delivery, no encryption/transport, no wire claim (drafts), throwaway keys |
| `roast.py` | Emulated ROAST coordinator (2026-12-15): turns FROST identifiable aborts into liveness -- every attempt is a fresh signing session (nonces never reused), silent/bad-share/aborting signers are excluded by name and replaced, succeeds whenever at least 7 honest responsive signers exist and fails closed otherwise, a signer's policy refusal aborts the whole request (no subset-shopping for a substituted attestation), attempts recorded in a hash-chained transcript. Emulation only -- synchronous in-process calls, no transport/timeouts/parallel sessions, per-request exclusion, throwaway keys |
| `reshare.py` | Emulated resharing / operator rotation (2026-12-15): a quorum of old signers deals its Lagrange-weighted contribution lambda_i*share_i to a new t'-of-n' set, each dealer's constant-term commitment publicly pinned to lambda_i*Y_i from the old Feldman commitments, faulty/silent dealers named, excluded and replaced by re-dealing with a fresh quorum, group key preserved exactly so the pinned oracle key survives rotation; same-parameter resharing is proactive refresh (old-epoch shares do not verify against new commitments). Emulation only -- simulated subshare delivery, abstract operator indices, throwaway keys |
| `auth_transport.py` | Emulated authenticated transport for the Phase 2 oracle set (2026-12-15): roster-pinned Schnorr identity keys, mutual handshake (ephemeral ECDH + both identity signatures binding roster hash, context, ids, roles, ephemerals), per-direction HKDF encrypt-then-MAC keys, sender identity derived from the handshake (frames carry no sender field), strict sequencing so replay/reorder/tamper/truncation/cross-session injection fail closed without advancing receiver state, adversarial relay (drop/duplicate/hold/tamper) for tests, and a ChillDKG share-delivery adapter proving DKG shares cross only authenticated peer channels before signing through `frost_oracle.py`. Emulation only -- in-process, not Noise/TLS/sockets, no wire claim, roster trust and operator selection are the operational layer, throwaway keys |
| `auth_reshare.py` | Emulated authenticated resharing delivery (2026-12-16): every resharing subshare crosses a mutually authenticated, roster-pinned channel from `auth_transport.py` (continuing operator's self-subshare crosses none), operator ids distinct from share indices (same numeric index in two epochs is not silently the same person; one operator cannot hold two shares of one epoch), payloads bound to session, dealer/recipient indices and a public-transcript hash including the dealing quorum, dealer faults named/excluded/re-dealt over fresh channels, transport faults abort with no output, group key preserved so rotation signs under the original pinned key. Emulation only -- in-process channels, public transcript a common view only with the bulletin board below, throwaway keys |
| `bulletin_board.py` | Emulated authenticated broadcast bulletin board (2026-12-16): append-only hash-chained entries signed by roster-pinned operator identities, binding roster hash/ceremony context, sequence, author, write-once slot, payload and previous hash; identical re-post idempotent, conflicting re-post refused as equivocation with both signed entries as roster-verifiable evidence, portable snapshots re-verified from the roster alone (contiguity, chain, pins, signatures, slot uniqueness), `check_common_view` requires gossiped snapshots prefix-compatible and names the fork sequence; wired into `auth_reshare.py` so each valid dealer's public transcript is posted before subshare delivery and recipients check against the board-derived hash (pre-posted conflicting transcript aborts, faulty dealer's invalid transcript never posted). Emulation only -- in-process, no consensus/replication/timestamps/deadlines, board can withhold or fork (fork detectable only via compared snapshots), throwaway keys |
| `dkg_board.py` | Emulated DKG transcripts on the bulletin board (2026-12-16): every dealer's public transcript (Feldman commitments + proof of possession) posted write-once before any share is delivered, recipients check shares against the hash derived from the board entry (never the dealer's in-memory contribution), conflicting pre-post aborts as roster-verifiable equivocation, bad-PoP/bad-share dealers still disqualified by name in finalisation with their faulty transcript auditable on the board, shape-malformed transcripts abort before any post. Commit-then-reveal rounds (`run_commit_reveal_dkg`): every dealer posts a salted roster-bound hash commitment first, reveals open only once all have committed, a reveal that does not open its commitment is refused before posting, early transcript aborts, conflicting pre-posted commitment is equivocation. Deadlines with identifiable abort (`DeadlinePolicy`/`abort_report`): emulated logical tick clock, late first commit/reveal refused naming the dealer, missing committers/non-revealers become culprits only after their deadline, faulty openings identifiable immediately, identical re-posts stay retries. Emulation only -- in-process board/channels, ticks are caller-supplied (entries carry no time), abort bias attributable not prevented (penalty/exclusion/robust DKG future), throwaway keys |
| `amm.py` | Emulated AMM pool (2026-12-16): oracle-centred concentrated liquidity as virtual reserves `(x + a)(y + b) = k` in exact integer/Fraction arithmetic, 0.05% swap fee split 80% LPs / 20% insurance accumulator, recentring preserves real reserves exactly and `k` within integer minor-unit rounding (exact-rational offsets compounded denominators until a long run's fractions ran to hundreds of digits) and refuses beyond the expressible range, 1% depeg guard (corrective arbitrage always allowed), section 5.3 circuit breaker latches a trading halt on any of its three triggers -- uncorroborated >10% oracle move, oracle disagreement over 1% (exactly 100 bps passes), settlement fix unpublished beyond its declared window (exactly at the window's end passes; corroboration overrides only the price move) -- never LP withdrawal lifted only by two consecutive clean oracle rounds (`report_oracle_round`) or a 7-of-11 vote after >1 hour (`lift_breaker_halt`) -- an accepted update moves the oracle but never lifts the halt, router quotes AMM vs the mint/redeem backstop with both quotes shown. Emulation only -- one pool, one shared range (no per-LP ranges/ticks), no rollup/MEV model, throwaway parameters |
| `amm_ranges.py` | Emulated per-LP AMM ranges (2026-12-16): LP-chosen concentrated-liquidity positions (Uniswap v3 shape) in exact Fraction arithmetic over sqrt price -- only in-range positions supply depth and earn the 80% LP fee share pro-rata by liquidity per swap step, out-of-range positions earn nothing and sit single-sided, boundary-to-boundary swaps with empty-gap jumps, fee tiers 1/5/30/100 bps (5 bps = documented 0.05% default) each fixing a tick-grid spacing (1/10/50/200 units of 1/10000 sqrt price; bounds must sit on the grid, `snap_down`/`snap_up` widen to it) with the same 80-20 insurance split / 1% depeg guard / section 5.3 breaker as `amm.py`, router-compatible, but a corroborated oracle move recentres nothing (ranges are the LPs' choice) -- the measurable counter-design to auto-recentring. Emulation only -- grid is linear in sqrt price, not v3's log grid (exact Fractions over irrational bounds), routing across tiers in `amm_router.py`, no rollup/MEV model, positions not transferable, throwaway amounts; which tier an asset launches at is not decided here |
| `amm_router.py` | Emulated multi-tier routing (2026-12-16): one `RangePool` per fee tier for a single symbol on one oracle price; `quote` compares every single pool, every pair split on a coarse fraction grid and an equal split across all live tiers without mutating state -- a leg is eligible only if its pool is unhalted, quotes, and passes the 1% depeg guard, so a split can route inside the guard where any single pool breaches it; winner is highest output (ties: fewer legs, lower fee, lower tiers), quote reports best single pool, split gain and each refused tier's reason; `swap` executes legs atomically at their quoted outputs with full rollback on any leg failure, `update_oracle` / `report_oracle_round` / `lift_breaker_halt` broadcast to all tiers (each tier's halt lifts on its own count). Emulation only -- coarse pair-split grid plus equal split, not a proven-optimal continuous allocation, no cross-asset routing (amm_testnet two-hop), no MEV/rollup model, throwaway amounts; which tiers an asset launches at is not decided here |
| `amm_testnet.py` | Emulated first-pools deployment (2026-12-16): registry deploying the roadmap's mSPY/qBTC, mAAPL/qBTC and mPETR4/qBTC pools atomically (exact launch set, all three or none) -- per-asset section 5.3 halt isolation (one bad feed never freezes the venue, LP withdrawal never halted, halt lifts only via clean rounds / 7-of-11 vote passed through per symbol), atomic two-hop mASSET->qBTC->mASSET routing with exact rollback and quote-by-execution on deep copies, one insurance sweep reporting per-symbol amounts plus the qBTC total (booked per-class, owner decision 2026-12-16), and logical-tick depeg measurement against the Phase 2 success criterion (no >1% stretch beyond the caller's tick budget; halted pools still observe, gaps break stretches, unobserved pools cannot pass). Wave-gated rollout to the first six (mVALE3/mMSFT/mQQQ only once the launch pools are seeded; mMXRF11 second wave only once all six are seeded; `waves()` reports deployed/seeded/live and the next wave owed, off-wave pools named). Emulation only -- no rollup/token contracts/public testnet/bug bounty, no MEV model, throwaway amounts |
| `listing.py` | Emulated listing proposal flow (2026-12-16): permissionless proposal gated on a public ticker/ISIN, at least 2 genuinely independent public price sources (two front-ends for one upstream feed are one source), public corporate-action data, 90-day average daily volume above the market threshold (US$ 1M/day equities/ETFs, R$ 500k/day B3) and no insider-only pricing; class-tiered bond escrow (DECISIONS.md section 7, crowdfundable, exact-cent pro-rata refunds: 50% on listing, 50% after 90 clean days; slash 100% fraud / 25% spam-incomplete / 0% good-faith), 7-day challenge window with a 10% challenger bond (returned if upheld, paid to the proposer if it fails), oracle-diversity review after the window and before any listing (annual re-check anchored), delisting review on 30 consecutive below-threshold days or loss of the second source (minting freezes, redemption never does), one live proposal per symbol, rejected symbols re-proposable. Emulation only -- logical day ticks, adjudication settled (DECISIONS.md section 7 addendum: 11 operators judge, conflicted recused, fraud 9-of-11 / spam 7-of-11 with anchored evidence, 14-day silence defaults to no slash; votes are named inputs, not verified signatures), source independence is over declared upstream feeds, no real bond or chain |
| `mirror_chain.py` | Emulated Mirror Chain mint/redeem + auto-liquidation (2026-12-16): mint locks target-CR collateral (A 180% / B 210% / C 250%), 0.10% fee split 50% class insurance sub-fund (per-class, owner decision 2026-12-16) / 50% treasury; partial redeem releases the redeemed value less fee (ratio only rises), full redeem releases all collateral less fee; top-up anytime; emergency pause halts minting only. Permissionless partial liquidation at/below the class line (inclusive): keeper burns x = (T*D - C) / (T - 1.01), receives 1.01x collateral, survivor restored to exactly target (BTC -25% flat: 135% -> 180%, no draw); full close when x meets the debt, gap below 100% is a modelled draw on that class's sub-fund only with residual class haircut (BTC -50% + asset +10% shock at 81.82% now produces its draw from the engine, not fault injection). Exact Fraction accounting, conservation proof in every test. section 5.3 breaker halts latch per symbol, and a BTC-leg trip latches the system-wide BTC halt (ORACLE_SPEC section 7) stopping minting for every symbol until two clean BTC rounds or a 7-of-11 vote after 1 hour, exits never halted; the halt state (`decisions.SystemicBtcHalt`) is shareable across books, so a trip in a wired perp book halts spot minting too. Emulation only -- no rollup/L1, caller-supplied prices, no keeper market; inverse-mint shorts (section 7.3) included, spot shorts pay no funding; insurance overflow above 7.5% of class supply sweeps to the treasury on each fee credit (zero supply sweeps nothing; after 4,320 provably dormant hours wind-down sweeps the fee-only sub-fund to the treasury and formal closure is terminal; 9-of-11 emergency closure declares terminal settlement, symbol- or class-scoped, exits never halted, sweep frozen class-wide, empty book closes immediately, DECISIONS.md section 5) |
| `phase2_run.py` | Emulated Phase 2 success-criterion run (2026-12-16): `Phase2Criterion` judges "3 months, no insurance-fund draw, no depeg >1% for >1 hour" over hourly buckets -- 3 months = 2,160 buckets stated as convention, >1 consecutive bucket above 100 bps fails (exactly 100 bps never counts), contiguous coverage required (a gap fails: unobserved time proves nothing), exact expected symbol set, any draw above zero fails, verdict pass/fail/incomplete with reasons. Deterministic seeded driver over all seven wave pools in `amm_testnet.py`: hourly exact-Fraction oracle walk, scheduled stress (corroborated few-percent jumps, uncorroborated +12% halts corroborated next hour and lifted by two clean oracle rounds, uncorroborated +/-12% BTC/USD bad prints latching the system-wide BTC halt in all seven pools for one bucket -- skipped flow counted -- lifted next hour by the corroborated true print plus two clean BTC rounds, oversized swaps refused by the depeg guard and counted; every oracle update carries the hour's BTC/USD leg, the same print that reprices the modelled positions), alternating-direction swaps sized by equal qBTC value, daily insurance sweep; default 2,160-hour run passes (15,096 swaps, 21 skipped under the three systemic halts, 3 refused, worst deviation 10.59 bps, no draw) in seconds, `shortfall=` fault injection records a modelled draw and fails the verdict. Emulation only -- logical hours, seeded oracle path not market data, no rollup/testnet/bug bounty, modelled mirror_chain positions repriced hourly with scheduled BTC crashes and keeper liquidation, so draws are engine-produced events (7 partial liquidations, 0 draws in the default run; `btc_shock=` gap injection fails the verdict), per-class insurance sub-funds (owner decision 2026-12-16), throwaway amounts |
| `perps.py` | Emulated Phase 3 perpetuals (2026-12-16): decided caps 2x A/B, 1x C (above-cap refused), margin = notional x CR_target / leverage, liquidation at notional x CR_liquidation / leverage on entry notional (A 2x US$ 10,000: US$ 9,000 margin, US$ 7,500 level inclusive, keeper bonus 1%), variation margin between long/short margins on matched open interest only (unmatched neither gains nor loses, no PnL from nothing), 8-hour funding at mark premium over oracle on matched notional clamped to +/-1% per interval (proposed emulation parameter, not decided; early settlement refused), gap draw on the class sub-fund only with residual haircut charged to the winning side, exact Fraction conservation. Emulation only -- no order book/market maker, decided 0.05% open/voluntary-close fee credited in full to the class perp sub-fund (liquidation exempt, closing fee capped by released margin) with overflow above 7.5% of matched open notional swept to the tracked treasury on each fee credit (capped at the explicitly tracked unconsumed fee layer -- draws consume it before principal -- so seeded principal is never swept; zero matched interest sweeps nothing, and after 4,320 dormant hours permissionless wind-down sweeps that fee layer only, seed staying for reopening; formal class closure on the same dormancy proof returns remaining principal pro-rata to recorded seeders, legacy unrecorded share locked, closed class terminal; 9-of-11 emergency closure mirrors the spot book, funding halted in scope, empty settlement book closes immediately), section 5.3 breaker halts latch per symbol, a BTC-leg trip latches the system-wide BTC halt (ORACLE_SPEC section 7) stopping opening for every symbol until two clean BTC rounds or a 7-of-11 vote after 1 hour, exits never halted; the halt state (`decisions.SystemicBtcHalt`) is shareable across books, so a trip in a wired spot book halts perp opening too, caller prices, logical hours, launch gate unchanged (6 clean spot months first) |
| `perp_run.py` | Emulated long perp run (2026-12-16): one matched long/short pair per wave symbol at the decided class cap, US$ 100,000 a side, per-class sub-funds seeded at the 5% target, 2,160 logical hours of seeded BTC/asset walks with scheduled crashes (-20%/-25%), hourly variation margin, 8-hour funding at a seeded mark premium with two manipulated +3% prints the proposed +/-1% clamp absorbs, hourly keeper liquidation of passive owners, liquidated sides replaced next hour and counted. Default: 1,883 funding settlements (US$ 380,094 gross), 17 liquidations/reopenings, no insurance draw, conservation exact; `btc_shock=`/`asset_shock=` fault injections prove the liquidation and draw/haircut paths. Emulation only -- seeded paths not market data, same-hour liquidation, replacement entrants always arrive (their opening fees visibly refill a drawn sub-fund), launch gate unchanged |
| `derivative_run.py` | Emulated long forward/option run (2026-12-16): per wave symbol at US$ 100,000 a contract, forwards at every tenor (7/30/90 days) plus 30-day European calls/puts, settled at expiry and rolled at the then-current price (2x cap and 2% premium are agreed-term emulation inputs, not decided parameters), 90 logical days of seeded walks with scheduled BTC crashes. Default: 154 settlements, 126 rolls, no cap bound, no poster wiped, conservation exact; `asset_shock=`/`btc_shock=` fault injections prove the cap/wipeout paths -- no insurance exists in this book to draw. Emulation only -- seeded paths not market data, rolls always find a counterparty, no DLC/CET construction, Phase 4-5 launch gates unchanged |
| `criterion_run.py` | Extended success-criterion judge (2026-12-16): composes the spot (`phase2_run.py`), perp (`perp_run.py`) and derivative (`derivative_run.py`) books over the same 90-day / 2,160-hour window shape into one verdict -- pass only if the Phase 2 spot verdict passes, perps draw no insurance and charge no haircut over the full window, derivatives account for every contract (settled or still open), and all three conservation checks are exact; any draw/haircut fails with a named reason per book even in a short window, a clean short window is incomplete, coverage mismatch between books is refused before anything runs. Derivative cap hits/wipeouts are reported but do not fail (agreed terms, no insurance fund by design). Default run passes (27 liquidations across spot+perps on the two-factor path with crash-amplified BTC/equity propagation and post-crash volatility/loading clustering with directionally asymmetric partial cross-factor spillover (equity crash spills 2/3 of its excess into crypto, crypto crash 1/3 into equity; assumed, averaging to 1/2), no draw anywhere). All three books run on ONE shared seeded price path (`price_path.py`): hourly marks for spot/perps, day-mark sampling for derivatives, so the same crash hits every book at the same price; per-book fault injections transform only that book's copy. Emulation only -- seeded path not market data, two-factor (crypto + equity) model with assumed loadings; spot/perp sub-funds separate in emulation and production alike (six sub-funds, no cross-draw, DECISIONS.md section 5); launch gates unchanged |
| `price_path.py` | Shared seeded hourly price path (2026-12-16): one deterministic path (BTC/USD + per-symbol USD, exact integer cents, hours+1 marks with mark 0 at inception) generated from a seed with the scheduled corroborated stress (BTC -20% h1000 / +12% h1100 / -25% h1700 / +15% h1800, four asset jumps), fed to spot/perp books hourly and sampled by the derivative book at day marks. Drivers accept it via `price_path=` (standalone defaults unchanged: own seeded streams); a malformed or length/symbol-mismatched path is refused before anything runs. `with_btc_shock`/`with_asset_shock` are persistent-level-shift fault-injection transforms. Hourly returns decompose into two independent common factors, crypto and equity (uniform +/-22 bps each, per-series (crypto, equity) loadings in integer hundredths: BTC (1.00, 0.25), equity assets 0.03-0.20 crypto / 0.15-0.90 equity, assumed) plus idiosyncratic noise (+/-10 bps), composed round-half-away in exact integer bps; scheduled stress replaces the affected series exactly; measured mSPY/mQQQ correlation 0.70 vs BTC/mQQQ 0.36 and about 0.00 with both factors off, so equity-equity correlation now exceeds BTC-equity correlation. Emulation only -- seeded model, not market data, two-factor simplification, loadings assumed not estimated, scheduled crashes still exact replacements (propagation through the crypto loadings is the named next step) |
| `decisions.py` | Decision-council parameters (DECISIONS.md, 2026-12-15/16) as pure functions/constants: class CR targets/liquidation lines (A 180/150, B 210/170, C 250/200), rollup, leverage caps (2x A/B, 1x C), gated launch waves, per-class per-book insurance sub-funds, circuit-breaker and halt-lifting rules, listing bond. Emulation/design only -- nothing moves real money or touches mainnet |
| `signet.py` | Signet lock/release verification + lock/release broadcast (WP4, slices 2a/2c/2d/2e/2f): checks both txs through a public Signet API (two canonical Esplora-shaped bases: mempool.space default, blockstream.info via `ledger.py --signet-api blockstream`; evidence `source` names the channel that answered) while the shared node is unsynced — confirmations derived from the tip, exactly one vault UTXO (split locks refused, not summed), value + script type (`v1_p2tr`/`v0_p2wsh`) checked; the release must spend that UTXO 1-in/1-out, pay the user, and decompose exactly (paid + capped on-chain fee = nominal release, redeem/miner fee split recorded), mainnet addresses refused; broadcast validates the raw signed Taproot release locally first; `validate_raw_refund_tx` applies the same offline checks to the pre-signed refund (full lock, exact agreed locktime, sequence 0xFFFFFFFE) (shape, lock UTXO, user script, fee decomposition, BIP 341 sighash signature check) and POSTs only to the exact canonical Signet API base (a suffix check let query/fragment spellings keep the request path on the mainnet `/api`, and `http://`, userinfo and `file://` bases passed; redirects are refused and a response from any other final URL is refused). Fetched evidence must also carry a Merkle inclusion proof folded locally to the block header root (proof-of-lock, slice 2f) and a raw-content binding: the raw transaction is fetched, parsed locally, its txid recomputed, and every JSON field the verifiers consume must match the bytes -- the Merkle proof alone binds only the txid, so fabricated JSON under a genuine confirmed txid could otherwise book as a lock that never paid the vault; which header is in the best chain, confirmation status and tip remain API-trusted and the evidence records its source; API bodies are read under an 8 MiB size cap and 40 s total deadline (broadcast echo 4 KiB), so an unbounded or slow-dripped answer refuses before any evidence is recorded; re-broadcasting the same signed tx is idempotent — Core's already-known HTTP 400 (`txn-already-in-mempool`, RPC -27 once confirmed) records the broadcast, while every other failure stays outcome-unknown with the node's reason in the report; the already-known search covers the whole capped error body (truncated at the cap, never refused whole), so a long proxy prefix cannot hide Core's answer |
| `derivatives.py` | Emulated Phase 4-5 forwards and options (WHITEPAPER.md section 8): DLC-shaped forwards (7/30/90 days) and cash-settled European options, fully collateralised at inception -- no margin calls, no liquidation, no insurance draw possible in this book; driven over long runs by `derivative_run.py`. Emulation only -- no DLC/CET construction, launch gates unchanged |
| `qbtc_wrap.py` | Emulated qBTC wrap engine: mint 1:1 against a verified L1 lock, burn authorising release, narrow emergency pause (DECISIONS.md section 6), forced exit; qBTC's own conservation law, which `mirror_chain.py` presupposed. Emulation only -- no rollup/L1, throwaway amounts |
| `mldsa.py` | ML-DSA-65 verification wiring for the ledger (WP4 slice 2b): canonical mint/burn digests (`mint-digest`/`burn-digest` CLI used by RUNBOOK.md) and verification delegated to the Rust `mirror-mldsa` binary, fail-closed -- no hand-rolled lattice verifier |
| `vault/src/bin/mirror-vault.rs` | Operator CLI (WP4/WP5): `pubkey` (compressed + x-only + Signet P2WPKH funding address) / `address` (aggregate + Taproot output key + Signet P2TR/P2WSH vault addresses) / `lock-sign` (1-input P2WPKH funding tx to the vault, BIP 143, change to the funding address, dust/insufficient UTXO refused) / `mint-sign` + `burn-sign` (Schnorr halves over the ledger's canonical mint/burn messages) / `release-sign` (two-party MuSig2 release tx, self-verified) / `p2wsh-release-sign` (WP2b variant: same argv/stdin/stdout shape, 2-of-2 ECDSA multisig spend, signatures in BIP 67 script order, self-verified) / `clawback-presign` (WP2c: pre-signs the trigger/clawback/final delay-plus-clawback chain at vault creation, user+HP+recovery secrets on stdin, recovery key must differ from both vault keys, whole chain self-verified from the witness bytes) / `refund-sign` (timelocked refund of the full lock, locktime at least 6h ahead, self-verified) / `seizure-sign` (cooperative disposition of a liquidated/defaulted lock, fixed outputs + residual, self-verified). Secrets on stdin only, fresh /dev/urandom nonce seeds per invocation, mainnet user address refused; never broadcasts — the ledger's `lock-broadcast` / `release-broadcast` re-validate before sending |
| `vault/src/bin/mirror-mldsa.rs` | ML-DSA-65 CLI: `pubkey` (verifying key from a 32-byte seed on stdin) / `sign` (seed + message hex on stdin, signature hex on stdout); secrets on stdin only |
| `wp2c_final_watcher.py` | WP2c final-leg watcher: validates the presigned final spend offline, waits until the tip reaches trigger block + delay - 1, broadcasts through the checked path and polls to confirmation, writing `<state>.final-result.json`; network failure retried with capped backoff, a staging output spent by anyone else (clawback won) aborts the watch. Used in RUNBOOK.md section 2 |
| `RUNBOOK.md` | WP7 operator runbook: prerequisites, fresh keys per vault, the full mSPY/mAAPL mint/burn sequence with expected amounts, WP6 demo, known limitations, Phase 2 handover; WP5 acceptance done 2026-12-15 (txid table filled, both round trips RELEASED), every command drift-checked by `tests/test_runbook.py` |
| `wp6_shock_demo.py` | WP6 simultaneous-shock demo: US$ 10,000 mSPY at 200%, fund at the 5% target, BTC −50% + mSPY +10% → CR 90.91%, fund draw + recorded haircut, DEFAULTED; prints ledger status before/after (test keys, crafted attestations, no Signet) |

WP3 is complete (live Nasdaq closes fetched, signed, and verified
11 Dec 2026: 10 Dec mSPY US$ 703.50, mAAPL US$ 341.43). Lock broadcast is built (WP4 slice 2e, `lock-broadcast [--dry-run]` — local funding-tx validation, Signet API only, ledger stays PROPOSED until `lock-chain` confirms the same txid). Release
broadcast is built (WP4 slice 2d, `release-broadcast [--dry-run]`
— local raw-tx validation incl. BIP 341 signature check, Signet
API only, ledger stays BURNED until `release-chain` confirms the
same txid; ML-DSA-65 verification wiring is built,
WP4 slice 2b — `mldsa.py` + `vault/src/bin/mirror-mldsa.rs`; the
lock-confirmation check via the public Signet API
is built, `signet.py`, verified against the live tip 334,714 and a
real P2TR output in that block on 11 Dec 2026). Broadcast is no
longer gated on anything: the wallets were funded 2026-12-14
and both WP5 round trips (lock, hybrid-authorised mint/burn,
release) completed on Signet 2026-12-15 — see "Signet wallets"
below and RUNBOOK.md section 6.

## Run

Quickstart (from the repo root): `python3 simulate.py` (the
math reference, seconds, stdlib only), then the WP6 shock demo
`python3 prototype/wp6_shock_demo.py` (no Signet needed, but it
verifies a real ML-DSA-65 authorisation, so first build the Rust
helper: `(cd prototype && cargo build --bin mirror-mldsa)`), and
the operator sequence in [RUNBOOK.md](RUNBOOK.md). Verify (the
cargo commands run in `prototype/`, where `Cargo.toml` lives):

```bash
cd prototype
cargo test            # 72 tests, all passing
cargo clippy --all-targets
cargo fmt --check
cd .. && python3 simulate.py
# Smoke subset (about a minute or less):
python3 -m unittest tests.test_runbook tests.test_simulate
# Full Python suite (over a thousand tests, SLOW — allow tens
# of minutes on a loaded machine):
python3 -m unittest discover -s tests
```

## Library decisions

- **MuSig2: `musig2` 0.4, not `secp256k1`'s `musig` feature.**
  `secp256k1` 0.29/0.30/0.31 no longer ship a `musig` feature — the
  MuSig2 module was removed upstream — so the vault uses the
  standalone `musig2` crate (BIP 327, wrapping `secp256k1` 0.31).
  Verified 2026-12-10: it downloads and builds from crates.io on
  this machine, and aggregates deterministically.
- **Key order is canonicalised in our wrapper, not assumed.**
  `musig2`'s `KeyAggContext` does *not* sort its inputs — the same
  two keys in opposite order aggregate to different keys. Since
  both vault parties must derive the same funding address,
  `aggregate_keys` sorts the keys by compressed serialization
  before aggregating (BIP 327 key sorting), and the test pins
  order-independence. It also rejects an empty key set itself,
  because the crate panics on one instead of returning an error.
- **Money math is integer-only.** `lock_sats` uses `u128`
  intermediates and rounds half up; the canonical US$ 10,000 mint
  at 180% is 37,894,737 sats, the US$ 10 demo mint 37,895 sats —
  exactly the `simulate.py` section (i) figures. `VaultTerms`
  rejects a collateral ratio at or below the 150% liquidation
  line, a zero mint, a zero BTC price, and a non-compressed key.
- **Taproot: `bitcoin` 0.32, evaluated 2026-12-10.** The crate
  builds and its `TaprootSpendInfo` reproduces the BIP 341 wallet
  test vector exactly (key-path-only case: internal key
  `d6889cb0…a961d` → tweak `b86e7be8…c6c70` → output key
  `53a1f6e4…da343`, mainnet address
  `bc1p2wsldez5mud2yam29q22wgfh9439spgduvct83k3pm50fcxa5dps59h4z5`).
  Finding: `bitcoin` 0.32 pins `secp256k1` 0.29 while `musig2`
  0.4 wraps `secp256k1` 0.31, so the two secp types are not
  interchangeable — the boundary conversion in
  `taproot::to_untweaked` goes through the 32-byte x-only
  serialization (same bytes in both versions; 0.29 parses with
  `from_slice`, 0.31 with `from_byte_array`). The tweak is also
  computed manually (tagged hash `TapTweak` + `secp256k1`
  tweak-add) and the tests require both implementations to agree
  with each other and with the BIP 341 vector. `funding_address`
  returns a bech32m P2TR address — `tb1p…` on Signet (62 chars),
  same witness program on every network, only the hrp changes.
- **Release spend: the MuSig2 context is Taproot-tweaked, not the raw aggregate.**
  `release::tweaked_key_agg_ctx` applies the TapTweak as an x-only tweak
  (`KeyAggContext::with_tweak(tweak, true)`), so the signing context's
  aggregate *is* the Taproot output key — the tests pin it equal to
  `taproot::taproot_output_key` — and the crate adjusts each signer's
  secret share for the tweak internally. The resulting Schnorr signature
  verifies against the output key and fails against the untweaked
  aggregate, so the tweak binds the spend to the vault output.
- **The release fee is measured on the signed shape.** A 1-in/1-out
  P2TR key-path spend is 111 vB (94 vB unsigned — the witness is
  attached after signing), so the demo release at 10 sat/vB pays
  1,110 sats on top of the 10 bps redeem fee: 37,895 locked →
  37,857 after the redeem fee → **36,747 to the user**. The
  canonical US$ 10,000 release is 37,856,842 − 1,110 = **37,855,732 sats**.
  The fee is computed from the real vsize with a 64-byte placeholder
  witness; a fee that would consume the release is rejected.
- **The sighash binds the release.** `release::release_sighash` is the
  BIP 341 key-spend sighash over the vault prevout and the release
  outputs; the tests pin that changing the output by 1 satoshi changes
  the sighash and invalidates the signature.
- **P2WSH variant (WP2b): SegWit v0 has no Schnorr.** `OP_CHECKSIG`
  in a P2WSH witness script verifies ECDSA only — a 64-byte MuSig2
  Schnorr signature would fail consensus, because BIP 340 Schnorr is
  valid only in Taproot (v1) contexts. So the P2WSH vault is a plain
  2-of-2 ECDSA multisig, `OP_2 <pk1> <pk2> OP_2 OP_CHECKMULTISIG`
  (71-byte witness script, keys BIP 67 sorted), not a MuSig2 vault.
  The lock math is identical — the same 37,895 sats for the US$ 10
  demo mint — and the address hides both keys: the scriptPubKey is
  `OP_0 ‖ sha256(script)` and the tests pin that neither key appears
  in it, while the Taproot scriptPubKey embeds its output key
  directly. The BIP 143 sighash is computed two ways (the `bitcoin`
  crate and a manual implementation) and the tests require them to
  agree. Measured cost of the switch, at 10 sat/vB:

  | | Taproot vault | P2WSH vault | Difference |
  |---|---|---|---|
  | Signed release size | 111 vB | 149–150 vB | +38–39 vB |
  | On-chain fee | 1,110 sats | 1,500 sats | +390 sats |
  | Demo release to user | 36,747 sats | 36,357 sats | −390 sats |
  | Canonical release to user | 37,855,732 sats | 37,855,342 sats | −390 sats |

  The fee is measured at the 72-byte DER ceiling (real low-S
  signatures are 70–72 bytes), so the charged fee never
  underestimates the real one; the signed spend is 149–150 vB. The
  witness is `[dummy, sig1, sig2, script]` — the dummy is the empty
  item `OP_CHECKMULTISIG` pops by mistake. The remaining hole is
  stated plainly: at spend time the keys appear in the mempool, so
  hiding buys time, not immunity — the delay-plus-clawback path
  (`research/sota-quantum-custody.md` R2) is the answer to that race,
  not this variant. That path is now built offline (WP2c,
  `vault/src/clawback.rs`): a withdrawal triggers into a staging
  output whose final 2-of-2 path is BIP 68-delayed and whose
  clawback path a recovery key can sweep immediately, with
  trigger, clawback and final transactions pre-signed at vault
  creation. Measured at 10 sat/vB on the 37,895-sat demo vault:
  trigger 150 vB, clawback 173 vB (including its 330-sat
  1-of-3 CPFP anchor output, so any holder can fee-bump a
  stuck clawback before the delay runs out), final 149 vB. Since
  2026-12-15 it is presignable from the operator CLI
  (`mirror-vault clawback-presign`, user+HP+recovery secrets on
  stdin) and broadcastable through the checked
  `signet.broadcast_clawback_trigger_tx` /
  `signet.broadcast_staging_spend_tx` paths. Its on-Signet
  acceptance clawback leg closed 2026-12-15 (12,000 sats
  locked, 0c0a740f..., block 335322; trigger da0647bb... paid
  11,700 to staging, clawback 1797a42c... paid 11,440 to
  recovery, both block 335323 at a 6-block test delay); the
  final leg's trigger confirmed the same block (e4e454b1...)
  and its presigned final (2d76d272..., pays 11,402) closes
  the acceptance once the delay elapses and it confirms. The
  delay length and watcher duty remain the project owner's
  decisions. The P2WSH variant is built and verified offline
  and, since 2026-12-15, signable from the operator CLI:
  `mirror-vault p2wsh-release-sign <lock_txid> <vout> <locked_sats>
  <user_signet_address> <fee_rate_sat_vb>` mirrors `release-sign`
  (two secret hex lines on stdin; stdout raw_tx_hex, txid,
  paid_sats, onchain_fee_sats), signing with both ECDSA keys in
  BIP 67 script order and self-verifying the finished witness
  before emitting. Its on-Signet fund/release round trip closed
  2026-12-15 (20,000 sats locked, e689355a...; 19,290 paid back,
  494b4822...; both confirmed in block 335295) through
  `signet.broadcast_p2wsh_release_tx`, which judges the exact
  [dummy, sig, sig, script] witness and ECDSA-verifies both
  signatures over BIP 143 before the checked POST. The ledger
  still books Taproot vaults only, and making P2WSH the default
  vault is the project owner's decision (R1 in the same memo),
  not taken here.
- **ML-DSA-65 hybrid authorisation (WP2 step 4): the RustCrypto
  `ml-dsa` 0.1.3 crate is the implementation, pinned against an
  independent standard vector set.** The crate was already declared
  as a dependency (which is why earlier runs reported an
  unused-dependency warning) and is now used: `PqcKeypair` wraps
  `SigningKey<MlDsa65>`, built from a 32-byte seed by FIPS 204
  Algorithm 6 keygen — the seed is the whole portable secret, so the
  CLI stores 32 bytes and rebuilds the keypair from them. Keygen and
  deterministic signing reproduce the Wycheproof vector exactly
  (`mldsa_65_sign_seed_test.json`, group 0, tcId 1, fetched
  2026-12-11: seed `2a`×32 → public key `f5408337…` → signature
  `69da5aec…` over `"Hello world"`, empty context). FIPS 204 sizes
  are pinned in tests: public key 1,952 bytes, signature 3,309
  bytes. The signed message is the SHA-256 digest of a canonical
  encoding of the vault terms (domain separator + vault id + asset
  length + asset + minted value + collateral ratio + BTC price +
  lock + created time), so one signature binds every term field —
  the tests pin that changing any single field (asset, value, ratio,
  price, timestamp) invalidates the signature, and that a mint
  signature is not a burn authorisation. The burn message binds the
  vault id and the release amount; it deliberately does not bind the
  release destination, which is bound by the Schnorr signature over
  the BIP 341 sighash of the release transaction (`release.rs`).
  Signing is deterministic (empty context), so the same key and
  message always give the same signature — reproducible and
  auditable. Invalid encodings are rejected at decode (all-0xFF
  fails on out-of-range coefficients, all-zero on a malformed hint).
  Two honest limits, stated in the module docs: the `signature`
  traits come through `ml_dsa::signature` (the `signature` crate is
  not a direct dependency), and the ML-DSA-65 half is generated and
  verified off-chain in Phase 1 — no L1 spend can verify it until
  Bitcoin adopts a post-quantum signature opcode; the rollup
  verifies it in Phase 2. The demo mint authorises end to end:
  US$ 10 mSPY, 37,895 sats locked, 37,857 released, mint and burn
  signatures both verify.

- **Oracle attestation (WP3, first slice): the format is
  threshold-ready, and the oracle does not decide liquidations.**
  `oracle.rs` signs a canonical JSON payload (keys sorted, no
  whitespace, integer USD cents, schema string inside the payload
  as domain separator) with a plain BIP 340 Schnorr signature over
  its SHA-256. A Phase 2 FROST threshold signature is
  indistinguishable from a single signer's BIP 340 signature, so
  the verifier does not change when the 7-of-11 set replaces the
  single signer — only the pinned public key does
  (`research/sota-oracles.md` section 1.1). Two corrections from
  that memo are in the format now, not later: bounded staleness
  (R3 — `observed_at`/`expires_at` in the payload, signer and
  verifier both reject stale/expired/future-dated prices; max age
  is kind-aware since 2026-12-11, `default_max_age_secs` in both
  `oracle.rs` and `ledger.py`: official close 96h so a Friday
  close survives the weekend, TWAP window + 300s grace, and
  BTCUSD official-close refused — the 24/7 collateral leg must be
  a live TWAP) and published dispersion
  (R4 — `confidence_bps`, where 0 means unknown for a single
  source and fails any verifier policy that sets a dispersion
  cap). The kind of price (official close vs TWAP, with its
  window) is inside the signed payload, per ORACLE_SPEC.md
  section 4. One premise of PHASE1_PLAN.md WP3 was questioned and
  corrected: the service does **not** refuse prices that would
  liquidate a position — that would give the price source a veto
  over truthful prices in a crash; liquidation is the ledger's
  decision on a verified attestation. Verification is pinned
  against the independent BIP 340 test vector 0, not only against
  signatures this module produced. Library finding: `secp256k1`
  0.31 without its `rand` feature has no `sign_schnorr` — signing
  is `sign_schnorr_with_aux_rand` over a byte slice, so the caller
  owns the BIP 340 aux randomness, as with the MuSig2 nonce seeds
  in `release.rs`. The live fetch of SPY/AAPL closes (WP3 second
  slice, `oracle_fetch.py`) is built and emitted its first live
  attestations on 11 Dec 2026 (10 Dec closes: mSPY US$ 703.50,
  mAAPL US$ 341.43); the Rust tests attest the 8 Dec 2026 SPY
  close (US$ 724.36) from ASSET_REGISTRY.md.

## Signet wallets (WP1)

Mirror's own wallets on the shared node, separate from SATD's and
SFD's so each project's test coins stay accounted separately:

| Wallet | First address | Balance |
|---|---|---|
| `mirror-user` | `tb1q34z3l6739aqqfeuqvcfhtha7hp7zw35pn7g4cj` | 37,895 sats (funded 2026-12-14, block 335210) |
| `mirror-hp` | `tb1qfcd449mq4jzglm9ess9ykqjhua4f7npzrymrmd` | 37,895 sats (funded 2026-12-14, block 335210) |

Funding status (2026-12-14): the distribution transaction
`ae84d4d20491b1736d1bd938610ab491ffc6730b59edce96a423ae98e384fccf`
confirmed in Signet block 335210, paying 37,895 sats to each wallet
(vouts 2 and 3) — the faucet blocker is gone. At the live BTC price
that evening (US$ 45,601.52 TWAP) the US$ 10 demo lock at 180% is
39,472 sats, above either balance before fees, so each WP5 round
trip is sized at US$ 9 (lock 35,525 sats, fee 1,530 sats at
10 sat/vB, change 840 sats) unless the wallets are topped up.
Acceptance DONE 2026-12-15: both US$ 9 round trips closed on
Signet — locks confirmed in block 335285 (mSPY 35,673 sats,
txid `5400ac14252539af7c8bd05ac41d35cb99d1c49d11e360d8559fc493bd2b8f34`;
mAAPL 35,408 sats, txid
`f357cea72e4900cfbbe407654aca86afc0a111d8ed1048985fc820111a263fff`),
hybrid-authorised mint/burn against live attestations, releases
confirmed in block 335286 paying 34,647 / 34,383 sats back
(RUNBOOK.md status + section 6). Mint-time CR was 179.11% /
177.78% after BTC drift (thin-mint flag, above the 150% line).
