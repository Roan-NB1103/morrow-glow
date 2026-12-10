# 2026-12-10 — ADR-0001 architecture baseline

- **PR:** [#5](https://github.com/Roan-NB1103/morrow-glow/pull/5) (draft), branch `claude/m0-adr-0001-architecture`
- **Milestone:** M0, Week 1 deliverable "ADR-001 architecture"

## Summary

`docs/adr/0001-architecture.md` (Proposed; Accepted on merge): one control plane as the only policy enforcement point, separate models with one identity graph, adapters at every upstream, MetricFlow as metric authority, loopback-first Compose runtime, code execution as its own trust zone. Includes a Z0–Z5 trust-zone diagram, boundary/threat/control table, repository layout, upstream verification status and a week-by-week validation plan. Everything is planned architecture; nothing is verified beyond ADR-0002's RustFS checks.

## Evidence

Script check: every Core component of `GRAND_DESIGN.md` §2 appears in the ADR; relative links resolve; template sections present. The Mermaid diagram renders with mermaid-cli and fails on a deliberately broken edge. `pre-commit run --all-files`: Passed.

## Waiting on the founder

- Review the decisions, especially the three that go beyond `GRAND_DESIGN.md` (listed in the PR), and accept PR #5.
