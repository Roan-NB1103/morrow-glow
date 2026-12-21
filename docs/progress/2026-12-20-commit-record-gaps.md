# Commit records after table maintenance: test cases and known issues

- Date: 2026-12-20
- PR: [#70](https://github.com/Roan-NB1103/morrow-glow/pull/70) (draft), branch `claude/m2-commit-record-gaps`, from `main` (71668f3, with #67)
- Milestone: M2 (approved), change data capture stage 1 (added before M3 by ADR-0016 decision 6), item 2: the commit records of #67
- Goal it serves: Silver's record time (when the platform learned of each change) must be right, or the gap must be visible. In the finished product, Bronze tables get routine Iceberg maintenance (snapshot expiry, compaction), so the cases below are expected in production, not only in tests.

## Founder decision (2026-12-20, in the agent session)

When the founder accepted #67, they decided that a load whose commit record cannot be derived needs only two things for now:

- test cases that show the behaviour;
- a known issue in the documentation.

A repair is not built now. This PR does both.

## Acceptance test

1. Unit tests run each table-maintenance case on real PyIceberg 0.12 tables in the SQLite catalog, between a load's commit and its record:
   - snapshot expiry;
   - a rewrite of several loads;
   - a rewrite of exactly one load.
2. For the first two cases, the tests check the following:
   - the load gets no record;
   - the reason names the load;
   - the other loads are recorded;
   - every later fill stops again;
   - recorded loads keep their records.
3. Removing a check from `ingest.py` makes a test fail.
4. `demo/ingestion/README.md` states each case and its known issue, the operating rule until a repair exists, and the planned connection points.

## What the tests found

| Case | Behaviour | Status |
|---|---|---|
| Snapshot expiry of an unrecorded load. Iceberg never expires the current snapshot, so a later commit comes first | No record: `snapshot … is no longer in the table's metadata`. Every later `load` and `sync` stops before loading. A record outlives its snapshot | Stops, as designed; no repair command |
| A rewrite of several loads: Spark/Trino compaction (`replace`, hand-made metadata), or PyIceberg `overwrite` (a `delete`, then an `append`) | No record: `has operation replace, not append`, or `also added rows of 1 other load(s)`. Later loads are recorded as usual | Stops, as designed |
| A rewrite of exactly one unrecorded load by a delete and an append (PyIceberg `overwrite` with a filter on its load ID) | **Not caught.** The record gets the rewrite's snapshot and time | Known issue; the test asserts today's behaviour |
| After any rewrite | The rewritten files are read again for every later record (the test counts 2 files read for one new load) | Known cost; it grows with the table's size |

The one-load rewrite also breaks the Bronze contract (append-only). Nothing runs maintenance on Bronze today.

## Vendor practice used

- **Iceberg snapshot retention.** The defaults are `history.expire.max-snapshot-age-ms` 432000000 (5 days) and `history.expire.min-snapshots-to-keep` 1. Branch heads are never expired. Sources: Iceberg configuration docs, the table spec's snapshot-retention policy, and PyIceberg's `ExpireSnapshots`, which skips protected snapshots.
- **Operating rule** until a repair exists: run maintenance on a Bronze table only when `status` shows `loads_without_commit_record: []`, and keep at least the default retention. In Iceberg's guidance, routine maintenance (snapshot expiry, compaction) is recommended for tables that receive frequent commits. That is why the rule is needed.
- **Compaction is `replace`.** The table spec defines the `replace` operation as files added and removed without changing table data, that is, compaction. PyIceberg 0.12 has no compaction; its `overwrite` commits a `delete` and an `append`.

## Planned connection points (not in this PR)

- A repair that writes a record under a `rule` of its own, so that Silver can tell it from `iceberg-added-files/v1`.
- A check that the snapshot found does not follow one that removed rows of the same load. This would turn the one-load rewrite into a stop.
- Skipping rewritten files once they have been read, so that the cost follows the new loads again.

## Evidence

```text
python3 -m unittest discover -s demo/ingestion/tests       94 OK, 7 skipped without PyIceberg (91 before)
  with PyIceberg 0.12.0, SQLAlchemy 2.1.10, PyArrow 26.0.1 94 OK, no ResourceWarning (the catalog's engine
                                                           is disposed after each test)
negative controls                                          no check that the snapshot is still in the
                                                           metadata: 1 fail; no check for other loads in the
                                                           snapshot: 1 fail; restored: OK
ruff check / ruff format --check                           clean
```

No end-to-end run. The change adds unit tests and documentation only; `ingest.py` is unchanged.

## Revision 2026-12-21: brought up to date with `main`

`main` moved on with #68, #71 and #73, and `demo/ingestion/README.md` conflicted. The resolution keeps `main`'s text (Silver's `has_commit_records` test, full loads, capture modes) and adds this change's maintenance cases and cost note in place of `main`'s short note on compaction and expiry. `python3 -m unittest discover -s demo/ingestion/tests`: 110 tests OK with PyIceberg installed, and OK with the 7 PyIceberg tests skipped without it.
