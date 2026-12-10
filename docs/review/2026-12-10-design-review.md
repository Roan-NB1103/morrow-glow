# Design review 2026-12-10: operations and security

- Scope: `GRAND_DESIGN.md`, `ROADMAP_16_WEEKS.md`, `AGENTS.md` (baseline commit `43e3f54`) and repository state.
- Focus: risks of operating the project in public (OSS operations, licensing, supply chain, security), not technical completeness.
- Reviewer: Claude Code agent session; decisions by the founder on 2026-12-10.
- Severity: **Critical** = fix before the repository is public; **High** = fix before v0.1.0; **Medium** = decide early.
- Resolution: **Done** = changed in this repository; **Planned** = scheduled in the roadmap; **Human** = requires a GitHub settings or legal action by the founder; **Deferred** = Phase O.

## Founder decisions

- Founder IP/employment clearance: confirmed (details private).
- Local object store: RustFS (ADR-0002).
- Open Ontologies: core component (ADR-0003).
- Operating phase: public personal portfolio first (Phase P); OSS community process when adoption grows (Phase O).
- All other review proposals: accepted as proposed.

## Findings

### A. Concept and project operations

| ID | Sev. | Finding | Resolution |
|---|---|---|---|
| A-1 | Critical | Founder IP/employment clearance was not a gate | Done: confirmed; recorded as gate G-1 (passed) |
| A-2 | Critical | Scope exceeds solo maintenance after release; compatibility matrix would go stale | Done: Core/Optional/Later tiers (§2); `tested` requires CI evidence link (§3); batched upgrades (roadmap) |
| A-3 | High | No rule for conflicts between portfolio, education and enterprise goals | Done: decision rule (§0) |
| A-4 | High | "Vendor-neutral" overstated given open-core stewards; relicensing history | Done: definition (§0), upstream risk register and license watch (§2) |
| A-5 | High | Namespaces undecided; generic CLI name; `example.io` is registrable; RDF IRIs are permanent | Done: placeholders moved to reserved names, CLI marked provisional (§2, §3); Planned: D001 reservation W2 |
| A-6 | High | Moving from a personal account later changes image paths, signing identity and IRIs | Planned: D011 before first signed release |
| A-7 | Medium | Third-party trademarks in names/logos | Done: descriptive-use rule (§7), README notice |
| A-8 | Medium | "Core stays open" boundary undefined | Done: open-core boundary (§9) |

### B. Contributions and AI use

| ID | Sev. | Finding | Resolution |
|---|---|---|---|
| B-9 | Critical | Public `AGENTS.md`/ADRs/PR text are a prompt-injection channel to the founder's agents | Done: trust rule in `AGENTS.md`, `CODEOWNERS`; Human: branch protection with code-owner coverage |
| B-10 | High | AI-generated code vs DCO undefined | Done: `CONTRIBUTING.md`, `AGENTS.md` rule 12, §7; owner and owner-supervised agent commits exempt from sign-off (founder decision 2026-12-10) |
| B-11 | High | Flood of low-quality generated PRs/reports | Done: PR template and `CONTRIBUTING.md` evidence requirement; `SECURITY.md` reproduction requirement |
| B-12 | High | Agent push permission contradicted `AGENTS.md` | Done: `AGENTS.md` rule 11, §12 |
| B-13 | Medium | Session links in commit trailers | Accepted as is (links are private to the founder); revisit in Phase O |
| B-14 | Medium | No maintainer onboarding criteria (xz-utils pattern) | Done: Phase P = no write access for others; Phase O staged onboarding (§8) |
| B-15 | Medium | Code of Conduct reports about the founder have no route | Deferred: Phase O CoC with independent contact (§8) |

### C. Supply chain and licensing

| ID | Sev. | Finding | Resolution |
|---|---|---|---|
| C-16 | Critical | MinIO community images stopped (2025-10), maintenance mode, AGPLv3 | Done: RustFS (ADR-0002) |
| C-17 | Critical | Open Ontologies: young, single-owner upstream in the core path | Done: kept core with pin, adapter, contract tests, isolation, fork readiness (ADR-0003); Planned: W8 validation |
| C-18 | High | Runtime fetches (DuckDB extensions, dbt packages, `owl:imports`) break offline promise and add supply-chain entry points | Done: §4 rule; Planned: W4, W6, W8 tasks |
| C-19 | High | Large Python dependency graph | Done: hashed pins rule (`AGENTS.md`); CI tool installs use `--require-hashes` |
| C-20 | High | Demo data provenance and license | Done: self-generated synthetic data, separate data license (§5, D005) |
| C-21 | Medium | Redistributing rebuilt third-party images; Bitnami catalog changes | Done: reference upstream images by digest only (§3); no third-party chart catalogs |

### D. Product security

| ID | Sev. | Finding | Resolution |
|---|---|---|---|
| D-22 | Critical | Compose ports on all interfaces bypass host firewalls | Done: loopback rule (§3); Planned: `doctor` check W2 |
| D-23 | Critical | Default credentials; unauthenticated admin UIs (Dagster webserver) | Done: generated secrets, `${VAR:?}`, consoles loopback-only (§3); RustFS default-credential fallback documented (ADR-0002) |
| D-24 | Critical | "Read-only SQL" does not sandbox DuckDB | Done: query sandbox rule (§4); Planned: W4 acceptance test |
| D-25 | Critical | MCP exfiltration via prompt injection even when read-only | Done: exfiltration controls (§4) and fixture (§5, §10); Planned: W11 |
| D-26 | High | Open Ontologies' own MCP write tools could bypass the gateway | Done: isolation (ADR-0003) |
| D-27 | High | RDF/OWL input: XXE, `owl:imports`/`SERVICE` SSRF, reasoning DoS | Done: input hardening (§4, ADR-0003); Planned: W8 fixtures |
| D-28 | High | dbt/Dagster/dlt projects are code | Done: trust model (§4), BYOD warning (§5) |
| D-29 | High | Upstream telemetry conflicts with offline/privacy promise | Done: non-negotiable 9, §3; Planned: W2 inventory |
| D-30 | Medium | Control Plane credential concentration; connector SSRF | Done: SSRF allowlist (§4, §6); Planned: W10 |
| D-31 | Medium | Real personal data loaded into demo-grade stack | Done: warning (§1, §5) |

### E. Repository and CI operations

| ID | Sev. | Finding | Resolution |
|---|---|---|---|
| E-32 | Critical | Basic repository security scheduled in Week 14 | Done: moved to Week 1; CI and pre-commit added; Human: settings checklist in `docs/security/repository-baseline.md` |
| E-33 | High | CI hardening details missing | Done: `permissions: {}`, no third-party actions, no credential persistence, actionlint + zizmor + gitleaks (`.github/workflows/ci.yml`) |
| E-34 | High | Founder account takeover = project takeover | Done: §4 requirements; Human: passkey 2FA, no classic PATs |
| E-35 | Medium | Upstream vulnerabilities reported here | Done: routing in `SECURITY.md` |

### F. Documentation and communication

| ID | Sev. | Finding | Resolution |
|---|---|---|---|
| F-36 | High | README stated unbuilt features in present tense; leftover drafting note | Done: README rewritten |
| F-37 | Medium | Ambiguous incident sentence; private business decision in public log | Done: sentence removed; D009 removed from `AGENTS.md` |
| F-38 | Medium | Blog cadence could outrun verification | Done: editorial checklist order (§9) |

## Facts checked (2026-12-10)

- Repository was private, without LICENSE; commits used the GitHub noreply address.
- MinIO community edition: binary/image distribution stopped 2025-10; maintenance mode.
- MetricFlow: relicensed from BSL to Apache-2.0 in 2025-10.
- Fivetran + dbt Labs merger completed 2026-06-01.
- Apache Polaris: top-level project since 2026-02; monthly releases.
- Open Ontologies: MIT, personal repository created 2026-03.
- RustFS: Apache-2.0, 1.0.0 GA 2026-09-16, latest 1.0.7.

Sources are listed in `GRAND_DESIGN.md` §11.
