"""Check the snapshots in the run reports against the catalog (ADR-0015 validation item 6).

Runs in the ingest container (PyIceberg from its package directory, the
ingestion's configuration and secret files, the dlt-runs volume), after the
integration test's loads. Reads the catalog's metadata and, for the cross-check
only, the `_dlt_load_id` column; writes nothing. Prints TAP-style lines ("ok" /
"not ok") and "#" notes; exits 1 on any failure. Never prints a secret.

For every table of every run report:
- the report's one new snapshot is "exact" and is in the table's history with
  the same parent, commit time and operation, and it follows the snapshot that
  was current before the load;
- cross-check (test only, ADR-0015 decision 3): the rows that this snapshot
  added carry the report's load ID in `_dlt_load_id`, and as many as the report
  lists; its parent holds none of them.
No snapshot is claimed by two reports. Snapshots that no report claims (left by
the loads that the test kills) are counted as a note.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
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


def committed_at(timestamp_ms: int) -> str:
    moment = dt.datetime.fromtimestamp(timestamp_ms // 1000, dt.UTC) + dt.timedelta(milliseconds=timestamp_ms % 1000)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def rows_with(table: Any, snapshot_id: int | None, load_id: str) -> int:
    if snapshot_id is None:
        return 0
    column = table.scan(snapshot_id=snapshot_id, selected_fields=("_dlt_load_id",)).to_arrow().column(0)
    return sum(1 for value in column.to_pylist() if str(value) == load_id)


def main() -> int:
    config = ingest.load_config(ingest.DEFAULT_CONFIG)
    props = ingest.catalog_properties(config, Path("/run/secrets"))
    catalog = ingest.open_catalog(config, props)
    dataset = config["bronze"]["dataset"]
    reports = sorted((RUNS / config["bronze"]["pipeline_name"]).glob(f"*/{ingest.RUN_REPORT_FILE}"))
    report(bool(reports), f"{len(reports)} run reports to check")

    tables: dict[str, Any] = {}
    claimed: dict[tuple[str, int], str] = {}
    checked = 0
    for path in reports:
        load = json.loads(path.read_text(encoding="utf-8"))
        load_id = load["load_id"]
        report(load["format_version"] == 2, f"{load_id}: report format version 2")
        for entry in load["tables"]:
            name, snaps = entry["name"], entry["snapshots"]
            where = f"{load_id} {name}"
            if name not in tables:
                tables[name] = catalog.load_table((dataset, name))
            table = tables[name]
            history = {s.snapshot_id: s for s in table.metadata.snapshots}
            new = snaps["new"]
            if not (snaps["confidence"] == "exact" and snaps["chain_complete"] and len(new) == 1):
                report(False, f"{where}: one exact new snapshot (got {snaps['confidence']}, {len(new)} new)")
                continue
            ours = new[0]
            sid = ours["snapshot_id"]
            actual = history.get(sid)
            if actual is None:
                report(False, f"{where}: snapshot {sid} is in the table's history")
                continue
            info = ingest.snapshot_info(actual)
            same = (
                snaps["table_uuid"] == str(table.metadata.table_uuid)
                and snaps["after"] == sid
                and snaps["before"] == ours["parent_snapshot_id"] == info.parent_id
                and ours["committed_at"] == committed_at(info.timestamp_ms)
                and ours["operation"] == info.operation
                and ours["added_records"] == info.added_records == entry["rows"]
            )
            report(same, f"{where}: snapshot {sid} equals the catalog's record (parent, time, operation, rows)")
            before = rows_with(table, info.parent_id, load_id)
            added = rows_with(table, sid, load_id) - before
            report(
                added == entry["rows"] and before == 0,
                f"{where}: cross-check, the snapshot added {added} rows of this load ID "
                f"(report {entry['rows']}), its parent {before}",
            )
            other = claimed.setdefault((name, sid), load_id)
            report(other == load_id, f"{where}: snapshot {sid} is claimed by this report only")
            checked += 1

    unclaimed = 0
    for name, table in sorted(tables.items()):
        unclaimed += sum(1 for s in table.metadata.snapshots if (name, s.snapshot_id) not in claimed)
    print(f"# {checked} table loads checked; {unclaimed} Bronze snapshot(s) claimed by no report (killed loads)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
