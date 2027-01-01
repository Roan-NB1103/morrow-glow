# morrow-glow

[日本語](README.ja.md)

### Weaving a unified data fabric for your evolution—built on trusted lineage and robust security.

> **Status: early preview / personal portfolio project.**
> What runs today is a local demo started with one command: synthetic retail data loaded by dlt into Iceberg tables (Bronze), modelled by dbt into Silver and Gold, orchestrated by Dagster, and a web UI with sign-in, catalog, lineage, pipeline runs started from the UI with their logs, a SQL editor that saves queries as dbt models, and metrics to explore, define and save as charts. AI-agent access is planned. See "Current state" below.
> `v0.1.0` is a **local development preview only**: no production readiness, high availability, security certification or support commitment.

morrow-glow aims to combine open-source data tools into one understandable, self-hostable platform. It covers ingestion, transformation, orchestration, lakehouse storage, business ontology, semantic metrics and read-only AI-agent access, and it uses open formats and interfaces so that every component can be replaced.

## v0.1.0 (preview)

**From SQL in the browser to a pipeline, a metric and a chart, on your own computer.** All features are on `main` since 2026-12-31; the last check of the screens is under way. There is no tag and no published package: you run it from a checkout.

| Write SQL and see the result | Explore metrics |
|---|---|
| [![The model editor with a query and its result as a line chart](docs/releases/v0.1.0/sql-editor-chart.png)](docs/releases.md#v010-preview) | [![Total revenue by day and store as a line chart](docs/releases/v0.1.0/metric-by-store.png)](docs/releases.md#v010-preview) |

- Write and run SQL, and save it as a table that the pipeline builds.
- Make your own Silver tables from Bronze, and your own pipelines; start, watch and cancel runs.
- Explore five revenue metrics by time, group and filter.
- Define your own metrics without SQL and save charts. Averages and ratios are marked "In development".

It needs Linux, Docker with Compose and Buildx, and Rust. The first start takes 20 minutes or more.

```sh
cargo run -q -p morrow-glow-cli -- up       # prints the address, normally http://127.0.0.1:8000
cargo run -q -p morrow-glow-cli -- token    # the access token for the sign-in
```

**[Manual](docs/manual.md)**: from the start to your own chart. **[Releases](docs/releases.md)**: every feature with pictures, and the known limits.

## What it aims to be good at

**From business meaning to data, its quality and its provenance, on one screen.** A business concept in the ontology (for example *Order line*) leads to the tables and columns that hold it, how they are built (lineage down to the landed source file), whether their tests pass, and which run produced them; and back from a table to the concepts it holds. Most platforms keep these in separate tools: a glossary, a catalog, an orchestrator, a test report. morrow-glow keeps business ontology, execution lineage and metric definitions distinct, and links them.

The Ontology screen is not in the menu until v0.2.0; it opens at `/ontology`. It shows the classes and relations, reasoning, lint and SHACL findings, and checks every class-to-table and property-to-column mapping against the newest dbt run. Links from a class to its catalog and lineage pages, and test and run status on the same screen, are planned (see [`docs/architecture/overview.md`](docs/architecture/overview.md)).

## Current state

| Area | State |
|---|---|
| Architecture and design ([`GRAND_DESIGN.md`](GRAND_DESIGN.md), [`docs/architecture/`](docs/architecture/)) | Published; the architecture pages mark each part implemented, partial or planned |
| 16-week plan ([`ROADMAP_16_WEEKS.md`](ROADMAP_16_WEEKS.md)) | Published; re-planned 2026-12-30 |
| Repository security baseline (CI secret scanning, workflow audit) | In place |
| One-command start: inside a checkout, `morrow-glow up` ([CLI](apps/cli/README.md)) builds the images, generates credentials and synthetic demo data, starts the stack and prints one URL, the web UI on `127.0.0.1:8000`, the only published port; `status`, `down` (keeps the data), `token`, `doctor`, `extract` | End-to-end test (`deployments/compose/tests/one-command.sh`) passes locally (Linux amd64); the first build compiles Open Ontologies (about 20 minutes) |
| Lakehouse ([`deployments/compose/`](deployments/compose/)): PostgreSQL, RustFS and the Polaris catalog, generated credentials, loopback only, a catalog without credential vending, a writer and a reader principal with least privilege | Smoke test passes locally and in CI |
| Synthetic retail data ([`demo/generator/`](demo/generator/)): deterministic daily batches of seven tables with manifests, SHA-256 and ground truth; updates, deletes, change logs, late arrivals and duplicates | 68 unit tests pass locally on Python 3.11–3.14 with identical output |
| Bronze ingestion ([`demo/ingestion/`](demo/ingestion/)): dlt checks each batch against its manifest and appends it to Iceberg through Polaris as the writer principal; incremental, crash-safe, change data capture | 92 unit tests and an end-to-end test pass locally |
| Silver and Gold ([`demo/dbt/`](demo/dbt/)): dbt-oss 2 with DuckDB; current state with soft deletes, SCD Type 2 customer history, facts and dimensions; every dbt test runs as a Dagster asset check | End-to-end test passes locally: Silver and Gold equal values computed independently from the landed files |
| Orchestration ([`demo/dagster/`](demo/dagster/)): the pipeline `retail_daily` (Bronze, then dbt), one run at a time, run monitoring and retries | End-to-end test passes locally, including a failure and a retry |
| Web UI ([`apps/web`](apps/web/)) and Control Plane API ([`crates/control-plane`](crates/control-plane/)): sign-in with the local token, Overview, Catalog, Lineage, Model editor (SQL, your own models), Pipelines (run now, cancel, live log, your own pipelines), Metrics (catalog, a chart by time, group and filter, your own metrics and saved charts) and Agent audit; Ontology (graph, reasoning, findings, mapping check) is not in the menu until v0.2.0 | Tests pass locally ([inventory](docs/architecture/scripts-and-tests.md)); Metrics are computed by MetricFlow and equal the golden results; Agent audit shows sample data, labelled. Defining metrics and saving charts is tested through the API on real images, not yet through to the end in a browser |
| Pipeline editing in the UI (dataset steps), environments dev/staging/prod, Registry, read-only MCP for agents | **Planned — not implemented** ([sequences](docs/architecture/sequences.md), [ADR-0021](docs/adr/0021-environments-dev-staging-prod.md)) |
| Kubernetes / cloud deployment | **Design only, after v1.0** |

The table is updated only when something is verified by a test or a reproducible command.

## Architecture

| Concern | Component |
|---|---|
| Control plane, API | Rust (Axum) |
| Catalog / table format | Apache Polaris / Apache Iceberg |
| Object storage (local) | RustFS, through the S3 API |
| Ingestion / transformation / orchestration | dlt / dbt (dbt-oss 2) / Dagster |
| Query | DuckDB |
| Business ontology | Open Ontologies (RDF, OWL, SHACL); its screen returns in v0.2.0 |
| Semantic metrics | MetricFlow |
| AI-agent access | Read-only MCP gateway (planned for v0.2.0) |
| Demo data | Self-generated synthetic retail data |

## Reading the code

The map of all documents is [`docs/README.md`](docs/README.md). Start with [`docs/architecture/overview.md`](docs/architecture/overview.md) (concept, architecture and state), then [`components.md`](docs/architecture/components.md) (component trees), [`sequences.md`](docs/architecture/sequences.md) (what happens when), [`lineage.md`](docs/architecture/lineage.md) (tables and columns from source to Gold) and [`scripts-and-tests.md`](docs/architecture/scripts-and-tests.md) (each script's inputs, outputs and the tests that hold it). [`docs/knowledge/project.ttl`](docs/knowledge/project.ttl) records the same parts as data: where each is implemented, its tests and its decision records; a check on every commit keeps it true.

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
