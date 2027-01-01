# ADR-0012: Pipeline definitions editable from the GUI

- Status: Proposed; direction approved. The founder approved the design and both open questions as proposed on 2026-12-11, after merging #32 (8966f0c on `main`). The record becomes Accepted when its validation plan passes.
- Date: 2026-12-11
- Deciders: founder
- Related:
  - founder requests of 2026-12-11, recorded in `docs/status.md`: pipeline definitions editable from the GUI, as in a hosted dbt product, and a sudo-like elevation for administrators;
  - roadmap W5, first deliverable;
  - [ADR-0011](0011-authentication-delegation.md): roles, sessions, audit, OIDC;
  - [ADR-0010](0010-backup-and-restore.md), rule 1: definitions live as files in git;
  - [ADR-0007](0007-canonical-resource-ids.md): registry IDs are minted once;
  - [ADR-0006](0006-iceberg-writer.md): writers, and dbt OSS v2 first;
  - `GRAND_DESIGN.md` §4: the code-execution trust model and the MCP rules;
  - threat model TM-C10 and TM-E7 (added with this record).

## Context

The founder wants people to edit dbt, dlt and Dagster definitions in the product's web UI, as in a hosted dbt product. Editing in the GUI is not part of v0.1.0: the W11 UI only reads. But M2 builds the first dbt, dlt and Dagster projects. If they are structured for GUI editing now, the feature can be added later without rewriting them.

Upstream facts, checked on 2026-12-11:

- **dbt** projects are SQL and YAML files. The dbt v2 Information Schema records, for each node, `original_file_path` and `raw_code`, and for the project, `git_sha` and `git_uncommitted_changes` ([table reference](https://docs.getdbt.com/reference/info-schema)). The UI can map what it shows back to a file and a commit.
- **Dagster** "Components" define assets from a `defs.yaml` file with two fields: `type` (the component class) and `attributes` (fields whose schema the component declares). `dg check defs` loads and validates the definitions and exits non-zero on errors. Components exist for dbt projects (`DbtProjectComponent`) and dlt loads (`DltLoadCollectionComponent`). Sources: the `dagster-io/dagster` documentation and CLI source, through Context7. Version and stability are verified when Dagster is pinned (W7).
- **dlt** has a declarative REST API source. Its configuration is a data structure (`RESTAPIConfig`: `client`, `resource_defaults`, `resources`). Secrets come from dlt's secret providers, not from the configuration. Source: the `dlt-hub/dlt` documentation, through Context7. Version verified when dlt is pinned (W5).
- **The project's own rules:**
  - dbt projects (Jinja, macros, Python models), Dagster code and dlt pipelines are code (`GRAND_DESIGN.md` §4). Whoever edits them can run code where they run.
  - Agents get no write tools.
  - Roles and sessions are fixed by ADR-0011.

## Decision

Approved by the founder on 2026-12-11. Pipeline definitions are files in a git repository, and the GUI edits those files. Every change goes through one flow: draft, machine checks, review, apply, run. In Team mode a second person approves. An administrator can instead elevate, sudo-like, for a short time and approve their own change. Elevation never skips the machine checks or the audit.

### 1. Source of truth: files in git

- The definitions of one deployment form a **pipeline repository**: the dbt project, the dlt source configurations, the Dagster definitions and a small platform file.
- The GUI never keeps a definition only in a database. A GUI edit produces a **change set**: a set of file changes on a branch of the pipeline repository.
- The control plane holds the state of each change set (draft, checked, approved, applied) and the audit log. Git holds the content and its history.
- **Apply** means that the control plane commits the change set to the deploy branch. The commit records the author, the approver and whether elevation was used.
- Changes made outside the GUI, through git, are also supported.
  - The control plane sees a new commit and runs the same checks on it.
  - In Team mode, whether the deploy branch accepts commits that did not come through the control plane is a setting. The default is no.
- Pushing the pipeline repository to a remote is the user's choice. It is also the off-device copy that ADR-0010 rule 1 asks for.

### 2. What the GUI can edit

All edits are file changes and go through the same flow. The kind of file decides how the UI presents it and the default policy.

| Kind | Examples | UI |
|---|---|---|
| Configuration | dlt source configuration; Dagster `defs.yaml` attributes; dbt YAML properties (descriptions, tests, contracts, materialization) | Forms generated from a JSON Schema |
| SQL | dbt SQL models | SQL editor with a preview of the compiled SQL and the lineage impact |
| Code | Python (dbt Python models, custom Dagster components, custom dlt sources), dbt macros | Code editor, marked as code in the diff and the audit. An organization can make code read-only in the GUI |

To keep most edits in the first kind, M2 builds the demo like this:

- **dlt:** sources are declarative configuration. The synthetic data generator is project-owned code; its parameters (seed, sizes) are configuration.
- **Dagster:** assets come from Components (`defs.yaml`) where they cover the need, not from hand-written Python. Custom Python lives in a small, project-owned library.
- **dbt:** projects stay as they are, because they are already SQL and YAML.

### 3. Secrets never live in definitions

- Definitions name a secret, for example `secret_ref: polaris_writer`, and never hold its value.
- The worker resolves the name at run time, from a `*_FILE` file in Compose or from a secret provider later.
- The schemas have no field for a secret value, and every change set is scanned for secrets.
- No role, elevated or not, reads a secret value through the GUI.

### 4. Machine checks: mandatory for everyone

Before review, each change set passes these checks:

1. the files match their JSON Schemas;
2. `dbt parse` (and dbt v2 `checks`) succeeds;
3. `dg check defs` succeeds;
4. the dlt source configurations load without running;
5. each changed SQL model binds in DuckDB: `EXPLAIN` against empty tables that have the right columns, with no data access. This is the strict SQL check; the column-level lineage stays tolerant (W7 spike);
6. the secret scan finds nothing.

The review also shows the lineage impact: which downstream models, assets and metrics the change reaches.

- The checks run in an isolated worker: no credentials, no network, a read-only copy of the change set, and time and memory limits. Loading Dagster definitions runs Python and `dbt parse` renders Jinja, so a check is code execution (TM-C10).
- The same checks are a command-line script in M2. The GUI later runs the same script.

### 5. Review and apply (Team mode)

- **Roles (ADR-0011):**
  - viewer reads;
  - editor creates change sets and runs the checks;
  - approver approves change sets of other people;
  - admin manages roles and settings, and can elevate (section 6).
- **Default rule:** a change set needs the approval of an approver who is not its author. Approval is valid only for the exact content that was checked, identified by its hash. A new edit voids the approval.
- **After apply,** the orchestrator loads the new definitions. Runs record the commit they executed (section 7).
- **Rollback** is a change set that reverts an earlier one, created in one click. It goes through the same flow; in an incident, an elevated administrator can apply it at once.

**Local mode** has one person on one device. There is no approval and no elevation: the checks run, the diff is shown, and the user confirms.

### 6. Elevation for administrators (sudo-like)

Purpose: an administrator applies their own change without waiting for a second person.

**Starting it**

- The administrator presses "Elevate". The control plane sends them to the identity provider to sign in again. The authorization request carries `max_age=0` and `prompt=login` (OpenID Connect Core 1.0, §3.1.2.1).
- The control plane accepts only an ID token whose `auth_time` is at most five minutes old, and whose `(iss, sub)` is the same as the session's.
- If the configuration requires it, the token's `acr` or `amr` must show multi-factor authentication (`amr` values: RFC 8176). Multi-factor authentication itself stays the identity provider's job (ADR-0011).

**Scope and lifetime**

- Elevation belongs to one server-side session. It lasts 15 minutes by default; the configurable maximum is 60.
- It is never renewed silently. It ends at sign-out, at the end of the session, when the administrator's role changes, or when the administrator drops it.

**What it allows**

- Approving one's own change sets. Each such apply needs a written reason.

**What it does not allow**

- Skipping the machine checks, the diff view or the audit.
- Reading secret values.
- Changing or turning off the audit log.
- Approving changes to protected targets (below).

**Who can never elevate**

- API tokens, non-interactive CLI sessions, service identities, MCP clients and AI agents. Agents still get no write tools.

**Protected targets**

- The configuration can mark paths or assets as "always two people", for example the production environment or models that feed certified metrics. Elevation cannot approve changes to them.
- Default (founder decision 2026-12-11): in Team mode the production environment is protected, and an elevated administrator can lift the protection. Lifting it is itself an audited change.

**Visibility**

- The audit log records:
  - the start and end of each elevation;
  - each self-approved apply, with its reason, the hash of the change and the check results.
- Other administrators are notified in the UI, and email may follow later.
- A list of self-approved changes supports review after the fact. Each of them can be reverted in one click.

**Threats** (TM-E7):

- A stolen session cookie cannot start elevation, because elevation needs a fresh sign-in at the identity provider.
- Elevation requests are `POST` requests with CSRF protection.
- A stolen elevated session is limited by the short lifetime and by its binding to one session.
- A malicious administrator is countered by the audit log, the notification of other administrators, protected targets and revert.
- A compromised identity provider is outside this design: it is the root of trust (ADR-0011).

An emergency path for when the identity provider is down is out of scope; it would be a separate decision.

### 7. Registry and lineage

- Each apply creates a **definition revision**: the commit, its author and approver, and whether elevation was used.
- The registry (W10) links that revision to the resources it touched (`DbtModel`, `DltPipeline`, `DagsterAsset`) with `has_version`. Each `JobRun` records the revision it executed. Together they answer which change produced which run and which table version. Execution lineage stays separate from definitions and from the ontology.
- **Renames:** registry IDs are minted once (ADR-0007). A rename in the GUI is recorded in the change set as "renamed from", so the resource keeps its registry ID. The dbt `unique_id` changes with the name, so the registry cannot tell a rename from a delete plus a create without this.

### 8. Agents

Nothing changes: MCP stays read-only, and agents get no write tools. A later option is that an agent drafts a change set, which a human must check and approve. An agent never approves and never elevates.

### 9. What M2 builds, and what waits

| M2 (now) | Later (with Team mode, after v0.1.0) |
|---|---|
| The demo's file layout under `demo/` (`ingestion/`, `dbt/`, `dagster/`) and a `demo/pipeline.yaml` with the layout's schema version | The GUI editor, the change-set API, review and apply |
| dlt sources as declarative configuration; Dagster assets from Components where possible | Elevation and protected targets |
| Secrets by reference only | Definition revisions in the registry (with the registry, W10) |
| The check script (section 4) as a command | The checks run by the control plane in an isolated worker |

### Founder decisions on the open questions (2026-12-11)

1. **Target release for GUI editing.** Decided as proposed: after v0.1.0, together with Team mode, which is a v1.0.0 must (ADR-0011). Editing that only one person on one device can do (Local mode) could come earlier. Amended 2026-12-29 by ADR-0023: Local-mode editing is part of the Light playground (v1.0); review and administrator elevation come with Team mode, which ADR-0027 (proposed 2027-01-01) places after the Full profile.
2. **Default protection of production in Team mode.** Decided as proposed: protected by default; an elevated administrator can lift it, and lifting it is audited. The alternative is no protected target by default, which is more convenient but means that one administrator can change production alone.

## Upstream verification

| Item | Value | Evidence (command, URL, date) |
|---|---|---|
| dbt Information Schema fields (`original_file_path`, `raw_code`, `git_sha`) | dbt v2 | https://docs.getdbt.com/reference/info-schema, 2026-12-11 |
| Dagster Components (`defs.yaml`: `type`, `attributes`; `dg check defs`) | Version to pin in W7 | `dagster-io/dagster` docs and CLI source via Context7, 2026-12-11 |
| dlt declarative REST API source (`RESTAPIConfig`) | Version to pin in W5 | `dlt-hub/dlt` docs via Context7, 2026-12-11 |
| OIDC re-authentication: `max_age`, `prompt=login`, `auth_time`, `acr`, `amr` | OpenID Connect Core 1.0; RFC 8176 for `amr` values | Standards; the mock identity provider of the ADR-0011 spike is extended to test them |
| License (SPDX) | dbt OSS: Apache-2.0; Dagster and dlt: verified at pinning | dbt licensing FAQ, 2026-12-11 |
| Telemetry / phone-home defaults | Verified at pinning, for dbt, dlt and Dagster | — |
| Default credentials / bindings | None: definitions carry no secrets; the check worker has no network | This record, section 3 and 4 |
| Security notices | Checked at pinning | — |

## Consequences

Positive:

- M2's projects can be edited in the GUI later without a rewrite.
- Every change has a git history, an author, an approver and a one-click revert.
- The command line and the GUI use the same checks.
- Administrators are not blocked by a missing second person.

Negative and limitations:

- M2 needs more structure: schemas, declarative configuration and a check script.
- Dagster Components are a younger API than plain Python definitions. If they change, the replacement path below applies.
- Elevation is security-sensitive code and needs its own tests (TM-E7).
- In an organization with one administrator and no other approver, elevation makes changes a one-person action, and only the audit log and revert stand behind them. Protected targets then cannot be changed at all until a second approver exists. This is intended.
- dbt SQL and Jinja are code: an approved SQL model can still do anything that DuckDB allows in the transformation worker. The worker's own limits (ADR-0006, TM-D1) still apply.

## Validation plan

Before Accepted:

- M2:
  - the demo uses the layout of section 9;
  - the check script passes on the demo;
  - the script fails on fixtures with: a literal secret, an unknown column in a model, an invalid `defs.yaml`, and a dlt configuration with an unknown field.
- When the change-set API exists, API tests show all of the following (the mock identity provider extended for `auth_time` and `amr`):
  - an editor cannot approve their own change set;
  - an approver can approve someone else's change set;
  - an edit after approval voids the approval;
  - an administrator without elevation cannot self-approve;
  - elevation without a fresh sign-in is refused, and so is a sign-in as a different user;
  - elevation expires after its lifetime;
  - a self-approval without a reason is refused;
  - a protected target refuses self-approval;
  - API tokens and MCP clients cannot elevate;
  - every step leaves an audit entry.

## Replacement path

- The files are each tool's own format: a dbt project, dlt configuration, Dagster `defs.yaml`. They work without this product, so leaving it costs nothing.
- If Dagster Components change or go away, the same assets can be defined in plain Python. The GUI then treats them as code.
- The change-set flow and elevation are the project's own. They sit on git and OIDC, so another git host or identity provider can be used.
