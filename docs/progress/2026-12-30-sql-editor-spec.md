# SQL editor: decision record and interfaces

- PR: (added after opening)
- Summary: records the founder's re-plan of 2026-12-30 (editor first; MetricFlow, MCP, release preparation and environments to v0.2.0), ADR-0024 (Proposed) and the interfaces of the SQL editor, before the code.
- Evidence: the calls in IF-DAGSTER-GQL and IF-EDITOR were tried on a live stack on 2026-12-30: any SELECT answers in about 0.5 s, a save in about 1.5 s, the reload in about 6 s; a saved model built alone twice kept 143 rows.
- Waits on the founder: the decision in ADR-0024.
