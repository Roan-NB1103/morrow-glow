# W7: dbt/dlt metadata extractors (work in progress)

- Date: 2026-12-13
- PR: not opened yet; branch `claude/m2-metadata-extractors`, from `main`
- Milestone: M2 (approved), roadmap W7, "dbt/dlt metadata extractors"
- State: upstream verification in progress. ADR-0001 requires an ADR with upstream verification before an adapter is written; this branch will propose ADR-0014.

## Upstream facts gathered so far (2026-12-13)

Artifacts were read from a run of the Dagster demo (`demo/dagster/`, dbt-oss 2.0.15 through dagster-dbt 0.29.33, synthetic data).

### dbt-oss 2.0.15

- `manifest.json` declares `dbt_schema_version` `https://schemas.getdbt.com/dbt/manifest/v12.json` (the same version as dbt Core 1.x). `metadata.adapter_type` is `duckdb`; `project_name` `mg_retail`; `metadata.env` is empty; `send_anonymous_usage_stats` and `user_id` are null.
- Nodes: 14 models and 116 tests; 7 sources. A model has `unique_id` (for example `model.mg_retail.customer_versions`), `database` `lake`, `schema` `silver`, `alias`, `relation_name` `"lake"."silver"."customer_versions"`, `checksum` (sha256 of the file), `fqn`, `original_file_path`, `depends_on.nodes`. dbt-oss adds `depends_on.nodes_with_ref_location` (not in dbt Core 1.x).
- `database` is DuckDB's name for the attached catalog (`lake`, set by `catalog_name` in the model config), not the Polaris catalog's name (`playground`). Resolving a model to its Iceberg table needs that mapping from the dbt project's `catalogs.yml`.
- `run_results.json` declares `https://schemas.getdbt.com/dbt/run-results/v6.json`. 133 results: 14 models `success`, 116 tests `pass`, 3 unit tests `pass`. Each has `unique_id`, `status`, `relation_name`, `execution_time`, `timing` (compile and execute with UTC timestamps), `thread_id`, `failures`, `adapter_response`. `metadata.invocation_id` is a UUIDv7.
- `adapter_response.rows_affected` is 0 for incremental models that wrote rows: not usable as a row count.
- dbt-oss also writes `target/<run>/private/index/*.parquet` (35 files: nodes, edges, column_lineage, catalog_tables, …) and `.fusion_state.json`. The format is undocumented ("private"); `dbt.column_lineage.parquet` has 0 rows with dbt-oss. Not a basis for an extractor.
- dagster-dbt runs each dbt invocation in its own target directory, `…/.local_defs_state/DbtProjectComponent__dbt__/project/target/<project>-<run id prefix>-<random>/`, under the code location's `/tmp` (tmpfs, 512 MB). One run's directory is 5.5 MB (manifest 0.9 MB, run_results 0.1 MB, dbt.log 1.8 MB, query_log.sql 0.2 MB, compiled SQL, private index). Nothing removes them.

### dlt 1.33.0

- No OpenLineage code in the installed package.
- `ingest.py load` reports the batch, the manifest's SHA-256, rows per table, and dlt's load IDs. Bronze rows carry `_dlt_load_id`, `_dlt_id` and the `_mg_*` provenance columns. dlt's own `_dlt_loads`, `_dlt_pipeline_state` and `_dlt_version` are plain files under `s3://warehouse/playground/bronze/`, not Iceberg tables (`demo/ingestion/README.md`).
- dlt can export its schema to a directory on each run (`export_schema_path`); the demo does not do this today.

### OpenLineage

- `openlineage-dbt` 1.56.0 (PyPI, released 2026-12-10; Apache-2.0 at the tag's `LICENSE`): its README at tag 1.56.0 has a "dbt Core v2" section. On dbt v2 the `dbt-ol` wrapper reads dbt's OpenTelemetry output while models run, and runs `dbt parse` first to learn each node's inputs. `duckdb` is a supported adapter. Events can go to a file (`OPENLINEAGE__TRANSPORT__TYPE=file`).
- Dagster 1.13.33 and dagster-dbt 0.29.33 contain no OpenLineage code. dagster-dbt accepts another dbt executable (`dbt_executable`), so `dbt-ol` could wrap dbt; not tried.
- `openlineage-dagster` 1.38.0 requires `dagster<=1.6.9`; `dagster-openlineage` 0.2.1 (2026-05-22) requires `dagster>=1.11.6`; maintainers and status not checked yet.

## Open

- ADR-0014: key formats for `dbt-model`, `dlt-pipeline` and `job-run` (ADR-0007 leaves them to the first connector), where run artifacts are kept and for how long, own extractors on the public artifacts or OpenLineage events, the mapping `lake` → Polaris catalog.
