#!/usr/bin/env python3
"""Signet lock/release verification (PHASE1_PLAN.md WP4, slices 2a/2c).

The shared Signet node cannot sync (VM egress blocks P2P port 38333),
so Phase 1 checks the lock — and now the release — through the
public mempool.space Signet API instead. This module is the
verification half of those checks: it takes the API's transaction
JSON plus the chain tip height and decides, with no trust in the
caller's numbers, whether the lock/release really happened.

What is verified, and why each check exists:

- The transaction id matches the one the caller asked about (a
  response for a different tx proves nothing about this vault).
- The transaction is confirmed, and the confirmation count is
  derived here as ``tip_height - block_height + 1`` — never taken
  from the caller, who could overstate it. A block height above the
  tip is refused: the two answers came from inconsistent views of
  the chain (or a reorg is in flight), so neither is trusted.
- Exactly one output pays the vault address. Two outputs to the same
  address are refused, not summed: the release spend in
  ``vault/src/release.rs`` is a 1-input transaction over a single
  vault UTXO, so a lock split across two UTXOs would strand the
  second one outside the release path. One vault, one UTXO.
- That output's value is at least the required lock, and its script
  type is one of the two vault shapes (``v1_p2tr`` Taproot, or
  ``v0_p2wsh`` for the WP2b variant). An output to the right address
  string with the wrong script type cannot be the vault.
- The vault address is a Signet/testnet ``tb1...`` address. A
  mainnet ``bc1...`` address here means someone is pointing the
  prototype at real money; refuse loudly. Signet only, no real
  value — that is a hard limit of the whole prototype.

The release check (``verify_release_tx``) mirrors it, because until
now the ledger recorded any 64-hex release txid on trust — a
fabricated or unrelated txid closed the vault exactly like a real
release. It requires the exact 1-in/1-out shape ``release.rs``
builds: the single input spends this vault's lock UTXO (txid, vout
index, prevout value and vault address all match the lock
evidence), the single output pays the user's Signet address, and
the amount decomposes exactly — paid + on-chain fee = the nominal
release after the redeem fee, with the on-chain fee capped by the
caller. A change output, a second input, an overpayment (which
would hand the redeem fee back), or a fee above the cap (which
would quietly short-change the user) are all refused. The evidence
records the fee decomposition (redeem fee vs miner fee), so the
ledger books what the user actually received, not the nominal
release.

Merkle proof-of-lock (WP4 slice 2f) narrows that trust: the
fetched lock/release evidence must carry an Electrum-format
inclusion proof that this module folds locally to the Merkle root
of the 80-byte block header, with the header hash pinned to the
hash the tx status reported and cross-checked against the
height lookup — so the API cannot invent a confirmed transaction
for a block it did not also fabricate a header for. Honest limit
that remains: a public API is still trusted for which header is
in the best chain (no header-chain validation, and Signet headers
carry no meaningful proof-of-work to check). That is acceptable
for Phase 1 (no real value, node unsynced) and unacceptable
beyond it: the Phase 2 check must run against a self-hosted node
or validate the header chain. The evidence record says
``source: mempool.space-signet`` so nobody mistakes this for a
trustless proof later.

Raw-content binding (2026-12-13) closes the hole the Merkle proof
left: the proof binds the txid, but every field the verifiers
actually consume — input identity, output values, scripts,
addresses, locktime, sequence — came from the API's JSON, so a
lying API could take any confirmed txid, fabricate JSON saying
it pays the vault the required lock, attach the genuine Merkle
proof for that txid, and mint against backing that never
existed (reproduced). The fetchers now also fetch the raw
transaction (``/tx/:txid/hex``), parse it locally
(``parse_raw_tx``), recompute its txid from the stripped
serialization, and require every consumed JSON field to match
the raw bytes (``verify_raw_tx_matches``) before any evidence is
recorded; the evidence carries the raw sha256/size as
``raw_tx``. What the raw spend still cannot prove is the
prevout's value/address (not in the spending transaction) —
those are compared against the lock evidence, which is itself
raw-bound, and the input identity that spends that UTXO is in
the raw bytes. Confirmation status, block height/hash and tip
remain API assertions, narrowed by the Merkle proof as above.

The network fetch is a thin stdlib-urllib wrapper with an injectable
opener, so every verification rule above is tested offline against
fixture JSON in the API's exact shape.

Broadcast (WP4 slice 2d) is the mirror image: before anything is
sent, the raw signed release transaction is parsed and checked
locally — exact ``release.rs`` shape (version 2, locktime 0,
sequence MAX, 1-in/1-out, empty scriptSig, one 64-byte witness
item), input is this vault's lock UTXO, output script is exactly
the user's Signet address (bech32/bech32m decoded and checksum-
verified here, BIP 173/350), amount decomposes exactly under the
fee cap, and the witness signature verifies against the vault's
Taproot output key over the BIP 341 key-path sighash computed
here. Only then is the hex POSTed, and only to a Signet API base —
a mainnet base is refused before any network call. Broadcast does
not close the vault: the ledger records it while staying BURNED,
and ``release-chain`` still has to confirm it on chain. The WP2b
P2WSH variant's 2-of-2 ECDSA witness is the sibling shape:
``validate_raw_p2wsh_release_tx`` / ``broadcast_p2wsh_release_tx``
judge it the same way (exact shape, script hashes to the vault
address, both signatures ECDSA-verified here over BIP 143)
before the same checked POST.

Lock broadcast (WP4 slice 2e) is the funding-side mirror. Until
now the operator broadcast the lock transaction from their wallet
unchecked, and a wrong amount, a split lock, or a payment to the
wrong address was only discovered by ``lock-chain`` after the
coins were already sitting in a 2-of-2 vault UTXO the 1-input
release cannot spend whole. ``validate_raw_lock_tx`` parses the
signed funding transaction locally first: exactly one output pays
the vault script (Taproot P2TR or the WP2b P2WSH shape — a
P2WPKH-shaped "vault" address is refused), that output holds at
least the required lock, every output is positive, no input is
duplicated or coinbase-shaped, and every input carries a
signature-shaped scriptSig or witness (an unsigned transaction is
refused here, not by the network). Honest limit: the funding
signatures themselves are NOT verified — the prevouts belong to
the user's wallet and are unknown to this code, so the evidence
records ``signatures_verified: False`` and the Signet node/API
remains the validity check. The BIP 125 replace-by-fee signal is
recorded (``rbf_signaling``) but not treated as protection:
Bitcoin Core relays full-RBF replacements regardless of the
signal since v28, so an unconfirmed lock is replaceable either
way and the ledger only transitions on the confirmed txid that
matches the recorded broadcast.

Refund settlement (research/sota-dlc.md R3, third slice) closes
the loop the recording gate opened: until now the pre-signed
refund could be recorded and required before funding, but nothing
could broadcast it at maturity or book its confirmation, so a
vault whose operator stalled before mint stayed LOCKED in the
ledger forever even after the user recovered the collateral on
chain. ``broadcast_refund_tx`` refuses an immature locktime
before any network call; ``verify_refund_tx`` /
``fetch_refund_evidence`` require the exact recorded locktime
and refund sequence on chain, so a cooperative release cannot
be booked as a refund (or vice versa). The ledger settles only
a pre-mint vault this way (LOCKED -> REFUNDED); a refund
confirming against a minted position is an incident, not a
clean close, and is refused there.

Lock-unspent recheck at mint (``verify_lock_unspent`` /
``fetch_lock_unspent_evidence``): ``lock-chain`` proves the lock
UTXO existed when it was booked, not when supply is issued.
Between booking and mint the UTXO can be spent cooperatively,
refunded at maturity, or erased by a reorg, and minting against
the stale booking would issue unbacked supply the ledger cannot
detect. The mint path therefore re-fetches the output's spend
status and the lock tx's confirmation status and refuses --
fail-closed, including on API failure -- unless the UTXO is
still there, still unspent, and still in the pinned block.

API-base exactness (2026-12-13): the base check used to accept any
string ending in ``/signet/api``, so
``https://mempool.space/api?next=/signet/api`` and
``https://mempool.space/api#/signet/api`` passed while the request
path was the mainnet ``/api`` (the suffix sat in the query/fragment),
``http://`` downgraded the evidence channel to a MITM, userinfo
(``https://mempool.space@attacker.example/signet/api``) and even
``file:///signet/api`` passed, and every answer was still recorded
as ``source: mempool.space-signet`` (all reproduced). The base must
now be a canonical HTTPS base (one trailing slash allowed) and
nothing else; the default opener
also refuses redirects, and a response whose final URL is not the
requested Signet URL is refused, so a redirect cannot move a fetch
or broadcast to mainnet, plain HTTP, or another host either.
"""

import hashlib
import json
import time
import urllib.error
import urllib.request

SIGNET_API_BASE = "https://mempool.space/signet/api"
# Two canonical Esplora-shaped Signet APIs (2026-12-14): mempool.space
# was unreachable from the operator machine on WP5 acceptance night
# (repeated 45-60s timeouts) while blockstream.info answered the same
# endpoints (/tx, /tx/:txid/merkle-proof, /tx/:txid/outspend/:vout,
# /block-height, /block/:hash/header, POST /tx) in the same shape.
# One endpoint is a single point of failure for evidence and
# broadcast; the operator picks the channel explicitly
# (ledger.py --signet-api), every fetch/broadcast in one command uses
# that one base (never mixed), and the evidence ``source`` names the
# channel that actually answered. No other base is accepted: the
# exactness gate above is unchanged, it now has two canonical values.
SIGNET_API_BASES = {
    "mempool": (SIGNET_API_BASE, "mempool.space-signet"),
    "blockstream": ("https://blockstream.info/signet/api",
                    "blockstream.info-signet"),
}
SIGNET_API_SOURCES = tuple(src for _base, src in SIGNET_API_BASES.values())
# Response-size / total-time bounds for API reads. Evidence
# answers are small (tip height, outspend, Merkle proof, header)
# except a transaction JSON / raw hex, whose size follows the
# funding wallet's input count; 8 MiB covers any standard-size
# transaction with wide headroom. Without a cap, a compromised
# or broken API could stream unbounded bytes into memory before
# any evidence gate runs, and the per-recv socket timeout alone
# lets a slow drip hold a mint/burn/liquidate recheck open
# indefinitely. The broadcast echo is one 64-hex txid, so its
# cap is far tighter. Same gate as oracle_fetch.py.
MAX_API_RESPONSE_BYTES = 8_388_608
MAX_BROADCAST_ECHO_BYTES = 4_096
FETCH_TIMEOUT_SECS = 20
FETCH_DEADLINE_SECS = 40
VAULT_SCRIPT_TYPES = ("v1_p2tr", "v0_p2wsh")
#: Smallest locktime read as a Unix timestamp (BIP 65), mirrored
#: from release.rs MIN_TIMESTAMP_LOCKTIME.
MIN_TIMESTAMP_LOCKTIME = 500_000_000
#: Refund input sequence: locktime enabled, no RBF signal.
REFUND_SEQUENCE = 0xFFFFFFFE
#: Dust floor for any vault output this module validates before
#: broadcast, sats: the P2TR/P2WSH dust limit, mirroring
#: ledger.MIN_VAULT_LOCK_SATS / release.rs. Until 2026-12-13 only
#: seizure outputs were held to it: a 38-sat lock (a 1-cent mint)
#: and a release/refund paying a few sats after fees validated
#: cleanly here and would only fail as non-standard at relay.
#: Pre-broadcast only -- a dust output that somehow confirmed is
#: still booked by the chain verifiers, which record what the
#: chain did rather than what relay policy allows.
MIN_VAULT_OUTPUT_SATS = 330
#: Highest chain height evidence may claim. At the 10-minute
#: target spacing 10,000,000 blocks is roughly the year 2200 --
#: generous headroom, while still refusing the absurd: until
#: 2026-12-14 ``_confirmed`` had no ceiling, so a caller-supplied
#: ``--tip-height 1000000000000000000`` (the offline --tx-json
#: path) derived ~10^18 confirmations and booked them verbatim
#: into the WP5 evidence (reproduced). A compromised API
#: reporting such a tip is refused the same way.
MAX_TIP_HEIGHT = 10_000_000
#: Highest on-chain fee cap a caller may name: all the sats
#: there will ever be. A cap above that caps nothing; it is a
#: typo (extra zeros) that silently disarms the fee gate.
MAX_FEE_CAP_SATS = 21_000_000 * 100_000_000
#: Highest output index a raw transaction can name (u32). The
#: JSON spend verifiers and the lock-unspent recheck took any
#: non-negative int, so evidence could name lock UTXO
#: ``txid:10**30`` -- an outpoint no raw spend can ever spend
#: (reproduced 2026-12-15).
MAX_VOUT_INDEX = 0xFFFFFFFF


class SignetError(Exception):
    """Any refused lock verification. Nothing is recorded."""


class SignetBroadcastUnknownError(SignetError):
    """A broadcast POST failed; the tx may still have landed.

    Distinct from every other SignetError because it is not a
    refusal: acceptance can precede the failure (a timeout, a
    dropped connection, a garbled or oversized echo, an error
    answer from a proxy after the node accepted), so the sats
    may already have moved. Callers key the do-not-sign-a-
    different-spend report off this type, never off the message
    text; ``txid`` is the locally computed txid to check.
    """

    def __init__(self, message, txid):
        super().__init__(message)
        self.txid = txid


def _strict_json_loads(raw, label):
    """Parse an API payload the way evidence must be read.

    Python's default parser keeps the last of duplicate keys, so
    an outspend answer ``{"spent": true, "spent": false}`` read
    as an unspent lock and a status ``{"confirmed": false,
    "confirmed": true, ...}`` as confirmed -- minting against a
    spent or reorg-erased lock on one endpoint's ambiguous bytes
    (reproduced 2026-12-13; a first-wins or duplicate-rejecting
    reader sees the opposite record). The non-JSON constants
    ``NaN``/``Infinity`` likewise parse into floats no strict
    reader accepts. Every JSON answer this module fetches (tx,
    Merkle proof, outspend, status) therefore parses strictly:
    duplicate keys at any depth and non-JSON constants refuse.
    """
    def no_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise SignetError(
                    f"{label}: duplicate JSON key {key!r}; refusing "
                    "to guess which value the endpoint means")
            obj[key] = value
        return obj

    def no_constants(name):
        raise SignetError(
            f"{label}: {name} is not JSON; refusing a value no "
            "strict JSON reader can read back")

    try:
        return json.loads(raw, object_pairs_hook=no_duplicates,
                          parse_constant=no_constants)
    except SignetError:
        raise
    except RecursionError:
        # A body inside the size cap can still nest ~4M deep; the
        # C scanner recurses and RecursionError escaped as a
        # traceback on the mint/burn/liquidate recheck instead of
        # a fail-closed refusal (reproduced 14 Dec 2026).
        raise SignetError(
            f"{label} nests too deeply to be API evidence; "
            "refusing it")
    except (ValueError, UnicodeDecodeError) as exc:
        raise SignetError(f"{label} is not valid JSON: {exc}")


def _is_txid(value):
    return (isinstance(value, str) and len(value) == 64
            and all(c in "0123456789abcdef" for c in value.lower()))


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _require_api_source(source):
    """Evidence source must name a canonical Signet API channel."""
    if source not in SIGNET_API_SOURCES:
        raise SignetError(
            f"evidence source {source!r} is not a canonical Signet "
            f"API channel {SIGNET_API_SOURCES}; refusing to record "
            "evidence under a channel that did not answer")
    return source


def _require_fee_cap(max_onchain_fee_sats, allow_none=False):
    """The caller's on-chain fee cap, judged before any fetch.

    Until 2026-12-14 the fetch_* paths fetched live chain
    evidence first and only the verify_* step judged the cap,
    so a negative (or typo-huge) cap still touched the network
    before refusing; the CLI judged it later still, after the
    ledger lock. Every path now judges it first, with a
    ceiling: a cap above MAX_FEE_CAP_SATS caps nothing.
    """
    if max_onchain_fee_sats is None and allow_none:
        return None
    if not _is_int(max_onchain_fee_sats) \
            or max_onchain_fee_sats < 0:
        raise SignetError("max on-chain fee must not be negative")
    if max_onchain_fee_sats > MAX_FEE_CAP_SATS:
        raise SignetError(
            f"max on-chain fee {max_onchain_fee_sats} sats exceeds "
            f"{MAX_FEE_CAP_SATS} (all the sats there will ever "
            "be); a cap that large caps nothing -- check for "
            "extra zeros")
    return max_onchain_fee_sats


def _require_expected_txid(txid, expected_txid):
    """The caller's expected txid, judged before it is compared.

    A non-string expected txid crashed the comparison with
    AttributeError instead of refusing (reproduced 2026-12-15);
    a malformed expectation is a caller bug, not evidence.
    """
    if expected_txid is None:
        return
    if not _is_txid(expected_txid):
        raise SignetError("expected txid must be 64 hex characters")
    if txid.lower() != expected_txid.lower():
        raise SignetError(
            f"API returned tx {txid}, not the requested {expected_txid}")


def _require_lock_reference(lock_txid, lock_vout_index, locked_sats):
    """The lock UTXO a spend claims, judged in raw-tx terms.

    Until 2026-12-15 the spend verifiers (JSON release/refund/
    seizure and the raw validators) bounded none of these
    the way the lock verifier and the raw parser do: a locked amount above MAX_MONEY and an
    output index past u32 both verified cleanly from a saved
    payload (reproduced), booking evidence for a UTXO that
    cannot exist.
    """
    if not _is_txid(lock_txid):
        raise SignetError("lock txid must be 64 hex characters")
    if not _is_int(lock_vout_index) \
            or not 0 <= lock_vout_index <= MAX_VOUT_INDEX:
        raise SignetError(
            "lock vout index must be an int in "
            f"0..{MAX_VOUT_INDEX} (the u32 a raw spend names)")
    if not _is_int(locked_sats) or locked_sats <= 0:
        raise SignetError("locked amount must be positive")
    if locked_sats > MAX_MONEY_SATS:
        raise SignetError(
            f"locked amount {locked_sats} sats is above Bitcoin's "
            f"MAX_MONEY ({MAX_MONEY_SATS} sats, 21M BTC); no such "
            "lock UTXO exists to spend")


def _script_type_for(version, program):
    if version == 0 and len(program) == 20:
        return "v0_p2wpkh"
    if version == 0 and len(program) == 32:
        return "v0_p2wsh"
    if version == 1 and len(program) == 32:
        return "v1_p2tr"
    return None


def _require_signet_address(address, label, vault=False):
    """A checksum-valid Signet address of a shape this prototype pays.

    Until 2026-12-15 the JSON verify_* paths judged addresses by
    the ``tb1`` prefix alone: a checksum-invalid vault address, a
    P2WPKH single-signature address claiming ``v1_p2tr``, and a
    seizure output to ``tb1garbage!!!`` all verified cleanly from
    a saved payload (reproduced) -- evidence naming a destination
    no raw transaction can pay, or a vault that is not the 2-of-2
    shape. The raw validators always decoded the address; the
    JSON leg now does too. Vault addresses must be the two vault
    shapes; payout/seizure addresses the P2WPKH/P2WSH/P2TR shapes
    ``address_for_script`` can name.
    """
    try:
        version, program = decode_signet_address(address)
    except SignetError as exc:
        raise SignetError(
            f"{label} address {address!r} is not a valid Signet "
            f"tb1 address ({exc}); this prototype never touches "
            "mainnet") from exc
    script_type = _script_type_for(version, program)
    if script_type is None or (vault and
                               script_type not in VAULT_SCRIPT_TYPES):
        raise SignetError(
            f"{label} address {address!r} is witness v{version} "
            f"with a {len(program)}-byte program, not a "
            + ("vault shape (v1_p2tr or v0_p2wsh); a "
               "single-signature output is not this vault's lock"
               if vault else
               "P2WPKH/P2WSH/P2TR shape this prototype pays"))
    return script_type


def _require_payout_address(address, label, source_address,
                            source_label):
    """A payout shape this prototype pays, and not the source.

    The raw validators decoded the payee without judging its
    shape, so until 2026-12-18 a signed release paying 36,747
    sats to a witness-v16 2-byte program (and a staging
    clawback likewise) validated cleanly -- an anyone-can-spend
    future-witness output the JSON chain verifiers refuse to
    book, so the sats could leave and never settle (reproduced).
    A payee equal to the vault/staging source also passed every
    release/refund leg, stranding the payout back in the 2-of-2
    the seizure leg already refuses to pay. Both legs now judge
    the payee the same way.
    """
    script_type = _require_signet_address(address, label)
    if address == source_address:
        raise SignetError(
            f"{label} address is the {source_label} address "
            "itself; the sats would still sit there, so that "
            "is not a payout")
    return script_type


def _require_output_script(vout, address, label):
    """Payload script fields, when present, must name ``address``.

    Esplora sends ``scriptpubkey`` and ``scriptpubkey_type``
    beside the address; the JSON verifiers read neither, so a
    saved payload could pair the vault address string with an
    OP_RETURN scriptpubkey and book it as the lock (reproduced
    2026-12-15). Saved fixtures may omit the fields; present
    fields must agree with the address they sit beside.
    """
    expected_type = _require_signet_address(address, label)
    script_type = vout.get("scriptpubkey_type")
    if script_type is not None and script_type != expected_type:
        raise SignetError(
            f"{label} script type {script_type!r} does not match "
            f"address {address} ({expected_type})")
    script = vout.get("scriptpubkey")
    if script is not None and script != \
            script_pubkey_for_address(address).hex():
        raise SignetError(
            f"{label} scriptpubkey {script!r} is not the script "
            f"for address {address}")


def _legacy_signet_address_type(address):
    """p2pkh/p2sh for a checksum-valid Signet base58 address."""
    alphabet = ("123456789ABCDEFGHJKLMNPQRSTUVWXYZ"
                "abcdefghijkmnopqrstuvwxyz")
    if not isinstance(address, str) or not address:
        return None
    # Length judged before the alphabet scan and the
    # big-integer fold below, which
    # is quadratic in the address length (each step multiplies
    # the whole accumulated integer): a 180,000-character
    # address field inside the 8 MiB API/tx-JSON cap took
    # 59.5 s to refuse (measured 2026-12-18, loaded VM;
    # 20k/60k/180k = 1.0/6.2/59.5 s). Nothing valid is lost:
    # a checked address is 25 bytes, each leading "1" is one
    # zero byte, and 36 non-leading base58 digits already
    # exceed 58**35 > 256**25, so both bounds only refuse
    # spellings the 25-byte check below refused anyway.
    leading = len(address) - len(address.lstrip("1"))
    if leading > 25 or len(address) - leading > 35:
        return None
    if any(c not in alphabet for c in address):
        return None
    number = 0
    for char in address:
        number = number * 58 + alphabet.index(char)
    body = number.to_bytes((number.bit_length() + 7) // 8, "big") \
        if number else b""
    checked = b"\x00" * (len(address) - len(address.lstrip("1"))) + body
    if len(checked) != 25:
        return None
    payload, checksum = checked[:21], checked[21:]
    if hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4] \
            != checksum:
        return None
    return {0x6F: "p2pkh", 0xC4: "p2sh"}.get(payload[0])


def _require_payload_output_fields(vout, label):
    """Address/script/type claims on one JSON output must agree.

    The vault output was judged this way, but a lock's change
    output and every input ``prevout`` were not: until
    2026-12-15 a change output labelled with a mainnet address,
    or carrying an OP_RETURN script beside a P2WPKH address and
    a ``v1_p2tr`` type, verified cleanly (all reproduced) -- a
    payload describing no single Signet transaction. Present
    fields must now agree with each other; a legacy Signet
    change address stays legal (the funding wallet's shape is
    its own choice), and absent fields stay absent (saved
    fixtures), exactly as in ``verify_raw_tx_matches``.
    """
    address = vout.get("scriptpubkey_address")
    script_hex = vout.get("scriptpubkey")
    script_type = vout.get("scriptpubkey_type")
    if script_type is not None and not isinstance(script_type, str):
        raise SignetError(
            f"{label} script type is {script_type!r}, not a string")
    if script_hex is not None:
        if not isinstance(script_hex, str) or not script_hex or \
                len(script_hex) % 2 or any(
                    c not in "0123456789abcdefABCDEF"
                    for c in script_hex):
            raise SignetError(
                f"{label} scriptpubkey is {script_hex!r}, "
                "not nonempty hex")
        derived_type, derived_address = _script_type_and_address(
            bytes.fromhex(script_hex))
        if script_type is not None and (
                (derived_type is not None
                 and script_type != derived_type)
                or (derived_type is None
                    and script_type != "unknown")):
            raise SignetError(
                f"{label} script type {script_type!r} does not "
                f"match its scriptpubkey ({derived_type or 'unknown'})")
        if address is not None and address != derived_address:
            raise SignetError(
                f"{label} address {address!r} does not match "
                f"its scriptpubkey ("
                f"{derived_address or 'no derivable address'})")
        return
    if address is None:
        return
    if isinstance(address, str) and address.startswith("tb1"):
        version, program = decode_signet_address(address)
        derived_type = _script_type_for(version, program)
        if script_type is not None and derived_type is not None \
                and script_type != derived_type:
            raise SignetError(
                f"{label} script type {script_type!r} does not "
                f"match address {address} ({derived_type})")
        return
    legacy_type = _legacy_signet_address_type(address)
    if legacy_type is None:
        raise SignetError(
            f"{label} address {address!r} is not a valid Signet "
            "address; this prototype never touches mainnet")
    if script_type is not None and script_type != legacy_type:
        raise SignetError(
            f"{label} script type {script_type!r} does not "
            f"match address {address} ({legacy_type})")


def _require_spend_vin(vin, label, lock_txid, lock_vout_index,
                       vault_address, locked_sats):
    """The single vault-spend input, judged in raw-tx types.

    JSON equality is not type equality: ``vout: true`` matched
    lock index 1 and a float/bool prevout value matched the lock
    (reproduced 2026-12-15), so a saved payload could spell the
    outpoint and amount in types no raw transaction carries.
    ``is_coinbase`` must be the boolean false Esplora sends (or
    absent on a saved fixture); a falsy ``0``/``""`` is not it.
    """
    if vin.get("is_coinbase") is True:
        raise SignetError(
            f"{label} input is a coinbase, not the vault UTXO")
    if vin.get("is_coinbase") is not False \
            and vin.get("is_coinbase") is not None:
        raise SignetError(
            f"{label} input is_coinbase is "
            f"{vin.get('is_coinbase')!r}, not a boolean")
    if not _is_txid(vin.get("txid")) or \
            vin["txid"].lower() != lock_txid.lower() or \
            not _is_int(vin.get("vout")) or \
            vin["vout"] != lock_vout_index:
        raise SignetError(
            f"{label} spends {vin.get('txid')!r}:{vin.get('vout')!r}, "
            f"not this vault's lock UTXO "
            f"{lock_txid}:{lock_vout_index}")
    prevout = vin.get("prevout")
    if not isinstance(prevout, dict):
        raise SignetError(f"{label} prevout is not an object")
    if prevout.get("scriptpubkey_address") != vault_address:
        raise SignetError(
            f"{label} prevout does not pay the vault address "
            f"{vault_address}")
    if not _is_int(prevout.get("value")) or \
            prevout["value"] != locked_sats:
        raise SignetError(
            f"{label} prevout holds {prevout.get('value')!r} sats, "
            f"not the locked {locked_sats} sats")
    _require_output_script(prevout, vault_address,
                           f"{label} prevout")


def _require_tx_header(tx, label):
    """Tx-level JSON fields, when present, in raw-tx domains.

    Esplora sends version/locktime/fee/size/weight beside the
    vin/vout the verify_* functions judge; none of them was
    read, so a saved ``--tx-json`` payload with ``version:
    "two"``, ``locktime: -5``, ``fee: -999``, ``size: 0`` and
    ``weight: 10**12`` verified cleanly as a lock (reproduced
    2026-12-15) -- evidence for a transaction no raw bytes can
    spell. Saved fixtures may omit the fields; present fields
    must sit in the domains the raw validators enforce
    (version 1-3 as in ``validate_raw_lock_tx``, locktime a
    u32, fee within MAX_MONEY, and size <= weight <= 4*size,
    the BIP 141 weight identity). The fee's exact value is
    judged by ``_require_tx_fee`` where it is derivable.
    """
    version = tx.get("version")
    if version is not None and (
            not _is_int(version) or version not in (1, 2, 3)):
        raise SignetError(
            f"{label} version is {version!r}, expected 1-3")
    locktime = tx.get("locktime")
    if locktime is not None and (
            not _is_int(locktime)
            or not 0 <= locktime <= 0xFFFFFFFF):
        raise SignetError(
            f"{label} locktime is {locktime!r}, not a u32")
    fee = tx.get("fee")
    if fee is not None and (
            not _is_int(fee) or not 0 <= fee <= MAX_MONEY_SATS):
        raise SignetError(
            f"{label} fee is {fee!r} sats, outside "
            f"0..{MAX_MONEY_SATS}")
    size = tx.get("size")
    if size is not None and (not _is_int(size) or size < 1):
        raise SignetError(f"{label} size is {size!r} bytes")
    weight = tx.get("weight")
    if weight is not None and (not _is_int(weight) or weight < 1):
        raise SignetError(f"{label} weight is {weight!r}")
    if size is not None and weight is not None and \
            not size <= weight <= 4 * size:
        raise SignetError(
            f"{label} weight {weight} cannot belong to a "
            f"{size}-byte tx (BIP 141: size <= weight <= "
            "4*size); the payload does not describe one "
            "transaction")


def _require_tx_fee(tx, label, miner_fee_sats):
    """A present ``fee`` must equal the fee the amounts imply.

    The spend verifiers derive the miner fee from lock minus
    paid and cap it, but never compared it with the payload's
    own ``fee`` field: a saved payload could claim ``fee: 0``
    beside amounts burning the whole cap to miners and book
    cleanly (reproduced 2026-12-15). The lock verifier derives
    it from prevouts minus outputs the same way. Two spellings
    of one number must agree, or the payload is not one
    transaction.
    """
    fee = tx.get("fee")
    if fee is not None and fee != miner_fee_sats:
        raise SignetError(
            f"{label} fee field claims {fee} sats, but its "
            f"input and output amounts leave {miner_fee_sats} "
            "sats to miners; refusing a payload that does "
            "not agree with itself")


def _confirmed(tx, tip_height, min_confirmations, label):
    """(block_height, confirmations, block_hash), or raise.

    The block hash is judged here, with the height, because it
    is the pin every later check holds the chain to: the
    Merkle proof binds to it on the fetched path, and the
    mint/burn/liquidation lock-unspent recheck must find the
    lock in that same block. Until 2026-12-15 the verify_*
    functions copied ``status.block_hash`` into the evidence
    unjudged, so a saved ``--tx-json`` payload (or any direct
    caller) with the hash missing or malformed booked cleanly
    -- and a missing pin silently disabled the recheck's
    same-block comparison downstream, where ``if pinned_block``
    skipped it (both reproduced). A confirmed tx names its
    block or it is not evidence. ``min_confirmations`` is
    judged as an int for the same reason: a float or bool
    threshold is a caller bug, not a policy.
    """
    txid = tx.get("txid")
    if not _is_txid(txid):
        raise SignetError("transaction payload has no valid txid")
    if not _is_int(min_confirmations) or min_confirmations < 1:
        raise SignetError("min_confirmations must be at least 1")
    status = tx.get("status")
    if not isinstance(status, dict) \
            or status.get("confirmed") is not True:
        # Exactly the boolean, as verify_lock_unspent already
        # required: ``confirmed: "false"`` and ``confirmed: 1``
        # are truthy and booked as confirmed until 2026-12-15
        # (reproduced) -- a saved payload spelling the one field
        # settlement rests on in a type Esplora never sends.
        raise SignetError(f"{label} tx {txid} is not confirmed yet")
    block_height = status.get("block_height")
    if not _is_int(block_height) \
            or not 0 <= block_height <= MAX_TIP_HEIGHT:
        raise SignetError("confirmed tx has no valid block_height")
    block_hash = status.get("block_hash")
    if not _is_txid(block_hash):
        raise SignetError(
            f"confirmed {label} tx {txid} carries no valid "
            "block_hash (64 hex); without the block pin the "
            "confirmation cannot be held to one block by the "
            "Merkle proof or the lock-unspent recheck, "
            "refusing to record it as evidence")
    if not _is_int(tip_height) or not 0 <= tip_height <= MAX_TIP_HEIGHT:
        raise SignetError(
            f"tip height {tip_height!r} is outside "
            f"0..{MAX_TIP_HEIGHT}; no real chain is that tall, "
            "refusing to derive confirmations from it")
    if tip_height < block_height:
        raise SignetError(
            f"tip height {tip_height!r} is below the {label}'s block "
            f"{block_height}; inconsistent chain views, refusing")
    confirmations = tip_height - block_height + 1
    if confirmations < min_confirmations:
        raise SignetError(
            f"{label} has {confirmations} confirmation(s), "
            f"needs {min_confirmations}")
    return block_height, confirmations, block_hash.lower()


def verify_lock_tx(tx, tip_height, vault_address, required_sats,
                   expected_txid=None, min_confirmations=1,
                   source="mempool.space-signet"):
    """Verify a mempool.space-shaped tx JSON as this vault's lock.

    Returns the evidence dict the ledger records. Raises SignetError
    on any mismatch; the caller records nothing in that case.
    """
    _require_signet_address(vault_address, "vault", vault=True)
    if not _is_int(required_sats) or required_sats <= 0:
        raise SignetError("required lock must be positive")
    if required_sats > MAX_MONEY_SATS:
        raise SignetError(
            "required lock is above Bitcoin's MAX_MONEY "
            f"({MAX_MONEY_SATS} sats, 21M BTC); no lock can "
            "ever satisfy it")
    if not _is_int(min_confirmations) or min_confirmations < 1:
        raise SignetError("min_confirmations must be at least 1")
    if not isinstance(tx, dict):
        raise SignetError("transaction payload is not an object")
    txid = tx.get("txid")
    if not _is_txid(txid):
        raise SignetError("transaction payload has no valid txid")
    _require_expected_txid(txid, expected_txid)

    _require_tx_header(tx, "lock")
    block_height, confirmations, block_hash = _confirmed(
        tx, tip_height, min_confirmations, "lock")

    # The whole payload is judged, not only the vault output:
    # until 2026-12-15 a saved payload whose change output was
    # negative or above MAX_MONEY, or whose single input was a
    # coinbase, verified cleanly beside a good vault output
    # (all reproduced) -- the raw lock validator refuses each
    # of those shapes, and the JSON leg must not book what the
    # raw leg would never broadcast. A present vin must name
    # distinct non-coinbase prevouts; every vout must hold a
    # positive in-range value and the outputs must sum within
    # MAX_MONEY (zero-value/OP_RETURN outputs have no place in
    # a funding tx, as validate_raw_lock_tx already holds).
    vins = tx.get("vin")
    total_in = None
    if vins is not None:
        if not isinstance(vins, list) or not vins:
            raise SignetError("lock payload has no vin list")
        seen_prevouts = set()
        prevout_values = []
        for vin in vins:
            vin = vin if isinstance(vin, dict) else {}
            if vin.get("is_coinbase") is True or \
                    vin.get("txid") == "00" * 32:
                raise SignetError(
                    "lock input is coinbase-shaped; a funding "
                    "tx spends real wallet UTXOs")
            if vin.get("is_coinbase") is not False and \
                    vin.get("is_coinbase") is not None:
                raise SignetError(
                    f"lock input is_coinbase is "
                    f"{vin.get('is_coinbase')!r}, not a boolean")
            if not _is_txid(vin.get("txid")) or \
                    not _is_int(vin.get("vout")) or \
                    not 0 <= vin["vout"] <= MAX_VOUT_INDEX:
                raise SignetError(
                    f"lock input spends {vin.get('txid')!r}:"
                    f"{vin.get('vout')!r}, not a real prevout")
            if vin.get("sequence") is not None and (
                    not _is_int(vin["sequence"])
                    or not 0 <= vin["sequence"] <= 0xFFFFFFFF):
                raise SignetError(
                    f"lock input sequence is "
                    f"{vin['sequence']!r}, not a u32")
            prevout = (vin["txid"].lower(), vin["vout"])
            if prevout in seen_prevouts:
                raise SignetError(
                    "lock spends the same prevout twice; the "
                    "tx is invalid and would never confirm")
            seen_prevouts.add(prevout)
            # The prevout each input spends is part of the
            # payload Esplora sends, and it was read by nobody:
            # a lock whose inputs held 1 satoshi beside 100,000
            # sats of outputs and a 1,530-sat fee field verified
            # cleanly (reproduced 2026-12-15), as did a prevout
            # above MAX_MONEY with an OP_RETURN script beside a
            # P2WPKH address. A present prevout is judged like
            # any output; when every input carries one, the
            # amounts must close (inputs = outputs + fee).
            prevout_txo = vin.get("prevout")
            if prevout_txo is not None:
                if not isinstance(prevout_txo, dict):
                    raise SignetError(
                        "lock input prevout is not an object")
                prevout_value = prevout_txo.get("value")
                if not _is_int(prevout_value) or \
                        not 0 < prevout_value <= MAX_MONEY_SATS:
                    raise SignetError(
                        f"lock input prevout holds "
                        f"{prevout_value!r} sats, outside "
                        f"1..MAX_MONEY ({MAX_MONEY_SATS} sats)")
                _require_payload_output_fields(
                    prevout_txo, "lock input prevout")
                prevout_values.append(prevout_value)
        if len(prevout_values) == len(vins):
            total_in = sum(prevout_values)

    vouts = tx.get("vout")
    if not isinstance(vouts, list) or not vouts:
        raise SignetError("transaction payload has no vout list")
    total_out = 0
    for out in vouts:
        out = out if isinstance(out, dict) else {}
        out_value = out.get("value")
        if not _is_int(out_value) or \
                not 0 < out_value <= MAX_MONEY_SATS:
            raise SignetError(
                f"lock output holds {out_value!r} sats, "
                f"outside 1..MAX_MONEY ({MAX_MONEY_SATS} "
                "sats); refusing (zero-value/OP_RETURN "
                "outputs have no place in a funding tx)")
        _require_payload_output_fields(out, "lock output")
        total_out += out_value
    if total_out > MAX_MONEY_SATS:
        raise SignetError(
            f"lock outputs sum to {total_out} sats, above "
            f"Bitcoin's MAX_MONEY ({MAX_MONEY_SATS} sats); "
            "no such transaction exists to book")
    if total_in is not None:
        if total_in > MAX_MONEY_SATS:
            raise SignetError(
                f"lock inputs sum to {total_in} sats, above "
                f"Bitcoin's MAX_MONEY ({MAX_MONEY_SATS} sats); "
                "no such transaction exists to book")
        if total_in < total_out:
            raise SignetError(
                f"lock inputs hold {total_in} sats but its "
                f"outputs pay {total_out} sats; the payload "
                "creates money and describes no transaction")
        _require_tx_fee(tx, "lock", total_in - total_out)
    paying = [(i, v) for i, v in enumerate(vouts)
              if isinstance(v, dict)
              and v.get("scriptpubkey_address") == vault_address]
    if not paying:
        raise SignetError(
            f"lock tx {txid} pays nothing to vault address {vault_address}")
    if len(paying) > 1:
        raise SignetError(
            f"lock tx {txid} pays the vault address in {len(paying)} "
            "outputs; the release spend is 1-input, so the lock must "
            "be a single UTXO — refusing to sum split outputs")
    vout_index, vout = paying[0]
    script_type = vout.get("scriptpubkey_type")
    if script_type not in VAULT_SCRIPT_TYPES:
        raise SignetError(
            f"vault output script type {script_type!r} is not a vault "
            f"shape {VAULT_SCRIPT_TYPES}")
    _require_output_script(vout, vault_address, "vault output")
    value = vout.get("value")
    if not _is_int(value) or value < required_sats:
        raise SignetError(
            f"vault output holds {value!r} sats, below the required "
            f"{required_sats} sats")
    if value > MAX_MONEY_SATS:
        # The raw-tx parser and the ledger both refuse an output
        # above MAX_MONEY; the JSON leg must not mint evidence
        # for one either (a saved payload claiming 10**30 sats
        # verified cleanly until 2026-12-15, reproduced).
        raise SignetError(
            f"vault output holds {value} sats, above Bitcoin's "
            f"MAX_MONEY ({MAX_MONEY_SATS} sats, 21M BTC); no "
            "such output exists to book")

    return {
        "txid": txid.lower(),
        "vault_address": vault_address,
        "vout_index": vout_index,
        "locked_sats": value,
        "script_type": script_type,
        "block_height": block_height,
        "block_hash": block_hash,
        "confirmations": confirmations,
        "source": _require_api_source(source),
    }


def verify_release_tx(tx, tip_height, lock_txid, lock_vout_index,
                      vault_address, locked_sats, user_address,
                      expected_release_sats, max_onchain_fee_sats,
                      expected_txid=None, min_confirmations=1,
                   source="mempool.space-signet"):
    """Verify a mempool.space-shaped tx JSON as this vault's release.

    ``expected_release_sats`` is the nominal release after the
    redeem fee (``ledger.release_sats(locked_sats)``); the user
    receives that minus the on-chain fee, which the caller caps
    with ``max_onchain_fee_sats`` (demo: 111 vB at 10 sat/vB =
    1,110 sats). Returns the evidence dict the ledger records.
    Raises SignetError on any mismatch; nothing is recorded then.
    """
    _require_signet_address(vault_address, "vault", vault=True)
    _require_payout_address(user_address, "user",
                            vault_address, "vault")
    _require_lock_reference(lock_txid, lock_vout_index, locked_sats)
    if not _is_int(expected_release_sats) or not (
            0 < expected_release_sats <= locked_sats):
        raise SignetError(
            "expected release must be positive and no more than the lock")
    _require_fee_cap(max_onchain_fee_sats)
    if not _is_int(min_confirmations) or min_confirmations < 1:
        raise SignetError("min_confirmations must be at least 1")
    if not isinstance(tx, dict):
        raise SignetError("transaction payload is not an object")
    txid = tx.get("txid")
    if not _is_txid(txid):
        raise SignetError("transaction payload has no valid txid")
    _require_expected_txid(txid, expected_txid)
    if txid.lower() == lock_txid.lower():
        raise SignetError("release tx is the lock tx itself")

    _require_tx_header(tx, "release")
    block_height, confirmations, block_hash = _confirmed(
        tx, tip_height, min_confirmations, "release")

    vins = tx.get("vin")
    if not isinstance(vins, list) or len(vins) != 1:
        raise SignetError(
            "release must have exactly one input (the vault UTXO); "
            f"got {len(vins) if isinstance(vins, list) else vins!r}")
    vin = vins[0] if isinstance(vins[0], dict) else {}
    _require_spend_vin(vin, "release", lock_txid,
                       lock_vout_index, vault_address,
                       locked_sats)
    # The raw release shape is locktime 0 + sequence MAX (no
    # timelock, no RBF); the JSON leg judged neither, so a
    # timelocked or RBF-signaling spend -- the refund's shape
    # -- booked as a cooperative release (reproduced
    # 2026-12-15). Present fields must spell the release.
    if tx.get("locktime") is not None and tx["locktime"] != 0:
        raise SignetError(
            f"release locktime is {tx['locktime']!r}, not 0; "
            "the only timelocked spend of this UTXO is the "
            "pre-signed refund, never a release")
    if vin.get("sequence") is not None and (
            not _is_int(vin["sequence"])
            or vin["sequence"] != 0xFFFFFFFF):
        raise SignetError(
            f"release sequence is {vin['sequence']!r}, not "
            "0xffffffff (no RBF replacement of a broadcast "
            "release)")

    vouts = tx.get("vout")
    if not isinstance(vouts, list) or len(vouts) != 1:
        raise SignetError(
            "release must have exactly one output (no change output: "
            "the redeem fee leaves as miner fee, release.rs shape); "
            f"got {len(vouts) if isinstance(vouts, list) else vouts!r}")
    vout = vouts[0] if isinstance(vouts[0], dict) else {}
    if vout.get("scriptpubkey_address") != user_address:
        raise SignetError(
            f"release pays {vout.get('scriptpubkey_address')!r}, "
            f"not the user address {user_address}")
    _require_output_script(vout, user_address, "release output")
    paid = vout.get("value")
    if not _is_int(paid) or paid <= 0:
        raise SignetError(f"release output holds {paid!r} sats")
    if paid > expected_release_sats:
        raise SignetError(
            f"release pays {paid} sats, above the nominal release "
            f"{expected_release_sats} sats (redeem fee handed back?)")
    onchain_fee = expected_release_sats - paid
    if onchain_fee > max_onchain_fee_sats:
        raise SignetError(
            f"on-chain fee {onchain_fee} sats exceeds the cap "
            f"{max_onchain_fee_sats} sats; the user would be "
            "short-changed")
    _require_tx_fee(tx, "release", locked_sats - paid)

    return {
        "txid": txid.lower(),
        "lock_txid": lock_txid.lower(),
        "lock_vout_index": lock_vout_index,
        "vault_address": vault_address,
        "user_address": user_address,
        "locked_sats": locked_sats,
        "expected_release_sats": expected_release_sats,
        "paid_sats": paid,
        "redeem_fee_sats": locked_sats - expected_release_sats,
        "onchain_fee_sats": onchain_fee,
        # What miners actually collect: redeem fee + on-chain fee,
        # because the 1-in/1-out shape has no change output.
        "miner_fee_sats": locked_sats - paid,
        "block_height": block_height,
        "block_hash": block_hash,
        "confirmations": confirmations,
        "source": _require_api_source(source),
    }


def verify_refund_tx(tx, tip_height, lock_txid, lock_vout_index,
                     vault_address, locked_sats, user_address,
                     expected_locktime_unix, max_onchain_fee_sats,
                     expected_txid=None, min_confirmations=1,
                   source="mempool.space-signet"):
    """Verify a mempool.space-shaped tx JSON as this vault's refund.

    The chain-side mirror of ``validate_raw_refund_tx``: exact
    1-in/1-out shape spending this vault's lock UTXO, paying the
    user's Signet address the FULL lock minus at most the capped
    on-chain fee (no redeem fee -- the refund is the unilateral
    exit, not a cooperative close), carrying exactly the recorded
    timestamp locktime and the refund sequence 0xFFFFFFFE. The
    locktime/sequence pair is what distinguishes the pre-signed
    refund from a cooperative release of the same UTXO; a spend
    without them is not booked as a refund however plausible the
    amounts look. Returns the evidence dict the ledger records.
    """
    _require_signet_address(vault_address, "vault", vault=True)
    _require_payout_address(user_address, "user",
                            vault_address, "vault")
    _require_lock_reference(lock_txid, lock_vout_index, locked_sats)
    if not _is_int(expected_locktime_unix) or \
            expected_locktime_unix < MIN_TIMESTAMP_LOCKTIME:
        raise SignetError(
            "refund locktime must be a Unix timestamp "
            f"(>= {MIN_TIMESTAMP_LOCKTIME}), not "
            f"{expected_locktime_unix!r}")
    _require_fee_cap(max_onchain_fee_sats)
    if not _is_int(min_confirmations) or min_confirmations < 1:
        raise SignetError("min_confirmations must be at least 1")
    if not isinstance(tx, dict):
        raise SignetError("transaction payload is not an object")
    txid = tx.get("txid")
    if not _is_txid(txid):
        raise SignetError("transaction payload has no valid txid")
    _require_expected_txid(txid, expected_txid)
    if txid.lower() == lock_txid.lower():
        raise SignetError("refund tx is the lock tx itself")
    if not _is_int(tx.get("locktime")) or \
            tx["locktime"] != expected_locktime_unix:
        raise SignetError(
            f"refund locktime is {tx.get('locktime')!r}, not the "
            f"recorded {expected_locktime_unix}; a spend without "
            "the agreed timelock is not the pre-signed refund")

    _require_tx_header(tx, "refund")
    block_height, confirmations, block_hash = _confirmed(
        tx, tip_height, min_confirmations, "refund")

    vins = tx.get("vin")
    if not isinstance(vins, list) or len(vins) != 1:
        raise SignetError(
            "refund must have exactly one input (the vault UTXO); "
            f"got {len(vins) if isinstance(vins, list) else vins!r}")
    vin = vins[0] if isinstance(vins[0], dict) else {}
    _require_spend_vin(vin, "refund", lock_txid,
                       lock_vout_index, vault_address,
                       locked_sats)
    if not _is_int(vin.get("sequence")) or \
            vin["sequence"] != REFUND_SEQUENCE:
        raise SignetError(
            f"refund sequence is {vin.get('sequence')!r}, not "
            f"{REFUND_SEQUENCE:#010x} (locktime enabled, no RBF)")

    vouts = tx.get("vout")
    if not isinstance(vouts, list) or len(vouts) != 1:
        raise SignetError(
            "refund must have exactly one output (no change output); "
            f"got {len(vouts) if isinstance(vouts, list) else vouts!r}")
    vout = vouts[0] if isinstance(vouts[0], dict) else {}
    if vout.get("scriptpubkey_address") != user_address:
        raise SignetError(
            f"refund pays {vout.get('scriptpubkey_address')!r}, "
            f"not the user address {user_address}")
    _require_output_script(vout, user_address, "refund output")
    paid = vout.get("value")
    if not _is_int(paid) or paid <= 0:
        raise SignetError(f"refund output holds {paid!r} sats")
    if paid > locked_sats:
        raise SignetError(
            f"refund pays {paid} sats, above the full lock "
            f"{locked_sats} sats")
    onchain_fee = locked_sats - paid
    if onchain_fee > max_onchain_fee_sats:
        raise SignetError(
            f"on-chain fee {onchain_fee} sats exceeds the cap "
            f"{max_onchain_fee_sats} sats; the user would be "
            "short-changed")
    _require_tx_fee(tx, "refund", onchain_fee)

    return {
        "kind": "refund",
        "locktime_unix": expected_locktime_unix,
        "txid": txid.lower(),
        "lock_txid": lock_txid.lower(),
        "lock_vout_index": lock_vout_index,
        "vault_address": vault_address,
        "user_address": user_address,
        "locked_sats": locked_sats,
        "expected_release_sats": locked_sats,
        "paid_sats": paid,
        "redeem_fee_sats": 0,
        "onchain_fee_sats": onchain_fee,
        "miner_fee_sats": onchain_fee,
        "block_height": block_height,
        "block_hash": block_hash,
        "confirmations": confirmations,
        "source": _require_api_source(source),
    }


def verify_seizure_tx(tx, tip_height, lock_txid, lock_vout_index,
                      vault_address, locked_sats, max_onchain_fee_sats,
                      expected_txid=None, min_confirmations=1,
                   source="mempool.space-signet"):
    """Verify a mempool.space-shaped tx JSON as a seized-collateral
    disposition: the confirmed spend that moves a liquidated or
    defaulted vault's lock UTXO out of the 2-of-2 vault.

    Unlike release/refund there is no bound destination to check:
    where seized collateral must go (insurance fund, residual to
    the user, keeper bonus) is a policy this prototype has not
    settled, so every output is recorded verbatim for audit and
    the ledger books the disposition without judging it. What IS
    enforced: exactly one input spending this vault's lock UTXO,
    no output back to the vault address (that is not a
    disposition, the sats would still sit in the vault), no
    timelock (the pre-signed refund is the only timelocked spend
    of this UTXO, and booking it as a seizure would launder the
    double recovery the ledger flags), outputs + miner fee equal
    the full lock, and the fee is capped so the collateral cannot
    be quietly burned to miners. Returns the evidence dict the
    ledger records; raises SignetError on any mismatch.
    """
    _require_signet_address(vault_address, "vault", vault=True)
    _require_lock_reference(lock_txid, lock_vout_index, locked_sats)
    _require_fee_cap(max_onchain_fee_sats)
    if not _is_int(min_confirmations) or min_confirmations < 1:
        raise SignetError("min_confirmations must be at least 1")
    if not isinstance(tx, dict):
        raise SignetError("transaction payload is not an object")
    txid = tx.get("txid")
    if not _is_txid(txid):
        raise SignetError("transaction payload has no valid txid")
    _require_expected_txid(txid, expected_txid)
    if txid.lower() == lock_txid.lower():
        raise SignetError("seizure tx is the lock tx itself")
    if tx.get("locktime") is not None and \
            not (_is_int(tx.get("locktime"))
                 and tx["locktime"] == 0):
        raise SignetError(
            f"seizure locktime is {tx.get('locktime')!r}, not 0; "
            "the only timelocked spend of this UTXO is the "
            "pre-signed refund, which is never a seizure")

    _require_tx_header(tx, "seizure")
    block_height, confirmations, block_hash = _confirmed(
        tx, tip_height, min_confirmations, "seizure")

    vins = tx.get("vin")
    if not isinstance(vins, list) or len(vins) != 1:
        raise SignetError(
            "seizure must have exactly one input (the vault UTXO); "
            f"got {len(vins) if isinstance(vins, list) else vins!r}")
    vin = vins[0] if isinstance(vins[0], dict) else {}
    _require_spend_vin(vin, "seizure", lock_txid,
                       lock_vout_index, vault_address,
                       locked_sats)
    # The raw seizure shape is locktime 0 + sequence MAX (see
    # validate_raw_seizure_tx); the JSON leg judged the locktime
    # but not the sequence, so a locktime-enabled sequence
    # (0xFFFFFFFE, the refund's shape with the timelock zeroed)
    # or an RBF-signaling one booked cleanly as a seizure
    # (reproduced 2026-12-15) -- a disposition the raw leg would
    # never broadcast, and replaceable after booking. Present
    # fields must spell the seizure, as in verify_release_tx.
    if vin.get("sequence") is not None and (
            not _is_int(vin["sequence"])
            or vin["sequence"] != 0xFFFFFFFF):
        raise SignetError(
            f"seizure sequence is {vin['sequence']!r}, not "
            "0xffffffff (a locktime-enabled sequence is the "
            "refund shape, and an RBF signal would let a booked "
            "disposition be replaced)")

    vouts = tx.get("vout")
    if not isinstance(vouts, list) or not vouts:
        raise SignetError("seizure has no outputs; nothing was seized")
    outputs = []
    for vout in vouts:
        vout = vout if isinstance(vout, dict) else {}
        address = vout.get("scriptpubkey_address")
        _require_signet_address(address, "seizure output")
        _require_output_script(vout, address, "seizure output")
        if address == vault_address:
            raise SignetError(
                "seizure pays the vault address itself; the sats "
                "would still sit in the vault, so that is not a "
                "disposition")
        value = vout.get("value")
        if not _is_int(value) or value <= 0:
            raise SignetError(f"seizure output holds {value!r} sats")
        outputs.append({"address": address, "sats": value})
    seized = sum(o["sats"] for o in outputs)
    if seized > locked_sats:
        raise SignetError(
            f"seizure outputs sum to {seized} sats, above the "
            f"full lock {locked_sats} sats")
    miner_fee = locked_sats - seized
    if miner_fee > max_onchain_fee_sats:
        raise SignetError(
            f"on-chain fee {miner_fee} sats exceeds the cap "
            f"{max_onchain_fee_sats} sats; seized collateral "
            "must not be burned to miners")
    _require_tx_fee(tx, "seizure", miner_fee)

    return {
        "kind": "seizure",
        "txid": txid.lower(),
        "lock_txid": lock_txid.lower(),
        "lock_vout_index": lock_vout_index,
        "vault_address": vault_address,
        "locked_sats": locked_sats,
        "outputs": outputs,
        "seized_sats": seized,
        "miner_fee_sats": miner_fee,
        "onchain_fee_sats": miner_fee,
        "block_height": block_height,
        "block_hash": block_hash,
        "confirmations": confirmations,
        "source": _require_api_source(source),
    }


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: evidence/broadcast stay on the Signet URL.

    urllib's default opener follows redirects across scheme and
    host, so even the exact canonical base could be bounced to the
    mainnet API or plain HTTP by a 30x answer. Returning None here
    makes urllib raise HTTPError instead of following.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _resolve_opener(opener):
    """Injected opener (tests) or the no-redirect default opener."""
    if opener is not None:
        return opener
    director = urllib.request.build_opener(_NoRedirectHandler)
    return lambda request, timeout=None: director.open(
        request, timeout=timeout)


def _check_response_url(request, response):
    """Refuse a response that arrived from a different URL.

    Real urllib responses expose ``geturl()``; offline fixtures
    (BytesIO) do not and are the caller's own test seam. A final
    URL other than the requested one means a redirect moved the
    fetch/broadcast off the pinned Signet endpoint.
    """
    geturl = getattr(response, "geturl", None)
    if callable(geturl) and geturl() != request.full_url:
        raise SignetError(
            f"Signet API request to {request.full_url} was "
            f"redirected to {geturl()}; refusing an answer from "
            "any other endpoint")


def _read_bounded(response, url, limit, _clock=time.monotonic):
    """Read an API body under a size cap and total deadline.

    Reads at most ``limit + 1`` bytes, in chunks, so an oversized
    answer is refused after buffering one byte past the cap
    instead of the whole stream; a body that takes longer than
    ``FETCH_DEADLINE_SECS`` in total (slow drip inside the
    per-recv socket timeout) is refused too. No evidence is
    recorded from a refused body.
    """
    read_chunk = getattr(response, "read1", None)
    if not callable(read_chunk):
        read_chunk = response.read
    start = _clock()
    chunks = []
    total = 0
    while True:
        if _clock() - start > FETCH_DEADLINE_SECS:
            raise SignetError(
                f"Signet API answer from {url} took longer than "
                f"{FETCH_DEADLINE_SECS}s to arrive; refusing "
                f"slow-dripped evidence")
        chunk = read_chunk(min(65_536, limit + 1 - total))
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise SignetError(
                f"Signet API answer from {url} exceeds {limit} "
                f"bytes; refusing to buffer or record an "
                f"unbounded response")
        chunks.append(chunk)
    if _clock() - start > FETCH_DEADLINE_SECS:
        raise SignetError(
            f"Signet API answer from {url} took longer than "
            f"{FETCH_DEADLINE_SECS}s to arrive; refusing "
            f"slow-dripped evidence")
    return b"".join(chunks)


def _fetch(url, opener):
    request = urllib.request.Request(
        url, headers={"User-Agent": "satoshi-mirror-prototype"})
    with _resolve_opener(opener)(
            request, timeout=FETCH_TIMEOUT_SECS) as response:
        _check_response_url(request, response)
        return _read_bounded(response, request.full_url,
                             MAX_API_RESPONSE_BYTES)


def _dsha256(data):
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


def verify_merkle_proof(txid, proof, block_header_hex,
                        expected_block_hash=None,
                        expected_block_height=None):
    """Verify an Electrum-format Merkle inclusion proof locally.

    ``proof`` is the Esplora ``/tx/:txid/merkle-proof`` payload
    (``block_height``, ``merkle`` sibling hashes in display order,
    ``pos``); ``block_header_hex`` is the 80-byte header from
    ``/block/:hash/header``. The branch is folded with double
    SHA-256 in internal byte order and must reproduce the Merkle
    root committed in the header, and the header's own hash must
    match ``expected_block_hash`` when given.

    This is the proof-of-lock PHASE1_PLAN.md WP2 step 3 asks for:
    the API can no longer invent a confirmed lock out of whole
    cloth, because the txid must fold to the root of a header
    whose hash the caller already pinned from the tx status.
    Honest limit: it does not prove that header is in the best
    chain — header-chain validation (or a self-hosted node) is
    still Phase 2 work, and Signet headers carry no meaningful
    proof-of-work to check here. A sibling equal to the running
    hash is accepted: Bitcoin duplicates the last hash of an odd
    level, so that shape is legitimate for the final transaction
    (the CVE-2012-2459 ambiguity cannot fabricate inclusion of a
    txid that is not in the tree).
    """
    if not _is_txid(txid):
        raise SignetError("merkle proof txid must be 64 hex characters")
    if not isinstance(proof, dict):
        raise SignetError("merkle proof payload is not an object")
    block_height = proof.get("block_height")
    if not _is_int(block_height) \
            or not 0 <= block_height <= MAX_TIP_HEIGHT:
        raise SignetError(
            "merkle proof has no valid block_height "
            f"(0..{MAX_TIP_HEIGHT}; no real chain is that tall)")
    if expected_block_height is not None and \
            block_height != expected_block_height:
        raise SignetError(
            f"merkle proof is for block {block_height}, not the "
            f"expected {expected_block_height}")
    pos = proof.get("pos")
    if not _is_int(pos) or pos < 0:
        raise SignetError("merkle proof has no valid pos")
    branch = proof.get("merkle")
    if not isinstance(branch, list) or len(branch) > 32 or \
            not all(_is_txid(h) for h in branch):
        raise SignetError("merkle proof branch is malformed")
    if pos >= (1 << len(branch)):
        raise SignetError(
            f"merkle proof pos {pos} cannot exist in a branch of "
            f"{len(branch)} hash(es)")
    if not isinstance(block_header_hex, str):
        raise SignetError("block header is not hex text")
    try:
        header = bytes.fromhex(block_header_hex.strip())
    except ValueError as exc:
        raise SignetError(f"block header is not valid hex: {exc}") from exc
    if len(header) != 80:
        raise SignetError(
            f"block header is {len(header)} bytes, not 80")
    block_hash = _dsha256(header)[::-1].hex()
    if expected_block_hash is not None:
        if not _is_txid(expected_block_hash) or \
                block_hash != expected_block_hash.lower():
            raise SignetError(
                f"block header hashes to {block_hash}, not the "
                f"expected {expected_block_hash}")
    current = bytes.fromhex(txid.lower())[::-1]
    for level, sibling_hex in enumerate(branch):
        sibling = bytes.fromhex(sibling_hex.lower())[::-1]
        if (pos >> level) & 1:
            current = _dsha256(sibling + current)
        else:
            current = _dsha256(current + sibling)
    merkle_root = header[36:68]
    if current != merkle_root:
        raise SignetError(
            f"merkle branch for tx {txid.lower()} folds to "
            f"{current[::-1].hex()}, not the header root "
            f"{merkle_root[::-1].hex()}; refusing")
    return {
        "txid": txid.lower(),
        "block_height": block_height,
        "block_hash": block_hash,
        "merkle_root": merkle_root[::-1].hex(),
        "pos": pos,
        "branch_length": len(branch),
        "proof_verified": True,
    }


def fetch_merkle_proof_evidence(txid, expected_block_hash=None,
                                expected_block_height=None,
                                opener=None,
                                api_base=SIGNET_API_BASE):
    """Fetch proof + header from the Signet API and verify locally.

    The block hash is resolved from the proof's height through
    ``/block-height/:height`` and must agree with
    ``expected_block_hash`` (the hash the tx status reported), so
    the three answers — tx, proof, header — all name one block.
    """
    if not _is_txid(txid):
        raise SignetError("merkle proof txid must be 64 hex characters")
    _check_signet_api_base(api_base)
    base = api_base.rstrip("/")
    try:
        proof = _strict_json_loads(
            _fetch_known_tx(
                f"{base}/tx/{txid.lower()}/merkle-proof", txid,
                opener,
                "the confirmation cannot be proven on this API "
                "yet, so nothing may settle on it; retry or "
                "check the other canonical base (--signet-api)"),
            "merkle proof payload")
        if not isinstance(proof, dict) or \
                not _is_int(proof.get("block_height")) or \
                not 0 <= proof["block_height"] <= MAX_TIP_HEIGHT:
            # Judged before the height is put in a URL: a
            # negative or absurd height is a malformed proof,
            # not a block-height lookup to make.
            raise SignetError("merkle proof payload is malformed")
        block_hash = _fetch(
            f"{base}/block-height/{proof['block_height']}",
            opener).decode().strip().lower()
        if not _is_txid(block_hash):
            raise SignetError("block-height lookup returned no hash")
        header_hex = _fetch(
            f"{base}/block/{block_hash}/header", opener).decode()
    except SignetError:
        raise
    except Exception as exc:  # network, HTTP, malformed JSON
        raise SignetError(f"Signet API fetch failed: {exc}") from exc
    if expected_block_hash is not None and \
            block_hash != expected_block_hash.lower():
        raise SignetError(
            f"block at proof height hashes to {block_hash}, not "
            f"the tx status hash {expected_block_hash}; "
            "inconsistent chain views, refusing")
    return verify_merkle_proof(
        txid, proof, header_hex, expected_block_hash=block_hash,
        expected_block_height=expected_block_height)


def _attach_merkle_proof(evidence, opener, api_base):
    """Bind fetched evidence to a locally verified Merkle proof."""
    if not _is_txid(evidence.get("block_hash")):
        raise SignetError(
            "tx status carries no block hash to pin the merkle "
            "proof to; refusing unverifiable confirmation")
    evidence["merkle_proof"] = fetch_merkle_proof_evidence(
        evidence["txid"],
        expected_block_hash=evidence["block_hash"],
        expected_block_height=evidence["block_height"],
        opener=opener, api_base=api_base)
    return evidence


def _fetch_known_tx(url, txid, opener, advice):
    """Fetch a tx-scoped payload; a 404 names what it means.

    Esplora answers ``/tx/<txid>...`` for a transaction it does
    not know with HTTP 404, which is an expected state in the
    WP5 resolution loop (not broadcast yet, or not yet
    propagated to this API), not an endpoint failure. A bare
    "HTTP Error 404" leaves the operator unable to tell those
    apart -- and guessing "endpoint broken, sign a replacement"
    is exactly the dangerous move. Still fail-closed: no
    evidence is recorded either way. Every tx-scoped lookup goes
    through here -- the tx JSON, its raw hex, the outspend and
    status legs, the Merkle proof -- because a 404 on a later
    leg (the JSON answered, the hex did not) is the same state
    and must not fall back to the bare error. A 404 on any other
    path (tip height, block header) keeps the generic message,
    so a broken endpoint is never mislabelled as an unknown tx.
    """
    try:
        return _fetch(url, opener)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise SignetError(
                f"Signet API does not know tx {txid.lower()} "
                "(HTTP 404): "
                "not broadcast yet, not yet propagated to this "
                f"API, or wrong txid -- {advice}") from exc
        raise


def _parse_tip_height(body):
    """Canonical tip height from the plain-text tip endpoint.

    The tip is the one plain-text number evidence derives
    confirmations from, and it was converted with a bare
    ``int(body)``: ``+335210``, ``0335210`` and ``335_210`` all
    parsed silently (reproduced), so the transcript could spell
    the height confirmations were derived from differently from
    the height itself, and a body past Python's 4300-digit
    conversion limit crashed ``int()`` itself, surfacing as a
    generic fetch failure instead of a malformed tip. The body
    must now be the one canonical decimal spelling (surrounding
    ASCII whitespace tolerated, as the raw-hex leg tolerates
    it), with the digit count bounded by ``MAX_TIP_HEIGHT``
    before conversion; the value ceiling itself stays
    ``_confirmed``'s judgement. Still fail-closed: no evidence
    is derived from a refused spelling.
    """
    text = body.strip()
    if not text or len(text) > len(str(MAX_TIP_HEIGHT)) \
            or not text.isdigit() \
            or (len(text) > 1 and text.startswith(b"0")):
        raise SignetError(
            "Signet API tip height is not a canonical decimal "
            f"height of at most {len(str(MAX_TIP_HEIGHT))} "
            "digits; refusing to derive confirmations from it "
            "-- retry or check the other canonical base "
            "(--signet-api)")
    return int(text)


def _fetch_tx_tip_raw(txid, opener, api_base, require_raw_tx):
    """(tx JSON, tip height, raw hex or None) from the Signet API.

    The raw hex is fetched by default so the JSON contents can be
    bound to the transaction bytes (``verify_raw_tx_matches``);
    ``require_raw_tx=False`` is the old API-trusting behaviour and
    exists only for offline fixtures.
    """
    _check_signet_api_base(api_base)
    base = api_base.rstrip("/")
    try:
        tx = _strict_json_loads(
            _fetch_known_tx(
                f"{base}/tx/{txid.lower()}", txid, opener,
                "do not sign a replacement; re-broadcast the "
                "same signed transaction or check the other "
                "canonical base (--signet-api)"),
            "tx payload")
        tip_height = _parse_tip_height(
            _fetch(f"{base}/blocks/tip/height", opener))
        raw_hex = (_fetch_known_tx(
            f"{base}/tx/{txid.lower()}/hex", txid, opener,
            "the tx JSON answered but its raw hex did not -- "
            "inconsistent API views; do not sign a replacement, "
            "retry or check the other canonical base "
            "(--signet-api)").decode().strip()
            if require_raw_tx else None)
    except SignetError:
        raise
    except Exception as exc:  # network, HTTP, malformed JSON
        raise SignetError(f"Signet API fetch failed: {exc}") from exc
    return tx, tip_height, raw_hex


def _bind_fetched_tx(evidence, tx, raw_hex):
    """Attach the raw-content binding to fetched evidence.

    Runs before the Merkle proof is attached and before the
    caller records anything: JSON contents that do not match the
    raw transaction bytes refuse the whole fetch.
    """
    if raw_hex is not None:
        evidence["raw_tx"] = verify_raw_tx_matches(tx, raw_hex)
    return evidence


def fetch_lock_evidence(txid, vault_address, required_sats,
                        min_confirmations=1, opener=None,
                        api_base=SIGNET_API_BASE,
                        require_merkle_proof=True,
                        require_raw_tx=True):
    """Fetch tx + tip from the public Signet API and verify the lock.

    By default the confirmation must also carry a Merkle proof
    verified locally against the block header (WP2 step 3
    proof-of-lock) and the JSON contents must match the raw
    transaction bytes; ``require_merkle_proof=False`` /
    ``require_raw_tx=False`` are the old API-trusting behaviour
    and exist only for offline fixtures.
    """
    if not _is_txid(txid):
        raise SignetError("lock txid must be 64 hex characters")
    tx, tip_height, raw_hex = _fetch_tx_tip_raw(
        txid, opener, api_base, require_raw_tx)
    evidence = verify_lock_tx(tx, tip_height, vault_address,
                              required_sats, expected_txid=txid,
                              min_confirmations=min_confirmations,
                              source=_check_signet_api_base(api_base))
    _bind_fetched_tx(evidence, tx, raw_hex)
    if require_merkle_proof:
        _attach_merkle_proof(evidence, opener, api_base)
    return evidence


def fetch_release_evidence(txid, lock_txid, lock_vout_index,
                           vault_address, locked_sats, user_address,
                           expected_release_sats, max_onchain_fee_sats,
                           min_confirmations=1,
                           opener=None,
                           api_base=SIGNET_API_BASE,
                           require_merkle_proof=True,
                           require_raw_tx=True):
    """Fetch tx + tip from the public Signet API and verify the release.

    Same Merkle-proof and raw-content binding as the lock fetch,
    by default.
    """
    if not _is_txid(txid):
        raise SignetError("release txid must be 64 hex characters")
    _require_fee_cap(max_onchain_fee_sats)
    tx, tip_height, raw_hex = _fetch_tx_tip_raw(
        txid, opener, api_base, require_raw_tx)
    evidence = verify_release_tx(
        tx, tip_height, lock_txid, lock_vout_index, vault_address,
        locked_sats, user_address, expected_release_sats,
        max_onchain_fee_sats, expected_txid=txid,
        min_confirmations=min_confirmations,
        source=_check_signet_api_base(api_base))
    _bind_fetched_tx(evidence, tx, raw_hex)
    if require_merkle_proof:
        _attach_merkle_proof(evidence, opener, api_base)
    return evidence


def fetch_refund_evidence(txid, lock_txid, lock_vout_index,
                          vault_address, locked_sats, user_address,
                          expected_locktime_unix, max_onchain_fee_sats,
                          min_confirmations=1,
                          opener=None,
                          api_base=SIGNET_API_BASE,
                          require_merkle_proof=True,
                          require_raw_tx=True):
    """Fetch tx + tip from the public Signet API and verify the refund.

    Same Merkle-proof and raw-content binding as the lock fetch,
    by default.
    """
    if not _is_txid(txid):
        raise SignetError("refund txid must be 64 hex characters")
    _require_fee_cap(max_onchain_fee_sats)
    tx, tip_height, raw_hex = _fetch_tx_tip_raw(
        txid, opener, api_base, require_raw_tx)
    evidence = verify_refund_tx(
        tx, tip_height, lock_txid, lock_vout_index, vault_address,
        locked_sats, user_address, expected_locktime_unix,
        max_onchain_fee_sats, expected_txid=txid,
        min_confirmations=min_confirmations,
        source=_check_signet_api_base(api_base))
    _bind_fetched_tx(evidence, tx, raw_hex)
    if require_merkle_proof:
        _attach_merkle_proof(evidence, opener, api_base)
    return evidence


def fetch_seizure_evidence(txid, lock_txid, lock_vout_index,
                           vault_address, locked_sats,
                           max_onchain_fee_sats,
                           min_confirmations=1,
                           opener=None,
                           api_base=SIGNET_API_BASE,
                           require_merkle_proof=True,
                           require_raw_tx=True):
    """Fetch tx + tip from the public Signet API and verify the
    seized-collateral disposition. Same Merkle-proof and
    raw-content binding as the lock fetch, by default."""
    if not _is_txid(txid):
        raise SignetError("seizure txid must be 64 hex characters")
    _require_fee_cap(max_onchain_fee_sats)
    tx, tip_height, raw_hex = _fetch_tx_tip_raw(
        txid, opener, api_base, require_raw_tx)
    evidence = verify_seizure_tx(
        tx, tip_height, lock_txid, lock_vout_index, vault_address,
        locked_sats, max_onchain_fee_sats, expected_txid=txid,
        min_confirmations=min_confirmations,
        source=_check_signet_api_base(api_base))
    _bind_fetched_tx(evidence, tx, raw_hex)
    if require_merkle_proof:
        _attach_merkle_proof(evidence, opener, api_base)
    return evidence


def verify_lock_unspent(outspend, tx_status, lock_txid, vout_index,
                        expected_block_hash=None,
                        source="mempool.space-signet"):
    """Verify the lock UTXO still exists and is still unspent.

    ``lock-chain`` proves the lock UTXO was confirmed at booking
    time; it says nothing about mint time, which may be hours or
    days later. Between the two, the UTXO can leave: a cooperative
    spend (both keys), a matured refund, or a reorg that erases
    the lock tx altogether. Minting then issues supply against
    backing that is no longer there, and nothing in the ledger
    would ever notice -- the release at burn time simply cannot
    confirm. This is the mint-time recheck: the Esplora
    ``/tx/:txid/outspend/:vout`` payload must say ``spent: false``
    and the ``/tx/:txid/status`` payload must still say confirmed
    (an outspend lookup for an output no known tx holds also reads
    unspent, so the status leg is what catches a reorg-erased
    lock), in the same block the lock evidence pinned when
    ``expected_block_hash`` is given. A spent lock names its
    spender in the refusal: that tx is the incident to investigate,
    not a mint to retry.
    """
    if not _is_txid(lock_txid):
        raise SignetError("lock txid must be 64 hex characters")
    if not _is_int(vout_index) \
            or not 0 <= vout_index <= MAX_VOUT_INDEX:
        raise SignetError(
            "lock vout index is not an int in "
            f"0..{MAX_VOUT_INDEX} (the u32 a raw spend names)")
    if not isinstance(outspend, dict) or \
            not isinstance(outspend.get("spent"), bool):
        raise SignetError("outspend payload is malformed")
    if outspend["spent"]:
        spender = outspend.get("txid")
        raise SignetError(
            f"lock UTXO {lock_txid.lower()}:{vout_index} is "
            f"already spent"
            + (f" by tx {spender}" if _is_txid(spender) else "")
            + "; the backing is gone -- refusing to mint against "
            "it (investigate the spend; do not retry the mint)")
    if any(outspend.get(field) is not None
           for field in ("txid", "vin", "status")):
        # Esplora's unspent answer is {"spent": false} alone; a
        # payload also naming a spender txid/vin/status does not
        # agree with itself, and until 2026-12-18 the spender
        # fields were ignored and the lock booked unspent
        # (reproduced). Ambiguous backing is not backing.
        raise SignetError(
            "outspend payload says unspent but also names a "
            "spender (txid/vin/status); refusing a payload "
            "that does not agree with itself")
    if not isinstance(tx_status, dict) or \
            tx_status.get("confirmed") is not True:
        raise SignetError(
            f"lock tx {lock_txid.lower()} is no longer confirmed "
            "(reorg or unknown tx); refusing to mint against a "
            "lock the chain no longer shows")
    block_height = tx_status.get("block_height")
    block_hash = tx_status.get("block_hash")
    if not _is_int(block_height) \
            or not 0 <= block_height <= MAX_TIP_HEIGHT or \
            not _is_txid(block_hash):
        # The same ceiling _confirmed puts on the lock's own
        # block: until 2026-12-15 this leg had none, so a
        # status naming block 10**12 beside the pinned hash
        # verified cleanly and the absurd height was booked
        # verbatim into the mint/burn/liquidation evidence
        # (reproduced) -- an inconsistent API view minting
        # supply instead of refusing.
        raise SignetError("lock tx status payload is malformed")
    if expected_block_hash is not None and \
            not _is_txid(expected_block_hash):
        raise SignetError(
            "expected block hash must be 64 hex characters")
    if expected_block_hash is not None and \
            block_hash.lower() != expected_block_hash.lower():
        raise SignetError(
            f"lock tx now sits in block {block_hash}, not the "
            f"block {expected_block_hash} the lock evidence "
            "pinned; the chain view changed under this vault, "
            "refusing to mint until a human re-checks it")
    return {
        "kind": "lock_unspent",
        "txid": lock_txid.lower(),
        "vout_index": vout_index,
        "spent": False,
        "confirmed": True,
        "block_height": block_height,
        "block_hash": block_hash.lower(),
        "source": _require_api_source(source),
    }


def fetch_lock_unspent_evidence(lock_txid, vout_index,
                                expected_block_hash=None,
                                opener=None,
                                api_base=SIGNET_API_BASE):
    """Fetch outspend + status from the Signet API and verify.

    Fail-closed: any fetch failure is a SignetError, so a mint
    that cannot re-check its backing does not proceed on the
    strength of the old lock-chain booking alone.
    """
    if not _is_txid(lock_txid):
        raise SignetError("lock txid must be 64 hex characters")
    if not _is_int(vout_index) \
            or not 0 <= vout_index <= MAX_VOUT_INDEX:
        raise SignetError(
            "lock vout index is not an int in "
            f"0..{MAX_VOUT_INDEX} (the u32 a raw spend names)")
    _check_signet_api_base(api_base)
    base = api_base.rstrip("/")
    try:
        outspend = _strict_json_loads(_fetch_known_tx(
            f"{base}/tx/{lock_txid.lower()}/outspend/{vout_index}",
            lock_txid, opener,
            "the booked lock cannot be re-checked on this API, "
            "so nothing may proceed on it; check the other "
            "canonical base (--signet-api)"),
            "outspend payload")
        tx_status = _strict_json_loads(_fetch_known_tx(
            f"{base}/tx/{lock_txid.lower()}/status", lock_txid,
            opener,
            "the outspend lookup answered but the status lookup "
            "did not -- inconsistent API views, so the booked "
            "lock cannot be re-checked and nothing may proceed "
            "on it; check the other canonical base "
            "(--signet-api)"),
            "tx status payload")
    except SignetError:
        raise
    except Exception as exc:  # network, HTTP, malformed JSON
        raise SignetError(f"Signet API fetch failed: {exc}") from exc
    return verify_lock_unspent(
        outspend, tx_status, lock_txid, vout_index,
        expected_block_hash=expected_block_hash,
        source=_check_signet_api_base(api_base))


# ------------------------------------------------- raw release broadcast

_BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _bech32_polymod(values):
    generators = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD,
                  0x2A1462B3)
    chk = 1
    for value in values:
        top = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ value
        for i, gen in enumerate(generators):
            if (top >> i) & 1:
                chk ^= gen
    return chk


def decode_signet_address(address):
    """(witness_version, program) for a tb1 address, checksum-checked.

    BIP 173/350: version 0 must use bech32, version 1+ bech32m; the
    wrong encoding is refused, not tolerated. Mainnet (bc1) and any
    other hrp are refused — this prototype never touches real money.
    """
    if not isinstance(address, str) or address.lower() != address:
        raise SignetError(f"address {address!r} is not lowercase bech32")
    if not address.startswith("tb1"):
        raise SignetError(
            f"address {address!r} is not a Signet tb1 address; "
            "this prototype never touches mainnet")
    data_part = address[3:]
    # 1 version + at most 64 five-bit groups (a 40-byte
    # program) + 6 checksum characters: anything longer was
    # always refused below (padding or program size), but
    # only after the checksum and an unmasked-accumulator
    # conversion quadratic in the length -- a checksum-valid
    # 180,010-character address took 28.5 s to refuse
    # (measured 2026-12-18, loaded VM). Same accepted set,
    # refused by length first; the address itself is not
    # echoed back at attacker-chosen size.
    if len(data_part) > 71:
        raise SignetError(
            f"address is {len(address)} characters; no tb1 "
            "address with a 2..40-byte witness program is "
            "longer than 74, refusing it unread")
    if len(data_part) < 6 or any(c not in _BECH32_CHARSET
                                 for c in data_part):
        raise SignetError(f"address {address!r} has invalid bech32 data")
    values = [_BECH32_CHARSET.index(c) for c in data_part]
    hrp_expand = [ord(c) >> 5 for c in "tb"] + [0] + \
        [ord(c) & 31 for c in "tb"]
    polymod = _bech32_polymod(hrp_expand + values)
    version = values[0]
    expected = 1 if version == 0 else 0x2BC830A3
    if polymod != expected:
        raise SignetError(
            f"address {address!r} fails its bech32"
            f"{'m' if version else ''} checksum")
    # Convert the 5-bit groups (minus version and 6 checksum chars)
    # to bytes, refusing non-zero padding (BIP 173).
    acc = bits = 0
    program = bytearray()
    for value in values[1:-6]:
        acc = (acc << 5) | value
        bits += 5
        while bits >= 8:
            bits -= 8
            program.append((acc >> bits) & 0xFF)
        acc &= (1 << bits) - 1  # spent bits never accumulate
    if bits >= 5 or ((acc << (8 - bits)) & 0xFF):
        raise SignetError(f"address {address!r} has invalid padding")
    if not 2 <= len(program) <= 40:
        raise SignetError(
            f"address {address!r} witness program is {len(program)} "
            "bytes, outside 2..40")
    if version == 0 and len(program) not in (20, 32):
        raise SignetError("version-0 witness program must be 20 or 32 bytes")
    if version == 1 and len(program) != 32:
        raise SignetError("version-1 (Taproot) program must be 32 bytes")
    if version > 16:
        raise SignetError(f"witness version {version} is not defined")
    return version, bytes(program)


def script_pubkey_for_address(address):
    version, program = decode_signet_address(address)
    opcode = 0x00 if version == 0 else 0x50 + version
    return bytes([opcode, len(program)]) + program


def encode_signet_address(version, program):
    """Inverse of decode_signet_address (BIP 173/350, tb hrp)."""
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
    polymod = _bech32_polymod(hrp_expand + data + [0] * 6) ^ const
    checksum = [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]
    return "tb1" + "".join(_BECH32_CHARSET[d]
                            for d in data + checksum)


def address_for_script(script):
    """Signet address for a SegWit v0/v1 scriptPubKey, else refuse.

    Only the shapes this prototype pays (P2WPKH, P2WSH, P2TR) are
    addressable here; a legacy or OP_RETURN output in a seizure
    cannot be recorded verbatim as a Signet payment, so it is
    refused rather than guessed at.
    """
    if len(script) < 4:
        raise SignetError("output script is too short to be SegWit")
    opcode, length = script[0], script[1]
    program = script[2:]
    if length != len(program):
        raise SignetError("output script length does not match")
    if opcode == 0x00 and length in (20, 32):
        return encode_signet_address(0, program)
    if opcode == 0x51 and length == 32:
        return encode_signet_address(1, program)
    raise SignetError(
        f"output script {script.hex()} is not a P2WPKH/P2WSH/P2TR "
        "Signet payment shape")


class _Reader:
    def __init__(self, raw):
        self.raw = raw
        self.pos = 0

    def take(self, count, label):
        if self.pos + count > len(self.raw):
            raise SignetError(f"raw tx truncated reading {label}")
        chunk = self.raw[self.pos:self.pos + count]
        self.pos += count
        return chunk

    def u32(self, label):
        return int.from_bytes(self.take(4, label), "little")

    def u64(self, label):
        return int.from_bytes(self.take(8, label), "little")

    def varint(self, label):
        first = self.take(1, label)[0]
        if first < 0xFD:
            return first
        size = {0xFD: 2, 0xFE: 4, 0xFF: 8}[first]
        value = int.from_bytes(self.take(size, label), "little")
        floor = {2: 0xFD, 4: 0x10000, 8: 0x100000000}[size]
        if value < floor:
            raise SignetError(f"raw tx has non-canonical varint for {label}")
        return value

    def varbytes(self, label):
        return self.take(self.varint(label), label)


# ------------------------------------------------- raw-content binding
#
# The Merkle proof binds a txid to a block; it says nothing about
# the JSON fields the verifiers consume. These two functions bind
# those fields to the transaction bytes themselves: parse the raw
# transaction, recompute the txid from the stripped serialization,
# and require the API JSON to agree with the bytes on every field
# a verifier reads (version, locktime, each input's identity and
# sequence, each output's value, script, address and type).

MAX_RAW_TX_BYTES = 1_000_000
MAX_MONEY_SATS = 21_000_000 * 100_000_000


def _cleaned_raw_hex(raw_hex, max_bytes):
    """Stripped lowercase raw-tx hex within ``max_bytes``.

    The byte cap is judged on the hex length before the
    per-character hex scan and ``bytes.fromhex``: until
    2026-12-18 every raw validator scanned and decoded the
    whole attacker-sized string first and applied its cap to
    the result (20 MB of hex against parse_raw_tx's 1 MB cap:
    3.6 s to refuse, measured on a loaded VM). An over-cap
    string is refused either way; only the reason changes
    from "not valid hex" to its size when it is both.
    """
    if not isinstance(raw_hex, str):
        raise SignetError("raw tx must be a hex string")
    cleaned = raw_hex.strip().lower()
    if len(cleaned) > 2 * max_bytes:
        raise SignetError(
            f"raw tx hex is {len(cleaned)} characters, over "
            f"twice the {max_bytes}-byte cap; refusing it "
            "undecoded")
    if len(cleaned) % 2 or any(c not in "0123456789abcdef"
                                for c in cleaned):
        raise SignetError("raw tx is not valid hex")
    return cleaned


def parse_raw_tx(raw_hex):
    """Parse a raw transaction (legacy or SegWit) locally.

    Returns version/locktime, inputs (txid, vout, sequence,
    is_coinbase), outputs (value, scriptpubkey hex), the txid
    recomputed from the stripped serialization, and size/sha256
    of the full bytes. Witness contents are skipped, not judged:
    inclusion + contents are what is being bound here, signature
    validity is the chain's (and the broadcast validators').
    """
    cleaned = _cleaned_raw_hex(raw_hex, MAX_RAW_TX_BYTES)
    if not cleaned:
        raise SignetError("raw tx is not valid hex")
    raw = bytes.fromhex(cleaned)
    if len(raw) > MAX_RAW_TX_BYTES:
        raise SignetError(
            f"raw tx is {len(raw)} bytes, over the "
            f"{MAX_RAW_TX_BYTES}-byte cap for a Phase 1 lock/spend")
    reader = _Reader(raw)
    version = reader.u32("version")
    if version >= 0x80000000:  # JSON reports the signed reading
        version -= 0x100000000
    segwit = raw[4:5] == b"\x00"
    if segwit:
        flag = reader.take(2, "segwit marker/flag")[1]
        if flag != 1:
            raise SignetError(f"unknown segwit flag {flag}")
    vin_start = reader.pos
    vin_count = reader.varint("input count")
    if not 1 <= vin_count <= 100_000:
        raise SignetError(f"raw tx has {vin_count} inputs")
    vins = []
    for _ in range(vin_count):
        prev_txid = reader.take(32, "prev txid")[::-1].hex()
        prev_vout = reader.u32("prev vout")
        reader.varbytes("scriptSig")
        sequence = reader.u32("sequence")
        vins.append({
            "txid": prev_txid, "vout": prev_vout,
            "sequence": sequence,
            "is_coinbase": prev_txid == "00" * 32
            and prev_vout == 0xFFFFFFFF})
    vout_count = reader.varint("output count")
    if not 1 <= vout_count <= 100_000:
        raise SignetError(f"raw tx has {vout_count} outputs")
    vouts = []
    for _ in range(vout_count):
        value = reader.u64("output value")
        if value > MAX_MONEY_SATS:
            raise SignetError(
                f"raw tx output holds {value} sats, over the "
                "21M BTC money cap")
        script = reader.varbytes("output script")
        vouts.append({"value": value, "scriptpubkey": script.hex()})
    vin_vout_end = reader.pos
    if segwit:
        for _ in range(vin_count):
            for _ in range(reader.varint("witness item count")):
                reader.varbytes("witness item")
    locktime = reader.u32("locktime")
    if reader.pos != len(raw):
        raise SignetError("raw tx has trailing bytes after locktime")
    stripped = raw[:4] + raw[vin_start:vin_vout_end] + raw[-4:]
    return {
        "txid": _dsha256(stripped)[::-1].hex(),
        "version": version, "locktime": locktime,
        "vin": vins, "vout": vouts,
        "size_bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def _base58check_encode(payload):
    alphabet = ("123456789ABCDEFGHJKLMNPQRSTUVWXYZ"
                "abcdefghijkmnopqrstuvwxyz")
    checked = payload + _dsha256(payload)[:4]
    number = int.from_bytes(checked, "big")
    encoded = ""
    while number:
        number, remainder = divmod(number, 58)
        encoded = alphabet[remainder] + encoded
    pad = len(checked) - len(checked.lstrip(b"\x00"))
    return "1" * pad + encoded


def _script_type_and_address(script):
    """(mempool scriptpubkey_type, Signet address or None).

    Derived from the script bytes alone, so an API claim about
    either can be checked. Address is None where this module
    cannot derive one (OP_RETURN, bare multisig, P2PK): a JSON
    address claim for such a script is unverifiable here and
    ``verify_raw_tx_matches`` refuses it rather than trusting it.
    """
    if script[:1] == b"\x6a":
        return "op_return", None
    if len(script) == 25 and script[:3] == b"\x76\xa9\x14" \
            and script[23:] == b"\x88\xac":
        # Signet/testnet P2PKH prefix 0x6f.
        return "p2pkh", _base58check_encode(b"\x6f" + script[3:23])
    if len(script) == 23 and script[:2] == b"\xa9\x14" \
            and script[22:] == b"\x87":
        # Signet/testnet P2SH prefix 0xc4.
        return "p2sh", _base58check_encode(b"\xc4" + script[2:22])
    if len(script) in (35, 67) and script[-1:] == b"\xac" \
            and script[0] == len(script) - 2:
        return "p2pk", None
    try:
        address = address_for_script(script)
    except SignetError:
        # SegWit is judged before bare multisig: until
        # 2026-12-18 any script ending 0xae read as multisig,
        # so the 1-in-256 P2TR/P2WSH/P2WPKH programs whose last
        # byte is 0xae derived no address and a genuine lock
        # was refused as a multisig claiming a vault address
        # (reproduced, all three shapes).
        if len(script) >= 1 and script[-1:] == b"\xae":
            return "multisig", None
        return None, None
    version, program = decode_signet_address(address)
    script_type = {(0, 20): "v0_p2wpkh", (0, 32): "v0_p2wsh",
                   (1, 32): "v1_p2tr"}.get((version, len(program)))
    return script_type, address


def verify_raw_tx_matches(tx, raw_hex):
    """Require API tx JSON to match the raw transaction bytes.

    Every field a ``verify_*_tx`` consumer reads must be present
    in the JSON and equal to the parsed raw value; an omitted or
    differing field refuses, because a field the API can omit or
    invent is a field the ledger would be trusting. ``prevout``
    is the one exception: it is not in the spending transaction,
    so it stays an API assertion checked against the (raw-bound)
    lock evidence by the spend verifiers. Returns the binding
    record stored in evidence as ``raw_tx``.
    """
    if not isinstance(tx, dict) or not _is_txid(tx.get("txid")):
        raise SignetError("transaction payload has no valid txid")
    parsed = parse_raw_tx(raw_hex)
    if parsed["txid"] != tx["txid"].lower():
        raise SignetError(
            f"raw tx hashes to {parsed['txid']}, not the JSON "
            f"txid {tx['txid'].lower()}; the API served contents "
            "for a different transaction, refusing")
    for field in ("version", "locktime"):
        # _is_int first: JSON equality is not type equality,
        # so version: true matched raw version 1 and
        # locktime: false matched raw locktime 0 until
        # 2026-12-15 (reproduced), as vout: true / a float
        # value did below.
        if not _is_int(tx.get(field)) or tx[field] != parsed[field]:
            raise SignetError(
                f"JSON {field} is {tx.get(field)!r}, raw tx says "
                f"{parsed[field]}; refusing unbound contents")
    vins = tx.get("vin")
    if not isinstance(vins, list) or len(vins) != len(parsed["vin"]):
        raise SignetError(
            "JSON vin does not match the raw tx input count; "
            "refusing unbound contents")
    for index, (claimed, actual) in enumerate(zip(vins, parsed["vin"])):
        claimed = claimed if isinstance(claimed, dict) else {}
        for field in ("txid", "vout", "sequence"):
            value = claimed.get(field)
            if isinstance(value, str):
                value = value.lower()
            if field != "txid" and not _is_int(value):
                value = None
            if value != actual[field]:
                raise SignetError(
                    f"JSON vin[{index}].{field} is "
                    f"{claimed.get(field)!r}, raw tx says "
                    f"{actual[field]!r}; refusing unbound contents")
        if "is_coinbase" in claimed and \
                claimed["is_coinbase"] is not actual["is_coinbase"]:
            raise SignetError(
                f"JSON vin[{index}].is_coinbase is "
                f"{claimed['is_coinbase']!r}, raw tx says "
                f"{actual['is_coinbase']}; refusing unbound contents")
    vouts = tx.get("vout")
    if not isinstance(vouts, list) or len(vouts) != len(parsed["vout"]):
        raise SignetError(
            "JSON vout does not match the raw tx output count; "
            "refusing unbound contents")
    for index, (claimed, actual) in enumerate(
            zip(vouts, parsed["vout"])):
        claimed = claimed if isinstance(claimed, dict) else {}
        if not _is_int(claimed.get("value")) or \
                claimed["value"] != actual["value"]:
            raise SignetError(
                f"JSON vout[{index}].value is "
                f"{claimed.get('value')!r}, raw tx says "
                f"{actual['value']}; refusing unbound contents")
        script_hex = claimed.get("scriptpubkey")
        if not isinstance(script_hex, str) or \
                script_hex.lower() != actual["scriptpubkey"]:
            raise SignetError(
                f"JSON vout[{index}].scriptpubkey does not match "
                "the raw tx script; refusing unbound contents")
        script_type, address = _script_type_and_address(
            bytes.fromhex(actual["scriptpubkey"]))
        claimed_address = claimed.get("scriptpubkey_address")
        if address is not None and claimed_address != address:
            raise SignetError(
                f"JSON vout[{index}] address is "
                f"{claimed_address!r}, raw script pays {address}; "
                "refusing unbound contents")
        if address is None and claimed_address is not None:
            raise SignetError(
                f"JSON vout[{index}] claims address "
                f"{claimed_address!r} for a script whose address "
                "cannot be derived here; refusing to trust it")
        claimed_type = claimed.get("scriptpubkey_type")
        if script_type is not None and claimed_type != script_type:
            raise SignetError(
                f"JSON vout[{index}] type is {claimed_type!r}, "
                f"raw script is {script_type}; refusing unbound "
                "contents")
        if script_type is None and claimed_type not in (None, "unknown"):
            raise SignetError(
                f"JSON vout[{index}] claims type {claimed_type!r} "
                "for a script of no derivable type; refusing to "
                "trust it")
    return {
        "txid": parsed["txid"],
        "size_bytes": parsed["size_bytes"],
        "sha256": parsed["sha256"],
        "contents_verified": True,
    }


def _tagged_hash(tag, msg):
    tag_hash = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(tag_hash + tag_hash + msg).digest()


def release_sighash(raw_stripped_parts, locked_sats, vault_script):
    """BIP 341 key-path sighash (SIGHASH_DEFAULT) for input 0.

    ``raw_stripped_parts`` is (version, prev_txid_le, prev_vout,
    sequence, output_value, output_script, locktime) as parsed from
    the raw transaction, so the sighash commits to exactly the bytes
    that would be broadcast — not to a reconstruction of them.
    """
    (version, prev_txid_le, prev_vout, sequence,
     output_value, output_script, locktime) = raw_stripped_parts
    return vault_spend_sighash(
        version, prev_txid_le, prev_vout, sequence,
        [(output_value, output_script)], locktime, locked_sats,
        vault_script)


def vault_spend_sighash(version, prev_txid_le, prev_vout, sequence,
                        outputs, locktime, locked_sats, vault_script):
    """BIP 341 key-path sighash for a 1-input vault spend with any
    output count (release/refund have one; a seizure has several).
    ``outputs`` is [(value_sats, script_pubkey), ...] as parsed
    from the raw transaction."""
    sha = lambda b: hashlib.sha256(b).digest()  # noqa: E731
    prevouts = prev_txid_le + prev_vout.to_bytes(4, "little")
    amounts = locked_sats.to_bytes(8, "little")
    scriptpubkeys = bytes([len(vault_script)]) + vault_script
    sequences = sequence.to_bytes(4, "little")
    outputs = b"".join(
        value.to_bytes(8, "little") + bytes([len(script)]) + script
        for value, script in outputs)
    msg = (
        b"\x00"                                  # epoch
        b"\x00"                                  # hash_type DEFAULT
        + version.to_bytes(4, "little")
        + locktime.to_bytes(4, "little")
        + sha(prevouts) + sha(amounts) + sha(scriptpubkeys)
        + sha(sequences) + sha(outputs)
        + b"\x00"                                # spend_type: key path
        + (0).to_bytes(4, "little"))             # input_index
    return _tagged_hash("TapSighash", msg)


def _validate_raw_vault_spend(raw_hex, lock_txid, lock_vout_index,
                              vault_address, locked_sats, user_address,
                              expected_release_sats, max_onchain_fee_sats,
                              schnorr_verifier=None, kind="release",
                              expected_sequence=0xFFFFFFFF,
                              expected_locktime=0):
    """Parse + fully check a signed Taproot vault spend, offline.

    ``kind`` is "release" (cooperative, locktime 0, sequence MAX,
    nominal = lock minus redeem fee) or "refund" (timelocked,
    sequence 0xFFFFFFFE, nominal = full lock).

    Returns the broadcast evidence dict (``broadcast: False``).
    Raises SignetError on any mismatch; nothing is sent then. When
    ``schnorr_verifier(pubkey_xonly, sig, msg)`` is given, the
    witness signature must verify against the vault address's
    Taproot output key over the BIP 341 sighash — broadcast
    requires it (fail-closed), a dry run should pass it too.
    """
    _require_lock_reference(lock_txid, lock_vout_index, locked_sats)
    if not _is_int(expected_release_sats) or not (
            0 < expected_release_sats <= locked_sats):
        raise SignetError(
            f"expected {kind} must be positive and no more than the lock")
    _require_fee_cap(max_onchain_fee_sats)
    vault_version, vault_program = decode_signet_address(vault_address)
    if vault_version != 1:
        raise SignetError(
            f"raw {kind} broadcast covers the Taproot (v1) vault only; "
            "the WP2b P2WSH release is broadcast_p2wsh_release_tx")
    _require_payout_address(user_address, "user",
                            vault_address, "vault")
    user_script = script_pubkey_for_address(user_address)
    cleaned = _cleaned_raw_hex(raw_hex, 10_000)
    raw = bytes.fromhex(cleaned)
    if not 0 < len(raw) <= 10_000:
        raise SignetError(f"raw tx is {len(raw)} bytes; a {kind} is ~162")

    reader = _Reader(raw)
    version = reader.u32("version")
    if version != 2:
        raise SignetError(f"{kind} version is {version}, release.rs builds 2")
    if reader.take(2, "segwit marker/flag") != b"\x00\x01":
        raise SignetError(f"{kind} is not a SegWit transaction")
    vin_start = reader.pos
    if reader.varint("input count") != 1:
        raise SignetError(f"{kind} must have exactly one input (the vault UTXO)")
    prev_txid_le = reader.take(32, "prev txid")
    prev_vout = reader.u32("prev vout")
    if prev_txid_le[::-1].hex() != lock_txid.lower() or \
            prev_vout != lock_vout_index:
        raise SignetError(
            f"{kind} spends {prev_txid_le[::-1].hex()}:{prev_vout}, "
            f"not this vault's lock UTXO {lock_txid}:{lock_vout_index}")
    if reader.varbytes("scriptSig"):
        raise SignetError(f"{kind} scriptSig must be empty (SegWit spend)")
    sequence = reader.u32("sequence")
    if sequence != expected_sequence:
        raise SignetError(
            f"{kind} sequence is {sequence:#010x}, not "
            f"{expected_sequence:#010x}; release.rs builds "
            + ("Sequence::MAX (no RBF replacement of a broadcast "
               "release)" if kind == "release" else
               "0xFFFFFFFE (locktime enabled, no RBF signal)"))
    if reader.varint("output count") != 1:
        raise SignetError(f"{kind} must have exactly one output (no change)")
    paid = reader.u64("output value")
    output_script = reader.varbytes("output script")
    vin_vout_end = reader.pos
    if output_script != user_script:
        raise SignetError(
            f"{kind} output script does not pay the user address "
            f"{user_address}")
    if paid <= 0 or paid > expected_release_sats:
        raise SignetError(
            f"{kind} pays {paid} sats, outside 1..{expected_release_sats} "
            "(above the nominal amount pays out more than agreed)")
    if paid < MIN_VAULT_OUTPUT_SATS:
        raise SignetError(
            f"{kind} pays {paid} sats, below the "
            f"{MIN_VAULT_OUTPUT_SATS}-sat dust floor; the output "
            "would be non-standard to relay (lower the fee rate "
            "or the vault is too small to exit)")
    onchain_fee = expected_release_sats - paid
    if onchain_fee > max_onchain_fee_sats:
        raise SignetError(
            f"on-chain fee {onchain_fee} sats exceeds the cap "
            f"{max_onchain_fee_sats} sats; the user would be short-changed")
    if reader.varint("witness item count") != 1:
        raise SignetError(
            "Taproot key-path witness must be exactly one signature item")
    signature = reader.varbytes("witness signature")
    if len(signature) != 64:
        raise SignetError(
            f"witness signature is {len(signature)} bytes, not a 64-byte "
            "Schnorr signature (unsigned or wrong shape)")
    locktime = reader.u32("locktime")
    if locktime != expected_locktime:
        raise SignetError(
            f"{kind} locktime is {locktime}, not {expected_locktime}; "
            + ("release.rs builds ZERO" if kind == "release" else
               "the refund must carry exactly the agreed timelock"))
    if reader.pos != len(raw):
        raise SignetError("raw tx has trailing bytes after locktime")

    stripped = (raw[:4] + raw[vin_start:vin_vout_end]
                + raw[-4:])
    txid = hashlib.sha256(hashlib.sha256(stripped).digest()) \
        .digest()[::-1].hex()
    weight = 3 * len(stripped) + len(raw)
    vsize = (weight + 3) // 4

    signature_verified = False
    if schnorr_verifier is not None:
        sighash = release_sighash(
            (version, prev_txid_le, prev_vout, sequence, paid,
             output_script, locktime),
            locked_sats, script_pubkey_for_address(vault_address))
        if not schnorr_verifier(vault_program, signature, sighash):
            raise SignetError(
                "witness signature does not verify against the vault "
                "Taproot output key over the BIP 341 sighash; refusing "
                "to broadcast an invalid spend")
        signature_verified = True

    return {
        "kind": kind,
        "locktime_unix": locktime,
        "txid": txid,
        "lock_txid": lock_txid.lower(),
        "lock_vout_index": lock_vout_index,
        "vault_address": vault_address,
        "user_address": user_address,
        "locked_sats": locked_sats,
        "expected_release_sats": expected_release_sats,
        "paid_sats": paid,
        "redeem_fee_sats": locked_sats - expected_release_sats,
        "onchain_fee_sats": onchain_fee,
        "miner_fee_sats": locked_sats - paid,
        "vsize": vsize,
        "signature_verified": signature_verified,
        "broadcast": False,
        "source": "local-raw-tx-validation",
    }


def validate_raw_release_tx(raw_hex, lock_txid, lock_vout_index,
                            vault_address, locked_sats, user_address,
                            expected_release_sats, max_onchain_fee_sats,
                            schnorr_verifier=None):
    """Validate a cooperative release (locktime 0, sequence MAX)."""
    return _validate_raw_vault_spend(
        raw_hex, lock_txid, lock_vout_index, vault_address,
        locked_sats, user_address, expected_release_sats,
        max_onchain_fee_sats, schnorr_verifier=schnorr_verifier,
        kind="release")


def validate_raw_refund_tx(raw_hex, lock_txid, lock_vout_index,
                           vault_address, locked_sats, user_address,
                           expected_locktime_unix, max_onchain_fee_sats,
                           schnorr_verifier=None):
    """Validate a pre-signed timelocked refund, offline (R3).

    The refund returns the FULL lock to the user (no redeem fee)
    minus at most ``max_onchain_fee_sats``, at exactly
    ``expected_locktime_unix`` with sequence 0xFFFFFFFE. The
    locktime must be timestamp-form; whether it is still in the
    future is the caller's check — validating at signing time
    wants a future locktime, validating before broadcast after
    maturity wants a past one, so this function takes no clock.
    """
    if not _is_int(expected_locktime_unix) or \
            expected_locktime_unix < MIN_TIMESTAMP_LOCKTIME:
        raise SignetError(
            "refund locktime must be a Unix timestamp "
            f"(>= {MIN_TIMESTAMP_LOCKTIME}), not "
            f"{expected_locktime_unix!r}; a height-form or zero "
            "locktime would not timelock the refund")
    return _validate_raw_vault_spend(
        raw_hex, lock_txid, lock_vout_index, vault_address,
        locked_sats, user_address, locked_sats,
        max_onchain_fee_sats, schnorr_verifier=schnorr_verifier,
        kind="refund", expected_sequence=REFUND_SEQUENCE,
        expected_locktime=expected_locktime_unix)


# ------------------------------------------- WP2b P2WSH release
#
# The P2WSH backing-gap variant (keys hidden behind a hash until
# the spend) signs via ``mirror-vault p2wsh-release-sign``, but
# until 2026-12-15 nothing here could judge or broadcast that
# witness: ``_validate_raw_vault_spend`` refuses v0 vaults by
# name, so the WP2b on-Signet acceptance run had no checked
# broadcast path. The validator below is the exact-shape mirror
# for the 2-of-2 ECDSA multisig: witness [dummy, sig, sig,
# script], script OP_2 <33-byte key> <33-byte key> OP_2
# OP_CHECKMULTISIG with BIP 67 key order, SHA-256(script) equal
# to the vault address program, strict-DER low-S SIGHASH_ALL
# signatures, both ECDSA-verified here in pure Python over the
# BIP 143 sighash computed from the raw bytes. No verifier
# callback: unlike the Taproot path (whose Schnorr verifier
# lives in ledger.py), ECDSA verification needs nothing outside
# this file, so it is unconditional -- a P2WSH release whose
# signatures were not checked is never broadcast.

_EC_P = int("FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFE"
            "FFFFFC2F", 16)
_EC_N = int("FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8C"
            "D0364141", 16)
_EC_G = (int("79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815"
             "B16F81798", 16),
         int("483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08F"
             "FB10D4B8", 16))


def _ec_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and (y1 + y2) % _EC_P == 0:
        return None
    # Extended-Euclid inverse, same value as Fermat's
    # pow(x, _EC_P - 2, _EC_P) at ~1/200 the measured cost
    # (2026-12-18); verification only, no constant-time claim
    # (see ledger._point_add).
    if p1 == p2:
        slope = 3 * x1 * x1 * pow(2 * y1, -1, _EC_P) % _EC_P
    else:
        slope = (y2 - y1) * pow(x2 - x1, -1, _EC_P) % _EC_P
    x3 = (slope * slope - x1 - x2) % _EC_P
    return (x3, (slope * (x1 - x3) - y1) % _EC_P)


def _ec_mul(point, scalar):
    result = None
    addend = point
    while scalar:
        if scalar & 1:
            result = _ec_add(result, addend)
        addend = _ec_add(addend, addend)
        scalar >>= 1
    return result


def _parse_compressed_pubkey(raw, label):
    """A 33-byte compressed secp256k1 point, on-curve or refused."""
    if len(raw) != 33 or raw[0] not in (0x02, 0x03):
        raise SignetError(
            f"{label} is not a 33-byte compressed public key")
    x = int.from_bytes(raw[1:], "big")
    if x >= _EC_P:
        raise SignetError(f"{label} x-coordinate is outside the field")
    y_sq = (pow(x, 3, _EC_P) + 7) % _EC_P
    y = pow(y_sq, (_EC_P + 1) // 4, _EC_P)
    if y * y % _EC_P != y_sq:
        raise SignetError(f"{label} is not a secp256k1 point")
    if (y & 1) != (raw[0] & 1):
        y = _EC_P - y
    return (x, y)


def _parse_der_signature(raw, label):
    """Strict BIP 66 DER (r, s), low-S, or refused.

    ``raw`` excludes the trailing sighash byte. Non-canonical
    encodings and high-S are consensus/policy failures at relay,
    so they are refused here instead of broadcast to die.
    """
    if len(raw) < 8 or raw[0] != 0x30 or raw[1] != len(raw) - 2:
        raise SignetError(f"{label} is not a strict-DER signature")
    pos = 2
    values = []
    for _ in range(2):
        if pos + 2 > len(raw) or raw[pos] != 0x02:
            raise SignetError(f"{label} is not a strict-DER signature")
        size = raw[pos + 1]
        chunk = raw[pos + 2:pos + 2 + size]
        if size == 0 or len(chunk) != size:
            raise SignetError(f"{label} is not a strict-DER signature")
        if chunk[0] & 0x80:
            raise SignetError(
                f"{label} has a negative DER integer (BIP 66)")
        if size > 1 and chunk[0] == 0 and not chunk[1] & 0x80:
            raise SignetError(
                f"{label} has a non-minimal DER integer (BIP 66)")
        values.append(int.from_bytes(chunk, "big"))
        pos += 2 + size
    if pos != len(raw):
        raise SignetError(f"{label} has trailing DER bytes")
    r, s = values
    if not 1 <= r < _EC_N or not 1 <= s < _EC_N:
        raise SignetError(f"{label} r/s outside 1..n-1")
    if s > _EC_N // 2:
        raise SignetError(
            f"{label} is high-S; standardness requires low-S")
    return r, s


def _ecdsa_verify(point, r, s, sighash):
    z = int.from_bytes(sighash, "big")
    w = pow(s, -1, _EC_N)  # s in 1..n-1, judged at parse
    result = _ec_add(_ec_mul(_EC_G, z * w % _EC_N),
                     _ec_mul(point, r * w % _EC_N))
    return result is not None and result[0] % _EC_N == r


def p2wsh_release_sighash(version, prev_txid_le, prev_vout, sequence,
                          paid, output_script, locktime, locked_sats,
                          witness_script, extra_outputs=()):
    """BIP 143 SIGHASH_ALL for the 1-in P2WSH release.

    ``extra_outputs`` is an iterable of ``(value, script)``
    pairs appended after the main output in hashOutputs --
    the WP2c clawback's CPFP anchor rides there.
    """
    dsha = lambda b: hashlib.sha256(  # noqa: E731
        hashlib.sha256(b).digest()).digest()
    outpoint = prev_txid_le + prev_vout.to_bytes(4, "little")
    output = (paid.to_bytes(8, "little")
              + bytes([len(output_script)]) + output_script)
    for value, script in extra_outputs:
        output += (value.to_bytes(8, "little")
                   + bytes([len(script)]) + script)
    preimage = (
        version.to_bytes(4, "little")
        + dsha(outpoint)
        + dsha(sequence.to_bytes(4, "little"))
        + outpoint
        + bytes([len(witness_script)]) + witness_script
        + locked_sats.to_bytes(8, "little")
        + sequence.to_bytes(4, "little")
        + dsha(output)
        + locktime.to_bytes(4, "little")
        + (1).to_bytes(4, "little"))  # SIGHASH_ALL
    return dsha(preimage)


def validate_raw_p2wsh_release_tx(
        raw_hex, lock_txid, lock_vout_index, vault_address,
        locked_sats, user_address, expected_release_sats,
        max_onchain_fee_sats, expected_pubkeys=None):
    """Parse + fully check a signed WP2b P2WSH release, offline.

    Exact ``p2wsh-release-sign`` shape: version 2, locktime 0,
    sequence MAX, 1-in/1-out, empty scriptSig, witness exactly
    [empty dummy, sig, sig, 2-of-2 witness script]. The script
    must hash to the vault address, carry two distinct BIP
    67-ordered compressed keys (equal to ``expected_pubkeys``
    -- two 33-byte hex strings, any order -- when the caller
    names the vault's user/HP keys), and both signatures must
    ECDSA-verify against those keys in script order over the
    BIP 143 sighash. Amount decomposes exactly under the fee
    cap, same accounting as the Taproot release.
    """
    _require_lock_reference(lock_txid, lock_vout_index, locked_sats)
    if not _is_int(expected_release_sats) or not (
            0 < expected_release_sats <= locked_sats):
        raise SignetError(
            "expected release must be positive and no more than "
            "the lock")
    _require_fee_cap(max_onchain_fee_sats)
    vault_version, vault_program = decode_signet_address(vault_address)
    if vault_version != 0 or len(vault_program) != 32:
        raise SignetError(
            "P2WSH release covers the v0_p2wsh vault only; the "
            "Taproot release is validate_raw_release_tx")
    _require_payout_address(user_address, "user",
                            vault_address, "vault")
    user_script = script_pubkey_for_address(user_address)
    cleaned = _cleaned_raw_hex(raw_hex, 10_000)
    raw = bytes.fromhex(cleaned)
    if not 0 < len(raw) <= 10_000:
        raise SignetError(f"raw tx is {len(raw)} bytes; a release "
                          "is ~260")

    reader = _Reader(raw)
    version = reader.u32("version")
    if version != 2:
        raise SignetError(
            f"release version is {version}, p2wsh.rs builds 2")
    if reader.take(2, "segwit marker/flag") != b"\x00\x01":
        raise SignetError("release is not a SegWit transaction")
    vin_start = reader.pos
    if reader.varint("input count") != 1:
        raise SignetError(
            "release must have exactly one input (the vault UTXO)")
    prev_txid_le = reader.take(32, "prev txid")
    prev_vout = reader.u32("prev vout")
    if prev_txid_le[::-1].hex() != lock_txid.lower() or \
            prev_vout != lock_vout_index:
        raise SignetError(
            f"release spends {prev_txid_le[::-1].hex()}:{prev_vout}, "
            f"not this vault's lock UTXO "
            f"{lock_txid}:{lock_vout_index}")
    if reader.varbytes("scriptSig"):
        raise SignetError("release scriptSig must be empty "
                          "(SegWit spend)")
    sequence = reader.u32("sequence")
    if sequence != 0xFFFFFFFF:
        raise SignetError(
            f"release sequence is {sequence:#010x}, not 0xffffffff; "
            "p2wsh.rs builds Sequence::MAX (no RBF replacement of "
            "a broadcast release)")
    if reader.varint("output count") != 1:
        raise SignetError("release must have exactly one output "
                          "(no change)")
    paid = reader.u64("output value")
    output_script = reader.varbytes("output script")
    vin_vout_end = reader.pos
    if output_script != user_script:
        raise SignetError(
            f"release output script does not pay the user address "
            f"{user_address}")
    if paid <= 0 or paid > expected_release_sats:
        raise SignetError(
            f"release pays {paid} sats, outside "
            f"1..{expected_release_sats} (above the nominal amount "
            "pays out more than agreed)")
    if paid < MIN_VAULT_OUTPUT_SATS:
        raise SignetError(
            f"release pays {paid} sats, below the "
            f"{MIN_VAULT_OUTPUT_SATS}-sat dust floor; the output "
            "would be non-standard to relay")
    onchain_fee = expected_release_sats - paid
    if onchain_fee > max_onchain_fee_sats:
        raise SignetError(
            f"on-chain fee {onchain_fee} sats exceeds the cap "
            f"{max_onchain_fee_sats} sats; the user would be "
            "short-changed")
    witness = [reader.varbytes("witness item")
               for _ in range(reader.varint("witness item count"))]
    locktime = reader.u32("locktime")
    if locktime != 0:
        raise SignetError(
            f"release locktime is {locktime}, not 0; p2wsh.rs "
            "builds ZERO")
    if reader.pos != len(raw):
        raise SignetError("raw tx has trailing bytes after locktime")
    if len(witness) != 4:
        raise SignetError(
            "P2WSH 2-of-2 witness must be exactly [dummy, sig, "
            f"sig, script], got {len(witness)} items")
    dummy, sig_a, sig_b, script = witness
    if dummy:
        raise SignetError(
            "P2WSH witness dummy (CHECKMULTISIG off-by-one) must "
            "be empty")
    if len(script) != 71 or script[0] != 0x52 or script[1] != 0x21 \
            or script[35] != 0x21 or script[69] != 0x52 \
            or script[70] != 0xAE:
        raise SignetError(
            "witness script is not OP_2 <key> <key> OP_2 "
            "OP_CHECKMULTISIG")
    key_a, key_b = script[2:35], script[36:69]
    if key_a >= key_b:
        raise SignetError(
            "witness script keys are not distinct BIP 67-ordered "
            "compressed keys")
    if hashlib.sha256(script).digest() != vault_program:
        raise SignetError(
            "witness script does not hash to the vault address; "
            "this spend does not open this vault")
    if expected_pubkeys is not None:
        try:
            named = sorted(bytes.fromhex(k) for k in expected_pubkeys)
        except (TypeError, ValueError) as exc:
            raise SignetError(
                "expected_pubkeys must be two 33-byte hex keys") \
                from exc
        if named != [key_a, key_b]:
            raise SignetError(
                "witness script keys are not the vault's named "
                "user/HP keys")
    sighash = p2wsh_release_sighash(
        version, prev_txid_le, prev_vout, sequence, paid,
        output_script, locktime, locked_sats, script)
    for label, key, sig in (("first", key_a, sig_a),
                            ("second", key_b, sig_b)):
        if not sig or sig[-1] != 0x01:
            raise SignetError(
                f"{label} witness signature lacks SIGHASH_ALL")
        r, s = _parse_der_signature(sig[:-1], f"{label} signature")
        point = _parse_compressed_pubkey(key, f"{label} script key")
        if not _ecdsa_verify(point, r, s, sighash):
            raise SignetError(
                f"{label} witness signature does not ECDSA-verify "
                "against its script key over the BIP 143 sighash; "
                "refusing to broadcast an invalid spend")

    stripped = raw[:4] + raw[vin_start:vin_vout_end] + raw[-4:]
    txid = hashlib.sha256(hashlib.sha256(stripped).digest()) \
        .digest()[::-1].hex()
    weight = 3 * len(stripped) + len(raw)
    return {
        "kind": "p2wsh_release",
        "locktime_unix": locktime,
        "txid": txid,
        "lock_txid": lock_txid.lower(),
        "lock_vout_index": lock_vout_index,
        "vault_address": vault_address,
        "user_address": user_address,
        "locked_sats": locked_sats,
        "expected_release_sats": expected_release_sats,
        "paid_sats": paid,
        "redeem_fee_sats": locked_sats - expected_release_sats,
        "onchain_fee_sats": onchain_fee,
        "miner_fee_sats": locked_sats - paid,
        "vsize": (weight + 3) // 4,
        "witness_script_sha256": vault_program.hex(),
        "script_pubkeys": [key_a.hex(), key_b.hex()],
        "signature_verified": True,
        "broadcast": False,
        "source": "local-raw-tx-validation",
    }


def broadcast_p2wsh_release_tx(
        raw_hex, lock_txid, lock_vout_index, vault_address,
        locked_sats, user_address, expected_release_sats,
        max_onchain_fee_sats, expected_pubkeys=None, opener=None,
        api_base=SIGNET_API_BASE):
    """Validate, then POST the WP2b P2WSH release to Signet.

    Fail-closed like the Taproot broadcast, except the ECDSA
    check is unconditional inside the validator (no verifier
    callback to forget). A non-Signet base is refused before
    any network call; the API must echo exactly the locally
    computed txid.
    """
    _check_signet_api_base(api_base)
    evidence = validate_raw_p2wsh_release_tx(
        raw_hex, lock_txid, lock_vout_index, vault_address,
        locked_sats, user_address, expected_release_sats,
        max_onchain_fee_sats, expected_pubkeys=expected_pubkeys)
    return _post_broadcast(evidence, raw_hex, opener, api_base)


def _parse_staging_script(script):
    """Parse the WP2c staging witness script, exactly.

    ``OP_IF <delay> OP_CHECKSEQUENCEVERIFY OP_DROP OP_2 <pk1>
    <pk2> OP_2 OP_CHECKMULTISIG OP_ELSE <recovery_pk>
    OP_CHECKSIG OP_ENDIF`` -- the shape ``clawback.rs`` builds,
    delay minimally pushed (``OP_1``..``OP_16`` or a
    length-prefixed little-endian sign-magnitude number, BIP
    112 minimal encoding; a non-minimal push is refused even
    though some nodes would relay it, because it is not the
    script the presign step committed to). Returns
    ``(delay_blocks, key_a, key_b, recovery_key)``.
    """
    def refuse():
        raise SignetError(
            "witness script is not the WP2c staging script "
            "(OP_IF <delay> OP_CHECKSEQUENCEVERIFY OP_DROP "
            "OP_2 <key> <key> OP_2 OP_CHECKMULTISIG OP_ELSE "
            "<recovery key> OP_CHECKSIG OP_ENDIF)")

    if len(script) < 2 or script[0] != 0x63:  # OP_IF
        refuse()
    push = script[1]
    if 0x51 <= push <= 0x60:  # OP_1..OP_16
        delay = push - 0x50
        rest = script[2:]
    elif 1 <= push <= 4 and len(script) >= 2 + push:
        raw = script[2:2 + push]
        # Sign-magnitude little-endian; the top bit is the
        # sign, so a delay never carries it -- a set sign bit
        # with a zero tail byte is the minimal encoding of a
        # value whose magnitude needs that byte.
        if raw[-1] & 0x7F == 0 and push > 1 and not raw[-2] & 0x80:
            refuse()  # non-minimal: a shorter push spells it
        if raw[-1] & 0x80:
            refuse()  # negative delay
        delay = int.from_bytes(raw, "little")
        if delay <= 16:
            refuse()  # 1..16 must use OP_1..OP_16
        rest = script[2 + push:]
    else:
        refuse()
    # OP_CHECKSEQUENCEVERIFY OP_DROP OP_2 <33> <33> OP_2
    # OP_CHECKMULTISIG OP_ELSE <33> OP_CHECKSIG OP_ENDIF
    if len(rest) != 2 + 1 + 34 + 34 + 2 + 1 + 34 + 2:
        refuse()
    if rest[0] != 0xB2 or rest[1] != 0x75 or rest[2] != 0x52 \
            or rest[3] != 0x21 or rest[37] != 0x21 \
            or rest[71] != 0x52 or rest[72] != 0xAE \
            or rest[73] != 0x67 or rest[74] != 0x21 \
            or rest[108] != 0xAC or rest[109] != 0x68:
        refuse()
    return delay, rest[4:37], rest[38:71], rest[75:108]


# The WP2c clawback's CPFP anchor value (clawback.rs
# ANCHOR_SATS): the P2WSH dust floor. The anchor script is
# 1-of-3 over the staging script's three keys, so any holder
# can fee-bump a stuck clawback and a griefer cannot burn the
# bump hook.
CLAWBACK_ANCHOR_SATS = 330


def _anchor_script(key_a, key_b, recovery_key):
    keys = sorted([key_a, key_b, recovery_key])
    return (b"\x51" + b"".join(b"\x21" + k for k in keys)
            + b"\x53\xae")


def validate_raw_staging_spend_tx(
        raw_hex, trigger_txid, staging_address, staging_sats,
        destination_address, delay_blocks, path,
        max_onchain_fee_sats, expected_pubkeys=None,
        expected_recovery_pubkey=None):
    """Parse + fully check a presigned WP2c staging spend.

    ``path`` is ``"clawback"`` (recovery key alone, sequence
    MAX, witness [sig, empty selector, staging script], pays
    the recovery address and carries the CPFP anchor output
    -- vout 1, exactly ``CLAWBACK_ANCHOR_SATS`` to the P2WSH
    of the 1-of-3 anchor script over the staging keys) or
    ``"final"`` (the vault 2-of-2,
    sequence exactly ``delay_blocks``, witness [dummy, sig,
    sig, 0x01 selector, staging script], pays the
    destination). The staging script must hash to the staging
    address, carry the named delay, two distinct BIP
    67-ordered vault keys and a recovery key distinct from
    both (equal to ``expected_pubkeys`` /
    ``expected_recovery_pubkey`` when the caller names them),
    and every signature must ECDSA-verify over the BIP 143
    sighash. A final transaction is only *valid* once the
    staging output is ``delay_blocks`` deep -- that is
    consensus timing the node judges, not this offline check;
    broadcasting early is refused by the network, which is
    what makes the clawback window real.
    """
    if path not in ("clawback", "final"):
        raise SignetError(
            f"staging spend path must be clawback or final, "
            f"got {path!r}")
    _require_lock_reference(trigger_txid, 0, staging_sats)
    if not _is_int(delay_blocks) \
            or not 6 <= delay_blocks <= 0xFFFF:
        raise SignetError(
            "delay_blocks must be in 6..65535 (the clawback.rs "
            "floor and the BIP 68 block cap)")
    _require_fee_cap(max_onchain_fee_sats)
    staging_version, staging_program = decode_signet_address(
        staging_address)
    if staging_version != 0 or len(staging_program) != 32:
        raise SignetError(
            "staging address is not the v0_p2wsh staging "
            "output clawback.rs builds")
    _require_payout_address(destination_address, "destination",
                            staging_address, "staging")
    destination_script = script_pubkey_for_address(
        destination_address)
    cleaned = _cleaned_raw_hex(raw_hex, 10_000)
    raw = bytes.fromhex(cleaned)
    if not 0 < len(raw) <= 10_000:
        raise SignetError(f"raw tx is {len(raw)} bytes; a "
                          "staging spend is ~300")

    reader = _Reader(raw)
    version = reader.u32("version")
    if version != 2:
        raise SignetError(
            f"{path} version is {version}, clawback.rs builds "
            "2 (BIP 68 needs it)")
    if reader.take(2, "segwit marker/flag") != b"\x00\x01":
        raise SignetError(f"{path} is not a SegWit transaction")
    vin_start = reader.pos
    if reader.varint("input count") != 1:
        raise SignetError(
            f"{path} must have exactly one input (the "
            "staging UTXO)")
    prev_txid_le = reader.take(32, "prev txid")
    prev_vout = reader.u32("prev vout")
    if prev_txid_le[::-1].hex() != trigger_txid.lower() \
            or prev_vout != 0:
        raise SignetError(
            f"{path} spends {prev_txid_le[::-1].hex()}:"
            f"{prev_vout}, not the trigger's staging output "
            f"{trigger_txid}:0")
    if reader.varbytes("scriptSig"):
        raise SignetError(
            f"{path} scriptSig must be empty (SegWit spend)")
    sequence = reader.u32("sequence")
    expected_sequence = 0xFFFFFFFF if path == "clawback" \
        else delay_blocks
    if sequence != expected_sequence:
        raise SignetError(
            f"{path} sequence is {sequence:#010x}, not "
            f"{expected_sequence:#010x}; "
            + ("the clawback path has no timelock"
               if path == "clawback" else
               "the final path's BIP 68 delay is the "
               "clawback window"))
    expected_outputs = 2 if path == "clawback" else 1
    if reader.varint("output count") != expected_outputs:
        raise SignetError(
            f"{path} must have exactly {expected_outputs} "
            "output(s) ("
            + ("recovery payout plus CPFP anchor, no change"
               if path == "clawback" else "no change")
            + ")")
    paid = reader.u64("output value")
    output_script = reader.varbytes("output script")
    anchor_sats = 0
    anchor_script_pubkey = None
    if path == "clawback":
        anchor_sats = reader.u64("anchor output value")
        anchor_script_pubkey = reader.varbytes(
            "anchor output script")
    vin_vout_end = reader.pos
    if output_script != destination_script:
        raise SignetError(
            f"{path} output script does not pay the "
            f"{'recovery' if path == 'clawback' else 'destination'}"
            f" address {destination_address}")
    if paid <= 0 or paid + anchor_sats > staging_sats:
        raise SignetError(
            f"{path} pays {paid} sats"
            + (f" plus a {anchor_sats}-sat anchor"
               if path == "clawback" else "")
            + f", outside 1..{staging_sats} (above the "
            "staging amount pays out more than was staged)")
    if paid < MIN_VAULT_OUTPUT_SATS:
        raise SignetError(
            f"{path} pays {paid} sats, below the "
            f"{MIN_VAULT_OUTPUT_SATS}-sat dust floor; the "
            "output would be non-standard to relay")
    # The anchor is not a fee: it returns to whoever bumps
    # the clawback (or sits as a 1-of-3 UTXO), so the fee cap
    # judges only what miners keep.
    onchain_fee = staging_sats - paid - anchor_sats
    if onchain_fee > max_onchain_fee_sats:
        raise SignetError(
            f"on-chain fee {onchain_fee} sats exceeds the "
            f"cap {max_onchain_fee_sats} sats")
    witness = [reader.varbytes("witness item")
               for _ in range(reader.varint("witness item count"))]
    locktime = reader.u32("locktime")
    if locktime != 0:
        raise SignetError(
            f"{path} locktime is {locktime}, not 0; "
            "clawback.rs builds ZERO")
    if reader.pos != len(raw):
        raise SignetError("raw tx has trailing bytes after locktime")
    if path == "clawback":
        if len(witness) != 3:
            raise SignetError(
                "clawback witness must be exactly [sig, empty "
                f"selector, staging script], got {len(witness)} "
                "items")
        sig_items, selector, script = witness[:1], witness[1], \
            witness[2]
        if selector:
            raise SignetError(
                "clawback branch selector must be empty "
                "(OP_ELSE path); a non-empty selector takes "
                "the delayed final branch")
    else:
        if len(witness) != 5:
            raise SignetError(
                "final witness must be exactly [dummy, sig, "
                "sig, 0x01 selector, staging script], got "
                f"{len(witness)} items")
        if witness[0]:
            raise SignetError(
                "final witness dummy (CHECKMULTISIG "
                "off-by-one) must be empty")
        sig_items, selector, script = witness[1:3], witness[3], \
            witness[4]
        if selector != b"\x01":
            raise SignetError(
                "final branch selector must be exactly 0x01 "
                "(OP_IF path)")
    script_delay, key_a, key_b, recovery_key = \
        _parse_staging_script(script)
    if script_delay != delay_blocks:
        raise SignetError(
            f"staging script delay is {script_delay} blocks, "
            f"not the named {delay_blocks}")
    if key_a >= key_b:
        raise SignetError(
            "staging script vault keys are not distinct BIP "
            "67-ordered compressed keys")
    if recovery_key in (key_a, key_b):
        raise SignetError(
            "staging script recovery key is also a vault "
            "key; the clawback path needs a third holder")
    if path == "clawback":
        if anchor_sats != CLAWBACK_ANCHOR_SATS:
            raise SignetError(
                f"clawback anchor is {anchor_sats} sats, not "
                f"the {CLAWBACK_ANCHOR_SATS}-sat CPFP anchor "
                "clawback.rs builds; a smaller anchor is "
                "non-standard dust and a larger one taxes "
                "every recovery")
        expected_anchor = b"\x00\x20" + hashlib.sha256(
            _anchor_script(key_a, key_b, recovery_key)).digest()
        if anchor_script_pubkey != expected_anchor:
            raise SignetError(
                "clawback anchor output does not pay the "
                "1-of-3 anchor script over the staging keys; "
                "the bump hook must belong to the holders, "
                "not to whoever wrote this transaction")
    if hashlib.sha256(script).digest() != staging_program:
        raise SignetError(
            "staging script does not hash to the staging "
            "address; this spend does not open this staging "
            "output")
    if expected_pubkeys is not None:
        try:
            named = sorted(bytes.fromhex(k)
                           for k in expected_pubkeys)
        except (TypeError, ValueError) as exc:
            raise SignetError(
                "expected_pubkeys must be two 33-byte hex "
                "keys") from exc
        if named != [key_a, key_b]:
            raise SignetError(
                "staging script keys are not the vault's "
                "named user/HP keys")
    if expected_recovery_pubkey is not None:
        try:
            named_recovery = bytes.fromhex(
                expected_recovery_pubkey)
        except (TypeError, ValueError) as exc:
            raise SignetError(
                "expected_recovery_pubkey must be a 33-byte "
                "hex key") from exc
        if named_recovery != recovery_key:
            raise SignetError(
                "staging script recovery key is not the "
                "named recovery key")
    sighash = p2wsh_release_sighash(
        version, prev_txid_le, prev_vout, sequence, paid,
        output_script, locktime, staging_sats, script,
        extra_outputs=[(anchor_sats, anchor_script_pubkey)]
        if path == "clawback" else ())
    signers = [(recovery_key, "recovery")] \
        if path == "clawback" else \
        [(key_a, "first"), (key_b, "second")]
    for (key, label), sig in zip(signers, sig_items):
        if not sig or sig[-1] != 0x01:
            raise SignetError(
                f"{label} witness signature lacks SIGHASH_ALL")
        r, s = _parse_der_signature(sig[:-1],
                                    f"{label} signature")
        point = _parse_compressed_pubkey(key, f"{label} script key")
        if not _ecdsa_verify(point, r, s, sighash):
            raise SignetError(
                f"{label} witness signature does not "
                "ECDSA-verify against its script key over "
                "the BIP 143 sighash; refusing to broadcast "
                "an invalid spend")

    stripped = raw[:4] + raw[vin_start:vin_vout_end] + raw[-4:]
    txid = hashlib.sha256(hashlib.sha256(stripped).digest()) \
        .digest()[::-1].hex()
    weight = 3 * len(stripped) + len(raw)
    return {
        "kind": f"staging_{path}",
        "locktime_unix": locktime,
        "txid": txid,
        "trigger_txid": trigger_txid.lower(),
        "staging_address": staging_address,
        "destination_address": destination_address,
        "staging_sats": staging_sats,
        "delay_blocks": delay_blocks,
        "paid_sats": paid,
        "anchor_sats": anchor_sats,
        "anchor_vout": 1 if path == "clawback" else None,
        "onchain_fee_sats": onchain_fee,
        "miner_fee_sats": onchain_fee,
        "vsize": (weight + 3) // 4,
        "staging_script_sha256": staging_program.hex(),
        "script_pubkeys": [key_a.hex(), key_b.hex()],
        "recovery_pubkey": recovery_key.hex(),
        "signature_verified": True,
        "broadcast": False,
        "source": "local-raw-tx-validation",
    }


def broadcast_staging_spend_tx(
        raw_hex, trigger_txid, staging_address, staging_sats,
        destination_address, delay_blocks, path,
        max_onchain_fee_sats, expected_pubkeys=None,
        expected_recovery_pubkey=None, opener=None,
        api_base=SIGNET_API_BASE):
    """Validate, then POST a presigned WP2c staging spend.

    Fail-closed like the WP2b broadcast: the ECDSA check is
    unconditional inside the validator, a non-Signet base is
    refused before any network call, and the API must echo
    exactly the locally computed txid. A final transaction
    broadcast before the delay elapses is refused by the
    network as non-final -- that refusal is the clawback
    window working, not a validator failure.
    """
    _check_signet_api_base(api_base)
    evidence = validate_raw_staging_spend_tx(
        raw_hex, trigger_txid, staging_address, staging_sats,
        destination_address, delay_blocks, path,
        max_onchain_fee_sats, expected_pubkeys=expected_pubkeys,
        expected_recovery_pubkey=expected_recovery_pubkey)
    return _post_broadcast(evidence, raw_hex, opener, api_base)


def validate_raw_clawback_trigger_tx(
        raw_hex, lock_txid, lock_vout_index, vault_address,
        locked_sats, staging_address, max_onchain_fee_sats,
        expected_pubkeys=None):
    """Check the WP2c trigger: vault UTXO -> staging output.

    The trigger is the WP2b 2-of-2 spend with no redeem fee
    (each hop pays only its own on-chain fee), so it is
    judged by the P2WSH release validator with the staging
    address as the payee and the full lock as the nominal
    amount, then relabelled -- one judge for the shape, no
    second copy to drift.
    """
    if _require_signet_address(staging_address,
                               "staging") != "v0_p2wsh":
        # The staging output is the WP2c witness script's
        # P2WSH; until 2026-12-18 a trigger paying a plain
        # P2WPKH address validated as staging (reproduced),
        # starting a delay clock no clawback script governs.
        raise SignetError(
            "staging address is not the v0_p2wsh staging "
            "output clawback.rs builds")
    evidence = validate_raw_p2wsh_release_tx(
        raw_hex, lock_txid, lock_vout_index, vault_address,
        locked_sats, staging_address, locked_sats,
        max_onchain_fee_sats, expected_pubkeys=expected_pubkeys)
    evidence["kind"] = "clawback_trigger"
    evidence["staging_address"] = staging_address
    evidence["staging_sats"] = evidence["paid_sats"]
    return evidence


def broadcast_clawback_trigger_tx(
        raw_hex, lock_txid, lock_vout_index, vault_address,
        locked_sats, staging_address, max_onchain_fee_sats,
        expected_pubkeys=None, opener=None,
        api_base=SIGNET_API_BASE):
    """Validate, then POST the WP2c trigger to Signet.

    Broadcasting the trigger starts the delay clock (from
    its confirmation) and is the event the watcher must see.
    """
    _check_signet_api_base(api_base)
    evidence = validate_raw_clawback_trigger_tx(
        raw_hex, lock_txid, lock_vout_index, vault_address,
        locked_sats, staging_address, max_onchain_fee_sats,
        expected_pubkeys=expected_pubkeys)
    return _post_broadcast(evidence, raw_hex, opener, api_base)


def broadcast_release_tx(raw_hex, lock_txid, lock_vout_index,
                         vault_address, locked_sats, user_address,
                         expected_release_sats, max_onchain_fee_sats,
                         schnorr_verifier=None,
                         opener=None,
                         api_base=SIGNET_API_BASE):
    """Validate, then POST the release hex to the Signet API.

    Fail-closed: no signature verifier, no broadcast; a non-Signet
    API base is refused before any network call. The API must echo
    back exactly the locally computed txid — anything else is
    reported as an unknown outcome (the tx may still have been
    accepted; check the txid, do not blindly rebroadcast a
    different transaction).
    """
    if schnorr_verifier is None:
        raise SignetError(
            "broadcast requires a Schnorr verifier; refusing to send "
            "a release whose signature was not checked locally")
    _check_signet_api_base(api_base)
    evidence = validate_raw_release_tx(
        raw_hex, lock_txid, lock_vout_index, vault_address, locked_sats,
        user_address, expected_release_sats, max_onchain_fee_sats,
        schnorr_verifier=schnorr_verifier)
    return _post_broadcast(evidence, raw_hex, opener, api_base)


def broadcast_refund_tx(raw_hex, lock_txid, lock_vout_index,
                        vault_address, locked_sats, user_address,
                        expected_locktime_unix, max_onchain_fee_sats,
                        now_unix, schnorr_verifier=None,
                        opener=None,
                        api_base=SIGNET_API_BASE):
    """Validate, then POST the matured refund hex to the Signet API.

    Fail-closed like the release broadcast (verifier required,
    Signet base only, echoed txid must match), plus the maturity
    gate: before the locktime the network would reject the refund
    as non-final, so it is refused here instead of sent. Honest
    limit: consensus compares the locktime against median-time-
    past, not the wall clock, so a broadcast in the first minutes
    after maturity can still be rejected by the API -- that
    surfaces as the unknown-outcome error, and the same raw refund
    can simply be re-sent later (it is the only refund spend).
    """
    if schnorr_verifier is None:
        raise SignetError(
            "broadcast requires a Schnorr verifier; refusing to send "
            "a refund whose signature was not checked locally")
    if not _is_int(now_unix):
        raise SignetError("now_unix must be an int")
    if _is_int(expected_locktime_unix) and \
            now_unix < expected_locktime_unix:
        raise SignetError(
            f"refund locktime {expected_locktime_unix} has not "
            f"matured at {now_unix}; the network would reject it "
            "as non-final -- wait for maturity")
    _check_signet_api_base(api_base)
    evidence = validate_raw_refund_tx(
        raw_hex, lock_txid, lock_vout_index, vault_address,
        locked_sats, user_address, expected_locktime_unix,
        max_onchain_fee_sats, schnorr_verifier=schnorr_verifier)
    return _post_broadcast(evidence, raw_hex, opener, api_base)


MAX_SEIZURE_OUTPUTS = 8
# Default fee cap when the caller names none: the demo fee rate
# (10 sat/vB) times the measured vsize. A flat 1,110-sat cap is
# the 1-output shape; a multi-output seizure at the same rate
# legitimately pays more, and capping it flat would refuse the
# exact tx mirror-vault seizure-sign builds.
DEFAULT_SEIZURE_FEE_RATE_SAT_VB = 10


def validate_raw_seizure_tx(raw_hex, lock_txid, lock_vout_index,
                            vault_address, locked_sats,
                            max_onchain_fee_sats=None,
                            schnorr_verifier=None):
    """Parse + fully check a signed cooperative seizure, offline.

    The shape ``mirror-vault seizure-sign`` builds: exactly one
    input spending this vault's lock UTXO, 1..8 SegWit outputs
    (recorded verbatim -- destination policy is unsettled, as in
    ``verify_seizure_tx``), locktime 0 and sequence MAX (a
    timelocked spend is the pre-signed refund, never a seizure),
    no output back to the vault address, outputs + miner fee =
    the full lock (no redeem fee), fee capped (default
    10 sat/vB x measured vsize), and -- when a verifier is
    given -- the witness signature verified over the BIP 341
    sighash committing to every output. Returns broadcast
    evidence (``broadcast: False``); raises SignetError on any
    mismatch, and nothing is sent then.
    """
    _require_lock_reference(lock_txid, lock_vout_index, locked_sats)
    _require_fee_cap(max_onchain_fee_sats, allow_none=True)
    vault_version, vault_program = decode_signet_address(vault_address)
    if vault_version != 1:
        raise SignetError(
            "raw seizure broadcast covers the Taproot (v1) vault "
            "only; the WP2b P2WSH witness shape is not broadcast here")
    vault_script = script_pubkey_for_address(vault_address)
    cleaned = _cleaned_raw_hex(raw_hex, 10_000)
    raw = bytes.fromhex(cleaned)
    if not 0 < len(raw) <= 10_000:
        raise SignetError(f"raw tx is {len(raw)} bytes; a seizure is ~200")

    reader = _Reader(raw)
    version = reader.u32("version")
    if version != 2:
        raise SignetError(f"seizure version is {version}, release.rs builds 2")
    if reader.take(2, "segwit marker/flag") != b"\x00\x01":
        raise SignetError("seizure is not a SegWit transaction")
    vin_start = reader.pos
    if reader.varint("input count") != 1:
        raise SignetError("seizure must have exactly one input (the vault UTXO)")
    prev_txid_le = reader.take(32, "prev txid")
    prev_vout = reader.u32("prev vout")
    if prev_txid_le[::-1].hex() != lock_txid.lower() or \
            prev_vout != lock_vout_index:
        raise SignetError(
            f"seizure spends {prev_txid_le[::-1].hex()}:{prev_vout}, "
            f"not this vault's lock UTXO {lock_txid}:{lock_vout_index}")
    if reader.varbytes("scriptSig"):
        raise SignetError("seizure scriptSig must be empty (SegWit spend)")
    sequence = reader.u32("sequence")
    if sequence != 0xFFFFFFFF:
        raise SignetError(
            f"seizure sequence is {sequence:#010x}, not 0xffffffff; "
            "a locktime-enabled sequence is the refund shape, and "
            "RBF would let a broadcast seizure be replaced")
    output_count = reader.varint("output count")
    if not 1 <= output_count <= MAX_SEIZURE_OUTPUTS:
        raise SignetError(
            f"seizure has {output_count} outputs, outside "
            f"1..{MAX_SEIZURE_OUTPUTS}")
    outputs = []
    for _ in range(output_count):
        value = reader.u64("output value")
        script = reader.varbytes("output script")
        if value < MIN_VAULT_OUTPUT_SATS:
            # MIN_VAULT_OUTPUT_SATS is the floor for any vault
            # output validated before broadcast, but this leg
            # took any positive value: a 1-sat seizure output
            # validated cleanly until 2026-12-18 (reproduced)
            # and would only fail as non-standard at relay.
            raise SignetError(
                f"seizure output holds {value} sats, below the "
                f"{MIN_VAULT_OUTPUT_SATS}-sat dust floor; the "
                "output would be non-standard to relay")
        if script == vault_script:
            raise SignetError(
                "seizure pays the vault address itself; the sats "
                "would still sit in the vault, so that is not a "
                "disposition")
        outputs.append((value, script,
                        address_for_script(script)))
    vin_vout_end = reader.pos
    if reader.varint("witness item count") != 1:
        raise SignetError(
            "Taproot key-path witness must be exactly one signature item")
    signature = reader.varbytes("witness signature")
    if len(signature) != 64:
        raise SignetError(
            f"witness signature is {len(signature)} bytes, not a 64-byte "
            "Schnorr signature (unsigned or wrong shape)")
    locktime = reader.u32("locktime")
    if locktime != 0:
        raise SignetError(
            f"seizure locktime is {locktime}, not 0; the only "
            "timelocked spend of this UTXO is the pre-signed "
            "refund, which is never a seizure")
    if reader.pos != len(raw):
        raise SignetError("raw tx has trailing bytes after locktime")

    seized = sum(value for value, _script, _addr in outputs)
    if seized > locked_sats:
        raise SignetError(
            f"seizure outputs sum to {seized} sats, above the "
            f"full lock {locked_sats} sats")
    miner_fee = locked_sats - seized
    stripped = (raw[:4] + raw[vin_start:vin_vout_end] + raw[-4:])
    txid = hashlib.sha256(hashlib.sha256(stripped).digest()) \
        .digest()[::-1].hex()
    weight = 3 * len(stripped) + len(raw)
    vsize = (weight + 3) // 4
    cap = max_onchain_fee_sats
    if cap is None:
        cap = DEFAULT_SEIZURE_FEE_RATE_SAT_VB * vsize
    if miner_fee > cap:
        raise SignetError(
            f"on-chain fee {miner_fee} sats exceeds the cap "
            f"{cap} sats; seized collateral must not be burned "
            "to miners")

    signature_verified = False
    if schnorr_verifier is not None:
        sighash = vault_spend_sighash(
            version, prev_txid_le, prev_vout, sequence,
            [(value, script) for value, script, _addr in outputs],
            locktime, locked_sats, vault_script)
        if not schnorr_verifier(vault_program, signature, sighash):
            raise SignetError(
                "witness signature does not verify against the vault "
                "Taproot output key over the BIP 341 sighash; refusing "
                "to broadcast an invalid spend")
        signature_verified = True

    return {
        "kind": "seizure",
        "txid": txid,
        "lock_txid": lock_txid.lower(),
        "lock_vout_index": lock_vout_index,
        "vault_address": vault_address,
        "locked_sats": locked_sats,
        "outputs": [{"address": addr, "sats": value}
                    for value, _script, addr in outputs],
        "seized_sats": seized,
        "miner_fee_sats": miner_fee,
        "onchain_fee_sats": miner_fee,
        "vsize": vsize,
        "signature_verified": signature_verified,
        "broadcast": False,
        "source": "local-raw-tx-validation",
    }


def broadcast_seizure_tx(raw_hex, lock_txid, lock_vout_index,
                         vault_address, locked_sats,
                         max_onchain_fee_sats=None,
                         schnorr_verifier=None,
                         opener=None,
                         api_base=SIGNET_API_BASE):
    """Validate, then POST the seizure hex to the Signet API.

    Fail-closed like the release broadcast: no signature
    verifier, no broadcast; a non-Signet API base is refused
    before any network call; the API must echo exactly the
    locally computed txid.
    """
    if schnorr_verifier is None:
        raise SignetError(
            "broadcast requires a Schnorr verifier; refusing to send "
            "a seizure whose signature was not checked locally")
    _check_signet_api_base(api_base)
    evidence = validate_raw_seizure_tx(
        raw_hex, lock_txid, lock_vout_index, vault_address,
        locked_sats, max_onchain_fee_sats,
        schnorr_verifier=schnorr_verifier)
    return _post_broadcast(evidence, raw_hex, opener, api_base)


def _check_signet_api_base(api_base):
    """Only a canonical Phase 1 Signet API base, exactly.

    A suffix check is not a destination check: query/fragment
    suffixes leave the request path on the mainnet ``/api``,
    ``http://`` is a MITM channel for evidence, and userinfo hides
    the real host. Phase 1 has two canonical bases
    (``SIGNET_API_BASES``); one trailing slash is the only
    tolerated spelling difference. Returns the evidence ``source``
    label for the base, so recorded evidence names the channel
    that actually answered.
    """
    for base, source in SIGNET_API_BASES.values():
        if api_base in (base, base + "/"):
            return source
    raise SignetError(
        f"API base {api_base!r} is not a canonical Signet API "
        f"base {[b for b, _s in SIGNET_API_BASES.values()]!r}; "
        "this prototype never fetches from or broadcasts to any "
        "other endpoint")


# Bitcoin Core's sendrawtransaction answers for a transaction the
# node already has: in its mempool (``txn-already-in-mempool`` /
# ``txn-already-known``) or already confirmed (RPC -27, "Transaction
# already in block chain" / "Transaction outputs already in utxo
# set"). Both canonical Esplora bases surface these as HTTP 400 with
# the Core text in the body. That answer is not a rejection and not
# an unknown outcome: the node has this exact txid (the txid commits
# to the inputs and outputs the local validation just checked), so
# re-broadcasting the same signed transaction -- the documented
# resolution after an unknown-outcome POST -- is idempotent and
# records the broadcast. Settlement is unchanged: the *-chain
# command still has to confirm the txid on chain, so a channel
# lying about already-known can record a broadcast that never
# landed (the same trust the txid echo already carries) but can
# never settle a vault.
_ALREADY_KNOWN_MARKERS = (
    "txn-already-in-mempool",
    "txn-already-known",
    "Transaction already in block chain",
    "Transaction outputs already in utxo set",
)


def _broadcast_error_body(exc, url):
    """Bounded, printable HTTP error body text, or ''.

    Unlike evidence bodies, an error body is truncated at the cap
    instead of refused: a long proxy/HTML prefix must not hide a
    Core already-known answer later in the body, and the marker
    search runs over the whole capped text -- only the operator
    report is shortened (in ``_post_broadcast``). The total
    deadline still applies, so a slow-dripped error body yields
    '' rather than holding the round open.
    """
    read_chunk = getattr(exc, "read1", None)
    if not callable(read_chunk):
        read_chunk = exc.read
    start = time.monotonic()
    chunks = []
    total = 0
    try:
        while total < MAX_BROADCAST_ECHO_BYTES:
            if time.monotonic() - start > FETCH_DEADLINE_SECS:
                return ""
            chunk = read_chunk(
                min(65_536, MAX_BROADCAST_ECHO_BYTES - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
    except Exception:
        return ""
    text = b"".join(chunks).decode("utf-8", "replace")
    text = "".join(c if c.isprintable() else " " for c in text)
    return " ".join(text.split())


def _post_broadcast(evidence, raw_hex, opener, api_base):
    """POST a locally validated tx; the API must echo its txid.

    An HTTP 400 whose body carries a Core already-known answer (see
    ``_ALREADY_KNOWN_MARKERS``) also records the broadcast: the
    node already has this exact transaction. Every other failure
    is an unknown outcome, reported with the node's own reason
    when the error body carries one, so a definitive rejection
    (``bad-txns-inputs-missingorspent``, ``min relay fee not
    met``) is not hidden behind a bare "HTTP Error 400".
    """
    request = urllib.request.Request(
        f"{api_base.rstrip('/')}/tx",
        data=raw_hex.strip().lower().encode(),
        headers={"User-Agent": "satoshi-mirror-prototype",
                 "Content-Type": "text/plain"},
        method="POST")
    try:
        with _resolve_opener(opener)(
                request, timeout=FETCH_TIMEOUT_SECS) as response:
            _check_response_url(request, response)
            body = _read_bounded(
                response, request.full_url,
                MAX_BROADCAST_ECHO_BYTES).decode().strip()
    except urllib.error.HTTPError as exc:
        detail = _broadcast_error_body(exc, request.full_url)
        if exc.code == 400 and any(
                marker in detail
                for marker in _ALREADY_KNOWN_MARKERS):
            evidence["broadcast"] = True
            evidence["source"] = _check_signet_api_base(api_base)
            return evidence
        raise SignetBroadcastUnknownError(
            f"Signet broadcast failed ({exc}"
            + (f": {detail[:300]}" if detail else "")
            + f"); outcome unknown — check txid "
            f"{evidence['txid']} before retrying",
            evidence["txid"]) from exc
    except Exception as exc:  # network failure
        raise SignetBroadcastUnknownError(
            f"Signet broadcast failed ({exc}); outcome unknown — "
            f"check txid {evidence['txid']} before retrying",
            evidence["txid"]) from exc
    if body.lower() != evidence["txid"]:
        raise SignetBroadcastUnknownError(
            f"Signet API answered {body!r}, not the computed txid "
            f"{evidence['txid']}; outcome unknown — check that txid "
            "before retrying", evidence["txid"])
    evidence["broadcast"] = True
    evidence["source"] = _check_signet_api_base(api_base)
    return evidence


# --------------------------------------------------- raw lock broadcast

_MAX_MONEY_SATS = 21_000_000 * 100_000_000


def validate_raw_lock_tx(raw_hex, vault_address, required_sats):
    """Parse + check a signed funding (lock) tx, offline.

    Returns the broadcast evidence dict (``broadcast: False``).
    The funding shape is the user's wallet's choice — any input
    count, change outputs allowed — so unlike the release this
    pins only what the vault needs: exactly one output to the
    vault script holding at least ``required_sats`` (a split lock
    would strand the second UTXO outside the 1-input release),
    positive outputs, no duplicated or coinbase-shaped inputs,
    and a signature-shaped scriptSig/witness on every input.
    Signatures are not verified (prevouts unknown here); see the
    module docstring.
    """
    if not _is_int(required_sats) or required_sats <= 0:
        raise SignetError("required lock must be positive")
    vault_version, vault_program = decode_signet_address(vault_address)
    if not (vault_version == 1
            or (vault_version == 0 and len(vault_program) == 32)):
        raise SignetError(
            "vault address is not a vault shape (Taproot P2TR or "
            "P2WSH); refusing to fund a non-vault output")
    vault_script = script_pubkey_for_address(vault_address)
    cleaned = _cleaned_raw_hex(raw_hex, 100_000)
    raw = bytes.fromhex(cleaned)
    if not 0 < len(raw) <= 100_000:
        raise SignetError(f"raw tx is {len(raw)} bytes; a lock is ~200")

    reader = _Reader(raw)
    version = reader.u32("version")
    if version not in (1, 2, 3):
        raise SignetError(f"lock version is {version}, expected 1-3")
    segwit = raw[reader.pos:reader.pos + 2] == b"\x00\x01"
    if segwit:
        reader.take(2, "segwit marker/flag")
    vin_start = reader.pos
    input_count = reader.varint("input count")
    if input_count < 1:
        raise SignetError("lock must spend at least one input")
    inputs = []
    seen_prevouts = set()
    rbf_signaling = False
    for _ in range(input_count):
        prev_txid_le = reader.take(32, "prev txid")
        prev_vout = reader.u32("prev vout")
        if prev_txid_le == b"\x00" * 32:
            raise SignetError(
                "lock input is coinbase-shaped; a funding tx spends "
                "real wallet UTXOs")
        if (prev_txid_le, prev_vout) in seen_prevouts:
            raise SignetError(
                "lock spends the same prevout twice; the tx is "
                "invalid and would never confirm")
        seen_prevouts.add((prev_txid_le, prev_vout))
        script_sig = reader.varbytes("scriptSig")
        sequence = reader.u32("sequence")
        if sequence < 0xFFFFFFFE:   # BIP 125 explicit signal
            rbf_signaling = True
        inputs.append(script_sig)
    output_count = reader.varint("output count")
    if output_count < 1:
        raise SignetError("lock must have at least one output")
    outputs = []
    for _ in range(output_count):
        value = reader.u64("output value")
        script = reader.varbytes("output script")
        if not 0 < value <= _MAX_MONEY_SATS:
            raise SignetError(
                f"lock output value {value} sats is outside the "
                "money range; refusing (zero-value/OP_RETURN "
                "outputs have no place in a funding tx)")
        if not script:
            raise SignetError("lock output has an empty script")
        if script[:1] == b"\x6a":
            # A positive OP_RETURN is still OP_RETURN: until
            # 2026-12-18 only the zero-value spelling was
            # refused, so a funding tx burning its 62,105-sat
            # change into OP_RETURN beside a good vault output
            # validated cleanly (reproduced).
            raise SignetError(
                f"lock output burns {value} sats into "
                "OP_RETURN; refusing to broadcast a funding "
                "tx that destroys its own change")
        outputs.append((value, script))
    vin_vout_end = reader.pos
    if segwit:
        for index, script_sig in enumerate(inputs):
            items = [reader.varbytes("witness item")
                     for _ in range(reader.varint("witness item count"))]
            if not script_sig and not any(items):
                raise SignetError(
                    f"lock input {index} has an empty witness and "
                    "scriptSig; the tx is unsigned")
    else:
        for index, script_sig in enumerate(inputs):
            if not script_sig:
                raise SignetError(
                    f"lock input {index} has an empty scriptSig; "
                    "the tx is unsigned")
    locktime = reader.u32("locktime")
    if reader.pos != len(raw):
        raise SignetError("raw tx has trailing bytes after locktime")

    paying = [(i, value) for i, (value, script) in enumerate(outputs)
              if script == vault_script]
    if not paying:
        raise SignetError(
            f"lock tx pays nothing to vault address {vault_address}")
    if len(paying) > 1:
        raise SignetError(
            f"lock tx pays the vault in {len(paying)} outputs; the "
            "release spend is 1-input, so the lock must be a single "
            "UTXO — refusing to broadcast a split lock")
    vout_index, locked_sats = paying[0]
    if locked_sats < required_sats:
        raise SignetError(
            f"lock pays the vault {locked_sats} sats, below the "
            f"required {required_sats} sats")
    if locked_sats < MIN_VAULT_OUTPUT_SATS:
        raise SignetError(
            f"lock pays the vault {locked_sats} sats, below the "
            f"{MIN_VAULT_OUTPUT_SATS}-sat P2TR/P2WSH dust floor; "
            "the funding output would be non-standard to relay")

    stripped = raw[:4] + raw[vin_start:vin_vout_end] + raw[-4:] \
        if segwit else raw
    txid = hashlib.sha256(hashlib.sha256(stripped).digest()) \
        .digest()[::-1].hex()
    weight = 3 * len(stripped) + len(raw)
    total_output = sum(value for value, _ in outputs)
    return {
        "txid": txid,
        "vault_address": vault_address,
        "vout_index": vout_index,
        "locked_sats": locked_sats,
        "required_sats": required_sats,
        "input_count": input_count,
        "output_count": output_count,
        "total_output_sats": total_output,
        "change_sats": total_output - locked_sats,
        "vsize": (weight + 3) // 4,
        "rbf_signaling": rbf_signaling,
        "locktime": locktime,
        "signatures_verified": False,
        "broadcast": False,
        "source": "local-raw-tx-validation",
    }


def broadcast_lock_tx(raw_hex, vault_address, required_sats,
                      opener=None,
                      api_base=SIGNET_API_BASE):
    """Validate, then POST the lock hex to the Signet API.

    A non-Signet API base is refused before any network call, and
    the API must echo exactly the locally computed txid — anything
    else is an unknown outcome (check the txid; a replacement with
    a different txid is a human decision, not a silent retry).
    Broadcast is not settlement: the ledger records it while
    staying PROPOSED, and ``lock-chain`` still has to confirm this
    same txid before the vault is LOCKED.
    """
    _check_signet_api_base(api_base)
    evidence = validate_raw_lock_tx(raw_hex, vault_address,
                                    required_sats)
    return _post_broadcast(evidence, raw_hex, opener, api_base)
