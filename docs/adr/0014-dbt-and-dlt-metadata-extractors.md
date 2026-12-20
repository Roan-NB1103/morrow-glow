# ADR-0014: dbt and dlt metadata extractors

- Status: Proposed; direction approved. The founder approved both decisions as proposed on 2026-12-13 (comment on #52, then #52 merged). The record becomes Accepted when its validation plan passes. On 2026-12-13, in the agent session, the founder also approved the first third-party Rust crates for the extractors: `serde` and `serde_json`, with a `cargo-deny` gate. On 2026-12-15, in the agent session, the founder accepted the two implementation notes added by #58 (below).
- Date: 2026-12-13
- Deciders: founder
- Related: roadmap W7 "dbt/dlt metadata extractors" and the next item "basic execution lineage/provenance"; exit criterion of W7 ("Asset graph reflects actual runs, not hand-authored mock edges"); ADR-0001 (adapters in `connectors/*`, an ADR with upstream verification before each adapter); ADR-0007 (canonical keys; the `dbt-model`, `dlt-pipeline` and `job-run` formats are left to the first connector that records them); ADR-0008 (Polaris collector, Proposed: trait style, JSON output before the registry exists); ADR-0012 (pipeline definitions as files; Dagster through components, no custom Python); ADR-0013 (dbt-oss 2.0.15); `GRAND_DESIGN.md` §2 (components table: dbt artifacts, dlt "metadata, load result and lineage emitted via adapter"; OpenLineage optional)

## Context

The control plane needs to know, from what actually ran: which dbt models and dlt pipelines exist, what they read and write, and each run's outcome. `GRAND_DESIGN.md` keeps these apart from the ontology and from the physical catalog (Polaris, ADR-0008), and it names dbt's `manifest.json` and `run_results.json` as the dbt inputs.

In the demo, dbt runs inside Dagster's code location (#48) and dlt runs from `demo/ingestion/ingest.py` (Dagster does not run it yet). The facts below come from one run of the demo on 2026-12-13 (synthetic data) and from the pinned packages; details under "Upstream verification".

## Decision (proposed)

1. **Two read-only extractors that read files, not services.** `connectors/dbt` and `connectors/dlt`, in Rust, behind a small trait in `crates/connector-sdk` (`ArtifactSource`: read one artifact set, return resources and relations). No upstream SDK, no network, no credentials: they read files that the pipelines already write.
2. **Public artifacts only.**
   - dbt: `manifest.json` (schema v12) and `run_results.json` (schema v6). An artifact with another schema version is refused with a structured error, so an upgrade shows up as a failing contract test.
   - dbt-oss's `private/index/*.parquet` is not read: it is undocumented, and its column lineage table is empty with dbt-oss. Column lineage comes from the W7 spike's own analyzer (#47).
   - dlt: the load report that `ingest.py` writes and dlt's exported schema (`export_schema_path`, turned on in `ingest.py`). dlt's pickled run trace (`trace.pickle`) is never read: unpickling runs code.
   - Inputs are bounded: at most 64 MiB per file, strict JSON, UTF-8.
3. **Keys** (ADR-0007 form, names encoded as ADR-0007 prescribes):
   - `dbt-model:v1:<environment>/<dbt project name>/<unique_id>`, for example `dbt-model:v1:playground/mg_retail/model%2Emg_retail%2Eorders`. Sources (`source.…`) use the same form: they are nodes of the dbt graph.
   - `dlt-pipeline:v1:<environment>/<pipeline name>`.
   - `job-run:v1:<environment>/<system>/<run id>`, with `<system>` one of `dagster` (run UUID), `dbt` (the invocation's `invocation_id`) and `dlt` (`<pipeline name>/<load id>`, because a dlt load ID is unique only within its pipeline).
4. **Relations, with provenance on each:** model `depends_on` model or source; model `materializes` its table; dlt pipeline `writes` each Bronze table; a dbt source `refers_to` the Bronze table it names; a job run `runs` a model or pipeline, with status, start, end and, for dbt, the test results. Each record carries the artifact's file name, SHA-256, schema version, the tool's version and the time it was read.
5. **Tables by locator until the collector resolves them.** A model's table is recorded as catalog, namespace and name. dbt names the catalog by DuckDB's attach name (`lake`), so the extractor maps it to the Polaris catalog (`playground`) through the dbt project's `catalogs.yml`. The link to the `physical-table` key (by Iceberg `table-uuid`) is made when ADR-0008's collector runs; until then the relation is marked `unresolved`, never guessed.
6. **Where dbt's run artifacts go.** dagster-dbt writes each invocation to its own directory under `DBT_TARGET_PATH`. The code location sets `DBT_TARGET_PATH` to a dedicated volume (`dbt-runs`) instead of its `/tmp`, which today fills after about 90 runs (#51, "Known limitations" of `demo/dagster/README.md`). The extractor mounts it read-only. Retention: the newest 50 run directories are kept; a step in `scripts/dagster.sh` (later a Dagster schedule) removes older ones after they are extracted.
7. **Output, not storage, for W7** (as ADR-0008): one JSON record per resource and per relation, sorted, so the same artifacts give the same bytes. Persisting them in the registry comes with the control plane.
8. **OpenLineage later, from these records.** The internal format is the records above. The next deliverable ("basic execution lineage/provenance") can emit OpenLineage run events from them. `dbt-ol` is not adopted now: it would wrap the dbt executable that dagster-dbt calls (untested), add packages to the code location, and nothing would cover dlt (no OpenLineage code in dlt 1.33.0) or Dagster (none in 1.13.33; the third-party `dagster-openlineage` 0.2.1 was not examined).

Decisions for the founder:

- Decision 1 (technical): accept points 1–8, in particular own extractors on the public artifacts instead of OpenLineage integrations.
- Decision 2 (storage): keep dbt's run artifacts on a volume, the newest 50 runs (about 275 MB at 5.5 MB a run), instead of discarding them.

## Upstream verification

| Item | Value | Evidence (command, URL, date) |
|---|---|---|
| dbt-oss | 2.0.15 (ADR-0013), Apache-2.0 | `manifest.json` `metadata.dbt_version`; ADR-0013 |
| `manifest.json` schema | v12 (`https://schemas.getdbt.com/dbt/manifest/v12.json`); dbt-oss adds `depends_on.nodes_with_ref_location` | Read from the demo's run, 2026-12-13 |
| Demo graph | 14 models, 7 sources, 116 tests; model fields `unique_id`, `database` (`lake`), `schema`, `alias`, `relation_name`, `checksum` (sha256), `fqn`, `original_file_path`, `depends_on` | Same |
| `run_results.json` schema | v6; 133 results (14 models `success`, 116 tests `pass`, 3 unit tests `pass`); `invocation_id` a UUIDv7; per result `status`, `timing` (UTC), `execution_time`, `relation_name`, `failures` | Same |
| `rows_affected` | 0 for incremental models that wrote rows: not used | Same |
| dbt-oss private index | `target/<run>/private/index/*.parquet` (35 files, undocumented); `dbt.column_lineage.parquet` has 0 rows | Same |
| Telemetry in artifacts | `metadata.env` empty; `send_anonymous_usage_stats` and `user_id` null | Same |
| dagster-dbt 0.29.33 | One target directory per invocation, `<DBT_TARGET_PATH>/<op>-<run id prefix>-<random>`; `DBT_TARGET_PATH` defaults to `target`; 5.5 MB per run in the demo; nothing removes them | `dagster_dbt/core/resource.py` `_get_unique_target_path`, `core/dbt_cli_invocation.py` `_get_dbt_target_path`; measured in the code location |
| dlt | 1.33.0, Apache-2.0 (PyPI `license_expression`; pinned in the inventory); no OpenLineage code in the package; schema export with `export_schema_path`; the run trace is saved with `pickle` as `trace.pickle` | Installed package (`dlt/pipeline/trace.py`, `TRACE_FILE_NAME`); dlt docs (Context7, "Exporting schema") |
| OpenLineage dbt | `openlineage-dbt` 1.56.0, Apache-2.0, released 2026-12-10; supports dbt Core v2 through dbt's OpenTelemetry output and a `dbt parse` before the run; `duckdb` adapter supported | PyPI JSON API; README and `LICENSE` at tag `1.56.0` (raw.githubusercontent.com), 2026-12-13 |
| OpenLineage Dagster | No OpenLineage code in Dagster 1.13.33 or dagster-dbt 0.29.33; `openlineage-dagster` 1.38.0 requires `dagster<=1.6.9`; `dagster-openlineage` 0.2.1 (2026-05-22) requires `dagster>=1.11.6`, maintainers not checked | Installed packages; PyPI JSON API |
| Security notices | None for dlt 1.33.0 and openlineage-dbt 1.56.0 in the PyPI JSON API's `vulnerabilities` field; dbt-oss is not on PyPI (ADR-0013) | PyPI JSON API, 2026-12-13; to be repeated in the implementation PR |

## Consequences

- The first `connector-sdk` trait may land here or with ADR-0008's collector, whichever is implemented first; the other follows it.
- The extractors depend on two dbt artifact schemas. A dbt upgrade that changes them fails the contract tests and needs a parser update.
- Relations to physical tables stay `unresolved` until the collector (ADR-0008) runs; the W7 exit criterion is met on the dbt and Dagster side first.
- One more volume in the Dagster stack; its size is bounded by the retention.
- `ingest.py` writes one more file per run (dlt's schema).

## Validation plan

The acceptance test for the implementation PR:

1. From the artifacts of a real run of the demo (recorded as fixtures, synthetic data), the dbt extractor emits exactly the 14 models and 7 sources of the manifest, and every `depends_on` edge; the edges equal the ones the Dagster webserver serves for the same project (an independent check, as in #48's test).
2. One `job-run` per dbt invocation, with the 14 model results and 116 test results and their statuses; a failed run (the fault that #51's test injects) gives `error` for the Gold models and `skipped` for their tests.
3. The dlt extractor emits the pipeline, its seven Bronze tables and one `job-run` per load ID of a real load.
4. Model tables resolve from `lake` to the Polaris catalog through `catalogs.yml`; without a collector run they are `unresolved`.
5. Refusals: another schema version, a file over the limit, invalid JSON, a symbolic link out of the artifacts directory. Each gives a structured error and a non-zero exit, with nothing printed as if extracted.
6. No network (run with `--network none`), no credentials mounted, the same output bytes on a second run.
7. With `DBT_TARGET_PATH` on the volume, the code location's `/tmp` no longer grows per run, and retention keeps the newest 50 directories.

## Replacement path

The extractors read documented artifact files only. If dbt's artifact schemas change, only `connectors/dbt` changes. If the project adopts OpenLineage as its interchange format, the records map to OpenLineage jobs, runs and datasets, and `dbt-ol` can replace the dbt extractor's run part. The keys do not depend on dbt or dlt internals beyond `unique_id`, the pipeline name and the run IDs (ADR-0007).

## Implementation notes

Details that differ from the text above, found while implementing the dlt extractor (2026-12-13, `docs/progress/2026-12-13-dlt-extractor.md`). They change no decision. The founder accepted both on 2026-12-15 in the agent session (#58 had been merged on 2026-12-14).

- **dlt's schema as JSON, written by `ingest.py`.** Decision 2 names dlt's schema export (`export_schema_path`). In dlt 1.33.0 that export writes YAML only: `Pipeline._configure` builds its `SchemaStorageConfiguration` without the format setting, so the format cannot be set through dlt's configuration. `ingest.py` instead writes `Schema.to_pretty_json()` (the stored schema without defaults, the content the export writes as YAML) beside its run report, so the extractor reads JSON only and needs no YAML parser for dlt's schema.
- **`writes` from the schema, rows from the run.** A dlt pipeline `writes` each data table of its schema after the load (as a dbt model `materializes` its table, from the manifest rather than from what ran). What one load wrote, with rows per table, is on that load's `runs` relation. So one real load gives the pipeline's seven Bronze tables (validation item 3) once all seven have received data.

Found while putting dbt's run directories on a volume (#59, `docs/progress/2026-12-13-dbt-runs-volume.md`); both differ from decision 6. The founder accepted both on 2026-12-15 in the agent session.

- **Run files exported to the host, not mounted.** The extractor (`morrow-glow extract dbt`) is a command-line program on the host, and a named Docker volume cannot be read from the host without a container. `scripts/dagster.sh export-runs DIR` copies the two files the extractor reads (`manifest.json` and `run_results.json`) of each run into a host directory, and `extract dbt` reads that directory. Mounting the volume read-only, as decision 6 says, would need the extractor to run in a container of its own.
- **Retention by count only.** The newest 50 run directories are kept and older ones are removed, whether or not they were exported; no record of exported runs is kept. Exporting at least once every 50 runs loses nothing. A record of extracted runs belongs with the lineage store (the W7 item "basic execution lineage/provenance", ADR-0015).
