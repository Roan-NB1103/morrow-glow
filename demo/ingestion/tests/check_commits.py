"""Check the commit records (ADR-0016 decision 7) against the catalog and the run reports.

Runs in the ingest container (PyIceberg from its package directory, the
ingestion's configuration and secret files, the dlt-runs volume), after the
integration test's loads, like check_snapshots.py. Reads; writes nothing.
Prints TAP-style lines ("ok" / "not ok") and "#" notes; exits 1 on any
failure. Never prints a secret.

- `<dataset>.mg_load_commits` is an Iceberg v2 table with ingest.commit_schema();
- for every Bronze table, each load ID in its rows has exactly one record for the
  table's UUID, and every record names a load ID in the table's rows;
- each record's snapshot is in the table's history with the same parent, commit
  time and operation; it added exactly the record's rows, all with its load ID
  (cross-check by scanning the snapshot and its parent);
- for every run report, each table's new snapshot is the record's snapshot;
- the loads that left no run report (killed by the test) have records too;
- no record was written before its commit.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, "/opt/morrow-glow/ingestion")

import ingest  # the ingestion's own configuration and secrets handling

RUNS = Path("/var/lib/mg-dlt-runs")
failures = 0


def report(passed: bool, text: str) -> None:
    global failures
    print(f"{'ok' if passed else 'not ok'} - {text}")
    if not passed:
        failures += 1


def load_ids(table: Any, snapshot_id: int | None) -> Counter[str]:
    if snapshot_id is None:
        return Counter()
    column = table.scan(snapshot_id=snapshot_id, selected_fields=("_dlt_load_id",)).to_arrow().column(0)
    return Counter(str(value) for value in column.to_pylist())


def main() -> int:
    import json

    config = ingest.load_config(ingest.DEFAULT_CONFIG)
    props = ingest.catalog_properties(config, Path("/run/secrets"))
    catalog = ingest.open_catalog(config, props)
    bronze = config["bronze"]
    dataset = bronze["dataset"]

    commits = catalog.load_table((dataset, ingest.COMMIT_TABLE))
    report(commits.metadata.format_version == 2, f"{dataset}.{ingest.COMMIT_TABLE}: Iceberg format version 2")
    report(commits.schema() == ingest.commit_schema(), f"{dataset}.{ingest.COMMIT_TABLE}: the schema of ingest.commit_schema()")
    records = commits.scan().to_arrow().to_pylist()
    by_key = Counter((r["table_name"], r["load_id"]) for r in records)
    record_of = {(r["table_name"], r["load_id"]): r for r in records}
    report(max(by_key.values(), default=0) == 1, f"{len(records)} records, at most one per table and load")

    reported: dict[tuple[str, str], int] = {}
    for path in sorted((RUNS / bronze["pipeline_name"]).glob(f"*/{ingest.RUN_REPORT_FILE}")):
        load = json.loads(path.read_text(encoding="utf-8"))
        for entry in load["tables"]:
            new = entry["snapshots"]["new"]
            if len(new) == 1:
                reported[(entry["name"], load["load_id"])] = new[0]["snapshot_id"]

    checked = filled = 0
    for source_table in bronze["tables"]:
        name = f"{bronze['table_prefix']}{source_table}"
        table = ingest._load_table(catalog, dataset, name)
        if table is None:
            continue
        uuid = str(table.metadata.table_uuid)
        current = table.current_snapshot()
        in_rows = set(load_ids(table, current.snapshot_id if current else None))
        recorded = {load_id for (t, load_id) in by_key if t == name}
        report(in_rows == recorded, f"{name}: a record for each of its {len(in_rows)} loads, and none for another load")
        history = {s.snapshot_id: s for s in table.metadata.snapshots}
        for load_id in sorted(in_rows & recorded):
            r = record_of[(name, load_id)]
            where = f"{name} {load_id}"
            snap = history.get(r["snapshot_id"])
            if snap is None:
                report(False, f"{where}: snapshot {r['snapshot_id']} is in the table's history")
                continue
            info = ingest.snapshot_info(snap)
            same = (
                r["table_uuid"] == uuid
                and r["parent_snapshot_id"] == info.parent_id
                and r["committed_at"] == ingest._from_ms(info.timestamp_ms)
                and r["operation"] == info.operation == "append"
                and r["rule"] == ingest.COMMIT_RULE
                and r["rows"] == info.added_records
            )
            report(same, f"{where}: record equals snapshot {info.snapshot_id} (UUID, parent, time, operation, rows)")
            added = load_ids(table, info.snapshot_id) - load_ids(table, info.parent_id)
            report(added == Counter({load_id: r["rows"]}), f"{where}: cross-check, the snapshot added {dict(added)}")
            report(r["recorded_at"] >= r["committed_at"], f"{where}: recorded after its commit")
            if (name, load_id) in reported:
                report(
                    reported[(name, load_id)] == r["snapshot_id"],
                    f"{where}: the run report names the same snapshot",
                )
            else:
                filled += 1
            checked += 1
    report(filled > 0, f"{filled} record(s) of loads that left no run report (killed loads), filled by a later run")
    print(f"# {checked} records checked; {filled} without a run report")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
