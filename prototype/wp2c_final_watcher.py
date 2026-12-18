#!/usr/bin/env python3
"""WP2c final-leg watcher: broadcast the presigned final spend
once the BIP 68 delay elapses, then wait for confirmation.

Why this exists: the 2026-12-15 acceptance run's first watcher
was a throwaway /tmp script that died on its first network
timeout, leaving the final leg with nobody to broadcast it.
A watcher whose whole job is to wait must treat network
failure as the normal case: every poll error is logged and
retried with capped backoff, never fatal. The only fatal
outcomes are facts about the chain or the presigned
transaction itself:

- the staging output was spent by a different transaction
  (the clawback won, or something is wrong) -- abort;
- the presigned final fails local validation -- abort before
  any network call, so a bad state file can never broadcast.

Timing (BIP 68): a final with sequence ``delay_blocks``
spending a staging output confirmed at height H can first be
included in block H + delay_blocks, so it can be broadcast
once the tip reaches H + delay_blocks - 1 (the next block is
the first valid one). Broadcasting earlier is refused by the
network as non-final; this watcher simply waits.

State file: the acceptance run's JSON (outside the repo,
mode 0600, it sits next to key files), one vault object with
trigger_txid, staging_address, staging_sats,
destination_address, delay_blocks, final_raw, final_txid and
the three pubkeys. The result is written next to it as
``<state>.final-result.json`` once the final confirms.

Signet test coins only. The broadcast goes through
``signet.broadcast_staging_spend_tx``, which re-judges the
staging script, branch selector, sequence and every ECDSA
signature locally before the POST and requires the API to
echo the locally computed txid.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import signet  # noqa: E402

POLL_SECS = 60
# The acceptance state is a handful of vault objects with one
# presigned final each (kilobytes). Until 2026-12-18 load_vault
# buffered and parsed it whole with no cap -- the one file in
# this prototype without the bounded-read discipline every
# network answer and ledger file already had (a 50 MB state
# parsed entire before any gate; 200 KB of nesting escaped as
# RecursionError). 4 MiB is thousands of vault records.
MAX_STATE_BYTES = 4 * 1024 * 1024
MAX_BACKOFF_SECS = 600
MAX_FEE_SATS = 10_000
REQUIRED_FIELDS = (
    "trigger_txid", "staging_address", "staging_sats",
    "destination_address", "delay_blocks", "final_raw",
    "final_txid", "user_pubkey", "hp_pubkey",
    "recovery_pubkey",
)


class WatcherError(Exception):
    """A chain/state fact that ends the watch (not a retry)."""


class ApiAnswerError(Exception):
    """A malformed or inconsistent API answer: a poll failure
    to retry, never a chain fact. Until 2026-12-18 a non-digit
    tip, a redirect and an oversized body raised WatcherError,
    so one maintenance page from the API killed the watcher
    for good (reproduced) -- the exact death this module was
    written to prevent -- while truthy spellings the API never
    sends (``confirmed: "false"``) were taken as chain facts."""


def _judged_status(status, label):
    """A status payload judged as ``signet._confirmed`` judges
    one: ``confirmed`` exactly a bool, and a confirmation names
    its block (int height under the chain ceiling, 64-hex
    hash). Until 2026-12-18 any truthy ``confirmed`` ended the
    watch, so ``{"confirmed": "false"}`` wrote a result file
    claiming ``confirmed: true`` with null height and hash and
    nobody ever broadcast the final, and a trigger height of
    ``true`` or JSON ``NaN`` made the delay check pass 142
    blocks early (all reproduced)."""
    if not isinstance(status, dict) \
            or not isinstance(status.get("confirmed"), bool):
        raise ApiAnswerError(f"{label} status payload is malformed")
    if status["confirmed"]:
        height = status.get("block_height")
        if not signet._is_int(height) \
                or not 0 <= height <= signet.MAX_TIP_HEIGHT \
                or not signet._is_txid(status.get("block_hash")):
            raise ApiAnswerError(
                f"confirmed {label} names no valid block "
                f"(height {height!r}, hash "
                f"{status.get('block_hash')!r})")
    return status


def _judged_tip(tip):
    if not signet._is_int(tip) \
            or not 0 <= tip <= signet.MAX_TIP_HEIGHT:
        raise ApiAnswerError(
            f"tip height {tip!r} is outside "
            f"0..{signet.MAX_TIP_HEIGHT}; no real chain is "
            "that tall")
    return tip


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers,
                         newurl):
        return None


class SignetClient:
    """Minimal read client for the canonical Signet API."""

    def __init__(self, api_base=signet.SIGNET_API_BASE,
                 opener=None, timeout=30):
        if api_base not in (base for base, _src in
                            signet.SIGNET_API_BASES.values()):
            raise WatcherError(
                f"api_base {api_base!r} is not a canonical "
                "Signet API base; refusing")
        self.api_base = api_base
        self.timeout = timeout
        if opener is None:
            director = urllib.request.build_opener(_NoRedirect)
            opener = lambda req, timeout=None: director.open(  # noqa: E731
                req, timeout=timeout)
        self._opener = opener

    def _get(self, path):
        request = urllib.request.Request(
            self.api_base + path,
            headers={"User-Agent": "satoshi-mirror-prototype"})
        with self._opener(request,
                          timeout=self.timeout) as response:
            geturl = getattr(response, "geturl", None)
            if callable(geturl) and \
                    geturl() != request.full_url:
                raise ApiAnswerError(
                    "Signet API answer arrived from a "
                    "different URL; refusing")
            body = response.read(1_000_001)
        if len(body) > 1_000_000:
            raise ApiAnswerError("Signet API answer too large")
        return body

    def tip_height(self):
        # The one canonical spelling signet.py already judges:
        # a bare isdigit/int here accepted 0335328 and a tip of
        # 10**18, and crashed on a 5000-digit body (reproduced).
        try:
            return signet._parse_tip_height(
                self._get("/blocks/tip/height"))
        except signet.SignetError as exc:
            raise ApiAnswerError(str(exc)) from None

    def _json_answer(self, body, label):
        """One API body as JSON, or ApiAnswerError to retry.

        A body inside the 1 MB cap can nest ~400,000 deep or
        carry a 5,000-digit integer; json.loads answers
        RecursionError / plain ValueError, and until
        2026-12-18 both escaped tx_status/outspend/tx_known
        as tracebacks (reproduced) instead of the malformed-
        answer refusal this watcher retries on.
        """
        try:
            return json.loads(body)
        except (ValueError, RecursionError):
            raise ApiAnswerError(
                f"Signet API {label} answer is not readable "
                "JSON") from None

    def tx_status(self, txid):
        return self._json_answer(
            self._get(f"/tx/{txid}/status"), "status")

    def tx_known(self, txid):
        """True if the API knows the tx (mempool or chain).

        ``/tx/:txid/status`` cannot answer this: mempool.space
        returns ``{"confirmed": false}`` for unknown txids
        too (verified live 2026-12-15 against the WP2c final
        before broadcast), so existence is judged by
        ``/tx/:txid`` itself, which 404s when unknown.
        """
        try:
            body = self._get(f"/tx/{txid}")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return False
            raise
        # A 200 alone is not the transaction: until 2026-12-18
        # a different tx, an error JSON and an HTML page all
        # read as "known" (reproduced), so the watcher waited
        # forever on a final nobody had broadcast.
        tx = self._json_answer(body, "tx")
        if not isinstance(tx, dict) \
                or not signet._is_txid(tx.get("txid")) \
                or tx["txid"].lower() != txid.lower():
            raise ApiAnswerError(
                f"Signet API answered /tx/{txid} with a "
                "different transaction; refusing")
        return True

    def outspend(self, txid, vout):
        return self._json_answer(
            self._get(f"/tx/{txid}/outspend/{vout}"), "outspend")

    def broadcast_final(self, vault):
        return signet.broadcast_staging_spend_tx(
            vault["final_raw"], vault["trigger_txid"],
            vault["staging_address"], vault["staging_sats"],
            vault["destination_address"],
            vault["delay_blocks"], "final", MAX_FEE_SATS,
            expected_pubkeys=[vault["user_pubkey"],
                              vault["hp_pubkey"]],
            expected_recovery_pubkey=vault["recovery_pubkey"],
            api_base=self.api_base)


def earliest_broadcast_tip(trigger_height, delay_blocks):
    """First tip at which the final can enter the mempool."""
    return trigger_height + delay_blocks - 1


def load_vault(state_path, vault_key):
    with open(state_path, "rb") as handle:
        raw = handle.read(MAX_STATE_BYTES + 1)
    if len(raw) > MAX_STATE_BYTES:
        raise WatcherError(
            f"state file is over the {MAX_STATE_BYTES}-byte "
            "cap; refusing to buffer it whole (an acceptance "
            "state is kilobytes of vault records)")
    try:
        state = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise WatcherError(
            f"state file is not readable JSON: {exc}") from None
    try:
        vault = state[vault_key]
    except (KeyError, TypeError):
        raise WatcherError(
            f"state file has no vault {vault_key!r}") from None
    if not isinstance(vault, dict):
        # A list of the field names passed the membership test
        # below and crashed on indexing (reproduced).
        raise WatcherError(f"vault {vault_key!r} is not an object")
    missing = [f for f in REQUIRED_FIELDS if f not in vault]
    if missing:
        raise WatcherError(
            f"vault {vault_key!r} is missing {missing}")
    if not signet._is_txid(vault["final_txid"]):
        raise WatcherError(
            "final_txid is not 64 hex characters; refusing "
            "to watch a mismatched state")
    # Judge the presigned final offline before any network
    # call: a state file that does not validate never waits
    # and never broadcasts.
    evidence = signet.validate_raw_staging_spend_tx(
        vault["final_raw"], vault["trigger_txid"],
        vault["staging_address"], vault["staging_sats"],
        vault["destination_address"], vault["delay_blocks"],
        "final", MAX_FEE_SATS,
        expected_pubkeys=[vault["user_pubkey"],
                          vault["hp_pubkey"]],
        expected_recovery_pubkey=vault["recovery_pubkey"])
    if evidence["txid"] != vault["final_txid"].lower():
        raise WatcherError(
            "final_raw does not hash to the recorded "
            "final_txid; refusing to watch a mismatched state")
    # The validator accepts either hex case; the API paths get
    # the one lowercase spelling.
    vault["trigger_txid"] = vault["trigger_txid"].lower()
    vault["final_txid"] = vault["final_txid"].lower()
    return vault


def check_once(client, vault, log=print):
    """One poll. Returns (state, detail).

    state is "confirmed", "broadcast" (sent or already in the
    mempool, awaiting confirmation), or "waiting". Network
    and API errors propagate to the caller, whose job is to
    retry; chain facts that end the watch raise WatcherError.
    """
    final_txid = vault["final_txid"].lower()
    trigger_txid = vault["trigger_txid"].lower()
    status = _judged_status(client.tx_status(final_txid), "final")
    if status["confirmed"]:
        tip = _judged_tip(client.tip_height())
        if tip < status["block_height"]:
            # signet._confirmed's rule: a tip below the block is
            # two inconsistent views, not a confirmation -- a
            # final "confirmed" 64,672 blocks above the tip
            # ended the watch until 2026-12-18 (reproduced).
            raise ApiAnswerError(
                f"tip {tip} is below the final's block "
                f"{status['block_height']}; inconsistent "
                "chain views")
        return "confirmed", status
    spend = client.outspend(trigger_txid, 0)
    if not isinstance(spend, dict) \
            or not isinstance(spend.get("spent"), bool):
        raise ApiAnswerError("outspend payload is malformed")
    if spend["spent"]:
        if not signet._is_txid(spend.get("txid")):
            # ``spent: true`` naming nobody aborted the watch
            # as a clawback win until 2026-12-18 (reproduced);
            # a spender with no name is a bad answer, retried.
            raise ApiAnswerError(
                "outspend says spent but names no spender")
        spender = spend["txid"].lower()
        if spender != final_txid:
            raise WatcherError(
                f"staging output already spent by {spender}, "
                "not the presigned final; the clawback leg "
                "won or the state is wrong -- aborting")
        return "broadcast", spend
    if client.tx_known(final_txid):
        # In the mempool already (status reads unconfirmed
        # and the staging output still reads unspent --
        # inconsistent views): do not rebroadcast.
        return "broadcast", status
    trigger = _judged_status(client.tx_status(trigger_txid),
                             "trigger")
    if not trigger["confirmed"]:
        log("trigger not confirmed yet; waiting")
        return "waiting", trigger
    earliest = earliest_broadcast_tip(
        trigger["block_height"], vault["delay_blocks"])
    tip = _judged_tip(client.tip_height())
    if tip < earliest:
        log(f"tip {tip}, final broadcastable at tip "
            f"{earliest} (trigger block "
            f"{trigger['block_height']}, delay "
            f"{vault['delay_blocks']}); waiting")
        return "waiting", {"tip": tip, "earliest": earliest}
    log(f"tip {tip} >= {earliest}; broadcasting final "
        f"{final_txid}")
    evidence = client.broadcast_final(vault)
    log(f"broadcast accepted: {evidence['txid']}")
    return "broadcast", evidence


def watch(client, vault, result_path=None, poll_secs=POLL_SECS,
          sleep=time.sleep, log=print, max_polls=None):
    """Poll until the final confirms. Retries every network
    failure with capped exponential backoff; only
    WatcherError (a chain/state fact) ends the watch early.
    Returns the confirmation status dict."""
    if not signet._is_int(poll_secs) or poll_secs < 1:
        # 0 hammered the API in a busy loop and a negative
        # interval crashed the watcher in time.sleep
        # (reproduced); neither is a polling policy.
        raise WatcherError(
            f"poll_secs {poll_secs!r} is not a positive int")
    backoff = poll_secs
    polls = 0
    while True:
        polls += 1
        try:
            state, detail = check_once(client, vault, log=log)
        except WatcherError:
            raise
        except Exception as exc:  # network/API: the normal case
            log(f"poll failed ({type(exc).__name__}: {exc}); "
                f"retrying in {backoff}s")
            if max_polls is not None and polls >= max_polls:
                raise
            sleep(backoff)
            backoff = min(backoff * 2, MAX_BACKOFF_SECS)
            continue
        backoff = poll_secs
        if state == "confirmed":
            log(f"final {vault['final_txid']} confirmed in "
                f"block {detail.get('block_height')}")
            if result_path:
                _write_result(result_path, vault, detail)
            return detail
        if max_polls is not None and polls >= max_polls:
            return None
        sleep(poll_secs)


def _write_result(result_path, vault, status):
    payload = {
        "final_txid": vault["final_txid"].lower(),
        "trigger_txid": vault["trigger_txid"].lower(),
        "block_height": status.get("block_height"),
        "block_hash": status.get("block_hash"),
        "confirmed": True,
    }
    tmp = result_path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                 0o600)
    with os.fdopen(fd, "w") as handle:
        json.dump(payload, handle, indent=1)
        handle.write("\n")
    os.replace(tmp, result_path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True,
                        help="acceptance state JSON path")
    parser.add_argument("--vault", default="b",
                        help="vault key in the state file")
    parser.add_argument("--poll-secs", type=int,
                        default=POLL_SECS)
    parser.add_argument("--once", action="store_true",
                        help="single poll, no waiting")
    args = parser.parse_args(argv)

    def log(message):
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        print(f"{stamp} {message}", flush=True)

    try:
        vault = load_vault(args.state, args.vault)
    except (WatcherError, signet.SignetError) as exc:
        log(f"refusing to watch: {exc}")
        return 2
    log(f"watching final {vault['final_txid']} for vault "
        f"{args.vault!r} (delay {vault['delay_blocks']} "
        "blocks); presigned final validated offline")
    client = SignetClient()
    result_path = args.state + ".final-result.json"
    try:
        if args.once:
            state, _detail = check_once(client, vault, log=log)
            log(f"state: {state}")
            return 0 if state == "confirmed" else 3
        watch(client, vault, result_path=result_path,
              poll_secs=args.poll_secs, log=log)
        return 0
    except WatcherError as exc:
        log(f"aborting: {exc}")
        return 2
    except ApiAnswerError as exc:
        # Only --once can surface this; watch() retries it.
        log(f"poll failed: {exc}")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
