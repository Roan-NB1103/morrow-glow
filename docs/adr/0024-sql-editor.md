# ADR-0024: SQL editor: run any query, save a model

- Status: Proposed (2026-12-30). The order of work is decided: the founder moved MetricFlow (back in v0.1.0 since the same day, [ADR-0025](0025-metrics.md)), the MCP, the release preparation and the separation of environments to v0.2.0 and put "run the pipeline from an editor on the screen and see the result" first, asked that people can also write and run SQL by hand, and that the service traces the tables of an ordinary `CREATE TABLE … AS`, also without schema names (agent session, 2026-12-30). The design below is the agent's proposal.
- Date: 2026-12-30
- Deciders: founder
- Changed by: [ADR-0026](0026-data-modelling-on-the-screen.md) (2026-12-30): SQL that reads Bronze can be saved, as Silver
- Related: ADR-0012 (GUI editing), ADR-0013 (dbt-oss, `mg_writer` without a drop privilege), ADR-0021 (environments), ADR-0023 (Light); roadmap "Re-plan 2026-12-24" A3, A5 and decision 3, "Re-plan 2026-12-30"; threat model TM-C10, TM-D1, TM-E6

## Context

The screens start and watch the pipeline but change nothing in it. ADR-0012 plans editing through a git repository with change sets, and ADR-0021 allows it in dev only. Both need parts that do not exist yet (the change-set registry, runs per environment). This record takes the smallest part that is useful alone and that the later parts can absorb.

## Decision

1. **Two uses, one editor.**
   - *Run*: any single `SELECT`, written by hand, with table names as they are (`gold.fct_order_items`) or with dbt's `ref()`. It only reads. Nothing is stored.
   - *Save as a model*: a query worth keeping becomes a dbt model in Silver or Gold, part of the pipeline: built by every `retail_daily` run in dependency order, or alone on request.
2. **The service turns the SQL into a dbt model; people write ordinary SQL.** A `SELECT`, or `CREATE TABLE name AS SELECT …`, is read with DuckDB's own parser; every table in it is looked up, and dbt gets a generated file in which the tables are `ref()` calls. The person's text is kept as written and shown in the editor. `ref()` and `local_date()` written by hand are understood too, and `source()` in *Run*; no other template is. Only the generated file reaches the writer, and it may hold one `SELECT` over the lakehouse's tables, without functions that read files, settings or secrets or that run text as SQL (TM-C10).
   **A saved model's dependencies are exact, never picked** (founder, 2026-12-30):
   - a name defined by `WITH` comes first, as in PostgreSQL;
   - a table is identified by schema and name; the same name may exist in several schemas (`silver.orders`, `gold.orders`). A table name without a schema is looked up in `silver`, `gold` and `bronze`: exactly one match is used, more than one is an error that lists the matches and asks for the schema (PostgreSQL would silently take the first of its `search_path`), none is an error;
   - only tables that the dbt project declares count: its models, its sources and the saved models. A table that merely exists in the lakehouse is refused, because nothing in the pipeline builds it;
   - **the editor is where Gold is made; the person is not asked for a layer** (founder, 2026-12-30). SQL that reads `silver` or `gold` is saved as a Gold model, SQL that reads `bronze` as a Silver model (next point). A joined or intermediate step that belongs to Silver is written as `CREATE TABLE silver.name AS …`; it reads Silver tables only, never Gold;
   - **SQL that reads `bronze` is saved as Silver only, with a key** (founder, 2026-12-30; replaces "cannot be saved" of the same day): one Bronze table, no aggregates, and a check for repeated keys inside the model; the rules are in ADR-0026. Until they are built, such a save is refused and the message names the project's Silver model of that table. dbt's guides draw the same line (`source()` only in staging models, one per source table, marts never on a source). Bronze keeps every version of a row that the source sent, and the source's repeated rows: in the demo `bronze.raw_orders` has 16,462 rows for 5,740 orders, so a plain sum of `order_total` is 2.9 times too high (measured 2026-12-30). *Run* may read Bronze and warns of this. A form that generates a Silver model from the project's macros (capture mode, history, personal data) comes with adding a dataset from the screens in v0.2.0;
   - only a schema and name that is already declared is refused. dbt wants unique model names, so the generated file is named `silver__orders` and has the alias `orders` (tested with dbt-oss 2.0.15 on 2026-12-30), and the asset key is made of the schema and the alias;
   - the lookup happens at the save and its result is stored as `ref()` calls, as PostgreSQL stores a view's; dbt checks them, orders the build by them and refuses cycles. The answer lists the tables (`depends_on`), and the page shows them.
   **The editor teaches to write the schema** (founder, 2026-12-30). A table name without a schema works when it is exact, but *Run* and *Save* answer with a warning that names the place and the full name, and the page offers to write it in. So that people know the names, the page lists the declared tables by schema with their columns, from the same list that the lookup uses; choosing one, or completing a name while typing, writes the full name.
   Quoted names ignore case, as DuckDB does. *Run* stores nothing and declares no dependency: there DuckDB's search path (`gold`, `silver`, `bronze`) applies, and a warning says when a name matches more than one table and which one was read.
3. **Read-only by three independent means.** The statement type (one `SELECT`, run as a subquery); the catalog principal `mg_reader`; a RustFS user that may only read objects of the bucket `warehouse` (roadmap decision 3 of 2026-12-24). The DuckDB session is TM-D1's: external access and local files off, configuration locked, only the image's checked extensions, one process per query with a memory and a time limit.
4. **A service of its own, `model-editor`,** holds these read credentials, in the pipeline image. It is on the internal networks, publishes no port, and is called by the Control Plane only. It never holds the writer's secret; the code location, which does, reads the saved models from a read-only mount.
5. **Tables are created only through dbt models in v0.1.0** (founder, 2026-12-30). Hand-written DDL comes with the environment dev in v0.2.0, with a separate right to drop and rebuild (ADR-0013, decision 2, option c).
6. **A saved model's table is emptied and filled in one transaction on every run**, because `mg_writer` may not drop a table. A failing query keeps the old rows. A saved model can gain columns but not lose or retype them, and deleting a model leaves its table.
7. **Leaving a page stops nothing** (founder, 2026-12-30). A save and a run go on in the services; only *Cancel* stops a run. A bar on every page shows what is in progress, from the server for runs, and keeps what ended until the person closes it. The SQL of a save that failed after its page was left can be opened again from the bar, also after a reload (kept in the tab until it is closed). *Cancel* shows "Canceling" until the run has stopped. A canceled or killed run leaves the old rows: all rows are replaced in one commit (tried on 3.47 million rows on 2026-12-30: during the query, between the delete and the insert, and with the process killed).
8. **Local mode only, no approval** (ADR-0012, section 5): the token's holder is the only person. Each save and delete is an audit line of the Control Plane.

## Not in this step

Editing the project's own models in place (they open, run, and save under another name), git history and diff of saved models, change sets, saved queries that are not models, editing dlt. They follow ADR-0012 and ADR-0021. When environments arrive (v0.2.0), saved models move to dev and are promoted; until then they are built in the one catalog there is.

## Consequences

- One more long-running container (about 30 MiB idle and up to 134 MiB during a query or a save, sampled on the demo on 2026-12-30) and one more volume, `user-models`. The backup holds what people wrote in it (ADR-0026).
- Saving reloads the code location, which would end a run in progress; so a save is refused while a run is queued or running, and a model whose save is overtaken by a run stays unloaded until it is run or saved again. A run that a schedule, a retry or a command starts during the reload itself (about 6 s, at most 40 s) can still fail; its retry repeats it.
- Each run of a saved model adds one data file and one delete file that nothing merges yet; table maintenance is a later step.

## Alternatives

- *dbt's own preview (`dbt show`) as the writer*: any Jinja then runs next to the writer's secret (TM-C10).
- *Queries in the Control Plane with the Rust DuckDB crate*: one container less, but the process that holds the access token would run people's SQL, and dbt is needed anyway to resolve `ref()`.
- *DuckDB in the browser*: the browser would need storage credentials.
- *A separate query engine (Trino)*: outside Light's memory budget (ADR-0023).

## Validation

Before Accepted: an end-to-end test on the real stack (run, save, build alone, build twice without duplicate rows, delete); refusals of a write statement, a local file, a secret file and unsupported Jinja; the storage user's refusals (`smoke-test.sh`); a browser run of the whole path.
