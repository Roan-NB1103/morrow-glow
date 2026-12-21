# Gold: a deleted product keeps its past sales (2026-12-21)

PR: [#80](https://github.com/Roan-NB1103/morrow-glow/pull/80), stacked on [#79](https://github.com/Roan-NB1103/morrow-glow/pull/79) (the product lifecycle), whose data has deleted products with sales.

## Why

The plan the founder approved for the product lifecycle ends with a Gold check: the past sales of a deleted product stay in the revenue totals. Gold keeps them today (a delete is a soft delete, ADR-0016), and the integration test's comparison with the landing files would notice a change that dropped them. But no dbt test names the rule, so a run of `dbt build` or of the Dagster assets, which do not read the landing files, would not.

## What

- `data-tests/gold_deleted_products_keep_their_sales.sql` (a dbt singular data test, a Dagster check of `fct_order_items`): every Silver order line of a product deleted in `silver.products` is in `fct_order_items` with its quantity and amount. Returns the lines that are missing, extra or different. The deleted products come from Silver, not `dim_product`: the first version took them from `dim_product`, so a dimension that dropped deleted products would have emptied the test (the `relationships` test catches that case).
- `tests/check_gold.py`: over the whole period (the last batch of the configuration) at least one deleted product has lines in `fct_order_items`, so the data test does not pass on nothing.
- dbt README: the data tests and Gold's tests. `tests/integration.sh` and the README: the docs now list 201 tests (200 before).

## Evidence

- The test's SQL in DuckDB 2.0.1 on the `small-cdc` landing files: 3 deleted products with 16 lines; 0 rows with the facts as built, 16 rows with the lines of deleted products dropped from the facts.
- dbt integration test with `small-cdc`: 280 ok, 0 not ok (279 before plus the new check); 3 deleted products keep 16 lines, 620.80, in `fct_order_items`.
- Negative control, same test with `fct_order_items` changed to drop the lines of `P0005`, `P0009` and `P0010` (the deleted products): the data test fails with 16 rows, `check_gold.py` finds 0 of the 3 deleted products with sales, and the comparisons with the landing files and the metric golden query fail too (13 checks failed). A first attempt that filtered on `ref('products')` inside the model broke the unit tests (an unmocked ref) instead, so it was redone without a new ref.
- Dagster integration test on this branch with the first version of the test (deleted products from `dim_product`): 210 ok; all 201 dbt tests ran as asset checks and passed. The change to `silver.products` keeps the same Dagster asset (`meta.dagster.ref`).
