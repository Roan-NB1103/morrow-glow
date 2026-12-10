# CLI

Status: preview. The binary name `morrow-glow` is provisional (decision D001). Implemented: `--help`, `--version` and a minimal `doctor`. The other commands in `GRAND_DESIGN.md` §3 (`init`, `up`, `demo seed`, `demo verify`, `status`, `down`) are planned.

```sh
cargo run -q -p morrow-glow-cli -- doctor                     # project from COMPOSE_PROJECT_NAME, else morrow-glow
cargo run -q -p morrow-glow-cli -- doctor --project NAME
```

## `doctor`

Checks a running Playground (the Compose stack in `deployments/compose/`) against the local runtime rules of `GRAND_DESIGN.md` §3. It prints one line per check (`ok`, `warn`, `FAIL`, `skip`) and a summary. Exit status 1 if any check fails, 2 on a usage error, 0 otherwise. A project without containers is skipped, not failed.

| Check | Applies to | Fails when |
|---|---|---|
| `docker`, `compose` | the machine | the Docker daemon or the Compose plugin cannot be reached (versions are reported next to the tested ones) |
| `ports` | every container of the project | a port is published on anything other than a loopback address (`0.0.0.0`, `::`, empty, or a LAN address) |
| `isolation` | every container | it uses the host network or runs privileged |
| `health` | every container | it is not running, or its health check is not `healthy` (a missing health check is a warning) |
| `credentials` | RustFS | `RUSTFS_ACCESS_KEY`/`RUSTFS_SECRET_KEY` are plain environment variables, or no `*_FILE` is set (RustFS then falls back to its default credential) |
| `default-credential` | RustFS | a signed request with the well-known default credential is accepted (probe with `curl` inside the container) |
| `telemetry` | RustFS | `RUSTFS_CHECK_UPDATE` is not `false` (`docs/security/telemetry-inventory.md`) |
| `console` | RustFS | `RUSTFS_CONSOLE_ENABLE` is not `false` |
| `credentials` | PostgreSQL | `POSTGRES_HOST_AUTH_METHOD=trust`, `POSTGRES_PASSWORD` as a plain environment variable, or no password file |
| `password-required` | PostgreSQL | a TCP login without password to the container's network address succeeds (probe with `psql` inside the container) |

Containers are recognised by image (`rustfs/rustfs`, `postgres`). The doctor calls the `docker` client, so it sees the same daemon and context as the user; it needs no extra dependency. It never prints environment values that may be secret, and it replaces control characters in text from the daemon.

Verified on 2026-12-10 with Docker Engine 29.9.3 and Compose v5.7.1 on linux/amd64: unit tests with a fake daemon; end-to-end tests that start real RustFS and PostgreSQL containers (`cargo test -- --ignored`); and on the Playground of `deployments/compose/` it reports 14 ok, then fails with exit 1 once the RustFS port is changed to all interfaces.

Not checked yet (planned): memory, disk, free ports and CPU architecture before start-up; image signatures; TLS and identity for exposed deployments; services added in later weeks (Polaris, Dagster, ...), whose rules are added with each service.
