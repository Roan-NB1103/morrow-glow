# dbt project: Silver and Gold

The demo's dbt project (ADR-0012 layout: `demo/dbt/`). It builds **Silver** from the Bronze tables of the dlt ingestion ([`../ingestion/`](../ingestion/)): typed, deduplicated, one row per key in its latest version, plus the history of customer versions. From Silver it builds **Gold**: dimensions (date, store, product, customer as SCD Type 2) and facts (order lines, payment events) with a documented grain and local dates in each store's time zone. dbt unit tests pin the SCD2 and time-zone edge cases with hand-written rows (see "Edge cases"). `scripts/docs.sh` generates dbt's static docs site. The metric golden query (`golden/`) computes the proposed revenue metrics from Gold with plain SQL, and its recorded result is the reference that the metric layer must reproduce (see "Metric golden query"). The project uses no dbt package; a check makes sure that any package added later is vendored and nothing is fetched at run time (see "Packages"). Publishing the docs in the branch preview is a later week-6 deliverable: **planned, not built**.

- dbt-oss 2.0.15 (dbt v2, Apache-2.0) with DuckDB 2.0.1 writes Iceberg tables through the Playground's Polaris catalog ([ADR-0013](../../docs/adr/0013-dbt-v2-with-duckdb-driver.md), proposed; measured in [`spikes/w6-dbt-version/`](../../spikes/w6-dbt-version/)).
- Every row is synthetic (D005).
- Tested end to end against the generator's ground truth (see "Tests").

## Usage

From the repository root, with the Playground running and Bronze loaded:

```sh
demo/dbt/scripts/install-runtime.sh          # once: dbt-oss, DuckDB library and extensions, checked against recorded hashes
deployments/compose/scripts/compose.sh up -d --wait && deployments/compose/scripts/compose.sh wait lakehouse-bootstrap
demo/ingestion/scripts/ingest.sh sync        # Bronze (see ../ingestion/README.md)
demo/dbt/scripts/dbt.sh build                # Silver and Gold, as mg_writer
demo/dbt/scripts/docs.sh data/local/dbt-docs  # the docs site, generated as mg_reader (see "Docs")
demo/dbt/scripts/dbt.sh --reader show --inline "select order_date_local, sum(line_amount) from lake.gold.fct_order_items where order_status <> 'cancelled' group by 1 order by 1"
demo/dbt/scripts/dbt.sh --reader show --output json --limit 1000 --inline "$(python3 demo/dbt/tests/check_metrics.py dump-sql)"   # the metric golden query
```

`scripts/dbt.sh` runs dbt in a container on the stack's internal network (`compose.dbt.yaml`), as `mg_writer` by default or as `mg_reader` with `--reader`. Its other arguments go to dbt.

## Files

| Path | Purpose |
|---|---|
| `dbt_project.yml` | Project `mg_retail`; every model is incremental (merge), ignores `--full-refresh`, and enforces its contract; Silver in the namespace `silver`, Gold in `gold` |
| `catalogs.yml` | The Polaris catalog, attached by dbt as the database `lake` |
| `profiles.yml.in` | Profile template; `scripts/entry.sh` fills in the secrets when the container starts |
| `macros/silver.sql` | The shared parts of the Silver models: which Bronze rows a run reads, and the latest row per key |
| `macros/gold.sql` | `local_date`: the date of a UTC timestamp in an IANA time zone |
| `macros/generate_schema_name.sql` | The configured schema is the Iceberg namespace as is (`silver`, `gold`) |
| `models/silver/_bronze_sources.yml` | The seven Bronze tables and their columns |
| `models/silver/_silver_models.yml` | Every Silver column with its type, descriptions and tests |
| `models/silver/*.sql` | One model per table |
| `models/gold/_gold_models.yml` | Every Gold column with its type, the grain of each table, descriptions and tests |
| `models/gold/*.sql` | Dimensions and facts |
| `models/gold/_gold_unit_tests.yml` | dbt unit tests: the SCD2 and time-zone edge cases with hand-written rows (see "Edge cases") |
| `golden/` | The metric golden query `revenue_metrics.sql` and its recorded results `demo.json` (demo data) and `small.json` (test data) (see "Metric golden query") |
| `data-tests/` | SQL tests of the SCD2 dimension (one current version, contiguous windows) |
| `packages.yml`, `vendor/` | Not present: the project uses no dbt package. Vendored packages would go here (see "Packages") |
| `runtime/` | `requirements.txt` (dbt-oss with hashes), DuckDB library and extension checksums, ADBC driver manifest |
| `compose.dbt.yaml` | The dbt client services `dbt` (mg_writer) and `dbt-reader` (mg_reader) |
| `scripts/` | `install-runtime.sh`, `dbt.sh`, `docs.sh`, and the container entry point `entry.sh` |
| `tests/` | `integration.sh` (end to end), `check_silver.py`, `check_gold.py` and `check_metrics.py` (its comparisons with the landing files and the golden results), `check_packages.py` (only vendored packages), `fixtures/mg_vendor_probe/` (a synthetic package for the vendoring test) |

## Silver

Seven tables in the namespace `silver`, one per Bronze table: `stores`, `products`, `customers`, `orders`, `order_items`, `payments`, `returns`. An eighth, `customer_versions`, keeps every version of every customer (one row per customer and `updated_at`, without names and e-mail addresses) for the SCD2 dimension in Gold.

| Rule | How |
|---|---|
| Types | Timestamps become `timestamptz` (UTC), money `decimal(18,2)`, dates `date`. Every column is declared in `_silver_models.yml` and the contract is enforced (see "Known limitations" for why) |
| Duplicates | Exact duplicate rows of Bronze become one row |
| Latest version | One row per key: the one with the latest `updated_at`. Ties (exact duplicates) are broken by provenance, so the result does not depend on read order |
| Late and out-of-order arrivals | A run reads every Bronze row loaded since the latest load that Silver already holds (dlt's load ID), not since the latest `updated_at`. A late order, or a batch loaded before an earlier one, is read by the next run. The rows Silver already holds for the same keys compete with the new ones, so an older version that arrives later never replaces a newer one |
| Missing Bronze tables | A Bronze table appears with the first batch that has rows for it (no returns in the first days). Until then the Silver table is created empty, with the columns declared in `_bronze_sources.yml` |
| Provenance | Each row keeps `_mg_batch_date`, `_mg_source_file`, `_mg_source_line` and `_dlt_load_id` of the Bronze row it comes from |
| Tests | `unique` and `not_null` on every key; `accepted_values` on statuses and categories; `relationships` from orders, lines, payments and returns to the tables they refer to |

Time zones: Silver keeps UTC. Local dates are computed in Gold.

### Incremental runs

Every Silver model is an `incremental` model with the `merge` strategy on its key:

- **First run:** reads all of Bronze and creates the table.
- **Later runs:** read the Bronze rows whose load ID is at least the highest load ID in Silver. The latest load is read again on purpose: a run with nothing new rewrites the same rows, so a repeated run changes nothing (checked by the test). A load whose rows all lose to newer versions is read again by later runs, which is harmless.
- dlt's load ID is the time of the load on the ingesting machine. A clock that goes backwards between loads could hide a load from the next run (see "Known limitations").

### Rebuilding a table

`mg_writer` can create and write tables but not rename or drop them (least privilege, [lakehouse bootstrap](../../deployments/compose/README.md)). Measured on 2026-12-12:

- dbt's full refresh (`--full-refresh`) creates `<model>__dbt_tmp`, then renames it over the old table. Polaris refuses the rename (`RENAME_TABLE`, 403). The old table stays, but the temporary table is left in the namespace, and every later run of that model fails: dbt first tries to drop the leftover, and Polaris refuses the drop (`DROP_TABLE_WITHOUT_PURGE`, 403).
- So the Silver models set `full_refresh: false`: dbt ignores `--full-refresh` for them and runs them incrementally. The test checks that no table is left behind.

A full rebuild of a Silver table is therefore an administrator's step: drop the table as `root` (Polaris management API, not scripted yet); the next run creates it again from all of Bronze. Whether the writer should get the drop privilege instead is the founder's decision 2 in ADR-0013.

## Gold

Six tables in the namespace `gold`, built from Silver. Each table's grain is in its description in `_gold_models.yml`.

| Table | Grain | Notes |
|---|---|---|
| `dim_date` | one row per calendar day | From the earliest to the latest local date of any order or payment; ISO week and weekday |
| `dim_store` | one row per store | With the IANA time zone in which its local dates are counted |
| `dim_product` | one row per product | Current attributes (SCD Type 1); the price at order time is on the order lines |
| `dim_customer_scd2` | one row per customer version | SCD Type 2: valid from `valid_from` (inclusive) to `valid_to` (exclusive, empty for the current version), `is_current`, `version_number`. Segment and city; no names or e-mail addresses |
| `fct_order_items` | one row per order line | The order's latest status; `order_date_local`, the order's date in its store's time zone (key to `dim_date`); `customer_version_id`, the customer version valid when the order was placed (key to `dim_customer_scd2`); price at order time; returned quantity and refund |
| `fct_payments` | one row per payment event | Payments at checkout and refunds; `signed_amount` is negative for refunds, so its sum is the net amount received; `paid_date_local` in the order's store time zone |

| Rule | How |
|---|---|
| Recomputed, then merged | Every Gold model computes its whole result from Silver on every run and merges it into the table on its key. A status change, a late-arriving order or a customer version that arrives after the orders it applies to updates every row it touches. Rows are never removed: no key of the demo data disappears, and `dim_date` only grows |
| Local dates | `local_date(ts, tz)` turns a UTC timestamp into the date in the store's time zone with DuckDB's `timezone()` (time zone data from ICU, built into the DuckDB library). The online store counts in UTC |
| SCD2 join | A fact gets the customer version whose window contains the order's `ordered_at` |
| Tests | `unique` and `not_null` on every key; `relationships` from the facts to every dimension; `accepted_values`; two SQL tests in `data-tests/`: each customer has exactly one current version, and a customer's windows follow each other without gap or overlap; three unit tests (see "Edge cases") |
| Data minimization | Names and e-mail addresses stay in Silver; Gold and `customer_versions` do not carry them |

Recomputing costs a full read of the Silver tables per run, which is fine at the demo's size (see "Known limitations").

### Edge cases

`models/gold/_gold_unit_tests.yml` holds three dbt unit tests. Each replaces the model's inputs with a few hand-written rows and compares the model's result with the expected rows, column by column. They run in every `dbt build`, before the model they test is built. When a unit test errored (measured once, see "Known limitations"), dbt skipped that model, the models built from it and their tests. All rows are synthetic, with customer IDs `C9xxxxx` and order IDs `U9xxxxxx` that the generator never produces.

| Unit test | Model | Case |
|---|---|---|
| `scd2_versions_from_unordered_history` | `dim_customer_scd2` | Three versions of one customer arrive out of order, two of them on the same day: they are numbered by `updated_at`, each window ends where the next starts, only the last is current. A customer with one version has one current version without end |
| `scd2_order_resolves_version_valid_at_order_time` | `fct_order_items` | Orders one second before a change, at the exact time of a change, inside a window, after the last change, and before the first version: the window includes its start and excludes its end, so they get the old version, the new version, the middle version, the current version and none |
| `local_order_date_follows_store_time_zone_and_dst` | `fct_order_items` | Tokyo (UTC+9): 14:59:59 UTC is the same day, 15:30 UTC the next day. London in 2026: 23:30 UTC on 28 March (winter time) is the same day, on 29 March (first day of British Summer Time) the next day; on 24 October (last day of summer time) the next day, on 25 October (winter time again) the same day. The online store counts in UTC |

What they catch (measured 2026-12-12 by changing a model and running `dbt build`, see the [progress file](../../docs/progress/2026-12-12-scd2-fixture.md)):

- the window's start made exclusive (`>` instead of `>=`): the second unit test fails;
- local dates computed in UTC instead of the store's time zone: the third fails;
- `valid_to` taken from the previous version instead of the next: **no unit test fails**: dbt-oss 2.0.15 does not compare this `timestamptz` column (see "Known limitations"). Both SQL tests in `data-tests/` fail, and `tests/check_gold.py` compares every column, so this mistake is still caught.

## Metric golden query

`golden/revenue_metrics.sql` computes the revenue metrics from `gold.fct_order_items` with plain SQL, independent of any metric layer. Its result for a fixed configuration of the generator is recorded in `golden/`. The metric definitions in MetricFlow (planned for week 9) and the UI must reproduce it: that is the project's "golden total" (GRAND_DESIGN.md §5, metric acceptance).

**Proposed definitions** (the founder's decision is pending, see the [progress file](../../docs/progress/2026-12-12-metric-golden-query.md)):

| Metric | Definition |
|---|---|
| counted orders | orders whose latest status is not `cancelled` (`placed`, `shipped`, `delivered`) |
| `gross_revenue` | sum of `line_amount` of the counted orders' lines |
| `returned_amount` | sum of `refund_amount` of those lines (returns) |
| `total_revenue` | `gross_revenue - returned_amount` |
| `order_count` | number of counted orders |
| `average_order_value` | `total_revenue / order_count`, rounded half up to cents (exact: computed in whole cents, because dividing a decimal in DuckDB gives a double) |

- One row per currency and order date in the store's time zone (`grain` `day`), and one total per currency (`grain` `total`). The demo has one currency (USD).
- Amounts belong to the order's local date, also when a return or a cancellation arrives later: the figures of recent days change as later batches arrive.

**Golden results** (computed by `tests/check_metrics.py` from the landing files, not from the SQL):

| File | Data | Days | total_revenue | order_count | average_order_value |
|---|---|---|---|---|---|
| `golden/demo.json` | `demo/generator/generator.toml`, every batch | 30 local dates | 664504.38 | 4393 | 151.26 |
| `golden/small.json` | `demo/generator/tests/small.toml` (the test data), every batch | 10 local dates | 4938.55 | 80 | 61.73 |

Why `total_revenue` can be checked against the generator: each order is paid in full at checkout, a cancellation refunds the whole order and a return refunds the returned quantity at the order's price. So the revenue of the orders not cancelled, net of returns, equals the net amount received (payments minus refunds) in the generator's ground truth, and `order_count` equals its orders not cancelled. Both golden files satisfy this.

**Checks:**

- `integration.sh` runs the golden query on Gold as `mg_reader` after all nine days of the test data are loaded and compares its result with `golden/small.json`. It also recomputes that file from the landing files and compares the total with the ground truth.
- pre-commit (`dbt metric golden results`) regenerates the data of both configurations and checks that both golden files are current whenever the generator, `golden/` or the checkers change. A change of the generator's output therefore needs a new golden file in the same commit (the hook prints the two commands).
- Checked by hand once, not automatically: the demo data through the whole pipeline. On 2026-12-12 its 28 batches were loaded into Bronze (61 s) and built (130 of 130 nodes, 11 s), and the golden query returned `golden/demo.json` exactly ([progress file](../../docs/progress/2026-12-12-metric-golden-query.md)).

## Docs

`scripts/docs.sh OUT_DIR` runs `dbt docs generate` as `mg_reader` and copies the site to `OUT_DIR` (a new directory). dbt-oss 2.0.15 compiles the project (which needs the catalog: the Bronze macros look tables up) and writes a self-contained static site, about 13 MB:

- `index.html` and `assets/` (the docs application);
- `info_schema/v1/*.parquet`: the project's metadata (models, sources, tests, columns with their declared types and descriptions, lineage edges, the compiled SQL), which the page queries in the browser.

Generating as `mg_reader` means compiling cannot write anything. The test checks that the site describes all 14 models, 7 sources and 116 tests, that every model has a description, every Gold model its grain and every column its type, and that no secret value is in it.

View it on loopback only, for example `python3 -m http.server --bind 127.0.0.1 --directory data/local/dbt-docs 8080`.

**What the page loads (measured 2026-12-12, by reading the generated site):**

- **DuckDB-WASM 1.32.0 from `cdn.jsdelivr.net`.** The page queries its Parquet metadata with DuckDB-WASM, which it imports at view time from jsDelivr's generated ES module (`https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@1.32.0/+esm`, then the `.wasm` file and a worker). The site never bundles it. So viewing the docs runs third-party code from that CDN in the page, and the browser contacts jsDelivr. `dbt docs generate --duckdb-cdn-base URL` points it elsewhere, but serving it ourselves needs a bundled ES module of `@duckdb/duckdb-wasm` and its dependencies and an absolute URL (the worker is started from a `blob:` URL), so it is more than copying files. Which way the preview goes is the founder's decision (see the progress file).
- **dbt Labs telemetry:** the page has a client for `p.vx.dbt.com`, used only when its embedded configuration says `telemetry.enabled: true`. With `DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false` (set in `compose.dbt.yaml`) it says `false`; the test checks it. Not yet observed in a browser.
- Links (not requests) to `getdbt.com`, `docs.getdbt.com` and `state.dbt.com` in the page's buttons.

Not verified here: that the page renders. This environment cannot reach jsDelivr, so the page cannot load DuckDB-WASM; rendering is checked when the docs are published in the preview (planned).

## Packages

The project uses **no dbt package** (no `packages.yml`). This section says why a package may only be vendored, and how.

**What dbt-oss 2.0.15 does with packages** (measured 2026-12-12 with no network, `docker run --network none`):

- It installs the packages listed in `packages.yml` **by itself before other commands**, not only on `dbt deps`: measured with `parse`, `compile` and `build` ("Auto installing dependencies while running `dbt build`"). It reads `dependencies.yml` the same way.
- A package from dbt's package hub is therefore fetched at run time: offline, `parse` fails trying `https://hub.getdbt.com/api/v1/index.json`. Git and tarball packages name a URL to download from (not measured here).
- A local package (`- local: <path>`) installs offline into the project's `dbt_packages/`, and its macros compile.
- Without packages, `dbt deps` does nothing and needs no network.

In the Playground the dbt container has no route out, so a fetch would fail rather than download; run elsewhere, it would download code at every run. So:

**Rule** (checked by `tests/check_packages.py`, in pre-commit and in the end-to-end test):

- `packages.yml` may list only vendored local packages, `- local: vendor/<name>`; no hub, git, tarball or private packages, no versions to resolve;
- no `dependencies.yml`, no `packages:` in `dbt_project.yml`;
- each vendored package has its `dbt_project.yml` and a license file, and each directory in `vendor/` is listed.

**Vendoring a package** (not done yet; adding a dependency is reviewed by the founder, AGENTS.md "Operating contract" 2):

1. Check the package's license, version, supported adapters and security notices, and record it in the [dependency inventory](../../docs/dependencies/inventory.toml) (source URL, release tag and commit, license).
2. Copy that release's files, with its license, unchanged into `vendor/<name>/`. The repository's history then records exactly what is used.
3. Add `- local: vendor/<name>` to `packages.yml`.
4. Run `pre-commit run --all-files` and `tests/integration.sh`.

`scripts/entry.sh` copies `packages.yml` and `vendor/` into the container's copy of the project when they exist; dbt then installs the vendored packages there before each command, without network (it also writes a `package-lock.yml` there, not in the repository). The end-to-end test checks this path with the synthetic package `tests/fixtures/mg_vendor_probe` in a copy of the project.

## Security

- **Nothing downloaded at run time:** dbt-oss and its packages, DuckDB's library (dbt's driver, through the ADBC manifest in `runtime/adbc/`) and the extensions are installed on the host by `scripts/install-runtime.sh` and checked against the hashes in `runtime/`; the container mounts them read-only. dbt packages may only be vendored (see "Packages").
- **No route out:** the container runs on the stack's internal network only. Without the driver manifest dbt would download a driver from the dbt Labs CDN; with it, it does not (measured in the spike).
- **Telemetry off:** `DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false` and `DO_NOT_TRACK=1` (only the first works in 2.0.15, [telemetry inventory](../../docs/security/telemetry-inventory.md) F6). The test checks the writer's DNS lookups.
- **Secrets from files:** `scripts/entry.sh` writes the profile from the Compose secret files into a directory only the container user can read; no secret passes through an environment variable or an argument list (ADR-0006). The test checks outputs, dbt's files and the stack's logs for secret values.
- **Least privilege:** builds run as `mg_writer`, reads as `mg_reader`, which cannot write (checked). The container drops all capabilities and runs as uid 10020.
- dbt SQL and Jinja are code: whoever changes a model can run SQL in the dbt container with the writer's rights (ADR-0012).

## Tests

```sh
sudo demo/dbt/tests/integration.sh     # root only for the packet capture
```

Before the stack starts, `integration.sh` parses the project with no network, checks that it lists no package that dbt would fetch, and installs the synthetic vendored package `tests/fixtures/mg_vendor_probe` with no network through `scripts/entry.sh` in a copy of the project. Then it starts a throwaway Playground project, loads the small generator configuration's batches into Bronze with the ingestion, and builds Silver and Gold in three steps:

1. Days 1 to 5 are loaded. The first build runs the three unit tests and creates the eight Silver and six Gold tables (`returns` empty). The test checks that all three unit tests passed.
2. Day 7 is loaded before day 6, and dbt runs. (Only `run`: until day 6 is loaded, some rows of day 7 refer to customers that Bronze does not hold yet, which the `relationships` tests would report; their order lines have no customer version in Gold until then.)
3. Days 6, 8 and 9 are loaded and dbt builds again; the metric golden query must return `golden/small.json` (see "Metric golden query"). Another build with nothing new must leave every row as it was, and `--full-refresh` must be ignored without leaving a table behind. Then `scripts/docs.sh` generates the docs site as `mg_reader` (see "Docs" for its checks).

After each step it reads Silver as `mg_reader` and compares it with what the landing files say Silver must hold: for each key, the latest row among the loaded batches, all columns and provenance equal (`tests/check_silver.py`, which reads the files directly, independently of the models). It compares Gold the same way (`tests/check_gold.py`): every customer version and its window, the dimensions, and every fact with its local date (computed with Python's `zoneinfo`), customer version, status and returns. When every batch up to the latest is loaded, it also compares with the generator's ground truth: row counts per table, latest order statuses, late arrivals, payment and refund totals and the net amount in Gold, the price-change fixture (lines carry the price at order time) and the SCD2 fixture (two versions with the change time as boundary; the fixture order placed before the change resolves to the old segment, the one after it to the new one). It also checks that some order lines fall on another local date than their UTC date, so the time zone case is exercised. It also checks the column types, that `mg_reader` cannot write, that the writer looks up only `polaris` and `rustfs` and connects nowhere else (with root), and that no secret value appears anywhere.

Last run: 2026-12-13, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root, after `main` with the metric golden query (#44) was brought into this branch: 140 checks, all passed, including the package checks, the three unit tests and the metric golden query, with an installed runtime reused (`MG_DBT_RUNTIME`). Before: 136 checks with the package checks and the unit tests, a run that installed the runtime itself (one check more than with a reused runtime); 137 with the golden query and a reused runtime ([progress file](../../docs/progress/2026-12-12-metric-golden-query.md)); 134 with the package checks and a reused runtime ([progress file](../../docs/progress/2026-12-12-dbt-packages-vendored.md)); 133 with the unit tests ([progress file](../../docs/progress/2026-12-12-scd2-fixture.md)); 132 with the docs site ([docs progress file](../../docs/progress/2026-12-12-dbt-docs.md)); 129 before the docs checks ([Gold progress file](../../docs/progress/2026-12-12-dbt-gold.md)). Silver alone: 72 checks on 2026-12-12 ([progress file](../../docs/progress/2026-12-12-dbt-silver.md)).

## Known limitations

- **dbt-oss 2.0.15 column types.** Without an enforced contract, dbt creates an Iceberg table from its own reading of the query's column types and gets them wrong: `decimal(18,2)` becomes `float8` (money as a floating-point number), `timestamptz` becomes `timestamp without time zone`, and `bigint` becomes `integer`. Measured on 2026-12-12 with a probe model (the generated `CREATE TABLE` in dbt's debug log). With an enforced contract, dbt uses the declared types. Every Silver model therefore declares every column. Reporting this upstream is public communication and waits for the founder.
- **Schema changes.** With enforced contracts dbt requires `on_schema_change` to be `fail` or `append_new_columns`. `fail` stops every incremental run of dbt-oss 2.0.15: it reads the new rows' types through the same wrong mapping and reports type changes that did not happen (measured 2026-12-12). The models use `append_new_columns`: a newly declared column is added to the table; a changed type is not applied (that needs an administrator's rebuild).
- **Full refresh** is ignored (see "Rebuilding a table").
- **Gold is recomputed in full on every run** and merged: each run reads all of Silver and rewrites every Gold row (a new Iceberg snapshot per table, same values when nothing changed). Fine for the demo's size; an incremental Gold (only the keys touched since the last run, including the facts of customers with a late version) is possible later.
- **dbt-oss 2.0.15 unit tests** (measured 2026-12-12):
  - Fixture rows written as YAML are refused for `timestamptz` columns: dbt reads the Iceberg type as a struct ("Only primitive types like numeric, temporal and varchar are supported for unit_testing"). The unit tests write their rows as SQL (`format: sql`), so every expected row lists every column.
  - `timestamptz` columns are not compared: a wrong `valid_to` passed the unit test. dbt reads every `timestamptz` column of these tables as a struct and leaves all of them out of the sort order of its comparison query, so `valid_from`, `ordered_at` and `order_updated_at` are most likely not compared either (not measured one by one). The SQL tests and `tests/check_gold.py` cover them (see "Edge cases").
  - A unit test of an incremental model first looks up the model's existing table, so the first build on an empty lake failed: the unit tests errored, and dbt skipped `dim_customer_scd2`, `fct_order_items` and their tests. Each unit test sets `is_incremental` to false (the Gold models do not use it); with that, the first build passes.
  - Reporting these upstream is public communication and waits for the founder.
- **Gold never removes rows.** Merging cannot delete a key that is no longer in the result. No key of the demo data disappears; a source that deletes would need it.
- **One dbt run at a time.** Two concurrent runs of a model can merge the same rows twice. Runs launched through Dagster wait in its run queue and run one at a time ([`../dagster/README.md`](../dagster/README.md), "Runs, failures and retries"); dbt run directly with `scripts/dbt.sh` does not go through that queue.
- **Watermark clock.** The incremental watermark is dlt's load ID, the time of the load. A clock that goes backwards between loads could hide a load from Silver until it is rebuilt.
- **Root S3 keys.** The container uses RustFS's own keys, as Polaris and the ingestion do (Playground known limitation).
- **Docs page and its CDN.** The docs page loads DuckDB-WASM from jsDelivr when viewed (see "Docs"); its rendering is not verified yet.
- **Platforms.** Tested on linux/amd64. The same client passed the spike on linux/arm64 under QEMU emulation; this project was not run on arm64.

## Dependencies and licenses

dbt-oss 2.0.15 (Apache-2.0) and its Python dependencies mashumaro (Apache-2.0), msgpack (Apache-2.0) and typing-extensions (PSF-2.0); DuckDB 2.0.1 library and extensions (MIT). Details and SBOM notes in ADR-0013 and the [inventory](../../docs/dependencies/inventory.toml). Nothing is redistributed: each user downloads them from PyPI, GitHub releases and `extensions.duckdb.org`.
