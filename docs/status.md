# Project status and delegation state

This file is the delegation switch described in `AGENTS.md` ("Delegation"). Only the version on `main` counts. The founder approves a milestone for autonomous work by merging a change that sets its **Delegation** to `approved`.

## Milestones

| Milestone | Weeks | Delegation | State |
|---|---|---|---|
| M0 Public-ready baseline and skeleton | W1–2 | approved | **gate passed** (2026-12-11): every agent deliverable of W1–W2 merged (#4–#13, #15); human items still open below (staged CI workflows, D001 reservation, settings part A) |
| M1 Local Iceberg lakehouse slice | W3–4 | approved by the founder in the agent session on 2026-12-11; recorded on `main` by #14 | **milestone gate** (2026-12-11): every W3–W4 deliverable has a PR. Merged: #16 Polaris service, #17 Iceberg writers (ADR-0006, Proposed), #19 catalog bootstrap and persistence smoke. Draft: #20 registry IDs (ADR-0007, Proposed), #21 integration CI (staged workflow), #22 DuckDB sandbox spike, #23 collector and inspection design (ADR-0008, Proposed; the implementation waits on that decision). Founder request outside the roadmap: #25 domain configuration merged, ADR-0009 accepted |
| M2 ELT and medallion with Dagster | W5–7 | not approved | not started |
| M3 Ontology and metric semantics | W8–9 | not approved | not started |
| M4 API, UI and read-only MCP | W10–11 | not approved | not started |
| M5 Reference demo and docs | W12–13 | not approved | not started |
| M6 Release supply chain and release | W14–16 | not approved | not started |

## Waiting on the founder

- [ ] Review and merge the open agent PRs (merging is always human). They are independent of each other: #20 registry IDs (ADR-0007), #21 integration CI, #22 DuckDB sandbox spike, #23 ADR-0008, and this status update. Done 2026-12-11: #4–#19, #25.
- [ ] Move the staged workflows into `.github/workflows/`: `rust.yml`, `license-watch.yml` and the updated `ci.yml` (replaces the current one; it now also runs the domain configuration check of ADR-0009) can be moved now; `integration.yml` after #21. After the `integration.yml` move, the agent updates `pinned_in` of the Docker Compose inventory entry.
- [ ] D003: accept, change or reject ADR-0006 (on `main`, Proposed). PyIceberg as reference writer, DuckDB as query engine and job-only writer. Validation item 4 (DuckDB sandbox) is measured in #22.
- [ ] Accept, change or reject ADR-0007 (#20): registry IDs (UUIDv7) and canonical keys.
- [ ] Accept, change or reject ADR-0008 (#23): Polaris collector and table inspection. It adds the first third-party Rust crates (`ureq`, `serde`, `serde_json`) with `cargo-deny`, and an `mg_collector` principal. The W4 collector and inspection implementation waits on this.
- [ ] Decide whether the read-only storage identity for the DuckDB query path (part of TM-E6, planned W10) moves forward. #22 shows that a session holding the RustFS root key can write objects under the catalog's prefix.
- [ ] Decide how clients on the host reach the Polaris catalog: a loopback port on a network with outbound access (as RustFS), or clients only inside the internal network. ADR-0008 proposes the collector inside the network; the question stays open for DuckDB and development tools on the host.
- [ ] Approve the next milestone (M2) after reviewing M1's PRs.
- [ ] D002 for the pinned images: RustFS 1.0.7, PostgreSQL 18.7-alpine and Polaris 1.9.1 (server and admin tool) are pinned on `main` and recorded as `pinned` in `docs/dependencies/inventory.toml`; the decision log entry in `AGENTS.md` can record that.
- [ ] Open decisions in `AGENTS.md`: D001 (name/namespace; brief in ADR-0005), D011 (repository owner, before signing), D007 (auth; options in the threat model, by W10).
- [ ] Proposed `AGENTS.md` amendment from the threat model (TM-A8): a comment counts as the owner's only if it is by `Roan-NB1103` and not made through a GitHub App.
- [ ] Part A account items in `docs/security/repository-baseline.md` not yet confirmed item by item.
- [ ] Preview stage 1 setup (Cloudflare and GitHub steps in `docs/adr/0004-preview-environment.md`): needed only when the first preview deliverable arrives (W6).
- [ ] Delete the stale branch `claude/m1-status-after-merges` (agents cannot delete branches).
- [x] Update the prompt of the four scheduled tasks to `docs/progress/` (done by the agent at the founder's request, 2026-12-11; times and session unchanged).
- [x] Accept ADR-0009, domain configuration (2026-12-11, in the agent session, on its three points: identifiers shared by all environments, preview as the third environment, bind addresses out of scope; recorded by this PR).
- [x] Approve M1 (2026-12-11, recorded by #14).
- [x] Allow `extensions.duckdb.org` in the Claude Code cloud environment (approved 2026-12-11); the extensions are fetched and checksummed in the W3 and W4 spikes.
- [x] Switch to public and GitHub settings part B (2026-12-10).
- [x] Move `.github/workflows-pending/ci.yml` to `.github/workflows/ci.yml` (2026-12-10, df61402); green on `main` and on the agent PRs.
- [x] SessionStart hook fix for a stale Docker pid file (2026-12-10, 79736a3).

## Progress log

One file per agent PR in [`docs/progress/`](progress/), named `<YYYY-MM-DD>-<short-slug>.md`, so that parallel feature branches never conflict on this file. Feature PRs do not edit this file; the agent updates the "State" column and the list above in a separate small PR at each milestone gate.
