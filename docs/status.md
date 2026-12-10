# Project status and delegation state

This file is the delegation switch described in `AGENTS.md` ("Delegation"). Only the version on `main` counts. The founder approves a milestone for autonomous work by merging a change that sets its **Delegation** to `approved`.

## Milestones

| Milestone | Weeks | Delegation | State |
|---|---|---|---|
| M0 Public-ready baseline and skeleton | W1–2 | approved (effective when this file is merged to `main`) | in progress |
| M1 Local Iceberg lakehouse slice | W3–4 | not approved | not started |
| M2 ELT and medallion with Dagster | W5–7 | not approved | not started |
| M3 Ontology and metric semantics | W8–9 | not approved | not started |
| M4 API, UI and read-only MCP | W10–11 | not approved | not started |
| M5 Reference demo and docs | W12–13 | not approved | not started |
| M6 Release supply chain and release | W14–16 | not approved | not started |

## Waiting on the founder

- [ ] Review and merge the open agent PRs (merging is always human).
- [ ] Move `.github/workflows-pending/ci.yml` to `.github/workflows/ci.yml` in the GitHub web UI; run CI once by hand.
- [ ] GitHub settings checklist in `docs/security/repository-baseline.md`.
- [ ] Switch the repository to public after the checklist.
- [ ] Choose the preview environment (proposal of 2026-12-10).
- [ ] Open decisions in `AGENTS.md`: D001 (name/namespace, W2), D011 (repository owner, before signing).

## Progress log

Newest first. One line per merged or opened agent PR, with evidence links.

- 2026-12-10 — DCO policy: owner and owner-supervised agent commits exempt from sign-off (`CONTRIBUTING.md`, PR template, `AGENTS.md` rule 12).
- 2026-12-10 — Autonomy setup: SessionStart hook (Docker, pre-commit), permission deny rules, `CLAUDE.md`, delegation rules, this file; four daily scheduled runs (JST 04:57, 10:02, 15:07, 20:12).
- 2026-12-10 — Design review applied; repository baseline (license, security policy, contribution policy); hardened CI staged.
