![Sunrise over a tropical sea, with the name morrow glow](docs/design-system/banner.jpg)

# MorrowGlow

[日本語](README.ja.md)

### Learn the modern data stack in a sandbox of your own.

**A learning playground for engineers who learn the modern data stack.**

Trying a technology for the first time on your company's cloud platform can disturb the shared dev, staging and prod environments, costs money and needs permissions. morrow-glow gives you a place of your own instead: real open-source tools on your own computer, already connected, with synthetic retail data. Edit the SQL, the pipelines and the metrics as you like.

![The web UI: a query and its chart, a pipeline run with its log, the lineage of the tables, and total revenue by store](docs/releases/v0.1.0/tour.gif)

The goal is a place where you learn not only to **use** a data platform, but also to **build** and **operate** one, at your own level and with the help of an AI assistant.

> **Status: early preview / personal portfolio project.** `v0.1.0` is for **learning and local development only**: no production readiness, high availability, security certification or support commitment. What works and what is planned is under [Current state](#current-state).

## Who it is for

- Engineers who meet dlt, dbt, Dagster, Iceberg or Kubernetes **for the first time** and learn mainly on their own.
- People who know one tool (SQL, dbt or a BI tool) and want to see **how the whole stack fits together**.
- People who will work on Microsoft Fabric, AWS, Google Cloud or Snowflake and want to **practise the concepts first**, away from shared environments.

## Three levels, two editions

| Level | What you practise | Edition | State |
|---|---|---|---|
| 1. Use | Write SQL, model data, run pipelines, define metrics on a stack that is already connected | Light | **Partly available in v0.1.0** |
| 2. Build | Set up and connect the services one by one, change their settings, break and repair them | Light | Planned for v1.0.0 |
| 3. Operate | Create and manage a Kubernetes cluster, deploy, upgrade, scale and recover the services on it | Full | Planned for v2.0.0 |

- **Light** runs with Docker Compose on one computer with 16 GB of memory.
- **Full** adds a Kubernetes cluster in your own environment. It needs more memory than Light, and the goal is that a notebook with 16 GB is enough. The plan is that you can extend Light to Full and keep your environment and your work ([ADR-0027](docs/adr/0027-learning-playground.md)).

## What you learn, step by step

| Step | What you try | Tools | Status in v0.1.0 |
|---|---|---|---|
| 1. Ingestion | Load daily files into a lakehouse, with updates, deletes and late data | dlt, Apache Iceberg, Apache Polaris, RustFS | Partly implemented: demo data only; adding your own data is planned for v0.2.0 |
| 2. Transformation and modelling | Write SQL from Bronze to Silver to Gold, keep history | dbt, DuckDB | Partly implemented: making history tables on the screen is planned for v0.2.0 |
| 3. Data quality | Test the data at every run, for example that a key is unique | dbt tests | Partly implemented: on the screen, only the key of a Silver table can be set |
| 4. Orchestration | Build a pipeline, run it, read its log, cancel it | Dagster | Partly implemented: started by hand; schedules are planned for v1.0.0 |
| 5. Lineage | Follow the dependencies between tables, and read the documentation that dbt generates (dbt docs) | dbt's metadata | Implemented (not for single columns) |
| 6. Semantic layer | Define a metric once and reuse it | MetricFlow | Implemented; averages and ratios are in development |
| 7. Visualization | Explore by period, group and filter, save a chart | Web UI | Partly implemented: dashboards are planned for v0.2.0 |
| 8. Ontology | Connect business concepts to tables | Open Ontologies (RDF, OWL, SHACL) | Preview: a ready-made example to look at; working with it on the screen is planned for v0.2.0 |
| 9. AI agents | Let an agent read the data safely, read-only | MCP | Not implemented: planned for v0.2.0 |
| 10. Platform | Set up each service yourself; create and manage a cluster | Docker Compose, Kubernetes | Not implemented: services planned for v1.0.0, Kubernetes for v2.0.0 |

Also planned for v1.0.0: exercises by level that are checked automatically, a map from each concept to its counterpart in Microsoft Fabric, AWS, Google Cloud and Snowflake, and an installation without building from source ([ADR-0023](docs/adr/0023-light-and-full-profiles.md)).

## v0.1.0 (preview)

**From SQL in the browser to a pipeline, a metric and a chart, on your own computer.** All features are on `main` since 2026-12-31; the last check of the screens is under way. There is no tag and no published package: you run it from a checkout.

| Write SQL and see the result | Explore metrics |
|---|---|
| [![The model editor with a query and its result as a line chart](docs/releases/v0.1.0/sql-editor-chart.png)](docs/releases.md#v010-preview) | [![Total revenue by day and store as a line chart](docs/releases/v0.1.0/metric-by-store.png)](docs/releases.md#v010-preview) |

- Write and run SQL, and save it as a table that the pipeline builds.
- Make your own Silver tables from Bronze, and your own pipelines; start, watch and cancel runs.
- Explore five revenue metrics by time, group and filter.
- Define your own metrics without SQL and save charts. Averages and ratios are marked "In development".

It needs Linux, Docker with Compose and Buildx, and Rust. The first start takes about 6 minutes and the download of the service images; the ontology follows in the background (about 11 minutes).

```sh
cargo run -q -p morrow-glow-cli -- up       # prints the address, normally http://127.0.0.1:8000
cargo run -q -p morrow-glow-cli -- token    # the access token for the sign-in
```

**[Tutorial](docs/handbook/en/src/guide/tutorial.md)**: from the start to your own chart. **[Handbook](docs/handbook/en/src/SUMMARY.md)**: every screen, the command line, and the basics of data engineering. **[Releases](docs/releases.md)**: every feature with pictures, and the known limits.

## What sets it apart

Every part is open source and uses open formats and interfaces, so you see how it works and can replace it. Beyond the usual stack, morrow-glow adds a layer for business meaning:

**The aim: from business meaning to data, its quality and its provenance, on one screen.** A business concept in the ontology (for example *Order line*) is to lead to the tables and columns that hold it, how they are built (lineage down to the landed source file), whether their tests pass, and which run produced them; and back from a table to the concepts it holds. Most platforms keep these in separate tools: a glossary, a catalog, an orchestrator, a test report. morrow-glow keeps business ontology, execution lineage and metric definitions distinct, and links them.

The Ontology screen is a preview, in the menu when the ontology is installed. It shows the classes and relations, reasoning, lint and SHACL findings, and checks every class-to-table and property-to-column mapping against the newest dbt run. Links from a class to its catalog and lineage pages, and test and run status on the same screen, are planned (see [`docs/architecture/overview.md`](docs/architecture/overview.md)).

## Current state

| Area | State |
|---|---|
| Architecture and design ([`GRAND_DESIGN.md`](GRAND_DESIGN.md), [`docs/architecture/`](docs/architecture/)) | Published; the architecture pages mark each part implemented, partial or planned |
| 16-week plan ([`ROADMAP_16_WEEKS.md`](ROADMAP_16_WEEKS.md)) | Published; re-planned 2026-12-30 |
| Repository security baseline (CI secret scanning, workflow audit) | In place |
| One-command start: inside a checkout, `morrow-glow up` ([CLI](apps/cli/README.md)) builds the images, generates credentials and synthetic demo data, starts the stack and prints one URL, the web UI on `127.0.0.1:8000`, the only published port; `status`, `down` (keeps the data), `token`, `doctor`, `extract` | End-to-end test (`deployments/compose/tests/one-command.sh`) passes locally (Linux amd64); the first start takes about 6 minutes and the download of the service images; the ontology follows in the background (about 11 minutes) |
| Lakehouse ([`deployments/compose/`](deployments/compose/)): PostgreSQL, RustFS and the Polaris catalog, generated credentials, loopback only, a catalog without credential vending, a writer and a reader principal with least privilege | Smoke test passes locally and in CI |
| Synthetic retail data ([`demo/generator/`](demo/generator/)): deterministic daily batches of seven tables with manifests, SHA-256 and ground truth; updates, deletes, change logs, late arrivals and duplicates | 68 unit tests pass locally on Python 3.11–3.14 with identical output |
| Bronze ingestion ([`demo/ingestion/`](demo/ingestion/)): dlt checks each batch against its manifest and appends it to Iceberg through Polaris as the writer principal; incremental, crash-safe, change data capture | 92 unit tests and an end-to-end test pass locally |
| Silver and Gold ([`demo/dbt/`](demo/dbt/)): dbt-oss 2 with DuckDB; current state with soft deletes, SCD Type 2 customer history, facts and dimensions; every dbt test runs as a Dagster asset check | End-to-end test passes locally: Silver and Gold equal values computed independently from the landed files |
| Orchestration ([`demo/dagster/`](demo/dagster/)): the pipeline `retail_daily` (Bronze, then dbt), one run at a time, run monitoring and retries | End-to-end test passes locally, including a failure and a retry |
| Web UI ([`apps/web`](apps/web/)) and Control Plane API ([`crates/control-plane`](crates/control-plane/)): sign-in with the local token, Overview, Catalog, Lineage, Model editor (SQL, your own models), Pipelines (run now, cancel, live log, your own pipelines), Metrics (catalog, a chart by time, group and filter, your own metrics and saved charts) and Agent audit; Ontology (graph, reasoning, findings, mapping check) is not in the menu until v0.2.0 | Tests pass locally ([inventory](docs/architecture/scripts-and-tests.md)); Metrics are computed by MetricFlow and equal the golden results; Agent audit shows sample data, labelled. Defining a sum and saving its chart was also tried in a browser; averages, ratios and deleting are tested through the API on real images only |
| Pipeline editing in the UI (dataset steps), environments dev/staging/prod, Registry, read-only MCP for agents | **Planned — not implemented** ([sequences](docs/architecture/sequences.md), [ADR-0021](docs/adr/0021-environments-dev-staging-prod.md)) |
| Full edition (Kubernetes) | **Not built; planned for v2.0.0** |
| Cloud deployment | **Design only, after v2.0.0** |

The table is updated only when something is verified by a test or a reproducible command.

## Architecture

```mermaid
flowchart LR
    F[Daily files]:::source -->|dlt| BR[(Bronze)]:::storage
    BR --> T1[dbt + DuckDB]:::transform --> SI[(Silver)]:::storage
    SI --> T2[dbt + DuckDB]:::transform --> GO[(Gold)]:::storage
    GO --> MF[MetricFlow]:::analytics --> UI[Metrics and charts]:::analytics
    DG[Dagster] -.->|runs in order| T1
    DG -.-> T2
    classDef source stroke:#FF7138,stroke-width:2px
    classDef transform stroke:#F45B9A,stroke-width:2px
    classDef storage stroke:#20D6C5,stroke-width:2px
    classDef analytics stroke:#B4C2D0,stroke-width:2px
```

The tables are in the Apache Iceberg format, stored in RustFS and registered in Apache Polaris.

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

Colors, fonts and the sign: [design system](docs/design-system.md).

## Reading the code

The map of all documents is [`docs/README.md`](docs/README.md). Start with [`docs/architecture/overview.md`](docs/architecture/overview.md) (concept, architecture and state), then [`components.md`](docs/architecture/components.md) (component trees), [`sequences.md`](docs/architecture/sequences.md) (what happens when), [`lineage.md`](docs/architecture/lineage.md) (tables and columns from source to Gold) and [`scripts-and-tests.md`](docs/architecture/scripts-and-tests.md) (each script's inputs, outputs and the tests that hold it). [`docs/knowledge/project.ttl`](docs/knowledge/project.ttl) records the same parts as data: where each is implemented, its tests and its decision records; a check on every commit keeps it true.

Design decisions are recorded in [`docs/adr/`](docs/adr/). The latest design review and how each finding was resolved are in [`docs/review/`](docs/review/).

## Design principles

- **Learn by running:** the whole path can be run, broken, reset and run again on one computer.
- **Open and portable:** open data formats and interfaces; no mandatory vendor account.
- **Verified claims only:** documentation states what has been tested; everything else is labeled as planned.
- **Secure by default:** services bind to localhost, no default credentials, upstream telemetry disabled, read-only agent access.

## Project status and maintenance

This is an independent project maintained by one person on a **best-effort basis**, currently as a personal portfolio. There is no guaranteed support, response time or release schedule. Issues and feedback are welcome; see [`CONTRIBUTING.md`](CONTRIBUTING.md). Community governance will be added if the project gains users.

Commercial consulting, training or support may be offered separately in the future. Everything needed to run and self-host the platform described in the design stays open source in this repository.

## Security

Please do not report vulnerabilities in public issues. See [`SECURITY.md`](SECURITY.md).

## License

Source code: [Apache License 2.0](LICENSE). See [`NOTICE`](NOTICE).
Demo data is licensed separately from the code. Data written by the demo generator is licensed under CC0-1.0 (D005, [`demo/generator/DATA-LICENSE.md`](demo/generator/DATA-LICENSE.md)).

## Trademarks

Apache Polaris, Apache Iceberg, dbt, DuckDB, Dagster, dlt, MetricFlow, RustFS, Open Ontologies and other names are trademarks or names of their respective owners. They are used here only to identify compatible software. Microsoft Fabric, AWS, Google Cloud and Snowflake are named only to say what the playground prepares for. This project is not affiliated with or endorsed by any of them, including Microsoft, Amazon Web Services, Google and Snowflake.
