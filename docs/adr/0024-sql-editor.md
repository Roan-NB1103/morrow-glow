# ADR-0024: SQL editor: run any query, save a model

- Status: Proposed (2026-12-30). The order of work is decided: the founder moved MetricFlow, the MCP, the release preparation and the separation of environments to v0.2.0 and put "run the pipeline from an editor on the screen and see the result" first, and asked that people can also write and run SQL by hand (agent session, 2026-12-30). The design below is the agent's proposal.
- Date: 2026-12-30
- Deciders: founder
- Related: ADR-0012 (GUI editing), ADR-0013 (dbt-oss, `mg_writer` without a drop privilege), ADR-0021 (environments), ADR-0023 (Light); roadmap "Re-plan 2026-12-24" A3, A5 and decision 3, "Re-plan 2026-12-30"; threat model TM-C10, TM-D1, TM-E6

## Context

The screens start and watch the pipeline but change nothing in it. ADR-0012 plans editing through a git repository with change sets, and ADR-0021 allows it in dev only. Both need parts that do not exist yet (the change-set registry, runs per environment). This record takes the smallest part that is useful alone and that the later parts can absorb.

## Decision

1. **Two uses, one editor.**
   - *Run*: any single `SELECT`, written by hand, with table names as they are (`gold.fct_order_items`) or with dbt's `ref()`. It only reads. Nothing is stored.
   - *Save as a model*: a query worth keeping becomes a dbt model in Gold, part of the pipeline: built by every `retail_daily` run in dependency order, or alone on request.
2. **What only a saved model must satisfy.** Its tables are named by `{{ ref('…') }}` or `{{ source('…', '…') }}`, so that the pipeline knows its dependencies; `{{ local_date('…', '…') }}` is the only other template; every column has a name and a type that Iceberg holds. The editor names the replacement for each problem. Because no other Jinja is accepted, the SQL that the pipeline runs is the SQL that was tried out, and a saved text runs no code while dbt compiles it (TM-C10).
3. **Read-only by three independent means.** The statement type (one `SELECT`, run as a subquery); the catalog principal `mg_reader`; a RustFS user that may only read objects of the bucket `warehouse` (roadmap decision 3 of 2026-12-24). The DuckDB session is TM-D1's: external access and local files off, configuration locked, only the image's checked extensions, one process per query with a memory and a time limit.
4. **A service of its own, `model-editor`,** holds these read credentials, in the pipeline image. It is on the internal networks, publishes no port, and is called by the Control Plane only. It never holds the writer's secret; the code location, which does, reads the saved models from a read-only mount.
5. **A saved model's table is emptied and filled on every run** (an incremental model with a `delete` before the `insert`), because `mg_writer` may not drop a table. So a saved model can gain columns but not lose or retype them, and deleting a model leaves its table.
6. **Local mode only, no approval** (ADR-0012, section 5): the token's holder is the only person. Each save and delete is an audit line of the Control Plane.

## Not in this step

Editing the project's own models in place (they open, run, and save under another name), git history and diff of saved models, change sets, saved queries that are not models, editing dlt. They follow ADR-0012 and ADR-0021. When environments arrive (v0.2.0), saved models move to dev and are promoted; until then they are built in the one catalog there is.

## Consequences

- One more long-running container (memory: measured before Accepted) and one more volume, `user-models`. Backup does not cover the volume yet: the models must be added to the archive before v0.1.0 (ADR-0010 rule 1).
- Saving reloads the code location, which would end a run in progress; so a save is refused while a run is queued or running. A run that a schedule starts in the few seconds of a reload can still fail; its retry repeats it.
- Between the `delete` and the `insert` of a run, a reader can see an empty table. If the insert fails, the table stays empty until the next successful run.

## Alternatives

- *dbt's own preview (`dbt show`) as the writer*: any Jinja then runs next to the writer's secret (TM-C10).
- *Queries in the Control Plane with the Rust DuckDB crate*: one container less, but the process that holds the access token would run people's SQL, and dbt is needed anyway to resolve `ref()`.
- *DuckDB in the browser*: the browser would need storage credentials.
- *A separate query engine (Trino)*: outside Light's memory budget (ADR-0023).

## Validation

Before Accepted: an end-to-end test on the real stack (run, save, build alone, build twice without duplicate rows, delete); refusals of a write statement, a local file, a secret file and unsupported Jinja; the storage user's refusals (`smoke-test.sh`); a browser run of the whole path.
