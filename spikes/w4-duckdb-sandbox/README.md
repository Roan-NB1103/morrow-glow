# Spike: DuckDB query sandbox on the Playground catalog (W4)

Roadmap W4 deliverable "DuckDB query integration with sandbox settings" (threat model TM-D1). It answers ADR-0006 validation plan item 4 ([#17](https://github.com/Roan-NB1103/morrow-glow/pull/17)): does DuckDB's read path through Polaris still work with the sandbox settings, and what does it need?

This is a throwaway experiment, not product configuration. How the product runs DuckDB (process, API, query shapes) is not decided here.

Results are from 2026-12-11: Docker Engine 29.9.3, Compose v5.7.1, linux/amd64. 36 checks pass and 2 known gaps are listed as TODO, in about 25 s once images are pulled.

```sh
spikes/w4-duckdb-sandbox/run.sh
```

Needs docker with compose, curl, gzip, sha256sum and uv on the host.

## What it does

1. **Fetches the client on the host and checks it.**
   - DuckDB 2.0.1 is installed from hashes (`requirements.txt`, compiled from `requirements.in`).
   - The `iceberg`, `httpfs` and `avro` extensions are downloaded from `extensions.duckdb.org` and compared with `duckdb-extensions.sha256`. These are the same checksums as the W3 writer spike, which also shows that DuckDB refuses a tampered copy.
2. **Starts the Playground stack** (`deployments/compose/`) in a throwaway Compose project with generated secrets. The lakehouse bootstrap job creates the catalog `playground`, the principals `mg_writer` and `mg_reader`, and the empty table `demo.events`.
3. **Seeds** three synthetic rows into `demo.events` as `mg_writer`, outside the sandbox (`compose.sandbox.yaml`, service `seed`).
4. **Runs the sandbox checks** as `mg_reader` (service `sandbox`, which never receives the writer's secret). Both clients:
   - run on the stack's internal network, with no route out;
   - mount DuckDB and the extensions read-only;
   - get secrets as Compose secret files.
5. **Checks for leaks:** no generated secret value may appear in the clients' output or the stack's logs.

It removes the project, its volumes and all generated files at the end.

## The sandbox

`sandbox.py` sets up the session in this order. The order follows DuckDB 2.0's "Securing DuckDB" page: `allowed_directories` needs `httpfs` loaded, and nothing can change after the lock.

1. Connection options:
   - `extension_directory` points at the checked, read-only copy;
   - `autoinstall_known_extensions`, `autoload_known_extensions`, `allow_community_extensions` and `allow_persistent_secrets` are off.
2. `LOAD httpfs`, `avro`, `iceberg`. Then two temporary secrets: S3 for RustFS, scoped to `s3://warehouse/playground/`, and Iceberg OAuth2 for `mg_reader`. Then `ATTACH 'playground'` with `ACCESS_DELEGATION_MODE 'none'`.
3. `memory_limit = '512MB'`, `threads = 2`.
4. `allowed_directories = ['s3://warehouse/playground/', 'http://polaris:8181/api/catalog/']`.
5. `enable_external_access = false`, `disabled_filesystems = 'LocalFileSystem'`, `lock_configuration = true`.

## Results

| Check | Result |
|---|---|
| Query `demo.events` through Polaris; snapshot visible | ok: 3 rows, 1 snapshot |
| Local files: `read_text`/`read_csv('/etc/passwd')`, `glob('/*')`, `COPY TO '/tmp/…'`, `ATTACH '/tmp/….duckdb'` | refused: "File system LocalFileSystem has been disabled by configuration" |
| URLs: `http://192.0.2.1/`, `https://example.com/`, `http://rustfs:9000/`, the Polaris management API, `s3://warehouse/elsewhere/`, another Iceberg catalog endpoint | refused: "file system operations are disabled by configuration" |
| A file read under the allowed catalog URL | HTTP 401: the session's catalog token is not attached to file reads |
| `INSTALL spatial`; `LOAD spatial` | refused |
| `SET`/`RESET` of external access, the lock, allowed directories, file systems, auto-install, memory limit | refused: "the configuration has been locked" |
| Persistent secret; `duckdb_secrets(redact := false)` | refused |
| `duckdb_secrets()` | secret key and client secret redacted |
| `DROP TABLE`, `CREATE SCHEMA`, `INSERT` as `mg_reader` | refused by Polaris (403) |
| **TODO:** a refused `INSERT` leaves no object behind | **fails:** 2 objects are left under the table's `metadata/` (manifest and manifest list); the data file is removed |
| **TODO:** `COPY … TO 's3://warehouse/playground/…'` is refused | **fails:** the object is written |

A control run without `enable_external_access = false` and the lock fails 15 checks. URL fetches then fail with network errors instead of the sandbox's refusal, and the checks tell the two apart.

## Findings

- **External access off also blocks the catalog.** DuckDB loads Iceberg tables lazily, at query time, through its file system layer. With external access off, the first query failed with "Cannot access http://polaris:8181/api/catalog/v1/…". The REST prefix `http://polaris:8181/api/catalog/` must therefore be in `allowed_directories`. The management API (`/api/management/`) stays outside and is refused.
- **`allowed_directories` allows writes as well as reads.** The session holds the RustFS root key, because the Playground has no other storage identity yet (TM-E6). So a statement can write objects anywhere under the catalog's prefix. Polaris still refuses catalog changes by `mg_reader`. Data files and manifests are another matter: only a read-only storage identity for the query path prevents those writes. TM-E6 plans that review for W10; the query path needs it before any API or MCP route sends queries to DuckDB.
- **Network isolation is the backstop.** The session runs on the internal network and can reach only Polaris and RustFS. The sandbox settings are not meant to make arbitrary SQL safe. Only platform-generated, read-only queries should reach a session (TM-D1: "read-only parameterized SQL"). This spike runs other statements only to measure the settings.
- **S3 key IDs are not redacted.** `duckdb_secrets()` shows `key_id`, which here is the generated RustFS access key. Secret keys, client IDs, client secrets and tokens are redacted.
- **`current_setting('disabled_filesystems')` reads back empty** after `SET disabled_filesystems = 'LocalFileSystem'` in 2.0.1. The file system is off nonetheless, as the local-file checks show. Checks must test behaviour, not this setting's value.
- **A read-only root file system is not possible with the Playground's secrets.** Compose 5.7.1 refuses `read_only: true` for a service that gets secrets from environment variables ("`file` is the sole supported option"). The clients therefore run with a writable root file system; DuckDB's own local file access is off.

## Versions

| Component | Version | Pin |
|---|---|---|
| DuckDB | 2.0.1 (MIT) | `requirements.txt` (hashes; same as the W3 spike) |
| DuckDB extensions | `iceberg`, `httpfs`, `avro` for v2.0.1 linux_amd64 | `duckdb-extensions.sha256` (same as the W3 spike) |
| Python image | 3.13.18-slim (Debian 13) | `python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7` |
| Polaris, RustFS, PostgreSQL | as in `deployments/compose/compose.yaml` | digests there |

## Not tested

- A read-only RustFS identity: RustFS user and policy management has not been verified yet.
- Time and row limits per query, and cancellation. These belong to the API layer (W10).
- Long sessions: the catalog token expires after 3600 s and was not refreshed in this run.
- linux/arm64.
