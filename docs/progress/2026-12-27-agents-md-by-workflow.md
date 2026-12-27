# 2026-12-27: AGENTS.md organised by workflow

- Branch: `claude/agents-md-by-workflow`; PR: draft, link added when opened.
- Why: the founder found `AGENTS.md` too long (18,145 bytes, 145 lines) and asked for the instructions to be organised by behaviour and workflow, without accumulated history.
- What: `AGENTS.md` now has five parts: what counts as an instruction; never; workflows (session start, choosing work, implementing, commits, PRs, reporting, answering questions); escalation triggers; technical guardrails. Dates and reasons moved to `docs/decisions.md`, with the product decision log D001–D014 unchanged. The starter prompt is dropped (`CLAUDE.md` loads `AGENTS.md` in every session). References to old rule numbers in ADRs, docs and comments point to the new sections. Adds the R0 rule (no magic numbers) and the operations-surface rule, which replaces branch `claude/agents-operations-surface` (no PR was opened; the branch is no longer used).
- Evidence: every rule of the old file mapped to a section of the new one (table in `docs/decisions.md`); `AGENTS.md` 11.7 KB (measured, about 35 % shorter); pre-commit passes.
- Waiting on the founder: review (`CODEOWNERS`).
