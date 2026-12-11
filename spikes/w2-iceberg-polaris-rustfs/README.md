# Spike: Iceberg through Apache Polaris on RustFS (W2)

Roadmap W2 deliverable "upstream compatibility spike". Question: do the pinned candidates work together locally before W3 builds the Playground service on them? It is a throwaway experiment, not a product configuration. Results are from 2026-12-10, Docker Engine 29.9.3, Compose v5.7.1, linux/amd64; re-run on 2026-12-11 in a fresh container with the same result (16 of 16, about 22 s).

```sh
spikes/w2-iceberg-polaris-rustfs/run.sh   # about 20 s after images are pulled; needs docker, curl, uv, Python 3.13
```

`run.sh` starts RustFS and Polaris in a throwaway Compose project with generated credentials. It creates the warehouse bucket, gets an OAuth token for the root principal and creates a catalog. It then runs `spike.py` with PyIceberg installed from hashes (`requirements.txt`, compiled from `requirements.in`). At the end it removes everything, credentials included. Synthetic data only.

## Versions

| Component | Version | Pin |
|---|---|---|
| Apache Polaris | 1.9.1 (Apache-2.0; image based on Red Hat UBI) | `apache/polaris:1.9.1@sha256:f2a9a03f4e6ef40045c629bbd0d83d404f638e5900759438f5f4b6711a93d61c` |
| RustFS | 1.0.7 | `rustfs/rustfs:1.0.7@sha256:69bd3c4d8d79b74723bfd68c9fbd9085155d4d4b44a5a136d87502f3075cc68c` |
| PyIceberg | 0.12.0 with PyArrow 26.0.1 | `requirements.txt` (hashes) |
| DuckDB | not tested | see "Not tested" |

## Result: 16 of 16 checks pass

| Check | Result |
|---|---|
| RustFS and Polaris start and become healthy | ok, about 7 s |
| Bucket created; root principal gets a token; catalog created with `stsUnavailable: true` and path-style access | ok |
| Namespace and table created through the Iceberg REST API | ok |
| Two appends, 4 rows read back, values unchanged | ok |
| Schema evolution (add a column); two snapshots recorded | ok |
| Table location in the RustFS warehouse bucket | ok |
| 24 MiB incompressible data file round-trips with the same SHA-256 | ok |
| That file was stored by **multipart upload** (ETag `<md5>-3`) | ok (ADR-0002 validation item 4) |
| RustFS holds the Parquet data and metadata JSON files | ok |
| With bootstrap credentials supplied, Polaris prints no generated root secret | ok (telemetry inventory F3). Negative control 2026-12-11: started without bootstrap credentials, the same image prints `realm: POLARIS root principal credentials: <id>:<secret>`, which this check would catch |

Memory after the round trip (`docker stats`): Polaris about 320–340 MiB, RustFS about 30–60 MiB. These numbers are input for ADR-0004 stage 2 sizing; Dagster and the rest are not included yet.

## Findings for W3

These are proposals for W3 to test, not decisions.

1. **Credential vending must be off, or RustFS must offer STS.** With `stsUnavailable: true`, Polaris refuses a request for vended credentials (`Forbidden … CREATE_TABLE_DIRECT_WITH_WRITE_DELEGATION`). PyIceberg asks for them by default, so it needs `header.X-Iceberg-Access-Delegation: ""`. Each engine therefore holds static RustFS credentials itself. That is consistent with GRAND_DESIGN ("credential vending disabled or scoped"). The query paths should get a separate read-only RustFS identity (TM-E6). Whether RustFS 1.0.7 supports scoped users or policies is untested.
2. **Polaris takes secrets from environment variables.** The root principal comes from `POLARIS_BOOTSTRAP_CREDENTIALS` and the S3 credentials from `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`. Both are visible in `docker inspect`, against the Playground rule "secrets via `*_FILE`". W3 must find a file-based route before Polaris joins `deployments/compose/`, for example the AWS SDK's shared credentials file or Quarkus configuration from a file; neither is verified yet. `doctor` would need a matching check.
3. **Persistence.** Polaris 1.9.1 defaults to `polaris.persistence.type=in-memory` (telemetry inventory F4), so the catalog is lost on restart. W3: relational JDBC persistence on the Playground's PostgreSQL, with its own database role.
4. **Two endpoints.** Polaris reaches RustFS as `http://rustfs:9000` (`endpointInternal`), while clients on the host use `http://127.0.0.1:<port>` (`endpoint`). Clients inside Compose will need the internal one; W3 decides how the client configuration is generated.
5. **GCP metadata lookup** (telemetry inventory F2) is still open; this spike did not change it.

No incompatibility was found among Polaris, Iceberg and RustFS that would trigger the "compatibility unsupported" escalation in `AGENTS.md`.

## Not tested

- **DuckDB.** Reading the tables needs DuckDB's `iceberg` and `httpfs` extensions. These are downloaded from `extensions.duckdb.org`, which this development environment's network policy blocks. The product rule is pre-fetched, checksummed extensions (`AGENTS.md`); fetching them once needs that host allowed (founder approval). Planned for W4, together with DuckDB's Iceberg REST catalog support for the pinned version.
- Restart persistence, concurrent writers, credential rotation, Polaris authorization beyond the root principal, arm64.
