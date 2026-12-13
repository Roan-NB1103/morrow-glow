# W7: run/failure/retry

- Date: 2026-12-13
- PR: (draft, link added after opening), branch `claude/m2-run-failure-retry`, from `main` (independent)
- Milestone: M2 (approved), roadmap W7, third deliverable ("run/failure/retry")
- Decision records: [ADR-0012](../adr/0012-gui-editable-pipeline-definitions.md) (Dagster as the orchestrator of the demo). No new ADR: the run queue, retries and run monitoring are Dagster instance settings in `demo/dagster/instance/dagster.yaml`; their values are proposals for the founder (below).

## Acceptance test

1. Runs wait in a queue and run one at a time: two runs launched together do not overlap and change no row.
2. A failed run is retried automatically, with only what it did not build, and the retry is linked to it; after the retry, Silver and Gold equal the generator's ground truth.
3. A failure that happens while the daemon is stopped is still retried once the daemon is back.
4. A fault that stays does not loop: retries stop at the configured number, and a run after the repair restores the normal state.
5. A run whose process dies does not block the queue for good: it is marked failed and retried, and the data is complete afterwards.
6. The daemon holds no secret, publishes no port, reaches only the code location, and sends nothing outside the stack.

The faults are real, not mocked: Polaris refuses the writer's commits to Gold (its write privileges are moved from the catalog to the namespace `silver` through Polaris's management API), and the code location's container is killed with `docker kill` during a run.

## Result

RESULT_PLACEHOLDER

## What changed

- `demo/dagster/compose.dagster.yaml`: a new service `dagster-daemon` (same image, user and hardening as the other two; internal network only; no secret; no published port; health check `dagster-daemon liveness-check`).
- `demo/dagster/instance/dagster.yaml`: `QueuedRunCoordinator` with `max_concurrent_runs: 1` (was `DefaultRunCoordinator`), `run_retries` (enabled, `max_retries: 2`), `run_monitoring` (enabled; start timeout 180 s, maximum runtime 1800 s, checked every 30 s).
- `demo/dagster/scripts/dagster.sh`: `up` and `stop` include the daemon; `launch` queues the run and tags it `dagster/retry_strategy: FROM_ASSET_FAILURE`.
- `demo/dagster/tests/integration.sh` and `tests/check_assets.py`: the steps above; the packet capture and the secret search also cover the daemon.
- Docs: `demo/dagster/README.md` (new section "Runs, failures and retries", Security, Tests, Known limitations), `demo/README.md` (the `dagster/` row was still "Planned"), `demo/dbt/README.md` (one run at a time), telemetry inventory (the daemon measured).

## Findings (2026-12-13, Dagster 1.13.33)

1. **The secret search of #48 did not read the Dagster containers' logs.** `docker compose logs` without `--profile dagster` leaves out services of that profile, so `stack.log` held only the Playground's logs. Fixed: the test collects the logs with every profile and checks, as a control, that the log holds each Dagster container's lines.
2. **Retries come at once** (upstream source: the daemon launches the retry as soon as it sees the failure; there is no delay setting). A fault that lasts longer than a few seconds uses up both retries.
3. **A failed dbt test is retried too** (upstream source): dagster-dbt makes each dbt test of severity `error` a blocking check, and `FROM_ASSET_FAILURE` re-runs a model whose blocking check failed. With unchanged data the test fails again. Not tested.
4. **The default run launcher cannot check whether a run's process is alive** (`supports_check_run_worker_health` is false). Without run monitoring a run whose process died stays `STARTED`, and with a queue of one it would block every later run. Run monitoring's runtime limit is the only way to end it.
5. **While a fault stays,** each Gold model shows its last successful materialization and its checks show "execution failed" from the last retry (seen through the GraphQL API while the test was written).
6. **A check that did not run is retried on its own.** `FROM_ASSET_FAILURE` re-runs a model only if it was not materialized or a blocking check of it failed; a check that did not run is re-run alone, against the model as it was written (upstream source, `get_keys_to_reexecute`; measured: the killed run had written 4 models and recorded none of the 116 checks, and its retry built 10 models and ran all 116 checks). The docstring of that function says a model is also re-run when a blocking check of it "was planned but not executed"; its code does not do that. The first version of this test expected the docstring's behavior and failed; it now expects what the code does.
7. **The daemon ignores failures from before its very first start** (its log on first start: "No cursor for event type DagsterEventType.RUN_FAILURE, ignoring older events"). Not tested further.

## Evidence

EVIDENCE_PLACEHOLDER

## Not covered

- A failing dbt test as the fault (finding 3).
- A run that does not start within 180 s (`start_timeout_seconds`).
- Schedules and sensors: the daemon runs them, but none is defined.
- arm64: not run.

## Waiting on the founder

1. **The settings' values** (proposals): one run at a time; up to two retries, at once; a runtime limit of 30 minutes. The limit also bounds how long a dead run holds the queue; a larger dataset needs a larger limit.
2. The usual review and merge of this PR.

## Next

- W7 "dbt/dlt metadata extractors": the dlt ingestion as Dagster assets with the same `bronze/raw_*` keys, and dbt's and dlt's metadata collected for lineage.
