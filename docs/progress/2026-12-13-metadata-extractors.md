# W7: dbt/dlt metadata extractors — ADR-0014 (proposal)

- Date: 2026-12-13
- PR: (draft, link added after opening), branch `claude/m2-metadata-extractors`, from `main` (independent)
- Milestone: M2 (approved), roadmap W7, "dbt/dlt metadata extractors"
- Decision record: [ADR-0014](../adr/0014-dbt-and-dlt-metadata-extractors.md), **Proposed**

## Why an ADR first

ADR-0001 requires an ADR with upstream verification before an adapter is written. The extractors also fix three key formats that ADR-0007 left open (`dbt-model`, `dlt-pipeline`, `job-run`) and change where the Dagster code location keeps dbt's run files. Both are the founder's decisions, so this PR proposes and does not implement.

## Acceptance test of this PR

- The proposal rests on artifacts from a real run of the demo, not on documentation alone: schema versions, fields, counts and sizes in ADR-0014's "Upstream verification" were read from the run.
- Every upstream claim names its source and date.
- The validation plan states the acceptance test for the implementation PR.

## What the run showed (2026-12-13, demo with synthetic data)

- dbt-oss 2.0.15 writes `manifest.json` in schema v12 and `run_results.json` in v6, the versions of dbt Core 1.x, so the extractor can follow the published schemas.
- The models' `database` is DuckDB's attach name `lake`, not the Polaris catalog `playground`; the mapping comes from `catalogs.yml`.
- `rows_affected` is 0 even for models that wrote rows; row counts come from elsewhere (Iceberg snapshot summaries, through ADR-0008's collector).
- dbt-oss also writes an undocumented `private/index` of 35 Parquet files; its column lineage table is empty.
- dagster-dbt keeps every invocation's target directory (5.5 MB in the demo) under `DBT_TARGET_PATH`; in the code location that is the 512 MB `/tmp`, which no step empties.
- `openlineage-dbt` 1.56.0 (released 2026-12-10) supports dbt Core v2; dlt 1.33.0 and Dagster 1.13.33 have no OpenLineage integration in their packages.

## Evidence

- Artifacts copied read-only from the code location of the run/failure/retry integration test's stack (project `mg-dagster-27119`): the parse manifest, one run's `manifest.json`, `run_results.json` and `private/index`. Summarized with `python3 -I` (JSON) and pyarrow (Parquet). The files themselves are not committed; the implementation PR records trimmed fixtures.
- dagster-dbt 0.29.33 source: `core/resource.py` (`_get_unique_target_path`), `core/dbt_cli_invocation.py` (`_get_dbt_target_path`).
- PyPI JSON API (versions, release dates, licenses, `vulnerabilities`) for `openlineage-dbt`, `openlineage-python`, `openlineage-integration-common`, `openlineage-dagster`, `dagster-openlineage`, `dlt`; `README.md` and `LICENSE` of OpenLineage at tag `1.56.0` from raw.githubusercontent.com; Context7 for the OpenLineage and dlt documentation.

## Waiting on the founder

1. ADR-0014, decision 1: own extractors in Rust on dbt's and dlt's public artifacts (OpenLineage events produced from them later), and the three key formats.
2. ADR-0014, decision 2: keep dbt's run files on a volume, the newest 50 runs (about 275 MB).

Until then the next W7 item, "basic execution lineage/provenance", depends on the same decision; the backup and restore commands wait on #50's tool choice.
