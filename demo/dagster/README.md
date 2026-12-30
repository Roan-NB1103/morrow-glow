# Dagster: the demo pipeline as assets

The demo's Dagster project (ADR-0012 layout: `demo/dagster/`). It runs the demo's pipeline as Dagster assets: one asset per Bronze table, loaded by the dlt ingestion ([`../ingestion/`](../ingestion/), `src/mg_dagster/bronze.py`), one asset per dbt model ([`../dbt/`](../dbt/)), and one asset check per dbt test (a test of a Bronze table is a check of that Bronze asset, `translation_settings.enable_source_tests_as_checks`; a SQL test that reads several tables names its asset in `meta.dagster.ref`, dagster-dbt's rule). The models, the tests and every dependency come from dbt's manifest through a Component, [`src/mg_dagster/defs/dbt/defs.yaml`](src/mg_dagster/defs/dbt/defs.yaml) (`dagster_dbt.DbtProjectComponent`); the Bronze assets take their table names from the ingestion's `bronze.toml` and their keys from dbt's source names, so the graph joins them without an edge written by hand (ADR-0012). The assets are in one group per layer: `bronze`, `silver` and `gold` (a model's group is its schema, `translation.group_name` in the Component). The webserver shows the asset graph with the runs, materializations and check results that actually happened.

**The pipelines.** Two jobs, each with a daily schedule that is on from the start:

| Job (name for people) | What a run does | Schedule |
|---|---|---|
| `retail_daily` (Retail daily load) | Loads the landing batches that are not in Bronze yet with dlt (`ingest.py sync`; a batch already loaded is skipped), builds Silver and Gold with `dbt build`, and runs every dbt test as an asset check. A run with no new batch loads nothing and rebuilds Silver and Gold unchanged. | every day at 06:00 (`MG_PIPELINE_SCHEDULE`) |
| `run_history_maintenance` (Run history maintenance) | Keeps the newest 50 dbt run directories (`MG_DBT_RUNS_KEEP`) in the `dbt-runs` volume and removes older ones. It reads no table and changes no data. | every day at 05:30 (`MG_MAINTENANCE_SCHEDULE`) |

Both schedules use `MG_SCHEDULE_TIMEZONE` (default `UTC`). The daily load is how new data reaches Silver and Gold without anyone starting it, as a scheduled job does on a cloud data platform; a person starts it at once only when a change should not wait (after changing a model, or once a failure is repaired): from the web UI's Pipelines page, or with `scripts/dagster.sh launch`. Maintenance is a job of its own so that a failure to clean up never fails the load, and the load never waits for it.

- Dagster 1.13.33, dagster-webserver 1.13.33, dagster-dbt 0.29.33 and the dg CLI 1.13.33 (all Apache-2.0, released 2026-12-10), with dbt-oss 2.0.15 as in the dbt project.
- The webserver is published on `127.0.0.1` only and runs **read-only**: it launches nothing. A second webserver without a published port starts runs for the Control Plane only (see "Security").
- Runs wait in a queue and run one at a time, whether a schedule, a person or a retry started them; the Dagster daemon retries a failed run up to twice, with only the assets it did not materialize, and fails a run that exceeds its runtime limit, such as one whose process died (see "Runs, failures and retries").
- Every row is synthetic (D005).
- Tested end to end against the generator's ground truth, with an injected fault (see "Tests").

Planned, not built: editing the dlt configuration and the schedules from the web UI (roadmap A5); sensors.

## Usage

**Operating the pipeline.** The retail daily load runs on its schedule (every day at 06:00, `MG_PIPELINE_SCHEDULE`, in `MG_SCHEDULE_TIMEZONE`, UTC by default) and the run history maintenance at 05:30. People work with both on the web app's **Pipelines** screen ([apps/web](../../apps/web/README.md)), which reads and starts runs through the Control Plane's runs API:

- each pipeline with its schedule, next run and last run; **Run now** queues a retail daily load at once (after a model change, or once a failure is repaired); a failed run is retried up to twice from the assets that failed;
- the run history; a run's page shows its **log**: the orchestrator's events (steps, materializations, checks, failures with their cause) and the raw output of its steps (the load summary of `ingest.py`, dbt's own lines), followed live while the run is active and kept for reading, searching and download afterwards; a queued or running run can be canceled there.

The orchestrator runs one run at a time and queues the others. Dagster's own UI is a developer's tool: `scripts/dagster.sh up` starts it, read-only, at <http://127.0.0.1:3000> (`MG_DAGSTER_PORT`; `compose.dagster.dev.yaml` publishes it); `morrow-glow up` does not.

**Setting it up.** `morrow-glow up` ([apps/cli](../../apps/cli/README.md)) starts the whole stack, this pipeline included. Every service of the pipeline runs from one image, `morrow-glow-pipeline:local` (`deployments/compose/pipeline/Dockerfile`): the code of this directory, of `demo/dbt`, `demo/ingestion` and the generator, Dagster, dbt-oss, dlt and DuckDB, every package checked against `requirements.txt`'s hashes when the image is built; only the landing batches are mounted. Developers start the pipeline alone, with the Playground running and landing files generated (see ../ingestion/README.md):

```sh
deployments/compose/scripts/compose.sh up -d --wait && deployments/compose/scripts/compose.sh wait lakehouse-bootstrap
demo/dagster/scripts/dagster.sh up             # builds the pipeline image; the code location, the daemon and both webservers
```

`scripts/dagster.sh stop` stops the four containers; the run history stays in the `dagster-data` volume and dbt's run directories in the `dbt-runs` volume. `deployments/compose/scripts/reset.sh --yes` removes both together with the rest of the Playground's data.

**For developers.** These start runs without the web app, for tests and debugging; they become `morrow-glow pipelines run` and `morrow-glow runs export` (ADR-0018):

```sh
demo/dagster/scripts/dagster.sh launch         # queue a run of retail_daily now; prints the run ID
demo/dagster/scripts/dagster.sh maintain       # queue a run of run_history_maintenance now
demo/dagster/scripts/dagster.sh export-runs out/dbt-runs   # copy each kept dbt run's manifest.json and run_results.json
```

**dbt's run directories.** Each dbt invocation of a run writes its manifest, run results, log and compiled SQL to its own directory in the `dbt-runs` volume (ADR-0014, decision 6). The daily `run_history_maintenance` job keeps the newest 50 of them and removes the others (`src/mg_dagster/maintenance.py`, which runs `scripts/dbt_runs.py prune`); `scripts/dagster.sh prune-runs [--keep N] [--dry-run]` does the same on demand and prints what it kept, removed and left alone. The metadata extractor reads a run's `manifest.json` and `run_results.json` ([ADR-0014](../../docs/adr/0014-dbt-and-dlt-metadata-extractors.md)); `scripts/dagster.sh export-runs DIR` copies these two files of every run directory into `DIR` (new or empty), one subdirectory per run, and nothing else. Export before more than 50 newer dbt invocations have pushed a run out.

## Files

| Path | Contents |
|---|---|
| `pyproject.toml` | dg project settings: root module `mg_dagster`, code location `demo` |
| `src/mg_dagster/definitions.py` | Loads every Component under `defs/`; defines the `retail_daily` job and both schedules |
| `src/mg_dagster/bronze.py` | The Bronze tables as assets of one multi-asset that runs the dlt ingestion (`ingest.py sync`, then `status` for the row counts and snapshots) |
| `src/mg_dagster/maintenance.py` | The `run_history_maintenance` job and its schedule |
| `src/mg_dagster/defs/dbt/defs.yaml` | The dbt project as assets (`DbtProjectComponent`): project and profile directories, dbt executable, `cli_args: [build]` |
| `instance/dagster.yaml` | Instance configuration: telemetry off, storage in PostgreSQL (database `dagster`, created by `dagster-db-setup` with `deployments/compose/dagster/db-setup.sh`), run logs on the `dagster-data` volume, run queue (one run at a time), run retries (up to two), run monitoring (runtime limit) |
| `workspace.yaml` | The webserver loads the definitions from the code location's gRPC server |
| `compose.dagster.yaml` | Services `dagster-data-init`, `dagster-code`, `dagster-daemon`, `dagster-webserver`, `dagster-webserver-ops` and `model-editor` (profile `dagster`); volumes `dagster-data`, `dbt-runs`, `dlt-runs` and `user-models` |
| `scripts/entry.sh` | Entry point of the code location: profile from the secret files, copies, manifest, gRPC server |
| `scripts/dagster.sh` | `up`, `launch`, `maintain`, `stop`, `export-runs`, `prune-runs` |
| `scripts/dbt_runs.py` | Run in the code location by the maintenance job and by `dagster.sh`: keeps the newest dbt run directories in the `dbt-runs` volume, or archives their `manifest.json` and `run_results.json` (standard library only) |
| `scripts/dbt` | dbt for dagster-dbt (the packages are installed without console scripts); before each `dbt parse` it copies the saved models into the project (see "The SQL editor") |
| `scripts/install-packages.sh`, `scripts/lock.sh` | Install from `requirements.txt` (run by the pipeline image's build) and re-compile it |
| `requirements.in`, `requirements.txt` | Dagster packages and dbt-oss, pinned with hashes for linux x86_64 and aarch64 |
| `tests/integration.sh` | End-to-end test (see "Tests") |
| `tests/check_assets.py` | Compares the webserver's asset graph with dbt's manifest and the ingestion's tables; checks the schedules, runs, the queue, failures, retries and refused mutations |
| `tests/check_editor.py` | The SQL editor on the running stack: a person's whole path and the refusals (see "The SQL editor") |
| `tests/ui_hosts.mjs` | Opens the UI in headless Chromium and lists the origins it requests |
| `tests/test_dbt_runs.py` | Unit tests of `scripts/dbt_runs.py` (also a pre-commit hook) |

## How it runs

```text
host 127.0.0.1:3000 ──> dagster-webserver ──gRPC──> dagster-code ──> polaris, rustfs
                        (read-only UI and API,       (definitions; runs execute here,
                         no secret, no dbt project)   dbt builds as mg_writer)
                                                          ^
                        dagster-daemon ─────gRPC──────────┘
                        (schedules, run queue, run retries; no secret, no dbt project, no port)
            all three ──── PostgreSQL (database dagster: runs, events, schedules); dagster-data volume (run logs)
         dagster-code ──── dbt-runs volume (dbt's run directories)
```

- **`dagster-code`**, the code location. `scripts/entry.sh` writes `profiles.yml` from the Compose secret files and `config/defaults.env` into `/tmp/profile` (`demo/dbt/scripts/render_config.py`), copies this project and the dbt project into `/tmp/dagster`, and generates dbt's manifest with `dg utils refresh-defs-state` (dagster-dbt runs `dbt parse`; no network needed, checked by the test). It then serves the definitions over gRPC on the internal network. A launched run executes in a new process of this container (Dagster's default run launcher), which runs `dbt build` and reports each model as a materialization and each test as an asset check. dagster-dbt gives each dbt invocation its own target directory, `<op>-<run ID, 7 characters>-<random, 7 characters>`, under `DBT_TARGET_PATH`, which points at the `dbt-runs` volume.
- **`dagster-webserver`**, the UI and its GraphQL API. It loads the definitions from `dagster-code` and never imports them itself. It has no secret, no dbt project and no definitions (checked).
- **`dagster-daemon`**, Dagster's background process. It takes queued runs off the queue and starts them through `dagster-code`, marks runs that exceed their runtime limit as failed, and launches the retries of failed runs. Like the webserver it reaches the definitions only over gRPC; it has no secret, no dbt project and no definitions, is on the internal network only and publishes no port (checked).
- **PostgreSQL**, the instance's storage (runs, event logs, schedules), in the stack's `postgres` service: database and role `dagster`, password from the secret `dagster_db_password`. Every Dagster process gets it through `scripts/with-db-password.sh` (2026-12-29, ADR-0021 decision 16: run containers keep nothing on a writable volume). Run history kept in SQLite before this change is not migrated.
- **`dagster-data`**, the run logs (compute logs) and local artifacts, shared by the three. `dagster-data-init` gives it to uid 10021 before they start.
- **`dbt-runs`**, dbt's run directories, mounted in the code location only. `dagster-data-init` gives it to uid 10021 with mode 0700 too (checked).
- **Launching runs:** `scripts/dagster.sh launch` runs `dagster job launch` in `dagster-code`, which puts the run in the queue. The daemon starts it through the same gRPC server and run launcher that a webserver with mutations would use; the webserver shows it like any other run.

### The SQL editor

`model-editor` ([ADR-0024](../../docs/adr/0024-sql-editor.md)) runs the SQL that people write in the web UI and saves it as dbt models. Its code is in [`../dbt/editor/`](../dbt/editor/) ([README](../dbt/README.md), "Saved models"). Only the Control Plane calls it: it publishes no port. It runs queries as `mg_reader` with the read-only storage user, and holds no other key (checked).

- **How a saved model reaches Dagster.** The editor writes it to the volume `user-models`, which `dagster-code` mounts read-only. The Control Plane then calls `refreshComponentState` on `dagster-webserver-ops`: dagster-dbt runs `scripts/dbt parse`, which replaces `models/custom` of its dbt project with the saved models, and the code server loads the definitions again in a new process. The model is then an asset of the group `gold` with its dependencies. `retail_daily` builds it with the others, or a run builds it alone.
- **A saved model that no longer fits the project** (after an upgrade that removed a table it reads, for example) is left out alone, with the saved models that read it. The pipeline starts without it, and `GET /models` gives the reason in `problem`.
- **A saved model that fails** in a run fails that run, which is retried like any other; the project's models are built all the same, and its table keeps its rows.

## Runs, failures and retries

Configured in `instance/dagster.yaml`; every statement below is checked by the test unless it says otherwise.

- **One run at a time.** Runs wait in a queue (`QueuedRunCoordinator`, `max_concurrent_runs: 1`). Two dbt builds at once could merge the same rows twice (dbt project, "Known limitations"); with the queue, two runs launched together run one after the other and change no row. While the daemon is stopped, launched runs wait in the queue (status `QUEUED`).
- **Automatic retries.** When a run fails, the daemon launches a retry at once, at most twice per run (`run_retries.max_retries: 2`; Dagster has no delay between run retries, upstream source). `scripts/dagster.sh launch` tags each run with `dagster/retry_strategy: FROM_ASSET_FAILURE`: the retry selects only the assets that the failed run did not materialize, so models that were already written are not built again, and runs every check that did not run, on its own if its model was written (upstream source, `get_keys_to_reexecute` in dagster 1.13.33; both checked).
- **What the test injects.** Polaris refuses the writer's commits to Gold: its two write privileges are moved from the whole catalog to the namespace `silver`. The run fails after it has materialized the 8 Silver models and none of the 6 Gold models, and leaves every Silver and Gold row as it was. Once the privileges are restored, the retry selects exactly the 6 Gold models, materializes them, all their checks pass, and Gold equals the generator's ground truth.
- **A failure while the daemon is stopped** is retried when the daemon starts again: the daemon keeps its place in the event log (checked by stopping it while the run fails). On its very first start it ignores failures from before (its log says so; not tested further).
- **A fault that stays** fails the run and both retries; the last retry is marked `dagster/will_retry: false` and no further retry follows. The data stays as of the last successful run. In the UI, each Gold model then shows its last successful materialization, and its checks show "execution failed" from the last retry (seen through the GraphQL API while the test was written; the test does not check it). Once the cause is fixed, launch a new run: it materializes every model, all checks pass, and no row differs from before the fault.
- **A run whose process dies** (for example, the code location's container is killed during a run) would stay `STARTED` and hold the queue's only slot. The default run launcher cannot check whether a run's process is alive, so run monitoring (`run_monitoring` in `instance/dagster.yaml`) marks a run as failed once it has run longer than its maximum runtime: 1800 s, or what the run tag `dagster/max_runtime` says. The daemon then retries it like any other failed run. A run that has not started within 180 s is marked failed too (not tested). The test kills the container after two models, with the limit set to 40 s. In the test run of 2026-12-13 the run had written 4 models and recorded none of the 116 checks when it died (which models are done first varies between runs); it was marked failed 55 s after it started, and its retry built the 10 missing models and ran all 116 checks, including the 30 checks of the 4 models it did not build again. Silver and Gold then equal the ground truth.
- **How the attempts appear.** Each retry is a separate run, tagged with its parent and root run (`dagster/parent_run_id`, `dagster/root_run_id`) and its number (`dagster/retry_number`); the failed run carries `dagster/failure_reason: STEP_FAILURE`.

## Security

- **The webserver has no authentication** (upstream). Anyone who can reach its port can use its API. It is published on `127.0.0.1` only (checked), as `GRAND_DESIGN.md` requires for Dagster.
- **Read-only webserver.** The demo needs no mutation through the UI, and a service without authentication should accept as little as possible, so the webserver runs with `--read-only`: it refuses every mutation (launching runs, wiping assets, reloading or shutting down the code location), in each of the four request forms its GraphQL endpoint parses (JSON, `application/graphql`, GET, and other POSTs with the query in the URL; checked). Runs are launched with `scripts/dagster.sh launch`, or through the Control Plane (next point). Read-only does not restrict reading: whoever can reach the port can read what the UI shows (asset names, run logs, check results, compute logs). The demo's data is synthetic; a deployment that is not loopback-only needs authentication in front of the webserver (planned with the control plane's gateway, W10).
- **A second webserver for the Control Plane only** (roadmap re-plan 2026-12-24, founder decision 1). `dagster-webserver-ops` accepts mutations; the Control Plane starts and stops runs through it (GraphQL `launchRun`, `terminateRun`) for the web UI's Runs page, after checking the install's access token. It publishes no port and is on the internal network and `control`, an internal network shared only with the Control Plane (checked by `deployments/compose/tests/control-plane.sh`). It has no authentication of its own: a container on the internal network could use it, and those containers already hold the stack's credentials. The Control Plane sends it only fixed queries: start the demo job, read runs, stop a run.
- **Secrets only in the code location**, from files (ADR-0006): `scripts/entry.sh` writes the profile into a directory only the container user can read; no secret passes through an argument list, and none through an environment variable but the instance storage's password, because Dagster reads it only from one (`DAGSTER_PG_PASSWORD`, set by `scripts/with-db-password.sh` from the secret file, never in the Compose file). The profile is outside the dbt project, so the copy of the project that dagster-dbt keeps as its state has no `profiles.yml` (checked). The test searches every output, the stack's logs, the code location's files (dbt's `target/` and logs, dagster-dbt's state), the instance's files (run storage, event logs, compute logs) and dbt's run directories (the `dbt-runs` volume) for every secret value.
- **No route out:** `dagster-code` runs on the stack's internal network only. `dagster-webserver` is also on the `published` network, which can reach the outside (as RustFS, Playground known limitation); the test checks that it looks up no name but `dagster-code` and opens no connection.
- **Telemetry off:** `telemetry: enabled: false` in `instance/dagster.yaml`; `DAGSTER_DG_UPDATE_CHECK_ENABLED=false` (the dg CLI otherwise asks PyPI for newer versions); dbt's two opt-outs. Measured: at Dagster's defaults the UI makes the **user's browser** load `https://dagster.io/oss-telemetry.js`; with the switch it requests nothing but `127.0.0.1` (checked in a browser by the test; [telemetry inventory](../../docs/security/telemetry-inventory.md) F5).
- **Least privilege:** the four containers run as uid 10021 with every capability dropped and `no-new-privileges`. The code location also joins group 10010 to write the dlt run reports to the `dlt-runs` volume, as the ingestion does (mode 2770, see ../ingestion/README.md), and mounts the ingestion's code, packages and landing files read-only. `dagster-data-init` is the only root process, with `CAP_CHOWN` only and no network.
- **The daemon holds only the instance storage's password** and reaches nothing but the code location and PostgreSQL: it is on the internal network only, publishes no port, and looks up no name but `dagster-code` (checked from its last start in the test). It can start runs, which execute in the code location with the writer's secret; whoever controls the daemon or the shared storage can therefore make dbt build the project as it is.
- **dbt's run directories** are writable by the code location's user, and only the code location mounts them; the webserver and the daemon do not (checked). What runs there, dbt and the dbt project's code, could put anything in them. `scripts/dbt_runs.py` therefore counts and removes only directories with a run directory's name directly in the volume, follows no symbolic link, and archives only regular files named `manifest.json` or `run_results.json`, without blocking on a FIFO (unit tests). `export-runs` extracts that archive on the host with mode 0644 and without the container's owner. The exported files hold no secret (checked as part of the volume) but name every table, column and test of the dbt project.
- **Shared storage:** the four containers use the same `dagster` database with one role, so a compromised webserver could alter the run history that the code location records, or queue runs for the daemon to start. It cannot read the catalog and storage secrets, which never reach the database or the volume (checked).
- **orjson advisories.** dagster-dbt imports orjson, whose latest release, 3.13.0, has four published advisories without a fix (PYSEC-2026-4403 to -4406; the Bronze ingestion leaves orjson out for the same reason). dagster-dbt 0.29.33 calls only `orjson.loads`, on dbt's manifest, run results and log lines, in the code location. Two advisories are in `orjson.dumps` and one needs a released `memoryview`; dagster-dbt uses neither. The fourth (a key-hash collision that assigns a value to the wrong key) needs control over the keys of dbt's output, that is over the dbt project, whose editors can already run code there (ADR-0012). orjson is installed as dagster-dbt requires; whether to accept that is a decision for the founder.
- **Definitions are code.** Loading the definitions runs Python and `dbt parse` renders Jinja (ADR-0012, TM-C10).
- **Column-level lineage** from dagster-dbt (`include_metadata: [column_metadata]`) uses sqlglot, which returned wrong lineage in the W7 comparison ([PR #47](https://github.com/Roan-NB1103/morrow-glow/pull/47)); it is not enabled.

## Tests

```sh
sudo demo/dagster/tests/integration.sh     # root only for the packet capture
demo/dagster/tests/integration.sh editor   # only the first run and the SQL editor
```

`tests/test_dbt_runs.py` runs without Docker (`python3 -m unittest discover -s demo/dagster/tests`; also a pre-commit hook): which run directories `scripts/dbt_runs.py` keeps (newest by modification time, by name at the same time), that it leaves every other entry alone, follows no link (neither a linked run directory nor a link inside one it removes), validates `--keep`, refuses a missing directory, a file or a link as the volume, and archives only regular `manifest.json` and `run_results.json` files, skipping links and FIFOs.

`integration.sh` installs the packages, the dbt runtime and the ingestion's packages from their recorded hashes, then:

1. runs `dg check defs` with no network at all: the Component YAML validates, `dbt parse` succeeds, every definition loads, and dagster-dbt's copy of the dbt project has no `profiles.yml`;
2. starts a throwaway Playground project and `scripts/dagster.sh up`, with the landing files of the small generator configuration with change logs (`small-cdc.toml`) and nothing in Bronze;
3. checks that the webserver is published on loopback only and holds no secret, dbt project, definitions or dbt run directories, that the daemon holds none of them either, is on the internal network only and publishes no port, and that the code location's `dbt-runs` volume belongs to its user with mode 0700;
4. compares the asset graph that the webserver serves with what dbt's manifest and the ingestion's `bronze.toml` declare, derived independently by `tests/check_assets.py`: the same 23 assets (15 models, 8 Bronze tables), the same 32 dependency edges, every asset materializable and none external, each asset in the group of its layer, and each of the 201 tests as an asset check on the asset it tests (relationship tests also name the model they refer to; a test of Silver against its Bronze table names the Bronze table and `bronze/mg_load_commits`);
   and that both schedules exist with their job, cron expression and time zone, and are running;
5. launches a run of `retail_daily` with `scripts/dagster.sh launch` and checks that it succeeded, that it loaded every batch into Bronze (`ingest.py status`: all 9 batches `loaded`, no unknown file) and wrote its dlt run report to the `dlt-runs` volume (mode 2770, group 10010), that the latest materialization of every asset is from it, and that all 201 checks ran in it and passed; that dbt's directory of the run is in the `dbt-runs` volume with `manifest.json` and `run_results.json`, that nothing of it is in the code location's `/tmp` and `/tmp` grew by less than 1 MB, and that `scripts/dagster.sh prune-runs --dry-run` counts that directory and nothing else;
6. reads Silver and Gold as `mg_reader` and compares them with the landing files and the generator's ground truth, with the dbt project's own checkers (`../dbt/tests/check_silver.py`, `../dbt/tests/check_gold.py`);
   Then it starts the SQL editor: the unit tests of `../dbt/tests/test_editor.py` pass with the image's DuckDB, none skipped; the editor holds the two read-only keys and nothing else; and `tests/check_editor.py` runs a query as a person writes it, saves it as `create or replace table … as select`, loads it, builds it alone twice (no row twice, and every read during the build sees all rows), adds columns (declared types kept), makes a later build fail (the rows stay), shows that a model cannot read local files in the pipeline, saves a second model on top, plants one that no longer fits (only that one is left out), runs the whole pipeline with them, and deletes them. It also sends what must be refused. The project's Silver and Gold rows are as before;
7. launches two runs at once with nothing new in Bronze: both succeed, the second was submitted before the first ended and started only after it ended, and no Silver or Gold row changed;
8. injects the fault (see "Runs, failures and retries") with the daemon stopped: a launched run waits in the queue; the daemon is started until the run has started, then stopped; the run fails after the 9 Silver models, with none of the 6 Gold models, and no row changed. After the repair the daemon is started again: it launches one retry, which names the failed run as parent and root, selects and materializes exactly the 6 Gold models, and passes their checks; Gold equals the ground truth;
9. launches a run with a maximum runtime of 40 s and kills the code location's container once the run has materialized two models: the run still shows `STARTED`; after the container is started again, run monitoring marks the run failed after the limit (its log says so), the daemon retries it once, the retry selects exactly the models that the run did not materialize and the checks that did not run, and succeeds, every check passes, and Silver and Gold equal the landing files and the ground truth;
10. injects the fault again with the daemon running: the run and its two retries fail, each retry the child of the one before, the last marked not to retry, and no third retry comes within 20 s. After the repair a new run succeeds, materializes every model, passes all 201 checks, and leaves every row as after the first run;
11. checks that the read-only webserver refuses a mutation in each request form its GraphQL endpoint parses (POST with JSON, POST with `application/graphql`, GET, form POST);
12. with node and Playwright, opens the `gold` group's asset graph in headless Chromium: it renders, and the page requests nothing from another origin;
13. with root, captures the packets of the code location and the webserver from after their start-up, of the daemon from its last start and of the code location again after its restart: the code location looks up only `polaris`, `rustfs` and itself, the webserver and the daemon only `dagster-code`, and none opens a connection out of the stack network;
14. searches outputs, the logs of every container of the stack, and files (dbt's run directories included) for every secret value (and checks, as controls, that the log holds the three Dagster containers' logs and that the code location's own profile does contain the writer's secret);
15. stops and starts Dagster's containers with `scripts/dagster.sh` and checks that the first, the failed and the last run, the latest materializations and the checks are still shown, and that the first run's dbt directory is still in the volume;
16. exports dbt's run directories with `scripts/dagster.sh export-runs`: the exported tree holds exactly the volume's `manifest.json` and `run_results.json` files, byte for byte, under the same run directory names, and no other file and no empty directory (a run directory with neither file is not exported; the test names such directories); a second export into the same, no longer empty directory is refused. Then it adds 55 older run directories, a file, another directory and a symbolic link with a run directory's name, and runs `scripts/dagster.sh maintain`: the maintenance run succeeds, and it has removed exactly the oldest run directories over 50, all of them added ones; every real run directory and every other entry (and the link's target) is still there. After one more old directory, `prune-runs --dry-run` reports it and removes nothing; `prune-runs` removes it.

Last run: 2026-12-30, 265 checks, all passed, with the SQL editor. Before: 2026-12-24, 214 checks, all passed, with the daily load (dlt, dbt, tests), the maintenance job, both schedules and the layer groups. Before: 2026-12-20, 189 checks, all passed, with change data capture's Silver and Gold (23 assets, 200 asset checks) and the two fixes to this test of #72 ([progress file](../../docs/progress/2026-12-20-cdc-silver.md)). Before: 170 checks ([progress file](../../docs/progress/2026-12-13-dbt-runs-volume.md)).

## Known limitations

- **Retries come at once.** Dagster has no delay between run retries, so a fault that lasts longer than a few seconds uses up both retries; after fixing it, launch a new run. Retries help with faults that are gone by the time the retry starts.
- **A failed dbt test is retried too.** dagster-dbt makes each dbt test with severity `error` a blocking check; when one fails, `FROM_ASSET_FAILURE` retries that model and its checks (upstream source, dagster 1.13.33 and dagster-dbt 0.29.33). With unchanged data the test fails again. Not tested.
- **A run whose process dies is found only by its runtime limit.** It holds the queue for up to 30 minutes (`max_runtime_seconds: 1800`, checked every 30 s) before it is marked failed and retried. A demo run takes about 15 s; raise the limit for larger data, or a healthy long run is cancelled.
- **Retention counts run directories; it does not know what was exported.** The maintenance job keeps the newest 50 dbt run directories (each retry has its own) and removes older ones whether or not they were exported. To keep every run's artifacts, run `export-runs` before 50 newer runs exist. One run directory of the demo takes about 5.6 MiB (measured with `du`: 5780 KiB), so 50 take about 280 MiB of disk.
- **`prune-runs` does not know whether a run is still going.** It keeps the newest directories by modification time, so a directory being written is removed only if 50 newer ones exist; with one run at a time (the queue) that does not happen.
- **The queue is for the whole instance.** One long run delays every other run, including retries.
- **One database role for every Dagster process.** The webserver, the daemon and the code location share the role `dagster`; Dagster has no finer split of its storage.
- **Start-up traffic not captured.** The packet capture starts after the containers are up (the daemon's, after its last start in the test). The code location's start-up step (`dbt parse` through dg) is the one that step 1 runs with no network; the webserver's and the daemon's start-up are not observed.
- **The manifest is generated at start-up** of the code location (`scripts/entry.sh`), from the dbt project as it is then; a change to the dbt project needs `scripts/dagster.sh stop` and `up` (follows from the entry point; not tested). The read-only webserver cannot reload definitions.
- **Bronze asset keys** are dbt's source names (`bronze/raw_*`). A new Bronze table needs both its `bronze.toml` entry and its dbt source; the asset comparison of the test fails otherwise.
- **The Bronze tables are one asset group that loads together** (`can_subset=False`): dlt loads a batch into every table at once, so a run cannot load one table alone. A retry after a failure in dbt does not load again; a retry after a failure in the load loads what is still missing (a batch already loaded is skipped).
- **dg CLI.** `dagster-dg-cli` brings 29 packages of its own, among them the Dagster+ CLI (`dagster-cloud-cli`), GitPython and github3.py. The demo uses it for `dg check defs` (ADR-0012) and to generate the manifest. `dagster definitions validate` is an alternative without it.
- **Platforms.** Tested on linux/amd64. `requirements.txt` has the aarch64 wheels' hashes, but nothing was run on arm64.

## Dependencies and licenses

`requirements.txt` pins 112 distributions with hashes; 108 install on Linux (four are Windows-only). Licenses (package metadata, read 2026-12-13): Apache-2.0, MIT, BSD-2-Clause, BSD-3-Clause, ISC, PSF-2.0, MIT-0 and dual Apache-2.0/BSD licenses; MPL-2.0, whose terms are per file, for certifi, orjson (with Apache-2.0 OR MIT) and tqdm (with MIT). No other copyleft. PyPI lists published vulnerabilities only for orjson 3.13.0 (see "Security"). Nothing is redistributed: each user downloads them from PyPI and the dbt-oss wheels from GitHub. Inventory entry: [`docs/dependencies/inventory.toml`](../../docs/dependencies/inventory.toml), "Dagster".
