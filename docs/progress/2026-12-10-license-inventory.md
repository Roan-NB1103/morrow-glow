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

## Review 2026-12-11

Founder-requested re-review after #4, #7, #10 and #11 were merged (`main` merged into this branch):

- **Would have failed after merging:** with this PR and the W2 spike (#12) both on `main`, the offline check failed, because the spike pins Apache Polaris 1.9.1 by digest and the inventory listed Polaris only as an unpinned `latest` candidate. Polaris is now `proposed` with the spike's digest; the license label was checked on that digest.
- **Stale status:** PostgreSQL and the Rust toolchain are now `pinned` (on `main` since #7 and #4); notes no longer say "arrives with PR #7"; the secrets entry no longer says `init` was planned for W2.
- **Check tightened:** an `image:` in a tracked YAML file without a digest now fails (before, an unpinned image escaped both the inventory and the pinning rule), and a `pinned` entry fails if any file it names is missing (before, only if all were missing).
- Evidence: offline check exit 0 on this branch and on `main` + #8 + #12 (one warning: set Polaris to `pinned` once #12 is merged); online license watch exit 0 (24 entries, 4 manual); negative tests for both new rules fail as expected.

## Update 2026-12-11: Polaris Playground service (#16)

- **Admin tool image added** (`apache/polaris-admin-tool:1.9.1`, Apache-2.0 label, UBI base): the Playground runs it as a one-shot bootstrap job in draft PR #16. The Polaris server entry now also names `deployments/compose/compose.yaml`.
- **Proposed pins on other branches:** a `proposed` entry whose named file exists without the pin was an error, so this PR and #16 could not both pass the check on their own. It is now a note. The warning "set status to pinned" now fires only when every named file carries the pin.
- **Checked with files from the other PRs overlaid:**

  | Overlay | Exit | Output |
  |---|---|---|
  | #12 | 0 | notes only |
  | #16 | 0 | warns that the admin tool can be set to `pinned` |
  | #12 + #16 | 0 | warns for both entries |
  | Admin tool set to `pinned` without #16 | 1 | fails: pin not found in the compose file |
