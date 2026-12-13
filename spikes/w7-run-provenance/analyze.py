"""Tie the demo's Iceberg snapshots to the runs that produced them (run.sh step 4).

Reads run.sh's work directory:
  snapshots.json        every snapshot of every Bronze, Silver and Gold table
  snapshots1.json       the same after the first run (optional)
  sync{1,2}.json        what `ingest.py sync` loaded, with dlt's load IDs
  sync{1,2}.start/.end  when each sync ran (host clock, seconds)
  run{1,2}.json         each Dagster run's status, start and end
  run{1,2}.id           each Dagster run's ID
  dbt/**/run_results.json, manifest.json   dbt's artifacts of each run

Prints TAP-style lines (ok / not ok) for the properties an execution-lineage
record could rely on, and "#" lines with what was measured; writes the same as
JSON to --out. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

RUN_DIR = re.compile(r"[A-Za-z0-9_]+-([0-9a-f]{7})-[0-9a-f]{7}")
COUNT_KEY = re.compile(r"^(added|deleted|removed|changed|total)-")


class Report:
    def __init__(self) -> None:
        self.checks: list[dict[str, Any]] = []
        self.facts: dict[str, Any] = {}

    def check(self, passed: bool, text: str, detail: Any = None) -> None:
        print(("ok - " if passed else "not ok - ") + text)
        self.checks.append({"ok": passed, "text": text, "detail": detail})

    def fact(self, name: str, value: Any, text: str) -> None:
        print(f"# {text}")
        self.facts[name] = value


def iso_ms(text: str) -> int:
    return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() * 1000)


def load_run(work: Path, n: int) -> dict[str, Any]:
    """Dagster's run status (check_assets.py wait), with the run ID from run{n}.id."""
    run: dict[str, Any] = json.loads((work / f"run{n}.json").read_text())
    id_file = work / f"run{n}.id"
    if id_file.exists():
        run["runId"] = id_file.read_text().strip()
    if not run.get("runId"):
        raise SystemExit(f"{work}/run{n}.id: the Dagster run ID is missing")
    return run


def load(work: Path) -> dict[str, Any]:
    phases = []
    for n in (1, 2):
        phases.append(
            {
                "sync": json.loads((work / f"sync{n}.json").read_text()),
                "sync_start_ms": int(float((work / f"sync{n}.start").read_text()) * 1000),
                "sync_end_ms": int(float((work / f"sync{n}.end").read_text()) * 1000),
                "run": load_run(work, n),
            }
        )
    dbt_runs = {}
    for results in sorted((work / "dbt").rglob("run_results.json")):
        match = RUN_DIR.fullmatch(results.parent.name)
        if not match:
            continue
        manifest = results.parent / "manifest.json"
        dbt_runs[match.group(1)] = {
            "dir": results.parent.name,
            "run_results": json.loads(results.read_text()),
            "manifest": json.loads(manifest.read_text()) if manifest.exists() else None,
        }
    first = work / "snapshots1.json"
    return {
        "snapshots": json.loads((work / "snapshots.json").read_text()),
        "snapshots1": json.loads(first.read_text()) if first.exists() else None,
        "phases": phases,
        "dbt": dbt_runs,
    }


def table_identity(report: Report, data: dict[str, Any]) -> None:
    """Does each table keep its table-uuid and its earlier snapshots from one run to the next?"""
    first = data["snapshots1"]
    if first is None:
        report.fact("table_identity", None, "table identity across runs: not measured (no snapshots1.json)")
        return
    final = data["snapshots"]
    new_uuid = sorted(n for n in first if n in final and first[n]["table_uuid"] != final[n]["table_uuid"])
    lost = sorted(
        n
        for n in first
        if n in final
        and not {s["snapshot_id"] for s in first[n]["snapshots"]} <= {s["snapshot_id"] for s in final[n]["snapshots"]}
    )
    report.fact(
        "table_identity",
        {"tables": len(first), "new_table_uuid": new_uuid, "earlier_snapshots_gone": lost},
        f"table identity across runs: {len(first)} tables after the first run; a new table-uuid after the second: "
        f"{len(new_uuid)} {new_uuid}; earlier snapshots no longer in the history: {len(lost)} {lost}",
    )


def summary_keys(report: Report, tables: dict[str, Any]) -> None:
    by_namespace: dict[str, Counter[str]] = defaultdict(Counter)
    values: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    props: dict[str, set[str]] = defaultdict(set)
    for name, table in tables.items():
        namespace = name.split(".")[0]
        props[namespace].update(table["properties"])
        for snap in table["snapshots"]:
            for key, value in snap["summary"].items():
                by_namespace[namespace][key] += 1
                if not COUNT_KEY.match(key):
                    values[namespace][key].add(str(value))
    for namespace in sorted(by_namespace):
        keys = sorted(by_namespace[namespace])
        report.fact(f"summary_keys.{namespace}", keys, f"{namespace}: snapshot summary keys: {', '.join(keys)}")
        other = {k: sorted(v)[:5] for k, v in sorted(values[namespace].items())}
        report.fact(f"summary_values.{namespace}", other, f"{namespace}: summary values other than counts: {json.dumps(other)}")
        report.fact(
            f"table_properties.{namespace}",
            sorted(props[namespace]),
            f"{namespace}: table property keys: {', '.join(sorted(props[namespace]))}",
        )


def run_ids_in_metadata(report: Report, data: dict[str, Any]) -> None:
    """Does any snapshot summary or table property hold a run identifier?"""
    ids = set()
    for phase in data["phases"]:
        ids.add(phase["run"]["runId"])
        for batch in phase["sync"]["loaded"]:
            ids.update(batch["load_ids"])
    for run in data["dbt"].values():
        ids.add(run["run_results"].get("metadata", {}).get("invocation_id", ""))
    ids.discard("")
    hits = []
    for name, table in data["snapshots"].items():
        texts = [str(v) for v in table["properties"].values()]
        for snap in table["snapshots"]:
            texts += [str(v) for v in snap["summary"].values()]
        hits += [(name, t) for t in texts if any(i in t for i in ids)]
    report.fact(
        "ids_in_metadata",
        hits[:10],
        f"snapshot summaries and table properties holding a dlt load ID, Dagster run ID or dbt invocation ID: "
        f"{len(hits)} ({len(ids)} IDs searched)",
    )


def bronze(report: Report, data: dict[str, Any]) -> None:
    reported: dict[str, set[str]] = defaultdict(set)  # table -> load IDs that sync reported for it
    windows: list[tuple[int, int]] = []
    for phase in data["phases"]:
        windows.append((phase["sync_start_ms"], phase["sync_end_ms"]))
        for batch in phase["sync"]["loaded"]:
            for table in batch["loaded"]:
                reported[table].update(batch["load_ids"])
    single, multiple, none, unknown, outside = 0, [], [], [], []
    seen: dict[str, Counter[str]] = defaultdict(Counter)
    total = 0
    for name, table in sorted(data["snapshots"].items()):
        if not name.startswith("bronze."):
            continue
        for snap in table["snapshots"]:
            total += 1
            added = snap["added_load_ids"]
            if len(added) == 1:
                single += 1
            elif added:
                multiple.append((name, snap["snapshot_id"], added))
            else:
                none.append((name, snap["snapshot_id"], snap["operation"]))
            for load_id in added:
                seen[name][load_id] += 1
                if load_id not in reported[name]:
                    unknown.append((name, load_id))
            if not any(start <= snap["timestamp_ms"] <= end for start, end in windows):
                outside.append((name, snap["snapshot_id"]))
    report.fact("bronze_snapshots", total, f"bronze: {total} snapshots in {len(reported)} tables")
    report.check(
        single == total,
        f"bronze: each snapshot added the rows of exactly one dlt load ({single} of {total})",
        {"several": multiple, "none": none},
    )
    report.check(not unknown, "bronze: every load ID found in a snapshot is one that `ingest.py sync` reported", unknown)
    missing = [(t, i) for t, ids in reported.items() for i in ids if seen[t][i] != 1]
    report.check(
        not missing,
        "bronze: every load ID that sync reported for a table is in exactly one snapshot of that table",
        missing,
    )
    report.check(not outside, "bronze: every snapshot was committed while a sync ran (host clock)", outside)


def node_table(node: dict[str, Any]) -> str:
    return f"{node['schema']}.{node.get('alias') or node['name']}"


def input_tables(manifest: dict[str, Any], node: dict[str, Any]) -> list[str]:
    """The tables a model reads: its upstream models' tables and its sources' tables."""
    tables = []
    for uid in node.get("depends_on", {}).get("nodes", []):
        if uid in manifest.get("nodes", {}):
            tables.append(node_table(manifest["nodes"][uid]))
        elif uid in manifest.get("sources", {}):
            source = manifest["sources"][uid]
            tables.append(f"{source['schema']}.{source.get('identifier') or source['name']}")
    return tables


def dbt_reads(report: Report, data: dict[str, Any]) -> None:
    """Which version of each input could a model execution have read?

    The rule tested: the input's newest snapshot committed before the model's
    execute window opened. It is unambiguous only if no snapshot of the input
    is committed while the model executes.
    """
    snaps = data["snapshots"]
    pairs, with_version, empty, changed = 0, 0, [], []
    for prefix, run in sorted(data["dbt"].items()):
        manifest = run["manifest"] or {}
        for result in run["run_results"]["results"]:
            node = manifest.get("nodes", {}).get(result["unique_id"])
            execute = [t for t in result.get("timing", []) if t.get("name") == "execute"]
            if not result["unique_id"].startswith("model.") or not node or not execute:
                continue
            start, end = iso_ms(execute[0]["started_at"]), iso_ms(execute[0]["completed_at"])
            for table in input_tables(manifest, node):
                pairs += 1
                history = snaps.get(table, {}).get("snapshots", [])
                if any(s["timestamp_ms"] < start for s in history):
                    with_version += 1
                else:
                    empty.append(f"{prefix}:{result['unique_id']} <- {table}")
                changed += [f"{prefix}:{result['unique_id']} <- {table}" for s in history if start <= s["timestamp_ms"] <= end]
    report.fact(
        "dbt_inputs",
        {"pairs": pairs, "with_version_before_execute": with_version, "no_snapshot_yet": empty},
        f"dbt model inputs: {pairs} (model execution, input table) pairs; {with_version} with a snapshot committed "
        f"before the execute window; without any snapshot yet: {empty}",
    )
    report.check(not changed, "dbt: no input table got a new snapshot while a model that reads it executed", changed[:10])


def dbt_models(report: Report, data: dict[str, Any]) -> None:
    run_windows = {}
    for phase in data["phases"]:
        run = phase["run"]
        run_windows[run["runId"][:7]] = (int(run["startTime"] * 1000), int(run["endTime"] * 1000), run["runId"])
    report.check(
        sorted(data["dbt"]) == sorted(run_windows),
        f"one dbt run directory per Dagster run, named after its run ID ({len(data['dbt'])} found)",
        sorted(d["dir"] for d in data["dbt"].values()),
    )
    snaps = {name: table["snapshots"] for name, table in data["snapshots"].items() if name.split(".")[0] in ("silver", "gold")}
    claimed: dict[tuple[str, int], list[str]] = defaultdict(list)
    per_node: Counter[int] = Counter()
    no_timing = []
    adapter_keys: set[str] = set()
    materialized: Counter[str] = Counter()
    for prefix, run in sorted(data["dbt"].items()):
        manifest = run["manifest"] or {}
        nodes = manifest.get("nodes", {})
        for result in run["run_results"]["results"]:
            uid = result["unique_id"]
            if not uid.startswith("model."):
                continue
            node = nodes.get(uid, {})
            materialized[node.get("config", {}).get("materialized", "?")] += 1
            adapter_keys.update((result.get("adapter_response") or {}).keys())
            execute = [t for t in result.get("timing", []) if t.get("name") == "execute"]
            if not execute or not node:
                no_timing.append(uid)
                continue
            start, end = iso_ms(execute[0]["started_at"]), iso_ms(execute[0]["completed_at"])
            table = node_table(node)
            inside = [s["snapshot_id"] for s in snaps.get(table, []) if start <= s["timestamp_ms"] <= end]
            per_node[len(inside)] += 1
            for sid in inside:
                claimed[(table, sid)].append(f"{prefix}:{uid}")
    report.fact("dbt_materializations", dict(materialized), f"dbt models by materialization: {dict(materialized)}")
    report.fact("adapter_response_keys", sorted(adapter_keys), f"dbt adapter_response keys: {sorted(adapter_keys)}")
    report.fact(
        "snapshots_per_model_execution",
        {str(k): v for k, v in sorted(per_node.items())},
        f"snapshots of a model's table inside its execute window, per model execution: {dict(sorted(per_node.items()))}",
    )
    report.check(not no_timing, "every model result has an execute timing and a manifest node", no_timing[:10])
    total = sum(len(v) for v in snaps.values())
    unclaimed = [(t, s["snapshot_id"]) for t, ss in snaps.items() for s in ss if (t, s["snapshot_id"]) not in claimed]
    report.fact("silver_gold_snapshots", total, f"silver and gold: {total} snapshots in {len(snaps)} tables")
    report.check(
        not unclaimed,
        f"silver and gold: every snapshot falls inside the execute window of a model of its table "
        f"({total - len(unclaimed)} of {total})",
        unclaimed[:20],
    )
    ambiguous = [k for k, v in claimed.items() if len(v) > 1]
    report.check(not ambiguous, "silver and gold: no snapshot falls inside two model executions", ambiguous[:10])
    outside_runs = [
        (t, s["snapshot_id"])
        for t, ss in snaps.items()
        for s in ss
        if not any(a <= s["timestamp_ms"] <= b for a, b, _ in run_windows.values())
    ]
    report.check(not outside_runs, "silver and gold: every snapshot was committed during a Dagster run", outside_runs[:10])


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    data = load(args.work)
    report = Report()
    summary_keys(report, data["snapshots"])
    table_identity(report, data)
    run_ids_in_metadata(report, data)
    bronze(report, data)
    dbt_models(report, data)
    dbt_reads(report, data)
    args.out.write_text(json.dumps({"checks": report.checks, "facts": report.facts}, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
