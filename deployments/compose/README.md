# Playground Compose base: PostgreSQL and RustFS

Status: **M0 / Week 2, first runtime piece.** This directory starts only the registry database (PostgreSQL) and the object store (RustFS) of the Playground profile. Nothing else of the platform runs yet. Health reporting beyond container health checks, reset, `doctor` and the CLI `init`/`up` commands are planned (W2), as are Polaris and Iceberg (W3).

What "verified" means below: checked by [`scripts/smoke-test.sh`](scripts/smoke-test.sh) on Linux amd64 with Docker Engine 29.9.3 and Docker Compose v5.7.1 (2026-12-10). The arm64 images exist but are not tested yet.

## Use

Prerequisites: Docker Engine with the Compose plugin; `curl` for the smoke test.

```sh
deployments/compose/scripts/init-secrets.sh          # once: random credentials, git-ignored
deployments/compose/scripts/compose.sh up -d --wait  # start; returns when both services are healthy
deployments/compose/scripts/compose.sh ps
deployments/compose/scripts/compose.sh down          # stop; data volumes are kept
deployments/compose/scripts/compose.sh down -v       # stop and DELETE all data
deployments/compose/scripts/smoke-test.sh            # acceptance test in a separate, throwaway project
```

`compose.sh` is `docker compose` with this directory's `compose.yaml` and the generated secrets file; any `docker compose` subcommand works.

| Service | Reach it at | Credentials |
|---|---|---|
| RustFS S3 API | `http://127.0.0.1:9000`, path-style addressing (`MG_RUSTFS_S3_PORT` changes the port) | `MG_RUSTFS_ACCESS_KEY` / `MG_RUSTFS_SECRET_KEY` in `secrets/compose.env` |
| PostgreSQL | No published port. `scripts/compose.sh exec postgres psql -U postgres` (Unix socket, peer authentication); services on the internal network use TCP with the password | `MG_POSTGRES_PASSWORD` in `secrets/compose.env` |

Keep `secrets/compose.env` private: it is plain text on disk (directory `0700`, file `0600`) and git-ignored. Do not paste it, or `docker compose` debug output, into issues.

## Security properties

| Property | How | Verified |
|---|---|---|
| Images pinned | Multi-arch index digests (PostgreSQL 18.7 Alpine, RustFS 1.0.7) | Smoke test |
| Nothing listens beyond loopback | Only RustFS's S3 port is published, on the literal `127.0.0.1`; PostgreSQL publishes nothing | Smoke test; also fails on a deliberately mutated `compose.yaml` |
| No default credentials | Random credentials from `init-secrets.sh`; RustFS rejects its well-known default and a wrong secret; PostgreSQL rejects a wrong or missing password over TCP | Smoke test |
| Fail closed on missing secrets | No secrets file: `compose.sh` refuses. Unset variable: Compose refuses to start. Empty value: no secret file is mounted and RustFS refuses to start (`*_FILE` unreadable). Without the `*_FILE` variables RustFS would silently use its default credential (ADR-0002) | Smoke test |
| Secrets stay out of metadata | Passed as Compose secrets, read through `*_FILE`; inside the container each file is `0400` and owned by the service user; values do not appear in `docker inspect` or `docker compose config` | Smoke test |
| No update check | `RUSTFS_CHECK_UPDATE=false`: by default RustFS 1.0.7 looks up `version.rustfs.com` at start-up; with the switch off, no DNS query or connection was seen in 120 s idle plus S3 operations (packet capture, 2026-12-10) | Smoke test checks the setting; the capture is manual (telemetry inventory) |
| Admin console off | `RUSTFS_CONSOLE_ENABLE=false` (the image enables the console by default) | Smoke test: port 9001 does not answer |
| PostgreSQL isolated | Only on the `internal` network (`internal: true`: no outbound access, no published ports) | Smoke test |
| Reduced privileges | Both containers drop all capabilities and set `no-new-privileges`; PostgreSQL runs as uid 70, RustFS as uid 10001 | Services start and pass health checks |

## Known limitations

- **RustFS has outbound network access.** A port can be published only from a non-internal network, so RustFS also joins the `published` network, which can reach the outside. With the update check off, no outbound traffic was observed (see "No update check"); the telemetry inventory (W2) records the measurement.
- **The PostgreSQL password is set when its volume is first created.** Generating new secrets later breaks the login until `down -v` (which deletes all data). No rotation command exists yet.
- **Single superuser.** Per-service database roles (Polaris, Dagster) come with those services (W3, W7).
- **No resource limits yet.** Memory and CPU are measured in W2 (input to ADR-0004 stage 2 sizing).
- `init-secrets.sh` and `compose.sh` are interim; the CLI's `init` and `up` (planned) will replace them. Names (`morrow-glow`, `MG_*`) are provisional under D001.
- Secrets live in an environment file because Compose applies the owner and mode settings for secrets only to secrets that come from environment variables; secrets read from files are bind-mounted with host ownership and are unreadable for non-root services (checked with Compose v5.7.1).
