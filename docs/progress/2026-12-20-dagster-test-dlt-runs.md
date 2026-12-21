# Dagster integration test: prepare the dlt-runs volume before loading

- Date: 2026-12-20
- PR: #72 (draft), branch `claude/m2-dagster-test-dlt-runs`, from `main`; independent of every open PR
- Milestone: M2 (approved), W7 "Dagster assets" and "run/failure/retry": their end-to-end test
- Goal it serves: the Dagster test is the end-to-end check that the asset graph reflects actual runs (M2's exit criterion). It must run on `main`.

## What was wrong

Found on 2026-12-20 while checking the change data capture work, then reproduced on `main` (71668f3): `demo/dagster/tests/integration.sh` fails its third check.

```text
not ok - Bronze: all 9 days loaded
#   error: runs directory /var/lib/mg-dlt-runs: not writable
```

Since #58, the ingestion writes a run report per load to the `dlt-runs` volume. The one-shot service `dlt-runs-init` gives that volume to the ingest container's user; `scripts/ingest.sh` and the ingestion and dbt integration tests run it before `load` and `sync`. The Dagster test runs the ingest service directly with `--no-deps`, so `dlt-runs-init` never ran. The test's last change (#59) came from a branch that did not have the volume yet, and the two met only in `main`.

## Change

`demo/dagster/tests/integration.sh` runs `dlt-runs-init` before `ingest sync`, as `scripts/ingest.sh` does.

## Second change: wait until Dagster has recorded a failure

Found on 2026-12-20 in a later run of the same test (on the change data capture branches, with the first change): one check failed although the behavior it checks happened.

```text
ok - run monitoring marked the run failed 55 s after it started (limit 40 s; ...)
not ok - it is marked for a retry (dagster/will_retry true)
ok - the daemon launched 1 retry of the failed run, ended 26 s later
```

Dagster 1.13.33 records a failed run in two writes: `DagsterInstance.handle_new_event` first stores the status, then adds the tag `dagster/will_retry` (`dagster/_core/instance/methods/event_methods.py`). The checker read the run once, as soon as it saw `FAILURE`, and could fall between the two. The daemon did retry the run, which it does only when that tag is true, so the check failed on timing, not on behavior. The race has been in the test since #51; earlier runs read the run after both writes.

`tests/check_assets.py` now reads a failed run again until it carries `dagster/will_retry`, for at most 30 s (`settled`), before checking it, in the two checks that read that tag right after the run fails (`failed`, `killed`). The checks themselves are unchanged.

## Acceptance test

`demo/dagster/tests/integration.sh` passes on `main` with this change.

## Evidence

Local runs on 2026-12-20: Docker 29.9.3, Compose 5.7.1, linux/amd64, as root, with the dbt, ingestion and Dagster installs reused (`MG_DBT_RUNTIME`, `MG_INGEST_SITE`, `MG_DAGSTER_SITE`).

```text
main 71668f3, without this change (the test stops at its first failure):
  ok - dg check defs passes with no network; ...
  ok - Playground stack, then the code location, the daemon and the read-only webserver ... start
  not ok - Bronze: all 9 days loaded
  #   error: runs directory /var/lib/mg-dlt-runs: not writable
  exit 1

main 71668f3 with this change (088c28f):
  169 ok, 0 not ok, exit 0
  # all checks passed
```

No workflow runs this test: neither the active `ci.yml` nor the staged workflows in `.github/workflows-pending/` call `demo/dagster/tests/integration.sh`. That is how the break went unnoticed.

## Waiting on the founder

- Review; independent of the other open PRs.
- Whether a workflow should run this test (a workflow change; the agent would stage it in `.github/workflows-pending/`). It needs Docker and about ten minutes.
