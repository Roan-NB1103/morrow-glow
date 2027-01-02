# Scripts and tests

> What each script is responsible for, what it reads and writes, and which tests hold it to that. Counts are of test functions on 2026-12-26 (`#[test]`, `#[tokio::test]`, `#[laravel::test]`, `def test_`). "No test" is stated where it is so.
> Who a script is for (ADR-0018): **users** run only the `morrow-glow` command or UI actions; **developers** run the scripts below; **container** scripts run inside images and are not called by hand.

## Scripts

### Product and preview

| Script | For | Responsibility | Inputs | Outputs / exit | Tested by |
|---|---|---|---|---|---|
| `morrow-glow` (`apps/cli`) | users | `up`, `status`, `down`, `token`, `doctor`, `extract` ([components](components.md#the-command-appscli-rust)) | checkout, Docker | stack, one URL; non-zero on failure | `apps/cli/tests/*`, `deployments/compose/tests/one-command.sh` |
| `.devcontainer/preview.sh` | founder (Codespaces) | `setup` builds the command; `start` runs `up` once and queues the first run; `token`, `switch BRANCH`, `status` | `CODESPACE_NAME`, `GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN` | `data/local/preview/<command>.log`, one line per step; `switch` exits 1/2/3 on uncommitted changes / bad name / `.devcontainer` change | run by hand in a codespace (2026-12-26); no automated test |

### Stack (`deployments/compose/`)

| Script | For | Responsibility | Inputs | Outputs / exit | Tested by |
|---|---|---|---|---|---|
| `scripts/init-secrets.sh` | developers, `up` | generate random credentials once; add new ones, never change existing | `MG_COMPOSE_SECRETS_DIR` (tests) | `secrets/compose.env` (dir 0700, file 0600) | `smoke-test.sh` |
| `scripts/images.sh [pipeline] [app] [ontology]` | developers, `up` | build the three own images from the checkout, and the ontology's engine as a file | `MG_BUILD_CA_BUNDLE` (build secret), `MG_ONTOLOGY_DIR` | `morrow-glow:local`, `morrow-glow-dagster:local`, `morrow-glow-pipeline:local` | `one-command.sh` |
| `scripts/compose.sh ARGS` | developers, tests | `docker compose` with the secrets file and `compose.dev.yaml` (RustFS S3 on loopback) | secrets file | as docker compose; fails without secrets | `smoke-test.sh` |
| `scripts/health.sh [--wait S]` | developers | one line per service: state and health; jobs healthy when exited 0 | Compose project | exit 0 when all healthy | `smoke-test.sh` |
| `scripts/reset.sh [--yes] [--secrets]` | developers | dry run by default; remove containers, networks, volumes (and secrets) | Compose project | removal list; exit 1 if something remains | `smoke-test.sh` |
| `scripts/control-plane.sh up\|build\|token` | developers | Control Plane and web UI on the stack | secrets, images | running services, token | `tests/control-plane.sh` |
| `scripts/backup.sh keygen\|create` | developers | encrypted archive of secrets, Polaris catalog, RustFS objects (age) | recipient key | archive | `tests/backup-restore.sh` |
| `scripts/restore.sh [--verify]` | developers | restore into an empty project, or verify an archive | identity, archive | restored project | `tests/backup-restore.sh` |
| `scripts/smoke-test.sh` | developers, CI | acceptance of PostgreSQL, RustFS, Polaris in a throwaway project | Docker, curl | exit 0 only if every check passes (102 checks) | — (it is the test) |
| `polaris/db-setup.sh` | container | Polaris role, database, schema; idempotent | secret files | database | `smoke-test.sh` |
| `dagster/db-setup.sh` | container | Dagster's instance storage: role and database `dagster`; idempotent | secret files | database | `demo/dagster/tests/integration.sh` |
| `polaris/run.sh server\|bootstrap` | container | start Polaris; bootstrap realm `POLARIS` once | secret files | server, realm | `smoke-test.sh` |
| `lakehouse/bootstrap.sh` | container | per environment a bucket, a catalog without credential vending and its principals, granted on that catalog only (checked); namespaces, tables; idempotent | secret files, `MG_ENVIRONMENT_NAMES`, `tables/*.json` | catalog state; principals' secrets | `smoke-test.sh` |
| `backup/lib.sh`, `backup/archive.py` | backup scripts | shared functions; archive format | — | — | `tests/backup-restore.sh` |

### Pipelines (`demo/`)

| Script | For | Responsibility | Inputs | Outputs / exit | Tested by |
|---|---|---|---|---|---|
| `generator/generate.py generate\|verify\|check-config` | `up`, developers | deterministic daily batches of 7 tables with manifest, SHA-256, ground truth | `generator.toml` (seed, days, CDC, lifecycle) | `data/local/landing/<date>/`; verify exits non-zero on a mismatch | `generator/tests/test_generate.py` (68) |
| `ingestion/ingest.py batches\|load\|sync\|status\|check-config\|schema` | Dagster, developers | check each batch against its manifest; append new files to Bronze once; write run reports | landing dir, `bronze.toml`, secret files | Bronze tables, `mg_load_commits`, `<dlt-runs>/<pipeline>/<load id>/load.json` | `ingestion/tests/test_ingest.py` (92), `ingestion/tests/integration.sh` |
| `ingestion/scripts/ingest.sh` | developers | `ingest.py` in a container as `mg_writer` | as above | as above | `ingestion/tests/integration.sh` |
| `ingestion/scripts/export-runs.sh DIR` | developers | copy run reports out for `morrow-glow extract dlt` | dlt-runs volume | DIR | no test |
| `ingestion/scripts/install-packages.sh`, `lock.sh` | developers, image build | install / re-lock packages with hashes | `requirements.txt` / `.in` | site dir / lockfile | image build |
| `dbt/scripts/dbt.sh ARGS` | developers | dbt in a container as `mg_writer` (or `--reader`) | stack with Bronze | dbt output | `dbt/tests/integration.sh` |
| `dbt/scripts/rebuild.sh SUFFIX` | developers | rebuild Silver and Gold from Bronze into new namespaces and compare | Bronze | comparison report; non-zero on difference | `dbt/tests/integration.sh` |
| `dbt/scripts/docs.sh OUT` | developers | dbt docs site as `mg_reader` | stack | static site | no test |
| `dbt/scripts/render_config.py` | `entry.sh` here and in `dagster/scripts` | fill `profiles.yml.in` and `catalogs.yml` with secrets, ports and region | secret files, `config/defaults.env` | `profiles.yml`, `catalogs.yml` | `dbt/tests/test_render_config.py` (3) |
| `dbt/scripts/entry.sh`, `install-runtime.sh` | container, image build | dbt with the rendered profile; dbt-oss, DuckDB library and extensions with checksums | secret files, `runtime/*.sha256` | runtime dir | image build, `dbt/tests/integration.sh` |
| `dagster/scripts/entry.sh` | container | code location start: dbt profile, project copy, environment | secret files | gRPC server on 4000 | `dagster/tests/integration.sh` |
| `dagster/scripts/with-db-password.sh` | container | starts a Dagster process with the instance storage password (Dagster reads only variables) | secret file | the process | `dagster/tests/integration.sh` |
| `dagster/scripts/dagster.sh up\|launch\|maintain\|stop\|export-runs\|prune-runs` | developers | Dagster on the stack; queue runs from the command line | stack | run ID | `dagster/tests/integration.sh` |
| `dagster/scripts/dbt_docs.py` | `dagster-code`: `entry.sh`, once at the start and then in the background | write the dbt docs site again after a run or a change of a saved model | dbt project → `docs/` on the dbt-runs volume | a failure is a warning, tried again after 30 s, then less often; the site before stays | `dagster/tests/test_dbt_docs.py` (7) |
| `dagster/scripts/dbt_runs.py` | maintenance job | list, export, prune the dbt run directories | dbt-runs volume | kept newest N | `dagster/tests/test_dbt_runs.py` (11) |
| `dagster/scripts/install-packages.sh`, `lock.sh` | image build, developers | packages with hashes | lockfile | site dir / lockfile | image build |

### Repository tools (`tools/`)

| Script | Responsibility | Tested by |
|---|---|---|
| `domains.py` | render `config/domains.toml` into every managed block (ADR-0009) | its `--check` mode in CI |
| `license_watch.py` | inventory licenses vs recorded ones; a change fails | CI (`license-watch.yml`); `tests/test_license_watch.py` (2) |
| `cargo-deny.sh` | Rust licenses, bans, sources (offline), advisories | pre-commit / CI |
| `npm_lockfile.py` | web lockfile: registry, integrity, license allow lists | pre-commit |
| `web-check.sh` | web formatting, lint, type check | pre-commit; CI (`web.yml`) |
| `defaults.py` | check `config/defaults.env` against its rules: units, sources, ranges, no secrets (ADR-0022) | `tests/test_defaults.py` (10) |
| `magic_numbers.py` | report bare numbers in code, and fail pre-commit on one (`check`); exceptions with reasons in `magic_numbers_allow.toml` (ADR-0022) | `tests/test_magic_numbers.py` (29) |
| `observe-egress.sh`, `observe-egress-test.sh` | observe a container's outbound traffic; self-test | `observe-egress-test.sh` |
| `frame/start.sh`, `frame/open-ontologies.sh` | developer start from source; build pinned Open Ontologies | by hand |
| `claude-hooks/install.py`, `japanese-guard.py` | the founder's Japanese-output guard for Claude Code | `claude-hooks/tests/test_japanese_guard.py` (17) |

## Tests

### Unit and component tests

| Suite | Count | What it guarantees | Run |
|---|---|---|---|
| `apps/cli` (unit in `src/`) | 42 | argument parsing, compose arguments, step handling, doctor rules (loopback ports, default credentials, credentials in plain environment) on described containers | `cargo test -p morrow-glow-cli` |
| `apps/cli/tests/cli.rs` | 7 | `--help`, `--version`, exit codes of the binary | same |
| `apps/cli/tests/doctor_docker.rs` | 7 | doctor against real containers (loopback ports, privileged, health) | same (needs Docker) |
| `apps/cli/tests/extract.rs`, `extract_dlt.rs` | 5 + 5 | `extract` on the committed demo fixtures; sorted, stable output | same |
| `apps/web` (unit) | 6 | `served_hosts`, token file handling | `cargo test` in `apps/web` |
| `apps/web/tests/*` | 53 | each page passes the Control Plane's answer to its page and shows the error state when it fails (faked Control Plane); routes need a session; Host check; the model editor's routes keep a refusal's status and reason and refuse other sites | same |
| `crates/control-plane` (unit) | 11 | configuration parsing, loopback refusal | `cargo test -p morrow-glow-control-plane` |
| `crates/control-plane/tests/*` | 65 | HTTP: token and Host guards, error shapes, pagination (`http.rs` 9); overview 3, catalog 3, metrics 7, ontology 8 (real Open Ontologies binary when present), runs 11 (faked Dagster GraphQL), model editor 16 (faked service), store 3; the page sizes and lengths in the code equal `openapi.json` (`openapi_limits.rs` 3) | same |
| `crates/connector-sdk` | 12 | bounded strict reading, record sorting, SHA-256 vectors, time format | `cargo test -p morrow-glow-connector-sdk` |
| `crates/defaults/tests/values.rs` | 1 | the build-time constants equal `config/defaults.env` | `cargo test -p morrow-glow-defaults` |
| `crates/docker-gate/tests/rules.rs` | 7 | the filter's rules against the requests docker-py 7.2.0 sends; 46 widening or malformed requests refused | `cargo test -p morrow-glow-docker-gate` |
| `crates/metadata-core` | 21 | canonical key round-trips, UUID v7 checks | `cargo test -p morrow-glow-metadata-core` |
| `connectors/dbt` | 4 + 18 | demo fixtures give the expected records (6); malformed or unsupported input is refused with a stable code (12) | `cargo test -p morrow-glow-connector-dbt` |
| `connectors/dlt` | 14 | demo fixtures (5); refusals (9) | `cargo test -p morrow-glow-connector-dlt` |
| `demo/generator/tests/test_generate.py` | 81 | identical output for a seed on Python 3.11–3.14 (golden files), manifests, SCD2 and CDC cases, lifecycle | `python3 -m unittest` in `demo/generator` |
| `demo/ingestion/tests/test_ingest.py` | 112 | configuration, batch checks, capture modes, mode switch, commit records, refusals | in `demo/ingestion` |
| `demo/dbt/tests/test_render_config.py` | 3 | ports, region and secrets reach dbt's profile; no secret reaches `catalogs.yml` | in `demo/dbt` |
| `demo/dbt/tests/test_editor.py` | 47 | how the editor reads SQL: names, schemas, `WITH`, `CREATE TABLE … AS`, refused functions and templates, the generated model | in `demo/dbt` |
| `demo/dbt/tests/test_metrics.py` | 24 | metrics: which questions are refused, exact periods, incomplete days, currencies, repeated keys, hostile filter values; with dbt, MetricFlow and DuckDB from the image: every metric by every dimension equals direct SQL, and the golden results | in `demo/dbt`; without the image's tools the second part is skipped, `demo/dagster/tests/integration.sh` runs it all |
| `demo/dbt/tests/test_own_metrics.py` | 24 | people's own metrics: what a table means, forms that are refused, names and labels that try to reach the SQL, sums, averages and ratios equal direct SQL, versions, what is in use is not deleted, old tables, saved charts | in `demo/dbt`; as `test_metrics.py` |
| `demo/dagster/tests/test_dbt_docs.py` | 7 | the dbt docs site: settings moved to a file, replaced whole, a failure keeps the old one, what makes a new one | in `demo/dagster` |
| `demo/dagster/tests/test_dbt_runs.py` | 11 | listing and pruning of dbt run directories | in `demo/dagster` |
| `.devcontainer/tests/test_watchdog.py` | 6 | the Codespaces watchdog workflow's stop logic (stub) | `python3 -m unittest` |
| dbt tests (in the dbt project) | ~200 | unique, not-null, accepted values, relationships, SCD2 windows, CDC rules, deleted products keep sales; each one a Dagster asset check | every `retail_daily` run; `dbt build` |
| dbt unit tests (`_gold_unit_tests.yml`) | — | SCD2 deterministic fixture | `dbt build` |

### End-to-end tests (real containers, throwaway Compose project)

| Script | What it guarantees |
|---|---|
| `deployments/compose/scripts/smoke-test.sh` | the lakehouse: services healthy, loopback only, no default credentials, catalog without credential vending, principals' least privilege, persistence across restart (102 checks) |
| `demo/ingestion/tests/integration.sh` (+ `check_bronze.py`, `check_commits.py`, `check_snapshots.py`, `catalog_gate.py`) | incremental loads in two steps, each file loaded once, changed files refused, a load killed in the middle completes without duplicates; Bronze equals the landing batches |
| `demo/dbt/tests/integration.sh` (+ `check_silver.py`, `check_gold.py`, `check_asof.py`, `check_metrics.py`, `check_packages.py`, `capture_scenario.py`) | Silver and Gold equal values computed independently from the landing files; as-of reads; golden metric; vendored packages only; capture-mode scenario |
| `demo/dagster/tests/integration.sh` (+ `check_assets.py`, `ui_hosts.mjs`) | the asset graph, a full `retail_daily` run, failure and retry, the read-only webserver refuses mutations; the model editor: run, save, build alone, build twice, delete, and queries that try to write, read files or reach secrets (302 checks) |
| `crates/control-plane/tests/objects/run.sh` (+ `../objects_live.rs`) | the Control Plane's object store reader on the pinned RustFS (setup with curl in the RustFS container, nothing else needed but docker and cargo): ranges, past the end and an empty object (IF-S3-3), a missing key, and refusals with their S3 codes for another environment's bucket, a wrong secret and an unknown key (IF-S3-4) |
| `crates/docker-gate/tests/docker/run.sh` (+ `check.py`) | the Docker API filter on a real Docker daemon: an allowed run end to end; 9 widening creates, a pull, an exec and calls on a container made outside the gate refused, with no container created; inside the run, a read-only root, `noexec` on tmpfs, no network out and a non-root user (26 checks) |
| `deployments/compose/tests/control-plane.sh` | the Control Plane reads the pipeline's run volumes while it runs; starts, follows and cancels runs, also late in their start |
| `deployments/compose/tests/one-command.sh` | `morrow-glow up` from a checkout: every service healthy, only `127.0.0.1:8000` published, token sign-in, each page shows data, not the error state; the ontology arrives in the background; a second `up` builds nothing; `--with none` |
| `deployments/compose/tests/backup-restore.sh` | backup, restore into an empty project and verify; key handling |

### Where tests are missing

- `.devcontainer/preview.sh`: no automated test (the `setup` → `start` order was checked by hand on 2026-12-26).
- `demo/ingestion/scripts/export-runs.sh`, `demo/dbt/scripts/docs.sh`: no test.
- The web UI's React pages: type check and lint only; no component or accessibility tests yet (`AGENTS.md` asks for them for TypeScript).
- GitHub CI runs, on every PR and push to `main`, the repository-hygiene checks (`ci.yml`), the Rust checks (`rust.yml`), the web checks (`web.yml`), the demo's unit tests (`demo.yml`) and the dependency inventory check (`license-watch.yml`, which also compares the licenses online every week). When their files change it runs the smoke test (`integration.yml`) and the backup and restore test (`backup-restore.yml`). It does not run the ingestion, dbt, Dagster and docker-gate integration tests. The Codespaces watchdog is staged in `.github/workflows-pending/`: it needs a token first.
