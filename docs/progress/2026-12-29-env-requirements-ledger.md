# 2026-12-29: requirements ledger for the environments milestone

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/147
- Summary: founder decision in the agent session on 2026-12-29: before E2b to E6, number the acceptance criteria of ADR-0021, say for each where to stop and what to observe, and map each number to its tests. `docs/requirements/environments.md` holds 47 numbered requirements and the things not done by decision; no new design. Today's behaviour is pinned to `main` 6c6eb93 with permanent links.
- State on `main`: 10 pass (RUN-05 for instance storage only; run logs are RUN-06), 3 partial (the restart case of the run key, one environment's secrets, audit lines without an environment), 34 planned, each with the step that implements it.
- Evidence: every `passes` line links the test at 6c6eb93; the line numbers were read from that commit.
- Waits on the founder: review. From E2b part 2 on, each PR names the numbers it satisfies and its tests carry them.
