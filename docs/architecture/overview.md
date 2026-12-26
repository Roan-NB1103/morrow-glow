# Architecture overview

> Entry point for reading the code against the specification. State as of 2026-12-26 (branch `claude/docs-architecture`, which describes the work on the unmerged branches A1, A2, A4, packaging and B1 as well as `main`).
> Read next: [components](components.md) · [sequences](sequences.md) · [lineage](lineage.md) · [scripts and tests](scripts-and-tests.md).
> Normative intent stays in [`GRAND_DESIGN.md`](../../GRAND_DESIGN.md) and the [ADRs](../adr/); this page says what exists, what is partial and what is planned, and where to find it.

## Core concept

morrow-glow is a fully open-source, vendor-neutral, self-hostable data platform that is **semantic-first**: the business meaning of the data (an ontology of classes and relations) is a first-class layer above the physical tables, not documentation beside them.

**The strength it aims for (founder decision 2026-12-26):** from a business concept, trace in one screen to the data that implements it, its quality and its provenance. For example, from the class *Order line* to the Gold table `gold.fct_order_items`, each of its columns, the dbt tests that hold on them, the run that last built them and the Bronze batches they came from.

To make that trace trustworthy, the platform keeps five kinds of metadata apart and links them explicitly (`GRAND_DESIGN.md`, non-negotiable 7):

| Kind | What it says | Where it comes from today |
|---|---|---|
| Physical metadata | which tables, columns and snapshots exist | Polaris (Iceberg REST), dbt manifest |
| Execution lineage | which run read and wrote what, when | Dagster runs, dlt load reports, dbt run results (ADR-0014, ADR-0015) |
| Business ontology | what the data means: classes, relations, rules | `demo/ontology/retail.ttl` read by Open Ontologies (ADR-0003) |
| Metric semantics | how a measure is computed | golden query today; MetricFlow planned (W9) |
| Policy | who may see or do what | local access token today; classification and policies planned |

The other commitments that shape the code:

- **One product, one command.** `morrow-glow up` builds and starts everything; only the web UI's port is published, on `127.0.0.1` (ADR-0019).
- **Open formats and interfaces**, so that components can be replaced: Iceberg, RDF/OWL/SHACL, Iceberg REST, the S3 API, OpenAPI, MCP.
- **Established product behaviour as the yardstick** (founder, 2026-12-24): screens and APIs follow how managed data platforms (Databricks Unity Catalog and Jobs, Snowflake, dbt Cloud, Dagster+) behave and name things.
- **Secure defaults:** loopback only, no default credentials, upstream telemetry off, agents read-only.
- **Verified claims only:** documentation states what a test or a reproducible command shows.

## Target architecture (v0.1.0) with implementation state

Colours: green = implemented and tested; amber = partly implemented; grey = planned, not implemented. Dashed boxes are later than v0.1.0.

```mermaid
flowchart TB
  classDef done fill:#d8f0d8,stroke:#2e7d32,color:#1b1b1b
  classDef partial fill:#fff1c7,stroke:#b7791f,color:#1b1b1b
  classDef planned fill:#ececec,stroke:#8a8a8a,color:#555,stroke-dasharray:4 3

  subgraph clients[Clients]
    browser[Browser]
    cli["morrow-glow CLI<br/>up · status · down · token · doctor · extract"]
    agent[AI agent]
  end

  subgraph app[Application]
    web["Web UI<br/>Laravel Rust + React/shadcn<br/>apps/web"]
    cp["Control Plane API v1<br/>Rust/Axum<br/>crates/control-plane"]
    mcp[Read-only MCP gateway]
    registry[("Registry<br/>PostgreSQL: IDs, saved queries,<br/>change sets, audit")]
  end

  subgraph semantic[Semantic layer]
    onto["Open Ontologies<br/>RDF/OWL/SHACL, child process"]
    metricflow[MetricFlow metrics]
  end

  subgraph orchestration[Pipelines]
    gen["Synthetic data generator<br/>demo/generator"]
    dagster["Dagster<br/>code server · daemon · webservers"]
    dlt[dlt ingestion]
    dbt["dbt-oss 2 + DuckDB"]
    editor[Pipeline editing<br/>change sets, ADR-0012]
  end

  subgraph lake[Lakehouse]
    polaris["Apache Polaris<br/>Iceberg REST catalog"]
    rustfs[("RustFS<br/>S3 API")]
    pg[("PostgreSQL<br/>Polaris state")]
    query[DuckDB query editor<br/>read-only identity]
  end

  browser --> web --> cp
  cli --> cp
  agent --> mcp --> cp
  cp --> registry
  cp --> onto
  cp --> metricflow
  cp -->|GraphQL, internal only| dagster
  cp -.->|reads run records| orchestration
  cp --> editor
  cp --> query
  editor --> dagster
  gen --> dlt
  dagster --> dlt
  dagster --> dbt
  dlt --> polaris
  dbt --> polaris
  query --> polaris
  polaris --> rustfs
  polaris --> pg

  class browser,cli,web,cp,dagster,dlt,dbt,polaris,rustfs,pg,gen done
  class onto partial
  class agent,mcp,registry,metricflow,editor,query planned
```

What each state means in detail:

| Part | State | What exists | What is missing |
|---|---|---|---|
| Web UI | implemented | 10 screens: sign-in, Overview, Catalog, Lineage, Pipelines, run detail, Ontology, Metrics, Agent audit, error | editing screens (A3, A5), query editor, final visual design |
| Control Plane | implemented | read API v1 (13 routes, [`openapi.json`](../../crates/control-plane/src/openapi.json)), run launch and cancel, per-install token | persistent registry, write APIs for editing, MCP |
| Local sign-in | implemented | per-install token exchanged for a session (ADR-0011, Local mode) | Team mode with OIDC (v1.0 must) |
| Pipelines | implemented | generator → dlt → Bronze → dbt Silver/Gold with ~200 tests as Dagster asset checks; CDC stage 1 | editing from the UI |
| Lakehouse | implemented | Polaris on RustFS and PostgreSQL, writer and reader principals, no credential vending | read-only storage identity for queries (TM-E6) |
| Ontology | partial | ontology loaded through Open Ontologies; reasoning (OWL 2 RL), lint, rule pack and SHACL findings; graph view with asserted and inferred edges, inspector, classes; mapping check against the newest dbt run | verifying the findings against the specification, links from each class to catalog and lineage, label layout (B1–B4) |
| Lineage | partial | table level from the dbt manifest | column level in the product (spike #47 done) |
| Metrics | partial | the golden revenue query's recorded result | MetricFlow definitions (moved after A3–A5 and B1–B4) |
| Agent audit | partial | screen with labelled sample data | MCP gateway and its real audit |
| Registry (PostgreSQL) | planned | the ID scheme as a library (`crates/metadata-core`, ADR-0007) | the database; needed first by saved queries (A5) |
| MCP gateway | planned | — | W11 |
| DuckDB query editor | planned | sandbox spike (#22) | A5 |
| Kubernetes, cloud | later | design only (`GRAND_DESIGN.md` §3; ADR-0020 on hold) | — |

## What runs on `morrow-glow up` today

Eight long-running containers and six one-shot jobs, on internal networks with no route outside; only `web` publishes a port.

```mermaid
flowchart LR
  classDef pub fill:#d8f0d8,stroke:#2e7d32,color:#1b1b1b
  classDef job fill:#f4f4f4,stroke:#9a9a9a,color:#333,stroke-dasharray:3 3

  user((Browser)) -->|127.0.0.1:8000| web
  subgraph app_net[network app]
    web[web]
    cp[control-plane]
  end
  subgraph control_net[network control]
    ops[dagster-webserver-ops]
  end
  subgraph internal_net[network internal, no outbound]
    code[dagster-code]
    daemon[dagster-daemon]
    polaris[polaris]
    rustfs[(rustfs)]
    postgres[(postgres)]
  end
  web -->|HTTP, bearer token| cp
  cp -->|GraphQL| ops
  ops -->|gRPC| code
  daemon -->|gRPC| code
  code -->|Iceberg REST| polaris
  code -->|S3| rustfs
  polaris --> rustfs
  polaris --> postgres

  init1[control-plane-secrets]:::job
  init2[dagster-data-init]:::job
  init3[dlt-runs-init]:::job
  init4[polaris-db-setup]:::job
  init5[polaris-bootstrap]:::job
  init6[lakehouse-bootstrap]:::job
  class web pub
```

The Control Plane reads the dbt and dlt run records from the `dbt-runs` and `dlt-runs` volumes (read-only mounts), not from the pipelines' containers. Open Ontologies runs inside the Control Plane's container as a child process with no network port. Details per service: [components](components.md#compose-services).

## Repository map

| Path | What it is | Language |
|---|---|---|
| `apps/cli` | the `morrow-glow` command | Rust |
| `apps/web` | web UI: Laravel Rust server, React pages | Rust, TypeScript |
| `crates/control-plane` | Control Plane API | Rust |
| `crates/connector-sdk` | what the metadata extractors share | Rust |
| `crates/metadata-core` | canonical resource IDs (ADR-0007) | Rust |
| `connectors/dbt`, `connectors/dlt` | metadata extractors (ADR-0014) | Rust |
| `demo/generator` | synthetic retail data | Python |
| `demo/ingestion` | dlt ingestion into Bronze | Python |
| `demo/dbt` | dbt project: Silver, Gold, tests | SQL, YAML |
| `demo/dagster` | Dagster code location | Python |
| `demo/ontology` | the project's ontology and SHACL shapes | Turtle |
| `deployments/compose` | the stack: Compose files, images, developer scripts | YAML, sh |
| `config/` | domains and generated configuration (ADR-0009) | TOML |
| `docs/adr` | decisions | Markdown |
| `docs/progress` | one record per PR | Markdown |
| `spikes/` | time-boxed experiments; not product code | mixed |
| `tools/` | repository checks and developer tools | sh, Python |
