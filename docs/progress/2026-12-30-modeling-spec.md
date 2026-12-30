# Data modelling on the screen: decision record and interfaces

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/187
- In the same PR as the model editor (ADR-0024), whose rules it changes; its code follows in the next PR.
- Summary: ADR-0026 (Proposed): people save their own Silver tables from Bronze and their own pipelines in v0.1.0. ADR-0024, the roadmap, `interfaces.md`, the map and `project.ttl` follow. Documents only; `openapi.json` changes with the routes, because a test compares the two.
- Waits on the founder: the decision in ADR-0026.

## What the review of the two proposals changed

| Proposal | Tried on 2026-12-30 | Result |
|---|---|---|
| A check for repeated keys in the model keeps wrong counts out | an invented key (`row_number()`, `uuid()`), the file's line number, or `order_id, status` as key | refuted: 16,462 or 16,206 rows pass. The key must be a column of the Bronze table, and the save compares with the draft |
| Warn when a row is older than the newest version, if the version column is kept | the oldest version of each order, without that column | too weak: 5,581 wrong rows would be "not checked". Comparing with the draft finds them, and replaces three separate checks |
| dbt's tests alone are not enough | naive model, then Gold alone | confirmed: 2,527,032.59 instead of 880,074.43, without an error |
| The draft equals the project's Silver | all seven tables, both directions | confirmed: 0 differences over the columns that both have |
| Each own pipeline becomes a Dagster job, for its schedule | a job with a missing table; a limited run of `retail_daily` | replaced: the schedule waits for v1.0.0, and without it no job, no reload and no loader is needed. A bad job stops all jobs; a bad limited run stops only itself |

Not run: the whole path on a running stack, writing the check's result to Iceberg, the pages, memory.

## Order of work

One PR for the whole feature (`AGENTS.md` 3.5, founder 2026-12-30), built in this order: the key and the check in the model; the draft and the comparison at the save; own pipelines (files, routes, runs); the pages. Until the routes send a key, nobody can save from Bronze.
