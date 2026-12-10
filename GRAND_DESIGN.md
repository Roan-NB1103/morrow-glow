# Semantic-First Open Data Platform: Grand Design

> Status: proposed architecture / execution charter, v0.1.0 planning baseline. 2026-12-10.  
> Audience: Claude Remote project agents, founder, future contributors.  
> This document is the **intent and decision baseline**, not proof that integrations already work. Agents must validate assumptions against pinned upstream versions before implementation.

## 0. Executive mandate

Build a **fully open-source, vendor-neutral, self-hostable, semantic-first modern data platform**. It should feel like one product while retaining replaceable, independently deployable components. First public release is a **reproducible local end-to-end reference demo**, not a production-ready enterprise service. The founder maintains it **best-effort**, welcomes contributions, and may later offer paid consulting, training and deployment services without making core features proprietary.

**Three simultaneous outcomes:** (1) demonstrable engineering portfolio with real runnable evidence, (2) educational OSS usable without vendor accounts, (3) a credible foundation for optional enterprise adoption and professional services.

**Non-negotiables**
1. OSS source, portable data, open interfaces, explicit licensing/NOTICE; no mandatory SaaS account.
2. One-command-ish first run, transparent prerequisites and failures; no fake green checks.
3. Secure defaults, least privilege, no hard-coded credentials or long-lived CI cloud keys.
4. All product functions can be understood through a coherent, licensed open-data demo.
5. Local-first v0.1.0; cloud/Kubernetes paths documented and staged, not falsely advertised as supported.
6. Agent-generated work requires tests, documentation, provenance and human review before merge.
7. Separate **physical metadata**, **execution lineage**, **business ontology**, **metric semantics** and **policy**; never conflate them.

## 1. Users and experience

| Persona | First-run journey | Success |
|---|---|---|
| Learner | Clone, prerequisites check, start demo, follow guided tour | Can trace a KPI from source to dashboard and MCP |
| Data engineer | Connect own source, create ingestion and dbt models | Can run, inspect and recover pipeline |
| Analytics engineer | Define entity, metric, SCD, mart | Can query consistent metrics and see provenance |
| Platform engineer | Choose deployment profile, identity/storage adapters | Can inspect generated manifests and constraints |
| OSS contributor | Reproduce CI locally, pick good-first-issue | Can submit isolated, tested PR |
| Enterprise evaluator | Review threat model, licenses, limitations, architecture | Can decide feasibility without sales contact |

Product promises must be scoped: **v0.1.0 = preview / local development only**. No SLA, HA, enterprise security certification or full cloud support implied.

## 2. Architecture and boundaries

```text
Browser / CLI / AI agent
         |
    Rust Control Plane (Axum: authn, authz, APIs, audit, adapters, configuration)
         |             |                  |
  Metadata Registry   Semantic Gateway    Deployment Manager
         |             |                  |
  Polaris / dbt /      Open Ontologies     Compose / Helm / OpenTofu profiles
  Dagster / dlt /      (RDF, OWL, SHACL)   (staged)
  OpenLineage          MetricFlow
         |             |                  |
         +---------- Query/Serving -------+
                      DuckDB (default) / Trino or Spark (optional)
                         |
                    Iceberg tables
                         |
                   S3-compatible storage
                         |
                  dlt -> Bronze -> dbt Silver -> Gold
```

### Component responsibility matrix

| Concern | Default | Boundary / caveat |
|---|---|---|
| Web UI | React + TypeScript | API-driven, not coupled to upstream internal UI |
| Control Plane | Rust / Axum | Product identity, policies, orchestration and unified read APIs |
| Registry and state | PostgreSQL | Stable IDs, sync cursors, approvals, user metadata, not bulk lineage events |
| Catalog | Apache Polaris | Iceberg REST Catalog; not business ontology |
| Table format | Apache Iceberg | Delta Lake via future adapter, not assumed native Polaris capability |
| Storage | S3-compatible API | Test MinIO-compatible local backend; GCS/Azure via adapters or compatible endpoint where validated |
| Ingest | dlt | Metadata, load result and lineage emitted via adapter |
| Transform | dbt Core | `manifest.json`, `run_results.json`, docs, tests |
| Orchestrate | Dagster | Assets, runs, schedules; execution truth |
| Query | DuckDB | Embedded/per-job; no multi-tenant query service assumed |
| Distributed query | Trino, optional | Later release; query adapter and compatibility tests |
| Compute | Spark, optional | Later release; operator and OpenLineage integration |
| Ontology | Open Ontologies | Rust RDF/OWL, SHACL, reasoning and ontology lifecycle; evaluate persistence/concurrency |
| Semantic metrics | MetricFlow | Metric definitions/SQL compilation; test dialect support; not all engines guaranteed |
| Semantic serving | Cube Core, optional | Separate optional profile; avoid competing metric sources of truth |
| Execution lineage | OpenLineage events, optional Marquez | Distinct from Open Ontologies' ontology-operation lineage |
| BI | Embedded demo dashboard, optional Superset | BI is consumer, not metric source of truth |
| Agent interface | Read-only MCP gateway | Explicit allowlists, bounded results, no secrets or arbitrary SQL by default |
| Human auth | OIDC via external IdP or Keycloak | Local demo may use isolated demo auth, never expose publicly |
| Secrets | External provider / OpenBao | Do not store plaintext in repo or config exports |
| Observability | OpenTelemetry + Prometheus/Grafana options | Scrub PII and secrets |
| IaC | OpenTofu | State encryption, protected apply, pinned providers |

**Upstream validation gate:** verify actual licenses, versions, REST endpoints, Docker images, API compatibility and deployment terms in an ADR before coding each adapter. README claims are not substitutes for integration tests. Open Ontologies upstream: https://github.com/fabio-rovai/open-ontologies .

### Canonical resource graph

Define versioned identifiers for `SourceSystem`, `Catalog`, `Namespace`, `PhysicalTable`, `Column`, `TableVersion`, `DbtModel`, `DltPipeline`, `DagsterAsset`, `JobRun`, `BusinessEntity`, `BusinessRelationship`, `SemanticMetric`, `Policy`, `Owner`, `DataContract`.

- Physical identity: connector + environment + catalog + namespace + native table ID; **do not join on display name alone**.
- Separate logical asset identity from version/snapshot and execution/run IDs.
- Store source-of-truth, observed timestamp, source version, provenance, confidence, mapping rule, and sync status for every derived relation.
- Canonical relation examples: `contains`, `depends_on`, `reads`, `writes`, `materializes`, `implements`, `measures`, `governed_by`, `has_version`, `derived_from`.
- Never infer business meaning solely from column names; mark suggestions as proposed and require approval.
- Avoid ingesting all Iceberg manifests, data files or per-row lineage into RDF. Store links to source systems and selected aggregate metadata.
- Keep an append-only audit trail of semantic changes; separate from event-stream lineage.

### Semantic Contract (proposed platform-owned schema)

```yaml
apiVersion: platform.example.io/v1alpha1
kind: SemanticContract
metadata:
  name: revenue
spec:
  businessConcept: urn:example:business:Revenue
  physicalSource:
    catalog: local
    namespace: gold
    table: fct_sales
    column: net_amount
  metric:
    name: total_revenue
    aggregation: sum
    timeDimension: order_date
  access:
    classification: internal
  validation:
    requireDescription: true
```

This is **not** native Open Ontologies or MetricFlow syntax. Implement a compiler/adapter with validation and explicit unsupported-feature errors. In v0.1.0 prefer MetricFlow as metric definition authority; the contract references or imports it, rather than silently maintaining two editable sources. Cube mapping is later and must not claim lossless translation.

### Sample RDF (illustrative)

```turtle
@prefix ex: <https://example.org/vocab/> .
@prefix demo: <https://example.org/demo/> .
demo:Order a ex:BusinessEntity .
demo:gold_orders a ex:IcebergTable ; ex:implements demo:Order .
demo:dbt_fct_orders a ex:DbtModel ; ex:materializes demo:gold_orders .
```

Ontology validation gates: RDF parse, vocabulary lint, SHACL, reasoning consistency, proposed change plan, reviewer approval, apply, rollback test. Ontology blast radius != data pipeline downstream impact; merge results in Control Plane only with provenance.

## 3. Deployment design: portability by contract

Profiles are **operational choices**, provider adapters are **implementation choices**. No vendor-specific SDK in core business logic.

| Profile | Status for v0.1.0 | Runtime | Authentication | Intended use |
|---|---|---|---|---|
| Playground | Supported | Docker Compose | Local-only demo / optional OIDC | Guided tutorial |
| Developer | Target, partially supported | Compose | OIDC when exposed | Own datasets |
| Production | Specification only | Kubernetes + external persistent services | OIDC + workload identity | Future supported profile |
| Enterprise | Specification only | HA Kubernetes | External IdP, KMS, policy | Future |
| Custom | Documented interfaces | User-managed | User-managed OIDC/workload identity | Expert users |

Example **proposed** config:

```yaml
profile: playground
orchestrator: compose
storage:
  driver: s3-compatible
  endpointEnv: OBJECT_STORE_ENDPOINT
identity:
  mode: local-demo
compute:
  default: duckdb
features:
  distributedCompute: false
  cubeServing: false
```

Proposed CLI contract (not yet implemented):

```bash
platform init
platform doctor
platform up --profile playground
platform demo seed
platform demo verify
platform status
platform down
# Later:
platform deploy --profile production --provider gcp --dry-run
```

`doctor` checks Docker/Compose versions, memory, disk, ports, CPU architecture, filesystem permissions, networking, image signatures if configured, TLS/identity when exposed, and required object-store/database readiness. `verify` runs an end-to-end functional smoke test, not merely HTTP health checks.

### Cloud mapping (future validated templates)

| Interface | GCP | AWS | Azure | Self-hosted |
|---|---|---|---|---|
| Kubernetes | GKE | EKS | AKS | k3s / upstream K8s |
| Object store | GCS via adapter/verified S3 compatibility | S3 | Blob via adapter | S3-compatible store |
| PostgreSQL | Cloud SQL | RDS | Azure Database for PostgreSQL | PostgreSQL operator |
| Workload credentials | Workload Identity Federation | EKS Pod Identity / IRSA | Entra Workload ID | SPIFFE/SPIRE or external secret provider |
| Secret manager | Secret Manager | Secrets Manager | Key Vault | OpenBao |
| Image registry | Artifact Registry | ECR | ACR | OCI registry |
| Network ingress | Gateway API implementation | Gateway API implementation | Gateway API implementation | Gateway API implementation |

**Auth distinction:** human OIDC and workload identity are different flows. Test issuer, audience, subject, token refresh, namespace/service-account binding and cloud IAM. Provider-neutral *interface* does not mean identical security implementation. GCS and Azure Blob are not assumed to be S3-compatible without a validated adapter. R2/Cloudflare Workers are optional edge integrations, not default dependencies. Workers handle gateway/edge logic; stateful or long-running data services stay in containers/Kubernetes unless verified otherwise.

### Custom deployment constraints catalog (must ship as `docs/constraints.md`)

| Domain | User must decide / validate |
|---|---|
| Architecture | amd64/arm64 image availability; CPU instruction requirements; OS and filesystem semantics |
| Capacity | RAM, CPU, ephemeral disk, concurrency, dataset sizes, cold start, network egress |
| Storage | S3 consistency/compatibility, multipart uploads, versioning, retention, encryption, backup, recovery |
| Iceberg | REST Catalog compatibility, writer concurrency, optimistic commits, engine/version matrix |
| Delta | Distinct transaction log and catalog behavior; optional adapter and interoperability limits |
| Compute | DuckDB process isolation and file locking; Spark/Trino dialect and memory limits |
| dbt/MetricFlow | Adapter support, SQL dialect, metric features, tests and timezone behavior |
| Orchestration | Run retry/idempotency, schedules, timezone, queue limits, backfills |
| Ontology | Oxigraph persistence, snapshot/reload, write serialization, reasoning scale, SHACL cost |
| Lineage | Event delivery, deduplication, retention, missing column lineage, provenance |
| Identity | OIDC provider, token audiences, group claims, session rotation, service accounts |
| Secrets | Key ownership, secret injection, rotation, no env dumps or logs |
| Networking | DNS, TLS, ingress, egress controls, private endpoints, CORS, CSP, proxies |
| Kubernetes | StorageClasses, CRDs, Gateway controller, NetworkPolicy enforcement, Pod Security, quotas |
| Upgrade | Schema migration, pinned image digests, backups, rollback, version compatibility |
| HA/DR | RPO/RTO, database failover, object-store recovery, single-writer components |
| Compliance | Data residency, PII, open-data licensing, audit retention, local law |
| Costs | Storage, egress, managed database, compute idle time, logs, support effort |
| Security | Threat model, trust boundaries, untrusted PRs, signing, SBOM, incident contact |

Ship a machine-readable compatibility matrix with status `tested`, `experimental`, `planned`, `unsupported`, last test date, and pinned versions. **Never label a configuration supported based solely on design intent.**

## 4. Security architecture and release chain

Threat model: credential theft in CI, compromised upstream package/image, malicious PR, poisoned dataset/SQL, exposed API, SSRF through connectors, cross-tenant data leaks, MCP prompt injection/tool misuse, state-file leakage, stolen release-signing credentials, dependency abandonment.

Controls:
- No production credentials in PR workflows; no `pull_request_target` execution of untrusted code with secrets.
- GitHub OIDC federation with repository/branch/environment-scoped trust; short-lived cloud credentials; protected release environments and human approval.
- Separate test/build/sign/publish identities. Pin GitHub Actions by immutable commit SHA, third-party images by digest and language dependencies by lockfile.
- Produce SPDX or CycloneDX SBOM, SLSA-style provenance, sign images with Sigstore Cosign; verify digest + provenance identity at deploy, not signature presence alone.
- Automated dependency/license/secrets/IaC/container scans; track critical findings with exceptions and expiry. OpenSSF Scorecard and reproducible build checks as maturity goals.
- Non-root containers, read-only root FS where feasible, dropped capabilities, network egress controls, scoped service accounts, secrets provider integration.
- SQL execution is read-only and parameterized by default; bounded rows/time/cost; no arbitrary agent-triggered mutation. MCP tool permissions explicit, human confirmation for changes.
- Demo credentials only for isolated loopback environment. Public exposure requires TLS, OIDC, CSRF/session controls, RBAC and audit.
- OpenTofu remote state encrypted with access control, locking, backup and isolated apply identity. Encryption at rest does not protect a compromised runner.
- SECURITY.md with private vulnerability intake, no guaranteed fix SLA, supported versions, disclosure and mitigation guidance. If severe unresolved risk exists, label release unsafe for production or withdraw artifacts.
- Incident runbooks: rotate credentials, revoke tokens, disable publishing, quarantine release, verify digests, notify users, restore from trusted state.

Do not assert a specific HashiCorp incident's scope without separately checking primary-source advisories. The threat model must stand independently of any one incident.

## 5. Demo: an executable reference architecture

### Dataset strategy

Primary v0.1.0 demo: **Jaffle Shop-style fictional retail** data where redistribution/license and provenance are verified; otherwise generate **clearly labeled synthetic** retail rows under the project's own license. Prefer a small, deterministic, offline-bundled dataset so first run does not depend on external APIs. Optional second tutorial: NYC TLC trip records or other public data **only after verifying dataset license, attribution, size and redistribution rules**. Publicly accessible does not automatically mean redistributable or unrestricted.

Demo domain: customers, orders, order_items, products, payments, stores, returns. Include controlled corrections and late-arriving events to demonstrate SCD Type 2, incremental ingestion, deduplication and backfills. Data must contain no real PII.

### Pipeline and artifacts

```text
Seed files / optional open-data fetch
   -> dlt ingestion (source metadata, batch ID, tests)
   -> Bronze Iceberg: raw_customers, raw_orders, raw_order_items, raw_payments
   -> dbt Silver: cleaned, typed, deduplicated, conformed, tested
   -> dbt Gold: dim_customer_scd2, dim_product, dim_date, fct_order_items, mart_revenue
   -> MetricFlow: total_revenue, order_count, average_order_value
   -> Dashboard + read-only MCP query tools

Dagster orchestrates ingestion and transforms and displays asset dependencies.
Polaris catalogs Iceberg tables; DuckDB queries data where compatibility is validated.
Open Ontologies relates Customer/Order/Product/Revenue to physical assets.
OpenLineage events join run-level lineage where available.
```

**SCD2 acceptance fixture:** customer segment changes on a known date; two versions with non-overlapping validity windows, exactly one current row; facts resolve to dimension version valid at event time. **Medallion acceptance:** raw values retained in Bronze, cleaned business rules in Silver, documented grain in Gold. **Metric acceptance:** a fixed golden total reconciles across SQL, MetricFlow and UI. **MCP acceptance:** read-only agent can answer a bounded revenue query with metric definition, freshness and provenance, without arbitrary SQL or writes.

### Guided tutorial steps

1. Start Compose; inspect service health and demo license/provenance.
2. Seed deterministic source; run dlt; inspect Bronze table and load record.
3. Run dbt; see tests and Silver/Gold materializations.
4. Explore Dagster Asset Graph and failed-run recovery.
5. Inspect Polaris catalog, Iceberg schema and snapshot.
6. Trigger customer update; verify SCD2 versions and time-aware join.
7. Browse ontology graph; explain business-to-physical mappings and SHACL check.
8. Query MetricFlow KPI; compare to SQL golden result.
9. Open dashboard; use read-only MCP tool; inspect audit and provenance.
10. Copy starter connector/contract and replace demo source with user's dataset.

Each step needs an expected result, screenshot/CLI sample, troubleshooting path, automated smoke assertion and reset command. Include failure demos: invalid schema, failed dbt test, missing semantic mapping, rejected ontology change.

## 6. APIs and integration contracts

Prefer REST+OpenAPI at Control Plane boundary; optional GraphQL later. API errors use structured code, correlation ID and remediation. Every connector implements:

```text
capabilities() -> ConnectorCapabilities
validate_config(config_ref) -> Diagnostic[]
discover(cursor) -> ResourcePage
sync(since_cursor, idempotency_key) -> SyncResult
health() -> HealthReport
```

Secrets passed by reference, never embedded in returned resource data. Idempotent sync, backoff, pagination, rate limiting, schema evolution and deletion/tombstone semantics are mandatory. Emit normalized provenance and metrics. Define connector contract tests with fixtures and fake services.

Example proposed endpoints:

```http
GET  /api/v1/catalogs
GET  /api/v1/assets/{id}
GET  /api/v1/lineage?asset_id=...
GET  /api/v1/ontology/entities
POST /api/v1/ontology/changes/plan
GET  /api/v1/metrics
POST /api/v1/metrics/query
GET  /api/v1/deployments/status
GET  /api/v1/system/health
```

Mutations require scoped authorization, CSRF protections as applicable, audit, dry-run where feasible and explicit approval for impactful actions. APIs above are product design, **not claimed upstream endpoints**.

## 7. Repository and decision governance

```text
apps/web/                 # React UI
apps/cli/                 # Rust CLI
crates/control-plane/     # Axum service
crates/metadata-core/     # IDs, schema, provenance
crates/security-core/     # authn/authz abstractions
crates/connector-sdk/     # connector interfaces
connectors/{polaris,dbt,dlt,dagster,duckdb}/
services/{ontology-adapter,semantic-adapter,lineage-adapter}/
demo/{data,ingestion,dbt,dagster,ontology,metrics,mcp,dashboard}/
deployments/{compose,helm,opentofu,cloudflare}/
docs/{architecture,adr,runbooks,tutorials,blog,security}/
.github/{workflows,ISSUE_TEMPLATE}/
README.md LICENSE NOTICE CONTRIBUTING.md CODE_OF_CONDUCT.md
GOVERNANCE.md SECURITY.md SUPPORT.md MAINTAINERS.md ROADMAP.md
```

Use Apache-2.0 as candidate license for original code; preserve all third-party licenses and notices. Audit licenses for **source and distributed container images** before release. DCO sign-off is a lightweight default for contributions; if later relicensing is contemplated, seek legal review rather than assuming DCO conveys copyright. Trademark/name policy separate from code license.

## 8. Founder-friendly OSS operations

- Founder-led, best-effort maintenance, no promised response times or release cadence; contribution and forks welcome.
- Label issues `good first issue`, `help wanted`, `security`, `bug`, `docs`, `proposal`, `upstream-blocked`; provide minimal reproduction template.
- Large features require Discussion + ADR; all changes require tests/docs where applicable. Merge authority initially founder; add maintainers gradually with least privilege.
- Automated stale triage may label issues but must not shame contributors; explicit backlog policy.
- Release channels `experimental`, `preview`, `stable`, `deprecated`, `unsupported`; v0.1.0 is preview.
- Public compatibility/support matrix, known limitations, security advisories, changelog and migration guide.
- Continuity: documented release procedure, backup of signing/recovery access, maintainer succession, archival/fork policy.
- Never accept an enterprise SLA by implication of sponsorship; paid contracts separate.
- Record founder time and cloud cost; cap automation and AI agent budgets.

## 9. Portfolio, content and future business

Portfolio artifacts: architecture diagrams, ADRs, reproducible demo, threat model, CI evidence, performance baseline, deployment guides, API docs, failure/recovery walkthrough, video/GIF demo (no secrets), benchmark methodology. Prefer verified claims over GitHub stars.

**Blog/editorial operating model**
- Each milestone produces: short changelog, one architecture/engineering note, one runnable tutorial or troubleshooting entry.
- Suggested series: 1) Why semantic-first and vendor-neutral; 2) Polaris+Iceberg+DuckDB; 3) dlt/dbt/Dagster medallion; 4) SCD2 and metric reconciliation; 5) RDF/SHACL/ontology; 6) read-only MCP safety; 7) secure CI and image provenance; 8) deployment profiles and tradeoffs.
- Canonical posts in repo `docs/blog/`, optionally cross-post to personal blog/Zenn/Qiita/Dev.to with canonical attribution. Publish diagrams and benchmarks with reproducible scripts and dates.
- Editorial checklist: technically verified, license-compliant screenshots/data, no secrets, alternatives/tradeoffs, tested commands, issue links, accessibility, changelog date.
- Community cadence is **optional**: monthly summary if capacity; no commitment to weekly posts.

**Monetization ladder** (not a promise): portfolio -> optional GitHub Sponsors (donations from supporters **to maintainer**, e.g. $5/month; not payment to contributors) -> workshops/architecture reviews -> fixed-scope paid PoCs -> deployment/security consulting -> limited-hours professional support. Do not bundle SLAs with sponsorship. Clearly separate personal OSS activity from employer IP, accounts, data and working time. Check employment policies, taxes, contracts, insurance, trademark and liability with professionals when revenue begins.

**Business checkpoints:** only sell a service after documented scope, exclusions, acceptance criteria, data handling, IP ownership, pricing, response window, liability limits and customer support channel exist. Keep generic improvements upstream where feasible; disclose sponsored work and conflicts. Avoid enterprise-only proprietary core by default.

## 10. Success metrics and non-goals

v0.1.0 acceptance (all required):
- Fresh clone, pinned artifacts, documented prerequisites, repeatable Compose start/reset.
- No cloud account or paid API required for core demo.
- End-to-end source -> dlt -> Iceberg Bronze -> dbt Silver/Gold -> metric -> UI/MCP works and is tested.
- Dagster asset graph and at least one real run failure/retry visible.
- Ontology business-to-physical mapping, SHACL failure and approved change demo.
- SCD2 fixture, golden KPI reconciliation and provenance checks pass.
- Read-only MCP cannot mutate or expose secrets; API auth boundaries documented.
- CI tests, license inventory, SBOM, vulnerability scan, signed image/release workflow or clearly documented blocked gate.
- Known limitations, support status, security policy, reproducible tutorial and screenshots published.

Non-goals for v0.1.0: HA, multi-tenant isolation guarantees, fully managed GKE/EKS/AKS, all SQL dialects, full Spark/Trino/Delta support, complete column lineage for arbitrary code, automatic inference of correct business ontology, enterprise SLA, certified security posture.

## 11. Sources and validation references

- Open Ontologies: https://github.com/fabio-rovai/open-ontologies
- Open Ontologies architecture: https://github.com/fabio-rovai/open-ontologies/blob/main/docs/architecture.md
- Open Ontologies data pipeline: https://github.com/fabio-rovai/open-ontologies/blob/main/docs/data-pipeline.md
- Open Ontologies lifecycle: https://github.com/fabio-rovai/open-ontologies/blob/main/docs/lifecycle.md
- Open Ontologies tool reference: https://github.com/fabio-rovai/open-ontologies/blob/main/docs/tool-reference.md
- Kubernetes Gateway API: https://kubernetes.io/docs/concepts/services-networking/gateway/
- GitHub Sponsors: https://docs.github.com/en/sponsors
- Open Source Guides: https://opensource.guide/
- OpenSSF Scorecard: https://securityscorecards.dev/

**Source discipline:** validate current versions and upstream licensing before each milestone; record source URL, retrieval date, tested version, evidence and gaps in ADRs. No assumption that a feature in README is production-grade.

## 12. How Claude Remote agents should execute

Read `AGENTS.md` and `ROADMAP_16_WEEKS.md` next. Work on **one issue-sized deliverable at a time**, prefer a vertical slice, run tests and integration smoke checks, report evidence, and stop at an explicit review gate. Never claim a capability implemented because a config file exists. Never push, publish, rotate secrets, deploy cloud infrastructure or incur paid resource costs without explicit human approval. The founder owns prioritization and release decisions.
