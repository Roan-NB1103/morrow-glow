# Change data capture on in the demo's configuration

- Date: 2026-12-20
- PR: [#73](https://github.com/Roan-NB1103/morrow-glow/pull/73) (draft), branch `claude/m2-cdc-demo-on`, **stacked on #68** (`claude/m2-cdc-silver`, f4ffb7e): the demo's change logs need Silver and Gold of #68. Independent of #71 (the as-of reads); either can go first.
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

Local runs on 2026-12-20: Docker 29.9.3, Compose 5.7.1, linux/amd64, as root, with the dbt, ingestion and Dagster installs reused (`MG_DBT_RUNTIME`, `MG_INGEST_SITE`, `MG_DAGSTER_SITE`). The demo, dbt and Dagster runs are at a555201, after #68's change that makes every dbt test a Dagster asset check was brought in; the ingestion, backup/restore and unit-test runs are at 7843673 (that change touches no file they use).

The demo itself, as a user runs it (`generator.toml`, the shipped `bronze.toml`, `scripts/ingest.sh sync`, `scripts/dbt.sh build`):

```text
generate: 168 files; ingest sync: exit 0, 28 batches loaded
dbt build: 219 total | 219 success (15 models, 200 tests, 4 unit tests)
check_silver.py against the generator's ground truth: 43 ok, 0 not ok
check_gold.py against the ground truth: 19 ok, 0 not ok
check_metrics.py: golden/demo.json is the golden result for these landing files;
  the golden query on Gold returns it: 31 rows, total_revenue 664504.38, order_count 4393
Silver customers: 727 keys, 20 deleted
CF00001 (delete, then insert again): Gold versions [2026-01-05 09:00, 2026-01-14 10:00) and [2026-01-17 11:00, open), current
CF00002 (two changes in one second): three versions, the second a zero-length window at 2026-01-16 14:00
CF00003 (late delete): Silver is_deleted, deleted_at 2026-01-24 10:00; Gold closes at the same time
```

End-to-end tests:

| Test | Configuration | Result |
|---|---|---|
| `demo/dbt/tests/integration.sh` | `small` with `tests/bronze-timestamp.toml` | 236 ok, 0 not ok |
| `demo/dbt/tests/integration.sh` | `small-cdc` with the shipped `bronze.toml` | 252 ok, 0 not ok |
| `demo/ingestion/tests/integration.sh` | shipped `bronze.toml` | 119 ok, 0 not ok (`raw_customers` and `raw_products` record `change_log`, the other tables `timestamp`) |
| `deployments/compose/tests/backup-restore.sh` | `small-cdc.toml` | 30 ok, 0 not ok |
| `demo/dagster/tests/integration.sh` | `small-cdc.toml`, with #72's changes | first run: 206 ok, 1 not ok (`it is marked for a retry`, a timing race in the checker, fixed in #72 905dcef; the retry itself ran and passed); re-run at a555201 with both of #72's changes: 207 ok, 0 not ok; each of the 200 tests is an asset check and all 200 ran and passed |

Unit tests and checks:

```text
demo/generator/tests: 66 OK
demo/ingestion/tests: 107 OK
check_metrics.py verify: the three golden files are current
ruff check, ruff format --check: clean
pre-commit (on each commit): passed
```

`demo/dbt/golden/demo.json` changes only its `config_sha256` (d940c979… to 31fcf6bf…): every metric value is the same, which is the roadmap's "revenue goldens unchanged".

## Waiting on the founder

- Review of #68 first (this PR is stacked on it).
- #72 for the Dagster test: without it the test fails on `main` and on this branch alike (the `dlt-runs` volume is not prepared; a timing race in one retry check). The Dagster run above has #72's two changes applied on top of this branch.
