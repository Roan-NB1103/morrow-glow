# Threat model v1

- Status: v1, proposed in PR; becomes the baseline when the founder merges it. Revisited at every milestone gate and on the triggers at the end.
- Date: 2026-12-10; updated 2026-12-11 after `doctor` and the Compose Playground were merged (#7, #10, #11)
- Scope: Phase P (public personal portfolio, one maintainer), v0.1.0 Playground profile on one host, the repository and its CI, the founder's coding agents, and the planned preview environment. Production, Enterprise and Custom profiles are out of scope until they leave "specification only".
- Inputs: `GRAND_DESIGN.md` §3–§4, `docs/review/2026-12-10-design-review.md` (findings D-22…D-31, E-32…E-35, B-9, C-16…C-21), [`repository-baseline.md`](repository-baseline.md), ADR-0002, ADR-0003, ADR-0004, and the trust zones of ADR-0001 (proposed in [PR #5](https://github.com/Roan-NB1103/morrow-glow/pull/5)).

> Most product controls below are **planned**: today the only runtime components are PostgreSQL and RustFS in the Compose Playground, checked by `doctor`. A control is "in place" only when the "Status" column links evidence. Ratings are for Phase P and a loopback-only Playground; they change when the stack is exposed beyond the host.

## Method

Assets and adversaries first, then threats per trust boundary, using STRIDE (Spoofing, Tampering, Repudiation, Information disclosure, Denial of service, Elevation of privilege) as a checklist. Each threat has a likelihood and impact (L/M/H) for Phase P, one or more controls, a verification step with the week that runs it, and a status. Threats with no control are listed as accepted risks with a reason.

## Trust zones

Same zones as ADR-0001 (proposed). Summary so that this document stands alone:

| Zone | Contents | Trust |
|---|---|---|
| Z0 Clients | Browser UI, CLI, AI agents using MCP | Untrusted input |
| Z1 Control plane | Rust control plane (Axum): authn/authz, audit, REST/OpenAPI, MCP gateway | Only policy enforcement point |
| Z2 Internal services | PostgreSQL registry, Apache Polaris, Open Ontologies, MetricFlow, DuckDB query sandbox | Host-internal network; loopback-only exceptions as in ADR-0001 decision 1 (today the RustFS S3 API for host tools) |
| Z3 Code execution | Dagster, dbt Core, dlt | Runs project code; no credentials beyond its own job |
| Z4 Storage | RustFS (S3 API) with Iceberg data and metadata | Reached by Z2/Z3 with generated credentials |
| Z5 External | User-configured sources, upstream registries | Untrusted |
| R Repository and CI | GitHub repository, Actions runners, PRs, issues | Content from outside `main` is data |
| A Agents | The founder's Claude Code sessions and scheduled runs | Act only on reviewed `main` instructions and the owner's own comments |
| P Preview | Cloudflare Pages + Access (stage 1), VM with tunnel (stage 2) | Founder-only after Google sign-in |

## Assets

| ID | Asset | Why it matters |
|---|---|---|
| AS-1 | Founder GitHub account and the Claude GitHub App installation | Whoever controls them controls the repository, its history and future releases |
| AS-2 | `main` branch, `AGENTS.md`, ADRs, workflows | The source of truth for code and for agent instructions |
| AS-3 | Future release identities: signing identity, image namespace, package names (D001, D011) | Users trust artifacts by these names |
| AS-4 | Local generated credentials (database, object store, control plane) in git-ignored `*_FILE` secrets | Give full access to the local stack |
| AS-5 | Data in the stack: synthetic demo data by default; whatever a user loads with bring-your-own-data | A user may load private data despite the warning |
| AS-6 | Metric definitions, ontology and lineage | Wrong or tampered semantics mislead decisions |
| AS-7 | Preview secrets: Cloudflare API token and account ID in the GitHub environment `preview` (from W6) | Allow deploying content behind the founder's Access domain |
| AS-8 | Future cloud and IaC state (OpenTofu) | Holds infrastructure secrets; specification only in v0.1.0 |
| AS-9 | The founder's time and reputation | A public portfolio; a flood of reports or a public incident is costly |

## Adversaries

| ID | Adversary | Capability in Phase P |
|---|---|---|
| AD-1 | Anonymous internet user | Opens issues and PRs from forks, writes comments, publishes web pages and packages |
| AD-2 | Malicious or compromised upstream | Ships a bad image, package, action, extension or ontology; changes a license |
| AD-3 | Local attacker | Another process or user on the same host as the Playground; a malicious web page in the founder's or a learner's browser (CSRF, DNS rebinding) |
| AD-4 | Prompt-injection author | Plants instructions in data, issues, PR text, upstream READMEs or tool results to steer an AI agent |
| AD-5 | Account thief | Phishes or steals the founder's GitHub, Google or Cloudflare credentials |
| AD-6 | Would-be maintainer | Builds trust over time to gain write access (xz-utils pattern) |

## Threats and controls

L = likelihood, I = impact, both for Phase P. Status: **In place** (evidence linked), **Planned** (week), **Founder** (human setting), **Accepted** (see "Accepted risks").

### R: Repository, CI and supply chain

| ID | Threat (STRIDE) | Source | L | I | Controls | Verification | Status |
|---|---|---|---|---|---|---|---|
| TM-R1 | Credential theft in CI: a workflow leaks a token or secret to logs or to untrusted code (I, E) | §4; E-33 | M | H | No secrets in PR workflows; `permissions: {}` default and per-job `contents: read`; checkout without persisted credentials; no `${{ github.event.* }}` in `run:`; no `pull_request_target`/`workflow_run`; no self-hosted runners | zizmor and actionlint in CI and pre-commit; W14 PR trust-boundary tests | In place for `ci.yml` ([baseline](repository-baseline.md)); W14 tests planned |
| TM-R2 | Compromised upstream package, image or action (T, E) | §4; C-18, C-19, C-21 | M | H | No third-party actions; images by digest; CI Python tools with `--require-hashes`; lockfiles; no runtime fetches (dbt packages, DuckDB extensions, ontology imports vendored or checksummed); Dependabot | Pinned-tools table and refresh procedure in the baseline; W4/W6/W8 offline tests; W14 dependency and container scans | In place for CI tools; product parts planned W2–W14 |
| TM-R3 | Malicious PR: code from a fork runs with privileges, or a change slips into `main` (T, E) | §4; B-9 | M | H | PRs from forks run without secrets and with a read-only token, after approval for external contributors; `main` ruleset: pull request and the required check before merging, no force-push or deletion; human merges every PR. `CODEOWNERS` covers `AGENTS.md`, `.github/`, `SECURITY.md` and ADRs, but code-owner review is off while solo (0 approvals) and turned on in Phase O | W14 PR trust-boundary tests; re-verify Week 1 controls in W14 | Ruleset: Founder (set 2026-12-10, [settings record](../progress/2026-12-10-repo-settings-record.md)); tests planned W14 |
| TM-R4 | Secret committed to the public repository (I) | E-32 | M | H | gitleaks on staged changes (pre-commit), on full history in CI; GitHub secret scanning and push protection | Planted fake key fails locally; full-history scan before the public switch found no leaks | In place ([baseline](repository-baseline.md)); push protection: Founder |
| TM-R5 | Dependency abandonment or relicensing of a core upstream (D for the project) | §4; A-4, C-16, C-17 | M | M | Upstream risk register and license watch in `GRAND_DESIGN.md` §2; adapters behind traits; replacement path per ADR; batched upgrades | W2 dependency/license inventory with license-watch field; license check at every upgrade | In place: inventory and offline check (#8); online license check staged (`license-watch.yml`) |
| TM-R6 | Dependabot or bot PRs used to slip in a malicious version (T) | C-19 | L | H | Bot PRs need the same review and checks; hashes verified at install | Review on each bot PR | In place (process) |

### A: Agents and project operations

| ID | Threat (STRIDE) | Source | L | I | Controls | Verification | Status |
|---|---|---|---|---|---|---|---|
| TM-A1 | Prompt injection against the project's own coding agents through issues, PR text, comments, upstream READMEs, web pages or tool output (T, E) | §4; B-9 | H | M | `AGENTS.md` trust rule: only reviewed `main` instructs; owner comments count only by login on the comment; everything else is data; escalation trigger when untrusted content asks to change instructions or scope | Agent session reports list what untrusted content asked; founder review of every PR | In place (`AGENTS.md`) |
| TM-A2 | A misled or faulty agent damages the repository: pushes to `main`, rewrites history, changes settings or workflows, publishes (T, E) | B-12 | M | H | Claude App limited to contents, issues and PRs (no workflows, administration or checks write); `main` ruleset; agent permission deny rules in `.claude/settings.json` (second line of defense); agents push only to `claude/*`, open draft PRs, never merge | App permissions recorded and the 2026-12-10 request for more declined ([baseline](repository-baseline.md)) | In place; ruleset: Founder; residual merge risk: TM-A9 |
| TM-A8 | Agent actions appear under the founder's login: PRs (and presumably comments) made through the Claude App show `Roan-NB1103`. Under the current owner-comment rule (login only), a comment left by an agent, including one planted by a prompt-injected run, could be taken as an owner instruction by a later run (S, E) | B-9 | M | H | Proposed rule: a comment is the owner's only if `user.login` is `Roan-NB1103` **and** `performed_via_github_app` is empty; anything made through the App is the agent's own output and is data. Until the rule is amended on `main`, agents apply this stricter reading (it only narrows what they act on) | Verified 2026-12-10: PRs #1 and #5, created through the App, show `Roan-NB1103` with `performed_via_github_app.slug = claude`. Not yet verified for issue comments, review comments and reviews (none exist yet): check on the first of each | Gap: `AGENTS.md` amendment needs the founder |
| TM-A9 | An agent merges its own PR: the App's `contents: write` acts as the founder, and the ruleset requires 0 approvals while solo, so a PR with green checks is technically mergeable through the API (T, E) | B-12 | L | H | `AGENTS.md` rule 11 (agents never merge); `.claude/settings.json` deny rules for merge commands (second line of defense, not a boundary); PRs are drafts; founder review | Not testable without performing the action; never attempted | Accepted (see below) |
| TM-A3 | Agent-written code introduces a vulnerability that passes review (T) | B-10, B-11 | M | M | Small PRs with stated acceptance tests and negative tests; CI checks; human review; DCO exemption only for owner-supervised work | Each PR's evidence section | In place (process) |
| TM-A4 | Agent leaks private context (founder email, private decisions) into public commits, PR text or external requests (I) | F-37 | L | M | Rule: no personal details in outputs or external requests; business decisions tracked privately; noreply author emails; what is never published is listed in `SECURITY.md` ("What this repository publishes, and what it does not") | Full-history author check before the public switch | In place |
| TM-A5 | Maintainer account takeover: phishing of GitHub, Google or Cloudflare accounts (S, E) | §4; E-34 | L | H | Phishing-resistant 2FA (passkey/security key); no long-lived classic PATs; recovery codes offline; App limited to this repository | Founder checklist part A | Founder |
| TM-A6 | Malicious-maintainer onboarding (S, E) | §4; B-14 | L | H | Phase P: no write access for anyone else; Phase O staged onboarding (`GRAND_DESIGN.md` §8) | Phase O trigger review (W16) | In place (Phase P rule) |
| TM-A7 | Flood of low-quality generated issues, PRs or vulnerability reports exhausts the maintainer (D) | B-11 | M | L | Evidence requirement in PR template and `CONTRIBUTING.md`; reproduction requirement in `SECURITY.md`; no SLA | Static: requirements present in those files | In place |

### C: Local runtime (Playground)

| ID | Threat (STRIDE) | Source | L | I | Controls | Verification | Status |
|---|---|---|---|---|---|---|---|
| TM-C1 | Exposed API or admin UI: a service published on `0.0.0.0` bypasses the host firewall; unauthenticated Dagster webserver or object-store console reachable from the network (S, I, E) | §4; D-22, D-23 | H without control | H | Every published port bound to `127.0.0.1`; consoles loopback-only, object-store console off; demo auth refuses to start on a non-loopback binding; Open Ontologies publishes no port | `doctor` fails on a deliberately exposed port (W2); W10 demo-mode refusal test | In place for the Playground: `doctor` fails on a port published on all interfaces ([#11](https://github.com/Roan-NB1103/morrow-glow/pull/11), end-to-end test); demo-mode refusal planned W10 |
| TM-C2 | Default credentials: a service falls back to an upstream default (RustFS does) (S, E) | §4; D-23 | H without control | H | Credentials generated before first start into a git-ignored 0600 file (`deployments/compose/scripts/init-secrets.sh` today; `init` later); services read `*_FILE`; Compose uses `${VAR:?}` so a missing secret fails start-up | `doctor` rejects the well-known RustFS credential and a PostgreSQL that accepts connections without a password (W2); RustFS fallback documented in ADR-0002 | In place for PostgreSQL and RustFS ([#7](https://github.com/Roan-NB1103/morrow-glow/pull/7), [#11](https://github.com/Roan-NB1103/morrow-glow/pull/11)); each new service is added to `doctor` |
| TM-C3 | Browser-based attacks on loopback services: CSRF or DNS rebinding from a malicious web page; other local users or processes calling the API (S, T, I) | AD-3; §4 | M | M | Loopback is not authentication: demo auth with a generated per-install secret (see D007 below); `Origin` and `Host` checks; SameSite cookies; no state change on simple requests | W10 tests: foreign `Origin`, rebinding `Host`, missing token are refused | Planned W10 |
| TM-C4 | Upstream telemetry sends usage or metadata outside the host, breaking the offline promise (I) | D-29 | M | L | Telemetry disabled per component by configuration; switch recorded per pinned version; outbound lookups without a switch listed and blocked by network isolation where possible | W2 telemetry-off inventory with measured egress; W12 offline rehearsal | RustFS update check off in the Playground (#7); inventory and measurements (#9) (Polaris looks up `metadata.google.internal` with no switch); offline rehearsal planned W12 |
| TM-C5 | Container escape or lateral movement from a compromised service (E) | §4 runtime controls | L | H | Non-root containers, read-only root FS where feasible, dropped capabilities, per-service networks and credentials | W14 container hardening | Planned W14 |
| TM-C6 | Resource exhaustion of the host by runaway queries or reasoning (D) | D-27 | M | L | Time and memory limits on query and reasoning processes; bounded results | W4 sandbox limits; W8 reasoning limits | Planned W4, W8 |
| TM-C7 | Secrets leak through container metadata or logs: credentials passed as plain environment variables show in `docker inspect`; an upstream prints a generated secret at start-up (Apache Polaris prints a root principal secret when no bootstrap credentials are given) (I) | W2 findings (#9, #12) | M | H | Credentials only as mounted secret files (`*_FILE`) where the upstream supports them; where it does not, the variable is set from a secret file by an entrypoint wrapper and documented; bootstrap credentials always supplied so nothing is generated and printed; logs scanned for the generated values in tests | `doctor` flags credentials in plain environment variables (PostgreSQL, RustFS today); W3 Polaris smoke test fails if a generated secret appears in `docker inspect` or the logs | In place for PostgreSQL and RustFS (#11) and Polaris (#16); the writer and reader principal secrets of the catalog bootstrap are in the same smoke-test leak check, and the bootstrap job drops the Polaris responses that repeat a secret ([progress](../progress/2026-12-11-catalog-bootstrap.md)) |
| TM-C8 | Data loss on a single device: ransomware, theft, disk failure or a mistaken `reset.sh --yes` destroys the Playground's state. All state is in two Docker volumes on one device: catalog and objects today; registry IDs from W10, which cannot be minted again (ADR-0007); the user's own data from W13 (D, T) | Founder review 2026-12-11 | M | L today (synthetic, reproducible data); H once registry IDs or user data exist | Definitions kept as files in git and pushed to a remote; encrypted `backup`/`restore` of PostgreSQL and RustFS to a target the user chooses off the device, with at least one copy the device cannot overwrite; the backup key kept apart from the device; `reset.sh` is a dry run unless `--yes` | CI restore test: backup, reset, restore, then the same table metadata and the same resource IDs | **Gap:** no backup exists (README "Known limitations"); design in [ADR-0010](../adr/0010-backup-and-restore.md), direction approved 2026-12-11, planned for M2 (W7); reset dry run in place |
| TM-C9 | Compromised user device: malware or an intruder with the user's login reads the secrets file, calls the loopback ports, controls Docker (equivalent to root) and reads or encrypts the volumes. Binding to `127.0.0.1` does not help against an attacker on the device (S, T, I, D, E) | Founder review 2026-12-11 | M | H | Mostly outside the project's control. Secrets file `0600` in a `0700` directory; host guidance (full-disk encryption, OS updates, membership of the `docker` group treated as administrator rights); backups off the device (TM-C8); for business use, a central deployment with sign-in through an external identity provider (D007), so that data does not live on users' devices | Review of the host guidance; a smoke-test check of the host file modes (to add: today the smoke test checks the modes inside the containers only) | Partly: `init-secrets.sh` sets the modes (`umask 077`, `chmod 600`); host guidance in ADR-0010, planned for the Compose README in M2; central deployment: Team mode, a v1.0.0 must (ADR-0011) |
| TM-C10 | Code execution through edited pipeline definitions: a change to a dbt model, macro, Dagster definition or dlt source runs code when it is checked or run; a malicious or careless edit reads secrets, writes data or reaches the network from the worker (T, I, E) | Founder request 2026-12-11 (GUI editing) | M | H | Definitions are files in git and every change set has an author; machine checks run in an isolated worker without credentials or network, with time and memory limits; secrets by reference only and a secret scan on every change set; two-person approval in Team mode, or audited elevation; code marked as code in the diff, and an organization can make it read-only in the GUI | ADR-0012 validation plan: check script fixtures (M2); worker isolation test when the control plane runs the checks | Planned: [ADR-0012](../adr/0012-gui-editable-pipeline-definitions.md) (direction approved 2026-12-11); check script in M2 |

### D: Data, query and semantic layers

| ID | Threat (STRIDE) | Source | L | I | Controls | Verification | Status |
|---|---|---|---|---|---|---|---|
| TM-D1 | Poisoned dataset or SQL: a query or data value makes DuckDB read local files, fetch URLs, attach databases or load extensions (I, E) | §4; D-24 | H without control | H | DuckDB is not a security boundary: per-query sandbox with external access off, configuration locked, allowed paths restricted, extension auto-install/load off, only pre-fetched checksummed extensions; read-only parameterized SQL; time/row limits | W4: sandboxed query cannot read `/etc/passwd` or fetch a URL | Measured in a spike ([progress](../progress/2026-12-11-duckdb-sandbox.md)): with the settings above, a DuckDB 2.0.1 session on the internal network reads the catalog table as `mg_reader` and is refused local files, other URLs, the management API, extension loading and configuration changes. Open: the catalog's REST prefix must be allowed; the session holds the RustFS root key, so it can write objects under the catalog's prefix (needs a read-only storage identity, TM-E6); query generation, time/row limits and the product's DuckDB process are W10 |
| TM-D2 | SSRF through connectors: a dlt source URL reaches cloud metadata (169.254.169.254) or private ranges (I, E) | §4; D-30 | M | H | Connector endpoint allowlist; link-local and private ranges denied unless configured | W10 SSRF allowlist tests | Planned W10 |
| TM-D3 | SSRF and XXE through ontology imports: untrusted RDF/OWL with external entities, `owl:imports` or SPARQL `SERVICE` (I, D) | §4; D-27 | M | M | External entities off; `owl:imports` and `SERVICE` disabled or allowlisted; time/size limits on parsing, reasoning, SHACL | W8 fixtures for each case | Planned W8 |
| TM-D4 | Running third-party code: a dbt project (Jinja, macros, Python models), Dagster code location or dlt pipeline is code (E) | D-28 | M | H | Code-execution trust model documented; Z3 has only its job's credentials and no MCP reach; bring-your-own-data starter warns | W13 starter warning; review of Z3 credentials in W7 | Planned W7, W13 |
| TM-D5 | Tampered or conflicting semantics: a second editable metric definition, hand-authored lineage shown as run truth, or agent writes to the ontology (T, R) | ADR-0001; D-26 | M | M | MetricFlow is the single metric authority; lineage from real runs only; ontology writes via plan/apply with human approval; Open Ontologies write tools not exposed to agents | W7 lineage from real runs; W8 contract tests and no write tool; W9 golden metric reconciliation | Planned W7–W9 |
| TM-D6 | Real personal data loaded into a demo-grade stack, or demo data with unclear provenance or license shipped with the project (I) | D-31; C-20 | M | M | Self-generated synthetic data from a seeded generator, labeled synthetic, with its own data license (D005: CC0-1.0, confirmed 2026-12-11); warnings in README and the bring-your-own-data starter; no auth beyond loopback in Playground | W5 generator: same seed gives the same data, license file present; W13 starter warning | Generator in `demo/generator/` (W5): 37 unit tests check identical output across Python 3.11–3.14, the synthetic label and the license in every output, and `example.com` e-mail addresses. Data license confirmed (D005, 2026-12-11). Planned: W13 starter warning |
| TM-D7 | Catalog credential vending: the Iceberg REST catalog hands short-lived storage credentials to any client that can call it, so whoever reaches Polaris reaches the object store (I, E) | W3 roadmap; W2 spike (#12) | M | H | Vending off in the Playground (`stsUnavailable`; clients send an empty `X-Iceberg-Access-Delegation` header) or scoped per table; Polaris reachable only from the internal network and the control plane; catalog principals with least privilege | W3: a client without storage credentials cannot read table data through the catalog; Polaris port not published beyond loopback | In place in the Playground ([progress](../progress/2026-12-11-catalog-bootstrap.md)): catalog `playground` with `stsUnavailable`; a table load returns no storage credentials and a load that requests vended credentials is refused (400); clients use `mg_writer`/`mg_reader` (catalog-level grants, no drop, no grant management; measured with the smoke test); the bootstrap job stops if vending is switched on or a grant is added (drift); Polaris has no published port. Open: a create that requests vending answers 400 but still creates the table; Polaris and the bootstrap job hold the RustFS root key (TM-E6) |

### E: API and MCP

| ID | Threat (STRIDE) | Source | L | I | Controls | Verification | Status |
|---|---|---|---|---|---|---|---|
| TM-E1 | MCP prompt injection and tool misuse: text in data or tool results makes an agent call tools it should not or mutate state (T, E) | §4; D-25 | H | M | Read-only default; explicit tool allowlist; authorization per call; human confirmation for any change; tool results labeled as untrusted data | W11 MCP cannot mutate; audit entries for every call | Planned W11 |
| TM-E2 | Data exfiltration through MCP even when read-only: private data + untrusted text + outbound channel (I) | §4; D-25 | M | H | Free-text columns and descriptions excluded by default; classification labels drop restricted columns; bounded rows and bytes; audit; no outbound tools in the gateway | W11 exfiltration fixture: records with injection text do not return restricted columns, exceed bounds or reach a non-allowlisted tool | Planned W11 |
| TM-E3 | Cross-tenant data leaks: one user or agent reads another's data through shared caches, registry rows or query sessions (I) | §4 | L in Phase P (single user) | H later | Authorization on every API and MCP call in the control plane; per-query DuckDB process; no shared result caches across principals; multi-tenancy not claimed for v0.1.0 | W10 authorization tests per endpoint | Planned W10; multi-tenant: not supported |
| TM-E4 | Remote MCP or API token misuse: token passthrough to upstreams, wrong audience, confused deputy (S, E) | §4 | L in Phase P | H | Remote MCP follows the MCP authorization specification; tokens validated for audience; never passed through to upstream services; upstream credentials held only by the control plane | W11 tests when remote MCP is enabled; loopback-only in v0.1.0 | Planned W11 |
| TM-E5 | Missing audit: actions cannot be traced to a principal (R) | §4 | M | M | Audit log in the control plane for every API and MCP call, without secrets or result data | W11 audit entries checked in tests | Planned W11 |
| TM-E6 | Control-plane credential concentration: one compromised control plane reaches every service (E) | D-30 | L | H | Per-service generated credentials with least privilege; read-only credentials for query paths; secrets via files, never environment dumps or logs | W10 review of service credentials; `smoke-test.sh`: the read-only storage user cannot write, delete, list, read another bucket or administer users | Partly: a read-only storage user of the bucket `warehouse` exists for query services (2026-12-30); a key per environment and per writer is planned |
| TM-E7 | Misuse or theft of administrator elevation: an administrator, or someone holding their session, approves their own change to bypass the two-person rule (S, R, E) | Founder request 2026-12-11 (sudo-like elevation) | L | H | Elevation needs a fresh sign-in at the identity provider (`max_age=0`, `prompt=login`, `auth_time` checked, same `(iss, sub)`), optionally multi-factor authentication shown by `acr`/`amr`; 15-minute lifetime bound to one session; `POST` with CSRF protection; a written reason per self-approval; never for API tokens, non-interactive CLI, services, MCP or agents; protected targets always need two people; audit, notification of other administrators and one-click revert | ADR-0012 validation plan: change-set API tests with the mock identity provider | Planned: [ADR-0012](../adr/0012-gui-editable-pipeline-definitions.md) (direction approved 2026-12-11); with Team mode, after v0.1.0 |

### P: Preview environment (ADR-0004)

| ID | Threat (STRIDE) | Source | L | I | Controls | Verification | Status |
|---|---|---|---|---|---|---|---|
| TM-P1 | Preview reachable without sign-in: Pages previews are public by default; `<project>.pages.dev` is not covered by the preview access policy (I) | ADR-0004 | H without control | M | Access policy on previews and on `<project>.pages.dev`; allow only the founder's account; synthetic data only | ADR-0004 stage 1 test: anonymous request and another Google account refused for branch alias and `<project>.pages.dev` | Planned W6; setup: Founder |
| TM-P2 | Preview deploy token stolen by branch code (I, E) | ADR-0004 | M | M | Build job runs branch code without secrets; deploy job runs no repository code; token scoped to Pages Edit for one account; environment restricted to founder and `claude/*` branches; never for forks | zizmor; review of the staged workflow (W6) | Planned W6 |
| TM-P3 | Malicious preview content: a compromised agent branch deploys a page that phishes the founder behind the trusted Access domain (S) | TM-A1 | L | M | Previews are built only from this repository's branches; the founder reviews the PR before trusting a preview; previews contain no forms that collect credentials | Review of each preview PR | Accepted (see below) |
| TM-P4 | Stage 2 VM exposed to the internet (S, E) | ADR-0004 | M | H | Services loopback-only on the VM; access only through an authenticated tunnel; no inbound ports; containers cannot reach the cloud metadata server and the VM's service account has no scopes (Polaris looks up `metadata.google.internal` at start, #9); spending approval first | Stage 2 external port scan; metadata server unreachable from containers | Planned W7, after spending approval |

### G: Release and future exposure (Week 14+)

| ID | Threat (STRIDE) | Source | L | I | Controls | Verification | Status |
|---|---|---|---|---|---|---|---|
| TM-G1 | Stolen release-signing credentials or forged artifacts (S, T) | §4 | L | H | Keyless Sigstore signing through GitHub OIDC; separate test/build/sign/publish identities; protected release environment with human approval; verify digest and provenance identity, not signature presence | W14 release-chain checks; W16 published verification command | Planned W14–W16; D008, D011 open |
| TM-G2 | State-file leakage: OpenTofu state with secrets exposed (I) | §4 | L in v0.1.0 | H | Remote state encrypted with access control, locking, backup and an isolated apply identity; plans and dry-runs only until the founder approves deployment | W14 IaC scans | Planned (cloud profiles are specification only) |
| TM-G3 | Name squatting or confusion: someone registers the project name, domain, package or image names first (S) | A-5, A-6 | M | M | D001 reservation before the first tag; D011 owner decision before signing; a name is registered before it is committed as a real value (`SECURITY.md`, "Names"), because the planned names (`morrow-glow`, `morrow-glow.pages.dev` in `config/domains.toml`) are already public | W2 namespace research (reservation is human) | Brief in ADR-0005 (#13, on `main`, Proposed); reservation: Founder |
| TM-G4 | Public exposure of a Developer profile without TLS and real auth (S, I) | §3–§4 | M | H | Exposed mode requires TLS, OIDC, CSRF/session controls, RBAC and audit; demo auth refuses non-loopback bindings | W10 refusal test | Planned W10 |

## D007: authentication approach

The founder decided D007 on 2026-12-11 (see the end of this section and [ADR-0011](../adr/0011-authentication-delegation.md)). The decision log (`docs/decisions.md`) still shows it as open until the founder updates it. The options below are the analysis behind the decision. Constraint already decided: demo auth refuses non-loopback bindings.

**Loopback Playground.** Loopback alone is not authentication (TM-C3): any local process or user can call `127.0.0.1`, and a web page in the browser can send requests to it.

| Option | Protects against | Cost | Note |
|---|---|---|---|
| L1. No app auth, loopback only | Network attackers | None | Fails TM-C3 |
| L2. Generated per-install secret (from `init`, 0600 file), exchanged for an HttpOnly, SameSite=Strict session cookie; `Origin`/`Host` checks; CLI and MCP send it as a bearer token | Network attackers, CSRF, DNS rebinding, other local users without file access | Low | **Recommended** |
| L3. Local username and password store | Same as L2 | Medium: password storage, reset, lockout | Adds code that exposed mode replaces anyway |

**Exposed (Developer profile and later).**

| Option | Note |
|---|---|
| E1. OIDC only (authorization code with PKCE) against an external identity provider; TLS required; RBAC in the control plane; remote MCP per the MCP authorization specification | **Recommended**: no password store in the project; matches `GRAND_DESIGN.md` §3 |
| E2. Built-in user database | Not recommended: credential storage and account recovery become the project's responsibility |
| E3. Reverse proxy with header-based identity | Only behind a trusted proxy; easy to spoof if the service is reachable directly; documented as Custom profile at most |

Recommended decision for the founder: **L2 for the Playground, E1 for any exposed profile; v0.1.0 supports only L2.** Latest point to decide: before the W10 auth boundary deliverable.

**Founder decision of 2026-12-11:** sign-in through an external identity provider (E1, "Team mode") is a must requirement for v1.0.0 and is not required for v0.1.0. The design of Team mode is in [ADR-0011](../adr/0011-authentication-delegation.md), accepted on 2026-12-11 (#29). It also makes TLS, role-based authorization, per-person audit and its validation plan v1.0.0 requirements. Amended 2026-12-29 (ADR-0023) and 2027-01-01 (ADR-0027, proposed): these are requirements of any installation that several people use or that is reachable from outside the computer, planned after the Full profile; v1.0 is the Light playground in Local mode (L2).

## Accepted risks (Phase P)

| Risk | Reason | Revisit |
|---|---|---|
| Session links in agent commit trailers (B-13) | Links are private to the founder | Phase O |
| TM-P3 malicious preview content from a compromised agent branch | Founder-only audience, synthetic data, PR review first; full isolation would need a separate domain per branch | When previews are shared with anyone else |
| TM-A9 agent could technically merge through the API | Requiring an approval would block every PR, because agent PRs are authored as the founder and authors cannot approve their own PRs; whether a ruleset can restrict App-made merges without that side effect is not verified | Phase O (second reviewer), or earlier if a verified ruleset option exists |
| No guaranteed fix time for vulnerabilities | One maintainer, best effort; stated in `SECURITY.md` | Phase O |
| Multi-tenant isolation not provided | v0.1.0 is single-user by design; not claimed | Before any multi-user profile |

## Review triggers

Revisit this document, and add an ADR where a boundary changes, when:

- a milestone gate is reached (the agent checks each "Planned" row of that milestone against its test);
- a new component, connector, network path or exposed port is added;
- an upstream changes license, ownership or security posture (license watch);
- a control here fails its verification, or a boundary must be relaxed (escalation trigger in `AGENTS.md`);
- the project moves from Phase P to Phase O, or anyone else gets write access;
- a security report or incident arrives.
