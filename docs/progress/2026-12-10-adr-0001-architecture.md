# 2026-12-10 — ADR-0001 architecture baseline

- **PR:** [#5](https://github.com/Roan-NB1103/morrow-glow/pull/5) (draft), branch `claude/m0-adr-0001-architecture`
- **Milestone:** M0, Week 1 deliverable "ADR-001 architecture"

## Summary

`docs/adr/0001-architecture.md` (Proposed; Accepted on merge): one control plane as the only policy enforcement point, separate models with one identity graph, adapters at every upstream, MetricFlow as metric authority, loopback-first Compose runtime, code execution as its own trust zone. Includes a Z0–Z5 trust-zone diagram, boundary/threat/control table, repository layout, upstream verification status and a week-by-week validation plan. Everything is planned architecture; nothing is verified beyond ADR-0002's RustFS checks.

## Evidence

Script check: every Core component of `GRAND_DESIGN.md` §2 appears in the ADR; relative links resolve; template sections present. The Mermaid diagram renders with mermaid-cli and fails on a deliberately broken edge. `pre-commit run --all-files`: Passed.

## Waiting on the founder

- Review the decisions, especially the three that go beyond `GRAND_DESIGN.md` (listed in the PR), and accept PR #5.

## Review 2026-12-11

Founder-requested re-review after #4, #7, #10 and #11 were merged:

- **Inconsistency fixed:** decision 1 said no client calls RustFS directly and allowed only admin consoles as exceptions, but the merged Playground publishes the RustFS S3 API on `127.0.0.1` for host tools and the smoke test. Decision 1 now lists loopback service APIs for development tools as a second, temporary exception (until the control plane, W10), each listed in the Compose README and checked by `doctor`. The Z2 label follows.
- **Overclaim fixed:** decision 5 said "telemetry off"; the telemetry inventory (#9) found a Polaris lookup with no switch. It now says "where the upstream has a switch".
- **Stale status updated:** layout, boundary table, upstream verification and validation plan now reflect merged `doctor` and Compose work and the W2 spike (#12); `verify` is marked planned (`GRAND_DESIGN.md` §3, W12).
- Checks: component/link/section script ok; Mermaid diagram renders with mermaid-cli 11; pre-commit passed.
