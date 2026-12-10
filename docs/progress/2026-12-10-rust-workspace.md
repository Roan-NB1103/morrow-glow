# 2026-12-10 — Rust workspace skeleton and fmt/clippy/test CI

- **PR:** [#4](https://github.com/Roan-NB1103/morrow-glow/pull/4) (draft), branch `claude/m0-rust-workspace`
- **Milestone:** M0, Week 1 deliverable "Rust workspace skeleton + fmt/clippy/test CI"

## Summary

Cargo workspace (edition 2024, no external crates, unsafe forbidden) with one provisional CLI binary that answers `--help` and `--version` only; Rust 1.97.0 pinned in `rust-toolchain.toml`; CI workflow staged in `.github/workflows-pending/rust.yml`.

## Evidence

Fresh clone: fmt, clippy `-D warnings` and 12 tests pass; misformatting, `dbg!`, a failing test, an `unsafe` block and an unlocked dependency change each fail. Details in the PR description.

## Waiting on the founder

- Move `rust.yml` into `.github/workflows/` on the PR branch; then add `Rust fmt, clippy and tests` as a required check.
- Review and accept PR #4.
