# Requirements ledger: environments (ADR-0021)

Founder decision in the agent session on 2026-12-29: before the rest of the environments milestone (E2b to E6), its acceptance criteria are numbered, each says where to stop the system and what to observe, and each number names the tests that check it. This file is that ledger. It adds no design: every line restates a decision of [ADR-0021](../adr/0021-environments-dev-staging-prod.md) or an approval recorded there, with its decision number.

How it is used:

- A PR of this milestone names, in its description, the numbers it satisfies, and its tests carry the number in their name or message (`ENV-03`, for example).
- When a number is satisfied, its line gets the test's path and name, and **State** becomes `passes`. A changed behaviour says `changed` with the reason; the founder approves the ledger with the PR.
- A requirement nobody has written does not exist: usability belongs here too (`APP-`).
- Today's behaviour is pinned to `main` at [`6c6eb93`](https://github.com/Roan-NB1103/morrow-glow/tree/6c6eb93f4464f5867b6433e8dea2e5db79c4f289); links below point into that commit.

State: `passes` (a test checks it on `main`), `planned` (no test yet), `partial` (a test checks part of it; the rest is said).

## Catalogs, principals and storage (decisions 1, 2; TM-E6)

| ID | Requirement | Stop and observe | Test | State |
|---|---|---|---|---|
| ENV-01 | Three catalogs `dev`, `staging`, `prod` in one Polaris, each on its own bucket `warehouse-<env>`, credential vending off (1) | after `up`: list the catalogs and their storage locations | [`smoke-test.sh` L352](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/deployments/compose/scripts/smoke-test.sh#L352) "catalogs dev, staging and prod…" | passes |
| ENV-02 | Each environment's writer and reader reach their own catalog (2) | load a table as `<env>_reader`, create a namespace as `<env>_writer` | [`smoke-test.sh` L375](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/deployments/compose/scripts/smoke-test.sh#L375) | passes |
| ENV-03 | No principal can list, read or write another environment's catalog (2; ADR validation 1) | every principal against every other catalog, `playground` included | [`smoke-test.sh` L376](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/deployments/compose/scripts/smoke-test.sh#L376) "refused on the other three catalogs" | passes |
| ENV-04 | The pipeline containers of an environment hold only that environment's catalog secrets (2) | inside a staging run container: `/run/secrets` lists only `staging_*` and the Dagster database secret | — | planned (E2b part 4) |
| ENV-05 | Storage separates the environments: each environment's identity reaches only its own bucket (TM-E6) | a `dev` storage key asked for an object in `warehouse-prod` is refused | — | planned (TM-E6; until then a known limitation, one root key) |

## Runs and their containers (decisions 5, 16)

| ID | Requirement | Stop and observe | Test | State |
|---|---|---|---|---|
| RUN-01 | Each environment has its own job definitions bound to its catalog, and its own run history (5) | start a run in `staging`; it writes only to `staging`; the run list of `prod` does not show it | — | planned (E2b part 4) |
| RUN-02 | A staging or prod run starts a new container of the pipeline image, removed when the run ends (16) | during the run: one container with the run label; after it: none | — | planned (E2b part 4) |
| RUN-03 | A run request for the same idempotency key starts one run, also across a Control Plane restart (16; A4) | send the request twice, restarting the Control Plane between them: one run | partial: key as a run tag in [`runs.rs`](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/crates/control-plane/src/runs.rs#L9); the restart case is not tested | partial |
| RUN-04 | A run launch interrupted at any point is reconciled, never doubled (16) | stop the daemon (a) after the run is queued, (b) after the gate allowed the create and before the start, (c) after the start and before the run is recorded as started; after a restart: one container, one run, its state correct | — | planned (E2b part 4) |
| RUN-05 | Run containers keep nothing on writable volumes: instance storage (runs, event logs, schedules) in PostgreSQL, database and role `dagster` (16, approved 2026-12-29) | after a run: `pg_dump` of `dagster` holds `runs` and `event_logs`; no SQLite file is written | [`integration.sh` L545](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/demo/dagster/tests/integration.sh#L545) | passes (instance storage); run logs see RUN-06 |
| RUN-06 | Run logs (compute logs) and dbt and dlt artifacts go to one RustFS bucket per environment (approved 2026-12-29, option A) | after a run in `staging`: its logs and `run_results.json` are in the staging bucket only; no `dbt-runs`, `dlt-runs` or `dagster-data` volume exists | — | planned (E2b part 2) |
| RUN-07 | The Control Plane reads a run's logs and artifacts from its environment's bucket, never another's (8, 16) | ask `/api/v1/environments/prod/…` for a staging run's log: refused | — | planned (E2b part 2) |
| RUN-08 | The webserver and the daemon hold only the Dagster database secret; the code location no catalog secret of another environment (2, 16) | `ls /run/secrets` in each service | [`integration.sh` L165](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/demo/dagster/tests/integration.sh#L165), [L173](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/demo/dagster/tests/integration.sh#L173) | partial: one environment today |

## Docker API filter (decision 16, approved 2026-12-29)

| ID | Requirement | Stop and observe | Test | State |
|---|---|---|---|---|
| GATE-01 | The launchers reach Docker only through the filter; no service mounts the Docker socket itself | inspect every container's mounts | — | planned (E2b part 3) |
| GATE-02 | Every call the launchers need is allowed | replay the recorded docker-py calls | [`tests/rules.rs` L40](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/crates/docker-gate/tests/rules.rs#L40) | passes |
| GATE-03 | Calls the launchers do not need, image pulls and exec are refused, and a refused request creates nothing | send each; count containers before and after | [`tests/rules.rs` L54](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/crates/docker-gate/tests/rules.rs#L54); [`check.py` L79, L97, L99](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/crates/docker-gate/tests/docker/check.py#L79) | passes |
| GATE-04 | A create with a host mount, another environment's volume, network or secrets is refused | the cases of the test | [`tests/rules.rs` L100](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/crates/docker-gate/tests/rules.rs#L100) | passes |
| GATE-05 | Privilege, added capabilities, host namespaces and other escapes are refused | the cases of the test | [`tests/rules.rs` L133](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/crates/docker-gate/tests/rules.rs#L133) | passes |
| GATE-06 | Execution inside a run container is confined: read-only root, non-root user, no new privileges, noexec tmpfs | inspect and probe a created container | [`tests/rules.rs` L174](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/crates/docker-gate/tests/rules.rs#L174) | passes; known limit: a volume created with `o=bind,noexec` stays executable (measured) |
| GATE-07 | Calls on a container the filter did not create are refused | inspect, stop, remove an outside container | [`check.py` L106](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/crates/docker-gate/tests/docker/check.py#L106) | passes |
| GATE-08 | A restart of the filter loses no ownership: containers it created stay manageable, outside ones stay refused | restart the filter between a create and its stop | — | planned (E2b part 3) |

## Dev editing sessions (decision 16)

| ID | Requirement | Stop and observe | Test | State |
|---|---|---|---|---|
| SES-01 | Opening a pipeline editor in dev starts one code location container for it, holding only dev's secrets | open the editor; inspect the container's secrets | — | planned (E2c) |
| SES-02 | One session per user, browser and pipeline: a second tab reaches the same container, draft and run | open two tabs of one browser: one container | — | planned (E2c) |
| SES-03 | Concurrent starts for one key make one container | start the same key ten times at once | — | planned (E2c) |
| SES-04 | An edit carries the draft version it was made on; a stale one is refused | edit in tab A, then save in tab B on the old version: refused | — | planned (E2c) |
| SES-05 | A run request for a draft version already running returns that run, whichever browser asked | request a run from two browsers of one user | — | planned (E2c) |
| SES-06 | The lease outlasts a minute without renewal and then lapses; the session stops when it lapses or after the idle limit | with an injected clock: renew at 0 s, then nothing; alive at 60 s, stopped after the lease; no test waits in real time | — | planned (E2c) |
| SES-07 | One tab per browser holds the Web Lock and renews; when it closes, another tab takes over without a second container | close the holding tab: the lease continues from another tab | — | planned (E2c) |
| SES-08 | A session start interrupted at any point is reconciled | stop the starter after the gate allowed the create, before the session is recorded: after a restart one container, recorded once | — | planned (E2c) |

## Application (decisions 7 to 15, 17)

| ID | Requirement | Stop and observe | Test | State |
|---|---|---|---|---|
| APP-01 | Sign-in is unchanged; the session never carries the environment (7) | after sign-in, the session cookie's data holds no environment | — | planned (E4) |
| APP-02 | Every API call except `health` and `openapi.json` names the environment; without one or with an unknown one: `400`, never a default (8; validation 2) | `/api/v1/runs` and `/api/v1/environments/test/runs` | — | planned (E4) |
| APP-03 | Every web URL names the environment; a copied link opens the same environment (8) | open `/env/staging/catalog` in a new browser | — | planned (E5) |
| APP-04 | Two tabs on dev and prod: each acts only in its own environment (8; validation 3) | end-to-end test with both tabs | — | planned (E5) |
| APP-05 | After sign-in the user lands on the environment home, never inside `prod` by itself (9) | fresh sign-in; sign-in after visiting prod | — | planned (E5) |
| APP-06 | Every page shows the environment by name, not only by colour: the top bar, the tab title `[PROD] …`, the favicon; in prod every action button repeats the name (10) | every page in each environment; an accessibility check | — | planned (E5) |
| APP-07 | Editing screens do not exist under `/env/staging` and `/env/prod`: `404` (11; validation 2) | request each editing route there | — | planned (E5) |
| APP-08 | The UI allows only the actions of the table in decision 11, per environment | each action in each environment | — | planned (E5) |
| APP-09 | A run, a cancel or an approval in prod asks the user to type `prod`; dev never asks (12) | each action in prod and in dev | — | planned (E6) |
| APP-10 | Switching environments keeps the page, or opens the target's home where the page does not exist; unsaved drafts stay in their change set (13) | switch from an editing screen in dev to prod | — | planned (E5) |
| APP-11 | Every audit record names the environment, the user, the action and its result (14) | start and cancel a run in each environment; read the records | partial: runs write one JSON audit line ([`runs.rs` L16](https://github.com/Roan-NB1103/morrow-glow/blob/6c6eb93f4464f5867b6433e8dea2e5db79c4f289/crates/control-plane/src/runs.rs#L16)) without an environment | partial |
| APP-12 | Leaving an editing screen with unsaved edits asks first: the browser's own prompt on close, `Ctrl+W` or reload; the application's dialog on an in-app navigation (17) | edit, then each way of leaving; no prompt without unsaved edits | — | planned (the first editing screen) |

## Data and promotion (decisions 3, 4, 6; migration)

| ID | Requirement | Stop and observe | Test | State |
|---|---|---|---|---|
| PRO-01 | Data is never copied from a higher environment to a lower one; each ingests from the source (3) | after a dev build: no table in `dev` was read from `staging` or `prod` (run records) | — | planned (A3) |
| PRO-02 | Development builds write only to the change set's namespaces in `dev`, building from `dev` data, no `--defer` (4) | a dev build's writes, from the run records | — | planned (A3) |
| PRO-03 | Apply runs a full build with every test in `staging`; prod is promoted only when staging is green, in Local mode too (4) | a change set with a failing test stops before prod | — | planned (A3) |
| PRO-04 | The change set keeps who did what and when, every draft, the applied diff, each build's results, the staging build, the promotion and the first production run (6; validation 4) | after a promotion: the History tab shows each step | — | planned (A3, Registry) |
| PRO-05 | Change-set namespaces are dropped after promotion or discard and after 7 days idle; stored failing rows after 30 days (6) | with an injected clock: day 6, day 8, day 31 | — | planned (A3) |
| PRO-06 | The demo moves to `prod`: the first run after the upgrade reloads `prod`, and `playground` and `mg_writer`/`mg_reader` are dropped only after that run is green (migration) | upgrade an installation with `playground` data; stop after the reload fails: `playground` still exists | — | planned (E2d, E3) |

## Not done, by decision

- No operation answers success when it was not done; an unsupported one is refused with a structured error.
- No environment is defaulted, guessed from the session or restored into `prod` by itself.
- No authentication, isolation or confinement is weakened to make a test or a launch pass (`AGENTS.md` §2).
- No data moves down from `prod` or `staging`.
