# Interfaces

Every interface between morrow-glow's parts, and between them and the upstream components they call: what is called, which behaviour of the other side the code relies on, and the test that pins that behaviour. Implemented and planned, in one place.

**Spec first:** a change to an interface changes this page first; the rule is `AGENTS.md` 3.3.

Not repeated here: request and response schemas of our API (`openapi.json`), upstream versions and licences ([`inventory.toml`](../dependencies/inventory.toml)), the role of each Compose service ([`components.md`](components.md)), the order of calls in a flow ([`sequences.md`](sequences.md)), acceptance criteria of a milestone (the [requirements ledgers](../requirements/)).

State: `implemented` (a test holds it on `main`), `partial` (said what is missing), `planned` (with the ADR or roadmap item that plans it).

## Overview

| ID | From → to | Protocol | State |
|---|---|---|---|
| [API-CP](#api-cp-control-plane-api) | web app, CLI, tests → Control Plane | HTTP/JSON, OpenAPI 3.1, `/api/v1` | implemented |
| [IF-WEB](#if-web-web-app-pages) | browser → web app | HTTP, server-rendered pages | implemented |
| [IF-EDITOR](#if-editor-model-editor) | Control Plane → `model-editor` | HTTP/JSON | implemented (ADR-0024, ADR-0026, ADR-0025) |
| [IF-ARTIFACTS](#if-artifacts-dbt-and-dlt-run-records) | dbt, dlt → Control Plane | files on shared volumes | implemented; moves to S3 (planned, E2b part 2) |
| [IF-DAGSTER-GQL](#if-dagster-gql-dagster-graphql) | Control Plane → `dagster-webserver-ops` | Dagster GraphQL over HTTP/1.1 | implemented |
| [IF-DAGSTER-CODE](#if-dagster-code-code-server) | Dagster webservers, daemon → `dagster-code` | Dagster gRPC code server | implemented |
| [IF-DAGSTER-LOGS](#if-dagster-logs-compute-logs-on-s3) | run worker → RustFS; Control Plane → RustFS | Dagster compute-log objects on S3 | planned (E2b part 2) |
| [IF-S3](#if-s3-rustfs-s3) | bootstrap, CLI doctor, pipeline, Polaris → RustFS | S3 REST, SigV4, path-style | implemented (Control Plane reader planned) |
| [IF-POLARIS](#if-polaris-polaris) | bootstrap, pipeline → Polaris | Iceberg REST catalog; Polaris management API v1 | implemented (collector planned, ADR-0008) |
| [IF-POSTGRES](#if-postgres-databases) | Polaris, Dagster → PostgreSQL | PostgreSQL wire protocol | implemented |
| [IF-ONTO](#if-onto-open-ontologies) | Control Plane → Open Ontologies | MCP, JSON-RPC over stdio | implemented (real-engine test conditional) |
| [IF-DOCKER](#if-docker-docker-api-subset) | run launchers → `docker-gate` → Docker Engine | Docker Engine API subset | partial: no launcher uses the gate yet (E2b) |
| [IF-CLI](#if-cli-cli-and-docker-compose) | CLI → Docker CLI and Compose | processes | implemented |
| [IF-HEALTH](#if-health-health-checks) | Compose → every service | health-check commands | implemented |
| [API-MCP](#planned-interfaces-of-our-own) | agents → Control Plane | MCP, read-only | planned (M4) |

## API-CP: Control Plane API

Contract: `openapi.json`, served at `GET /api/v1/openapi.json`. The router and the contract share one route list (`ROUTES` in [`lib.rs`](../../crates/control-plane/src/lib.rs)) and a test fails when they differ; [`openapi_limits.rs`](../../crates/control-plane/tests/openapi_limits.rs) checks that the contract's limits equal the code's constants. 

| Route | Source of truth | Module |
|---|---|---|
| `GET /api/v1/health` | process | `lib.rs` (no token) |
| `GET /api/v1/openapi.json` | the bundled contract | `lib.rs` |
| `GET /api/v1/overview` | dbt and dlt run records (IF-ARTIFACTS) | `overview.rs` |
| `GET /api/v1/catalog` | newest dbt manifest and run results, `catalogs.yml` | `catalog.rs` |
| `GET /api/v1/dbt-docs?file=` | one file of the dbt docs site (IF-ARTIFACTS), as it is | `dbt_docs.rs` |
| `GET /api/v1/metrics`, `POST /api/v1/metrics/query`, `GET /api/v1/metrics/values` | the metrics in the dbt project and people's own (IF-EDITOR) | `editor.rs` |
| `GET /api/v1/metrics/tables`, `GET`/`PUT`/`DELETE /api/v1/metrics/tables/{schema}/{name}`, `PUT`/`DELETE /api/v1/metrics/definitions/{name}`, `GET`/`POST /api/v1/metrics/charts`, `PUT`/`DELETE /api/v1/metrics/charts/{id}` | what people save for their metrics (IF-EDITOR); each change is an audit line | `editor.rs` |
| `GET /api/v1/features` | `MG_FEATURES`, the engine's file and its `install.json` (IF-CLI) | `features.rs` |
| `GET /api/v1/ontology` | `demo/ontology/retail.ttl`, `shapes.ttl`, dbt YAML (IF-ONTO) | `ontology.rs` |
| `GET /api/v1/pipelines`, `GET`/`POST /api/v1/runs`, `GET /api/v1/runs/{id}`, `POST /api/v1/runs/{id}/cancel`, `GET /api/v1/runs/{id}/events`, `GET /api/v1/runs/{id}/output` | Dagster (IF-DAGSTER-GQL) | `runs.rs` |

Tests: `crates/control-plane/tests` (fake orchestrator; pins our side), [`control-plane.sh`](../../deployments/compose/tests/control-plane.sh) (real stack: a run started twice with one idempotency key, events, output, cancel).

The model editor (ADR-0024). The Control Plane checks the request, passes it to IF-EDITOR and returns its answer; without `--model-editor-url` it answers `503` `editor_not_configured`, without an answer `503` `editor_unavailable`.

| Route | Request | Answer |
|---|---|---|
| `POST /api/v1/query` | `{"sql"}` | `200` a result: `columns` (`name`, `type`), `rows` (arrays; decimals and dates as text), `truncated`, `compiled_sql`, `elapsed_ms`, `warnings`, and `model`, how this SQL would be saved: `{"schema", "depends_on", "problem"}` (`schema` `silver` or `gold`; `problem` null, or why it cannot be saved); `422` `invalid_sql` with the reason |
| `GET /api/v1/tables` | — | `200` `{"tables": [{"schema", "name", "kind", "columns"}]}`: every declared table, ordered by schema (`silver`, `gold`, `bronze`) and name; `kind` is `model`, `source` or `saved`; `columns` (`name`, `type`) is null while the table is not built |
| `GET /api/v1/models` | — | `200` `{"models": [{"schema", "name", "custom", "sql", "depends_on", "problem"}]}`: the project's Silver and Gold models, then the saved ones (`custom`); `problem` says why the pipeline leaves a saved model out, else null |
| `PUT /api/v1/models/{schema}/{name}` | `{"sql"}` | `{schema}` is the layer that `model.schema` of a query answer gives; another one is refused with the reason (`422`). `200` a result with `schema`, `name` and `depends_on` (the tables found, for example `["gold.fct_order_items"]`): saved, and loaded by the orchestrator; `409` `model_name_taken` (the project declares that schema and name) or `run_active`; `422` `invalid_sql`; `502` or `503` with the reason when it was saved but not loaded (a run of it, or the same request again, loads it) |
| `DELETE /api/v1/models/{schema}/{name}` | — | `200` `{"schema", "name"}`; `404` `model_not_found`; `409` `run_active`; `422` `invalid_sql` when another model or a pipeline uses it, `in_use` when a metric or a link does. The table stays |
| `POST /api/v1/runs` | adds the optional `model` | (`"gold.orders"`) a run of that model alone, instead of the whole pipeline. When the orchestrator does not know the model and no run is active, the models are loaded once more before `404` `model_not_found` |

`warnings` is a list, empty when there is nothing to say, of `{"code", "message", "line", "column", "name", "replacement"}`. The codes are `reads_bronze`, a run reads a Bronze table, which holds every version of its rows (`replacement` is the Silver table made from it, or null); `schema_missing`, a table is named without its schema; and `schema_ambiguous`, such a name matches more than one table (only when running; the message says which one was read, `replacement` is that one). `line` and `column` count from 1, in characters of the SQL that was sent; `name` is the text found there and `replacement` the full name, for example `gold.fct_order_items`. A warning never stops a run or a save. A save whose name matches more than one table is an error instead (`422` `invalid_sql`, with the matches).

Own Silver tables and own pipelines (ADR-0026). All of it was added; nothing of the above changed its meaning, except that SQL which reads Bronze can be saved.

| Route | Request | Answer |
|---|---|---|
| `POST /api/v1/models/draft` | `{"table", "name"?, "key"?, "version"?}`, for example `{"table": "bronze.raw_orders"}` | `200` a draft: `name`, `key`, `version`, `columns` (`name`, `type`, `distinct`), `bronze_rows`, `rows`, `project_table` (the project's Silver table of it, or null), `sql` and `warnings`. What the request leaves out is proposed. Nothing is stored. `422` `invalid_draft` for an unknown table or column |
| `POST /api/v1/query` | as above | `model` also has `key_required`, true for SQL that reads Bronze; its `schema` is then `silver`; and `key_columns`, the columns that can be in the key, the proposed one first. A `problem` says which rule of ADR-0026 decision 2 the SQL breaks |
| `PUT /api/v1/models/{schema}/{name}` | adds the optional `key`, a list of column names | the result gains `key` and `check`. `422` `key_required` when it reads Bronze and no key was sent; `invalid_key` for a column that is not one of the Bronze table under its own name, or whose values are not the table's; `key_not_unique` when a key has more than one row or is empty, with an example and both counts in `detail`. For SQL that does not read Bronze a key may be left out |
| `GET /api/v1/models` | — | each model gains `key` (null without one) and `check` of its last save |
| `GET /api/v1/pipelines` | — | each gains `custom`, `tables`, `include_upstream`, `load_new_data`, `builds` (every table that a run builds, in order) and `problem`; for the project's pipelines `custom` is false and the others are null. An own one has its name as `title` and `schedule` null. The answer gains `warning`: when the model editor does not answer, the project's pipelines are still listed and it says so, else null |
| `PUT /api/v1/pipelines/{name}` | `{"tables": ["gold.store_sales"], "include_upstream": true, "load_new_data": false}` | `200` the pipeline, usable at once, also saved while a run is active. The same request again changes nothing. `409` `pipeline_name_taken` for one of the project; `422` `invalid_pipeline` with the reason (no table, a table that is not a declared Silver or Gold one) |
| `DELETE /api/v1/pipelines/{name}` | — | `200` `{"name"}`; `404` `pipeline_not_found`; `409` `pipeline_name_taken` for one of the project. Its tables and past runs stay |
| `POST /api/v1/runs` | adds the optional `pipeline`, by default `retail_daily`; not together with `model` (`400` `invalid_body`) | `404` `pipeline_not_found`; `422` `pipeline_problem` when it has a `problem`. In every answer about a run, `pipeline` (`name`, `title`) is the own pipeline that was started |
| `GET /api/v1/runs` | adds `?pipeline=NAME`, an own pipeline | its runs only, also after it was deleted; a project's name is `400` |

`check` is null for SQL that does not read Bronze, else `{"rows", "bronze_rows", "row_column", "row_column_distinct", "not_compared", "warnings"}`: "5,740 rows for 5,740 `order_id`; Bronze has 16,462 rows". `not_compared` lists the columns that have no column of that name in Bronze. Its `warnings`, and those of a draft, are `{"code", "message", "count"}` with the codes `key_finer`, `key_coarser`, `not_newest`, `deleted_rows` (ADR-0026 decision 5), `no_version` and `full_load`. They never stop a save. A pipeline's name follows the rule of a model's name. `DELETE /api/v1/models/{schema}/{name}` answers `422` also when a pipeline names the table. A draft proposes as key the column with the most different values among the text and whole-number columns that are never empty, `id` and `*_id` first.

Metrics (ADR-0025). `GET /api/v1/metrics` changed incompatibly, once: the recorded golden result went, the definitions came. The Control Plane checks the request and passes it to IF-EDITOR, with the same `503` answers as above.

| Route | Request | Answer |
|---|---|---|
| `GET /api/v1/metrics` | — | `200` `{"metrics": [definition]}`, ordered by category and label |
| `POST /api/v1/metrics/query` | a query | `200` a metric result |
| `GET /api/v1/metrics/values` | `?dimension=gold.dim_store.store_id` | `200` `{"values": [{"key", "label"}], "truncated"}`: the values to choose from, ordered by label, at most 1,000; `key` null is "no value" |

Names: a metric's is `[a-z][a-z0-9_]*`, at most 63 characters. A table's is `schema.table`, a dimension's `schema.table.column`; callers take both from the lists and do not build them.

A **definition**:

```json
{"name": "total_revenue", "label": "Total revenue", "description": "…", "category": "Sales",
 "custom": false, "unit": {"kind": "currency"}, "table": "gold.fct_order_items",
 "date_column": "payment_completed_date_local",
 "grains": ["day", "week", "month"],
 "dimensions": [{"name": "gold.dim_store.store_id", "label": "Store"},
                {"name": "gold.dim_store.store_type", "label": "Store type"}],
 "data": {"from": "2025-12-07", "through": "2026-01-05", "complete_from": "2025-12-09", "complete_through": "2026-01-03"},
 "problem": null, "warnings": []}
```

`custom` is true for a person's metric. `unit.kind` is `currency`, `count`, `number` or `percentage`; more may come, and callers show one that they do not know as a number. `table` and `date_column` are null for a metric that is not made from one table (a ratio). `data` holds the first and last day in the table's date column, and the first and last day that is known to be complete (ADR-0025, "Which days are complete"; both null when no day is); `data` is null while the table is not built. `problem` says why a metric cannot be queried, else null. `warnings` is a list of `{"code", "message"}` about numbers that may be old, empty for the project's metrics; for people's own: `table_left_out` (the pipeline no longer builds the table, the message has the model's problem) and `table_behind` (the model, or a saved one that it reads, was saved after the table was last built).

A **query**, and its result:

```json
{"metrics": ["total_revenue"], "dimensions": ["gold.dim_store.store_id"], "grain": "week",
 "period": {"start": "2025-12-10", "end": "2025-12-20"},
 "filters": [{"dimension": "gold.dim_store.store_id", "operator": "any_of", "values": ["S03", "S05"]}]}
```

```json
{"metrics": [{"name": "total_revenue", "unit": {"kind": "currency", "code": "USD"},
              "data": {"from": "2025-12-07", "through": "2026-01-05", "complete_from": "2025-12-09", "complete_through": "2026-01-03"},
              "warnings": []}],
 "period": {"start": "2025-12-10", "end": "2025-12-20"},
 "total": ["121813.55"],
 "line": [{"start": "2025-12-08", "complete": [false], "values": ["50440.34"]},
          {"start": "2025-12-15", "complete": [false], "values": ["71373.21"]}],
 "groups": [{"keys": ["S05"], "labels": ["Ulviwick store"], "values": ["61884.68"]},
            {"keys": ["S03"], "labels": ["Ulviwick store"], "values": ["59928.87"]}],
 "points": [{"start": "2025-12-08", "group": 0, "complete": [false], "values": ["25559.16"]}],
 "groups_count": 2, "sql": "…", "elapsed_ms": 560}
```

(`points` shortened; the amounts were measured on the demo's data on 2026-12-30.)

- **Lists from the start:** `values`, `total` and `complete` follow the order of `metrics`, `keys` and `labels` that of `dimensions`. v0.1.0 takes exactly one metric and at most one dimension; more is `422` `not_supported`. `dimensions` and `filters` may be left out.
- **Period and grain** are required. Both days are included, and the period is exact: only days in it count, also at grain week or month. Rows without a date are in no period. A week starts on Monday; `start` of a point is the first day of its week or month, also when that is before the period. At most 400 weeks, months or days, else `422` `invalid_period`.
- **`complete`** is true when the point's whole day, week or month lies in `period` and between the metric's `complete_from` and `complete_through`; false also when that is not known.
- **Parts:** `line` is the whole by time; `groups` is each value over the period, largest first (equal ones by key), at most 100, `groups_count` says how many there are; `points` are the 6 largest groups by time, `group` is the place in `groups`. A time without rows has no entry. `total` is computed on its own; groups need not add up to it (one order has several categories).
- **Filters:** at most 10, all must hold; `any_of` or `none_of`, with 1 to 100 `key`s, null for "no value"; `none_of` keeps rows without a value unless null is listed. The definition's own filters always apply too.
- **Values** are decimal numbers as text, or null for no data; the unit says what they are. `unit.code` is null when no row was found. More than one currency is `422` `mixed_currencies`, whose `detail` names them.
- **Unknown fields:** callers ignore those in answers. A request with one is refused (`400` `invalid_body`), so that a misspelt filter never gives a wrong number.

Errors are `{"code", "detail"}`; a code keeps its meaning, callers accept new ones. Besides those named: `unknown_metric`, `unknown_dimension` (the detail lists the possible ones), `invalid_filter`, `table_not_built`, `column_missing` (the table lacks a column of the metric, because it was built before an update added it; the list gives the same as the `problem` of its metrics), `key_not_unique` (a table that the dimension or a filter is in has a key more than once, so rows would count twice), `query_timeout`, all `422`; and `503` `metrics_unavailable` when the definitions cannot be read.

**A person's own metrics** (ADR-0025, decisions 4 to 10) take two steps, what a table means and then its metrics; and a chart can be saved. `{table}` is `{schema}/{name}`.

| Route | Request | Answer |
|---|---|---|
| `GET /api/v1/metrics/tables` | — | `200` `{"tables": [table]}`: the tables that can have metrics or be linked to, the project's and the saved models |
| `GET /api/v1/metrics/tables/{table}` | — | `200` a proposal: what its data and columns suggest. `404` `table_not_found`; `422` `table_not_built` |
| `PUT /api/v1/metrics/tables/{table}` | a meaning | `200` the table. `409` `table_declared` (the project says what it means); `422` `invalid_meaning`, `table_not_built`, `in_use` (a metric or link needs what would go; the detail names them) |
| `DELETE /api/v1/metrics/tables/{table}` | — | `200` `{"table"}`; `404` `meaning_not_found`; `409` `table_declared`; `422` `in_use` |
| `PUT /api/v1/metrics/definitions/{name}` | a form | `200` the definition: usable at once, no pipeline run needed. `409` `metric_name_taken` (a metric of the project); `422` `invalid_definition`, `too_many` (above 200), `in_use` (a ratio needs what the metric was), and those of a query |
| `DELETE /api/v1/metrics/definitions/{name}` | — | `200` `{"name"}`; `404` `metric_not_found`; `409` `metric_name_taken`; `422` `in_use` |
| `GET /api/v1/metrics/charts` | — | `200` `{"charts": [chart]}`, by name |
| `POST /api/v1/metrics/charts` | settings | `200` the chart, with a new `id`. `422` `invalid_chart`, `chart_name_taken`, `too_many` (above 200) |
| `PUT /api/v1/metrics/charts/{id}` | settings | `200` the chart; `404` `chart_not_found`; `422` as above |
| `DELETE /api/v1/metrics/charts/{id}` | — | `200` `{"id"}`; `404` `chart_not_found` |

- **Two tabs:** each `PUT` has a `version`, that of what the person opened, or null for something new. If another one is stored, the answer is `409` `changed_meanwhile` and nothing is lost. The same content again changes nothing and is accepted. What a save replaces is kept on the volume.
- After a start of the service all own definitions are checked, for a second as a rule. Until then they have a `problem` that says so, and saving is refused with `503` `metrics_unavailable`.

A **table** and a **proposal**:

```json
{"table": "gold.orders", "declared": false, "description": null, "built": true,
 "meaning": {"key": ["order_id"], "date_column": "day", "group_by": ["status"],
             "links": [{"column": "store_id", "table": "gold.dim_store"}]},
 "version": "5f0c…", "problem": null,
 "columns": [{"name": "amount", "type": "DECIMAL(38,2)"}],
 "dimensions": [{"name": "gold.orders.status", "label": "Status"}, {"name": "gold.dim_store.store_id", "label": "Store"}],
 "filters": []}
```

```json
{"table": "gold.orders", "rows": 5740, "columns": [{"name": "amount", "type": "DECIMAL(38,2)"}],
 "keys": ["order_id"], "saved_key": null, "dates": ["day"], "group_by": ["status", "store_id"],
 "links": [{"column": "store_id", "table": "gold.dim_store", "unmatched": 0}]}
```

The body of `PUT` is the `meaning` with `version`. `meaning` is null while nobody has said it; `declared` ones are the project's. `filters` are those that a new metric starts with. In a proposal, `keys` are the columns that are unique and never empty now, `saved_key` is the key that the model was saved with, and `links` are the columns of the type of another table's key with the number of rows that find no partner there; those with none come first, and others are there only when the names are equal. Nothing in it is assumed: chance makes columns unique too.

A **form** (body of `PUT`, with `version`; the definition has it in `form`):

```json
{"label": "Order amount", "description": "", "table": "gold.orders", "calculation": "sum", "column": "amount",
 "unit": {"kind": "currency", "column": "currency"}, "parts": null,
 "filters": [{"dimension": "gold.orders.status", "operator": "none_of", "values": ["cancelled"]}]}
```

- `calculation` is `sum`, `average`, `smallest` or `largest` of a whole-number or decimal column, `count` (rows, no column), `count_distinct` (different values of a column) or `ratio`. The first four have a `unit`, `number` or `currency` with the column that holds the currency; for counts it is null.
- A `ratio` has `parts`, the names of two metrics, dividend and divisor, and neither `table`, `column` nor `filters`. A part is a sum or a count, the project's or one's own. `unit` is null or `{"kind": "percentage"}`, for two parts of the same kind. The two may be of different tables: each counts on its own date, and only days in the data of both count (the warning `days_left_out` names them).
- Every definition has `countable` (it can be a part of a ratio), and `version`, `form` and `stage`, which are null for the project's. `stage` is `in_development` for people's averages and ratios, in their results too. `table` and `date_column` are null when a ratio has two tables. `unit.kind` can be `percentage`; its values are fractions (`0.25` is 25 %). A query of a metric with a `problem` is `422` `metric_has_problem`; a number beyond 38 digits is `422` `value_too_large`.

**Settings** of a chart (body of `POST` and, with `version`, of `PUT`):

```json
{"name": "Sales by store", "metric": "total_revenue", "grain": "day", "period": {"kind": "last", "days": 30},
 "dimension": "gold.dim_store.store_id", "filters": [], "chart": "line"}
```

`period` is `{"kind": "last", "days"}` (7, 30 or 90 complete days), `{"kind": "all"}`, `{"kind": "year", "year"}` or `{"kind": "dates", "start", "end"}`; `chart` is `line`, `bar`, `rank` or `table`. A **chart** in an answer also has `id`, `version`, `problem` (why it cannot be drawn: its metric, its dimension or one of a filter is gone; else null) and `definition_changed` (the metric or its table was changed after the chart was saved). It holds no rows and no numbers.

Planned (ADR-0021 decision 8): the environment becomes part of every path, `/api/v1/environments/{env}/...`, and a request for another environment's data is refused (ledger RUN-07). The names of today's routes stand and planned ones follow them (`GRAND_DESIGN.md` section 6; founder, 2026-12-30: ADR-0021 is right where the two differed). `GET /api/v1/health` and `GET /api/v1/openapi.json` describe the process, not an environment, and keep their paths.

## IF-WEB: web app pages

The web app holds no data of its own; each page reads API-CP; the browser talks only to the web app (ADR-0017).

| Route | Handler | Control Plane call |
|---|---|---|
| `GET /sign-in`, `POST /sign-in`, `POST /sign-out` | `session` | — (token compared locally) |
| `GET /overview` | `overview::show` | `GET /api/v1/overview` |
| `GET /catalog` · `GET /lineage` | `catalog::show` · `catalog::lineage` | `GET /api/v1/catalog` |
| `GET /dbt-docs/{*file}` (`/dbt-docs` leads to `index.html`) | `dbt_docs::show`; with a Content-Security-Policy that allows this origin only | `GET /api/v1/dbt-docs` |
| `GET /metrics` · `GET /metrics/explore/{metric}` | `metrics::show` · `metrics::explore` | `GET /api/v1/metrics`, `GET /api/v1/metrics/charts` |
| `GET /metrics/define` · `GET /metrics/define/{metric}` | `metrics::create`, `metrics::edit` | `GET /api/v1/metrics`, `GET /api/v1/metrics/tables` |
| `GET /metrics/tables` · `GET /metrics/tables/{schema}/{name}` | `metrics::tables` · `metrics::table` | `GET /api/v1/metrics/tables`, and the proposal |
| `GET /metrics/charts/{id}` | `metrics::chart` | `GET /api/v1/metrics`, `GET /api/v1/metrics/charts` |
| `PUT` and `DELETE` of `/metrics/tables/{schema}/{name}`, `/metrics/definitions/{metric}` and `/metrics/charts/{id}`, `POST /metrics/charts` (JSON) | `metrics` | the same routes of API-CP |
| `POST /metrics/query` · `GET /metrics/values` (JSON for the page's own script) | `metrics` | the same routes of API-CP |
| `GET /features` (JSON for every page: what is installed, and how far) | `features::list` | `GET /api/v1/features` |
| `GET /ontology` | `ontology::show` | `GET /api/v1/ontology` |
| `GET /pipelines` · `POST /runs` · `POST /runs/{run}/cancel` | `pipelines` | `GET /api/v1/pipelines`, `GET /api/v1/runs`, `POST /api/v1/runs`, `POST /api/v1/runs/{id}/cancel` |
| `GET /pipelines/runs/{run}` (+ `/events`, `/output`, `/cancel`) | `run_logs` | `GET /api/v1/runs/{id}`, `/events`, `/output`, `POST .../cancel` |
| `GET /editor` (ADR-0024) | `editor::show` | `GET /api/v1/models`, `GET /api/v1/tables` |
| `POST /editor/query` · `PUT`/`DELETE /editor/models/{schema}/{name}` · `POST /editor/runs` · `GET /editor/runs/{run}` (JSON for the page's own script) | `editor` | `POST /api/v1/query`, `PUT`/`DELETE /api/v1/models/{schema}/{name}`, `POST /api/v1/runs`, `GET /api/v1/runs/{id}` |
| `GET /activity` · `POST /activity/runs/{run}/cancel` (JSON for the bar that every page shows: runs in progress, and those that ended until the person closes them) | `run_logs::activity`, `editor::cancel` | `GET /api/v1/runs?limit=10`, `POST /api/v1/runs/{id}/cancel` |
| `POST /editor/draft` (ADR-0026; JSON for the page's own script) | `editor` | `POST /api/v1/models/draft` |
| `GET /pipelines/new-pipeline` (its hyphen keeps it apart from every name) · `GET /pipelines/{name}` (ADR-0026: the form; the pipeline with its tables and runs) · `PUT`/`DELETE /pipelines/{name}` | `pipelines` | `GET`, `PUT`, `DELETE /api/v1/pipelines`, `GET /api/v1/tables`, `GET /api/v1/runs?pipeline=` |
| `GET /agent-audit` | `agent_audit::show` | — (labelled sample data) |

Tests: `apps/web/tests`.

The metrics pages (ADR-0025):

- **Catalog:** the saved charts by name, with the reason when one cannot be drawn; the metrics by category with label, one line of description, "Yours" for a person's own and "In development" for a `stage` of that name; the last complete day of data; a metric with a `problem` or a warning says why. "Define a metric" opens the form, "What tables mean" the list of tables. The model editor offers "Define a metric" after a table was built.
- **Explore:** the label (choosing another metric keeps the rest), the period's total, and the controls period (last 7, 30 or 90 days, a year, all, own dates, one step back or forward), grain, dimension, filters (is any of, is none of, from the list of values) and chart: line, bar, rank, table; rank needs a dimension. All choices are in the URL. It opens on the last 30 days, by day, as a line. "Last" counts back from `complete_through`, never from today or from a day that is cut off.
- Points that are not `complete` are drawn lighter (a bar) or as a ring (a line), with a note that names them and the complete days. A metric's warnings are shown above the chart. A time without data is a gap, not a zero. Equal labels show their key ("Ulviwick store (S05)"). A note says when only the 6 largest are drawn; rank and table show up to 100.
- "Open in SQL editor" passes `sql` on. "Save this chart" stores the choices, not the numbers, and the dialog says whether the period moves with the data. A person's own metric can be changed and deleted here; the question before a deletion names the charts that use it.
- **A saved chart** opens at its own address as Explore with its settings, and can be changed, renamed and deleted. When something in it is gone it shows the name, the settings and the reason, and no number until the person takes that out. `definition_changed` is a note until it is saved again. A filter value that is no longer in the data is marked so.
- **What a table means:** one form for each table; the proposal of the API with nothing ticked but a single date column and the key that the model was saved with. The project's tables are shown and cannot be changed. When metrics use the table, the form names them before a save.
- **Define a metric:** choose the table (one without a meaning leads to that form first), the calculation, column, unit and fixed filters; or a ratio of two sums or counts. The name is made from the label and can be changed. After saving it opens Explore. The version of what was opened goes with every save, so another tab's change is never lost.

## IF-EDITOR: model editor

`model-editor` (`demo/dbt/editor/server.py`, on the port `MG_MODEL_EDITOR_CONTAINER_PORT`) answers the Control Plane only; it has no authentication, publishes no port and shares a network with the Control Plane, as `dagster-webserver-ops` does.

| Call | Answer |
|---|---|
| `GET /health` | `200` |
| `GET /tables`, `GET /models`, `POST /query`, `PUT`/`DELETE /models/{schema}/{name}` | the bodies of the same routes of API-CP; an error is `{"code", "detail"}` with its status |

One request at a time; a query is answered within 13 s (dbt 5 s, query 8 s) and a save within 18 s, plus the wait for another request; the Control Plane waits 40 s.

Own Silver tables and own pipelines (ADR-0026):

| Call | Answer |
|---|---|
| `POST /models/draft`, `PUT /models/{schema}/{name}` with `key` | the bodies of the same routes of API-CP |
| `GET /pipelines` | `{"pipelines": [...]}`, the own ones only, with `builds` and `problem`; `builds` includes every declared Bronze table when `load_new_data` is on. The Control Plane starts exactly these tables |
| `PUT`/`DELETE /pipelines/{name}` | the entry; the name. The Control Plane refuses the project's names |

- State in the volume `user-models`: `SCHEMA/NAME.json` (key and `check`, beside the SQL) and `pipelines/NAME.json`. The backup keeps these files, not `build/`, the dbt models made from them: the service makes a missing one again when it starts, with every check of a save ([`archive.py`](../../deployments/compose/backup/archive.py)).
- In the dbt model a Bronze table is `source('bronze', 'raw_orders')`, and the person's SQL stands inside the check of ADR-0026 decision 4. The comparison of the compiled SQL is made with that whole text; `compiled_sql` in the answer is the person's SQL without the check.
- The errors that start with `mg_key_null` and `mg_key_twice` become `key_not_unique`.

Metrics (ADR-0025), in the same service (`demo/dbt/editor/metrics.py`):

| Call | Answer |
|---|---|
| `GET /metrics`, `POST /metrics/query`, `GET /metrics/values` | the bodies of the same routes of API-CP |

- The metrics, dimensions and units come from the dbt project (`models/gold/_gold_models.yml`): dbt's metrics format, and in `config.meta` what it has no field for (`category`, `unit`, the moment behind a date, which column names an entity). MetricFlow makes the SQL from `semantic_manifest.json` in memory; it gets no connection.
- A query is one SQL statement with the parts `total`, `line`, `groups` and `points`, run by `metric_query.py` in its own process and the closed session of `query.py`, with bound parameters. `sql` in the answer has the values written in, for the SQL editor.
- Relied on in MetricFlow 0.214.0 and pinned by `demo/dbt/tests/test_metrics.py`, which `demo/dagster/tests/integration.sh` runs in the real image: `MetricFlowEngine.explain` with a client that only renders; parameters in `where_constraints` pass through unchanged; a day filter on `metric_time` is applied before grouping; the current metrics format of dbt-oss 2.0.15 gives `semantic_manifest.json`.
- Limits (points, groups, series, filters and their values, listed values) are named values in `metrics.py`; a test compares them with `openapi.json`.

What people save for their metrics (`demo/dbt/editor/own_metrics.py`):

| Call | Answer |
|---|---|
| `GET /metrics/tables`, `GET`/`PUT`/`DELETE /metrics/tables/{schema}/{name}`, `PUT`/`DELETE /metrics/definitions/{name}`, `GET`/`POST /metrics/charts`, `PUT`/`DELETE /metrics/charts/{id}` | the bodies of the same routes of API-CP |

- State: `meanings/SCHEMA/NAME.json`, `metrics/NAME.json` and `charts/ID.json` in the volume `user-models`; what a save replaces in `previous/`. The backup names these files too, each at most as large as a model's SQL (`422` `too_large`). The MetricFlow engine is in memory, made at start and after each change, and replaced only by a complete one.
- A save: the form is checked against the tables and columns; the dbt YAML is made in a temporary copy of the project and nowhere else; `dbt parse` (its exit status counts, not its file); the engine; then `EXPLAIN` with each dimension. It is tried with the definitions known to be good only. At start those are found beside the requests, by halves (ADR-0025, decision 6).
- In the YAML a person's metric is `own_NAME`, and `filled_NAME` counts the values of an average; the answers have NAME. Ratios are not in it: our SQL divides the parts as whole numbers.
- `DELETE /models/{schema}/{name}` answers `422` `in_use` while a metric or a link uses the table; otherwise its meaning goes with it.
- `table_left_out` comes from the reasons for which the pipeline leaves models out; `table_behind` from comparing the time of the model's file, and of the saved models that it reads, with the table's newest snapshot.

## IF-ARTIFACTS: dbt and dlt run records

The Control Plane reads what the pipeline records as it runs, on the volumes `dbt-runs` (written by `dagster-code`) and `dlt-runs` (written by `ingest` and the daily load), mounted read-only through the volumes' groups ([`compose.control-plane.yaml`](../../deployments/compose/compose.control-plane.yaml)).

| Record | Behaviour relied on | Test |
|---|---|---|
| dbt `manifest.json`, `run_results.json` | schema exactly `manifest/v12` and `run-results/v6` ([`connectors/dbt/src/artifacts.rs`](../../connectors/dbt/src/artifacts.rs)); another version is refused, not guessed | `connectors/dbt/tests` (recorded runs), `control-plane.sh` (live) |
| dlt `load.json` | the project's own format written by `ingest.py`, unknown fields refused ([`connectors/dlt/src/artifacts.rs`](../../connectors/dlt/src/artifacts.rs)) | `connectors/dlt/tests`, `control-plane.sh` |
| dbt docs site, `docs/` on `dbt-runs`, written by [`dbt_docs.py`](../../demo/dagster/scripts/dbt_docs.py) with `dbt docs generate --target-path --output-dir --duckdb-cdn-base` | `index.html` names its own files relative to itself and holds its settings in one inline script, `window.__DBT_DOCS__ = {…};`, which moves to `config.js`; another form is an error, and the site before stays | `demo/dagster/tests/test_dbt_docs.py` (the script, with a stand-in for dbt), `control-plane.sh` (live) |
| The same page in the browser | it imports `{duckdb_cdn_base}/+esm` and uses `selectBundle`, `AsyncDuckDB`, `ConsoleLogger` and `LogLevel` of it; DuckDB-WASM takes `custom_extension_repository` and loads `parquet` and `json` from `{repository}/v1.4.3/wasm_eh/` | a browser, by hand (ADR-0031) |

Planned (ledger RUN-06): these records move to the environment's run bucket on RustFS and the two volumes go; the reader then uses IF-S3.

## IF-DAGSTER-GQL: Dagster GraphQL

The Control Plane calls the second, internal webserver `dagster-webserver-ops` (no published port; roadmap "Re-plan 2026-12-24", decision 1) at `POST /graphql`, through the HTTP/1 client in [`http1.rs`](../../crates/control-plane/src/http1.rs); one call, connection included, has 15 s (`http1::TIMEOUT`, a project choice), after which the Control Plane answers that the orchestrator is unavailable.

| Call | Used for | Behaviour relied on |
|---|---|---|
| `runsOrError(limit)` | run list | a union result whose `__typename` names success or error |
| `schedulesOrError(repositorySelector)` | pipelines with their schedules | — |
| `runOrError(runId)` | one run | `RunNotFoundError` for an unknown id |
| `runsOrError(filter: {tags})` | idempotency: the run of a key | the key is the run tag `morrow-glow/idempotency_key`; a tag filter returns the runs that carry it |
| `launchRun(executionParams)` | start a run | `LaunchRunSuccess` carries the run id |
| `terminateRun(runId, terminatePolicy)` | cancel | `SAFE_TERMINATE` interrupts a run that is `QUEUED` or `STARTED`, and answers `TerminateRunFailure` with the run for one that is `STARTING` or has ended. The Control Plane asks again every 0.5 s until a `STARTING` run has started, and shows it as `canceling` meanwhile (kept in memory: a restart of the Control Plane forgets the request). `MARK_AS_CANCELED_IMMEDIATELY` is not used: near the end of the start the process no longer reads the mark and does all its work (seen on 2026-12-30) |
| `launchRun` with `selector.assetSelection` | run one saved model | only the assets named are built |
| `launchRun` with `assetSelection` and without `assetCheckSelection` (ADR-0026) | run an own pipeline: a run of `retail_daily` limited to its `builds`, with the tag `morrow-glow/pipeline` | the tests of the chosen assets run too; an unknown asset, or only some of the Bronze tables, is `InvalidSubsetError` for this run only (tried on Dagster 1.13.33, 2026-12-30; the whole path in `control-plane.sh`). A retry carries the tag |
| `runsOrError(filter: {statuses})` | refuse a save while a run is queued or running | — |
| `refreshComponentState(locationName, defsStateKey)` | load saved models | runs `dbt parse` in the code location and reloads it before it answers; about 6 s (measured 2026-12-30). Needs `dagster code-server start` |
| `logsForRun(runId, afterCursor, limit)` | a page of events | `EventConnection` with a cursor to resume from |
| `capturedLogs(logKey: [runId, "compute_logs", file], cursor, limit)` | stdout and stderr | the webserver reads its own instance's compute-log manager; for staging and prod replaced by IF-DAGSTER-LOGS |

Tests: `crates/control-plane/tests/runs.rs` (fake), `control-plane.sh` (real webserver).

## IF-DAGSTER-CODE: code server

The webservers and the daemon load the definitions from `dagster-code` over Dagster's gRPC code-server API, at the port named in [`workspace.yaml`](../../demo/dagster/workspace.yaml) and [`compose.dagster.yaml`](../../demo/dagster/compose.dagster.yaml); health by `dagster api grpc-health-check`. Tests: [`demo/dagster/tests/integration.sh`](../../demo/dagster/tests/integration.sh).

## IF-DAGSTER-LOGS: compute logs on S3

Planned (E2b part 2, ADR-0021; ledger RUN-06, RUN-07, RUN-08). Run workers write compute logs with `dagster_aws.s3.compute_log_manager.S3ComputeLogManager` into one bucket per environment (name proposed in PR #150, not decided); the Control Plane reads them directly, so the webserver and the daemon hold no storage key.

Behaviour of the writer, read in the source at the pinned version (`dagster_aws/s3/compute_log_manager.py`, `dagster/_core/storage/cloud_storage_compute_log_manager.py`). None is pinned by a test yet; each needs a test against the real run worker on RustFS before the reader relies on it:

| ID | Behaviour |
|---|---|
| IF-DAGSTER-LOGS-1 | Object key `{prefix}/storage/{run_id}/compute_logs/{file}.out` for stdout and `.err` for stderr, `ContentType: text/plain` |
| IF-DAGSTER-LOGS-2 | With `upload_interval` unset (default `None`) nothing is uploaded until the step ends; with it set, partial logs go to `{key}.partial` each interval; an empty partial is not uploaded |
| IF-DAGSTER-LOGS-3 | A log counts as complete when its final `.err` object exists; with `skip_empty_files` on, an empty stderr is never uploaded, so the log never counts as complete; a `.partial` object stays after the final upload |
| IF-DAGSTER-LOGS-4 | A log longer than `DAGSTER_TRUNCATE_COMPUTE_LOGS_UPLOAD_BYTES` (default 50 MiB) is truncated before upload |
| IF-DAGSTER-LOGS-5 | The local copy in `local_dir` holds the whole log until upload and is deleted after it; the directory must be writable in the run container |

## IF-S3: RustFS S3

Path-style S3 REST with Signature V4, on the internal network only. The region is `MG_RUSTFS_REGION` in [`config/defaults.env`](../../config/defaults.env) (`us-east-1`); RustFS gets it as `RUSTFS_REGION`. Measured on RustFS 1.0.7 on 2026-12-30, not relied on by the code: GetBucketLocation reports that region (empty for `us-east-1`), and a signature for any region is accepted. Every caller today holds the root key (separate keys per environment are TM-E6, ledger ENV-05); services that only query are to use the read-only user of IF-S3-6.

| Caller | Calls |
|---|---|
| [`bootstrap.sh`](../../deployments/compose/lakehouse/bootstrap.sh) | `GET /{bucket}?list-type=2&max-keys=1`, then `PUT /{bucket}` if missing (curl `--aws-sigv4`, in the RustFS image) |
| the same | the admin API, to create the read-only user of the bucket `warehouse` (IF-S3-6) |
| CLI `doctor` ([`doctor.rs`](../../apps/cli/src/doctor.rs)) | `GET /` signed with RustFS's well-known default credential, inside the RustFS container; passes only when it is refused (`403`) |
| Polaris, pipeline (PyIceberg, DuckDB) | table data and metadata in `warehouse-<env>` (credential vending off) |
| Control Plane ([`objects.rs`](../../crates/control-plane/src/objects.rs), PR #150; not called by an endpoint yet) | `GET /{bucket}/{key}` with `Range: bytes={offset}-{last}`, a reader key per environment (policy: `s3:GetObject` on its own bucket) |

| ID | Behaviour relied on | Test |
|---|---|---|
| IF-S3-1 | Every request must carry `x-amz-content-sha256` (curl 7.76 in the Polaris image sends none, so the bootstrap runs in the RustFS image) | `smoke-test.sh` (bootstrap succeeds) |
| IF-S3-2 | `PUT` of an existing bucket answers `200`, so existence is checked with a list first | `smoke-test.sh` |
| IF-S3-3 | A ranged GET answers `206` with `Content-Range: bytes {first}-{last}/{size}`; a range at or past the end, and any range of an empty object, answers `416` with code `InvalidRange`. The reader takes `206` only when the range starts at the offset asked for, and `200` (a server that ignored the range) only at offset 0 and no longer than asked | [`objects/run.sh`](../../crates/control-plane/tests/objects/run.sh) (RustFS 1.0.7); the `200` and mismatch cases in `objects.rs` unit tests |
| IF-S3-4 | A missing key in the reader's own bucket answers `404` with code `NoSuchKey`, also without `s3:ListBucket` (measured on RustFS 1.0.7; AWS S3 answers `403` there); a refusal answers `403` with its code, which the reader keeps: `AccessDenied` (another environment's bucket, present key or not), `SignatureDoesNotMatch` (wrong secret), `InvalidAccessKeyId` (unknown key). `RequestTimeTooSkewed` (clock skew) is not pinned | [`objects/run.sh`](../../crates/control-plane/tests/objects/run.sh) |
| IF-S3-5 | RustFS listens for S3 on `RUSTFS_ADDRESS` (`:{port}`), and only there | `smoke-test.sh`, step 17 |
| IF-S3-6 | RustFS's admin API (`PUT /rustfs/admin/v3/add-canned-policy`, `add-user`, `set-user-or-group-policy`), signed as S3, repeats without error; a user with `s3:GetObject` on one bucket is refused (`403`) a write, a delete, a list, another bucket and the admin API | `smoke-test.sh`, step 12 |

## IF-POLARIS: Polaris

Credential vending is off; clients reach storage with their own key (ledger ENV-01).

- **Management API v1** (`/api/management/v1`), bootstrap only: `catalogs`, `catalog-roles` and their `grants`, `principal-roles`, `principals` and their `principal-roles`, `principals/{name}/reset`.
- **Iceberg REST catalog** (`/api/catalog/v1`): `oauth/tokens` (client credentials), namespaces and tables; used by the bootstrap and the pipeline, and planned for the collector (ADR-0008).

The catalog API listens on `QUARKUS_HTTP_PORT`, health and metrics on `QUARKUS_MANAGEMENT_PORT` (smoke test, step 17). A catalog keeps the S3 endpoint and the region it was created with; the bootstrap stops when they differ from `config/defaults.env`.

Tests: [`smoke-test.sh`](../../deployments/compose/scripts/smoke-test.sh) (catalogs, principals and their isolation: ledger ENV-01 to ENV-03).

## IF-POSTGRES: databases

The server listens on `PGPORT`, which `pg_isready` and `psql` in the same image use too (smoke test, step 17). Polaris keeps its metastore in the database `polaris` (schema `polaris_schema`, JDBC, [`compose.yaml`](../../deployments/compose/compose.yaml)); Dagster keeps its instance storage (runs, event logs, schedules) in the database `dagster`, made by `dagster-db-setup` (ledger RUN-05). Tests: `smoke-test.sh`, `demo/dagster/tests/integration.sh`.

## IF-ONTO: Open Ontologies

The Control Plane starts the engine as a child process and speaks MCP over stdio (newline-delimited JSON-RPC, `protocolVersion` `2025-06-18`); the engine has no network port. Enabled tools only (`--tools-allow` in [`ontology.rs`](../../crates/control-plane/src/ontology.rs)): `onto_load`, `onto_stats`, `onto_query`, `onto_reason`, `onto_lint`, `onto_enforce`, `onto_shacl`. The binary is built from the pinned source on the user's computer, as the file `open-ontologies` in `data/local/ontology` (read-only in the container, ADR-0028), and not shipped by the project. The Control Plane looks for it on each request, so it is used as soon as it is there; without it the page says that the ontology is not installed.

Tests: `crates/control-plane/tests/ontology.rs` against a fake engine; the real engine only when `MG_OPEN_ONTOLOGIES` names the built binary (otherwise that test does nothing).

## IF-DOCKER: Docker API subset

Partial: [`docker-gate`](../../crates/docker-gate/) is built and tested, but no Compose file runs it yet; the launchers of staging and prod runs will reach the Docker Engine only through it (ADR-0021 decision 16, E2b). It passes these calls and refuses the rest ([`route.rs`](../../crates/docker-gate/src/route.rs)): `GET|HEAD /_ping`, `GET /version`, `POST /containers/create` (body checked against the environment's policy, [`create.rs`](../../crates/docker-gate/src/create.rs)), `GET /containers/{id}/json`, `POST /containers/{id}/start|stop|wait`, `DELETE /containers/{id}`, `GET /networks/{id}`, `POST /networks/{id}/connect`, with an optional version prefix. Calls on a container it did not create are refused.

Tests: [`rules.rs`](../../crates/docker-gate/tests/rules.rs) with requests recorded from docker-py, [`tests/docker/run.sh`](../../crates/docker-gate/tests/docker/run.sh) (real engine).

## IF-CLI: CLI and Docker Compose

`morrow-glow up`, `down` and `status` run `docker compose` with the product's files and profiles ([`stack.rs`](../../apps/cli/src/stack.rs)); `doctor` runs `docker` and `docker exec` checks ([`doctor.rs`](../../apps/cli/src/doctor.rs)). Tests: `apps/cli/tests`, [`one-command.sh`](../../deployments/compose/tests/one-command.sh).

Optional features (ADR-0028): `up` passes the chosen ones as `MG_FEATURES` (`metrics`, `ontology`, separated by commas) to the Control Plane and the model editor. The installation of the ontology, a process of its own, writes `data/local/ontology/install.json` while it runs: `{"state": "installing" | "stopped" | "failed", "percent": 0-100}`. The file is gone when the engine is complete, which appears under its name in one step. `GET /api/v1/features` answers `{"features": [{"name", "state", "percent"}]}` with these states, `installed` and `not_installed`; `percent` is null for the last two.

## IF-HEALTH: health checks

| Service | Check |
|---|---|
| PostgreSQL | `pg_isready -h 127.0.0.1` |
| RustFS | `GET /health/ready` on the S3 port. `GET /health` answers `200` while S3 still answers `503` at start-up (measured on RustFS 1.0.7, 2026-12-30), so it does not show that clients can start |
| Polaris | `GET /q/health` on the management port |
| Dagster webservers | `GET /server_info` |
| `dagster-code` | `dagster api grpc-health-check` |
| Control Plane, web app | `morrow-glow-control-plane health` against `GET /api/v1/health` and the web app's `GET /up` |

Tests: [`health.sh`](../../deployments/compose/scripts/health.sh), `smoke-test.sh`.

## Planned interfaces of our own

| ID | What | Plan |
|---|---|---|
| API-CP environments | `/api/v1/environments/{env}/...` for every route except `health` and `openapi.json` | ADR-0021 decision 8 |
| API-MCP | read-only MCP for agents: tool allowlist, authorization per call, bounded queries, audit | roadmap M4; `AGENTS.md` 5 |
| API-CP further endpoints | assets, lineage, ontology changes plan, deployment status | `GRAND_DESIGN.md` section 6 |
