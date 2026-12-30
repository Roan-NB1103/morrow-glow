# Metrics: decision record and interfaces

- PR: (added after opening)
- Summary: ADR-0025 (Proposed), the planned interfaces of the metrics catalog, the explore screen and the form that defines a metric, and D004 closed (MetricFlow). Documents only. Stacked on the SQL editor's specification.
- Evidence (experiments of 2026-12-30, dbt-oss 2.0.15, MetricFlow 0.214.0, DuckDB 2.0.1, demo data):
  - payment day: equal to the order day on every line of demo, small and small-cdc; ten edge cases; MetricFlow on that day meets all 31 rows of `golden/demo.json`; an unpaid order drops out;
  - a person's metric: a second YAML file is refused (`dbt1005`), a top-level one stops MetricFlow for all; merged into the table's entry it works, also on a saved model with an alias, and the golden result stays, even beside a metric with an unknown column;
  - value filters: 12 hostile values as parameters leave the SQL text unchanged; a store whose name looks like a template is found; templates in a label are evaluated by dbt, so labels stay out of the YAML;
  - period as a day filter: the parts add up to the exact total for five grains;
  - on a running stack (small data, read only): one statement with total, line, groups and points equals direct SQL, about 0.25 s after connecting; the payment day from `silver.payments` equals the order day on all 163 lines.
- Not run: the container's memory, a build of the new column on the real stack, arm64 (wheels exist), the independent design review (`AGENTS.md` 3.8).
- Waits on the founder: the decision in ADR-0025.

## Order of the PRs

After the SQL editor's PRs (service, API, page) are on `main`. Lines are estimates with tests, without lock files; each stays under 400.

| # | PR | Lines | Done when |
|---|---|---|---|
| 1 | This specification | 250 | the founder accepts it |
| 2 | `payment_completed_date_local` in `gold.fct_order_items`; golden query on it | 180 | the golden files stay byte for byte the same (their date column keeps its name); the edge cases are dbt unit tests; an existing table gains the column, filled on every row |
| 3 | The project's definitions; MetricFlow in the image; inventory | 300 | golden equality in the real image; every metric with every dimension equals direct SQL by key; `dbt build` and Dagster's asset checks unchanged |
| 4 | Service: definitions and values (`GET /metrics`, `/metrics/values`) | 280 | catalog without tables, with tables; a broken project metric does not stop the SQL editor |
| 5 | Service: `POST /metrics/query` | 380 | each trap of ADR-0025 is a test; memory in the container recorded |
| 6 | Control Plane: the three read routes, `openapi.json`; Metrics page becomes the catalog; `--metrics` goes | 380 | sign-in, checks and `503` tested; the page never breaks between two PRs |
| 7 | Explore: period, grain, dimension; line, bar, table | 380 | choices are in the URL; keyboard and phone width |
| 8 | Explore: filters, year, rank, "Open in SQL editor" | 330 | total 842,428.28 for the whole demo period |
| 9 | Service: a person's definitions (`/metrics/sources`, `PUT`, `DELETE`), isolation | 390 | a broken file is listed with its problem, the others work; a used model cannot be deleted |
| 10 | Control Plane: the definition routes, audit | 220 | refusals and audit lines tested |
| 11 | The form, and its entry in the SQL editor | 380 | a metric on a saved model, from form to chart |
| 12 | Whole path in a browser on the real stack; backup of `metrics/`; guide | 250 | ADR-0025 "Validation"; then Accepted |

PRs 2 to 8 are useful without 9 to 12.
