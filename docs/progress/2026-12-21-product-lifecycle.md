# Generator: a product lifecycle replaces the product delete fixture (2026-12-21)

PR: this branch, `claude/m2-product-lifecycle`, stacked on `claude/m2-product-delete-checks` (the Silver checks of every product delete).

## Why

The founder questioned the fixture product `PF001`, which never sold and was deleted on a fixed day, and approved this plan: products are launched and discontinued; a discontinued product sells no more and is deleted after its last sale. A product with sales history is then deleted without a fixture, and a launch in the period is a new insert in the change log.

## What

- `[demand]` has `launch_per_mille` (a new product on a day, listed that day, on sale from the next) and `discontinue_per_mille` (a product on sale stops selling; never a long-seller or `P0002`). Each draws from its own random stream; an order draws only among the products on sale that day.
- With `[demand]`, `[cdc]` deletes only discontinued products, after their last sale. `PF001`, `product_delete_day` and the `product_delete` fixture are removed.
- `generator.toml`: launches 70 and discontinuation 3 per 1000; `product_delete_per_mille` 1000. `tests/small-cdc.toml` gains `[demand]`, so the integration tests of ingestion, dbt and Dagster see product deletes.
- Golden checksums of `small-cdc` and the metric goldens of `demo` and `small-cdc` regenerated; `small` is unchanged.
- ADR-0016 item 1: the note on the fixture.

## Evidence

- 79 generator tests pass on Python 3.11, 3.13 and 3.14; the demo output is byte-identical on the three. With every product always on sale, the two new lifecycle tests fail.
- Demo: launches `P0061` to `P0063`; 6 products discontinued and deleted, each after its sales. `small-cdc`: 5 discontinued, 3 deleted, 2 of them launched in the period.
- Integration runs: see the PR.

## Limitations

- Discontinuation has no column in the source: it shows only as the end of sales and, with `[cdc]`, the delete.
- `GENERATOR_VERSION` stays 1: a configuration without `[cdc]` and `[demand]` gives the same output, and one with them must change (new keys), so its hash changes.
