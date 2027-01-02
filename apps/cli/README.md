# CLI

Status: preview. The binary name `morrow-glow` is provisional (decision D001). Implemented: `--help`, `--version`, `up`, `status`, `down`, `token`, a minimal `doctor`, `extract dbt` and `extract dlt`. The other commands in `GRAND_DESIGN.md` §3 (`init`, `demo seed`, `demo verify`) are planned.

```sh
cargo run -q -p morrow-glow-cli -- up                         # start everything; prints the one URL
cargo run -q -p morrow-glow-cli -- token                      # the access token for the sign-in
cargo run -q -p morrow-glow-cli -- status
cargo run -q -p morrow-glow-cli -- down                       # stop; data and credentials are kept
cargo run -q -p morrow-glow-cli -- doctor                     # project from COMPOSE_PROJECT_NAME, else morrow-glow
cargo run -q -p morrow-glow-cli -- doctor --project NAME
cargo run -q -p morrow-glow-cli -- extract dbt --target-dir DIR --catalogs demo/dbt/catalogs.yml --environment playground
cargo run -q -p morrow-glow-cli -- extract dlt --run-dir DIR --environment playground
```

## `up`, `status`, `down`, `token`

The Playground as one product (founder decision 2026-12-25): one command, one URL. Run them anywhere inside a checkout; they need Docker with the Compose and Buildx plugins (`docker buildx version`); `up` does not check for Buildx itself yet, and building the images stops without it.

- `up` installs what is missing and starts every service, waiting until each is healthy; then it prints the URL of the web UI, `http://127.0.0.1:8000`, the only published port. In a terminal the first run asks what to install (ADR-0028): the edition (Light), then **Full install** or **Select features** (Metrics, Ontology), and shows the disk space and time before it begins. Later runs ask nothing and build only what changed.
  1. It generates the credentials once (`deployments/compose/secrets/compose.env`, kept on later runs).
  2. It builds the images from the checkout (`deployments/compose/scripts/images.sh`): `morrow-glow` for the Control Plane and the web UI, `morrow-glow-dagster` for Dagster's daemon and webservers, `morrow-glow-pipeline` for the pipeline code.
  3. It writes the synthetic demo data into `data/local/landing` from inside the pipeline image (files already there are verified, not rewritten).
  4. It starts the services, without the developers' override files (`compose.dev.yaml` and the like).

  The installation of the ontology begins in the background after step 2 and goes on after `up` has ended.
- Options of `up`: `--select` asks again; `--with all|none|metrics,ontology` chooses without asking; `--yes` asks nothing and takes the kept choice, or everything; `--rebuild` builds the images from the beginning (not the ontology, which is the same pinned source each time). Without a terminal nothing is asked and everything is installed.
- One bar shows the progress. The full output is in `data/local/up.log`, the ontology's in `data/local/ontology.log`.
- `status` prints one line per part (web UI, Control Plane API, pipeline, catalog, object storage, setup jobs) and how far the ontology is; exit status 1 if a part is not running or not healthy.
- `down` stops an installation in the background, removes the containers and keeps the volumes and the credentials; `up` continues where it was. Deleting the data is a developer's step (`deployments/compose/scripts/reset.sh`).
- `token` prints the access token that the web UI's sign-in asks for.

Settings, as for the scripts: `MG_WEB_PORT`, the host port of the web UI (default 8000, the web UI's port inside its container, `MG_WEB_CONTAINER_PORT` in `config/defaults.env`), `MG_COMPOSE_SECRETS_DIR`, `MG_LANDING_DIR`, `MG_ONTOLOGY_DIR`, `COMPOSE_PROJECT_NAME`, and `MG_BUILD_CA_BUNDLE` behind a TLS-intercepting proxy. The first run takes about 6 minutes and the download of the service images; compiling Open Ontologies takes about 11 minutes more, in the background (measured on 2027-01-01 with 4 processors). Later runs take about 10 seconds while the stack runs and up to a minute after `down`. End-to-end test: `deployments/compose/tests/one-command.sh`.

## `doctor`

Checks a running Playground (the Compose stack in `deployments/compose/`) against the local runtime rules of `GRAND_DESIGN.md` §3. It prints one line per check (`ok`, `warn`, `FAIL`, `skip`) and a summary. Exit status 1 if any check fails, 2 on a usage error, 0 otherwise. A project without containers is skipped, not failed.

| Check | Applies to | Fails when |
|---|---|---|
| `docker`, `compose` | the machine | the Docker daemon or the Compose plugin cannot be reached (versions are reported next to the tested ones) |
| `ports` | every container of the project | a port is published on anything other than a loopback address (`0.0.0.0`, `::`, empty, or a LAN address) |
| `isolation` | every container | it uses the host network or runs privileged |
| `health` | every container | it is not running, or its health check is not `healthy` (a missing health check is a warning). A one-shot job (label `morrow-glow.role=job`) instead fails when it exited with a code other than 0, and warns while it has not finished |
| `credentials` | one-shot jobs, Polaris and other containers | a known credential variable has a value in the container's environment (`POSTGRES_PASSWORD`, `PGPASSWORD`, `RUSTFS_*_KEY`, `QUARKUS_DATASOURCE_PASSWORD`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, `POLARIS_BOOTSTRAP_CREDENTIALS`, the `MG_*` secrets; property spellings such as `quarkus.datasource.password` count too). Only the names are printed |
| `credentials` | RustFS | `RUSTFS_ACCESS_KEY`/`RUSTFS_SECRET_KEY` are plain environment variables, or no `*_FILE` is set (RustFS then falls back to its default credential) |
| `default-credential` | RustFS | a signed request with the well-known default credential is accepted (probe with `curl` inside the container) |
| `telemetry` | RustFS | `RUSTFS_CHECK_UPDATE` is not `false` (`docs/security/telemetry-inventory.md`) |
| `console` | RustFS | `RUSTFS_CONSOLE_ENABLE` is not `false` |
| `credentials` | PostgreSQL | `POSTGRES_HOST_AUTH_METHOD=trust`, `POSTGRES_PASSWORD` as a plain environment variable, or no password file |
| `password-required` | PostgreSQL | a TCP login without password to the container's network address succeeds (probe with `psql` inside the container) |
| `persistence` | Polaris | `POLARIS_PERSISTENCE_TYPE` is unset or `in-memory` (the catalog would be lost on restart); another type than `relational-jdbc` is a warning |
| `telemetry` | Polaris | `QUARKUS_OTEL_SDK_DISABLED=false`, or `OTEL_JAVA_DISABLED_RESOURCE_PROVIDERS` does not name the GCP resource detector, which looks up `metadata.google.internal` at start-up |
| `storage-types` | Polaris | warning: storage types other than S3 are enabled (the image enables GCS and Azure, whose credential chains look for a cloud metadata server) |

Containers are recognised by image (`rustfs/rustfs`, `postgres`, `apache/polaris`); the server checks of an image do not apply to a one-shot job that runs it (the Polaris database setup job runs the PostgreSQL image). The doctor calls the `docker` client, so it sees the same daemon and context as the user; it needs no extra dependency. It never prints environment values that may be secret, and it replaces control characters in text from the daemon.

Verified on 2026-12-10 with Docker Engine 29.9.3 and Compose v5.7.1 on linux/amd64: unit tests with a fake daemon; end-to-end tests that start real RustFS and PostgreSQL containers (`cargo test -- --ignored`); and on the Playground of `deployments/compose/` it reports 14 ok, then fails with exit 1 once the RustFS port is changed to all interfaces.

Polaris and one-shot jobs added on 2026-12-11: unit tests, end-to-end tests with a real Polaris container at its image defaults (fails `persistence` and `telemetry`, warns `storage-types`) and with jobs that exit 0 and 1; on the Playground with Polaris it reports 29 ok.

Not checked yet (planned): memory, disk, free ports and CPU architecture before start-up; image signatures; TLS and identity for exposed deployments; the Polaris root principal's secret and token signing keys; services added in later weeks (Dagster, ...), whose rules are added with each service.

## `extract dbt`

Reads the target directory of one dbt invocation (`manifest.json`, and `run_results.json` if present) and the project's `catalogs.yml`, and prints the records of ADR-0014 as JSON Lines on stdout: the models, seeds, snapshots and sources, their dependencies, the tables they write or read (by locator, unresolved), and the run with each node's status and test results. What is read, checked and returned is described in `connectors/dbt/README.md`.

| Option | Meaning |
|---|---|
| `--target-dir DIR` | the invocation's target directory |
| `--catalogs FILE` | the dbt project's `catalogs.yml` (maps dbt's database name to the catalog's warehouse) |
| `--environment NAME` | the environment in the canonical keys, e.g. `playground` |
| `--read-at YYYY-MM-DDTHH:MM:SSZ` | the read time recorded in the provenance; default: now. With a fixed time, the same files give the same bytes |

Each option is given once, in any order. Exit status 0 with the records on stdout; 1 with one JSON line `{"error":{"code":…,"artifact":…,"message":…}}` on stderr and nothing on stdout when an artifact is refused, and 1 without a message when stdout cannot be written (for example after `| head` closed the pipe); 2 on a usage error. It reads local files only: no network access, no credentials, no Docker.

```sh
cargo run -q -p morrow-glow-cli -- extract dbt \
  --target-dir connectors/dbt/tests/fixtures/demo-2026-12-13/failure \
  --catalogs demo/dbt/catalogs.yml --environment playground \
  --read-at 2026-12-13T13:00:00Z | head -3
```

Verified on 2026-12-13 (`apps/cli/tests/extract.rs`): on the recorded artifacts of the demo it prints exactly `connectors/dbt/tests/fixtures/demo-2026-12-13/*.expected.jsonl`; without `--read-at` only the read time differs; a refused artifact prints only the error; it runs inside a network namespace without network.

## `extract dlt`

Reads the run directory of one dlt load (`<runs dir>/<pipeline>/<load id>/`: the run report `load.json` and dlt's schema, written by the demo's ingestion into the `dlt-runs` volume and copied to the host with `demo/ingestion/scripts/export-runs.sh`) and prints the records of ADR-0014 as JSON Lines on stdout: the pipeline, the Bronze tables of its schema (by locator, unresolved, with their columns) and the run with the rows it loaded per table. What is read, checked and returned is described in `connectors/dlt/README.md`.

| Option | Meaning |
|---|---|
| `--run-dir DIR` | the load's run directory |
| `--environment NAME` | the environment in the canonical keys, e.g. `playground` |
| `--read-at YYYY-MM-DDTHH:MM:SSZ` | as for `extract dbt` |

Options, exit status and output are as for `extract dbt`.

```sh
cargo run -q -p morrow-glow-cli -- extract dlt \
  --run-dir connectors/dlt/tests/fixtures/demo-2026-12-13/runs/synthetic_retail_bronze/1797192900.3622572 \
  --environment playground --read-at 2026-12-13T21:00:00Z | head -3
```

Verified on 2026-12-13 (`apps/cli/tests/extract_dlt.rs`): on the run directories of two demo loads it prints exactly `connectors/dlt/tests/fixtures/demo-2026-12-13/*.expected.jsonl`; a refused report prints only the error; it runs inside a network namespace without network; and the 7 tables that the second load reports are, locator for locator, the 7 sources that `extract dbt` reports for the demo's dbt project.

Planned: writing the records to the registry instead of stdout.
