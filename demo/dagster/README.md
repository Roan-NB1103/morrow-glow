# Dagster: the demo pipeline as assets

The demo's Dagster project (ADR-0012 layout: `demo/dagster/`). It shows the dbt project ([`../dbt/`](../dbt/)) as Dagster assets: one asset per model, one external asset per Bronze table, one asset check per dbt test. The assets and their dependencies come from dbt's manifest through a Component, [`src/mg_dagster/defs/dbt/defs.yaml`](src/mg_dagster/defs/dbt/defs.yaml) (`dagster_dbt.DbtProjectComponent`); no asset or edge is written by hand (ADR-0012). A run materializes every model with `dbt build`; the webserver shows the asset graph with the runs, materializations and check results that actually happened.

- Dagster 1.13.33, dagster-webserver 1.13.33, dagster-dbt 0.29.33 and the dg CLI 1.13.33 (all Apache-2.0, released 2026-12-10), with dbt-oss 2.0.15 as in the dbt project.
- The webserver is published on `127.0.0.1` only and runs **read-only**: it launches nothing (see "Security").
- Every row is synthetic (D005).
- Tested end to end against the generator's ground truth (see "Tests").

Planned, not built: the Dagster daemon (schedules, sensors, queued runs, retries; the "run/failure/retry" deliverable) and the dlt ingestion as assets (the "dbt/dlt metadata extractors" deliverable).

## Usage

From the repository root, with the Playground running and Bronze loaded:

```sh
demo/dbt/scripts/install-runtime.sh            # once: dbt-oss, DuckDB library and extensions (shared with the dbt project)
demo/dagster/scripts/install-packages.sh       # once: Dagster and its packages, checked against requirements.txt (about 480 MB)
deployments/compose/scripts/compose.sh up -d --wait && deployments/compose/scripts/compose.sh wait lakehouse-bootstrap
demo/ingestion/scripts/ingest.sh sync          # Bronze (see ../ingestion/README.md)
demo/dagster/scripts/dagster.sh up             # the code location and the read-only webserver
demo/dagster/scripts/dagster.sh launch         # a run of every asset (dbt build as mg_writer); prints the run ID
```

Then open <http://127.0.0.1:3000> on the same machine (`MG_DAGSTER_PORT` changes the port). `scripts/dagster.sh stop` stops both containers; the run history stays in the `dagster-data` volume. `deployments/compose/scripts/compose.sh -f demo/dagster/compose.dagster.yaml --profile dagster down -v` also removes it.

## Files

| Path | Contents |
|---|---|
| `pyproject.toml` | dg project settings: root module `mg_dagster`, code location `demo` |
| `src/mg_dagster/definitions.py` | Loads every Component under `defs/` |
| `src/mg_dagster/defs/dbt/defs.yaml` | The dbt project as assets (`DbtProjectComponent`): project and profile directories, dbt executable, `cli_args: [build]` |
| `instance/dagster.yaml` | Instance configuration: telemetry off, SQLite storage and run logs on the `dagster-data` volume, runs launched at once |
| `workspace.yaml` | The webserver loads the definitions from the code location's gRPC server |
| `compose.dagster.yaml` | Services `dagster-data-init`, `dagster-code` and `dagster-webserver` (profile `dagster`) |
| `scripts/entry.sh` | Entry point of the code location: profile from the secret files, copies, manifest, gRPC server |
| `scripts/dagster.sh` | `up`, `launch`, `stop` |
| `scripts/dbt` | dbt for dagster-dbt (the packages are installed without console scripts) |
| `scripts/install-packages.sh`, `scripts/lock.sh` | Install from and re-compile `requirements.txt` |
| `requirements.in`, `requirements.txt` | Dagster packages and dbt-oss, pinned with hashes for linux x86_64 and aarch64 |
| `tests/integration.sh` | End-to-end test (see "Tests") |
| `tests/check_assets.py` | Compares the webserver's asset graph with dbt's manifest; checks runs and refused mutations |
| `tests/ui_hosts.mjs` | Opens the UI in headless Chromium and lists the origins it requests |

## How it runs

```text
host 127.0.0.1:3000 ──> dagster-webserver ──gRPC──> dagster-code ──> polaris, rustfs
                        (read-only UI and API,       (definitions; runs execute here,
                         no secret, no dbt project)   dbt builds as mg_writer)
                               └──── dagster-data volume (SQLite, run logs) ────┘
```

- **`dagster-code`**, the code location. `scripts/entry.sh` writes `profiles.yml` from the Compose secret files into `/tmp/profile`, copies this project and the dbt project into `/tmp/dagster`, and generates dbt's manifest with `dg utils refresh-defs-state` (dagster-dbt runs `dbt parse`; no network needed, checked by the test). It then serves the definitions over gRPC on the internal network. A launched run executes in a new process of this container (Dagster's default run launcher), which runs `dbt build` and reports each model as a materialization and each test as an asset check.
- **`dagster-webserver`**, the UI and its GraphQL API. It loads the definitions from `dagster-code` and never imports them itself. It has no secret, no dbt project and no definitions (checked).
- **`dagster-data`**, the instance's storage, shared by both. `dagster-data-init` gives it to uid 10021 before they start.
- **Launching runs:** `scripts/dagster.sh launch` runs `dagster job launch` in `dagster-code`. The run goes through the same gRPC server and run launcher that a webserver with mutations would use; the webserver shows it like any other run.

## Security

- **The webserver has no authentication** (upstream). Anyone who can reach its port can use its API. It is published on `127.0.0.1` only (checked), as `GRAND_DESIGN.md` requires for Dagster.
- **Read-only webserver.** The demo needs no mutation through the UI, and a service without authentication should accept as little as possible, so the webserver runs with `--read-only`: it refuses every mutation (launching runs, wiping assets, reloading or shutting down the code location), in each of the four request forms its GraphQL endpoint parses (JSON, `application/graphql`, GET, and other POSTs with the query in the URL; checked). Runs are launched with `scripts/dagster.sh launch`. Read-only does not restrict reading: whoever can reach the port can read what the UI shows (asset names, run logs, check results, compute logs). The demo's data is synthetic; a deployment that is not loopback-only needs authentication in front of the webserver (planned with the control plane's gateway, W10).
- **Secrets only in the code location**, from files (ADR-0006): `scripts/entry.sh` writes the profile into a directory only the container user can read; no secret passes through an environment variable or an argument list. The profile is outside the dbt project, so the copy of the project that dagster-dbt keeps as its state has no `profiles.yml` (checked). The test searches every output, the stack's logs, the code location's files (dbt's `target/` and logs, dagster-dbt's state) and the instance's files (run storage, event logs, compute logs) for every secret value.
- **No route out:** `dagster-code` runs on the stack's internal network only. `dagster-webserver` is also on the `published` network, which can reach the outside (as RustFS, Playground known limitation); the test checks that it looks up no name but `dagster-code` and opens no connection.
- **Telemetry off:** `telemetry: enabled: false` in `instance/dagster.yaml`; `DAGSTER_DG_UPDATE_CHECK_ENABLED=false` (the dg CLI otherwise asks PyPI for newer versions); dbt's two opt-outs. Measured: at Dagster's defaults the UI makes the **user's browser** load `https://dagster.io/oss-telemetry.js`; with the switch it requests nothing but `127.0.0.1` (checked in a browser by the test; [telemetry inventory](../../docs/security/telemetry-inventory.md) F5).
- **Least privilege:** both containers run as uid 10021 with every capability dropped and `no-new-privileges`. `dagster-data-init` is the only root process, with `CAP_CHOWN` only and no network.
- **Shared storage:** both containers write the same SQLite files, so a compromised webserver could alter the run history that the code location records. It cannot read the secrets, which never reach the volume (checked).
- **orjson advisories.** dagster-dbt imports orjson, whose latest release, 3.13.0, has four published advisories without a fix (PYSEC-2026-4403 to -4406; the Bronze ingestion leaves orjson out for the same reason). dagster-dbt 0.29.33 calls only `orjson.loads`, on dbt's manifest, run results and log lines, in the code location. Two advisories are in `orjson.dumps` and one needs a released `memoryview`; dagster-dbt uses neither. The fourth (a key-hash collision that assigns a value to the wrong key) needs control over the keys of dbt's output, that is over the dbt project, whose editors can already run code there (ADR-0012). orjson is installed as dagster-dbt requires; whether to accept that is a decision for the founder.
- **Definitions are code.** Loading the definitions runs Python and `dbt parse` renders Jinja (ADR-0012, TM-C10).
- **Column-level lineage** from dagster-dbt (`include_metadata: [column_metadata]`) uses sqlglot, which returned wrong lineage in the W7 comparison ([PR #47](https://github.com/Roan-NB1103/morrow-glow/pull/47)); it is not enabled.

## Tests

```sh
sudo demo/dagster/tests/integration.sh     # root only for the packet capture
```

`integration.sh` installs the packages, the dbt runtime and the ingestion's packages from their recorded hashes, then:

1. runs `dg check defs` with no network at all: the Component YAML validates, `dbt parse` succeeds, every definition loads, and dagster-dbt's copy of the dbt project has no `profiles.yml`;
2. starts a throwaway Playground project, then `scripts/dagster.sh up`, and loads every batch of the small generator configuration into Bronze;
3. checks that the webserver is published on loopback only and holds no secret, dbt project or definitions;
4. compares the asset graph that the webserver serves with what dbt's manifest declares, derived independently by `tests/check_assets.py`: the same 21 assets (14 models, 7 Bronze sources), the same 22 dependency edges, models materializable and sources external, and each of the 116 tests as an asset check on the model it tests (relationship tests also name the model they refer to);
5. launches a run with `scripts/dagster.sh launch` and checks that it succeeded, that the latest materialization of every model is from it, and that all 116 checks ran in it and passed;
6. reads Silver and Gold as `mg_reader` and compares them with the landing files and the generator's ground truth, with the dbt project's own checkers (`../dbt/tests/check_silver.py`, `../dbt/tests/check_gold.py`);
7. launches a second run with nothing new in Bronze and checks that no Silver or Gold row changed;
8. checks that the read-only webserver refuses a mutation in each request form its GraphQL endpoint parses (POST with JSON, POST with `application/graphql`, GET, form POST);
9. with node and Playwright, opens the asset graph in headless Chromium: it renders, and the page requests nothing from another origin;
10. with root, captures both containers' packets from after their start-up: the code location looks up only `polaris`, `rustfs` and itself, the webserver only `dagster-code`, and neither opens a connection out of the stack network;
11. searches outputs, logs and files for every secret value (and checks, as a control, that the code location's own profile does contain the writer's secret);
12. stops and starts Dagster's containers with `scripts/dagster.sh` and checks that both runs, the latest materializations and the checks are still shown.

Last run: see the [progress file](../../docs/progress/2026-12-13-dagster-assets.md).

## Known limitations

- **No daemon.** No schedules, sensors, queued runs or run retries yet; runs start at once (`DefaultRunCoordinator`). The "run/failure/retry" deliverable adds the daemon.
- **One run at a time.** Nothing stops two runs at once, and two concurrent dbt builds can merge the same rows twice (dbt project, "Known limitations"). A run queue with a concurrency limit comes with the daemon.
- **SQLite instance storage** on a volume shared by two containers on one host. Enough for the loopback demo; a deployment with several hosts needs Postgres storage.
- **Start-up traffic not captured.** The packet capture starts after both containers are up. The code location's start-up step (`dbt parse` through dg) is the one that step 1 runs with no network; the webserver's start-up is not observed.
- **The manifest is generated at start-up** of the code location (`scripts/entry.sh`), from the dbt project as it is then; a change to the dbt project needs `scripts/dagster.sh stop` and `up` (follows from the entry point; not tested). The read-only webserver cannot reload definitions.
- **Bronze asset keys** are dbt's source names (`bronze/raw_*`). The dlt ingestion, when it becomes assets, must use the same keys, or the graph shows Bronze twice.
- **dg CLI.** `dagster-dg-cli` brings 29 packages of its own, among them the Dagster+ CLI (`dagster-cloud-cli`), GitPython and github3.py. The demo uses it for `dg check defs` (ADR-0012) and to generate the manifest. `dagster definitions validate` is an alternative without it.
- **Platforms.** Tested on linux/amd64. `requirements.txt` has the aarch64 wheels' hashes, but nothing was run on arm64.

## Dependencies and licenses

`requirements.txt` pins 112 distributions with hashes; 108 install on Linux (four are Windows-only). Licenses (package metadata, read 2026-12-13): Apache-2.0, MIT, BSD-2-Clause, BSD-3-Clause, ISC, PSF-2.0, MIT-0 and dual Apache-2.0/BSD licenses; MPL-2.0, whose terms are per file, for certifi, orjson (with Apache-2.0 OR MIT) and tqdm (with MIT). No other copyleft. PyPI lists published vulnerabilities only for orjson 3.13.0 (see "Security"). Nothing is redistributed: each user downloads them from PyPI and the dbt-oss wheels from GitHub. Inventory entry: [`docs/dependencies/inventory.toml`](../../docs/dependencies/inventory.toml), "Dagster".
