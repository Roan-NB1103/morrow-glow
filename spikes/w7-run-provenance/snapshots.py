"""Dump every snapshot of the demo's Bronze, Silver and Gold tables as JSON.

Runs in the ingestion's container (PyIceberg from its package directory), with
the ingestion's configuration and secret files, through the Polaris REST
catalog: run.sh mounts this directory at /spike. Reads only.

For each table: its properties, and each snapshot's ID, parent, time, operation
and summary. For Bronze tables also the dlt load IDs (`_dlt_load_id`) that each
snapshot added, by comparing the table as of the snapshot with the table as of
its parent. Never prints a secret: the catalog properties stay in memory.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, "/opt/morrow-glow/ingestion")

import ingest  # the ingestion's own configuration and secrets handling

NAMESPACES = ("bronze", "silver", "gold")


def load_ids(table: Any, snapshot_id: int | None) -> set[str]:
    if snapshot_id is None:
        return set()
    column = table.scan(snapshot_id=snapshot_id, selected_fields=("_dlt_load_id",)).to_arrow().column(0)
    return {str(v) for v in column.unique().to_pylist()}


def dump_table(table: Any, bronze: bool) -> dict[str, Any]:
    snapshots = []
    for snap in sorted(table.metadata.snapshots, key=lambda s: (s.timestamp_ms, s.snapshot_id)):
        summary = snap.summary
        entry: dict[str, Any] = {
            "snapshot_id": snap.snapshot_id,
            "parent_snapshot_id": snap.parent_snapshot_id,
            "timestamp_ms": snap.timestamp_ms,
            "operation": summary.operation.value if summary is not None else None,
            # Summary iterates as a pydantic model; its string properties are here.
            "summary": dict(summary.additional_properties) if summary is not None else {},
        }
        if bronze:
            entry["added_load_ids"] = sorted(load_ids(table, snap.snapshot_id) - load_ids(table, snap.parent_snapshot_id))
        snapshots.append(entry)
    metadata = table.metadata
    return {
        "table_uuid": str(metadata.table_uuid),
        "properties": dict(table.properties),
        "format_version": metadata.format_version,
        "current_snapshot_id": metadata.current_snapshot_id,
        # A table that is dropped and created again starts a new metadata log.
        "metadata_log_entries": len(metadata.metadata_log),
        "snapshots": snapshots,
    }


def main() -> int:
    from pyiceberg.catalog import load_catalog

    config = ingest.load_config(ingest.DEFAULT_CONFIG)
    props = ingest.catalog_properties(config, Path("/run/secrets"))
    catalog = load_catalog(config["catalog"]["warehouse"], **props)
    out: dict[str, Any] = {}
    for namespace in NAMESPACES:
        for identifier in sorted(catalog.list_tables(namespace)):
            name = ".".join(identifier)
            out[name] = dump_table(catalog.load_table(identifier), bronze=namespace == "bronze")
    json.dump(out, sys.stdout, indent=2, sort_keys=True)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
