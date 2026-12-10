# 2026-12-10 — M0 baseline and agent autonomy setup

- **PR:** [#1](https://github.com/Roan-NB1103/morrow-glow/pull/1) (draft), branch `ccr-9d3d65c6-um16g4`
- **Milestone:** M0

## Summary

- Design review applied (`docs/review/2026-12-10-design-review.md`); repository baseline (license, security policy, contribution policy); hardened CI staged under `.github/workflows-pending/`.
- Autonomy setup: SessionStart hook (Docker, pre-commit), permission deny rules, `CLAUDE.md`, delegation rules, `docs/status.md`; four daily scheduled runs (JST 04:57, 10:02, 15:07, 20:12).
- DCO policy: owner and owner-supervised agent commits exempt from sign-off (`CONTRIBUTING.md`, PR template, `AGENTS.md` rule 12).
- Branching: one `claude/*` feature branch per deliverable from `main`, independently mergeable; progress recorded in this directory instead of a shared log.
- Preview environment decided (D014, ADR-0004); implementation planned for W6 (stage 1) and W7 (stage 2).
- Claude GitHub App permission update of 2026-12-10 not accepted (write access to workflows, webhooks, checks and actions); reasons and the read-only alternative in `docs/security/repository-baseline.md`.

## Evidence

See the PR description: `pre-commit run --all-files` (gitleaks, actionlint, zizmor), negative tests for each hook, RustFS smoke test (ADR-0002), SessionStart hook cold/warm runs.

## Waiting on the founder

See "Waiting on the founder" in `docs/status.md`.
