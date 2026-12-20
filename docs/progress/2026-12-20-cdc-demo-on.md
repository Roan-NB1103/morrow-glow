# Change data capture on in the demo's configuration

- Date: 2026-12-20
- PR: #PR (draft), branch `claude/m2-cdc-demo-on`, **stacked on #68** (`claude/m2-cdc-silver`, f8a06f0): the demo's change logs need Silver and Gold of #68. Independent of #71 (the as-of reads); either can go first.
- Milestone: M2 (approved), change data capture stage 1 (added before M3 by ADR-0016 decision 6), item 5 of ADR-0016's validation plan, second part, the last of stage 1. The roadmap's acceptance for stage 1: "Deletes, re-inserts and same-second changes reproduce every past state from Bronze; existing rows and revenue goldens unchanged."
- Goal it serves: the demo shows the product as it is meant to run, with a source that deletes rows and a change log that keeps every change, not only the simpler extract mode.

## Acceptance test

1. `demo/generator/generator.toml` has `[cdc]`: random deletes of customers and products, some of them late, and the four fixtures, all inside the 28 days.
2. The shipped `demo/ingestion/bronze.toml` declares customers and products `change_log`, so the demo's batches load with the default configuration.
3. Every table other than customers and products is byte-identical to the output without `[cdc]` (generator test), and the demo's revenue golden result is unchanged except for its configuration hash.
4. Every end-to-end test that loads with the shipped configuration still passes: dbt (`small` and `small-cdc`), the ingestion, Dagster and backup/restore.

## What changed

| File | Change |
|---|---|
| `demo/generator/generator.toml` | `[cdc]` with the values the generator's tests had used for this configuration (`customer_delete_per_mille` 50, `product_delete_per_mille` 50, `late_delete_per_mille` 200; fixtures on days 10, 12, 13, 16 and 20) |
| `demo/generator/tests/test_generate.py` | Reads `[cdc]` from the file instead of a copy in the test; the comparison without `[cdc]` drops it from the file's values |
| `demo/ingestion/bronze.toml` | customers and products `change_log` |
| `demo/ingestion/tests/bronze-timestamp.toml` | New: every table `timestamp`, for data without `[cdc]` (`small.toml`); the former shipped declaration |
| `demo/ingestion/tests/bronze-small-cdc.toml` | Removed: it now equals the shipped `bronze.toml` |
| `demo/ingestion/tests/test_ingest.py` | The shipped configuration is checked against the manifests of `generator.toml`; the test commands default to `bronze-timestamp.toml`, because their data is `small.toml`'s |
| `demo/ingestion/tests/integration.sh`, `demo/dbt/tests/integration.sh` | The new file names |
| `demo/dagster/tests/integration.sh`, `deployments/compose/tests/backup-restore.sh` | Load `small-cdc.toml`, which the shipped configuration fits (with `small.toml` the default ingestion would refuse the batches) |
| `demo/dbt/golden/demo.json` | New configuration hash; every metric value unchanged |
| READMEs of the generator, the ingestion, dbt and Dagster; ADR-0016 | Where they said `[cdc]` is off, or named the removed file; the generator README's stale notes on Bronze and Gold (both done in #66 and #68) |

## The demo's change logs

From the last manifest of `generator.toml` (2026-02-01):

- customers: 728 inserts, 87 updates, 21 deletes (20 keys deleted at the end; `CF00001` is deleted and inserted again);
- products: 61 inserts, 1 update, 1 delete (`PF001`, the fixture: products sell almost every day, so random product deletes fall after the period);
- 4 deletes reach a later batch than their day (the late delete fixture and 3 random ones).

## Evidence

EVIDENCE

## Waiting on the founder

- Review of #68 first (this PR is stacked on it).
