# Playground Compose base: PostgreSQL and RustFS

Status: **M0 / Week 2, first runtime piece.** This directory starts only the registry database (PostgreSQL) and the object store (RustFS) of the Playground profile. Nothing else of the platform runs yet. [`doctor`](../../apps/cli/README.md) checks a running stack (#11); the CLI `init`/`up` commands are planned, and Polaris and Iceberg follow in W3.

What "verified" means below: checked by [`scripts/smoke-test.sh`](scripts/smoke-test.sh) on Linux amd64 with Docker Engine 29.9.3 and Docker Compose v5.7.1 (2026-12-10; 42 checks re-run 2026-12-11). The arm64 images exist but are not tested yet.

## Use

Prerequisites: Docker Engine with the Compose plugin; `curl` for the smoke test.

```sh
deployments/compose/scripts/init-secrets.sh          # once: random credentials, git-ignored
deployments/compose/scripts/compose.sh up -d --wait  # start; returns when both services are healthy
deployments/compose/scripts/health.sh                # one line per service; exit 0 only if all are healthy
deployments/compose/scripts/compose.sh down          # stop; data volumes are kept
deployments/compose/scripts/reset.sh                 # dry run: lists what a reset would delete
deployments/compose/scripts/reset.sh --yes           # DELETE all data; credentials are kept
deployments/compose/scripts/reset.sh --yes --secrets # also delete the credentials (run init-secrets.sh again)
deployments/compose/scripts/smoke-test.sh            # acceptance test in a separate, throwaway project, about 50 s
```

`compose.sh` is `docker compose` with this directory's `compose.yaml` and the generated secrets file; any `docker compose` subcommand works.

| Service | Reach it at | Credentials |
|---|---|---|
| RustFS S3 API | `http://127.0.0.1:9000`, path-style addressing (`MG_RUSTFS_S3_PORT` changes the port) | `MG_RUSTFS_ACCESS_KEY` / `MG_RUSTFS_SECRET_KEY` in `secrets/compose.env` |
| PostgreSQL | No published port. `scripts/compose.sh exec postgres psql -U postgres` (Unix socket, peer authentication); services on the internal network use TCP with the password | `MG_POSTGRES_PASSWORD` in `secrets/compose.env` |

## Health and reset

| Command | What it does | Verified |
|---|---|---|
| Container health checks | PostgreSQL: `pg_isready`. RustFS: `GET /health` on its S3 port. While a service starts, probes run every second for up to 60 s and failures do not count; afterwards every 5 s, and three failures in a row (about 25 s) mark it `unhealthy` | Smoke test: every service defines a health check; both services frozen with `SIGSTOP` are marked unhealthy within 60 s and healthy again after `SIGCONT` |
| `scripts/health.sh [--wait SECONDS]` | Prints `SERVICE STATE HEALTH` for every service in `compose.yaml`; exit 0 only if all are running and healthy, 1 otherwise (missing, stopped, starting, unhealthy) | Smoke test: exit 0 when healthy, 1 with both services named when frozen, 1 when the services are missing, 0 after recovery with `--wait` |
| `scripts/reset.sh` | Without `--yes`: lists the project's containers, volumes and networks and changes nothing. With `--yes`: `down --volumes --remove-orphans`, then checks that nothing labelled with the project is left. `--secrets` also deletes the secrets file. Only this Compose project is touched, and it works without the secrets file | Smoke test: the dry run keeps data; `--yes` removes containers and volumes, the restarted stack is empty and the kept PostgreSQL password still works; `--secrets` removes the file |

`compose.sh up -d --wait` already waits for the health checks; `health.sh` is for checking a running stack later.

## Resources

Measured on 2026-12-10 (linux/amd64, Docker Engine 29.9.3), 20 s after both services were healthy, with an empty store. These numbers are input to the ADR-0004 stage 2 sizing; data, Polaris (W3) and Dagster (W7) will add to them.

| | PostgreSQL | RustFS |
|---|---|---|
| Memory (`docker stats`) | about 37 MiB | about 25 MiB (about 60 MiB after a 24 MiB upload in the W2 spike) |
| CPU at idle | below 0.1 % | below 0.1 % |
| Volume after first start | about 41 MB | about 7 kB |
| Image size on disk | 449 MB | 502 MB |
| Host ports | none | `127.0.0.1:9000` (S3; `MG_RUSTFS_S3_PORT`) |

From `up -d --wait` to both services healthy: about 3 s with the images present. For comparison, Polaris 1.9.1 used about 320–340 MiB in the W2 compatibility spike.

Keep `secrets/compose.env` private: it is plain text on disk (directory `0700`, file `0600`) and git-ignored. Do not paste it, or `docker compose` debug output, into issues.

## Security properties

| Property | How | Verified |
|---|---|---|
| Images pinned | Multi-arch index digests (PostgreSQL 18.7 Alpine, RustFS 1.0.7) | Smoke test |
| Nothing listens beyond loopback | Only RustFS's S3 port is published, on the literal `127.0.0.1`; PostgreSQL publishes nothing | Smoke test; also fails on a deliberately mutated `compose.yaml` |
| No default credentials | Random credentials from `init-secrets.sh`, which stops without writing anything if no random value can be generated; RustFS rejects its well-known default and a wrong secret; PostgreSQL rejects a wrong or missing password over TCP, on loopback and on its network address | Smoke test; the last two checks also fail on deliberately mutated scripts and `compose.yaml` (2026-12-11) |
| Fail closed on missing secrets | No secrets file: `compose.sh` refuses. Unset variable: Compose refuses to start. Empty value: no secret file is mounted and RustFS refuses to start (`*_FILE` unreadable). Without the `*_FILE` variables RustFS would silently use its default credential (ADR-0002) | Smoke test |
| Secrets stay out of metadata | Passed as Compose secrets, read through `*_FILE`; inside the container each file is `0400` and owned by the service user; values do not appear in `docker inspect` or `docker compose config` | Smoke test |
| No update check | `RUSTFS_CHECK_UPDATE=false`: by default RustFS 1.0.7 looks up `version.rustfs.com` at start-up; with the switch off, no DNS query or connection was seen in 120 s idle plus S3 operations (packet capture, 2026-12-10) | Smoke test checks the setting; the capture is manual (telemetry inventory) |
| Admin console off | `RUSTFS_CONSOLE_ENABLE=false` (the image enables the console by default) | Smoke test: port 9001 does not answer |
| PostgreSQL isolated | Only on the `internal` network (`internal: true`: no outbound access, no published ports) | Smoke test |
| Reduced privileges | Both containers drop all capabilities and set `no-new-privileges`; PostgreSQL runs as uid 70, RustFS as uid 10001 | Services start and pass health checks |

## Known limitations

- **RustFS has outbound network access.** A port can be published only from a non-internal network, so RustFS also joins the `published` network, which can reach the outside. With the update check off, no outbound traffic was observed (see "No update check"); the telemetry inventory (W2) records the measurement.
- **The PostgreSQL password is set when its volume is first created.** Generating new secrets later breaks the login until `reset.sh --yes` (which deletes all data); `reset.sh --yes --secrets` does both in the right order. No rotation command exists yet.
- **A reset cannot be undone.** There is no backup command yet; the dry run shows what would be deleted.
- **Single superuser.** Per-service database roles (Polaris, Dagster) come with those services (W3, W7).
- **No resource limits yet.** Idle measurements are under "Resources"; limits come once the full Playground has been measured.
- `init-secrets.sh` and `compose.sh` are interim; the CLI's `init` and `up` (planned) will replace them. Names (`morrow-glow`, `MG_*`) are provisional under D001.
- Secrets live in an environment file because Compose applies the owner and mode settings for secrets only to secrets that come from environment variables; secrets read from files are bind-mounted with host ownership and are unreadable for non-root services (checked with Compose v5.7.1).
