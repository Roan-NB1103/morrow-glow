# W5: incremental load into Bronze

- Date: 2026-12-11
- PR: [#37](https://github.com/Roan-NB1103/morrow-glow/pull/37) (draft), based on `main`
- Milestone: M2 (approved), roadmap W5, fourth deliverable

## Acceptance test

1. `ingest.py sync` loads every delivered batch, oldest first. A second `sync`, or `load` of a batch that is already loaded, loads nothing and leaves Bronze unchanged (same row counts, same snapshot IDs).
2. Batches delivered later are loaded by the next `sync`, and only those.
3. Late-arriving orders (placed on one day, delivered in a later batch) are in Bronze: their count equals the generator's ground truth.
4. Refusals load nothing:
   - a tampered batch stops `sync` (exit 1);
   - a changed file of a batch that is already loaded is a conflict (`load` and `status` exit 1);
   - a wrong catalog secret stops `sync` (exit 2).
5. After a failure between two tables of a batch, the next `sync` loads only the missing tables (unit test, simulated failure).
6. The earlier checks still hold: dlt telemetry off, simplejson instead of orjson, no lookup or connection outside the stack, no secret in any output or log, and every Bronze row equal to its source line.

## Result

All six hold on linux/amd64:

- `demo/ingestion/tests/integration.sh`: 84 checks, 0 failures. It delivers days 1 to 5 first, then days 6 to 9. It found 18 late-arriving orders in Bronze, and the ground truth says 18. Re-run with the fix below (commit cb041ff): 84 checks, 0 failures. The capture saw DNS lookups only of `polaris` and `rustfs`, and the control connection to 192.0.2.1.
- 38 unit tests pass on Python 3.11.15, 3.12.13, 3.13.18 and 3.14.6 (39 with the fix below). ruff, and mypy `--strict`, pass.
- `tools/license_watch.py`: 30 entries, 0 failures. Link and anchor check over all Markdown files: 0 problems.

## Design

- **What Bronze holds is read from Bronze.** For each table, the rows are counted per source file and SHA-256 (the provenance columns added by #35). Each file of a batch is then loaded, pending or a conflict (see `demo/ingestion/README.md`, "Incremental load").
- **Not dlt's state.** dlt keeps its state in files beside the tables. A load that stopped after some tables but before that state was saved would leave the two disagreeing.
- **Not a timestamp cursor.** A late-arriving order reaches a later batch with its original, older `updated_at`, so a cursor on `updated_at` would skip it.
- **One commit per table.** In dlt 1.33.0, all rows of one table in one run are one Iceberg append (read in dlt's source). A table therefore holds all of a batch's rows or none.
- **A new dlt working directory for every run** (added after the PR was opened). dlt loads a package left in its working directory by an interrupted run before anything new, and ignores the new data in that run. After a crash in which the catalog had applied an append that dlt had not recorded, that package appended the same rows again: the crash test of the next deliverable found 3 rows of `raw_customers` twice. `run_dlt` now uses a new, empty working directory each time and removes it; a unit test checks this.

## What is in the PR

- `demo/ingestion/ingest.py`: new commands `sync` and `status`; `load` now loads only the pending files of a batch.
- `demo/ingestion/tests/test_ingest.py`: 12 new unit tests: 11 for the incremental load, 1 for the dlt working directory.
- `demo/ingestion/tests/integration.sh` and `check_bronze.py`: two-step delivery, repeats, refusals and the late-arrival check.
- `demo/ingestion/README.md`, `demo/README.md` and `README.md`: the new state.

## Limitations

- **One load at a time.** Two loads running at the same time could both append the same file. Dagster (W7) is planned to allow one run at a time; until then, run one command at a time.
- **Real interruptions are not tested yet.** The failure between two tables is simulated in the unit tests. A test that interrupts a real load is the next deliverable (idempotency and failure fixture).
- **Cost.** Each command reads two columns of every Bronze table. Fine at demo sizes; large tables would need another way (not built).
- The end-to-end test is not in CI yet, and linux/arm64 is not tested.

## Waiting on the founder

- Review this PR. It is independent of the status PR #36.
- As before: move the staged `.github/workflows-pending/demo.yml` into `.github/workflows/` so that the unit tests run in CI.
