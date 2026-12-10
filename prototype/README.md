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
| `vault/src/terms.rs` | `VaultTerms` — integer-satoshi mint math (WP2 step 1) |
| `vault/src/musig.rs` | MuSig2 key aggregation for the Taproot 2-of-2 key (WP2 step 2, first slice) |
| `vault/src/taproot.rs` | BIP 341 output-key tweak + bech32m P2TR funding address (WP2 step 2, second slice) |
| `vault/src/lib.rs` | Crate root |

Not built yet (next slices): the lock transaction, the ML-DSA-65
hybrid authorisation half, the single-oracle attestation service
(WP3), and the Python CLI + local ledger (WP4).

## Run

```bash
cargo test            # 15 tests, all passing
cargo clippy --all-targets
cargo fmt --check
```

The Python suite is unchanged by this batch:

```bash
cd .. && python3 simulate.py && python3 -m unittest discover -s tests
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

## Signet wallets (WP1)

Mirror's own wallets on the shared node, separate from SATD's and
SFD's so each project's test coins stay accounted separately:

| Wallet | First address | Balance |
|---|---|---|
| `mirror-user` | `tb1q34z3l6739aqqfeuqvcfhtha7hp7zw35pn7g4cj` | 0 (unfunded — faucet blocked, see below) |
| `mirror-hp` | `tb1qfcd449mq4jzglm9ess9ykqjhua4f7npzrymrmd` | 0 (unfunded) |

Faucet status (2026-12-10): signetfaucet.com's Turnstile captcha
still blocks the form, and Álesson was already asked for the coins
by the BTCDOWN loop — no new ask sent. The US$ 10 demo mints need
37,895 sats each (4 requests at the 10,000-sat maximum rate, or 1
Babylon Discord request of 102,000 sats).
