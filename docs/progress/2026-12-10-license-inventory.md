# 2026-12-10 — Dependency and license inventory with license watch

- **PR:** [#8](https://github.com/Roan-NB1103/morrow-glow/pull/8) (draft), branch `claude/m0-license-inventory`
- **Milestone:** M0, Week 2 deliverable "dependency/license inventory with license-watch field"

## Summary

`docs/dependencies/inventory.toml` (24 entries: every Core concern of `GRAND_DESIGN.md` §2, pinned tooling, demo data) and `tools/license_watch.py`: offline checks of fields, Core coverage and pins (also a pre-commit hook); `--online` compares recorded licenses with PyPI, crates.io, npm and image labels. CI workflow staged in `.github/workflows-pending/license-watch.yml`. Finding: the Apache Polaris image is built on Red Hat UBI (UBI EULA), which matters only if the project ever redistributes a rebuilt image.

## Evidence

Offline and online checks pass (15 licenses confirmed upstream, 4 manual). Negative cases fail as intended: changed recorded license, removed entry, changed pin, invalid status (exit 1); unknown package (exit 2). `pre-commit run --all-files`: Passed.

## Waiting on the founder

- Move `license-watch.yml` into `.github/workflows/` on the PR branch; optionally make it a required check.
- Review and accept PR #8.
