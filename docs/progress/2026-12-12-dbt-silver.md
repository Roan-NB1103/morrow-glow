# W6: dbt Silver models

- Date: 2026-12-12
- PR: PR_LINK (draft), branch `claude/m2-dbt-silver`, **stacked on [#39](https://github.com/Roan-NB1103/morrow-glow/pull/39)** (dbt version check): it uses #39's dbt runtime (dbt-oss pin, DuckDB driver manifest, extension checksums)
- Milestone: M2 (approved), roadmap W6, second deliverable ("dbt Silver models")
- Decision records: [ADR-0013](../adr/0013-dbt-v2-with-duckdb-driver.md) (Proposed; points 4 and 6 extended by this PR), ADR-0012 layout (`demo/dbt/`)

## Acceptance test

1. dbt builds Silver from the Bronze tables of the dlt ingestion, as `mg_writer`, through Polaris.
2. Silver holds, per table, one row per key: the latest version by `updated_at`, deduplicated, typed (timestamps with time zone, money as `decimal(18,2)`).
3. Late-arriving and out-of-order batches end up in Silver; an older version arriving later never replaces a newer one.
4. Silver equals the generator's ground truth when all batches are loaded, and equals the latest version per key computed independently from the landing files at every step.
5. Repeated runs change nothing; nothing is downloaded at run time; telemetry stays off; no secret leaks; `mg_reader` cannot write.

## Result

RESULT_SUMMARY

## Findings

1. **dbt-oss 2.0.15 creates Iceberg tables with wrong column types** unless the model enforces a contract: `decimal(18,2)` becomes `float8` (money as floating point), `timestamptz` becomes `timestamp without time zone`, `bigint` becomes `integer`. Found by the end-to-end test (amounts read back as `20.0`), confirmed with a probe model and dbt's debug log. With an enforced contract dbt uses the declared types, so every Silver column is declared.
2. With enforced contracts dbt requires `on_schema_change` = `fail` or `append_new_columns`. **`fail` stops every incremental run**: dbt reads the new rows' types through the same wrong mapping and reports type changes that did not happen. The models use `append_new_columns`.
3. **A refused `--full-refresh` blocks the model.** dbt creates `<model>__dbt_tmp` and renames it over the table; Polaris refuses the rename (`mg_writer` has no `RENAME_TABLE`), the temporary table stays, and every later run fails because dbt first tries to drop it. The models set `full_refresh: false`. This adds to ADR-0013 decision 2.
4. A Bronze table appears with the first batch that has rows for it (no returns in the first five days). The Silver model then creates an empty table with the columns declared for the source.
5. dbt-oss has no static analysis; DuckDB SQL such as `union all by name` and `select * exclude` works.

## Evidence

```text
EVIDENCE
```

## Waiting on the founder

- The open decisions of #39 (ADR-0013 decisions 1 and 2), which this PR builds on. Finding 3 is new input for decision 2.
- Whether to report findings 1 and 2 upstream (public communication), together with F6 from #39.

## Next

Gold facts and dimensions (with local dates from the store's time zone), the SCD2 fixture, the metric golden query, tests and docs (dbt docs in the preview), vendored dbt packages, and the preview stage 1 workflow.
