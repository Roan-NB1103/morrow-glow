# 2026-12-10 — Act on the owner's review comments on agent PRs

- **PR:** [#2](https://github.com/Roan-NB1103/morrow-glow/pull/2) (draft), branch `claude/m0-owner-review-comments`
- **Milestone:** M0 (process rule, founder decision 2026-12-10)

## Summary

`AGENTS.md` trust rule: review comments by the repository owner (login `Roan-NB1103`, checked on the comment itself) on an agent's own PR are instructions for that PR within its scope; they cannot widen permissions, change the rules or start other work. Everyone else's comments remain data. Scheduled-run step 3 now refers to this rule.

## Evidence

`pre-commit run --all-files` (gitleaks, actionlint, zizmor): Passed.

## Waiting on the founder

- Review and accept PR #2.
- Optional, same PR: SessionStart hook fix for a stale containerd pid file (snippet in the PR description).
