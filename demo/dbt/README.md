# dbt project: Silver

The demo's dbt project (ADR-0012 layout: `demo/dbt/`). It builds **Silver** from the Bronze tables of the dlt ingestion ([`../ingestion/`](../ingestion/)): typed, deduplicated, one row per key in its latest version. Gold facts and dimensions, the SCD2 history, the metric golden query and dbt docs are later week-6 deliverables: **planned, not built**.

- dbt-oss 2.0.15 (dbt v2, Apache-2.0) with DuckDB 2.0.1 writes Iceberg tables through the Playground's Polaris catalog ([ADR-0013](../../docs/adr/0013-dbt-v2-with-duckdb-driver.md), proposed; measured in [`spikes/w6-dbt-version/`](../../spikes/w6-dbt-version/)).
- Every row is synthetic (D005).
- Tested end to end against the generator's ground truth (see "Tests").

## Usage

From the repository root, with the Playground running and Bronze loaded:

```sh
demo/dbt/scripts/install-runtime.sh          # once: dbt-oss, DuckDB library and extensions, checked against recorded hashes
deployments/compose/scripts/compose.sh up -d --wait && deployments/compose/scripts/compose.sh wait lakehouse-bootstrap
demo/ingestion/scripts/ingest.sh sync        # Bronze (see ../ingestion/README.md)
demo/dbt/scripts/dbt.sh build                # Silver, as mg_writer
demo/dbt/scripts/dbt.sh --reader show --inline "select status, count(*) from lake.silver.orders group by status"
```

`scripts/dbt.sh` runs dbt in a container on the stack's internal network (`compose.dbt.yaml`), as `mg_writer` by default or as `mg_reader` with `--reader`. Its other arguments go to dbt.

## Files

| Path | Purpose |
|---|---|
| `dbt_project.yml` | Project `mg_retail`; Silver models are incremental (merge), ignore `--full-refresh`, and enforce their contracts |
| `catalogs.yml` | The Polaris catalog, attached by dbt as the database `lake` |
| `profiles.yml.in` | Profile template; `scripts/entry.sh` fills in the secrets when the container starts |
| `macros/silver.sql` | The shared parts of the Silver models: which Bronze rows a run reads, and the latest row per key |
| `macros/generate_schema_name.sql` | The configured schema is the Iceberg namespace as is (`silver`) |
| `models/silver/_bronze_sources.yml` | The seven Bronze tables and their columns |
| `models/silver/_silver_models.yml` | Every Silver column with its type, descriptions and tests |
| `models/silver/*.sql` | One model per table |
| `runtime/` | `requirements.txt` (dbt-oss with hashes), DuckDB library and extension checksums, ADBC driver manifest |
| `compose.dbt.yaml` | The dbt client services `dbt` (mg_writer) and `dbt-reader` (mg_reader) |
| `scripts/` | `install-runtime.sh`, `dbt.sh`, and the container entry point `entry.sh` |
| `tests/` | `integration.sh` (end to end) and `check_silver.py` (its comparison with the landing files) |

## Silver

Seven tables in the namespace `silver`, one per Bronze table: `stores`, `products`, `customers`, `orders`, `order_items`, `payments`, `returns`.

| Rule | How |
|---|---|
| Types | Timestamps become `timestamptz` (UTC), money `decimal(18,2)`, dates `date`. Every column is declared in `_silver_models.yml` and the contract is enforced (see "Known limitations" for why) |
| Duplicates | Exact duplicate rows of Bronze become one row |
| Latest version | One row per key: the one with the latest `updated_at`. Ties (exact duplicates) are broken by provenance, so the result does not depend on read order |
| Late and out-of-order arrivals | A run reads every Bronze row loaded since the latest load that Silver already holds (dlt's load ID), not since the latest `updated_at`. A late order, or a batch loaded before an earlier one, is read by the next run. The rows Silver already holds for the same keys compete with the new ones, so an older version that arrives later never replaces a newer one |
| Missing Bronze tables | A Bronze table appears with the first batch that has rows for it (no returns in the first days). Until then the Silver table is created empty, with the columns declared in `_bronze_sources.yml` |
| Provenance | Each row keeps `_mg_batch_date`, `_mg_source_file`, `_mg_source_line` and `_dlt_load_id` of the Bronze row it comes from |
| Tests | `unique` and `not_null` on every key; `accepted_values` on statuses and categories; `relationships` from orders, lines, payments and returns to the tables they refer to |

Time zones: Silver keeps UTC. Local dates, which need the store's IANA time zone (an order's local date can differ from its UTC date), are planned for Gold.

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

## Security

- **Nothing downloaded at run time:** dbt-oss and its packages, DuckDB's library (dbt's driver, through the ADBC manifest in `runtime/adbc/`) and the extensions are installed on the host by `scripts/install-runtime.sh` and checked against the hashes in `runtime/`; the container mounts them read-only.
- **No route out:** the container runs on the stack's internal network only. Without the driver manifest dbt would download a driver from the dbt Labs CDN; with it, it does not (measured in the spike).
- **Telemetry off:** `DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false` and `DO_NOT_TRACK=1` (only the first works in 2.0.15, [telemetry inventory](../../docs/security/telemetry-inventory.md) F6). The test checks the writer's DNS lookups.
- **Secrets from files:** `scripts/entry.sh` writes the profile from the Compose secret files into a directory only the container user can read; no secret passes through an environment variable or an argument list (ADR-0006). The test checks outputs, dbt's files and the stack's logs for secret values.
- **Least privilege:** builds run as `mg_writer`, reads as `mg_reader`, which cannot write (checked). The container drops all capabilities and runs as uid 10020.
- dbt SQL and Jinja are code: whoever changes a model can run SQL in the dbt container with the writer's rights (ADR-0012).

## Tests

```sh
sudo demo/dbt/tests/integration.sh     # root only for the packet capture
```

`integration.sh` starts a throwaway Playground project, loads the small generator configuration's batches into Bronze with the ingestion, and builds Silver in three steps:

1. Days 1 to 5 are loaded. The first build creates the seven tables (`returns` empty).
2. Day 7 is loaded before day 6, and dbt runs. (Only `run`: until day 6 is loaded, some rows of day 7 refer to customers that Bronze does not hold yet, which the `relationships` tests would report.)
3. Days 6, 8 and 9 are loaded and dbt builds again. Another build with nothing new must leave every row as it was, and `--full-refresh` must be ignored without leaving a table behind.

After each step it reads Silver as `mg_reader` and compares it with what the landing files say Silver must hold: for each key, the latest row among the loaded batches, all columns and provenance equal (`tests/check_silver.py`, which reads the files directly, independently of the models). When every batch up to the latest is loaded, it also compares with the generator's ground truth: row counts per table, latest order statuses, late arrivals, payment and refund totals, and the price-change and SCD2 fixtures (latest state). It also checks the column types, that `mg_reader` cannot write, that the writer looks up only `polaris` and `rustfs` and connects nowhere else (with root), and that no secret value appears anywhere.

Last run: 2026-12-12, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root: 72 checks, all passed (output in the [progress file](../../docs/progress/2026-12-12-dbt-silver.md)).

## Known limitations

- **dbt-oss 2.0.15 column types.** Without an enforced contract, dbt creates an Iceberg table from its own reading of the query's column types and gets them wrong: `decimal(18,2)` becomes `float8` (money as a floating-point number), `timestamptz` becomes `timestamp without time zone`, and `bigint` becomes `integer`. Measured on 2026-12-12 with a probe model (the generated `CREATE TABLE` in dbt's debug log). With an enforced contract, dbt uses the declared types. Every Silver model therefore declares every column. Reporting this upstream is public communication and waits for the founder.
- **Schema changes.** With enforced contracts dbt requires `on_schema_change` to be `fail` or `append_new_columns`. `fail` stops every incremental run of dbt-oss 2.0.15: it reads the new rows' types through the same wrong mapping and reports type changes that did not happen (measured 2026-12-12). The models use `append_new_columns`: a newly declared column is added to the table; a changed type is not applied (that needs an administrator's rebuild).
- **Full refresh** is ignored (see "Rebuilding a table").
- **One dbt run at a time.** Two concurrent runs of a model can merge the same rows twice.
- **Watermark clock.** The incremental watermark is dlt's load ID, the time of the load. A clock that goes backwards between loads could hide a load from Silver until it is rebuilt.
- **Root S3 keys.** The container uses RustFS's own keys, as Polaris and the ingestion do (Playground known limitation).
- **Platforms.** Tested on linux/amd64. The same client passed the spike on linux/arm64 under QEMU emulation; this project was not run on arm64.

## Dependencies and licenses

dbt-oss 2.0.15 (Apache-2.0) and its Python dependencies mashumaro (Apache-2.0), msgpack (Apache-2.0) and typing-extensions (PSF-2.0); DuckDB 2.0.1 library and extensions (MIT). Details and SBOM notes in ADR-0013 and the [inventory](../../docs/dependencies/inventory.toml). Nothing is redistributed: each user downloads them from PyPI, GitHub releases and `extensions.duckdb.org`.
