# R0 step c, Rust part 2: the CLI, the extractors and metadata-core

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/127
- Summary: the CLI's default web port (`MG_WEB_PORT` unset) and its help text come from `MG_WEB_CONTAINER_PORT`; the dlt extractor checks table UUIDs with `metadata-core`'s `Uuid::parse_canonical` instead of its own copy; the extractors' formats and limits, and the part counts of canonical keys, are named constants with their reason. `tools/magic_numbers.py` reads a Rust `type` alias as a definition (1 new test). Design recorded in ADR-0022 (consequences) and `docs/architecture/components.md`.
- Evidence (measured 2026-12-27): `cargo clippy --workspace --all-targets -D warnings` clean; `cargo test --workspace` 173 passed, as on `main`, no test changed; bare numbers in the Cargo workspace 0 (22 before this PR: dbt 3, dlt 10, `key.rs` 9), repository 619 to 597.
- Open: the dlt name length (63, `ingest.py` `NAME`) and the dbt run directory format (`dbt_runs.py` `RUN_DIR`) are shared with Python and move to `config/defaults.env` with the Python area. `tools/frame/start.sh` still has `web_port=8000` (shell, missed in #125): fixed in its own PR.
- Waits on the founder: review. Next: Python, then the web UI.
