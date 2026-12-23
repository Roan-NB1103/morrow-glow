# ADR-0003: Open Ontologies as a core component, isolated behind an adapter

- Status: Accepted (founder decision 2026-12-10); technical validation pending W8
- Date: 2026-12-10
- Deciders: founder
- Related: D006, `GRAND_DESIGN.md` §2 and §4, `docs/review/2026-12-10-design-review.md` (C-17, D-26, D-27)

## Context

The semantic-first goal needs an ontology engine with RDF/OWL, SHACL, reasoning and a plan/apply/rollback lifecycle. Open Ontologies provides these as a single Rust binary exposed through MCP tools. The design review flagged upstream risk: the project is young and owned by a single personal account, its scope is expanding, and it is itself an MCP server with write tools.

## Decision

Keep Open Ontologies as a **core** component for v0.1.0, with these conditions:

1. **Pinned:** a specific upstream commit or release, recorded with its license and checksum; upgrades are deliberate and pass the contract tests.
2. **Adapter boundary:** the platform talks to it only through `services/ontology-adapter`; no other component calls it directly. The adapter exposes the platform's own read and plan/apply API.
3. **Contract tests:** the adapter's behavior (load, query, SHACL validate, plan, apply, rollback) is covered by tests run against the pinned commit in CI.
4. **Network isolation:** reachable only from the Control Plane network; no published port; its MCP write tools are never exposed to agents or the MCP gateway.
5. **Input hardening:** untrusted RDF/OWL is parsed with external entity resolution off, `owl:imports` and SPARQL `SERVICE` disabled or allowlisted, and time/size limits on parse, reasoning and SHACL.
6. **Fork readiness:** the MIT license allows a fork. If upstream stalls, relicenses or diverges incompatibly, the project may pin a fork; the contract tests define what must keep working.

## Upstream verification

| Item | Value | Evidence |
|---|---|---|
| License | MIT | GitHub repository metadata, 2026-12-10 |
| Repository | `fabio-rovai/open-ontologies`, personal account, created 2026-03-09, last push 2026-12-07, ~3.2k stars | GitHub repository metadata, 2026-12-10 |
| Description at check time | "Plan, apply and roll back changes to a production ontology, with a blast radius report and a proof an auditor can re-check." | GitHub repository metadata, 2026-12-10 |
| Release / image / pinned commit | Proposed for the frame: tag v2.2.0, commit `fa0a10f2`, built from source with its lockfile (`tools/frame/open-ontologies.sh`); no image | 2026-12-23, `docs/progress/2026-12-23-ontology-api.md` |
| Persistence and write model | To evaluate (Oxigraph-backed); the frame uses a fresh data directory per read | W8 (D006) |
| Telemetry / outbound calls | Read path verified: the frame's exchange (load, stats, query) gives the same answer with the engine in an empty network namespace, and the engine opens no listening socket; other tools not verified | 2026-12-23; rest W8 |

The documentation paths referenced in earlier drafts (`docs/architecture.md`, `docs/data-pipeline.md`, `docs/lifecycle.md`, `docs/tool-reference.md`) must be re-checked at the pinned commit; they may have moved.

## Consequences

- Delivers the semantic-first story with a real ontology lifecycle instead of a hand-written stand-in.
- Bus factor of the upstream is low; the adapter, contract tests and fork readiness are the price of keeping it core.
- Agent-facing ontology access goes through the platform's MCP gateway, not through Open Ontologies' own MCP tools, so the platform's allowlist, bounds and audit apply.

## Validation plan (W8)

1. Pin commit/release; build or pull a verifiable artifact; record checksum and license.
2. Contract tests pass for load, query, SHACL failure, plan/apply/rollback.
3. Container has no published port; a request from outside the Control Plane network fails.
4. Hostile RDF fixtures (external entity, remote `owl:imports`, `SERVICE` query, oversized/deeply nested input) are rejected or bounded.
5. Persistence: restart preserves state, or the limitation is documented in `docs/constraints.md`.

## Replacement path

If validation fails or upstream becomes unusable: pin a fork, or implement the adapter contract directly on Oxigraph plus a SHACL validator. The adapter API, not Open Ontologies' tool names, is the platform's contract.
