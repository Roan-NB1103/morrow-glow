# Spike: Iceberg writers through Polaris on RustFS (W3)

Roadmap W3 deliverable "Iceberg writer choice/ADR" (decision log D003). The question: which client writes the Playground's Iceberg tables, and how does DuckDB use the Polaris catalog? This is a throwaway experiment, not product configuration. The proposal it supports is [ADR-0006](../../docs/adr/0006-iceberg-writer.md).

Results are from 2026-12-11: Docker Engine 29.9.3, Compose v5.7.1, linux/amd64. 48 of 48 checks pass in about 40 s once images are pulled.

```sh
spikes/w3-iceberg-writer/run.sh
```

Needs on the host:

- docker with compose, curl, gzip, sha256sum and uv;
- root, tcpdump and nsenter for the observation of outbound connections (skipped without them).

## What it does

1. **Fetches the client's dependencies on the host and checks them.**
   - Python packages are installed from hashes (`requirements.txt`, compiled from `requirements.in`) for the container's platform.
   - DuckDB's `iceberg`, `httpfs` and `avro` extensions are downloaded from `extensions.duckdb.org` and compared with `duckdb-extensions.sha256`.
   - Control: a copy of `avro` with one flipped byte must fail DuckDB's signature check.
2. **Starts the Playground stack** (`deployments/compose/`: PostgreSQL, RustFS, Polaris) in a throwaway Compose project with generated secrets.
3. **Runs `writer.py`** in `python:3.13-slim` on the stack's internal network (`compose.writer.yaml`).
   - Packages and extensions are mounted read-only; secrets are Compose secret files.
   - DuckDB auto-install and auto-load are off.
   - The client creates the bucket and a catalog with `stsUnavailable`.
   - PyIceberg and DuckDB each create a namespace and a table, write, delete, update (DuckDB) and evolve the schema, and read back.
   - Each reads the other's table; DuckDB also writes into PyIceberg's partitioned table.
   - Both clients must be refused vended credentials.
4. **Observes outbound traffic.** While the writer runs, it also has a network with a route out, and every packet that is not between it and the stack is captured.
   - Expected: DNS lookups of `polaris` and `rustfs` only, and no connection attempts.
   - A deliberate connection to 192.0.2.1 (RFC 5737) must show up, so that an empty result means something.
5. **Checks for leaks:** no generated secret value may appear in the writer's output or the stack's logs.
6. **Restarts the stack** with its volumes kept: the tables and rows must still be there.
7. **Lists name, version, license and installed size** of every Python package.

At the end it removes the project, its volumes, the extra network and all generated files.

## Versions

| Component | Version | Pin |
|---|---|---|
| PyIceberg | 0.12.0 with PyArrow 26.0.1 | `requirements.txt` (hashes) |
| DuckDB | 2.0.1; extensions `iceberg`, `httpfs`, `avro` for v2.0.1 linux_amd64 | `requirements.txt`; `duckdb-extensions.sha256` |
| Python image | 3.13.18-slim (Debian 13) | `python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7` |
| Polaris, RustFS, PostgreSQL | as in `deployments/compose/compose.yaml` | digests there |

## Findings

The results table, upstream checks and the proposal are in [ADR-0006](../../docs/adr/0006-iceberg-writer.md).

The points that matter for the next deliverables:

- **Creating tables.**
  - New tables from both clients have format version 2.
  - PyIceberg creates partitioned tables; DuckDB inserts into them.
  - DuckDB-created partitioned tables were not tested.
- **Deletes differ.**
  - PyIceberg deletes copy-on-write: it rewrites data files.
  - DuckDB writes positional delete files (merge-on-read).
  - PyIceberg 0.12.0 reads DuckDB's delete files correctly.
- **Vended credentials are refused** by Polaris for both clients, with HTTP 403.
  - PyIceberg needs `header.X-Iceberg-Access-Delegation: ""`.
  - DuckDB needs `ACCESS_DELEGATION_MODE 'none'`.
- **DuckDB secrets.**
  - DuckDB takes credentials inside SQL text (`CREATE SECRET`). `writer.py` accepts only alphanumeric secret values for that reason.
  - Product code needs a helper that quotes the values.
  - Temporary secrets only: persistent DuckDB secrets are stored unencrypted on disk.
- **No outbound traffic** was observed from either client, with an explicit region and static credentials. That includes no cloud metadata lookups.
- **Installed size.**
  - PyIceberg with its dependencies: about 230 MB, of which PyArrow is 171 MB.
  - DuckDB: 70 MB, plus 83 MB of extensions.

## Not tested

- iceberg-rust, which is not a writer candidate in ADR-0006.
- Concurrent writers.
- Least-privilege Polaris principals: the spike uses the root principal; the W3 bootstrap deliverable adds dedicated ones.
- Format version 3 and deletion vectors.
- DuckDB with the W4 sandbox settings: see [`../w4-duckdb-sandbox/`](../w4-duckdb-sandbox/).
- dlt and dbt-duckdb (M2).
- linux/arm64.
