# ADR-0002: RustFS as the local S3-compatible object store

- Status: Accepted (founder decision 2026-12-10); Iceberg/Polaris/DuckDB path validation pending W2–3
- Date: 2026-12-10
- Deciders: founder
- Related: D010, `GRAND_DESIGN.md` §2 and §3, `docs/review/2026-12-10-design-review.md` (C-16)

> ADR-0001 is reserved for the overall architecture (Week 1).

## Context

The Playground profile needs a local, self-hostable, S3-compatible store for Iceberg data and metadata. The original design assumed a MinIO-compatible backend. MinIO's community edition stopped publishing binaries and container images in 2025-10 and is in maintenance mode (AGPLv3), so unpatched images and AGPL obligations would sit in the core demo path.

## Decision

Use **RustFS** as the default local object store for the Playground and Developer profiles. The platform keeps talking to it only through the S3 API, so any validated S3-compatible store can replace it.

## Upstream verification

| Item | Value | Evidence |
|---|---|---|
| License | Apache-2.0 | GitHub repository metadata and image label `license=Apache-2.0`, 2026-12-10 |
| Maturity | 1.0.0 GA on 2026-09-16; latest release 1.0.7 (2026-11-26); organization-owned repository | https://rustfs.com/blog/announcing-rustfs-1-0-0-ga/ ; GitHub latest release, 2026-12-10 |
| Image | `rustfs/rustfs:1.0.7@sha256:69bd3c4d8d79b74723bfd68c9fbd9085155d4d4b44a5a136d87502f3075cc68c` | `docker image inspect`, 2026-12-10 |
| Runs as | non-root user `rustfs`; ports 9000 (S3) and 9001 (console) | `docker image inspect` |
| Default credentials | **Falls back to a built-in default credential** when `RUSTFS_ACCESS_KEY[_FILE]` / `RUSTFS_SECRET_KEY[_FILE]` are unset (warning in logs) | Container start without credentials, 2026-12-10 |
| Console CORS | Image sets `RUSTFS_CONSOLE_CORS_ALLOWED_ORIGINS=*` | `docker image inspect` |
| Credential files | `RUSTFS_ACCESS_KEY_FILE`, `RUSTFS_SECRET_KEY_FILE` supported | `rustfs server --help` |
| Outbound integration | `rustfs connect` subcommand exists ("Configure outbound RustFS Connect integration"); not configured by default | `rustfs --help`. With the update check off, no outbound DNS query or connection in 90 s idle or 60 s of S3 use, 2026-12-10 ([telemetry inventory](../security/telemetry-inventory.md)) |
| Telemetry | **Update check at start-up on by default** (DNS query for `version.rustfs.com`); `RUSTFS_CHECK_UPDATE=false` turns it off | Egress capture with `tools/observe-egress.sh`, 2026-12-10 ([telemetry inventory](../security/telemetry-inventory.md), finding F1) |

Smoke test performed 2026-12-10 (scratch, not yet in CI): with random credentials provided via `*_FILE`, console disabled and the S3 port bound to `127.0.0.1`, bucket creation, put, get and list succeeded with path-style addressing; a well-known default credential pair and a wrong secret were both rejected (`InvalidAccessKeyId`, `SignatureDoesNotMatch`).

## Consequences

- Permissive license removes AGPL questions for the demo stack.
- RustFS is young (GA three months before this decision) and company-led: behavior changes and relicensing are plausible. License watch applies on every upgrade.
- Because RustFS silently falls back to default credentials, the Compose file **must** pass credentials via required variables (`${VAR:?}`) and `*_FILE`, and `doctor` must fail if the default credential is accepted.
- Console stays disabled by default; if enabled, it is loopback-only and CORS is overridden to the exact UI origin.

## Validation plan (W2–3)

1. Compose service with loopback bind, generated credentials, console off, healthcheck. `doctor` check: the well-known default credential is rejected. **Done:** `deployments/compose/` with its smoke test (#7, #10) and `doctor` (#11), merged 2026-12-11.
2. Polaris writes and reads an Iceberg table on RustFS (path-style addressing); credential vending off or scoped. Shown in the W2 spike (draft PR #12) with vending off; the Playground service follows in W3.
3. DuckDB reads the same table via the validated catalog path.
4. Multipart upload and object overwrite semantics required by the Iceberg writer pass. Multipart shown in the W2 spike (#12: 24 MiB data file, ETag `…-3`, SHA-256 unchanged); overwrite semantics not tested yet.
5. Telemetry and outbound connections at idle observed and disabled where present.

If 2–4 fail, record the failure here and re-open D010 (candidates: another S3-compatible store with a permissive license, re-checked at that time).

## Replacement path

The platform uses only the S3 API, environment-provided endpoint and credentials. Replacing RustFS means changing the Compose service and re-running the validation plan; no core code depends on RustFS-specific APIs.
