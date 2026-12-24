# 2026-12-24: AGENTS.md rule for the operations surface

- PR: not opened yet (opened with the A4 round).
- Summary: one line under "Technical guardrails": users operate through the web UI, administrators through the `morrow-glow` CLI on the same API; no new user-facing script; no terminal in the web app; logs are screens for reading. It points to ADR-0018 (Proposed, on branch `claude/a4-runs`).
- Why separate: `AGENTS.md` changes need the founder's review (`CODEOWNERS`); the ADR and the A4 work can be reviewed without it.
- Waiting on the founder: review of the rule; it takes effect only once merged to `main`, and refers to ADR-0018, so it is best merged after or with A4.
