# W5: idempotency and failure fixture (crash tests for the Bronze ingestion)

- Date: 2026-12-11
- PR: [#38](https://github.com/Roan-NB1103/morrow-glow/pull/38) (draft), stacked on [#37](https://github.com/Roan-NB1103/morrow-glow/pull/37) (incremental load), because it tests `sync` and `status` from that PR
- Milestone: M2 (approved), roadmap W5, fifth and last deliverable

## Acceptance test

A real load is killed (SIGKILL) in the middle, in two places, and the next `sync` completes it without loading anything twice:

1. **Crash before a commit.** The load of day 1 is killed while its third table append is held back before it reaches the catalog. `status` then shows exactly two of day 1's tables loaded, each whole, and the rest pending, with no conflict.
2. **Crash after a commit.** A `sync` is killed after the catalog applied day 6's second table append but before the answer reached the client. `status` shows that table as loaded.
3. After each crash, the next `sync` loads the missing tables, and the Bronze check finds every source line exactly once and every table equal to the ground truth.
4. The killed processes run in the same container as the commands after them, so anything that dlt left behind is still there.
5. All earlier checks of the end-to-end test still hold.

## Result

All five hold on linux/amd64:

- `demo/ingestion/tests/integration.sh` with the fix: 88 checks, 0 failures. In both crashes, exactly two table appends were applied before the kill, and `status` reported no conflict. The capture saw DNS lookups only of `polaris`, `rustfs` and the test proxy `catalog-gate`, and the control connection to 192.0.2.1.
- The same test before the fix: 3 failures, all for `raw_customers` (see "Finding and fix").
- 7 data files in the bucket were referenced by no snapshot after the run, one per table: the files of the appends that the crashes stopped before their commit.
- 39 unit tests pass on Python 3.11.15, 3.12.13, 3.13.18 and 3.14.6. ruff, and mypy `--strict`, pass (the proxy included).

## Finding and fix

The second crash found a real bug in #37:

- When dlt finds a load package that an interrupted run left in its working directory, it loads that package first and ignores the new data in that run (dlt 1.33.0, `Pipeline.run`).
- After the crash after a commit, that package still held the append that the catalog had already applied. The next `sync` appended it again: `raw_customers` held 43 rows instead of 40, the 3 rows of `customers/2026-04-02.jsonl` twice (3 failures in the run before the fix).
- Fix, committed to #37: `run_dlt` gives dlt a new, empty working directory for every run and removes it afterwards. What Bronze holds is read from Bronze only. A unit test checks that each run gets a new, empty directory.

The documented way to run the ingestion (`scripts/ingest.sh`, a new container each time) was not affected, because each container starts with an empty `/tmp`. A long-lived worker, such as the Dagster setup planned for W7, would have been.

## How the crash is made

`demo/ingestion/tests/catalog_gate.py` is a test-only proxy in front of Polaris, started as a Compose test service on the internal network. It forwards every request until the Nth request that appends a snapshot to a table, then either does not forward it ("before") or forwards it and withholds the answer ("after"). After that it forwards nothing. Once the earlier requests have finished, it prints one line, and the test kills the ingestion process. The proxy prints table names and status codes only, never headers or bodies (the token request carries the client secret).

## What is in the PR

- `demo/ingestion/tests/catalog_gate.py` and the `catalog-gate` service in `tests/compose.test.yaml`.
- `demo/ingestion/tests/integration.sh`: the two crashes and their checks; the proxy's name is allowed in the DNS check.
- `demo/ingestion/tests/check_bronze.py`: prints the data files that no snapshot references.
- `demo/ingestion/README.md`, `demo/README.md` and `README.md`: the new state, the crash test and a new limitation.

## Limitations

- **Leftover data files.** An append writes its data files before its commit. A crash before the commit leaves them in the bucket, referenced by no snapshot, so no read sees them. Removing them (Iceberg orphan-file removal) is planned.
- **Two crash points.** The test kills the load at two commits of two batches. It does not cover a crash while dlt extracts or normalizes (nothing is committed then), or a crash of the catalog itself.
- The end-to-end test is not in CI yet; linux/arm64 is not tested.

## Waiting on the founder

- Review #37 first (this PR is stacked on it), then this PR.
- As before: move `.github/workflows-pending/demo.yml` into `.github/workflows/` so that the unit tests run in CI.
