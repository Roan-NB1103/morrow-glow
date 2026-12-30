# Metrics: decision record and interfaces

- PR: (added after opening)
- Summary: ADR-0025 (Proposed), the planned interfaces of the metrics catalog, the explore screen and the form that defines a metric, and D004 closed (MetricFlow). Documents only. Stacked on the SQL editor's specification.
- Evidence (experiments of 2026-12-30, dbt-oss 2.0.15, MetricFlow 0.214.0, DuckDB 2.0.1, demo data):
  - payment day: equal to the order day for every order of demo, small and small-cdc; hand-made cases, eight of them with returns and refunds before completion; the golden rows recomputed on that day are equal (31, 11, 11), and MetricFlow meets all 31 of `golden/demo.json`; an unpaid order drops out;
  - a person's metric: a second YAML file is refused (`dbt1005`), a top-level one stops MetricFlow for all; merged into the table's entry it works, also on a saved model with an alias, and the golden result stays, even beside a metric with an unknown column;
  - value filters: 12 hostile values as parameters leave the SQL text unchanged; a store whose name looks like a template is found; templates in a label are evaluated by dbt, so labels stay out of the YAML;
  - period as a day filter: the parts add up to the exact total for five grains;
  - complete days: by the moment behind the date 9 December to 3 January in the demo; the rule for tables with dates only gives the same;
  - a bad definition found by halves: 5.5 s for 1 of 60 (one at a time: 33 s), 11.4 s for 1 of 200;
  - 24 metric names that are reserved words, columns or entities work with the prefix `own_`; a metric on `gold.dim_store` works with the key that the project declares, and stops the engine with a second one;
  - on a running stack (small data, read only): one statement with total, line, groups and points equals direct SQL, about 0.25 s after connecting; the payment day from `silver.payments` equals the order day on all 163 lines.
- Not run: the container's memory, a build of the new column on the real stack, arm64 (wheels exist), the values written into SQL for the editor, the time of a table's snapshot as a sign that a model is newer (both design). An independent review tested the claims; its nine defects were reproduced or checked in the code and corrected here.
- Waits on the founder: the decision in ADR-0025.

## Order of the PRs

After the SQL editor's PRs (service, API, page) are on `main`. Lines are estimates with tests, without lock files. They start from what the SQL editor took, added lines measured on its branches on 2026-12-30: service 3,011 (1,214 of them tests), API 1,503, page 3,878. Metrics need no new container, SQL parser, code editor or table browser. A PR that grows past 400 lines is split before it is opened.

| # | PR | Lines | Done when |
|---|---|---|---|
| 1 | This specification | 270 | the founder accepts it |
| 2 | `payment_completed_at` and its local date in `gold.fct_order_items`; golden query on it | 300 | the golden files stay byte for byte the same (their date column keeps its name); the payment cases are dbt unit tests; an existing table gains the columns, filled on every row; `refund_amount` leaves deleted returns out |
| 3 | The project's definitions in `_gold_models.yml` | 250 | `dbt build` and Dagster's asset checks unchanged |
| 4 | MetricFlow in the image; inventory; contract test | 300 | golden equality in the real image; every metric with every dimension equals direct SQL by key |
| 5 | Service: engine and list of definitions (`GET /metrics`) | 380 | with and without built tables; a broken project metric does not stop the SQL editor |
| 6 | Service: `GET /metrics/values`; which days are complete | 300 | 4 and 5 January of the demo are incomplete, 3 January is complete |
| 7 | Service: `POST /metrics/query` with total and line; periods and grains | 380 | the period traps of ADR-0025 are tests; memory in the container recorded |
| 8 | Service: groups, points, filters, currencies | 390 | the other traps are tests, hostile values included |
| 9 | Control Plane: `POST /metrics/query`, `GET /metrics/values`, `openapi.json` | 390 | sign-in, checks and `503` tested |
| 10 | `GET /api/v1/metrics` becomes the list, together with the catalog page; `--metrics` goes | 380 | the page never breaks between two PRs |
| 11 | Explore: metric, period, grain, line and total | 390 | choices are in the URL; opens on the 30 days up to 3 January |
| 12 | Explore: dimension, bar, table | 380 | equal labels stay two series; keyboard and phone width |
| 13 | Explore: filters | 350 | "no value" can be chosen; the total equals direct SQL |
| 14 | Explore: year, rank, "Open in SQL editor" | 300 | total 842,428.28 for the whole demo period; hostile values in the opened SQL |
| 15 | Service: `GET /metrics/sources` | 300 | a declared table, a saved model, `gold.dim_store` with its own key |
| 16 | Service: save and delete a definition | 390 | the previous one is kept; a used model cannot be deleted |
| 17 | Service: search by halves, warnings about old tables | 380 | a broken file is listed with its problem, the others and the editor work meanwhile; a left-out and a changed model give their warnings |
| 18 | Control Plane: the definition routes, audit | 380 | refusals and audit lines tested |
| 19 | Form: table, calculation, date, unit | 390 | a metric on a saved model, saved and opened in Explore |
| 20 | Form: dimensions, links, filters; edit and delete | 380 | a link counts only when confirmed; replacing is announced |
| 21 | Entry from the SQL editor | 150 | offered only when the table is built |
| 22 | Whole path in a browser on the real stack; backup of `metrics/`; guide | 350 | ADR-0025 "Validation"; then Accepted |

PRs 2 to 14 are useful without 15 to 22.

Reused from the SQL editor (branches `claude/v01-model-editor-service` and `claude/v01-sql-editor-page`):

- `query.py`, `copy_project`, `dbt` and `problems` of `saved_models.py`, and the pattern of `previous/`;
- `ResultChart.tsx` and `resultChart.ts` for line and bar, with the same limit of 6 series, and `ResultTable.tsx`. `chartData` identifies a series by its name and adds up equal ones, so the two "Ulviwick store" would become one: labels get their key before they go in;
- `Modal.tsx`, and the wording of `SaveModel.tsx` for replacing.
