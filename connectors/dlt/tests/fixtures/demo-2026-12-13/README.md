# dlt run reports of two demo loads (2026-12-13)

Synthetic data only: the demo's generator (`demo/generator`, small configuration `tests/small.toml`, 9 days), loaded into Bronze by `demo/ingestion` with dlt 1.33.0 on the Playground stack. The ingestion code is that of commit 7b11ff8 on `claude/m2-dlt-extractor`, which adds the run reports.

`runs/` has the layout that `demo/ingestion/scripts/export-runs.sh` writes: `<pipeline>/<load id>/` with the run report `load.json` and dlt's schema `synthetic_retail.schema.json` after that load.

| Directory | Batch | Tables loaded | Schema |
|---|---|---|---|
| `runs/synthetic_retail_bronze/1797192890.6910584/` | 2026-03-28, the first day | `raw_stores`, `raw_products`, `raw_customers`, `raw_orders`, `raw_order_items`, `raw_payments` | version 2, 9 tables |
| `runs/synthetic_retail_bronze/1797192900.3622572/` | 2026-04-02, the first day with returns | `raw_customers`, `raw_orders`, `raw_order_items`, `raw_payments`, `raw_returns` | version 4, 10 tables |

After the second load, dlt's schema holds all 7 Bronze tables (ADR-0014 validation item 3).

## How they were taken

1. Generate the landing data: `demo/generator/generate.py generate --config demo/generator/tests/small.toml`.
2. Start the stack with generated secrets and wait for `lakehouse-bootstrap`, as `demo/ingestion/tests/integration.sh` does.
3. Run `demo/ingestion/scripts/ingest.sh sync`: one dlt load per day, 9 loads, each with its run report in the `dlt-runs` volume.
4. Run `ingest.sh sync` again: every day already loaded, nothing loaded.
5. Run `demo/ingestion/scripts/export-runs.sh DIR`.

The two directories here were copied from DIR unchanged.

## Files

| File | SHA-256 |
|---|---|
| `runs/synthetic_retail_bronze/1797192890.6910584/load.json` | `cabb678b108535f67c1ebcd1e63309c6bb0a6ebd59551540caf1130eba61d812` |
| `runs/synthetic_retail_bronze/1797192890.6910584/synthetic_retail.schema.json` | `d28b57803bc03d6d23725236a8ea9d88e64e2025e93019f887fce4a75751ce62` |
| `runs/synthetic_retail_bronze/1797192900.3622572/load.json` | `441f5b0829e6b372aeac840eaa64e4cb32972a07e1ac58c857c974f96ae5789a` |
| `runs/synthetic_retail_bronze/1797192900.3622572/synthetic_retail.schema.json` | `2bf7fc6a2d2d4dc33524a1ab1218faec3a1df1c7f40c8121afd2110816716536` |

## Contents checked

- The batch manifests and source files that the reports name have the SHA-256 values that the generator writes for the same configuration: generated again, all 11 source files and both manifests match.
- No absolute path, host name, credential or secret value. The destination is named only by warehouse (`playground`) and dataset (`bronze`); dlt's credentials and its displayable credentials are not in the report.
- The `*.expected.jsonl` files are the extractor's output for each directory, written with `MG_WRITE_EXPECTED=1` and reviewed.
