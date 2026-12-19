#!/usr/bin/env python3
"""Satoshi Mirror Phase 1 local ledger + CLI (PHASE1_PLAN.md WP4, slice 1).

Accounting only: this module never holds BTC, never broadcasts, and
never touches mainnet. It drives one vault through exactly the
lifecycle states

    PROPOSED -> LOCKED -> MINTED -> BURNED -> RELEASED
                              |
                              +-> LIQUIDATED   (collateral covers the debt)
                              +-> DEFAULTED    (gap remains after the fund)

and refuses every other transition. All money math is integer
satoshis / USD cents / basis points, round-half-up, matching
``prototype/vault/src/terms.rs`` and ``simulate.py`` section (i)
within 1 satoshi (demo mint US$ 10 at Class A 180%, BTC US$ 47,500:
lock 37,895 sats).

What is verified here, and what is not (stated plainly):

- Oracle attestations ARE verified before mint/liquidate: the
  canonical JSON is byte-identical to ``oracle.rs``
  (``satoshi-mirror/oracle-attestation/v1``), its SHA-256 is checked
  against a BIP 340 Schnorr signature under a pinned oracle key
  (pure-Python verifier below, pinned against BIP 340 test vector 0),
  and freshness / dispersion gates mirror ``verify_attestation``.
  Acceptance is also monotonic per asset: mint/liquidate refuse a
  print older than one this ledger already accepted, because a
  freshness window (96h for an official close) otherwise lets the
  operator select a favourable signed print from the past.
  ``status()`` flags ``replayed_attestation_vaults`` in pre-guard
  or hand-edited state.
- The mint and burn authorisations' Schnorr halves ARE verified the
  same way, over canonical messages binding vault id, asset, value
  and lock/release amount, and the signer must be the vault's
  recorded owner (a valid signature from any other key is refused).
  Until 2026-12-11 only the burn was checked: ``pqc.rs`` claimed the
  ledger refused a mint without a valid ML-DSA-65 signature, but
  ``mint`` verified neither half, so anyone holding a fresh oracle
  attestation could mint against someone else's locked vault.
- One vault id names both implementations: ``derive_vault_id`` is
  byte-identical to ``terms.rs::derive_vault_id`` (domain-separated,
  every term field bound, 16-byte uniqueness nonce), pinned by a
  golden-vector test in each language. A duplicate id is refused,
  never overwritten.
- The ML-DSA-65 half IS verified before a mint or burn is recorded
  (WP4 slice 2b, mint half wired 2026-12-11): Python delegates to
  the Rust ``mirror-mldsa`` binary (``prototype/mldsa.py``), which
  wraps the ``pqc.rs`` verifier pinned against the Wycheproof
  vector. No binary, no pinned ML-DSA-65 pubkey, or a signature that
  does not verify over the canonical digest (mint: every term
  field; burn: vault id + release amount; both byte-identical to
  ``pqc.rs``) means the transition is refused, state unchanged —
  the ledger never records ``mldsa_verified: false``. Still
  off-chain: no L1 spend can check ML-DSA-65 yet. The verifying
  key is bound to the vault at propose time (SHA-256 fingerprint
  recorded on the vault; the CLI requires the key file at
  ``propose``): until 2026-12-12 the "pinned" ML-DSA-65 key was
  supplied per mint/burn call, so any fresh keypair could sign
  and pin itself -- the post-quantum half added nothing over the
  Schnorr half it exists to outlive. Mint/burn now refuse any
  key whose fingerprint is not the recorded one, the CLI refuses
  vaults with no recorded pin, and ``status()`` flags
  ``mldsa_unpinned_vaults`` / ``mldsa_key_mismatch_vaults``.
- Lock confirmation can now be chain-checked (WP4 slice 2):
  ``lock_verified`` / CLI ``lock-chain`` verify the lock transaction
  through the public Signet API while the shared node is unsynced
  (``prototype/signet.py`` — confirmations derived from the tip,
  exactly one vault UTXO, value and script type checked, mainnet
  addresses refused). The plain ``lock`` command still records
  caller-supplied confirmations for offline use, and the record
  distinguishes the two (``lock_evidence`` present only when
  chain-checked). A public API is a trusted third party; the
  evidence says so (``source: mempool.space-signet``). Fetched
  evidence must carry both the locally verified Merkle proof
  and the raw-content binding (the JSON fields matched against
  the parsed raw transaction, whose recomputed txid is the
  one the proof folds — until 2026-12-13 the proof bound the
  txid while the contents were trusted, so fabricated JSON
  under a genuine txid minted against backing that never
  existed); ``status()`` flags
  ``unproven_chain_evidence_vaults`` for evidence lacking
  either (``--tx-json`` fixtures, pre-guard records).
- Release can now be chain-checked the same way (WP4 slice 2c):
  ``release_verified`` / CLI ``release-chain`` verify the release
  transaction spends this vault's lock UTXO in the exact 1-in/1-out
  shape, pays the user's Signet address, and decomposes exactly
  (paid + capped on-chain fee = nominal release); the ledger then
  books the amount actually paid, with the redeem/miner fee split
  in the evidence. It requires chain-checked lock evidence (the
  vout index and vault address live there) and refuses otherwise.
  The plain ``release`` command still records a caller-supplied
  txid for offline use, distinguished by the absence of
  ``release_evidence``.
- The vault address is bound at propose time: ``propose`` records
  the HP (operator) key alongside the owner's and derives the
  expected funding address itself (BIP 327 MuSig2 key aggregation +
  BIP 341 TapTweak + bech32m, pure Python below, pinned against the
  Rust ``mirror-vault address`` output for the secret-1/secret-2
  test keys). ``lock_verified`` and ``record_lock_broadcast``
  refuse evidence paying any other address, and refuse vaults
  proposed without an HP key (pre-binding records) outright.
  Until 2026-12-11 the ledger never recorded the HP key, so
  ``lock-chain`` accepted a confirmed payment of the right amount
  to ANY ``tb1p...`` address -- including a single-signature
  wallet the user controls alone, with no 2-of-2 backing at all --
  and minted against it exactly like a real vault lock. The two
  party keys must also be distinct secrets: identical keys, and a
  key paired with its negation (same x-coordinate, 02/03 prefix
  flipped -- one secret holds both shares), are refused at
  aggregation in both implementations, and ``status()`` flags
  ``single_secret_party_key_vaults`` in pre-guard state. The
  binding is re-derived from the party keys on every chain
  check, not read back from the stored string: until 2026-12-13
  editing ``vault_address`` to the owner's single-signature
  payout address booked a payment there as 2-of-2 backing
  (reproduced); a stored aggregate/output/address that does
  not re-derive now refuses and flags
  ``vault_address_mismatch_vaults``.
- The release destination is bound the same way: ``propose``
  derives the owner's own Signet addresses from the recorded owner
  key (P2WPKH, BIP 173, and P2TR, BIP 341/350) and
  ``release_verified`` / ``record_release_broadcast`` -- and the
  CLI, before any network call -- refuse a release paying any
  other address. Until 2026-12-11 any ``tb1...`` address counted
  as "the user was paid", including the HP's own wallet: the burn
  authorisation binds the release amount, not its destination, so
  a release diverted to the operator would have booked as a
  successful round trip. The MuSig2 release signature does commit
  to the destination the user co-signs, but the ledger is the
  acceptance record and must check it independently.
- The pre-signed timelocked refund is recorded and gated
  (research/sota-dlc.md R3, second slice): ``record_refund`` /
  CLI ``refund-record`` book the validated refund (full lock back
  to a bound payout address, signature verified, locktime at
  least 6h ahead) before funding, and ``record_lock_broadcast``
  / ``lock_verified`` refuse a lock whose UTXO no recorded
  refund spends -- the ledger will not fund a 2-of-2 vault with
  no unilateral exit. The CLI checks the gate before the
  broadcast POST, not after the coins have moved. Mint refuses
  a chain-locked vault with no refund, or whose refund locktime
  is less than 6h ahead at mint time -- the lead demanded at
  recording must still hold at issuance, or supply is born
  against collateral spendable by the user alone almost
  immediately. ``status()`` flags
  ``no_refund_vaults`` / ``refund_matured_open_vaults`` for
  legacy or hand-edited state. Until 2026-12-12 the refund was
  operator discipline only: nothing stopped funding without
  one, and the bricked-collateral failure it exists to prevent
  would have been discovered only when the operator stalled.
- Refund settlement closes that loop (R3, third slice):
  ``refund-broadcast`` sends the recorded refund only after its
  locktime matures (every local refusal -- bound payout,
  settleable state, exact recorded txid, maturity -- decided
  before the write-ahead attempt and the POST), and
  ``refund-chain`` / ``refund_verified`` book its
  confirmation as LOCKED -> REFUNDED, paying the full lock
  minus the miner fee, supply untouched because nothing was
  minted. Settlement accepts the recorded txid and no other
  spend. A refund settling against a MINTED/BURNED vault is
  refused as an incident, not booked as a clean close: the
  collateral would leave while the synthetic is outstanding,
  and the expiry-term policy that resolves that case is still
  open (research/sota-dlc.md Q6). Until now a stalled pre-mint
  vault stayed LOCKED in the ledger forever, even after the
  user recovered the collateral on chain.
- The lock is re-checked unspent at mint, burn and liquidate:
  ``lock-chain`` proves the UTXO at booking time, but each
  transition may come hours or days later, after a cooperative
  spend, a matured refund, or a reorg erased the backing. The
  operator CLI now fetches the output's spend status plus the
  lock tx's confirmation status
  (``signet.fetch_lock_unspent_evidence``, fail-closed on API
  failure) at all three and refuses unless the UTXO is still
  there, still unspent, and still in the block lock-chain
  pinned; a lock that was never chain-checked cannot mint,
  burn or liquidate through the CLI at all. The evidence is
  recorded on the vault and ``status()`` flags chain-locked
  transitions without it
  (``mint_lock_unspent_unchecked_vaults`` /
  ``burn_lock_unspent_unchecked_vaults`` /
  ``liquidation_lock_unspent_unchecked_vaults``). Until
  2026-12-12 supply could be issued against backing that had
  already left, undetectably until the release failed to
  confirm; until later that day burn still destroyed supply
  (and charged the redeem fee) for a release that could never
  confirm, and liquidation still sized its draw and haircut
  against phantom collateral, understating the loss. A spent
  lock at any of the three is refused as an incident, state
  unchanged, never booked as a clean transition.
- Release broadcast is built (WP4 slice 2d): ``release-broadcast``
  parses the raw signed Taproot release locally (exact shape, lock
  UTXO, user script, fee decomposition, witness signature verified
  against the vault output key over the BIP 341 sighash) and only
  then POSTs it to the Signet API; ``--dry-run`` validates without
  sending. The ledger records the broadcast and stays BURNED —
  only ``release-chain`` confirmation closes the vault, and it must
  confirm the same txid that was broadcast. A real broadcast still
  waits on faucet coins for a funded vault.
- The stored state is held to the transition log: replaying each
  vault's log entries through the legal transition graph must
  land exactly on its recorded ``state``, or mint/burn/
  liquidate/fund refuse and ``status()`` flags
  ``state_log_mismatch_vaults``. Until 2026-12-13 the field was
  never checked against the log, so editing a LIQUIDATED vault
  back to MINTED (supply restored to match) passed the
  conservation and identity audits -- both derive from the
  edited field -- and a second liquidation drew the insurance
  fund twice for one position (reproduced).
- The log's chronology is held the same way: every entry's
  ``at_unix`` must be a non-negative integer and each vault's
  entries must not run backwards in log order, or mint/burn/
  liquidate/fund refuse and ``status()`` flags
  ``log_chronology_mismatch_vaults`` (alongside the older
  ``out_of_order_log_vaults`` / ``non_integer_log_timestamps``).
  Until 2026-12-13 those two were flags only: editing the lock
  entry a second before the proposal, or to a fractional stamp
  the monotonic-time floor silently skips, lit the flag yet
  still booked further transitions on a timeline whose
  freshness and refund-lead gates may have been evaluated
  against a backdated now (reproduced).
- Fresh address per lock is held across vaults the same way:
  two records sharing one ``vault_address`` (released vaults
  included) make mint/burn/liquidate/fund and the chain paths
  refuse, and ``status()`` flags
  ``reused_address_mismatch_vaults`` alongside the older
  ``reused_vault_addresses``. Until 2026-12-13 that flag was
  the whole defence for pre-guard state: ``propose`` refuses
  to create a reuse, and each record's binding re-derives
  cleanly on its own, so a second vault bound to the first
  vault's address -- same party keys, its own creation entry
  naming them -- passed every audit and still booked, its
  locks linked to the first vault's on chain and its funding
  indistinguishable by address and amount from the first
  vault's (reproduced).
- Attestation monotonicity is held across vaults the same way:
  replaying the log in order, no mint/liquidation leg may be
  observed before the newest print an earlier transition already
  accepted for that asset (equal timestamps stay legal -- one
  close can mint several vaults), and no liquidation leg may
  predate the mint leg it revalues, or mint/burn/liquidate/fund
  refuse and ``status()`` flags ``replayed_attestation_vaults``.
  Until 2026-12-13 that flag was the whole defence for
  pre-guard/hand-edited state: editing a second vault's mint
  leg a day backwards -- still fresh inside the 96h official-
  close window, price unchanged, so the mint-record audit
  re-derived clean -- lit the flag yet still booked further
  transitions on a timeline priced from the past (reproduced).
  Honest limit, same as the other record audits: rewriting
  every leg and the log consistently still passes.
- One txid is one event, held across categories the same way:
  a spend txid (release, refund -- pre-signed record included --
  or seizure) may not be any vault's lock txid, its own vault's
  included, nor two spend categories of one vault, or the
  booking paths and mint/burn/liquidate/fund refuse and
  ``status()`` flags ``chain_claim_conflicts``. Until
  2026-12-13 the claim maps exempted the same vault and omitted
  the pre-signed refund, so the funding tx itself booked as the
  cooperative release and closed the vault RELEASED while its
  UTXO sat unspent, no flag firing (reproduced).
- The booked lock is held to its log entry and evidence the
  same way: ``locked_sats`` must be the amount the PROPOSED ->
  LOCKED entry named, between the required lock and MAX_MONEY,
  with no lock/broadcast/refund evidence naming a different
  UTXO and ``lock_chain_verified`` true only when the entry
  does not name the lock UNVERIFIED and evidence naming that
  txid and amount is recorded, or mint/burn/liquidate/fund
  refuse and ``status()`` flags
  ``lock_record_mismatch_vaults``. Until 2026-12-13 editing
  ``locked_sats`` 10x up while LOCKED minted after a BTC
  crash at a presented 600% ratio against a real 60% -- the
  mint-record audit only catches the edit after mint -- and
  flipping ``lock_chain_verified`` either way passed every
  audit: True presented a caller-supplied lock as chain-
  checked WP5 evidence, False minted a chain-checked lock
  with no recorded refund, defeating the unilateral-exit
  gate that keys on the flag.
- The booked release is held to its log entry and evidence
  the same way: ``released_sats`` must be the amount the
  BURNED -> RELEASED entry named, at most the nominal
  release, with ``release_chain_verified`` true only when
  chain evidence naming that txid and amount is recorded,
  or mint/burn/liquidate/fund refuse and ``status()`` flags
  ``release_record_mismatch_vaults``. Until 2026-12-13
  editing ``released_sats`` 10x up and flipping the verified
  flag on a caller-supplied release passed every audit and
  dropped the vault from ``unverified_release_vaults``.
- The hybrid-authorisation records are held to the vault the
  same way: present exactly on the vaults whose mint/burn
  they authorised, naming the recorded owner, both halves
  verified, one ML-DSA-65 fingerprint across mint and burn
  (the propose-time pin when one exists), or mint/burn/
  liquidate/fund and the release paths refuse and
  ``status()`` flags ``authorisation_record_mismatch_vaults``.
  Until 2026-12-13 deleting ``mint_authorisation`` burned
  cleanly and flipping ``burn_authorisation`` to unverified
  under a foreign key still released the collateral -- the
  stored flags were never re-read.
- The pre-signed refund record is held to its log entry the
  same way: exactly one entry naming it identically (txid,
  lock UTXO, paid of locked, payout address, locktime), the
  6h lead holding at record time, and every field
  ``record_refund`` gated on still satisfied, or mint/burn/
  liquidate/fund and the funding, refund-settlement and
  seizure paths refuse and ``status()`` flags
  ``refund_record_mismatch_vaults``. Until 2026-12-13 editing
  the stored ``locktime_unix`` a year out -- log still naming
  the real locktime -- minted a minute before the actual
  refund matured, and deleting the record let a different
  refund be recorded over the logged one.
- The refund settlement record is held to its log entry the
  same way: ``refund_txid`` / ``refunded_sats`` /
  ``refund_chain_verified`` / settlement evidence present
  exactly on REFUNDED vaults, named identically by the
  single LOCKED -> REFUNDED entry, and still satisfying
  every field ``refund_verified`` gated on (the recorded
  refund's txid and locktime, full lock minus miner fee,
  confirmed), or mint/burn/liquidate/fund and the refund
  paths refuse and ``status()`` flags
  ``refund_settlement_record_mismatch_vaults``. Until
  2026-12-13 editing ``refunded_sats`` 10x up and deleting
  the settlement evidence passed every audit and booked
  further transitions on top, and flipping the verified
  flag hid that the unilateral exit was chain-checked.
- The seizure record is held to its log entries the same
  way: exactly one entry per record (broadcast and/or
  booked) naming it identically (txid, every output,
  miner fee, confirmations), every field the booking paths
  gated on still satisfied, and the unsettled sats zero
  exactly when a seizure is booked, or mint/burn/
  liquidate/fund and the seizure paths refuse and
  ``status()`` flags ``seizure_record_mismatch_vaults``.
  Until 2026-12-13 hand-writing ``seizure_txid`` and
  zeroing the unsettled sats -- no log entry, no chain
  evidence -- cleared the unsettled and matured-refund
  flags and presented collateral still in the vault as
  recovered, and deleting a booked record let a second,
  different disposition book over the logged one.
- The lock-unspent records are held to their log entries the
  same way: a mint/burn/liquidation ``lock_unspent`` evidence
  record counts only when the transition's log entry carries
  the re-checked-unspent suffix written when it booked (and
  vice versa), the vault is in a state that transition can
  have reached, and every field the booking gate checked
  still holds -- kind, unspent, confirmed, this vault's lock
  UTXO, the block lock-chain pinned -- or mint/burn/
  liquidate/fund refuse and ``status()`` flags
  ``lock_unspent_record_mismatch_vaults``. Until 2026-12-13
  ``status()`` judged the records by presence alone, so
  hand-writing one -- spent, naming another UTXO -- cleared
  the unchecked flag and presented a mint whose backing was
  never re-checked as WP5 evidence, and deleting a booked
  record silently downgraded a checked transition.
- The lock/release/refund broadcast records are held to
  their log entries the same way: exactly one entry naming
  each record identically (txid, amounts, addresses, fee
  decomposition), every field the booking path gated on
  still satisfied, and agreement with the booked lock /
  recorded refund / settled txid, or mint/burn/liquidate/
  fund and the lock, release and refund paths refuse and
  ``status()`` flags ``broadcast_record_mismatch_vaults``.
  Until 2026-12-13 deleting ``release_broadcast`` after
  booking let a second, different release pass the pre-POST
  gate (the existing-broadcast refusal read the deleted
  field), and hand-writing a broadcast record with no log
  entry reserved or blocked a UTXO on fabricated evidence,
  with no status flag firing.
- A broadcast attempt is written ahead, before the POST: the
  CLI records ``broadcast_attempt`` (kind + txid) and saves
  the books durably before sending, so a POST that times out,
  a process killed mid-POST, or a save failure after an
  accepted POST leaves the attempted txid on disk -- not only
  in a terminal message. While an attempt is unresolved, a
  different broadcast (any kind: the spends share one UTXO)
  and chain-booking a different txid refuse, and mint refuses
  over a pending refund attempt; re-broadcasting the same
  transaction, recording its broadcast, or chain-confirming
  it resolves the attempt. Until 2026-12-14 the unknown-
  outcome report named the txid only on stderr, so losing
  that message (or the process) left the books silent about
  a spend that may already have moved the sats.
- The oracle pin is held to its log entry the same way: the
  ``pinned_oracle_pubkey`` field must be exactly the key the
  single ``ORACLE_PINNED`` log entry named (no entry, a second
  entry, a deleted field or a malformed key all mismatch), or
  pin/mint/liquidate and the sane-books gate refuse and
  ``status()`` flags ``oracle_pin_mismatches``. Until
  2026-12-13 the field was trusted as recorded: editing it to
  an attacker's key -- log still naming the real oracle --
  minted on attacker-signed prices with no status flag (the
  mismatch audit compared the mint signer against the edited
  field), and deleting the field let ``pin_oracle`` silently
  re-pin a different key over the logged pin.
- The propose-time bindings are held to the creation log entry
  the same way: the HP key, vault address, ML-DSA-65 pin and
  payout addresses stored on the vault must be exactly the
  ones the single ``PROPOSED`` entry named (and re-derive
  from the party/owner keys), or mint/burn/liquidate/fund
  and the chain paths refuse and ``status()`` flags
  ``binding_record_mismatch_vaults``. Until 2026-12-13 the
  entry named only asset, value and required lock, so
  editing ``hp_pubkey`` plus the derived binding to an
  attacker's key before funding booked a lock to a 2-of-2
  vault the operator does not co-sign -- and editing the
  ML-DSA-65 pin replaced the post-quantum half -- with no
  status flag firing (reproduced): every later audit
  compared records against the edited fields.

Insurance fund: target 5% of synthetic supply (WHITEPAPER.md
section 3.5 / simulate.py INSURANCE_TARGET). ``fund`` seeds it
(accounting); liquidation draws it down before recording a haircut.
"""

import argparse
import contextlib
import errno
import fcntl
import hashlib
import io
import json
import os
import secrets
import stat
import sys
import time

try:
    import mldsa as _mldsa
    import signet as _signet
except ImportError:  # pragma: no cover - package-style import
    from prototype import mldsa as _mldsa
    from prototype import signet as _signet

SATS_PER_BTC = 100_000_000
BPS_DENOM = 10_000
MINT_FEE_BPS = 10
REDEEM_FEE_BPS = 10
CLASS_A_TARGET_CR_BPS = 18_000
LIQUIDATION_CR_BPS = 15_000
INSURANCE_TARGET_BPS = 500  # 5% of synthetic supply
# WHITEPAPER.md fee table: mint/redeem fees split 50% insurance
# fund / 50% protocol treasury-LPs. Until 2026-12-11 the ledger
# collected 100% as generic fees and the fund was seeded only by
# hand -- the adversarial review's "fund does not refill" finding.
FEE_INSURANCE_SHARE_BPS = 5_000
ML_DSA_65_SIGNATURE_BYTES = 3_309
ML_DSA_65_PUBLIC_KEY_BYTES = 1_952
ATTESTATION_SCHEMA = "satoshi-mirror/oracle-attestation/v1"
VAULT_ID_DOMAIN = b"SATOSHI-MIRROR/VAULT-ID/v1"
VAULT_NONCE_BYTES = 16
PHASE1_ASSETS = ("mSPY", "mAAPL")
# The default books live beside this file, never relative to
# the operator's working directory. Until 2026-12-14 the
# default was the relative ``prototype/ledger-state.json``,
# so the same command opened different books from different
# directories (reproduced: ``fund 500`` from one directory
# holding a ``prototype/`` folder was invisible to ``status``
# from another, and a writing command there would have
# started a second, divergent ledger -- a second oracle pin,
# a second supply -- while believing it continued the first).
# The runbook's ``cd prototype`` build step makes a drifted
# cwd an ordinary accident, not operator error. An explicit
# ``--ledger`` path stays exactly as named (relative paths
# resolve against the cwd, as the operator wrote them); only
# the unnamed default is anchored, like the oracle key path
# and the ML-DSA binary search already were.
DEFAULT_LEDGER_PATH = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    "ledger-state.json")
MAX_CLOCK_SKEW_SECS = 60
# The last CLI ``--now`` whose derived instants stay
# representable (mirrors oracle_fetch.MAX_NOW_UNIX): an
# attestation observed at now + skew expires 96h later, and
# 253402300799 is 9999-12-31T23:59:59Z, the largest
# representable instant. Until 2026-12-14 the ledger judged
# ``--now`` only inside each dispatch branch (``>= 0``, no
# ceiling), so a refused negative clock still created
# ``<ledger>.lock`` before refusing, a chain command fetched
# live evidence before refusing it, and a huge clock was
# booked verbatim into the transition log -- an
# unrepresentable ``at_unix`` poisoning the WP5 evidence
# timeline every later monotonic/audit check reads
# (reproduced: ``--now 999999999999999999 fund`` booked).
# The clock is now judged first, before the lock file and
# before any network call, like the oracle's.
MAX_NOW_UNIX = 253_402_300_799 - 96 * 3_600 - MAX_CLOCK_SKEW_SECS
# Kind-aware freshness (mirrors oracle.rs::default_max_age_secs).
# A flat max age cannot serve both price kinds: a 1-minute TWAP is
# stale in minutes, while an official close is the settlement fix
# until the next session's close supersedes it — a Friday close is
# ~65.5h old at Monday's open and 96h old at Tuesday's close after
# a Monday holiday. 96h is also the signer's expiry
# (oracle_fetch.EXPIRY_SECS), so policy and expiry agree; a longer
# holiday stretch (e.g. Thanksgiving Wednesday -> Monday, 120h)
# fails both, deliberately: by then the fix is four sessions old
# and minting must wait for a live quote. Phase 1 compromise,
# stated plainly: ORACLE_SPEC.md section 3 wants execution
# (mint/redeem/liquidation) on a 1-minute TWAP and the fix only
# for settlement; Phase 1 has no TWAP feed yet, so the close is
# the execution price too, and this window is what makes a
# weekend WP5 run possible. The collateral leg gets no such
# compromise: BTC trades 24/7 and has no official close, so a
# BTCUSD official_close attestation is refused outright below.
OFFICIAL_CLOSE_MAX_AGE_SECS = 96 * 3_600
TWAP_GRACE_SECS = 300  # delivery grace after the TWAP window ends
# ORACLE_SPEC.md section 3 defines exactly two TWAP windows: 60s
# (liquid) and 300s (illiquid / after-hours / AMM). The cap matters
# because the freshness budget is window + grace: without it, a
# 30-day "TWAP" would be usable for 30 days, laundering a month-old
# average into a fresh execution price. Mirrors oracle.rs.
MAX_TWAP_WINDOW_SECS = 300
# Dispersion cap (ORACLE_SPEC.md sections 2/5): a source more than
# 1% from the median is discarded and oracle disagreement over 1%
# halts minting. Both Phase 1 legs now publish measured dispersion
# (two-venue BTCUSD TWAP, two-vendor equity close; the producer
# emits nothing on >1% disagreement), but until 2026-12-12 the
# consumer never enforced it: mint defaulted max_confidence_bps to
# None (no cap), the CLI never passed one, and liquidate did not
# accept one at all -- a correctly signed attestation with
# confidence_bps 5000, or 0 (unknown / single source), minted and
# liquidated exactly like a tight one. Publishing dispersion the
# consumer ignores is the Pyth unchecked-confidence failure mode:
# the price is trusted precisely when the oracle says not to.
# Mint/liquidate now apply this cap by default on BOTH legs; a
# caller may tighten it, never widen it.
MAX_CONFIDENCE_BPS = 100
PRICE_KINDS = ("official_close", "twap")
# Phase 1 provenance (ORACLE_SPEC.md section 2): the only
# (kind, source) pairs the producer can emit -- equities are the
# Nasdaq official close corroborated against Yahoo, BTCUSD is
# the Kraken + Coinbase TWAP. Until 2026-12-12 the consumer
# checked neither field beyond slug shape, so a correctly signed
# attestation from a single vendor ("nasdaq" / "kraken") with a
# claimed confidence_bps of 1, or an equity "twap" from a
# hand-typed source (no such Phase 1 feed exists), minted and
# liquidated exactly like the two-source print. The dispersion
# cap trusts the signer's claimed spread; the source slug is
# the only provenance signal in the payload, so mint/liquidate
# now require it to name the spec'd two-source path. This does
# not stop a compromised signer lying in the slug -- nothing in
# the payload can -- it stops every path that is not even
# claiming the spec'd provenance, and makes the claim explicit
# and auditable in the recorded attestation.
PHASE1_ATTESTATION_PROVENANCE = {
    "mSPY": ("official_close", "nasdaq-yahoo"),
    "mAAPL": ("official_close", "nasdaq-yahoo"),
    "BTCUSD": ("twap", "kraken-coinbase"),
}
# Pre-signed refund (research/sota-dlc.md R3): timestamp-form
# locktime only (BIP 65), at least 6h ahead when recorded --
# mirrors mirror-vault refund-sign, so a refund the CLI would
# refuse to sign cannot be booked through the library either.
# The same lead is re-checked at mint: recording-time lead alone
# lets a vault mint a minute before the refund matures.
MIN_TIMESTAMP_LOCKTIME = 500_000_000
REFUND_MIN_LEAD_SECS = 6 * 3_600
# Dust floor for a vault lock, sats: the P2TR/P2WSH dust limit
# (the same 330 release.rs already enforced for seizure outputs,
# and nowhere else). Until 2026-12-13 propose accepted a 1-cent
# mint whose required lock was 38 sats -- an output no standard
# relay policy carries, so the vault could never be funded, and
# its release/refund output would have been dust too. The floor
# is on the lock itself, not the minted value: it is the output
# the network judges. It is a relay-standardness floor, not an
# economic minimum -- a 330-sat lock still cannot pay a release
# fee and leave a non-dust output, which the spend builders
# refuse at signing time. Mirrors terms.rs::MIN_VAULT_LOCK_SATS.
MIN_VAULT_LOCK_SATS = 330
# The dust floor's mirror image: no output can exceed Bitcoin's
# MAX_MONEY (21M BTC), and signet.py's raw-tx parser already
# refuses one that claims to. Until 2026-12-13 propose had no
# ceiling, so a large mint at a low BTC price proposed a lock of
# 85x the total supply -- as unfundable as a dust lock, at the
# other end -- and the Rust lock_sats truncated its u128 result
# into u64, so the two implementations could disagree on the
# lock amount itself. Mirrors terms.rs::MAX_VAULT_LOCK_SATS.
MAX_VAULT_LOCK_SATS = 21_000_000 * SATS_PER_BTC
# The insurance fund's ceiling, in cents: u64, the width every
# other cent amount in the vault terms already lives in
# (minted value and BTC price pack as u64 in the vault-id
# preimage). Until 2026-12-14 fund_insurance had no ceiling
# at all, so `fund 99999999999999999999999999999999999999`
# booked a balance no liquidation gap could ever draw
# against -- and the seeding detail it wrote ("+<cents>
# cents") is re-parsed by the status audits with int(), so
# a hand-edited detail with thousands of digits (or a
# Unicode digit isdigit() accepts but int() refuses)
# crashed status() with a ValueError instead of flagging
# the books (both reproduced).
MAX_INSURANCE_FUND_CENTS = 2**64 - 1
# Positional numeric CLI arguments live in the same domains as
# the records they book: propose amounts pack as u64 cents in
# the vault-id preimage, a lock cannot exceed MAX_MONEY, and
# confirmations cannot exceed the tallest chain signet.py will
# derive them from (tip MAX_TIP_HEIGHT, block 0 -> tip + 1).
# Until 2026-12-14 only --now/--tip-height/--max-onchain-fee-sats
# and fund were judged before the lock: a refused propose/lock/
# refund-record still created <ledger>.lock (and propose read
# the ML-DSA key file first), while lock() booked a caller-
# supplied 10**18 confirmations verbatim into the log detail
# (both reproduced). Refund fields are wire widths: the outpoint
# vout is u32 (0xffffffff is the coinbase sentinel, never a real
# output) and nLockTime is u32.
MAX_U64_CENTS = 2**64 - 1
MAX_CONFIRMATIONS = 10_000_001  # signet.MAX_TIP_HEIGHT + 1
MAX_LOCK_VOUT_INDEX = 2**32 - 2
MAX_LOCKTIME_UNIX = 2**32 - 1
# The ledger's own books, in cents. Every transition that moves
# supply, fees or the insurance fund assumes these are
# non-negative integers and that they conserve against the vault
# records (supply = minted vaults net of mint fee, draws/haircuts
# = the liquidation records, fee split = fees collected). Until
# 2026-12-13 only the integer half was audited: a negative
# insurance fund passed status() clean, and liquidation's
# draw = min(gap, fund) then booked a NEGATIVE draw -- the
# haircut inflated by the fund's deficit and the fund itself
# "repaid" to zero by the sign flip. Mint/burn/liquidate now
# refuse to book on corrupt books, and status() flags
# negative_accounting_fields / accounting_mismatch_fields.
ACCOUNTING_FIELDS = (
    "synthetic_supply_cents",
    "fees_collected_cents",
    "insurance_fees_cents",
    "treasury_fees_cents",
    "insurance_fund_cents",
    "insurance_draws_cents",
    "haircuts_cents",
)
# Exact record shapes. Every audit below re-derives the fields it
# knows; until 2026-12-13 a field no audit knows -- a hand-added
# "beneficiary" or "private_key" on a vault record, a "memo" on a
# log entry, an "operator_note" beside the books -- passed every
# audit and status() clean and booked further transitions
# (reproduced), so unaudited content could ride inside the state
# file that serves as WP5 evidence, secrets included. A record
# counts only when it carries no field its writers never write:
# vault fields are the propose record plus the lifecycle fields
# the transitions book (legacy records may lack later fields,
# never carry extra ones), log entries are exactly the five
# fields every append writes, and the state itself is exactly
# the books, the pin, the replay marks, the vaults and the log.
STATE_FIELDS = frozenset(ACCOUNTING_FIELDS) | {
    "vaults", "pinned_oracle_pubkey",
    "latest_attestation_observed_at_unix", "seq", "log",
}
LOG_ENTRY_FIELDS = frozenset(
    {"at_unix", "vault_id", "from", "to", "detail"})
VAULT_RECORD_FIELDS = frozenset({
    # propose
    "vault_id", "asset", "state", "user_pubkey", "hp_pubkey",
    "aggregate_pubkey", "taproot_output_key", "vault_address",
    "user_payout_addresses", "mldsa_pubkey_sha256", "vault_nonce",
    "minted_value_usd_cents", "collateral_ratio_bps",
    "btc_price_usd_cents_at_propose", "required_lock_sats",
    "locked_sats", "lock_txid", "release_txid",
    "lock_chain_verified", "release_chain_verified",
    "created_at_unix",
    # lifecycle bookkeeping
    "lock_evidence", "lock_broadcast", "refund_evidence",
    "refund_broadcast", "refund_txid", "refunded_sats",
    "refund_chain_verified", "refund_settlement_evidence",
    "mint_fee_cents", "mint_oracle_pubkey", "mint_attestation",
    "mint_btc_attestation", "mint_collateral_cents", "mint_cr_bps",
    "mint_authorisation", "mint_lock_unspent_evidence",
    "burn_authorisation", "burn_lock_unspent_evidence",
    "redeem_fee_cents", "released_sats", "release_evidence",
    "release_broadcast", "liquidation", "seizure_broadcast",
    "seizure_txid", "seized_sats", "seizure_chain_verified",
    "seizure_evidence", "broadcast_attempt",
})
# Nested record shapes, for the records this module itself
# defines. The exact-shape gate above stopped at the vault
# record's top level, so an extra field one level down -- a
# "private_key" inside the stored mint attestation (a field the
# oracle signature does not bind: the canonical JSON names only
# the eight fields below), a "beneficiary" inside the liquidation
# record, a replay mark for an asset that does not exist -- still
# passed every audit and status() clean and booked further
# transitions (reproduced 2026-12-13). The same held for the
# signet.py-defined chain evidence and broadcast records --
# a "private_key" inside the stored lock evidence, a "memo"
# inside its Merkle proof, a "seed" inside its raw-tx binding
# and a "beneficiary" inside the recorded refund all booked
# clean and funded over (reproduced 2026-12-13) -- so those
# shapes are pinned here too, exactly as signet.py writes
# them, Merkle-proof/raw-tx sub-records and seizure output
# entries included.
ATTESTATION_FIELDS = frozenset({
    "asset", "price_usd_cents", "confidence_bps", "kind",
    "window_secs", "source", "observed_at_unix",
    "expires_at_unix",
})
AUTHORISATION_RECORD_FIELDS = frozenset({
    "user_pubkey", "schnorr_verified", "mldsa_signature_bytes",
    "mldsa_verified", "mldsa_pubkey_sha256",
})
LOCK_UNSPENT_EVIDENCE_FIELDS = frozenset({
    "kind", "txid", "vout_index", "spent", "confirmed",
    "block_height", "block_hash", "source",
})
LIQUIDATION_RECORD_FIELDS = frozenset({
    "cr_bps", "debt_cents", "collateral_cents",
    "fund_draw_cents", "haircut_cents",
    "collateral_sats_unsettled", "lock_unspent_evidence",
    "oracle_pubkey", "btc_attestation", "asset_attestation",
})
MERKLE_PROOF_FIELDS = frozenset({
    "txid", "block_height", "block_hash", "merkle_root", "pos",
    "branch_length", "proof_verified",
})
RAW_TX_BINDING_FIELDS = frozenset({
    "txid", "size_bytes", "sha256", "contents_verified",
})
SEIZURE_OUTPUT_FIELDS = frozenset({"address", "sats"})
BROADCAST_ATTEMPT_FIELDS = frozenset({"kind", "txid", "at_unix"})
BROADCAST_KINDS = ("lock", "release", "refund", "seizure")
# Chain evidence: signet.verify_*_tx plus the raw-tx binding
# and Merkle proof the fetch path attaches.
LOCK_EVIDENCE_FIELDS = frozenset({
    "txid", "vault_address", "vout_index", "locked_sats",
    "script_type", "block_height", "block_hash",
    "confirmations", "source", "raw_tx", "merkle_proof",
})
RELEASE_EVIDENCE_FIELDS = frozenset({
    "txid", "lock_txid", "lock_vout_index", "vault_address",
    "user_address", "locked_sats", "expected_release_sats",
    "paid_sats", "redeem_fee_sats", "onchain_fee_sats",
    "miner_fee_sats", "block_height", "block_hash",
    "confirmations", "source", "raw_tx", "merkle_proof",
})
REFUND_SETTLEMENT_EVIDENCE_FIELDS = RELEASE_EVIDENCE_FIELDS | {
    "kind", "locktime_unix",
}
SEIZURE_EVIDENCE_FIELDS = frozenset({
    "kind", "txid", "lock_txid", "lock_vout_index",
    "vault_address", "locked_sats", "outputs", "seized_sats",
    "miner_fee_sats", "onchain_fee_sats", "block_height",
    "block_hash", "confirmations", "source", "raw_tx",
    "merkle_proof",
})
# Raw-tx records: signet.validate_raw_*_tx (the recorded
# refund and every broadcast record; broadcast flips
# "broadcast"/"source" values, never the shape).
LOCK_BROADCAST_FIELDS = frozenset({
    "txid", "vault_address", "vout_index", "locked_sats",
    "required_sats", "input_count", "output_count",
    "total_output_sats", "change_sats", "vsize",
    "rbf_signaling", "locktime", "signatures_verified",
    "broadcast", "source",
})
VAULT_SPEND_RAW_FIELDS = frozenset({
    "kind", "locktime_unix", "txid", "lock_txid",
    "lock_vout_index", "vault_address", "user_address",
    "locked_sats", "expected_release_sats", "paid_sats",
    "redeem_fee_sats", "onchain_fee_sats", "miner_fee_sats",
    "vsize", "signature_verified", "broadcast", "source",
})
SEIZURE_BROADCAST_FIELDS = frozenset({
    "kind", "txid", "lock_txid", "lock_vout_index",
    "vault_address", "locked_sats", "outputs", "seized_sats",
    "miner_fee_sats", "onchain_fee_sats", "vsize",
    "signature_verified", "broadcast", "source",
})
# Vault fields holding a nested record of a shape above.
NESTED_RECORD_FIELDS = {
    "mint_attestation": ATTESTATION_FIELDS,
    "mint_btc_attestation": ATTESTATION_FIELDS,
    "mint_authorisation": AUTHORISATION_RECORD_FIELDS,
    "burn_authorisation": AUTHORISATION_RECORD_FIELDS,
    "mint_lock_unspent_evidence": LOCK_UNSPENT_EVIDENCE_FIELDS,
    "burn_lock_unspent_evidence": LOCK_UNSPENT_EVIDENCE_FIELDS,
    "liquidation": LIQUIDATION_RECORD_FIELDS,
    "lock_evidence": LOCK_EVIDENCE_FIELDS,
    "lock_broadcast": LOCK_BROADCAST_FIELDS,
    "refund_evidence": VAULT_SPEND_RAW_FIELDS,
    "refund_broadcast": VAULT_SPEND_RAW_FIELDS,
    "refund_settlement_evidence":
        REFUND_SETTLEMENT_EVIDENCE_FIELDS,
    "release_evidence": RELEASE_EVIDENCE_FIELDS,
    "release_broadcast": VAULT_SPEND_RAW_FIELDS,
    "seizure_evidence": SEIZURE_EVIDENCE_FIELDS,
    "seizure_broadcast": SEIZURE_BROADCAST_FIELDS,
    "broadcast_attempt": BROADCAST_ATTEMPT_FIELDS,
}

STATES = ("PROPOSED", "LOCKED", "MINTED", "BURNED", "RELEASED",
          "REFUNDED", "LIQUIDATED", "DEFAULTED")
# The only state changes _transition may book (None = creation).
# Non-transition records (refund/broadcast/seizure bookkeeping)
# log a self-loop from == to == the state at record time. The
# replay audit (_state_log_mismatches) holds the stored state
# field to exactly this graph.
LEGAL_TRANSITIONS = {
    None: ("PROPOSED",),
    "PROPOSED": ("LOCKED",),
    "LOCKED": ("MINTED", "REFUNDED"),
    "MINTED": ("BURNED", "LIQUIDATED", "DEFAULTED"),
    "BURNED": ("RELEASED",),
    "RELEASED": (),
    "REFUNDED": (),
    "LIQUIDATED": (),
    "DEFAULTED": (),
}


class LedgerError(Exception):
    """Any refused transition or invalid input. State is unchanged."""


class LedgerSavedDurabilityError(LedgerError):
    """Save landed; only the directory fsync after it failed.

    Distinct from every other LedgerError because the books on
    disk ARE the new ones: a caller that treats it as a plain
    refusal and re-runs the command books twice (the CLI's
    landed-broadcast report keys off this type, never off the
    message text).
    """


class LedgerBroadcastUnknownError(LedgerError):
    """A broadcast POST failed; the tx may still have landed.

    Distinct from every other LedgerError because it is not a
    refusal: the sats may already have moved, so the CLI
    reports outcome-unknown (check the txid, book it with the
    *-chain command, never sign a different spend) instead of
    the plain "refused:" an operator reads as "nothing left".
    """


def _exact_shape_violations(record, shape):
    """Extra fields in ``record`` (and its Merkle-proof /
    raw-tx / seizure-output sub-records) beyond ``shape``.

    Missing fields are not violations: legacy records predate
    later fields and the other audits judge what is claimed.
    A non-dict record violates by being unshaped at all.
    """
    if not isinstance(record, dict):
        return ["<not a record>"]
    extra = sorted(set(record) - shape)
    for field, sub_shape in (
            ("merkle_proof", MERKLE_PROOF_FIELDS),
            ("raw_tx", RAW_TX_BINDING_FIELDS)):
        sub = record.get(field)
        if isinstance(sub, dict):
            extra += [f"{field}.{name}"
                      for name in sorted(set(sub) - sub_shape)]
    outputs = record.get("outputs")
    if isinstance(outputs, list):
        for entry in outputs:
            if isinstance(entry, dict):
                extra += [f"outputs.{name}" for name in
                          sorted(set(entry)
                                 - SEIZURE_OUTPUT_FIELDS)]
    return extra


def _require_exact_shape(evidence, shape, label):
    """Refuse evidence carrying a field its writer never
    writes, before it is stored on the vault: the audits
    re-derive only the fields they know, so an extra field
    would ride inside the WP5 evidence record unaudited --
    a secret pasted there included (see NESTED_RECORD_FIELDS).
    """
    extra = _exact_shape_violations(evidence, shape)
    if extra:
        raise LedgerError(
            f"{label} carries field(s) {extra} no writer of "
            "this record writes; refusing to book unaudited "
            "content as chain evidence")


def _require_block_pin(evidence, label):
    """Chain evidence must name the block it confirmed in.

    ``signet._confirmed`` judges the hash at the source, but
    the booking paths also accept a hand-built evidence dict,
    and until 2026-12-15 a missing or malformed ``block_hash``
    booked cleanly on all four ``*_verified`` paths
    (reproduced). For the lock that is worse than a cosmetic
    gap: the recorded hash is the pin the mint/burn/
    liquidation lock-unspent recheck compares against, and a
    missing pin silently disabled that same-block comparison
    downstream. Evidence without its block pin is not
    chain-checked evidence.
    """
    block_hash = evidence.get("block_hash") \
        if isinstance(evidence, dict) else None
    if not isinstance(block_hash, str) or len(block_hash) != 64 \
            or any(c not in "0123456789abcdef"
                   for c in block_hash.lower()):
        raise LedgerError(
            f"{label} carries no valid block_hash (64 hex); "
            "a confirmation that does not name its block "
            "cannot be held to one block later, refusing to "
            "book it as chain-checked evidence")


def _require_confirmations(evidence, label):
    """Chain evidence must carry a real confirmation count.

    Refund/seizure settlement always demanded >= 1 and the
    lock path caps at MAX_CONFIRMATIONS, but until 2026-12-18
    ``release_verified`` never read the field at all: evidence
    with confirmations 0, -5, missing, 2.0, True or 10**18
    booked RELEASED with ``release_chain_verified`` True and
    passed the release-record audit clean (all reproduced) --
    an unconfirmed (or unconfirmable) spend closing the vault
    as chain-checked WP5 evidence. Refund/seizure also accepted
    10**18, a height no chain reaches. One gate, every
    settlement: an integer in 1..MAX_CONFIRMATIONS.
    """
    confirmations = evidence.get("confirmations") \
        if isinstance(evidence, dict) else None
    if isinstance(confirmations, bool) \
            or not isinstance(confirmations, int) \
            or not 1 <= confirmations <= MAX_CONFIRMATIONS:
        raise LedgerError(
            f"{label} carries confirmations "
            f"{confirmations!r}, not an integer in "
            f"1..{MAX_CONFIRMATIONS}; an unconfirmed spend "
            "settles nothing and no chain is taller than "
            "the cap, refusing to book it as chain-checked")
    return confirmations


def _canonical_hex_bytes(value, label):
    """Bytes of a one-token hex string, or LedgerError.

    ``bytes.fromhex`` silently ignores ASCII whitespace, and
    until 2026-12-18 that respelling was stored verbatim:
    a user key proposed as ``"02 5cbd..."`` passed every
    audit, yet the owner comparison in the hybrid
    authorisation could never match it, so the vault could
    never mint or burn; a spaced oracle pin likewise refused
    the canonical key forever; a spaced nonce rode into the
    record (all reproduced). The CLI already demands one
    token; the library now refuses whitespace-bearing or
    non-string hex instead of booking a bricked record.
    """
    if not isinstance(value, str) \
            or any(c.isspace() for c in value):
        raise LedgerError(
            f"{label} must be one token of hex, no "
            f"whitespace, got {value!r}")
    try:
        return bytes.fromhex(value)
    except ValueError as exc:
        raise LedgerError(f"{label} is not hex: {exc}")


def _require_int(value, label, minimum=None, maximum=None):
    """Integer-domain guard for cents / sats / bps / unix times.

    The Rust side gets this from its types (u64 cents, u64 sats);
    Python does not: until 2026-12-13 ``fund_insurance(10.5)``
    booked fractional cents into the insurance fund (and from
    there into liquidation draws and haircuts), ``propose`` with a
    float or string amount crashed with AttributeError/TypeError
    instead of refusing, and an attestation whose price was the
    string ``"72436"`` crashed the verifier the same way -- the
    canonical JSON would have formatted it identically to the
    integer, so only the type check separates the payload the
    Rust signer can produce from one it cannot. ``bool`` is
    refused too: it is an ``int`` subclass, and ``True`` is not
    one cent. Every public entry point that takes money, sats or
    a timestamp routes through here; refusals are LedgerError,
    state unchanged. (The first pass guarded only propose/lock/
    fund_insurance and the attestation fields, so a fractional
    ``now_unix`` still minted and wrote a float into the
    transition log -- the WP5 evidence record -- and the fee/
    collateral helpers still returned floats; the guard now
    covers every ``now_unix`` entry point, ``_transition`` as a
    backstop, and those helpers.)
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise LedgerError(
            f"{label} {value!r} must be an integer, not "
            f"{type(value).__name__} (cents, sats and timestamps "
            "are integer-domain; fractional or string amounts "
            "corrupt the accounting)")
    if minimum is not None and value < minimum:
        raise LedgerError(f"{label} {value} is below {minimum}")
    if maximum is not None and value > maximum:
        raise LedgerError(f"{label} {value} exceeds {maximum}")
    return value


def _require_now_unix(now_unix):
    """The CLI clock: an integer Unix time in range.

    Judged before the ledger lock is taken and before any
    dispatch (see MAX_NOW_UNIX): a refused clock creates no
    lock file, fetches no chain evidence and books nothing.
    """
    if isinstance(now_unix, bool) \
            or not isinstance(now_unix, int):
        raise LedgerError(
            f"now {now_unix!r} is not an integer Unix time")
    if not 0 <= now_unix <= MAX_NOW_UNIX:
        raise LedgerError(
            f"now {now_unix} is outside 0..{MAX_NOW_UNIX}; "
            "refusing to book against a clock no attestation "
            "could verify under")
    return now_unix


def _require_chain_cli_args(args):
    """Chain-evidence CLI arguments, judged before anything.

    Until 2026-12-14 these were judged only deep in dispatch
    (or, for ``--tip-height`` without ``--tx-json``, never):
    a mistyped invocation still created ``<ledger>.lock``,
    loaded the books and -- with a real vault -- fetched live
    chain evidence before refusing a negative fee cap, and
    ``--tip-height`` alone was silently ignored while the
    command fetched the live tip the operator believed they
    had pinned offline (all reproduced). Pairing and ranges
    are decidable locally, so they are decided first, before
    the lock file and before any network call, like --now.
    """
    tx_json = getattr(args, "tx_json", None)
    tip_height = getattr(args, "tip_height", None)
    if tx_json and tip_height is None:
        raise LedgerError(
            "--tx-json needs --tip-height (confirmations are "
            "derived from the tip, never taken from the JSON)")
    if tip_height is not None and not tx_json:
        raise LedgerError(
            "--tip-height needs --tx-json; without it the tip "
            "is fetched live and the height you named would "
            "be silently ignored")
    if tip_height is not None and not (
            0 <= tip_height <= _signet.MAX_TIP_HEIGHT):
        raise LedgerError(
            f"--tip-height {tip_height} is outside "
            f"0..{_signet.MAX_TIP_HEIGHT}; no real chain is "
            "that tall")
    fee_cap = getattr(args, "max_onchain_fee_sats", None)
    if fee_cap is not None and not (
            0 <= fee_cap <= _signet.MAX_FEE_CAP_SATS):
        raise LedgerError(
            f"--max-onchain-fee-sats {fee_cap} is outside "
            f"0..{_signet.MAX_FEE_CAP_SATS}; a negative cap "
            "refuses everything and a cap above all the sats "
            "there will ever be caps nothing (check for "
            "extra zeros)")


def _insurance_seeding_cents(detail):
    """Cents named by an INSURANCE_FUNDED log detail, or None.

    The writer books exactly "+<cents> cents" with cents in
    1..MAX_INSURANCE_FUND_CENTS (see fund_insurance), so
    anything else is hand-edited state the audits must flag,
    never crash on: until 2026-12-14 both audit sites fed
    the digit run to int() behind isdigit(), which accepts
    Unicode digits int() refuses ("\\u00b2") and says nothing
    about Python's integer-string conversion limit, so a
    5,000-digit detail crashed status() (reproduced).
    ASCII digits only, at most the 20 digits a u64 needs,
    value in range -- decided before int() ever sees it.
    """
    if not isinstance(detail, str) \
            or not detail.startswith("+") \
            or not detail.endswith(" cents"):
        return None
    amount = detail[1:-len(" cents")]
    if not amount or len(amount) > 20 \
            or any(c not in "0123456789" for c in amount):
        return None
    cents = int(amount)
    if not 1 <= cents <= MAX_INSURANCE_FUND_CENTS:
        return None
    return cents


def _require_fund_cli_args(args):
    """The fund amount, judged before anything.

    Like --now and the chain-evidence arguments: a refused
    amount (zero, negative, above the u64 fund ceiling)
    creates no <ledger>.lock beside books that may not
    exist. fund_insurance re-judges for direct-API callers
    and also caps the cumulative balance.
    """
    if getattr(args, "command", None) != "fund":
        return
    cents = args.cents
    if not 1 <= cents <= MAX_INSURANCE_FUND_CENTS:
        raise LedgerError(
            f"fund {cents} cents is outside "
            f"1..{MAX_INSURANCE_FUND_CENTS}; the insurance "
            "fund is a u64 cent balance like every other "
            "cent amount in the vault terms (check for "
            "extra zeros)")



def _require_positional_cli_args(args):
    """Positional numeric arguments, judged before anything.

    Like --now, the chain-evidence arguments and fund: a
    refused amount creates no <ledger>.lock and reads no key
    file. Only ranges decidable without the books are judged
    here; propose/lock/record_refund re-judge for direct-API
    callers.
    """
    cmd = getattr(args, "command", None)
    checks = []
    if cmd == "propose":
        checks = [("value_cents", args.value_cents, 1,
                   MAX_U64_CENTS),
                  ("btc_price_cents", args.btc_price_cents, 1,
                   MAX_U64_CENTS)]
    elif cmd == "lock":
        checks = [("locked_sats", args.locked_sats, 1,
                   MAX_VAULT_LOCK_SATS),
                  ("confirmations", args.confirmations, 1,
                   MAX_CONFIRMATIONS)]
    elif cmd == "refund-record":
        checks = [("lock_vout", args.lock_vout, 0,
                   MAX_LOCK_VOUT_INDEX),
                  ("locked_sats", args.locked_sats, 1,
                   MAX_VAULT_LOCK_SATS),
                  ("locktime_unix", args.locktime_unix,
                   MIN_TIMESTAMP_LOCKTIME, MAX_LOCKTIME_UNIX)]
    for name, value, lo, hi in checks:
        if not lo <= value <= hi:
            raise LedgerError(
                f"{name} {value} is outside {lo}..{hi}; "
                "refusing before the books are touched "
                "(check for extra zeros)")


def _require_hex_cli_args(args):
    """Hex positional arguments, judged before anything.

    Like the numeric positionals: a refused key, nonce or
    signature creates no <ledger>.lock, reads no key file and
    -- for mint/burn, whose dispatch re-asks the chain -- 
    fetches no lock-unspent evidence. Until 2026-12-14 these
    shapes were judged only deep in propose/pin_oracle/
    _verify_hybrid_authorisation, after the lock and, for
    mint/burn, after the live chain fetch, so a garbage
    Schnorr signature still touched the network before
    refusing (reproduced). One hex token of the exact byte
    length, the same rule the hex files already live under;
    whether the bytes are a curve point or a verifying
    signature is re-judged where the books are known.
    """
    cmd = getattr(args, "command", None)
    checks = []
    if cmd == "propose":
        checks = [("user_pubkey_hex", args.user_pubkey_hex, 33),
                  ("hp_pubkey_hex", args.hp_pubkey_hex, 33)]
        if args.nonce is not None:
            checks.append(("nonce", args.nonce,
                           VAULT_NONCE_BYTES))
    elif cmd == "mint":
        checks = [("oracle_pubkey_hex",
                   args.oracle_pubkey_hex, 32),
                  ("user_pubkey_hex", args.user_pubkey_hex, 32),
                  ("schnorr_signature_hex",
                   args.schnorr_signature_hex, 64)]
    elif cmd == "burn":
        checks = [("user_pubkey_hex", args.user_pubkey_hex, 32),
                  ("schnorr_signature_hex",
                   args.schnorr_signature_hex, 64)]
    elif cmd in ("liquidate", "pin-oracle"):
        checks = [("oracle_pubkey_hex",
                   args.oracle_pubkey_hex, 32)]
    for name, value, nbytes in checks:
        token = value.strip() if isinstance(value, str) else ""
        if len(token) != 2 * nbytes or any(
                c not in "0123456789abcdefABCDEF" for c in token):
            raise LedgerError(
                f"{name} must be {nbytes}-byte hex "
                f"({2 * nbytes} hex characters, one token); "
                "refusing before the books are touched")


def _require_id_cli_args(args):
    """Vault/tx ids and Signet addresses, judged before anything.

    The last unjudged positionals: until 2026-12-14 a garbage
    vault_id, txid or address still created <ledger>.lock beside
    books that may not exist and loaded the books before refusing
    (reproduced: lock-chain with three garbage positionals left
    books.json.lock and reported only "unknown vault", masking
    that every identifier was malformed; a mainnet bc1 address --
    the one string this prototype must never act on -- was judged
    only by the bound-address check deep in dispatch). Shapes are
    decidable locally: vault ids and txids are 64 hex characters
    (derive_vault_id / _is_txid), addresses must decode as
    checksum-valid Signet tb1 (decode_signet_address, which
    refuses bc1 and bad checksums). Whether the id names a real
    vault or the address is the bound one is re-judged where the
    books are known. Runs after the numeric/hex gates so their
    refusals keep naming the amount/key first.
    """
    for name in ("vault_id", "txid", "lock_txid"):
        value = getattr(args, name, None)
        if value is not None and not _signet._is_txid(value):
            raise LedgerError(
                f"{name} must be 64 hex characters; refusing "
                "before the books are touched")
    for name in ("vault_address", "user_address"):
        value = getattr(args, name, None)
        if value is not None:
            try:
                _signet.decode_signet_address(value)
            except _signet.SignetError as exc:
                raise LedgerError(
                    f"{name}: {exc}; refusing before the books "
                    "are touched")


def _require_acknowledgement_cli_args(args):
    """The --unverified-offline acknowledgement, judged first.

    The last locally decidable refusal: until 2026-12-14 a
    plain lock/release without the flag was refused only
    deep in dispatch, so it still created <ledger>.lock
    beside books that may not exist and loaded the books
    before refusing (reproduced for both commands) -- the
    one invocation that must never book caller-supplied
    numbers left a lock file behind as if it had started
    work. Whether the operator acknowledged the unverified
    path needs no books, so it is decided before the lock,
    after the amount/hex/id gates so their refusals keep
    naming the malformed argument first. Dispatch re-judges
    for direct _main callers.
    """
    cmd = getattr(args, "command", None)
    if cmd not in ("lock", "release") \
            or getattr(args, "unverified_offline", False):
        return
    if cmd == "lock":
        raise LedgerError(
            "plain lock books caller-supplied numbers with no "
            "chain check; use lock-chain for a Signet lock, or "
            "pass --unverified-offline for an offline demo "
            "(recorded UNVERIFIED, never WP5 evidence)")
    raise LedgerError(
        "plain release books a caller-supplied txid with "
        "no chain check; use release-chain for a Signet "
        "release, or pass --unverified-offline for an "
        "offline demo (recorded UNVERIFIED, never WP5 "
        "evidence)")


def _require_ledger_path_shape(path):
    """The --ledger path's shape, judged before the lock.

    Every argument was judged before the lock, but the path
    itself was not: a directory, FIFO, symlink or hard-linked
    state file was refused only by load(), after main() had
    already created ``<ledger>.lock`` beside it (all
    reproduced 2026-12-14, status and fund alike) -- a
    read-only status against a mistyped directory left a
    lock file behind as if it had started work, the exact
    side effect the missing-books gate exists to prevent.
    The shape is decidable with one lstat, so it is decided
    first, with load()'s own messages; load() re-judges
    under the lock, so a path swapped in after this check
    still refuses there. A missing path passes: a writing
    command starts fresh books, and read-only commands
    already refused it by name above.
    """
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    except OSError as exc:
        raise LedgerError(
            f"cannot read ledger state {path}: {exc}")
    if stat.S_ISLNK(st.st_mode):
        raise LedgerError(
            f"ledger state {path} is a symlink; "
            "refusing to read the books through it "
            "(save() would replace the link, not its "
            "target, and the two copies would diverge "
            "-- name the real state file)")
    if not stat.S_ISREG(st.st_mode):
        raise LedgerError(
            f"ledger state {path} is not a regular file; "
            "refusing to read the books from it")
    if st.st_nlink > 1:
        raise LedgerError(
            f"ledger state {path} has {st.st_nlink} hard "
            "links; refusing to read books another name "
            "also names (save() would replace this name and "
            "strand the other on stale books -- remove the "
            "extra link, or copy the file for a backup)")


# ---------------------------------------------------------------- math

def _round_half_up(num, den):
    return (num + den // 2) // den


def lock_sats(minted_value_usd_cents, cr_bps, btc_price_usd_cents):
    """Sats to lock; mirrors terms.rs::lock_sats exactly."""
    _require_int(minted_value_usd_cents, "minted value (cents)", 1)
    _require_int(cr_bps, "collateral ratio (bps)", 1)
    _require_int(btc_price_usd_cents, "BTC price (cents)", 1)
    if btc_price_usd_cents <= 0:
        raise LedgerError("BTC price must be positive")
    num = minted_value_usd_cents * cr_bps * SATS_PER_BTC
    den = BPS_DENOM * btc_price_usd_cents
    return _round_half_up(num, den)


def release_sats(locked_sats, redeem_fee_bps=REDEEM_FEE_BPS):
    """Sats released on burn; mirrors terms.rs::release_sats."""
    _require_int(locked_sats, "locked sats", 0)
    _require_int(redeem_fee_bps, "redeem fee (bps)")
    if not 0 <= redeem_fee_bps < BPS_DENOM:
        raise LedgerError("redeem fee must be below 100%")
    return _round_half_up(locked_sats * (BPS_DENOM - redeem_fee_bps),
                          BPS_DENOM)


def fee_cents(value_usd_cents, fee_bps):
    _require_int(value_usd_cents, "fee base value (cents)", 0)
    _require_int(fee_bps, "fee (bps)", 0, BPS_DENOM)
    return _round_half_up(value_usd_cents * fee_bps, BPS_DENOM)


def split_fee(fee):
    """(insurance, treasury) for a mint/redeem fee, WHITEPAPER.md
    fee table. An odd cent goes to the insurance fund: the fund is
    the solvency backstop, the treasury can wait a cent."""
    _require_int(fee, "fee (cents)", 0)
    insurance = _round_half_up(fee * FEE_INSURANCE_SHARE_BPS, BPS_DENOM)
    return insurance, fee - insurance


def collateral_value_cents(locked_sats, btc_price_usd_cents):
    _require_int(locked_sats, "locked sats", 0)
    _require_int(btc_price_usd_cents, "BTC price (cents)", 1)
    return _round_half_up(locked_sats * btc_price_usd_cents, SATS_PER_BTC)


def cr_bps(collateral_cents, debt_cents):
    _require_int(collateral_cents, "collateral (cents)", 0)
    _require_int(debt_cents, "debt (cents)", 1)
    return _round_half_up(collateral_cents * BPS_DENOM, debt_cents)


def _at_or_below_liquidation_line(locked_sats, btc_price_usd_cents,
                                  debt_cents_num, debt_cents_den=1):
    """Exact liquidation-line test, no rounded bps in between.

    The line is inclusive (WHITEPAPER.md sections 3.4/10.1,
    simulate.py: "LIQ = at or below the liquidation line"): a
    position sitting exactly on 150% is liquidated. Until
    2026-12-12 the ledger compared the *rounded* ``cr_bps`` and
    got the boundary backwards on both sides -- mint allowed
    exactly 15,000 bps (born liquidatable) and liquidate refused
    it. Rounding laundered the near-boundary too: collateral of
    1,499.6 cents against 1,000 minted rounds to 1,500 cents /
    15,000 bps, so a position already below the line minted and
    could not be liquidated. Cross-multiplying the exact
    rationals (collateral = locked_sats * price / SATS_PER_BTC
    cents; debt = debt_cents_num / debt_cents_den cents, the
    liquidation debt being minted * asset / mint price) decides
    the boundary with no cent or bps rounding at all. The
    recorded ``cr_bps`` stays a rounded display/accounting
    figure; it no longer gates anything.
    """
    return (locked_sats * btc_price_usd_cents * debt_cents_den
            * BPS_DENOM
            <= LIQUIDATION_CR_BPS * debt_cents_num * SATS_PER_BTC)


def _liquidation_cr_bps(locked_sats, btc_price_usd_cents,
                        minted_value_usd_cents, asset_price_usd_cents,
                        mint_price_usd_cents, collateral_cents,
                        debt_cents):
    """Recorded liquidation CR, defined even at zero rounded debt.

    Ordinarily the rounded-cent ``cr_bps``. But when the asset
    has crashed so far that the debt rounds to 0 cents, the
    position can still sit below the exact liquidation line
    (reproduced 2026-12-18: US$ 10 minted at 72,436 cents,
    asset and BTC both attested at 1 cent -- exact debt
    0.0138 cents, collateral 0.00038 cents, ~274 bps), and
    until then ``cr_bps(collateral, 0)`` raised before the
    line test, so the vault could never be liquidated at all.
    The zero-debt figure is the exact rational ratio, rounded
    half up; the audit re-derives through this same helper.
    """
    if debt_cents > 0:
        return cr_bps(collateral_cents, debt_cents)
    if minted_value_usd_cents <= 0 or asset_price_usd_cents <= 0:
        raise LedgerError("liquidation debt terms must be positive")
    return _round_half_up(
        locked_sats * btc_price_usd_cents * mint_price_usd_cents
        * BPS_DENOM,
        SATS_PER_BTC * minted_value_usd_cents
        * asset_price_usd_cents)


def derive_vault_id(user_pubkey_hex, asset, minted_value_usd_cents,
                    collateral_ratio_bps, btc_price_usd_cents,
                    lock_sats_amount, created_at_unix, nonce_hex):
    """Canonical vault id; byte-identical to terms.rs::derive_vault_id.

    sha256(domain || user_pubkey:33 || u8(asset_len) || asset ||
    minted_value:u64be || collateral_ratio:u32be || btc_price:u64be ||
    lock_sats:u64be || created_at:u64be || nonce:16). Every term is
    bound (the old ledger/Rust encodings each omitted fields the
    other had, so the same position had two ids), and the nonce
    keeps identical same-second proposals distinct instead of
    colliding in the ledger dict.
    """
    pubkey = _canonical_hex_bytes(user_pubkey_hex, "vault owner key")
    nonce = _canonical_hex_bytes(nonce_hex, "vault nonce")
    if len(pubkey) != 33 or pubkey[0] not in (0x02, 0x03):
        raise LedgerError(
            "user pubkey must be 33 compressed bytes (02/03 prefix), "
            f"got {len(pubkey)} bytes")
    if len(nonce) != VAULT_NONCE_BYTES:
        raise LedgerError(
            f"vault nonce must be {VAULT_NONCE_BYTES} bytes, "
            f"got {len(nonce)}")
    if not isinstance(asset, str):
        raise LedgerError("asset must be a string")
    asset_bytes = asset.encode()
    if not 1 <= len(asset_bytes) <= 255:
        raise LedgerError("asset must be 1..=255 bytes")
    # The preimage packs fixed-width integers (u64/u32, as in
    # terms.rs); refuse out-of-domain values as LedgerError
    # instead of crashing in to_bytes.
    _require_int(minted_value_usd_cents, "minted value (cents)",
                 0, 2**64 - 1)
    _require_int(collateral_ratio_bps, "collateral ratio (bps)",
                 0, 2**32 - 1)
    _require_int(btc_price_usd_cents, "BTC price (cents)",
                 0, 2**64 - 1)
    _require_int(lock_sats_amount, "lock sats", 0, 2**64 - 1)
    _require_int(created_at_unix, "creation time", 0, 2**64 - 1)
    preimage = (
        VAULT_ID_DOMAIN + pubkey + bytes([len(asset_bytes)]) + asset_bytes
        + minted_value_usd_cents.to_bytes(8, "big")
        + collateral_ratio_bps.to_bytes(4, "big")
        + btc_price_usd_cents.to_bytes(8, "big")
        + lock_sats_amount.to_bytes(8, "big")
        + created_at_unix.to_bytes(8, "big") + nonce)
    return hashlib.sha256(preimage).hexdigest()


# ------------------------------------------------- BIP 340 verification
# Pure-Python verify-only implementation of BIP 340 (Schnorr over
# secp256k1). Verification only: no secret keys ever enter this file.

_P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
      0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def _tagged_hash(tag, msg):
    tag_hash = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(tag_hash + tag_hash + msg).digest()


def _lift_x(x):
    if x >= _P:
        return None
    y_sq = (pow(x, 3, _P) + 7) % _P
    y = pow(y_sq, (_P + 1) // 4, _P)
    if pow(y, 2, _P) != y_sq:
        return None
    return (x, y if y % 2 == 0 else _P - y)


def _point_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and (y1 != y2 or y1 % _P == 0):
        # P + (-P), and the y == 0 doubling no secp256k1 point
        # reaches: infinity, never a slope through 0.
        return None
    # pow(x, -1, _P) is the same modular inverse Fermat's
    # pow(x, _P - 2, _P) computed, by extended Euclid instead
    # of a 256-bit exponentiation: measured 2026-12-18 at
    # 0.222 s vs 0.001 s per 200 inverses, and this inverse
    # runs once per point addition, ~400 per scalar multiply,
    # so it was ~95% of status()/mint/verify wall time.
    # Neither form is constant-time, and _point_mul already
    # branches on scalar bits; this file verifies only, and
    # no constant-time claim is made anywhere it is reused.
    if p1 == p2:
        slope = 3 * x1 * x1 * pow(2 * y1, -1, _P) % _P
    else:
        slope = (y2 - y1) * pow(x2 - x1, -1, _P) % _P
    x3 = (slope * slope - x1 - x2) % _P
    return (x3, (slope * (x1 - x3) - y1) % _P)


def _point_mul(point, scalar):
    result = None
    addend = point
    while scalar:
        if scalar & 1:
            result = _point_add(result, addend)
        addend = _point_add(addend, addend)
        scalar >>= 1
    return result


def bip340_verify(pubkey_xonly, signature, message):
    """True iff `signature` (64 bytes) is a valid BIP 340 signature
    of `message` under the x-only `pubkey_xonly` (32 bytes)."""
    if len(pubkey_xonly) != 32 or len(signature) != 64:
        return False
    point = _lift_x(int.from_bytes(pubkey_xonly, "big"))
    if point is None:
        return False
    r = int.from_bytes(signature[:32], "big")
    s = int.from_bytes(signature[32:], "big")
    if r >= _P or s >= _N:
        return False
    e = int.from_bytes(
        _tagged_hash("BIP0340/challenge",
                     signature[:32] + pubkey_xonly + message), "big") % _N
    # R = s*G - e*P ; valid iff R is not infinity, has even y, x == r.
    r_point = _point_add(_point_mul(_G, s),
                         _point_mul(point, _N - e) if e else None)
    return (r_point is not None and r_point[1] % 2 == 0
            and r_point[0] == r)


# ------------------------------------------- vault address derivation
# BIP 327 MuSig2 key aggregation + BIP 341 key-path-only TapTweak +
# BIP 350 bech32m, pure Python. This mirrors musig.rs/taproot.rs so
# the ledger can derive the ONE address a vault's lock may pay from
# the two recorded keys, instead of trusting an operator-supplied
# address string. Pinned against `mirror-vault address` for the
# secret-1/secret-2 test keys in tests/test_ledger.py.

_BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _parse_compressed_pubkey(pubkey_hex, label):
    raw = _canonical_hex_bytes(pubkey_hex, f"{label} pubkey")
    if len(raw) != 33 or raw[0] not in (0x02, 0x03):
        raise LedgerError(
            f"{label} pubkey must be 33 compressed bytes "
            f"(02/03 prefix), got {len(raw)} bytes")
    x = int.from_bytes(raw[1:], "big")
    point = _lift_x(x)
    if point is None:
        raise LedgerError(f"{label} pubkey is not a curve point")
    # _lift_x returns the even-y root; flip for the 03 prefix.
    if (point[1] % 2 == 1) != (raw[0] == 0x03):
        point = (x, _P - point[1])
    return raw, point


def musig2_aggregate_xonly(pubkey_hexes):
    """BIP 327 KeyAgg over compressed keys, x-only aggregate (bytes).

    Keys are sorted by compressed serialization (BIP 327 sorting, as
    in musig.rs); the second distinct key gets coefficient 1, every
    other key a hash-derived coefficient -- that asymmetry is what
    stops a rogue-key attack, so it is not optional detail.
    """
    parsed = [_parse_compressed_pubkey(pk, "vault party")
              for pk in pubkey_hexes]
    if len(parsed) < 2:
        raise LedgerError("a vault needs at least two party keys")
    parsed.sort(key=lambda item: item[0])
    keys = [raw for raw, _ in parsed]
    # Distinct means distinct x-coordinates, not just distinct
    # compressed serializations: P and -P differ only in the 02/03
    # prefix, and whoever knows the secret for P knows the negated
    # secret for -P, so a user/HP pair sharing an x-coordinate is
    # one secret holding both shares -- a 1-of-1 wallet wearing a
    # 2-of-2 costume, spendable alone while supply is outstanding.
    # Until 2026-12-12 only byte-identical keys were refused, so
    # proposing the HP key as the negation of the user key derived
    # a normal-looking vault address (reproduced in both this
    # module and the Rust CLI).
    if len({raw[1:] for raw in keys}) != len(keys):
        raise LedgerError(
            "vault party keys must be distinct keys with distinct "
            "x-coordinates; the same key twice, or a key and its "
            "negation (02/03 prefix flip), is one secret holding "
            "both shares of a 2-of-2 vault")
    list_hash = _tagged_hash("KeyAgg list", b"".join(keys))
    second = next((k for k in keys[1:] if k != keys[0]), bytes(33))
    aggregate = None
    for raw, point in parsed:
        if raw == second:
            coeff = 1
        else:
            coeff = int.from_bytes(_tagged_hash(
                "KeyAgg coefficient", list_hash + raw), "big") % _N
            if coeff == 0:
                raise LedgerError("MuSig2 coefficient is zero")
        aggregate = _point_add(aggregate, _point_mul(point, coeff))
    if aggregate is None:
        raise LedgerError("MuSig2 aggregate is the point at infinity")
    return aggregate[0].to_bytes(32, "big")


def taproot_output_key(internal_xonly):
    """BIP 341 key-path-only output key: internal + TapTweak*G."""
    point = _lift_x(int.from_bytes(internal_xonly, "big"))
    if point is None:
        raise LedgerError("internal key is not a curve point")
    tweak = int.from_bytes(
        _tagged_hash("TapTweak", internal_xonly), "big")
    if tweak >= _N:
        raise LedgerError("TapTweak is not a valid scalar")
    output = _point_add(point, _point_mul(_G, tweak))
    if output is None:
        raise LedgerError("Taproot output key is infinity")
    return output[0].to_bytes(32, "big")


def _bech32_signet(version, program):
    """tb1... address for a witness program (BIP 173 v0 / BIP 350 v1+).

    The checksum constant is the only difference: 1 for bech32
    (v0), 0x2bc830a3 for bech32m (v1+). Mixing them up produces an
    address every wallet rejects, so both are pinned by tests
    against the BIP 173 / Rust ``mirror-vault`` outputs.
    """
    acc = bits = 0
    data = [version]
    for byte in program:
        acc = (acc << 8) | byte
        bits += 8
        while bits >= 5:
            bits -= 5
            data.append((acc >> bits) & 31)
        acc &= (1 << bits) - 1  # spent bits never accumulate
    if bits:
        data.append((acc << (5 - bits)) & 31)
    hrp_expand = [ord(c) >> 5 for c in "tb"] + [0] + \
        [ord(c) & 31 for c in "tb"]
    const = 1 if version == 0 else 0x2BC830A3
    polymod = _signet._bech32_polymod(
        hrp_expand + data + [0] * 6) ^ const
    checksum = [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]
    return "tb1" + "".join(
        _BECH32_CHARSET[d] for d in data + checksum)


def _bech32m_signet_p2tr(output_key):
    """tb1p... address for a 32-byte witness-v1 program (BIP 350)."""
    return _bech32_signet(1, output_key)


# RIPEMD-160, pure Python fallback: hashlib only offers it when the
# OpenSSL build ships the legacy provider, and an independent
# builder without it must still derive the same payout address --
# silently skipping the binding there would reopen the diversion
# hole on exactly the machines nobody tested. Pinned against the
# standard test vectors in tests/test_ledger.py.
_RIPEMD160_R1 = (
    0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15,
    7, 4, 13, 1, 10, 6, 15, 3, 12, 0, 9, 5, 2, 14, 11, 8,
    3, 10, 14, 4, 9, 15, 8, 1, 2, 7, 0, 6, 13, 11, 5, 12,
    1, 9, 11, 10, 0, 8, 12, 4, 13, 3, 7, 15, 14, 5, 6, 2,
    4, 0, 5, 9, 7, 12, 2, 10, 14, 1, 3, 8, 11, 6, 15, 13)
_RIPEMD160_R2 = (
    5, 14, 7, 0, 9, 2, 11, 4, 13, 6, 15, 8, 1, 10, 3, 12,
    6, 11, 3, 7, 0, 13, 5, 10, 14, 15, 8, 12, 4, 9, 1, 2,
    15, 5, 1, 3, 7, 14, 6, 9, 11, 8, 12, 2, 10, 0, 4, 13,
    8, 6, 4, 1, 3, 11, 15, 0, 5, 12, 2, 13, 9, 7, 10, 14,
    12, 15, 10, 4, 1, 5, 8, 7, 6, 2, 13, 14, 0, 3, 9, 11)
_RIPEMD160_S1 = (
    11, 14, 15, 12, 5, 8, 7, 9, 11, 13, 14, 15, 6, 7, 9, 8,
    7, 6, 8, 13, 11, 9, 7, 15, 7, 12, 15, 9, 11, 7, 13, 12,
    11, 13, 6, 7, 14, 9, 13, 15, 14, 8, 13, 6, 5, 12, 7, 5,
    11, 12, 14, 15, 14, 15, 9, 8, 9, 14, 5, 6, 8, 6, 5, 12,
    9, 15, 5, 11, 6, 8, 13, 12, 5, 12, 13, 14, 11, 8, 5, 6)
_RIPEMD160_S2 = (
    8, 9, 9, 11, 13, 15, 15, 5, 7, 7, 8, 11, 14, 14, 12, 6,
    9, 13, 15, 7, 12, 8, 9, 11, 7, 7, 12, 7, 6, 15, 13, 11,
    9, 7, 15, 11, 8, 6, 6, 14, 12, 13, 5, 14, 13, 13, 7, 5,
    15, 5, 8, 11, 14, 14, 6, 14, 6, 9, 12, 9, 12, 5, 15, 8,
    8, 5, 12, 9, 12, 5, 14, 6, 8, 13, 6, 5, 15, 13, 11, 11)


def _ripemd160_pure(data):
    def rol(x, n):
        return ((x << n) | (x >> (32 - n))) & 0xFFFFFFFF

    def f(j, x, y, z):
        if j < 16:
            return x ^ y ^ z
        if j < 32:
            return (x & y) | (~x & z)
        if j < 48:
            return (x | ~y) ^ z
        if j < 64:
            return (x & z) | (y & ~z)
        return x ^ (y | ~z)

    k1 = (0x00000000, 0x5A827999, 0x6ED9EBA1, 0x8F1BBCDC, 0xA953FD4E)
    k2 = (0x50A28BE6, 0x5C4DD124, 0x6D703EF3, 0x7A6D76E9, 0x00000000)
    msg = bytearray(data)
    bit_len = len(data) * 8
    msg.append(0x80)
    while len(msg) % 64 != 56:
        msg.append(0)
    msg += bit_len.to_bytes(8, "little")
    h = [0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0]
    for off in range(0, len(msg), 64):
        words = [int.from_bytes(msg[off + 4 * i:off + 4 * i + 4],
                                "little") for i in range(16)]
        a1, b1, c1, d1, e1 = h
        a2, b2, c2, d2, e2 = h
        for j in range(80):
            t = (rol((a1 + f(j, b1, c1, d1)
                      + words[_RIPEMD160_R1[j]] + k1[j // 16])
                     & 0xFFFFFFFF, _RIPEMD160_S1[j]) + e1) & 0xFFFFFFFF
            a1, e1, d1, c1, b1 = e1, d1, rol(c1, 10), b1, t
            t = (rol((a2 + f(79 - j, b2, c2, d2)
                      + words[_RIPEMD160_R2[j]] + k2[j // 16])
                     & 0xFFFFFFFF, _RIPEMD160_S2[j]) + e2) & 0xFFFFFFFF
            a2, e2, d2, c2, b2 = e2, d2, rol(c2, 10), b2, t
        h = [(h[1] + c1 + d2) & 0xFFFFFFFF,
             (h[2] + d1 + e2) & 0xFFFFFFFF,
             (h[3] + e1 + a2) & 0xFFFFFFFF,
             (h[4] + a1 + b2) & 0xFFFFFFFF,
             (h[0] + b1 + c2) & 0xFFFFFFFF]
    return b"".join(x.to_bytes(4, "little") for x in h)


def _hash160(data):
    digest = hashlib.sha256(data).digest()
    try:
        return hashlib.new("ripemd160", digest).digest()
    except (ValueError, TypeError):  # no legacy provider
        return _ripemd160_pure(digest)


def derive_user_payout_addresses(user_pubkey_hex):
    """The only Signet addresses a release of this vault may pay.

    Both are the owner's own key: P2WPKH over the compressed key
    (what ``mirror-vault pubkey`` prints as the funding/payout
    address, BIP 173) and P2TR over the x-only key with the
    BIP 341 tweak. A release to any other address -- the HP's
    wallet included -- is a diversion, not a payout, however exact
    its amount and fee decomposition.
    """
    raw, _point = _parse_compressed_pubkey(user_pubkey_hex, "user")
    return [_bech32_signet(0, _hash160(raw)),
            _bech32m_signet_p2tr(taproot_output_key(raw[1:]))]


def derive_vault_address(user_pubkey_hex, hp_pubkey_hex):
    """The one Signet address this vault's lock may pay.

    Returns aggregate / output key / address so the record shows
    every step, not just the final string.
    """
    aggregate = musig2_aggregate_xonly(
        [user_pubkey_hex, hp_pubkey_hex])
    output = taproot_output_key(aggregate)
    return {
        "aggregate_pubkey": aggregate.hex(),
        "taproot_output_key": output.hex(),
        "vault_address": _bech32m_signet_p2tr(output),
    }


# ------------------------------------------------------- attestations

def attestation_canonical_json(att):
    """Byte-identical to oracle.rs::Attestation::canonical_json."""
    return (
        '{{"asset":"{asset}","confidence_bps":{confidence_bps},'
        '"expires_at_unix":{expires_at_unix},"kind":"{kind}",'
        '"observed_at_unix":{observed_at_unix},'
        '"price_usd_cents":{price_usd_cents},"schema":"{schema}",'
        '"source":"{source}","window_secs":{window_secs}}}'
    ).format(schema=ATTESTATION_SCHEMA, **att)


def default_max_age_secs(att):
    """Kind-aware freshness policy; mirrors oracle.rs.

    TWAP: the window itself plus a delivery grace — `observed_at`
    is the window end, so a 1-minute TWAP (ORACLE_SPEC.md §3) is
    usable for 6 minutes, a 5-minute TWAP for 10. Official close:
    OFFICIAL_CLOSE_MAX_AGE_SECS (see the constant's comment).
    """
    if att["kind"] == "twap":
        return att["window_secs"] + TWAP_GRACE_SECS
    return OFFICIAL_CLOSE_MAX_AGE_SECS


def _effective_confidence_cap(max_confidence_bps):
    """Dispersion cap for mint/liquidate: default MAX_CONFIDENCE_BPS.

    None means the spec cap, not "no cap" (that was the hole); an
    explicit value may only tighten it. Widening past the
    ORACLE_SPEC.md section 5 halt threshold, or a non-positive /
    non-integer cap, is refused rather than silently applied.
    """
    if max_confidence_bps is None:
        return MAX_CONFIDENCE_BPS
    if (isinstance(max_confidence_bps, bool)
            or not isinstance(max_confidence_bps, int)
            or not 1 <= max_confidence_bps <= MAX_CONFIDENCE_BPS):
        raise LedgerError(
            f"max_confidence_bps {max_confidence_bps!r} must be an "
            f"integer in 1..{MAX_CONFIDENCE_BPS} (ORACLE_SPEC.md "
            "section 5: disagreement over 1% halts minting; the "
            "cap may be tightened, never widened)")
    return max_confidence_bps


def _effective_max_age_secs(att, max_age_secs):
    """Freshness budget for one attestation: the kind-aware
    default is the widest policy, never a suggestion.

    None means the default. An explicit value may only tighten
    it. Until 2026-12-12 any explicit value overrode the default,
    so a caller passing the equity leg's 96h budget -- which
    ``liquidate`` shares across both legs -- verified a 3-day-old
    BTCUSD TWAP as fresh (long expiry is signer-chosen and does
    not bound age), and a 365-day budget verified a month-old
    official close. Same shape as the dispersion cap: tighten,
    never widen; a non-integer or negative budget is refused
    rather than silently applied.
    """
    default = default_max_age_secs(att)
    if max_age_secs is None:
        return default
    if (isinstance(max_age_secs, bool)
            or not isinstance(max_age_secs, int)
            or not 0 <= max_age_secs <= default):
        raise LedgerError(
            f"max_age_secs {max_age_secs!r} must be an integer "
            f"in 0..{default} for a {att['kind']} attestation "
            "(ORACLE_SPEC.md section 4: the kind-aware default "
            "is the widest freshness policy; it may be "
            "tightened, never widened)")
    return max_age_secs


def verify_attestation(signed, pinned_oracle_pubkey_hex, now_unix,
                       max_age_secs=None, max_confidence_bps=None):
    """Mirror oracle.rs::verify_attestation. Raises LedgerError.

    `signed` is {"attestation": {...}, "oracle_pubkey": hex,
    "signature": hex}. Returns the attestation dict on success.
    `max_age_secs=None` applies the kind-aware default policy
    (default_max_age_secs); an explicit value may only tighten
    it (`_effective_max_age_secs` refuses a wider budget).
    Field validation mirrors oracle.rs::Attestation::new, so the
    Python verifier accepts exactly the payloads the Rust signer
    can produce.
    """
    _require_int(now_unix, "verification time", 0, MAX_NOW_UNIX)
    if not isinstance(signed, dict):
        raise LedgerError("signed attestation must be an object")
    att = signed.get("attestation") or {}
    if not isinstance(att, dict):
        raise LedgerError("attestation must be an object")
    if signed.get("oracle_pubkey") != pinned_oracle_pubkey_hex:
        raise LedgerError("attestation signer is not the pinned oracle key")
    required = ("asset", "price_usd_cents", "confidence_bps", "kind",
                "window_secs", "source", "observed_at_unix",
                "expires_at_unix")
    if any(k not in att for k in required):
        raise LedgerError("attestation is missing required fields")
    if not set(att) <= ATTESTATION_FIELDS:
        # The canonical JSON (and so the oracle signature) names
        # only the eight fields above; an extra field would be
        # stored on the vault unsigned and unaudited, riding
        # inside the WP5 evidence record.
        raise LedgerError(
            f"attestation carries field(s) "
            f"{sorted(set(att) - ATTESTATION_FIELDS)} the oracle "
            "signature does not bind; refusing to book unsigned "
            "content as attested evidence")
    for field in ("price_usd_cents", "confidence_bps",
                  "window_secs", "observed_at_unix",
                  "expires_at_unix"):
        _require_int(att[field], f"attestation {field}")
    if att["asset"] not in PHASE1_ASSETS + ("BTCUSD",):
        raise LedgerError(f"asset {att['asset']!r} is not a Phase 1 asset")
    if att["price_usd_cents"] <= 0:
        raise LedgerError("attestation price must be positive")
    if not 0 <= att["confidence_bps"] <= BPS_DENOM:
        raise LedgerError("confidence_bps must be within 0..10000")
    if att["kind"] not in PRICE_KINDS:
        raise LedgerError(f"unknown price kind {att['kind']!r}")
    if att["kind"] == "official_close" and att["window_secs"] != 0:
        raise LedgerError("an official close has no TWAP window")
    if att["kind"] == "twap" and att["window_secs"] <= 0:
        raise LedgerError("a TWAP attestation must state its window")
    if att["kind"] == "twap" and att["window_secs"] > MAX_TWAP_WINDOW_SECS:
        raise LedgerError(
            f"TWAP window {att['window_secs']}s exceeds the "
            f"{MAX_TWAP_WINDOW_SECS}s maximum (ORACLE_SPEC.md section 3); "
            "a longer window would stretch the freshness budget")
    if att["asset"] == "BTCUSD" and att["kind"] == "official_close":
        raise LedgerError(
            "BTCUSD has no official close (24/7 market); "
            "the collateral leg must be a TWAP")
    source = att["source"]
    if (not isinstance(source, str) or not 1 <= len(source) <= 64
            or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-._"
                   for c in source)):
        # Same slug rule as oracle.rs: it is what lets the
        # canonical JSON be a plain format with no escaping.
        raise LedgerError(f"source {source!r} must be a slug [a-z0-9-._]")
    if att["expires_at_unix"] <= att["observed_at_unix"]:
        raise LedgerError("expiry must be after the observation time")
    if att["observed_at_unix"] > now_unix + MAX_CLOCK_SKEW_SECS:
        raise LedgerError("attestation is future-dated")
    if now_unix > att["expires_at_unix"]:
        raise LedgerError("attestation expired")
    max_age_secs = _effective_max_age_secs(att, max_age_secs)
    if now_unix - att["observed_at_unix"] > max_age_secs:
        raise LedgerError(
            f"attestation is stale: {att['kind']} age "
            f"{now_unix - att['observed_at_unix']}s exceeds "
            f"max {max_age_secs}s")
    if max_confidence_bps is not None:
        conf = att["confidence_bps"]
        if conf == 0:
            raise LedgerError(
                "dispersion unknown (single source) and policy sets a cap")
        if conf > max_confidence_bps:
            raise LedgerError(f"dispersion {conf} bps exceeds policy cap")
    digest = hashlib.sha256(
        attestation_canonical_json(att).encode()).digest()
    if "signature" not in signed:
        raise LedgerError("attestation carries no signature")
    pubkey = _canonical_hex_bytes(
        signed["oracle_pubkey"], "attestation oracle pubkey")
    signature = _canonical_hex_bytes(
        signed["signature"], "attestation signature")
    if not bip340_verify(pubkey, signature, digest):
        raise LedgerError("oracle signature does not verify")
    return att


def _require_phase1_provenance(att, action):
    """Refuse an attestation not claiming the spec'd source path.

    Consumer policy, not format validation: ``verify_attestation``
    stays byte-identical to the generic Rust verifier, and this
    check runs where supply is issued or seized (mint/liquidate).
    """
    expected = PHASE1_ATTESTATION_PROVENANCE.get(att["asset"])
    if expected is None or (att["kind"], att["source"]) != expected:
        raise LedgerError(
            f"{action} attestation for {att['asset']} claims "
            f"kind={att['kind']!r} source={att['source']!r}, not "
            f"the Phase 1 two-source path kind={expected[0]!r} "
            f"source={expected[1]!r} (ORACLE_SPEC.md section 2); "
            "refusing to price supply or a seizure on a print "
            "that does not claim the spec'd provenance")


def mint_message(vault):
    """Canonical mint authorisation message (Schnorr half).

    Binds the vault id (which itself binds owner, asset, value, CR,
    BTC price, required lock, creation time and nonce), the asset,
    the minted value and the required lock. The ML-DSA-65 half binds
    the same terms through ``mldsa.mint_digest``.
    """
    return (
        "satoshi-mirror/mint/v1|{vault_id}|{asset}|{value}|{lock}"
        .format(vault_id=vault["vault_id"], asset=vault["asset"],
                value=vault["minted_value_usd_cents"],
                lock=vault["required_lock_sats"])
    ).encode()


def burn_message(vault):
    """Canonical burn authorisation message (Schnorr half)."""
    return (
        "satoshi-mirror/burn/v1|{vault_id}|{asset}|{value}|{release}"
        .format(vault_id=vault["vault_id"], asset=vault["asset"],
                value=vault["minted_value_usd_cents"],
                release=release_sats(vault["locked_sats"]))
    ).encode()


def mldsa_pubkey_fingerprint(mldsa_pubkey_hex):
    """SHA-256 fingerprint of an ML-DSA-65 verifying key (hex).

    The vault records this fingerprint at propose time instead of
    the 1,952-byte key itself; mint/burn re-derive it from the
    supplied key file and refuse any other key. A malformed or
    wrong-size key is refused here, before any funding decision
    relies on it.
    """
    if not isinstance(mldsa_pubkey_hex, str):
        raise LedgerError("ML-DSA-65 pubkey must be hex")
    try:
        raw = bytes.fromhex(mldsa_pubkey_hex.strip())
    except ValueError:
        raise LedgerError("ML-DSA-65 pubkey is not hex")
    if len(raw) != ML_DSA_65_PUBLIC_KEY_BYTES:
        raise LedgerError(
            f"ML-DSA-65 pubkey must be "
            f"{ML_DSA_65_PUBLIC_KEY_BYTES} bytes, got {len(raw)}")
    return hashlib.sha256(raw).hexdigest()


def _strict_json_load(fh, label):
    """Parse JSON the way the evidence record must be read.

    Python's default parser is more permissive than JSON: a
    duplicate key silently keeps the last value (so a state file
    carrying ``"vaults": {...minted...}, "vaults": {}`` loaded as
    an empty ledger and booked further transitions -- reproduced
    2026-12-13, and a first-wins or duplicate-rejecting reader,
    e.g. serde struct decoding, sees a different record), and the
    non-JSON constants ``NaN``/``Infinity`` parse into floats no
    other JSON reader accepts. The state file is the WP5
    acceptance record, so it must mean one thing to every reader:
    duplicate keys at any depth and non-JSON constants refuse,
    and malformed JSON refuses as LedgerError, not a traceback.
    Operator-supplied evidence JSON (attestations, tx dumps)
    goes through the same parser for the same reason.
    """
    def no_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise LedgerError(
                    f"{label}: duplicate JSON key {key!r}; refusing "
                    "to guess which value the record means")
            obj[key] = value
        return obj

    def no_constants(name):
        raise LedgerError(
            f"{label}: {name} is not JSON; refusing a value no "
            "strict JSON reader can read back")

    try:
        return json.load(fh, object_pairs_hook=no_duplicates,
                         parse_constant=no_constants)
    except LedgerError:
        raise
    except RecursionError:
        # A state/evidence file can nest arrays/objects past the
        # interpreter limit; the C scanner recurses and
        # RecursionError escaped as a traceback instead of the
        # documented LedgerError refusal (reproduced
        # 14 Dec 2026). No record this ledger writes nests
        # anywhere near that deep.
        raise LedgerError(
            f"{label} nests too deeply to be a ledger record; "
            "refusing it")
    except (ValueError, UnicodeDecodeError) as exc:
        # ValueError, not only JSONDecodeError: a 5,000-digit
        # integer trips Python's int-string limit as a plain
        # ValueError, which escaped as a traceback instead of
        # this refusal (reproduced 2026-12-18).
        raise LedgerError(f"{label} is not valid JSON: {exc}")


# Top-level fields every state file this ledger ever wrote carries.
# The legacy-optional fields (fee split, oracle pin, replay marks)
# may be absent and are backfilled in __init__; a file missing a
# core field is truncated or not a ledger state at all, and load()
# refuses it visibly instead of inventing the missing books.
CORE_STATE_FIELDS = (
    "vaults", "synthetic_supply_cents", "fees_collected_cents",
    "insurance_fund_cents", "insurance_draws_cents",
    "haircuts_cents", "seq", "log",
)

# The state file is read on every CLI command, so it gets the
# same bounded-read discipline as the network fetches and the
# CLI argument files: until 2026-12-14 load() buffered it whole
# (a padded or wrong file was loaded entire before any gate
# ran), a directory escaped as an IsADirectoryError traceback,
# and a FIFO at the state path blocked the open forever (all
# reproduced). 32 MiB is thousands of Phase 1 vault records --
# far past the two-vault demo -- and save() refuses to write a
# state load() would refuse to read back, so the cap can never
# strand the books in a file the next command cannot open.
MAX_LEDGER_STATE_BYTES = 32 * 1024 * 1024


def _open_state_file(path):
    """Open the state file without ever blocking on it.

    O_NONBLOCK makes opening a FIFO return at once so the
    regular-file check can refuse it by name instead of the
    command hanging on a writer that may never come; it has
    no effect on reads from a regular file. O_NOFOLLOW
    refuses a symlinked state path: load() used to read the
    link target's books while save()'s atomic replace swapped
    the link itself for a regular file, leaving the target
    stale -- two divergent, individually valid ledgers, a
    mint booked through one invisible in the other
    (reproduced 2026-12-14: fund 700 via the link, 500 via
    the target; a dangling link loaded as a fresh ledger and
    was silently replaced the same way). The books live at
    the path named or the command refuses by name; a
    symlinked parent directory is unaffected. Raises
    FileNotFoundError for a missing file (a fresh ledger) and
    LedgerError for anything else unreadable.
    """
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK
                     | os.O_NOFOLLOW)
    except FileNotFoundError:
        raise
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise LedgerError(
                f"ledger state {path} is a symlink; "
                "refusing to read the books through it "
                "(save() would replace the link, not its "
                "target, and the two copies would diverge "
                "-- name the real state file)")
        raise LedgerError(
            f"cannot read ledger state {path}: {exc}")
    try:
        st = os.fstat(fd)
    except OSError as exc:
        os.close(fd)
        raise LedgerError(
            f"cannot read ledger state {path}: {exc}")
    if not stat.S_ISREG(st.st_mode):
        os.close(fd)
        raise LedgerError(
            f"ledger state {path} is not a regular file; "
            "refusing to read the books from it")
    if st.st_nlink > 1:
        # A hard link is the symlink divergence without the
        # link to see: two names, one inode, until save()'s
        # atomic replace gives the saved name a fresh inode
        # and strands the other name on the old books -- two
        # divergent, individually valid ledgers (reproduced
        # 2026-12-14: fund 700 via one name, 500 via the
        # other). The books have exactly one name or the
        # command refuses; a backup that hard-links the state
        # (rsync --link-dest and kin) must copy it instead.
        os.close(fd)
        raise LedgerError(
            f"ledger state {path} has {st.st_nlink} hard "
            "links; refusing to read books another name "
            "also names (save() would replace this name and "
            "strand the other on stale books -- remove the "
            "extra link, or copy the file for a backup)")
    return os.fdopen(fd, "rb")


def _read_state_bytes(path):
    """State file bytes under the cap, or FileNotFoundError."""
    with _open_state_file(path) as fh:
        try:
            raw = fh.read(MAX_LEDGER_STATE_BYTES + 1)
        except OSError as exc:
            raise LedgerError(
                f"cannot read ledger state {path}: {exc}")
    if len(raw) > MAX_LEDGER_STATE_BYTES:
        raise LedgerError(
            f"ledger state {path} is over the "
            f"{MAX_LEDGER_STATE_BYTES}-byte cap; refusing to "
            "buffer it whole (archive the old books visibly "
            "and start a fresh state file)")
    return raw


def _state_file_hash(path):
    """SHA-256 of the state file, streamed under the cap.

    Returns None for a missing file and a sentinel that
    matches no loaded hash for an over-cap file, so the
    stale-writer gate refuses without buffering either.
    """
    try:
        fh = _open_state_file(path)
    except FileNotFoundError:
        return None
    digest = hashlib.sha256()
    total = 0
    with fh:
        while True:
            try:
                chunk = fh.read(1024 * 1024)
            except OSError as exc:
                raise LedgerError(
                    f"cannot read ledger state {path}: {exc}")
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_LEDGER_STATE_BYTES:
                return "over-cap"
            digest.update(chunk)
    return digest.hexdigest()


# ------------------------------------------------------------- ledger

class Ledger:
    def __init__(self, state=None):
        if state is not None and not isinstance(state, dict):
            raise LedgerError(
                f"ledger state must be a JSON object, not "
                f"{type(state).__name__}; refusing to treat it as "
                "a fresh empty ledger")
        self.state = state if state is not None else {
            "vaults": {},
            "synthetic_supply_cents": 0,
            "fees_collected_cents": 0,
            "insurance_fees_cents": 0,
            "treasury_fees_cents": 0,
            "insurance_fund_cents": 0,
            "insurance_draws_cents": 0,
            "haircuts_cents": 0,
            "pinned_oracle_pubkey": None,
            "latest_attestation_observed_at_unix": {},
            "seq": 0,
            "log": [],
        }

        # State files written before the fee split lack these.
        self.state.setdefault("insurance_fees_cents", 0)
        self.state.setdefault("treasury_fees_cents", 0)
        # State files written before oracle pinning lack this; a
        # minted vault in such a file is flagged in status().
        self.state.setdefault("pinned_oracle_pubkey", None)
        # State files written before attestation replay protection
        # lack this; the effective high-water mark also scans the
        # recorded mint/liquidation attestations, so a legacy file
        # gains the guard on load instead of trusting the new key.
        if not isinstance(
                self.state.get(
                    "latest_attestation_observed_at_unix"), dict):
            self.state["latest_attestation_observed_at_unix"] = {}
        # abspath -> sha256 of the file bytes this ledger was
        # loaded from (None = the file was missing at load).
        # save() refuses to overwrite a file that changed since
        # the load: the CLI file lock serialises CLI commands,
        # but a direct-API writer (or a hand edit) between load
        # and save was silently erased by the stale save
        # (reproduced 2026-12-13: two loads, fund 500 saved,
        # fund 700 from the stale copy saved over it, books
        # read 700 -- the 500, and any mint/broadcast/refund
        # booking in between, gone with no flag).
        self._loaded_hashes = {}

    @staticmethod
    def _is_oracle_pubkey(value):
        if not isinstance(value, str) or value != value.lower() \
                or any(c.isspace() for c in value):
            return False
        try:
            raw = bytes.fromhex(value)
        except ValueError:
            return False
        return len(raw) == 32 \
            and _lift_x(int.from_bytes(raw, "big")) is not None

    def _oracle_pin_mismatches(self):
        """Why the recorded oracle pin is not the logged pin.

        ``pin_oracle`` writes the field and one ``ORACLE_PINNED``
        log entry naming the same key, and never appends a
        second entry (re-pinning the same key is idempotent,
        a different key is refused). Until 2026-12-13 nothing
        re-read that entry: editing the field to an attacker's
        key -- log still naming the real oracle -- minted on
        attacker-signed prices with no status flag, because the
        signer-mismatch audit compares the mint signer against
        the edited field (reproduced); deleting the field let
        ``pin_oracle`` re-pin a different key over the logged
        pin, appending a second entry nothing flagged. The pin
        is only a trust root if the field is held to the entry
        that recorded the out-of-band decision, so any of --
        field with no entry, entry with no (or a different)
        field, more than one entry, a malformed key on either
        side, an unreadable log while a pin is claimed -- is a
        mismatch. Honest limit: editing field and log entry
        together still passes; the log is evidence, not a
        signature. Defensive by design -- malformed records
        flag instead of crashing.
        """
        field = self.state.get("pinned_oracle_pubkey")
        log = self.state.get("log")
        if not isinstance(log, list):
            return ["<log>"] if field is not None else []
        pins = [entry.get("detail") for entry in log
                if isinstance(entry, dict)
                and entry.get("vault_id") is None
                and entry.get("to") == "ORACLE_PINNED"]
        mismatches = []
        if len(pins) > 1:
            mismatches.append("duplicate ORACLE_PINNED entries")
        if pins and not self._is_oracle_pubkey(pins[0]):
            mismatches.append("malformed ORACLE_PINNED entry")
        if field is not None and not self._is_oracle_pubkey(field):
            mismatches.append("malformed pinned_oracle_pubkey")
        if field is not None and not pins:
            mismatches.append(
                "pinned_oracle_pubkey with no ORACLE_PINNED entry")
        if pins and field != pins[0]:
            mismatches.append(
                "pinned_oracle_pubkey is not the logged pin")
        return mismatches

    def pin_oracle(self, pubkey_hex, now_unix):
        """Pin the one oracle key this ledger trusts, out of band.

        Until 2026-12-12 the "pinned" key was supplied per call --
        and the runbook told the operator to read it from the
        attestation JSON itself, so the signer pinned itself: any
        fresh key could sign a fake SPY/BTC price and mint
        undercollateralised supply or liquidate a healthy vault,
        and ``verify_attestation`` would happily agree the signer
        matched the "pin". The pin now lives in ledger state,
        recorded once (``pin-oracle``, key read from the oracle
        key file via ``oracle_fetch.py --pubkey-only``, never from
        an attestation), and mint/liquidate refuse any other key.
        Re-pinning the same key is idempotent; a different key is
        refused -- rotation is a deliberate, visible act (new
        ledger / Phase 2 threshold set), never a silent swap.
        """
        _require_int(now_unix, "oracle pin time", 0, MAX_NOW_UNIX)
        pin_mismatches = self._oracle_pin_mismatches()
        if pin_mismatches:
            raise LedgerError(
                f"oracle pin record {pin_mismatches} does not "
                "re-derive from the ORACLE_PINNED log entry; "
                "refusing to pin over a pin that was edited, "
                "deleted or duplicated after the fact (fix the "
                "state file visibly first -- rotation needs a "
                "new ledger or a Phase 2 threshold-set change)")
        if not isinstance(pubkey_hex, str):
            raise LedgerError("oracle pubkey must be hex")
        pubkey_hex = pubkey_hex.strip().lower()
        raw = _canonical_hex_bytes(pubkey_hex, "oracle pubkey")
        if len(raw) != 32 or _lift_x(int.from_bytes(raw, "big")) is None:
            raise LedgerError(
                "oracle pubkey must be a 32-byte x-only BIP 340 "
                "public key (a curve point)")
        pinned = self.state.get("pinned_oracle_pubkey")
        if pinned is not None:
            if pinned != pubkey_hex:
                raise LedgerError(
                    "a different oracle key is already pinned in "
                    "this ledger; refusing to swap it silently "
                    "(rotation needs a new ledger or a Phase 2 "
                    "threshold-set change)")
            return {"pinned_oracle_pubkey": pinned,
                    "already_pinned": True}
        self.state["pinned_oracle_pubkey"] = pubkey_hex
        self.state["log"].append({
            "at_unix": now_unix, "vault_id": None, "from": None,
            "to": "ORACLE_PINNED", "detail": pubkey_hex})
        return {"pinned_oracle_pubkey": pubkey_hex,
                "already_pinned": False}

    def _require_pinned_oracle(self, supplied_pubkey_hex, action,
                               require_pin=False):
        """Effective oracle key for ``action``, checked vs the pin.

        With a pin recorded, any other supplied key is refused
        before any attestation is even verified. Without a pin,
        the library path (tests, WP6 demo) still works but the
        vault is flagged ``oracle_unpinned_vaults`` in status(),
        so it can never pass as WP5 evidence; the operator CLI
        passes ``require_pin=True`` and refuses outright.
        """
        pin_mismatches = self._oracle_pin_mismatches()
        if pin_mismatches:
            raise LedgerError(
                f"oracle pin record {pin_mismatches} does not "
                f"re-derive from the ORACLE_PINNED log entry; "
                f"refusing to {action} against a pin that was "
                "edited, deleted or duplicated after the fact "
                "(fix the state file visibly first)")
        supplied = (supplied_pubkey_hex or "").strip().lower()
        pinned = self.state.get("pinned_oracle_pubkey")
        if pinned is None:
            if require_pin:
                raise LedgerError(
                    f"no oracle key is pinned in this ledger; "
                    f"refusing to {action} against a key read "
                    "from the attestation itself (pin it first: "
                    "oracle_fetch.py --pubkey-only, then "
                    "ledger.py pin-oracle)")
            return supplied
        if supplied != pinned:
            raise LedgerError(
                f"oracle key supplied for {action} is not the "
                "key pinned in this ledger; refusing (a "
                "self-declared signer is not the oracle)")
        return pinned

    @staticmethod
    def _recorded_attestations(vault):
        liquidation = vault.get("liquidation") or {}
        for att in (vault.get("mint_attestation"),
                    vault.get("mint_btc_attestation"),
                    liquidation.get("btc_attestation"),
                    liquidation.get("asset_attestation")):
            if isinstance(att, dict) \
                    and isinstance(att.get("asset"), str) \
                    and isinstance(att.get("observed_at_unix"), int) \
                    and not isinstance(
                        att.get("observed_at_unix"), bool):
                yield att

    def _latest_attestation_observed_at(self, asset):
        """Newest accepted observation for ``asset`` in this ledger.

        The stored high-water mark is only a cache: recorded
        mint/liquidation attestations count too, so a pre-guard
        state file (or a hand-lowered cache) cannot re-open the
        replay window.
        """
        candidates = []
        stored = self.state.get(
            "latest_attestation_observed_at_unix", {}).get(asset)
        if isinstance(stored, int) and not isinstance(stored, bool):
            candidates.append(stored)
        for vault in self.state.get("vaults", {}).values():
            for att in self._recorded_attestations(vault):
                if att["asset"] == asset:
                    candidates.append(att["observed_at_unix"])
        return max(candidates) if candidates else None

    def _require_attestation_not_replayed(self, att, action):
        """Refuse a print older than one this ledger already used.

        Freshness alone is a window, not an ordering: an official
        close stays usable for 96h, so without this check the
        operator could mint on Monday's close and then liquidate
        the same vault on Friday's higher close -- still fresh,
        correctly signed, and never the current price. The same
        selection applies in reverse (an older low close hiding
        debt) and to the BTCUSD leg inside its shorter window.
        Equal timestamps stay legal: one close can mint several
        vaults, and a liquidation may mark to the mint close.
        """
        latest = self._latest_attestation_observed_at(att["asset"])
        if latest is not None \
                and att["observed_at_unix"] < latest:
            raise LedgerError(
                f"{action} attestation for {att['asset']} was "
                f"observed at {att['observed_at_unix']}, older "
                f"than the {latest} print this ledger already "
                "accepted; refusing to price on a replayed "
                "attestation (fetch the current print)")

    def _record_accepted_attestations(self, attestations):
        latest = self.state.setdefault(
            "latest_attestation_observed_at_unix", {})
        if not isinstance(latest, dict):
            latest = {}
            self.state["latest_attestation_observed_at_unix"] = latest
        for att in attestations:
            current = latest.get(att["asset"])
            if not isinstance(current, int) \
                    or isinstance(current, bool) \
                    or att["observed_at_unix"] > current:
                latest[att["asset"]] = att["observed_at_unix"]

    def _replayed_attestation_vaults(self):
        """Vault keys priced on a print older than one accepted.

        ``_require_attestation_not_replayed`` refuses to create
        these at mint/liquidate, but until 2026-12-13 a
        pre-guard or hand-edited record was only *flagged* in
        ``status()``: editing a second vault's mint leg a day
        backwards -- still fresh inside the 96h official-close
        window and naming the same price, so the mint-record
        audit re-derived clean -- lit
        ``replayed_attestation_vaults`` and still booked
        further transitions (reproduced). Freshness is a
        window, not an ordering, so the ordering is re-derived
        from the log: walk transitions in log order, and a
        mint/liquidation leg observed before the newest print
        an earlier transition accepted for that asset flags its
        vault; a liquidation leg older than its own mint leg
        flags even when the log is missing the mint entry.
        Equal timestamps stay legal (one close can mint several
        vaults; a liquidation may mark to the mint close).
        Defensive by design -- malformed records are skipped
        here and flagged by their own audits, never a crash.
        """
        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        replayed = set()
        latest_by_asset = {}
        log = self.state.get("log")
        if isinstance(log, list):
            for entry in log:
                if not isinstance(entry, dict):
                    continue
                vault = vaults.get(entry.get("vault_id"))
                if not isinstance(vault, dict):
                    continue
                if entry.get("to") == "MINTED":
                    atts = (vault.get("mint_attestation"),
                            vault.get("mint_btc_attestation"))
                elif entry.get("to") in ("LIQUIDATED",
                                         "DEFAULTED"):
                    liquidation = vault.get("liquidation")
                    if not isinstance(liquidation, dict):
                        liquidation = {}
                    atts = (liquidation.get("btc_attestation"),
                            liquidation.get("asset_attestation"))
                else:
                    continue
                for att in atts:
                    if not isinstance(att, dict) \
                            or not isinstance(
                                att.get("asset"), str) \
                            or not isinstance(
                                att.get("observed_at_unix"), int) \
                            or isinstance(
                                att.get("observed_at_unix"), bool):
                        continue
                    latest = latest_by_asset.get(att["asset"])
                    if latest is not None and \
                            att["observed_at_unix"] < latest:
                        replayed.add(vault.get("vault_id"))
                    if latest is None or \
                            att["observed_at_unix"] > latest:
                        latest_by_asset[att["asset"]] = \
                            att["observed_at_unix"]
        for vid, vault in vaults.items():
            if not isinstance(vault, dict):
                continue
            liquidation = vault.get("liquidation")
            if not isinstance(liquidation, dict):
                liquidation = {}
            for mint_att, liq_att in (
                    (vault.get("mint_attestation"),
                     liquidation.get("asset_attestation")),
                    (vault.get("mint_btc_attestation"),
                     liquidation.get("btc_attestation"))):
                if isinstance(mint_att, dict) \
                        and isinstance(liq_att, dict) \
                        and isinstance(
                            mint_att.get("observed_at_unix"), int) \
                        and not isinstance(
                            mint_att.get("observed_at_unix"), bool) \
                        and isinstance(
                            liq_att.get("observed_at_unix"), int) \
                        and not isinstance(
                            liq_att.get("observed_at_unix"), bool) \
                        and liq_att["observed_at_unix"] \
                        < mint_att["observed_at_unix"]:
                    replayed.add(vid)
        return sorted(replayed, key=str)

    def _collect_fee(self, fee):
        insurance, treasury = split_fee(fee)
        self.state["fees_collected_cents"] += fee
        self.state["insurance_fees_cents"] += insurance
        self.state["treasury_fees_cents"] += treasury
        self.state["insurance_fund_cents"] += insurance
        return insurance, treasury

    def _accounting_audit(self):
        """(negative_fields, mismatch_fields) for the books.

        Conservation identities the transitions maintain by
        construction, re-derived from the vault records so a
        hand-edited or pre-guard state file cannot pass as WP5
        evidence: supply is exactly the MINTED vaults' value net
        of the mint fee (burn/liquidate remove the same amount
        mint added); total draws/haircuts are exactly the
        liquidation records'; fees collected are exactly the
        recorded per-vault mint/redeem fees (each re-derived from
        the minted value), each split half is exactly its share
        of those fees, and the fund balance is exactly the
        seeded total (the ``INSURANCE_FUNDED`` log entries --
        seeding is operator input, but it is logged input) plus
        the insurance share of fees minus the recorded draws.
        Until 2026-12-13 only the split-sum was checked, so a
        hand-inflated fund -- or fees and split inflated
        consistently -- passed clean and liquidation drew
        against coverage that never existed (reproduced). One
        legacy exception: a pre-split file whose split fields
        are both zero while fees were collected unsplit cannot
        re-derive the fee/fund identities and is not flagged
        for that alone. Defensive by design -- corrupt records
        flag a mismatch instead of crashing the audit.
        """
        def sane_int(value):
            return (isinstance(value, int)
                    and not isinstance(value, bool))

        negative = sorted(
            field for field in ACCOUNTING_FIELDS
            if sane_int(self.state.get(field))
            and self.state[field] < 0)
        mismatch = set()
        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return negative, sorted(ACCOUNTING_FIELDS)
        expected_supply = 0
        expected_draws = 0
        expected_haircuts = 0
        expected_fees = 0
        expected_insurance_fees = 0
        expected_treasury_fees = 0
        for vault in vaults.values():
            if not isinstance(vault, dict):
                mismatch.update(ACCOUNTING_FIELDS)
                continue
            # Fee records: mint fee exists exactly on vaults that
            # minted, redeem fee exactly on vaults that burned.
            # A missing, misplaced or mis-sized record means the
            # fee totals cannot re-derive from the vaults.
            minted_value = vault.get("minted_value_usd_cents")
            for key, bps, states in (
                    ("mint_fee_cents", MINT_FEE_BPS,
                     ("MINTED", "BURNED", "RELEASED",
                      "LIQUIDATED", "DEFAULTED")),
                    ("redeem_fee_cents", REDEEM_FEE_BPS,
                     ("BURNED", "RELEASED"))):
                recorded = vault.get(key)
                if vault.get("state") in states:
                    if not sane_int(recorded) or recorded < 0 \
                            or not sane_int(minted_value) \
                            or minted_value < 0 \
                            or recorded != fee_cents(
                                minted_value, bps):
                        mismatch.add("fees_collected_cents")
                        continue
                elif recorded is not None:
                    mismatch.add("fees_collected_cents")
                    continue
                else:
                    continue
                insurance, treasury = split_fee(recorded)
                expected_fees += recorded
                expected_insurance_fees += insurance
                expected_treasury_fees += treasury
            if vault.get("state") == "MINTED":
                minted = vault.get("minted_value_usd_cents")
                if not sane_int(minted) or minted < 0:
                    mismatch.add("synthetic_supply_cents")
                else:
                    fee = fee_cents(minted, MINT_FEE_BPS)
                    recorded_fee = vault.get("mint_fee_cents")
                    if recorded_fee is not None \
                            and recorded_fee != fee:
                        mismatch.add("synthetic_supply_cents")
                    expected_supply += minted - fee
            liquidation = vault.get("liquidation")
            if liquidation is not None:
                if not isinstance(liquidation, dict):
                    mismatch.update(("insurance_draws_cents",
                                     "haircuts_cents"))
                else:
                    for field, key in (
                            ("insurance_draws_cents",
                             "fund_draw_cents"),
                            ("haircuts_cents", "haircut_cents")):
                        value = liquidation.get(key)
                        if not sane_int(value) or value < 0:
                            mismatch.add(field)
                        elif field == "insurance_draws_cents":
                            expected_draws += value
                        else:
                            expected_haircuts += value
            elif vault.get("state") in ("LIQUIDATED", "DEFAULTED"):
                mismatch.update(("insurance_draws_cents",
                                 "haircuts_cents"))
        for field, expected in (
                ("synthetic_supply_cents", expected_supply),
                ("insurance_draws_cents", expected_draws),
                ("haircuts_cents", expected_haircuts)):
            if self.state.get(field) != expected:
                mismatch.add(field)
        fees = self.state.get("fees_collected_cents")
        insurance_fees = self.state.get("insurance_fees_cents")
        treasury_fees = self.state.get("treasury_fees_cents")
        # Pre-split legacy: fees collected unsplit (both halves
        # zero) predate the split and the per-vault fee records
        # cannot re-derive them; anything else must conserve.
        pre_split_legacy = (
            sane_int(fees) and fees > 0
            and insurance_fees == 0 and treasury_fees == 0)
        if not pre_split_legacy:
            for field, expected in (
                    ("fees_collected_cents", expected_fees),
                    ("insurance_fees_cents",
                     expected_insurance_fees),
                    ("treasury_fees_cents",
                     expected_treasury_fees)):
                if self.state.get(field) != expected:
                    mismatch.add(field)
            # Fund = seeded (logged) + insurance fee share
            # - recorded draws. A malformed seeding entry makes
            # the balance unprovable, which flags the same way.
            seeded = 0
            log = self.state.get("log")
            if not isinstance(log, list):
                mismatch.add("insurance_fund_cents")
            else:
                for entry in log:
                    if not isinstance(entry, dict) \
                            or entry.get("to") \
                            != "INSURANCE_FUNDED":
                        continue
                    seeded_cents = _insurance_seeding_cents(
                        entry.get("detail"))
                    if seeded_cents is None:
                        mismatch.add("insurance_fund_cents")
                    else:
                        seeded += seeded_cents
            if self.state.get("insurance_fund_cents") != (
                    seeded + expected_insurance_fees
                    - expected_draws):
                mismatch.add("insurance_fund_cents")
        else:
            mismatch.difference_update((
                "fees_collected_cents", "insurance_fees_cents",
                "treasury_fees_cents", "insurance_fund_cents"))
        return negative, sorted(mismatch)

    def _vault_identity_mismatches(self):
        """Vault keys whose record is not the vault its id names.

        ``propose`` binds every term into the id (owner, asset,
        minted value, target CR, propose BTC price, required
        lock, creation time, nonce -- see ``derive_vault_id``),
        but until 2026-12-13 nothing ever re-derived it: editing
        ``minted_value_usd_cents`` +10% after the lock minted
        1,099 cents of supply against collateral sized for
        1,000, the fee re-derived from the edited value, and
        the conservation audit passed clean (reproduced); a
        cloned MINTED record under a second key likewise
        double-counted supply once the totals were edited to
        match. The id is only a binding if it is checked, so a
        record counts as itself only when its key, its recorded
        ``vault_id`` and the id re-derived from its recorded
        terms all agree, the required lock re-derives from
        value/CR/price, and the terms are ones ``propose``
        would have accepted (Phase 1 asset, Class A CR floor,
        required lock between the dust floor and MAX_MONEY).
        The lock bounds were the missing half until
        2026-12-13: a hand-built pre-guard record sizing a
        38-sat required lock -- id, bindings and creation
        entry all consistent, ``dust_lock_vaults`` flagging
        it -- still locked and minted supply against an
        output no standard relay policy carries (reproduced),
        because the identity audit re-derived the dust
        amount faithfully instead of asking whether
        ``propose`` would ever have written it.
        A legacy record missing the nonce/owner cannot prove
        its identity and flags the same way. Defensive by
        design -- malformed records flag instead of crashing.
        """
        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        mismatches = []
        for vid, vault in vaults.items():
            try:
                if not isinstance(vault, dict) \
                        or vault.get("vault_id") != vid \
                        or vault.get("asset") not in PHASE1_ASSETS \
                        or not isinstance(
                            vault.get("collateral_ratio_bps"), int) \
                        or isinstance(
                            vault.get("collateral_ratio_bps"), bool) \
                        or vault["collateral_ratio_bps"] \
                        < CLASS_A_TARGET_CR_BPS \
                        or vault.get("required_lock_sats") != lock_sats(
                            vault.get("minted_value_usd_cents"),
                            vault.get("collateral_ratio_bps"),
                            vault.get(
                                "btc_price_usd_cents_at_propose")) \
                        or not MIN_VAULT_LOCK_SATS \
                        <= vault.get("required_lock_sats") \
                        <= MAX_VAULT_LOCK_SATS \
                        or derive_vault_id(
                            vault.get("user_pubkey"),
                            vault.get("asset"),
                            vault.get("minted_value_usd_cents"),
                            vault.get("collateral_ratio_bps"),
                            vault.get(
                                "btc_price_usd_cents_at_propose"),
                            vault.get("required_lock_sats"),
                            vault.get("created_at_unix"),
                            vault.get("vault_nonce")) != vid:
                    mismatches.append(vid)
            except (LedgerError, TypeError, ValueError):
                mismatches.append(vid)
        return sorted(mismatches, key=str)

    def _state_log_mismatches(self):
        """Vault keys whose stored state is not where its log ends.

        Every transition is checked against the stored ``state``
        field and appends to the log, but until 2026-12-13
        nothing checked the field against the log: editing a
        LIQUIDATED vault back to MINTED (and restoring the
        supply figure to match) passed the conservation and
        identity audits clean -- both derive from the edited
        field -- and a second liquidation drew another 99,992
        cents from the insurance fund for the same position
        (reproduced; the same resurrection re-burns or re-mints
        a closed vault). The log is the evidence record, so a
        vault counts as being in a state only when replaying
        its log entries through LEGAL_TRANSITIONS (self-loops
        for non-transition records) lands exactly there: a
        missing creation entry, a ``from`` that is not the
        replayed state, an illegal jump, an entry naming an
        unknown vault, or a final state the log never reached
        all flag. Defensive by design -- malformed log entries
        flag instead of crashing.
        """
        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        log = self.state.get("log")
        if not isinstance(log, list):
            return sorted(vaults, key=str) or ["<log>"]
        replayed = {vid: None for vid in vaults}
        mismatches = set()
        for entry in log:
            if not isinstance(entry, dict):
                mismatches.add("<log>")
                continue
            vid = entry.get("vault_id")
            if vid is None:
                # Ledger-level records (oracle pin, insurance
                # seeding) name no vault; anything else with no
                # vault is not a record this ledger writes.
                if entry.get("to") not in ("ORACLE_PINNED",
                                           "INSURANCE_FUNDED"):
                    mismatches.add("<log>")
                continue
            if vid not in replayed:
                mismatches.add(str(vid))
                continue
            current = replayed[vid]
            frm, to = entry.get("from"), entry.get("to")
            if frm != current or not (
                    (to == current and current is not None)
                    or to in LEGAL_TRANSITIONS.get(current, ())):
                mismatches.add(vid)
            # Keep replaying from the recorded destination so
            # one bad entry flags its vault once, not every
            # honest entry after it.
            if to in STATES:
                replayed[vid] = to
        for vid, vault in vaults.items():
            if not isinstance(vault, dict) \
                    or replayed[vid] != vault.get("state"):
                mismatches.add(vid)
        return sorted(mismatches, key=str)

    def _log_chronology_mismatches(self):
        """Vault keys whose log timeline is not one this ledger writes.

        Every booking path stamps its entry with a non-negative
        integer ``now_unix`` and ``_require_monotonic_vault_time``
        refuses a stamp before the vault's last recorded event,
        so an honest log has integer stamps and each vault's
        entries never run backwards in log order. Until
        2026-12-13 ``status()`` flagged violations
        (``out_of_order_log_vaults`` /
        ``non_integer_log_timestamps``) but nothing gated on
        them: editing the lock entry a second before the
        proposal -- or to a fractional stamp, which the
        monotonic floor silently skips when computing the next
        transition's earliest legal now -- lit the flag and
        still booked further transitions (reproduced), on a
        timeline whose attestation-freshness and refund-lead
        gates may have been evaluated against a backdated now.
        Ledger-level entries (oracle pin, insurance seeding)
        carry no per-vault timeline, so only their stamp shape
        is held; interleaved vaults may legitimately go
        backwards against each other, so order is per vault,
        never global. Defensive by design -- malformed entries
        flag instead of crashing.
        """
        log = self.state.get("log")
        if not isinstance(log, list):
            return ["<log>"]
        mismatches = set()
        latest_by_vault = {}
        for entry in log:
            if not isinstance(entry, dict):
                mismatches.add("<log>")
                continue
            vid, at = entry.get("vault_id"), entry.get("at_unix")
            if not isinstance(at, int) or isinstance(at, bool) \
                    or at < 0:
                mismatches.add(
                    str(vid) if vid is not None else "<log>")
                continue
            if vid is None:
                continue
            latest = latest_by_vault.get(vid)
            if latest is not None and at < latest:
                mismatches.add(str(vid))
            if latest is None or at > latest:
                latest_by_vault[vid] = at
        return sorted(mismatches)

    def _liquidation_record_mismatches(self):
        """Vault keys whose liquidation record does not re-derive.

        The conservation audit sums the recorded draws/haircuts,
        but until 2026-12-13 nothing re-derived the record
        itself: moving a LIQUIDATED vault's whole 99,992-cent
        draw into its haircut (totals and fund balance edited to
        match) passed every audit clean and restored the fund
        to its pre-liquidation balance -- coverage the next
        liquidation would draw a second time, while the record
        claimed holders bore a haircut they never bore
        (reproduced). A liquidation record counts only when it
        re-derives end to end: present exactly on LIQUIDATED /
        DEFAULTED vaults; debt from minted value scaled by the
        recorded asset attestation over the mint price;
        collateral and CR from the booked lock at the recorded
        BTC attestation; the position at or below the
        liquidation line; draw + haircut exactly the gap;
        DEFAULTED exactly when the haircut is positive; the
        unsettled sats either the whole lock or zero (seizure
        booked); and the draw exactly ``min(gap, fund)`` with
        the fund reconstructed at that point in the log
        (seedings and insurance fee shares logged before the
        liquidation entry, minus earlier draws -- later
        seedings cannot retroactively cover an earlier gap).
        The attestation legs re-derive too, the way the mint
        legs already did: until 2026-12-13 only the arithmetic
        was re-derived, so editing a liquidation leg to a
        single-vendor source, 50% dispersion or a day-old BTC
        print -- and the recorded oracle key to a foreign one
        -- lit the wrong-source / wide-dispersion / stale
        status flags yet still booked further transitions on
        top (reproduced; a flag nobody is forced to read is
        not a gate), and a price edit with debt/draw/totals
        adjusted to match passed clean because the log detail
        naming the booked figures was never read back. Both
        legs must claim the Phase 1 provenance with dispersion
        inside the cap, have been fresh and unexpired at the
        logged liquidation time, and not predate the mint legs
        they mark against; the recorded oracle key must be the
        pinned key when a pin exists (a well-formed key
        otherwise); and exactly one MINTED -> LIQUIDATED /
        DEFAULTED entry must name the booked CR, debt,
        collateral, draw and haircut identically.
        The fund reconstruction is skipped only where another
        audit already blocks booking: a malformed seeding entry
        (conservation flags the fund) or pre-split legacy fees.
        Defensive by design -- malformed records flag instead
        of crashing.
        """
        def sane_int(value):
            return (isinstance(value, int)
                    and not isinstance(value, bool))

        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        # Fund balance just before each liquidation entry, from
        # log order alone. ``None`` = unprovable from here on.
        fund_before = {}
        fund = 0
        fees = self.state.get("fees_collected_cents")
        pre_split_legacy = (
            sane_int(fees) and fees > 0
            and self.state.get("insurance_fees_cents") == 0
            and self.state.get("treasury_fees_cents") == 0)
        if pre_split_legacy:
            fund = None
        log = self.state.get("log")
        liq_entries = {}
        if isinstance(log, list):
            for entry in log:
                if isinstance(entry, dict) \
                        and entry.get("from") == "MINTED" \
                        and entry.get("to") in ("LIQUIDATED",
                                                "DEFAULTED"):
                    liq_entries.setdefault(
                        entry.get("vault_id"), []).append(entry)
                if not isinstance(entry, dict) or fund is None:
                    if isinstance(entry, dict) and entry.get("to") \
                            in ("LIQUIDATED", "DEFAULTED"):
                        fund_before.setdefault(
                            entry.get("vault_id"), None)
                    continue
                to, frm = entry.get("to"), entry.get("from")
                vid = entry.get("vault_id")
                if to == "INSURANCE_FUNDED" and vid is None:
                    seeded_cents = _insurance_seeding_cents(
                        entry.get("detail"))
                    fund = fund + seeded_cents \
                        if seeded_cents is not None else None
                elif (frm, to) in (("LOCKED", "MINTED"),
                                   ("MINTED", "BURNED")):
                    vault = vaults.get(vid)
                    minted = vault.get("minted_value_usd_cents") \
                        if isinstance(vault, dict) else None
                    if not sane_int(minted) or minted < 0:
                        fund = None
                    else:
                        bps = MINT_FEE_BPS if to == "MINTED" \
                            else REDEEM_FEE_BPS
                        fund += split_fee(
                            fee_cents(minted, bps))[0]
                elif to in ("LIQUIDATED", "DEFAULTED") \
                        and frm == "MINTED":
                    fund_before[vid] = fund
                    vault = vaults.get(vid)
                    liq = vault.get("liquidation") \
                        if isinstance(vault, dict) else None
                    draw = liq.get("fund_draw_cents") \
                        if isinstance(liq, dict) else None
                    fund = fund - draw if sane_int(draw) \
                        and draw >= 0 else None
        mismatches = []
        for vid, vault in vaults.items():
            if not isinstance(vault, dict):
                mismatches.append(vid)
                continue
            liq = vault.get("liquidation")
            if vault.get("state") not in ("LIQUIDATED",
                                          "DEFAULTED"):
                if liq is not None:
                    mismatches.append(vid)
                continue
            try:
                btc_att = liq["btc_attestation"]
                asset_att = liq["asset_attestation"]
                mint_price = vault["mint_attestation"][
                    "price_usd_cents"]
                debt = _round_half_up(
                    vault["minted_value_usd_cents"]
                    * asset_att["price_usd_cents"], mint_price)
                collateral = collateral_value_cents(
                    vault["locked_sats"],
                    btc_att["price_usd_cents"])
                gap = max(0, debt - collateral)
                draw = liq["fund_draw_cents"]
                haircut = liq["haircut_cents"]
                before = fund_before.get(vid)
                entries = liq_entries.get(vid, [])
                entry = entries[0] if len(entries) == 1 else {}
                liq_time = entry.get("at_unix")
                ratio = _liquidation_cr_bps(
                    vault["locked_sats"],
                    btc_att["price_usd_cents"],
                    vault["minted_value_usd_cents"],
                    asset_att["price_usd_cents"], mint_price,
                    collateral, debt)
                detail = (
                    f"CR {ratio} bps, debt "
                    f"{debt} cents, collateral {collateral} "
                    f"cents, fund draw {draw} cents, haircut "
                    f"{haircut} cents")
                legs_ok = sane_int(liq_time) and all(
                    isinstance(leg, dict)
                    and (leg.get("kind"), leg.get("source"))
                    == PHASE1_ATTESTATION_PROVENANCE.get(
                        leg.get("asset"))
                    and sane_int(leg.get("price_usd_cents"))
                    and leg["price_usd_cents"] >= 1
                    and sane_int(leg.get("confidence_bps"))
                    and 1 <= leg["confidence_bps"]
                    <= MAX_CONFIDENCE_BPS
                    and sane_int(leg.get("observed_at_unix"))
                    and sane_int(leg.get("expires_at_unix"))
                    and leg["observed_at_unix"]
                    <= liq_time + MAX_CLOCK_SKEW_SECS
                    and liq_time <= leg["expires_at_unix"]
                    and liq_time - leg["observed_at_unix"]
                    <= default_max_age_secs(leg)
                    for leg in (asset_att, btc_att))
                # Marking to a print older than the mint leg it
                # revalues is a replay, however fresh it claims
                # to be; equal timestamps stay legal (marking to
                # the mint close).
                mint_legs = (vault.get("mint_attestation"),
                             vault.get("mint_btc_attestation"))
                not_replayed = all(
                    isinstance(mint_leg, dict)
                    and sane_int(mint_leg.get("observed_at_unix"))
                    and leg["observed_at_unix"]
                    >= mint_leg["observed_at_unix"]
                    for leg, mint_leg in zip(
                        (asset_att, btc_att), mint_legs))
                pinned = self.state.get("pinned_oracle_pubkey")
                oracle_ok = (
                    liq.get("oracle_pubkey") == pinned
                    if pinned else self._is_oracle_pubkey(
                        liq.get("oracle_pubkey")))
                if not isinstance(liq, dict) \
                        or len(entries) != 1 \
                        or entry.get("to") != vault.get("state") \
                        or not legs_ok \
                        or not not_replayed \
                        or not oracle_ok \
                        or not isinstance(entry.get("detail"), str) \
                        or not entry["detail"].startswith(detail) \
                        or btc_att.get("asset") != "BTCUSD" \
                        or asset_att.get("asset") \
                        != vault.get("asset") \
                        or not sane_int(mint_price) \
                        or mint_price < 1 \
                        or any(not sane_int(liq.get(key))
                               or liq[key] < 0
                               for key in ("cr_bps", "debt_cents",
                                           "collateral_cents",
                                           "fund_draw_cents",
                                           "haircut_cents",
                                           "collateral_sats_"
                                           "unsettled")) \
                        or liq["debt_cents"] != debt \
                        or liq["collateral_cents"] != collateral \
                        or liq["cr_bps"] != ratio \
                        or not _at_or_below_liquidation_line(
                            vault["locked_sats"],
                            btc_att["price_usd_cents"],
                            vault["minted_value_usd_cents"]
                            * asset_att["price_usd_cents"],
                            mint_price) \
                        or draw + haircut != gap \
                        or (haircut > 0) != (
                            vault["state"] == "DEFAULTED") \
                        or liq["collateral_sats_unsettled"] not in (
                            0, vault["locked_sats"]) \
                        or (before is not None
                            and draw != min(gap, before)):
                    mismatches.append(vid)
            except (KeyError, TypeError, ValueError, LedgerError,
                    AttributeError):
                mismatches.append(vid)
        return sorted(mismatches, key=str)

    def _mint_record_mismatches(self):
        """Vault keys whose mint record does not re-derive.

        The liquidation audit re-derives debt from the recorded
        mint attestation, but until 2026-12-13 nothing checked
        that record itself: editing the mint price 10x up (the
        stored attestation carries no signature to re-verify)
        shrank the debt basis 10x, so a vault at a real 60%
        collateral ratio after a BTC crash presented as 600%
        and liquidation refused a position deep below the line
        -- the fund and the holders lost the seizure the math
        exists to book (reproduced; no status flag fired). A
        mint record counts only when it re-derives end to end:
        present exactly on vaults that minted; both legs claim
        the Phase 1 provenance with dispersion inside the cap;
        both were fresh and unexpired at the logged mint time;
        collateral and CR re-derive from the booked lock at
        the recorded BTC price and sit above the liquidation
        line (a vault is never born liquidatable); and the
        mint log entry -- written at mint, before any edit --
        names the same fee, asset price, source, collateral,
        CR and BTC price. Honest limit, same as the state/log
        audit: rewriting record and log consistently still
        passes -- the log is evidence, not a signature; Phase 2
        needs the signed envelope stored and re-verified (or
        the log anchored). Defensive by design -- malformed
        records flag instead of crashing.
        """
        def sane_int(value):
            return (isinstance(value, int)
                    and not isinstance(value, bool))

        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        mint_entries = {}
        log = self.state.get("log")
        if isinstance(log, list):
            for entry in log:
                if isinstance(entry, dict) \
                        and entry.get("from") == "LOCKED" \
                        and entry.get("to") == "MINTED":
                    mint_entries.setdefault(
                        entry.get("vault_id"), entry)
        minted_states = ("MINTED", "BURNED", "RELEASED",
                         "LIQUIDATED", "DEFAULTED")
        record_keys = ("mint_attestation", "mint_btc_attestation",
                       "mint_collateral_cents", "mint_cr_bps")
        mismatches = []
        for vid, vault in vaults.items():
            if not isinstance(vault, dict):
                mismatches.append(vid)
                continue
            if vault.get("state") not in minted_states:
                if any(vault.get(key) is not None
                       for key in record_keys):
                    mismatches.append(vid)
                continue
            try:
                att = vault["mint_attestation"]
                btc_att = vault["mint_btc_attestation"]
                entry = mint_entries[vid]
                mint_time = entry["at_unix"]
                collateral = collateral_value_cents(
                    vault["locked_sats"],
                    btc_att["price_usd_cents"])
                mint_cr = cr_bps(
                    collateral,
                    vault["minted_value_usd_cents"])
                fee = fee_cents(
                    vault["minted_value_usd_cents"], MINT_FEE_BPS)
                detail = (
                    f"mint fee {fee} cents, attested "
                    f"{att['asset']} {att['price_usd_cents']} "
                    f"cents via {att['source']}; collateral "
                    f"{collateral} cents, CR {mint_cr} bps at "
                    f"attested BTC "
                    f"{btc_att['price_usd_cents']} cents; hybrid "
                    "authorisation verified (Schnorr + "
                    "ML-DSA-65)")
                legs_ok = all(
                    isinstance(leg, dict)
                    and (leg.get("kind"), leg.get("source"))
                    == PHASE1_ATTESTATION_PROVENANCE.get(
                        leg.get("asset"))
                    and sane_int(leg.get("price_usd_cents"))
                    and leg["price_usd_cents"] >= 1
                    and sane_int(leg.get("confidence_bps"))
                    and 1 <= leg["confidence_bps"]
                    <= MAX_CONFIDENCE_BPS
                    and sane_int(leg.get("observed_at_unix"))
                    and sane_int(leg.get("expires_at_unix"))
                    and leg["observed_at_unix"]
                    <= mint_time + MAX_CLOCK_SKEW_SECS
                    and mint_time <= leg["expires_at_unix"]
                    and mint_time - leg["observed_at_unix"]
                    <= default_max_age_secs(leg)
                    for leg in (att, btc_att))
                # The recorded signer re-derives too: the pinned
                # key when a pin exists, a well-formed key
                # otherwise -- editing it to a foreign key lit
                # only the oracle-key status flag and still
                # booked (reproduced 2026-12-13).
                pinned = self.state.get("pinned_oracle_pubkey")
                oracle_ok = (
                    vault.get("mint_oracle_pubkey") == pinned
                    if pinned else self._is_oracle_pubkey(
                        vault.get("mint_oracle_pubkey")))
                if not sane_int(mint_time) \
                        or not oracle_ok \
                        or att.get("asset") != vault.get("asset") \
                        or btc_att.get("asset") != "BTCUSD" \
                        or not legs_ok \
                        or vault.get("mint_collateral_cents") \
                        != collateral \
                        or vault.get("mint_cr_bps") != mint_cr \
                        or _at_or_below_liquidation_line(
                            vault["locked_sats"],
                            btc_att["price_usd_cents"],
                            vault["minted_value_usd_cents"]) \
                        or not isinstance(entry.get("detail"), str) \
                        or not entry["detail"].startswith(detail):
                    mismatches.append(vid)
            except (KeyError, TypeError, ValueError, LedgerError,
                    AttributeError):
                mismatches.append(vid)
        return sorted(mismatches, key=str)

    def _lock_record_mismatches(self):
        """Vault keys whose booked lock does not re-derive.

        ``locked_sats`` is the collateral basis every later
        transition divides by -- mint re-prices it, burn sizes
        the release from it, liquidation sizes the draw from
        it -- but until 2026-12-13 nothing checked the record
        before mint: the mint-record audit catches an edit
        after mint (recorded collateral no longer re-derives),
        yet editing ``locked_sats`` 10x up while LOCKED minted
        cleanly after a BTC crash, presenting a real 60%
        collateral ratio as 600% and defeating the
        born-liquidatable gate the mint-time BTC leg exists
        for (reproduced; no status flag fired). The lock's
        provenance was the same hole one field over, found
        later the same day: ``lock_chain_verified`` was read
        back as stored, so flipping it True on a caller-
        supplied lock (log still naming it UNVERIFIED, no
        evidence recorded) dropped the vault from
        ``unverified_lock_vaults`` with no flag firing, and
        flipping it False on a chain-checked lock minted
        with no recorded refund -- the mint gate that demands
        a unilateral exit keys on that flag (both reproduced).
        A lock record counts only when it re-derives end to
        end: absent exactly on PROPOSED vaults (zero sats, no
        txid, no chain evidence, not chain-verified); on
        locked vaults an integer amount between the required
        lock (itself never below the dust floor -- a booked
        dust lock is an output that could never have relayed,
        however consistent its log entry) and MAX_MONEY
        under a 64-hex txid, named
        identically -- txid, amount and a positive
        confirmation count -- by the PROPOSED -> LOCKED log
        entry written when the lock booked; provenance
        consistent both ways -- chain-verified only with a
        log entry that does not name the lock UNVERIFIED and
        recorded evidence naming this txid and amount,
        unverified only with the UNVERIFIED entry and no
        evidence (a pre-flag legacy record is judged by its
        entry and evidence, a partial legacy evidence record
        only on the fields it carries); and no recorded
        lock/broadcast/refund evidence naming a different
        UTXO or amount.
        Honest limit, same as the mint-record audit: rewriting
        record and log consistently still passes -- Phase 2
        needs the log anchored. Defensive by design --
        malformed records flag instead of crashing.
        """
        def sane_int(value):
            return (isinstance(value, int)
                    and not isinstance(value, bool))

        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        lock_entries = {}
        log = self.state.get("log")
        if isinstance(log, list):
            for entry in log:
                if isinstance(entry, dict) \
                        and entry.get("from") == "PROPOSED" \
                        and entry.get("to") == "LOCKED":
                    lock_entries.setdefault(
                        entry.get("vault_id"), entry)
        locked_states = ("LOCKED", "MINTED", "BURNED",
                         "RELEASED", "REFUNDED", "LIQUIDATED",
                         "DEFAULTED")
        mismatches = []
        for vid, vault in vaults.items():
            if not isinstance(vault, dict):
                mismatches.append(vid)
                continue
            if vault.get("state") not in locked_states:
                if vault.get("locked_sats") not in (0, None) \
                        or vault.get("lock_txid") is not None \
                        or vault.get("lock_evidence") is not None \
                        or vault.get("lock_chain_verified"):
                    mismatches.append(vid)
                continue
            try:
                locked = vault["locked_sats"]
                txid = vault["lock_txid"]
                detail = lock_entries[vid].get("detail")
                prefix = f"lock {txid} {locked} sats ("
                rest = detail[len(prefix):] \
                    if isinstance(detail, str) \
                    and detail.startswith(prefix) else ""
                unverified_entry = rest.endswith(
                    " conf) [UNVERIFIED caller-supplied, "
                    "not chain-checked]")
                verified_entry = not unverified_entry \
                    and rest.endswith(" conf)")
                for suffix in (" conf) [UNVERIFIED caller-"
                               "supplied, not chain-checked]",
                               " conf)"):
                    if rest.endswith(suffix):
                        rest = rest[:-len(suffix)]
                        break
                # Provenance both ways (see docstring): the
                # flag, the log entry's UNVERIFIED marker and
                # the recorded evidence must tell one story.
                # A pre-flag record has no flag to flip, so its
                # entry and evidence decide, as status() has
                # always read legacy records.
                flag = vault.get("lock_chain_verified")
                evidence = vault.get("lock_evidence")
                if flag is True:
                    provenance_ok = (
                        verified_entry
                        and isinstance(evidence, dict)
                        and evidence.get("txid") == txid
                        and evidence.get("locked_sats") == locked)
                elif flag is False:
                    provenance_ok = (unverified_entry
                                     and evidence is None)
                elif "lock_chain_verified" not in vault:
                    provenance_ok = (
                        (verified_entry
                         and isinstance(evidence, dict)
                         and evidence.get("txid") == txid)
                        or (unverified_entry
                            and evidence is None))
                else:
                    provenance_ok = False
                evidence_ok = True
                for key, txid_key in (
                        ("lock_evidence", "txid"),
                        ("lock_broadcast", "txid"),
                        ("refund_evidence", "lock_txid")):
                    evidence = vault.get(key)
                    if evidence is None:
                        continue
                    if not isinstance(evidence, dict) \
                            or (txid_key in evidence
                                and evidence[txid_key] != txid) \
                            or ("locked_sats" in evidence
                                and evidence["locked_sats"]
                                != locked):
                        evidence_ok = False
                if not sane_int(locked) \
                        or not sane_int(
                            vault.get("required_lock_sats")) \
                        or locked < vault["required_lock_sats"] \
                        or locked < MIN_VAULT_LOCK_SATS \
                        or locked > MAX_VAULT_LOCK_SATS \
                        or not isinstance(txid, str) \
                        or len(txid) != 64 \
                        or any(c not in "0123456789abcdef"
                               for c in txid.lower()) \
                        or not rest.isdigit() \
                        or int(rest) < 1 \
                        or not evidence_ok \
                        or not provenance_ok:
                    mismatches.append(vid)
            except (KeyError, TypeError, ValueError, LedgerError,
                    AttributeError):
                mismatches.append(vid)
        return sorted(mismatches, key=str)

    def _release_record_mismatches(self):
        """Vault keys whose booked release does not re-derive.

        ``released_sats`` is the round trip's closing figure --
        the number WP5 reads as "the user got the collateral
        back, minus the redeem fee" -- but until 2026-12-13
        nothing checked it after booking: editing it 10x up
        and flipping ``release_chain_verified`` to True on a
        caller-supplied (UNVERIFIED) release passed every
        audit, dropped the vault from
        ``unverified_release_vaults``, and booked further
        transitions on top (reproduced). A release record
        counts only when it re-derives end to end: absent
        exactly on non-RELEASED vaults (no txid, no amount, no
        evidence, not chain-verified; a recorded broadcast is
        legal only while BURNED or after the release it
        names); on RELEASED vaults a 64-hex txid and an
        integer amount in 1..nominal (nominal =
        ``release_sats(locked_sats)``) named identically by
        the BURNED -> RELEASED log entry, with provenance
        consistent both ways -- the plain path books exactly
        the nominal amount, unverified, with no evidence; the
        chain path books the evidence's paid amount with the
        fee decomposition summing to the nominal, and
        ``release_chain_verified`` true only with that
        evidence present (a partial legacy evidence record is
        judged only on the fields it carries, but it must
        carry txid and paid amount). Honest limit, same as
        the lock-record audit: rewriting record and log
        consistently still passes -- Phase 2 needs the log
        anchored. Defensive by design -- malformed records
        flag instead of crashing.
        """
        def sane_int(value):
            return (isinstance(value, int)
                    and not isinstance(value, bool))

        def hex64(value):
            return (isinstance(value, str) and len(value) == 64
                    and all(c in "0123456789abcdef"
                            for c in value.lower()))

        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        release_entries = {}
        log = self.state.get("log")
        if isinstance(log, list):
            for entry in log:
                if isinstance(entry, dict) \
                        and entry.get("from") == "BURNED" \
                        and entry.get("to") == "RELEASED":
                    release_entries.setdefault(
                        entry.get("vault_id"), entry)
        mismatches = []
        for vid, vault in vaults.items():
            if not isinstance(vault, dict):
                mismatches.append(vid)
                continue
            broadcast = vault.get("release_broadcast")
            if vault.get("state") != "RELEASED":
                if vault.get("release_txid") is not None \
                        or vault.get("released_sats") not in (0, None) \
                        or vault.get("release_evidence") is not None \
                        or vault.get("release_chain_verified") \
                        or (broadcast is not None
                            and vault.get("state") != "BURNED"):
                    mismatches.append(vid)
                continue
            try:
                txid = vault["release_txid"]
                released = vault["released_sats"]
                locked = vault["locked_sats"]
                nominal = release_sats(locked)
                detail = release_entries[vid].get("detail")
                evidence = vault.get("release_evidence")
                verified = vault.get("release_chain_verified")
                ok = (hex64(txid) and sane_int(released)
                      and sane_int(locked)
                      and 1 <= released <= nominal
                      and isinstance(detail, str))
                if ok and verified is True:
                    # Chain path: evidence present, naming this
                    # txid and paid amount; decomposition fields
                    # judged when carried.
                    prefix = (f"release {txid} paid {released} "
                              f"sats to ")
                    marker = (f" (nominal {nominal}, on-chain "
                              f"fee ")
                    fee_text = ""
                    if detail.startswith(prefix) \
                            and marker in detail \
                            and detail.endswith(
                                " conf, chain-checked)"):
                        fee_text = detail.split(marker, 1)[1] \
                            .split(", ", 1)[0]
                    ok = (isinstance(evidence, dict)
                          and evidence.get("txid") == txid
                          and evidence.get("paid_sats") == released
                          and fee_text.isdigit()
                          and released + int(fee_text) == nominal
                          and ("confirmations" not in evidence
                               or (sane_int(
                                       evidence["confirmations"])
                                   and 1 <= evidence[
                                       "confirmations"]
                                   <= MAX_CONFIRMATIONS))
                          and all(
                              evidence.get(key) == want
                              for key, want in (
                                  ("lock_txid",
                                   vault.get("lock_txid")),
                                  ("locked_sats", locked),
                                  ("expected_release_sats",
                                   nominal),
                                  ("onchain_fee_sats",
                                   nominal - released),
                                  ("miner_fee_sats",
                                   locked - released),
                                  ("redeem_fee_sats",
                                   locked - nominal))
                              if key in evidence))
                elif ok:
                    # Plain path: exactly nominal, unverified,
                    # no evidence, log says so.
                    ok = (verified is False
                          and evidence is None
                          and released == nominal
                          and detail == (
                              f"release {txid} {nominal} sats "
                              "[UNVERIFIED caller-supplied, "
                              "not chain-checked]"))
                if ok and broadcast is not None:
                    ok = (isinstance(broadcast, dict)
                          and broadcast.get("txid") == txid)
                if not ok:
                    mismatches.append(vid)
            except (KeyError, TypeError, ValueError, LedgerError,
                    AttributeError):
                mismatches.append(vid)
        return sorted(mismatches, key=str)

    def _authorisation_record_mismatches(self):
        """Vault keys whose hybrid-authorisation records do not
        re-derive.

        Mint and burn verify both halves before booking, but
        the record they store carries only flags -- no
        signature is kept to re-verify -- and until 2026-12-13
        nothing checked even the flags afterwards: deleting
        ``mint_authorisation`` from a MINTED vault passed every
        audit and the vault burned cleanly, and flipping
        ``burn_authorisation`` to unverified under a foreign
        key released the collateral (reproduced; no status flag
        fired -- the ML-DSA flags only inspect records that
        are present). A record counts only when it is present
        exactly on the vaults whose transition it authorised
        (mint: every state past LOCKED; burn: BURNED/RELEASED
        only), carries exactly the fields
        ``_verify_hybrid_authorisation`` writes, names the
        recorded owner as signer, records both halves verified
        with a full ML-DSA-65 signature size, and carries the
        ML-DSA-65 fingerprint bound at propose (when a pin
        exists; unpinned library-path records stay flagged by
        ``mldsa_unpinned_vaults``) -- the same fingerprint at
        mint and burn, so the post-quantum half cannot change
        keys between issuance and exit. The burn record must
        also match the MINTED -> BURNED log entry's release
        amount and verified-authorisation claim. Honest limit,
        same as the other record audits: a record fabricated
        consistently with the log still passes -- the flags
        are evidence the check ran, not the signatures;
        Phase 2 needs the signed envelope stored. Defensive
        by design -- malformed records flag instead of
        crashing.
        """
        def hex64(value):
            return (isinstance(value, str) and len(value) == 64
                    and all(c in "0123456789abcdef"
                            for c in value.lower()))

        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        burn_entries = {}
        log = self.state.get("log")
        if isinstance(log, list):
            for entry in log:
                if isinstance(entry, dict) \
                        and entry.get("from") == "MINTED" \
                        and entry.get("to") == "BURNED":
                    burn_entries.setdefault(
                        entry.get("vault_id"), entry)
        minted_states = ("MINTED", "BURNED", "RELEASED",
                         "LIQUIDATED", "DEFAULTED")
        burned_states = ("BURNED", "RELEASED")
        record_keys = {"user_pubkey", "schnorr_verified",
                       "mldsa_signature_bytes", "mldsa_verified",
                       "mldsa_pubkey_sha256"}
        mismatches = []
        for vid, vault in vaults.items():
            if not isinstance(vault, dict):
                mismatches.append(vid)
                continue
            try:
                owner = vault.get("user_pubkey")
                pin = vault.get("mldsa_pubkey_sha256")
                fingerprints = []
                ok = True
                for key, states in (
                        ("mint_authorisation", minted_states),
                        ("burn_authorisation", burned_states)):
                    record = vault.get(key)
                    if vault.get("state") not in states:
                        ok = ok and record is None
                        continue
                    ok = ok and isinstance(record, dict) \
                        and set(record) == record_keys \
                        and isinstance(owner, str) \
                        and len(owner) == 66 \
                        and isinstance(record.get("user_pubkey"),
                                       str) \
                        and record["user_pubkey"].lower() \
                        == owner[2:].lower() \
                        and record.get("schnorr_verified") is True \
                        and record.get("mldsa_verified") is True \
                        and record.get("mldsa_signature_bytes") \
                        == ML_DSA_65_SIGNATURE_BYTES \
                        and hex64(record.get(
                            "mldsa_pubkey_sha256")) \
                        and (pin is None or record.get(
                            "mldsa_pubkey_sha256") == pin)
                    if isinstance(record, dict):
                        fingerprints.append(
                            record.get("mldsa_pubkey_sha256"))
                ok = ok and len(set(fingerprints)) <= 1
                if ok and vault.get("state") in burned_states:
                    detail = burn_entries[vid].get("detail")
                    ok = isinstance(detail, str) and detail.startswith(
                        f"release "
                        f"{release_sats(vault['locked_sats'])} "
                        "sats; hybrid authorisation verified "
                        "(Schnorr + ML-DSA-65)")
                if not ok:
                    mismatches.append(vid)
            except (KeyError, TypeError, ValueError, LedgerError,
                    AttributeError):
                mismatches.append(vid)
        return sorted(mismatches, key=str)

    def _refund_record_mismatches(self):
        """Vault keys whose pre-signed refund record does not
        re-derive.

        ``record_refund`` validates the refund before booking
        it -- signature verified, bound vault/payout addresses,
        full lock back, timestamp locktime at least 6h ahead --
        and the mint gate re-reads the stored locktime so supply
        is not born against collateral the user can spend alone
        almost immediately. Until 2026-12-13 nothing checked
        the stored record against the log entry written when it
        booked: editing ``locktime_unix`` a year into the
        future (log still naming the real locktime 6h out)
        minted a minute before the actual refund matured, with
        no status flag (reproduced); deleting the record let a
        different refund be recorded over the logged one,
        hiding the earlier locktime that still governs on
        chain. A refund record counts only when exactly one
        log entry names it identically (txid, lock UTXO, paid
        of locked sats, payout address, locktime), the entry
        is a self-loop booked while PROPOSED/LOCKED/MINTED with
        the 6h lead holding at that time, and the record still
        satisfies every field ``record_refund`` gated on --
        including agreement with any broadcast/booked lock.
        Absent record + absent entry is the ordinary unfunded
        or offline vault (``no_refund_vaults`` judges that);
        either one without the other mismatches. Honest limit,
        same as the other record audits: rewriting record and
        log consistently still passes -- Phase 2 needs the log
        anchored. Defensive by design -- malformed records
        flag instead of crashing.
        """
        def sane_int(value):
            return (isinstance(value, int)
                    and not isinstance(value, bool))

        def hex64(value):
            return (isinstance(value, str) and len(value) == 64
                    and all(c in "0123456789abcdef"
                            for c in value.lower()))

        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        entries = {}
        log = self.state.get("log")
        if isinstance(log, list):
            for entry in log:
                if isinstance(entry, dict) \
                        and isinstance(entry.get("detail"), str) \
                        and entry["detail"].startswith(
                            "pre-signed refund "):
                    entries.setdefault(
                        entry.get("vault_id"), []).append(entry)
        mismatches = []
        for vid, vault in vaults.items():
            if not isinstance(vault, dict):
                mismatches.append(vid)
                continue
            evidence = vault.get("refund_evidence")
            logged = entries.get(vid, [])
            if evidence is None and not logged:
                continue
            try:
                entry = logged[0] if len(logged) == 1 else {}
                locked = evidence.get("locked_sats") \
                    if isinstance(evidence, dict) else None
                paid = evidence.get("paid_sats") \
                    if isinstance(evidence, dict) else None
                locktime = evidence.get("locktime_unix") \
                    if isinstance(evidence, dict) else None
                detail = (
                    f"pre-signed refund {evidence.get('txid')} "
                    f"recorded: spends lock "
                    f"{evidence.get('lock_txid')}:"
                    f"{evidence.get('lock_vout_index')}, pays "
                    f"{paid} of {locked} sats to "
                    f"{evidence.get('user_address')} after "
                    f"locktime {locktime}"
                    if isinstance(evidence, dict) else None)
                ok = (
                    isinstance(evidence, dict)
                    and len(logged) == 1
                    and entry.get("from") == entry.get("to")
                    and entry.get("from") in (
                        "PROPOSED", "LOCKED", "MINTED")
                    and sane_int(entry.get("at_unix"))
                    and entry["at_unix"] >= 0
                    and entry.get("detail") == detail
                    and evidence.get("kind") == "refund"
                    and evidence.get("signature_verified") is True
                    and not evidence.get("broadcast")
                    and hex64(evidence.get("txid"))
                    and hex64(evidence.get("lock_txid"))
                    and evidence["txid"].lower()
                    != evidence["lock_txid"].lower()
                    and sane_int(evidence.get("lock_vout_index"))
                    and evidence["lock_vout_index"] >= 0
                    and sane_int(locked)
                    and sane_int(vault.get("required_lock_sats"))
                    and vault["required_lock_sats"] <= locked
                    <= MAX_VAULT_LOCK_SATS
                    and sane_int(paid) and 0 < paid <= locked
                    and evidence.get("expected_release_sats")
                    == locked
                    and evidence.get("redeem_fee_sats") == 0
                    and sane_int(locktime)
                    and locktime >= MIN_TIMESTAMP_LOCKTIME
                    and locktime >= entry["at_unix"]
                    + REFUND_MIN_LEAD_SECS
                    and evidence.get("vault_address")
                    == vault.get("vault_address")
                    and not self._vault_address_mismatch(vault)
                    and evidence.get("user_address") in
                    derive_user_payout_addresses(
                        vault.get("user_pubkey"))
                    and all(
                        evidence.get(key) == locked - paid
                        for key in ("miner_fee_sats",
                                    "onchain_fee_sats")
                        if key in evidence))
                if ok and vault.get("lock_broadcast") is not None:
                    broadcast = vault["lock_broadcast"]
                    ok = isinstance(broadcast, dict) and all(
                        evidence.get(key) == broadcast.get(field)
                        for key, field in (
                            ("lock_txid", "txid"),
                            ("lock_vout_index", "vout_index"),
                            ("locked_sats", "locked_sats")))
                if ok and vault.get("lock_txid") is not None:
                    lock_ev = vault.get("lock_evidence")
                    ok = (evidence.get("lock_txid")
                          == vault["lock_txid"]
                          and locked == vault.get("locked_sats")
                          and (not isinstance(lock_ev, dict)
                               or "vout_index" not in lock_ev
                               or evidence.get("lock_vout_index")
                               == lock_ev["vout_index"]))
                if not ok:
                    mismatches.append(vid)
            except (KeyError, TypeError, ValueError, LedgerError,
                    AttributeError):
                mismatches.append(vid)
        return sorted(mismatches, key=str)

    def _refund_settlement_record_mismatches(self):
        """Vault keys whose refund settlement does not re-derive.

        ``refund_verified`` validates the settlement before
        booking it -- the recorded pre-signed refund's own
        txid, full lock back minus miner fee, no redeem fee,
        confirmed on chain -- and books ``refund_txid`` /
        ``refunded_sats`` / ``refund_chain_verified`` /
        ``refund_settlement_evidence`` as the closing figure
        WP5 reads for the unilateral exit. Until 2026-12-13
        nothing checked those fields after booking: editing
        ``refunded_sats`` 10x up and deleting the settlement
        evidence on a REFUNDED vault passed every audit and
        booked further transitions on top, and flipping
        ``refund_chain_verified`` off hid that the exit was
        ever chain-checked (both reproduced). A settlement
        counts only when it re-derives end to end: absent
        exactly on non-REFUNDED vaults (no txid, no amount,
        not chain-verified, no evidence, no LOCKED ->
        REFUNDED log entry); on REFUNDED vaults exactly one
        such entry naming the txid, paid amount, payout,
        full lock, miner fee and confirmations identically,
        the flag true, and evidence still satisfying every
        field ``refund_verified`` gated on -- the recorded
        refund's txid and locktime, this vault's lock UTXO,
        paid + miner fee = full lock, redeem fee zero, a
        bound payout address, at least one confirmation.
        Honest limit, same as the other record audits:
        rewriting record and log consistently still passes --
        Phase 2 needs the log anchored. Defensive by design
        -- malformed records flag instead of crashing.
        """
        def sane_int(value):
            return (isinstance(value, int)
                    and not isinstance(value, bool))

        def hex64(value):
            return (isinstance(value, str) and len(value) == 64
                    and all(c in "0123456789abcdef"
                            for c in value.lower()))

        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        entries = {}
        log = self.state.get("log")
        if isinstance(log, list):
            for entry in log:
                if isinstance(entry, dict) \
                        and entry.get("from") == "LOCKED" \
                        and entry.get("to") == "REFUNDED":
                    entries.setdefault(
                        entry.get("vault_id"), []).append(entry)
        mismatches = []
        for vid, vault in vaults.items():
            if not isinstance(vault, dict):
                mismatches.append(vid)
                continue
            logged = entries.get(vid, [])
            if vault.get("state") != "REFUNDED":
                if logged \
                        or vault.get("refund_txid") is not None \
                        or vault.get("refunded_sats") \
                        not in (0, None) \
                        or vault.get("refund_chain_verified") \
                        or vault.get(
                            "refund_settlement_evidence") \
                        is not None:
                    mismatches.append(vid)
                continue
            try:
                evidence = vault.get("refund_settlement_evidence")
                recorded = vault.get("refund_evidence")
                lock_ev = vault.get("lock_evidence")
                txid = vault.get("refund_txid")
                paid = vault.get("refunded_sats")
                locked = vault.get("locked_sats")
                entry = logged[0] if len(logged) == 1 else {}
                detail = (
                    f"refund {txid} paid {paid} sats to "
                    f"{evidence.get('user_address')} (full lock "
                    f"{locked}, miner fee "
                    f"{evidence.get('miner_fee_sats')}, "
                    f"{evidence.get('confirmations')} conf, "
                    "chain-checked; no synthetic was minted)"
                    if isinstance(evidence, dict) else None)
                ok = (
                    len(logged) == 1
                    and sane_int(entry.get("at_unix"))
                    and entry["at_unix"] >= 0
                    and entry.get("detail") == detail
                    and hex64(txid)
                    and sane_int(paid) and sane_int(locked)
                    and 0 < paid <= locked
                    and vault.get("refund_chain_verified") is True
                    and isinstance(evidence, dict)
                    and isinstance(recorded, dict)
                    and evidence.get("kind") == "refund"
                    and evidence.get("txid") == txid
                    and txid == recorded.get("txid")
                    and evidence.get("paid_sats") == paid
                    and evidence.get("lock_txid")
                    == vault.get("lock_txid")
                    and evidence.get("locked_sats") == locked
                    and evidence.get("locktime_unix")
                    == recorded.get("locktime_unix")
                    and evidence.get("redeem_fee_sats") == 0
                    and sane_int(evidence.get("miner_fee_sats"))
                    and paid + evidence["miner_fee_sats"] == locked
                    and evidence.get("onchain_fee_sats")
                    == evidence["miner_fee_sats"]
                    and sane_int(evidence.get("confirmations"))
                    and evidence["confirmations"] >= 1
                    and evidence.get("user_address") in
                    derive_user_payout_addresses(
                        vault.get("user_pubkey"))
                    and all(
                        evidence.get(key) == want
                        for key, want in (
                            ("expected_release_sats", locked),
                            ("vault_address",
                             vault.get("vault_address")))
                        if key in evidence))
                if ok and isinstance(lock_ev, dict):
                    ok = all(
                        evidence.get(key) == lock_ev.get(field)
                        for key, field in (
                            ("lock_vout_index", "vout_index"),
                            ("vault_address", "vault_address"))
                        if field in lock_ev)
                broadcast = vault.get("refund_broadcast")
                if ok and broadcast is not None:
                    ok = (isinstance(broadcast, dict)
                          and broadcast.get("txid") == txid)
                if not ok:
                    mismatches.append(vid)
            except (KeyError, TypeError, ValueError, LedgerError,
                    AttributeError):
                mismatches.append(vid)
        return sorted(mismatches, key=str)

    def _seizure_record_mismatches(self):
        """Vault keys whose seizure record does not re-derive.

        ``record_seizure_broadcast`` / ``seizure_verified``
        validate the disposition before booking it -- this
        vault's lock UTXO, outputs plus miner fee equal to the
        full lock, never the pre-signed refund -- and booking
        zeroes ``collateral_sats_unsettled``, which is what
        stands the unsettled and matured-refund flags down.
        Until 2026-12-13 nothing checked the stored record
        against the log entries written when it booked:
        hand-writing ``seizure_txid`` / ``seized_sats`` /
        ``seizure_chain_verified`` and zeroing the unsettled
        sats (no log entry, no chain evidence) cleared both
        flags and presented collateral still sitting in the
        2-of-2 vault -- with the refund maturing against it --
        as recovered (reproduced); deleting a booked seizure
        record likewise let a second, different disposition
        book over the logged one, although the lock UTXO
        spends once. A seizure record counts only when it
        re-derives end to end: present only on LIQUIDATED /
        DEFAULTED vaults; exactly one log entry per record
        (broadcast and/or booked) naming it identically
        (txid, every output destination and amount, miner
        fee, confirmations on the booked entry); every field
        the booking paths gated on still satisfied, including
        agreement with the booked lock, the chain-checked
        lock evidence and any broadcast record; and the
        unsettled sats zero exactly when a seizure is booked,
        the whole lock otherwise. Absent records + absent
        entries is the ordinary unsettled liquidation
        (``liquidation_collateral_unsettled_vaults`` judges
        that); either one without the other mismatches.
        Honest limit, same as the other record audits:
        rewriting record and log consistently still passes --
        Phase 2 needs the log anchored. Defensive by design
        -- malformed records flag instead of crashing.
        """
        def sane_int(value):
            return (isinstance(value, int)
                    and not isinstance(value, bool))

        def hex64(value):
            return (isinstance(value, str) and len(value) == 64
                    and all(c in "0123456789abcdef"
                            for c in value.lower()))

        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        broadcast_entries = {}
        booked_entries = {}
        log = self.state.get("log")
        if isinstance(log, list):
            for entry in log:
                if not isinstance(entry, dict) \
                        or not isinstance(entry.get("detail"), str):
                    continue
                if entry["detail"].startswith(
                        "seizure broadcast "):
                    broadcast_entries.setdefault(
                        entry.get("vault_id"), []).append(entry)
                elif entry["detail"].startswith("seizure ") \
                        and " disposed of the lock: " \
                        in entry["detail"]:
                    booked_entries.setdefault(
                        entry.get("vault_id"), []).append(entry)
        mismatches = []
        for vid, vault in vaults.items():
            if not isinstance(vault, dict):
                mismatches.append(vid)
                continue
            broadcast = vault.get("seizure_broadcast")
            evidence = vault.get("seizure_evidence")
            booked = vault.get("seizure_txid") is not None
            logged_broadcast = broadcast_entries.get(vid, [])
            logged_booked = booked_entries.get(vid, [])
            if broadcast is None and evidence is None \
                    and not booked \
                    and vault.get("seized_sats") is None \
                    and not vault.get("seizure_chain_verified") \
                    and not logged_broadcast and not logged_booked:
                # No seizure claimed: the unsettled sats must
                # still be the whole lock, or the zero alone
                # presents the collateral as recovered.
                liquidation = vault.get("liquidation")
                if vault.get("state") in ("LIQUIDATED",
                                          "DEFAULTED") \
                        and isinstance(liquidation, dict) \
                        and liquidation.get(
                            "collateral_sats_unsettled") \
                        != vault.get("locked_sats"):
                    mismatches.append(vid)
                continue
            try:
                lock_ev = vault.get("lock_evidence")
                refund = vault.get("refund_evidence")
                refund_txid = refund.get("txid") \
                    if isinstance(refund, dict) else None

                def evidence_ok(ev, confirmations):
                    if not isinstance(ev, dict):
                        return False
                    outputs = ev.get("outputs")
                    if not isinstance(outputs, list) \
                            or not outputs:
                        return False
                    for output in outputs:
                        if not isinstance(output, dict) \
                                or not isinstance(
                                    output.get("address"), str) \
                                or not output["address"].startswith(
                                    "tb1") \
                                or output["address"] == ev.get(
                                    "vault_address") \
                                or not sane_int(output.get("sats")) \
                                or output["sats"] <= 0:
                            return False
                    seized = sum(o["sats"] for o in outputs)
                    return (
                        ev.get("kind") == "seizure"
                        and hex64(ev.get("txid"))
                        and hex64(vault.get("lock_txid"))
                        and ev["txid"].lower()
                        != vault["lock_txid"].lower()
                        and (not hex64(refund_txid)
                             or ev["txid"].lower()
                             != refund_txid.lower())
                        and ev.get("lock_txid")
                        == vault.get("lock_txid")
                        and isinstance(lock_ev, dict)
                        and ev.get("lock_vout_index")
                        == lock_ev.get("vout_index")
                        and ev.get("vault_address")
                        == lock_ev.get("vault_address")
                        and not self._vault_address_mismatch(vault)
                        and sane_int(vault.get("locked_sats"))
                        and ev.get("locked_sats")
                        == vault["locked_sats"]
                        and ev.get("seized_sats") == seized
                        and sane_int(ev.get("miner_fee_sats"))
                        and ev["miner_fee_sats"] >= 0
                        and seized + ev["miner_fee_sats"]
                        == vault["locked_sats"]
                        and ev.get("onchain_fee_sats",
                                   ev["miner_fee_sats"])
                        == ev["miner_fee_sats"]
                        and (not confirmations
                             or (sane_int(ev.get("confirmations"))
                                 and ev["confirmations"] >= 1)))

                def destinations(ev):
                    return ", ".join(
                        f"{o['sats']} sats to {o['address']}"
                        for o in ev["outputs"])

                ok = vault.get("state") in ("LIQUIDATED",
                                            "DEFAULTED")
                if broadcast is None:
                    ok = ok and not logged_broadcast
                else:
                    entry = logged_broadcast[0] \
                        if len(logged_broadcast) == 1 else {}
                    ok = ok and evidence_ok(broadcast, False) \
                        and broadcast.get(
                            "signature_verified") is True \
                        and len(logged_broadcast) == 1 \
                        and entry.get("from") == entry.get("to") \
                        == vault.get("state") \
                        and sane_int(entry.get("at_unix")) \
                        and entry["at_unix"] >= 0 \
                        and entry.get("detail") == (
                            f"seizure broadcast "
                            f"{broadcast.get('txid')} disposes "
                            f"of the lock: "
                            f"{destinations(broadcast)} (miner "
                            f"fee {broadcast.get('miner_fee_sats')}"
                            "); awaiting seizure-chain "
                            "confirmation -- collateral still "
                            "unsettled until then")
                if not booked:
                    ok = ok and evidence is None \
                        and vault.get("seized_sats") is None \
                        and not vault.get(
                            "seizure_chain_verified") \
                        and not logged_booked
                else:
                    entry = logged_booked[0] \
                        if len(logged_booked) == 1 else {}
                    ok = ok and evidence_ok(evidence, True) \
                        and vault.get("seizure_txid") \
                        == evidence.get("txid") \
                        and vault.get("seized_sats") \
                        == evidence.get("seized_sats") \
                        and vault.get("seizure_chain_verified") \
                        is True \
                        and len(logged_booked) == 1 \
                        and entry.get("from") == entry.get("to") \
                        == vault.get("state") \
                        and sane_int(entry.get("at_unix")) \
                        and entry["at_unix"] >= 0 \
                        and entry.get("detail") == (
                            f"seizure {evidence.get('txid')} "
                            f"disposed of the lock: "
                            f"{destinations(evidence)} (miner "
                            f"fee {evidence.get('miner_fee_sats')}"
                            f", {evidence.get('confirmations')} "
                            "conf, chain-checked; destination "
                            "policy not judged)")
                    if ok and broadcast is not None:
                        ok = all(
                            broadcast.get(key) == evidence.get(key)
                            for key in ("txid", "outputs",
                                        "seized_sats",
                                        "miner_fee_sats"))
                liquidation = vault.get("liquidation")
                if ok and isinstance(liquidation, dict):
                    ok = liquidation.get(
                        "collateral_sats_unsettled") == (
                            0 if booked
                            else vault.get("locked_sats"))
                if not ok:
                    mismatches.append(vid)
            except (KeyError, TypeError, ValueError, LedgerError,
                    AttributeError):
                mismatches.append(vid)
        return sorted(mismatches, key=str)

    def _lock_unspent_record_mismatches(self):
        """Vault keys whose lock-unspent record does not
        re-derive.

        Mint, burn and liquidate re-check the lock UTXO on
        chain before booking (``_require_lock_unspent``) and
        record the evidence; the transition's log entry
        carries a re-checked-unspent suffix exactly when
        evidence was supplied. Until 2026-12-13 nothing held
        the stored record to that entry or to the fields the
        booking gate checked: ``status()`` judged the three
        records by presence alone, so hand-writing
        ``mint_lock_unspent_evidence`` -- spent, naming
        another UTXO -- cleared
        ``mint_lock_unspent_unchecked_vaults`` and presented
        a mint whose backing was never re-checked as WP5
        evidence, with no mismatch flag firing and further
        transitions booking on top (reproduced); deleting a
        booked record likewise downgraded a checked
        transition to unchecked with nothing naming the
        loss. A record counts only when it re-derives end
        to end: present exactly when its transition's single
        log entry carries the suffix (absent record + absent
        suffix is the ordinary unchecked library/demo path,
        which the unchecked flags judge); the vault in a
        state that transition can have reached; and every
        field ``_require_lock_unspent`` gated on still
        satisfied -- kind, unspent, confirmed, this vault's
        lock UTXO against the chain-checked lock evidence,
        the block lock-chain pinned. Honest limit, same as
        the other record audits: rewriting record and log
        consistently still passes -- Phase 2 needs the log
        anchored. Defensive by design -- malformed records
        flag instead of crashing.
        """
        def sane_int(value):
            return (isinstance(value, int)
                    and not isinstance(value, bool))

        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        # (record key, from, to-states, log suffix, states the
        # record may sit on)
        specs = (
            ("mint_lock_unspent_evidence", "LOCKED",
             ("MINTED",),
             "; lock UTXO re-checked unspent on chain at mint",
             ("MINTED", "BURNED", "RELEASED", "LIQUIDATED",
              "DEFAULTED")),
            ("burn_lock_unspent_evidence", "MINTED",
             ("BURNED",),
             "; lock UTXO re-checked unspent on chain at burn",
             ("BURNED", "RELEASED")),
            ("liquidation_lock_unspent_evidence", "MINTED",
             ("LIQUIDATED", "DEFAULTED"),
             "; lock UTXO re-checked unspent on chain at "
             "liquidation",
             ("LIQUIDATED", "DEFAULTED")),
        )
        entries = {spec[0]: {} for spec in specs}
        log = self.state.get("log")
        if isinstance(log, list):
            for entry in log:
                if not isinstance(entry, dict):
                    continue
                for key, frm, tos, _suffix, _states in specs:
                    if entry.get("from") == frm \
                            and entry.get("to") in tos:
                        entries[key].setdefault(
                            entry.get("vault_id"),
                            []).append(entry)
        mismatches = []
        for vid, vault in vaults.items():
            if not isinstance(vault, dict):
                mismatches.append(vid)
                continue
            try:
                ok = True
                for key, _frm, _tos, suffix, states in specs:
                    if key == "liquidation_lock_unspent_evidence":
                        liquidation = vault.get("liquidation")
                        record = liquidation.get(
                            "lock_unspent_evidence") \
                            if isinstance(liquidation, dict) \
                            else None
                    else:
                        record = vault.get(key)
                    logged = entries[key].get(vid, [])
                    suffixed = [
                        entry for entry in logged
                        if isinstance(entry.get("detail"), str)
                        and entry["detail"].endswith(suffix)]
                    if record is None:
                        # No record: the log must not claim a
                        # re-check happened (a deleted record
                        # downgrades a checked transition).
                        ok = ok and not suffixed
                        continue
                    lock_ev = vault.get("lock_evidence")
                    pinned = lock_ev.get("block_hash") \
                        if isinstance(lock_ev, dict) else None
                    ok = ok and vault.get("state") in states \
                        and len(logged) == 1 \
                        and len(suffixed) == 1 \
                        and isinstance(record, dict) \
                        and record.get("kind") == "lock_unspent" \
                        and record.get("spent") is False \
                        and record.get("confirmed") is True \
                        and isinstance(lock_ev, dict) \
                        and isinstance(record.get("txid"), str) \
                        and isinstance(
                            vault.get("lock_txid"), str) \
                        and record["txid"].lower() \
                        == vault["lock_txid"].lower() \
                        and sane_int(record.get("vout_index")) \
                        and record["vout_index"] \
                        == lock_ev.get("vout_index") \
                        and (not pinned
                             or (isinstance(
                                 record.get("block_hash"), str)
                                 and record["block_hash"].lower()
                                 == pinned.lower())) \
                        and ("block_height" not in record
                             or (sane_int(
                                 record["block_height"])
                                 and 0 <= record["block_height"]
                                 <= _signet.MAX_TIP_HEIGHT
                                 and (not isinstance(lock_ev, dict)
                                      or lock_ev.get(
                                          "block_height") is None
                                      or record["block_height"]
                                      == lock_ev["block_height"])))
                if not ok:
                    mismatches.append(vid)
            except (KeyError, TypeError, ValueError, LedgerError,
                    AttributeError):
                mismatches.append(vid)
        return sorted(mismatches, key=str)

    def _broadcast_record_mismatches(self):
        """Vault keys whose broadcast records do not re-derive.

        ``record_lock_broadcast`` / ``record_release_broadcast``
        / ``record_refund_broadcast`` validate before booking
        and write a self-loop log entry naming the tx; the
        stored record is then what refuses a second, different
        spend at the pre-POST gate and what settlement must
        match. Until 2026-12-13 nothing held the record to
        that entry: deleting ``release_broadcast`` after
        booking let a second, different signed release pass
        ``_require_release_broadcastable`` (the refusal read
        the deleted field) and reach the POST, deleting
        ``lock_broadcast`` erased the funding evidence the
        log still claimed, and hand-writing any of the three
        with no log entry reserved/blocked a UTXO on
        fabricated evidence -- no status flag fired in any
        case (reproduced). A record counts only when exactly
        one log entry names it identically, the vault is in a
        state that broadcast can have reached, and every field
        the booking path gated on still holds, including
        agreement with the booked lock, the recorded refund
        and any settled txid. Absent record + absent entry is
        the ordinary not-yet-broadcast vault. Honest limit,
        same as the other record audits: rewriting record and
        log consistently still passes -- Phase 2 needs the
        log anchored. Defensive by design -- malformed
        records flag instead of crashing.
        """
        def sane_int(value):
            return (isinstance(value, int)
                    and not isinstance(value, bool))

        def hex64(value):
            return (isinstance(value, str) and len(value) == 64
                    and all(c in "0123456789abcdef"
                            for c in value.lower()))

        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        prefixes = ("lock broadcast ", "release broadcast ",
                    "refund broadcast ")
        entries = {prefix: {} for prefix in prefixes}
        log = self.state.get("log")
        if isinstance(log, list):
            for entry in log:
                if not isinstance(entry, dict) \
                        or not isinstance(entry.get("detail"), str):
                    continue
                for prefix in prefixes:
                    if entry["detail"].startswith(prefix):
                        entries[prefix].setdefault(
                            entry.get("vault_id"), []).append(entry)
        mismatches = []
        for vid, vault in vaults.items():
            if not isinstance(vault, dict):
                mismatches.append(vid)
                continue
            try:
                ok = True
                # --- lock broadcast ---
                record = vault.get("lock_broadcast")
                logged = entries["lock broadcast "].get(vid, [])
                if record is None:
                    ok = ok and not logged
                else:
                    entry = logged[0] if len(logged) == 1 else {}
                    detail = (
                        f"lock broadcast {record.get('txid')} pays "
                        f"{record.get('locked_sats')} sats to "
                        f"{record.get('vault_address')} (vout "
                        f"{record.get('vout_index')}, "
                        f"rbf_signaling="
                        f"{record.get('rbf_signaling')}); awaiting "
                        "lock-chain confirmation"
                        if isinstance(record, dict) else None)
                    refund = vault.get("refund_evidence")
                    lock_ev = vault.get("lock_evidence")
                    ok = ok and (
                        isinstance(record, dict)
                        and len(logged) == 1
                        and entry.get("from") == "PROPOSED"
                        and entry.get("to") == "PROPOSED"
                        and sane_int(entry.get("at_unix"))
                        and entry["at_unix"] >= 0
                        and entry.get("detail") == detail
                        and vault.get("state") in STATES
                        and hex64(record.get("txid"))
                        and sane_int(record.get("locked_sats"))
                        and sane_int(vault.get("required_lock_sats"))
                        and record.get("required_sats")
                        == vault["required_lock_sats"]
                        and vault["required_lock_sats"]
                        <= record["locked_sats"]
                        <= MAX_VAULT_LOCK_SATS
                        and sane_int(record.get("vout_index"))
                        and record["vout_index"] >= 0
                        and record.get("rbf_signaling")
                        in (True, False, None)
                        and record.get("vault_address")
                        == vault.get("vault_address")
                        and not self._vault_address_mismatch(vault)
                        and (not isinstance(refund, dict)
                             or (refund.get("lock_txid")
                                 == record["txid"]
                                 and refund.get("lock_vout_index")
                                 == record["vout_index"]
                                 and refund.get("locked_sats")
                                 == record["locked_sats"]))
                        and (vault.get("lock_txid") is None
                             or (vault["lock_txid"]
                                 == record["txid"]
                                 and vault.get("locked_sats")
                                 == record["locked_sats"]
                                 and (not isinstance(lock_ev, dict)
                                      or "vout_index" not in lock_ev
                                      or lock_ev["vout_index"]
                                      == record["vout_index"]))))
                # --- release broadcast ---
                record = vault.get("release_broadcast")
                logged = entries["release broadcast "].get(vid, [])
                if record is None:
                    ok = ok and not logged
                else:
                    entry = logged[0] if len(logged) == 1 else {}
                    locked = vault.get("locked_sats")
                    nominal = release_sats(locked) \
                        if sane_int(locked) else None
                    paid = record.get("paid_sats") \
                        if isinstance(record, dict) else None
                    detail = (
                        f"release broadcast {record.get('txid')} "
                        f"pays {paid} sats to "
                        f"{record.get('user_address')} (nominal "
                        f"{nominal}, on-chain fee "
                        f"{record.get('onchain_fee_sats')}); "
                        "awaiting release-chain confirmation"
                        if isinstance(record, dict) else None)
                    lock_ev = vault.get("lock_evidence")
                    ok = ok and (
                        isinstance(record, dict)
                        and len(logged) == 1
                        and entry.get("from") == "BURNED"
                        and entry.get("to") == "BURNED"
                        and sane_int(entry.get("at_unix"))
                        and entry["at_unix"] >= 0
                        and entry.get("detail") == detail
                        and vault.get("state")
                        in ("BURNED", "RELEASED")
                        and hex64(record.get("txid"))
                        and sane_int(locked) and locked > 0
                        and record.get("lock_txid")
                        == vault.get("lock_txid")
                        and isinstance(lock_ev, dict)
                        and record.get("lock_vout_index")
                        == lock_ev.get("vout_index")
                        and record.get("vault_address")
                        == lock_ev.get("vault_address")
                        and record.get("locked_sats") == locked
                        and record.get("expected_release_sats")
                        == nominal
                        and sane_int(paid) and 0 < paid <= nominal
                        and record.get("onchain_fee_sats")
                        == nominal - paid
                        and record.get("miner_fee_sats")
                        == locked - paid
                        and record.get("redeem_fee_sats")
                        == locked - nominal
                        and record.get("signature_verified") is True
                        and record.get("user_address") in
                        derive_user_payout_addresses(
                            vault.get("user_pubkey"))
                        and (vault.get("state") != "RELEASED"
                             or vault.get("release_txid")
                             == record["txid"]))
                # --- refund broadcast ---
                record = vault.get("refund_broadcast")
                logged = entries["refund broadcast "].get(vid, [])
                if record is None:
                    ok = ok and not logged
                else:
                    entry = logged[0] if len(logged) == 1 else {}
                    locked = vault.get("locked_sats")
                    paid = record.get("paid_sats") \
                        if isinstance(record, dict) else None
                    detail = (
                        f"refund broadcast {record.get('txid')} "
                        f"pays {paid} sats to "
                        f"{record.get('user_address')} (full lock "
                        f"{locked}, miner fee "
                        f"{record.get('miner_fee_sats')}); awaiting "
                        "refund-chain confirmation"
                        if isinstance(record, dict) else None)
                    recorded = vault.get("refund_evidence")
                    lock_ev = vault.get("lock_evidence")
                    ok = ok and (
                        isinstance(record, dict)
                        and len(logged) == 1
                        and entry.get("from") == "LOCKED"
                        and entry.get("to") == "LOCKED"
                        and sane_int(entry.get("at_unix"))
                        and entry["at_unix"] >= 0
                        and entry.get("detail") == detail
                        and vault.get("state")
                        in ("LOCKED", "REFUNDED")
                        and isinstance(recorded, dict)
                        and record.get("kind") == "refund"
                        and record.get("txid")
                        == recorded.get("txid")
                        and record.get("lock_txid")
                        == vault.get("lock_txid")
                        and isinstance(lock_ev, dict)
                        and record.get("lock_vout_index")
                        == lock_ev.get("vout_index")
                        and record.get("vault_address")
                        == lock_ev.get("vault_address")
                        and sane_int(locked) and locked > 0
                        and record.get("locked_sats") == locked
                        and record.get("locktime_unix")
                        == recorded.get("locktime_unix")
                        and sane_int(record.get("locktime_unix"))
                        and entry["at_unix"]
                        >= record["locktime_unix"]
                        and sane_int(paid) and 0 < paid <= locked
                        and paid == recorded.get("paid_sats")
                        and record.get("miner_fee_sats")
                        == locked - paid
                        and record.get("onchain_fee_sats")
                        == locked - paid
                        and record.get("redeem_fee_sats") == 0
                        and record.get("signature_verified") is True
                        and record.get("broadcast") is True
                        and record.get("user_address")
                        == recorded.get("user_address")
                        and record.get("user_address") in
                        derive_user_payout_addresses(
                            vault.get("user_pubkey"))
                        and (vault.get("state") != "REFUNDED"
                             or vault.get("refund_txid")
                             == record["txid"]))
                if not ok:
                    mismatches.append(vid)
            except (KeyError, TypeError, ValueError, LedgerError,
                    AttributeError):
                mismatches.append(vid)
        return sorted(mismatches, key=str)

    @staticmethod
    def _propose_detail(vault):
        """The creation log entry's detail, naming every binding.

        ``propose`` writes it and ``_binding_record_mismatches``
        rebuilds it from the stored record, so the two can
        never drift apart in format.
        """
        return (
            f"{vault.get('asset')} US$ "
            f"{vault.get('minted_value_usd_cents') / 100:.2f} "
            f"requires {vault.get('required_lock_sats')} sats; "
            f"hp {vault.get('hp_pubkey') or 'none'}; "
            f"vault {vault.get('vault_address') or 'none'}; "
            f"mldsa {vault.get('mldsa_pubkey_sha256') or 'none'}; "
            f"payout "
            f"{','.join(vault.get('user_payout_addresses') or [])}")

    def _binding_record_mismatches(self):
        """Vault keys whose propose-time bindings do not re-derive.

        ``propose`` binds the HP key (hence the MuSig2 vault
        address), the ML-DSA-65 verifying-key fingerprint and
        the owner's payout addresses, but until 2026-12-13 the
        creation log entry named none of them -- only asset,
        value and required lock -- so the stored fields were
        trusted as recorded: editing ``hp_pubkey`` and the
        derived aggregate/output/address to an attacker's key
        before funding booked a confirmed lock to a 2-of-2
        vault the operator does not co-sign as this vault's
        backing, and editing ``mldsa_pubkey_sha256`` replaced
        the post-quantum half mint/burn verify against, with
        no status flag firing (both reproduced; the address
        and authorisation audits compare against the edited
        fields, so they passed). The vault id cannot carry
        these bindings -- it is derived before the HP/ML-DSA
        keys are bound and is shared with the Rust terms --
        so the creation entry now names them, and a record
        counts only when exactly one creation entry names its
        bindings identically, the vault binding re-derives
        from the party keys, the payout list re-derives from
        the owner key, and the HP/ML-DSA fields are ones
        ``propose`` would have written (a distinct-x HP point
        or none; a lowercase fingerprint or none). A legacy
        creation entry without the binding suffix cannot
        prove bindings it never named, so it counts only for
        a vault claiming none (no HP, no pin, no vault
        binding -- the unbound legacy record the exit paths
        already flag separately); claiming any binding under
        a legacy entry flags. Honest
        limit, same as the other record audits: rewriting
        record and log consistently still passes. Defensive
        by design -- malformed records flag instead of
        crashing.
        """
        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        creations = {}
        log = self.state.get("log")
        if isinstance(log, list):
            for entry in log:
                if isinstance(entry, dict) \
                        and entry.get("from") is None \
                        and entry.get("to") == "PROPOSED":
                    creations.setdefault(
                        entry.get("vault_id"), []).append(entry)
        mismatches = []
        for vid, vault in vaults.items():
            if not isinstance(vault, dict):
                mismatches.append(vid)
                continue
            try:
                hp = vault.get("hp_pubkey")
                pin = vault.get("mldsa_pubkey_sha256")
                entries = creations.get(vid, [])
                detail = (entries[0].get("detail")
                          if len(entries) == 1 else None)
                legacy_detail = (
                    f"{vault.get('asset')} US$ "
                    f"{vault.get('minted_value_usd_cents') / 100:.2f} "
                    f"requires {vault.get('required_lock_sats')} "
                    "sats")
                ok = (
                    len(entries) == 1
                    and entries[0].get("at_unix")
                    == vault.get("created_at_unix")
                    and (detail == self._propose_detail(vault)
                         or (detail == legacy_detail
                             and hp is None and pin is None
                             and not vault.get("vault_address")
                             and not vault.get("aggregate_pubkey")
                             and not vault.get(
                                 "taproot_output_key")))
                    and not self._vault_address_mismatch(vault)
                    and vault.get("user_payout_addresses")
                    == derive_user_payout_addresses(
                        vault.get("user_pubkey"))
                    and (pin is None or (
                        isinstance(pin, str) and len(pin) == 64
                        and all(c in "0123456789abcdef"
                                for c in pin)))
                    and (hp is None or (
                        isinstance(hp, str) and hp == hp.lower()
                        and _parse_compressed_pubkey(
                            hp, "hp")[0][1:]
                        != bytes.fromhex(
                            vault["user_pubkey"])[1:])))
                if not ok:
                    mismatches.append(vid)
            except (KeyError, TypeError, ValueError, LedgerError,
                    AttributeError):
                mismatches.append(vid)
        return sorted(mismatches, key=str)

    def _reused_address_vaults(self):
        """Vault keys sharing one bound vault address.

        Fresh address per lock is a design rule ``propose``
        enforces by refusing a key pair whose derived address
        this ledger already knows, released vaults included.
        Until 2026-12-13 a pre-guard or hand-edited reuse was
        only *flagged* in ``status()``
        (``reused_vault_addresses``): each record's binding
        re-derives cleanly on its own -- the second vault
        carries the same party keys and a creation entry
        naming them -- so the pair passed the binding audit
        and still booked further transitions, with both
        vaults' locks linked on chain and a funding payment
        to that address indistinguishable by address and
        amount between the two vaults (reproduced). Unbound
        legacy records claim no address and never count.
        Defensive by design -- malformed records flag instead
        of crashing.
        """
        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        by_address = {}
        for vid, vault in vaults.items():
            if not isinstance(vault, dict):
                continue
            address = vault.get("vault_address")
            if isinstance(address, str) and address:
                by_address.setdefault(address, []).append(vid)
        return sorted(
            vid for vids in by_address.values() if len(vids) > 1
            for vid in vids)

    def _unaudited_field_mismatches(self):
        """Records carrying a field no writer of this ledger writes.

        See STATE_FIELDS / LOG_ENTRY_FIELDS / VAULT_RECORD_FIELDS:
        the re-derivation audits each check the fields they know,
        so an extra field was invisible to all of them -- a
        hand-added "beneficiary" or "private_key" on a minted
        vault, a "memo" on a log entry and an "operator_note"
        beside the books all passed status() with no flag and
        still booked insurance seeding (reproduced 2026-12-13).
        The state file is the WP5 evidence record; content no
        audit reads must not ride inside it, and a secret pasted
        there must surface as corruption, not ship silently.
        Missing fields stay legal (legacy records predate later
        fields and the other audits judge what is claimed);
        extra fields never are. Defensive by design -- malformed
        records flag instead of crashing.

        The same rule one level down, for the nested records
        this module defines (see NESTED_RECORD_FIELDS): a
        "private_key" inside the stored mint attestation, a
        "beneficiary" inside the liquidation record or its
        attestations, an extra field in an authorisation or
        lock-unspent record, and a replay mark for an asset
        Phase 1 does not price all passed clean while the gate
        stopped at the top level (reproduced 2026-12-13). The
        attestation case is the sharp one: the oracle signature
        binds only the eight canonical fields, so the extra
        field was unsigned content stored as attested evidence.
        The signet.py-defined chain evidence and broadcast
        records are held to their writer shapes the same way,
        Merkle-proof/raw-tx sub-records and seizure output
        entries included: a "private_key" in the lock
        evidence, a "memo" in its Merkle proof, a "seed" in
        its raw-tx binding and a "beneficiary" in the
        recorded refund all booked clean while this gate
        stopped at the records this module defines
        (reproduced 2026-12-13).
        """
        mismatches = set()
        if not set(self.state) <= STATE_FIELDS:
            mismatches.add("<state>")
        marks = self.state.get(
            "latest_attestation_observed_at_unix")
        if isinstance(marks, dict) and not set(marks) <= \
                set(PHASE1_ASSETS) | {"BTCUSD"}:
            mismatches.add("<state>")
        vaults = self.state.get("vaults")
        if isinstance(vaults, dict):
            for vid, vault in vaults.items():
                if not isinstance(vault, dict) or not \
                        set(vault) <= VAULT_RECORD_FIELDS:
                    mismatches.add(str(vid))
                    continue
                for field, shape in NESTED_RECORD_FIELDS.items():
                    record = vault.get(field)
                    if isinstance(record, dict) and \
                            _exact_shape_violations(record,
                                                    shape):
                        mismatches.add(str(vid))
                liquidation = vault.get("liquidation")
                if isinstance(liquidation, dict):
                    for field, shape in (
                            ("btc_attestation",
                             ATTESTATION_FIELDS),
                            ("asset_attestation",
                             ATTESTATION_FIELDS),
                            ("lock_unspent_evidence",
                             LOCK_UNSPENT_EVIDENCE_FIELDS)):
                        record = liquidation.get(field)
                        if isinstance(record, dict) and \
                                not set(record) <= shape:
                            mismatches.add(str(vid))
        log = self.state.get("log")
        if isinstance(log, list):
            for entry in log:
                if not isinstance(entry, dict) or not \
                        set(entry) <= LOG_ENTRY_FIELDS:
                    vid = entry.get("vault_id") \
                        if isinstance(entry, dict) else None
                    mismatches.add(
                        str(vid) if vid is not None else "<log>")
        return sorted(mismatches)

    def _require_binding_record(self, vault, action):
        """Refuse ``action`` on a vault whose propose-time
        bindings do not re-derive (see
        ``_binding_record_mismatches``). The chain paths do
        not all run the full sane-books gate -- they book no
        supply, fees or draws -- but they must not fund,
        release or refund against an HP key, vault address,
        ML-DSA-65 pin or payout list edited after propose:
        those fields are what make the lock 2-of-2 backing
        and the payout the owner's. A vault address another
        record also claims refuses here too (see
        ``_reused_address_vaults``): fresh address per lock
        is what keeps this vault's funding distinguishable
        from every other vault's."""
        if vault.get("vault_id") in self._reused_address_vaults():
            raise LedgerError(
                f"vault {vault.get('vault_id')} shares its "
                "vault address with another record; refusing "
                f"to {action} while fresh address per lock is "
                "violated and this vault's funding is "
                "indistinguishable by address from the other "
                "vault's (fix the state file visibly first)")
        if vault.get("vault_id") in \
                self._binding_record_mismatches():
            raise LedgerError(
                f"vault {vault.get('vault_id')} propose-time "
                f"bindings do not re-derive from its creation "
                f"log entry and party keys; refusing to "
                f"{action} while the HP key, vault address, "
                "ML-DSA-65 pin or payout addresses could have "
                "been edited after propose (fix the state "
                "file visibly first)")

    def _require_broadcast_record(self, vault, action):
        """Refuse ``action`` on a vault whose broadcast record
        does not re-derive (see
        ``_broadcast_record_mismatches``). The lock, release
        and refund paths do not all run the full sane-books
        gate -- they book no supply, fees or draws -- but
        they must not POST or settle over a broadcast record
        that was fabricated or deleted after booking: the
        stored record is what refuses a second, different
        spend before the POST moves the sats."""
        if vault.get("vault_id") in \
                self._broadcast_record_mismatches():
            raise LedgerError(
                f"vault {vault.get('vault_id')} broadcast record "
                f"does not re-derive from its log entry and the "
                f"booked lock; refusing to {action} while a "
                "fabricated or deleted broadcast could let a "
                "second, different spend reach the network "
                "(fix the state file visibly first)")

    # Broadcast-attempt (write-ahead intent) records: the CLI
    # records kind + txid and saves BEFORE the POST, so the
    # attempted spend survives a timeout, a kill mid-POST and
    # a post-POST save failure. Resolved by recording the
    # broadcast or chain-confirming the same txid, which
    # clears the field; the log entry stays as history.
    _ATTEMPT_RESOLVERS = {
        "lock": ("lock_broadcast", "lock_txid"),
        "release": ("release_broadcast", "release_txid"),
        "refund": ("refund_broadcast", "refund_txid"),
        "seizure": ("seizure_broadcast", "seizure_txid"),
    }

    @staticmethod
    def _broadcast_attempt_detail(kind, txid):
        return (f"broadcast attempt {kind} {txid}; outcome "
                "unknown until the broadcast is recorded or "
                "the tx is chain-confirmed")

    def _attempt_resolved(self, vault, kind, txid):
        record_field, settled_field = \
            self._ATTEMPT_RESOLVERS[kind]
        record = vault.get(record_field)
        if isinstance(record, dict) and isinstance(
                record.get("txid"), str) and \
                record["txid"].lower() == txid:
            return True
        settled = vault.get(settled_field)
        return isinstance(settled, str) and \
            settled.lower() == txid

    def _broadcast_attempt_mismatches(self):
        """Vault keys whose broadcast attempt does not re-derive.

        The pending attempt is what refuses a second, different
        spend after an unknown-outcome POST, so it is held to
        its log entry like every other record: deleting the
        field after a timed-out POST would re-open exactly the
        double-spend the write-ahead record exists to close,
        and hand-writing one would block a vault on fabricated
        intent. Every attempt entry but the pending one must
        be resolved by a broadcast/settled record naming the
        same kind and txid; the pending field must match the
        last entry and still be unresolved. Defensive by
        design -- malformed records flag instead of crashing.
        """
        def hex64(value):
            return (isinstance(value, str) and len(value) == 64
                    and all(c in "0123456789abcdef"
                            for c in value.lower()))

        vaults = self.state.get("vaults")
        if not isinstance(vaults, dict):
            return ["<vaults>"]
        entries = {}
        log = self.state.get("log")
        if isinstance(log, list):
            for entry in log:
                if isinstance(entry, dict) and isinstance(
                        entry.get("detail"), str) and \
                        entry["detail"].startswith(
                            "broadcast attempt "):
                    entries.setdefault(
                        entry.get("vault_id"), []).append(entry)
        mismatches = []
        for vid, vault in vaults.items():
            if not isinstance(vault, dict):
                mismatches.append(vid)
                continue
            try:
                parsed = []
                ok = True
                for entry in entries.get(vid, []):
                    parts = entry["detail"].split(" ")
                    kind = parts[2] if len(parts) > 3 else None
                    txid = parts[3].rstrip(";") \
                        if len(parts) > 3 else None
                    if kind not in BROADCAST_KINDS \
                            or not hex64(txid) \
                            or entry["detail"] != \
                            self._broadcast_attempt_detail(
                                kind, txid.lower()) \
                            or entry.get("from") not in STATES \
                            or entry.get("from") != entry.get("to") \
                            or not isinstance(
                                entry.get("at_unix"), int) \
                            or isinstance(
                                entry.get("at_unix"), bool) \
                            or entry["at_unix"] < 0:
                        ok = False
                        break
                    parsed.append(
                        (kind, txid.lower(), entry["at_unix"]))
                attempt = vault.get("broadcast_attempt")
                if ok and attempt is None:
                    ok = all(self._attempt_resolved(
                        vault, kind, txid)
                        for kind, txid, _at in parsed)
                elif ok:
                    ok = (
                        isinstance(attempt, dict)
                        and set(attempt) ==
                        set(BROADCAST_ATTEMPT_FIELDS)
                        and bool(parsed)
                        and attempt.get("kind") == parsed[-1][0]
                        and isinstance(attempt.get("txid"), str)
                        and attempt["txid"].lower()
                        == parsed[-1][1]
                        and attempt.get("at_unix") == parsed[-1][2]
                        and not self._attempt_resolved(
                            vault, parsed[-1][0], parsed[-1][1])
                        and all(self._attempt_resolved(
                            vault, kind, txid)
                            for kind, txid, _at in parsed[:-1]))
                if not ok:
                    mismatches.append(vid)
            except (KeyError, TypeError, ValueError, LedgerError,
                    AttributeError):
                mismatches.append(vid)
        return sorted(mismatches, key=str)

    def _require_broadcast_attempt_record(self, vault, action):
        if vault.get("vault_id") in \
                self._broadcast_attempt_mismatches():
            raise LedgerError(
                f"vault {vault.get('vault_id')} broadcast "
                "attempt does not re-derive from its log entry; "
                f"refusing to {action} while a deleted or "
                "fabricated attempt could let a second, "
                "different spend reach the network (fix the "
                "state file visibly first)")

    def _require_attempt_matches(self, vault, kind, txid, action):
        """An unresolved attempt pins the vault to that one tx.

        The attempted POST may have been accepted, so until
        that txid is recorded or chain-confirmed, broadcasting
        or booking a different one -- any kind, the spends
        share one UTXO -- is refused.
        """
        attempt = vault.get("broadcast_attempt")
        if attempt and attempt.get("kind") == kind and \
                attempt.get("txid", "").lower() == \
                str(txid).lower() and \
                self._attempt_resolved(vault, kind,
                                       str(txid).lower()):
            # The pending field names this very tx and a
            # broadcast/settled record already resolves it
            # (books written before the settled-attempt gate
            # could hold exactly that): booking or recording
            # this same tx is the recovery that clears the
            # field, not a second spend. A different txid
            # still refuses below.
            return
        self._require_broadcast_attempt_record(vault, action)
        if attempt and (attempt.get("kind") != kind or
                        attempt.get("txid", "").lower()
                        != str(txid).lower()):
            raise LedgerError(
                f"a {attempt.get('kind')} broadcast of "
                f"{attempt.get('txid')} was attempted for this "
                "vault and its outcome is unresolved; refusing "
                f"to {action} a different transaction -- check "
                "that txid, re-broadcast only that same "
                "transaction, or book it with its *-chain "
                "command once it confirms")

    def _clear_broadcast_attempt(self, vault, kind, txid):
        attempt = vault.get("broadcast_attempt")
        if attempt and attempt.get("kind") == kind and \
                attempt.get("txid", "").lower() == \
                str(txid).lower():
            del vault["broadcast_attempt"]

    def record_broadcast_attempt(self, vault_id, kind, txid,
                                 now_unix):
        """Write-ahead intent: record kind + txid before a POST.

        Idempotent for the same kind + txid (the safe retry
        after an unknown outcome); a different unresolved
        attempt refuses. If the broadcast is already recorded
        the intent is already durable and nothing is written.
        The caller must save the books before POSTing -- this
        record only protects anyone once it is on disk.
        """
        _require_int(now_unix, "broadcast attempt time", 0, MAX_NOW_UNIX)
        if kind not in BROADCAST_KINDS:
            raise LedgerError(
                f"broadcast kind {kind!r} is not one of "
                f"{BROADCAST_KINDS}")
        if not isinstance(txid, str) or len(txid) != 64 or \
                any(c not in "0123456789abcdef"
                    for c in txid.lower()):
            raise LedgerError("broadcast attempt txid is not "
                              "64 hex")
        txid = txid.lower()
        vault = self._vault(vault_id)
        self._require_attempt_matches(
            vault, kind, txid, "attempt a broadcast of")
        if vault.get("broadcast_attempt"):
            return vault
        record_field, settled_field = \
            self._ATTEMPT_RESOLVERS[kind]
        existing = vault.get(record_field)
        if existing:
            if isinstance(existing, dict) and \
                    existing.get("txid", "").lower() == txid:
                return vault
            raise LedgerError(
                f"a different {kind} tx was already broadcast "
                f"for this vault; refusing to attempt {txid}")
        settled = vault.get(settled_field)
        if isinstance(settled, str) and settled:
            if settled.lower() == txid:
                # Already chain-booked (seizure keeps its
                # LIQUIDATED/DEFAULTED state after settlement,
                # so its broadcast command can be re-run):
                # the intent is long resolved, and writing a
                # fresh attempt would leave a pending field
                # the audit flags as a mismatch -- a harmless
                # re-run wedging the vault (reproduced
                # 2026-12-14).
                return vault
            raise LedgerError(
                f"a different {kind} tx {settled} was already "
                f"booked for this vault; refusing to attempt "
                f"{txid}")
        self._require_monotonic_vault_time(
            vault, now_unix, "broadcast attempt record")
        vault["broadcast_attempt"] = {
            "kind": kind, "txid": txid, "at_unix": now_unix}
        self.state["log"].append({
            "at_unix": now_unix, "vault_id": vault["vault_id"],
            "from": vault["state"], "to": vault["state"],
            "detail": self._broadcast_attempt_detail(kind, txid)})
        return vault

    def _require_seizure_record(self, vault, action):
        """Refuse ``action`` on a vault whose seizure record
        does not re-derive (see ``_seizure_record_mismatches``).
        The seizure paths do not run the full sane-books gate
        -- they book no supply, fees or draws -- but they must
        not broadcast or book a disposition over a record
        that was fabricated or deleted after booking."""
        if vault.get("vault_id") in \
                self._seizure_record_mismatches():
            raise LedgerError(
                f"vault {vault.get('vault_id')} seizure record "
                f"does not re-derive from its log entries and "
                f"the booked lock; refusing to {action} while "
                "a fabricated or deleted seizure could present "
                "collateral still in the vault as recovered "
                "(fix the state file visibly first)")

    def _require_refund_record(self, vault, action):
        """Refuse ``action`` on a vault whose refund record
        does not re-derive (see ``_refund_record_mismatches``).
        The funding, refund-settlement and seizure paths do
        not all run the full sane-books gate -- they book no
        supply, fees or draws -- but they must not fund,
        settle or seize against a refund whose locktime,
        destination or existence was edited after booking."""
        if vault.get("vault_id") in \
                self._refund_record_mismatches():
            raise LedgerError(
                f"vault {vault.get('vault_id')} refund record "
                f"does not re-derive from its log entry and "
                f"the vault bindings; refusing to {action} "
                "while the recorded unilateral exit could "
                "have been edited or deleted after booking "
                "(fix the state file visibly first)")

    def _require_refund_settlement_record(self, vault, action):
        """Refuse ``action`` on a vault whose refund
        settlement record does not re-derive (see
        ``_refund_settlement_record_mismatches``). The refund
        paths do not run the full sane-books gate -- they
        book no supply, fees or draws -- but they must not
        broadcast or settle over a settlement record that
        was fabricated before the exit settled, or edited
        after it did."""
        if vault.get("vault_id") in \
                self._refund_settlement_record_mismatches():
            raise LedgerError(
                f"vault {vault.get('vault_id')} refund "
                "settlement record does not re-derive from "
                "its log entry and the recorded refund; "
                f"refusing to {action} while the closing "
                "figure of the unilateral exit could have "
                "been edited, deleted or fabricated after "
                "booking (fix the state file visibly first)")

    def _require_authorisation_record(self, vault, action):
        """Refuse ``action`` on a vault whose authorisation
        record does not re-derive (see
        ``_authorisation_record_mismatches``). The release
        paths do not run the full sane-books gate -- they book
        no supply, fees or draws -- but they must not return
        collateral on a burn whose recorded authorisation was
        deleted or flipped to unverified after the fact."""
        if vault.get("vault_id") in \
                self._authorisation_record_mismatches():
            raise LedgerError(
                f"vault {vault.get('vault_id')} authorisation "
                f"record does not re-derive; refusing to "
                f"{action} while the mint/burn hybrid "
                "authorisation could have been deleted or "
                "flipped after booking (fix the state file "
                "visibly first)")

    def _require_sane_books(self, action):
        """Refuse to book ``action`` on corrupt accounting state.

        The draw math (draw = min(gap, fund)) and the supply
        arithmetic assume non-negative integer books; a negative
        fund books a negative draw and inflates the haircut by
        exactly the deficit, and a fractional one books
        fractional cents into the draw. Non-negative integers are
        not enough, though: until 2026-12-13 the conservation
        audit only *flagged* a mismatch in ``status()``, so a
        hand-inflated insurance fund -- flagged
        ``insurance_fund_cents`` -- still liquidated, drew the
        full gap from coverage that never existed, and booked a
        zero haircut (reproduced); inflated supply likewise
        minted/burned on top of itself. A flag nobody is forced
        to read is not a gate, so every transition that books
        supply, fees, draws or seeding now refuses while any
        audit identity fails. Corrupt books are fixed visibly in
        the state file, never booked over.
        """
        corrupt = sorted(
            field for field in ACCOUNTING_FIELDS
            if isinstance(self.state.get(field), bool)
            or not isinstance(self.state.get(field), int)
            or self.state[field] < 0)
        if corrupt:
            raise LedgerError(
                f"accounting field(s) {corrupt} are not "
                f"non-negative integers; refusing to {action} "
                "on corrupt books (the draw/supply arithmetic "
                "assumes sane books -- fix the state file "
                "visibly first)")
        _, mismatch = self._accounting_audit()
        if mismatch:
            raise LedgerError(
                f"accounting field(s) {mismatch} do not "
                f"re-derive from the vault records; refusing to "
                f"{action} on books that fail the conservation "
                "audit (an inflated fund or supply must not "
                "book real draws or issuance -- fix the state "
                "file visibly first)")
        identity = self._vault_identity_mismatches()
        if identity:
            raise LedgerError(
                f"vault record(s) {identity} do not re-derive "
                f"from the terms their vault id binds; refusing "
                f"to {action} on a record that is not the vault "
                "it claims to be (edited terms must not book "
                "supply, fees or draws -- fix the state file "
                "visibly first)")
        state_log = self._state_log_mismatches()
        if state_log:
            raise LedgerError(
                f"vault record(s) {state_log} are not in the "
                f"state their transition log replays to; "
                f"refusing to {action} on a resurrected or "
                "rewound vault (editing LIQUIDATED back to "
                "MINTED would draw the insurance fund a second "
                "time for one position -- fix the state file "
                "visibly first)")
        chronology = self._log_chronology_mismatches()
        if chronology:
            raise LedgerError(
                f"log chronology record(s) {chronology} do not "
                "re-derive as a timeline this ledger writes "
                "(non-negative integer stamps, each vault's "
                f"entries never running backwards); refusing to "
                f"{action} while a backdated or fractional log "
                "stamp could hide that the freshness and "
                "refund-lead gates were evaluated against a "
                "now the caller chose in the past (fix the "
                "state file visibly first)")
        replayed = self._replayed_attestation_vaults()
        if replayed:
            raise LedgerError(
                f"vault record(s) {replayed} were priced on an "
                "attestation older than one an earlier "
                "transition already accepted for that asset; "
                f"refusing to {action} while a replayed print "
                "could present a price selected from the past "
                "as the current one (freshness is a window, "
                "not an ordering -- the booking paths refuse "
                "to create these, so this is pre-guard or "
                "hand-edited state; fix the state file "
                "visibly first)")
        liquidation = self._liquidation_record_mismatches()
        if liquidation:
            raise LedgerError(
                f"liquidation record(s) {liquidation} do not "
                "re-derive from their recorded attestations, "
                "booked lock and the fund balance at that point "
                f"in the log; refusing to {action} while a "
                "draw/haircut split could restore coverage the "
                "fund already paid out (fix the state file "
                "visibly first)")
        mint_record = self._mint_record_mismatches()
        if mint_record:
            raise LedgerError(
                f"mint record(s) {mint_record} do not re-derive "
                f"from the booked lock, the recorded mint "
                f"attestations and the mint log entry; refusing "
                f"to {action} while an edited mint price could "
                "shrink the debt basis and make a liquidatable "
                "vault present as healthy (fix the state file "
                "visibly first)")
        lock_record = self._lock_record_mismatches()
        if lock_record:
            raise LedgerError(
                f"lock record(s) {lock_record} do not re-derive "
                f"from the lock log entry and the recorded lock/"
                f"broadcast/refund evidence; refusing to "
                f"{action} while an edited locked_sats could "
                f"inflate the collateral basis and mint a vault "
                f"that is born liquidatable, or a flipped "
                f"lock_chain_verified could present a caller-"
                f"supplied lock as chain-checked or mint a "
                f"chain-checked lock with no recorded refund "
                f"(fix the state file visibly first)")
        release_record = self._release_record_mismatches()
        if release_record:
            raise LedgerError(
                f"release record(s) {release_record} do not "
                f"re-derive from the release log entry, the "
                f"booked lock and the recorded evidence; "
                f"refusing to {action} while an edited "
                f"released_sats or a flipped chain-verified "
                f"flag could present a payout that never "
                f"happened as WP5 evidence (fix the state "
                f"file visibly first)")
        authorisation = self._authorisation_record_mismatches()
        if authorisation:
            raise LedgerError(
                f"authorisation record(s) {authorisation} do "
                f"not re-derive from the vault owner, the "
                f"propose-time ML-DSA-65 pin and the burn log "
                f"entry; refusing to {action} while a deleted "
                f"mint authorisation or a flipped burn "
                f"authorisation could present an unauthorised "
                f"transition as hybrid-verified (fix the state "
                f"file visibly first)")
        oracle_pin = self._oracle_pin_mismatches()
        if oracle_pin:
            raise LedgerError(
                f"oracle pin record {oracle_pin} does not "
                "re-derive from the ORACLE_PINNED log entry; "
                f"refusing to {action} while the trust root "
                "could have been swapped for an attacker's key "
                "after pinning (fix the state file visibly "
                "first)")
        refund_record = self._refund_record_mismatches()
        if refund_record:
            raise LedgerError(
                f"refund record(s) {refund_record} do not "
                "re-derive from their log entry and the vault "
                "bindings; refusing to "
                f"{action} while an edited refund locktime "
                "could hide how soon the collateral becomes "
                "spendable by the user alone (fix the state "
                "file visibly first)")
        refund_settlement = \
            self._refund_settlement_record_mismatches()
        if refund_settlement:
            raise LedgerError(
                f"refund settlement record(s) "
                f"{refund_settlement} do not re-derive from "
                "their log entry and the recorded refund; "
                f"refusing to {action} while an edited "
                "refunded_sats, a deleted settlement "
                "evidence or a flipped chain-verified flag "
                "could present a unilateral exit that never "
                "settled as WP5 evidence (fix the state "
                "file visibly first)")
        seizure_record = self._seizure_record_mismatches()
        if seizure_record:
            raise LedgerError(
                f"seizure record(s) {seizure_record} do not "
                "re-derive from their log entries and the "
                "booked lock; refusing to "
                f"{action} while a fabricated seizure could "
                "present collateral still in the vault as "
                "recovered (fix the state file visibly first)")
        lock_unspent = self._lock_unspent_record_mismatches()
        if lock_unspent:
            raise LedgerError(
                f"lock-unspent record(s) {lock_unspent} do not "
                f"re-derive from their transition log entries "
                f"and the booked lock; refusing to {action} "
                "while a fabricated re-check could present a "
                "transition whose backing was never verified "
                "unspent as WP5 evidence (fix the state file "
                "visibly first)")
        broadcast_record = self._broadcast_record_mismatches()
        if broadcast_record:
            raise LedgerError(
                f"broadcast record(s) {broadcast_record} do not "
                f"re-derive from their log entries and the "
                f"booked lock; refusing to {action} while a "
                "fabricated or deleted broadcast could let a "
                "second, different spend reach the network "
                "(fix the state file visibly first)")
        broadcast_attempt = \
            self._broadcast_attempt_mismatches()
        if broadcast_attempt:
            raise LedgerError(
                f"broadcast attempt record(s) "
                f"{broadcast_attempt} do not re-derive from "
                f"their log entries; refusing to {action} "
                "while a deleted attempt could let a second, "
                "different spend reach the network after an "
                "unknown-outcome POST (fix the state file "
                "visibly first)")
        binding_record = self._binding_record_mismatches()
        if binding_record:
            raise LedgerError(
                f"binding record(s) {binding_record} do not "
                f"re-derive from their creation log entry and "
                f"party keys; refusing to {action} while an "
                "edited HP key or ML-DSA-65 pin could redirect "
                "the 2-of-2 backing or replace the "
                "post-quantum half (fix the state file "
                "visibly first)")
        reused_address = self._reused_address_vaults()
        if reused_address:
            raise LedgerError(
                f"vault record(s) {reused_address} share a "
                "vault address with another record; refusing "
                f"to {action} while fresh address per lock "
                "is violated -- each binding re-derives "
                "cleanly on its own, so only the cross-vault "
                "check sees that two vaults' locks are linked "
                "on chain and their funding is "
                "indistinguishable by address (the booking "
                "paths refuse to create these, so this is "
                "pre-guard or hand-edited state; fix the "
                "state file visibly first)")
        conflicts = self._claim_conflicts()
        if conflicts:
            raise LedgerError(
                f"duplicate chain claim(s) {conflicts}; refusing "
                f"to {action} while one lock UTXO backs two "
                "vaults, one spend tx closes two, one tx is "
                "both a lock and a spend (its own vault's "
                "release included), or one vault claims one "
                "txid under two spend categories "
                "(the booking paths refuse to create these, so "
                "this is pre-guard or hand-edited state -- a "
                "flag in status() is not a gate, and minting "
                "here would issue supply against sats counted "
                "twice; fix the state file visibly first)")

        unaudited = self._unaudited_field_mismatches()
        if unaudited:
            raise LedgerError(
                f"record(s) {unaudited} carry field(s) no "
                "writer of this ledger writes; refusing to "
                f"{action} while unaudited content -- a "
                "hand-added beneficiary, memo or secret -- "
                "could ride inside the state file that serves "
                "as WP5 evidence (every re-derivation audit "
                "checks only the fields it knows, so this is "
                "pre-guard or hand-edited state; fix the state "
                "file visibly first)")

    @classmethod
    def load(cls, path):
        # Only a missing file is a fresh ledger. An existing file
        # that is not a strict-JSON object carrying the core books
        # refuses: until 2026-12-13 a file containing ``[]``,
        # ``null`` or ``0`` loaded as a fresh empty ledger (the
        # ``state or {...}`` default), so the next save silently
        # overwrote whatever the file had been, and duplicate keys
        # silently dropped the earlier value (see
        # _strict_json_load).
        try:
            raw = _read_state_bytes(path)
        except FileNotFoundError:
            ledger = cls()
            ledger._loaded_hashes[os.path.abspath(path)] = None
            return ledger
        state = _strict_json_load(
            io.BytesIO(raw), f"ledger state {path}")
        if not isinstance(state, dict):
            raise LedgerError(
                f"ledger state {path} is a JSON "
                f"{type(state).__name__}, not an object; refusing "
                "to treat it as a fresh empty ledger")
        missing = [field for field in CORE_STATE_FIELDS
                   if field not in state]
        if missing:
            raise LedgerError(
                f"ledger state {path} is missing core field(s) "
                f"{missing}; refusing to invent the missing books "
                "(truncated or foreign file -- fix it visibly)")
        ledger = cls(state)
        ledger._loaded_hashes[os.path.abspath(path)] = \
            hashlib.sha256(raw).hexdigest()
        return ledger

    def save(self, path):
        # Stale-writer gate: a ledger loaded from ``path`` may
        # only replace the exact bytes it loaded. The CLI file
        # lock serialises CLI commands, but it cannot see a
        # direct-API writer or a hand edit between this load
        # and this save, and until 2026-12-13 that writer's
        # booking was silently erased by the stale save
        # (reproduced: fund 500 saved, stale fund 700 saved
        # over it, books read 700). ``seq`` -- carried in the
        # state since the first slice and never written --
        # is the human-visible generation: every save bumps
        # it by one, and a corrupt seq refuses instead of
        # being carried forward unaudited. Honest limit: the
        # check-then-replace is not atomic against a writer
        # racing inside the same instant; the CLI lock is
        # that defence, this gate catches the sequential
        # stale writer the lock cannot see.
        # Symlink gate, the write half of _open_state_file's
        # O_NOFOLLOW: a ledger that was never loaded from
        # ``path`` (fresh, or loaded from the target) reaches
        # save() without load() refusing the link, and the
        # atomic replace below would swap the link itself for
        # a regular file, stranding the target's books stale
        # beside the new ones (reproduced 2026-12-14). Refuse
        # before the generation bumps, link and target both
        # untouched. Honest limit, as with the stale gate: a
        # link swapped in after this check is replaced as a
        # link, never written through, so no target is
        # truncated -- the path simply becomes the books.
        if os.path.islink(path):
            raise LedgerError(
                f"ledger state {path} is a symlink; "
                "refusing to save through it (the atomic "
                "replace would swap the link, not its "
                "target, and the two copies would diverge "
                "-- name the real state file)")
        # Hard-link gate, the write half of _open_state_file's
        # st_nlink check: a ledger never loaded from ``path``
        # reaches save() without load() refusing the second
        # name, and a link created between load and save
        # passes the stale-hash check below (same inode, same
        # bytes) -- either way the atomic replace would give
        # this name a fresh inode and strand the other name
        # on the old books (reproduced 2026-12-14). Refuse
        # before the generation bumps, both names untouched.
        try:
            existing = os.lstat(path)
        except FileNotFoundError:
            existing = None
        except OSError as exc:
            raise LedgerError(
                f"cannot save ledger state {path}: {exc}")
        if existing is not None \
                and not stat.S_ISREG(existing.st_mode):
            # Regular-file gate, the write half of
            # _open_state_file's check: load() refuses a
            # FIFO/directory/device at the state path, but a
            # ledger never loaded from ``path`` reached the
            # atomic replace directly -- which silently
            # destroyed a FIFO (another process's pipe became
            # the books) and escaped as an IsADirectoryError
            # traceback on a directory (both reproduced
            # 2026-12-14). The books replace a regular file
            # or nothing; refuse before the generation bumps,
            # the existing object untouched.
            raise LedgerError(
                f"ledger state {path} is not a regular file; "
                "refusing to save the books over it (the "
                "atomic replace would destroy whatever that "
                "path is -- name a regular state file)")
        if existing is not None \
                and existing.st_nlink > 1:
            raise LedgerError(
                f"ledger state {path} has "
                f"{existing.st_nlink} hard links; refusing "
                "to save books another name also names (the "
                "atomic replace would strand the other name "
                "on stale books -- remove the extra link, "
                "or copy the file for a backup)")
        key = os.path.abspath(path)
        if key in self._loaded_hashes:
            current = _state_file_hash(path)
            if current != self._loaded_hashes[key]:
                raise LedgerError(
                    f"ledger state {path} changed since this "
                    "ledger loaded it; refusing a stale save "
                    "that would erase the intervening booking "
                    "(reload and re-apply -- the file on disk "
                    "is untouched)")
        seq = self.state.get("seq")
        if isinstance(seq, bool) or not isinstance(seq, int) \
                or seq < 0:
            raise LedgerError(
                f"ledger seq {seq!r} is not a non-negative "
                "integer generation; refusing to save corrupt "
                "books forward (fix the state file visibly "
                "first -- the previous file is untouched)")
        self.state["seq"] = seq + 1
        try:
            # allow_nan=False: never write a NaN/Infinity token
            # the strict loader (or any strict JSON reader)
            # would refuse to read back. Serialise before
            # touching the filesystem, so a refusal leaves no
            # tmp file behind either.
            data = json.dumps(
                self.state, indent=2, sort_keys=True,
                allow_nan=False).encode("utf-8")
        except (ValueError, TypeError, RecursionError) as exc:
            self.state["seq"] = seq
            raise LedgerError(
                f"ledger state is not strict JSON ({exc}); "
                "refusing to write a state file that cannot be "
                "read back -- the previous file is untouched")
        if len(data) > MAX_LEDGER_STATE_BYTES:
            self.state["seq"] = seq
            raise LedgerError(
                f"ledger state serialises to {len(data)} bytes, "
                f"over the {MAX_LEDGER_STATE_BYTES}-byte cap "
                "load() enforces; refusing to write books the "
                "next command could not read back -- the "
                "previous file is untouched (archive the old "
                "books visibly and start a fresh state file)")
        # Exclusive tmp creation with an unguessable suffix,
        # fsync before the atomic replace and fsync the
        # directory after it: this file is the WP5 acceptance
        # record, so a crash must leave either the old state
        # or the new one, never a torn or vanished file. The
        # old predictable ``<path>.tmp.<pid>`` name was opened
        # with plain "w", which follows a pre-planted symlink
        # and truncates its target (reproduced 2026-12-13);
        # O_CREAT|O_EXCL refuses any pre-existing tmp, symlink
        # included, and 0o600 keeps the record operator-only.
        tmp = None
        try:
            for _ in range(10):
                candidate = (
                    f"{path}.tmp.{os.getpid()}."
                    f"{secrets.token_hex(8)}")
                try:
                    fd = os.open(
                        candidate,
                        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                        0o600)
                except FileExistsError:
                    continue
                tmp = candidate
                break
            if tmp is None:
                raise LedgerError(
                    "cannot create a fresh tmp file beside "
                    f"{path}; refusing to write through a "
                    "pre-existing tmp path")
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
            tmp = None
        except BaseException as exc:
            self.state["seq"] = seq
            if tmp is not None:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
            if isinstance(exc, OSError):
                # A missing parent directory, a full disk or
                # a permission refusal escaped as a raw
                # traceback (reproduced 2026-12-14: save()
                # into a nonexistent directory). The previous
                # file is untouched and the generation did
                # not bump, so this is a named refusal like
                # every other save() gate.
                raise LedgerError(
                    f"cannot save ledger state {path}: {exc} "
                    "(the previous file is untouched)") \
                    from exc
            raise
        # The replace has landed: from here the new books are
        # what load() reads, whatever the directory fsync
        # below does. Record the landed hash first, and report
        # a directory-fsync failure as what it is -- saved,
        # durability unconfirmed -- never as a plain refusal.
        # Until 2026-12-14 that failure escaped as a raw
        # OSError traceback after the replace (reproduced with
        # a failing directory fsync: fund 500 on disk at
        # generation 1, command reporting a crash), and an
        # operator who re-ran the apparently-failed command
        # booked it twice. The generation stays bumped for
        # the same reason: rolling it back would describe
        # books that no longer exist.
        self._loaded_hashes[key] = \
            hashlib.sha256(data).hexdigest()
        try:
            dir_fd = os.open(os.path.dirname(key), os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError as exc:
            raise LedgerSavedDurabilityError(
                f"ledger state {path} was saved at generation "
                f"{seq + 1}, but fsyncing its directory "
                f"failed: {exc}; the new books are on disk -- "
                "do not re-run the command (it would book "
                "twice); reload and check status first, and "
                "note a crash could still lose the rename") \
                from exc

    # -- helpers
    def _vault(self, vault_id):
        if not isinstance(vault_id, str):
            raise LedgerError(f"unknown vault {vault_id!r}")
        try:
            return self.state["vaults"][vault_id]
        except KeyError:
            raise LedgerError(f"unknown vault {vault_id!r}")

    def _require_monotonic_vault_time(self, vault, now_unix,
                                      action):
        """A vault's timeline never runs backwards.

        Every time gate in this ledger -- attestation freshness
        and expiry, the refund's 6h minimum lead at record and
        at mint, refund maturity -- is evaluated against the
        caller-supplied ``now_unix`` (the CLI's ``--now``), and
        until 2026-12-13 nothing tied that value to the vault's
        own history: a lock booked a year before its proposal
        was accepted (reproduced), and the same backdating makes
        a soon-maturing refund pass its lead check and a stale
        attestation verify as fresh, because both gates ask
        "how far is the deadline from now?" of a now the caller
        chose in the past. The floor is the latest integer
        timestamp already logged for this vault (its creation
        time included, in case the log was trimmed); equal
        timestamps stay legal -- same-second transitions are
        the demo norm. Honest limit: this bounds backdating to
        the vault's last recorded event, it does not prove the
        clock -- a first event, or one after a long idle gap,
        can still be stamped earlier than wall-clock reality.
        Phase 2 needs a trusted clock / chain-time anchor.
        """
        floor = vault.get("created_at_unix")
        if isinstance(floor, bool) or not isinstance(floor, int):
            floor = None
        for entry in self.state.get("log", []):
            if not isinstance(entry, dict) \
                    or entry.get("vault_id") != vault["vault_id"]:
                continue
            at = entry.get("at_unix")
            if isinstance(at, int) and not isinstance(at, bool) \
                    and (floor is None or at > floor):
                floor = at
        if floor is not None and now_unix < floor:
            raise LedgerError(
                f"{action} time {now_unix} is before this "
                f"vault's last recorded event at {floor}; "
                "refusing to run the vault timeline backwards "
                "(backdating would defeat the attestation "
                "freshness and refund-lead gates evaluated "
                "against now)")

    def _transition(self, vault, expected, new_state, now_unix, detail):
        # Backstop: every caller guards its own now_unix, but the
        # log this writes is the WP5 evidence record, so no path
        # may ever stamp it with a fractional/string/negative time.
        # The MAX_NOW_UNIX ceiling lives here and at every booking
        # entry point, not only in the CLI: until 2026-12-18 a
        # direct-API fund/propose/pin at now=10**18 still booked
        # the unrepresentable stamp the CLI gate exists to refuse
        # (reproduced), poisoning the monotonic floor for good.
        _require_int(now_unix, "transition time", 0, MAX_NOW_UNIX)
        self._require_monotonic_vault_time(
            vault, now_unix, f"transition to {new_state}")
        if vault["state"] != expected:
            raise LedgerError(
                f"vault is {vault['state']}, need {expected} "
                f"to reach {new_state}")
        vault["state"] = new_state
        self.state["log"].append({
            "at_unix": now_unix, "vault_id": vault["vault_id"],
            "from": expected, "to": new_state, "detail": detail})

    def _require_lock_unspent(self, vault, evidence, require,
                              action):
        """The lock UTXO must still be there at ``action`` time.

        ``lock-chain`` proved the UTXO at booking time; mint,
        burn and liquidate may each come hours or days later,
        after a cooperative spend, a matured refund, or a reorg
        erased the backing. Acting on the booking alone would
        issue supply against backing that left (mint), destroy
        supply and charge a redeem fee for a release that can
        never confirm (burn), or size the insurance draw and
        haircut against collateral that no longer exists,
        understating the loss (liquidate). A spent lock at any
        of these points is an incident to resolve by hand, not
        a clean transition, so the refusal leaves state
        unchanged. The operator CLI always fetches fresh
        evidence (``require=True``, fail-closed on API failure);
        the library path may omit it, and ``status()`` flags
        the unchecked transition so it never passes as WP5
        evidence.
        """
        lock_ev = vault.get("lock_evidence")
        if require and not lock_ev:
            raise LedgerError(
                f"this vault's lock was never chain-checked "
                f"(no lock-chain evidence); refusing to {action} "
                "against caller-supplied lock numbers (the "
                "plain offline lock is a demo path, never "
                f"backing for an operator {action})")
        if require and evidence is None:
            raise LedgerError(
                f"no {action}-time lock-unspent evidence "
                f"supplied; refusing to {action} on the "
                "strength of the lock-chain booking alone -- "
                "the UTXO may have been spent since it was "
                "booked")
        if evidence is None:
            return
        ev = evidence
        if not isinstance(ev, dict) or \
                not set(ev) <= LOCK_UNSPENT_EVIDENCE_FIELDS:
            raise LedgerError(
                "lock-unspent evidence is not in the exact shape "
                "signet.verify_lock_unspent writes; refusing to "
                f"{action} on evidence carrying fields no audit "
                "reads (they would be stored on the vault as "
                "unaudited content)")
        if not lock_ev:
            raise LedgerError(
                "lock-unspent evidence supplied for a vault "
                "with no chain-checked lock evidence to "
                "match it against; refusing")
        if ev.get("kind") != "lock_unspent" \
                or ev.get("spent") is not False \
                or ev.get("confirmed") is not True:
            raise LedgerError(
                "lock-unspent evidence does not say unspent "
                f"and still confirmed; refusing to {action} "
                "against backing the chain no longer shows "
                "(a spent lock here is an incident, not a "
                f"clean {action})")
        if (ev.get("txid") or "").lower() != \
                (vault.get("lock_txid") or "").lower() \
                or ev.get("vout_index") != \
                lock_ev.get("vout_index"):
            raise LedgerError(
                f"lock-unspent evidence names "
                f"{ev.get('txid')}:{ev.get('vout_index')}, "
                f"not this vault's lock UTXO "
                f"{vault.get('lock_txid')}:"
                f"{lock_ev.get('vout_index')}; evidence "
                "about another output proves nothing here")
        pinned_block = lock_ev.get("block_hash")
        if not isinstance(pinned_block, str) \
                or len(pinned_block) != 64 or any(
                    c not in "0123456789abcdef"
                    for c in pinned_block.lower()):
            # Until 2026-12-15 a missing pin skipped the
            # same-block comparison below entirely (`if
            # pinned_block`), so lock evidence booked without
            # its block hash (the saved --tx-json path copied
            # it unjudged) rechecked against any block the API
            # named. No pin, no recheck: the booking paths
            # refuse pin-less evidence now, and a pre-guard or
            # hand-edited record refuses here instead of
            # passing unchecked.
            raise LedgerError(
                "lock evidence carries no valid block_hash pin "
                f"({pinned_block!r}); refusing to {action} on a "
                "lock whose confirmation block was never "
                "recorded -- the same-block recheck would have "
                "nothing to hold the chain to")
        if (ev.get("block_hash") or "") \
                .lower() != pinned_block.lower():
            raise LedgerError(
                "lock-unspent evidence puts the lock in "
                f"block {ev.get('block_hash')}, not the "
                f"block {pinned_block} lock-chain pinned; "
                "the chain view changed under this vault, "
                f"refusing to {action} until a human "
                "re-checks it")
        if "block_height" in ev:
            # The height is booked verbatim, so it is judged
            # like every other height evidence carries: the
            # signet ceiling, and -- one block hash, one
            # height -- the height lock-chain pinned for that
            # same block when it recorded one. Until
            # 2026-12-15 neither held here, so evidence naming
            # the pinned hash at an absurd or simply different
            # height booked a chain view no chain has.
            height = ev["block_height"]
            pinned_height = lock_ev.get("block_height")
            if not isinstance(height, int) \
                    or isinstance(height, bool) \
                    or not 0 <= height <= _signet.MAX_TIP_HEIGHT \
                    or (pinned_height is not None
                        and height != pinned_height):
                raise LedgerError(
                    "lock-unspent evidence puts the lock at "
                    f"block height {height!r}, not the height "
                    f"{pinned_height!r} lock-chain pinned for "
                    "that block (or outside "
                    f"0..{_signet.MAX_TIP_HEIGHT}); the chain "
                    "view changed under this vault, refusing "
                    f"to {action} until a human re-checks it")

    # -- UTXO / txid uniqueness
    def _lock_claims(self):
        """Map (txid, vout|None) -> {vault_ids} for every lock claim.

        A claim is a booked lock, its chain evidence, or a recorded
        broadcast (a reservation: the output is spoken for before
        it confirms). ``vout`` is None when the record does not
        name one (plain caller-supplied lock, legacy records) --
        such a claim conservatively covers every output of the tx,
        because the ledger cannot tell which one backed the vault.
        """
        claims = {}
        for vid, v in self.state["vaults"].items():
            seen = set()
            for ev in (v.get("lock_evidence"), v.get("lock_broadcast")):
                if ev and ev.get("txid"):
                    seen.add((ev["txid"].lower(),
                              ev.get("vout_index")))
            if v.get("lock_txid") and not seen:
                seen.add((v["lock_txid"].lower(), None))
            for key in seen:
                claims.setdefault(key, set()).add(vid)
        return claims

    # Spend-side claim fields by category. Broadcast, evidence
    # and booked-txid records of one category are the same event
    # at different confirmations, so they share a txid legally;
    # two categories never do -- one tx is a cooperative
    # release, a timelocked refund, or a seizure, never two of
    # them, and never the lock it spends.
    _SPEND_CLAIM_FIELDS = {
        "release": ("release_txid", "release_evidence",
                    "release_broadcast"),
        "refund": ("refund_txid", "refund_evidence",
                   "refund_broadcast",
                   "refund_settlement_evidence"),
        "seizure": ("seizure_txid", "seizure_evidence",
                    "seizure_broadcast"),
    }

    def _spend_claims(self):
        """Map spend txid -> {category: {vault_ids}}.

        The pre-signed refund (``refund_evidence``) claims its
        txid from recording time, before any broadcast: until
        2026-12-13 it (and the plain ``refund_txid`` /
        ``seizure_txid`` fields) sat outside the claim maps, so
        the lock txid itself booked as its own vault's release
        -- RELEASED, no status flag -- and a refund recorded
        with ``txid == lock_txid`` named a spend of itself.
        """
        claims = {}
        for vid, v in self.state["vaults"].items():
            if not isinstance(v, dict):
                continue
            for category, fields in \
                    self._SPEND_CLAIM_FIELDS.items():
                for field in fields:
                    record = v.get(field)
                    txid = record.get("txid") \
                        if isinstance(record, dict) else record
                    if isinstance(txid, str) and txid:
                        claims.setdefault(txid.lower(), {}) \
                            .setdefault(category, set()).add(vid)
        return claims

    def _release_claims(self):
        """Map spend txid -> {vault_ids}, categories merged."""
        return {
            txid: set().union(*by_category.values())
            for txid, by_category in self._spend_claims().items()}

    def _claim_conflicts(self):
        """Chain claims no booking path would have created.

        ``_require_unclaimed_lock`` / ``_require_unclaimed_release``
        refuse these at booking time, but until 2026-12-13 a
        pre-guard or hand-edited duplicate was only *flagged* in
        ``status()``: copying one vault's lock txid onto a second
        LOCKED record minted both, issuing 1,998 cents of supply
        against one 37,895-sat lock (reproduced). The conflict
        shapes mirror the booking rules exactly: two vaults
        claiming lock outputs of one tx whose vouts overlap (a
        claim naming no vout covers every output), two vaults
        claiming one spend tx, one tx booked as both a lock and
        a spend (the same vault included -- a tx cannot spend
        its own output, yet until 2026-12-13 the vault's own
        lock txid booked as its release and closed it RELEASED
        with no flag firing, reproduced), or one vault claiming
        one txid under two spend categories (release and
        refund, say). The same tx funding two vaults through
        different named outputs stays legal.
        """
        conflicts = set()
        lock_claims = self._lock_claims()
        release_claims = self._release_claims()
        by_txid = {}
        for (txid, vout), vids in lock_claims.items():
            by_txid.setdefault(txid, []).append((vout, vids))
        for txid, claims in by_txid.items():
            for i, (vout_a, vids_a) in enumerate(claims):
                for vout_b, vids_b in claims[i + 1:]:
                    if vids_a != vids_b and (
                            vout_a is None or vout_b is None
                            or vout_a == vout_b):
                        conflicts.add(f"lock {txid}")
                if len(vids_a) > 1:
                    conflicts.add(f"lock {txid}:{vout_a}")
            if release_claims.get(txid):
                conflicts.add(f"lock/release {txid}")
        for txid, vids in release_claims.items():
            if len(vids) > 1:
                conflicts.add(f"release {txid}")
        for txid, by_category in self._spend_claims().items():
            seen = set()
            for vids in by_category.values():
                if seen & vids:
                    conflicts.add(f"spend {txid}")
                seen |= vids
        return sorted(conflicts)

    def _require_unclaimed_lock(self, vault, txid, vout_index=None):
        """One UTXO backs one vault, never two.

        Without this, the same confirmed lock output -- right
        address, right amount -- could be booked against a second
        vault (same party keys, fresh nonce) and minted against
        twice: synthetic supply backed by sats counted twice.
        The same tx funding two vaults through *different* outputs
        stays legal; a claim with no recorded vout blocks the
        whole tx, and a lock txid already booked as another
        vault's release (or vice versa) is refused too -- one tx
        is one event in this ledger.
        """
        txid = txid.lower()
        for (claimed_txid, claimed_vout), vids in \
                self._lock_claims().items():
            if claimed_txid != txid or vids == {vault["vault_id"]}:
                continue
            if vout_index is None or claimed_vout is None \
                    or claimed_vout == vout_index:
                raise LedgerError(
                    f"lock UTXO {txid}:{claimed_vout} already backs "
                    f"vault(s) {sorted(vids)}; refusing to count the "
                    "same sats as backing for a second vault")
        for claimed_txid, vids in self._release_claims().items():
            if claimed_txid == txid:
                raise LedgerError(
                    f"tx {txid} is already booked as the spend "
                    f"(release/refund/seizure) of vault(s) "
                    f"{sorted(vids)}; refusing to also book it "
                    "as a lock -- one tx is one event, and a "
                    "spend cannot be the lock it spends, this "
                    "vault's pre-signed refund included")

    def _require_unclaimed_release(self, vault, txid,
                                   category="release"):
        """One spend tx pays one vault, in one category, never
        two (mirror of ``_require_unclaimed_lock`` for the
        spend side). Re-booking the same category's txid for
        the same vault stays legal (broadcast -> confirmation
        is one event); the vault's own lock txid and its other
        categories' txids refuse -- until 2026-12-13 both
        booked, closing a vault RELEASED on its funding tx."""
        txid = txid.lower()
        for claimed_txid, vids in self._release_claims().items():
            if claimed_txid == txid and vids != {vault["vault_id"]}:
                raise LedgerError(
                    f"spend tx {txid} already closes vault(s) "
                    f"{sorted(vids)}; refusing to book the same "
                    f"payment as a second vault's {category}")
        for claimed_category, vids in \
                self._spend_claims().get(txid, {}).items():
            if claimed_category != category \
                    and vault["vault_id"] in vids:
                raise LedgerError(
                    f"tx {txid} is already booked as this "
                    f"vault's {claimed_category}; refusing to "
                    f"also book it as its {category} -- one tx "
                    "is one spend, never two categories")
        for (claimed_txid, _vout), vids in \
                self._lock_claims().items():
            if claimed_txid == txid:
                raise LedgerError(
                    f"tx {txid} is already booked as the lock "
                    f"of vault(s) {sorted(vids)}; refusing to "
                    f"also book it as a {category} -- a tx "
                    "cannot spend its own output")

    # -- lifecycle
    def propose(self, asset, minted_value_usd_cents, btc_price_usd_cents,
                now_unix, user_pubkey_hex,
                cr_bps_target=CLASS_A_TARGET_CR_BPS, nonce_hex=None,
                hp_pubkey_hex=None, mldsa_pubkey_hex=None):
        if asset not in PHASE1_ASSETS:
            raise LedgerError(
                f"asset {asset!r} is not a Phase 1 launch asset "
                f"{PHASE1_ASSETS} (listing is a separate decision)")
        _require_int(minted_value_usd_cents,
                     "minted value (cents)", 1, MAX_U64_CENTS)
        _require_int(btc_price_usd_cents, "BTC price (cents)", 1,
                     MAX_U64_CENTS)
        _require_int(now_unix, "creation time", 0, MAX_NOW_UNIX)
        # The Class A target is a floor, not a suggestion: both
        # Phase 1 assets are Class A (WHITEPAPER.md section 3.4,
        # 180% target / 150% line, a 30-point buffer). Until
        # 2026-12-12 propose accepted any target above the line,
        # so a 151% vault locked 31,789 sats for the US$ 10 demo
        # mint instead of 37,895 -- supply born with a 1-point
        # buffer the class pricing never agreed to, and
        # status() did not flag it (thin_mint compared against
        # the vault's own lowered target). A higher target stays
        # legal (the WP6 shock demo proposes 200%); a lower one
        # is a different risk class, not an operator choice.
        if (isinstance(cr_bps_target, bool)
                or not isinstance(cr_bps_target, int)
                or cr_bps_target < CLASS_A_TARGET_CR_BPS):
            raise LedgerError(
                f"target CR {cr_bps_target!r} bps is below the "
                f"Class A target {CLASS_A_TARGET_CR_BPS} bps "
                "(WHITEPAPER.md section 3.4); Phase 1 assets are "
                "Class A and the buffer is not negotiable at "
                "propose time")
        required_lock = lock_sats(
            minted_value_usd_cents, cr_bps_target, btc_price_usd_cents)
        if required_lock < MIN_VAULT_LOCK_SATS:
            raise LedgerError(
                f"required lock {required_lock} sats is below the "
                f"{MIN_VAULT_LOCK_SATS}-sat P2TR/P2WSH dust floor; "
                "a dust vault output is non-standard to relay, so "
                "this vault could never be funded (mint a larger "
                "value)")
        if required_lock > MAX_VAULT_LOCK_SATS:
            raise LedgerError(
                f"required lock {required_lock} sats exceeds "
                f"Bitcoin's MAX_MONEY ({MAX_VAULT_LOCK_SATS} sats, "
                "21M BTC); no output can ever fund this vault "
                "(mint a smaller value)")
        if nonce_hex is None:
            nonce_hex = secrets.token_hex(VAULT_NONCE_BYTES)
        vault_id = derive_vault_id(
            user_pubkey_hex, asset, minted_value_usd_cents,
            cr_bps_target, btc_price_usd_cents, required_lock,
            now_unix, nonce_hex)
        if vault_id in self.state["vaults"]:
            # Same terms + same nonce = same vault. Refuse loudly:
            # overwriting would erase a live position's record.
            raise LedgerError(
                f"vault {vault_id} already exists; refusing to "
                "overwrite it (propose again with a fresh nonce)")
        # Bind the funding address now, from both party keys. A
        # vault proposed without the HP key (offline demos, legacy
        # records) records no expected address and the chain paths
        # refuse it: an operator-supplied address string is not
        # evidence of 2-of-2 backing.
        binding = (derive_vault_address(user_pubkey_hex, hp_pubkey_hex)
                   if hp_pubkey_hex else {})
        # Fresh address per lock is a design rule (QUANTUM_WRAP_SPEC
        # section 5, PHASE1_PLAN.md WP2), not operator discipline:
        # the MuSig2 aggregate is a pure function of the two party
        # keys, so reusing a key pair -- in either order -- reuses
        # the vault address, linking the locks on chain and
        # exposing the same aggregate key for both. Refuse a second
        # vault at an address this ledger already knows, whatever
        # state the first vault is in: a released vault's address
        # stays burned.
        reused = [vid for vid, v in self.state["vaults"].items()
                  if binding.get("vault_address")
                  and v.get("vault_address")
                  == binding["vault_address"]]
        if reused:
            raise LedgerError(
                f"vault address {binding['vault_address']} is "
                f"already used by vault {reused[0]}; refusing to "
                "reuse it (fresh address per lock -- generate "
                "fresh user and HP keys for this vault)")
        # Bind the release destination too, from the owner key
        # alone: the burn authorisation binds the amount, not
        # where it goes, so without this any tb1 address -- the
        # HP's included -- would book as "the user was paid".
        payout_addresses = derive_user_payout_addresses(
            user_pubkey_hex)
        # Bind the post-quantum half now, before funding: the
        # ML-DSA-65 verifying key's fingerprint is recorded on the
        # vault, and mint/burn refuse any other key. Until
        # 2026-12-12 the key was supplied per mint/burn call, so a
        # fresh keypair signed and pinned itself -- whoever held
        # (or quantum-broke) the Schnorr key needed no ML-DSA seed
        # at all, and the hybrid authorisation was one signature
        # in two costumes. A vault proposed without the key
        # (offline demos, legacy records) records no pin and is
        # flagged in status(); the operator CLI requires the key
        # file at propose and refuses unpinned mint/burn.
        mldsa_fingerprint = (
            mldsa_pubkey_fingerprint(mldsa_pubkey_hex)
            if mldsa_pubkey_hex is not None else None)
        vault = {
            "vault_id": vault_id, "asset": asset, "state": "PROPOSED",
            "user_pubkey": user_pubkey_hex.lower(),
            "hp_pubkey": hp_pubkey_hex.lower() if hp_pubkey_hex else None,
            "aggregate_pubkey": binding.get("aggregate_pubkey"),
            "taproot_output_key": binding.get("taproot_output_key"),
            "vault_address": binding.get("vault_address"),
            "user_payout_addresses": payout_addresses,
            "mldsa_pubkey_sha256": mldsa_fingerprint,
            "vault_nonce": nonce_hex.lower(),
            "minted_value_usd_cents": minted_value_usd_cents,
            "collateral_ratio_bps": cr_bps_target,
            "btc_price_usd_cents_at_propose": btc_price_usd_cents,
            "required_lock_sats": required_lock,
            "locked_sats": 0, "lock_txid": None, "release_txid": None,
            # Chain-verification provenance: False until lock-chain /
            # release-chain evidence is booked. A caller-supplied
            # lock/release (offline demo, tests) must never be
            # indistinguishable from a Signet-verified one -- WP5
            # acceptance evidence depends on the difference.
            "lock_chain_verified": False,
            "release_chain_verified": False,
            "created_at_unix": now_unix,
        }
        self.state["vaults"][vault_id] = vault
        self.state["log"].append({
            "at_unix": now_unix, "vault_id": vault_id,
            "from": None, "to": "PROPOSED",
            # The entry names every propose-time binding (HP
            # key, vault address, ML-DSA-65 pin, payout
            # addresses), not just the terms: the stored
            # fields are held to it by
            # _binding_record_mismatches, so editing the HP
            # key or the pin after propose cannot redirect
            # the backing or replace the post-quantum half.
            "detail": self._propose_detail(vault)})
        return vault

    def lock(self, vault_id, txid, locked_sats, confirmations, now_unix,
             chain_verified=False, lock_vout_index=None):
        """Book a lock. ``chain_verified`` is set only by
        ``lock_verified`` from signet evidence; the plain path is
        caller-supplied numbers (offline demo/tests) and is recorded
        as UNVERIFIED on the vault and in ``status()``. The plain
        path names no vout, so its txid cannot back any other
        vault either (``_require_unclaimed_lock``)."""
        vault = self._vault(vault_id)
        self._require_broadcast_record(vault, "book a lock")
        _require_int(locked_sats, "locked sats", 0)
        _require_int(confirmations, "confirmations", None,
                     MAX_CONFIRMATIONS)
        _require_int(now_unix, "lock time", 0, MAX_NOW_UNIX)
        if not isinstance(txid, str) or len(txid) != 64 or any(c not in "0123456789abcdef"
                                  for c in txid.lower()):
            raise LedgerError("lock txid must be 64 hex characters")
        if confirmations < 1:
            raise LedgerError("lock needs at least 1 confirmation")
        if locked_sats < vault["required_lock_sats"]:
            raise LedgerError(
                f"locked {locked_sats} sats is below the required "
                f"{vault['required_lock_sats']} sats")
        if locked_sats > MAX_VAULT_LOCK_SATS:
            raise LedgerError(
                f"locked {locked_sats} sats exceeds Bitcoin's "
                f"MAX_MONEY ({MAX_VAULT_LOCK_SATS} sats, 21M BTC); "
                "no such output exists to book")
        if locked_sats < MIN_VAULT_LOCK_SATS:
            raise LedgerError(
                f"locked {locked_sats} sats is below the "
                f"{MIN_VAULT_LOCK_SATS}-sat P2TR/P2WSH dust "
                "floor; a dust vault output is non-standard to "
                "relay, so this lock could never have funded "
                "the vault as recorded")
        self._require_attempt_matches(vault, "lock", txid, "book")
        broadcast = vault.get("lock_broadcast")
        if broadcast and broadcast.get("txid") != txid.lower():
            raise LedgerError(
                f"lock txid {txid} is not the broadcast lock "
                f"{broadcast.get('txid')}; refusing to book a "
                "different funding tx (a replacement is a human "
                "decision, not a silent overwrite)")
        self._require_unclaimed_lock(vault, txid, lock_vout_index)
        self._transition(
            vault, "PROPOSED", "LOCKED", now_unix,
            f"lock {txid} {locked_sats} sats ({confirmations} conf)"
            + ("" if chain_verified else
               " [UNVERIFIED caller-supplied, not chain-checked]"))
        vault["locked_sats"] = locked_sats
        vault["lock_txid"] = txid
        vault["lock_chain_verified"] = bool(chain_verified)
        self._clear_broadcast_attempt(vault, "lock", txid)
        return vault

    @staticmethod
    def _vault_address_mismatch(vault):
        """True when the stored binding is not the party keys' vault.

        ``propose`` derives aggregate key, Taproot output key and
        address from the two party keys, but until 2026-12-13 the
        chain paths trusted the stored ``vault_address`` string:
        editing it to the owner's single-signature P2TR payout
        address booked a confirmed payment there as 2-of-2
        backing (reproduced), exactly the hole the binding was
        built to close, one hand-edit later. The payout binding
        already re-derives on every check; the vault binding now
        does too. A legacy record with no HP key and no stored
        binding is unbound (flagged separately), not mismatched;
        a stored binding with no HP key, an underivable key pair,
        or any stored field disagreeing with the derivation is
        a tampered record. Defensive: malformed records flag
        instead of crashing ``status()``.
        """
        stored = (vault.get("aggregate_pubkey"),
                  vault.get("taproot_output_key"),
                  vault.get("vault_address"))
        if not vault.get("hp_pubkey"):
            return any(stored)
        try:
            binding = derive_vault_address(
                vault.get("user_pubkey"), vault["hp_pubkey"])
        except (LedgerError, TypeError, ValueError):
            return True
        return stored != (binding["aggregate_pubkey"],
                          binding["taproot_output_key"],
                          binding["vault_address"])

    def _require_bound_vault_address(self, vault, evidence_address,
                                     action):
        self._require_binding_record(vault, action)
        if not vault.get("hp_pubkey") \
                and not vault.get("vault_address"):
            raise LedgerError(
                "vault was proposed without an HP key, so no vault "
                f"address is bound to it; refusing {action} rather "
                "than trusting an operator-supplied address (propose "
                "again with both party keys)")
        if self._vault_address_mismatch(vault):
            raise LedgerError(
                "stored vault binding (aggregate key, output key, "
                "address) does not re-derive from the recorded "
                f"party keys; refusing {action} on a tampered "
                "record (the stored address string alone is not "
                "evidence of 2-of-2 backing)")
        expected = derive_vault_address(
            vault["user_pubkey"], vault["hp_pubkey"])["vault_address"]
        if evidence_address != expected:
            raise LedgerError(
                f"{action} evidence pays {evidence_address!r}, not "
                f"this vault's bound MuSig2 address {expected!r}; "
                "refusing to book a lock that is not the 2-of-2 "
                "vault (a payment to any other address, however "
                "well confirmed, is not this vault's backing)")
        return expected

    def _require_vault_address_consistent(self, vault,
                                          evidence_address, action):
        """Exit-path variant: legacy unbound records keep their
        old leniency (``unbound_vaults`` flags them; they were
        never chain-funded through this ledger), but any record
        carrying a binding must re-derive it from the party keys
        and the evidence must spend that address -- a stored
        address edited after the lock, with the lock evidence
        edited to match, must not book a release/refund/seizure
        against a different UTXO than the 2-of-2 vault's."""
        if not vault.get("hp_pubkey") \
                and not vault.get("vault_address") \
                and not vault.get("aggregate_pubkey") \
                and not vault.get("taproot_output_key"):
            return
        self._require_bound_vault_address(
            vault, evidence_address, action)

    def _require_bound_payout_address(self, vault, evidence_address,
                                      action):
        """Refuse a release paying anyone but the vault owner.

        The bound set is re-derived from the recorded owner key on
        every check (deterministic, so pre-binding records with an
        owner key are covered too); a stored list that disagrees
        with the derivation is a tampered record and refuses.
        """
        owner = vault.get("user_pubkey")
        if not owner:
            raise LedgerError(
                "vault record has no owner key (pre-unification "
                f"ledger); refusing {action} rather than trusting "
                "an operator-supplied payout address")
        self._require_binding_record(vault, action)
        bound = derive_user_payout_addresses(owner)
        stored = vault.get("user_payout_addresses")
        if stored is not None and list(stored) != bound:
            raise LedgerError(
                "stored payout addresses do not match the owner "
                f"key's derivation; refusing {action} on a "
                "tampered record")
        if evidence_address not in bound:
            raise LedgerError(
                f"{action} evidence pays {evidence_address!r}, "
                f"not one of the vault owner's bound payout "
                f"addresses {bound}; refusing to book a release "
                "to a third party (the HP's wallet included) as "
                "the user being paid")
        return bound

    def _require_refund_matches(self, vault, lock_txid, vout_index,
                                locked_sats, action):
        """Refuse funding a vault with no recorded unilateral exit.

        The recorded refund must spend exactly this lock UTXO for
        exactly this amount: a refund signed against a different
        funding tx (replacement, operator error) does not rescue
        this lock, however valid its signature.
        """
        self._require_refund_record(vault, action)
        refund = vault.get("refund_evidence")
        if not refund:
            raise LedgerError(
                f"no pre-signed timelocked refund recorded for "
                f"this vault; refusing {action} -- funding a 2-of-2 "
                "vault without a unilateral exit bricks the "
                "collateral if the operator stalls (sign the "
                "refund, refund-record it, then fund)")
        checks = (
            (refund.get("lock_txid"), lock_txid, "lock txid"),
            (refund.get("lock_vout_index"), vout_index,
             "lock vout index"),
            (refund.get("locked_sats"), locked_sats, "locked sats"),
        )
        for got, want, label in checks:
            if got != want:
                raise LedgerError(
                    f"recorded refund {label} {got!r} does not "
                    f"match this lock's {want!r}; refusing {action} "
                    "-- that refund spends a different UTXO and "
                    "cannot rescue this lock")

    def record_refund(self, vault_id, evidence, now_unix):
        """Book the validated pre-signed refund; state unchanged.

        ``evidence`` comes from ``signet.validate_raw_refund_tx``
        (CLI ``refund-record`` runs it with signature
        verification). The ledger re-checks every field it gates
        on, so a caller cannot pair refund evidence for another
        vault, another destination, or a near/past locktime with
        this one. Recording is allowed while PROPOSED (the
        runbook order: sign + record before broadcasting the
        lock), LOCKED or MINTED (a late co-sign still beats no
        exit); a second, different refund is refused -- both
        would remain valid spends, and the earlier locktime is
        the one that governs, so silently replacing the record
        would hide it.
        """
        _require_int(now_unix, "refund record time", 0, MAX_NOW_UNIX)
        _require_exact_shape(
            evidence, VAULT_SPEND_RAW_FIELDS, "refund evidence")
        vault = self._vault(vault_id)
        self._require_refund_record(vault, "record a refund")
        if vault["state"] not in ("PROPOSED", "LOCKED", "MINTED"):
            raise LedgerError(
                f"vault is {vault['state']}; a refund is recorded "
                "before funding or while the position is open, "
                "not after burn/liquidation")
        if evidence.get("kind") != "refund":
            raise LedgerError(
                f"evidence kind is {evidence.get('kind')!r}, not "
                "'refund' (a cooperative release is not a "
                "timelocked exit)")
        if evidence.get("signature_verified") is not True:
            raise LedgerError(
                "refund evidence signature was not verified; "
                "refusing to book an exit that may not spend")
        if evidence.get("broadcast"):
            raise LedgerError(
                "refund evidence claims broadcast; a pre-signed "
                "refund is held, never sent, until it matures")
        self._require_bound_vault_address(
            vault, evidence.get("vault_address"), "refund")
        self._require_bound_payout_address(
            vault, evidence.get("user_address"), "refund")
        locked = evidence.get("locked_sats")
        if not isinstance(locked, int) or isinstance(locked, bool) \
                or locked < vault["required_lock_sats"]:
            raise LedgerError(
                f"refund locks {locked!r} sats, below the "
                f"required {vault['required_lock_sats']} sats")
        if vault.get("locked_sats") and locked != vault["locked_sats"]:
            raise LedgerError(
                f"refund prevout is {locked} sats, but this "
                f"vault locked {vault['locked_sats']} sats; the "
                "signature commits to the prevout amount, so this "
                "refund cannot spend this lock")
        if evidence.get("expected_release_sats") != locked \
                or evidence.get("redeem_fee_sats") != 0:
            raise LedgerError(
                "refund must return the FULL lock (no redeem "
                "fee); evidence does not decompose that way")
        paid = evidence.get("paid_sats")
        if not isinstance(paid, int) or isinstance(paid, bool) \
                or not 0 < paid <= locked:
            raise LedgerError(
                f"refund pays {paid!r} sats, outside "
                f"1..{locked}")
        lock_txid = evidence.get("lock_txid")
        if not isinstance(lock_txid, str) or len(lock_txid) != 64 \
                or any(c not in "0123456789abcdef"
                       for c in lock_txid.lower()):
            raise LedgerError("refund lock txid is not 64 hex")
        refund_txid = evidence.get("txid")
        if not isinstance(refund_txid, str) \
                or len(refund_txid) != 64 \
                or any(c not in "0123456789abcdef"
                       for c in refund_txid.lower()):
            raise LedgerError("refund txid is not 64 hex")
        if refund_txid.lower() == lock_txid.lower():
            raise LedgerError(
                "refund txid is its own lock txid; a tx cannot "
                "spend its own output, so this exit can never "
                "settle")
        # The pre-signed refund claims its txid now, not at
        # broadcast: no other vault's spend, no other category
        # of this vault, and no lock (this vault's included)
        # may reuse it.
        self._require_unclaimed_release(
            vault, refund_txid, "refund")
        vout_index = evidence.get("lock_vout_index")
        if not isinstance(vout_index, int) \
                or isinstance(vout_index, bool) or vout_index < 0:
            raise LedgerError(
                "refund lock vout index is not a non-negative int")
        locktime = evidence.get("locktime_unix")
        if not isinstance(locktime, int) \
                or isinstance(locktime, bool) \
                or locktime < MIN_TIMESTAMP_LOCKTIME:
            raise LedgerError(
                f"refund locktime {locktime!r} is not a Unix "
                "timestamp; a height-form or zero locktime would "
                "not timelock the refund")
        if locktime < now_unix + REFUND_MIN_LEAD_SECS:
            raise LedgerError(
                f"refund locktime {locktime} is less than "
                f"{REFUND_MIN_LEAD_SECS // 3_600}h ahead of "
                f"{now_unix}; it would mature on an open position "
                "almost immediately (the chain cannot see the "
                "mint)")
        broadcast = vault.get("lock_broadcast")
        if broadcast:
            self._require_refund_evidence_matches(
                evidence, broadcast.get("txid"),
                broadcast.get("vout_index"),
                broadcast.get("locked_sats"), "broadcast lock")
        if vault.get("lock_txid"):
            lock_ev = vault.get("lock_evidence") or {}
            self._require_refund_evidence_matches(
                evidence, vault["lock_txid"],
                lock_ev.get("vout_index", vout_index),
                vault["locked_sats"], "booked lock")
        existing = vault.get("refund_evidence")
        if existing:
            if existing.get("txid") == evidence.get("txid"):
                return vault
            raise LedgerError(
                f"a different refund {existing.get('txid')} "
                f"(locktime {existing.get('locktime_unix')}) is "
                f"already recorded; refusing "
                f"{evidence.get('txid')} -- both remain valid "
                "spends and the earlier locktime governs, so "
                "replacing the record would hide it")
        self._require_monotonic_vault_time(
            vault, now_unix, "refund record")
        vault["refund_evidence"] = evidence
        self.state["log"].append({
            "at_unix": now_unix, "vault_id": vault["vault_id"],
            "from": vault["state"], "to": vault["state"],
            "detail": f"pre-signed refund {evidence.get('txid')} "
                      f"recorded: spends lock {lock_txid}:"
                      f"{vout_index}, pays {paid} of {locked} sats "
                      f"to {evidence.get('user_address')} after "
                      f"locktime {locktime}"})
        return vault

    @staticmethod
    def _require_refund_evidence_matches(evidence, lock_txid,
                                         vout_index, locked_sats,
                                         label):
        checks = (
            (evidence.get("lock_txid"), lock_txid, "lock txid"),
            (evidence.get("lock_vout_index"), vout_index,
             "lock vout index"),
            (evidence.get("locked_sats"), locked_sats,
             "locked sats"),
        )
        for got, want, field in checks:
            if got != want:
                raise LedgerError(
                    f"refund {field} {got!r} does not match the "
                    f"{label}'s {want!r}; refusing to book an "
                    "exit that spends a different UTXO")

    def lock_verified(self, vault_id, evidence, now_unix):
        """Lock from chain-checked evidence (signet.verify_lock_tx).

        The evidence's own numbers drive the transition: the ledger
        re-checks the value against the vault's requirement here, so
        a caller cannot pair evidence for a smaller lock with this
        vault. The full evidence is recorded on the vault.
        """
        _require_int(now_unix, "lock time", 0, MAX_NOW_UNIX)
        _require_exact_shape(
            evidence, LOCK_EVIDENCE_FIELDS, "lock evidence")
        _require_block_pin(evidence, "lock evidence")
        vault = self._vault(vault_id)
        self._require_broadcast_record(vault, "book a lock")
        self._require_bound_vault_address(
            vault, evidence.get("vault_address"), "lock")
        if evidence.get("locked_sats", 0) < vault["required_lock_sats"]:
            raise LedgerError(
                f"evidence locks {evidence.get('locked_sats')} sats, "
                f"below the required {vault['required_lock_sats']} sats")
        # No recorded refund spending this UTXO, no lock booking:
        # an externally broadcast lock must not bypass the gate
        # record_lock_broadcast enforces. The refund can still be
        # co-signed and recorded now, against the confirmed UTXO.
        self._require_refund_matches(
            vault, evidence.get("txid"), evidence.get("vout_index"),
            evidence.get("locked_sats"), "lock")
        broadcast = vault.get("lock_broadcast")
        if broadcast:
            checks = (
                (evidence.get("txid"), broadcast.get("txid"),
                 "lock txid"),
                (evidence.get("vout_index"),
                 broadcast.get("vout_index"), "lock vout index"),
                (evidence.get("vault_address"),
                 broadcast.get("vault_address"), "vault address"),
                (evidence.get("locked_sats"),
                 broadcast.get("locked_sats"), "locked sats"),
            )
            for got, want, label in checks:
                if got != want:
                    raise LedgerError(
                        f"lock evidence {label} {got!r} does not "
                        f"match the broadcast lock's {want!r}; "
                        "refusing to book a different funding tx")
        out = self.lock(vault_id, evidence["txid"],
                        evidence["locked_sats"],
                        evidence["confirmations"], now_unix,
                        chain_verified=True,
                        lock_vout_index=evidence.get("vout_index"))
        vault["lock_evidence"] = evidence
        return out

    def _require_lock_broadcastable(self, vault, evidence):
        """Every refusal decidable locally, before any POST.

        Shared by ``record_lock_broadcast`` and the CLI (which
        validates the raw tx, runs this, and only then broadcasts
        -- a lock the ledger would refuse to book must never
        reach the network, because the POST is what moves the
        sats: re-running lock-broadcast on an already LOCKED
        vault would otherwise send a second funding tx to the
        vault address, stranding a UTXO outside the 1-input
        release, and only the booking would be refused).
        Returns the lock txid.
        """
        self._require_broadcast_record(
            vault, "broadcast a lock")
        if vault["state"] != "PROPOSED":
            raise LedgerError(
                f"vault is {vault['state']}, need PROPOSED to "
                "broadcast a lock")
        if evidence.get("required_sats") != vault["required_lock_sats"]:
            raise LedgerError(
                f"broadcast evidence required "
                f"{evidence.get('required_sats')!r} sats does not "
                f"match this vault's {vault['required_lock_sats']}")
        locked = evidence.get("locked_sats")
        if not isinstance(locked, int) or isinstance(locked, bool) \
                or locked < vault["required_lock_sats"]:
            raise LedgerError(
                f"broadcast evidence locks {locked!r} sats, below "
                f"the required {vault['required_lock_sats']} sats")
        vault_address = evidence.get("vault_address")
        if not isinstance(vault_address, str) or \
                not vault_address.startswith("tb1"):
            raise LedgerError(
                "broadcast evidence vault address is not a Signet "
                "tb1 address")
        self._require_bound_vault_address(
            vault, vault_address, "lock broadcast")
        vout_index = evidence.get("vout_index")
        if not isinstance(vout_index, int) \
                or isinstance(vout_index, bool) or vout_index < 0:
            raise LedgerError(
                "broadcast evidence vout index is not a "
                "non-negative int")
        txid = evidence.get("txid")
        if not isinstance(txid, str) or len(txid) != 64 or \
                any(c not in "0123456789abcdef" for c in txid.lower()):
            raise LedgerError("broadcast evidence txid is not 64 hex")
        self._require_attempt_matches(
            vault, "lock", txid, "broadcast")
        # The funding gate: no recorded refund spending exactly
        # this UTXO, no broadcast booking. The CLI checks the
        # same gate before the POST, so the coins never move
        # first and get refused after.
        self._require_refund_matches(
            vault, txid, vout_index, locked, "lock broadcast")
        existing = vault.get("lock_broadcast")
        if existing and existing.get("txid") != txid:
            raise LedgerError(
                f"a different lock tx {existing.get('txid')} was "
                f"already broadcast for this vault; refusing {txid} "
                "(resolve the replacement manually)")
        # A broadcast reserves the UTXO: a second vault must not
        # book (or broadcast against) the same output while this
        # one waits for confirmation.
        self._require_unclaimed_lock(vault, txid, vout_index)
        return txid

    def record_lock_broadcast(self, vault_id, evidence, now_unix):
        """Record a validated/broadcast lock; vault stays PROPOSED.

        Broadcast is not settlement — an unconfirmed funding tx is
        replaceable (full RBF relays regardless of the BIP 125
        signal), so the vault becomes LOCKED only when
        ``lock_verified`` confirms this same txid/vout/value on
        chain. A second, different lock txid is refused: it is a
        replacement or an operator error, either way a human
        decision. Re-recording the same txid is idempotent.
        """
        _require_int(now_unix, "lock broadcast time", 0, MAX_NOW_UNIX)
        _require_exact_shape(
            evidence, LOCK_BROADCAST_FIELDS, "lock broadcast evidence")
        vault = self._vault(vault_id)
        txid = self._require_lock_broadcastable(vault, evidence)
        existing = vault.get("lock_broadcast")
        if existing and existing.get("txid") == txid:
            self._clear_broadcast_attempt(vault, "lock", txid)
            return vault
        vault_address = evidence["vault_address"]
        locked = evidence["locked_sats"]
        vout_index = evidence["vout_index"]
        self._require_monotonic_vault_time(
            vault, now_unix, "lock broadcast record")
        vault["lock_broadcast"] = evidence
        self._clear_broadcast_attempt(vault, "lock", txid)
        self.state["log"].append({
            "at_unix": now_unix, "vault_id": vault["vault_id"],
            "from": "PROPOSED", "to": "PROPOSED",
            "detail": f"lock broadcast {txid} pays {locked} sats to "
                      f"{vault_address} (vout {vout_index}, "
                      f"rbf_signaling="
                      f"{evidence.get('rbf_signaling')}); awaiting "
                      "lock-chain confirmation"})
        return vault

    def _verify_hybrid_authorisation(
            self, vault, action, schnorr_message, user_pubkey_hex,
            schnorr_signature_hex, mldsa_signature_hex,
            mldsa_pubkey_hex, mldsa_verifier,
            require_mldsa_pin=False):
        """Both halves or no transition (fail closed, state unchanged).

        Schnorr half: owner-only, over ``schnorr_message``. ML-DSA-65
        half: ``mldsa_verifier(pubkey, signature)`` defaults to the
        Rust binary via ``mldsa.py`` and is injectable only so unit
        tests can exercise the ledger logic without cargo; the real
        binary is exercised in tests/test_mldsa.py. Returns the
        authorisation record stored on the vault.
        """
        if not user_pubkey_hex or not schnorr_signature_hex \
                or not mldsa_signature_hex:
            raise LedgerError(
                f"{action} needs the hybrid authorisation (owner "
                "Schnorr signature + ML-DSA-65 signature); refusing "
                "to record an unauthorised transition")
        pubkey = _canonical_hex_bytes(
            user_pubkey_hex, f"{action} signer pubkey")
        signature = _canonical_hex_bytes(
            schnorr_signature_hex, f"{action} Schnorr signature")
        mldsa = _canonical_hex_bytes(
            mldsa_signature_hex, f"{action} ML-DSA-65 signature")
        if len(mldsa) != ML_DSA_65_SIGNATURE_BYTES:
            raise LedgerError(
                f"ML-DSA-65 signature must be "
                f"{ML_DSA_65_SIGNATURE_BYTES} bytes, got {len(mldsa)}")
        owner = vault.get("user_pubkey")
        if not owner:
            raise LedgerError(
                "vault record has no owner key (pre-unification "
                f"ledger); refusing {action} rather than accepting "
                "any signer")
        # Owner is stored compressed (33 bytes); BIP 340 signs under
        # the x-only key (last 32). A valid signature from a
        # different key must not act on someone else's vault.
        if pubkey.hex() != owner[2:].lower():
            raise LedgerError(
                f"{action} signer is not the vault owner recorded "
                "at propose")
        digest = hashlib.sha256(schnorr_message).digest()
        if not bip340_verify(pubkey, signature, digest):
            raise LedgerError(
                f"{action} Schnorr signature does not verify")
        if not mldsa_pubkey_hex:
            raise LedgerError(
                f"{action} needs the pinned ML-DSA-65 pubkey; "
                "refusing to record an unverified post-quantum "
                "authorisation")
        # The supplied key must be the one bound at propose time.
        # Without this check any fresh ML-DSA-65 keypair verifies
        # against itself and the post-quantum half is theatre.
        # No pin recorded: the library path (tests, WP6 demo)
        # still works but status() flags the vault
        # mldsa_unpinned_vaults, so it cannot pass as WP5
        # evidence; the operator CLI passes require_mldsa_pin.
        fingerprint = mldsa_pubkey_fingerprint(mldsa_pubkey_hex)
        pinned_fingerprint = vault.get("mldsa_pubkey_sha256")
        if pinned_fingerprint is None:
            if require_mldsa_pin:
                raise LedgerError(
                    f"vault has no ML-DSA-65 key bound at propose; "
                    f"refusing to {action} against a key supplied "
                    "with the signature itself (re-propose with "
                    "the ML-DSA-65 pubkey file)")
        elif fingerprint != pinned_fingerprint:
            raise LedgerError(
                f"ML-DSA-65 pubkey supplied for {action} is not "
                "the key bound to this vault at propose; refusing "
                "(a self-declared signer is not the owner)")
        try:
            mldsa_ok = mldsa_verifier(mldsa_pubkey_hex,
                                      mldsa_signature_hex)
        except _mldsa.MldsaError as exc:
            raise LedgerError(str(exc))
        if not mldsa_ok:
            raise LedgerError(
                f"{action} ML-DSA-65 signature does not verify over "
                "the canonical digest")
        return {
            "user_pubkey": user_pubkey_hex,
            "schnorr_verified": True,
            "mldsa_signature_bytes": len(mldsa),
            "mldsa_verified": True,
            # Fingerprint, not the 1,952-byte key itself.
            "mldsa_pubkey_sha256": fingerprint,
        }

    def mint(self, vault_id, signed_attestation, pinned_oracle_pubkey_hex,
             now_unix, max_age_secs=None, max_confidence_bps=None,
             user_pubkey_hex=None, schnorr_signature_hex=None,
             mldsa_signature_hex=None, mldsa_pubkey_hex=None,
             mldsa_verifier=None, signed_btc_attestation=None,
             require_mldsa_pin=False, lock_unspent_evidence=None,
             require_lock_unspent=False):
        """Mint requires both oracle legs AND both hybrid halves.

        The ML-DSA-65 half binds every term field (``mldsa.
        mint_digest``, byte-identical to ``pqc.rs``); the Schnorr
        half binds vault id, asset, value and required lock
        (``mint_message``) and must come from the recorded owner.
        ``mldsa_verifier(pubkey, signature)`` is injectable only for
        unit tests; the default is the Rust binary.
        PHASE1_PLAN.md WP2 step 4 always required this; until
        2026-12-11 the ledger checked neither half.

        The BTCUSD leg is the collateral check the asset leg cannot
        do: the lock was sized at propose time from an
        operator-supplied BTC price, and until 2026-12-12 nothing
        re-priced the collateral at mint -- proposing at 10x the
        real BTC price locked 3,789 sats and minted US$ 10 of
        supply at an 18% real collateral ratio, far below the
        150% liquidation line (a BTC crash between propose and
        mint does the same thing honestly). Mint now requires a
        fresh BTCUSD TWAP attestation from the same pinned oracle
        and refuses, state unchanged, if the locked sats are worth
        at or below the liquidation line against the minted value
        (the line is inclusive, WHITEPAPER.md section 3.4, and the
        comparison is exact -- ``_at_or_below_liquidation_line`` --
        not the rounded bps): a vault must never be born
        liquidatable. The floor is the
        liquidation line, not the 180% target, because Phase 1 has
        no top-up and no abort path -- a target floor would refuse
        almost every honest mint whose lock confirmed after any
        downtick and strand it in LOCKED. A mint that lands below
        target but above the line is recorded (``mint_cr_bps``)
        and flagged in ``status()`` as ``thin_mint_vaults`` so the
        consumed buffer is visible, never silent.

        The backing itself is re-checked at issuance too, when
        ``lock_unspent_evidence`` is supplied (the operator CLI
        always fetches it, ``require_lock_unspent=True``):
        ``lock-chain`` proved the UTXO existed at booking time,
        but mint may come hours or days later, after a cooperative
        spend, a matured refund, or a reorg erased it. Until
        2026-12-12 nothing re-asked the chain, so supply could be
        issued against backing that had already left, and the
        first symptom would be a release that can never confirm.
        The evidence must name this vault's lock UTXO and say
        unspent + still confirmed; it is recorded on the vault,
        and ``status()`` flags chain-locked mints without it
        (``mint_lock_unspent_unchecked_vaults``) so a library or
        pre-guard mint never passes as WP5 evidence. The CLI
        requirement also refuses a lock that was never
        chain-checked at all: caller-supplied lock numbers are
        not backing an operator mint may issue against.
        """
        _require_int(now_unix, "mint time", 0, MAX_NOW_UNIX)
        vault = self._vault(vault_id)
        if vault["state"] != "LOCKED":
            raise LedgerError(f"vault is {vault['state']}, need LOCKED to mint")
        self._require_broadcast_attempt_record(vault, "mint")
        attempt = vault.get("broadcast_attempt")
        if attempt:
            # A pending refund attempt may already have moved
            # the collateral back to the user; minting supply
            # against it would issue unbacked synthetics.
            raise LedgerError(
                f"a {attempt.get('kind')} broadcast of "
                f"{attempt.get('txid')} is unresolved for this "
                "vault; refusing to mint until it is recorded "
                "or chain-confirmed")
        self._require_sane_books("mint")
        oracle_pubkey = self._require_pinned_oracle(
            pinned_oracle_pubkey_hex, "mint")
        refund = vault.get("refund_evidence")
        if vault.get("lock_chain_verified") and not refund:
            raise LedgerError(
                "chain-locked vault has no recorded pre-signed "
                "refund; refusing to mint against collateral "
                "with no unilateral exit (record the refund "
                "first)")
        if refund and refund.get("locktime_unix", 0) \
                < now_unix + REFUND_MIN_LEAD_SECS:
            # The 6h lead demanded when the refund was recorded
            # must still hold at issuance, not only at recording:
            # record at T with locktime T+6h, mint at T+6h-1m, and
            # the supply is born against collateral the user can
            # spend alone a minute later -- the matured-refund
            # refusal below this threshold never got a chance to
            # fire. Mint is the moment supply is created, so mint
            # is where the lead is re-checked.
            raise LedgerError(
                f"recorded refund locktime "
                f"{refund.get('locktime_unix')} is less than "
                f"{REFUND_MIN_LEAD_SECS // 3_600}h ahead of "
                f"{now_unix}; minting now would issue supply "
                "against backing the user can spend alone almost "
                "immediately (close or re-propose with a later "
                "refund)")
        self._require_lock_unspent(
            vault, lock_unspent_evidence, require_lock_unspent,
            "mint")
        confidence_cap = _effective_confidence_cap(max_confidence_bps)
        att = verify_attestation(signed_attestation,
                                 pinned_oracle_pubkey_hex, now_unix,
                                 max_age_secs, confidence_cap)
        if att["asset"] != vault["asset"]:
            raise LedgerError(
                f"attestation is for {att['asset']}, vault is {vault['asset']}")
        _require_phase1_provenance(att, "mint")
        if signed_btc_attestation is None:
            raise LedgerError(
                "mint needs a fresh BTCUSD attestation to re-price "
                "the collateral; refusing to mint against the "
                "operator-supplied propose-time BTC price alone")
        btc_att = verify_attestation(
            signed_btc_attestation, pinned_oracle_pubkey_hex,
            now_unix, None, confidence_cap)
        if btc_att["asset"] != "BTCUSD":
            raise LedgerError(
                f"collateral attestation is for {btc_att['asset']}, "
                "need BTCUSD")
        _require_phase1_provenance(btc_att, "mint")
        self._require_attestation_not_replayed(att, "mint")
        self._require_attestation_not_replayed(btc_att, "mint")
        collateral = collateral_value_cents(
            vault["locked_sats"], btc_att["price_usd_cents"])
        mint_cr = cr_bps(collateral,
                         vault["minted_value_usd_cents"])
        if _at_or_below_liquidation_line(
                vault["locked_sats"], btc_att["price_usd_cents"],
                vault["minted_value_usd_cents"]):
            raise LedgerError(
                f"collateral ratio at mint is {mint_cr} bps "
                f"({vault['locked_sats']} sats worth {collateral} "
                f"cents at the attested BTC price, against "
                f"{vault['minted_value_usd_cents']} cents minted), "
                f"at or below the {LIQUIDATION_CR_BPS} bps "
                "liquidation line (inclusive); refusing to mint a "
                "vault that is born liquidatable (re-propose at a "
                "current BTC price)")
        if mldsa_verifier is None:
            def mldsa_verifier(pubkey, signature):
                return _mldsa.verify_mint(
                    pubkey, signature, vault["vault_id"], vault["asset"],
                    vault["minted_value_usd_cents"],
                    vault["collateral_ratio_bps"],
                    vault["btc_price_usd_cents_at_propose"],
                    vault["required_lock_sats"],
                    vault["created_at_unix"])
        authorisation = self._verify_hybrid_authorisation(
            vault, "mint", mint_message(vault), user_pubkey_hex,
            schnorr_signature_hex, mldsa_signature_hex,
            mldsa_pubkey_hex, mldsa_verifier,
            require_mldsa_pin=require_mldsa_pin)
        fee = fee_cents(vault["minted_value_usd_cents"], MINT_FEE_BPS)
        self._transition(vault, "LOCKED", "MINTED", now_unix,
                         f"mint fee {fee} cents, attested "
                         f"{att['asset']} {att['price_usd_cents']} cents "
                         f"via {att['source']}; collateral "
                         f"{collateral} cents, CR {mint_cr} bps at "
                         f"attested BTC {btc_att['price_usd_cents']} "
                         "cents; hybrid authorisation "
                         "verified (Schnorr + ML-DSA-65)"
                         + ("; lock UTXO re-checked unspent on "
                            "chain at mint"
                            if lock_unspent_evidence else ""))
        vault["mint_fee_cents"] = fee
        vault["mint_oracle_pubkey"] = oracle_pubkey
        vault["mint_attestation"] = att
        vault["mint_btc_attestation"] = btc_att
        vault["mint_collateral_cents"] = collateral
        vault["mint_cr_bps"] = mint_cr
        vault["mint_authorisation"] = authorisation
        if lock_unspent_evidence is not None:
            vault["mint_lock_unspent_evidence"] = \
                lock_unspent_evidence
        self.state["synthetic_supply_cents"] += (
            vault["minted_value_usd_cents"] - fee)
        self._collect_fee(fee)
        self._record_accepted_attestations((att, btc_att))
        return vault

    def burn(self, vault_id, user_pubkey_hex, schnorr_signature_hex,
             mldsa_signature_hex, now_unix, mldsa_pubkey_hex=None,
             mldsa_verifier=None, require_mldsa_pin=False,
             lock_unspent_evidence=None, require_lock_unspent=False):
        """Burn requires BOTH halves of the hybrid authorisation.

        ``mldsa_pubkey_hex`` must be the ML-DSA-65 verifying key
        bound to the vault at propose time (fingerprint check);
        ``mldsa_verifier(pubkey, signature, vault_id, release_sats)``
        defaults to the Rust binary via ``mldsa.verify_burn`` and is
        injectable only so unit tests can exercise the ledger logic
        without cargo. Missing key or verifier failure refuses the
        burn (fail closed).

        The backing is re-checked too, when evidence is supplied
        (the operator CLI always fetches it): until 2026-12-12
        burn trusted the mint-time state, so a lock spent since
        mint -- matured refund, cooperative spend, reorg --
        still burned cleanly, destroying the supply, charging
        the redeem fee, and booking a release that could never
        confirm. The user's claim record is worth more than a
        clean-looking burn, so a spent lock refuses, state
        unchanged, as an incident.
        """
        _require_int(now_unix, "burn time", 0, MAX_NOW_UNIX)
        vault = self._vault(vault_id)
        if vault["state"] != "MINTED":
            raise LedgerError(f"vault is {vault['state']}, need MINTED to burn")
        self._require_sane_books("burn")
        self._require_lock_unspent(
            vault, lock_unspent_evidence, require_lock_unspent,
            "burn")
        if mldsa_verifier is None:
            def verify(pubkey, signature):
                return _mldsa.verify_burn(
                    pubkey, signature, vault_id,
                    release_sats(vault["locked_sats"]))
        else:
            def verify(pubkey, signature):
                return mldsa_verifier(
                    pubkey, signature, vault_id,
                    release_sats(vault["locked_sats"]))
        authorisation = self._verify_hybrid_authorisation(
            vault, "burn", burn_message(vault), user_pubkey_hex,
            schnorr_signature_hex, mldsa_signature_hex,
            mldsa_pubkey_hex, verify,
            require_mldsa_pin=require_mldsa_pin)
        fee = fee_cents(vault["minted_value_usd_cents"], MINT_FEE_BPS)
        redeem_fee = fee_cents(vault["minted_value_usd_cents"],
                               REDEEM_FEE_BPS)
        self._transition(
            vault, "MINTED", "BURNED", now_unix,
            f"release {release_sats(vault['locked_sats'])} sats; "
            f"hybrid authorisation verified (Schnorr + ML-DSA-65)"
            + ("; lock UTXO re-checked unspent on chain at burn"
               if lock_unspent_evidence else ""))
        vault["redeem_fee_cents"] = redeem_fee
        vault["burn_authorisation"] = authorisation
        if lock_unspent_evidence is not None:
            vault["burn_lock_unspent_evidence"] = \
                lock_unspent_evidence
        self.state["synthetic_supply_cents"] -= (
            vault["minted_value_usd_cents"] - fee)
        self._collect_fee(redeem_fee)
        return vault

    def release(self, vault_id, txid, now_unix):
        """Book a release from a caller-supplied txid only.

        Offline demo/tests path: recorded UNVERIFIED. The operator
        path is ``release_verified`` (release-chain), which books
        the amount actually paid from chain-checked evidence.
        """
        _require_int(now_unix, "release time", 0, MAX_NOW_UNIX)
        vault = self._vault(vault_id)
        self._require_authorisation_record(vault, "release")
        self._require_broadcast_record(vault, "release")
        broadcast = vault.get("release_broadcast")
        if broadcast and (not isinstance(txid, str)
                          or broadcast.get("txid") != txid.lower()):
            raise LedgerError(
                f"release txid {txid} is not the broadcast "
                f"release {broadcast.get('txid')}; refusing to "
                "book a different spend of the lock UTXO")
        if not isinstance(txid, str) or len(txid) != 64 or any(
                c not in "0123456789abcdef" for c in txid.lower()):
            raise LedgerError("release txid must be 64 hex characters")
        self._require_attempt_matches(
            vault, "release", txid, "book")
        self._require_unclaimed_release(vault, txid)
        self._transition(
            vault, "BURNED", "RELEASED", now_unix,
            f"release {txid} {release_sats(vault['locked_sats'])} sats"
            " [UNVERIFIED caller-supplied, not chain-checked]")
        vault["release_txid"] = txid
        vault["released_sats"] = release_sats(vault["locked_sats"])
        vault["release_chain_verified"] = False
        self._clear_broadcast_attempt(vault, "release", txid)
        return vault

    def _require_release_broadcastable(self, vault, evidence):
        """Every refusal decidable locally, before any POST.

        Shared by ``record_release_broadcast`` and the CLI (which
        validates the raw tx, runs this, and only then broadcasts
        -- a release the ledger would refuse to book must never
        reach the network, because the POST is what moves the
        sats: until 2026-12-12 the CLI checked only the payout
        address before sending, so release-broadcast on a MINTED
        (not yet burned) vault posted the cooperative spend --
        collateral returned while the synthetic was outstanding --
        and only the booking was refused; a second, different
        signed release likewise posted before its refusal).
        Returns the release txid.
        """
        self._require_broadcast_record(
            vault, "broadcast a release")
        if vault["state"] != "BURNED":
            raise LedgerError(
                f"vault is {vault['state']}, need BURNED to broadcast "
                "a release")
        self._require_authorisation_record(
            vault, "broadcast a release")
        lock_ev = vault.get("lock_evidence")
        if not lock_ev:
            raise LedgerError(
                "release broadcast needs chain-checked lock evidence "
                "(lock-chain first); refusing to spend against "
                "caller-supplied lock numbers")
        # A bound vault's release must spend the bound address,
        # even if a hand-edited state file carries lock evidence
        # naming another one.
        self._require_vault_address_consistent(
            vault, evidence.get("vault_address"), 'release')
        nominal = release_sats(vault["locked_sats"])
        checks = (
            (evidence.get("lock_txid"), vault["lock_txid"], "lock txid"),
            (evidence.get("lock_vout_index"), lock_ev["vout_index"],
             "lock vout index"),
            (evidence.get("vault_address"), lock_ev["vault_address"],
             "vault address"),
            (evidence.get("locked_sats"), vault["locked_sats"],
             "locked sats"),
            (evidence.get("expected_release_sats"), nominal,
             "nominal release"),
        )
        for got, want, label in checks:
            if got != want:
                raise LedgerError(
                    f"broadcast evidence {label} {got!r} does not match "
                    f"this vault's {want!r}")
        paid = evidence.get("paid_sats")
        if not isinstance(paid, int) or isinstance(paid, bool) or \
                not 0 < paid <= nominal or \
                paid + evidence.get("onchain_fee_sats", -1) != nominal or \
                evidence.get("miner_fee_sats") != \
                vault["locked_sats"] - paid or \
                evidence.get("redeem_fee_sats") != \
                vault["locked_sats"] - nominal:
            raise LedgerError(
                "broadcast evidence fee decomposition does not sum: "
                "paid + on-chain fee must equal the nominal release")
        if evidence.get("signature_verified") is not True:
            raise LedgerError(
                "broadcast evidence has no locally verified witness "
                "signature; refusing to record it")
        user_address = evidence.get("user_address")
        self._require_bound_payout_address(
            vault, user_address, "release broadcast")
        txid = evidence.get("txid")
        if not isinstance(txid, str) or len(txid) != 64 or \
                any(c not in "0123456789abcdef" for c in txid.lower()):
            raise LedgerError("broadcast evidence txid is not 64 hex")
        self._require_attempt_matches(
            vault, "release", txid, "broadcast")
        existing = vault.get("release_broadcast")
        if existing and existing.get("txid") != txid:
            raise LedgerError(
                f"a different release tx {existing.get('txid')} was "
                f"already broadcast for this vault; refusing {txid} "
                "(no RBF at sequence MAX — resolve manually)")
        self._require_unclaimed_release(vault, txid)
        return txid

    def record_release_broadcast(self, vault_id, evidence, now_unix):
        """Record a validated/broadcast release; vault stays BURNED.

        Broadcast is not settlement: the vault closes only when
        ``release_verified`` confirms this same txid on chain. A
        second, different release txid is refused — sequence MAX
        means no RBF, so a different spend of the lock UTXO is a
        double-spend attempt or an operator error, either way a
        human decision, not a silent overwrite. Re-recording the
        same txid is idempotent (safe retry after a crash).
        """
        _require_int(now_unix, "release broadcast time", 0, MAX_NOW_UNIX)
        _require_exact_shape(
            evidence, VAULT_SPEND_RAW_FIELDS, "release broadcast evidence")
        vault = self._vault(vault_id)
        txid = self._require_release_broadcastable(vault, evidence)
        existing = vault.get("release_broadcast")
        if existing and existing.get("txid") == txid:
            self._clear_broadcast_attempt(vault, "release", txid)
            return vault
        paid = evidence["paid_sats"]
        nominal = release_sats(vault["locked_sats"])
        user_address = evidence["user_address"]
        self._require_monotonic_vault_time(
            vault, now_unix, "release broadcast record")
        vault["release_broadcast"] = evidence
        self._clear_broadcast_attempt(vault, "release", txid)
        self.state["log"].append({
            "at_unix": now_unix, "vault_id": vault["vault_id"],
            "from": "BURNED", "to": "BURNED",
            "detail": f"release broadcast {txid} pays {paid} sats to "
                      f"{user_address} (nominal {nominal}, on-chain "
                      f"fee {evidence['onchain_fee_sats']}); awaiting "
                      "release-chain confirmation"})
        return vault

    def release_verified(self, vault_id, evidence, now_unix):
        """Release from chain-checked evidence (signet.verify_release_tx).

        The evidence is re-checked against this vault here, so a
        caller cannot pair another vault's release (or tampered
        numbers) with this one: lock txid/vout/address and locked
        amount must match the recorded lock evidence, and the fee
        decomposition must sum exactly. Books the amount actually
        paid to the user, not the nominal release.
        """
        _require_int(now_unix, "release time", 0, MAX_NOW_UNIX)
        _require_exact_shape(
            evidence, RELEASE_EVIDENCE_FIELDS, "release evidence")
        _require_block_pin(evidence, "release evidence")
        confirmations = _require_confirmations(
            evidence, "release evidence")
        vault = self._vault(vault_id)
        self._require_authorisation_record(vault, "release")
        self._require_broadcast_record(vault, "release")
        lock_ev = vault.get("lock_evidence")
        if not lock_ev:
            raise LedgerError(
                "chain-checked release needs chain-checked lock "
                "evidence (lock-chain first); refusing to verify a "
                "release against caller-supplied lock numbers")
        # A bound vault's release must spend the bound address,
        # even if a hand-edited state file carries lock evidence
        # naming another one.
        self._require_vault_address_consistent(
            vault, evidence.get("vault_address"), 'release')
        nominal = release_sats(vault["locked_sats"])
        checks = (
            (evidence.get("lock_txid"), vault["lock_txid"], "lock txid"),
            (evidence.get("lock_vout_index"), lock_ev["vout_index"],
             "lock vout index"),
            (evidence.get("vault_address"), lock_ev["vault_address"],
             "vault address"),
            (evidence.get("locked_sats"), vault["locked_sats"],
             "locked sats"),
            (evidence.get("expected_release_sats"), nominal,
             "nominal release"),
        )
        for got, want, label in checks:
            if got != want:
                raise LedgerError(
                    f"release evidence {label} {got!r} does not match "
                    f"this vault's {want!r}")
        paid = evidence.get("paid_sats")
        if not isinstance(paid, int) or isinstance(paid, bool) or \
                not 0 < paid <= nominal:
            raise LedgerError(
                f"release evidence paid {paid!r} sats, outside "
                f"1..{nominal}")
        if paid + evidence.get("onchain_fee_sats", -1) != nominal or \
                evidence.get("miner_fee_sats") != \
                vault["locked_sats"] - paid or \
                evidence.get("redeem_fee_sats") != \
                vault["locked_sats"] - nominal:
            raise LedgerError(
                "release evidence fee decomposition does not sum: "
                "paid + on-chain fee must equal the nominal release")
        user_address = evidence.get("user_address")
        self._require_bound_payout_address(
            vault, user_address, "release")
        txid = evidence.get("txid")
        if not isinstance(txid, str) or len(txid) != 64 or \
                any(c not in "0123456789abcdef" for c in txid.lower()):
            raise LedgerError("release evidence txid is not 64 hex")
        self._require_attempt_matches(
            vault, "release", txid, "book")
        broadcast = vault.get("release_broadcast")
        if broadcast and broadcast.get("txid") != txid:
            raise LedgerError(
                f"confirmed release {txid} is not the broadcast "
                f"release {broadcast.get('txid')}; refusing to book "
                "a different spend of the lock UTXO")
        self._require_unclaimed_release(vault, txid)
        self._transition(
            vault, "BURNED", "RELEASED", now_unix,
            f"release {txid} paid {paid} sats to {user_address} "
            f"(nominal {nominal}, on-chain fee "
            f"{evidence['onchain_fee_sats']}, "
            f"{confirmations} conf, chain-checked)")
        vault["release_txid"] = txid
        vault["released_sats"] = paid
        vault["release_chain_verified"] = True
        vault["release_evidence"] = evidence
        self._clear_broadcast_attempt(vault, "release", txid)
        return vault

    def _require_recorded_refund_settlement(self, vault, evidence,
                                              label):
        """Evidence must be THE recorded pre-signed refund, exactly.

        The recorded refund's txid was known before funding, so
        settlement accepts that txid and no other: a different
        spend of the lock UTXO -- even one with the same shape,
        amounts and destination -- is not the exit both parties
        pre-signed, and booking it as the refund would rewrite
        what was agreed. Amounts must decompose as the full lock
        (paid + miner fee, redeem fee zero) at the recorded
        locktime, to a bound payout address.
        """
        self._require_refund_record(vault, label)
        self._require_refund_settlement_record(vault, label)
        self._require_broadcast_record(vault, label)
        recorded = vault.get("refund_evidence")
        if not recorded:
            raise LedgerError(
                f"{label} needs a recorded pre-signed refund "
                "(refund-record first); there is no agreed exit "
                "to settle")
        lock_ev = vault.get("lock_evidence")
        if not lock_ev:
            raise LedgerError(
                f"{label} needs chain-checked lock evidence "
                "(lock-chain first); refusing to settle against "
                "caller-supplied lock numbers")
        self._require_vault_address_consistent(
            vault, evidence.get("vault_address"), label)
        checks = (
            (evidence.get("kind"), "refund", "kind"),
            (evidence.get("txid"), recorded.get("txid"), "txid"),
            (evidence.get("lock_txid"), vault["lock_txid"],
             "lock txid"),
            (evidence.get("lock_vout_index"), lock_ev["vout_index"],
             "lock vout index"),
            (evidence.get("vault_address"), lock_ev["vault_address"],
             "vault address"),
            (evidence.get("locked_sats"), vault["locked_sats"],
             "locked sats"),
            (evidence.get("locktime_unix"),
             recorded.get("locktime_unix"), "locktime"),
            (evidence.get("redeem_fee_sats"), 0, "redeem fee"),
        )
        for got, want, field in checks:
            if got != want:
                raise LedgerError(
                    f"{label} evidence {field} {got!r} does not "
                    f"match this vault's recorded refund {want!r}")
        paid = evidence.get("paid_sats")
        if not isinstance(paid, int) or isinstance(paid, bool) or \
                not 0 < paid <= vault["locked_sats"] or \
                paid + evidence.get("miner_fee_sats", -1) != \
                vault["locked_sats"] or \
                evidence.get("onchain_fee_sats") != \
                evidence.get("miner_fee_sats"):
            raise LedgerError(
                f"{label} evidence fee decomposition does not sum: "
                "paid + miner fee must equal the full lock (a "
                "refund charges no redeem fee)")
        self._require_bound_payout_address(
            vault, evidence.get("user_address"), label)
        self._require_attempt_matches(
            vault, "refund", evidence.get("txid"), label)
        # Decidable locally, so decided here: a refund txid some
        # other vault already claims must be refused before the
        # broadcast POST, not after it (record_refund_broadcast
        # re-checks through this same path).
        self._require_unclaimed_release(
            vault, evidence["txid"], "refund")
        return recorded

    def _require_refund_settleable(self, vault, label):
        if vault["state"] == "LOCKED":
            return
        if vault["state"] in ("MINTED", "BURNED"):
            raise LedgerError(
                f"vault is {vault['state']}; a refund settling "
                "against an open position returns the collateral "
                "while the synthetic is outstanding -- that is "
                "an incident/default event, not a clean refund, "
                "and this ledger will not book it as one "
                "(status flags it; the expiry-term policy is "
                "still open, research/sota-dlc.md Q6)")
        raise LedgerError(
            f"vault is {vault['state']}, need LOCKED (funded, "
            f"not yet minted) to settle a refund via {label}")

    def record_refund_broadcast(self, vault_id, evidence, now_unix):
        """Record a validated/broadcast matured refund; stays LOCKED.

        Broadcast is not settlement: the vault closes only when
        ``refund_verified`` confirms this same txid on chain.
        Re-recording the same txid is idempotent (safe retry).
        """
        _require_int(now_unix, "refund broadcast time", 0, MAX_NOW_UNIX)
        _require_exact_shape(
            evidence, VAULT_SPEND_RAW_FIELDS, "refund broadcast evidence")
        vault = self._vault(vault_id)
        self._require_refund_settleable(vault, "refund broadcast")
        recorded = self._require_recorded_refund_settlement(
            vault, evidence, "refund broadcast")
        if evidence.get("signature_verified") is not True:
            raise LedgerError(
                "broadcast evidence has no locally verified witness "
                "signature; refusing to record it")
        if evidence.get("broadcast") is not True:
            raise LedgerError(
                "broadcast evidence does not claim broadcast; a "
                "dry-run validation records nothing")
        if now_unix < recorded["locktime_unix"]:
            raise LedgerError(
                f"refund locktime {recorded['locktime_unix']} has "
                f"not matured at {now_unix}; refusing to record "
                "a broadcast the network would reject as non-final")
        existing = vault.get("refund_broadcast")
        if existing:
            if existing.get("txid") == evidence["txid"]:
                self._clear_broadcast_attempt(
                    vault, "refund", evidence["txid"])
                return vault
            raise LedgerError(
                f"a different refund tx {existing.get('txid')} was "
                "already broadcast for this vault; refusing "
                f"{evidence['txid']}")
        self._require_unclaimed_release(vault, evidence["txid"], "refund")
        self._require_monotonic_vault_time(
            vault, now_unix, "refund broadcast record")
        vault["refund_broadcast"] = evidence
        self._clear_broadcast_attempt(
            vault, "refund", evidence["txid"])
        self.state["log"].append({
            "at_unix": now_unix, "vault_id": vault["vault_id"],
            "from": "LOCKED", "to": "LOCKED",
            "detail": f"refund broadcast {evidence['txid']} pays "
                      f"{evidence['paid_sats']} sats to "
                      f"{evidence['user_address']} (full lock "
                      f"{vault['locked_sats']}, miner fee "
                      f"{evidence['miner_fee_sats']}); awaiting "
                      "refund-chain confirmation"})
        return vault

    def refund_verified(self, vault_id, evidence, now_unix):
        """Settle a confirmed refund: LOCKED -> REFUNDED.

        Pre-mint only: no synthetic was issued against this
        vault, so returning the full lock closes it cleanly and
        supply does not move. Books the amount actually paid.
        """
        _require_int(now_unix, "refund settlement time", 0, MAX_NOW_UNIX)
        _require_exact_shape(
            evidence, REFUND_SETTLEMENT_EVIDENCE_FIELDS,
            "refund settlement evidence")
        _require_block_pin(evidence, "refund settlement evidence")
        vault = self._vault(vault_id)
        self._require_refund_settleable(vault, "refund-chain")
        self._require_recorded_refund_settlement(
            vault, evidence, "refund-chain")
        confirmations = _require_confirmations(
            evidence, "refund-chain evidence")
        broadcast = vault.get("refund_broadcast")
        if broadcast and broadcast.get("txid") != evidence["txid"]:
            raise LedgerError(
                f"confirmed refund {evidence['txid']} is not the "
                f"broadcast refund {broadcast.get('txid')}; "
                "refusing to book a different spend of the lock "
                "UTXO")
        self._require_unclaimed_release(vault, evidence["txid"], "refund")
        paid = evidence["paid_sats"]
        self._transition(
            vault, "LOCKED", "REFUNDED", now_unix,
            f"refund {evidence['txid']} paid {paid} sats to "
            f"{evidence['user_address']} (full lock "
            f"{vault['locked_sats']}, miner fee "
            f"{evidence['miner_fee_sats']}, {confirmations} conf, "
            "chain-checked; no synthetic was minted)")
        vault["refund_txid"] = evidence["txid"]
        vault["refunded_sats"] = paid
        vault["refund_chain_verified"] = True
        vault["refund_settlement_evidence"] = evidence
        self._clear_broadcast_attempt(
            vault, "refund", evidence["txid"])
        return vault

    def _require_seizure_broadcastable(self, vault, evidence):
        """Every refusal decidable locally, before any POST.

        Shared by ``record_seizure_broadcast`` and the CLI (which
        validates the raw tx, runs this, and only then broadcasts
        -- a seizure the ledger would refuse to book must never
        reach the network, because the POST is what moves the
        sats). Returns the seizure txid.
        """
        if vault["state"] not in ("LIQUIDATED", "DEFAULTED"):
            raise LedgerError(
                f"vault is {vault['state']}, need LIQUIDATED or "
                "DEFAULTED to broadcast a seized-collateral "
                "disposition; spending a live position's lock "
                "is not a seizure")
        self._require_seizure_record(vault, "broadcast a seizure")
        self._require_refund_record(vault, "broadcast a seizure")
        lock_ev = vault.get("lock_evidence")
        if not lock_ev:
            raise LedgerError(
                "seizure broadcast needs chain-checked lock "
                "evidence (lock-chain first); refusing to spend "
                "against caller-supplied lock numbers")
        self._require_vault_address_consistent(
            vault, evidence.get("vault_address"), 'seizure')
        checks = (
            (evidence.get("kind"), "seizure", "kind"),
            (evidence.get("lock_txid"), vault["lock_txid"],
             "lock txid"),
            (evidence.get("lock_vout_index"), lock_ev["vout_index"],
             "lock vout index"),
            (evidence.get("vault_address"), lock_ev["vault_address"],
             "vault address"),
            (evidence.get("locked_sats"), vault["locked_sats"],
             "locked sats"),
        )
        for got, want, field in checks:
            if got != want:
                raise LedgerError(
                    f"seizure evidence {field} {got!r} does not "
                    f"match this vault's {want!r}")
        outputs = evidence.get("outputs")
        if not isinstance(outputs, list) or not outputs:
            raise LedgerError(
                "seizure evidence carries no outputs; nothing "
                "was seized")
        for output in outputs:
            if not isinstance(output, dict) or \
                    not isinstance(output.get("address"), str) or \
                    not output["address"].startswith("tb1") or \
                    not isinstance(output.get("sats"), int) or \
                    isinstance(output.get("sats"), bool) or \
                    output["sats"] <= 0:
                raise LedgerError(
                    f"seizure evidence output {output!r} is not a "
                    "positive Signet payment")
            if output["address"] == lock_ev["vault_address"]:
                raise LedgerError(
                    "seizure pays the vault address itself; the "
                    "sats would still sit in the vault, so that "
                    "is not a disposition")
        seized = sum(o["sats"] for o in outputs)
        miner_fee = evidence.get("miner_fee_sats")
        # The fee is judged, not just summed: until 2026-12-18
        # a negative miner fee decomposed perfectly, booking
        # 40,000 sats seized from a 37,895-sat lock (fee
        # -2,105, reproduced; the record audit flagged it only
        # after the unsettled sats were already zeroed), and a
        # float/bool fee summed equal too. No output set can
        # exceed the lock it spends.
        if isinstance(miner_fee, bool) \
                or not isinstance(miner_fee, int) \
                or miner_fee < 0 \
                or evidence.get("seized_sats") != seized \
                or seized + miner_fee != vault["locked_sats"]:
            raise LedgerError(
                "seizure evidence decomposition does not sum: "
                "outputs + a non-negative integer miner fee "
                "must equal the full lock")
        if evidence.get("signature_verified") is not True:
            raise LedgerError(
                "broadcast evidence has no locally verified "
                "witness signature; refusing to record it")
        txid = evidence.get("txid")
        if not isinstance(txid, str) or len(txid) != 64 or \
                any(c not in "0123456789abcdef" for c in txid.lower()):
            raise LedgerError("broadcast evidence txid is not 64 hex")
        recorded_refund = vault.get("refund_evidence") or {}
        if recorded_refund.get("txid", "").lower() == txid.lower():
            raise LedgerError(
                "this tx is the recorded pre-signed refund; it "
                "returns the full lock on top of the written-off "
                "synthetic (double recovery) and will not be "
                "broadcast as a seizure -- treat it as an incident")
        self._require_attempt_matches(
            vault, "seizure", txid, "broadcast")
        existing = vault.get("seizure_broadcast")
        if existing and existing.get("txid", "").lower() != txid.lower():
            raise LedgerError(
                f"a different seizure tx {existing.get('txid')} "
                f"was already broadcast for this vault; refusing "
                f"{txid} (no RBF at sequence MAX -- resolve "
                "manually)")
        booked = vault.get("seizure_txid")
        if booked:
            # Settlement keeps the LIQUIDATED/DEFAULTED state,
            # so unlike lock/release/refund the state alone
            # cannot stop a re-run: broadcasting the settled
            # tx again POSTs a confirmed spend (unknown-
            # outcome report, and before the settled-attempt
            # gate a mismatch-flagged attempt wedged the
            # vault). Nothing is left to broadcast.
            if booked.lower() == txid.lower():
                raise LedgerError(
                    f"seizure tx {txid} is already booked for "
                    "this vault; the disposition is settled "
                    "and there is nothing left to broadcast")
            raise LedgerError(
                f"a different seizure tx {booked} was already "
                f"booked for this vault; refusing {txid}")
        self._require_unclaimed_release(vault, txid, "seizure")
        return txid

    def record_seizure_broadcast(self, vault_id, evidence, now_unix):
        """Record a validated/broadcast seizure; state unchanged.

        Broadcast is not settlement: the collateral stays
        flagged unsettled (and the matured-refund flag stays up)
        until ``seizure_verified`` confirms this same txid on
        chain. A second, different seizure txid is refused --
        sequence MAX means no RBF, so a different spend is a
        double-spend attempt or an operator error. Re-recording
        the same txid is idempotent. Honest limit: signing the
        seizure needs both party keys (cooperative), so a
        liquidated user who refuses cannot be seized against
        this way; the non-cooperative path is the DLC CET
        machinery (research/sota-dlc.md), not this ledger.
        """
        _require_int(now_unix, "seizure broadcast time", 0, MAX_NOW_UNIX)
        _require_exact_shape(
            evidence, SEIZURE_BROADCAST_FIELDS, "seizure broadcast evidence")
        vault = self._vault(vault_id)
        txid = self._require_seizure_broadcastable(vault, evidence)
        existing = vault.get("seizure_broadcast")
        if existing and existing.get("txid", "").lower() == txid.lower():
            self._clear_broadcast_attempt(
                vault, "seizure", txid)
            return vault
        self._require_monotonic_vault_time(
            vault, now_unix, "seizure broadcast record")
        vault["seizure_broadcast"] = evidence
        self._clear_broadcast_attempt(vault, "seizure", txid)
        destinations = ", ".join(
            f"{o['sats']} sats to {o['address']}"
            for o in evidence["outputs"])
        self.state["log"].append({
            "at_unix": now_unix, "vault_id": vault["vault_id"],
            "from": vault["state"], "to": vault["state"],
            "detail": f"seizure broadcast {txid} disposes of the "
                      f"lock: {destinations} (miner fee "
                      f"{evidence['miner_fee_sats']}); awaiting "
                      "seizure-chain confirmation -- collateral "
                      "still unsettled until then"})
        return vault

    def seizure_verified(self, vault_id, evidence, now_unix):
        """Book the seized-collateral disposition of a liquidated
        or defaulted vault from chain-checked evidence
        (signet.verify_seizure_tx).

        Liquidation is accounting only; this records where the
        locked sats actually went when the lock UTXO was spent,
        clearing ``liquidation_collateral_unsettled_vaults``. The
        state stays LIQUIDATED/DEFAULTED (the distinction is the
        haircut record) and supply does not move -- it was
        written off at liquidation. Destination policy (fund,
        user residual, keeper) is not settled in Phase 1, so
        outputs are recorded verbatim, not judged; what is
        refused is booking anything that is not this vault's
        lock spend, the recorded pre-signed refund (that is the
        double-recovery incident, never a seizure), or a second
        different disposition. Re-booking the same txid is
        idempotent (safe retry after a crash).
        """
        _require_int(now_unix, "seizure settlement time", 0, MAX_NOW_UNIX)
        _require_exact_shape(
            evidence, SEIZURE_EVIDENCE_FIELDS, "seizure evidence")
        _require_block_pin(evidence, "seizure evidence")
        vault = self._vault(vault_id)
        if vault["state"] not in ("LIQUIDATED", "DEFAULTED"):
            raise LedgerError(
                f"vault is {vault['state']}, need LIQUIDATED or "
                "DEFAULTED to book a seized-collateral disposition; "
                "spending a live position's lock is not a seizure")
        self._require_seizure_record(vault, "book a seizure")
        self._require_refund_record(vault, "book a seizure")
        lock_ev = vault.get("lock_evidence")
        if not lock_ev:
            raise LedgerError(
                "seizure-chain needs chain-checked lock evidence "
                "(lock-chain first); refusing to verify a seizure "
                "against caller-supplied lock numbers")
        self._require_vault_address_consistent(
            vault, evidence.get("vault_address"), 'seizure')
        checks = (
            (evidence.get("kind"), "seizure", "kind"),
            (evidence.get("lock_txid"), vault["lock_txid"],
             "lock txid"),
            (evidence.get("lock_vout_index"), lock_ev["vout_index"],
             "lock vout index"),
            (evidence.get("vault_address"), lock_ev["vault_address"],
             "vault address"),
            (evidence.get("locked_sats"), vault["locked_sats"],
             "locked sats"),
        )
        for got, want, field in checks:
            if got != want:
                raise LedgerError(
                    f"seizure evidence {field} {got!r} does not "
                    f"match this vault's {want!r}")
        outputs = evidence.get("outputs")
        if not isinstance(outputs, list) or not outputs:
            raise LedgerError(
                "seizure evidence carries no outputs; nothing "
                "was seized")
        for output in outputs:
            if not isinstance(output, dict) or \
                    not isinstance(output.get("address"), str) or \
                    not output["address"].startswith("tb1") or \
                    not isinstance(output.get("sats"), int) or \
                    isinstance(output.get("sats"), bool) or \
                    output["sats"] <= 0:
                raise LedgerError(
                    f"seizure evidence output {output!r} is not a "
                    "positive Signet payment")
            if output["address"] == lock_ev["vault_address"]:
                raise LedgerError(
                    "seizure pays the vault address itself; the "
                    "sats would still sit in the vault, so that "
                    "is not a disposition")
        seized = sum(o["sats"] for o in outputs)
        miner_fee = evidence.get("miner_fee_sats")
        # The fee is judged, not just summed: until 2026-12-18
        # a negative miner fee decomposed perfectly, booking
        # 40,000 sats seized from a 37,895-sat lock (fee
        # -2,105, reproduced; the record audit flagged it only
        # after the unsettled sats were already zeroed), and a
        # float/bool fee summed equal too. No output set can
        # exceed the lock it spends.
        if isinstance(miner_fee, bool) \
                or not isinstance(miner_fee, int) \
                or miner_fee < 0 \
                or evidence.get("seized_sats") != seized \
                or seized + miner_fee != vault["locked_sats"]:
            raise LedgerError(
                "seizure evidence decomposition does not sum: "
                "outputs + a non-negative integer miner fee "
                "must equal the full lock")
        confirmations = _require_confirmations(
            evidence, "seizure evidence")
        txid = evidence.get("txid")
        if not isinstance(txid, str) or len(txid) != 64 or \
                any(c not in "0123456789abcdef" for c in txid.lower()):
            raise LedgerError("seizure evidence txid is not 64 hex")
        recorded_refund = vault.get("refund_evidence") or {}
        if recorded_refund.get("txid", "").lower() == txid.lower():
            raise LedgerError(
                "this tx is the recorded pre-signed refund; it "
                "returns the full lock on top of the written-off "
                "synthetic (double recovery) and will not be "
                "booked as a seizure -- treat it as an incident")
        self._require_attempt_matches(
            vault, "seizure", txid, "book")
        broadcast = vault.get("seizure_broadcast")
        if broadcast and broadcast.get("txid", "").lower() != \
                txid.lower():
            raise LedgerError(
                f"confirmed seizure {txid} is not the broadcast "
                f"seizure {broadcast.get('txid')}; refusing to "
                "book a different spend of the lock UTXO")
        existing = vault.get("seizure_txid")
        if existing:
            if existing.lower() == txid.lower():
                self._clear_broadcast_attempt(
                    vault, "seizure", txid)
                return vault
            raise LedgerError(
                f"a different seizure tx {existing} was already "
                f"booked for this vault; refusing {txid} (the "
                "lock UTXO spends once -- resolve manually)")
        self._require_unclaimed_release(vault, txid, "seizure")
        self._require_monotonic_vault_time(
            vault, now_unix, "seizure settlement")
        vault["seizure_txid"] = txid
        vault["seized_sats"] = seized
        vault["seizure_chain_verified"] = True
        vault["seizure_evidence"] = evidence
        self._clear_broadcast_attempt(vault, "seizure", txid)
        if vault.get("liquidation") is not None:
            vault["liquidation"]["collateral_sats_unsettled"] = 0
        destinations = ", ".join(
            f"{o['sats']} sats to {o['address']}" for o in outputs)
        self.state["log"].append({
            "at_unix": now_unix, "vault_id": vault["vault_id"],
            "from": vault["state"], "to": vault["state"],
            "detail": f"seizure {txid} disposed of the lock: "
                      f"{destinations} (miner fee "
                      f"{evidence['miner_fee_sats']}, "
                      f"{confirmations} conf, chain-checked; "
                      "destination policy not judged)"})
        return vault

    def liquidate(self, vault_id, signed_btc_attestation,
                  signed_asset_attestation, pinned_oracle_pubkey_hex,
                  now_unix, max_age_secs=None,
                  lock_unspent_evidence=None,
                  require_lock_unspent=False,
                  max_confidence_bps=None):
        """Manual liquidation, gated by the math: refused only while
        the attested collateral ratio is strictly above the 150%
        line -- the line is inclusive (WHITEPAPER.md sections
        3.4/10.1), so a position sitting exactly on it liquidates,
        decided by exact cross-multiplication, not rounded bps
        (``_at_or_below_liquidation_line``). The
        oracle attests prices; this ledger decides (WP3 correction).
        Freshness is kind-aware per leg by default: the BTCUSD leg
        must be a fresh TWAP (minutes), the equity leg may be the
        last official close (up to 96h) — the leg that moves 24/7
        is the one that must be live.

        The backing is re-checked too, when evidence is supplied
        (the operator CLI always fetches it): until 2026-12-12
        the draw and haircut were sized from ``locked_sats``
        alone, so a lock spent since mint -- matured refund,
        cooperative spend, reorg -- liquidated against phantom
        collateral and understated the loss the fund and the
        holders actually bear. A spent lock refuses, state
        unchanged, as an incident; booking it as an ordinary
        price liquidation would hide exactly the failure the
        insurance accounting exists to surface.
        """
        _require_int(now_unix, "liquidation time", 0, MAX_NOW_UNIX)
        vault = self._vault(vault_id)
        if vault["state"] != "MINTED":
            raise LedgerError(
                f"vault is {vault['state']}, need MINTED to liquidate")
        self._require_sane_books("liquidate")
        oracle_pubkey = self._require_pinned_oracle(
            pinned_oracle_pubkey_hex, "liquidate")
        self._require_lock_unspent(
            vault, lock_unspent_evidence, require_lock_unspent,
            "liquidate")
        # Same dispersion cap as mint, both legs: a wide or
        # unknown-dispersion print must not seize a vault either.
        # (Redemption/burn takes no price and never halts on
        # dispersion -- ORACLE_SPEC.md section 5.)
        confidence_cap = _effective_confidence_cap(max_confidence_bps)
        btc_att = verify_attestation(signed_btc_attestation,
                                     pinned_oracle_pubkey_hex, now_unix,
                                     max_age_secs, confidence_cap)
        asset_att = verify_attestation(signed_asset_attestation,
                                       pinned_oracle_pubkey_hex, now_unix,
                                       max_age_secs, confidence_cap)
        if btc_att["asset"] != "BTCUSD" or asset_att["asset"] != vault["asset"]:
            raise LedgerError("liquidation needs BTCUSD + vault-asset prices")
        _require_phase1_provenance(btc_att, "liquidate")
        _require_phase1_provenance(asset_att, "liquidate")
        self._require_attestation_not_replayed(btc_att, "liquidate")
        self._require_attestation_not_replayed(asset_att, "liquidate")
        # Debt scales with the mirrored asset since mint: units minted
        # at the mint attestation price, valued at the current price.
        mint_price = vault["mint_attestation"]["price_usd_cents"]
        debt = _round_half_up(
            vault["minted_value_usd_cents"] * asset_att["price_usd_cents"],
            mint_price)
        collateral = collateral_value_cents(vault["locked_sats"],
                                            btc_att["price_usd_cents"])
        ratio = _liquidation_cr_bps(
            vault["locked_sats"], btc_att["price_usd_cents"],
            vault["minted_value_usd_cents"],
            asset_att["price_usd_cents"], mint_price,
            collateral, debt)
        if not _at_or_below_liquidation_line(
                vault["locked_sats"], btc_att["price_usd_cents"],
                vault["minted_value_usd_cents"]
                * asset_att["price_usd_cents"], mint_price):
            raise LedgerError(
                f"collateral ratio {ratio} bps is above the "
                f"{LIQUIDATION_CR_BPS} bps liquidation line "
                "(inclusive); refusing")
        gap = max(0, debt - collateral)
        draw = min(gap, self.state["insurance_fund_cents"])
        haircut = gap - draw
        new_state = "DEFAULTED" if haircut > 0 else "LIQUIDATED"
        self._transition(
            vault, "MINTED", new_state, now_unix,
            f"CR {ratio} bps, debt {debt} cents, collateral "
            f"{collateral} cents, fund draw {draw} cents, "
            f"haircut {haircut} cents"
            + ("; lock UTXO re-checked unspent on chain at "
               "liquidation" if lock_unspent_evidence else ""))
        vault["liquidation"] = {
            "cr_bps": ratio, "debt_cents": debt,
            "collateral_cents": collateral, "fund_draw_cents": draw,
            "haircut_cents": haircut,
            # Accounting only: this transition moves no sats. The
            # full lock remains in the vault UTXO, unsettled, until
            # a seized-collateral settlement is booked (status
            # flags it as liquidation_collateral_unsettled_vaults).
            "collateral_sats_unsettled": vault["locked_sats"],
            "lock_unspent_evidence": lock_unspent_evidence,
            "oracle_pubkey": oracle_pubkey,
            "btc_attestation": btc_att, "asset_attestation": asset_att}
        self.state["insurance_fund_cents"] -= draw
        self.state["insurance_draws_cents"] += draw
        self.state["haircuts_cents"] += haircut
        fee = fee_cents(vault["minted_value_usd_cents"], MINT_FEE_BPS)
        self.state["synthetic_supply_cents"] -= (
            vault["minted_value_usd_cents"] - fee)
        self._record_accepted_attestations((btc_att, asset_att))
        return vault

    def fund_insurance(self, cents, now_unix):
        _require_int(cents, "insurance funding (cents)", 1,
                     MAX_INSURANCE_FUND_CENTS)
        _require_int(now_unix, "funding time", 0, MAX_NOW_UNIX)
        # Seeding books onto the same fund liquidation draws
        # from: on corrupt books it used to deepen a negative
        # fund, book fractional cents, or crash on a string.
        self._require_sane_books("fund the insurance fund")
        # Seeding alone must not take the balance outside
        # the u64 cent domain: two maximal seedings would
        # otherwise book a balance no u64 consumer can
        # represent. (Fee shares can still add on top of a
        # maximally seeded fund; that is earned income
        # re-derived by the audits, not a seeding typo.)
        if self.state["insurance_fund_cents"] + cents \
                > MAX_INSURANCE_FUND_CENTS:
            raise LedgerError(
                f"funding {cents} cents would take the "
                f"insurance fund to "
                f"{self.state['insurance_fund_cents'] + cents} "
                f"cents, above the "
                f"{MAX_INSURANCE_FUND_CENTS}-cent u64 ceiling; "
                "refusing to book a balance outside the cent "
                "domain every other term lives in")
        self.state["insurance_fund_cents"] += cents
        self.state["log"].append({
            "at_unix": now_unix, "vault_id": None, "from": None,
            "to": "INSURANCE_FUNDED", "detail": f"+{cents} cents"})
        return self.state["insurance_fund_cents"]

    def status(self, now_unix=None):
        if now_unix is not None:
            _require_int(now_unix, "status time", 0)
        # Shape gate (2026-12-18 hidden-client probe): status
        # audits hand-edited *values* (negative, fractional or
        # mismatched accounting is flagged below, never refused),
        # but shape-corrupt books escaped as tracebacks --
        # vaults as a list/string, a null or stateless vault, a
        # log of ints or a string -- and a string ``seq`` exited
        # 0 with nothing flagged. Books whose shape cannot be
        # audited refuse by name; writing commands already did.
        vaults = self.state.get("vaults")
        log = self.state.get("log")
        seq = self.state.get("seq")
        malformed = []
        if not isinstance(vaults, dict):
            malformed.append(
                f"vaults is {type(vaults).__name__}, not an object")
        else:
            malformed += [
                f"vault {vid!r} is not an object with a string state"
                for vid, v in vaults.items()
                if not isinstance(v, dict)
                or not isinstance(v.get("state"), str)]
        if not isinstance(log, list) or any(
                not isinstance(entry, dict) for entry in log):
            malformed.append("log is not a list of objects")
        if isinstance(seq, bool) or not isinstance(seq, int) \
                or seq < 0:
            malformed.append(
                f"seq {seq!r} is not a non-negative integer")
        malformed += [
            f"{field} is {type(self.state.get(field)).__name__}, "
            "not a number"
            for field in ("synthetic_supply_cents",
                          "fees_collected_cents",
                          "insurance_fund_cents",
                          "insurance_draws_cents", "haircuts_cents")
            if isinstance(self.state.get(field), bool)
            or not isinstance(self.state.get(field), (int, float))]
        if malformed:
            raise LedgerError(
                "ledger books are shape-corrupt and cannot be "
                "audited: " + "; ".join(malformed[:8])
                + ("; ..." if len(malformed) > 8 else "")
                + " (hand-edited or foreign state file -- fix it "
                "visibly; nothing was written)")
        supply = self.state["synthetic_supply_cents"]
        # When each vault minted / liquidated, from the transition
        # log: the stale-attestation flag below ages the recorded
        # attestations at the moment they were consumed, not now.
        minted_at, liquidated_at = {}, {}
        for entry in self.state["log"]:
            if entry.get("to") == "MINTED":
                minted_at[entry.get("vault_id")] = entry.get("at_unix")
            elif entry.get("to") in ("LIQUIDATED", "DEFAULTED"):
                liquidated_at[entry.get("vault_id")] = \
                    entry.get("at_unix")

        def _stale_at_use(att, used_at):
            return (
                isinstance(att, dict)
                and att.get("kind") in PRICE_KINDS
                and isinstance(att.get("window_secs"), int)
                and isinstance(att.get("observed_at_unix"), int)
                and isinstance(used_at, int)
                and used_at - att["observed_at_unix"]
                > default_max_age_secs(att))

        # Replay audit (see _replayed_attestation_vaults):
        # mint/liquidate refuse to create these and the
        # sane-books gate refuses to book on top of them, so
        # a flagged vault is pre-guard or hand-edited state.
        replayed_attestation_vaults = \
            self._replayed_attestation_vaults()
        latest_attestation_observed_at_unix = {
            asset: self._latest_attestation_observed_at(asset)
            for asset in PHASE1_ASSETS + ("BTCUSD",)
            if self._latest_attestation_observed_at(asset)
            is not None}
        # Timeline audit: vaults whose logged events run
        # backwards -- pre-guard or hand-edited state, since
        # every transition/record now refuses a now_unix before
        # the vault's last recorded event. A backwards stamp
        # means the freshness / refund-lead gates were (or
        # could have been) evaluated against a backdated now.
        out_of_order_log_vaults = set()
        latest_log_at_by_vault = {}
        for entry in self.state.get("log", []):
            if not isinstance(entry, dict):
                continue
            vid, at = entry.get("vault_id"), entry.get("at_unix")
            if vid is None or not isinstance(at, int) \
                    or isinstance(at, bool):
                continue
            latest = latest_log_at_by_vault.get(vid)
            if latest is not None and at < latest:
                out_of_order_log_vaults.add(vid)
            if latest is None or at > latest:
                latest_log_at_by_vault[vid] = at

        negative_accounting_fields, accounting_mismatch_fields = \
            self._accounting_audit()

        return {
            "vaults": {vid: v["state"]
                       for vid, v in self.state["vaults"].items()},
            # Vaults whose lock/release was booked from caller-
            # supplied numbers, never chain-checked. Non-empty means
            # this ledger cannot serve as WP5 acceptance evidence
            # for those vaults. Legacy records predate the flags:
            # recorded evidence counts as verified, its absence
            # does not.
            "unverified_lock_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if v.get("lock_txid")
                and not v.get("lock_chain_verified")
                and "lock_evidence" not in v),
            # Vaults with no HP key bound at propose: the chain
            # paths refuse them, so they can never become WP5
            # evidence; listed so the operator re-proposes instead
            # of discovering it at lock time.
            "unbound_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if not v.get("vault_address")),
            # Stored binding that does not re-derive from the
            # recorded party keys: hand-edited address/aggregate/
            # output key, an HP key swapped after propose, or a
            # binding with no HP key at all. The chain paths
            # re-derive and refuse these; a flagged vault's lock
            # is not proven 2-of-2 backing, never WP5 evidence.
            "vault_address_mismatch_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if self._vault_address_mismatch(v)),
            "unverified_release_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if v.get("release_txid")
                and not v.get("release_chain_verified")
                and "release_evidence" not in v),
            # Chain evidence that is not fully proven: booked
            # evidence lacking the locally verified Merkle proof
            # or the raw-content binding (``--tx-json`` offline
            # fixtures, pre-guard records, hand-edited state).
            # The Merkle proof alone binds only the txid; without
            # the raw binding the JSON contents were trusted, so
            # a flagged vault is not WP5 acceptance evidence
            # however chain-checked it claims to be.
            "unproven_chain_evidence_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if any(
                    isinstance(v.get(key), dict) and not (
                        (v[key].get("merkle_proof") or {}).get(
                            "proof_verified")
                        and (v[key].get("raw_tx") or {}).get(
                            "contents_verified"))
                    for key in ("lock_evidence", "release_evidence",
                                "refund_settlement_evidence",
                                "seizure_evidence"))),
            # Backing counted twice / one payment closing two
            # vaults. The entry points refuse to create these, so
            # a non-empty list means a pre-guard or hand-edited
            # state file -- audit before trusting any total.
            "duplicate_lock_utxos": sorted(
                f"{txid}:{vout}" for (txid, vout), vids
                in self._lock_claims().items() if len(vids) > 1),
            "duplicate_release_txids": sorted(
                txid for txid, vids in self._release_claims().items()
                if len(vids) > 1),
            # Every chain-claim conflict the booking gate
            # enforces (see _claim_conflicts): duplicated lock
            # UTXOs / spend txids above, plus one tx booked as
            # both lock and spend -- the vault's own lock txid
            # as its release included -- or under two spend
            # categories of one vault. Booking transitions
            # refuse while any exist.
            "chain_claim_conflicts": self._claim_conflicts(),
            # Vault addresses shared by two vaults: propose refuses
            # to create these (fresh address per lock), so a
            # non-empty list means a pre-guard or hand-edited state
            # file whose locks are linked on chain. Booking
            # transitions and the chain paths refuse while any
            # exist (see _reused_address_vaults, which names the
            # vaults; this list names the addresses).
            "reused_address_mismatch_vaults":
                self._reused_address_vaults(),
            "reused_vault_addresses": sorted(
                addr for addr in {
                    v.get("vault_address")
                    for v in self.state["vaults"].values()}
                if addr and sum(
                    1 for v in self.state["vaults"].values()
                    if v.get("vault_address") == addr) > 1),
            # Party keys sharing an x-coordinate (identical, or
            # negations of each other): one secret holds both
            # shares, so the "2-of-2" lock is spendable alone.
            # Propose refuses to create these since 2026-12-12
            # (before that only byte-identical keys were refused),
            # so a non-empty list means pre-guard or hand-edited
            # state whose backing was never really co-signed.
            "single_secret_party_key_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if isinstance(v.get("user_pubkey"), str)
                and isinstance(v.get("hp_pubkey"), str)
                and len(v["user_pubkey"]) == 66
                and len(v["hp_pubkey"]) == 66
                and v["user_pubkey"][2:].lower()
                == v["hp_pubkey"][2:].lower()),
            # Vaults minted below their target CR (BTC fell, or
            # the propose price was optimistic, between propose
            # and mint): above the liquidation line or the mint
            # would have been refused, but part of the buffer is
            # already consumed. The comparison floor is the
            # Class A target, not only the vault's own target:
            # a pre-guard or hand-edited vault that proposed at
            # 151% and minted at 160% is thin against the class
            # buffer even though it beat its own lowered target.
            # A minted vault with no recorded mint CR predates
            # the collateral check -- its ratio at mint is
            # unknown, so it is flagged too.
            "thin_mint_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if v.get("mint_attestation") is not None
                and (v.get("mint_cr_bps") is None
                     or v["mint_cr_bps"]
                     < max(v["collateral_ratio_bps"],
                           CLASS_A_TARGET_CR_BPS))),
            # Chain-locked vaults minted without a mint-time
            # re-check that the lock UTXO was still unspent
            # (library/demo path, or pre-guard state): the
            # backing was proven at booking time, never at
            # issuance, so the mint is not WP5 evidence.
            "mint_lock_unspent_unchecked_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if v.get("mint_attestation") is not None
                and v.get("lock_chain_verified")
                and not v.get("mint_lock_unspent_evidence")),
            # Same re-check at the two exits: a chain-locked
            # vault burned or liquidated without fresh
            # lock-unspent evidence (library/demo path, or
            # pre-guard state) may have destroyed supply, or
            # sized a draw/haircut, against backing that had
            # already left -- not WP5 evidence either.
            "burn_lock_unspent_unchecked_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if v.get("burn_authorisation") is not None
                and v.get("lock_chain_verified")
                and not v.get("burn_lock_unspent_evidence")),
            "liquidation_lock_unspent_unchecked_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if v.get("liquidation") is not None
                and v.get("lock_chain_verified")
                and not v["liquidation"].get(
                    "lock_unspent_evidence")),
            # Chain-funded vaults with no recorded refund: the
            # funding gate refuses to create these, so a
            # non-empty list means legacy or hand-edited state
            # whose collateral has no unilateral exit.
            "no_refund_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if not v.get("refund_evidence")
                and (v.get("lock_broadcast")
                     or v.get("lock_chain_verified"))),
            # Refund locktime already passed while the collateral
            # UTXO is still unspent in the ledger (not RELEASED /
            # REFUNDED, no seizure booked): the user can spend
            # the collateral alone, whatever the ledger says the
            # position is. LIQUIDATED and DEFAULTED count too --
            # liquidation here is accounting only and does not
            # move the UTXO, so a matured refund after liquidation
            # would return the full lock on top of the written-off
            # synthetic (double recovery). Once a seizure is
            # booked the UTXO is spent and the refund can no
            # longer settle. Needs a clock; without now_unix the
            # list is empty (unknown, not "none matured").
            "refund_matured_open_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if now_unix is not None
                and v["state"] in ("PROPOSED", "LOCKED", "MINTED",
                                   "BURNED", "LIQUIDATED",
                                   "DEFAULTED")
                and not v.get("seizure_txid")
                and isinstance(v.get("refund_evidence"), dict)
                and isinstance(
                    v["refund_evidence"].get("locktime_unix"), int)
                and not isinstance(
                    v["refund_evidence"].get("locktime_unix"), bool)
                and v["refund_evidence"]["locktime_unix"]
                <= now_unix),
            # Liquidated/defaulted vaults whose locked collateral
            # has no recorded on-chain disposition (no seizure,
            # release or refund tx booked): the debt was written
            # off in this ledger, but the sats still sit in the
            # 2-of-2 vault and the pre-signed refund will mature
            # against them. Non-empty is the normal state right
            # after a liquidation -- it stays flagged until
            # seizure-chain books the disposition; it must never
            # be read as "collateral recovered".
            "liquidation_collateral_unsettled_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if v["state"] in ("LIQUIDATED", "DEFAULTED")
                and v.get("lock_txid")
                and not v.get("seizure_txid")
                and not v.get("release_txid")
                and not v.get("refund_txid")),
            # Seizure broadcast but not yet chain-confirmed:
            # broadcast is not settlement, so these vaults also
            # stay in liquidation_collateral_unsettled_vaults
            # until seizure-chain books the same txid.
            "seizure_broadcast_unconfirmed_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if v.get("seizure_broadcast")
                and not v.get("seizure_txid")),
            # Write-ahead broadcast attempts whose POST outcome
            # is unresolved: the named tx may already have
            # moved the sats. Only re-broadcasting that same
            # tx, recording it, or chain-confirming it clears
            # the flag; a different spend refuses meanwhile.
            "broadcast_attempt_unresolved_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if v.get("broadcast_attempt")),
            "broadcast_attempt_mismatch_vaults":
                self._broadcast_attempt_mismatches(),
            # Oracle trust: the pinned key (None = never pinned),
            # vaults minted with no pin in state (library/demo
            # path, or pre-pinning state -- never WP5 evidence),
            # and vaults whose recorded mint/liquidation oracle
            # key is not the pinned one (pre-guard or hand-edited
            # state; a legacy mint with no recorded key counts,
            # its signer is unknown).
            "pinned_oracle_pubkey":
                self.state.get("pinned_oracle_pubkey"),
            # Pin-record audit (see _oracle_pin_mismatches): the
            # field is not the key the single ORACLE_PINNED log
            # entry named -- edited, deleted, duplicated or
            # malformed after pinning. Non-empty means the trust
            # root itself was tampered with; pin/mint/liquidate
            # and the sane-books gate refuse, and no mint in
            # this ledger is WP5 evidence until it is fixed
            # visibly.
            "oracle_pin_mismatches":
                self._oracle_pin_mismatches(),
            "oracle_unpinned_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if v.get("mint_attestation") is not None
                and not self.state.get("pinned_oracle_pubkey")),
            "oracle_key_mismatch_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if self.state.get("pinned_oracle_pubkey")
                and ((v.get("mint_attestation") is not None
                      and v.get("mint_oracle_pubkey")
                      != self.state["pinned_oracle_pubkey"])
                     or (v.get("liquidation")
                         and v["liquidation"].get("oracle_pubkey")
                         != self.state["pinned_oracle_pubkey"]))),
            # Dispersion trust: vaults minted or liquidated on an
            # attestation whose published dispersion was unknown
            # (0) or over the 1% cap -- pre-guard or hand-edited
            # state, since mint/liquidate now refuse both. Such a
            # transition priced supply or seized collateral on a
            # print the oracle itself flagged as untrustworthy;
            # never WP5 evidence.
            "wide_dispersion_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if any(
                    att is not None
                    and not 1 <= att.get("confidence_bps", 0)
                    <= MAX_CONFIDENCE_BPS
                    for att in (
                        v.get("mint_attestation"),
                        v.get("mint_btc_attestation"),
                        (v.get("liquidation") or {}).get(
                            "btc_attestation"),
                        (v.get("liquidation") or {}).get(
                            "asset_attestation")))),
            # Provenance trust: vaults minted or liquidated on an
            # attestation not claiming the Phase 1 two-source
            # path (kind + source slug) -- pre-guard or
            # hand-edited state, since mint/liquidate now refuse
            # both. A single-vendor print, or an equity TWAP no
            # Phase 1 feed produces, priced that transition;
            # never WP5 evidence.
            "wrong_source_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if any(
                    att is not None
                    and (att.get("kind"), att.get("source"))
                    != PHASE1_ATTESTATION_PROVENANCE.get(
                        att.get("asset"))
                    for att in (
                        v.get("mint_attestation"),
                        v.get("mint_btc_attestation"),
                        (v.get("liquidation") or {}).get(
                            "btc_attestation"),
                        (v.get("liquidation") or {}).get(
                            "asset_attestation")))),
            # Freshness trust: vaults minted or liquidated on an
            # attestation already older than its kind-aware
            # budget at the moment it was consumed -- pre-guard
            # state from when an explicit max_age_secs could
            # widen the budget (liquidate shared one budget
            # across both legs, so the equity leg's 96h could
            # freshen a days-old BTC TWAP), or hand-edited state.
            # Such a transition priced supply or seized
            # collateral on a stale print; never WP5 evidence.
            "stale_attestation_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if _stale_at_use(v.get("mint_attestation"),
                                 minted_at.get(vid))
                or _stale_at_use(v.get("mint_btc_attestation"),
                                 minted_at.get(vid))
                or _stale_at_use(
                    (v.get("liquidation") or {}).get(
                        "btc_attestation"),
                    liquidated_at.get(vid))
                or _stale_at_use(
                    (v.get("liquidation") or {}).get(
                        "asset_attestation"),
                    liquidated_at.get(vid))),
            # Replay trust: vaults minted or liquidated on a
            # print older than one an earlier transition already
            # accepted for that asset -- fresh and correctly
            # signed, but selected from the past (an official
            # close stays usable for 96h). Mint/liquidate now
            # refuse both legs, so a flagged vault is pre-guard
            # or hand-edited state; never WP5 evidence. The
            # high-water marks are exposed so the operator can
            # see which print the next transition must not
            # precede.
            "replayed_attestation_vaults":
                replayed_attestation_vaults,
            "latest_attestation_observed_at_unix":
                latest_attestation_observed_at_unix,
            # Post-quantum trust: vaults whose mint/burn was
            # authorised with no ML-DSA-65 key bound at propose
            # (library/demo path or pre-binding state -- the
            # supplied key pinned itself, never WP5 evidence),
            # and vaults whose recorded authorisation fingerprint
            # is not the bound one (pre-guard or hand-edited
            # state).
            "mldsa_unpinned_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if not v.get("mldsa_pubkey_sha256")
                and (v.get("mint_authorisation")
                     or v.get("burn_authorisation"))),
            "mldsa_key_mismatch_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if v.get("mldsa_pubkey_sha256")
                and any(
                    v.get(key)
                    and v[key].get("mldsa_pubkey_sha256")
                    != v["mldsa_pubkey_sha256"]
                    for key in ("mint_authorisation",
                                "burn_authorisation"))),
            # Integer-domain audit: accounting fields that are
            # not integers (fractional cents booked before the
            # _require_int guard, or hand-edited state). Every
            # transition now refuses to create these; a non-empty
            # list means the books themselves are corrupt and no
            # figure derived from them is WP5 evidence.
            "non_integer_accounting_fields": sorted(
                field for field in ACCOUNTING_FIELDS
                if isinstance(self.state.get(field), bool)
                or not isinstance(self.state.get(field), int)),
            # Conservation audit (see _accounting_audit): negative
            # books, and books that do not re-derive from the
            # vault records. Until 2026-12-13 a negative
            # insurance fund passed clean and liquidation booked
            # a negative draw against it; a supply figure no
            # vault backs likewise reported a 5% target against
            # itself. Non-empty on either means no figure in
            # this status is WP5 evidence.
            "negative_accounting_fields":
                negative_accounting_fields,
            "accounting_mismatch_fields":
                accounting_mismatch_fields,
            # Identity audit (see _vault_identity_mismatches):
            # records whose key/recorded id/terms do not
            # re-derive to one another -- edited terms, a
            # cloned record under a second key, or a legacy
            # record that cannot prove its identity. Booking
            # transitions refuse while any exist; a flagged
            # vault is not WP5 evidence.
            "vault_identity_mismatch_vaults":
                self._vault_identity_mismatches(),
            # State/log audit (see _state_log_mismatches):
            # records whose stored state is not where replaying
            # their transition log lands -- a LIQUIDATED vault
            # edited back to MINTED, a rewound or invented
            # history. Booking transitions refuse while any
            # exist; a flagged vault is not WP5 evidence.
            "state_log_mismatch_vaults":
                self._state_log_mismatches(),
            # Liquidation-record audit (see
            # _liquidation_record_mismatches): records whose
            # debt/collateral/CR/draw/haircut do not re-derive
            # from the recorded attestations, booked lock and
            # log-order fund balance -- a draw quietly moved
            # into the haircut restores spent coverage. Booking
            # transitions refuse while any exist.
            "liquidation_record_mismatch_vaults":
                self._liquidation_record_mismatches(),
            # Mint-record audit (see _mint_record_mismatches):
            # records whose mint attestations/collateral/CR do
            # not re-derive from the booked lock and the mint
            # log entry -- an edited mint price shrinks the
            # debt basis every later liquidation divides by.
            # Booking transitions refuse while any exist.
            "mint_record_mismatch_vaults":
                self._mint_record_mismatches(),
            # Lock-record audit (see _lock_record_mismatches):
            # records whose booked lock amount/txid/provenance
            # do not re-derive from the lock log entry and the
            # recorded evidence -- an edited locked_sats
            # inflates the collateral basis mint re-prices, a
            # flipped lock_chain_verified fabricates or hides
            # chain-checked backing.
            # Booking transitions refuse while any exist.
            "lock_record_mismatch_vaults":
                self._lock_record_mismatches(),
            # Release-record audit (see
            # _release_record_mismatches): records whose booked
            # payout/provenance do not re-derive from the
            # release log entry, booked lock and evidence -- an
            # edited released_sats or flipped verified flag
            # fabricates the round trip's closing figure.
            # Booking transitions refuse while any exist.
            "release_record_mismatch_vaults":
                self._release_record_mismatches(),
            # Authorisation-record audit (see
            # _authorisation_record_mismatches): mint/burn
            # records missing, misplaced, naming a non-owner
            # signer, flipped to unverified, or carrying a
            # different ML-DSA-65 fingerprint than the
            # propose-time pin -- the flags are the only stored
            # evidence both halves verified. Booking
            # transitions and the release paths refuse while
            # any exist.
            "authorisation_record_mismatch_vaults":
                self._authorisation_record_mismatches(),
            # Refund-record audit (see
            # _refund_record_mismatches): the pre-signed exit
            # missing against its log entry, edited (locktime,
            # destination, amounts, verified flag), duplicated
            # in the log, or no longer spending the booked
            # lock. Booking transitions and the funding,
            # refund-settlement and seizure paths refuse while
            # any exist.
            "refund_record_mismatch_vaults":
                self._refund_record_mismatches(),
            # Refund-settlement-record audit (see
            # _refund_settlement_record_mismatches): the
            # booked exit edited (refunded_sats, txid,
            # verified flag), its evidence deleted, or a
            # settlement fabricated on a vault that never
            # refunded. Booking transitions and the refund
            # paths refuse while any exist.
            "refund_settlement_record_mismatch_vaults":
                self._refund_settlement_record_mismatches(),
            # Seizure-record audit (see
            # _seizure_record_mismatches): the disposition
            # missing against its log entries, fabricated with
            # no entry or chain evidence, edited (txid,
            # outputs, amounts, verified flag), or the
            # unsettled sats zeroed with nothing booked -- the
            # record whose booking stands the unsettled and
            # matured-refund flags down. Booking transitions
            # and the seizure paths refuse while any exist.
            "seizure_record_mismatch_vaults":
                self._seizure_record_mismatches(),
            # Lock-unspent-record audit (see
            # _lock_unspent_record_mismatches): the mint/burn/
            # liquidation re-check evidence fabricated against
            # its log entry (no suffix, spent, another UTXO,
            # another block), edited, or deleted under a
            # suffixed entry. Booking transitions refuse
            # while any exist.
            "lock_unspent_record_mismatch_vaults":
                self._lock_unspent_record_mismatches(),
            # Broadcast-record audit (see
            # _broadcast_record_mismatches): lock/release/
            # refund broadcast records missing against their
            # log entries, fabricated with no entry, or edited
            # (txid, amounts, addresses, fee decomposition) --
            # the records whose presence refuses a second,
            # different spend before the POST. Booking
            # transitions and the lock, release and refund
            # paths refuse while any exist.
            "broadcast_record_mismatch_vaults":
                self._broadcast_record_mismatches(),
            # Binding-record audit (see
            # _binding_record_mismatches): propose-time HP
            # key, vault address, ML-DSA-65 pin or payout
            # addresses edited after propose (or a legacy
            # creation entry naming none of them) -- the
            # fields every later audit compares against, so
            # an edit there passed them all. Booking
            # transitions and the chain paths refuse while
            # any exist.
            "binding_record_mismatch_vaults":
                self._binding_record_mismatches(),
            # Exact-shape audit (see _unaudited_field_mismatches):
            # records carrying a field no writer writes -- the
            # re-derivation audits check only known fields, so
            # extra content was invisible until 2026-12-13.
            # Non-empty means unaudited content rides inside the
            # evidence record; booking transitions refuse.
            "unaudited_field_mismatches":
                self._unaudited_field_mismatches(),
            # Same audit for the transition log itself: indexes of
            # entries whose at_unix is not a non-negative integer
            # (a fractional mint time booked before the now_unix
            # guard covered every entry point, or hand-edited
            # state). The log is the WP5 evidence record; a float
            # stamp in it means the timeline cannot be trusted.
            "non_integer_log_timestamps": [
                index for index, entry in enumerate(
                    self.state.get("log", []))
                if not isinstance(entry, dict)
                or isinstance(entry.get("at_unix"), bool)
                or not isinstance(entry.get("at_unix"), int)
                or entry["at_unix"] < 0],
            "out_of_order_log_vaults": sorted(
                out_of_order_log_vaults),
            # Chronology audit (see
            # _log_chronology_mismatches): the union the booking
            # gate enforces -- out-of-order vaults plus any
            # entry whose stamp is not a non-negative integer.
            # Booking transitions refuse while any exist.
            "log_chronology_mismatch_vaults":
                self._log_chronology_mismatches(),
            # Dust-lock audit: vaults whose required (or booked)
            # lock is below the dust floor -- pre-guard or
            # hand-edited state, since propose and lock now
            # refuse them and the identity/lock-record audits
            # refuse to book on top of them. Such a vault's
            # funding output is non-standard to relay; it can
            # never have been funded as recorded.
            "dust_lock_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if (isinstance(v.get("required_lock_sats"), int)
                    and not isinstance(
                        v.get("required_lock_sats"), bool)
                    and v["required_lock_sats"]
                    < MIN_VAULT_LOCK_SATS)
                or (isinstance(v.get("locked_sats"), int)
                    and not isinstance(v.get("locked_sats"), bool)
                    and 0 < v["locked_sats"]
                    < MIN_VAULT_LOCK_SATS)),
            # MAX_MONEY audit, the dust audit's mirror image:
            # required/booked locks above 21M BTC are pre-guard
            # or hand-edited state; no such output can exist,
            # and the same identity/lock-record audits refuse
            # to book on top of them.
            "over_max_money_lock_vaults": sorted(
                vid for vid, v in self.state["vaults"].items()
                if any(
                    isinstance(v.get(key), int)
                    and not isinstance(v.get(key), bool)
                    and v[key] > MAX_VAULT_LOCK_SATS
                    for key in ("required_lock_sats",
                                "locked_sats"))),
            "synthetic_supply_cents": supply,
            "fees_collected_cents": self.state["fees_collected_cents"],
            "insurance_fees_cents": self.state["insurance_fees_cents"],
            "treasury_fees_cents": self.state["treasury_fees_cents"],
            "insurance_shortfall_cents": max(0, _round_half_up(
                supply * INSURANCE_TARGET_BPS, BPS_DENOM)
                - self.state["insurance_fund_cents"]),
            "insurance_fund_cents": self.state["insurance_fund_cents"],
            "insurance_target_cents": _round_half_up(
                supply * INSURANCE_TARGET_BPS, BPS_DENOM),
            "insurance_draws_cents": self.state["insurance_draws_cents"],
            "haircuts_cents": self.state["haircuts_cents"],
        }


# ------------------------------------------------------------------ CLI

# Operator-supplied CLI files are read under a hard cap, the
# same discipline the network fetches and the signing binaries'
# stdin already follow: until 2026-12-14 every hex/JSON argument
# file was buffered whole (``fh.read().strip()``), so a padded or
# wrong file was loaded entire before any length check refused
# it, and a missing or non-UTF-8 hex file escaped main() as a
# FileNotFoundError/UnicodeDecodeError traceback instead of the
# documented ``refused:`` exit. Caps are the largest legitimate
# payload each file can carry: an ML-DSA-65 pubkey/signature is
# a fixed size, the widest raw tx the Signet validators accept
# is the 100,000-byte lock, and a tx-JSON dump is the same
# payload the Signet fetch caps at 8 MiB. One trailing newline
# (what the runbook writers emit) is tolerated; whitespace
# inside the hex is not -- the file is one token.
MAX_JSON_ARG_BYTES = 8_388_608
MAX_RAW_TX_HEX_CHARS = 200_000


def _read_bounded_cli_file(path, label, max_bytes):
    # O_NONBLOCK + regular-file check, the state file's
    # discipline: a FIFO at an argument path blocked the plain
    # open() forever and a device was read as if it were the
    # operator's file (reproduced 2026-12-14). Argument files
    # are regular files the runbook writers emit; anything
    # else refuses by name instead of hanging the command
    # while it holds the ledger lock.
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError as exc:
        raise LedgerError(f"cannot read {label} {path}: {exc}")
    try:
        mode = os.fstat(fd).st_mode
    except OSError as exc:
        os.close(fd)
        raise LedgerError(f"cannot read {label} {path}: {exc}")
    if not stat.S_ISREG(mode):
        os.close(fd)
        raise LedgerError(
            f"{label} {path} is not a regular file; "
            "refusing to read an argument from it")
    try:
        with os.fdopen(fd, "rb") as fh:
            raw = fh.read(max_bytes + 1)
    except OSError as exc:
        raise LedgerError(f"cannot read {label} {path}: {exc}")
    if len(raw) > max_bytes:
        raise LedgerError(
            f"{label} {path} is over the {max_bytes}-byte cap "
            "for this argument; refusing to buffer it whole")
    return raw


def _read_hex_cli_file(path, label, max_hex_chars):
    raw = _read_bounded_cli_file(path, label, max_hex_chars + 2)
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        raise LedgerError(
            f"{label} {path} is not ASCII hex; refusing it")
    stripped = text.strip()
    if len(stripped) > max_hex_chars or \
            any(ch.isspace() for ch in stripped):
        raise LedgerError(
            f"{label} {path} is not one hex token of at most "
            f"{max_hex_chars} characters; refusing it")
    return stripped


def _load_json_arg(path):
    raw = _read_bounded_cli_file(
        path, "JSON argument", MAX_JSON_ARG_BYTES)
    return _strict_json_load(
        io.BytesIO(raw), f"JSON argument {path}")


def _cli_file_specs(args):
    """(attribute, kind, label, cap) per CLI argument file,
    in dispatch's read order."""
    cmd = getattr(args, "command", None)
    pubkey = ("mldsa_pubkey_hex_file", "hex",
              "ML-DSA pubkey hex file",
              2 * ML_DSA_65_PUBLIC_KEY_BYTES)
    signature = ("mldsa_signature_hex_file", "hex",
                 "ML-DSA signature hex file",
                 2 * ML_DSA_65_SIGNATURE_BYTES)
    raw_tx = ("raw_tx_hex_file", "hex", "raw tx hex file",
              MAX_RAW_TX_HEX_CHARS)
    specs = []
    if cmd == "propose":
        specs = [pubkey]
    elif cmd == "mint":
        specs = [("attestation_json", "json", None, None),
                 ("btc_attestation_json", "json", None, None),
                 signature, pubkey]
    elif cmd == "burn":
        specs = [signature, pubkey]
    elif cmd == "liquidate":
        specs = [("btc_attestation_json", "json", None, None),
                 ("asset_attestation_json", "json", None, None)]
    elif cmd in ("lock-broadcast", "refund-record",
                 "release-broadcast", "refund-broadcast",
                 "seizure-broadcast"):
        specs = [raw_tx]
    if getattr(args, "tx_json", None):
        specs.append(("tx_json", "json", None, None))
    return specs


def _read_one_cli_file(args, spec):
    name, kind, label, cap = spec
    path = getattr(args, name)
    if kind == "json":
        return _load_json_arg(path)
    return _read_hex_cli_file(path, label, cap)


def _read_cli_file_args(args):
    """Every CLI argument file, read before the lock.

    Until 2026-12-14 the hex/JSON files (ML-DSA
    key/signature, raw tx, attestations, --tx-json) were
    read only deep in dispatch, so a mistyped path still
    created <ledger>.lock beside books that may not exist
    and a --dry-run rehearsal against existing books left
    a lock file behind before refusing (both reproduced).
    main() therefore reads them before the lock exactly
    when a refusal would otherwise create that file from
    nothing: no books yet, or a read-only rehearsal. With
    existing books and a writing command dispatch keeps
    its pinned precedence -- books-decidable refusals (an
    unverified lock, an unpinned oracle) name themselves
    before any local typo is read -- and reads each file
    at its usual point via _cli_file_content. Same caps,
    labels and read order either way; whether the contents
    verify is re-judged where the books are known.
    """
    files = {}
    for spec in _cli_file_specs(args):
        files[spec[0]] = _read_one_cli_file(args, spec)
    args._cli_files = files
    return files


def _cli_file_content(args, name):
    """One argument file's contents: the pre-lock stash if
    main() read it, else read now at dispatch's usual
    point (existing books, writing command)."""
    files = getattr(args, "_cli_files", None)
    if files is not None and name in files:
        return files[name]
    for spec in _cli_file_specs(args):
        if spec[0] == name:
            return _read_one_cli_file(args, spec)
    raise LedgerError(f"no CLI file argument {name}")


def _require_chain_checked_lock(ledger, vault_id, action):
    """The vault + its chain-checked lock evidence, or refuse.

    Decidable from the books alone, so dispatch judges it
    before reading local input files: an unverified lock
    refuses as unverified, not as whatever local typo the
    invocation also carries.
    """
    vault = ledger._vault(vault_id)
    lock_ev = vault.get("lock_evidence")
    if not lock_ev:
        raise LedgerError(
            f"{action} needs chain-checked lock evidence "
            f"(lock-chain first); refusing to {action} "
            "against caller-supplied lock numbers")
    return vault, lock_ev


def _signet_api_base(args):
    return _signet.SIGNET_API_BASES[args.signet_api][0]


def _signet_source(args):
    return _signet.SIGNET_API_BASES[args.signet_api][1]


def _fetch_lock_unspent_or_refuse(ledger, vault_id, action,
                                  api_base=_signet.SIGNET_API_BASE):
    """Fresh lock-unspent evidence for an operator transition.

    Re-asks the chain at ``action`` time: lock-chain proved the
    UTXO at booking time, but a cooperative spend, a matured
    refund, or a reorg since then means the backing is gone.
    Fail-closed: an API failure refuses the transition, it does
    not waive the check. A lock that was never chain-checked
    refuses before any network call.
    """
    vault, lock_ev = _require_chain_checked_lock(
        ledger, vault_id, action)
    try:
        return _signet.fetch_lock_unspent_evidence(
            vault["lock_txid"], lock_ev["vout_index"],
            expected_block_hash=lock_ev.get("block_hash"),
            api_base=api_base)
    except _signet.SignetError as exc:
        raise LedgerError(str(exc))


def _cli_signet_error(exc):
    """Ledger-side twin of a SignetError, preserving its kind.

    A failed broadcast POST is not a refusal -- the tx may have
    landed -- so its unknown-outcome type must survive the
    conversion for the CLI report to key off it.
    """
    if isinstance(exc, _signet.SignetBroadcastUnknownError):
        return LedgerBroadcastUnknownError(str(exc))
    return LedgerError(str(exc))


def _canonical_int(text):
    """One canonical decimal spelling for every CLI integer.

    argparse's ``type=_canonical_int`` is Python's ``int()``, which accepts
    spellings no operator wrote on purpose: ``fund 1_000`` and
    ``fund`` with Arabic-Indic digits both booked silently
    (reproduced 2026-12-14), as do ``+500``, ``0500``, ``-0``
    and whitespace-padded values -- the amount in the command
    line, the runbook transcript and the booked detail then
    disagree in spelling, and a composed command line can
    carry a value a human reviewer reads as a different (or
    no) number. Every other CLI token already lives under a
    one-spelling rule (hex is one token of exact length, ids
    are 64 hex characters); integers now do too: ASCII digits,
    an optional leading ``-`` (the domain gates still refuse
    negatives by name), no leading zeros, at most 30 digits
    (every domain here fits u64; longer is refused at parse
    time, before any lock, key file or network call).
    """
    digits = text[1:] if text.startswith("-") else text
    if (not digits or len(digits) > 4300
            or any(c not in "0123456789" for c in digits)
            or (len(digits) > 1 and digits[0] == "0")
            or text == "-0"):
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a canonical decimal integer "
            "(ASCII digits, optional leading '-', no leading "
            "zeros, no underscores or '+' sign)")
    return int(text)


class _OnceAction(argparse.Action):
    """A value option given twice refuses; it never last-wins.

    argparse's default keeps the last occurrence silently, so
    ``--ledger intended.json --ledger typo.json fund 500``
    booked the fund into the typo books and
    ``oracle_fetch.py --pubkey-only --key intended --key typo``
    read the typo key -- the pin-bricking hazard the
    --pubkey-only gates exist to prevent, reached by repeating
    the flag instead of mistyping its value (both reproduced
    2026-12-14). The same silent override applied to --now,
    --nonce, --tx-json/--tip-height and the
    --max-onchain-fee-sats cap, where a composed command line
    could raise the fee cap the operator believed was set.
    Every spelling argparse accepts for the option (prefix
    abbreviations, ``--opt=value``) reaches this action, so
    every spelling is judged. Boolean flags stay repeatable:
    --dry-run twice means the same as once.
    """

    def __call__(self, parser, namespace, values,
                 option_string=None):
        seen = "_seen_once_" + self.dest
        if getattr(namespace, seen, False):
            parser.error(
                f"argument {option_string}: given more than "
                "once; refusing to let the last value silently "
                "override the first (drop the duplicate)")
        setattr(namespace, seen, True)
        setattr(namespace, self.dest, values)


def _build_parser():
    parser = argparse.ArgumentParser(
        description="Satoshi Mirror Phase 1 ledger (Signet prototype, "
                    "accounting only, no real value)")
    parser.add_argument(
        "--ledger", action=_OnceAction,
        default=DEFAULT_LEDGER_PATH,
        help="ledger state file (default: ledger-state.json "
             "beside ledger.py, whatever the working "
             "directory; an explicit relative path resolves "
             "against the working directory)")
    parser.add_argument("--now", action=_OnceAction, type=_canonical_int, default=None,
                        help="override current Unix time (testing)")
    parser.add_argument(
        "--signet-api", action=_OnceAction,
        choices=tuple(_signet.SIGNET_API_BASES), default="mempool",
        help="canonical Signet API channel for chain evidence and "
             "broadcasts (default mempool; blockstream is the second "
             "canonical Esplora-shaped base -- one channel per "
             "command, recorded as the evidence source)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("propose")
    p.add_argument("asset", choices=PHASE1_ASSETS)
    p.add_argument("value_cents", type=_canonical_int)
    p.add_argument("btc_price_cents", type=_canonical_int)
    p.add_argument("user_pubkey_hex",
                   help="owner's 33-byte compressed public key (hex)")
    p.add_argument("hp_pubkey_hex",
                   help="operator (HP) 33-byte compressed public key "
                        "(hex); the vault address is derived from "
                        "both keys and bound to the vault")
    p.add_argument("mldsa_pubkey_hex_file",
                   help="file holding the owner's ML-DSA-65 "
                        "verifying key (hex, mirror-mldsa pubkey); "
                        "its fingerprint is bound to the vault "
                        "and mint/burn refuse any other key")
    p.add_argument("--nonce", action=_OnceAction, default=None,
                   help="16-byte vault nonce (hex); random if omitted, "
                        "recorded on the vault either way")

    p = sub.add_parser("lock", help="UNVERIFIED offline lock "
                       "(caller-supplied numbers; operator path is "
                       "lock-chain)")
    p.add_argument("vault_id"); p.add_argument("txid")
    p.add_argument("locked_sats", type=_canonical_int)
    p.add_argument("confirmations", type=_canonical_int)
    p.add_argument("--unverified-offline", action="store_true",
                   help="acknowledge this lock is not chain-checked "
                        "and will be recorded UNVERIFIED")

    p = sub.add_parser("lock-chain")
    p.add_argument("vault_id"); p.add_argument("txid")
    p.add_argument("vault_address")
    p.add_argument("--tx-json", action=_OnceAction, default=None,
                   help="verify this saved API tx JSON instead of fetching")
    p.add_argument("--tip-height", action=_OnceAction, type=_canonical_int, default=None,
                   help="chain tip height (required with --tx-json)")

    p = sub.add_parser("lock-broadcast")
    p.add_argument("vault_id"); p.add_argument("vault_address")
    p.add_argument("raw_tx_hex_file",
                   help="file holding the signed lock (funding) tx "
                        "hex from the user's Signet wallet")
    p.add_argument("--dry-run", action="store_true",
                   help="validate the raw tx locally, send nothing, "
                        "record nothing")

    p = sub.add_parser("refund-record")
    p.description = ("validate + record the pre-signed timelocked "
                     "refund (required before lock-broadcast / "
                     "lock-chain)")
    p.add_argument("vault_id"); p.add_argument("lock_txid")
    p.add_argument("lock_vout", type=_canonical_int)
    p.add_argument("locked_sats", type=_canonical_int)
    p.add_argument("user_address")
    p.add_argument("locktime_unix", type=_canonical_int)
    p.add_argument("raw_tx_hex_file",
                   help="file holding the signed refund tx hex "
                        "(mirror-vault refund-sign)")
    p.add_argument("--max-onchain-fee-sats", action=_OnceAction, type=_canonical_int, default=1_110,
                   help="cap on the refund tx fee (default 1110 = "
                        "111 vB at the demo 10 sat/vB)")

    p = sub.add_parser("mint")
    p.add_argument("vault_id"); p.add_argument("attestation_json")
    p.add_argument("btc_attestation_json",
                   help="fresh BTCUSD TWAP attestation JSON "
                        "(oracle_fetch.py BTCUSD); the collateral "
                        "is re-priced against it before minting")
    p.add_argument("oracle_pubkey_hex")
    p.add_argument("user_pubkey_hex",
                   help="owner x-only pubkey (Schnorr half signer)")
    p.add_argument("schnorr_signature_hex",
                   help="owner Schnorr signature over mint_message "
                        "(mirror-vault mint-sign)")
    p.add_argument("mldsa_signature_hex_file")
    p.add_argument("mldsa_pubkey_hex_file",
                   help="ML-DSA-65 verifying key bound at propose (hex file)")

    p = sub.add_parser("burn")
    p.add_argument("vault_id"); p.add_argument("user_pubkey_hex")
    p.add_argument("schnorr_signature_hex")
    p.add_argument("mldsa_signature_hex_file")
    p.add_argument("mldsa_pubkey_hex_file",
                   help="ML-DSA-65 verifying key bound at propose (hex file)")

    p = sub.add_parser("release", help="UNVERIFIED offline release "
                       "(caller-supplied txid; operator path is "
                       "release-chain)")
    p.add_argument("vault_id"); p.add_argument("txid")
    p.add_argument("--unverified-offline", action="store_true",
                   help="acknowledge this release is not chain-checked "
                        "and will be recorded UNVERIFIED")

    p = sub.add_parser("release-chain")
    p.add_argument("vault_id"); p.add_argument("txid")
    p.add_argument("user_address")
    p.add_argument("--max-onchain-fee-sats", action=_OnceAction, type=_canonical_int, default=1_110,
                   help="cap on the release tx fee (default 1110 = "
                        "111 vB at the demo 10 sat/vB)")
    p.add_argument("--tx-json", action=_OnceAction, default=None,
                   help="verify this saved API tx JSON instead of fetching")
    p.add_argument("--tip-height", action=_OnceAction, type=_canonical_int, default=None,
                   help="chain tip height (required with --tx-json)")

    p = sub.add_parser("release-broadcast")
    p.add_argument("vault_id"); p.add_argument("user_address")
    p.add_argument("raw_tx_hex_file",
                   help="file holding the signed release tx hex "
                        "(from the Rust vault signer)")
    p.add_argument("--max-onchain-fee-sats", action=_OnceAction, type=_canonical_int, default=1_110,
                   help="cap on the release tx fee (default 1110 = "
                        "111 vB at the demo 10 sat/vB)")
    p.add_argument("--dry-run", action="store_true",
                   help="validate the raw tx locally, send nothing, "
                        "record nothing")

    p = sub.add_parser("refund-broadcast")
    p.description = ("broadcast the recorded pre-signed refund "
                     "after its locktime matures (pre-mint "
                     "LOCKED vaults only; --dry-run validates "
                     "and sends nothing)")
    p.add_argument("vault_id"); p.add_argument("user_address")
    p.add_argument("raw_tx_hex_file",
                   help="file holding the signed refund tx hex "
                        "(the refund-tx.hex from refund-record)")
    p.add_argument("--max-onchain-fee-sats", action=_OnceAction, type=_canonical_int, default=1_110,
                   help="cap on the refund tx fee (default 1110 = "
                        "111 vB at the demo 10 sat/vB)")
    p.add_argument("--dry-run", action="store_true",
                   help="validate the raw tx locally, send nothing, "
                        "record nothing")

    p = sub.add_parser("refund-chain")
    p.description = ("confirm the recorded refund on chain and "
                     "close a pre-mint vault as REFUNDED")
    p.add_argument("vault_id"); p.add_argument("txid")
    p.add_argument("user_address")
    p.add_argument("--max-onchain-fee-sats", action=_OnceAction, type=_canonical_int, default=1_110,
                   help="cap on the refund tx fee (default 1110 = "
                        "111 vB at the demo 10 sat/vB)")
    p.add_argument("--tx-json", action=_OnceAction, default=None,
                   help="verify this saved API tx JSON instead of fetching")
    p.add_argument("--tip-height", action=_OnceAction, type=_canonical_int, default=None,
                   help="chain tip height (required with --tx-json)")

    p = sub.add_parser("seizure-chain")
    p.description = ("confirm the seized-collateral disposition "
                     "of a LIQUIDATED/DEFAULTED vault on chain "
                     "and book where the locked sats went "
                     "(outputs recorded verbatim; destination "
                     "policy is not judged)")
    p.add_argument("vault_id"); p.add_argument("txid")
    p.add_argument("--max-onchain-fee-sats", action=_OnceAction, type=_canonical_int, default=1_110,
                   help="cap on the seizure tx fee (default 1110 = "
                        "111 vB at the demo 10 sat/vB)")
    p.add_argument("--tx-json", action=_OnceAction, default=None,
                   help="verify this saved API tx JSON instead of fetching")
    p.add_argument("--tip-height", action=_OnceAction, type=_canonical_int, default=None,
                   help="chain tip height (required with --tx-json)")

    p = sub.add_parser("seizure-broadcast")
    p.description = ("broadcast the cooperative seized-collateral "
                     "disposition of a LIQUIDATED/DEFAULTED vault "
                     "(mirror-vault seizure-sign; needs both party "
                     "keys; --dry-run validates and sends nothing; "
                     "settlement still needs seizure-chain)")
    p.add_argument("vault_id")
    p.add_argument("raw_tx_hex_file",
                   help="file holding the signed seizure tx hex")
    p.add_argument("--max-onchain-fee-sats", action=_OnceAction, type=_canonical_int, default=None,
                   help="cap on the seizure tx fee (default: "
                        "10 sat/vB x measured vsize)")
    p.add_argument("--dry-run", action="store_true",
                   help="validate the raw tx locally, send nothing, "
                        "record nothing")

    p = sub.add_parser("liquidate")
    p.add_argument("vault_id"); p.add_argument("btc_attestation_json")
    p.add_argument("asset_attestation_json")
    p.add_argument("oracle_pubkey_hex")

    p = sub.add_parser("pin-oracle")
    p.description = ("pin the one trusted oracle x-only pubkey "
                     "in ledger state (read it from the oracle "
                     "key file via oracle_fetch.py "
                     "--pubkey-only, never from an attestation "
                     "JSON)")
    p.add_argument("oracle_pubkey_hex")

    p = sub.add_parser("fund")
    p.add_argument("cents", type=_canonical_int)

    sub.add_parser("status")

    return parser


def _main(argv=None, args=None):
    if args is None:
        args = _build_parser().parse_args(argv)
    now = args.now if args.now is not None else int(time.time())
    try:
        # Judged before the books are loaded and before any
        # dispatch can fetch chain evidence: a refused clock
        # touches nothing (see MAX_NOW_UNIX). main() judges
        # even earlier, before the lock file is created.
        _require_now_unix(now)
        _require_chain_cli_args(args)
        _require_fund_cli_args(args)
        _require_positional_cli_args(args)
        _require_hex_cli_args(args)
        _require_id_cli_args(args)
        _require_acknowledgement_cli_args(args)
    except LedgerError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    ledger = Ledger.load(args.ledger)
    # A broadcast POST is the one CLI side effect a later refusal
    # cannot take back: the sats have moved even if recording the
    # broadcast (or saving the books) then fails. Until
    # 2026-12-14 that failure reported as a plain "refused: cannot
    # save ..." with no txid (reproduced: lock POST accepted,
    # save failed, nothing recorded), so an operator could sign
    # and broadcast a second, different spend believing the first
    # never left. Each broadcast branch records what landed here
    # the moment the POST returns; any later failure reports it.
    # The attempt itself is recorded before the POST: a POST that
    # fails (timeout, dropped connection, garbled echo) may still
    # have been accepted, and until 2026-12-14 that reported as
    # a plain "refused: ... outcome unknown" with no chain
    # command and no do-not-sign warning (reproduced), the same
    # double-spend invitation one step earlier.
    landed_broadcast = None
    attempted_broadcast = None

    def record_attempt_before_post(kind, txid, chain_command):
        # Write-ahead: the attempt is on disk before the POST,
        # so a timeout, a kill mid-POST or a later save failure
        # still leaves the txid in the books, pinning the vault
        # to that one transaction. If the attempt cannot be
        # saved durably, nothing is POSTed at all.
        nonlocal attempted_broadcast
        ledger.record_broadcast_attempt(
            args.vault_id, kind, txid, now)
        try:
            ledger.save(args.ledger)
        except LedgerError as exc:
            raise LedgerError(
                f"broadcast not sent: could not durably record "
                f"the {kind} attempt {txid} before the POST "
                f"({exc}); fix the state file and re-run this "
                "same command")
        attempted_broadcast = (kind, txid, chain_command)

    try:
        if args.command == "propose":
            mldsa_pubkey_hex = _cli_file_content(

                args, "mldsa_pubkey_hex_file")
            out = ledger.propose(args.asset, args.value_cents,
                                 args.btc_price_cents, now,
                                 args.user_pubkey_hex,
                                 nonce_hex=args.nonce,
                                 hp_pubkey_hex=args.hp_pubkey_hex,
                                 mldsa_pubkey_hex=mldsa_pubkey_hex)
        elif args.command == "lock":
            if not args.unverified_offline:
                raise LedgerError(
                    "plain lock books caller-supplied numbers with no "
                    "chain check; use lock-chain for a Signet lock, or "
                    "pass --unverified-offline for an offline demo "
                    "(recorded UNVERIFIED, never WP5 evidence)")
            out = ledger.lock(args.vault_id, args.txid, args.locked_sats,
                              args.confirmations, now)
        elif args.command == "lock-chain":
            vault = ledger._vault(args.vault_id)
            ledger._require_bound_vault_address(
                vault, args.vault_address, "lock")
            try:
                if args.tx_json:
                    if args.tip_height is None:
                        raise LedgerError("--tx-json needs --tip-height")
                    evidence = _signet.verify_lock_tx(
                        _cli_file_content(args, "tx_json"),
                        args.tip_height,
                        args.vault_address, vault["required_lock_sats"],
                        expected_txid=args.txid,
                        source=_signet_source(args))
                else:
                    evidence = _signet.fetch_lock_evidence(
                        args.txid, args.vault_address,
                        vault["required_lock_sats"],
                        api_base=_signet_api_base(args))
            except _signet.SignetError as exc:
                raise _cli_signet_error(exc)
            out = ledger.lock_verified(args.vault_id, evidence, now)
        elif args.command == "lock-broadcast":
            vault = ledger._vault(args.vault_id)
            ledger._require_bound_vault_address(
                vault, args.vault_address, "lock broadcast")
            raw_hex = _cli_file_content(args, "raw_tx_hex_file")
            try:
                # Validate + every ledger refusal first: a lock
                # the ledger would not book (wrong state, a
                # different lock already broadcast, a UTXO
                # another vault claims, no recorded refund
                # spending it) must never reach the POST,
                # because the POST moves the sats.
                checked = _signet.validate_raw_lock_tx(
                    raw_hex, args.vault_address,
                    vault["required_lock_sats"])
                ledger._require_lock_broadcastable(vault, checked)
                if args.dry_run:
                    out = checked
                else:
                    record_attempt_before_post(
                        "lock", checked["txid"], "lock-chain")
                    evidence = _signet.broadcast_lock_tx(
                        raw_hex, args.vault_address,
                        vault["required_lock_sats"],
                        api_base=_signet_api_base(args))
                    landed_broadcast = (
                        "lock", evidence["txid"], "lock-chain")
                    out = ledger.record_lock_broadcast(
                        args.vault_id, evidence, now)
            except _signet.SignetError as exc:
                raise _cli_signet_error(exc)
        elif args.command == "refund-record":
            vault = ledger._vault(args.vault_id)
            ledger._require_bound_vault_address(
                vault, vault.get("vault_address"), "refund")
            ledger._require_bound_payout_address(
                vault, args.user_address, "refund")
            raw_hex = _cli_file_content(args, "raw_tx_hex_file")
            try:
                evidence = _signet.validate_raw_refund_tx(
                    raw_hex, args.lock_txid, args.lock_vout,
                    vault["vault_address"], args.locked_sats,
                    args.user_address, args.locktime_unix,
                    args.max_onchain_fee_sats,
                    schnorr_verifier=bip340_verify)
            except _signet.SignetError as exc:
                raise _cli_signet_error(exc)
            out = ledger.record_refund(args.vault_id, evidence, now)
        elif args.command == "pin-oracle":
            out = ledger.pin_oracle(args.oracle_pubkey_hex, now)
        elif args.command == "mint":
            ledger._require_pinned_oracle(args.oracle_pubkey_hex,
                                          "mint", require_pin=True)
            _require_chain_checked_lock(
                ledger, args.vault_id, "mint")
            # Local inputs first, chain last: until 2026-12-14
            # the lock-unspent fetch ran before the attestation
            # JSONs and ML-DSA hex files were even read, so a
            # mistyped local path still touched the live chain
            # and the chain's answer (or its failure) masked
            # the local typo (reproduced for mint/burn/
            # liquidate). Everything decidable locally is
            # decided before the network is asked.
            signed_attestation = _cli_file_content(

                args, "attestation_json")
            signed_btc_attestation = _cli_file_content(

                args, "btc_attestation_json")
            mldsa_hex = _cli_file_content(

                args, "mldsa_signature_hex_file")
            mldsa_pubkey_hex = _cli_file_content(

                args, "mldsa_pubkey_hex_file")
            lock_unspent = _fetch_lock_unspent_or_refuse(
                ledger, args.vault_id, "mint",
                api_base=_signet_api_base(args))
            out = ledger.mint(args.vault_id,
                              signed_attestation,
                              args.oracle_pubkey_hex, now,
                              signed_btc_attestation=(
                                  signed_btc_attestation),
                              user_pubkey_hex=args.user_pubkey_hex,
                              schnorr_signature_hex=(
                                  args.schnorr_signature_hex),
                              mldsa_signature_hex=mldsa_hex,
                              mldsa_pubkey_hex=mldsa_pubkey_hex,
                              require_mldsa_pin=True,
                              lock_unspent_evidence=lock_unspent,
                              require_lock_unspent=True)
        elif args.command == "burn":
            _require_chain_checked_lock(
                ledger, args.vault_id, "burn")
            # Local inputs first (see mint): a mistyped ML-DSA
            # path refuses without touching the chain.
            mldsa_hex = _cli_file_content(

                args, "mldsa_signature_hex_file")
            mldsa_pubkey_hex = _cli_file_content(

                args, "mldsa_pubkey_hex_file")
            # Re-ask the chain before destroying supply: a lock
            # spent since mint means the release can never
            # confirm, and a clean burn would erase the claim.
            lock_unspent = _fetch_lock_unspent_or_refuse(
                ledger, args.vault_id, "burn",
                api_base=_signet_api_base(args))
            out = ledger.burn(args.vault_id, args.user_pubkey_hex,
                              args.schnorr_signature_hex, mldsa_hex, now,
                              mldsa_pubkey_hex=mldsa_pubkey_hex,
                              require_mldsa_pin=True,
                              lock_unspent_evidence=lock_unspent,
                              require_lock_unspent=True)
        elif args.command == "release":
            if not args.unverified_offline:
                raise LedgerError(
                    "plain release books a caller-supplied txid with "
                    "no chain check; use release-chain for a Signet "
                    "release, or pass --unverified-offline for an "
                    "offline demo (recorded UNVERIFIED, never WP5 "
                    "evidence)")
            out = ledger.release(args.vault_id, args.txid, now)
        elif args.command == "release-chain":
            vault = ledger._vault(args.vault_id)
            ledger._require_bound_payout_address(
                vault, args.user_address, "release")
            lock_ev = vault.get("lock_evidence")
            if not lock_ev:
                raise LedgerError(
                    "release-chain needs chain-checked lock evidence "
                    "(lock-chain first)")
            common = (vault["lock_txid"], lock_ev["vout_index"],
                      lock_ev["vault_address"], vault["locked_sats"],
                      args.user_address,
                      release_sats(vault["locked_sats"]),
                      args.max_onchain_fee_sats)
            try:
                if args.tx_json:
                    if args.tip_height is None:
                        raise LedgerError("--tx-json needs --tip-height")
                    evidence = _signet.verify_release_tx(
                        _cli_file_content(args, "tx_json"),
                        args.tip_height,
                        *common, expected_txid=args.txid,
                        source=_signet_source(args))
                else:
                    evidence = _signet.fetch_release_evidence(
                        args.txid, *common,
                        api_base=_signet_api_base(args))
            except _signet.SignetError as exc:
                raise _cli_signet_error(exc)
            out = ledger.release_verified(args.vault_id, evidence, now)
        elif args.command == "release-broadcast":
            vault = ledger._vault(args.vault_id)
            # Before any broadcast: a diverted release must be
            # refused here, not after the POST has moved the coins
            # and only the booking is refused.
            ledger._require_bound_payout_address(
                vault, args.user_address, "release broadcast")
            lock_ev = vault.get("lock_evidence")
            if not lock_ev:
                raise LedgerError(
                    "release-broadcast needs chain-checked lock "
                    "evidence (lock-chain first)")
            raw_hex = _cli_file_content(args, "raw_tx_hex_file")
            common = (vault["lock_txid"], lock_ev["vout_index"],
                      lock_ev["vault_address"], vault["locked_sats"],
                      args.user_address,
                      release_sats(vault["locked_sats"]),
                      args.max_onchain_fee_sats)
            try:
                # Validate + every ledger refusal first: a
                # release the ledger would not book (vault not
                # BURNED yet -- collateral back while supply is
                # outstanding -- a different release already
                # broadcast, a txid another vault claims) must
                # never reach the POST, because the POST moves
                # the sats.
                checked = _signet.validate_raw_release_tx(
                    raw_hex, *common,
                    schnorr_verifier=bip340_verify)
                ledger._require_release_broadcastable(vault, checked)
                if args.dry_run:
                    out = checked
                else:
                    record_attempt_before_post(
                        "release", checked["txid"], "release-chain")
                    evidence = _signet.broadcast_release_tx(
                        raw_hex, *common,
                        schnorr_verifier=bip340_verify,
                        api_base=_signet_api_base(args))
                    landed_broadcast = (
                        "release", evidence["txid"], "release-chain")
                    out = ledger.record_release_broadcast(
                        args.vault_id, evidence, now)
            except _signet.SignetError as exc:
                raise _cli_signet_error(exc)
        elif args.command == "refund-broadcast":
            vault = ledger._vault(args.vault_id)
            # Every refusal that can be decided locally happens
            # before the POST: bound payout, settleable state,
            # recorded refund, maturity, and the raw tx being
            # exactly that recorded refund.
            ledger._require_bound_payout_address(
                vault, args.user_address, "refund broadcast")
            ledger._require_refund_settleable(
                vault, "refund broadcast")
            recorded = vault.get("refund_evidence")
            lock_ev = vault.get("lock_evidence")
            if not recorded or not lock_ev:
                raise LedgerError(
                    "refund-broadcast needs a recorded refund and "
                    "chain-checked lock evidence (refund-record + "
                    "lock-chain first)")
            if now < recorded["locktime_unix"]:
                # Maturity is decidable locally, so it is decided
                # before the write-ahead attempt: until
                # 2026-12-14 the only maturity gate sat inside
                # broadcast_refund_tx, after the attempt was
                # recorded and saved, so an immature
                # refund-broadcast reported a plain "wait for
                # maturity" refusal while leaving an unresolved
                # attempt on disk (reproduced) -- pinning the
                # vault and blocking mint over a POST that
                # provably never happened.
                raise LedgerError(
                    f"refund locktime {recorded['locktime_unix']} "
                    f"has not matured at {now}; the network would "
                    "reject it as non-final -- wait for maturity")
            raw_hex = _cli_file_content(args, "raw_tx_hex_file")
            common = (vault["lock_txid"], lock_ev["vout_index"],
                      lock_ev["vault_address"], vault["locked_sats"],
                      args.user_address, recorded["locktime_unix"],
                      args.max_onchain_fee_sats)
            try:
                if args.dry_run:
                    out = _signet.validate_raw_refund_tx(
                        raw_hex, *common,
                        schnorr_verifier=bip340_verify)
                    ledger._require_recorded_refund_settlement(
                        vault, out, "refund broadcast")
                else:
                    checked = _signet.validate_raw_refund_tx(
                        raw_hex, *common,
                        schnorr_verifier=bip340_verify)
                    ledger._require_recorded_refund_settlement(
                        vault, checked, "refund broadcast")
                    record_attempt_before_post(
                        "refund", checked["txid"], "refund-chain")
                    evidence = _signet.broadcast_refund_tx(
                        raw_hex, *common, now,
                        schnorr_verifier=bip340_verify,
                        api_base=_signet_api_base(args))
                    landed_broadcast = (
                        "refund", evidence["txid"], "refund-chain")
                    out = ledger.record_refund_broadcast(
                        args.vault_id, evidence, now)
            except _signet.SignetError as exc:
                raise _cli_signet_error(exc)
        elif args.command == "refund-chain":
            vault = ledger._vault(args.vault_id)
            ledger._require_bound_payout_address(
                vault, args.user_address, "refund-chain")
            ledger._require_refund_settleable(vault, "refund-chain")
            recorded = vault.get("refund_evidence")
            lock_ev = vault.get("lock_evidence")
            if not recorded or not lock_ev:
                raise LedgerError(
                    "refund-chain needs a recorded refund and "
                    "chain-checked lock evidence (refund-record + "
                    "lock-chain first)")
            if args.txid.lower() != recorded["txid"].lower():
                raise LedgerError(
                    f"refund txid {args.txid} is not the recorded "
                    f"pre-signed refund {recorded['txid']}; "
                    "refusing to settle a different spend")
            common = (vault["lock_txid"], lock_ev["vout_index"],
                      lock_ev["vault_address"], vault["locked_sats"],
                      args.user_address, recorded["locktime_unix"],
                      args.max_onchain_fee_sats)
            try:
                if args.tx_json:
                    if args.tip_height is None:
                        raise LedgerError("--tx-json needs --tip-height")
                    evidence = _signet.verify_refund_tx(
                        _cli_file_content(args, "tx_json"),
                        args.tip_height,
                        *common, expected_txid=args.txid,
                        source=_signet_source(args))
                else:
                    evidence = _signet.fetch_refund_evidence(
                        args.txid, *common,
                        api_base=_signet_api_base(args))
            except _signet.SignetError as exc:
                raise _cli_signet_error(exc)
            out = ledger.refund_verified(args.vault_id, evidence, now)
        elif args.command == "seizure-chain":
            vault = ledger._vault(args.vault_id)
            if vault["state"] not in ("LIQUIDATED", "DEFAULTED"):
                raise LedgerError(
                    f"vault is {vault['state']}, need LIQUIDATED "
                    "or DEFAULTED to book a seized-collateral "
                    "disposition")
            lock_ev = vault.get("lock_evidence")
            if not lock_ev:
                raise LedgerError(
                    "seizure-chain needs chain-checked lock "
                    "evidence (lock-chain first)")
            recorded = vault.get("refund_evidence") or {}
            if recorded.get("txid", "").lower() == args.txid.lower():
                raise LedgerError(
                    "this txid is the recorded pre-signed refund; "
                    "it returns the full lock on top of the "
                    "written-off synthetic (double recovery) and "
                    "will not be booked as a seizure -- treat it "
                    "as an incident")
            common = (vault["lock_txid"], lock_ev["vout_index"],
                      lock_ev["vault_address"], vault["locked_sats"],
                      args.max_onchain_fee_sats)
            try:
                if args.tx_json:
                    if args.tip_height is None:
                        raise LedgerError("--tx-json needs --tip-height")
                    evidence = _signet.verify_seizure_tx(
                        _cli_file_content(args, "tx_json"),
                        args.tip_height,
                        *common, expected_txid=args.txid,
                        source=_signet_source(args))
                else:
                    evidence = _signet.fetch_seizure_evidence(
                        args.txid, *common,
                        api_base=_signet_api_base(args))
            except _signet.SignetError as exc:
                raise _cli_signet_error(exc)
            out = ledger.seizure_verified(args.vault_id, evidence, now)
        elif args.command == "seizure-broadcast":
            vault = ledger._vault(args.vault_id)
            lock_ev = vault.get("lock_evidence")
            if not lock_ev:
                raise LedgerError(
                    "seizure-broadcast needs chain-checked lock "
                    "evidence (lock-chain first)")
            raw_hex = _cli_file_content(args, "raw_tx_hex_file")
            common = (vault["lock_txid"], lock_ev["vout_index"],
                      lock_ev["vault_address"], vault["locked_sats"],
                      args.max_onchain_fee_sats)
            try:
                # Validate + every ledger refusal first: a seizure
                # the ledger would not book must never reach the
                # POST, because the POST moves the sats.
                checked = _signet.validate_raw_seizure_tx(
                    raw_hex, *common, schnorr_verifier=bip340_verify)
                ledger._require_seizure_broadcastable(vault, checked)
                if args.dry_run:
                    out = checked
                else:
                    record_attempt_before_post(
                        "seizure", checked["txid"], "seizure-chain")
                    evidence = _signet.broadcast_seizure_tx(
                        raw_hex, *common,
                        schnorr_verifier=bip340_verify,
                        api_base=_signet_api_base(args))
                    landed_broadcast = (
                        "seizure", evidence["txid"], "seizure-chain")
                    out = ledger.record_seizure_broadcast(
                        args.vault_id, evidence, now)
            except _signet.SignetError as exc:
                raise _cli_signet_error(exc)
        elif args.command == "liquidate":
            ledger._require_pinned_oracle(args.oracle_pubkey_hex,
                                          "liquidate",
                                          require_pin=True)
            _require_chain_checked_lock(
                ledger, args.vault_id, "liquidate")
            # Local inputs first (see mint): a mistyped
            # attestation path refuses without touching the
            # chain.
            signed_btc_attestation = _cli_file_content(

                args, "btc_attestation_json")
            signed_asset_attestation = _cli_file_content(

                args, "asset_attestation_json")
            # Re-ask the chain before sizing the draw/haircut:
            # a lock spent since mint is phantom collateral,
            # and liquidating against it understates the loss.
            lock_unspent = _fetch_lock_unspent_or_refuse(
                ledger, args.vault_id, "liquidate",
                api_base=_signet_api_base(args))
            out = ledger.liquidate(
                args.vault_id, signed_btc_attestation,
                signed_asset_attestation,
                args.oracle_pubkey_hex, now,
                lock_unspent_evidence=lock_unspent,
                require_lock_unspent=True)
        elif args.command == "fund":
            out = {"insurance_fund_cents":
                   ledger.fund_insurance(args.cents, now)}
        else:
            # status is a read, so a missing state file is a
            # refusal, not a fresh ledger: until 2026-12-14 a
            # mistyped --ledger path reported healthy empty
            # books and the final save then created that file,
            # so the typo looked like a real, empty ledger
            # (reproduced). Only a writing command may start
            # the books.
            if ledger._loaded_hashes.get(
                    os.path.abspath(args.ledger)) is None:
                raise LedgerError(
                    f"ledger state {args.ledger} does not exist; "
                    "status reads existing books only (check the "
                    "--ledger path -- a writing command such as "
                    "propose/fund starts a fresh ledger)")
            out = ledger.status(now_unix=now)
    except LedgerError as exc:
        if landed_broadcast is not None:
            kind, txid, chain_command = landed_broadcast
            print(f"broadcast landed: the {kind} transaction "
                  f"{txid} was POSTed and accepted, but recording "
                  f"it failed: {exc}; the sats have moved and "
                  "the attempt is recorded in this ledger -- do "
                  f"not sign or broadcast a different {kind}; book "
                  f"this txid with {chain_command} once it "
                  "confirms", file=sys.stderr)
        elif isinstance(exc, LedgerBroadcastUnknownError) \
                and attempted_broadcast is not None:
            kind, txid, chain_command = attempted_broadcast
            print(f"broadcast outcome unknown: the {kind} "
                  f"transaction {txid} may have been POSTed and "
                  f"accepted ({exc}); the attempt is recorded "
                  "in this ledger -- do not sign or broadcast a "
                  f"different {kind}; check this txid, book it "
                  f"with {chain_command} once it confirms, and "
                  "only ever re-broadcast this same transaction",
                  file=sys.stderr)
        else:
            print(f"refused: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "dry_run", False) \
            or args.command == "status":
        # A broadcast dry-run sends and records nothing (the
        # runbook's promise), so it must not run the final
        # save either: until 2026-12-14 every rehearsal
        # rewrote the state file and bumped the seq
        # generation (reproduced), mutating the WP5 evidence
        # books it was only validating against -- and a save
        # failure could turn a passed validation into a
        # refusal. status is the same shape: a pure read
        # whose final save rewrote the books and bumped seq
        # on every look (reproduced the same day). Nothing
        # in either dispatch mutates the ledger, so there is
        # nothing to persist.
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    try:
        ledger.save(args.ledger)
    except LedgerSavedDurabilityError as exc:
        # The books (broadcast record included) are on disk;
        # only rename durability is unconfirmed. The message
        # already says saved / do not re-run.
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    except LedgerError as exc:
        if landed_broadcast is not None:
            kind, txid, chain_command = landed_broadcast
            print(f"broadcast landed: the {kind} transaction "
                  f"{txid} was POSTed and accepted, but saving "
                  f"its record failed: {exc}; the sats have "
                  "moved and only the attempt is recorded -- "
                  f"do not sign or broadcast a different {kind}; "
                  f"book this txid with {chain_command} once it "
                  "confirms", file=sys.stderr)
        else:
            print(f"refused: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


@contextlib.contextmanager
def _ledger_file_lock(ledger_path, blocking=True):
    """Exclusive advisory lock for one ledger state file.

    Every CLI command is load -> dispatch -> save, and dispatch can
    sit on a network fetch for seconds. Without a lock, two
    overlapping commands each save the state they loaded: the
    second save silently erases the first command's transition
    (reproduced 2026-12-12: a stale save took a funded insurance
    balance from 500 cents back to 0; the same shape erases a
    mint, a broadcast record, or a refund booking while the sats
    have already moved). ``status``/dry-runs no longer save, but
    they still take the lock so a read never races a writer's
    load->save window. The lock is held for the
    whole command, broadcast POST included -- serialising the
    operator is the point. Advisory only: a writer that ignores
    the lock (hand-editing the JSON) is still possible, which is
    what the status() audit flags exist for.
    """
    lock_path = ledger_path + ".lock"
    # O_NOFOLLOW + regular-file check: the plain open("a+")
    # followed a pre-planted symlink, so the flock landed on
    # whatever inode the link named -- point it at the state
    # file itself and save()'s atomic replace swaps the inode
    # under the held lock, so the next command locks the new
    # inode and both run at once, re-opening the lost-update
    # race this lock exists to close (reproduced
    # 2026-12-14). The lock is a regular file beside the
    # state or it is refused by name.
    try:
        fd = os.open(lock_path,
                     os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW
                     | os.O_NONBLOCK, 0o600)
    except OSError as exc:
        raise LedgerError(
            f"cannot open ledger lock file {lock_path}: {exc}")
    try:
        mode = os.fstat(fd).st_mode
    except OSError as exc:
        os.close(fd)
        raise LedgerError(
            f"cannot open ledger lock file {lock_path}: {exc}")
    if not stat.S_ISREG(mode):
        os.close(fd)
        raise LedgerError(
            f"ledger lock file {lock_path} is not a regular "
            "file; refusing to lock through it")
    fh = os.fdopen(fd, "r+b")
    try:
        flags = fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB)
        try:
            fcntl.flock(fh, flags)
        except BlockingIOError:
            raise LedgerError(
                f"ledger {ledger_path} is locked by another "
                "command; refusing to run against stale state")
        except OSError as exc:
            raise LedgerError(
                f"cannot lock ledger lock file {lock_path}: "
                f"{exc}")
        yield
    finally:
        fh.close()  # closing releases the flock


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # Parse before taking the lock: parsing has no side
    # effects, while the lock creates ``<ledger>.lock``.
    # Until 2026-12-14 main() locked first (peeking at
    # --ledger, prefixes and all) and parsed inside, so an
    # invalid command, a bad integer and -- the case the
    # status gate promised to leave clean -- a mistyped
    # --ledger path on a read-only status/dry-run all
    # created the lock file beside books that do not exist
    # (reproduced: the typo directory held typo.json.lock).
    # argparse also owns --help and every prefix spelling
    # now, so the peek and its divergence risk are gone.
    args = _build_parser().parse_args(argv)
    if args.now is not None:
        try:
            # Judged before the lock: a refused clock creates
            # no <ledger>.lock beside books that do not exist
            # (see MAX_NOW_UNIX).
            _require_now_unix(args.now)
        except LedgerError as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return 1
    try:
        # Same gate, before the lock: a refused chain-evidence
        # argument creates no <ledger>.lock (see
        # _require_chain_cli_args). The fund amount is judged
        # here too, for the same reason.
        _require_chain_cli_args(args)
        _require_fund_cli_args(args)
        _require_positional_cli_args(args)
        _require_hex_cli_args(args)
        _require_id_cli_args(args)
        _require_acknowledgement_cli_args(args)
    except LedgerError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    read_only = args.command == "status" \
        or getattr(args, "dry_run", False)
    if read_only and not os.path.lexists(args.ledger):
        # A read/rehearsal against books that do not exist
        # refuses before the lock file is created, creating
        # nothing at all. lexists, not exists: a dangling
        # symlink or FIFO at the path is present and is
        # refused by name by the path-shape gate below. A
        # writer creating the books between this check and
        # the lock only makes the refusal spurious -- the
        # operator re-runs; no state is touched either way.
        # The in-dispatch status check stays as the guard
        # for books deleted after this point.
        print(f"refused: ledger state {args.ledger} does not "
              "exist; status and --dry-run read existing "
              "books only (check the --ledger path -- a "
              "writing command such as propose/fund starts "
              "a fresh ledger)", file=sys.stderr)
        return 1
    try:
        # Argument files before the lock, exactly when a
        # refusal would otherwise create <ledger>.lock
        # from nothing (see _read_cli_file_args): no books
        # yet, or a read-only rehearsal. After the
        # read-only check above so a status/--dry-run
        # against missing books still names the books
        # first; with existing books and a writing command
        # dispatch's books-first precedence stands.
        if read_only or not os.path.lexists(args.ledger):
            _read_cli_file_args(args)
        # The path's own shape before the lock, after the
        # argument files so a read-only rehearsal's refused
        # file keeps naming itself first (see
        # _require_ledger_path_shape).
        _require_ledger_path_shape(args.ledger)
    except LedgerError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    try:
        with _ledger_file_lock(args.ledger):
            return _main(argv, args)
    except LedgerError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
