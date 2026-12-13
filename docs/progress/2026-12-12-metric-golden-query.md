# W6: metric golden query

- Date: 2026-12-12
- PR: [#44](https://github.com/Roan-NB1103/morrow-glow/pull/44) (draft), branch `claude/m2-metric-golden-query`, from `main` (independent)
- Milestone: M2 (approved), roadmap W6, sixth deliverable ("metric golden query")
- Design: GRAND_DESIGN.md §5 ("Metric acceptance: a fixed golden total reconciles across SQL, MetricFlow and UI"; MetricFlow metrics `total_revenue`, `order_count`, `average_order_value`); roadmap W9 ("Metric result equals independently computed SQL fixture")

## Acceptance test

1. A golden query in plain SQL over Gold, independent of any metric layer, computes the revenue metrics per order date in the store's time zone and in total.
2. Its result for a fixed generator configuration is recorded, computed independently of the SQL (from the landing files), for the demo data and for the test data.
3. The end-to-end test runs the golden query on Gold as `mg_reader` and gets the recorded result.
4. The recorded totals agree with the generator's ground truth.
5. A stale golden file (generator output changed) is caught before commit.

## Result

- `demo/dbt/golden/revenue_metrics.sql`: the golden query. `demo/dbt/golden/demo.json` and `small.json`: its results. `demo/dbt/tests/check_metrics.py`: computes them from the landing files, verifies them, compares a dump. README, "Metric golden query".
- Golden totals (USD):

  | Data | total_revenue | gross_revenue | returned_amount | order_count | average_order_value |
  |---|---|---|---|---|---|
  | demo (`generator.toml`, 28 days, 30 local dates) | 664504.38 | 675150.19 | 10645.81 | 4393 | 151.26 |
  | test (`tests/small.toml`, 9 days, 10 local dates) | 4938.55 | 5375.47 | 436.92 | 80 | 61.73 |

- Item 4: `total_revenue` equals the net amount received in the ground truth (664504.38 and 4938.55), and `order_count` equals its orders not cancelled (3880 delivered + 349 shipped + 164 placed = 4393; 80). Two independent paths give the same number: the order lines (revenue net of returns) and the payments (payments minus refunds), because each order is paid in full at checkout, a cancellation refunds it in full and a return refunds the returned quantity at the order's price.
- Item 3: `demo/dbt/tests/integration.sh`: 137 checks, all passed (2026-12-12, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root); the golden query on Gold returns `golden/small.json` (11 rows). By hand, once: the demo data through the whole pipeline (28 batches into Bronze in 61 s, `dbt build` 130 of 130 nodes in 11 s); the golden query returns `golden/demo.json` (31 rows).
- Item 5: the pre-commit hook `dbt metric golden results (offline consistency)` regenerates both configurations and compares (about 2 s); changing one value of `small.json` makes it fail with the commands to regenerate.

## Decision for the founder: the revenue definition (proposal, reversible)

The golden query implements this proposal; all five figures are in the golden files, so another choice only changes which column is called "revenue".

- **Proposed:** `total_revenue` = revenue of the orders not cancelled, **net of returns**, on the order's local date (store time zone). `average_order_value` = `total_revenue / order_count`, rounded half up to cents.
- Why: it equals the cash actually kept (net amount received), which gives an independent check, and it does not count goods that came back.
- Alternatives: (a) **gross** revenue before returns (`gross_revenue`, also in the golden files), common for "sales" figures; (b) **cash basis**: payments minus refunds on the payment date (`fct_payments.signed_amount` by `paid_date_local`), same total, different daily figures.
- Consequence of attributing to the order date: the figures of recent days change when a cancellation (next day) or a return (five days later) arrives. A cash-basis metric would not change past days.

## Evidence

**2026-12-13, after #43 was merged:** `main` (the SCD2 unit tests) was brought into this branch with a merge commit (no rebase). The conflicts were only in `demo/README.md` and `demo/dbt/README.md`, where both PRs had edited the same lines; both contents are kept. `integration.sh` was run again on the result, this time installing the dbt runtime itself: 139 checks, all passed (137 of this PR, the unit-test check of #43 and the runtime-install check that a reused runtime skips).

```text
$ sudo demo/dbt/tests/integration.sh   # 2026-12-13, runtime installed afresh
ok - dbt runtime installed: dbt-oss, DuckDB library and extensions match their recorded hashes
ok - first build as mg_writer: 8 Silver and 6 Gold models, their tests and unit tests (Summary: 133 total | 133 success); returns created empty
ok - the 3 unit tests (SCD2 versions, version at order time, local dates and DST) pass
...
ok - the golden query on Gold returns the golden result: 11 rows, total_revenue 4938.55, order_count 80, average_order_value 61.73
...
# all checks passed
```

The first run, before the merge (2026-12-12):

```text
$ sudo demo/dbt/tests/integration.sh   # MG_DBT_RUNTIME and MG_INGEST_SITE reused
# dbt test project mg-dbt-7644
ok - dbt parse succeeds offline, without warnings
ok - Playground stack starts and the lakehouse bootstrap completes (18 s)
ok - Bronze: days 1 to 5 loaded
ok - first build as mg_writer: 8 Silver and 6 Gold models and their tests (Summary: 130 total | 130 success); returns created empty
...  (Silver and Gold compared with the landing files after each load step: all ok)
ok - Bronze: day 6 (2026-04-02) and days 8 and 9 loaded
ok - build after all 9 days (Summary: 130 total | 130 success)
...
ok - net amount received (sum of fct_payments.signed_amount) equals the ground truth 4938.55
ok - golden/small.json is the golden result for these landing files (demo/generator/tests/small.toml)
ok - the golden file equals the metrics computed from the landing files (11 rows)
ok - the golden query on Gold returns the golden result: 11 rows, total_revenue 4938.55, order_count 80, average_order_value 61.73
ok - total_revenue equals the net amount received in the ground truth (4938.55)
ok - order_count equals the orders not cancelled in the ground truth (80)
ok - a build with no new Bronze rows leaves every Silver and Gold row as it was
ok - --full-refresh is ignored: same rows, no temporary table left in either namespace
ok - mg_reader cannot write: Polaris refuses its commit (403)
ok - dbt looks up only polaris and rustfs: no telemetry host, no CDN
ok - no secret value in any output, dbt's files, the docs site or the stack's logs
# all checks passed
#   (137 checks, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root)

$ demo data through the whole pipeline, by hand (stack mg-demogold, generator.toml, all 28 batches)
# ingest sync: 61 s
# dbt build: 11 s; Summary: 130 total | 130 success
ok - golden/demo.json is the golden result for these landing files (demo/generator/generator.toml)
ok - the golden file equals the metrics computed from the landing files (31 rows)
ok - the golden query on Gold returns the golden result: 31 rows, total_revenue 664504.38, order_count 4393, average_order_value 151.26
ok - total_revenue equals the net amount received in the ground truth (664504.38)
ok - order_count equals the orders not cancelled in the ground truth (4393)
```

Before the end-to-end run, the golden query was run with the same DuckDB library (2.0.1) on a table built from the expected Gold order lines (`lake.gold.fct_order_items`), for both configurations: 11 and 31 rows, equal to the golden files. Negative checks: a dump with `total_revenue` changed by one cent fails the comparison (exit 1); the demo golden file against the test data fails.

Also: ruff, ruff format and mypy --strict on `check_metrics.py`; shellcheck on `integration.sh`; `pre-commit run --all-files` passes.

## Not in this PR

- MetricFlow definitions and their reconciliation with the golden result: roadmap W9.
- `mart_revenue` (named in GRAND_DESIGN.md §5 among the Gold tables): not needed for the golden query, which reads the fact table directly; it can come with the metric layer.
- The demo data through the whole pipeline is not part of the automated test (checked by hand once, see "Evidence").

## Waiting on the founder

- The revenue definition above (business decision).

## Next

Vendored dbt packages (none used: the check is that nothing is fetched), then preview stage 1 once its two open points are settled (see the [docs progress file](2026-12-12-dbt-docs.md)).
