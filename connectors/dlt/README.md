# dlt metadata extractor

Status: preview (ADR-0014, direction approved). Reads the run directory of one dlt load and returns records for the registry; nothing is written anywhere yet. Run it with the CLI: `morrow-glow extract dlt` (`apps/cli/README.md`).

## Where the run directory comes from

dlt keeps no run record that is both stable and safe to read: its run trace is a pickle in the working directory, and its `LoadInfo` can carry the destination's displayable credentials. So the demo's ingestion (`demo/ingestion/ingest.py`) writes its own report after each load that succeeded, into the `dlt-runs` volume: `<runs dir>/<pipeline>/<load id>/` with

- `load.json`, the run report (format `morrow-glow/dlt-load-report`, version 2 since ADR-0015; version 1 is still read; below);
- `<schema name>.schema.json`, dlt's schema after the load, as dlt's `Schema.to_pretty_json()` writes it (the content dlt's own schema export writes as YAML).

The directory is written whole or not at all (staged, then renamed) and never replaced. `demo/ingestion/scripts/export-runs.sh DIR` copies the volume's run directories to the host (`demo/ingestion/README.md`).

## What it reads

| File | Checked |
|---|---|
| `load.json` | `format` and `format_version`; no unknown or repeated field; `status` is `loaded`; pipeline and schema name `^[a-z][a-z0-9_]{0,62}$` (the rule `ingest.py` applies when it writes); load ID `<seconds>.<fraction>`; times `YYYY-MM-DDTHH:MM:SS.ffffffZ`, finished not before started; schema file `<schema name>.schema.json`; SHA-256 values lower-case hex; at least one table, none twice; version 1 without and version 2 with each table's `snapshots` (rule `dlt-load-report/v1`; a lower-case table UUID whenever there is a current snapshot; snapshot IDs not negative, `null` for none; `confidence` `exact` for one new snapshot, `ambiguous` for more or for a chain that `ingest.py` could not follow, `none` for none; the new snapshots form a chain from `before` to `after`; Iceberg operations only; commit times as above; an `exact` snapshot added as many records as the table's `rows`). The snapshots are checked and passed on unchanged in the `runs` relation; turning them into `table-version` relations is the work of ADR-0015's linker |
| `<schema name>.schema.json` | `engine_version` 11 (dlt 1.33.0); `name` and `version_hash` equal the report's; every table of the report is a data table of the schema (below); a column's `name`, where present, equals its key; a repeated table or column is refused |

Nothing else is opened (not dlt's working directory, not its pickled trace). Each file must be a regular file inside the run directory (symbolic links are followed only if they stay inside), at most 64 MiB, UTF-8 and strict JSON. The run directory's own name is not used: the report says which pipeline and load it is. No network access.

## What it returns

Records, sorted, one JSON object per line (the format of `connector-sdk`'s `Records::to_json_lines`):

- a `dlt-pipeline` resource, `dlt-pipeline:v1:<environment>/<pipeline>`, with the destination (type, table format, catalog, dataset) and the schema name;
- a `writes` relation from it to each data table of dlt's schema after the load, whether or not this load wrote to it (as dbt's `materializes` comes from the manifest, not from what ran). A data table is what dlt 1.33.0's `Schema.data_tables(seen_data_only=True)` returns: not one of dlt's own tables (`_dlt_loads`, `_dlt_version`, `_dlt_pipeline_state`), with at least one typed column, and with rows seen by dlt's normalizer. Each relation is recorded by locator (`catalog` is the destination's warehouse, `namespace` its dataset, `name` the table), marked `"resolution": "unresolved"`, and carries the table's columns (name, dlt data type, nullable; sorted by name), write disposition, table format and resource;
- a `job-run` resource, `job-run:v1:<environment>/dlt/<pipeline>/<load id>`, with outcome `success`, start and end times, dlt's version, the schema's version hash and the batch (date and SHA-256 of its manifest);
- a `runs` relation from the job run to the pipeline, with status, times and, per table this load wrote, rows loaded, source file and its SHA-256; from a version 2 report also the table's `snapshots` as checked above (the input of ADR-0015's linker). A version 1 report gives the same bytes as before.

The locators are the same JSON as the `refers_to` locators of `extract dbt`, so the Bronze tables that dlt writes and the dbt sources that read them meet at one locator (`apps/cli/tests/extract_dlt.rs` checks this for the demo: the 7 tables of one load equal the 7 sources of the dbt project).

Every record carries its provenance: artifact name, SHA-256 of the bytes read, schema version (`morrow-glow/dlt-load-report/v1` or `dlt-schema-engine/v11`), `dlt` and its version, and the read time.

```json
{"record":"relation","type":"runs","from":"job-run:v1:playground/dlt/synthetic_retail_bronze/1797192900%2E3622572","to":{"key":"dlt-pipeline:v1:playground/synthetic_retail_bronze"},"attributes":{"finished_at":"2026-12-13T20:15:02.009675Z","started_at":"2026-12-13T20:15:00.513963Z","status":"loaded","tables":[{"name":"raw_customers","rows":3,"source_file":"customers/2026-04-02.jsonl","source_sha256":"bcf1…594a"},…]},"provenance":[{"artifact":"load.json","sha256":"441f…789a","schema_version":"morrow-glow/dlt-load-report/v1","tool":"dlt","tool_version":"1.33.0","read_at":"2026-12-13T21:00:00Z"}]}
```

(SHA-256 values and the table list shortened here.)

## Errors

The whole extraction fails on the first problem; no partial output. The error has a code (`not_found`, `not_a_file`, `outside_directory`, `too_large`, `not_utf8`, `invalid_json`, `duplicate_key`, `schema_version`, `inconsistent`, `invalid_value`), the artifact and a message.

## Verified

On 2026-12-13, against the run directories of two real loads of the demo (dlt 1.33.0, `tests/fixtures/demo-2026-12-13/README.md`): the first day (6 tables loaded, 6 data tables) and the first day with returns (5 tables loaded, 7 data tables in a newer schema). `tests/demo.rs` checks each record against the fixture files, that the second load gives the pipeline's 7 Bronze tables and each load one job run (validation item 3), the provenance, that no path or credential leaks, and that the output is byte-for-byte the recorded `*.expected.jsonl`. On 2026-12-16, the same checks against version 2 reports of the same two days (`tests/fixtures/demo-2026-12-16/README.md`), and that each table's snapshots reach the `runs` relation unchanged: one `exact` new snapshot per table that adds the table's rows, with no earlier snapshot only for the tables the load created. `tests/refusals.rs` checks each refusal above.

## Not done yet (planned)

- Reports of failed loads: `ingest.py` writes a report only after a load succeeded; a failed load leaves dlt's own state and Bronze unchanged.
- Retention: the `dlt-runs` volume keeps every report.
- Resolving table locators against the Polaris catalog, and writing the records to the registry (PostgreSQL).
- Other dlt pipelines than the demo's: the report is written by the demo's ingestion code, not by dlt.
