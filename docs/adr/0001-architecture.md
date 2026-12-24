# ADR-0001: Architecture baseline — one control plane, separate models, adapters, loopback-first runtime

- Status: Proposed in PR; Accepted when the founder merges it. Each component claim stays unverified until its validation step below passes.
- Date: 2026-12-10
- Deciders: founder
- Related: `GRAND_DESIGN.md` §2–§4 and §7, ADR-0002 (RustFS), ADR-0003 (Open Ontologies), ADR-0004 (preview environment), D002, D003, D004, D007, D011

> Everything in this ADR is **planned architecture** unless the "Verified" column says otherwise. As of 2026-12-11, `main` contains the repository baseline, the CLI skeleton with `doctor` (#4, #11) and the Compose Playground with PostgreSQL and RustFS (#7, #10).

## Context

`GRAND_DESIGN.md` §2 describes the intended product: a Rust control plane over open-source data components (Iceberg, Polaris, RustFS, dlt, dbt, Dagster, DuckDB, Open Ontologies, MetricFlow) with a read-only MCP interface. Implementation starts in M0–M1, and every later deliverable, the threat model (next M0 deliverable) and the `doctor` checks (W2) need a fixed answer to four questions:

1. Which component may talk to which, and who is the single point of policy enforcement?
2. Where does each kind of truth live (physical metadata, execution lineage, business ontology, metric semantics, policy), so that they are never conflated (non-negotiable 7, `AGENTS.md` operating rule 4)?
3. How is upstream-specific code kept out of the core, so that a relicensed or abandoned upstream can be replaced (upstream risk register)?
4. What runs where in v0.1.0, and what is reachable from outside the host?

This ADR records those answers so that changing them requires a new ADR instead of a silent drift.

## Decision

1. **One control plane is the product boundary.** The browser UI (React + TypeScript, including the embedded demo dashboard), the CLI and AI agents call only the Rust control plane (Axum): versioned REST with OpenAPI, and the read-only MCP gateway it hosts. No client calls Polaris, Dagster, Open Ontologies, DuckDB, RustFS or PostgreSQL directly. Authentication, authorization, audit, bounded queries and policy are enforced there and nowhere else. The only exceptions bind to `127.0.0.1` only: upstream admin consoles kept for learners (Dagster webserver; RustFS console off by default), labeled as unauthenticated; and, until the control plane exists (W10), service APIs that development tools on the same host need (today the RustFS S3 API). Each such port is listed in `deployments/compose/README.md` and checked by `doctor`; it is not a supported client interface and is reviewed again when the control plane arrives.
2. **Separate models, one identity graph.** Each kind of truth has one source of truth and its own store (table below). The control plane's registry links them only through canonical resource IDs with provenance (`GRAND_DESIGN.md` "Canonical resource graph"); it never copies one model into another, never infers business meaning from column names, and keeps Open Ontologies' ontology-operation lineage apart from execution lineage.
3. **Adapters at every upstream.** Core crates (`crates/control-plane`, `crates/metadata-core`, `crates/security-core`, `crates/connector-sdk`) contain no upstream or cloud SDK. Upstream-specific code lives in `connectors/*` and `services/*-adapter` behind traits defined in `connector-sdk`. Every adapter has contract tests against the pinned upstream version and an ADR with upstream verification before it is written (`GRAND_DESIGN.md` §2 upstream validation gate).
4. **MetricFlow is the metric definition authority in v0.1.0.** The platform's Semantic Contract references metric definitions; it is compiled and validated against MetricFlow and Open Ontologies and is never a second editable source of metric definitions.
5. **Loopback-first runtime for v0.1.0.** The supported runtime is the Docker Compose Playground profile: every published port bound to `127.0.0.1`, generated credentials through `*_FILE`, fail-closed `${VAR:?}`, telemetry off where the upstream has a switch (outbound lookups that cannot be switched off are listed in the telemetry inventory, #9), images by digest. Open Ontologies publishes no port at all and is reachable only from the control plane's network. Other profiles are specification only.
6. **Code-executing components are a separate trust zone.** dbt projects, Dagster code locations and dlt pipelines run code; they get no credentials beyond their own job and are never reachable from the MCP gateway.

### Sources of truth

| Model | Source of truth (Core tier) | Store | Exposed through | Never |
|---|---|---|---|---|
| Physical metadata | Apache Polaris (Iceberg REST catalog) over Apache Iceberg tables | Polaris persistence; Iceberg metadata in S3-compatible storage (RustFS locally) | Control plane registry (links + selected aggregates) | Ingest all manifests or data files into the registry or RDF |
| Execution lineage | Dagster runs and assets; dbt `manifest.json`/`run_results.json`; dlt load results | Upstream systems; registry keeps IDs, cursors and provenance | Control plane lineage API | Hand-authored edges presented as run truth |
| Business ontology | Open Ontologies (RDF, OWL, SHACL) | Open Ontologies store (persistence model decided W8, D006) | Control plane ontology API (read); writes via plan/apply with approval | Expose ontology write tools to agents |
| Metric semantics | MetricFlow definitions | dbt project (semantic models, metrics) | Control plane metric API, MCP (bounded) | A second editable metric definition |
| Policy | Control plane | PostgreSQL registry | Enforced on every API and MCP call | Delegate authorization to an upstream UI |
| Registry and state | Control plane | PostgreSQL: stable IDs, sync cursors, approvals, user metadata | Control plane APIs | Store bulk lineage events |

Data flows (Core): dlt ingests into Bronze; dbt builds Silver and Gold; Dagster orchestrates; tables are Iceberg in S3-compatible storage, catalogued by Polaris; DuckDB is the default query engine, embedded per job or per query and sandboxed (`GRAND_DESIGN.md` §4, W4) because it is not a security boundary.

### Trust zones

```mermaid
flowchart TB
  subgraph Z0["Z0 Clients (untrusted input)"]
    B["Browser UI (React)"]
    C[CLI]
    A[AI agent via MCP]
  end
  subgraph Z1["Z1 Control plane (only policy enforcement point)"]
    CP["Rust control plane: authn/authz, audit, REST/OpenAPI, MCP gateway, registry access"]
  end
  subgraph Z2["Z2 Internal services (host-internal network; loopback-only exceptions in decision 1)"]
    PG[(PostgreSQL registry)]
    PO[Apache Polaris]
    OO["Open Ontologies (no published port, control plane only)"]
    MF[MetricFlow]
    DQ["DuckDB query sandbox (per query)"]
  end
  subgraph Z3["Z3 Code execution (runs project code)"]
    DG["Dagster (webserver loopback only)"]
    DB[dbt Core]
    DL[dlt]
  end
  subgraph Z4["Z4 Storage"]
    S3[("RustFS, S3 API: Iceberg data and metadata")]
  end
  subgraph Z5["Z5 External"]
    SRC[User-configured sources]
    REG[Upstream image registries, pull time only]
  end
  B --> CP
  C --> CP
  A --> CP
  CP --> PG
  CP --> PO
  CP --> OO
  CP --> MF
  MF -.->|compiled SQL| DQ
  CP --> DQ
  CP --> DG
  DG --> DB
  DG --> DL
  DL -->|SSRF allowlist| SRC
  DL --> S3
  DB --> DQ
  PO --> S3
  DQ --> S3
```

The edges between dbt, DuckDB, Polaris and the Iceberg tables depend on the Iceberg writer and catalog interaction chosen in W3 (D003). The dashed edge is the intended MetricFlow path: MetricFlow compiles metric queries to SQL, and the engine that runs that SQL for the demo is decided in W9 (D004). The diagram shows the intended zones, not a verified data path.

| Boundary | Main threats (expanded in threat model v1) | Planned control | Verified |
|---|---|---|---|
| Z0 → Z1 | Prompt injection through tool results, exfiltration, CSRF, DNS rebinding on local HTTP | Read-only MCP allowlists, bounded results, untrusted-data labels, `Origin`/`Host` checks, loopback-only demo auth | No (W10–W11) |
| Host → published ports (Z2–Z4) | Unauthenticated admin UIs or service APIs exposed beyond the host | `127.0.0.1` binds; `doctor` fails on a non-loopback binding | Partly: `doctor` fails on a port published on all interfaces (#11, end-to-end test); consoles arrive later |
| Z1 → Z2 | Over-privileged service credentials, SQL that reads files or URLs | Per-service generated credentials, DuckDB external access off and configuration locked | No (W2, W4) |
| Z1 → Open Ontologies | Write tools reachable by agents, XXE, `owl:imports`/`SERVICE` fetches | No published port, read path only for agents, parser hardening, limits | No (W8) |
| Z3 → Z5 | SSRF to metadata or private addresses; running third-party project code | Connector allowlist, link-local and private ranges denied by default; code-execution warning | No (W5, W13) |
| Z2/Z3 → Z4 | Default object-store credentials, console CORS `*` | Generated credentials, console off, loopback bind | Partly: RustFS smoke test (ADR-0002) |
| Build/pull → Z5 | Compromised image or package | Images by digest, lockfiles with hashes, no runtime fetches | Partly: CI tools pinned (`docs/security/repository-baseline.md`) |

### Repository layout

Follows `GRAND_DESIGN.md` §7. A directory is created only when its first real code arrives; no empty placeholder crates.

| Path | Purpose | State |
|---|---|---|
| `apps/web/` | React + TypeScript UI in a Laravel Rust application (ADR-0017), calls only the control plane API | Planned (W11) |
| `apps/cli/` | CLI (`init`, `doctor`, `up`, ...); binary name provisional (D001) | Skeleton with `doctor` (#4, #11); other commands planned |
| `crates/control-plane/` | Axum service, REST/OpenAPI, MCP gateway | Planned (W10) |
| `crates/metadata-core/` | Canonical IDs, resource graph, provenance | Started: registry IDs and canonical keys ([ADR-0007](0007-canonical-resource-ids.md), proposed); resource graph and provenance planned |
| `crates/security-core/` | Authn/authz abstractions, audit | Planned (W10) |
| `crates/connector-sdk/` | Adapter traits | Planned (W4): `CatalogSource` proposed in ADR-0008 |
| `connectors/`, `services/*-adapter/` | Upstream-specific adapters | Planned (W3–W9); the Polaris collector is proposed in ADR-0008 |
| `deployments/compose/` | Playground profile | PostgreSQL and RustFS with health checks and reset (#7, #10); Polaris planned (W3) |
| `demo/` | Synthetic data generator, pipelines, ontology, metrics and dashboard for the guided demo (D005) | Planned (W5–W12) |

## Upstream verification

This ADR fixes structure, not versions. Each upstream is verified in its own ADR before its adapter is written.

| Component | ADR | Status |
|---|---|---|
| RustFS | [ADR-0002](0002-local-object-store-rustfs.md) | Image digest, license, default-credential fallback and console CORS verified 2026-12-10; Iceberg round trip through Polaris in the W2 spike (#12) and in the Playground (#16, #19); DuckDB read path through Polaris measured in the W4 sandbox spike (#22) |
| Open Ontologies | [ADR-0003](0003-open-ontologies-as-core.md) | Pin, contract tests and isolation pending W8 |
| Apache Polaris, Apache Iceberg writer | [ADR-0006](0006-iceberg-writer.md) (Proposed, D003); collector: [ADR-0008](0008-polaris-collector.md) (Proposed) | Polaris 1.9.1 on RustFS 1.0.7 runs in the Playground with credential vending off (#16, #19); writers measured in the W2 (#12) and W3 (#17) spikes |
| DuckDB sandbox settings | [ADR-0006](0006-iceberg-writer.md), validation item 4 | Measured in the W4 spike (#22); known gaps in threat model TM-D1 |
| dlt, dbt Core, Dagster | to be written (W5–W7) | Not verified |
| MetricFlow dialect support | to be written (W9, D004) | Not verified |
| Demo and public authentication | threat model v1 (W1), D007 | Not decided |

## Consequences

- **Positive:** one place to enforce and audit policy; upstreams can be replaced behind adapters; each model keeps a single source of truth, so metric and ontology disagreements are visible instead of silently merged; the threat model and `doctor` checks have concrete zones to test.
- **Negative:** the control plane is a single point of failure and a bottleneck, and every upstream feature needs adapter work before users see it; learners cannot use upstream UIs except the loopback consoles; MetricFlow as metric authority ties metric definitions to the dbt semantic layer format (mitigated by keeping definitions exportable).
- **Harder later:** exposing the stack beyond loopback needs TLS, OIDC, CSRF/session controls and RBAC (D007); a Kubernetes profile needs NetworkPolicy to reproduce the zones that Compose networks provide locally.

## Validation plan

| Claim | Check | When |
|---|---|---|
| No service is reachable beyond loopback | `doctor` fails on a deliberately exposed port (verified, #11); `verify` (planned, `GRAND_DESIGN.md` §3) lists published ports | W2 (`doctor`), W12 (`verify`) |
| Iceberg path works through the chosen catalog and writer | Create, list and read one table through Polaris on RustFS | W3 |
| DuckDB sandbox holds | Sandboxed query cannot read `/etc/passwd` or fetch a URL | W4 |
| Execution lineage comes from real runs | Asset graph reflects actual Dagster runs | W7 |
| Ontology is isolated | Open Ontologies has no published port; contract tests pass at the pinned commit; agents see no write tool | W8 |
| Metric authority is single | Metric result equals an independent SQL fixture; contract does not hold editable metric definitions | W9 |
| Clients reach upstreams only through the control plane | API and MCP return data with provenance; MCP exfiltration fixture passes | W10–W11 |

If a check fails, the ADR is revisited before the component is marked Core-ready; a failure that needs a boundary relaxed is an escalation trigger (`AGENTS.md`).

## Replacement path

- Upstream components: replace behind the adapter traits in `connector-sdk`; only the adapter and its contract tests change.
- Control plane framework: the external contract is the versioned OpenAPI and MCP tool schema, not Axum; a framework change keeps those stable.
- Runtime: Compose networks map to Kubernetes namespaces and NetworkPolicy in a later profile; zones and controls stay the same.
