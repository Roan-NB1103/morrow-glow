# v0.1.0: 16-week executable roadmap

> Planning assumption: solo founder, Claude Remote-assisted, **15–20 focused hours/week** (240–320 hours). This is an **ambitious hypothesis**, not a delivery guarantee. Gate scope rather than lowering safety. If compatibility blocks critical path, publish an honest v0.0.x preview and defer v0.1.0. Each week has small, demonstrable checkpoints.

## Milestone system

- **M0 (W1–2):** public design + reproducible skeleton.
- **M1 (W3–4):** local Iceberg lakehouse vertical slice.
- **M2 (W5–7):** end-to-end ELT and medallion with Dagster.
- **M3 (W8–9):** ontology and metric semantics.
- **M4 (W10–11):** unified API/UI and read-only MCP.
- **M5 (W12–13):** educational reference demo and docs.
- **M6 (W14–16):** security, release and portfolio publication.

## Weekly issue-sized deliverables

| Week | Small issues / deliverables | Demonstration and exit gate | Content/community |
|---|---|---|---|
| 1 | [ ] Repo skeleton and Apache-2.0 license candidate; [ ] README vision/preview disclaimer; [ ] ADR-001 architecture; [ ] threat model v1; [ ] CI lint/test skeleton; [ ] `AGENTS.md` | New contributor can run local unit tests; no secrets in repo | Publish project manifesto and architecture diagram |
| 2 | [ ] Compose network, Postgres, object storage; [ ] health checks and reset; [ ] `platform doctor` minimal; [ ] dependency/license inventory; [ ] upstream compatibility spike | Fresh machine can start/stop and reset; recorded resources/ports | Blog: portability and local-first design |
| 3 | [ ] Polaris Compose service; [ ] catalog namespace/table bootstrap; [ ] Iceberg writer choice/ADR; [ ] object store persistence smoke | Create/list/read one real Iceberg table through tested engine/catalog combination | Tutorial: Polaris and Iceberg |
| 4 | [ ] DuckDB query integration; [ ] snapshot/schema inspection; [ ] registry ID schema; [ ] Polaris collector prototype; [ ] first integration CI | Table discoverable by canonical ID, data queried, catalog metadata round-trip | M1 tagged demo and limitations |
| 5 | [ ] License-verified demo fixture; [ ] dlt ingestion Bronze; [ ] incremental load; [ ] idempotency and failure fixture | Repeat seed/load without duplicates; Bronze retained | Blog: ingestion and reproducibility |
| 6 | [ ] dbt Silver models; [ ] Gold facts/dimensions; [ ] tests/docs; [ ] SCD2 deterministic fixture; [ ] metric golden query | Bronze→Silver→Gold works; SCD2 assertions pass | Tutorial: medallion and SCD2 |
| 7 | [ ] Dagster assets; [ ] run/failure/retry; [ ] dbt/dlt metadata extractors; [ ] basic execution lineage/provenance | Asset graph reflects actual runs, not hand-authored mock edges | M2 walkthrough/video |
| 8 | [ ] Open Ontologies container/API compatibility spike; [ ] RDF schema/mappings; [ ] SHACL constraint; [ ] plan/apply/rollback demo | Business Order maps to Gold asset; bad relation rejected | Blog: ontology vs lineage |
| 9 | [ ] MetricFlow compatibility spike; [ ] revenue/order metrics; [ ] golden result reconciliation; [ ] semantic contract draft and validation | Metric result equals independently computed SQL fixture; unsupported dialects documented | Blog: ontology vs metric layer |
| 10 | [ ] Axum OpenAPI routes; [ ] auth boundary/local-demo mode; [ ] asset/lineage/metric/ontology endpoints; [ ] structured errors | API returns real backend data with provenance; no public unauthenticated exposure | API docs and example curl |
| 11 | [ ] React overview/catalog/lineage/ontology/metrics; [ ] read-only MCP tools; [ ] agent authorization and result bounds; [ ] audit | UI shows real pipeline; MCP can query KPI but cannot mutate | Blog: secure MCP and agent access |
| 12 | [ ] Guided demo steps 1–5; [ ] SCD2/semantic walkthrough; [ ] BI dashboard; [ ] screenshots; [ ] reset/verify scripts | Fresh-user rehearsal succeeds offline with documented prerequisites | Tutorial series, part 1 |
| 13 | [ ] Bring-your-own-dataset starter; [ ] demo negative cases; [ ] compatibility matrix; [ ] constraints doc; [ ] resource budget baseline | User can replace one source and see lineage/metrics; all unsupported features labeled | M5 release candidate preview and tutorial part 2 |
| 14 | [ ] Pin actions/images; [ ] SBOM; [ ] dependency/license/secret scans; [ ] security policy; [ ] container hardening; [ ] PR trust-boundary tests | Untrusted PR cannot reach release credentials; scans produce auditable artifacts | Security architecture article |
| 15 | [ ] Integration/upgrade/reset tests; [ ] backup/restore smoke; [ ] performance baseline; [ ] docs and accessibility audit; [ ] release checklist | Clean clone E2E passes; known gaps logged, no critical unmitigated issue silently ignored | Portfolio case study and demo recording |
| 16 | [ ] Tag v0.1.0 preview; [ ] sign and publish artifacts if gates pass; [ ] CHANGELOG/NOTICE; [ ] issue templates; [ ] next roadmap; [ ] release retrospective | Release assets, reproducible commands, demo evidence and security caveats publicly available | Announcement, technical summary, call for contributors |

## Vertical-slice issue template

```markdown
### Goal
User-visible outcome in one sentence.
### Scope
One integration or one UI workflow; explicit exclusions.
### Inputs
Pinned upstream versions, fixture and ADR links.
### Implementation tasks
- [ ] Code and config
- [ ] Unit/contract tests
- [ ] Integration/smoke test
- [ ] Docs, error handling and cleanup
- [ ] Security/license check
### Acceptance
A command and expected observable result, not just file existence.
### Evidence
Test output, screenshot, logs scrubbed of secrets, performance/cost note.
### Risks / rollback
What could fail and how to restore previous state.
```

## Release decision gates

| Gate | Pass condition | If failed |
|---|---|---|
| G0 upstream feasibility | Tested Iceberg+Polaris+DuckDB and MetricFlow dialect path | Change adapter/engine, document ADR; don't fake results |
| G1 deterministic demo | Data seed reproducible; tests and golden metrics pass | Narrow dataset/features, do not release broken demo |
| G2 security | No embedded secrets, exposed demo auth, or critical unmitigated known issue | Fix, disable risky feature, or hold release |
| G3 licensing | Data, source, images and dependencies inventory complete | Replace asset/dependency or defer redistribution |
| G4 documentation | New user can follow verified quickstart and reset | Release as earlier experimental preview only |
| G5 portfolio | Architecture, limitations, demo and decisions visible | Publish design portfolio, not claim complete product |

## Workload control and motivation

- Plan **3–5 issues/week**, at most one integration spike at a time. Break issues if > 1–2 focused sessions.
- Friday checkpoint: what works, evidence, blockers, next 3 issues, founder time spent, agent token/cost budget.
- Keep a visible `Now / Next / Later` board. Tag each milestone, even if only a pre-release.
- Reserve ~25% of time for integration failures and docs. Avoid parallel rewrites of core architecture.
- Claude Remote can propose code/PRs, but must not assume it can autonomously access secrets or deploy. Human approves dependency and security-sensitive changes.
- A week can slip; protect release quality and personal sustainability rather than arbitrary dates.

## Beyond v0.1.0 (outcome-driven, not fixed dates)

| Stage | Technical scope | OSS/community | Business readiness |
|---|---|---|---|
| v0.2.x | Helm, tested k3s; external OIDC; secure upgrade/backups | Contributor onboarding, triage labels, maintainers guide | Portfolio talks, optional Sponsors |
| v0.3.x | GKE reference profile, OpenTofu, workload identity, managed PostgreSQL | Cloud deployment guide, reproducible tests | Paid architecture assessment only if demand |
| v0.4.x | EKS/AKS profiles; compatibility matrix; optional Trino/Spark/Delta | Provider-specific contributor ownership | Fixed-scope paid PoC |
| v0.5.x | Cube optional serving, OpenLineage depth, policy and data contracts | Governance refinement, multi-maintainer release review | Workshops/training |
| v1.0 candidate | Proven upgrade path, backup/restore, secure auth, observability, tested production topology | Explicit support matrix and security response process | Limited professional support with separate contract |

No automatic promotion to `stable` because of version number. Production claims require evidence from deployment, recovery and security tests.

## Initial public backlog labels

`area:catalog`, `area:semantic`, `area:ontology`, `area:security`, `area:deploy`, `area:demo`, `area:docs`, `good first issue`, `help wanted`, `blocked:upstream`, `status:needs-repro`, `priority:p0/p1/p2`.

## Blog cadence aligned to milestones

- W1: Project vision / ADR rationale.
- W4: Local Polaris + Iceberg + DuckDB with tested commands.
- W7: dlt/dbt/Dagster medallion and failure recovery.
- W9: Ontology, SHACL, MetricFlow and semantic ownership.
- W11: Safe MCP and integrated UI.
- W13: Demo tutorial and bring-your-own-data walkthrough.
- W16: Security, release lessons, next roadmap.

Posts are **best effort** and can be merged into milestone summaries if capacity is constrained. Include screenshots, architecture tradeoffs, commands, exact versions, data attribution and known limitations.
