# Agent pull requests: size and description (2026-12-21)

PR: [#74](https://github.com/Roan-NB1103/morrow-glow/pull/74)

## Summary

The founder found agent PRs too large to review: #68 had 49 files and a description of about 20,000 characters, with five review rounds appended as sections. They set these rules on 2026-12-21, now in `AGENTS.md`, "Pull requests":

- about 100 changed lines per PR, split above 400 (Google Engineering Practices, "Small CLs": about 100 lines is reasonable, 1,000 usually too large; SmartBear's study: reviewers miss more above 400 lines at once);
- a description of at most 1,000 characters that indexes related PRs and files instead of explaining in prose;
- no checklist, AI-assistance section or footer in agent PRs, because GitHub already shows the agent's work: the PR carries the label of the Claude GitHub App, the branch is `claude/*`, and each commit's author is Claude with a `Co-Authored-By` trailer.

`.github/pull_request_template.md` and `CONTRIBUTING.md` stay as they are: outside contributors still sign off and say how they used AI.

## Evidence

`gh api repos/Roan-NB1103/morrow-glow/issues/71` reports `performed_via_github_app.slug` `claude`; the last commit of #71 has the author `Claude` and the trailer. `pre-commit run --all-files` passed.
