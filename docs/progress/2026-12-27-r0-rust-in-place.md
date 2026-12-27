# R0: single-use Rust values back in place

- PR: (opened with this file), on `claude/r0-rust-in-place`, stacked on #130 (it needs that PR's inventory tool, which counts a number with a comment on its line as explained)
- Summary: the rule of AGENTS.md section 5 and ADR-0022 decision 6 as revised in #130, applied to the constants that #126 and #127 added. Back in place with a comment: `HEX_RADIX` (two files), `READ_CHUNK_BYTES`, `DBT_RUN_DIR_PARTS`, the dlt load ID digits and `SHA256_HEX_CHARS`, the dbt `MAX_FRACTION_DIGITS`, the canonical key's `CATALOG_PARTS` chain. Kept: limits and timeouts, the API page sizes that `tests/openapi_limits.rs` checks against the OpenAPI document, values used several times, and the dbt run directory and dlt name lengths that are shared with Python. Fixed: #127 had inserted a constant between `parse_time`'s doc comment and the function in `connectors/dbt`, so the comment described the constant.
- Evidence (measured 2026-12-27): `cargo clippy --workspace --all-targets -D warnings` clean; `cargo test --workspace` 173 passed, as on `main`; no bare number in the Cargo workspace.
- Waits on the founder: review.
