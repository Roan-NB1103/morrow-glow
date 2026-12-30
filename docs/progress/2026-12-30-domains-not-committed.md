# 2026-12-30: no generated domain files in the repository

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/180
- Summary: ADR-0009 committed `config/generated/` (domains rendered for code), ADR-0022 decision 3 says nothing generated is committed. The founder decided on 2026-12-30 that ADR-0022 is right. The four files and the code that wrote them are removed; ADR-0009 gets an amendment. `config/domains.toml`, its rules, the scan for hard-coded copies and the managed blocks in documents stay.
- Evidence: no file in the repository read `config/generated/` or its variables (`git grep`). `tools/domains.py selftest` and `check` pass; a hard-coded identifier and a hand-edited managed block still fail `check`.
- `docs/status.md` still lists `config/generated/`; it is brought up to date in its own PR.
- Rollback: revert.
- Waits on the founder: review.
