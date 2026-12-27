# ADR-0018: Where people operate the platform: the web UI, the `morrow-glow` CLI, and developer scripts

- Status: Proposed (2026-12-24). The direction is the founder's request of 2026-12-24 in the agent session; the run log screens (decision 4) were approved there on the same day; the rest is proposed for the founder's review in this record's PR
- Date: 2026-12-24
- Deciders: founder
- Related: ADR-0001 (the Control Plane is the product boundary), ADR-0012 (pipeline definitions edited in the GUI), ADR-0017 (the web application), `GRAND_DESIGN.md` section 3 (the proposed CLI contract), roadmap re-plan of 2026-12-24 (A1 to A5)

## Context

Every operation of the demo today is a shell script: `deployments/compose/scripts/*.sh` start, check, reset, back up and restore the stack; `demo/*/scripts/*.sh` load data, build dbt, launch Dagster runs and export run records. They were written to develop and test the platform, and the READMEs tell readers to run them.

On 2026-12-24 the founder pointed out that this cannot be how other people use the product:

- the design already plans one command, `morrow-glow` (`GRAND_DESIGN.md` section 3; `apps/cli` ships `doctor` and `extract`), so utilities belong in its command tree, not in scripts named by path;
- even that command is for administrators; everyone else operates the platform through the web UI, where an action (a button, a schedule, an event) starts a defined workflow, or, if a terminal is wanted at all, through a permission-checked terminal in the web app;
- people who start a workflow from the UI want to see its log, live and afterwards.

Managed data platforms work this way: Databricks Jobs, dbt Cloud and Dagster+ start runs from the UI, a schedule or an API call, show each run's log live and in its run history, and offer a CLI for administrators and automation on the same API. None of them asks users to run scripts from a source checkout.

## Decision

1. **Three entry points over one API.** Every operation that changes the platform goes through the Control Plane's versioned REST API, which checks the caller, writes the audit record and refuses what policy forbids (ADR-0001).
   - **Web UI** (ADR-0017), for everyone: buttons and forms (Run now, Cancel, later dbt and dlt edits through the GUI of ADR-0012), schedules and events. A button starts a named workflow; it never runs a command line.
   - **`morrow-glow` CLI**, for administrators and automation. *Operational* commands call the Control Plane API with a token, exactly as the UI does (`morrow-glow pipelines run`, `morrow-glow runs list|cancel|export`, `morrow-glow warehouse rebuild`). *Host* commands manage the installation itself and need the host's Docker: `init`, `up`, `down`, `status`, `doctor`, `backup`, `restore`, `reset`.
   - **Shell scripts**, for developers of morrow-glow: building, locking packages, tests, spikes. READMEs list them under "For developers", never as the way to operate the product.
2. **Roles.** `viewer` reads every screen and every log; `operator` also starts and cancels runs; `admin` also changes definitions and runs the host commands. Until sign-in has roles (local demo: one token, ADR-0011), the one signed-in person is `admin`; the roles are enforced in the Control Plane once identities exist.
3. **No terminal in the web app.** A shell in the browser would put command execution behind a web session, a far larger attack surface than named workflows with fixed parameters; nothing in this record needs one. Reconsidered only with its own threat model and the founder's decision.
4. **Logs are screens for reading.** Each run has a page with its log: the orchestrator's events (steps, materializations, checks, failures with their cause) and the raw output of its steps (dlt's and dbt's own lines, stdout and stderr), in a terminal-style panel that follows new lines while the run is active and keeps the finished run's log for reading, searching and download. It is drawn as text only: colour sequences become styled text, every other control sequence is removed by the Control Plane, nothing in a line is run or linked. The panel is a React component of the web app; the founder approved this over Zed's GPUI on 2026-12-24 (GPUI is Apache-2.0, pre-1.0 and draws into a canvas through WebAssembly; Zed's terminal view is part of the GPL-licensed editor and cannot be reused).
5. **Where each script goes.** The scripts on `main` on 2026-12-24:

   | Today | Becomes | For |
   |---|---|---|
   | `deployments/compose/scripts/compose.sh`, `init-secrets.sh`, `install-packages.sh` and `install-runtime.sh` (under `demo/`) | `morrow-glow up`, `down`, `status`, `token` (done 2026-12-25, ADR-0019; the install scripts run inside the pipeline image's build); `morrow-glow init` | admin, host |
   | `health.sh`, `smoke-test.sh` | `morrow-glow doctor`, `morrow-glow demo verify` | admin, host |
   | `reset.sh`, `backup.sh`, `restore.sh` | `morrow-glow reset`, `backup`, `restore` | admin, host |
   | `demo/dagster/scripts/dagster.sh launch`, `maintain` | the daily schedules and the Pipelines screen's Run now; `morrow-glow pipelines run` | operator |
   | `demo/ingestion/scripts/export-runs.sh` | `morrow-glow runs export` | admin |
   | `demo/ingestion/scripts/ingest.sh sync` | removed from what users run: the pipeline loads Bronze, one run at a time through the orchestrator's queue (a manual load beside it could load the same batch twice) | developers only |
   | `demo/dbt/scripts/dbt.sh`, `docs.sh`, `rebuild.sh` | the dbt screens (A3); `morrow-glow warehouse rebuild` through the orchestrator's queue | operator, admin |
   | container entry points (`entry.sh`, `run.sh`, `bootstrap.sh`, `db-setup.sh`, `backup/lib.sh`) | unchanged: they run inside images, not by people | — |
   | `lock.sh`, `tools/*`, `spikes/*`, `.devcontainer/*`, every test | unchanged | developers |

## Consequences

- The READMEs lead with the UI and the schedules; scripts move under "For developers" (done for the A4 pages in this record's PR; the others as each moves).
- The CLI work is one roadmap item after A5 ("one CLI for administrators"): the host commands first (they wrap what the scripts do today and keep their tests), then the operational commands on the Control Plane API. Until it lands the scripts stay, labelled as developer tools. Amended 2026-12-25: `up`, `down`, `status` and `token` came first, before A3, with the packaging of ADR-0019 (founder, agent session).
- Starting work without the UI stays possible for administrators, but always through the same API, so the audit log and the queue see every run.
- A rule for contributors ("no new user-facing script; add a CLI command or a UI action") belongs in `AGENTS.md`, which only the founder changes; it is proposed in a separate PR.

## Validation

- A4: every run started from the UI, the schedule or the API shows its log live and afterwards (the Compose end-to-end test reads a real run's events and output, whole and from each cursor on, and a canceled run's log).
- After the CLI item: each row of the table above has its command, and the scripts it replaces are gone from every README's user sections.
