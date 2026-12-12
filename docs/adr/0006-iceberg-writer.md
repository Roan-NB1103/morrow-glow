# ADR-0006: Iceberg writers for the Playground (PyIceberg and DuckDB)

- Status: Proposed; direction approved. The founder approved the direction (D003) on 2026-12-11 together with M2. It becomes Accepted when validation items 3, 5 and 6 below pass in M2.
- Date: 2026-12-11
- Deciders: founder
- Related: D003; roadmap W3 "Iceberg writer choice/ADR"; ADR-0002 (RustFS); spike `spikes/w3-iceberg-writer/`; W2 spike `spikes/w2-iceberg-polaris-rustfs/` (#12); Polaris service (#16); `GRAND_DESIGN.md` §4 (DuckDB is not a security boundary)

## Context

M1 needs a client that creates Iceberg tables and writes data through the Polaris catalog on RustFS. M2 then needs Bronze ingestion (dlt) and Silver/Gold SQL transformations (dbt). D003 asks which writer the Playground uses and how DuckDB talks to the catalog. The decision log marks it "test W3".

Constraints from `AGENTS.md` and the Polaris service (#16):

- Polaris runs with credential vending off (`stsUnavailable`), because RustFS offers no STS. Each client brings its own RustFS credentials.
- Secrets come from files, never from environment variables or the command line.
- No runtime downloads. DuckDB extensions are pre-fetched and checksummed.
- No telemetry.
- Polaris has no published port, so clients run on the Compose network.

Candidates:

- **PyIceberg** (Python library, used by dlt).
- **DuckDB** with its `iceberg` extension (SQL; also the W4 query engine).
- **iceberg-rust** (the Rust library, which would fit the Rust control plane).

## Decision (proposed)

1. **PyIceberg is the reference writer.** It creates tables (explicit schema and partition spec), bootstraps the catalog and runs the smoke tests. In M2 it does the Bronze ingestion through dlt.
2. **DuckDB is the query engine (W4).** M2 may also use it to write Silver/Gold tables from transformation jobs through dbt, once M2 tests that path. Founder decision 2026-12-11: dbt OSS v2 (Apache-2.0, DuckDB adapter built in) is tried first; dbt Core 1.x with dbt-duckdb is the fallback. The API/MCP query path never writes: it stays read-only and sandboxed, with a read-only storage identity (TM-E6).
3. **iceberg-rust is not a writer.** Its transaction API offers append only. W4 may use it to read metadata, if it does better than the plain REST API.
4. **Catalog interaction, for both clients:**
   - They use the Iceberg REST API of Polaris with access delegation off: PyIceberg `header.X-Iceberg-Access-Delegation: ""`, DuckDB `ACCESS_DELEGATION_MODE 'none'`.
   - They take static RustFS credentials and the OAuth client secret from files.
   - Tables stay at format version 2 until version 3 is tested with both clients.

## Evidence: spike run on 2026-12-11

`spikes/w3-iceberg-writer/run.sh`: 48 of 48 checks pass in about 40 s once images are pulled.

Setup:
- Docker 29.9.3, Compose v5.7.1, linux/amd64.
- The Playground stack from #16: PostgreSQL, RustFS 1.0.7, Polaris 1.9.1.
- The writer runs in `python:3.13-slim` on the internal network, so it has no route to the internet.

| Check | PyIceberg 0.12.0 | DuckDB 2.0.1 |
|---|---|---|
| Create namespace and table | ok (table partitioned by `region`) | ok (`CREATE SCHEMA`, `CREATE TABLE`; unpartitioned) |
| Append twice, read back | ok | ok (`INSERT`) |
| Delete a row | ok (copy-on-write: data files rewritten) | ok (merge-on-read: positional delete file) |
| Update a row | not tested (no row-level `UPDATE` API) | ok |
| Add a column | ok | ok (`ALTER TABLE … ADD COLUMN`) |
| Write into the other's table | — | ok: `INSERT` into the partitioned table PyIceberg created |
| Read the other's table | ok: reads DuckDB's table, including its positional delete, update and new column | ok |
| Format version of new tables | 2 | 2 |
| Polaris refuses vended credentials | ok: `create_table` and `load_table` are forbidden (`CREATE_TABLE_DIRECT_WITH_WRITE_DELEGATION`, `LOAD_TABLE_WITH_…`) | ok: `CREATE TABLE` with `ACCESS_DELEGATION_MODE 'vended_credentials'` is refused with HTTP 403 |
| Restart of the stack (volumes kept) | tables and rows still there | DuckDB reads them after the restart |

Supply chain and network checks:

- **Python packages:** installed from hashes (`requirements.txt`).
- **DuckDB extensions** (`iceberg`, `httpfs`, `avro`, v2.0.1 linux_amd64):
  - Downloaded on the host and checked against `duckdb-extensions.sha256`.
  - Mounted read-only, with `autoinstall_known_extensions` and `autoload_known_extensions` off.
  - Control: DuckDB refuses a copy with one flipped byte ("signature is either missing or invalid"). The SHA-256 check also rejects it.
- **No outbound traffic.** For the observation, the writer is given a route out. A packet capture in its network namespace covers the whole write run:
  - The only DNS lookups were `polaris` and `rustfs`.
  - There were no connection attempts outside the stack.
  - A deliberate connection to 192.0.2.1 (RFC 5737) shows up in the same capture, so the empty result is not vacuous.
- **No secret values in output or logs:** none appears in the writer's output or the stack's logs.

## Upstream verification

| Item | Value | Evidence (command, URL, date) |
|---|---|---|
| PyIceberg | 0.12.0, Apache-2.0; with `pyarrow` 26.0.1 (Apache-2.0) | PyPI, package metadata (`writer.py licenses`), 2026-12-11 |
| PyIceberg dependency tree | 27 distributions. All Apache-2.0, MIT, BSD-2/3-Clause or PSF-2.0, except `certifi` (MPL-2.0, file-level copyleft; used unmodified and not distributed). About 230 MB installed, of which `pyarrow` is 171 MB | `writer.py licenses` |
| DuckDB | 2.0.1, MIT; no required dependencies; 70 MB installed | PyPI metadata, 2026-12-11 |
| DuckDB extensions | `iceberg` 58 MB, `httpfs` 26 MB, `avro` 2 MB (uncompressed). Signed by DuckDB, checksums recorded. Source repositories `duckdb/duckdb-iceberg`, `duckdb-httpfs`, `duckdb-avro` are MIT (LICENSE files on `main`, read 2026-12-11). Third-party code linked into the binaries is not inventoried yet (W4) | `run.sh`; github.com LICENSE pages |
| iceberg-rust | crate `iceberg` 0.11.0, Apache-2.0. `Transaction` offers fast append, schema/property/sort-order/location/statistics updates and snapshot expiry; no overwrite or row-level delete | Source `crates/iceberg/src/transaction/mod.rs` on `main` via Context7, 2026-12-11; **not tested** |
| Telemetry / phone-home | None observed for PyIceberg or DuckDB in the writer run (see Evidence). DuckDB downloads extensions only when auto-install is on or on `INSTALL`; both are off or unused here | `run.sh` capture; DuckDB 2.0 docs "Securing extensions" |
| Default credentials | None: both need explicit catalog and storage credentials | spike |
| Secrets at rest | DuckDB `CREATE SECRET` is temporary (in memory) by default. Persistent secrets are stored **unencrypted** on disk, so the Playground does not use them | DuckDB 2.0 docs, "Securing DuckDB" and the secrets manager, read via Context7 2026-12-11 |
| Security notices | None in OSV for any of the 28 Python packages at the pinned versions, nor for crate `iceberg` 0.11.0 | OSV.dev batch query, 2026-12-11 |

## Consequences

**Positive**

- The Playground relies on one tested engine/catalog combination, and two clients that write and read each other's tables through it. That meets the W3 exit gate: create, list and read a real Iceberg table.
- Bootstrap and smoke tests use a library API, not SQL built from strings. No extension binaries are involved.
- dlt (M2) already uses PyIceberg, so Bronze ingestion adds no new writer.
- DuckDB's write path stays available for SQL transformations without bringing in another engine.

**Negative / harder**

- **Two writers, so two commit paths.** Concurrent commits to one table rely on Iceberg's optimistic concurrency in Polaris. That is not tested yet.
- **The delete strategies differ.** PyIceberg rewrites data files; DuckDB writes positional deletes. Both read each other's results, but compaction of DuckDB's delete files is not covered.
- **Image size.** The PyIceberg client is large (about 230 MB of packages).
- **DuckDB extensions** must be fetched and checksummed for each DuckDB version and platform. Only linux_amd64 is recorded.
- **Secrets in SQL.** DuckDB takes credentials inside SQL text (`CREATE SECRET`). The spike only accepts alphanumeric values; product code needs a helper that reads the files and quotes the values safely.
- **Root principal in the spike.** The spike uses Polaris's root principal. The bootstrap deliverable must create dedicated principals: a writer, and a read-only reader.
- **No host access yet.** Clients on the host cannot reach Polaris until the founder decides how (#16, waiting list).

## Validation plan

Before Status becomes Accepted:

1. `spikes/w3-iceberg-writer/run.sh` passes on the pinned versions. Done 2026-12-11: 48 of 48.
2. Catalog bootstrap (W3):
   - The tables are created idempotently by a dedicated writer principal with a catalog-scoped role.
   - A read-only principal can read them and is refused writes.
   - Vended credentials stay refused.
3. Concurrent appends from PyIceberg and DuckDB to one table: no row is lost, and a conflicting commit fails cleanly or is retried.
4. W4 DuckDB sandbox: the read path works with the sandbox settings (`lock_configuration`, no auto-install, read-only storage identity), or the ADR records what it needs.
   - Measured 2026-12-11 in `spikes/w4-duckdb-sandbox/` ([progress](../progress/2026-12-11-duckdb-sandbox.md)). As `mg_reader`, the read path works with external access off, the local file system off, no auto-install or auto-load, and the configuration locked.
   - It needs the catalog's REST prefix in `allowed_directories`: DuckDB loads tables lazily through its file system layer.
   - Still missing: the read-only storage identity. With the RustFS root key, a session can write objects under the catalog's prefix (TM-E6).
5. M2: dlt writes through Polaris with PyIceberg, and dbt (dbt OSS v2 first, dbt-duckdb as fallback) writes Silver/Gold through the catalog. Both are tested before the demo relies on them.
   - dlt part measured 2026-12-11 in `demo/ingestion/` ([progress](../progress/2026-12-11-dlt-bronze.md)). dlt 1.33.0 with PyIceberg 0.12.0 creates and appends seven Iceberg v2 tables through Polaris as `mg_writer`, with no credential vending. As `mg_reader`, every source line is found exactly once and equal to its landing file.
   - dlt keeps its own bookkeeping (`_dlt_loads`, `_dlt_pipeline_state`, `_dlt_version`) as plain files under the bucket location, outside the catalog. A failure in the middle of a load can leave some tables appended and others not.
   - dbt part measured 2026-12-12 in `spikes/w6-dbt-version/` ([progress](../progress/2026-12-12-dbt-version-check.md), [ADR-0013](0013-dbt-v2-with-duckdb-driver.md) proposed). dbt-oss 2.0.15 with DuckDB 2.0.1 (DuckDB's own library as dbt's driver) builds a `table` and two `incremental` Iceberg models with tests through Polaris as `mg_writer`; `mg_reader` reads them back and is refused writes. Rebuilding a `table` model needs the drop privilege, which `mg_writer` does not have (ADR-0013, decision 2).
   - Still missing: the real Silver and Gold models (W6).
6. The same run on linux/arm64, with that platform's extension checksums.
   - dbt client measured 2026-12-12 under QEMU emulation ([progress](../progress/2026-12-12-dbt-version-check.md)): the linux_arm64 DuckDB library and extensions match their recorded checksums, and the 17 checks of `spikes/w6-dbt-version/run.sh` pass. Polaris and RustFS stayed on amd64.
   - Still missing: arm64 hardware, the stack services on arm64, and the dlt client on arm64.

## Replacement path

Both clients write standard Iceberg v2 tables through the standard Iceberg REST catalog API, and each reads the other's tables. Either one can therefore be replaced by another Iceberg client (iceberg-rust, Spark, Trino) pointed at the same catalog. The spike's cross-read checks are the acceptance test for a replacement. If DuckDB's Iceberg write path regresses, PyIceberg covers every write. If PyIceberg is dropped, DuckDB covers SQL writes; partitioned table creation and dlt would then need another route.
