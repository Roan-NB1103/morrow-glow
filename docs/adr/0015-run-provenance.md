# ADR-0015: Run provenance: job runs and Iceberg table versions

- Status: Proposed (2026-12-13); decisions taken. Decision 1 approved by the founder on 2026-12-14 in the agent session, as proposed; decision 2 on 2026-12-15, as recommended (the OpenLineage export later). The record becomes Accepted when its validation plan passes
- Date: 2026-12-13
- Deciders: founder
- Related:
  - roadmap W7 "basic execution lineage/provenance" and its exit criterion ("Asset graph reflects actual runs, not hand-authored mock edges");
  - ADR-0007 (accepted: the `table-version` key, versions and runs as resources of their own, `has_version`);
  - ADR-0008 (Polaris collector, Proposed: records the current snapshot as a table version);
  - ADR-0014 (Proposed: dbt and dlt extractors, `job-run` keys, OpenLineage later);
  - ADR-0012 (Dagster through components, no custom Python); ADR-0013 (dbt-oss with DuckDB);
  - `GRAND_DESIGN.md`, "Canonical resource graph" (provenance, confidence and mapping rule on every derived relation; `reads`, `writes`, `has_version`, `derived_from`) and the components table (execution lineage: OpenLineage events, optional Marquez);
  - spike [`spikes/w7-run-provenance/`](../../spikes/w7-run-provenance/README.md).

## Context

ADR-0014's extractors record which model or pipeline a run executed and which table it materializes, by name. They do not record which version of a table a run wrote, or which versions it read. Provenance questions need that: "which run produced the version of this Gold table I am looking at, and from which Bronze loads?" In Iceberg a version is a snapshot: an ID, its parent, a commit time, an operation and a summary of string properties. ADR-0007 already keys it (`table-version`: table path plus snapshot ID).

The spike ran the demo twice on 2026-12-13 (synthetic data; days 1–5, then the rest, each followed by one Dagster run of every asset) and read every snapshot through the catalog. 18 checks, all passed. What it found:

1. **No writer identifies itself.** Snapshot summaries hold only counts; table properties are `created-at` and Parquet settings. None of the 13 run identifiers of the test (dlt load IDs, Dagster run IDs, dbt invocation IDs) appears. PyIceberg could add writer properties (`append(..., snapshot_properties=...)`), but dlt 1.33.0 does not pass any; dbt-oss with DuckDB's `iceberg` extension wrote none.
2. **Bronze: one snapshot per dlt load and table.** Each of the 43 Bronze snapshots added the rows of exactly one load (checked through the `_dlt_load_id` column), and each load ID that `ingest.py sync` reported is in exactly one snapshot of each table it loaded.
3. **Silver and Gold: at most one snapshot per model execution.** All 14 models are incremental. Each of the 27 snapshots was committed inside the `execute` timing of exactly one model execution in dbt's `run_results.json`, 29 to 62 ms before that window closed. A model with an empty result committed none. dbt's timings and the commit times come from the same process.
4. **Reads.** No input table of a model got a new snapshot while the model executed (44 pairs). The ingestion and Dagster are not serialized, so in other use this can happen.
5. **History is kept.** No table was re-created between the runs, and every earlier snapshot was still in its history. Nothing in the demo expires snapshots yet.
6. **Run IDs.** Dagster run IDs and dbt invocation IDs are UUIDs; dlt load IDs are not (`<unix time>.<fraction>`). dagster-dbt names each dbt run directory after the Dagster run ID's first 7 characters.

## Decision (proposed)

1. **Three relations between runs and versions, on ADR-0007's keys.**
   - A `job-run` (ADR-0014) `writes` each `table-version` it committed.
   - A `job-run` `reads` each `table-version` it read.
   - A written `table-version` is `derived_from` each version that the same model execution read.

   For dbt, the run is the dbt invocation; each relation names the model (`dbt-model` key) it went through. The `table-version` `has_version` link to its physical table stays as ADR-0007 defines it. A dbt invocation is `contains`-linked to the Dagster run whose ID starts with its run directory's 7-character prefix and whose time span contains it.

2. **Every relation carries its provenance.** As `GRAND_DESIGN.md` requires:
   - the records it came from (artifact file name and SHA-256, the collector's observation time);
   - the tool versions;
   - a versioned `mapping_rule`;
   - a `confidence`:
     - `exact`: recorded by the writer, or matched by identifier with one candidate;
     - `inferred`: from timing, under the assumption stated with the rule;
     - `ambiguous`: more than one candidate; every candidate is recorded, none is chosen.

   A version that no rule attributes is listed as `unattributed`. A run whose recorded version is no longer in the table's history is `missing`. Neither is guessed.

3. **Bronze: exact, recorded by the writer** (`dlt-load-report/v1`). Around each dlt load, `ingest.py` reads each target table's current snapshot ID through the catalog, before and after the load. The new snapshots between them, found by following parent links, go into the load report next to the load ID. One snapshot is `exact`; more than one (another writer, or a dlt change) is `ambiguous`.
   - No data files are read.
   - The spike's `_dlt_load_id` comparison stays a test-only cross-check.
   - Time windows are not used here: a sync runs several loads, and the writer knows the answer.

4. **Silver and Gold: inferred from dbt's timings** (`dbt-execute-window/v1`). A snapshot of a model's table belongs to the model execution whose `execute` window in `run_results.json` contains its commit time.
   - **Assumptions:**
     - each table has one writer: one model, and one Dagster run at a time (`max_concurrent_runs: 1`);
     - the window and the commit time come from the same process.
   - **Checked every time:**
     - exactly one window contains the snapshot;
     - at most one snapshot of the table falls inside that window. More than one (for example a manual write during the run) makes all of them `ambiguous`.
   - **Not chosen:** making the dbt side exact needs one of three changes:
     - a patched writer;
     - custom Python in Dagster, which ADR-0012 rules out;
     - a dbt hook that writes its own provenance table into the lake.

     None is proposed now (see "Replacement path").

5. **Reads: inferred** (`dbt-read-before-execute/v1`). For each input of a model execution (the manifest's `depends_on`), the version read is the input's newest snapshot committed before the window opened.
   - If the input got a snapshot inside the window, the read is `ambiguous`, with both candidates.
   - An input with no snapshot yet is recorded as read empty.
   - `derived_from` takes the lower confidence of the read and the write.
   - dlt's inputs are landing files, not table versions. They stay in the load report: file name and SHA-256, also kept in every Bronze row.

6. **The collector records the history, not only the current snapshot.** ADR-0008 point 1 records the current snapshot as a table version. Provenance needs every snapshot still in a table's metadata: ID, parent, commit time, operation and the summary's counts. The table's own snapshot expiry bounds them. This changes ADR-0008 when it is implemented; ADR-0008 itself is not edited while it is under review.

7. **One pure linker, output before storage.** The rules above are one function in `crates/metadata-core` (module `provenance`), which `GRAND_DESIGN.md` assigns to IDs, schema and provenance.
   - **Input:** the extractors' records (ADR-0014, including the load report's snapshots) and the collector's records (ADR-0008).
   - **Output:** the relations, as sorted JSON lines; the same input gives the same bytes.
   - **No access:** no network, no credentials, no data files.
   - **Storage:** the records go into the registry when the control plane exists, as in ADR-0008 and ADR-0014. Its command follows the extractors' command.

8. **OpenLineage: the records keep what an export needs; the export comes later.** The mapping is fixed now so that nothing has to be re-collected:
   - dbt model execution, dlt load: OpenLineage job and run;
   - run IDs: the Dagster and dbt UUIDs; for a dlt load and for a model execution, a UUIDv5 derived from its key;
   - `parent` run facet: model execution → dbt invocation, with the Dagster run as `root`;
   - datasets: named as OpenLineage's Spark integration names Iceberg REST tables (ADR-0007, "Interchange names", amendment of 2026-12-20): the storage location as the dataset (namespace `s3://{bucket}`, name the table's path) and a `TABLE` symlink with the catalog URI as namespace and `{catalog}.{namespace}.{table}` as name. (The earlier wording, namespace the catalog URI and name `{warehouse}.{namespace}.{table}`, described only the symlink.)
   - the `version` dataset facet: the snapshot ID.

   The export, as files and without a transport or Marquez, waits for the roadmap's "OpenLineage depth" (v0.5.x) or for an OpenLineage consumer in scope. It needs a pinned spec version, a JSON-schema check in its tests (a new dependency) and a project-owned UUIDv5 namespace (a published identifier; see D001).

9. **Out of scope:**
   - column lineage (#47's spike);
   - per-row lineage (`GRAND_DESIGN.md`: avoid it);
   - lineage of landing files beyond the load report;
   - Dagster asset materialization events (ADR-0014 covers runs);
   - snapshot expiry and compaction runs: no maintenance job exists yet; when one does, it is a writer and needs a rule.

Decisions for the founder:

- **Decision 1 (technical), approved 2026-12-14 (agent session):** accept points 1–7. In particular:
  - exact Bronze links recorded by `ingest.py`;
  - inferred Silver and Gold links from dbt's timings, shown with their confidence, instead of changing the writers;
  - the change to ADR-0008 (point 6).
- **Decision 2 (scope), approved 2026-12-15 (agent session):** the OpenLineage export later, as point 8 proposes (recommended), not within W7. The mapping of point 8 is fixed now.

## Upstream verification

| Item | Value | Evidence (command, URL, date) |
|---|---|---|
| Iceberg snapshots in PyIceberg 0.12.0 (Apache-2.0, pinned in the inventory) | Snapshot: ID, parent ID, `timestamp-ms`, summary (operation plus string properties, `Summary.additional_properties`); `Table.append(df, snapshot_properties=...)` | Installed package: `pyiceberg/table/snapshots.py`, `pyiceberg/table/__init__.py`, 2026-12-13 |
| dlt 1.33.0 (Apache-2.0) | `table.append(...)` without snapshot properties, once per table per load; `snapshot_properties` occurs nowhere in the package | Installed package: `dlt/common/libs/pyiceberg.py` line 112; `grep -r`; `demo/ingestion/README.md` ("Interrupted loads"); spike check 9 |
| dbt-oss 2.0.15, DuckDB 2.0.1 `iceberg` extension (ADR-0013) | Summaries hold counts only; commit inside the model's `execute` window; `rows_affected` 0 | Spike checks 15–16, `results.json` |
| dagster-dbt 0.29.33 | Run directory `<op>-<run id[:7]>-<random>` | ADR-0014; spike check 13 |
| Dagster 1.13.33 | One run at a time in the demo (`max_concurrent_runs: 1`) | `demo/dagster/instance/dagster.yaml` |
| OpenLineage spec | `runId` is a UUID made by the client, UUIDv7 recommended; `parent` run facet with `job`, `run` and an optional `root`; `DatasetVersionDatasetFacet.datasetVersion` (a string); Iceberg REST datasets named by catalog `uri` and `{warehouse}.{schema}.{table}` | Context7 `/openlineage/openlineage`: `spec/object-model.md`, `spec/facets/run-facets/parent_run.md`, Python client docs, `integration/dbt/README.md`, 2026-12-13. License Apache-2.0 (checked for ADR-0014) |
| New third-party code | None. The linker needs only serde and serde_json, which the founder approved for the extractors (PR #57, not yet on `main`) | — |
| Telemetry, credentials, bindings | No new component, service or port. The linker reads records only; `ingest.py` uses the catalog access it already has | — |

## Consequences

- **Provenance at the version level.** A Gold version can be traced to the dbt invocation and Dagster run that wrote it. Through `derived_from` it leads to the Bronze versions, and those to the dlt loads and landing files.
- **dbt-side links are inferred.** Anything that shows them must show the confidence too. They become `ambiguous` rather than wrong when the single-writer assumption fails in a way the checks can see. A foreign write that lands in a window with no dbt commit cannot be told apart. The validation plan covers the visible cases.
- **`ingest.py` changes:** two catalog reads per target table per load, and one more field in its load report.
- **The collector stores more rows:** every snapshot in the history. The table's own expiry bounds them.
- **Order of operations:** snapshot expiry (when it exists) has to run after collection, or links become `missing`. The same holds for dbt's run directories: the retention in PR #59 must not remove a run before ADR-0014's extractor has read it.
- **Timing:** the window rule relies on the writer process stamping the commit time. If another engine writes these tables, or the catalog sets commit times, the rule has to be checked again.

## Validation plan

The acceptance test for the implementation PR:

1. **The spike's two-run scenario, as a fixture.**
   - Every Bronze version is linked `exact` to its load; in the test only, this is cross-checked with `_dlt_load_id`.
   - Every Silver and Gold version is linked `inferred` to one model execution and one dbt invocation, and that invocation to its Dagster run.
   - Reads and `derived_from` match the spike's analysis.
2. **Concurrency fixtures; each gives `ambiguous` with all candidates and no `exact` or `inferred` link:**
   - a sync that commits a Bronze snapshot while a model reading it executes;
   - a manual append to a Silver table during its model's window;
   - a second commit to a Bronze table between `ingest.py`'s two reads.
3. **A failed run (#51's fault).** Models that error write nothing. Earlier versions of the run keep their links. Skipped models get none.
4. **Lost history.** A run whose recorded snapshot is gone gives `missing`. A snapshot that no rule attributes is `unattributed`.
5. **Determinism and isolation.**
   - The same input gives the same bytes.
   - The linker runs with no network and no credentials.
   - It reads no data files: it is given only records.
6. **`ingest.py`'s records.** The load report's snapshots equal the catalog's history for every load of a two-phase sync.

## Replacement path

- **If a writer records its run ID:** dlt passes `snapshot_properties`, or DuckDB's `iceberg` extension or dbt adds commit properties. That writer's rule then becomes `exact` from the summary. The timing rule stays as a cross-check. This is what vendor engines do, and it is the target (alignment of 2026-12-20): Spark writes `spark.app.id` into every snapshot summary (Iceberg documentation, "Inspecting tables"), Trino `trino_query_id`, Flink `flink.job-id`. Not reachable with the pinned writers: dlt 1.33.0 sets Iceberg table properties only when a table is created (`iceberg_adapter`, `iceberg_table_properties`), and DuckDB 2.0.1's `iceberg` documentation offers no commit property. Asking upstream for it is public communication and waits for the founder.
- **If an exact dbt link is wanted before then:** a dbt `on-run-end` hook can record the current snapshot IDs of the models' tables into a provenance table. This costs one more table and one write per run. It needs its own test and a decision, because it writes to the lake.
- **If OpenLineage integrations fit the stack later:** for example `dbt-ol` under dagster-dbt, or an OpenLineage Dagster integration. Their events, with the `version` facet, can replace the linker's dbt part. The records' keys depend only on run IDs and Iceberg's snapshot model, so the registry keeps its history.
