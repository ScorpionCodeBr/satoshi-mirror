# External Security Audit Scope — Satoshi Mirror (`v1.0.0-design`)

## 1. Automated Pre-Audit Coverage
- **RustSec advisory scan (`prototype/Cargo.lock`):** automated via `.github/workflows/security-audit.yml`.
- **Simulation & ruler verification:** 38 test files + `V1_RULER.md` (20/20 slices closed).
- **Python static security scan:** `bandit -lll simulate.py`.

## 2. In-Scope Artifacts for Independent Auditors
- `prototype/vault/` — Rust vault & settlement engine.
- `ORACLE_SPEC.md`, `QUANTUM_WRAP_SPEC.md`, and `simulate.py` — synthetic mirror asset pricing, collateralization, and post-quantum wrapping boundaries.

## 3. Open-Source Bitcoin Audit Grant Pathways
- **[OpenSats](https://opensats.org/apply)**, **[Vinteum](https://vinteum.org/)**, **[Brink](https://brink.dev/)**, **[Spiral](https://spiral.xyz/)**, and **[OSTIF](https://ostif.org/)**.
