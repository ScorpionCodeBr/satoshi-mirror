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
                raise WatcherError(
                    "Signet API answer arrived from a "
                    "different URL; refusing")
            body = response.read(1_000_001)
        if len(body) > 1_000_000:
            raise WatcherError("Signet API answer too large")
        return body

    def tip_height(self):
        text = self._get("/blocks/tip/height").decode(
            "ascii").strip()
        if not text.isdigit():
            raise WatcherError(
                f"tip height {text!r} is not a height")
        return int(text)

    def tx_status(self, txid):
        return json.loads(self._get(f"/tx/{txid}/status"))

    def tx_known(self, txid):
        """True if the API knows the tx (mempool or chain).

        ``/tx/:txid/status`` cannot answer this: mempool.space
        returns ``{"confirmed": false}`` for unknown txids
        too (verified live 2026-12-15 against the WP2c final
        before broadcast), so existence is judged by
        ``/tx/:txid`` itself, which 404s when unknown.
        """
        try:
            self._get(f"/tx/{txid}")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return False
            raise
        return True

    def outspend(self, txid, vout):
        return json.loads(
            self._get(f"/tx/{txid}/outspend/{vout}"))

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
    with open(state_path) as handle:
        state = json.load(handle)
    try:
        vault = state[vault_key]
    except (KeyError, TypeError):
        raise WatcherError(
            f"state file has no vault {vault_key!r}") from None
    missing = [f for f in REQUIRED_FIELDS if f not in vault]
    if missing:
        raise WatcherError(
            f"vault {vault_key!r} is missing {missing}")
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
    return vault


def check_once(client, vault, log=print):
    """One poll. Returns (state, detail).

    state is "confirmed", "broadcast" (sent or already in the
    mempool, awaiting confirmation), or "waiting". Network
    and API errors propagate to the caller, whose job is to
    retry; chain facts that end the watch raise WatcherError.
    """
    final_txid = vault["final_txid"].lower()
    status = client.tx_status(final_txid)
    if status and status.get("confirmed"):
        return "confirmed", status
    spend = client.outspend(vault["trigger_txid"], 0)
    if spend.get("spent"):
        spender = (spend.get("txid") or "").lower()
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
    trigger = client.tx_status(vault["trigger_txid"])
    if not trigger or not trigger.get("confirmed"):
        log("trigger not confirmed yet; waiting")
        return "waiting", trigger
    earliest = earliest_broadcast_tip(
        trigger["block_height"], vault["delay_blocks"])
    tip = client.tip_height()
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


if __name__ == "__main__":
    raise SystemExit(main())
