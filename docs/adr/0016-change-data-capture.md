# ADR-0016: Change data capture: a change log in Bronze, applied in Silver and Gold

- Status: Proposed (2026-12-15); every design decision below was taken by the founder in the agent session on 2026-12-14, 2026-12-15, 2026-12-16 and 2026-12-20, and the breaking change of keys and columns (Consequences) was approved on 2026-12-15; Accepted once the validation plan passes
- Date: 2026-12-15
- Deciders: founder
- Related: founder request of 2026-12-14 (change data capture); roadmap M2 (W5–7) and "Beyond v0.1.0" (v0.2.x), both changed by this record's PR; ADR-0006 (Iceberg writer), ADR-0013 (dbt with the DuckDB driver), ADR-0015 (run provenance, decision 1: the Bronze commit of each load is recorded); W5 generator (#34), Bronze ingestion (#35), SCD2 fixture (#43), metric golden query (#44)

## Context

The demo's sources only add and change rows today. The generator emits a customer again in full when its segment or city changes, and a product when its price changes. Bronze appends every batch (`write_disposition="append"` in `demo/ingestion/ingest.py`). Silver keeps the latest row per key by `updated_at` (`latest_per_key` in `demo/dbt/macros/silver.sql`), and Gold builds the SCD Type 2 customer dimension (`dim_customer_scd2`) from Silver's `customer_versions`. Nothing in the demo can delete a row, and the order of two changes with the same `updated_at` is not defined.

The founder asked how change data capture (CDC) fits this architecture: changes, including deletes, captured at the source and applied downstream in a way that can be replayed and audited.

Facts that shape the decision (retrieved 2026-12-15):

- **dlt 1.33.0 cannot apply deletes to Iceberg.** In the wheel pinned by `demo/ingestion/requirements.txt` (SHA-256 checked against the lock file), `dlt/common/libs/pyiceberg.py` `merge_iceberg_table` supports only the `upsert` and `insert-only` merge strategies and calls PyIceberg's `Table.upsert` in batches of 1,000 rows (`data.to_batches(max_chunksize=1_000)`), so a merge is not one Iceberg commit. `dlt/destinations/impl/filesystem/factory.py` removes the `cdc` strategy for Iceberg tables ("pyiceberg `upsert` cannot delete rows absent from the loaded data").
- **dlt's load ID is not the commit time.** `create_load_id()` in `dlt/common/storages/load_package.py` returns the Unix time at which the load package is created; it increases over time but comes before the commit to Iceberg. ADR-0015 decision 1 records the actual Bronze commit of each load.
- **PostgreSQL's `now()` is the start time of the transaction**, not its commit time ([PostgreSQL documentation, "Current Date/Time"](https://www.postgresql.org/docs/current/functions-datetime.html#FUNCTIONS-DATETIME-CURRENT)). An application column such as `updated_at DEFAULT now()` therefore does not order changes by commit. The logical replication protocol carries the commit's LSN (the position in the write-ahead log) and commit timestamp in each transaction's Begin message ([PostgreSQL documentation, "Logical Replication Message Formats"](https://www.postgresql.org/docs/current/protocol-logicalrep-message-formats.html)).
- **dlt's `pg_replication` is a verified source, not part of the dlt package.** dlt 1.33.0 ships `rest_api`, `sql_database` and `filesystem` under `dlt/sources`; `pg_replication` comes from the [verified-sources repository](https://github.com/dlt-hub/verified-sources/blob/master/sources/pg_replication/README.md). Its README (via Context7, 2026-12-15) says it reads published tables from a replication slot with logical decoding and the built-in `pgoutput` plugin, orders changes by `_dlt_lsn`, marks deletes in `_dlt_deleted_ts`, and keeps deleted rows with `hard_delete=False`. None of this is verified here; it is stage 2's spike.

## Decision

Bronze is an append-only change log that keeps every event; current state, deletes and SCD2 history are applied by dbt in Silver and Gold. File and database sources are brought to one change-event shape. Deletes are soft. Versions carry the source time and the time at which the platform recorded them. Stage 1 (generator) is part of M2, before M3; stage 2 (a database change-log reader) comes after v0.1.0.

The founder's decisions, each with the date it was taken in the agent session:

1. **Basic direction** (2026-12-14). Bronze appends every change event and never updates or deletes rows. Silver applies them: one current-state row per key and one row per version. Gold builds dimensions from Silver's versions. dlt's merge into Iceberg is not used for CDC, because it cannot delete and is not atomic (Context).
2. **Demo data** (2026-12-14): option A, the existing generator is extended. Rows of the changing entities get an operation type and a sequence number, assigned when the change happens at the source, and delete events are added.
3. **Delete semantics** (2026-12-14): soft deletes. Silver's current-state tables keep a deleted row with `is_deleted` and `deleted_at` (the source time of the delete). The versions tables keep a tombstone row for each delete. Gold's SCD2 dimension closes the last window at the delete time; a later re-insert opens a new version, so the deleted period has no version. Gold never removes rows. In the demo only customers and products are deleted. Erasure of personal data (removing rows for good) is a separate decision, not taken here.
4. **Record time** (2026-12-14). The versions tables carry, next to the source time, the time at which each change was committed to Bronze (from ADR-0015 decision 1), so both "the source's state at time T" and "what the platform knew at time R" can be reproduced. Gold's SCD2 dimension keeps one time axis, the source time.
5. **Database change-log reader** (2026-12-15): option A. A source PostgreSQL in an optional Compose profile (started only on request; it follows the Compose rules: loopback ports, no default credentials, secrets from files), read with dlt's `pg_replication`, added after stage 1 and adopted only after a spike. Not chosen: Debezium (a Java runtime, heavier images, more credentials and ports) and no database reader.
6. **Place in the roadmap** (2026-12-15): option A. Stage 1 is an added M2 deliverable before M3 (about one week; M3 and later shift by about a week). Stage 2 is planned after v0.1.0 (v0.2.x). Reasons: Gold's shape settles before M3 maps the ontology to it and reconciles metric results; the roadmap's "at most one integration spike at a time" and its reserve of about 25% stay intact.
7. **Where Silver reads the record time** (2026-12-16): option A. `ingest.py` appends one commit record per load and Bronze table (load ID, table, snapshot ID, commit time) to a Bronze table of its own, and a later run fills a record that a crash left out. Silver joins the records on `_dlt_load_id` and the table name, so Silver and Gold stay rebuildable from the catalog alone, and the backups of ADR-0010 hold the records with the tables. Not chosen: option B, dbt reads the run reports (#63) from their volume, which backups and retention would then have to keep as well.

8. **Silver's input shapes** (2026-12-20): option A. Silver reads a Bronze table that has the change-event columns by the rules of this record (order by `_mg_seq`, tombstones, `is_deleted`) and a table without them by the earlier rules (the row with the latest `updated_at`); its columns are the same either way. So `[cdc]` stays off in `generator.toml` until item 5 of the validation plan (the generator's optional table, confirmed with this decision; turned on by item 5's second part on 2026-12-20), and both shapes are tested end to end with the generator's `small.toml` and `small-cdc.toml`. Not chosen: option B, Silver for change logs only, with `[cdc]` turned on in the generator's default now and items 3 and 4 in one pull request: one path in Silver, but a larger pull request, and a source without change columns could no longer bring customers or products to Silver.

### Change-event shape (proposed; names settle in the implementation)

Every change event in Bronze, from any source, carries:

| Column | Meaning | Generator (stage 1) | PostgreSQL (stage 2, to verify) |
|---|---|---|---|
| `_mg_op` | `insert`, `update` or `delete` | set when the change is made | from the replication message type |
| `_mg_seq` | order of changes within one source; unique and increasing | a counter in the order the changes are made | the LSN |
| `_mg_source_ts` | when the change happened at the source (UTC) | the change's `updated_at`, or the delete time | the commit timestamp, not `now()` |
| `_mg_tx_id` | transaction or batch identifier (may be empty) | the batch | the transaction ID |
| provenance | where the row came from | `_mg_source_line`, `_mg_source_sha256`, `_dlt_load_id` as today | the same, with the slot and publication |

A delete event carries the key and the change columns; its other columns may be empty (PostgreSQL's default replica identity sends only the key). Silver keeps the last known attributes on a deleted row.

### As-of rules (the founder's question of 2026-12-14)

- Past states are read from the versions tables, never from the `is_deleted` flag. The flag describes only the current state.
- A version is valid on the half-open window `[valid_from, valid_to)`; the last version of a live entity has no end. Versions of one key are in one sequence whatever the capture mode, as Databricks AUTO CDC's `SEQUENCE BY` with a struct for ties: the source time, then `_mg_seq`, then arrival; two changes in the same second are ordered by `_mg_seq`. A change that arrives late is inserted into the history at its place in the sequence and changes the current state only if it is the latest (SCD Type 1 for the current state, Type 2 for the versions). A version superseded within the same instant has an empty window: it stays in the versions table and no as-of query returns it. (Amended 2026-12-20 by the agent under the founder's instruction to align with vendor practice first; it was "ordered by `_mg_seq`, never by time alone". For the generator's change logs both give the same order, because `change_seq` follows source time; a database change log must give its commit time as the source time.)
- **At an instant T** (UTC): the version with `valid_from <= T` and (`valid_to` is empty or `T < valid_to`). At the delete time the entity is already deleted; during the deletion there is no version; at the re-insert time the new version is valid.
- **At the end of a period** (a day or an hour, in an explicitly named time zone): convert the period to its exclusive end instant E, then take the version with `valid_from < E` and (`valid_to` is empty or `valid_to >= E`). A change exactly at E belongs to the next period.
- **At a sequence number S**: the last version of the key with `_mg_seq <= S`, unless it is a tombstone.
- **As known at record time R**: apply the same rules to the versions with a record time `<= R`.
- Restoring a backup or rolling back a table is for recovery only. Afterwards Silver and Gold are recomputed from Bronze. A deleted entity is never "undeleted" by flipping the flag: a re-insert at the source is a new event and opens a new version.

## Upstream verification

| Item | Value | Evidence (command, URL, date) |
|---|---|---|
| Version | dlt 1.33.0, PyIceberg 0.12.0 (pinned today; stage 1 adds no dependency) | `demo/ingestion/requirements.txt`; the dlt wheel downloaded with `pip download --no-deps dlt==1.33.0` and its SHA-256 compared with the lock file, 2026-12-15 |
| Iceberg merge in dlt | `upsert` and `insert-only` only, batches of 1,000 rows, no deletes; `cdc` removed for Iceberg | `dlt/common/libs/pyiceberg.py` (`merge_iceberg_table`), `dlt/destinations/impl/filesystem/factory.py` in that wheel, 2026-12-15 |
| Load ID | Unix time at load-package creation | `dlt/common/storages/load_package.py` (`create_load_id`) in that wheel, 2026-12-15 |
| License (SPDX) | Stage 1: no new component. Stage 2: dlt verified sources, to verify in the spike | — |
| Telemetry / phone-home defaults | Stage 1: unchanged (dlt telemetry stays off, `demo/ingestion`). Stage 2: to verify | — |
| Default credentials / bindings | Stage 2's PostgreSQL follows the Compose rules: loopback, generated credentials from files, `${VAR:?}`; a replication role limited to the published tables | to verify in the spike |
| Security notices | none known for the pinned versions; stage 2 checks again | — |

## Consequences

Positive:

- Deletes, re-inserts and same-second changes have a defined result, and every past state can be reproduced from Bronze.
- Bronze stays append-only, so the backup and restore of ADR-0010 and the run provenance of ADR-0015 keep working unchanged.
- Soft deletes keep Gold's foreign keys valid: order lines of a deleted product or customer still join their dimension.
- The same event shape serves the generator now and PostgreSQL later; stage 2 changes the reader, not Silver or Gold.

Negative and harder:

- **Breaking change of keys and columns (approved by the founder on 2026-12-15 in the agent session).** The version key of `customer_versions` and `dim_customer_scd2` changes from `customer_id || '@' || updated_at` to one built from `_mg_seq`, because two changes in the same second would collide. Silver's `customers` and `products` gain `is_deleted` and `deleted_at`; `dim_product` gains them too. No public release uses these tables yet.
- Silver grows: the versions tables keep every version and tombstone. The demo's volume is small (28 days, a few changes a day).
- The generator's golden checksums are recorded again. The revenue goldens (#44) and the existing rows must not change; if a placement of deletes would change them, the implementation stops and reports instead.
- Record time depends on ADR-0015 decision 1 being implemented ("basic execution lineage/provenance", next in W7); stage 1 follows it.
- Stage 2 is not part of v0.1.0. Public text describes database CDC as planned until it is verified.

Known limitations: deletes only for customers and products in the demo; no erasure of personal data; Gold's SCD2 has one time axis (the source time); the record-time view is in Silver only.

## Validation plan

Stage 1 (M2, before M3), each in its own draft PR:

1. **Generator** (#65): change columns on customers and products (`change_op` and `change_seq` at the source; item 2 maps them to `_mg_op` and `_mg_seq`), delete events from their own random stream, placed after the entity's last activity so that existing rows do not change. Fixtures: a delete then a re-insert; two changes in the same second; a delete that arrives in a later batch than its source time; a product delete. The events are behind an optional `[cdc]` table of the generator's configuration, off in `generator.toml` until item 5, so that `main` stays green while Bronze, Silver and Gold do not read them yet (on since item 5's second part, 2026-12-20, with the values the generator's tests had used for the demo's configuration; the shipped `bronze.toml` declares customers and products `change_log` with it). Acceptance: generator tests pass; the output without `[cdc]` is unchanged and the `[cdc]` output has its own golden checksums; every table other than customers and products is byte-identical; `demo/dbt/golden` (revenue) is unchanged. (The optional table and the product delete fixture were proposed by the agent in #65 on 2026-12-16. The optional table was confirmed by the founder on 2026-12-20 with decision 8. The product delete fixture is still for the founder to confirm: products sell almost every day in the demo, so random product deletes hardly ever fall inside the period.)
2. **Bronze:** the change columns pass `ingest.py`'s checks; the batch's manifest names the change-log tables, so `bronze.toml` and its schema need no new key (first part, #66, 2026-12-16). Record time joins from the ADR-0015 record. Acceptance: ingestion tests and the crash/idempotency fixtures (#38) pass.
   - **Where Silver reads the record time: decided on 2026-12-16, option A (decision 7).** The question was raised by the agent on 2026-12-16: the exact commit time of each load was in its run report (`load.json` on the `mg-dlt-runs` volume, #63), not in the catalog. Not proposed then: dlt's load ID, which is the time the load started, not the commit time that ADR-0015 records.
   - **Second part, the commit records (implementation proposed by the agent on 2026-12-16; its one rule for every record, with no copy from the run report, confirmed by the founder in the agent session on 2026-12-20).** The Bronze table `mg_load_commits` holds one record per load and table. Each record is read from the table's own metadata: the snapshot that added the data files holding the load's rows (rule `iceberg-added-files/v1`), with that snapshot's commit time. `ingest.py` writes the records right after each load, and at the start of each `load` and `sync` it fills the records of any load that has none (a crash between the data commit and the record). A record is written only when exactly one append snapshot holds the load's rows; otherwise the command stops and says why. Because every record comes from the catalog, the run report is not needed to fill one, also not for a load that a crash stopped before its report. Acceptance: the end-to-end test's crashes leave loads without a record, the next `sync` fills them, and in the end every load of every Bronze table has exactly one record that agrees with the table's history and with the run reports.
3. **Silver:** current state with `is_deleted` and `deleted_at`; `<entity>_versions` with tombstones, source time, record time and `_mg_seq` ordering; both input shapes (decision 8). Acceptance: `check_silver.py` and the dbt data tests pass, including a re-run that changes nothing, with `small.toml` and with `small-cdc.toml`. Implementation (proposed by the agent on 2026-12-20): `demo/dbt/README.md`, "Change events". The record time is `_mg_committed_at`; a row whose load has no commit record is left out and a data test fails, nothing is guessed. The current state is recomputed from the whole Bronze history of each key with a new change. The version key is the entity key and `_mg_seq` joined by `#`. The order of a key's changes is the one sequence of "As-of rules"; the earlier proposal of capture segments (the newer mode always wins after a switch) was withdrawn on 2026-12-20 for it.
4. **Gold:** `dim_customer_scd2` closes at deletes and reopens at re-inserts; `dim_product` carries the soft delete. Implementation (PR #68, 2026-12-20): the rules of Databricks AUTO CDC, SCD Type 2 — a change opens a version when it is the key's first, follows a delete or changes a tracked column; a version ends at the next one or at a delete; a late change is inserted into the history; `dim_product` gets `is_deleted` and `deleted_at` (Fivetran's soft delete). The earlier proposal (a version learned later corrects the history from its source time on) was withdrawn for it. Acceptance: the SCD2 data tests (one current version, contiguous windows except across a deletion) pass; the metric golden query (#44) still reconciles.
5. **As-of tests,** with `[cdc]` turned on in `generator.toml` (the demo's data then has deletes): for the delete-then-re-insert fixture, the state 1 second before the delete, at the delete time, during the deletion and at the re-insert time; the same-second fixture; end-of-day states in two time zones whose day boundaries differ; the late delete seen before and after its record time.
6. **A full load at a mode switch** (added 2026-12-20, vendor practice): a table that changes its capture mode starts the new mode with a full load, as Airbyte's refresh, Debezium's initial snapshot and dlt's `pg_replication` initial load do; keys absent from a full load are deleted at the load's time, as Databricks AUTO CDC FROM SNAPSHOT and Fivetran's re-sync do. Acceptance: the ingestion refuses a switch without a full load; the capture scenario's switch with a full load gives the expected Silver and Gold. Implementation (PR #68, 2026-12-20, decided by the agent under the founder's instruction to follow vendor practice first): the manifest's `full_load` (`tables`, `as_of`) marks a full load, accepted under either declared mode; its rows are whole rows with `updated_at` no later than `as_of`, recorded in Bronze as `_mg_capture` `full_load` with `_mg_full_load_at`. A file whose table's latest Bronze load is in another mode is refused unless it is a full load. Silver adds a delete at `as_of` for a key that has a change before it, is live by its latest such change and is missing from the full load (the first such full load only), and orders it in the key's one sequence. An empty full load is refused (it would delete every key). The term "full load" (AWS DMS, Airbyte's full refresh) avoids "snapshot", which in this project names Iceberg snapshots (ADR-0015).

Stage 2 (v0.2.x), a spike before adoption: pinned version and license of `pg_replication`; how deletes arrive with `hard_delete=False`; whether the commit timestamp and LSN reach each row; the replication role's least privileges; slot cleanup on reset; the Compose profile off by default.

## Replacement path

The event shape is the contract, not the reader. If dlt gains atomic merges with deletes on Iceberg, Silver could read a merged table, but the append-only Bronze log stays as the source of replay. If `pg_replication` fails its spike, another reader (Debezium Server, or a small reader on PostgreSQL's logical replication protocol) can emit the same columns; Silver and Gold do not change.
