# 2026-12-11 — Catalog bootstrap and object-store persistence smoke (M1 / W3)

- **PR:** [#19](https://github.com/Roan-NB1103/morrow-glow/pull/19) (draft), branch `claude/m1-catalog-bootstrap`, from `main` (independent of #17 and #18).
- **Milestone:** M1, roadmap W3 deliverables "catalog namespace/table bootstrap" and "object store persistence smoke". M1 is approved (`docs/status.md` on `main`).

## Acceptance test

`deployments/compose/scripts/smoke-test.sh` on a fresh project, in addition to the existing checks:

1. A new one-shot job `lakehouse-bootstrap` completes after `up -d --wait` and `compose wait lakehouse-bootstrap`. On the first start it creates the bucket `warehouse`, the catalog `playground`, the roles `writer` and `reader` with their principals `mg_writer` and `mg_reader`, the namespace `demo` and the table `demo.events` (10 objects). It reports completion.
2. The catalog has credential vending off (`stsUnavailable: true`) and base location `s3://warehouse/playground`. A load that asks for vended credentials is refused (400).
3. Principal tokens: `mg_writer` and `mg_reader` get tokens with the generated secrets, and a wrong secret gets 401.
4. The privilege boundary:
   - `mg_writer` creates a table (a second create of the same name gets 409) and commits a metadata change. It cannot drop a table (403).
   - `mg_reader` lists and loads tables. It cannot create a namespace or table, commit or drop (403).
5. Table metadata is written under `s3://warehouse/playground/<namespace>/<table>/metadata/`, and the files named by Polaris exist in RustFS.
6. **Persistence:** after `down` and `up` (volumes kept):
   - the job creates nothing (10 × `exists`);
   - `demo.events` loads with the same metadata file;
   - a property committed before the restart is still there;
   - the metadata file is still in RustFS.
7. **Drift:** an extra `TABLE_DROP` grant on the writer role stops the job with exit 1 and names the grant. Once the grant is revoked, the job completes again.
8. The job's secret files are `0400` and owned by uid 10001. The job is attached only to the internal network. No secret value (writer and reader secrets included) appears in `docker inspect`, `docker compose config` or any log.
9. `health.sh` reports the three jobs as `completed`. After `reset.sh --yes` the job creates everything again, and `playground` is the only catalog.

Result: **88/88 checks pass** (about 2 min, Linux amd64, Docker Engine 29.9.3, Compose v5.7.1).

## What changed

| File | Change |
|---|---|
| `deployments/compose/lakehouse/bootstrap.sh` | The job. Idempotent: it creates what is missing and never changes or drops what exists, except that it sets the two principals' credentials from the secret files on every run. It stops on drift that widens access. Secrets and tokens go to `curl` only through a config on stdin. |
| `deployments/compose/lakehouse/tables/demo.events.json` | Synthetic demo table: an Iceberg REST `CreateTableRequest` without `name`. Format version 2, partitioned by day. |
| `deployments/compose/compose.yaml` | A tmpfs on the image's volume path for both jobs, `polaris-db-setup` included, so that no anonymous volume is created (finding 8). Service `lakehouse-bootstrap`: RustFS image, uid 10001, internal network only, starts after Polaris is healthy, all capabilities dropped. Secrets `polaris_writer_secret` and `polaris_reader_secret`. |
| `deployments/compose/scripts/init-secrets.sh` | Generates `MG_POLARIS_WRITER_SECRET` and `MG_POLARIS_READER_SECRET`, and adds them to an existing secrets file. |
| `deployments/compose/scripts/health.sh` | The service column is wide enough for `lakehouse-bootstrap`. |
| `deployments/compose/scripts/smoke-test.sh` | 62 → 88 checks. Generic Polaris helpers (`principal_token`, `polaris_call`, `json` through the jq of the RustFS image, so the host needs no jq). |
| `deployments/compose/README.md` | Start-up in two commands and why; the lakehouse bootstrap section; new security properties; new limitations. |
| `docs/security/threat-model.md` | Status of TM-D7 (vending and least privilege) and TM-C7 (Polaris and the principal secrets). |

## Decisions

- **Readiness: `up -d --wait`, then `compose wait lakehouse-bootstrap`.**
  - `up -d --wait` does not wait for a job that no service depends on: it returned after 13 s while the job was still running.
  - A health check on the job makes `--wait` fail even when the job exits with code 0.
  - `compose wait` returns the job's exit code: 0 when it completes, 1 on drift.
  - From W4, the query services will depend on the job (`service_completed_successfully`). `up -d --wait` alone is then enough.
- **The job runs in the RustFS image, not the Polaris image.** The Polaris image's curl 7.76.1 cannot sign S3 requests for RustFS: it sends no `x-amz-content-sha256`, and with the header added by hand the signature does not match. The RustFS image has curl 8.23.0, jq and a POSIX shell.
- **Catalog-level grants for the two roles.** The demo has one catalog, and namespaces are created by the bootstrap. Narrower grants come once there is more than one consumer (W10 review, TM-E6).
- **No `TABLE_DROP` for either principal.** Dropping stays with `root`, which only the bootstrap uses.
- **Drift stops the job instead of repairing.**
  - The job only creates. It never revokes or deletes, so a mistake in the definition cannot destroy anything.
  - Widened access is reported, and the operator decides: revoke, or reset the Playground.
- **Client secrets are set on every run** (`POST /principals/{p}/reset` with a chosen client ID and secret). A new `MG_POLARIS_WRITER_SECRET` therefore takes effect at the next `up`, unlike the root secret.

## Findings

| # | Finding | Evidence | Handling |
|---|---|---|---|
| 1 | Polaris image curl 7.76.1 fails SigV4 against RustFS | 400 "missing header: x-amz-content-sha256"; with the header added: `SignatureDoesNotMatch` | Job uses the RustFS image (curl 8.23.0) |
| 2 | RustFS answers 200 (not 409) to a `PUT` of an existing bucket | Manual run | The job lists the bucket first |
| 3 | Polaris 1.9.1 `POST /principals/{p}/reset` accepts a chosen `clientId` and `clientSecret` and repeats the secret in the response | Manual run | The job drops the response unread; the smoke test's leak check covers the logs |
| 4 | A create with `X-Iceberg-Access-Delegation: vended-credentials` answers 400 ("Credential vending was requested … no credentials are available") but **creates the table** | A table `demo.vended` and its metadata file remained after the 400 | Recorded as a limitation; the smoke test checks the refusal with a load, which has no side effect. #17 recorded 403 through PyIceberg/DuckDB for a client that asks for vending: different client path and header handling, to be reconciled in ADR-0006 |
| 5 | Revoking a grant is a `POST` with the grant body to the grants endpoint; `DELETE` answers 405 | Polaris 1.9.1 docs (`access-control.md`) and the smoke test (201) | Documented in the README |
| 6 | `GET /v1/config` needs a token (401 without), but no privilege | Manual run | Recorded in the README limitations; acceptable while Polaris is internal-only |
| 7 | Management API answers: create catalog / principal role / catalog role 201 (409 if it exists); `PUT` grant or role assignment 201, also when repeated; create namespace / table 200 (409 if it exists) | Manual and smoke-test runs | The job accepts exactly these codes |
| 8 | **Anonymous volumes left behind** (also before this PR, for `polaris-db-setup`): the PostgreSQL and RustFS images declare a volume (`/var/lib/postgresql`, `/data`). A job container without a mount there gets an anonymous, unlabelled volume, and `compose down` (without `-v`) leaves it behind: two more on every `down`/`up` | `docker inspect` of the containers; 32 dangling volumes after a day of test runs | A 64 KiB tmpfs on those paths for both jobs. New smoke-test check: containers mount only the project's named volumes. It fails without the tmpfs (got 2) |

## Mutants (each must fail)

| Mutant (of `lakehouse/bootstrap.sh` unless noted) | Result |
|---|---|
| `TABLE_DROP` added to the writer's grants | 7 checks fail. The first is "mg_writer cannot drop a table" (got 204); the next five follow from the dropped table. The drift check does not fire, because the grant is now part of the definition. |
| (`compose.yaml`) the two job tmpfs mounts removed | Only the new check fails: "containers mount only the project's named volumes" (got 2). |
| Catalog created with `stsUnavailable: false` | Polaris accepts the catalog. The job then stops itself with "catalog playground has credential vending on … (drift)", exit 1, and the smoke test fails at start-up. |

`morrow-glow doctor` against a stack with the job reports 33 ok, 0 warnings and 0 failed. The job counts as a completed one-shot job, with no published port and no credentials in plain environment variables.

## Limitations and follow-ups

- No table data is written yet. The writer waits on D003 (ADR-0006, #17).
- Polaris is reachable only from the internal network. How clients on the host reach it is a founder decision (`docs/status.md`).
- The job and Polaris use the RustFS root access key. A per-service RustFS user is TM-E6.
- No schema migration: a changed table file has no effect on an existing table.

## Waiting on the founder

- Review and merge this PR (draft).
- D003 (ADR-0006, #17) before any table data is written.
