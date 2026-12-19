#!/usr/bin/env python3
"""WP6 — simultaneous-shock and insurance-fund draw demonstration.

Runs the PHASE1_PLAN.md WP6 scenario end to end on the local ledger
with crafted attestations (no real crash, no Signet, no funds):
a US$ 10,000 mSPY position at 200% CR, the insurance fund exactly
at its 5% target, then BTC -50% and mSPY +10% at once. The vault
falls to 90.91% CR (simulate.py cr_after(2.00, -0.50, +0.10)), the
fund pays what it can, and the remainder is a recorded haircut --
the vault ends DEFAULTED, not settled.

Honest arithmetic the demo makes visible: the mint fee contributes
US$ 5.00 to the fund (50% of the 0.10% fee, WHITEPAPER.md fee
table); reaching the US$ 499.50 target needs an operator seed of
US$ 494.50. Fees alone need ~100x supply turnover to fill a 5%
fund, so a young fund is seeded or it is below target -- status
reports the shortfall instead of hiding it.

Test keys only (oracle secret 3, owner secret 7, ML-DSA-65 seed
``42``x32), same fixtures as tests/test_ledger.py. The mint's
ML-DSA-65 half is signed and verified by the real Rust
``mirror-mldsa`` binary (build it first: ``cd prototype && cargo
build --bin mirror-mldsa``); without it the demo refuses to mint,
fail-closed like the ledger. Run: python3 prototype/wp6_shock_demo.py
"""

import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ledger as L  # noqa: E402
import mldsa  # noqa: E402

NOW = 1_766_000_000
BTC_CENTS = 4_750_000   # US$ 47,500 (simulate.py BTC_USD)
SPY_CENTS = 72_436      # US$ 724.36, 8 Dec 2026 close


def _sign(secret_int, message, aux=b"\x00" * 32):
    """BIP 340 signing, demo fixtures only (ledger.py is verify-only)."""
    point = L._point_mul(L._G, secret_int)
    d = secret_int if point[1] % 2 == 0 else L._N - secret_int
    pubkey = point[0].to_bytes(32, "big")
    t = (d ^ int.from_bytes(
        L._tagged_hash("BIP0340/aux", aux), "big")).to_bytes(32, "big")
    rand = L._tagged_hash("BIP0340/nonce", t + pubkey + message)
    k0 = int.from_bytes(rand, "big") % L._N
    r_point = L._point_mul(L._G, k0)
    k = k0 if r_point[1] % 2 == 0 else L._N - k0
    r_bytes = r_point[0].to_bytes(32, "big")
    e = int.from_bytes(L._tagged_hash(
        "BIP0340/challenge", r_bytes + pubkey + message), "big") % L._N
    sig = r_bytes + ((k + e * d) % L._N).to_bytes(32, "big")
    return pubkey.hex(), sig.hex()


def signed_attestation(asset, price_cents):
    kind = "twap" if asset == "BTCUSD" else "official_close"
    att = {
        "asset": asset, "price_usd_cents": price_cents,
        # Measured dispersion, as the live two-source producer
        # publishes: 0 (unknown) now refuses at mint/liquidate.
        "confidence_bps": 10, "kind": kind,
        "window_secs": 60 if kind == "twap" else 0,
        # Crafted prices, but the slug must name the Phase 1
        # two-source path or mint/liquidate refuse the print
        # (ORACLE_SPEC.md section 2); the demo oracle is pinned
        # in-state and this ledger is never WP5 evidence.
        "source": ("kraken-coinbase" if asset == "BTCUSD"
                   else "nasdaq-yahoo"),
        "observed_at_unix": NOW - 60,
        "expires_at_unix": NOW - 60 + 86_400,
    }
    digest = hashlib.sha256(
        L.attestation_canonical_json(att).encode()).digest()
    pubkey, sig = _sign(3, digest)
    return {"attestation": att, "oracle_pubkey": pubkey, "signature": sig}


USAGE = "usage: wp6_shock_demo.py (no arguments)"

# Expected outcome, recomputed independently of the ledger:
# debt = round_half_up(1,000,000 * 79,679 / 72,436) = 1,099,992
# cents (the +10% print floors to 79,679), collateral =
# 2,000,000 / 2 = 1,000,000, gap 99,992, fund at its 5% target
# on the 999,000-cent net supply = 49,950, haircut the rest.
# NOTE the supply/debt asymmetry this exposes, decided
# 2026-12-18: the design (WHITEPAPER.md section 7.1, booked so
# in mirror_chain.py) pays the mint fee in qBTC on top, so the
# minter receives V and supply = debt = V. This Phase 1 ledger
# instead nets the fee out of minted accounting, as its own
# plan specified: supply 999,000, debt gross (1,000,000
# scaled), target 5% of net. Conservative toward holders; a
# liquidation gap can be overstated by at most the scaled fee
# (1,100 cents here). Unifying the prototype needs a state
# migration and is a recorded queue item.
EXPECTED = {"state": "DEFAULTED", "cr_bps": 9_091,
            "debt_cents": 1_099_992,
            "collateral_cents": 1_000_000,
            "fund_draw_cents": 49_950, "haircut_cents": 50_042}


def check_outcome(state, liq):
    """Problems with the shock outcome, [] when it is exact.

    Plain comparisons, never ``assert``: until 2026-12-18 the
    demo's only checks were asserts, so ``python3 -O`` stripped
    every one and a tampered/wrong outcome still printed
    "WP6 demo OK" and exited 0 (reproduced). Conservation is
    checked too: debt = collateral + draw + haircut.
    """
    got = {"state": state, **{k: liq.get(k) for k in EXPECTED
                              if k != "state"}}
    problems = [f"{k}: got {got[k]!r}, expected {v!r}"
                for k, v in EXPECTED.items() if got[k] != v]
    parts = [liq.get(k) for k in ("debt_cents", "collateral_cents",
                                  "fund_draw_cents", "haircut_cents")]
    if all(isinstance(x, int) for x in parts) \
            and parts[0] != sum(parts[1:]):
        problems.append(
            f"conservation: debt {parts[0]} != collateral + draw "
            f"+ haircut {sum(parts[1:])}")
    return problems


def main(argv=None):
    # No-argument gate: until 2026-12-14 every argument was
    # silently ignored -- ``--help`` ran the full demo and
    # exited 0, and a script passing e.g. ``--dry-run`` or a
    # ledger path believed it had rehearsed or recorded
    # something the in-memory demo never touched. Refuse by
    # name before any key or ledger work; --help prints usage.
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if args:
        print(f"wp6 demo: takes no arguments, got "
              f"{' '.join(args)!r}; {USAGE}", file=sys.stderr)
        return 2
    try:
        return _demo()
    except L.LedgerError as exc:
        # An engine refusal is a demo result, not a crash:
        # until 2026-12-18 it escaped as a raw traceback
        # (reproduced with a shock above the liquidation line).
        print(f"wp6 demo: ledger refused: {exc}", file=sys.stderr)
        return 1


def _demo():
    oracle_pubkey = signed_attestation("mSPY", SPY_CENTS)["oracle_pubkey"]
    owner_point = L._point_mul(L._G, 7)
    owner_pubkey = (bytes([0x02 | (owner_point[1] & 1)])
                    + owner_point[0].to_bytes(32, "big")).hex()

    led = L.Ledger()
    # Pin the demo oracle in state, as the operator path requires:
    # mint/liquidate then refuse any self-declared signer.
    led.pin_oracle(oracle_pubkey, NOW)
    # Bind the demo ML-DSA-65 key at propose, as the operator path
    # requires: mint then refuses any self-declared signer.
    mldsa_seed = "42" * 32
    try:
        mldsa_pubkey = mldsa.pubkey_from_seed(mldsa_seed)
    except mldsa.MldsaError as exc:
        raise SystemExit(f"wp6 demo: {exc}") from exc
    vault = led.propose("mSPY", 1_000_000, BTC_CENTS, NOW, owner_pubkey,
                        cr_bps_target=20_000,
                        mldsa_pubkey_hex=mldsa_pubkey)
    led.lock(vault["vault_id"], "ab" * 32,
             vault["required_lock_sats"], 1, NOW)
    # Hybrid mint authorisation, both halves real: owner Schnorr
    # over mint_message + ML-DSA-65 over the canonical mint digest.
    owner_xonly, mint_sig = _sign(
        7, hashlib.sha256(L.mint_message(vault)).digest())
    try:
        mldsa_sig = mldsa.sign(mldsa_seed, mldsa.mint_digest(
            vault["vault_id"], vault["asset"],
            vault["minted_value_usd_cents"],
            vault["collateral_ratio_bps"],
            vault["btc_price_usd_cents_at_propose"],
            vault["required_lock_sats"], vault["created_at_unix"]))
    except mldsa.MldsaError as exc:
        raise SystemExit(f"wp6 demo: {exc}") from exc
    led.mint(vault["vault_id"], signed_attestation("mSPY", SPY_CENTS),
             oracle_pubkey, NOW,
             signed_btc_attestation=signed_attestation(
                 "BTCUSD", BTC_CENTS),
             user_pubkey_hex=owner_xonly,
             schnorr_signature_hex=mint_sig,
             mldsa_signature_hex=mldsa_sig,
             mldsa_pubkey_hex=mldsa_pubkey)
    st = led.status()
    print("after mint (US$ 10,000 mSPY at 200% CR):")
    print(json.dumps(st, indent=2, sort_keys=True))
    seed = st["insurance_shortfall_cents"]
    led.fund_insurance(seed, NOW)
    print(f"operator seeds the fund to target: +{seed} cents "
          f"(mint fee contributed {st['insurance_fees_cents']})")

    btc = signed_attestation("BTCUSD", BTC_CENTS // 2)          # -50%
    asset = signed_attestation("mSPY", SPY_CENTS * 110 // 100)  # +10%
    led.liquidate(vault["vault_id"], btc, asset, oracle_pubkey, NOW)
    liq = vault["liquidation"]
    print("\nafter simultaneous shock (BTC -50%, mSPY +10%):")
    print(f"vault state: {vault['state']}")
    # Percent derived from the measured bps, never a literal:
    # a mutated shock used to print "CR 7273 bps (90.91%)".
    print(f"CR {liq['cr_bps']} bps ({liq['cr_bps'] / 100:.2f}%), "
          f"debt {liq['debt_cents']} "
          f"cents, collateral {liq['collateral_cents']} cents")
    print(f"fund draw {liq['fund_draw_cents']} cents, "
          f"haircut {liq['haircut_cents']} cents")
    print(json.dumps(led.status(), indent=2, sort_keys=True))

    problems = check_outcome(vault["state"], liq)
    if problems:
        print("wp6 demo: outcome does not match the independent "
              "recomputation: " + "; ".join(problems),
              file=sys.stderr)
        return 1
    # simulate.py section (d) is a different scenario (US$ 1M
    # supply at CR 95%/90%); this demo is consistent with its
    # arithmetic, it does not reproduce its numbers -- the old
    # "matches simulate.py section (d)" claimed more than that.
    print("\nWP6 demo OK: draw visible, haircut recorded, "
          "exact against the independent recomputation above "
          "(consistent with, not identical to, simulate.py "
          "section (d)).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
