# Gold: a deleted product keeps its past sales (2026-12-21)

PR: this branch, `claude/m2-gold-deleted-sales`, stacked on the product lifecycle (`claude/m2-product-lifecycle`), whose data has deleted products with sales.

## Why

The plan the founder approved for the product lifecycle ends with a Gold check: the past sales of a deleted product stay in the revenue totals. Gold keeps them today (a delete is a soft delete, ADR-0016), but nothing named this rule, so a later change that drops deleted products from the facts would pass unless the totals were compared by hand.

## What

- `data-tests/gold_deleted_products_keep_their_sales.sql` (a dbt singular data test, a Dagster check of `fct_order_items`): every Silver order line of a product that `dim_product` marks deleted is in `fct_order_items` with its quantity and amount. Returns the lines that are missing, extra or different.
- `tests/check_gold.py`: over the whole period (the last batch of the configuration) at least one deleted product has lines in `fct_order_items`, so the data test does not pass on nothing.
- dbt README: the data tests and Gold's tests.

## Evidence

- The test's SQL in DuckDB 2.0.1 on the `small-cdc` landing files: 3 deleted products with 16 lines; 0 rows with the facts as built, 16 rows with the lines of deleted products dropped from the facts.
- dbt integration test with `small-cdc`: see the PR.
