# Architecture overview

> Entry point for reading the code against the specification. It describes `main`; each feature PR updates the parts that it changes.
> Read next: [components](components.md) · [interfaces](interfaces.md) · [sequences](sequences.md) · [lineage](lineage.md) · [scripts and tests](scripts-and-tests.md).
> Normative intent stays in [`GRAND_DESIGN.md`](../../GRAND_DESIGN.md) and the [ADRs](../adr/); this page says what exists, what is partial and what is planned, and where to find it.

## Core concept

**For whom (founder decision 2027-01-01, [ADR-0027](../adr/0027-learning-playground.md)):** engineers who learn the modern data stack, mainly on their own. It is a sandbox in their own environment where they use, build and operate the services, as far as their level allows, without touching a company's environments. Two profiles are planned: *Light* (Docker Compose, v1.0.0) and *Full* (the services on a Kubernetes cluster that the learner manages, v2.0.0). Today part of Light exists.

morrow-glow is a fully open-source, vendor-neutral, self-hostable data platform that is **semantic-first**: the business meaning of the data (an ontology of classes and relations) is a first-class layer above the physical tables, not documentation beside them.

**The strength it aims for (founder decision 2026-12-26):** from a business concept, trace in one screen to the data that implements it, its quality and its provenance. For example, from the class *Order line* to the Gold table `gold.fct_order_items`, each of its columns, the dbt tests that hold on them, the run that last built them and the Bronze batches they came from.

To make that trace trustworthy, the platform keeps five kinds of metadata apart and links them explicitly (`GRAND_DESIGN.md`, non-negotiable 7):

| Kind | What it says | Where it comes from today |
|---|---|---|
| Physical metadata | which tables, columns and snapshots exist | Polaris (Iceberg REST), dbt manifest |
| Execution lineage | which run read and wrote what, when | Dagster runs, dlt load reports, dbt run results (ADR-0014, ADR-0015) |
| Business ontology | what the data means: classes, relations, rules | `demo/ontology/retail.ttl` read by Open Ontologies (ADR-0003) |
| Metric semantics | how a measure is computed | the metrics in the dbt project, computed by MetricFlow (ADR-0025) |
| Policy | who may see or do what | local access token today; classification and policies planned |

The other commitments that shape the code:

- **One product, one command.** `morrow-glow up` builds and starts everything; only the web UI's port is published, on `127.0.0.1` (ADR-0019).
- **Open formats and interfaces**, so that components can be replaced: Iceberg, RDF/OWL/SHACL, Iceberg REST, the S3 API, OpenAPI, MCP.
- **Established product behaviour as the yardstick** (founder, 2026-12-24): screens and APIs follow how managed data platforms (Databricks Unity Catalog and Jobs, Snowflake, dbt Cloud, Dagster+) behave and name things.
- **Secure defaults:** loopback only, no default credentials, upstream telemetry off, agents read-only.
- **Verified claims only:** documentation states what a test or a reproducible command shows.

## Target architecture (v0.1.0) with implementation state

Colours (one blue scale, darker = further along): **dark blue** = implemented and tested; **mid blue** = partly implemented; **pale blue, dashed** = planned, not implemented. Storage (databases, object store) is **grey**, dashed when planned.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#dbe8f7", "primaryBorderColor": "#2f5f98", "primaryTextColor": "#0f2440", "lineColor": "#4a6a92", "clusterBkg": "#f5f8fc", "clusterBorder": "#b7cbe3", "actorBkg": "#dbe8f7", "actorBorder": "#2f5f98", "actorTextColor": "#0f2440", "actorLineColor": "#9fb9da", "signalColor": "#2f4f78", "signalTextColor": "#0f2440", "noteBkgColor": "#eef4fb", "noteBorderColor": "#9fb9da", "noteTextColor": "#0f2440", "activationBkgColor": "#c4d9f1", "labelBoxBkgColor": "#dbe8f7", "labelBoxBorderColor": "#2f5f98", "loopTextColor": "#0f2440", "edgeLabelBackground": "#ffffff"}, "sequence": {"wrap": true, "width": 120, "actorMargin": 24, "noteMargin": 8}}}%%
flowchart TB
  classDef done fill:#2f6db5,stroke:#1d4a80,color:#ffffff
  classDef partial fill:#9cc0e8,stroke:#2f6db5,color:#0f2440
  classDef planned fill:#eef4fb,stroke:#7fa3cf,color:#3c5675,stroke-dasharray:4 3
  classDef store fill:#d5d9df,stroke:#5f6b7a,color:#1f2933
  classDef storeplanned fill:#eceef1,stroke:#9aa3ae,color:#4b5563,stroke-dasharray:4 3

  subgraph clients[Clients]
    direction LR
    browser[Browser]
    cli["morrow-glow CLI<br/>up · status · down<br/>token · doctor · extract"]
    agent[AI agent]
  end

  subgraph app[Application]
    direction TB
    web["Web UI<br/>Laravel Rust +<br/>React/shadcn"]
    mcp[Read-only<br/>MCP gateway]
    cp["Control Plane<br/>API v1, Rust/Axum"]
    registry[("Registry<br/>PostgreSQL")]
    query[Model editor<br/>read-only identity]
    editor[Pipeline editing<br/>change sets]
  end

  subgraph semantic[Semantic layer]
    direction TB
    onto["Open Ontologies<br/>RDF/OWL/SHACL"]
    metricflow[MetricFlow<br/>metrics]
  end

  subgraph orchestration[Pipelines]
    direction TB
    dagster["Dagster<br/>code server · daemon<br/>webservers"]
    gen["Synthetic data<br/>generator"]
    dlt[dlt ingestion]
    dbt["dbt-oss 2<br/>+ DuckDB"]
  end

  subgraph lake[Lakehouse]
    direction LR
    polaris["Apache Polaris<br/>Iceberg REST catalog"]
    rustfs[("RustFS<br/>S3 API")]
    pg[("PostgreSQL<br/>Polaris state")]
  end


  browser --> web --> cp
  cli --> cp
  agent --> mcp --> cp
  cp --> registry
  cp --> query
  cp --> editor
  cp --> onto
  cp --> metricflow
  cp -->|"GraphQL, internal only;<br/>reads run records"| dagster
  editor --> dagster
  gen --> dlt
  dagster --> dlt
  dagster --> dbt
  dlt --> polaris
  dbt --> polaris
  query --> polaris
  polaris --> rustfs
  polaris --> pg

  class browser,cli,web,cp,dagster,dlt,dbt,polaris,gen,query,metricflow done
  class rustfs,pg store
  class registry storeplanned
  class onto partial
  class agent,mcp,editor planned
```

What each state means in detail:

| Part | State | What exists | What is missing |
|---|---|---|---|
| Web UI | implemented | 18 screens: Model editor, sign-in, Overview, Catalog, Lineage, Pipelines, an own pipeline and its form, run detail, Ontology, Metrics, one metric to explore, the form of a metric, a saved chart, the tables of the metrics and what one means, Agent audit, error | the other editing screens (A3, A5), final visual design |
| Control Plane | implemented | read API v1 (18 routes, [`openapi.json`](../../crates/control-plane/src/openapi.json)), run launch and cancel, per-install token | persistent registry, write APIs beyond saved models, MCP |
| Local sign-in | implemented | per-install token exchanged for a session (ADR-0011, Local mode) | Team mode with OIDC (after v2.0.0; a condition for shared installations, ADR-0027) |
| Pipelines | implemented | generator → dlt → Bronze → dbt Silver/Gold with ~200 tests as Dagster asset checks; CDC stage 1; own pipelines made on the screen (ADR-0026) | schedules (v1.0.0), loading own data (v0.2.0) |
| Lakehouse | implemented | Polaris on RustFS and PostgreSQL, writer and reader principals, a read-only storage user for queries, no credential vending | storage keys per environment (TM-E6) |
| Ontology | partial | ontology loaded through Open Ontologies; reasoning (OWL 2 RL), lint, rule pack and SHACL findings; graph view with asserted and inferred edges, inspector, classes; mapping check against the newest dbt run | verifying the findings against the specification, links from each class to catalog and lineage, label layout (B1–B4) |
| Lineage | partial | table level from the dbt manifest | column level in the product (spike #47 done) |
| Metrics | implemented | five metrics of the demo, defined in the dbt project, and people's own, defined on the screen on tables whose meaning they say; computed by MetricFlow; a chart by time, group and filter, which can be saved; averages and ratios of one's own are marked in development | the review of averages and ratios, dashboards, several metrics in a chart (v0.2.0) |
| Agent audit | partial | screen with labelled sample data | MCP gateway and its real audit |
| Registry (PostgreSQL) | planned | the ID scheme as a library (`crates/metadata-core`, ADR-0007) | the database; needed first by saved queries (A5) |
| MCP gateway | planned | — | W11 |
| Model editor | implemented | any SELECT as `mg_reader`, table and chart, save as a dbt model, build it alone or with the pipeline (ADR-0024); own Silver tables from Bronze with a checked key (ADR-0026) | saved queries (A5); incremental models and history |
| Kubernetes, cloud | later | design only (`GRAND_DESIGN.md` §3; ADR-0020 on hold) | — |

## What runs on `morrow-glow up` today

Nine long-running containers and six one-shot jobs, on internal networks with no route outside; only `web` publishes a port.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#dbe8f7", "primaryBorderColor": "#2f5f98", "primaryTextColor": "#0f2440", "lineColor": "#4a6a92", "clusterBkg": "#f5f8fc", "clusterBorder": "#b7cbe3", "actorBkg": "#dbe8f7", "actorBorder": "#2f5f98", "actorTextColor": "#0f2440", "actorLineColor": "#9fb9da", "signalColor": "#2f4f78", "signalTextColor": "#0f2440", "noteBkgColor": "#eef4fb", "noteBorderColor": "#9fb9da", "noteTextColor": "#0f2440", "activationBkgColor": "#c4d9f1", "labelBoxBkgColor": "#dbe8f7", "labelBoxBorderColor": "#2f5f98", "loopTextColor": "#0f2440", "edgeLabelBackground": "#ffffff"}, "sequence": {"wrap": true, "width": 120, "actorMargin": 24, "noteMargin": 8}}}%%
flowchart TB
  classDef pub fill:#2f6db5,stroke:#1d4a80,color:#ffffff
  classDef svc fill:#dbe8f7,stroke:#2f5f98,color:#0f2440
  classDef store fill:#d5d9df,stroke:#5f6b7a,color:#1f2933
  classDef job fill:#f5f8fc,stroke:#9fb9da,color:#3c5675,stroke-dasharray:3 3

  user((Browser)) -->|127.0.0.1:8000| web
  subgraph app_net[network app]
    direction LR
    web[web]
    cp[control-plane]
  end
  subgraph control_net[network control]
    ops[dagster-webserver-ops]
    medit[model-editor]
  end
  subgraph internal_net[network internal, no outbound]
    direction TB
    code[dagster-code]
    daemon[dagster-daemon]
    polaris[polaris]
    rustfs[(rustfs)]
    postgres[(postgres)]
  end
  jobs["one-shot jobs at start<br/>control-plane-secrets<br/>dagster-data-init · dlt-runs-init<br/>polaris-db-setup · dagster-db-setup · polaris-bootstrap<br/>lakehouse-bootstrap"]
  web -->|HTTP, bearer token| cp
  cp -->|GraphQL| ops
  cp -->|HTTP| medit
  medit -->|reads| polaris
  medit -->|reads| rustfs
  ops -->|gRPC| code
  daemon -->|gRPC| code
  code -->|Iceberg REST| polaris
  code -->|S3| rustfs
  polaris --> rustfs
  polaris --> postgres
  jobs -.->|prepare volumes, catalog| internal_net

  class web pub
  class cp,ops,medit,code,daemon,polaris svc
  class rustfs,postgres store
  class jobs job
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
| `config/` | domains (ADR-0009) and shared values (ADR-0022) | TOML, env |
| `docs/adr` | decisions | Markdown |
| `docs/progress` | one record per PR | Markdown |
| `spikes/` | time-boxed experiments; not product code | mixed |
| `tools/` | repository checks and developer tools | sh, Python |

## Project knowledge: the project's own parts as data (S0 to S3)

Two kinds of metadata are kept apart:

- **morrow-glow's own parts** (services, commands, screens, pipeline stages, tests, decision records) change only when the project changes. They are written by hand in [`docs/knowledge/project.ttl`](../knowledge/project.ttl) and shipped with each version: added, changed or removed in the same PR as the code.
- **Datasets that users define** change all the time. Users never maintain their metadata by hand: the product generates it from what they register (dlt sources, dbt models, Dagster assets) and from the extractors of ADR-0014. Users only map meaning (ontology classes and properties to tables and columns); a mapping whose table or column is gone is flagged on the Ontology screen, not deleted.

| Stage | What | When | State |
|---|---|---|---|
| S0 | `project.ttl` by hand: each part with `implementedBy` (paths), `testedBy`, `decidedBy`, `dependsOn`, `reads`, `writes`, `state`, and the interfaces it `provides` or `consumes` (one `project:Interface` per entry of [`interfaces.md`](interfaces.md)). The map [`docs/README.md`](../README.md) is the entry point: situations to documents. `tools/knowledge_check.py` (standard library) checks on every commit that every path exists, every reference is defined and every ADR is listed; with `--repository` (before a PR and in CI, not on commit) that the interfaces match `interfaces.md` and `openapi.json` and that the map links every document with no broken link; [`shapes.ttl`](../knowledge/shapes.ttl) holds the same rules in SHACL, validated by the pinned Open Ontologies in the Control Plane's tests | now | implemented |
| S1 | Parts generated from `openapi.json`, the dbt manifest, the Compose files and the Dagster definitions; the hand-written file keeps only what cannot be generated (decisions, intent); CI flags drift | after R0 | planned |
| S2 | Agents query the same knowledge through the read-only MCP (M4), not by reading files | M4 | planned |
| S3 | User agents reach data only through the semantic layer (ontology and metrics) | v0.2+ | planned |

Example question an agent answers from S0: "which tests hold the ingestion, and which ADRs set it?" — `project:Ingestion project:testedBy project:TestIngestUnit , project:TestIngestE2E ; project:decidedBy project:ADR-0006 , project:ADR-0015 , project:ADR-0016`.
