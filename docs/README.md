# Map of the project's documents

Read this first, as a person or an agent. Find the situation you are in, then read what it lists, in order. Every document of the project is listed below once by kind; `tools/knowledge_check.py` fails a commit that adds a document without listing it here and in [`knowledge/project.ttl`](knowledge/project.ttl), where each part is linked to its code, tests, decisions, interfaces and documents.

## By situation

| Situation | Read, in order |
|---|---|
| Starting a session or a scheduled run | [`AGENTS.md`](../AGENTS.md) 3.1 → [`status.md`](status.md) → open PRs and their review comments |
| Choosing the next work | [`status.md`](status.md) → [`ROADMAP_16_WEEKS.md`](../ROADMAP_16_WEEKS.md) → the milestone's [requirements ledger](requirements/) → [`plan/estimate.md`](plan/estimate.md) |
| Starting or completing a milestone | the above → `AGENTS.md` 3.8 (design review) → [`practices/development-approach.md`](practices/development-approach.md) |
| Designing or changing a part | [`architecture/overview.md`](architecture/overview.md) → [`knowledge/project.ttl`](knowledge/project.ttl) (its code, tests, decisions, interfaces) → [`architecture/components.md`](architecture/components.md) → the ADRs it names → [`GRAND_DESIGN.md`](../GRAND_DESIGN.md) → `AGENTS.md` 3.3, 3.8 |
| Adding or changing an interface or API route | [`architecture/interfaces.md`](architecture/interfaces.md) (spec first) → [`openapi.json`](../crates/control-plane/src/openapi.json) → [`architecture/sequences.md`](architecture/sequences.md) → the requirements ledger |
| Adding an upstream library, image or service | `AGENTS.md` 3.3 → [`dependencies/README.md`](dependencies/README.md) and [`inventory.toml`](dependencies/inventory.toml) → [`security/telemetry-inventory.md`](security/telemetry-inventory.md) → [`plan/estimate.md`](plan/estimate.md) (containers, memory) |
| Security, secrets, networks, sign-in | [`security/threat-model.md`](security/threat-model.md) → [`security/repository-baseline.md`](security/repository-baseline.md) → [`SECURITY.md`](../SECURITY.md) → ADR-0011, ADR-0021 → `AGENTS.md` 2, 4, 5 |
| Environments dev, staging, prod | ADR-0021 → [`requirements/environments.md`](requirements/environments.md) → [`architecture/interfaces.md`](architecture/interfaces.md) |
| A value, limit, port or timeout | ADR-0022 → `config/defaults.env` → `AGENTS.md` 5 (no magic numbers) |
| Data, datasets, lineage | [`architecture/lineage.md`](architecture/lineage.md) → [`demo/README.md`](../demo/README.md) → `demo/generator/DATA-LICENSE.md` → ADR-0014, ADR-0015, ADR-0016 |
| Operating the platform (UI, CLI) | ADR-0018 → [`frame/guide.md`](frame/guide.md) → [`apps/cli/README.md`](../apps/cli/README.md) → [`deployments/compose/README.md`](../deployments/compose/README.md) |
| Proving that it works | [`architecture/scripts-and-tests.md`](architecture/scripts-and-tests.md) → the interface's tests in `interfaces.md` → `AGENTS.md` 3.3 ("Done") |
| Writing a PR or a report | `AGENTS.md` 3.4 to 3.6 → [`progress/`](progress/) (one file per PR) |
| Why something was decided | [`decisions.md`](decisions.md) → [`adr/`](adr/) → [`review/`](review/) → the spike's README in `spikes/` → `progress/` |
| Answering a question about the project | `AGENTS.md` 3.7 → `architecture/` → `knowledge/project.ttl` |

## By kind

| Kind | Documents | Instructs agents? |
|---|---|---|
| Rules | [`AGENTS.md`](../AGENTS.md), [`CLAUDE.md`](../CLAUDE.md), [`CONTRIBUTING.md`](../CONTRIBUTING.md), [`SECURITY.md`](../SECURITY.md) | yes (`AGENTS.md` 1) |
| Plan | [`GRAND_DESIGN.md`](../GRAND_DESIGN.md), [`ROADMAP_16_WEEKS.md`](../ROADMAP_16_WEEKS.md), [`status.md`](status.md), [`plan/estimate.md`](plan/estimate.md), [`preview/`](preview/) | yes, except `estimate.md` and `preview/` |
| Decisions | [`adr/`](adr/), [`decisions.md`](decisions.md), [`review/`](review/) | ADRs yes |
| Requirements | [`requirements/`](requirements/) | — |
| Architecture | [`architecture/`](architecture/): overview, components, interfaces, sequences, lineage, scripts and tests | — |
| Knowledge graph | [`knowledge/project.ttl`](knowledge/project.ttl), [`knowledge/shapes.ttl`](knowledge/shapes.ttl) | — |
| Dependencies | [`dependencies/`](dependencies/) | — |
| Security | [`security/`](security/) | — |
| Practices | [`practices/`](practices/) (English and Japanese) | — |
| Guides | [`frame/guide.md`](frame/guide.md), [`README.md`](../README.md), component READMEs (`apps/`, `crates/`, `connectors/`, `demo/`, `deployments/`, `tools/`) | — |
| Evidence | [`progress/`](progress/) (one file per PR), `spikes/*/README.md` | — |
