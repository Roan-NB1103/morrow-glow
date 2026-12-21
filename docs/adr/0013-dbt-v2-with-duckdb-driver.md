# ADR-0013: dbt v2 (dbt-oss) with DuckDB's own driver for Silver and Gold

- Status: Proposed; decisions taken. On 2026-12-13, in the agent session, the founder accepted decision 1 (points 1–6) and chose option (a) for decision 2: `mg_writer` keeps no drop privilege, models stay incremental, and a rebuild is a manual step by the catalog administrator. The record becomes Accepted when validation item 2 passes on arm64 hardware.
- Date: 2026-12-12
- Deciders: founder
- Related: roadmap week 6, first item ("dbt version check"); founder decision 2026-12-11 (dbt OSS v2 first, dbt Core 1.x with dbt-duckdb as fallback); ADR-0006 (Iceberg writers: DuckDB writes Silver/Gold through dbt); ADR-0012 (GUI-editable pipeline definitions, approval flow with time-limited elevation); spike `spikes/w6-dbt-version/`; `docs/security/telemetry-inventory.md`; threat TM-E6 (no read-only storage identity yet)

## Context

M2 builds Silver and Gold tables from Bronze with dbt, writing Iceberg tables through the Polaris catalog with DuckDB (ADR-0006). The founder decided on 2026-12-11 to try dbt OSS v2 first, with dbt Core 1.x and dbt-duckdb as the fallback, and named four things to check: Polaris write, an offline driver, telemetry off, and arm64.

Upstream facts (read 2026-12-11 and 2026-12-12):

- dbt 2.0 was released on 2026-09-14 on the Rust engine formerly called Fusion. It comes in two distributions from the same repository (github.com/dbt-labs/dbt): `dbt`, under a proprietary licence, which `pip install dbt` installs by default, and `dbt-oss`, under Apache-2.0. Static analysis, the language server and `dbt lint` are in the proprietary distribution only. Sources: <https://duckdb.org/2026/09/22/dbt-fusion.html>, <https://docs.getdbt.com/docs/dbt/about-dbt-install>.
- dbt v2 does not bundle database drivers. It downloads an ADBC driver from `https://public.cdn.getdbt.com` on first use, with checksums built into the binary. The CDN's DuckDB driver cannot load DuckDB extensions; to use extensions, a system-installed DuckDB driver is needed, and dbt v2 looks for one first. Sources: <https://docs.getdbt.com/docs/local/dbt-networking-requirements>, <https://docs.getdbt.com/docs/local/connect-data-platform/duckdb-setup>.
- Telemetry goes to `https://p.vx.dbt.com` and is on by default. The documented switches are `DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false` and `DO_NOT_TRACK=1`. Source: <https://docs.getdbt.com/reference/global-configs/usage-stats>.
- Iceberg REST catalogs are configured in `catalogs.yml` with the `use_catalogs_v2` flag; dbt generates the DuckDB `ATTACH`. Iceberg tables are supported for the `table` and `incremental` materializations. Source: <https://docs.getdbt.com/docs/build/iceberg/adapters/duckdb-iceberg-support>.

Constraints: no runtime downloads (DuckDB extensions pre-fetched and checksummed), no telemetry, secrets from files and never from environment variables or the command line (ADR-0006), least-privilege catalog principals (`mg_writer` cannot drop tables, `mg_reader` cannot write), clients only on the Compose internal network.

## Decision (proposed)

1. **dbt-oss 2.0.15**, the Apache-2.0 distribution of dbt v2, installed from the wheels of the GitHub release `v2.0.15` with hashes. The proprietary distribution is neither installed nor required; `dbt login`, `dbt lint` and `dbt system upgrade-distribution` are not used.
2. **DuckDB's own shared library as dbt's DuckDB driver**: `libduckdb.so` from the DuckDB GitHub release of the platform's DuckDB version (2.0.1 today), checksummed, registered with an ADBC driver manifest in `/etc/adbc/drivers/duckdb.toml`. dbt then never contacts the dbt Labs CDN, the DuckDB version is the platform's own, and the extensions (`iceberg`, `httpfs`, `avro`) load from checked files mounted read-only at DuckDB's default extension directory.
3. **Telemetry off with `DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false`**, plus `DO_NOT_TRACK=1`. The first is the one that works in dbt-oss 2.0.15 (measured); the second alone does not, contrary to the documentation. Every upgrade re-runs the measurement.
4. **Silver and Gold models use `incremental` materializations** (`append`, or `merge` on a unique key), which work with the writer's present grants. A `table` model, or `--full-refresh`, replaces the table by dropping it, which `mg_writer` may not do. Whether and how to allow that is decision 2 below.
   - **Comparison with vendor practice (2026-12-20).** dbt's usual way to rebuild a model is a `table` materialization, and on Iceberg the dbt adapters of Spark and Trino use `CREATE OR REPLACE TABLE`, which replaces the contents in one commit and keeps the table's UUID and snapshot history. DuckDB 2.0.1's `iceberg` extension supports `CREATE/DROP TABLE`, `INSERT`, `UPDATE`, `DELETE`, `MERGE INTO` and `ALTER TABLE` on a REST catalog, but not `CREATE OR REPLACE` (its documentation, "Writing to Iceberg"). dbt's fallback, a temporary table renamed over the old one, would give the table a new UUID on every run, so ADR-0007's key and the snapshot history would break. The incremental models keep what vendors keep (same table, history continued); what they lose is the removal of rows that left the result, which `dim_customer_scd2` gets with `delete+insert`. Kept until the writer offers an atomic replace.
   - Measured with the Silver models (2026-12-12, `demo/dbt/`): `--full-refresh` on an incremental model creates `<model>__dbt_tmp` and then renames it over the table. Polaris refuses the rename (`RENAME_TABLE`, 403), the old table stays, but the temporary table is left in the namespace, and every later run of that model fails because dbt first tries to drop it (`DROP_TABLE_WITHOUT_PURGE`, 403). The models therefore set `full_refresh: false`, so dbt ignores the flag for them.
6. **Every model enforces a contract with every column's type.** Without one, dbt-oss 2.0.15 creates an Iceberg table from its own mapping of the query's Arrow types and gets them wrong: `decimal(18,2)` becomes `float8`, `timestamptz` becomes `timestamp without time zone`, `bigint` becomes `integer` (measured 2026-12-12 with a probe model; the `CREATE TABLE` is in dbt's debug log). With an enforced contract it uses the declared types. dbt then requires `on_schema_change` to be `fail` or `append_new_columns` for incremental models. `fail` stops every incremental run, because dbt reads the new rows' types through the same wrong mapping and reports type changes that did not happen; the demo uses `append_new_columns`, which only adds newly declared columns. Reporting the type mapping upstream is public communication and waits for the founder.
5. **dbt Core 1.x with dbt-duckdb is not needed.** Both stay in the inventory as candidates (fallback), unpinned.

Decisions for the founder:

- Decision 1 (technical): accept points 1–6, in particular the use of DuckDB's own library instead of dbt's CDN driver.
- Decision 2 (security, privilege change): how tables get rebuilt. Options:
  - (a) **Recommended for now:** keep `mg_writer` without the drop privilege. Models are incremental; a rebuild is a manual step by the catalog administrator.
  - (b) Give the writer role `TABLE_DROP`. Simple, but any writer job could then drop any table in the catalog.
  - (c) A separate rebuild principal with `TABLE_DROP`, used only by explicit full-refresh runs. It fits ADR-0012's approval flow with time-limited elevation, once that exists.

## Upstream verification

| Item | Value | Evidence (command, URL, date) |
|---|---|---|
| Version | dbt-oss 2.0.15, released 2026-12-03. Wheels: manylinux_2_28 x86_64 `sha256:2897d597…7274`, aarch64 `sha256:f59160d6…c278` | PyPI JSON API and the sdist's `assets.json`; GitHub release page `dbt-labs/dbt` v2.0.15 shows the same digests; x86_64 wheel downloaded and checked (2026-12-11). Pinned in `spikes/w6-dbt-version/requirements.txt` |
| License (SPDX) | Apache-2.0 | PyPI `license_expression` for dbt-oss 2.0.15. The wheel's CycloneDX SBOM (`dbt_oss-2.0.15.dist-info/sboms/dbt-sa-python.cyclonedx.json`, 807 components) lists permissive or OSI licenses only: MPL-2.0 (4 components, file-level copyleft), dual licenses with a permissive option (`MIT OR LGPL-3.0-or-later`, `Apache-2.0 OR GPL-2.0-only`), `stringmetrics` 2.2.2 listed as unknown but carrying the Apache-2.0 text (crate archive read 2026-12-11), and two without a licence field (`ruff_text_size` from the astral-sh/ruff repository, and `minijinja-typecheck-builtins`, a dbt crate). Nothing is redistributed: users install from upstream |
| DuckDB driver | DuckDB 2.0.1 `duckdb-shared-libs-linux-amd64.tar.gz` `sha256:e2550261…769e`, linux-arm64 `sha256:811e8b4d…8593`; MIT (DuckDB entry in the inventory). ADBC entry point `duckdb_adbc_init` | GitHub release `duckdb/duckdb` v2.0.1 (digests on the release page); `nm -D` on `libduckdb.so` (2026-12-11) |
| Telemetry / phone-home defaults | On by default, to `p.vx.dbt.com`. Off with `DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false`; `DO_NOT_TRACK=1` alone is not enough in 2.0.15 | Measured with `spikes/w6-dbt-version/run.sh` on 2026-12-12 (DNS lookups and connection attempts in the dbt container's network namespace; positive control with both switches unset) |
| Other hosts in the binary | `public.cdn.getdbt.com` (drivers), `state.dbt.com`, `hub.getdbt.com` (package hub, used by `dbt deps`), `cloud.getdbt.com`, `api.github.com` and others appear as strings in `dbt/_core.abi3.so` | `strings` (2026-12-11). With the commands used (`debug`, `build`, `run`, `show`) and the switches set, only `polaris` and `rustfs` are looked up (measured). `dbt deps` is not used. dbt also installs listed packages by itself before `parse`, `compile` and `build` (measured 2026-12-12), so the project may list only vendored local packages, checked by `demo/dbt/tests/check_packages.py` (`demo/dbt/README.md`, "Packages") |
| Default credentials / bindings | None: dbt is a command-line client with no listener | — |
| Security notices | None found | GitHub Advisory Database, reviewed advisories for `dbt-oss`, `dbt` and `dbt-core@2.0.15` (pip) and `dbt` (rust), 2026-12-12 |
| Supported engines / arm64 | DuckDB adapter built in; Iceberg for `table` and `incremental`. Release wheels for Linux x86_64 and aarch64, macOS and Windows | GitHub release assets (2026-12-11); arm64 run: see the validation plan |

## Consequences

Positive:

- The transformation layer is open source end to end, with no account, no login and no call home.
- One DuckDB version for the whole platform (query engine, writer, dbt), upgraded in one place.
- Least privilege holds: the writer cannot drop tables and the reader cannot write (both measured against Polaris).

Negative and harder:

- dbt v2 is tested by dbt Labs with its own DuckDB build. With DuckDB's library, compatibility is ours to check, on every upgrade of either.
- The ADBC driver manifest and the default extension directory are details that upstream may change.
- Without the drop and rename privileges, full rebuilds need an administrator step (decision 2), and `--full-refresh` must stay off for every model: a refused full refresh blocks the model until an administrator removes the temporary table.
- Every model declares the type of every column (point 6): more YAML, but the table shapes are explicit, which ADR-0012's GUI forms can use.
- dbt's own data files: dbt creates `target/` and `logs/` world-writable under the container's default umask; the client sets `umask 077`.
- dbt v2 has a gap list against dbt-duckdb 1.x (upstream issue dbt-labs/dbt#14393) and may reject some DuckDB-specific SQL in static analysis. The Silver models use `union all by name`, `select * exclude` and window functions without trouble (dbt-oss has no static analysis); the Gold models will show the rest.

Known limitations of the spike: synthetic rows only; the clients use RustFS's root key for data files (TM-E6), so a refused commit can leave unreferenced data files.

## Validation plan

1. `spikes/w6-dbt-version/run.sh` passes on linux/amd64 (17 checks). Done 2026-12-12.
2. The same client on linux/arm64. Under QEMU emulation: done 2026-12-12, 17 of 17 checks (progress file `docs/progress/2026-12-12-dbt-version-check.md`; client image Ubuntu 24.04 arm64 with CPython 3.12.3, because Docker Hub rate-limited the arm64 pull of the pinned image). On arm64 hardware with the pinned image: open (needs a machine; preview stage 2 or the founder's computer).
3. The week-6 Silver and Gold models, tests and SCD2 fixture run with this setup (next items of week 6). Done: #40 (Silver), #41 (Gold), #42 (tests and docs), #43 (SCD2 fixture), all merged.
4. On every upgrade of dbt-oss or DuckDB: re-run the spike, including the telemetry measurement and the licence check of the new SBOM.

## Replacement path

dbt Core 1.x with dbt-duckdb (both Apache-2.0, on PyPI) uses the DuckDB Python package, which the platform already pins, and the same SQL models with small changes: `catalogs.yml` is v2-only, so the Polaris `ATTACH` would be configured another way (not tested). If dbt-oss is relicensed or abandoned, the models move there. The ADBC manifest and the dbt client container are the only v2-specific parts.
