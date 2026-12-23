# 2026-12-23: the founder's working agreements moved into `AGENTS.md`

- **What:** rules the founder gave the agent in its chat session (PR descriptions with one decision line, stacked PRs based on `main` before review, review rounds of at most about three items, decision questions with their analysis, the conflict check before review requests, data checks as SQL with the project's DuckDB, the pause of the scheduled runs) are now in `AGENTS.md`.
- **Why:** they had been kept only in the agent's account-wide memory, which every session of the account reads, so another project's agent applied this project's PR rules. Project rules belong in the repository, read only by sessions working on it (founder decision 2026-12-23, agent session). The agent's memory keeps only preferences that hold for every project.
- **PR:** see the pull request that adds this file.
