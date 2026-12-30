# Copy-Paste Open-Source Security Audit Grant Application (`Satoshi Mirror`)

**Target Programs (Free / Non-Profit):** [OpenSats](https://opensats.org/apply) · [Vinteum (LATAM/Brazil)](https://vinteum.org/) · [OSTIF](https://ostif.org/)

- **Project:** `Satoshi Mirror` (`https://github.com/ScorpionCodeBr/satoshi-mirror`) — MIT License, Release `v1.0.0-design`
- **Summary:** Open-source Bitcoin-collateralized synthetic mirror-asset protocol with Rust vault prototype (`prototype/vault/`), 20/20 closed v1.0 ruler slices, oracle & post-quantum wrapping specs (`ORACLE_SPEC.md`, `QUANTUM_WRAP_SPEC.md`), 38 test files, and automated RustSec/Bandit pre-audit CI (0 advisories).
- **Requested Support:** Independent cryptographic and economic review of vault settlement and oracle bounds prior to public Bitcoin testnet deployment.
- **Reproducibility:** `pytest` + `cargo test --manifest-path prototype/Cargo.toml` + `.github/workflows/security-audit.yml` (all green).
