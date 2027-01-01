# v0.1.0: 16-week executable roadmap

> Planning assumption: solo founder, Claude Remote-assisted, **15–20 focused hours/week** (240–320 hours). This is an **ambitious hypothesis**, not a delivery guarantee. Gate scope rather than lowering safety. If compatibility blocks critical path, publish an honest v0.0.x preview and defer v0.1.0. Each week has small, demonstrable checkpoints.
>
> Operating phase: **P (Portfolio)** — public repository as a personal portfolio; OSS community process is deferred until the Phase O triggers in `GRAND_DESIGN.md` §8. Revised 2026-12-10 after `docs/review/2026-12-10-design-review.md`: repository security moved from Week 14 to Week 1, object store fixed to RustFS, Open Ontologies kept as a core component with isolation and contract tests.

## Milestone system

- **M0 (W1–2):** public-ready repository baseline, design + reproducible skeleton.
- **M1 (W3–4):** local Iceberg lakehouse vertical slice.
- **M2 (W5–7, plus CDC stage 1):** end-to-end ELT and medallion with Dagster. Change data capture stage 1 was added by the founder on 2026-12-15 (ADR-0016); M3 and later shift by about one week, and the week numbers below keep their names.
- **M3 (W8–9):** ontology and metric semantics.
- **M4 (W10–11):** unified API/UI and read-only MCP.
- **M5 (W12–13):** educational reference demo and docs.
- **M6 (W14–16):** release supply chain, release and portfolio publication.

## Re-plan 2026-12-30: the SQL editor first, a smaller v0.1.0

Founder decisions in the agent session on 2026-12-30:

- **First: from an editor on the screen, write SQL, run it, see it as a table or a chart, save it as part of the pipeline and run the pipeline** ([ADR-0024](docs/adr/0024-sql-editor.md)). People can also write and run SQL by hand without saving it.
- **The full Silver form** (capture mode, history, personal data, from the project's macros) comes with adding a dataset from the screens, in v0.2.0. In v0.1.0 people write their own Silver tables from Bronze in the editor, from a proposed draft ("Data modelling on the screen" below).
- **Tables are created through dbt only in v0.1.0;** hand-written DDL comes in v0.2.0, in the environment dev.
- **Then, still in v0.1.0: a minimal semantic layer and its exploration** (in the manner of the metrics-first tool Steep): metrics defined once, listed in a catalog, and explored on the screen by time grain and dimension as charts, with results equal to the golden query. People can define a new metric on the screen; one chart can be saved under a name and opened again; dashboards of several charts are v0.2.0. Charts: line, bar, rank and table; filters by period, year and the values of a dimension. Revenue leaves out cancelled orders, subtracts returns and counts on the day the order was paid; a return is taken from the day of its sale, not of the refund (founder, 2026-12-30); in the demo data every order is paid at checkout, so that day is the order date. The metrics API is settled for its later users (reports, the read-only MCP) before anyone outside the repository uses it: `GET /api/v1/metrics` becomes the list of definitions, in one incompatible change, and values come from `POST /api/v1/metrics/query`. From then on both only gain optional fields and new values; a change that breaks a caller goes to `/api/v2`. Lists are used where v0.1.0 accepts one entry (metrics, dimensions, filters), errors carry a stable code, amounts are decimal strings with a unit, and callers must ignore fields they do not know. The engine (MetricFlow, or the fallback of D004) follows from a spike.
- **Data modelling on the screen, also in v0.1.0** (founder, 2026-12-30; replaces "no Silver from Bronze in the editor" of the same day): people make and save their own Silver tables from Bronze, and their own pipelines beside `retail_daily` ([ADR-0026](docs/adr/0026-data-modelling-on-the-screen.md)). Loading new data into Bronze stays v0.2.0.
- **People can also define averages and ratios in v0.1.0** (founder, 2026-12-30), labelled on the screen as in development; v0.2.0 reviews them.
- **As few PRs as possible** (founder, 2026-12-30): one per feature that can be tried on the screen.
- **Runs are started by hand until v1.0.0** (founder, 2026-12-30): before that the platform runs on the person's own computer, which nobody leaves on for a schedule. The schedule stays visible on the screen, greyed out, with a small "Planned for v1.0.0"; `retail_daily`'s own schedule is off. Phone widths are not a goal before then either.
- **Leaving the screen does not stop work** (founder's question, 2026-12-30): a save and a run go on without the browser, the screens show what is running from the server's state wherever the person is, and a badge says when it ended or failed. Only an explicit Cancel stops a run, and a table then keeps its rows from before.
- **Moved from v0.1.0 to v0.2.0:** the ontology (its screen is hidden until then; code, API and tests stay), bringing one's own dataset (W13), the read-only MCP, the release preparation (W14–16) and the separation of environments (the rest of ADR-0021). Where the tables and lists below still place them in v0.1.0, this entry wins.

## Re-plan 2026-12-27: consolidation, refactor R0, environments, then the dataset steps

Founder decisions in the agent session on 2026-12-26 and 2026-12-27 (JST), following the 2026-12-24 re-plan (PR #113), after the founder ran the product in a Codespace (setup about an hour, first run green in about 4 minutes) and asked to consolidate the roadmap, the state and the documentation:

- **State on 2026-12-27.** A1 (live data), A2 (local sign-in) and A4 (runs started and watched from the screens, with their logs) are built on feature branches; the one-command start (`morrow-glow up`, one published URL, ADR-0019) works locally and in a Codespace; the ontology screen has its graph, reasoning, findings and mapping check (B1–B3, partial). A3 and A5 are not started. Scale-out topology (ADR-0020) is on hold until re-measured.
- **Documentation for reading the code** (`docs/architecture/`): concept and architecture with the state of each part, component trees, sequences of the implemented and the planned flows, table- and column-level lineage, every script's inputs, outputs and tests. The project vocabulary `docs/knowledge/project.ttl` (S0) records the same parts as data and is checked on every commit.
- **R0, refactor before the next milestone.** Magic numbers and unexplained values in scripts, Compose files and code are replaced, and the rule holds for all later code:
  1. a named constant with its unit for every value that is not self-evident (`WAIT_SECONDS=180`, not `180`);
  2. values shared by several languages (ports, timeouts, limits, image names) live in one defaults file that shell, Compose, Rust and Python read, not repeated;
  3. a comment says why the value was chosen and where it comes from (a measurement, an upstream default, a decision record), not what the line does;
  4. a pre-commit check flags bare numbers in the files it covers, with an explicit allow-list;
  5. steps: inventory, split shared from local values, replace, prove behaviour unchanged with the existing tests.
- **Adding a dataset is split into steps that apply on their own** (`docs/architecture/sequences.md`, section 6): 1 ingest (dlt to Bronze), 2 model (dbt to Silver and Gold, with a development build that must be green before Apply), 3 orchestrate (Dagster), 4 meaning (ontology mappings, optional). Each step shows what the earlier steps registered, so it is easier to use than an IDE with code alone. Changing an existing dataset and the query editor with saved queries are designed the same way (sections 7 and 8). Metadata of user-defined datasets is generated by the product; only morrow-glow's own parts are written by hand.
- **Environments dev, staging and prod (ADR-0021, accepted 2026-12-27):** separate catalogs, principals and buckets; code is promoted, data is not copied down; the environment is in every URL and API path, shown on every page, and production has no editing screens. The history of every change set is kept.
- **Order of the remaining work:**
  1. R0 refactor.
  2. Environments foundation (ADR-0021): catalogs, principals, buckets, environment in the URL and API paths. Before A3, because editing exists only in dev.
  3. Registry, narrow: change sets with their history, saved queries, audit (pulled forward from the PostgreSQL registry of ADR-0007).
  4. Dataset steps: step 1 (the dlt part of A5), step 2 with the development build (A3), step 3, step 4.
  5. Query editor and saved queries (the rest of A5).
  6. In parallel: the ontology screen (B1–B4: class to catalog and lineage links, verified findings, label layout).
  7. Then the remaining M3–M4 items: MetricFlow, the read-only MCP; project knowledge S1 (parts generated from OpenAPI, the dbt manifest, Compose and Dagster, drift flagged in CI) and S2 (agents query it through the MCP).

## Re-plan 2026-12-24: operate from the screens, then the look

Founder decisions in the agent session on 2026-12-24 (JST), after the frame was finished and merged (#81–#112, two days instead of five):

- **First, make the screens operate the pipeline**, in this order; screen layout and visual design come after it:
  - A1. Live data: the Control Plane in the Playground's Compose, on the running dbt and dlt records (the work paused on 2026-12-22).
  - A2. Local-mode sign-in: the per-install secret, loopback only (ADR-0011, L2; already decided).
  - A3. Editing the dbt project from the screens: the pipeline repository, change sets, forms for YAML, a SQL editor with the compiled SQL, checks, diff, apply. Local mode only, as ADR-0012 allows ("editing that only one person on one device can do could come earlier"): no approval, the user confirms after the checks and the diff. Team mode keeps its v1.0.0 timing.
  - A4. Running: a run started from the screens and its result shown there; the code location reloaded after an apply.
  - A5. Editing the dlt configuration, then a SQL query editor.
- **Except the ontology screen**, the centerpiece, which is built up now, in parallel: a graph view of classes and relations (2D, d3-force with the project's own SVG; d3's ISC license was approved on 2026-12-22); asserted and inferred edges told apart; a findings panel (quality checks, SHACL, the catalog check); the link from each class to its Gold table, the catalog and the lineage. Proof certificates and an AI chat, as in the upstream Studio, are out of scope: the first needs the prover toolchain, the second would hand write tools to an agent (ADR-0003).
- **Decision 1, how a run is started:** a second Dagster webserver that is not read-only, on the internal network with no published port, reached by the Control Plane only, which launches runs through Dagster's GraphQL API (`launchRun`). The published webserver stays read-only. Rejected: a launcher container of our own (more custom code, run state to rebuild); making the published webserver writable (anyone on the machine could start runs past the Control Plane, ADR-0001).
- **Decision 2, the ontology engine's tools:** `onto_reason`, `onto_lint`, `onto_enforce` (pack `generic`) and `onto_shacl` join `onto_load`, `onto_stats` and `onto_query` on the allowlist, each verified first to work on the in-memory store only, without network or file writes. They are called only by the Control Plane with fixed arguments, never offered to agents.
- **Decision 3, the query editor's credential:** a read-only RustFS identity limited to the catalog's prefix (TM-E6), with DuckDB's external access off, its configuration locked and only pre-fetched extensions, as the threat model recommends.

- **The yardstick is the finished product, not the tests (founder, same session).** Each screen and API is designed against how the established cloud data platforms do the same thing (for example Databricks Unity Catalog, Snowflake, dbt Cloud, Dagster+): their behaviour, terms and operation feel, with specifications that are sound and idempotent. Where the frame or earlier work differs, it is rebuilt rather than patched; tests follow the product's behaviour and are not the goal.

The release gates, the guardrails and the PR rules are unchanged. The weekly table stays the backlog of the later iterations.

## Re-plan 2026-12-22: the application frame first

Founder decision in the agent session on 2026-12-22 (JST): build the whole application frame first, every screen of M3–M6 on the pipeline's metadata; then the founder's design proposals (logo, screen drafts, colour palette) for the UI and features; then the application, backend and service layers, deepened together with the founder in short iterations. The weekly table below becomes the backlog of those iterations. The release gates are unchanged.

The frame is a skeleton: enough to judge the operation feel and the layout of every screen (charts, indicators, controls), not a finished front end (founder, same day). The web UI is a Laravel Rust application with React pages and shadcn/ui, a client of the Control Plane API only (ADR-0017, decided the same day after a spike, with Rust 1.99.0 and the web application's own dependency checks).

The frame, in five days (2026-12-22 to 2026-12-26 JST), in this order:

1. ADR-0017 and Rust 1.99.0. Control Plane (Rust, Axum): a read-only API v1 with OpenAPI, structured errors and bounded pagination, in a local demo mode bound to loopback only. Metadata comes in from the dbt and dlt extractors (ADR-0014), as DataHub and OpenMetadata ingest it; the API runs no free-form SQL.
2. The web application in `apps/web`: a common layout with navigation on desktop and phone, the Overview screen through the Control Plane API, and one command that starts the Control Plane on the demo's metadata and the application.
3. Catalog screen (Bronze, Silver and Gold tables, columns, tests) and table-level lineage screen, with a thin Control Plane endpoint over the dbt manifest.
4. Ontology screen on Open Ontologies (ADR-0003): a pinned release with its checksum, started by the Control Plane's ontology adapter as a child process over stdio, so it has no network port; read only, the project's ontology loaded at start. Time-boxed to half a day; if it does not fit, the screen shows sample data labelled as sample. Metrics screen: definitions and daily values.
5. Agent audit screen with sample data labelled as sample; an operating guide; a screenshot of every screen; a run from a clean clone.

Not in the frame, left to the iterations: the founder's design; the application, backend and service layers; live data from the Playground (the Control Plane in Compose, paused on 2026-12-22); read-only MCP and its real audit; sign-in (ADR-0011) and write operations; the Open Ontologies write lifecycle (plan, apply, rollback) and the hostile RDF fixtures; MetricFlow (D004); the PostgreSQL registry (ADR-0007); the Polaris collector (ADR-0008); column-level lineage; a BI dashboard; bring-your-own-dataset; a performance baseline; the release rehearsal, signing, tag and publication (D001, D008, D011 and founder approval). Guardrails are not relaxed. The PR rules of `AGENTS.md` stay; the scheduled runs stay paused, so the agent works while the founder is in the session.

## Weekly issue-sized deliverables

`[x]` = done with evidence in the repository; `[H]` = human action in GitHub settings (agents cannot and must not change settings).

| Week | Small issues / deliverables | Demonstration and exit gate | Content/community |
|---|---|---|---|
| 1 | [x] Apache-2.0 `LICENSE`, `NOTICE`; [x] README preview disclaimer (verified vs planned); [x] `SECURITY.md`; [x] `CONTRIBUTING.md` (DCO, AI policy, Phase P); [x] `CODEOWNERS`; [x] hardened repo-hygiene CI (no third-party actions, gitleaks, actionlint, zizmor) + pre-commit (verified locally; moved into `.github/workflows/` by the founder 2026-12-10; first green GitHub run to be confirmed); [x] `AGENTS.md`; [H] branch protection, private vulnerability reporting, secret scanning + push protection, Actions defaults (see `docs/security/repository-baseline.md`); [ ] Rust workspace skeleton + fmt/clippy/test CI (skeleton merged 2026-12-11; CI workflow staged in `.github/workflows-pending/rust.yml` for the founder to move); [x] ADR-001 architecture (#5); [x] threat model v1 (#6) | New contributor can run local checks; no secrets in history; repository settings checklist complete before visibility is switched to public | Publish project manifesto and architecture diagram |
| 2 | [x] Compose network, Postgres, **RustFS** (loopback bind, generated credentials, fail-closed `${VAR:?}`, console off); [x] health checks and reset; [x] `platform doctor` minimal incl. non-loopback/default-credential checks (CLI name provisional, D001); [x] dependency/license inventory with license-watch field (#8; scheduled CI workflow staged in `.github/workflows-pending/license-watch.yml` for the founder to move); [x] telemetry-off inventory per component (#9); [x] upstream compatibility spike (#12); [ ] D001 namespace reservation (name, domain/w3id, package names) (brief in ADR-0005, #13; reservation is a founder action) | Fresh machine can start/stop and reset; recorded resources/ports (input to ADR-0004 stage 2 sizing); `doctor` fails on a deliberately exposed port | Blog: portability and local-first design |
| 3 | [x] Polaris Compose service on RustFS (credential vending off or scoped) (#16); [x] catalog namespace/table bootstrap (#19); [x] Iceberg writer choice/ADR (#17; ADR-0006 Proposed, D003 open); [x] object store persistence smoke (#19) | Create/list/read one real Iceberg table through tested engine/catalog combination | Tutorial: Polaris and Iceberg |
| 4 | [ ] DuckDB query integration with sandbox settings (external access off, config locked, pre-fetched extensions) (spike merged, #22: the exit criterion holds in the spike, known gaps in TM-D1; the product query path follows D003); [ ] snapshot/schema inspection (design merged, #23; implementation waits on the ADR-0008 decision); [x] registry ID schema (#20, ADR-0007 accepted); [ ] Polaris collector prototype (design merged, #23; implementation waits on the ADR-0008 decision); [ ] first integration CI (#21; workflow staged in `.github/workflows-pending/integration.yml` for the founder to move) | Table discoverable by canonical ID, data queried, catalog metadata round-trip; sandboxed query cannot read `/etc/passwd` or fetch a URL | M1 tagged demo and limitations |
| 5 | [ ] ADR-0012: pipeline definitions editable from the GUI (file layout of the dbt, dlt and Dagster projects; approval flow and time-limited elevation for administrators; founder request 2026-12-11); [ ] Deterministic synthetic data generator (seeded, labeled synthetic, data license); [ ] dlt ingestion Bronze; [ ] incremental load; [ ] idempotency and failure fixture | Repeat seed/load without duplicates; Bronze retained | Blog: ingestion and reproducibility |
| 6 | [ ] dbt version check: dbt OSS v2 first, dbt Core 1.x with dbt-duckdb as fallback (founder decision 2026-12-11; Polaris write, offline driver, telemetry off, arm64); [ ] dbt Silver models; [ ] Gold facts/dimensions; [ ] tests/docs; [ ] SCD2 deterministic fixture; [ ] metric golden query; [ ] dbt packages vendored (no runtime fetch); [ ] preview stage 1 deploy workflow (ADR-0004, staged under `.github/workflows-pending/`; [H] Cloudflare and GitHub environment setup) | Bronze→Silver→Gold works; SCD2 assertions pass; dbt docs open in the branch preview after Google sign-in, anonymous access refused | Tutorial: medallion and SCD2 |
| 7 | [ ] Column-level lineage comparative spike: DataFusion first, compared with sqlglot, DuckDB's own parser and a lineage-only intermediate representation of the project's own, on hand-labelled fixtures with DuckDB-specific SQL (founder decision 2026-12-11); [ ] Dagster assets (webserver loopback only); [ ] run/failure/retry; [ ] dbt/dlt metadata extractors; [ ] basic execution lineage/provenance; [ ] preview stage 2 plan and cost estimate (ADR-0004; [H] spending approval and VM creation); [ ] backup and restore of the Playground state with a CI restore test (ADR-0010; moved from W15 by founder decision 2026-12-11) | Asset graph reflects actual runs, not hand-authored mock edges | M2 walkthrough/video |
| 7+ | [ ] CDC stage 1 (ADR-0016; added to M2 by the founder 2026-12-15, after basic execution lineage/provenance): generator change events and deletes for customers and products; Bronze change columns with record time; Silver current state with soft deletes and versions tables; Gold SCD2 closing at deletes; as-of fixtures and tests | Deletes, re-inserts and same-second changes reproduce every past state from Bronze; turning `[cdc]` on leaves every other table and the revenue goldens unchanged | CDC note in the M2 walkthrough |
| 8 | [ ] Open Ontologies (core) pinned to a commit, ADR-0003 validation; [ ] adapter contract tests; [ ] network isolation, write tools not exposed; [ ] RDF input hardening (no external entities, imports/SERVICE off, limits); [ ] RDF schema/mappings; [ ] SHACL constraint; [ ] plan/apply/rollback demo | Business Order maps to Gold asset; bad relation rejected; contract tests pass against the pinned commit | Blog: ontology vs lineage |
| 9 | [ ] MetricFlow compatibility spike; [ ] revenue/order metrics; [ ] golden result reconciliation; [ ] semantic contract draft and validation | Metric result equals independently computed SQL fixture; unsupported dialects documented | Blog: ontology vs metric layer |
| 10 | [ ] Axum OpenAPI routes; [ ] auth boundary/local-demo mode (refuses non-loopback; OIDC plugs in later, ADR-0011); [ ] asset/lineage/metric/ontology endpoints; [ ] structured errors; [ ] connector SSRF allowlist | API returns real backend data with provenance; no public unauthenticated exposure | API docs and example curl |
| 11 | [ ] React overview/catalog/lineage/ontology/metrics; [ ] read-only MCP tools; [ ] agent authorization and result bounds; [ ] exfiltration controls + fixture; [ ] audit | UI shows real pipeline; MCP can query KPI but cannot mutate; exfiltration fixture passes | Blog: secure MCP and agent access |
| 12 | [ ] Guided demo steps 1–5; [ ] SCD2/semantic walkthrough; [ ] BI dashboard; [ ] screenshots; [ ] reset/verify scripts | Fresh-user rehearsal succeeds offline with documented prerequisites | Tutorial series, part 1 |
| 13 | [ ] Bring-your-own-dataset starter (code-execution + PII warnings); [ ] demo negative cases; [ ] compatibility matrix with CI evidence links; [ ] constraints doc; [ ] resource budget baseline | User can replace one source and see lineage/metrics; all unsupported features labeled | M5 release candidate preview and tutorial part 2 |
| 14 | [ ] SBOM; [ ] dependency/license/container/IaC scans; [ ] container hardening; [ ] PR trust-boundary tests; [ ] D011 repository owner decided before signing; [ ] re-verify Week 1 controls | Untrusted PR cannot reach release credentials; scans produce auditable artifacts | Security architecture article |
| 15 | [ ] Integration/upgrade/reset tests; [ ] backup/restore re-test with registry IDs and user data (built in W7, ADR-0010); [ ] performance baseline; [ ] docs and accessibility audit; [ ] release checklist | Clean clone E2E passes; known gaps logged, no critical unmitigated issue silently ignored | Portfolio case study and demo recording |
| 16 | [ ] Tag v0.1.0 preview; [ ] sign and publish artifacts if gates pass; [ ] CHANGELOG/NOTICE; [ ] issue templates; [ ] next roadmap; [ ] release retrospective; [ ] Phase O trigger review | Release assets, reproducible commands, demo evidence and security caveats publicly available | Announcement, technical summary, call for contributors |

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
- [ ] Security/license check (incl. license watch, telemetry, bindings, default credentials)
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
| G-1 legal and namespace | Founder IP/employment clearance confirmed (**passed 2026-12-10**, record kept private); D001 namespace reserved before first tag; D011 owner decided before signing | Hold publication or tag |
| G0 upstream feasibility | Tested Iceberg+Polaris+RustFS+DuckDB and MetricFlow dialect path; Open Ontologies contract tests pass on the pinned commit | Change adapter/engine, document ADR; don't fake results |
| G1 deterministic demo | Data seed reproducible; tests and golden metrics pass | Narrow dataset/features, do not release broken demo |
| G2 security | No embedded secrets, default credentials, non-loopback defaults, exposed demo auth, enabled telemetry, or critical unmitigated known issue; MCP exfiltration fixture passes | Fix, disable risky feature, or hold release |
| G3 licensing | Data, source, images and dependencies inventory complete; no unreviewed upstream license change | Replace asset/dependency or defer redistribution |
| G4 documentation | New user can follow verified quickstart and reset; README states only verified behavior | Release as earlier experimental preview only |
| G5 portfolio | Architecture, limitations, demo and decisions visible | Publish design portfolio, not claim complete product |

## Workload control and motivation

- Plan **3–5 issues/week**, at most one integration spike at a time. Break issues if > 1–2 focused sessions.
- Friday checkpoint: what works, evidence, blockers, next 3 issues, founder time spent, agent token/cost budget.
- Keep a visible `Now / Next / Later` board. Tag each milestone, even if only a pre-release.
- Reserve ~25% of time for integration failures and docs. Avoid parallel rewrites of core architecture.
- Upstream upgrades are batched (e.g. monthly) and each passes license watch and compatibility CI; never upgrade during a milestone demo week.
- Claude Remote can propose code and push to its working branch, but must not assume it can access secrets, change repository settings or deploy. Human approves dependency and security-sensitive changes and all merges to `main`.
- A week can slip; protect release quality and personal sustainability rather than arbitrary dates.

## Beyond v0.1.0 (outcome-driven, not fixed dates)

Since [ADR-0027](docs/adr/0027-learning-playground.md) (2027-01-01, changes ADR-0023), v1.0.0 is the **Light** playground and v2.0.0 the **Full** one, a Kubernetes cluster in the learner's own environment. Of the rows below, the Kubernetes items (Helm, k3s) belong to v2.0.0, and the cloud, external sign-in, high-availability and optional-engine items come after it; CDC stage 2, OpenLineage depth, policies and data contracts stay on the way to v1.0.0.

| Stage | Technical scope | OSS/community | Business readiness |
|---|---|---|---|
| v0.2.x | Helm (no third-party chart catalogs), tested k3s; external OIDC; secure upgrade/backups; CDC stage 2 (ADR-0016, founder decision 2026-12-15): a source PostgreSQL in an optional Compose profile read with dlt's `pg_replication`, adopted after a spike | Phase O if triggered: Code of Conduct, contributor onboarding, triage labels, maintainers guide | Portfolio talks, optional Sponsors |
| v0.3.x | GKE reference profile, OpenTofu, workload identity, managed PostgreSQL | Cloud deployment guide, reproducible tests | Paid architecture assessment only if demand |
| v0.4.x | EKS/AKS profiles; compatibility matrix; optional Trino/Spark/Delta | Provider-specific contributor ownership | Fixed-scope paid PoC |
| v0.5.x | Cube optional serving, OpenLineage depth, policy and data contracts | Governance refinement, multi-maintainer release review | Workshops/training |
| v1.0 candidate | The Light playground complete ([ADR-0023](docs/adr/0023-light-and-full-profiles.md), [ADR-0027](docs/adr/0027-learning-playground.md)): the learner's path from dlt to the ontology and the MCP tested end to end on one computer, within 1.5 GiB idle and 4 GiB peak, on x86_64 and arm64; proven upgrade path and backup/restore; the concept map to Fabric, AWS, Google Cloud and Snowflake; learning paths with automatic checks; prebuilt, signed CLI and images (after D001 and D011) and a measured first-run time. Team mode with an external identity provider ([ADR-0011](docs/adr/0011-authentication-delegation.md)) and GUI editing with review ([ADR-0012](docs/adr/0012-gui-editable-pipeline-definitions.md)) come after v2.0.0 | Explicit support matrix and security response process | Limited professional support with separate contract |
| v2.0.0 | The Full playground (ADR-0027, founder decision 2027-01-01): the learner creates and manages a Kubernetes cluster in their own environment, runs every service on it, and extends Light to Full keeping their work, all on a notebook with 16 GB of memory; starts with a spike | Exercises for operating a cluster | — |

No automatic promotion to `stable` because of version number. Production claims require evidence from deployment, recovery and security tests.

## Initial public backlog labels

Phase P uses a minimal set: `bug`, `docs`, `security`, `proposal`, `blocked:upstream`. The full set below is introduced in Phase O.

`area:catalog`, `area:semantic`, `area:ontology`, `area:security`, `area:deploy`, `area:demo`, `area:docs`, `good first issue`, `help wanted`, `blocked:upstream`, `status:needs-repro`, `priority:p0/p1/p2`.

## Blog cadence aligned to milestones

- W1: Project vision / ADR rationale.
- W4: Local Polaris + Iceberg + RustFS + DuckDB with tested commands.
- W7: dlt/dbt/Dagster medallion and failure recovery.
- W9: Ontology, SHACL, MetricFlow and semantic ownership.
- W11: Safe MCP and integrated UI.
- W13: Demo tutorial and bring-your-own-data walkthrough.
- W16: Security, release lessons, next roadmap.

Posts are **best effort** and can be merged into milestone summaries if capacity is constrained. Each post follows the editorial checklist in `GRAND_DESIGN.md` §9 (evidence links first, no secrets in screenshots). Include screenshots, architecture tradeoffs, commands, exact versions, data attribution and known limitations.
