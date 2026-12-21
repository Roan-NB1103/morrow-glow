# Generator demand, part 1: long-sellers, a long tail and holidays (2026-12-21)

PR: [#75](https://github.com/Roan-NB1103/morrow-glow/pull/75). Part 1 of 3: part 2 adds a yearly swing per product and short trends, part 3 turns `[demand]` on in the demo's configuration.

## Why

The generator drew the products of every order uniformly. With the demo's 60 products and 150 orders a day, every product sold every day, so a random product delete, placed after the product's last sale, could not fall inside the period; a fixture product that never sells (`PF001`) stood in for it. On 2026-12-21 the founder asked for realistic sales instead: a few long-sellers, more orders in holiday periods for every product, a seasonal weighting and short random trends, with constant hyperparameters. The founder approved the agent's plan the same day, which adds a long tail of rarely sold products and, later, a product lifecycle, so that product deletes come from the data.

## What

- Optional `[demand]` table in the generator's configuration and JSON Schema: `long_sellers`, `long_seller_weight_per_mille`, `popularity_decay_per_mille` and `[[demand.holidays]]` (name, `start` and `end` as `MM-DD`, `uplift_per_mille`).
- Each order line draws its product by weight without repeating a product in the order (`Rng.weighted_distinct`, integer arithmetic). A holiday multiplies the day's number of orders.
- `P0001`, the product of the price change fixture, is the first long-seller, so that it has lines before and after the change (`check_gold.py` requires both).
- Without `[demand]` the output is unchanged: the golden checksums of `small.toml` and `small-cdc.toml` and the metric golden results did not change.

## Evidence

- `python3 -m unittest discover -s demo/generator/tests`: 74 tests OK on Python 3.11, 3.12, 3.13 and 3.14.
- The tests simulate one year with `[demand]`. With uniform weights and no holidays patched in, the three property tests fail (long-sellers, long tail, holidays).
- `pre-commit run --all-files` passed; `ruff check` and `ruff format --check` with `demo/ruff.toml` pass.

## Limitations

- All stores share one holiday calendar.
- `generator.toml` does not use `[demand]` yet (part 3).
