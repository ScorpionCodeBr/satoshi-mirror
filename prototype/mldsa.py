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
- binary exit 1 -> ``False`` (signature does not verify);
- binary exit 0 -> ``True``.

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
import subprocess

ML_DSA_65_PUBLIC_KEY_BYTES = 1_952
ML_DSA_65_SIGNATURE_BYTES = 3_309
BURN_DOMAIN = b"SATOSHI-MIRROR/ML-DSA-65/BURN/v1"
MINT_DOMAIN = b"SATOSHI-MIRROR/ML-DSA-65/MINT/v1"
_TIMEOUT_SECS = 30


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


def _uint(value, bits, name):
    if not isinstance(value, int) or isinstance(value, bool) \
            or not 0 <= value < 2**bits:
        raise MldsaError(f"{name} out of u{bits} range: {value!r}")
    return value.to_bytes(bits // 8, "big")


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
    if not isinstance(asset, str) or not 0 < len(asset) < 256:
        raise MldsaError(f"asset must be 1..255 chars: {asset!r}")
    return hashlib.sha256(
        MINT_DOMAIN + _vault_id_bytes(vault_id_hex)
        + bytes([len(asset)]) + asset.encode()
        + _uint(minted_value_usd_cents, 64, "minted_value_usd_cents")
        + _uint(collateral_ratio_bps, 32, "collateral_ratio_bps")
        + _uint(btc_price_usd_cents, 64, "btc_price_usd_cents")
        + _uint(lock_sats, 64, "lock_sats")
        + _uint(created_at_unix, 64, "created_at_unix")).digest()


def find_binary(explicit=None):
    """Locate mirror-mldsa: explicit, env, then cargo build outputs."""
    if explicit:
        if os.path.isfile(explicit) and os.access(explicit, os.X_OK):
            return explicit
        raise MldsaError(f"mirror-mldsa binary not executable: {explicit}")
    candidates = []
    env = os.environ.get("SATOSHI_MIRROR_MLDSA_BIN")
    if env:
        candidates.append(env)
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


def _run(mode, lines, binary=None):
    path = find_binary(binary)
    try:
        proc = subprocess.run(
            [path, mode], input="\n".join(lines) + "\n",
            capture_output=True, text=True, timeout=_TIMEOUT_SECS)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MldsaError(f"mirror-mldsa {mode} failed to run: {exc}")
    return proc


def verify(pubkey_hex, signature_hex, message, binary=None):
    """True/False for a well-formed check; MldsaError otherwise."""
    for name, value, size in (
            ("pubkey", pubkey_hex, ML_DSA_65_PUBLIC_KEY_BYTES),
            ("signature", signature_hex, ML_DSA_65_SIGNATURE_BYTES)):
        try:
            raw = bytes.fromhex(value)
        except (ValueError, TypeError) as exc:
            raise MldsaError(f"ML-DSA-65 {name} is not hex: {exc}")
        if len(raw) != size:
            raise MldsaError(
                f"ML-DSA-65 {name} must be {size} bytes, got {len(raw)}")
    proc = _run("verify", [pubkey_hex, signature_hex, message.hex()],
                binary)
    if proc.returncode == 0:
        return True
    if proc.returncode == 1:
        return False
    raise MldsaError(
        f"mirror-mldsa verify error (exit {proc.returncode}): "
        f"{proc.stderr.strip()}")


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


def pubkey_from_seed(seed_hex, binary=None):
    """Operator/test helper; the seed goes over stdin, never argv."""
    proc = _run("pubkey", [seed_hex], binary)
    if proc.returncode != 0:
        raise MldsaError(f"mirror-mldsa pubkey: {proc.stderr.strip()}")
    return proc.stdout.strip()


def sign(seed_hex, message, binary=None):
    """Operator/test helper; the seed goes over stdin, never argv."""
    proc = _run("sign", [seed_hex, message.hex()], binary)
    if proc.returncode != 0:
        raise MldsaError(f"mirror-mldsa sign: {proc.stderr.strip()}")
    return proc.stdout.strip()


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
            print(burn_digest(args[1], int(args[2])).hex())
            return 0
        if len(args) == 8 and args[0] == "mint-digest":
            print(mint_digest(args[1], args[2], int(args[3]),
                              int(args[4]), int(args[5]), int(args[6]),
                              int(args[7])).hex())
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
