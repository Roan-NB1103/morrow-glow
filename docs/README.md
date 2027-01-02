# Map of the project's documents

Read this first, as a person or an agent. Find the situation you are in and read what it lists, in order; then follow the links of the knowledge graph [`knowledge/project.ttl`](knowledge/project.ttl), which ties each part of the project to its code, tests, decision records, documents and interfaces. Every document is listed once under [By kind](#by-kind). A document missing here, or a broken link of this page or of [`interfaces.md`](architecture/interfaces.md), is reported, with the line to add or fix, by `pre-commit run --hook-stage manual project-documents` (agents run it before a PR; CI runs it on each PR). It does not stop a commit.

Which documents instruct agents is said in [`AGENTS.md`](../AGENTS.md) section 1; everything else here is information.

## By situation

| Situation | Read, in order |
|---|---|
| Starting a session or a scheduled run | this page → [`AGENTS.md`](../AGENTS.md) 3.1 → [`status.md`](status.md) → open PRs and the owner's review comments |
| Choosing the next work | [`status.md`](status.md) → [`ROADMAP_16_WEEKS.md`](../ROADMAP_16_WEEKS.md) → the milestone's ledger in [`requirements/`](requirements/environments.md) → [`plan/estimate.md`](plan/estimate.md) |
| Starting or completing a milestone | the row above → design review (`AGENTS.md`) → [`practices/development-approach.md`](practices/development-approach.md) → [`decisions.md`](decisions.md) |
| Designing or changing a part | [`architecture/overview.md`](architecture/overview.md) → the part in [`project.ttl`](knowledge/project.ttl) (code, tests, decisions, interfaces) → [`components.md`](architecture/components.md) → the ADRs it names → [`GRAND_DESIGN.md`](../GRAND_DESIGN.md) → [`plan/estimate.md`](plan/estimate.md) |
| Adding or changing an interface or an API route | [`interfaces.md`](architecture/interfaces.md) (change it first) → [`openapi.json`](../crates/control-plane/src/openapi.json) → [`sequences.md`](architecture/sequences.md) → the ledger in [`requirements/`](requirements/environments.md) |
| Adding or upgrading an upstream library, image or service | `AGENTS.md` 3.3 and 4 → [`dependencies/README.md`](dependencies/README.md) and [`inventory.toml`](dependencies/inventory.toml) → [`telemetry-inventory.md`](security/telemetry-inventory.md) → [`plan/estimate.md`](plan/estimate.md) (containers, memory) → [`interfaces.md`](architecture/interfaces.md) (behaviour relied on) |
| Licences and attribution | [`LICENSE`](../LICENSE), [`NOTICE`](../NOTICE) → [`inventory.toml`](dependencies/inventory.toml) → [`THIRD_PARTY_NOTICES.md`](../apps/web/THIRD_PARTY_NOTICES.md) → [`DATA-LICENSE.md`](../demo/generator/DATA-LICENSE.md) |
| Security, secrets, networks, sign-in | [`threat-model.md`](security/threat-model.md) → [`repository-baseline.md`](security/repository-baseline.md) → [`SECURITY.md`](../SECURITY.md) → [ADR-0011](adr/0011-authentication-delegation.md), [ADR-0021](adr/0021-environments-dev-staging-prod.md) → `AGENTS.md` 2, 4, 5 |
| Reporting a vulnerability | [`SECURITY.md`](../SECURITY.md) (private advisory, never public text) → `AGENTS.md` 2 |
| Environments dev, staging, prod | [ADR-0021](adr/0021-environments-dev-staging-prod.md) → [`requirements/environments.md`](requirements/environments.md) → [`status.md`](status.md) and the roadmap's E2b → [`interfaces.md`](architecture/interfaces.md) |
| A value, limit, port or timeout | [ADR-0022](adr/0022-named-values-and-shared-defaults.md) → [`config/defaults.env`](../config/defaults.env) (domains: [ADR-0009](adr/0009-domain-configuration.md), [`config/domains.toml`](../config/domains.toml)) → `AGENTS.md` 5 |
| Data, datasets, lineage | [`lineage.md`](architecture/lineage.md) → [`demo/README.md`](../demo/README.md) → [`DATA-LICENSE.md`](../demo/generator/DATA-LICENSE.md) → [ADR-0014](adr/0014-dbt-and-dlt-metadata-extractors.md), [ADR-0015](adr/0015-run-provenance.md), [ADR-0016](adr/0016-change-data-capture.md) |
| Changing the generator, ingestion, dbt models or Dagster assets | [`demo/generator/README.md`](../demo/generator/README.md), [`demo/ingestion/README.md`](../demo/ingestion/README.md), [`demo/dbt/README.md`](../demo/dbt/README.md), [`demo/dagster/README.md`](../demo/dagster/README.md) → the extractors [`connectors/dbt`](../connectors/dbt/README.md), [`connectors/dlt`](../connectors/dlt/README.md) → IF-ARTIFACTS in [`interfaces.md`](architecture/interfaces.md) |
| Own Silver tables and pipelines made on the screen | [ADR-0026](adr/0026-data-modelling-on-the-screen.md) → [ADR-0024](adr/0024-sql-editor.md) → API-CP and IF-EDITOR in [`interfaces.md`](architecture/interfaces.md) → [`demo/dbt/README.md`](../demo/dbt/README.md) |
| Metrics: their meaning, engine, API or screens | [ADR-0025](adr/0025-metrics.md) → API-CP, IF-WEB and IF-EDITOR in [`interfaces.md`](architecture/interfaces.md) → [ADR-0024](adr/0024-sql-editor.md) |
| Changing the retail ontology | [`retail.ttl`](../demo/ontology/retail.ttl), [`shapes.ttl`](../demo/ontology/shapes.ttl) → [ADR-0003](adr/0003-open-ontologies-as-core.md) → IF-ONTO in [`interfaces.md`](architecture/interfaces.md) |
| Changing this map or the knowledge graph | this page → [`project.ttl`](knowledge/project.ttl), [`knowledge/shapes.ttl`](knowledge/shapes.ttl) → "Project knowledge" in [`overview.md`](architecture/overview.md) |
| A web page or the CLI | [ADR-0018](adr/0018-operations-surface.md), [ADR-0017](adr/0017-laravel-rust-web-application.md) → [`apps/web/README.md`](../apps/web/README.md) or [`apps/cli/README.md`](../apps/cli/README.md) → [`apps/site/README.md`](../apps/site/README.md), [`frame/guide.md`](frame/guide.md) → [`design-system.md`](design-system.md) ([日本語](design-system.ja.md)) → [`sequences.md`](architecture/sequences.md) |
| Using the product in the browser; what a version brings | [tutorial](handbook/en/src/guide/tutorial.md) ([日本語](handbook/ja/src/guide/tutorial.md)), [handbook](handbook/en/src/SUMMARY.md) ([日本語](handbook/ja/src/SUMMARY.md)) → [`releases.md`](releases.md) ([日本語](releases.ja.md)) |
| Finishing a version | [`status.md`](status.md) → "Adding a version" in [`releases.md`](releases.md) → [`README.md`](../README.md) and the Japanese pages, in the same PR |
| Running and operating the stack | [`deployments/compose/README.md`](../deployments/compose/README.md) → [`apps/cli/README.md`](../apps/cli/README.md) → [`sequences.md`](architecture/sequences.md) → [`preview/codespaces.md`](preview/codespaces.md) |
| A failed run, test or check | [`scripts-and-tests.md`](architecture/scripts-and-tests.md) → the component's README (for runs [`demo/dagster/README.md`](../demo/dagster/README.md)) → [`interfaces.md`](architecture/interfaces.md) (behaviour relied on) |
| Proving that it works | [`scripts-and-tests.md`](architecture/scripts-and-tests.md) → the interface's tests in [`interfaces.md`](architecture/interfaces.md) → `AGENTS.md` 3.3 ("Done") |
| Changing a CI workflow | `AGENTS.md` 2 and 5 ("CI") → [`CLAUDE.md`](../CLAUDE.md) (changes go to `.github/workflows-pending/`) → [`repository-baseline.md`](security/repository-baseline.md) |
| Writing a PR, a report or a decision question | `AGENTS.md` 3.4 to 3.6 → [`pull_request_template.md`](../.github/pull_request_template.md) → [`CONTRIBUTING.md`](../CONTRIBUTING.md) → [`progress/`](progress/) (one file per PR) |
| Reviewing a PR | the PR's progress file → the parts and interfaces it touches ([`project.ttl`](knowledge/project.ttl), [`interfaces.md`](architecture/interfaces.md)) → their ADRs → design review (`AGENTS.md`) |
| Why something was decided | [`decisions.md`](decisions.md) → [`adr/`](adr/) → [`review/`](review/2026-12-10-design-review.md) → the spike's README (below) → [`progress/`](progress/) |
| Answering a question about the project | `AGENTS.md` 3.7 → [`architecture/`](architecture/overview.md) → [`project.ttl`](knowledge/project.ttl) |
| Agent session tooling | [`CLAUDE.md`](../CLAUDE.md) → [`tools/claude-hooks/README.md`](../tools/claude-hooks/README.md) |

## By kind

| Kind | Documents |
|---|---|
| Rules | [`AGENTS.md`](../AGENTS.md), [`CLAUDE.md`](../CLAUDE.md), [`CONTRIBUTING.md`](../CONTRIBUTING.md), [`SECURITY.md`](../SECURITY.md), [`pull_request_template.md`](../.github/pull_request_template.md) |
| Plan | [`GRAND_DESIGN.md`](../GRAND_DESIGN.md), [`ROADMAP_16_WEEKS.md`](../ROADMAP_16_WEEKS.md), [`status.md`](status.md), [`plan/estimate.md`](plan/estimate.md), [`preview/stage-2-plan.md`](preview/stage-2-plan.md) |
| Decisions | the decision records in [`adr/`](adr/) (each listed in [`project.ttl`](knowledge/project.ttl), checked), [`decisions.md`](decisions.md), [`review/2026-12-10-design-review.md`](review/2026-12-10-design-review.md) |
| Requirements | [`requirements/environments.md`](requirements/environments.md) |
| Architecture | [`overview.md`](architecture/overview.md), [`components.md`](architecture/components.md), [`interfaces.md`](architecture/interfaces.md), [`sequences.md`](architecture/sequences.md), [`lineage.md`](architecture/lineage.md), [`scripts-and-tests.md`](architecture/scripts-and-tests.md) |
| Knowledge graph | [`knowledge/project.ttl`](knowledge/project.ttl), [`knowledge/shapes.ttl`](knowledge/shapes.ttl) |
| Dependencies and licences | [`dependencies/README.md`](dependencies/README.md), [`THIRD_PARTY_NOTICES.md`](../apps/web/THIRD_PARTY_NOTICES.md), [`DATA-LICENSE.md`](../demo/generator/DATA-LICENSE.md) |
| Security | [`threat-model.md`](security/threat-model.md), [`repository-baseline.md`](security/repository-baseline.md), [`telemetry-inventory.md`](security/telemetry-inventory.md) |
| Practices | [`development-approach.md`](practices/development-approach.md), [`development-approach.ja.md`](practices/development-approach.ja.md) |
| Releases | [`releases.md`](releases.md), [`releases.ja.md`](releases.ja.md) |
| Guides | [`README.md`](../README.md), [`README.ja.md`](../README.ja.md), [`handbook/README.md`](handbook/README.md), [`handbook/ja/src/`](handbook/ja/src/) and [`handbook/en/src/`](handbook/en/src/) (each page listed in its `SUMMARY.md`, checked), [`frame/guide.md`](frame/guide.md), [`preview/codespaces.md`](preview/codespaces.md), [`deployments/compose/README.md`](../deployments/compose/README.md), [`apps/cli/README.md`](../apps/cli/README.md), [`apps/web/README.md`](../apps/web/README.md), [`tools/claude-hooks/README.md`](../tools/claude-hooks/README.md) |
| Demo pipeline | [`demo/README.md`](../demo/README.md), [`generator`](../demo/generator/README.md), [`ingestion`](../demo/ingestion/README.md), [`dbt`](../demo/dbt/README.md), [`dagster`](../demo/dagster/README.md), [`connectors/dbt`](../connectors/dbt/README.md), [`connectors/dlt`](../connectors/dlt/README.md), ontology [`retail.ttl`](../demo/ontology/retail.ttl) and [`shapes.ttl`](../demo/ontology/shapes.ttl) |
| Spikes (evidence for decisions) | [run launcher](../spikes/e2-run-launcher/README.md), [OIDC mock](../spikes/w10-oidc-mock/README.md), [Iceberg on Polaris and RustFS](../spikes/w2-iceberg-polaris-rustfs/README.md), [Iceberg writers](../spikes/w3-iceberg-writer/README.md), [DuckDB sandbox](../spikes/w4-duckdb-sandbox/README.md), [dbt version](../spikes/w6-dbt-version/README.md), [backup tools](../spikes/w7-backup-tools/README.md), [column lineage](../spikes/w7-column-lineage/README.md), [run provenance](../spikes/w7-run-provenance/README.md) |
| Evidence per PR | [`progress/`](progress/) (one file per PR, not listed one by one) |
