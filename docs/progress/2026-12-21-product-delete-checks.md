# Silver checks: every product delete, not only the fixture (2026-12-21)

PR: this branch, `claude/m2-product-delete-checks`. The product lifecycle PR is stacked on it.

## Why

`check_silver.py` and `check_asof.py` checked one product delete: the generator's fixture `PF001`, a product that never sold. The product lifecycle that follows replaces the fixture with deletes of discontinued products that have sales. The checks must hold for every product delete, and must fail if there is none.

## What

- `check_silver.py`: at least one product is deleted, and every deleted product (the ground truth's deleted keys) keeps its last known price in `silver.products`. Its delete time and sequence number were already compared with the landing files for every product.
- `check_asof.py`: for every product delete in the landing files, `product_versions` has a version 1 s before the delete and none at it; at least one delete is required.
- dbt README: the two descriptions follow.

## Evidence

- dbt integration test with `small-cdc` on this branch, data with `PF001`: see the PR.
- `ruff check` and `ruff format --check` (settings in `demo/ruff.toml`) pass. `mypy --strict` reports the same 16 errors in `check_asof.py` as on `main`, none new.
