# ADR-0012: pipeline definitions editable from the GUI

- Date: 2026-12-11
- Milestone: M2, roadmap W5, first deliverable
- PR: [#32](https://github.com/Roan-NB1103/morrow-glow/pull/32), draft, from `claude/m2-gui-editable-definitions` (documentation only, no code)

## Acceptance test

ADR-0012 is written and ready for the founder's decision. It must:

- say how M2 builds the dbt, dlt and Dagster projects so that GUI editing can be added later without a rewrite;
- describe the approval flow, including the sudo-like elevation the founder asked for, with its security limits;
- list the upstream facts it relies on, with sources;
- have a validation plan that M2 can start on;
- add threat model entries for the new risks.

The checks below pass on the branch.

## Summary

- **Source of truth:** definitions are files in a git repository; the GUI edits them through change sets.
- **One flow:** draft, machine checks, review, apply, run.
- **Machine checks:**
  - JSON Schema;
  - `dbt parse`;
  - `dg check defs`;
  - dlt configuration load;
  - DuckDB `EXPLAIN` against empty tables;
  - secret scan.

  They run in an isolated worker, and nobody can skip them.
- **Team mode:** a second person approves. An administrator can instead elevate for 15 minutes after signing in again at the identity provider (`max_age=0`, `prompt=login`, `auth_time` checked) and approve their own change. Elevation requires a reason, is audited and notified, and never applies to protected targets, API tokens, MCP clients or agents.
- **Local mode:** no approval and no elevation. The checks and the confirmation remain.
- **Registry:** a definition revision per apply, and "renamed from" in change sets, so that registry IDs survive renames.
- **What M2 does now:**
  - the `demo/` layout with `demo/pipeline.yaml`;
  - dlt sources as declarative configuration;
  - Dagster Components where possible;
  - secrets by reference;
  - the check script as a command.
- **Threat model:**
  - TM-C10: code execution through edited definitions;
  - TM-E7: misuse or theft of administrator elevation.
- **Open questions for the founder:**
  - the target release of GUI editing (proposal: after v0.1.0, with Team mode);
  - whether production is protected by default in Team mode (proposal: yes).

## Evidence

See the PR description for the commands and results. Upstream facts are in the ADR's "Context" and "Upstream verification" sections. Their sources:

- the dbt Information Schema table reference, 2026-12-11;
- the Dagster and dlt documentation through Context7, 2026-12-11;
- OpenID Connect Core 1.0 and RFC 8176.

## Waiting on the founder

- The decision on ADR-0012, including its two open questions.
- Until then, M2 continues with W5 in the structure this record proposes. Each part of it can be changed while it is small.
