# CDC stage 1, item 2 (part 2): commit records for the record time (ADR-0016 decision 7)

- Date: 2026-12-16
- PR: [#67](https://github.com/Roan-NB1103/morrow-glow/pull/67) (draft), branch `claude/m2-cdc-record-time`, from `main` (26277bf, with #63, #65 and #66)
- Milestone: M2 (approved), the change data capture deliverable added before M3 by ADR-0016 decision 6
- Decision record: ADR-0016 (Proposed). The founder chose option A for where Silver reads the record time in the agent session on 2026-12-16; this PR records it as decision 7 and replaces the open question of plan item 2.

## Acceptance test

From ADR-0016's plan item 2, second part (as this PR words it):

1. After each load, `bronze.mg_load_commits` holds one record per load and Bronze table: the load ID, the table and its UUID, the snapshot that added the load's rows, its parent, commit time and operation, the rows, the rule `iceberg-added-files/v1` and the time of the record.
2. The end-to-end test's two crashes leave loads without a record; `status` lists them, and the next `sync` fills them before it loads anything.
3. At the end, every load of every Bronze table has exactly one record, equal to the catalog's snapshot history and, where a run report exists, to the report.

## Design decisions

1. **Option A, as decided (decision 7).** The records are a Bronze table, so Silver and Gold stay rebuildable from the catalog alone, and the backups of ADR-0010 hold them with the tables. Not chosen: option B, dbt reads the run reports from their volume.
2. **Every record is read from the table's own metadata** (rule `iceberg-added-files/v1`), never from the command's memory or the run report. **Confirmed by the founder on 2026-12-20 in the agent session.** The ADR's earlier wording was "from the run report or else snapshot history"; this PR uses one rule for every record, written right after a load or filled after a crash, so that no record depends on the `dlt-runs` volume. The ADR text in this PR says so. Not chosen: copying the record from the run report where one exists. The end-to-end check shows that the records and the run reports agree.
3. **How a load is tied to its snapshot.** dlt 1.33.0 writes no load ID into the snapshot summary. PyIceberg 0.12's `inspect.entries()` lists the live data files of the current snapshot with the snapshot that added each; `ingest.py` reads `_dlt_load_id` from the files that recorded snapshots did not add. A record is written only when exactly one `append` snapshot, still in the metadata, added all of a load's rows and no other load's, and its `added-records` equals the load's rows. Anything else is a problem that names the load and the reason: nothing is guessed.
4. **When.** Right after each load (inside `load` and `sync`), and at the start of every `load` and `sync`, before anything is loaded, for the loads that a crash left without a record. `status` lists the loads without a record under `loads_without_commit_record`; that list does not change its exit code, because right after a crash it is expected.
5. **A record that cannot be derived stops the command, without losing the others.** The records that can be derived are written first; then exit 1 with one line per load. At the start of `sync`, this stops it before it loads anything, so that loads are never added on top of a table that something else rewrote. After a load, the data stays loaded and the next run fills the record.
6. **Keyed by table name and UUID.** A table that is dropped and created again gets records of its own, and the files of snapshots that are already recorded are not read again.
7. **The gate of the crash test is unchanged.** `catalog_gate.py` counts the commits that add a snapshot. At both crash points the fill writes nothing (Bronze is empty before the first; nothing is missing before the second), so the gate still stops the same table appends.
8. **README: the heading "Bronze contract" is back.** It was dropped by mistake in 20fe0d9 (a docs commit of #58, by the agent); the commit table is a new row of that contract.

## Evidence

- `python3 -m unittest discover -s demo/ingestion/tests`: 91 tests OK (68 before; 4 of them need PyIceberg and are skipped without it). With PyIceberg 0.12.0, dlt 1.33.0 and SQLAlchemy on the path, all 91 run and pass. New:
  - `CommitRecords` (pure): one record per load; nothing missing; five cases that cannot be told exactly (rows in no data file, rows added by two snapshots, a snapshot no longer in the metadata, an overwrite, an added-record count that differs); a snapshot with two loads; millisecond times kept.
  - `CommitRecordsInACatalog` (PyIceberg's SQL catalog on SQLite, real appends): records equal the snapshots and are written once; a load left without a record is filled later; a load split over two snapshots gets no record while the others do; a table missing after its load is a problem.
  - `IncrementalLoad`: `sync` fills first, then records each load; a load left without records is filled by the next `sync`; `load` fills first too; a record that cannot be derived stops `sync` before loading; a failed record after a load stops the `sync` and keeps the data.
- Negative controls: without the check for other loads in a snapshot, 1 test fails; without skipping recorded loads, 2 tests error; without the fill at the start of `sync`, 3 fail; reading only the first data file of a snapshot, 7 fail and 1 errors. Restored, all pass.
- `tests/integration.sh` on `small-cdc.toml`, as root with the packet capture, packages installed from hashes: 0 failures in 113 checks (2026-12-16, commit 85bfc51; the later commits change one error message and docs). After each crash, `status` lists the killed load's two committed table appends without a commit record, and the next `sync` fills exactly those two first; after the first `sync`, every load has its records. `check_commits.py`: 183 checks over 44 records (40 loads with a run report, 4 of the killed loads without one), each equal to its snapshot and to the run report, with the cross-check by scanning; the commit table has the expected schema and is readable as `mg_reader`. The other checks are unchanged: crashes, repeats, three refusals, run reports (130 snapshot checks over 9 reports and 40 table loads), change-event columns, DNS lookups only of `polaris`, `rustfs` and `catalog-gate`, no secret value in any output.
- `ruff check` and `ruff format --check` (settings in `demo/ruff.toml`): clean. `mypy --strict demo/ingestion/ingest.py`: 11 errors, all `import-not-found` for dlt, PyIceberg and pyarrow, which are not installed outside the container (7 before; the 4 new ones are new imports of the same modules).
- Pre-commit hooks passed on every commit.

## Known limitations

- Silver does not read the records yet (item 3). Silver is planned to fail a test on Bronze rows without a record rather than guess a time.
- The record time is the writer's clock: `committed_at` is the snapshot timestamp that PyIceberg in the ingest container writes, in milliseconds.
- Between a load's commit and its record, and after a crash until the next `load` or `sync`, Bronze holds rows without a record.
- Compaction or snapshot expiry before a load is recorded would make its record impossible to derive; the command stops and says so. Neither runs on Bronze today.
- Each command lists the data files of every Bronze table and reads `_dlt_load_id` from the files of unrecorded snapshots: quick at demo sizes, not measured at scale.
- Rollback: reverting this PR stops new records; `bronze.mg_load_commits` stays in the catalog until `reset.sh` or a drop by a person. Nothing else reads it yet.

## Waiting on the founder

- Review of this PR. Design decision 2 (one rule for every record, not the run report) was confirmed on 2026-12-20.
- Unchanged from #65 and still to confirm: `[cdc]` stays off in `generator.toml` until item 5, and the product delete fixture.
