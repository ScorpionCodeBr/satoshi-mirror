# Phase 1 operator runbook — WP5 acceptance run + WP6 demo

Step-by-step for an operator who did not write the code
(PHASE1_PLAN.md WP7). Signet only, test coins only, no real value,
never mainnet. Every command below is checked against the real
CLIs by `tests/test_runbook.py`, so this file cannot silently
drift from the tools it describes.

**Status: WP5 acceptance DONE 2026-12-15 — both round trips
closed on Signet.** The Signet coins arrived 2026-12-14 (block
335210): `mirror-user` and `mirror-hp` held 37,895 sats each.
Each leg minted US$ 9 at the 180% Class A target (the US$ 10
demo lock no longer fit either balance at the live BTC price),
with a pre-signed timelocked refund recorded before broadcast.
Both locks confirmed in block 335285 and both releases in
block 335286 (section 6): mSPY locked 35,673 sats and paid
34,647 sats back (release 35,637 after the 10 bps redeem fee,
minus the 990-sat on-chain fee); mAAPL locked 35,408 sats and
paid 34,383 sats (release 35,373, same fees). Mint/burn ran
the full hybrid authorisation (Schnorr + ML-DSA-65 verified)
against live oracle attestations (official closes mSPY
US$ 697.43 / mAAPL US$ 332.67, fresh BTCUSD TWAP at mint).
Honest limit: BTC drifted between propose and mint, so the
mint-time collateral ratios were 179.11% (mSPY) and 177.78%
(mAAPL) — below the 180% target, above the 150% liquidation
line, flagged `thin_mint_vaults` in `status`; every other
audit list was empty and both vaults closed RELEASED. The
lock transaction is built and signed by `mirror-vault
lock-sign` (section 3, step 3), because the shared local node
is unsynced and knows no UTXOs.

## 1. Prerequisites

- Python 3.12+, Rust/cargo (verified with Rust 1.100.1,
  PHASE1_PLAN.md section 9; install via rustup from
  <https://rustup.rs> if `cargo --version` fails — and note
  rustup puts cargo in `~/.cargo/bin`, which a fresh shell may
  not have on `PATH`: `export PATH="$HOME/.cargo/bin:$PATH"`),
  `openssl` and `curl`, a bash shell (the snippets use
  `mapfile` and process substitution; no `jq` needed — JSON
  extraction is done with `python3`), network access to a
  public Signet API and to the Nasdaq historical-quote API
  (oracle closes). Run every snippet below in the **same**
  bash session from the repo root: the variables each step
  assigns (`USER_PK`, `VAULT_ID`, …) are how values flow
  between steps, and they do not survive a new terminal. If
  you must restart the shell, re-run the derivation/extraction
  commands — key derivation is deterministic and every other
  value is re-readable from the saved `*.out` / `*.json`
  files named in its step. Chain evidence and
  broadcasts use one canonical Esplora-shaped base per command:
  `ledger.py` defaults to mempool.space; pass the global
  `--signet-api blockstream` (before the subcommand) to use
  blockstream.info instead — the evidence `source` records which
  channel answered, and no other base is accepted.
- Signet test coins: each US$ 10 demo mint locks 37,895 sats at
  the reference BTC price of US$ 47,500 (the exact lock depends on
  the BTC price passed to `propose`, section 3). The funded
  wallets hold 37,895 sats each; at a live BTC price below the
  reference that no longer covers a US$ 10 lock plus fee (at
  US$ 45,601.52 the lock alone is 39,472 sats), so size each
  round trip to the balance — US$ 9 locks 35,525 sats at that
  price, leaving room for the 1,530-sat lock fee at 10 sat/vB —
  or top the wallet up first. Never propose a lock the funding
  UTXO cannot pay for plus fee; `lock-sign` refuses it.
- A fresh ledger file per acceptance run; never reuse state from a
  rehearsal.

Build and verify before touching Signet:

```bash
cd prototype && cargo build --bin mirror-vault --bin mirror-mldsa
cd ..
python3 simulate.py                     # seconds
# Smoke subset (about a minute or less):
python3 -m unittest tests.test_runbook tests.test_simulate
# Full suite: all tests must pass, but it is SLOW (over a
# thousand tests; the crypto/ledger modules dominate — allow
# tens of minutes on a loaded machine; dots with no failures
# mean "still running", not "hung"):
python3 -m unittest discover -s tests
```

## 2. Keys (fresh per vault, outside the repo)

A vault address is derived only from the user + HP public keys, so
reusing a key pair reuses the vault address — and the design
requires a fresh address per lock — and the ledger enforces it:
`propose` refuses a vault address it already knows, so reusing
a key pair fails loudly instead of linking two locks on chain.
Generate a **new** user key,
HP key, and ML-DSA-65 seed for mSPY and again for mAAPL. Secrets
travel on stdin, never argv, and never enter the repo:

```bash
mkdir -p ~/.config/satoshi-mirror-run && chmod 700 ~/.config/satoshi-mirror-run
openssl rand -hex 32 > ~/.config/satoshi-mirror-run/mspy-user.key
openssl rand -hex 32 > ~/.config/satoshi-mirror-run/mspy-hp.key
openssl rand -hex 32 > ~/.config/satoshi-mirror-run/mspy-mldsa.seed
openssl rand -hex 32 > ~/.config/satoshi-mirror-run/funding.key
chmod 600 ~/.config/satoshi-mirror-run/*
```

Derive the public values and capture them into shell
variables (each `pubkey` prints three lines: compressed
pubkey, x-only pubkey, Signet P2WPKH address; `address`
prints four: aggregate, Taproot output key, Signet P2TR
vault address, P2WSH address):

```bash
# JSON field extractor used by later steps (no jq needed):
json_get() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$1" "$2"; }
mapfile -t _user < <(prototype/target/debug/mirror-vault pubkey < ~/.config/satoshi-mirror-run/mspy-user.key)
USER_PK=${_user[0]}        # compressed pubkey, for propose
USER_XONLY=${_user[1]}     # x-only pubkey, for mint/burn
USER_ADDR=${_user[2]}      # Signet P2WPKH payout address
mapfile -t _hp < <(prototype/target/debug/mirror-vault pubkey < ~/.config/satoshi-mirror-run/mspy-hp.key)
HP_PK=${_hp[0]}
# Faucet/test coins must land at the funding address:
mapfile -t _funding < <(prototype/target/debug/mirror-vault pubkey < ~/.config/satoshi-mirror-run/funding.key)
FUNDING_ADDR=${_funding[2]}
mapfile -t _vault < <(printf '%s\n%s\n' "$USER_PK" "$HP_PK" | prototype/target/debug/mirror-vault address)
VAULT_ADDR=${_vault[2]}    # Signet P2TR vault address
# ML-DSA-65 verifying key (bound to the vault at propose, step 2;
# mint/burn refuse any other key)
prototype/target/debug/mirror-mldsa pubkey < ~/.config/satoshi-mirror-run/mspy-mldsa.seed \
  > ~/.config/satoshi-mirror-run/mspy-mldsa.pub
printf 'user %s\nvault %s\nfunding %s\n' "$USER_ADDR" "$VAULT_ADDR" "$FUNDING_ADDR"
```

Use the P2TR (`tb1p...`) address as the vault address. The P2WSH
address is the WP2b research variant; choosing it as the default
is an open decision, not an operator choice. Its release is
signable since 2026-12-15 (`mirror-vault p2wsh-release-sign
<lock_txid> <vout> <locked_sats> <user_signet_address>
<fee_rate_sat_vb>`, user + HP secret hex lines on stdin, same
stdout shape as `release-sign`), and its fund/release round
trip is chain-verified since 2026-12-15: 20,000 sats locked
(e689355a...) and 19,290 paid back (494b4822...), both
confirmed in Signet block 335295, broadcast through the
checked `signet.broadcast_p2wsh_release_tx` path (both ECDSA
signatures verified locally over BIP 143 before sending).
The ledger still books Taproot vaults only; P2WSH has no
ledger lifecycle yet.

The WP2c delay-plus-clawback chain is presigned with
`mirror-vault clawback-presign <lock_txid> <vout>
<locked_sats> <delay_blocks> <recovery_signet_address>
<destination_signet_address> <fee_rate_sat_vb>` (user, HP
and recovery secret hex lines on stdin; stdout: staging
address, then trigger/clawback/final raw tx, txid, paid and
fee each, then the clawback anchor value and script hex).
The clawback carries a 330-sat CPFP anchor output (vout 1,
1-of-3 over the vault and recovery keys; its fee figure
excludes the anchor): if a broadcast clawback sticks in a
fee spike while the delay runs out, any holder spends the
anchor with a high-fee child to pull it into a block.
Presign BEFORE broadcasting the lock -- the lock
txid is already known from `lock-sign`, and the recovery
path must exist before the coins move. The recovery key
must differ from both vault keys. Broadcast goes through
the checked `signet.broadcast_clawback_trigger_tx` /
`signet.broadcast_staging_spend_tx` paths, which judge the
staging script, branch selector, sequence and every ECDSA
signature locally before sending. The delay length and the
watcher duty are the project owner's open decisions; the
acceptance run used the 6-block floor as a test parameter,
not as the chosen value. That run (2026-12-15, two fresh
12,000-sat vaults at 2 sat/vB): clawback leg lock
0c0a740f... (block 335322), trigger da0647bb... paid 11,700
to staging, clawback 1797a42c... paid 11,440 to recovery
(both block 335323); final leg lock c368c7bc... (block
335322), trigger e4e454b1... paid 11,700 to staging (block
335323), presigned final 2d76d272... paid 11,402,
confirmed in block 335329 -- both WP2c legs are closed on
Signet. The final leg is broadcast by
`prototype/wp2c_final_watcher.py --state <state.json>
--vault <key>`: it validates the presigned final offline
before any network call, waits until the tip reaches
trigger block + delay - 1 (the next block is the first the
BIP 68 sequence admits), broadcasts through the checked
path, and polls to confirmation, writing
`<state>.final-result.json`. Network failure is retried
with capped backoff, never fatal -- the acceptance run's
first throwaway watcher died on a timeout and left the
final leg with nobody to broadcast it, which is why this
one is in the repo with tests. A staging output spent by
any other transaction (the clawback won) aborts the watch.
Note the API quirk the watcher encodes: `/tx/:txid/status`
answers `{"confirmed": false}` for unknown txids too, so
existence is judged by `/tx/:txid` (404 when unknown).

## 3. One mint/burn round trip (run for mSPY, then mAAPL)

The default ledger is `prototype/ledger-state.json`, anchored
beside `ledger.py` whatever your working directory is (an
explicit `--ledger` relative path still resolves against the
working directory, so name the books only when you mean
different ones). Keep every command's JSON output; it is the
acceptance evidence.

1. **Oracle attestation** (live official close, Nasdaq print
   corroborated against Yahoo for the same session, spread in
   `confidence_bps`; >1% disagreement emits nothing):

   ```bash
   python3 prototype/oracle_fetch.py mSPY > /tmp/mspy-attestation.json
   ```

   Pin the oracle key in the ledger **before** minting, reading
   it from the oracle key file — never from the attestation
   JSON, whose `oracle_pubkey` field is self-declared (any fresh
   key can sign a fake price and pin itself):

   ```bash
   ORACLE_PK=$(python3 prototype/oracle_fetch.py --pubkey-only)
   python3 prototype/ledger.py pin-oracle "$ORACLE_PK"
   ```

   `--pubkey-only` reads the existing key file only and
   refuses a missing one by name, creating nothing -- a
   mistyped `--key` path must never mint a fresh key whose
   pubkey then gets pinned (the fetch above creates the key
   on first use). `mint`/`liquidate` refuse outright with no
   pin recorded, and refuse any supplied key that is not
   the pinned one; a different key cannot be pinned over it
   (rotation is a new
   ledger / Phase 2 threshold set, not a silent swap). A Friday
   close stays mintable through
   Monday (96h kind-aware freshness); older than that, re-fetch.
   The collateral leg is fetched later, in step 6, because a
   BTCUSD TWAP is only usable for minutes.

2. **Propose** the US$ 10 demo mint. `btc_price_cents` is the BTC
   price at proposal time — take it from a fresh
   `oracle_fetch.py BTCUSD` run, not from memory (US$ 47,500 =
   `4750000` in the reference figures); the printed
   `required_lock_sats` is the amount to fund — 37,895 sats at
   the reference price. Save the propose JSON and extract every
   value later steps need from it:

   ```bash
   python3 prototype/oracle_fetch.py BTCUSD > /tmp/btc-propose-attestation.json
   BTC_PRICE_CENTS=$(json_get /tmp/btc-propose-attestation.json price_usd_cents)
   python3 prototype/ledger.py propose mSPY 1000 "$BTC_PRICE_CENTS" "$USER_PK" "$HP_PK" \
     ~/.config/satoshi-mirror-run/mspy-mldsa.pub > propose-mspy.json
   cat propose-mspy.json
   VAULT_ID=$(json_get propose-mspy.json vault_id)
   REQUIRED_LOCK_SATS=$(json_get propose-mspy.json required_lock_sats)
   CR_BPS=$(json_get propose-mspy.json collateral_ratio_bps)
   BTC_PRICE_CENTS=$(json_get propose-mspy.json btc_price_usd_cents_at_propose)
   CREATED_AT_UNIX=$(json_get propose-mspy.json created_at_unix)
   test "$(json_get propose-mspy.json vault_address)" = "$VAULT_ADDR" \
     && echo "vault address matches section 2" \
     || echo "STOP: vault address mismatch"
   ```

   The ML-DSA-65 verifying-key file is required here: its SHA-256
   fingerprint is bound to the vault (`mldsa_pubkey_sha256`), and
   `mint`/`burn` refuse any other key — a key supplied only with
   the signature would pin itself, and the post-quantum half
   would add nothing over the Schnorr half. The extraction
   commands above capture `vault_id`, `required_lock_sats`,
   `collateral_ratio_bps` (18000), `btc_price_usd_cents_at_propose`
   and `created_at_unix` — the mint authorisation binds all of
   them, so they must come from this output, never be retyped.
   The ledger derives the vault address from both keys itself
   (BIP 327 MuSig2 + BIP 341 tweak) and binds it to the vault:
   the printed `vault_address` must equal the `tb1p...` address
   from `mirror-vault address` in section 2, and `lock-broadcast`
   / `lock-chain` refuse any other address — a confirmed payment
   to a different wallet is not this vault's 2-of-2 backing. The
   printed `user_payout_addresses` must likewise contain
   `$USER_ADDR`: the release destination is bound to the owner's
   own P2WPKH/P2TR addresses at propose time, and
   `release-broadcast` / `release-chain` refuse any other
   destination before any network call.

3. **Build and sign the lock transaction** from the faucet UTXO
   sitting at the funding address. The shared node is unsynced
   and knows no UTXOs, so name the UTXO explicitly — fetch the
   funding address's UTXOs from the public Signet API and take
   the largest confirmed one (if the balance is split across
   UTXOs too small to fund the lock plus fee, consolidate
   first; section 5):

   ```bash
   curl -fsS "https://mempool.space/signet/api/address/$FUNDING_ADDR/utxo" \
     > funding-utxos.json
   mapfile -t _utxo < <(python3 -c 'import json,sys; u=[x for x in json.load(open(sys.argv[1])) if x["status"]["confirmed"]]; u.sort(key=lambda x: -x["value"]); print(u[0]["txid"]); print(u[0]["vout"]); print(u[0]["value"])' funding-utxos.json)
   UTXO_TXID=${_utxo[0]}
   UTXO_VOUT=${_utxo[1]}
   UTXO_SATS=${_utxo[2]}
   printf 'funding UTXO %s:%s = %s sats (lock needs %s + fee)\n' \
     "$UTXO_TXID" "$UTXO_VOUT" "$UTXO_SATS" "$REQUIRED_LOCK_SATS"
   ```

   Output of `lock-sign` is raw
   tx hex, txid, change, fee; at 10 sat/vB the signed shape is
   153 vB (fee 1,530 sats), change returns to the funding
   address, and dust change or an insufficient UTXO is refused
   rather than silently donated to miners:

   ```bash
   prototype/target/debug/mirror-vault lock-sign \
       "$UTXO_TXID" "$UTXO_VOUT" "$UTXO_SATS" "$VAULT_ADDR" \
       "$REQUIRED_LOCK_SATS" 10 \
     < ~/.config/satoshi-mirror-run/funding.key > lock-sign.out
   head -1 lock-sign.out > lock-tx.hex
   LOCK_TXID=$(sed -n 2p lock-sign.out)
   LOCK_VOUT=0
   LOCKED_SATS=$REQUIRED_LOCK_SATS
   ```

   Exactly one vault output of exactly `required_lock_sats`:
   split locks are refused by design (the release spend is
   1-input). `lock-sign` prints raw hex, txid, change, fee —
   line 2 is the txid, captured above; the vault output is
   always vout 0 (change to the funding address is vout 1),
   and the locked amount is exactly the required lock. The
   txid is final before broadcast (it excludes the witness),
   which is what makes the next step possible.

3b. **Pre-sign the timelocked refund — before broadcasting the
   lock** (research/sota-dlc.md R3). The vault is 2-of-2
   key-path-only: without a refund, a silent oracle or a
   stalled/refusing operator bricks the collateral forever.
   Both parties sign a refund of the FULL lock (no redeem fee)
   back to the user address, spendable only after
   `REFUND_LOCKTIME_UNIX` (a Unix timestamp at least 6 hours
   ahead; the CLI refuses nearer or past locktimes). If the
   operator will not co-sign the refund, do not fund the vault.
   Store `refund-tx.hex` with the user keys, outside the repo:

   ```bash
   REFUND_LOCKTIME_UNIX=$(( $(date +%s) + 7*86400 ))
   cat ~/.config/satoshi-mirror-run/mspy-user.key ~/.config/satoshi-mirror-run/mspy-hp.key \
     | prototype/target/debug/mirror-vault refund-sign \
         "$LOCK_TXID" "$LOCK_VOUT" "$REQUIRED_LOCK_SATS" "$USER_ADDR" 10 \
         "$REFUND_LOCKTIME_UNIX" > refund-sign.out
   head -1 refund-sign.out > refund-tx.hex
   REFUND_TXID=$(sed -n 2p refund-sign.out)
   python3 prototype/ledger.py refund-record "$VAULT_ID" \
       "$LOCK_TXID" "$LOCK_VOUT" "$REQUIRED_LOCK_SATS" \
       "$USER_ADDR" "$REFUND_LOCKTIME_UNIX" refund-tx.hex
   ```

   Recording is the gate, not paperwork: the ledger validates
   the refund (full lock, bound payout address, signature over
   the BIP 341 sighash, locktime at least 6 hours ahead) and
   `lock-broadcast` / `lock-chain` refuse to fund a vault whose
   lock UTXO no recorded refund spends — checked before the
   broadcast POST, so the coins never move first. A second,
   different refund is refused: both would remain valid spends
   and the earlier locktime governs.

   At 10 sat/vB to a P2WPKH user address the reference figures
   are 36,905 paid / 990 fee (full 37,895 lock, no redeem fee).
   The refund is broadcast by the user alone, only after the
   locktime, and only if the cooperative release never happens;
   it is never part of the happy path. If the operator stalls
   before mint and the locktime matures, settle it through the
   ledger so the vault closes as REFUNDED instead of staying
   LOCKED forever (the recorded txid is the only spend either
   command accepts; `--dry-run` validates and sends nothing,
   and an immature locktime is refused before any network call):

   ```bash
   python3 prototype/ledger.py refund-broadcast "$VAULT_ID" "$USER_ADDR" refund-tx.hex --dry-run
   python3 prototype/ledger.py refund-broadcast "$VAULT_ID" "$USER_ADDR" refund-tx.hex \
     > refund-broadcast.out
   # after at least 1 confirmation (REFUND_TXID was captured
   # from refund-sign.out in step 3b; it is the recorded
   # refund's txid):
   python3 prototype/ledger.py refund-chain "$VAULT_ID" "$REFUND_TXID" "$USER_ADDR"
   ```

   Settlement is pre-mint only: `refund-broadcast` /
   `refund-chain` refuse a MINTED or BURNED vault, because the
   collateral leaving while the synthetic is outstanding is an
   incident, not a clean close. Honest limit: the chain
   cannot see the mint, so the locktime must sit after the
   position is closed — Phase 1 has no expiry term yet, so pick
   a locktime comfortably past the planned round trip and treat
   a maturing refund on an open position as an incident, not an
   exit.

4. **Broadcast the lock** through the ledger so it is validated
   locally first (dry-run sends and records nothing). Every
   `*-broadcast` command first records a write-ahead
   `broadcast_attempt` (kind + txid) and saves the books before
   the POST: if the POST times out or the process dies mid-POST,
   `status` flags `broadcast_attempt_unresolved_vaults` and the
   vault refuses any different spend until that same txid is
   re-broadcast, recorded, or chain-confirmed with its
   `*-chain` command. Re-broadcasting the same signed
   transaction is idempotent: if the node already has it
   (mempool or confirmed), its already-known answer records the
   broadcast instead of failing as outcome-unknown. Never sign
   a replacement while an attempt is unresolved:

   ```bash
   python3 prototype/ledger.py lock-broadcast "$VAULT_ID" "$VAULT_ADDR" lock-tx.hex --dry-run
   python3 prototype/ledger.py lock-broadcast "$VAULT_ID" "$VAULT_ADDR" lock-tx.hex
   ```

5. **Confirm the lock** after at least 1 confirmation. If the
   API does not know the txid yet it answers HTTP 404 and the
   command refuses naming that state (not broadcast yet, not
   yet propagated to this API, or wrong txid) — that is not an
   endpoint failure and never a reason to sign a replacement:
   re-broadcast the same signed lock (step 4) or check the
   other canonical base. The same naming covers every later
   lookup about the same tx (raw hex, status, Merkle proof),
   so a 404 mid-confirmation reads as an inconsistent API
   view to retry, never as a bare HTTP error. Evidence
   includes a Merkle inclusion proof folded locally to the block
   header and a raw-content binding (the raw transaction parsed
   locally, txid recomputed, every consumed JSON field matched
   against the bytes), so the public API cannot invent the lock
   or its contents:

   ```bash
   python3 prototype/ledger.py lock-chain "$VAULT_ID" "$LOCK_TXID" "$VAULT_ADDR"
   ```

6. **Mint** — verified attestations (asset close + fresh BTCUSD
   TWAP) plus both hybrid halves (PHASE1_PLAN.md WP2 step 4).
   Fetch the collateral leg immediately before minting; it is a
   5-minute TWAP and the ledger refuses it once it is more than
   10 minutes old:

   ```bash
   python3 prototype/oracle_fetch.py BTCUSD > /tmp/btc-attestation.json
   ```

   The ledger re-prices the locked sats against that BTC price
   and refuses the mint if the collateral ratio is below the
   150% liquidation line — the lock was sized from the
   operator-supplied propose price, so this is the check that
   the vault is not born under-backed. A mint between 150% and
   the 180% target proceeds (Phase 1 has no top-up) but is
   flagged in `status` as `thin_mint_vaults`; record it in the
   acceptance evidence. Schnorr half from the owner key:

   ```bash
   prototype/target/debug/mirror-vault mint-sign "$VAULT_ID" mSPY 1000 \
       "$REQUIRED_LOCK_SATS" \
     < ~/.config/satoshi-mirror-run/mspy-user.key > mint-sign.out
   MINT_SCHNORR_SIG=$(sed -n 1p mint-sign.out)
   ```

   ML-DSA-65 half: digest over every term field, then sign it:

   ```bash
   DIGEST=$(python3 prototype/mldsa.py mint-digest "$VAULT_ID" mSPY 1000 \
       "$CR_BPS" "$BTC_PRICE_CENTS" "$REQUIRED_LOCK_SATS" "$CREATED_AT_UNIX")
   printf '%s\n%s\n' "$(cat ~/.config/satoshi-mirror-run/mspy-mldsa.seed)" "$DIGEST" \
     | prototype/target/debug/mirror-mldsa sign > /tmp/mspy-mldsa-mint-sig.hex
   python3 prototype/ledger.py mint "$VAULT_ID" /tmp/mspy-attestation.json \
     /tmp/btc-attestation.json "$ORACLE_PK" "$USER_XONLY" "$MINT_SCHNORR_SIG" \
     /tmp/mspy-mldsa-mint-sig.hex ~/.config/satoshi-mirror-run/mspy-mldsa.pub
   ```

   A missing binary, wrong pinned key, non-owner signer, or bad
   signature refuses the mint with state unchanged (fail-closed);
   an attestation alone never mints. The mint also re-asks the
   chain at issuance: it re-fetches the lock UTXO's spend status
   and the lock tx's confirmation status and refuses -- including
   when the API is unreachable -- unless the UTXO is still there,
   still unspent, and still in the block `lock-chain` pinned
   (step 5 proved the backing then, not now; a cooperative spend,
   a matured refund, or a reorg since then means there is nothing
   left to mint against). A lock booked through the plain offline
   `lock` command cannot mint through the CLI at all.

7. **Burn** — both hybrid halves. Schnorr half (prints signature
   and `release_sats`, 37,857 at the reference figures):

   ```bash
   prototype/target/debug/mirror-vault burn-sign "$VAULT_ID" mSPY 1000 "$LOCKED_SATS" \
     < ~/.config/satoshi-mirror-run/mspy-user.key > burn-sign.out
   SCHNORR_SIG=$(sed -n 1p burn-sign.out)
   RELEASE_SATS=$(sed -n 2p burn-sign.out)
   ```

   ML-DSA-65 half: digest, then sign it with the seed (seed and
   message hex on stdin, signature hex on stdout):

   ```bash
   DIGEST=$(python3 prototype/mldsa.py burn-digest "$VAULT_ID" "$RELEASE_SATS")
   printf '%s\n%s\n' "$(cat ~/.config/satoshi-mirror-run/mspy-mldsa.seed)" "$DIGEST" \
     | prototype/target/debug/mirror-mldsa sign > /tmp/mspy-mldsa-sig.hex
   python3 prototype/ledger.py burn "$VAULT_ID" "$USER_XONLY" "$SCHNORR_SIG" \
     /tmp/mspy-mldsa-sig.hex ~/.config/satoshi-mirror-run/mspy-mldsa.pub
   ```

   A missing binary, wrong pinned key, or bad signature refuses
   the burn with state unchanged (fail-closed). The burn also
   re-asks the chain, like the mint: it re-fetches the lock
   UTXO's spend status and refuses -- including when the API is
   unreachable -- unless the UTXO is still unspent in the block
   `lock-chain` pinned. A lock spent since mint (matured
   refund, cooperative spend, reorg) is an incident, not a
   clean burn: burning would destroy the supply, charge the
   redeem fee, and book a release that can never confirm.
   Liquidation re-checks the same way before sizing the
   insurance draw and haircut, so neither is computed against
   collateral that has already left.

8. **Sign and broadcast the release** to the user's Signet
   address (mainnet addresses are refused). Both secret keys on
   stdin; output is raw tx hex, txid, paid sats, on-chain fee.
   At 10 sat/vB to a P2WPKH user address the reference figures
   are 36,867 paid / 990 fee (99 vB); to a P2TR user address
   36,747 / 1,110 (111 vB):

   ```bash
   cat ~/.config/satoshi-mirror-run/mspy-user.key ~/.config/satoshi-mirror-run/mspy-hp.key \
     | prototype/target/debug/mirror-vault release-sign \
         "$LOCK_TXID" "$LOCK_VOUT" "$LOCKED_SATS" "$USER_ADDR" 10 \
     > release-sign.out
   head -1 release-sign.out > release-tx.hex
   RELEASE_TXID=$(sed -n 2p release-sign.out)
   python3 prototype/ledger.py release-broadcast "$VAULT_ID" "$USER_ADDR" release-tx.hex --dry-run
   python3 prototype/ledger.py release-broadcast "$VAULT_ID" "$USER_ADDR" release-tx.hex
   ```

9. **Confirm the release** and close the vault. The release must
   spend the lock UTXO and decompose exactly (paid + capped fee
   = nominal release); the ledger books what the user received:

   ```bash
   python3 prototype/ledger.py release-chain "$VAULT_ID" "$RELEASE_TXID" "$USER_ADDR"
   python3 prototype/ledger.py status
   ```

Repeat sections 2–3 for mAAPL with fresh keys. Acceptance
(PHASE1_PLAN.md WP5): both round trips complete, lock/release
amounts match `simulate.py` within 1 satoshi at the proposal
price, and every txid is recorded in section 6.

## 4. WP6 shock demo (no Signet needed)

```bash
python3 prototype/wp6_shock_demo.py
```

US$ 10,000 mSPY at 200%, fund at its 5% target, BTC −50% +
mSPY +10% → CR 90.91%, fund draw US$ 499.50, haircut US$ 500.42,
vault DEFAULTED. Crafted attestations and test keys; nothing
here touches a chain. The demo prints the full ledger status
JSON before/after (long audit lists — that is the evidence,
not an error); the three numbers above are in the after-shock
summary ("after simultaneous shock"), not the after-mint one. `synthetic_supply_cents: 999000` after the
US$ 10,000 mint is the 0.10% mint fee netted out
(US$ 10,000 − US$ 10 fee = US$ 9,990 of supply).

## 5. Known limitations (Phase 1, stated plainly)

- Single oracle signer (not the 7-of-11 FROST set); the equity
  leg reads two vendor paths (Nasdaq + Yahoo) to the same
  primary-exchange auction print, so the cross-check catches
  a corrupted/stale vendor feed, not a corrupted auction --
  section 2 independence of price formation is still open.
  The BTCUSD
  collateral leg reads two venues (Kraken + Coinbase), publishes
  their spread, and emits nothing on >1% disagreement -- if
  `oracle_fetch.py BTCUSD` refuses, the venues disagree or one
  is stale; wait and retry, never hand-edit an attestation.
  Mint and liquidate also refuse any attestation (either leg)
  with unknown (0) or >100 bps published dispersion, so a
  hand-crafted or stale single-source attestation cannot price
  a mint or a seizure. They likewise refuse any attestation
  whose (kind, source) is not the Phase 1 two-source path
  (`official_close`/`nasdaq-yahoo`, `twap`/`kraken-coinbase`):
  a single-vendor print claiming a tight spread, or an equity
  TWAP no Phase 1 feed produces, is refused state-unchanged.
  Acceptance is monotonic per asset: a print older than one
  this ledger already accepted is refused as a replay (fetch
  fresh legs for each vault; never reuse an earlier attestation
  file after a newer one has minted or liquidated). The guard
  is per-ledger -- it cannot see a newer print no transition
  has presented yet.
- Execution on the official close, not a TWAP (ORACLE_SPEC.md
  section 4 compromise).
- Manual liquidation; local JSON ledger instead of a rollup; the
  ledger holds no BTC and is accounting only.
- ML-DSA-65 verified off-chain: no L1 spend can check it until
  Bitcoin adopts a post-quantum signature opcode. The Taproot
  vault exposes its aggregate key at lock time (backing gap,
  QUANTUM_WRAP_SPEC.md section 5.1); the P2WSH variant hides keys
  until spend at +390 sats per demo release (149–150 vB vs
  111 vB) and still exposes them in the mempool at spend time.
- Proof-of-lock is txid + Merkle proof against an API-supplied
  header, with the tx contents bound to the raw bytes; which
  header is in the best chain, the confirmation status and the
  tip are still API-trusted (no header-chain validation; the
  local node is unsynced). Evidence booked without both proofs
  (`--tx-json` fixtures) is flagged
  `unproven_chain_evidence_vaults` in `status` and is not WP5
  acceptance evidence.
- The lock builder spends one named P2WPKH UTXO (no coin
  selection); a funding balance split across UTXOs must first be
  consolidated by the operator.
- The pre-signed refund (step 3b) is recorded and gated by the
  ledger: no recorded refund spending the lock UTXO, no
  `lock-broadcast` / `lock-chain`, and mint refuses a refund
  locktime less than 6 hours ahead at mint time (the recording
  lead re-checked at issuance, so supply is never born against
  collateral about to become spendable by the user alone). A matured refund on a pre-mint vault settles
  through `refund-broadcast` + `refund-chain` (LOCKED ->
  REFUNDED, full lock minus miner fee); on a minted vault both
  commands refuse -- that case is an incident. Positions still
  carry no expiry term, so a
  refund locktime maturing while a position is open remains
  possible by operator choice of locktime — `status` flags it
  as `refund_matured_open_vaults`, and the mainnet locktime
  policy stays an open question (research/sota-dlc.md R3/Q6).
  Liquidation/default is likewise accounting only: it moves no
  sats, so `status` flags the seized lock as
  `liquidation_collateral_unsettled_vaults` until a disposition
  is booked, and a refund maturing after liquidation is flagged
  in `refund_matured_open_vaults` too -- otherwise the user
  could recover the full lock on top of the written-off
  synthetic. The disposition books through `seizure-chain
  <vault_id> <txid>` once the lock UTXO is spent on chain:
  outputs are recorded verbatim (where seized collateral must
  go -- fund, user residual, keeper -- is not settled policy
  yet), but a timelocked spend, an output back to the vault
  address, an over-cap fee, or the recorded refund txid itself
  are refused. The cooperative disposition itself is built with
  `mirror-vault seizure-sign <lock_txid> <vout> <locked_sats>
  <fee_rate> <residual_address> [<address>:<sats> ...]` (fixed
  outputs exact, residual last, full lock minus only the miner
  fee; paying the vault itself, dust outputs and mainnet
  addresses refused) and sent with `ledger.py seizure-broadcast
  <vault_id> <raw_tx_hex_file>` (`--dry-run` validates only;
  every ledger refusal runs before the POST). Broadcast is not
  settlement: `status` names it in
  `seizure_broadcast_unconfirmed_vaults` and the collateral
  stays unsettled until `seizure-chain` confirms the same txid.
  Honest limit: signing needs BOTH party keys, so a liquidated
  user who refuses to co-sign cannot be seized against this
  way -- the non-cooperative path is the DLC CET/adaptor
  machinery (research/sota-dlc.md), not built yet.
- No audit, no real funds, no mainnet — Phase 1 keys must never
  hold value.
- The plain offline lock/release commands book caller-supplied
  numbers with no chain check; they require an explicit
  `--unverified-offline` acknowledgement and are recorded
  UNVERIFIED. Before claiming WP5 evidence, `status` must show
  empty `unverified_lock_vaults` and `unverified_release_vaults`
  for the acceptance vaults, and empty `duplicate_lock_utxos` /
  `duplicate_release_txids` (one lock UTXO backs one vault, one
  release tx closes one vault; the ledger refuses to create
  duplicates, so a non-empty list means a hand-edited state).
  `reused_vault_addresses`, `single_secret_party_key_vaults`
  (user/HP keys identical or negations of each other -- one
  secret holding both 2-of-2 shares), `wrong_source_vaults`,
  `replayed_attestation_vaults`, `no_refund_vaults`,
  `refund_matured_open_vaults`,
  `mint_lock_unspent_unchecked_vaults`,
  `burn_lock_unspent_unchecked_vaults` and
  `liquidation_lock_unspent_unchecked_vaults` must likewise be
  empty, as must `negative_accounting_fields` and
  `accounting_mismatch_fields` (books that are negative or do
  not re-derive from the vault records): a chain-funded vault
  with no recorded refund, a
  refund that has matured on an unreleased vault, or a mint,
  burn or liquidation whose lock UTXO was never re-checked
  unspent at that transition, is not WP5 evidence either.

## 6. Acceptance evidence (fill in during WP5)

| Asset | Vault address | Lock txid | Locked (expected/actual) | Release txid | Paid (expected/actual) |
|---|---|---|---|---|---|
| mSPY | `tb1p62vgy7vqyxc3xkefysuvw0qypgtqduu2v78v5nzjcv68rmv7c89sf76raw` | `5400ac14252539af7c8bd05ac41d35cb99d1c49d11e360d8559fc493bd2b8f34` (block 335285) | 35,673 / 35,673 | `491636331450898a9e77b46e064f5947b6caa2a1130bbd5ec7095b4178d34f15` (block 335286) | 34,647 / 34,647 |
| mAAPL | `tb1p4d0fjmspl3tmafnatk2s9zd4ejyschvpl42n6f2g0zkrjrxlfj6sve0al4` | `f357cea72e4900cfbbe407654aca86afc0a111d8ed1048985fc820111a263fff` (block 335285) | 35,408 / 35,408 | `5d85eabcdf2254d1658fe370dbd8c90e25c095e9a1c5b4bceb2c3ce28c3b8044` (block 335286) | 34,383 / 34,383 |

## 7. Phase 2 handover

What the rollup decision replaces: `prototype/ledger.py` (the
local ledger/CLI) and the single-signer half of
`prototype/oracle_fetch.py`. What does not change: the vault
crate (`prototype/vault/` — terms, MuSig2, Taproot, release,
P2WSH, ML-DSA-65), the attestation format in
`prototype/vault/src/oracle.rs` (a FROST signature verifies
through the same code; only the pinned key changes), and
`simulate.py` as the math reference. The 2026-12-15/16
decision council already settled the operator-facing design
choices — rollup (dedicated hash-based-proof Mirror Chain),
perp leverage caps (2x Classes A/B, 1x Class C), launch order
(mSPY -> mAAPL -> mPETR4 -> mMXRF11, gated), per-class
insurance sub-funds (separate for spot and perp books, no
cross-draw), the narrow qBTC emergency pause, and the
class-tiered listing bond — see `../DECISIONS.md` (parameters
in `decisions.py`); none of these is an open operator choice
or a reason to stall. Genuinely still open, and the project
owner's to decide: the Taproot-vs-P2WSH default vault
(section 2) and the WP2c clawback delay length / watcher
duty. Funding lesson: size any testnet mint
to what its funding source can actually provide — the canonical
US$ 10,000 mint (37,894,737 sats) is unfundable from a faucet,
which is why this runbook mints US$ 10.
