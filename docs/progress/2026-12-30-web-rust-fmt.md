# 2026-12-30: the web UI's Rust server formatted, and checked by the staged Rust workflow

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/160
- Summary: `cargo fmt --check` failed on `main` (`0080b41`) in `apps/web/src/server.rs`, one test line; formatting only, no behaviour change. `apps/web` is its own Cargo workspace, so `cargo fmt --all` and `cargo test --workspace` at the root leave it out, and no commit hook runs `cargo fmt`. The staged `rust.yml` now also runs cargo-deny, format, lint and tests there.
- Also fixed in `rust.yml`: its last step, `cargo test --workspace --locked -- --ignored`, fails on `main` since the object store tests (`objects_live.rs`) were added, because only `tests/objects/run.sh` sets up what they need. The step now names the `doctor` tests, and a new step runs that script.
- Earlier reports of "36 suites pass" on `main` did not cover this workspace (39 tests in 11 suites).
- Evidence: see the PR. Not run: the workflow on GitHub (it runs first after the founder moves it).
- Waits on the founder: review, then move `rust.yml` into `.github/workflows/`.
