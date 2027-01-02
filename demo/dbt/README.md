# dbt project: Silver and Gold

The demo's dbt project (ADR-0012 layout: `demo/dbt/`). It builds **Silver** from the Bronze tables of the dlt ingestion ([`../ingestion/`](../ingestion/)): typed, deduplicated, one row per key in its latest version, plus the history of customer versions. From Silver it builds **Gold**: dimensions (date, store, product, customer as SCD Type 2) and facts (order lines, payment events) with a documented grain and local dates in each store's time zone. dbt unit tests pin the SCD2 and time-zone edge cases with hand-written rows (see "Edge cases"). `scripts/docs.sh` generates dbt's static docs site. The metric golden query (`golden/`) computes the proposed revenue metrics from Gold with plain SQL, and its recorded result is the reference that the metric layer must reproduce (see "Metric golden query"). The project uses no dbt package; a check makes sure that any package added later is vendored and nothing is fetched at run time (see "Packages"). Publishing the docs in the branch preview is a later week-6 deliverable: **planned, not built**.

- dbt-oss 2.0.15 (dbt v2, Apache-2.0) with DuckDB 2.0.1 writes Iceberg tables through the Playground's Polaris catalog ([ADR-0013](../../docs/adr/0013-dbt-v2-with-duckdb-driver.md), proposed; measured in [`spikes/w6-dbt-version/`](../../spikes/w6-dbt-version/)).
- Every row is synthetic (D005).
- Tested end to end against the generator's ground truth (see "Tests").

## Usage

From the repository root, with the Playground running and Bronze loaded:

```sh
deployments/compose/scripts/compose.sh up -d --wait && deployments/compose/scripts/compose.sh wait lakehouse-bootstrap
demo/ingestion/scripts/ingest.sh sync        # Bronze (see ../ingestion/README.md)
demo/dbt/scripts/dbt.sh build                # Silver and Gold, as mg_writer
demo/dbt/scripts/docs.sh data/local/dbt-docs  # the docs site, generated as mg_reader (see "Docs")
demo/dbt/scripts/dbt.sh --reader show --inline "select order_date_local, sum(line_amount) from lake.gold.fct_order_items where order_status <> 'cancelled' group by 1 order by 1"
demo/dbt/scripts/dbt.sh --reader show --output json --limit 1000 --inline "$(python3 demo/dbt/tests/check_metrics.py dump-sql)"   # the metric golden query
```

`scripts/dbt.sh` runs dbt in a container on the stack's internal network (`compose.dbt.yaml`), as `mg_writer` by default or as `mg_reader` with `--reader`. Its other arguments go to dbt.

## Files

| Path | Purpose |
|---|---|
| `dbt_project.yml` | Project `mg_retail`; every model is incremental (merge; `dim_customer_scd2` delete+insert), ignores `--full-refresh`, and enforces its contract; Silver in the namespace `silver`, Gold in `gold` |
| `catalogs.yml` | The Polaris catalog, attached by dbt as the database `lake`; `scripts/render_config.py` fills in the port of [`config/defaults.env`](../../config/defaults.env) |
| `profiles.yml.in` | Profile template; `scripts/render_config.py`, run by `scripts/entry.sh`, fills in the secrets, ports and region when the container starts |
| `macros/silver.sql` | The shared parts of the Silver models: each Bronze row's capture mode and record time, the order of a key's changes, the current state and the version keys (see "Capture modes") |
| `macros/gold.sql` | `local_date`: the date of a UTC timestamp in an IANA time zone |
| `macros/saved_models.sql` | How the models saved in the SQL editor refill their tables (see "Saved models") |
| `macros/as_of.sql` | As-of reads: the versions' windows, the state at an instant, at the end of a period and as known at a record time (see "As-of queries") |
| `macros/generate_schema_name.sql` | The configured schema is the Iceberg namespace (`silver`, `gold`), with the variable `mg_schema_suffix` appended for a rebuild (see "Rebuilding from Bronze") |
| `models/silver/_bronze_sources.yml` | The seven Bronze tables and their columns, and the ingestion's commit records `mg_load_commits` |
| `models/silver/_silver_models.yml` | Every Silver column with its type, descriptions and tests |
| `models/silver/*.sql` | One model per table |
| `models/gold/_gold_models.yml` | Every Gold column with its type, the grain of each table, descriptions and tests |
| `models/gold/*.sql` | Dimensions and facts |
| `models/gold/_gold_unit_tests.yml` | dbt unit tests: the SCD2 and time-zone edge cases with hand-written rows (see "Edge cases") |
| `golden/` | The metric golden query `revenue_metrics.sql` and its recorded results `demo.json` (demo data), `small.json` (test data) and `small-cdc.json` (the test data with change logs) (see "Metric golden query") |
| `data-tests/` | SQL tests of the SCD2 dimension (one current version, contiguous windows), of a deleted product's past sales (still in the facts), of the change sequence across the versions tables and of the commit records, and the rules of Silver's current state on hand-written changes (see "Capture modes"); `data-tests/generic/`: the tests applied to each Silver table in `models/silver/_silver_models.yml` (capture columns, soft deletes, and, on the Bronze table it reads, commit records, one capture mode per load and ties). A test is a Dagster asset check of the table it is attached to; the SQL tests that read several tables name theirs in `meta.dagster.ref` (dagster-dbt's rule) |
| `editor/` | The SQL editor's service: `server.py` (HTTP), `query.py` (runs one query in a closed DuckDB session), `model_sql.py` (from a person's SQL to a dbt model), `saved_models.py` (the stored models, and which of them the pipeline can use) (see "Saved models"), `metrics.py` (the metrics: definitions, MetricFlow, answers) and `metric_query.py` (runs a metric's SQL in a closed session) |
| `packages.yml`, `vendor/` | Not present: the project uses no dbt package. Vendored packages would go here (see "Packages") |
| `runtime/` | `requirements.txt` (dbt-oss with hashes), DuckDB library and extension checksums, ADBC driver manifest |
| `compose.dbt.yaml` | The dbt client services `dbt` (mg_writer) and `dbt-reader` (mg_reader) |
| `scripts/` | `install-runtime.sh`, `dbt.sh`, `docs.sh`, `rebuild.sh` with `compare_dumps.py` (see "Rebuilding from Bronze"), and the container entry point `entry.sh` |
| `tests/` | `integration.sh` (end to end), `check_silver.py`, `check_gold.py`, `check_metrics.py` and `check_asof.py` (its comparisons with the landing files and the golden results), `capture_scenario.py` (hand-written batches that switch a table's capture mode, and their expected rows), `check_packages.py` (only vendored packages), `test_editor.py` (unit tests of `editor/`; those of the parser need DuckDB, so pre-commit skips them and [`../dagster/tests/integration.sh`](../dagster/tests/integration.sh) runs all of them in the pipeline image), `fixtures/mg_vendor_probe/` (a synthetic package for the vendoring test) |

## Silver

Seven tables in the namespace `silver`, one per Bronze table: `stores`, `products`, `customers`, `orders`, `order_items`, `payments`, `returns`. Two more keep every version of customers and products: `customer_versions` (without names and e-mail addresses, for the SCD2 dimension in Gold) and `product_versions`. Every table can arrive as timestamp rows or as a change log with deletes, and can switch between the two (see "Capture modes").

| Rule | How |
|---|---|
| Types | Timestamps become `timestamptz` (UTC), money `decimal(18,2)`, dates `date`. Every column is declared in `_silver_models.yml` and the contract is enforced (see "Known limitations" for why) |
| Duplicates | Exact duplicate rows of Bronze become one row |
| Current state | One row per key: its latest change in the key's sequence (see "Capture modes"), SCD Type 1 with soft deletes. A deleted key stays with its last known attributes |
| Late and out-of-order arrivals | A run reads every Bronze row loaded since the latest load that Silver already holds (dlt's load ID), not since the latest `updated_at`, and recomputes each key with a new row from that key's whole Bronze history. A late order, or a batch loaded before an earlier one, is read by the next run, and an older version that arrives later never replaces a newer one |
| Missing Bronze tables | A Bronze table appears with the first batch that has rows for it (no returns in the first days). Until then the Silver table is created empty, with the columns declared in `_bronze_sources.yml` |
| Provenance | Each row keeps `_mg_batch_date`, `_mg_source_file`, `_mg_source_line` and `_dlt_load_id` of the Bronze row of its latest change, the record time `_mg_committed_at`, and `_mg_capture` (see "Capture modes") |
| Tests | `unique` and `not_null` on every key; `accepted_values` on statuses and categories; `relationships` from orders, lines, payments and returns to the tables they refer to |

Time zones: Silver keeps UTC. Local dates are computed in Gold.

### Capture modes

The ingestion declares each table's capture mode in `bronze.toml` and records it on every Bronze row as `_mg_capture` ([ingestion README](../ingestion/README.md), "Capture modes"): `timestamp` (the whole source row as of its `updated_at`; deletes are not visible) or `change_log` (one change event with `_mg_op` and `_mg_seq`; deletes included), or `full_load` for a row of a full load (every row the source has as of `_mg_full_load_at`; a switch between the two modes starts with one). Silver reads the mode of each row, not the configuration. Rows loaded before `_mg_capture` existed get it from their change columns.

- **One sequence per key, whatever the mode** (`change_order` in `macros/silver.sql`), as Databricks AUTO CDC orders changes (`SEQUENCE BY`, a struct for ties): the source time `updated_at`; within the same instant `_mg_seq` (a timestamp row, which has none, first); then arrival (load, file, line). The latest change decides the current state. A change that arrives late with an earlier source time goes into the history, not into the current state; this holds across a switch between modes too, where AUTO CDC also treats snapshot versions and change sequences as one ordering. A full load's rows take part in the same sequence as whole rows, like timestamp rows.
- **Full loads and the deletes they imply** (`full_load_deletes` in `macros/silver.sql`), as Databricks AUTO CDC FROM SNAPSHOT deletes a key that a newer snapshot lacks and Fivetran's re-sync marks the rows it did not receive as deleted. A key gets a delete at the full load's time when it has a change before that time, its latest change before it is not a delete, and the full load does not have it; of several full loads that miss it after the same change, only the first. The delete is a row of the full load: its load, batch, file and record time, line 0 (no line of the file), `_mg_capture` `full_load`, no `_mg_seq`. It takes part in the key's sequence like any change: a later change of the key (a late extract, a change event) comes after it. The ingestion requires a full load at a switch of mode, as Airbyte's refresh and Debezium's initial snapshot ([ingestion README](../ingestion/README.md), "Capture modes"), so the new mode starts from a complete baseline, including the deletes that timestamp extracts could not show.
- **Same time, change log and timestamp row.** The generator gives `_mg_seq` in source-time order, so for a pure change log the sequence above is the sequence of `_mg_seq`. A database change log (stage 2) must give its commit time as `updated_at`, as a CDC source's sequencing column does.
- **Ties.** Two whole rows (timestamp rows or a full load's) with the same key and `updated_at` and different contents are ordered by arrival, which the source does not guarantee. The data test `timestamp_ties` (on the key of each current-state table) lists them as a warning, with the row that decides the current state; exact duplicates are not ties.
- **Every table has the same columns** whatever its mode: `is_deleted`, `deleted_at` and `_mg_seq` (empty for a timestamp row, which is never a delete, and for a full load's), `_mg_committed_at`, `_mg_capture`.
- **Version keys** of `customer_versions` and `product_versions`: for a change event, the entity key and `_mg_seq` joined by `#`; for a timestamp row, a full load's row or a delete that a full load implies, the entity key and the source's `updated_at` text joined by `@`, then `#` and the MD5 of the version's attributes as JSON (from the Bronze text), so two rows with the same `updated_at` and different attributes are two versions and an exact duplicate is one. This combines dbt snapshots' `dbt_scd_id` (MD5 of key and `updated_at`) with dlt's row version (a hash of the row's content). MD5 is used as a content key, not for security.
- **Tests.** `one_capture_mode_per_load` (every load of a Bronze table has one mode); `capture_columns_match_mode` (on every Silver table: a change-log row has its sequence number, and in the versions tables its operation; a timestamp row has neither and is never deleted; a full load's row has no sequence number, and only its implied deletes, on line 0, have an operation); `timestamp_ties` (warning); `accepted_values` and `not_null` on `_mg_capture`; `silver_current_state_rules` includes switches in both directions and a tie (see "Edge cases").
- **End to end.** `tests/capture_scenario.py` writes customers batches after the generator's nine days that switch customers to the other mode, through a full load, with ties, duplicates, older source times, a delete, a key that a later extract shows again and a key that the full load does not have; `tests/integration.sh` compares the result with expected rows written by hand and writes a report (see "Tests").

### Change events

Customers and products can arrive as change logs (ADR-0016). With the generator's `[cdc]`, their Bronze rows carry `_mg_op` (`insert`, `update` or `delete`) and `_mg_seq` (one sequence over the source), and a delete carries only the key, `updated_at` (the delete time) and the change columns ([ingestion README](../ingestion/README.md), "Bronze contract"). Silver reads both input shapes and gives the same columns either way:

| | With change events (as `generator.toml` writes them) | Without (a timestamp source, as the generator's `small.toml`) |
|---|---|---|
| Order of a key's changes | `updated_at`, then `_mg_seq`, so two changes in the same second are ordered | `updated_at`, ties by arrival, as for every other table |
| `customers`, `products` | The latest change decides. After a delete the row stays, with its last known attributes, `is_deleted` true and `deleted_at` the delete's source time (soft delete); a re-insert makes it live again | `is_deleted` false; `deleted_at` and `_mg_seq` empty |
| `customer_versions`, `product_versions` | One row per change, deletes as tombstones (attributes empty). Key: the entity key and `_mg_seq` joined by `#` | One row per key and `updated_at`. Key: the entity key and the `updated_at` text joined by `@`; `_mg_op` and `_mg_seq` empty |

- **Which shape.** A Bronze table loaded without change events has no change columns. Silver adds them as empty typed columns (`union all by name`). Which columns a row has is decided by its capture mode; rows of both modes of one key are ordered in one sequence (see "Capture modes").
- **Current state.** A run recomputes every key that has a change in a load it reads, from that key's whole Bronze history. A late change, or a delete that arrives in a later batch than its source time, still gives the right state.
- **Record time.** Every row of every Silver table carries `_mg_committed_at`, the commit time of the Bronze load that brought its change: the ingestion's commit records (`bronze.mg_load_commits`, joined on `_dlt_load_id` and the table name; ingestion README, "Commit records"). The current state carries the record time of its latest change. A row whose load has no record yet is left out, and the data test `has_commit_records` of that Silver table fails; the next `load` or `sync` of the ingestion fills the record, and the next run reads that load (it is not older than the watermark, because the ingestion fills missing records before it loads anything). `bronze_commit_records_one_per_load` fails if a load has two records.
- **Tests.** `is_deleted` and `_mg_committed_at` not null; `deleted_rows_have_deleted_at` (on every current-state table: a row is deleted exactly when it has a delete time, its latest change's source time); `_mg_op` is `insert`, `update` or `delete`; `silver_change_sequence_unique` (no sequence number twice across both versions tables); `silver_current_state_rules` (the current state's rules on hand-written changes whose landing lines contradict their sequence numbers: two changes in the same second, a delete, a re-insert, an update that arrives after the delete that follows it, a source without change events; see "Edge cases"). Tombstones are exempt from the `not_null` tests of attributes.
- **Gold.** `dim_customer_scd2` follows Databricks AUTO CDC, SCD Type 2: it reads the key's changes in Silver's sequence, deletes included. A change opens a version when it is the key's first, follows a delete, or changes a tracked column (`segment`, `city`, `signup_date`; AUTO CDC's `TRACK HISTORY ON`); a version ends where the next one starts or at a delete, so a deleted customer has no current version and a re-insert opens a new one. A late change is inserted into the history at its place in the sequence (AUTO CDC: "the previous history is not retained"). Two changes in the same instant leave the earlier one with an empty window (`valid_from = valid_to`). `dim_product` carries `is_deleted` and `deleted_at` (soft delete, as Fivetran's `_fivetran_deleted`).

### Incremental runs

Every Silver model is an `incremental` model with the `merge` strategy on its key:

- **First run:** reads all of Bronze and creates the table.
- **Later runs:** read the Bronze rows whose load ID is at least the highest load ID in Silver. The latest load is read again on purpose: a run with nothing new rewrites the same rows, so a repeated run changes nothing (checked by the test). A load whose rows all lose to newer versions is read again by later runs, which is harmless.
- dlt's load ID is the time of the load on the ingesting machine. A clock that goes backwards between loads could hide a load from the next run (see "Known limitations").

### Rebuilding a table

`mg_writer` can create and write tables but not rename or drop them (least privilege, [lakehouse bootstrap](../../deployments/compose/README.md)). Measured on 2026-12-12:

- dbt's full refresh (`--full-refresh`) creates `<model>__dbt_tmp`, then renames it over the old table. Polaris refuses the rename (`RENAME_TABLE`, 403). The old table stays, but the temporary table is left in the namespace, and every later run of that model fails: dbt first tries to drop the leftover, and Polaris refuses the drop (`DROP_TABLE_WITHOUT_PURGE`, 403).
- So the Silver models set `full_refresh: false`: dbt ignores `--full-refresh` for them and runs them incrementally. The test checks that no table is left behind.

A full rebuild of a Silver table is therefore an administrator's step: drop the table as `root` (Polaris management API); the next run creates it again from all of Bronze. Whether the writer should get the drop privilege instead is the founder's decision 2 in ADR-0013.

### Rebuilding from Bronze

Bronze keeps every row as it arrived, with its capture mode, so Silver and Gold can always be built again from it. `scripts/rebuild.sh SUFFIX` does that without touching the live tables, as `mg_writer`:

```sh
demo/dbt/scripts/rebuild.sh _rb1
```

1. `dbt run --vars "{mg_schema_suffix: '_rb1'}"`: every model into the namespaces `silver_rb1` and `gold_rb1`, from all of Bronze (`run`, so that a failing test does not skip the models below it);
2. `dbt test` with the same variable: the summary and the failing tests are printed;
3. live and rebuilt tables are dumped as `mg_reader` and compared table by table (`scripts/compare_dumps.py`: keys missing or extra, rows that differ, with an example). Exit 0 when every table is equal.

It then prints the administrator's steps to replace the live tables (stop loads and runs; as `root`, drop the tables of `silver` and `gold`; `dbt.sh build`; drop the suffixed namespaces). They are not run: `mg_writer` cannot drop (ADR-0013, decision 2). `tests/integration.sh` runs `rebuild.sh` after the capture scenario: the incremental runs, mode switch included, must equal the rebuild.

## Gold

Six tables in the namespace `gold`, built from Silver. Each table's grain is in its description in `_gold_models.yml`.

| Table | Grain | Notes |
|---|---|---|
| `dim_date` | one row per calendar day | From the earliest to the latest local date of any order or payment; ISO week and weekday |
| `dim_store` | one row per store | With the IANA time zone in which its local dates are counted |
| `dim_product` | one row per product | Current attributes (SCD Type 1); the price at order time is on the order lines |
| `dim_customer_scd2` | one row per customer version | SCD Type 2: valid from `valid_from` (inclusive) to `valid_to` (exclusive, empty for the current version), `is_current`, `version_number`. Segment and city; no names or e-mail addresses. Databricks AUTO CDC, SCD Type 2: versions in Silver's sequence, a late change inserted into the history, a delete closes the window (see "Change events") |
| `fct_order_items` | one row per order line | The order's latest status; `order_date_local`, the order's date in its store's time zone (key to `dim_date`); `customer_version_id`, the customer version valid when the order was placed (key to `dim_customer_scd2`); price at order time; returned quantity and refund; `payment_completed_at` and its date in the store's time zone, `payment_completed_date_local`, when the order was paid in full, empty until then ([ADR-0025](../../docs/adr/0025-metrics.md), decision 3) |
| `fct_payments` | one row per payment event | Payments at checkout and refunds; `signed_amount` is negative for refunds, so its sum is the net amount received; `paid_date_local` in the order's store time zone |

| Rule | How |
|---|---|
| Recomputed, then merged | Every Gold model computes its whole result from Silver on every run and merges it into the table on its key. A status change, a late-arriving order or a customer version that arrives after the orders it applies to updates every row it touches. `dim_customer_scd2` replaces each customer's whole history instead (dbt's `delete+insert` on `customer_id`): a late change can change which change opened a version, and so its key, or remove a version, as AUTO CDC rewrites an SCD Type 2 history. Other Gold rows are never removed: no key of the demo data disappears, and `dim_date` only grows |
| Local dates | `local_date(ts, tz)` turns a UTC timestamp into the date in the store's time zone with DuckDB's `timezone()` (time zone data from ICU, built into the DuckDB library). The online store counts in UTC |
| SCD2 join | A fact gets the customer version whose window contains the order's `ordered_at` |
| Tests | `unique` and `not_null` on every key; `relationships` from the facts to every dimension; `accepted_values`; three SQL tests in `data-tests/`: each customer has exactly one current version; a customer's windows follow each other in version order without gap or overlap (an empty window is allowed); every Silver order line of a product deleted in Silver is in `fct_order_items` with its quantity and amount, so revenue does not change when a product is deleted (`tests/check_gold.py` checks that the whole period has such lines); four unit tests (see "Edge cases") |
| Data minimization | Names and e-mail addresses stay in Silver; Gold and `customer_versions` do not carry them |

Recomputing costs a full read of the Silver tables per run, which is fine at the demo's size (see "Known limitations").

### Edge cases

`models/gold/_gold_unit_tests.yml` holds four dbt unit tests. Each replaces the model's inputs with a few hand-written rows and compares the model's result with the expected rows, column by column. They run in every `dbt build`, before the model they test is built. When a unit test errored (measured once, see "Known limitations"), dbt skipped that model, the models built from it and their tests. All rows are synthetic, with customer IDs `C9xxxxx` and order IDs `U9xxxxxx` that the generator never produces.

| Unit test | Model | Case |
|---|---|---|
| `scd2_versions_from_unordered_history` | `dim_customer_scd2` | Three versions of one customer arrive out of order, two of them on the same day: they are numbered by `updated_at`, each window ends where the next starts, only the last is current. A customer with one version has one current version without end |
| `scd2_versions_ordered_by_change_sequence` | `dim_customer_scd2` | With change events: two changes of one customer in the same second are numbered by `_mg_seq` (not by time or by the key's text), the earlier one has an empty window and the later one is current; a delete is not a version, so a re-insert is the customer's next version |
| `scd2_order_resolves_version_valid_at_order_time` | `fct_order_items` | Orders one second before a change, at the exact time of a change, inside a window, after the last change, and before the first version: the window includes its start and excludes its end, so they get the old version, the new version, the middle version, the current version and none |
| `local_order_date_follows_store_time_zone_and_dst` | `fct_order_items` | Tokyo (UTC+9): 14:59:59 UTC is the same day, 15:30 UTC the next day. London in 2026: 23:30 UTC on 28 March (winter time) is the same day, on 29 March (first day of British Summer Time) the next day; on 24 October (last day of summer time) the next day, on 25 October (winter time again) the same day. The online store counts in UTC |

What they catch (measured 2026-12-12 by changing a model and running `dbt build`, see the [progress file](../../docs/progress/2026-12-12-scd2-fixture.md)):

- the window's start made exclusive (`>` instead of `>=`): `scd2_order_resolves_version_valid_at_order_time` fails;
- local dates computed in UTC instead of the store's time zone: `local_order_date_follows_store_time_zone_and_dst` fails;
- `valid_to` taken from the previous version instead of the next: **no unit test fails**: dbt-oss 2.0.15 does not compare this `timestamptz` column (see "Known limitations"). Both SCD2 SQL tests in `data-tests/` fail, and `tests/check_gold.py` compares every column, so this mistake is still caught.
- measured 2026-12-20 ([progress file](../../docs/progress/2026-12-20-cdc-silver.md)): versions ordered by the version key's text instead of `_mg_seq` and `updated_at`: `scd2_versions_ordered_by_change_sequence` fails (its same-second keys `C900003#9` and `C900003#10` sort the other way as text).

The same idea for Silver, as a SQL test, because the generator writes its changes in sequence order and its data alone would not show a wrong order: `data-tests/silver_current_state_rules.sql` runs the current-state rules (`current_state` in `macros/silver.sql`) on hand-written changes and returns every row that differs from the expected one. Measured 2026-12-20 by changing the macro: without `_mg_seq` in the order of changes, 1 row differs (the same-second case); with a delete's empty attributes taken as the last known ones, 2 rows differ (the two deleted customers). That measurement was made on the earlier order of changes (capture segments, then `_mg_seq`) and not repeated for the order of AUTO CDC. Its capture cases: a timestamp row followed by a change event with an earlier source time (the event is history; the timestamp row stays the current state), a change-log delete followed by a timestamp row with the insert's source time (still deleted), and a timestamp tie (the later arrival wins).

## Saved models

People can save a query of the web UI's SQL editor as a Gold or Silver model ([ADR-0024](../../docs/adr/0024-sql-editor.md)). They write ordinary SQL; `editor/` makes the dbt model from it.

- **What a person writes:** one `SELECT`, or `create [or replace] table [if not exists] [silver.|gold.]NAME as select …`. Tables are named as they are (`gold.fct_order_items`, `silver.stores`). `{{ ref('…') }}`, `{{ local_date('…', '…') }}` and, in a query that is only run, `{{ source('bronze', '…') }}` also work, so a Gold model of the project can be opened, changed and saved under another name. Upper and lower case do not matter in table names. A query that is only run may be a `create table … as select` too: its `SELECT` runs, and nothing is created.
- **Its layer:** Gold. `create table silver.NAME as select …` makes a Silver model, which may read Silver only; SQL that reads one Bronze table makes a Silver one too.
- **An own Silver table from Bronze** ([ADR-0026](../../docs/adr/0026-data-modelling-on-the-screen.md)): one Bronze table, no joins or totals, and a key, the columns that identify one row. A repeated or empty key is refused at the save, and the check stands inside the model, so a run that finds one fails and leaves the table as it was. The save also compares the rows with a draft of its own (`editor/bronze.py`) and warns about old versions, deleted rows and a key that is too fine or too coarse. `POST /models/draft` writes such SQL as a start.
- **Own pipelines** (`editor/pipelines.py`): a name and the tables to bring up to date; which tables a run builds is worked out from the models at each run.
- **A query that reads Bronze** gets a warning. The message names the Silver table to read instead. That table comes from dbt's manifest of this project: the only Silver model that reads the Bronze table, or, of several, the only one built with `current_state` (one row per key). `mg_load_commits` has none.
- **Its name:** a table is identified by schema and name, so `silver.orders` and `gold.orders` can both exist; only a schema and name that the project declares is refused. dbt wants names that are unique across schemas, so it knows a saved model as `gold__orders` with the alias `orders`. `ref()` takes the name in dbt, or for a saved model the name of its table when only one has it.
- **A table name without its schema:** a saved model needs exactly one declared table of that name; the model itself does not count. Otherwise the error lists the matches. A query that is only run reads the first one that exists in Gold, Silver or Bronze, in that order.
- **What dbt gets:** DuckDB's own parser reads the statement (`json_serialize_sql`). Each table name is replaced by `ref()`, comments and everything else stay, and names of `with` queries are told apart from tables. These calls are the only templates in the model: the person's text never reaches dbt as a template. The SQL that dbt compiles must equal the SQL that the editor ran, or nothing is saved.
- **What is refused,** with a message that says what to change: tables that the pipeline does not build; table functions other than `range`, `generate_series` and `unnest`; functions that read settings or variables, change something or run text as SQL; `DESCRIBE`, `SHOW` and `SUMMARIZE`; a model that reads its own table, directly or through others; columns without a plain name, named with a reserved word, or of a type that Iceberg cannot hold here. A saved model that another one reads must be built once before the other can be saved. The parser gives these checks; in the pipeline the model's session also has local files closed (`mg_saved_model_setup`), which the other models of a run do not need.
- **What an answer says besides the rows:** `model`, how the query would be saved (its layer, the tables it reads, and why it cannot be saved), and `warnings`: `schema_missing`, `schema_ambiguous` (instead of `schema_missing`, when more than one table has the name) and `reads_bronze`, with the place in the text that was sent, counted in Unicode characters. Lines in DuckDB's error messages are also those of that text. A query that the editor cannot follow runs all the same, without warnings: a `PIVOT` statement, for example.
- **How its table is filled:** emptied and filled again on every run, in one transaction (`mg_refill`): readers see the old rows until the new ones are there, and a query that fails leaves them. A new column is added with its declared type. A column cannot be removed or change its type, because `mg_writer` may not drop a table: save under another name.
- **Memory:** 1 GB per saved model in the pipeline (`mg_saved_model_memory`), 512 MB in the editor. The build has more because it also holds the whole result and writes it. It cannot use the disk, because local files are closed, so a model over the limit fails with `File system LocalFileSystem has been disabled`. The limit before is set again for the other models of the run, also after such a failure (`mg_memory_limit_back`).
- **What is stored** in the volume `user-models`: the text as it was written (`gold/NAME.sql`), the text before the last change (`previous/gold/NAME.sql`), and the dbt model with its YAML (`build/gold__NAME.sql`); the same with `silver`. `NAME.json` beside the SQL holds the key and what the save found; `pipelines/NAME.json` is an own pipeline. The backup keeps all of this but `build/`, which the service makes again when it starts. Deleting a model leaves its table. A model that another saved model reads, or that a pipeline names, cannot be deleted.
- **The list of tables** (`GET /tables`) takes its names from the project's files and the volume at every call. Reading the columns of 23 tables takes 0.6 to 0.9 s (measured 2026-12-30), so the last answer is reused (0.01 s) while no declared table is missing in it and no saved model has got a new column; one older than 30 s is read again for the next call. So a new column of a loaded table can show one call late.

Each run adds one data file and one delete file to such a table; nothing merges them yet (after 7 runs: 8 data files and 7 delete files, measured 2026-12-30).

## As-of queries

Two questions about the past are answered from Silver and Gold (ADR-0016, "As-of rules"): the source's state at a time T (source time), and what the platform knew at a time R (record time, `_mg_committed_at`).

Where the windows are:

- **Silver's versions tables** (`customer_versions`, `product_versions`) are change feeds: one row per change, deletes as tombstones, each with its source time and record time, like Delta Lake's change data feed. They store no window; `version_windows` computes it when read, so the same table also answers "as known at R" (keep the rows recorded by R, then compute the windows).
- **Gold's `dim_customer_scd2`** stores its windows, like the SCD Type 2 targets of Databricks AUTO CDC (`__START_AT`, `__END_AT`) and dbt snapshots (`dbt_valid_from`, `dbt_valid_to`). It has one time axis, the source time (see "Known limitations").

Both use half-open windows `[valid_from, valid_to)`, so the same predicates apply to both. The macros in `macros/as_of.sql`:

| Macro | What it gives |
|---|---|
| `version_windows(relation, key, recorded_by=none)` | Every version with `valid_from` (its source time), `valid_to` (the source time of the key's next change in Silver's sequence, empty for the latest) and `is_tombstone`. With `recorded_by`, only the versions recorded by then |
| `valid_at(at, prefix)` | The version valid at the instant `at`: `valid_from <= at` and (`valid_to` empty or `at < valid_to`). A version superseded in the same instant has an empty window and never matches |
| `valid_at_period_end(end, prefix)` | The version in effect at the end of a period whose exclusive end is `end`: `valid_from < end` and (`valid_to` empty or `valid_to >= end`). A change exactly at `end` belongs to the next period |
| `day_end(local_day, tz)` | The exclusive end of a local day in an IANA time zone: the next local midnight there, as a UTC instant |

On `version_windows`, add `not is_tombstone`: at a delete time, and during a deletion, the entity has no version. In Gold a deleted customer simply has no window then. Two examples, each one query for `scripts/dbt.sh --reader show --inline "..."` (as `mg_reader`; dbt renders the macros):

```sql
-- Customers at the end of 2025-12-24 in Tokyo, as known now
select w.customer_id, w.segment, w.city
from ({{ version_windows(ref('customer_versions'), 'customer_id') }}) as w
where {{ valid_at_period_end(day_end("'2025-12-24'", 'Asia/Tokyo'), 'w.') }} and not w.is_tombstone

-- The same, as the platform knew it at 2025-12-25 09:00 UTC
select w.customer_id, w.segment, w.city
from ({{ version_windows(ref('customer_versions'), 'customer_id', recorded_by="timestamptz '2025-12-25 09:00:00+00'") }}) as w
where {{ valid_at_period_end(day_end("'2025-12-24'", 'Asia/Tokyo'), 'w.') }} and not w.is_tombstone
```

`tests/check_asof.py` checks these reads in `tests/integration.sh` (see "Tests"): every version's window; the state of every key at the source time of each of its changes and one second before, in Silver and in `dim_customer_scd2`; at the end of a period that ends exactly at a change; at the end of every day in UTC and in Asia/Tokyo, whose day boundaries differ; and as known at the record time of the two earlier builds, which must equal the current state that Silver held after each. The expected states are computed from the landing files, not from the models. With `small-cdc` it also checks ADR-0016's fixtures: a delete then a re-insert (the old version 1 second before the delete, none at the delete and during the deletion, the new version at the re-insert, in Silver and Gold), two changes in the same second (at that second the state after both, 1 second before neither; the earlier change has an empty window), a delete that arrives two batches late (live as known at an earlier build that ran before the delete arrived, deleted as known now) and every product delete, at least one (a version 1 second before, none at the delete).

Not covered yet: the state at a sequence number (ADR-0016, "At a sequence number S"), and "as known at R" in Gold, which has one time axis (it can be computed from Silver's versions as above).

## Metric golden query

`golden/revenue_metrics.sql` computes the revenue metrics from `gold.fct_order_items` with plain SQL, independent of any metric layer. Its result for a fixed configuration of the generator is recorded in `golden/`. The metric definitions (`models/gold/_gold_models.yml`, computed by MetricFlow, ADR-0025) reproduce it in the tests and through the API: that is the project's "golden total" (GRAND_DESIGN.md §5, metric acceptance).

**Definitions** (founder, 2026-12-30; [ADR-0025](../../docs/adr/0025-metrics.md), decision 3):

| Metric | Definition |
|---|---|
| counted orders | orders that are paid in full and whose latest status is not `cancelled` (`placed`, `shipped`, `delivered`) |
| `gross_revenue` | sum of `line_amount` of the counted orders' lines |
| `returned_amount` | sum of `refund_amount` of those lines (returns) |
| `total_revenue` | `gross_revenue - returned_amount` |
| `order_count` | number of counted orders |
| `average_order_value` | `total_revenue / order_count`, rounded half up to cents (exact: computed in whole cents, because dividing a decimal in DuckDB gives a double) |

- One row per currency and day on which the payment was completed, in the store's time zone (`grain` `day`; the column keeps its first name, `order_date_local`, because in all three data sets each order is paid when it is placed), and one total per currency (`grain` `total`). The demo has one currency (USD).
- Amounts belong to that day, also when a return or a cancellation arrives later: the figures of recent days change as later batches arrive.

**Golden results** (computed by `tests/check_metrics.py` from the landing files, not from the SQL):

| File | Data | Days | total_revenue | order_count | average_order_value |
|---|---|---|---|---|---|
| `golden/demo.json` | `demo/generator/generator.toml`, every batch | 30 local dates | 842428.28 | 5570 | 151.24 |
| `golden/small.json` | `demo/generator/tests/small.toml` (the test data), every batch | 10 local dates | 4938.55 | 80 | 61.73 |
| `golden/small-cdc.json` | `demo/generator/tests/small-cdc.toml` (the test data with change logs), every batch | 10 local dates | 6679.35 | 80 | 83.49 |

`small-cdc` has as many orders as `small`, but other products in them (its `[demand]`), so other amounts.

Why `total_revenue` can be checked against the generator: each order is paid in full at checkout, a cancellation refunds the whole order and a return refunds the returned quantity at the order's price. So the revenue of the orders not cancelled, net of returns, equals the net amount received (payments minus refunds) in the generator's ground truth, and `order_count` equals its orders not cancelled. Every golden file satisfies this.

**Checks:**

- `integration.sh` runs the golden query on Gold as `mg_reader` after all nine days of the test data are loaded and compares its result with the configuration's golden file (`golden/small.json` or `golden/small-cdc.json`). It also recomputes that file from the landing files and compares the total with the ground truth.
- pre-commit (`dbt metric golden results`) regenerates the data of every configuration that has a golden file and checks that each golden file is current whenever the generator, `golden/` or the checkers change. A change of the generator's output therefore needs a new golden file in the same commit (the hook prints the two commands).
- Checked by hand once, not automatically: the demo data through the whole pipeline. On 2026-12-12 its 28 batches were loaded into Bronze (61 s) and built (130 of 130 nodes, 11 s), and the golden query returned `golden/demo.json` exactly ([progress file](../../docs/progress/2026-12-12-metric-golden-query.md)).

## Docs

`scripts/docs.sh OUT_DIR` runs `dbt docs generate` as `mg_reader` and copies the site to `OUT_DIR` (a new directory). dbt-oss 2.0.15 compiles the project (which needs the catalog: the Bronze macros look tables up) and writes a self-contained static site, about 13 MB:

- `index.html` and `assets/` (the docs application);
- `info_schema/v1/*.parquet`: the project's metadata (models, sources, tests, columns with their declared types and descriptions, lineage edges, the compiled SQL), which the page queries in the browser.

Generating as `mg_reader` means compiling cannot write anything. The test checks that the site describes all 15 models, 8 sources and 201 tests, that every model has a description, every Gold model its grain and every column its type, and that no secret value is in it.

View it on loopback only, for example `python3 -m http.server --bind 127.0.0.1 --directory data/local/dbt-docs 8080`.

**In the web UI** the same site opens from the menu ("dbt docs"). There the code location generates it ([`dbt_docs.py`](../dagster/scripts/dbt_docs.py)) at the start, after each run and after each change of a saved model, with the pipeline's own account, `mg_writer`, because the catalog gives the code location no other; `dbt docs generate` compiles and builds nothing. Everything it loads comes from the web UI ([ADR-0031](../../docs/adr/0031-dbt-docs-in-the-web-ui.md)).

**What the page loads:**

- **DuckDB-WASM 1.32.0**, with which the page queries its Parquet files. `dbt docs generate` names `cdn.jsdelivr.net` for it, and DuckDB then loads its `parquet` and `json` extensions from `extensions.duckdb.org`. The site that `scripts/docs.sh` writes still does so; the one in the web UI does not (checked in Chromium on 2027-01-02: no request to another host). **On an upgrade of dbt**, compare the version in the new site's `index.html` with `@duckdb/duckdb-wasm` in `apps/web/package.json` and the extensions in `apps/web/scripts/duckdb-extensions.ts`.
- **dbt Labs telemetry:** the page has a client for `p.vx.dbt.com`, used only when its embedded configuration says `telemetry.enabled: true`. With `DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false` (set in `compose.dbt.yaml` and `compose.dagster.yaml`) it says `false`; the test checks it, and the browser sent nothing.
- Links (not requests) to `getdbt.com`, `docs.getdbt.com` and `state.dbt.com` in the page's buttons.

## Packages

The project uses **no dbt package** (no `packages.yml`). This section says why a package may only be vendored, and how.

**What dbt-oss 2.0.15 does with packages** (measured 2026-12-12 with no network, `docker run --network none`):

- It installs the packages listed in `packages.yml` **by itself before other commands**, not only on `dbt deps`: measured with `parse`, `compile` and `build` ("Auto installing dependencies while running `dbt build`"). It reads `dependencies.yml` the same way.
- A package from dbt's package hub is therefore fetched at run time: offline, `parse` fails trying `https://hub.getdbt.com/api/v1/index.json`. Git and tarball packages name a URL to download from (not measured here).
- A local package (`- local: <path>`) installs offline into the project's `dbt_packages/`, and its macros compile.
- Without packages, `dbt deps` does nothing and needs no network.

In the Playground the dbt container has no route out, so a fetch would fail rather than download; run elsewhere, it would download code at every run. So:

**Rule** (checked by `tests/check_packages.py`, in pre-commit and in the end-to-end test):

- `packages.yml` may list only vendored local packages, `- local: vendor/<name>`; no hub, git, tarball or private packages, no versions to resolve;
- no `dependencies.yml`, no `packages:` in `dbt_project.yml`;
- each vendored package has its `dbt_project.yml` and a license file, and each directory in `vendor/` is listed.

**Vendoring a package** (not done yet; adding a dependency is reviewed by the founder, AGENTS.md 3.3, "Before adding an upstream component"):

1. Check the package's license, version, supported adapters and security notices, and record it in the [dependency inventory](../../docs/dependencies/inventory.toml) (source URL, release tag and commit, license).
2. Copy that release's files, with its license, unchanged into `vendor/<name>/`. The repository's history then records exactly what is used.
3. Add `- local: vendor/<name>` to `packages.yml`.
4. Run `pre-commit run --all-files` and `tests/integration.sh`.

`scripts/entry.sh` copies `packages.yml` and `vendor/` into the container's copy of the project when they exist; dbt then installs the vendored packages there before each command, without network (it also writes a `package-lock.yml` there, not in the repository). The end-to-end test checks this path with the synthetic package `tests/fixtures/mg_vendor_probe` in a copy of the project.

## Security

- **Nothing downloaded at run time:** dbt-oss and its packages, DuckDB's library (dbt's driver, through the ADBC manifest in `runtime/adbc/`) and the extensions are installed on the host by `scripts/install-runtime.sh` and checked against the hashes in `runtime/`; the container mounts them read-only. dbt packages may only be vendored (see "Packages").
- **No route out:** the container runs on the stack's internal network only. Without the driver manifest dbt would download a driver from the dbt Labs CDN; with it, it does not (measured in the spike).
- **Telemetry off:** `DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false` and `DO_NOT_TRACK=1` (only the first works in 2.0.15, [telemetry inventory](../../docs/security/telemetry-inventory.md) F6). The test checks the writer's DNS lookups.
- **Secrets from files:** `scripts/entry.sh` writes the profile from the Compose secret files into a directory only the container user can read; no secret passes through an environment variable or an argument list (ADR-0006). The test checks outputs, dbt's files and the stack's logs for secret values.
- **Least privilege:** builds run as `mg_writer`, reads as `mg_reader`, which cannot write (checked). The container drops all capabilities and runs as uid 10020.
- **Saved models** (see "Saved models") are not trusted as the project's own models are: they hold no template of the person's, and only tables and functions that the editor allows.
- dbt SQL and Jinja are code: whoever changes a model can run SQL in the dbt container with the writer's rights (ADR-0012).

## Tests

```sh
sudo demo/dbt/tests/integration.sh     # root only for the packet capture
```

Before the stack starts, `integration.sh` parses the project with no network, checks that it lists no package that dbt would fetch, and installs the synthetic vendored package `tests/fixtures/mg_vendor_probe` with no network through `scripts/entry.sh` in a copy of the project. Then it starts a throwaway Playground project, loads the batches of a small generator configuration into Bronze with the ingestion, and builds Silver and Gold in four steps. `MG_TEST_GENERATOR_CONFIG` chooses the configuration: `small` (the default) or `small-cdc`, the same data with customers and products as change logs with deletes and the fixtures of ADR-0016 (see "Change events"). Run it with both:

```sh
sudo MG_TEST_GENERATOR_CONFIG=small-cdc demo/dbt/tests/integration.sh
```


1. Days 1 to 5 are loaded. The first build runs the four unit tests and creates the nine Silver and six Gold tables (`returns` empty). The test checks that all four unit tests passed.
2. Day 7 is loaded before day 6, and dbt runs. (Only `run`: until day 6 is loaded, some rows of day 7 refer to customers that Bronze does not hold yet, which the `relationships` tests would report; their order lines have no customer version in Gold until then.)
3. Days 6, 8 and 9 are loaded and dbt builds again; the metric golden query must return the configuration's golden file (see "Metric golden query"). Another build with nothing new must leave every row as it was, and `--full-refresh` must be ignored without leaving a table behind.
4. The capture scenario (`tests/capture_scenario.py`, see "Capture modes"): customers batches after day 9 switch customers to the other capture mode, timestamp to change log with `small` and change log to timestamp with `small-cdc`. Phase 1 is in the configured mode. With the ingestion's `[capture]` switched, a batch in the new mode must be refused until a full load of customers arrives, with Bronze unchanged; phase 2 is that full load, phase 3 a batch in the new mode. After phases 1 to 3, dbt builds and the rows of the scenario's keys in `silver.customers` and `silver.customer_versions` and the windows of those keys in `gold.dim_customer_scd2` must equal the expected rows written by hand in the script. The ties must be listed (the `timestamp_ties` warning on `customers`), and dbt must build with no failing test after each phase. Phase 4, a batch that does not match the declaration, must be refused with Bronze unchanged. Then `scripts/rebuild.sh _rb` rebuilds every model from Bronze and every Silver and Gold table must equal the live one (see "Rebuilding from Bronze"). With `MG_TEST_REPORT_DIR` set, the scenario's report (Bronze rows, Silver current state and versions, Gold windows, for each phase) is copied there as Markdown. Then `scripts/docs.sh` generates the docs site as `mg_reader` (see "Docs" for its checks).

After each of steps 1 to 3 it reads Silver as `mg_reader` and compares it with what the landing files say Silver must hold: for each key, the latest row among the loaded batches, all columns and provenance equal; for customers and products the current state after the latest change, and every version with its tombstones; and every row's record time against the commit records (`tests/check_silver.py`, which reads the files directly, independently of the models). It compares Gold the same way (`tests/check_gold.py`): every customer version's window, the dimensions, and every fact with its local date (computed with Python's `zoneinfo`), customer version, status and returns. When every batch up to the latest is loaded, it also compares with the generator's ground truth: row counts per table, latest order statuses, late arrivals, payment and refund totals and the net amount in Gold, the price-change fixture (lines carry the price at order time) and the SCD2 fixture (two versions with the change time as boundary; the fixture order placed before the change resolves to the old segment, the one after it to the new one). With `small-cdc` also the change logs' ground truth: changes per operation, the deleted keys, and the fixtures of ADR-0016 (a delete then a re-insert, two changes in the same second, a delete that arrives two batches late), and that every deleted product keeps its last known price. Then it runs the as-of queries and compares them with the states computed from the landing files (`tests/check_asof.py`, see "As-of queries"). It also checks that some order lines fall on another local date than their UTC date, so the time zone case is exercised. It also checks the column types, that `mg_reader` cannot write, that the writer looks up only `polaris` and `rustfs` and connects nowhere else (with root), and that no secret value appears anywhere.

Last run: 2026-12-20, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root, with an installed runtime reused (`MG_DBT_RUNTIME`), with the as-of checks and #68's generic Silver tests: `small` 253 checks and `small-cdc` 279 checks, all passed; the docs list 200 tests ([progress file](../../docs/progress/2026-12-20-cdc-asof.md)). Before: 236 and 252 checks with the full load at the mode switch, including the four unit tests, the metric golden query, the capture scenario's four phases with its Gold windows and the rebuild comparison; the docs list 200 tests since every data test became one Dagster asset check, 168 before ([progress file](../../docs/progress/2026-12-20-cdc-silver.md)); 210 and 226 checks after the alignment with Databricks AUTO CDC, without the full load; the same counts with the capture segments and the earlier Gold rule; 195 and 211 checks earlier that day, before the scenario checked Gold; 158 and 174 checks before the capture modes; 140 checks on 2026-12-13, after `main` with the metric golden query (#44) was brought into that branch, with the three unit tests; 136 checks with the package checks and the unit tests, a run that installed the runtime itself (one check more than with a reused runtime); 137 with the golden query and a reused runtime ([progress file](../../docs/progress/2026-12-12-metric-golden-query.md)); 134 with the package checks and a reused runtime ([progress file](../../docs/progress/2026-12-12-dbt-packages-vendored.md)); 133 with the unit tests ([progress file](../../docs/progress/2026-12-12-scd2-fixture.md)); 132 with the docs site ([docs progress file](../../docs/progress/2026-12-12-dbt-docs.md)); 129 before the docs checks ([Gold progress file](../../docs/progress/2026-12-12-dbt-gold.md)). Silver alone: 72 checks on 2026-12-12 ([progress file](../../docs/progress/2026-12-12-dbt-silver.md)).

## Known limitations

- **dbt-oss 2.0.15 column types.** Without an enforced contract, dbt creates an Iceberg table from its own reading of the query's column types and gets them wrong: `decimal(18,2)` becomes `float8` (money as a floating-point number), `timestamptz` becomes `timestamp without time zone`, and `bigint` becomes `integer`. Measured on 2026-12-12 with a probe model (the generated `CREATE TABLE` in dbt's debug log). With an enforced contract, dbt uses the declared types. Every Silver model therefore declares every column. Reporting this upstream is public communication and waits for the founder.
- **Schema changes.** With enforced contracts dbt requires `on_schema_change` to be `fail` or `append_new_columns`. `fail` stops every incremental run of dbt-oss 2.0.15: it reads the new rows' types through the same wrong mapping and reports type changes that did not happen (measured 2026-12-12). The models use `append_new_columns`: a newly declared column is added to the table; a changed type is not applied (that needs an administrator's rebuild).
- **Full refresh** is ignored (see "Rebuilding a table").
- **One time axis in Gold.** `dim_customer_scd2` shows the history as the platform knows it now: a late change is inserted and the windows around it are recomputed, as AUTO CDC's SCD Type 2 does ("the previous history is not retained"). Keeping what the platform believed at each moment as well is AUTO CDC's bitemporal form (`SYSTEM SEQUENCE BY`, a second sequence); it is not built. It can be recomputed from the versions with a record time up to that moment (ADR-0016, "As-of rules").
- **Full loads.**
  - A full load with no rows is refused by the ingestion: it would delete every key, which a source that failed to deliver also looks like. A table that really is empty needs a person to decide.
  - A delete that a full load implied stays in `customer_versions` and `product_versions` if a change that arrives later, with a source time before the full load, shows that the key was live then; the current state and Gold are right, and a rebuild (see "Rebuilding from Bronze") removes the stale tombstone. Versions tables only add and replace rows by key.
  - Whether the `delete+insert` of `dim_customer_scd2` commits as one Iceberg snapshot is not measured; a reader between the delete and the insert could see a customer without versions.
- **Silver recomputes every touched key from its whole Bronze history** on every run. That is quick at demo sizes; reading only the keys a batch touches is possible later.
- **Capture modes still planned:** a table whose every batch is a full load (a declared full-snapshot mode) and a source that is already an Iceberg table ([ingestion README](../ingestion/README.md), "Capture modes").
- **Gold is recomputed in full on every run** and merged: each run reads all of Silver and rewrites every Gold row (a new Iceberg snapshot per table, same values when nothing changed). Fine for the demo's size; an incremental Gold (only the keys touched since the last run, including the facts of customers with a late version) is possible later.
- **dbt-oss 2.0.15 unit tests** (measured 2026-12-12):
  - Fixture rows written as YAML are refused for `timestamptz` columns: dbt reads the Iceberg type as a struct ("Only primitive types like numeric, temporal and varchar are supported for unit_testing"). The unit tests write their rows as SQL (`format: sql`), so every expected row lists every column.
  - `timestamptz` columns are not compared: a wrong `valid_to` passed the unit test. dbt reads every `timestamptz` column of these tables as a struct and leaves all of them out of the sort order of its comparison query, so `valid_from`, `ordered_at` and `order_updated_at` are most likely not compared either (not measured one by one). The SQL tests and `tests/check_gold.py` cover them (see "Edge cases").
  - A unit test of an incremental model first looks up the model's existing table, so the first build on an empty lake failed: the unit tests errored, and dbt skipped `dim_customer_scd2`, `fct_order_items` and their tests. Each unit test sets `is_incremental` to false (the Gold models do not use it); with that, the first build passes.
  - Reporting these upstream is public communication and waits for the founder.
- **Gold removes rows only in `dim_customer_scd2`** (a customer's replaced history). Merging cannot delete a key that is no longer in the result. No key of the demo data disappears from the other Gold tables: deletes are soft (ADR-0016), and a deleted customer or product keeps its row. A deleted customer's last version in `dim_customer_scd2` ends at the delete, and `dim_product` shows the delete in `is_deleted` (soft delete).
- **Record time and the watermark.** The rows of a load without a commit record are left out of the change logs until the ingestion fills the record (see "Change events"). If a later load had a record first, the earlier load would be older than the watermark and would not be read again; the ingestion prevents that by filling missing records before it loads anything, and the data test reports the gap meanwhile.
- **One dbt run at a time.** Two concurrent runs of a model can merge the same rows twice. Runs launched through Dagster wait in its run queue and run one at a time ([`../dagster/README.md`](../dagster/README.md), "Runs, failures and retries"); dbt run directly with `scripts/dbt.sh` does not go through that queue.
- **Watermark clock.** The incremental watermark is dlt's load ID, the time of the load. A clock that goes backwards between loads could hide a load from Silver until it is rebuilt.
- **Root S3 keys.** The container uses RustFS's own keys, as Polaris and the ingestion do (Playground known limitation).
- **Docs page and its CDN.** The docs page loads DuckDB-WASM from jsDelivr when viewed (see "Docs"); its rendering is not verified yet.
- **Platforms.** Tested on linux/amd64. The same client passed the spike on linux/arm64 under QEMU emulation; this project was not run on arm64.

## Dependencies and licenses

dbt-oss 2.0.15 (Apache-2.0) and its Python dependencies mashumaro (Apache-2.0), msgpack (Apache-2.0) and typing-extensions (PSF-2.0); DuckDB 2.0.1 library and extensions (MIT). Details and SBOM notes in ADR-0013 and the [inventory](../../docs/dependencies/inventory.toml). Nothing is redistributed: each user downloads them from PyPI, GitHub releases and `extensions.duckdb.org`.
