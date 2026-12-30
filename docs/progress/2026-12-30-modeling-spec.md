# Data modelling on the screen: decision record and interfaces

- PR: (added after opening)
- Stacked on the SQL editor's spec (`claude/v01-sql-editor-spec`, ADR-0024).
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

## Order of the PRs

Changed lines are estimates, tests and documents included.

| # | PR | Lines | Acceptance test |
|---|---|---|---|
| 1 | This spec | 200 | document checks |
| 2 | Editor service: SQL that reads Bronze (one table, row by row), key, check inside the model | 380 | the wrong models of ADR-0026 decision 3 are refused; the pipeline keeps the old rows when a key repeats |
| 3 | Editor service: draft, and the comparison at the save | 380 | seven drafts equal the project's Silver; each warning on its wrong model, none on the drafts |
| 4 | Control Plane: `key`, `check`, the draft route, `openapi.json`, a test on the real stack | 300 | save, build and rebuild an own Silver table |
| 5 | Page: "New Silver table", key field, messages, "Compare with" | 380 | the path in a browser |
| 6 | Editor service: pipelines (files, `builds`, `problem`, no deletion of a table in use) | 250 | a missing table gives a `problem`, never fewer tables |
| 7 | Control Plane: list, save, delete, run and history of pipelines, audit, `openapi.json` | 380 | the tables built equal `builds`, their tests ran, `retail_daily` works beside a broken pipeline |
| 8 | Page: cards, form, a pipeline with its runs, the schedule greyed out | 380 | the path in a browser |

2 → 3 → 4 → 5 and 6 → 7 → 8 are independent of each other. Until PR 4 the Control Plane sends no key, so nobody can save from Bronze before the comparison exists. If time is short, "Compare with" and a pipeline's own page go first; the key, the check in the model and the comparison stay.

Separate and first, because every run gains: the start of a run (the image's compiled Python files are for 3.12 while it runs 3.13; one process per run instead of two).
