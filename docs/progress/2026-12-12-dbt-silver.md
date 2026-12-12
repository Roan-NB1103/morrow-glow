# W6: dbt Silver models

- Date: 2026-12-12
- PR: [#40](https://github.com/Roan-NB1103/morrow-glow/pull/40) (draft), branch `claude/m2-dbt-silver`. Built on the dbt runtime of [#39](https://github.com/Roan-NB1103/morrow-glow/pull/39) (dbt version check), which is now in `main`; independent of other open PRs
- Milestone: M2 (approved), roadmap W6, second deliverable ("dbt Silver models")
- Decision records: [ADR-0013](../adr/0013-dbt-v2-with-duckdb-driver.md) (Proposed; points 4 and 6 extended by this PR), ADR-0012 layout (`demo/dbt/`)

## Acceptance test

1. dbt builds Silver from the Bronze tables of the dlt ingestion, as `mg_writer`, through Polaris.
2. Silver holds, per table, one row per key: the latest version by `updated_at`, deduplicated, typed (timestamps with time zone, money as `decimal(18,2)`).
3. Late-arriving and out-of-order batches end up in Silver; an older version arriving later never replaces a newer one.
4. Silver equals the generator's ground truth when all batches are loaded, and equals the latest version per key computed independently from the landing files at every step.
5. Repeated runs change nothing; nothing is downloaded at run time; telemetry stays off; no secret leaks; `mg_reader` cannot write.

## Result

- `demo/dbt/tests/integration.sh`: 72 checks, all passed (2026-12-12, linux/amd64, as root so the packet capture ran). All five acceptance items hold.
- Silver after the 9 days of the small configuration: 3 stores, 8 products, 21 customers, 91 orders, 163 order lines, 118 payment events, 13 returns, equal to the ground truth; 31 duplicate order rows, 24 duplicate line rows and 15 duplicate payment rows of Bronze removed; all 18 late-arriving orders present; payment, refund and net totals equal to the ground truth.
- 7 models and 56 dbt tests per build.
- The test failed on its first three runs, each time with a real finding or a test bug, fixed before the fourth: the wrong column types (finding 1), `on_schema_change: fail` (finding 2), a YAML error and a parse-time lookup, and a comparison that included dbt's timing lines.

## Findings

1. **dbt-oss 2.0.15 creates Iceberg tables with wrong column types** unless the model enforces a contract: `decimal(18,2)` becomes `float8` (money as floating point), `timestamptz` becomes `timestamp without time zone`, `bigint` becomes `integer`. Found by the end-to-end test (amounts read back as `20.0`), confirmed with a probe model and dbt's debug log. With an enforced contract dbt uses the declared types, so every Silver column is declared.
2. With enforced contracts dbt requires `on_schema_change` = `fail` or `append_new_columns`. **`fail` stops every incremental run**: dbt reads the new rows' types through the same wrong mapping and reports type changes that did not happen. The models use `append_new_columns`.
3. **A refused `--full-refresh` blocks the model.** dbt creates `<model>__dbt_tmp` and renames it over the table; Polaris refuses the rename (`mg_writer` has no `RENAME_TABLE`), the temporary table stays, and every later run fails because dbt first tries to drop it. The models set `full_refresh: false`. This adds to ADR-0013 decision 2.
4. A Bronze table appears with the first batch that has rows for it (no returns in the first five days). The Silver model then creates an empty table with the columns declared for the source.
5. dbt-oss has no static analysis; DuckDB SQL such as `union all by name` and `select * exclude` works.

## Evidence

```text
$ sudo demo/dbt/tests/integration.sh
# Silver test project mg-silver-3939
ok - dbt parse succeeds offline, without warnings
ok - Playground stack starts and the lakehouse bootstrap completes (13 s)
ok - Bronze: days 1 to 5 loaded
ok - first build as mg_writer: 7 Silver models and their tests (Summary: 63 total | 63 success); returns created empty
ok - silver.stores: one row per key, 3 keys as in the landing files (3 rows)
ok - silver.stores: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.products: one row per key, 8 keys as in the landing files (9 rows)
ok - silver.products: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.customers: one row per key, 17 keys as in the landing files (28 rows)
ok - silver.customers: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.orders: one row per key, 47 keys as in the landing files (124 rows)
ok - silver.orders: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.order_items: one row per key, 91 keys as in the landing files (104 rows)
ok - silver.order_items: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.payments: one row per key, 53 keys as in the landing files (60 rows)
ok - silver.payments: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.returns: one row per key, 0 keys as in the landing files (0 rows)
ok - silver.returns: every row is the latest version by updated_at, all columns and provenance equal
ok - all 6 late-arriving orders are in silver.orders
ok - row counts equal the ground truth's distinct keys per table [('customers', 17), ('order_items', 91), ('orders', 47), ('payments', 53), ('products', 8), ('returns', 0), ('stores', 3)]
# ground truth: duplicate rows in Bronze [('order_items', 13), ('orders', 15), ('payments', 7)], late arrivals 6
ok - latest order status counts equal the ground truth {'cancelled': 4, 'delivered': 22, 'placed': 7, 'shipped': 14}
ok - late-arriving orders in the landing files equal the ground truth (6)
ok - payment, refund and net totals equal the ground truth {'payments_total': '3205.34', 'refunds_total': '249.90', 'net_total': '2955.44'}
ok - price change fixture: P0001 lists its new price 29.68
ok - SCD2 fixture: C000001 is in its new segment gold (latest state)
ok - Bronze: day 7 (2026-04-03) loaded before day 6
ok - incremental run after the out-of-order batch (Summary: 7 total | 7 success)
ok - silver.stores: one row per key, 3 keys as in the landing files (3 rows)
ok - silver.stores: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.products: one row per key, 8 keys as in the landing files (9 rows)
ok - silver.products: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.customers: one row per key, 18 keys as in the landing files (31 rows)
ok - silver.customers: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.orders: one row per key, 65 keys as in the landing files (155 rows)
ok - silver.orders: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.order_items: one row per key, 109 keys as in the landing files (124 rows)
ok - silver.order_items: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.payments: one row per key, 68 keys as in the landing files (77 rows)
ok - silver.payments: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.returns: one row per key, 3 keys as in the landing files (3 rows)
ok - silver.returns: every row is the latest version by updated_at, all columns and provenance equal
ok - all 15 late-arriving orders are in silver.orders
ok - Bronze: day 6 (2026-04-02) and days 8 and 9 loaded
ok - build after all 9 days (Summary: 63 total | 63 success)
ok - silver.stores: one row per key, 3 keys as in the landing files (3 rows)
ok - silver.stores: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.products: one row per key, 8 keys as in the landing files (9 rows)
ok - silver.products: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.customers: one row per key, 21 keys as in the landing files (40 rows)
ok - silver.customers: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.orders: one row per key, 91 keys as in the landing files (259 rows)
ok - silver.orders: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.order_items: one row per key, 163 keys as in the landing files (187 rows)
ok - silver.order_items: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.payments: one row per key, 118 keys as in the landing files (133 rows)
ok - silver.payments: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.returns: one row per key, 13 keys as in the landing files (13 rows)
ok - silver.returns: every row is the latest version by updated_at, all columns and provenance equal
ok - column types: timestamps with time zone, money DECIMAL(18,2), dates DATE, counts BIGINT
ok - all 18 late-arriving orders are in silver.orders
ok - row counts equal the ground truth's distinct keys per table [('customers', 21), ('order_items', 163), ('orders', 91), ('payments', 118), ('products', 8), ('returns', 13), ('stores', 3)]
# ground truth: duplicate rows in Bronze [('order_items', 24), ('orders', 31), ('payments', 15)], late arrivals 18
ok - latest order status counts equal the ground truth {'cancelled': 11, 'delivered': 54, 'placed': 8, 'shipped': 18}
ok - late-arriving orders in the landing files equal the ground truth (18)
ok - payment, refund and net totals equal the ground truth {'payments_total': '5934.30', 'refunds_total': '995.75', 'net_total': '4938.55'}
ok - price change fixture: P0001 lists its new price 29.68
ok - SCD2 fixture: C000001 is in its new segment gold (latest state)
ok - a build with no new Bronze rows leaves every Silver row as it was
ok - --full-refresh is ignored: same rows, no temporary table left in the namespace
ok - mg_reader cannot write: Polaris refuses its commit (403)
# DNS names looked up by the writer's runs: polaris rustfs
ok - dbt looks up only polaris and rustfs: no telemetry host, no CDN
ok - no connection attempt leaves the stack network
ok - no secret value in any output, dbt's files or the stack's logs
# all checks passed
```

Also: `dbt parse` offline (part of the test); `ruff check`, `ruff format --check` and `mypy --strict` on `tests/check_silver.py`; shellcheck on the scripts; `tools/license_watch.py` 31 entries, 0 failures; `pre-commit run --all-files` passes.

## Waiting on the founder

- ADR-0013 decisions 1 and 2 (still Proposed on `main` after #39): decision 1, dbt-oss with DuckDB's own library as driver, now also covers point 6 (typed contracts); decision 2, how tables get rebuilt, gets finding 3 as new input.
- Whether to report findings 1 and 2 upstream (public communication), together with F6 from #39.

## Next

Gold facts and dimensions (with local dates from the store's time zone), the SCD2 fixture, the metric golden query, tests and docs (dbt docs in the preview), vendored dbt packages, and the preview stage 1 workflow.
