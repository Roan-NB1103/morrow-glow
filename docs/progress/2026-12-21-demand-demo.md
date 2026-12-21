# Generator demand, part 3: on in the demo, over the year end (2026-12-21)

PR: [#77](https://github.com/Roan-NB1103/morrow-glow/pull/77). Part 3 of 3, stacked on part 2 ([#76](https://github.com/Roan-NB1103/morrow-glow/pull/76)) and part 1 ([#75](https://github.com/Roan-NB1103/morrow-glow/pull/75)).

## Why

Parts 1 and 2 added the demand model behind an optional table. The founder's goal is realistic demo data, so the demo's configuration turns it on, and its 28 days move to cover the year-end holidays.

## What

- `generator.toml`: `[demand]` with 3 long-sellers among 60 products and the year end, Golden Week and summer holidays; `start_date` 2025-12-08 (a Monday), so the days end on 2026-01-04.
- `demo/dbt/golden/demo.json` regenerated with `check_metrics.py golden`: 31 rows, total revenue 832127.79 and 5570 orders (before: 664504.38 and 4393).
- Example dates in the dbt and ingestion READMEs follow the new period. ADR-0016's note on the product delete fixture says that random product deletes now fall inside the period.

## Evidence

- 76 generator tests OK on Python 3.11, 3.12, 3.13 and 3.14; the demo output is byte-identical on 3.11, 3.13 and 3.14.
- Demo end to end in Docker: 170 files, 28 Bronze batches, `dbt build` 219 of 219, `check_silver.py` 43 ok, `check_gold.py` 19 ok, the metric golden query 31 rows equal to the ground truth. Fixtures CF00001 to CF00003 have their expected versions with the new dates.
- Distribution: long-sellers `P0001`, `P0017` and `P0051` sell every day; 37 of 60 products have days without a sale; holiday days average 243 orders against 161.
- Random product deletes `P0012`, `P0032` and `P0043` fall inside the period; Gold keeps their earlier sales (12, 9 and 11 lines).
- `pre-commit run --all-files` passed.

## Limitations

- The fixture product `PF001` stays until a product lifecycle (discontinue, then delete) replaces it in a following change. A Gold check that deleted products keep their past revenue follows too.
