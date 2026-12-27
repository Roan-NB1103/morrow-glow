# morrow-glow

### Weaving a unified data fabric for your evolution—built on trusted lineage and robust security.

> **Status: early preview / personal portfolio project.**
> The data platform itself is not implemented yet. What runs today is a minimal local stack (PostgreSQL, RustFS and the Apache Polaris catalog service, with one empty synthetic demo table and no data yet) and a `doctor` check for it; the design is published and the implementation is in progress.
> When software is released, `v0.1.0` will be a **local development preview only**: no production readiness, high availability, security certification or support commitment.

morrow-glow aims to combine open-source data tools into one understandable, self-hostable platform. It covers ingestion, transformation, orchestration, lakehouse storage, business ontology, semantic metrics and read-only AI-agent access, and it uses open formats and interfaces so that every component can be replaced.

## Current state

| Area | State |
|---|---|
| Architecture and design ([`GRAND_DESIGN.md`](GRAND_DESIGN.md)) | Published, under review |
| 16-week plan ([`ROADMAP_16_WEEKS.md`](ROADMAP_16_WEEKS.md)) | Published; Weeks 1–2 in review, Weeks 3–4 in progress |
| Repository security baseline (CI secret scanning, workflow audit) | In place |
| One-command start: inside a checkout, `morrow-glow up` ([CLI](apps/cli/README.md)) builds the images (product, Dagster, pipeline code), generates credentials and synthetic demo data, starts the stack and prints one URL, the web UI on `127.0.0.1:8000`, the only published port; `status`, `down` (keeps the data) and `token` | End-to-end test (`deployments/compose/tests/one-command.sh`) passes locally (Linux amd64): about half a minute with cached images; the first build compiles Open Ontologies (about 20 minutes) |
| Rust workspace; the CLI answers `--help`, `--version` and a minimal [`doctor`](apps/cli/README.md) (name provisional) | Builds, formatting, lints and 38 tests pass locally, plus 7 end-to-end tests against real containers; GitHub CI pending (workflow staged for the founder to move) |
| Local stack ([`deployments/compose/`](deployments/compose/)): PostgreSQL, RustFS and the Polaris catalog service (state in PostgreSQL, no published port), generated credentials, one port on `127.0.0.1` only, health checks and reset; a bootstrap job creates the warehouse bucket, a catalog without credential vending, a writer and a reader principal with least privilege, and an empty synthetic demo table | Smoke test with 88 checks passes locally (Linux amd64); not in CI yet |
| Synthetic retail data generator ([`demo/generator/`](demo/generator/)): deterministic daily batches of seven tables with manifests, SHA-256 and ground truth; covers updates, an SCD Type 2 change, late arrivals and duplicates | 37 unit tests pass locally on Python 3.11–3.14 with identical output; GitHub CI pending (workflow staged for the founder to move) |
| Bronze ingestion ([`demo/ingestion/`](demo/ingestion/)): dlt with PyIceberg checks each generated batch against its manifest and appends it to Iceberg tables through the Polaris catalog, as the writer principal, with dlt's telemetry off | 39 unit tests and an end-to-end test against the local stack pass locally (Linux amd64), including an incremental load that loads each batch file once, refuses changed files, and completes a load killed in the middle without loading anything twice; not in CI yet |
| Application frame, skeleton only: the Control Plane API ([`crates/control-plane`](crates/control-plane/), loopback) and the web UI ([`apps/web`](apps/web/)) with six screens (Overview, Catalog, Lineage, Ontology, Metrics, Agent audit); `tools/frame/start.sh` starts both on sample runs ([guide and screenshots](docs/frame/guide.md)) | Starts from a clean clone and serves every screen locally (Linux amd64); Metrics shows the recorded golden result and Agent audit hand-written sample data, both labelled |
| The rest of the demo pipeline (transformations, orchestration), ontology, metrics, MCP | **Planned — not implemented** |
| Kubernetes / cloud deployment | **Design only — not planned for v0.1.0** |

The table is updated only when something is verified by a test or a reproducible command.

## Planned architecture (v0.1.0 target)

| Concern | Planned component |
|---|---|
| Control plane, API | Rust (Axum) |
| Catalog / table format | Apache Polaris / Apache Iceberg |
| Object storage (local) | RustFS, through the S3 API |
| Ingestion / transformation / orchestration | dlt / dbt Core / Dagster |
| Query | DuckDB |
| Business ontology | Open Ontologies (RDF, OWL, SHACL) |
| Semantic metrics | MetricFlow |
| AI-agent access | Read-only MCP gateway |
| Demo data | Self-generated synthetic retail data |

Design decisions are recorded in [`docs/adr/`](docs/adr/). The latest design review and how each finding was resolved are in [`docs/review/`](docs/review/).

## Design principles

- **Open and portable:** open data formats and interfaces; no mandatory vendor account.
- **Verified claims only:** documentation states what has been tested; everything else is labeled as planned.
- **Secure by default:** services bind to localhost, no default credentials, upstream telemetry disabled, read-only agent access.
- **Learn by running:** the target is an end-to-end demo that can be reset and re-run offline.

## Project status and maintenance

This is an independent project maintained by one person on a **best-effort basis**, currently as a personal portfolio. There is no guaranteed support, response time or release schedule. Issues and feedback are welcome; see [`CONTRIBUTING.md`](CONTRIBUTING.md). Community governance will be added if the project gains users.

Commercial consulting, training or support may be offered separately in the future. Everything needed to run and self-host the platform described in the design stays open source in this repository.

## Security

Please do not report vulnerabilities in public issues. See [`SECURITY.md`](SECURITY.md).

## License

Source code: [Apache License 2.0](LICENSE). See [`NOTICE`](NOTICE).
Demo data is licensed separately from the code. Data written by the demo generator is licensed under CC0-1.0 (D005, [`demo/generator/DATA-LICENSE.md`](demo/generator/DATA-LICENSE.md)).

## Trademarks

Apache Polaris, Apache Iceberg, dbt, DuckDB, Dagster, dlt, MetricFlow, RustFS, Open Ontologies and other names are trademarks or names of their respective owners. They are used here only to identify compatible software. This project is not affiliated with or endorsed by them.
