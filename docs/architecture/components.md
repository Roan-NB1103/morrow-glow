# Components

> Each service as a tree of the modules that implement it, with its inputs, outputs and the decision that shapes it. Paths are relative to the repository root. State as of 2026-12-26; see [overview](overview.md) for the implementation state colours.
> When a module's own doc comment (`//!` in Rust, the module docstring in Python, the header comment in sh) disagrees with this page, the code is right and this page is out of date: fix this page.

## The command: `apps/cli` (Rust)

Users start and stop the product with it; developers also use `doctor` and `extract`. Decided in ADR-0019 (packaging), ADR-0018 (scripts are developer tools; users get the CLI or UI actions).

```text
apps/cli/src
├── main.rs      argument parsing, dispatch, exit codes
├── stack.rs     up · status · down · token: the stack as one product
│                up = credentials once → images.sh → generator → compose up --wait
├── features.rs  what to install: the questions, the saved choice (ADR-0028)
├── progress.rs  the one progress bar, read from the output of docker build
├── install.rs   the ontology's installation in the background
├── docker.rs    calls to the docker client (no Docker API crate)
├── doctor.rs    runtime rules of GRAND_DESIGN §3 on a running stack:
│                loopback-only ports, no host network or privileged mode, health
└── extract.rs   extract dbt | extract dlt: the ADR-0014 extractors as commands
```

| Command | Reads | Writes / effect | Exit |
|---|---|---|---|
| `up` | the checkout, Docker | `deployments/compose/secrets/` (once), images, `data/local/landing/`, containers | 0 when every service is healthy |
| `status` | Docker | one line per service | 0 |
| `down` | Docker | stops containers, keeps volumes and data | 0 |
| `token` | the token volume | prints the per-install access token | 0 |
| `doctor` | Docker | report of rule violations | non-zero on a violation |
| `extract dbt DIR`, `extract dlt DIR` | a dbt target or dlt run directory | JSON Lines records | non-zero on invalid input |

Tests: `apps/cli/tests/` (see [scripts and tests](scripts-and-tests.md)).

## Web UI: `apps/web` (Laravel Rust + React)

A client of the Control Plane only (ADR-0017). The server renders Inertia pages; React components draw them. It holds no data of its own beyond the session.

```text
apps/web
├── src
│   ├── main.rs, server.rs, app.rs   server start; middleware order; TrustHosts
│   ├── routes/web.rs                URL → handler (all but /sign-in need a session)
│   └── http
│       ├── token.rs                 reads the per-install token file on each use
│       ├── middleware
│       │   ├── sign_in.rs           loopback_hosts_only + served_hosts (Host check),
│       │   │                        session required (ADR-0011 Local mode)
│       │   └── handle_inertia_requests.rs   shared page props
│       └── handlers
│           ├── control_plane.rs     requests to the Control Plane with the bearer
│           │                        token; failures become the page's error state
│           ├── session.rs           sign-in form, token check, sign-out
│           ├── overview.rs · catalog.rs (catalog + lineage) · metrics.rs
│           ├── ontology.rs · agent_audit.rs · features.rs
│           ├── pipelines.rs         list, Run now, cancel
│           ├── editor.rs            model editor: query, save, delete, run a model
│           └── run_logs.rs          one run: events, raw output, cancel; the newest
│                                    runs for the bar on every page
└── resources/js
    ├── pages        SignIn · Overview · Catalog · Lineage · Pipelines ·
    │                PipelineRun · Editor · Ontology · Metrics ·
    │                MetricExplore · MetricDefine · MetricChart ·
    │                TableMeanings · TableMeaning · AgentAudit · Error
    └── components   OntologyGraph (d3-force on SVG) · DbtRunChart ·
                     MetricExplorer (questions and answers) · MetricPlot ·
                     MetricTables · MetricFilter(s) · SaveChart · ConfirmDelete · LogViewer · ControlPlaneError · SqlEditor
                     (CodeMirror) · TableBrowser · FirstLoad · Hints · ResultTable ·
                     InstallProgress (the ontology while it is installed) ·
                     ResultChart · ModelRun · SaveModel · TableNames · Waiting ·
                     ActivityBar (saves and runs in progress or just ended) ·
                     Tabs · Drawer · Modal · ScrollEdges · ui/ (shadcn)
```

Pages and the Control Plane call behind each: [`interfaces.md`, IF-WEB](interfaces.md#if-web-web-app-pages).

Inputs: `APP_KEY`, `APP_URL`, `CONTROL_PLANE_URL`, `CONTROL_PLANE_TOKEN_FILE`, `WEB_ALLOWED_HOSTS` (Compose, `compose.control-plane.yaml`). Output: HTML and Inertia JSON on port 8000.

## Website: `apps/site` (Laravel Rust)

The public website, apart from the product (ADR-0029). It turns the Markdown of `docs/handbook` into pages and writes them as static files.

```text
apps/site
├── src
│   ├── app.rs       the routes, used while editing
│   ├── book.rs      SUMMARY.md → contents; Markdown → HTML, headings, links
│   ├── pages.rs     home, profile, privacy, handbook page, search data
│   └── export.rs    site:export DIR: every page as a file, sitemap when SITE_URL is set,
│                    analytics when GA_MEASUREMENT_ID is set
├── resources/views  layout, handbook page; home, profile and privacy in each language
├── public           style, scripts (theme, search, diagrams), security headers
├── build-for-publishing.sh  the files to publish, on a machine without Rust
└── wrangler.jsonc   what Cloudflare's Git integration uploads
```

Input: `docs/handbook/{ja,en}/src`, `docs/handbook/images`, `brand/` (colors, fonts and the sign, shared with the web UI, ADR-0030). Output: a directory for any static host.

## Control Plane: `crates/control-plane` (Rust, Axum)

The platform's API for the UI, the CLI and (later) agents. Local demo mode: one per-install token, loopback or the Compose-internal name only. API contract: [`openapi.json`](../../crates/control-plane/src/openapi.json).

```text
crates/control-plane/src
├── main.rs       binary: serve | health
├── config.rs     command line; refuses non-loopback listen addresses
│                 (except --container); --allowed-host adds Host names
├── lib.rs        router, Host guard, bearer-token guard, structured errors,
│                 bounded pagination
├── token.rs      the per-install token, read from a file only its owner can read
├── store.rs      in-memory snapshot of the extractors' records
│                 (dbt-runs and dlt-runs volumes); the PostgreSQL registry
│                 replaces it later (ADR-0007)
├── overview.rs   GET /overview: counts and latest runs from the snapshot
├── catalog.rs    GET /catalog: dbt sources and models of the newest dbt run,
│                 layer, columns, tests, table-level depends_on edges
├── http1.rs      HTTP/1.1 client for the internal services on hyper's
│                 client (the orchestrator, the object store)
├── objects.rs    reads from the object store (S3 API, byte ranges): run logs
│                 and artifacts in runs-<env> (E2b part 2; not yet called by
│                 an endpoint)
├── sigv4.rs      AWS Signature Version 4 for the object store reads
├── features.rs   GET /features: what is installed, and how far
├── ontology.rs   GET /ontology: Open Ontologies over stdio (MCP JSON-RPC),
│                 tool allowlist; classes, properties, inferred edges,
│                 findings (lint, rule pack, SHACL), mapping check vs dbt run
└── runs.rs       GET /pipelines, GET|POST /runs, /runs/{id}, /cancel, /events,
                  /output: Dagster GraphQL on dagster-webserver-ops
```

Routes, their source of truth and module: [`interfaces.md`, API-CP](interfaces.md#api-cp-control-plane-api); the contract is `openapi.json`.

Open Ontologies tools allowed (`--tools-allow`, `ontology.rs`): `onto_load`, `onto_stats`, `onto_query`, and since B1 (decision 2 of 2026-12-24) `onto_reason` (OWL 2 RL, inferences in their own graph), `onto_lint`, `onto_enforce` (pack `generic`) and `onto_shacl` (`shapes.ttl`). All are called with fixed arguments; nothing a caller sends reaches the engine. The child gets a fresh data directory, an empty environment and a time limit, and the answer is cached until the ontology file or the engine changes.

## Shared defaults: `config/defaults.env` (ADR-0022)

Values that several languages share (ports, container users), each with what it is and its source. The builds render them into constants whose doc comments carry that text, so an editor shows it on hover; nothing generated is committed, so editing a value is all it takes. A port has two names: `MG_<SERVICE>_CONTAINER_PORT` here (inside the container) and the published host port set at start (`MG_WEB_PORT`; for developers `MG_RUSTFS_S3_PORT`, `MG_CONTROL_PLANE_PORT`, `MG_DAGSTER_PORT`), which defaults to it. Partial: Compose, the shell scripts, the image builds, the Control Plane and the CLI use the file, and the Cargo workspace has no bare number left; Python and the web UI follow (R0 step c).

```text
config/defaults.env                  the values, with description and source
├── crates/defaults/build.rs         Rust constants on every cargo build (crate morrow-glow-defaults)
├── apps/web/scripts/defaults.ts     resources/js/generated/defaults.ts, run by the Vite plugin and web-check
├── Compose and shell                read the file itself (--env-file, .); ${MG_NAME:?} stops a command that forgot it
├── scripts/images.sh                every value as --build-arg; Dockerfiles take theirs with ARG (user, port)
└── Python in the containers         environment variables from Compose
tools/defaults.py check              the file's rules (units, sources, no secrets), in pre-commit
```

## Docker API filter: `crates/docker-gate` (Rust, partial)

The launchers that start containers (the Dagster daemon for staging and prod runs, the dev session starter) never get the Docker socket (ADR-0021 decision 16). They talk to `morrow-glow-docker-gate`, which listens on its own Unix socket (mode 0660), applies these rules and forwards only what they allow; a refused request gets Docker's error shape with status 403 and never reaches Docker; every decision is one JSON line on standard error. Settings: `MG_DOCKER_GATE_SOCKET`, `MG_DOCKER_GATE_UPSTREAM`, `MG_DOCKER_GATE_POLICIES` (a list of policies; a create picks the one its `morrow-glow.environment` label names). No launcher uses it yet (E2b).

```text
crates/docker-gate/src
├── lib.rs     Policy (per environment, JSON): image, entrypoint, user, groups, network, labels, binds, tmpfs, limits
├── route.rs   the calls allowed: ping, version, container create, inspect, start, stop, wait, remove, network inspect and connect
├── proxy.rs   the gate: own socket, body limit 1 MiB, own-container tracking (or labels and image looked up), forwarding
├── main.rs    the command
└── create.rs  the create body: every field that widens a container's reach must match the policy; unknown non-null fields are refused
```

Required on every create: the policy's image, entrypoint and user, a read-only root file system, `noexec,nosuid` tmpfs, all capabilities dropped, no-new-privileges, the environment's network, memory and process limits within the policy. Refused: other mounts, privileged mode, added capabilities, other networks, pulls and any other API call. Tests replay the requests docker-py 7.2.0 sends for Dagster's `DockerRunLauncher` (`crates/docker-gate/tests/fixtures/`).

## Metadata libraries: `crates/connector-sdk`, `connectors/*`, `crates/metadata-core` (Rust)

The read-only metadata extractors of ADR-0014: they read a tool's own artifacts after a run and emit resources and relations with provenance. The Control Plane links them as libraries; `morrow-glow extract` runs them on the command line.

```text
crates/connector-sdk/src     shared by every extractor
├── artifact.rs   bounded, strict reading inside one directory (UTF-8, JSON)
├── record.rs     resources and relations with provenance, sorted JSON Lines
├── error.rs      stable error codes
├── sha256.rs     artifact checksums (FIPS 180-4 vectors tested)
└── time.rs       read time in UTC
connectors/dbt/src
├── artifacts.rs  manifest.json v12, run_results.json v6 (schema version checked)
├── catalogs.rs   catalogs.yml: dbt database name → Polaris warehouse
└── lib.rs        dbt-model resources, depends_on, run timings (ADR-0015)
connectors/dlt/src
├── artifacts.rs  load.json (ingest.py's report), dlt schema JSON
└── lib.rs        dlt-pipeline, tables, columns, Bronze snapshots per load
crates/metadata-core/src     canonical IDs (ADR-0007), library only so far
├── kind.rs       resource kinds of the canonical resource graph
├── key.rs        canonical key text form <kind>:v1:<path>
└── uuid.rs       registry IDs (version 7 UUIDs, PostgreSQL uuidv7())
```

## Pipelines: `demo/*` (Python, SQL)

```text
demo/generator       synthetic retail data (D005, CC0-1.0)
├── generate.py      generate | verify | check-config; seeded, deterministic
├── generator.toml   seed, days, sizes, CDC and lifecycle settings
└── generator.schema.json
demo/ingestion       dlt into Bronze (Iceberg through Polaris, writer principal)
├── ingest.py        batches | load | sync | status | check-config | schema
├── bronze.toml      tables, capture mode and key per table (ADR-0016)
└── scripts/         ingest.sh (developer), install-packages.sh, lock.sh, export-runs.sh
demo/dbt             dbt-oss 2.0.15 project on DuckDB (ADR-0013)
├── models/silver    current state per table, *_versions change history
├── models/gold      dim_customer_scd2, dim_date, dim_product, dim_store,
│                    fct_order_items, fct_payments
├── editor           the service model-editor (ADR-0024): server.py (HTTP, saves),
│                    query.py (one process per query), model_sql.py (SQL → dbt
│                    model), saved_models.py (the saved files, asked by both),
│                    metrics.py (ADR-0025: definitions, MetricFlow, answers),
│                    metric_query.py (one process per metric query),
│                    own_metrics.py (what tables mean, people's metrics, charts)
├── tests, macros, golden/ (metric golden query and its recorded result)
└── catalogs.yml     DuckDB attach name lake → Polaris warehouse playground
demo/dagster         the code location mg_dagster
├── src/mg_dagster
│   ├── definitions.py   retail_daily job and its stopped schedule,
│   │                    maintenance job and schedule (05:30 UTC)
│   ├── bronze.py        bronze_ingestion: runs ingest.py sync, one
│   │                    materialization per Bronze table
│   ├── defs/dbt/defs.yaml   DbtProjectComponent: dbt build; every dbt test
│   │                        becomes an asset check
│   └── maintenance.py   keep the newest 50 dbt run directories
├── instance/dagster.yaml    PostgreSQL storage, queued runs (1 at a time),
│                            retries (2), run monitoring
├── workspace.yaml           code location on dagster-code:4000
└── scripts/         entry.sh (container start), with-db-password.sh
                     (storage password from its secret file), dagster.sh (developer),
                     dbt_runs.py, dbt_docs.py (the dbt docs site, ADR-0031),
                     install-packages.sh, lock.sh
demo/ontology
├── retail.ttl       12 classes, 15 properties, mappings to dbt models/columns
└── shapes.ttl       SHACL shapes for the findings panel
```

## Compose services

Files: `deployments/compose/compose.yaml` (lakehouse), `demo/ingestion/compose.ingest.yaml`, `demo/dagster/compose.dagster.yaml`, `deployments/compose/compose.control-plane.yaml`. `morrow-glow up` uses all four with the profiles `dagster` and `control-plane`.

| Service | Image | Kind | Networks | Role |
|---|---|---|---|---|
| `postgres` | `postgres:18.7-alpine` | long-running | internal | Polaris's state |
| `rustfs` | `rustfs/rustfs:1.0.7` | long-running | internal | S3 object store, warehouse bucket |
| `polaris` | `apache/polaris:1.9.1` | long-running | internal | Iceberg REST catalog |
| `dagster-code` | `morrow-glow-pipeline:local` | long-running | internal | code location gRPC server; runs the run workers (dlt, dbt) |
| `model-editor` | `morrow-glow-pipeline:local` | long-running | internal, control | runs people's SELECTs as `mg_reader` and stores their dbt models (ADR-0024); reached only by the Control Plane |
| `dagster-daemon` | `morrow-glow-dagster:local` | long-running | internal | schedules, run queue, retries, run monitoring |
| `dagster-webserver-ops` | `morrow-glow-dagster:local` | long-running | internal, control | GraphQL that accepts mutations; reached only by the Control Plane |
| `control-plane` | `morrow-glow:local` | long-running | app, control | API on 8090; Open Ontologies as child process |
| `web` | `morrow-glow:local` | long-running | app, published | web UI; the only published port, `127.0.0.1:8000` |
| `polaris-db-setup` | `postgres:18.7-alpine` | one-shot | internal | Polaris database and role |
| `dagster-db-setup` | `postgres:18.7-alpine` | profile `dagster`, one-shot | internal | Dagster's instance storage: database and role `dagster` (ADR-0021 decision 16) |
| `polaris-bootstrap` | `apache/polaris-admin-tool:1.9.1` | one-shot | internal | Polaris realm `POLARIS` and root principal |
| `lakehouse-bootstrap` | `rustfs/rustfs:1.0.7` | one-shot | internal | per environment of `MG_ENVIRONMENT_NAMES` (ADR-0021) a bucket `warehouse-<env>`, a catalog `<env>` without credential vending and principals `<env>_writer` and `<env>_reader` granted on it only; until the migration, also bucket `warehouse`, catalog `playground` and `mg_writer`, `mg_reader`; namespaces and tables in each |
| `dagster-data-init` | `python:3.13-slim` | one-shot | — | ownership of the Dagster and dbt-runs volumes |
| `dlt-runs-init` | `python:3.13-slim` | one-shot | — | ownership of the dlt-runs volume |
| `control-plane-secrets` | `python:3.13-slim` | one-shot | — | copies the generated token and the web UI's `APP_KEY` (from `secrets/compose.env`) into volumes, owned by the reading service, mode 0400 |
| `dagster-webserver` | `morrow-glow-dagster:local` | profile `dagster-ui` only | internal | Dagster's own read-only UI for developers |
| `ingest` | `morrow-glow-pipeline:local` | profile `ingest` only | internal | dlt ingestion without Dagster, for developers |

The three own images are built from the checkout by `deployments/compose/scripts/images.sh`: `morrow-glow:local` (`control-plane/Dockerfile`: Control Plane, web UI; 100 MB), `morrow-glow-dagster:local` (`pipeline/Dockerfile` target `dagster`: Dagster without user code; 942 MB) and `morrow-glow-pipeline:local` (same file: plus the code location, dbt, dlt, the generator; 1.75 GB).
