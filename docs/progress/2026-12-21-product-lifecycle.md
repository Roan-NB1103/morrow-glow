# Generator: a product lifecycle replaces the product delete fixture (2026-12-21)

PR: [#79](https://github.com/Roan-NB1103/morrow-glow/pull/79), stacked on [#78](https://github.com/Roan-NB1103/morrow-glow/pull/78) (the Silver checks of every product delete).

## Why

The founder questioned the fixture product `PF001`, which never sold and was deleted on a fixed day, and approved this plan: products are launched and discontinued; a discontinued product sells no more and is deleted after its last sale. A product with sales history is then deleted without a fixture, and a launch in the period is a new insert in the change log.

## What

- `[demand]` has `launch_per_mille` (a new product on a day, listed that day, on sale from the next) and `discontinue_per_mille` (a product on sale stops selling; never a long-seller or `P0002`). Each draws from its own random stream; an order draws only among the products on sale that day.
- With `[demand]`, `[cdc]` deletes only discontinued products, after their last sale. `PF001`, `product_delete_day` and the `product_delete` fixture are removed.
- `generator.toml`: launches 70 and discontinuation 3 per 1000; `product_delete_per_mille` 1000. `tests/small-cdc.toml` gains `[demand]`, so the integration tests of ingestion, dbt and Dagster see product deletes.
- Golden checksums of `small-cdc` and the metric goldens of `demo` and `small-cdc` regenerated; `small` is unchanged.
- ADR-0016 item 1: the note on the fixture.

## Evidence

- 79 generator tests pass on Python 3.11 and 3.14, the oldest and newest versions the host scripts support, and the demo output is byte-identical on both: the committed golden checksums must verify on any supported Python (the same requirement as the staged CI workflow's two versions). With every product always on sale, the two new lifecycle tests fail.
- Demo: launches `P0061` to `P0063`; 6 products discontinued and deleted, each after its sales. `small-cdc`: 5 discontinued, 3 deleted, 2 of them launched in the period.
- dbt integration test, `small-cdc`: 279 ok, 0 not ok; 3 deleted products keep their price, and each has a version 1 s before its delete and none at it.
- Ingestion integration test (`small-cdc` change logs): 119 ok, 0 failures.
- Demo end to end in Docker: 175 files, `dbt build` 219 of 219, `check_silver.py` 43 ok, `check_gold.py` 19 ok; the metric golden query returns 31 rows, total revenue 842428.28 and 5570 orders, equal to the ground truth (before: 832127.79). The 6 deleted products keep 4 to 466 order lines each in `fct_order_items`.
- Dagster integration test, run on the next PR's branch (this one plus a data test): 210 ok, 0 not ok; all 201 dbt tests ran as asset checks and passed.

## Limitations

- Discontinuation has no column in the source: it shows only as the end of sales and, with `[cdc]`, the delete.
- `GENERATOR_VERSION` stays 1: a configuration without `[cdc]` and `[demand]` gives the same output, and one with them must change (new keys), so its hash changes.
