# W6: metric golden query

- Date: 2026-12-12
- PR: (link added after the PR is opened), branch `claude/m2-metric-golden-query`, from `main` (independent)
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

```text
(end-to-end output added after the run)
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
