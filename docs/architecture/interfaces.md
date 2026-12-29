# Interfaces

Every interface between morrow-glow's parts, and between them and the upstream components they call: what is called, which behaviour of the other side the code relies on, and the test that pins that behaviour. Implemented and planned, in one place.

**Spec first.** A change that adds or changes an interface changes this page (and `openapi.json` for the Control Plane API) before the code, and the change is reviewed first (`AGENTS.md` 3.8). A behaviour the code relies on is pinned by a test against the real upstream image at its pinned version; a test against a fake pins only our side.

What this page does not repeat: request and response schemas of our API (in [`openapi.json`](../../crates/control-plane/src/openapi.json)), upstream versions and licences (in [`inventory.toml`](../dependencies/inventory.toml)), acceptance criteria of a milestone (in the [requirements ledgers](../requirements/)).

State: `implemented` (a test holds it on `main`), `partial`, `planned` (with the ADR or roadmap item that plans it).

## Overview

| ID | From → to | Protocol | State | Section |
|---|---|---|---|---|
| API-CP | web app, CLI, tests → Control Plane | HTTP/JSON, OpenAPI 3.1, `/api/v1` | implemented | [1](#1-control-plane-api-api-cp) |
| IF-WEB | browser → web app | HTTP, server-rendered pages | implemented | [2](#2-web-app-routes-if-web) |
| IF-DAGSTER-GQL | Control Plane → `dagster-webserver-ops` | Dagster GraphQL over HTTP/1.1 | implemented | [3](#3-dagster-graphql-if-dagster-gql) |
| IF-DAGSTER-LOGS | Dagster run worker → RustFS; Control Plane → RustFS | Dagster compute-log objects on S3 | planned (E2b part 2) | [4](#4-dagster-compute-logs-on-s3-if-dagster-logs) |
| IF-S3 | bootstrap, CLI doctor, pipeline, Control Plane → RustFS | S3 REST, SigV4, path-style | partial | [5](#5-rustfs-s3-if-s3) |
| IF-POLARIS | bootstrap, pipeline, collector → Polaris | Iceberg REST catalog; Polaris management API v1 | implemented (collector planned) | [6](#6-polaris-if-polaris) |
| IF-ONTO | Control Plane → Open Ontologies | MCP, JSON-RPC over stdio | implemented | [7](#7-open-ontologies-if-onto) |
| IF-DOCKER | Dagster launchers → `docker-gate` → Docker Engine | Docker Engine API subset | implemented | [8](#8-docker-api-subset-if-docker) |
| API-MCP | agents → Control Plane | MCP, read-only | planned (M4) | [9](#9-planned-interfaces-of-our-own) |

## 1. Control Plane API (API-CP)

Contract: [`openapi.json`](../../crates/control-plane/src/openapi.json), served at `GET /api/v1/openapi.json`. The router and the contract share one route list (`ROUTES` in [`lib.rs`](../../crates/control-plane/src/lib.rs)); a test fails when they differ, and [`openapi_limits.rs`](../../crates/control-plane/tests/openapi_limits.rs) checks that the contract's limits equal the code's constants.

| Route | Source of truth | Module |
|---|---|---|
| `GET /api/v1/health` | process | `lib.rs` (no token) |
| `GET /api/v1/openapi.json` | the bundled contract | `lib.rs` |
| `GET /api/v1/overview` | dbt and dlt run records | `overview.rs` |
| `GET /api/v1/catalog` | newest dbt manifest and run results, `catalogs.yml` | `catalog.rs` |
| `GET /api/v1/metrics` | `demo/dbt/golden/demo.json` | `metrics.rs` |
| `GET /api/v1/ontology` | `demo/ontology/retail.ttl`, `shapes.ttl`, dbt YAML | `ontology.rs` |
| `GET /api/v1/pipelines`, `GET/POST /api/v1/runs`, `GET /api/v1/runs/{id}`, `POST .../cancel`, `GET .../events`, `GET .../output` | Dagster (IF-DAGSTER-GQL) | `runs.rs` |

Tests: `crates/control-plane/tests` (against a fake orchestrator), [`control-plane.sh`](../../deployments/compose/tests/control-plane.sh) (the real stack: runs started twice with one idempotency key, events, output, cancel).

Planned (ADR-0021 decision 8): the environment becomes part of every path, `/api/v1/environments/{env}/...`; a request for another environment's data is refused (ledger RUN-07). The example endpoints in `GRAND_DESIGN.md` section 6 (`/catalogs`, `/system/health`, ...) predate both the implemented names and decision 8; which names stand is an open founder decision.

## 2. Web app routes (IF-WEB)

The pages and the Control Plane call behind each are listed in [`components.md`](components.md#web-ui-appsweb-laravel-rust--react) (the web app's own table). The web app holds no data of its own; every page reads API-CP.

## 3. Dagster GraphQL (IF-DAGSTER-GQL)

The Control Plane calls the second, internal webserver `dagster-webserver-ops` (no published port; roadmap "Re-plan 2026-12-24", decision 1) at `POST /graphql`, through the HTTP/1 client in [`http1.rs`](../../crates/control-plane/src/http1.rs). Version: Dagster in the inventory.

| Call | Used for | Behaviour relied on |
|---|---|---|
| `runsOrError(limit)` | run list | union result; `__typename` names success or error |
| `schedulesOrError(repositorySelector)` | pipelines with schedules | — |
| `runOrError(runId)` | one run | `RunNotFoundError` for an unknown id |
| `runsOrError(filter: {tags})` | idempotency: find the run of a key | the key is the run tag `morrow-glow/idempotency_key`; a tag filter returns runs with that tag |
| `launchRun(executionParams)` | start a run | `LaunchRunSuccess` carries the run id |
| `terminateRun(runId)` | cancel | — |
| `logsForRun(runId, afterCursor, limit)` | event log page | `EventConnection` with a cursor to resume from |
| `capturedLogs(logKey: [runId, "compute_logs", file], cursor, limit)` | stdout and stderr | the webserver reads the compute-log manager of its own instance; to be replaced by IF-DAGSTER-LOGS for staging and prod |

Tests: `crates/control-plane/tests/runs.rs` (fake; pins our side only), [`control-plane.sh`](../../deployments/compose/tests/control-plane.sh) (real webserver).

## 4. Dagster compute logs on S3 (IF-DAGSTER-LOGS)

Planned (E2b part 2, ADR-0021; ledger RUN-06, RUN-07). Run workers write their compute logs with `dagster_aws.s3.compute_log_manager.S3ComputeLogManager` into the bucket `runs-<env>`; the Control Plane reads them from there directly (no storage key on the webserver or the daemon, RUN-08).

Behaviour of the writer, read in the source at the pinned version (`dagster_aws/s3/compute_log_manager.py`, `dagster/_core/storage/cloud_storage_compute_log_manager.py`); each line still needs its test against the real image:

| ID | Behaviour | Test |
|---|---|---|
| IF-DAGSTER-LOGS-1 | Object key `{prefix}/storage/{run_id}/compute_logs/{file}.out` for stdout and `.err` for stderr | planned: contract test, real run worker on RustFS |
| IF-DAGSTER-LOGS-2 | With `upload_interval` unset (the default `None`) nothing is uploaded until the step ends; with it set, partial logs go to `{key}.partial` every interval | planned |
| IF-DAGSTER-LOGS-3 | A log is complete when its final object exists; a `.partial` object may remain after the final upload, so the reader prefers the final object | planned |
| IF-DAGSTER-LOGS-4 | The local staging directory (`local_dir`) holds the whole log until upload; it must be writable in the run container | planned |

The reader in the Control Plane: [`objects.rs`](../../crates/control-plane/src/objects.rs) (PR #150), signing in `sigv4.rs` (PR #149); cursor = byte offset into the object, a split UTF-8 character waits for the next read.

## 5. RustFS S3 (IF-S3)

Path-style S3 REST with Signature V4, region `us-east-1`, on the internal network only. Version: RustFS in the inventory.

| Caller | Calls | Credential |
|---|---|---|
| [`bootstrap.sh`](../../deployments/compose/lakehouse/bootstrap.sh) | `GET /{bucket}?list-type=2&max-keys=1`, `PUT /{bucket}` (curl `--aws-sigv4`) | root key (until TM-E6) |
| CLI `doctor` ([`doctor.rs`](../../apps/cli/src/doctor.rs)) | signed reachability check (curl `--aws-sigv4`) | root key |
| pipeline (PyIceberg, DuckDB) | table data and metadata in `warehouse-<env>` | root key (until TM-E6) |
| Control Plane (planned, PR #150) | `GET /{bucket}/{key}` with `Range: bytes={offset}-` | per-environment reader key |

| ID | Behaviour relied on | Test |
|---|---|---|
| IF-S3-1 | A ranged GET answers `206` with the requested range; `416` past the end; the reader accepts `200` only at offset 0 | planned: `objects_live.rs` (PR #150) |
| IF-S3-2 | A missing key answers `404` with S3 error code `NoSuchKey`; a refused request `403` with its code (`AccessDenied`, `SignatureDoesNotMatch`, `RequestTimeTooSkewed`) | planned: `objects_live.rs` |
| IF-S3-3 | A reader key with a bucket policy reaches only its bucket | planned: `objects_live.rs`; storage separation per environment is TM-E6 (ledger ENV-05) |

## 6. Polaris (IF-POLARIS)

Version: Polaris in the inventory. Credential vending is off; clients reach storage with their own key (ledger ENV-01).

- **Management API v1** (`/api/management/v1`), bootstrap only: `catalogs`, `catalog-roles` and their `grants`, `principal-roles`, `principals` and their `principal-roles`, `principals/{name}/reset`.
- **Iceberg REST catalog** (`/api/catalog/v1`): `oauth/tokens` (client credentials), namespaces and tables; used by bootstrap, the pipeline and, planned, the collector (ADR-0008).

Tests: [`smoke-test.sh`](../../deployments/compose/scripts/smoke-test.sh) (catalogs, principals and their isolation, ledger ENV-01 to ENV-03).

## 7. Open Ontologies (IF-ONTO)

The Control Plane starts the engine as a child process and speaks MCP over stdio (newline-delimited JSON-RPC); the engine has no network port. Enabled tools only (`--tools-allow` in [`ontology.rs`](../../crates/control-plane/src/ontology.rs)): `onto_load`, `onto_stats`, `onto_query`, `onto_reason`, `onto_lint`, `onto_enforce`, `onto_shacl`. Version: in the inventory; the binary is not shipped by the project.

Tests: `crates/control-plane/tests` (with the pinned binary when present).

## 8. Docker API subset (IF-DOCKER)

The Dagster run launchers reach the Docker Engine only through [`docker-gate`](../../crates/docker-gate/), which passes these calls and refuses the rest ([`route.rs`](../../crates/docker-gate/src/route.rs)): `GET|HEAD /_ping`, `GET /version`, `POST /containers/create` (body checked, [`create.rs`](../../crates/docker-gate/src/create.rs)), `GET /containers/{id}/json`, `POST /containers/{id}/start|stop|wait`, `DELETE /containers/{id}`, `GET /networks/{id}`, `POST /networks/{id}/connect`; an optional version prefix is accepted.

Tests: [`rules.rs`](../../crates/docker-gate/tests/rules.rs) with requests recorded from docker-py (`tests/fixtures/`), [`tests/docker/run.sh`](../../crates/docker-gate/tests/docker/run.sh) (real engine).

## 9. Planned interfaces of our own

| ID | What | Plan |
|---|---|---|
| API-CP environments | `/api/v1/environments/{env}/...` for every route | ADR-0021 decision 8 |
| API-MCP | read-only MCP for agents: tool allowlist, authorization per call, bounded queries, audit | roadmap M4; `AGENTS.md` 5 |
| API-CP further endpoints | assets, lineage, ontology changes plan, metrics query, deployment status | `GRAND_DESIGN.md` section 6 (names open, see section 1) |
