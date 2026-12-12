# W6: SCD2 deterministic fixture (dbt unit tests)

- Date: 2026-12-12
- PR: [#43](https://github.com/Roan-NB1103/morrow-glow/pull/43) (draft), branch `claude/m2-scd2-fixture`, from `main` (independent)
- Milestone: M2 (approved), roadmap W6, fifth deliverable ("SCD2 deterministic fixture"; exit criterion "SCD2 assertions pass")
- Decision records: [ADR-0013](../adr/0013-dbt-v2-with-duckdb-driver.md) (Proposed; nothing new to decide, three new dbt-oss findings below), GRAND_DESIGN.md §5 (SCD2 acceptance fixture)

## Acceptance test

1. dbt unit tests with hand-written synthetic rows, run by every `dbt build`, pin the SCD2 and time-zone edge cases:
   - versions that arrive out of order and two changes on one day are numbered by `updated_at`, each window ends where the next starts, exactly one version is current;
   - an order placed at the exact time of a change gets the new version, one placed a second earlier the old one (window start inclusive, end exclusive); an order before the first version gets none;
   - the local order date follows the store's time zone, including Tokyo (UTC+9) and both British Summer Time changes of 2026 in London.
2. The unit tests fail when the model is wrong: a deliberately broken model (mutation) is caught by the matching unit test, or, where dbt cannot catch it, by another test that is named.
3. The first build on an empty lake passes with the unit tests, and the end-to-end test checks that all three ran and passed.

## Result

- `demo/dbt/models/gold/_gold_unit_tests.yml`: three unit tests (README, "Edge cases"). Customer IDs `C9xxxxx` and order IDs `U9xxxxxx` do not occur in the generator's data.
- `demo/dbt/tests/integration.sh`: 133 checks, all passed (2026-12-12, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root). The first build has 133 nodes: 14 models, 116 data tests and the 3 unit tests. Items 1 and 3 hold.
- Item 2: two of three mutations are caught by a unit test; the third is not, because of a dbt-oss limitation, and is caught by both SQL tests of the SCD2 dimension (table below).

### Mutations

Each mutation changes one line in a copy of the project; `dbt build --resource-type unit_test` then runs the three unit tests against a Playground stack with the days 1 to 9 loaded (`MG_DBT_DIR` pointing at the copy).

| Mutation | Change | Unit test results |
|---|---|---|
| none | — | 3 passed |
| boundary | `fct_order_items.sql`: `o.ordered_at >= c.valid_from` → `>` | `scd2_order_resolves_version_valid_at_order_time` **failed**, 2 passed |
| utc | `macros/gold.sql`: local date computed as the UTC date | `local_order_date_follows_store_time_zone_and_dst` **failed**, 2 passed |
| lag | `dim_customer_scd2.sql`: `valid_to` from `lag(updated_at)` instead of `lead(updated_at)` | 3 passed (not caught) |

The lag mutation with `dbt build --select dim_customer_scd2 --exclude-resource-type unit_test` (the model and its data tests): `scd2_windows_are_contiguous` and `scd2_one_current_version_per_customer` **failed** (12 nodes: 10 passed, 2 failed). `tests/check_gold.py` compares every column of `dim_customer_scd2` with the landing files, so the end-to-end test would also fail.

## Findings: dbt-oss 2.0.15 unit tests (measured 2026-12-12)

1. **YAML fixture rows are refused for `timestamptz` columns.** dbt reads the type of these Iceberg columns as `STRUCT<timestamp timestamp without time zone, offset_minutes integer>` and refuses them: "Only primitive types like numeric, temporal and varchar are supported for unit_testing". Workaround: rows written as SQL (`format: sql`) for inputs and expected rows. With SQL expected rows, dbt compares every column of the model, so each expected row is complete.
2. **`timestamptz` columns are not compared.** The lag mutation passes. dbt's comparison query selects the actual and expected rows with every column and sorts them by every column except the `timestamptz` ones; the comparison itself happens inside dbt. Measured with `valid_to`; `valid_from`, `ordered_at` and `order_updated_at` have the same type and are most likely not compared either (not measured one by one).
3. **A unit test of an incremental model fails the first build on an empty lake.** dbt first looks up the model's existing table ("Remote database error while fetching schema for incremental unit test model-under-test relation"). In the first end-to-end run on this branch, the unit tests errored and dbt skipped `dim_customer_scd2`, `fct_order_items` and their tests (110 checks passed, 3 failed). Fix: each unit test sets `overrides: macros: is_incremental: false` (the Gold models do not use `is_incremental`); with it, the first build passes (133 of 133).

Unit tests leave no table or namespace behind in Polaris (checked in `information_schema`: only `bronze`, `demo`, `gold`, `silver`).

Reporting these upstream is public communication and waits for the founder, together with the earlier dbt-oss findings (README, "Known limitations").

## Evidence

```text
$ sudo demo/dbt/tests/integration.sh   # MG_DBT_RUNTIME and MG_INGEST_SITE reused
# dbt test project mg-dbt-19718
ok - dbt parse succeeds offline, without warnings
ok - Playground stack starts and the lakehouse bootstrap completes (16 s)
ok - Bronze: days 1 to 5 loaded
ok - first build as mg_writer: 8 Silver and 6 Gold models, their tests and unit tests (Summary: 133 total | 133 success); returns created empty
ok - the 3 unit tests (SCD2 versions, version at order time, local dates and DST) pass
...  (the Silver and Gold comparisons after days 1 to 5, after day 7 before day 6, after days 6, 8 and 9: all ok)
ok - net amount received (sum of fct_payments.signed_amount) equals the ground truth 4938.55
ok - SCD2 fixture: C000001 has two versions, standard until 2026-03-31T12:00:00Z and gold (current) from then on
ok - SCD2 fixture: the lines of order O00000033 (scd2_before) resolve to the standard version
ok - SCD2 fixture: the lines of order O00000043 (scd2_after) resolve to the gold version
ok - a build with no new Bronze rows leaves every Silver and Gold row as it was
ok - --full-refresh is ignored: same rows, no temporary table left in either namespace
ok - dbt docs generate as mg_reader writes a static site (355 files)
ok - mg_reader cannot write: Polaris refuses its commit (403)
ok - dbt looks up only polaris and rustfs: no telemetry host, no CDN
ok - no connection attempt leaves the stack network
ok - no secret value in any output, dbt's files, the docs site or the stack's logs
# all checks passed
```

Also: shellcheck on `tests/integration.sh`; `pre-commit run --all-files` passes.

## Waiting on the founder

- Nothing new blocks this PR. Whether to report the dbt-oss findings upstream (public communication) is still open, now with the three unit-test findings.

## Next

Metric golden query (a proposed revenue definition and its golden total from the generator's ground truth), vendored dbt packages (none used: the check is that nothing is fetched), then preview stage 1 once its two open points are settled (see the [docs progress file](2026-12-12-dbt-docs.md)).
