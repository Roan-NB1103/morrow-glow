# CDC stage 1, item 3: Silver applies the change logs (ADR-0016)

- Date: 2026-12-20
- PR: [#68](https://github.com/Roan-NB1103/morrow-glow/pull/68) (draft), branch `claude/m2-cdc-silver`, first stacked on #67 (`claude/m2-cdc-record-time`, a73621a), whose commit records Silver reads; #67 is in `main` since 2026-12-20 (71668f3), and this PR's base is `main`
- Milestone: M2 (approved), the change data capture deliverable added before M3 by ADR-0016 decision 6
- Decision record: ADR-0016 (Proposed). The founder chose option A for Silver's input shapes in the agent session on 2026-12-20; this PR records it as decision 8, and with it the generator's optional `[cdc]` table (#65's first plan change)

## Acceptance test

From ADR-0016's plan item 3, as this PR words it:

1. Silver's `customers` and `products` hold one row per key in its current state; a key whose latest change is a delete keeps its last known attributes, with `is_deleted` and `deleted_at` (the delete's source time).
2. `customer_versions` and the new `product_versions` hold one row per change, deletes as tombstones, ordered by `_mg_seq`, each with its source time (`updated_at`) and record time (`_mg_committed_at`, from `bronze.mg_load_commits`).
3. A Bronze table without change columns gives the same Silver columns, by the earlier rules (decision 8).
4. `tests/check_silver.py` and the dbt data tests pass, including a build with nothing new that changes nothing, with `small.toml` and with `small-cdc.toml`.

## Design decisions

1. **Both input shapes, without looking at the table first.** Silver adds the four change columns to every read of a change-log table as empty typed columns (`union all by name` against `select ... where false`). A table loaded with `[cdc]` has them; one loaded without gets nulls, and the rules without change events apply. No adapter call is needed to inspect the table's columns. A table that mixes both fails the data test `silver_change_events_all_or_none`.
2. **One order for both shapes.** A key's changes are ordered by `_mg_seq desc nulls last`, then by the earlier order (`updated_at`, load ID, file, line). With change events the sequence number decides; without them it is empty everywhere and the result is the same as before.
3. **The current state is recomputed from Bronze.** A run takes the keys that have a change in a load it reads and recomputes each from its whole Bronze history: the latest change decides whether the key is deleted, and the latest change that is not a delete gives its attributes. Not chosen: competing with the row Silver already holds, as the other tables do: a deleted row would then also have to remember which change its attributes came from.
4. **Record time `_mg_committed_at`.** The name keeps it apart from `recorded_at` in the commit records (when the ingestion wrote the record). Silver joins the records on `_dlt_load_id` and the table name with an inner join: a row whose load has no record is left out, nothing is guessed, and `bronze_changes_have_commit_records` fails until the ingestion fills it. Because `load` and `sync` fill missing records before they load anything, a load without a record is never older than the watermark of a later run. `bronze_commit_records_one_per_load` fails if a load has two records (a table created again keeps the records of its first UUID).
5. **Version key.** With change events, the entity key and `_mg_seq` joined by `#` (`CF00002#39`), the breaking change approved on 2026-12-15. Without them, the earlier key with `@` and the `updated_at` text. The two forms cannot collide.
6. **New columns at the end.** `is_deleted`, `deleted_at`, `_mg_seq` and `_mg_committed_at` come after the provenance columns, where `append_new_columns` adds them to an existing table, so an upgraded lake and a new one have the same column order.
7. **Gold, as far as Silver's new rows need.** `dim_customer_scd2` skips tombstones and orders versions by `_mg_seq`. A version superseded in the same second gets an empty window (`valid_from = valid_to`), as ADR-0016's as-of rules say; the contiguity test now accepts it and compares neighbours in version order (by `valid_from` the two same-second versions had no defined order). Closing a deleted customer's window, and the delete in `dim_product`, stay in item 4.
8. **The end-to-end test could not pass on `main`.** Since the ingestion writes a run report per load (7b11ff8), `ingest sync` with `--no-deps` stops at the unwritable `dlt-runs` volume, because the job that hands it to the ingest user (`dlt-runs-init`) is not started. This PR runs that job first and removes the volume afterwards, as the ingestion's own test does.
9. **Hand-written changes where the generator cannot show a mistake.** The generator writes its changes in sequence order, so its data cannot tell an order by `_mg_seq` from one by time and line. The SQL test `silver_current_state_rules` runs the current-state macro on hand-written changes whose landing lines contradict their sequence numbers, and the Gold unit test's same-second keys (`C900003#9`, `C900003#10`) sort the other way as text. Each was checked against a deliberately broken model (Evidence, "Negative controls").
10. **A golden file per configuration.** `tests/check_metrics.py` matches a golden file to the landing files by its configuration's checksum, so `small-cdc` has its own `golden/small-cdc.json`, with the same values as `small.json`. The pre-commit hook verifies every file in `golden/`.

## Evidence

All on linux/amd64, Docker Engine 29.9.3, as root, with an installed runtime reused (`MG_DBT_RUNTIME`).

**End-to-end test** (`demo/dbt/tests/integration.sh`, a throwaway project per run):

| Configuration | Checks | Result | Time |
|---|---|---|---|
| `small` (the default) | 158 | all passed | 118 s |
| `small-cdc` | 174 | all passed | 129 s |

Both on 31b3e3b. Each run: the first build 156 of 156 nodes with the four unit tests passed; the build after all nine days 156 of 156; a build with nothing new changes no row and `--full-refresh` is ignored; the golden query returns the configuration's golden file (total_revenue 4938.55, 80 orders, 11 rows); the docs list 15 models, 8 sources and 137 tests. `small-cdc` adds the change-log checks after each step: the current state, every version with its tombstones, every change's record time against its commit record, and at the end the ground truth's operations and deleted keys and the four fixtures (re-insert, same second, late delete, product delete). An earlier `small-cdc` run (6196858) found two mistakes in the test itself, both fixed in 31b3e3b: the ground truth counts operations that never happened as 0, and the golden file has to be the configuration's own.

**Development stack** (a separate Compose project on the `small-cdc` landing files, built step by step):

- These runs came before `silver_current_state_rules` was added, hence 155 nodes instead of 156. Days 1 to 5 loaded, then `dbt build`: 155 of 155 nodes, the four unit tests passed, every data test passed. Silver: `CF00001` deleted on day 3 and live again on day 5; `CF00002`'s two same-second changes (sequences 39 and 40) with 40 current. Gold: `CF00002` has three versions, the second with the empty window [14:00, 14:00); `CF00001`'s first version ends at its re-insert (the tombstone is skipped).
- Day 7 loaded before day 6 (the late delete arrives first, its batch date later), then days 6, 8 and 9: `dbt run` 15 of 15, `dbt build` 155 of 155. The deleted keys equal the ground truth (`C000004`, `C000005`, `C000011`, `C000016`, `CF00003`; `PF001`); 24 customers, 52 customer changes, 9 products, 11 product changes, 24 current Gold customers.
- `check_silver.py` and `check_gold.py` with `--truth --types` on all days: every check ok, including the record time of each change against the commit record of its load and table (customers 9 loads, products 3 loads) and the fixtures of ADR-0016.
- Docs: 15 models, 8 sources, 137 tests (`scripts/docs.sh`, then the docs' parquet metadata).

**Negative controls** (a copy of the project, one change at a time, then restored and compared byte for byte):

| Change | Test | Result |
|---|---|---|
| `_mg_seq` removed from the order of changes (`change_order`) | `silver_current_state_rules` | fails, 1 row (the same-second case) |
| The delete filter removed from the last known attributes (`latest_state`) | `silver_current_state_rules` | fails, 2 rows (the two deleted customers) |
| `dim_customer_scd2` ordered by the version key's text | `scd2_versions_ordered_by_change_sequence` | fails |
| The latest `raw_customers` commit record hidden in `commit_times` | `bronze_changes_have_commit_records` (since 2026-12-20 the generic test `has_commit_records` on each Silver table; re-run on `customers`, below) | fails, 1 row; passes again once restored |
| Version key always from `updated_at` | `check_silver.py` | not run: it needs a rebuilt lake; the version comparison would see `CF00002`'s two same-second changes as one key |

Each test passed on the unchanged project before the change.

**Static checks:** `ruff format --check` and `ruff check` (`demo/ruff.toml`), `mypy --strict` on the three checkers, `check_metrics.py verify` (all three golden files current), `bash -n` on `integration.sh`; `pre-commit run --all-files`: 15 hooks passed.

## Known limitations

- (Done since, see "Aligned with vendor practice": a deleted customer's last version ends at the delete, and `dim_product` shows the delete.)
- The record time is in Silver only (ADR-0016's known limitation): Gold's SCD2 dimension has one time axis, the source time.
- `_mg_source_ts` and `_mg_tx_id` are not carried into Silver: the first equals `updated_at`, the second is the batch date for the generator (stage 2's transaction ID can be added then).
- Each run recomputes the touched keys from their whole Bronze history: one more read of the two small change-log tables per run.
- Rollback: superseded by "Redesign after the founder's review" below (rebuild from Bronze, which this PR leaves untouched).

## Redesign after the founder's review (2026-12-20)

The founder's review of the first version: Silver was verified only on the generator's data; rows extracted by `updated_at` are most of real operation, not a side case; and a rollback that works "for demo data only" is not a rollback. v0.1.0 is a waypoint, so what Silver does must hold for the product, not only for the demo. Asked to rebuild Silver on that basis and to show something that runs before discussing further.

**What changed** (commits 0a4de12, 512c60c, 7c848a4, 0b2e819 and the next):

1. **Capture mode declared per table.** `bronze.toml` `[capture]` (configuration `schema_version = 2`) declares each table `timestamp` or `change_log`, with its key. The ingestion refuses a batch that disagrees (change events into a table declared timestamp would lose their deletes; timestamp rows into a change log have no sequence), checks every row's key and UTC `updated_at`, and records the mode on every Bronze row (`_mg_capture`).
2. **A table can switch modes.** The declaration applies to the files that Bronze does not hold yet; loaded files keep the mode recorded with their rows. Measured end to end in both directions.
3. **Silver reads each row's mode.** Every table, not only customers and products, goes through one current-state rule. (The segment rule that follows was withdrawn the same day, see "Aligned with vendor practice".) A table's loads form capture segments (consecutive loads of one mode); a later segment is newer, so a switch is a cut and sequence numbers or times are not compared across it. Within a change-log segment `_mg_seq` decides; within a timestamp segment `updated_at`, then arrival, and ties are listed by a warning test.
4. **Version key for timestamp rows** includes the MD5 of the version's attributes: two rows with the same `updated_at` and different contents are two versions, an exact duplicate is one.
5. **Rebuild from Bronze** (`scripts/rebuild.sh`): every model into suffixed namespaces, its tests, then a table-by-table comparison with the live tables, and the administrator's steps to replace them. Bronze is never changed by Silver or Gold, so this is also the rollback: revert the code, then rebuild from Bronze (the administrator's drop is ADR-0013 decision 2).
6. **Capture scenario** (`tests/capture_scenario.py`): hand-written customers batches that switch the mode, with a tie, a duplicate, an older source time arriving later, two changes in one second, a delete, a key that a later extract shows again, and a batch that does not match the declaration. Expected rows are written by hand in the script; the test writes a Markdown report of Bronze, Silver and Gold for those keys.

**Evidence:** `demo/dbt/tests/integration.sh`, `small` and `small-cdc`: 210 and 226 checks, all passed, on ce3e910 with the Gold as-of proposal below (195 and 211 on 0b2e819, before the scenario checked Gold). Both include the scenario's three phases, with dbt building after each switch with no failing test (one warning: the tie), and the rebuild comparison: every Silver and Gold table rebuilt from Bronze equals the incrementally built one, mode switch included (small: 16 tables, `dim_customer_scd2` 53 rows; small-cdc: 16 tables, 58 rows; the rebuild's tests: 180, 1 warning, no error). Ingestion unit tests: 102 passed. Ingestion end to end (`demo/ingestion/tests/integration.sh` with `tests/bronze-small-cdc.toml`): 119 checks passed on 0a4de12 and again on 10b278e, with the change that applies the declaration only to files still to load. `pre-commit run --all-files`: 15 hooks passed; `ruff`, `mypy --strict` on the five checkers and scripts, `shellcheck`: clean.

**Found by running it:** after a switch, a change can carry a source time earlier than the version before it (C900103: extract at 04-06 10:00, then a change-log event at 04-05 00:00). Silver orders it after the switch, as designed; Gold ordered versions the same way and took each window's end from the next version, so the earlier version's window ended before it started and `scd2_windows_are_contiguous` failed. The same happens in the ordinary cut-over where the change log starts before the last extract and replays its changes (C900106, added to the scenario).

**Gold as-of rule (proposal, 2026-12-20; withdrawn the same day, see "Aligned with vendor practice"):** a version learned later corrects the history from its `updated_at` on. A version that a later-learned one starts at or before is superseded and keeps its row with an empty window (`valid_from = valid_to`), as two changes in the same second already did. The versions in effect then follow each other without gap or overlap, and the current version is the latest one learned, as in `silver.customers`. `dim_customer_scd2`, the data test `scd2_windows_are_contiguous` (no window ends before it starts; the versions in effect are contiguous) and the oracle in `tests/check_gold.py` implement it; the scenario's expected Gold windows are written by hand for both directions and both phases, and dbt now builds with no failing test after the switch. The test was made stricter, not weaker: it now also checks the versions in effect only.

## Aligned with vendor practice (2026-12-20)

The founder's instruction in the agent session: first align every design and module with established practice of vendor products; the project's own ideas and problems come after. Where vendors differ, the agent chooses and reports. The agent checked the public documentation on 2026-12-20 and replaced its own rules:

| Before (the agent's own rule) | Now (vendor practice) | Source |
|---|---|---|
| Capture segments: after a mode switch the newer mode always wins, sequence numbers and times are not compared across it | One sequence per key whatever the mode: source time, then `_mg_seq`, then arrival. A late change goes into the history only; the current state is SCD Type 1 with soft deletes | Databricks AUTO CDC: `SEQUENCE BY` (a struct for ties), late changes older than the current version do not change an SCD Type 1 target; snapshot versions and change sequences are one ordering |
| Gold: a version learned later corrects the history from its source time on; superseded versions keep an empty window | SCD Type 2 of AUTO CDC: a change opens a version when it is the first, follows a delete or changes a tracked column (`segment`, `city`, `signup_date`); a version ends at the next one or at a delete; a late change is inserted into the history | Databricks AUTO CDC (`STORED AS SCD TYPE 2`, `TRACK HISTORY ON`, `__START_AT`/`__END_AT`) |
| `dim_product` without the delete | `is_deleted` and `deleted_at` (soft delete) | Fivetran's `_fivetran_deleted` |
| A mode switch reads on from where the previous mode stopped | A switch starts with a full load; keys missing from it are deleted at its time (ADR-0016 item 6; see "Full load at a mode switch") | Airbyte's refresh, Debezium's initial snapshot, dlt's `pg_replication` initial load; Databricks AUTO CDC FROM SNAPSHOT and Fivetran's re-sync for the deletes |

Kept, because they already are vendor practice: the per-table capture mode (Airbyte's sync mode per stream, Fivetran's per-table history mode); the timestamp version key `key@updated_at#md5(attributes)` (dbt snapshots' `dbt_scd_id` combined with dlt's content-hash row version); judging only files still to load (Airbyte and Fivetran apply a changed setting from the next sync); the rebuild into suffixed namespaces, compared before replacing (Iceberg's write-audit-publish); Bronze append-only as the source for rebuilding Silver and Gold (Databricks' medallion guidance).

What changed in the code: `macros/silver.sql` (`change_order`, no segments), the column `_mg_capture_segment` removed from every Silver table, `models/gold/dim_customer_scd2.sql` and `dim_product.sql`, their data tests (`scd2_windows_are_contiguous` allows the gap of a deletion only where a delete closes the window; `scd2_one_current_version_per_customer` expects none for a deleted customer), the Gold unit tests (a delete closes a window; an unchanged update opens no version), both oracles (`tests/check_silver.py`, `tests/check_gold.py`) and the scenario's hand-written expectations (`tests/capture_scenario.py`). For the generator's change logs nothing changes: `change_seq` follows source time, so the order is the same.

**Found by running it:** a late row in the same instant as a change can take over the opening of a version (C900102, C900106 in the `small-cdc` scenario): the version's key changes, and a merge on the version key left the replaced row behind (two current versions; `scd2_windows_are_contiguous`, `scd2_one_current_version_per_customer` and the rebuild comparison failed). AUTO CDC rewrites an SCD Type 2 history, so `dim_customer_scd2` now replaces each customer's whole history (dbt's `delete+insert` on `customer_id`). Also: the ground truth's count of current Gold customers now leaves out the deleted ones.

**Evidence after alignment** (`demo/dbt/tests/integration.sh`, linux/amd64, root, installed runtime reused): `small` 210 checks and `small-cdc` 226 checks, all passed (the `small` run was before the last one-line fix to the ground-truth count, which reads the deleted keys and `small` has none). Each: first build 187 of 187; the four unit tests; the scenario's dbt builds after both phases with no failing test (one warning: the tie); every scenario row of Silver and Gold equals the hand-written rows; the rebuild from Bronze equals the live tables; the docs list 15 models, 8 sources and 168 tests (9 tests of the removed `_mg_capture_segment` columns gone, `not_null` on `dim_product.is_deleted` added). Static: `ruff check`, `ruff format --check`, `mypy --strict` on the scenario and both checkers; pre-commit hooks passed. Not measured: whether `delete+insert` commits the delete and the insert as one Iceberg snapshot (a reader between the two could miss a customer's history).

**Proposals that still need the founder's decision** (implemented so that they can be seen running; nothing is decided by merging):

1. Configuration `schema_version = 2` with `[capture]` required: a breaking change for any `bronze.toml` of version 1.
2. ~~The capture-segment rule~~: withdrawn, replaced by AUTO CDC's one sequence (above).
3. The timestamp version key `key@updated_at#md5(attributes)` (MD5 as a content key, not for security): kept, vendor practice.
4. The declaration applies to files still to load; batches already in Bronze are not judged again: kept, vendor practice.
5. The rebuild procedure: rebuild into suffixed namespaces, compare, then an administrator replaces the live tables: kept, vendor practice.
6. ~~The Gold as-of rule~~: withdrawn, replaced by AUTO CDC's SCD Type 2 (above).

Not done here and planned: a table whose every batch is a full load (a declared full-snapshot mode) and reading a source that is already an Iceberg table; Silver reading only the keys a batch touches; the bitemporal form (AUTO CDC's `SYSTEM SEQUENCE BY`) if past beliefs must be queryable.

## Full load at a mode switch (ADR-0016 item 6, 2026-12-20)

Decided by the agent under the founder's instruction to follow vendor practice first; the reasons are below, for the founder to review afterwards.

**Acceptance test:** the ingestion refuses a batch in a table's new capture mode until a full load of the table arrives, with Bronze unchanged; after the full load and a batch in the new mode, the scenario's keys in `silver.customers`, `silver.customer_versions` and `gold.dim_customer_scd2` equal hand-written rows in both directions, including a key that the full load lacks; dbt builds with no failing test; the rebuild from Bronze equals the live tables.

| Decision | Vendor practice it follows |
|---|---|
| A switch of capture mode starts with a full load; until then a batch in the new mode is refused | Airbyte: a change of sync mode needs a refresh; Debezium: a connector starts with an initial snapshot; dlt `pg_replication`: initial load, then the replication stream |
| The manifest marks a full load (`full_load`: `tables`, `as_of`); accepted under either declared mode | AWS DMS's task type "full load + CDC"; Airbyte's full refresh within an incremental connection |
| A key that the full load lacks, live by its latest earlier change, is deleted at `as_of` (soft delete) | Databricks AUTO CDC FROM SNAPSHOT (keys absent from a newer snapshot are deleted); Fivetran's re-sync marks unreceived rows `_fivetran_deleted` |
| The full load's rows and its implied deletes are ordered in the key's one sequence | Databricks AUTO CDC: snapshot versions and change sequences are one ordering |
| An empty full load is refused | Not covered by the vendors read; the agent's own safety choice, since an empty extract more often means a failed source than an empty table (Fivetran's re-sync is a person's action) |
| The term "full load", not "snapshot" | AWS DMS's term; "snapshot" names Iceberg snapshots and ADR-0015's rule in this project |

What changed: `demo/ingestion/ingest.py` (the `full_load` entry and its checks, the column `_mg_full_load_at`, the switch rule from the latest Bronze load of the table, `status` simulating it), its unit tests (107: a full load under either mode, malformed entries, a switch refused, then loaded after a full load); `macros/silver.sql` (`full_load_deletes`, the deletes joined into each table's changes), the versions models (an implied delete is read again on an incremental run for a key that a newer load touched), the Silver contract (`_mg_capture` accepts `full_load`) and the capture data tests; `tests/capture_scenario.py` (four phases: first mode, full load, new mode, refused; key C900107 that the full load lacks) and `tests/integration.sh` (a batch in the new mode before the full load must be refused).

**Evidence** (`demo/dbt/tests/integration.sh`, linux/amd64, root, installed runtime reused): `small` 236 checks and `small-cdc` 252 checks, all passed. The hand-written expectations of both directions matched on the first run. In each: the batch in the new mode before the full load is refused with `a change of capture mode starts with a full load` and Bronze unchanged; the full load (phase 2) and the batch in the new mode (phase 3) load; dbt builds after phases 1 to 3 with no failing test (warnings: the ties, 1 for `small` in every phase, 0, 0 and 1 for `small-cdc`); C900107, which the full load lacks, is deleted at 2026-04-07T00:00:00Z in `silver.customers`, has a tombstone in `silver.customer_versions` and a closed window in `gold.dim_customer_scd2`; C900102 with `small-cdc`, deleted before the full load, keeps its own delete; phase 4 is refused with the declaration's message; the rebuild from Bronze equals the live tables (rebuild tests: 172, 1 warning); the docs still list 168 tests. Ingestion unit tests: 107 passed (4 skipped without PyIceberg). Static: `ruff check` and `ruff format --check` on the scenario and `ingest.py`, `mypy --strict` (the scenario clean; `ingest.py` only the 11 import-not-found errors it had before), `shellcheck` on `integration.sh`.

## Every data test is one Dagster asset check (2026-12-20)

Found while checking the demo with change logs on (item 5): the Dagster test, run with #72's fix (the test was broken on `main` before), stopped with `error: test test.mg_retail.bronze_changes_have_commit_records has no single model to attach to`. dagster-dbt 0.29.33 makes a singular test an asset check only when it has exactly one parent or names its asset in `meta.dagster.ref`; otherwise the test still runs but is only an observation, so its failure shows on no asset (dagster-dbt's dbt reference, "Singular tests"; `get_asset_check_key_for_test` in 0.29.33). Nine of this PR's SQL tests had several parents or none; on `main` every SQL test has one.

| Vendor practice | Applied here |
|---|---|
| dbt: a check repeated for each table is a generic test, applied to each table in its YAML | `data-tests/generic/`: `capture_columns_match_mode` (every Silver table; `versions: true` for the versions tables), `deleted_rows_have_deleted_at` (every current-state table, not only customers and products), and, with the Bronze table as argument, `has_commit_records`, `one_capture_mode_per_load` and `timestamp_ties` (warning) on the current-state table that reads it |
| Dagster: a generic test is a check of the node it is attached to | Each of these is a check of its Silver table. A Bronze check sits on the Silver table that reads the Bronze table, because Silver is where its rows are left out; on the source it would be no check: dbt-oss 2.0.15, like dbt-core, gives a source test no attached node, and these tests have two parents (the table and `mg_load_commits`) |
| Dagster: a singular test with several parents names its asset in `meta.dagster.ref` | `scd2_one_current_version_per_customer` and `scd2_windows_are_contiguous` on `dim_customer_scd2`; `silver_change_sequence_unique` on `customer_versions` |
| Dagster finds a model's checks among the tests that depend on it (the manifest's child map), so a test without a parent is no check, `meta.dagster.ref` or not; dbt declares a dependency that the SQL does not show with a `-- depends_on: {{ ref(...) }}` comment | `silver_current_state_rules` reads no table (its changes are written in the test, as `customers`); `-- depends_on: {{ ref('customers') }}` makes `customers` its one parent, so it runs after `customers` and is a check of it |
| Dagster: source tests are checks with `enable_source_tests_as_checks` (default off: observations only) | On, in `demo/dagster/src/mg_dagster/defs/dbt/defs.yaml`, for `bronze_commit_records_one_per_load`, a check of `bronze/mg_load_commits` |

The Dagster test's checker (`demo/dagster/tests/check_assets.py`) derives the expected graph with the same rules, `meta.dagster.ref` included; it stops on a test without a parent or without a model to attach to, and names the checks that differ. The test names change (`silver_timestamp_ties` is now `timestamp_ties_<table>_raw_<table>__<key>`); `tests/integration.sh` looks for the customers one in the capture scenario.

```text
tests/integration.sh, small        236 checks, 0 failures (a02a8b4)
tests/integration.sh, small-cdc    252 checks, 0 failures (0fdfbc5 with 96b1e87's changes)
  both: build 219/219 (15 models, 200 tests, 4 unit tests); docs 15 models / 8 sources / 200 tests;
        capture scenario: the timestamp_ties warning on customers lists the ties (1 in phase 3)
dbt parse + the checker's expected graph: 200 tests -> 200 checks on 23 assets (15 models, 8 sources);
  silver_current_state_rules has the one parent customers
negative control (has_commit_records_customers_raw_customers, small-cdc data):
  unchanged: pass; latest raw_customers commit record hidden in commit_times: fails, 1 row;
  restored: pass; macro restored byte for byte
demo/dagster/tests/integration.sh at 96b1e87 with #72's two fixes applied (the test fails on main without them):
  189 ok, 0 not ok
  the webserver shows 23 assets (15 models, 8 sources), 32 dependency edges; each of the 200 tests
    is an asset check on the asset it tests; all 200 checks ran in the first run and passed
  fault run: materialized the 9 Silver models, none of the 6 Gold; retry: the 6 Gold models, 54 checks
  killed run: 2 of 15 models when its process died, marked failed after 56 s (limit 40 s);
    retry: 13 models, 162 checks of those and 37 planned but not run, all passed
```

The first Dagster run of this change (ad9bf3d with #72's first fix) found `silver_current_state_rules`: 199 of 200 checks attached, because a test without a parent is in no model's list of children. 96b1e87 declares its dependency.

## Waiting on the founder

- Still to confirm from #65: the product delete fixture.
