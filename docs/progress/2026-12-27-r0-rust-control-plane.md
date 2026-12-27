# R0 step c, Rust part 1: the Control Plane

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/126
- Summary: the Control Plane's bare numbers become named constants with their reason; its default listen port comes from `morrow-glow-defaults`; `runs.rs` uses the SDK's `Timestamp` and `metadata-core`'s `Uuid` instead of its own copies of the civil-date algorithm and the UUID check; the API's page sizes and lengths are compared with `openapi.json` by a new contract test. `tools/magic_numbers.py` no longer reports Rust test modules or strings over several lines (2 new tests). Design recorded in ADR-0022 (exceptions, consequences) and `docs/architecture/components.md`.
- Evidence (measured 2026-12-27): `cargo clippy --workspace --all-targets -D warnings` clean; `cargo test --workspace` 173 passed (171 on `main`, plus the 2 contract tests; no existing test changed apart from `cargo fmt` of `crates/defaults/tests/values.rs`, left unformatted by #125); `morrow-glow:local` builds; bare numbers in `crates/control-plane/src`: 50 before, 0 after (`magic_numbers.py report`; 669 to 619 in the repository with the tool change).
- Behaviour change: a time outside 1970–9999 is written as the nearest bound.
- Open: the dbt run directory format (7 hex digits, op name up to 128) is shared with `demo/dagster/scripts/dbt_runs.py`; it moves to `config/defaults.env` with the Python area, once its upstream source is confirmed.
- Waits on the founder: review. Next: the CLI and the extractors (Rust part 2).
