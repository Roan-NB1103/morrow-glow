# CDC stage 1, PR 1: generator change columns and delete events (ADR-0016)

- Date: 2026-12-16
- PR: [#65](https://github.com/Roan-NB1103/morrow-glow/pull/65) (draft), branch `claude/m2-cdc-generator`, from `main`, independent of the other open PRs
- Milestone: M2 (approved), the change data capture deliverable added before M3 by ADR-0016 decision 6
- Decision record: ADR-0016, in [#62](https://github.com/Roan-NB1103/morrow-glow/pull/62) (Proposed; every decision taken by the founder in the agent session on 2026-12-14 and 2026-12-15, including the breaking change). This PR is item 1 of its stage-1 validation plan.

## Acceptance test

From ADR-0016's validation plan, item 1, with one change of sequence (below):

1. Customers and products carry change columns; delete events come from their own random stream and are placed after the entity's last activity, so existing rows do not change.
2. Fixtures: a delete then a re-insert; two changes in the same second; a delete that arrives in a later batch than its source time. A product delete was added (below).
3. Generator tests pass with golden checksums recorded for the new output; every table other than customers and products is byte-identical; `demo/dbt/golden` (revenue) is unchanged.

## Design decisions

1. **Behind an optional `[cdc]` table, off in `generator.toml` (a change of sequence, for the founder to confirm).** ADR-0016's plan reads as if the generator's default output changes in this PR. If it did, `main` would break until Silver reads the events: `latest_per_key` would take a delete event (empty columns) as a customer's latest row, and Silver's not-null tests would fail. With the option, this PR changes nothing for an existing configuration: `tests/golden-small.json` is unchanged, the configuration hash of a file without `[cdc]` is unchanged, and `GENERATOR_VERSION` stays 1. `tests/small-cdc.toml` has its own golden checksums. The plan is that the stage-1 PR that comes after Bronze, Silver and Gold read the events turns `[cdc]` on in `generator.toml`.
2. **Source-native column names.** The generator plays the source, so it writes `change_op` and `change_seq`, not the platform's `_mg_*` names; the Bronze PR (item 2) maps them, as stage 2 will map PostgreSQL's message type and LSN.
3. **One sequence over customers and products,** in source-time order, ties broken by the order in which the changes were made; like an LSN, it has gaps where a change reaches a batch after the last day.
4. **Deletes look at the whole period.** The simulation runs every day first, then each delete is placed an hour to two days after the entity's last activity: its own changes and every row that refers to it, directly or through an order or order line. Batch *j* can therefore depend on later days; `--through-day` still gives the same files as one run (tested).
5. **Fixture entities never order.** `CF00001` to `CF00003` and `PF001` are not in the simulation's customer and product lists, so its random choices, and every other table, stay byte-identical.
6. **A product delete fixture (an addition).** Products sell almost every day in the demo's configuration, so random product deletes fell inside the period in none of the rates tried (20, 50 and 100 per 1000 over 28 days). Without a fixture, Gold's `dim_product` (item 4) would have no deleted product to show. `PF001` is listed on day 1 and deleted on `product_delete_day`.

## Evidence

- `python3 -m unittest discover -s demo/generator/tests`: 66 tests OK on Python 3.11.18, 3.12.3, 3.13.18 and 3.14.6, with the same golden checksums (37 tests on `main`). `GeneratedSmallCdc` also runs every check of the small configuration on the `[cdc]` output.
- `tests/golden-small.json` is unchanged from `main`. Between it and `tests/golden-small-cdc.json`: the 32 data files of stores, orders, order_items, payments and returns and the label file are identical; the 11 customers and products files differ; one file is new (`products/2026-04-03.jsonl`, the product delete).
- `test_existing_rows_are_unchanged`: with the CDC events and columns removed, every customers and products row equals the output without `[cdc]`, batch by batch.
- `small-cdc.toml` through its last batch: customers 25 inserts, 21 updates, 6 deletes; products 9 inserts, 1 update, 1 delete; 5 customers and 1 product deleted at the end; 1 late delete.
- The demo's configuration with `[cdc]` at 50/50/200 per 1000 (test only): 21 customer deletes, 4 of them late (3 random), and the four fixtures; the other tables are byte-identical.
- Negative control: with the last activity computed from the entity's own rows only (ignoring orders and their lines), `test_nothing_refers_to_an_entity_after_its_delete`, the golden test and `test_products_are_deleted_after_their_last_sale` fail; restored, all pass.
- `ruff check` and `ruff format --check` (settings in `demo/ruff.toml`): clean. `mypy --strict demo/generator/generate.py`: no issues.
- `pre-commit run --all-files`: all 13 hooks passed, including the dbt metric golden results.
- `generator.schema.json` regenerated; `test_committed_schema_is_current` passes.

## Known limitations

- Nothing downstream reads `[cdc]` output yet: the Bronze ingestion, Silver and Gold are items 2 to 4 of the plan. Loading such output into today's demo would give wrong Silver results; the README says so.
- Random product deletes hardly ever occur with the demo's sales volume; the fixture covers the case.
- A late-arriving order row can reach Bronze after a delete of its customer, because a delete is placed after the source times of the rows that refer to the entity, not after their arrival. This is a real late-data case; Silver's soft delete keeps the reference valid.
- Rollback: reverting this PR removes the option; no configuration in the repository uses it.

## Waiting on the founder

- Confirm the change of sequence (design decision 1) and the added product fixture (design decision 6); both are recorded in ADR-0016's plan in [#62](https://github.com/Roan-NB1103/morrow-glow/pull/62).
- Review and merge this PR; it does not depend on any other open PR.
