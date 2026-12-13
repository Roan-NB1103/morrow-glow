# W7: run/failure/retry

- Date: 2026-12-13
- PR: [#51](https://github.com/Roan-NB1103/morrow-glow/pull/51) (draft), branch `claude/m2-run-failure-retry`, from `main` (independent)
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

`demo/dagster/tests/integration.sh`: **159 checks, all passed** (2026-12-13, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root; test project `mg-dagster-27119`).

- **Queue:** two runs launched together: the second was submitted 17 s before the first ended and started 7.0 s after it ended; no row changed.
- **Failure and retry:** with Gold refused by Polaris and the daemon stopped, the run failed with `STEP_FAILURE` after the 8 Silver models; no row changed. After the repair, the restarted daemon launched one retry: exactly the 6 Gold models and their 53 checks, all passed; Gold equals the ground truth.
- **Dead run:** the code location's container was killed during a run; the run stayed `STARTED` until run monitoring marked it failed 55 s after it started (limit 40 s). It had written 4 models and no check result. Its retry built the other 10 models and ran all 116 checks (86 of those models, 30 of the 4 written ones), all passed; Silver and Gold equal the landing files and the ground truth.
- **Fault that stays:** the run and 2 retries failed, the last marked `dagster/will_retry: false`, no third retry. After the repair a new run built all 14 models, passed 116 checks and changed no row.
- **Isolation:** the daemon holds no secret, no dbt project and no definitions, is on the internal network only and publishes no port; it looks up only `dagster-code` and opens no connection outside the stack. No secret value in any output, in every container's log (now including Dagster's three, with a control check), in the code location's 2188 files or the instance's 47 files.
- History survives `scripts/dagster.sh stop` and `up`.

Two earlier runs of the same day failed and led to fixes: run 2's retry check expected the upstream docstring's behavior (finding 6), and its secret search step broke because the script was edited while it ran (the shell reads a script as it goes). Run 1 (106 checks) had no run monitoring yet.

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
6. **A check that did not run is retried on its own.** `FROM_ASSET_FAILURE` re-runs a model only if it was not materialized or a blocking check of it failed; a check that did not run is re-run alone, against the model as it was written (upstream source, `get_keys_to_reexecute`; measured: the killed run had written 4 models and recorded none of the 116 checks, and its retry built 10 models and ran all 116 checks, 30 of them for the 4 models it did not build again). The docstring of that function says a model is also re-run when a blocking check of it "was planned but not executed"; its code does not do that. The first version of this test expected the docstring's behavior and failed; it now expects what the code does.
7. **The daemon ignores failures from before its very first start** (its log on first start: "No cursor for event type DagsterEventType.RUN_FAILURE, ignoring older events"). Not tested further.
8. **Each dbt run leaves 5.5 MB in the code location's `/tmp`** (measured: one run's target directory with manifest, run results, dbt's log, compiled SQL and dbt-oss's private index). Nothing removes it, and `/tmp` is a 512 MB tmpfs: after about 90 runs, retries included, without a restart, runs would fail (estimate, not tested). Known limitation in the README; the next deliverable (metadata extractors) decides what to keep.

## Evidence

```text
$ sudo MG_DAGSTER_SITE=… MG_DBT_RUNTIME=… MG_INGEST_SITE=… demo/dagster/tests/integration.sh
# Dagster test project mg-dagster-27119
ok - dg check defs passes with no network; dagster-dbt's copy of the dbt project has no profiles.yml
ok - Playground stack, then the code location, the daemon and the read-only webserver (scripts/dagster.sh up) start (40 s)
ok - Bronze: all 9 days loaded
ok - the webserver is published on 127.0.0.1:13050 only
ok - the webserver has no secret, no dbt project and no definitions; only the code location has the writer's secret
ok - the daemon has no secret, no dbt project and no definitions, is on the internal network only and publishes no port
ok - the webserver shows 21 assets; the manifest declares 14 models and 7 sources
ok - every dependency edge (22) is one that the manifest declares, and none is missing
ok - models are materializable assets; Bronze sources are external assets that Dagster does not run
ok - each of the manifest's 116 tests is an asset check on the model it tests
ok - run 492c6aca-5649-4a41-961d-3be233a07cac succeeded in 15 s
ok - the latest materialization of each of the 14 models is from this run
ok - all 116 asset checks (dbt tests) ran in this run and passed (116)
ok - all 18 late-arriving orders are in silver.orders
ok - row counts equal the ground truth's distinct keys per table [('customers', 21), ('order_items', 163), ('orders', 91), ('payments', 118), ('products', 8), ('returns', 13), ('stores', 3)]
# ground truth: duplicate rows in Bronze [('order_items', 24), ('orders', 31), ('payments', 15)], late arrivals 18
ok - latest order status counts equal the ground truth {'cancelled': 11, 'delivered': 54, 'placed': 8, 'shipped': 18}
ok - late-arriving orders in the landing files equal the ground truth (18)
ok - payment, refund and net totals equal the ground truth {'payments_total': '5934.30', 'refunds_total': '995.75', 'net_total': '4938.55'}
ok - price change fixture: P0001 lists its new price 29.68
ok - SCD2 fixture: C000001 is in its new segment gold (latest state)
# order lines whose local date differs from their UTC date: 16
ok - Gold row counts equal the ground truth {'fct_order_items': 163, 'fct_payments': 118, 'current customer versions': 21}
ok - net amount received (sum of fct_payments.signed_amount) equals the ground truth 4938.55
ok - the time zone case is exercised: some order lines have a local date other than the UTC date
ok - SCD2 fixture: C000001 has two versions, standard until 2026-03-31T12:00:00Z and gold (current) from then on
ok - SCD2 fixture: the lines of order O00000033 (scd2_before) resolve to the standard version
ok - SCD2 fixture: the lines of order O00000043 (scd2_after) resolve to the gold version
ok - price change fixture: P0001 lines carry the price at order time (4 at 26.99, 16 at 29.68)
ok - both runs launched at once succeeded
ok - the queue ran them one after the other: the second was submitted 17 s before the first ended and started 7.0 s after it ended
ok - after both runs every Silver and Gold row is as after the first run
ok - the fault: the writer's write privileges now cover the namespace silver only (HTTP 201 201 201 201 )
ok - with the daemon stopped, a launched run waits in the queue
ok - run 436a3a4b-b5fb-43a2-af11-a94fc24eb29e failed on a step (FAILURE, dagster/failure_reason STEP_FAILURE)
ok - it materialized the 8 Silver models and none of the 6 Gold models
ok - it is marked for a retry (dagster/will_retry true) of the assets it did not materialize (FROM_ASSET_FAILURE)
ok - after the failed run every Silver and Gold row is as after the first run
ok - the repair: the writer's write privileges cover the catalog again (HTTP 201 201 201 201 ); the daemon is started
ok - the daemon launched 1 retry of the failed run, ended 18 s later
ok - the retry names the failed run as parent and root, retry number 1
ok - the retry selects exactly the 6 models that the failed run did not materialize
ok - the retry runs the 53 checks of those models and the 0 checks of other models that the failed run planned but did not run, and no other
ok - retry 0bc01885-45d7-4518-950b-cd486c545667 succeeded and materialized the 6 models it selected and no other
ok - every model's latest materialization is from the run that materialized it last, every check's latest result from the run that ran it last, and every check passed
# order lines whose local date differs from their UTC date: 16
ok - Gold row counts equal the ground truth {'fct_order_items': 163, 'fct_payments': 118, 'current customer versions': 21}
ok - net amount received (sum of fct_payments.signed_amount) equals the ground truth 4938.55
ok - the time zone case is exercised: some order lines have a local date other than the UTC date
ok - SCD2 fixture: C000001 has two versions, standard until 2026-03-31T12:00:00Z and gold (current) from then on
ok - SCD2 fixture: the lines of order O00000033 (scd2_before) resolve to the standard version
ok - SCD2 fixture: the lines of order O00000043 (scd2_after) resolve to the gold version
ok - price change fixture: P0001 lines carry the price at order time (4 at 26.99, 16 at 29.68)
ok - the code location's container is killed during a run, after two models; the run still shows STARTED
ok - run monitoring marked the run failed 55 s after it started (limit 40 s; its log says it exceeded the maximum runtime)
ok - the run had materialized 4 of the 14 models when its process died
ok - it is marked for a retry (dagster/will_retry true)
ok - the daemon launched 1 retry of the failed run, ended 20 s later
ok - the retry names the failed run as parent and root, retry number 1
ok - the retry selects exactly the 10 models that the failed run did not materialize
ok - the retry runs the 86 checks of those models and the 30 checks of other models that the failed run planned but did not run, and no other
ok - retry ce7c99c8-db43-47f4-aafc-5e1b1b9362a1 succeeded and materialized the 10 models it selected and no other
ok - every model's latest materialization is from the run that materialized it last, every check's latest result from the run that ran it last, and every check passed
ok - all 18 late-arriving orders are in silver.orders
ok - row counts equal the ground truth's distinct keys per table [('customers', 21), ('order_items', 163), ('orders', 91), ('payments', 118), ('products', 8), ('returns', 13), ('stores', 3)]
# ground truth: duplicate rows in Bronze [('order_items', 24), ('orders', 31), ('payments', 15)], late arrivals 18
ok - latest order status counts equal the ground truth {'cancelled': 11, 'delivered': 54, 'placed': 8, 'shipped': 18}
ok - late-arriving orders in the landing files equal the ground truth (18)
ok - payment, refund and net totals equal the ground truth {'payments_total': '5934.30', 'refunds_total': '995.75', 'net_total': '4938.55'}
ok - price change fixture: P0001 lists its new price 29.68
ok - SCD2 fixture: C000001 is in its new segment gold (latest state)
# order lines whose local date differs from their UTC date: 16
ok - Gold row counts equal the ground truth {'fct_order_items': 163, 'fct_payments': 118, 'current customer versions': 21}
ok - net amount received (sum of fct_payments.signed_amount) equals the ground truth 4938.55
ok - the time zone case is exercised: some order lines have a local date other than the UTC date
ok - SCD2 fixture: C000001 has two versions, standard until 2026-03-31T12:00:00Z and gold (current) from then on
ok - SCD2 fixture: the lines of order O00000033 (scd2_before) resolve to the standard version
ok - SCD2 fixture: the lines of order O00000043 (scd2_after) resolve to the gold version
ok - price change fixture: P0001 lines carry the price at order time (4 at 26.99, 16 at 29.68)
ok - with the fault in place, the run and its retries all failed (3 runs)
ok - the daemon retried 2 times (max_retries 2), each retry the child of the one before; the last is marked dagster/will_retry false and no further retry came within 20 s
ok - run be2f7722-60a7-4f29-b657-2816505ed127 succeeded in 13 s
ok - the latest materialization of each of the 14 models is from this run
ok - all 116 asset checks (dbt tests) ran in this run and passed (116)
ok - after the failures and retries, a new run leaves every Silver and Gold row as after the first run
ok - the webserver refuses to launch a run (POST with JSON): UnauthorizedError
ok - the webserver refuses to launch a run (POST with application/graphql): UnauthorizedError
ok - the webserver refuses to launch a run (GET): UnauthorizedError
ok - the webserver refuses to launch a run (form POST): UnauthorizedError
ok - the UI draws the asset graph in a browser and requests nothing from another origin
# DNS names looked up by dagster-code: dagster-code polaris rustfs 
# DNS names looked up by dagster-webserver: dagster-code 
# DNS names looked up by dagster-daemon: dagster-code 
ok - the code location looks up only polaris, rustfs and itself; the webserver and the daemon only the code location
ok - no container opens a connection outside the stack network: no telemetry, no update check
ok - no secret value in any output, log, the code location's 2188 files outside its profile or the instance's 47 files
ok - after scripts/dagster.sh stop and up, the webserver still shows the first, the failed and the last run, the latest materializations and checks
# all checks passed
```

The 70 lines that compare each Silver and Gold table row by row (`ok - silver.<table>: …`, `ok - gold.<table>: …`) are left out above; all passed. Also run: `ruff check` and `ruff format --check` (clean), `shellcheck demo/dagster/tests/integration.sh` (clean), `pre-commit run --from-ref origin/main --to-ref HEAD` (passed).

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
