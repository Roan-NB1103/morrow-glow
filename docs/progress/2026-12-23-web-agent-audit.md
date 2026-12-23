# 2026-12-23: Agent audit screen (sample data)

Frame day 5, first part. Stacked on the Ontology screen (#108).

- `/agent-audit`: ten hand-written tool calls of two agents and one unknown client (`resources/js/samples/agentAudit.ts`), labelled "Sample data" on the page and in the file: totals, a filter by decision, the calls newest first and the chosen call's input, decision, reason, rows and duration. The denials show the guardrails the gateway will enforce: a tool off the read-only allowlist, an ontology write tool (ADR-0003), a result over the row bound, a client without a credential.
- Allowed and denied use the reserved good and critical colors, always beside the word.
- The page asks nothing of the Control Plane; the read-only MCP gateway and its real audit come in a later iteration (roadmap "Re-plan 2026-12-22", "Not in the frame").

Evidence: `cargo test` 15 passed (1 new: the page is the sample and sends no request); clippy, `vp check`, `vp build` clean. Playwright, desktop and iPhone 15: 10 rows, 4 with the Denied filter, the `ontology.apply` details; the table fits the phone width (329 of 329 px); no console errors or external requests.
