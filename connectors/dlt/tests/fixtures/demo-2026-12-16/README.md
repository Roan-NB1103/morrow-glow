# dlt run reports, version 2, of two demo loads (2026-12-16)

Synthetic data only: the demo's generator (`demo/generator`, small configuration `tests/small.toml`, 9 days), loaded into Bronze by `demo/ingestion` with dlt 1.33.0 on the Playground stack. The ingestion code is that of commit 5ca4236 on `claude/m2-bronze-load-snapshots`, whose run reports (version 2) add each table's snapshots (ADR-0015 decision 3).

The same two days as `../demo-2026-12-13` (version 1). The batch, the schema and each table's name, rows, source file and SHA-256 are the same in both sets; the two schema files are byte for byte the same. Only the load IDs, the times, `format_version` and the snapshots differ.

| Directory | Batch | Tables loaded | Snapshots |
|---|---|---|---|
| `runs/synthetic_retail_bronze/1797383734.369817/` | 2026-03-28, the first day | `raw_stores`, `raw_products`, `raw_customers`, `raw_orders`, `raw_order_items`, `raw_payments` | each table created by this load: `before` is `null`, one `exact` new snapshot |
| `runs/synthetic_retail_bronze/1797383743.51439/` | 2026-04-02, the first day with returns | `raw_customers`, `raw_orders`, `raw_order_items`, `raw_payments`, `raw_returns` | `raw_returns` created by this load; the other four follow the snapshot of the day before; one `exact` new snapshot each |

## How they were taken

As for `../demo-2026-12-13`:

1. Generate the landing data: `demo/generator/generate.py generate --config demo/generator/tests/small.toml`.
2. Start the stack with generated secrets and wait for `lakehouse-bootstrap`, as `demo/ingestion/tests/integration.sh` does.
3. Run `demo/ingestion/scripts/ingest.sh sync`: one dlt load per day, 9 loads, each with its run report in the `dlt-runs` volume. All 9 reports gave `exact` for every table.
4. Run `ingest.sh sync` again: every day already loaded, nothing loaded.
5. Run `demo/ingestion/scripts/export-runs.sh DIR`.

The two directories here were copied from DIR unchanged. The stack, its volumes and DIR were removed afterwards.

## Files

| File | SHA-256 |
|---|---|
| `runs/synthetic_retail_bronze/1797383734.369817/load.json` | `2789cd1cc62f68ae56ef0c9c1e05e044ffd5f40714b88ec37b8005174e81f7a9` |
| `runs/synthetic_retail_bronze/1797383734.369817/synthetic_retail.schema.json` | `d28b57803bc03d6d23725236a8ea9d88e64e2025e93019f887fce4a75751ce62` |
| `runs/synthetic_retail_bronze/1797383743.51439/load.json` | `6cb5ed5abc7eae7729241cd5118dcd9b063f2b90e61c342f2cf2b4926b402f80` |
| `runs/synthetic_retail_bronze/1797383743.51439/synthetic_retail.schema.json` | `2bf7fc6a2d2d4dc33524a1ab1218faec3a1df1c7f40c8121afd2110816716536` |

## Contents checked

- Batch manifests, source files and schemas: the same values as in `../demo-2026-12-13`, which were checked against the generator's output.
- No absolute path, host name, credential or secret value. The table UUIDs and snapshot IDs are random identifiers that Iceberg gave this throwaway stack; they identify nothing outside it.
- Snapshot IDs above 2^53: `tests/demo.rs` reads them as 64-bit integers; a JavaScript reader would need `BigInt`.
- The `*.expected.jsonl` files are the extractor's output for each directory, written with `MG_WRITE_EXPECTED=1` and reviewed: against the version 1 output of the same day, only the load ID, the times, the provenance of `load.json` and the `snapshots` in the `runs` relation differ.
