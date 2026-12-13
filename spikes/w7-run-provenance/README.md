# Spike: run provenance, job runs and Iceberg table versions (W7)

Roadmap W7 deliverable "basic execution lineage/provenance". The dbt and dlt extractors ([ADR-0014](../../docs/adr/0014-dbt-and-dlt-metadata-extractors.md), Proposed) say which model or pipeline a run executed and which table it materializes. This spike asks the next question: **which table versions (Iceberg snapshots, ADR-0007's `table-version`) did a run write and read**, and what in the demo as it is today can tie them together. The proposal that follows from it is [ADR-0015](../../docs/adr/0015-run-provenance.md).

This is a throwaway experiment. It reads data files only to check its own answers (the `_dlt_load_id` column of Bronze); the product must not (ADR-0015).

Results are from 2026-12-13: Docker Engine 29.9.3, Compose v5.7.1, linux/amd64, as root, synthetic data. 18 checks, all passed. [`results.json`](results.json) holds the analysis of that run.

```sh
spikes/w7-run-provenance/run.sh
```

Needs docker with compose and python3 3.11 or later on the host. `MG_DAGSTER_SITE`, `MG_DBT_RUNTIME` and `MG_INGEST_SITE` reuse installed package directories; otherwise the script installs them from their recorded hashes. `MG_SPIKE_OUT=DIR` puts `results.json` elsewhere; `MG_SPIKE_RAW=DIR` keeps the analysis inputs (no secret in them), so `python3 -I analyze.py --work DIR --out FILE` can analyze them again without a new run.

## What it does

1. **Starts a throwaway Playground with Dagster** (project `mg-prov-<pid>`, its own ports) and generates days 1 to 5 of the small synthetic configuration (`demo/generator/tests/small.toml`).
2. **Phase 1:** `ingest.sh sync` loads them into Bronze with dlt; then one Dagster run of every asset (`dbt build` of all Silver and Gold models). The script notes when the sync started and ended (host clock) and the Dagster run's ID, start and end.
3. **Snapshots after phase 1** (`snapshots.py`, run in the ingestion's container with its configuration and secret files, through the Polaris REST catalog; reads only): for every Bronze, Silver and Gold table its `table-uuid`, properties, metadata log length and every snapshot (ID, parent, commit time, operation, summary). For Bronze also the dlt load IDs each snapshot added: the `_dlt_load_id` values of the table as of the snapshot minus those as of its parent.
4. **Phase 2:** the remaining days, a second sync and a second Dagster run; the snapshots again.
5. **dbt's artifacts** of both runs (`run_results.json` and `manifest.json` from each dagster-dbt run directory in the code location).
6. **`analyze.py`** (standard library only) checks the properties below and records what it measured. Then the project and its volumes are removed.

## Results

| # | Check | Result |
|---|---|---|
| 1–8 | Stack up; two syncs and two Dagster runs succeed; snapshots read after each run; both runs' dbt artifacts copied | ok |
| 9 | Bronze: each snapshot added the rows of exactly one dlt load | ok, 43 of 43 |
| 10 | Bronze: every load ID found in a snapshot is one that `ingest.py sync` reported | ok |
| 11 | Bronze: every load ID that sync reported for a table is in exactly one snapshot of that table | ok |
| 12 | Bronze: every snapshot was committed while a sync ran | ok |
| 13 | One dbt run directory per Dagster run, named after its run ID (`mg_retail-<run id[:7]>-<random>`) | ok, 2 |
| 14 | Every model result has an `execute` timing and a manifest node | ok, 28 model executions |
| 15 | Silver and Gold: every snapshot falls inside the `execute` window of a model of its table | ok, 27 of 27 |
| 16 | Silver and Gold: no snapshot falls inside two model executions | ok |
| 17 | Silver and Gold: every snapshot was committed during a Dagster run | ok |
| 18 | dbt: no input table got a new snapshot while a model that reads it executed | ok, 44 (execution, input) pairs |

Measured (both phases; 21 tables and 70 snapshots at the end):

- **Summaries and properties.** Every snapshot summary holds only counts (`added-*`, `deleted-*`, `removed-*`, `total-*`). Table properties are `created-at`, `write.parquet.compression-codec` and, for the tables dbt writes, `write.parquet.shred-variants`. None of the 13 run identifiers (9 dlt load IDs, 2 Dagster run IDs, 2 dbt invocation IDs) appears in any summary or property.
- **Operations.** Bronze: `append` only (43). Silver and Gold: all 14 models are incremental (`merge`); a model's first run commits `append`, later runs `overwrite`.
- **Snapshots per model execution:** one in 27 executions, none in one: `silver.returns` in phase 1, when its Bronze input did not exist yet (no returns before day 6). dbt created the table without a snapshot.
- **Timing.** Each Silver or Gold snapshot was committed between 29 and 62 ms before its model's `execute` window closed, and at least 269 ms after it opened. dbt's timings and the snapshot's commit time come from the same process (dbt with DuckDB in the code location).
- **Reads.** Of the 44 (model execution, input table) pairs, 42 had an input snapshot committed before the window opened; the other 2 had none yet (`bronze.raw_returns` and `silver.returns` in phase 1).
- **Table identity.** All 20 tables that existed after phase 1 kept their `table-uuid` and every earlier snapshot after phase 2. Incremental models do not re-create their tables.
- **Run identifiers.** Dagster run IDs are UUIDs (version 4), dbt `invocation_id`s are UUIDv7, dlt load IDs are `<unix time>.<fraction>` (for example `1797196533.6570187`), not UUIDs. Each batch of a sync had exactly one load ID.
- **dbt's `rows_affected`** is 0 for every model, also for those that wrote rows (as ADR-0014 found).

## Upstream verification

| Item | Value | Evidence |
|---|---|---|
| PyIceberg 0.12.0 | `Table.append(df, snapshot_properties=...)` can add writer properties to a snapshot summary; `Summary` keeps them in `additional_properties` | Installed package: `pyiceberg/table/__init__.py` (`append`), `pyiceberg/table/snapshots.py` (`Summary`) |
| dlt 1.33.0 | Appends each table of a load with `table.append(...)` and no `snapshot_properties`; the word does not occur in the package | Installed package: `dlt/common/libs/pyiceberg.py` line 112; `grep -r snapshot_properties dlt/` finds nothing |
| dbt-oss 2.0.15 with DuckDB 2.0.1 and its `iceberg` extension (ADR-0013) | Snapshot summaries hold counts only; nothing names the dbt run | This spike |
| dagster-dbt 0.29.33 | The run directory name starts with the Dagster run ID's first 7 characters | This spike; ADR-0014 |
| Dagster 1.13.33 | The demo instance runs one run at a time (`max_concurrent_runs: 1`, `demo/dagster/instance/dagster.yaml`) | Repository |

## Findings

1. **No writer in the demo identifies itself in Iceberg metadata.** A link from a run to a snapshot has to come from outside the snapshot: from the writer's own records, or from timing.
2. **Bronze: one snapshot per dlt load and table, exactly.** The `_dlt_load_id` column proves it here, but reading it means reading data files. `ingest.py` knows the load and can read the table's new current snapshot right after the load, without touching data.
3. **Silver and Gold: dbt's `execute` windows attribute every snapshot to one model execution.** The rule holds because each table has one writer (one model, one Dagster run at a time) and the windows and commit times share a clock. It would break for a table that another writer changes during a window; then two snapshots can fall into one window, which a linker can detect.
4. **Reads can be inferred the same way**, as the input's newest snapshot before the window opened. Here no input changed during an execution. The ingestion and Dagster are not serialized, so a sync running during a Dagster run could make a read ambiguous.
5. **The history is there.** After two runs every earlier snapshot was still in each table's history, and no table was re-created. Nothing in the demo expires snapshots yet.

## Not covered by this spike

- Failed and retried runs (#51's fault injection): a model that fails before committing writes no snapshot; one that fails after is not tested.
- Concurrent writers: a sync during a Dagster run, or a manual write to a Silver table.
- Snapshot expiry and compaction (no maintenance job yet).
- Other engines writing the same tables.
- The OpenLineage export (ADR-0015 point 7): checked against the specification's text only, not against its JSON schema.

## Files

- `run.sh`: the steps above, TAP-style output.
- `snapshots.py`: the snapshot dump (runs in the ingestion's container).
- `analyze.py`: the checks and measurements.
- `results.json`: the analysis of the run on 2026-12-13.
