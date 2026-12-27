# 2026-12-27: R0 step (a), inventory of bare numbers

- PR: see the pull request that adds this file.
- Founder decision (agent session, 2026-12-27): shared values in `config/defaults.env`; names that carry meaning and unit; generated constant modules with the description as doc comment, so code is readable without opening the defaults file (ADR-0022, Accepted).
- Added: `tools/magic_numbers.py` (`report`, `report --by-file`, `check`), `tools/magic_numbers_allow.toml` (4 entries, each with a reason), 14 unit tests.

## Inventory on `main` (measured with the tool, 2026-12-27)

751 bare numbers. By language: shell 244, Python 148, Compose 137, Rust 123, TypeScript 96, Dockerfile 3. By area: `deployments/compose` 249, `apps/web` 111, `demo/generator` 106, `crates/control-plane` 60, `demo/dagster` 51, `tools` 55, `demo/ingestion` 32, `demo/dbt` 31, other 56.

Configuration values that recur across languages (moved in step b): ports 9000, 8000, 3000, 8090, 5432, 4000; container user ids 10001, 10000, 10030, 70.

Found while reading (estimated, fixed in step c): `crates/control-plane/src/runs.rs` repeats the civil-date algorithm of `crates/connector-sdk/src/time.rs`; it should call the one in the SDK.

## Next

Step b: `config/defaults.env`, the generator for Rust, Python and TypeScript and its drift check.
