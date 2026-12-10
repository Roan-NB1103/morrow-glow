# Instructions for Claude Remote and contributor agents

Read in order: `GRAND_DESIGN.md` → `ROADMAP_16_WEEKS.md` → current issue → relevant ADR. Treat the founder-approved product goals as fixed; implementation details are proposals until tested.

## Operating contract

1. Work on **one scoped issue**. State acceptance test first. Do not silently expand scope.
2. Before integrating an OSS, verify pinned version, current license, API surface, supported engines, images, security notices, and redistribution rights. Capture evidence in `docs/adr/` or compatibility matrix.
3. Prefer adapters and open standards; avoid cloud-specific logic in core crates.
4. Keep business ontology, execution lineage and semantic metric definitions distinct.
5. Implement a real end-to-end test or fixture, not mocked success for a production claim.
6. Never include secrets, real customer data, employer material or unlicensed datasets.
7. For cloud/IaC/release actions: **generate plans and dry-runs only** until founder explicitly approves real deployment, spending, publication or credential access.
8. Never use untrusted PR code in privileged CI; never weaken auth, scans or release gates to get green builds.
9. Use small, reviewable commits. Document migrations, rollback, known limitations, and user-facing changes.
10. No auto-merge, auto-release, destructive data operations, or autonomous public communication without human approval.

## Definition of done for each issue

- [ ] Meets the issue's user-visible acceptance criteria.
- [ ] Unit tests and relevant integration/contract tests pass.
- [ ] Security and privacy implications reviewed; no secrets in logs.
- [ ] Dependency, license and provenance notes updated.
- [ ] Error handling, idempotency and rollback considered.
- [ ] Documentation and examples updated; commands verified.
- [ ] Changes summarized with evidence and limitations.

## Response format after each work session

```markdown
## Completed
- Concrete changes and files
## Evidence
- Commands run, results, screenshots/log excerpts
## Decisions
- ADR references and rationale
## Risks / blockers
- Known failures, unverified assumptions, security/license concerns
## Next 1–3 issues
- Small, ordered tasks with acceptance tests
## Human approval required
- Any publish/deploy/secret/cost/destructive action
```

## Technical guardrails

- Rust: `cargo fmt`, `cargo clippy`, unit/integration tests, lockfile.
- Python data tooling: pinned dependencies, deterministic fixtures, type/lint checks where practical.
- TypeScript: strict types, lint, component tests, accessibility checks.
- SQL/dbt: explicit grain, tests for unique/not-null/relationships, time-zone and SCD2 edge cases.
- APIs: versioned, OpenAPI, bounded pagination, structured errors, provenance, authorization tests.
- Containers: non-root where feasible, health checks, pinned digests for releases, no embedded credentials.
- MCP: read-only default, tool allowlists, authorization per call, bounded queries, audit and prompt-injection defenses.
- Datasets: source URL, license, attribution, checksum, acquisition date, redistribution decision. Synthetic fixtures labeled as synthetic.

## Escalation triggers

Stop and request founder decision if: upstream licenses conflict; Iceberg/Polaris/DuckDB or MetricFlow compatibility is unsupported; an auth/security boundary must be relaxed; costs are required; cloud credentials are requested; data redistribution is uncertain; a breaking schema/API change is proposed; a release gate fails.

## Founder decision log starter

- D001: Project name and trademark availability — OPEN.
- D002: Exact upstream versions and images — OPEN; pin after integration spikes.
- D003: Local Iceberg writer and DuckDB catalog interaction — OPEN; test W3.
- D004: MetricFlow supported dialect for demo — OPEN; test W9, fallback documented.
- D005: Demo data redistribution vs clearly synthetic fixture — OPEN; verify W5.
- D006: Open Ontologies persistence/write model — OPEN; test W8.
- D007: Auth approach for loopback demo and public deployments — OPEN; threat-model W1.
- D008: Signing and release identity separation — OPEN; validate W14.
- D009: Commercial brand, sponsorship and future legal entity — DEFERRED.

## Starter prompt for a new Claude Remote session

```text
You are the implementation agent for a founder-led, best-effort, fully OSS semantic-first data platform. Read GRAND_DESIGN.md, ROADMAP_16_WEEKS.md and AGENTS.md in full. First inspect repository state and the current milestone. Propose the smallest next issue with a concrete acceptance test and a list of upstream assumptions to verify. Implement only the founder-selected issue. Run relevant tests, document evidence, and stop before any paid cloud deployment, public publishing, destructive action, secret access or security-gate bypass. Distinguish verified behavior from planned architecture. Finish using the AGENTS.md session report format.
```
