# 2026-12-10 — Telemetry-off inventory

- **PR:** [#9](https://github.com/Roan-NB1103/morrow-glow/pull/9) (draft), branch `claude/m0-telemetry-inventory`
- **Milestone:** M0, roadmap W2 deliverable "telemetry-off inventory per component"

## Summary

`docs/security/telemetry-inventory.md` records, per Core component, the default outbound behavior, the switch per examined version, the evidence and the status. `tools/observe-egress.sh` measures a container's DNS questions and outbound attempts from start-up; `tools/observe-egress-controls.sh` is its self-test. ADR-0002's telemetry row now holds the measured result.

## Evidence

- Self-test: 7/7 ok, exit 0, about 26 s. Mutants without DNS decoding or SYN detection fail it (exit 1).
- RustFS 1.0.7 at defaults: `version.rustfs.com.` queried; with `RUSTFS_CHECK_UPDATE=false`: nothing (90 s idle; 60 s with S3 put/get).
- PostgreSQL 18.7-alpine: nothing in 90 s.
- Polaris 1.9.1 at defaults: `metadata.google.internal.` queried (also with `NO_GCE_CHECK=true`).
- gitleaks v8.30.1 and actionlint 1.7.12: nothing.
- pre-commit (gitleaks, actionlint, zizmor): Passed.

## Findings

F1 RustFS update check (fixed in PR #7). F2 Polaris GCP metadata lookup, F3 Polaris root secret in stdout, F4 Polaris in-memory persistence: open for W3. F5 Dagster browser-side telemetry: open for W7.

## Waiting on the founder

- Review the inventory's "Rules" section (process proposal).
- F2 and preview stage 2 (ADR-0004): no or a minimal VM service account and metadata blocked from containers, to be decided with the stage-2 spending approval.
