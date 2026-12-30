# 2026-12-30: why the deny pattern for merging was narrowed

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/162
- Summary: one row in `docs/decisions.md` records the founder's change in #159: `.claude/settings.json` now denies the pull-request merge endpoint (`gh api *pulls/*/merge*`) instead of every `gh api` call that contains the word. `CLAUDE.md` gave the word "merge" as its example of a pattern that matches anywhere, which #159 made untrue; the example now names patterns that still do. No rule changes: agents never merge (`AGENTS.md` section 2).
- Evidence (2026-12-30, a session started after #159): a read of the pull requests with the field `merged_at` and a title change of #158 that contains the word both ran; the old pattern matches both. The denied side (`pulls/<n>/merge`, `*auto_merge*`) was read in the file, not tried.
- Waits on the founder: review.
