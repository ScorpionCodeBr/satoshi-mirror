"""ML-DSA-65 verification wiring for the ledger (WP4 slice 2b).

Python has no ML-DSA-65 verifier in the standard library, and a
hand-rolled lattice verifier would be a second, unpinned
implementation of the one signature that is supposed to survive a
quantum computer. So verification is delegated to the Rust
``mirror-mldsa`` binary (``prototype/vault/src/bin/mirror-mldsa.rs``),
which wraps the same ``pqc.rs`` verifier pinned against the
Wycheproof vector. This module only computes the canonical mint/burn
digests and runs that binary, failing closed:

- binary missing / not executable / timeout / malformed input
  -> ``MldsaError`` (the ledger refuses the burn);
- binary exit 1 with no output -> ``False`` (does not verify);
- binary exit 0 with no output -> ``True``.

The exit code alone is never the answer: a stale or wrong binary
at the build-output path that prints anything and exits 0 is not a
verifier, so ``verify`` accepts only the real binary's exact
protocol (silence on stdout and stderr, exit 0 or 1), output is
read under size caps and a deadline, non-UTF-8 output refuses
instead of crashing, and ``pubkey``/``sign`` output must be
exactly one hex value of the right size. Inputs are canonicalised
(lowercase hex, no whitespace) before they cross to the binary,
so the bytes Python validated are the bytes Rust decodes.

The burn digest is byte-identical to ``pqc.rs``
``burn_authorisation_message``: SHA-256 of
``"SATOSHI-MIRROR/ML-DSA-65/BURN/v1" || vault_id (32 raw bytes) ||
release_sats (u64 big-endian)``. The mint digest is byte-identical
to ``pqc.rs`` ``mint_authorisation_message``: SHA-256 of
``"SATOSHI-MIRROR/ML-DSA-65/MINT/v1" || vault_id || u8(asset_len) ||
asset || minted_value_usd_cents:u64be || collateral_ratio_bps:u32be
|| btc_price_usd_cents:u64be || lock_sats:u64be ||
created_at_unix:u64be`` -- every term field bound, so a signature
for one vault's terms authorises no other mint. Note the Schnorr
halves sign different, human-readable messages
(``ledger.mint_message`` / ``ledger.burn_message``); the two halves
bind the same vault through different encodings. The ``vault_id`` inside the digest is the unified
canonical id (``ledger.derive_vault_id`` ==
``terms.rs::derive_vault_id``, golden-vector pinned in both
languages), so the id this digest binds names the same vault in
the Rust terms and the ledger row.
"""

import hashlib
import os
import selectors
import subprocess
import time
from collections import namedtuple

ML_DSA_65_PUBLIC_KEY_BYTES = 1_952
ML_DSA_65_SIGNATURE_BYTES = 3_309
BURN_DOMAIN = b"SATOSHI-MIRROR/ML-DSA-65/BURN/v1"
MINT_DOMAIN = b"SATOSHI-MIRROR/ML-DSA-65/MINT/v1"
_TIMEOUT_SECS = 30
_SEED_BYTES = 32
# Operator-CLI amount domains, mirroring ledger.py (which imports
# this module, so the constants are duplicated, not imported):
# a proposed vault's lock lives between the dust floor and
# MAX_MONEY, minted value and BTC price are positive cents, and
# the Class A collateral target is a floor, not a suggestion.
_MIN_VAULT_LOCK_SATS = 330
_MAX_VAULT_LOCK_SATS = 21_000_000 * 100_000_000
_CLASS_A_TARGET_CR_BPS = 18_000
# Legitimate output is tiny: verify prints nothing, pubkey one
# 3,904-char hex line, sign one 6,618-char hex line. Caps leave
# headroom while bounding what a broken binary can make us buffer.
_MAX_STDOUT_BYTES = 16 * 1024
_MAX_STDERR_BYTES = 4 * 1024
_STDERR_SNIPPET_CHARS = 200

_Proc = namedtuple("_Proc", "returncode stdout stderr")


class MldsaError(Exception):
    """Verifier unavailable or malformed input. Fail closed."""


def _vault_id_bytes(vault_id_hex):
    try:
        vault_id = bytes.fromhex(vault_id_hex)
    except (ValueError, TypeError) as exc:
        raise MldsaError(f"vault_id is not hex: {exc}")
    if len(vault_id) != 32:
        raise MldsaError(f"vault_id must be 32 bytes, got {len(vault_id)}")
    return vault_id


def _short_repr(value):
    """Bounded repr for a refusal; never a crash of its own.

    ``f"{value!r:.80}"`` builds the full repr first, so a
    5,001-digit integer raised Python's integer-string-limit
    ``ValueError`` out of the digest functions (and a huge-int
    asset or binary path did the same) instead of the
    ``MldsaError`` callers fail closed on -- reproduced
    2026-12-18.
    """
    if isinstance(value, int) and not isinstance(value, bool) \
            and value.bit_length() > 128:
        return f"<{value.bit_length()}-bit int>"
    try:
        return repr(value)[:80]
    except Exception:
        return f"<{type(value).__name__}>"


def _uint(value, bits, name):
    if not isinstance(value, int) or isinstance(value, bool) \
            or not 0 <= value < 2**bits:
        raise MldsaError(
            f"{name} out of u{bits} range: {_short_repr(value)}")
    # int(), not the caller's object: an int subclass can
    # override to_bytes and encode a different value than the
    # one just range-checked (reproduced 2026-12-18: 999
    # digested as 0).
    return int(value).to_bytes(bits // 8, "big")


def burn_digest(vault_id_hex, release_sats):
    """Canonical ML-DSA-65 burn message; mirrors pqc.rs exactly."""
    return hashlib.sha256(
        BURN_DOMAIN + _vault_id_bytes(vault_id_hex)
        + _uint(release_sats, 64, "release_sats")).digest()


def mint_digest(vault_id_hex, asset, minted_value_usd_cents,
                collateral_ratio_bps, btc_price_usd_cents, lock_sats,
                created_at_unix):
    """Canonical ML-DSA-65 mint message; mirrors pqc.rs exactly.

    ``lock_sats`` is the terms lock (the required lock recorded at
    propose), not whatever was actually funded: the Rust
    ``VaultTerms`` this encoding comes from knows only the terms.
    An overfunded vault therefore mints under the same signature;
    the excess stays locked and is released at burn.
    """
    # The length prefix counts bytes (pqc.rs: asset.len() on a
    # Rust String), so count bytes here too: a 200-char non-ASCII
    # asset is 400 bytes and must refuse, not prefix 200 over a
    # 400-byte field no Rust signer would reproduce.
    try:
        asset_bytes = asset.encode() if isinstance(asset, str) else b""
    except UnicodeEncodeError as exc:
        raise MldsaError(f"asset is not encodable UTF-8: {exc}")
    if not 0 < len(asset_bytes) < 256:
        raise MldsaError(
            f"asset must be 1..255 UTF-8 bytes, got "
            f"{len(asset_bytes)}: {_short_repr(asset)}")
    return hashlib.sha256(
        MINT_DOMAIN + _vault_id_bytes(vault_id_hex)
        + bytes([len(asset_bytes)]) + asset_bytes
        + _uint(minted_value_usd_cents, 64, "minted_value_usd_cents")
        + _uint(collateral_ratio_bps, 32, "collateral_ratio_bps")
        + _uint(btc_price_usd_cents, 64, "btc_price_usd_cents")
        + _uint(lock_sats, 64, "lock_sats")
        + _uint(created_at_unix, 64, "created_at_unix")).digest()


def find_binary(explicit=None):
    """Locate mirror-mldsa: explicit, env, then cargo build outputs.

    A named binary is a pin, not a hint: an explicit path or a set
    ``SATOSHI_MIRROR_MLDSA_BIN`` that is empty, missing, a directory
    or not executable refuses by name instead of silently falling
    through to a cargo build output the operator did not choose --
    the fallback would verify the ML-DSA-65 authorisation with a
    different (e.g. stale debug) binary than the one pinned. Only
    an unset variable and no explicit path reach the build outputs.
    """
    # A validated pin is returned absolute: a bare name such
    # as "mirror-mldsa" is checked against the working
    # directory by isfile/access, but Popen execs a slash-free
    # name through PATH -- so the file judged and the file run
    # were different binaries (reproduced 2026-12-18: the
    # pinned working-directory binary exited 1, a PATH binary
    # of the same name exited 0, and verify returned True for
    # both an explicit and an env pin).
    if explicit is not None:
        if isinstance(explicit, str) and os.path.isfile(explicit) \
                and os.access(explicit, os.X_OK):
            return os.path.abspath(explicit)
        raise MldsaError("mirror-mldsa binary not executable: "
                         f"{_short_repr(explicit)}")
    if "SATOSHI_MIRROR_MLDSA_BIN" in os.environ:
        env = os.environ["SATOSHI_MIRROR_MLDSA_BIN"]
        if os.path.isfile(env) and os.access(env, os.X_OK):
            return os.path.abspath(env)
        raise MldsaError(
            "SATOSHI_MIRROR_MLDSA_BIN is set but not an executable "
            f"file: {env!r} -- refusing to fall back to a build "
            "output the operator did not pin")
    candidates = []
    here = os.path.dirname(os.path.abspath(__file__))
    for profile in ("release", "debug"):
        candidates.append(os.path.join(
            here, "target", profile, "mirror-mldsa"))
    for path in candidates:
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    raise MldsaError(
        "mirror-mldsa binary not found (build it: "
        "cd prototype && cargo build --bin mirror-mldsa; or set "
        "SATOSHI_MIRROR_MLDSA_BIN) — refusing to record an "
        "unverified ML-DSA-65 authorisation")


def _hex_field(value, size, name):
    """Validate hex of exactly ``size`` bytes; return canonical form.

    ``bytes.fromhex`` tolerates whitespace and uppercase that the
    Rust ``hex::decode`` rejects, so what crosses to the binary is
    re-encoded from the validated bytes, never the caller's string.
    """
    if not isinstance(value, str):
        raise MldsaError(f"ML-DSA-65 {name} is not hex text: "
                         f"{type(value).__name__}")
    try:
        raw = bytes.fromhex(value)
    except ValueError as exc:
        raise MldsaError(f"ML-DSA-65 {name} is not hex: {exc}")
    if len(raw) != size:
        raise MldsaError(
            f"ML-DSA-65 {name} must be {size} bytes, got {len(raw)}")
    return raw.hex()


def _message_bytes(message):
    if isinstance(message, (bytes, bytearray, memoryview)):
        try:
            return bytes(message)
        except ValueError as exc:
            # A released memoryview: a refusal, not a crash.
            raise MldsaError(f"message is not readable bytes: {exc}")
    raise MldsaError(
        f"message must be bytes, got {type(message).__name__}")


def _stderr_snippet(stderr):
    return stderr.strip()[:_STDERR_SNIPPET_CHARS]


def _run(mode, lines, binary=None):
    """Run the binary with bounded output and a total deadline.

    ``subprocess.run(capture_output=True)`` buffers whatever the
    binary prints before any check sees it, and ``text=True``
    raises ``UnicodeDecodeError`` on non-UTF-8 output -- a crash,
    not a refusal. Here both pipes are drained under size caps,
    the whole exchange shares one deadline, and undecodable
    output is an ``MldsaError`` like every other malformation.
    """
    path = find_binary(binary)
    payload = ("\n".join(lines) + "\n").encode()
    try:
        proc = subprocess.Popen(
            [path, mode], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as exc:
        raise MldsaError(f"mirror-mldsa {mode} failed to run: {exc}")
    caps = {proc.stdout: _MAX_STDOUT_BYTES,
            proc.stderr: _MAX_STDERR_BYTES}
    buffers = {proc.stdout: bytearray(), proc.stderr: bytearray()}
    deadline = time.monotonic() + _TIMEOUT_SECS
    overflow = None
    selector = selectors.DefaultSelector()
    try:
        for stream in buffers:
            os.set_blocking(stream.fileno(), False)
            selector.register(stream, selectors.EVENT_READ)
        os.set_blocking(proc.stdin.fileno(), False)
        selector.register(proc.stdin, selectors.EVENT_WRITE)
        sent = 0
        stdin_closed_early = False
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                proc.kill()
                raise MldsaError(
                    f"mirror-mldsa {mode} timed out after "
                    f"{_TIMEOUT_SECS}s")
            for key, _ in selector.select(remaining):
                stream = key.fileobj
                if stream is proc.stdin:
                    try:
                        sent += os.write(
                            stream.fileno(), payload[sent:sent + 8192])
                    except BlockingIOError:
                        # Pipe momentarily full, not delivery:
                        # this used to mark the whole payload
                        # sent, truncating the input the verdict
                        # was then read from.
                        continue
                    except BrokenPipeError:
                        # The binary closed stdin before taking
                        # the whole input. Keep draining its
                        # output (the real binary does this when
                        # refusing oversize stdin, and its stderr
                        # says so), but no exit code from a
                        # process that never received the key,
                        # signature and message is a verdict:
                        # a silent exit-0 binary that closed
                        # stdin unread used to verify True, and
                        # sign returned its printed hex for a
                        # message it never saw (reproduced
                        # 2026-12-18, 40,000-byte message).
                        stdin_closed_early = True
                        selector.unregister(stream)
                        stream.close()
                        continue
                    if sent >= len(payload):
                        selector.unregister(stream)
                        stream.close()
                    continue
                try:
                    chunk = os.read(stream.fileno(), 8192)
                except BlockingIOError:
                    continue
                if not chunk:
                    selector.unregister(stream)
                    stream.close()
                    continue
                buffers[stream] += chunk
                if len(buffers[stream]) > caps[stream]:
                    overflow = ("stdout" if stream is proc.stdout
                                else "stderr")
                    proc.kill()
                    selector.close()
                    proc.wait()
                    raise MldsaError(
                        f"mirror-mldsa {mode} {overflow} exceeds "
                        f"{caps[stream]} bytes; refusing")
        try:
            returncode = proc.wait(
                timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise MldsaError(
                f"mirror-mldsa {mode} timed out after "
                f"{_TIMEOUT_SECS}s")
    finally:
        selector.close()
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            try:
                stream.close()
            except OSError:
                pass
    try:
        stdout = bytes(buffers[proc.stdout]).decode()
        stderr = bytes(buffers[proc.stderr]).decode()
    except UnicodeDecodeError as exc:
        raise MldsaError(
            f"mirror-mldsa {mode} output is not UTF-8: {exc}")
    if stdin_closed_early:
        raise MldsaError(
            f"mirror-mldsa {mode} closed stdin after {sent} of "
            f"{len(payload)} bytes (exit {returncode}); refusing "
            f"a verdict on input it never received: "
            f"{_stderr_snippet(stderr)}")
    return _Proc(returncode, stdout, stderr)


def verify(pubkey_hex, signature_hex, message, binary=None):
    """True/False for a well-formed check; MldsaError otherwise."""
    pubkey = _hex_field(pubkey_hex, ML_DSA_65_PUBLIC_KEY_BYTES,
                        "pubkey")
    signature = _hex_field(signature_hex, ML_DSA_65_SIGNATURE_BYTES,
                           "signature")
    proc = _run("verify",
                [pubkey, signature, _message_bytes(message).hex()],
                binary)
    if proc.returncode in (0, 1):
        # The real binary is silent on both streams; anything
        # printed means this is not (only) the verifier answering,
        # so its exit code authorises nothing.
        if proc.stdout or proc.stderr:
            raise MldsaError(
                f"mirror-mldsa verify printed output (exit "
                f"{proc.returncode}); refusing to treat it as a "
                f"verdict: {_stderr_snippet(proc.stdout + proc.stderr)}")
        return proc.returncode == 0
    raise MldsaError(
        f"mirror-mldsa verify error (exit {proc.returncode}): "
        f"{_stderr_snippet(proc.stderr)}")


def verify_burn(pubkey_hex, signature_hex, vault_id_hex, release_sats,
                binary=None):
    return verify(pubkey_hex, signature_hex,
                  burn_digest(vault_id_hex, release_sats), binary)


def verify_mint(pubkey_hex, signature_hex, vault_id_hex, asset,
                minted_value_usd_cents, collateral_ratio_bps,
                btc_price_usd_cents, lock_sats, created_at_unix,
                binary=None):
    return verify(pubkey_hex, signature_hex,
                  mint_digest(vault_id_hex, asset,
                              minted_value_usd_cents,
                              collateral_ratio_bps, btc_price_usd_cents,
                              lock_sats, created_at_unix), binary)


def _hex_output(proc, mode, size, name):
    if proc.returncode != 0:
        raise MldsaError(
            f"mirror-mldsa {mode} (exit {proc.returncode}): "
            f"{_stderr_snippet(proc.stderr)}")
    if proc.stderr:
        raise MldsaError(
            f"mirror-mldsa {mode} printed to stderr; refusing: "
            f"{_stderr_snippet(proc.stderr)}")
    text = proc.stdout.strip()
    if any(ch.isspace() for ch in text):
        raise MldsaError(
            f"mirror-mldsa {mode} output is not one hex value: "
            f"{text[:80]!r}")
    return _hex_field(text, size, name)


def pubkey_from_seed(seed_hex, binary=None):
    """Operator/test helper; the seed goes over stdin, never argv."""
    seed = _hex_field(seed_hex, _SEED_BYTES, "seed")
    proc = _run("pubkey", [seed], binary)
    return _hex_output(proc, "pubkey", ML_DSA_65_PUBLIC_KEY_BYTES,
                       "pubkey")


def sign(seed_hex, message, binary=None):
    """Operator/test helper; the seed goes over stdin, never argv."""
    seed = _hex_field(seed_hex, _SEED_BYTES, "seed")
    proc = _run("sign",
                [seed, _message_bytes(message).hex()], binary)
    return _hex_output(proc, "sign", ML_DSA_65_SIGNATURE_BYTES,
                       "signature")


def _canonical_cli_int(text):
    """One canonical decimal spelling for a digest-CLI integer.

    The same rule ``ledger._canonical_int`` applies to the ledger
    and oracle CLIs (duplicated here because the ledger imports
    this module, not the other way round): this CLI was the one
    Python entry point still calling ``int()`` directly, so
    ``burn-digest <id> 1_000``, ``+1000``, ``01000`` and
    Arabic-Indic digits all printed a digest silently
    (reproduced 2026-12-14) -- the amount in the command line
    and the runbook transcript then disagree in spelling with
    the value actually signed, and a composed command line can
    carry a value a reviewer reads as a different (or no)
    number. ASCII digits, an optional leading ``-`` (the domain
    gates in ``_uint`` still refuse negatives by name), no
    leading zeros.
    """
    digits = text[1:] if text.startswith("-") else text
    if (not digits or len(digits) > 4300
            or any(c not in "0123456789" for c in digits)
            or (len(digits) > 1 and digits[0] == "0")
            or text == "-0"):
        raise ValueError(
            f"{text!r} is not a canonical decimal integer "
            "(ASCII digits, optional leading '-', no leading "
            "zeros, no underscores or '+' sign)")
    return int(text)


def main(argv=None):
    """Operator CLI: the values no other command exposes.

    ``mirror-mldsa sign`` signs a message hex, but nothing else
    prints the canonical mint/burn digest to sign -- an operator
    following RUNBOOK.md would have had to write Python to produce
    the ML-DSA-65 half of a mint or burn. This prints them:

        python3 prototype/mldsa.py mint-digest <vault_id> <asset>
            <value_cents> <cr_bps> <btc_price_cents> <lock_sats>
            <created_at_unix>
        python3 prototype/mldsa.py burn-digest <vault_id> <release_sats>
    """
    import sys
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if len(args) == 3 and args[0] == "burn-digest":
            # Amount domains, not only spelling: a zero or
            # above-MAX_MONEY release printed a digest silently
            # (reproduced 2026-12-14), so the post-quantum half
            # could be signed over a burn the ledger must
            # refuse. mirror-vault now judges the same domains
            # for the Schnorr half; the library encoding stays
            # general, as pqc.rs is.
            release_sats = _canonical_cli_int(args[2])
            if not 1 <= release_sats <= _MAX_VAULT_LOCK_SATS:
                raise ValueError(
                    f"release_sats {release_sats} is outside "
                    f"1..{_MAX_VAULT_LOCK_SATS} (MAX_MONEY); no "
                    f"vault release lives there")
            print(burn_digest(args[1], release_sats).hex())
            return 0
        if len(args) == 8 and args[0] == "mint-digest":
            # The asset enters the digest as text, exactly as it
            # enters the Schnorr message mirror-vault signs, and
            # that binary refuses anything but the Phase 1 pair.
            # This CLI accepted any spelling -- ``mspy`` printed a
            # digest silently (reproduced 2026-12-14) -- so the
            # ML-DSA half could be signed over a message the
            # ledger, rebuilding from the vault's stored ``mSPY``,
            # must refuse: a valid signature indistinguishable in
            # the transcript from the real authorisation. The
            # library encoding stays general (pqc.rs is); the
            # operator CLI speaks Phase 1 only.
            if args[2] not in ("mSPY", "mAAPL"):
                raise ValueError(
                    f"Phase 1 assets are mSPY/mAAPL, got {args[2]}")
            (value_cents, cr_bps, btc_price_cents, lock_sats,
             created_at_unix) = [
                _canonical_cli_int(arg) for arg in args[3:]]
            # The propose domains (see burn-digest above): a
            # zero value, a sub-Class-A collateral target, a
            # zero BTC price or a dust/above-MAX_MONEY lock all
            # printed a digest for a vault propose must refuse.
            if value_cents < 1:
                raise ValueError(
                    "value_cents must be positive; a zero-value "
                    "mint authorises nothing the ledger can book")
            if cr_bps < _CLASS_A_TARGET_CR_BPS:
                raise ValueError(
                    f"cr_bps {cr_bps} is below the Class A target "
                    f"{_CLASS_A_TARGET_CR_BPS} bps; Phase 1 assets "
                    f"are Class A and the buffer is not negotiable")
            if btc_price_cents < 1:
                raise ValueError("btc_price_cents must be positive")
            if not _MIN_VAULT_LOCK_SATS <= lock_sats \
                    <= _MAX_VAULT_LOCK_SATS:
                raise ValueError(
                    f"lock_sats {lock_sats} is outside "
                    f"{_MIN_VAULT_LOCK_SATS}..{_MAX_VAULT_LOCK_SATS} "
                    f"(dust floor..MAX_MONEY); no vault lock "
                    f"lives there")
            print(mint_digest(
                args[1], args[2], value_cents, cr_bps,
                btc_price_cents, lock_sats,
                created_at_unix).hex())
            return 0
    except (MldsaError, ValueError) as exc:
        print(f"mldsa: {exc}", file=sys.stderr)
        return 2
    print("usage: mldsa.py mint-digest <vault_id_hex> <asset> "
          "<value_cents> <cr_bps> <btc_price_cents> <lock_sats> "
          "<created_at_unix> | burn-digest <vault_id_hex> "
          "<release_sats>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
