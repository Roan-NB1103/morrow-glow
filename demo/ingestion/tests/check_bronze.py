"""Check the Bronze tables against the landing batches, as the read-only principal mg_reader.

Runs in the bronze-check container of tests/compose.test.yaml, after every batch
was loaded exactly once. Prints TAP-style lines ("ok" / "not ok") and exits 1 on
any failure. Reads secrets from /run/secrets; never prints their values.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

# The connection that ingest.py itself would use (config/defaults.env, ADR-0022).
INGESTION = Path("/opt/morrow-glow/ingestion")
sys.path.insert(0, str(INGESTION))
import ingest  # noqa: E402

CONFIG = ingest.load_config(INGESTION / "bronze.toml")
LANDING = Path("/data/landing")
SECRETS = Path("/run/secrets")
SOURCE_TABLES = ("stores", "products", "customers", "orders", "order_items", "payments", "returns")
SOURCE_TYPES = {"string", "long"}  # JSON strings and integers, kept as they arrived
COMMIT_TABLE = "mg_load_commits"  # ingest.COMMIT_TABLE; checked in detail by check_commits.py
# Change-event columns of the change-log tables (ADR-0016) and their Iceberg types.
CHANGE_COLUMNS = {"_mg_op": "string", "_mg_seq": "long", "_mg_source_ts": "string", "_mg_tx_id": "string"}

failures = 0


def report(passed: bool, text: str) -> None:
    global failures
    print(f"{'ok' if passed else 'not ok'} - {text}")
    if not passed:
        failures += 1


def secret(name: str) -> str:
    return (SECRETS / name).read_text(encoding="utf-8").strip()


def unreferenced_data_files(iceberg: Any) -> int:
    """Data files in the table's location that no snapshot references.

    An append writes its data files first and commits them afterwards. If the
    commit never happens (a crash), the files stay in the bucket; no read sees them.
    """
    from pyarrow import fs  # type: ignore[import-untyped, unused-ignore]

    s3 = fs.S3FileSystem(
        access_key=secret("rustfs_access_key"),
        secret_key=secret("rustfs_secret_key"),
        endpoint_override=CONFIG["storage"]["endpoint"].removeprefix("http://"),
        scheme="http",
        region=CONFIG["storage"]["region"],
    )
    location = iceberg.location().removeprefix("s3://").rstrip("/")
    stored = {
        f"s3://{info.path}"
        for info in s3.get_file_info(fs.FileSelector(location, recursive=True, allow_not_found=True))
        if info.type == fs.FileType.File and info.path.endswith(".parquet")
    }
    referenced = set(iceberg.inspect.all_files().column("file_path").to_pylist())
    return len(stored - referenced)


def main() -> int:
    from pyiceberg.catalog import load_catalog

    catalog = load_catalog(
        "playground",
        type="rest",
        uri=CONFIG["catalog"]["uri"],
        warehouse="playground",
        credential=f"mg_reader:{secret('polaris_reader_secret')}",
        scope="PRINCIPAL_ROLE:ALL",
        **{
            "header.X-Iceberg-Access-Delegation": "",
            "s3.endpoint": CONFIG["storage"]["endpoint"],
            "s3.access-key-id": secret("rustfs_access_key"),
            "s3.secret-access-key": secret("rustfs_secret_key"),
            "s3.region": CONFIG["storage"]["region"],
            "s3.force-virtual-addressing": "false",
        },
    )

    manifests = sorted((LANDING / "_manifests").glob("*.json"))
    last = json.loads(manifests[-1].read_text())
    truth = last["truth_through_batch"]["tables"]
    files: dict[str, dict[str, Any]] = {}
    for path in manifests:
        for entry in json.loads(path.read_text())["files"]:
            files[entry["path"]] = entry

    change_logs = set(last.get("cdc", {}).get("tables", []))
    cdc_truth = last["truth_through_batch"].get("cdc", {})
    seqs: list[int] = []
    expected_tables = {f"raw_{t}" for t in SOURCE_TABLES if truth[t]["rows"] > 0} | {COMMIT_TABLE}
    listed = {name for _, name in catalog.list_tables("bronze")}
    report(listed == expected_tables, f"namespace bronze holds exactly {sorted(expected_tables)} (found {sorted(listed)})")
    # The commit records (ADR-0016 decision 7) that Silver reads: readable by mg_reader too.
    commit_rows = catalog.load_table(("bronze", COMMIT_TABLE)).scan().to_arrow().num_rows
    report(commit_rows > 0, f"{COMMIT_TABLE}: {commit_rows} commit records readable as mg_reader")

    unreferenced = 0
    for table in SOURCE_TABLES:
        if truth[table]["rows"] == 0:
            continue
        name = f"raw_{table}"
        iceberg = catalog.load_table(("bronze", name))
        rows = iceberg.scan().to_arrow().to_pylist()

        report(iceberg.metadata.format_version == 2, f"{name}: Iceberg format version 2")
        report(
            iceberg.location().startswith("s3://warehouse/playground/bronze/"),
            f"{name}: located under the catalog's base location",
        )
        report(len(rows) == truth[table]["rows"], f"{name}: {len(rows)} rows, ground truth {truth[table]['rows']}")

        keys = Counter((r["_mg_source_file"], r["_mg_source_line"]) for r in rows)
        report(max(keys.values()) == 1, f"{name}: every source line is loaded once")
        per_file = Counter(r["_mg_source_file"] for r in rows)
        mismatched = [rel for rel, entry in files.items() if entry["table"] == table and per_file.get(rel, 0) != entry["rows"]]
        report(not mismatched, f"{name}: row count per batch file equals the manifest {mismatched or ''}")
        report(
            all(r["_mg_source_sha256"] == files[r["_mg_source_file"]]["sha256"] for r in rows),
            f"{name}: _mg_source_sha256 equals the manifest's file checksum",
        )
        report(
            all(r["_mg_batch_date"] + ".jsonl" == r["_mg_source_file"].split("/")[1] for r in rows),
            f"{name}: _mg_batch_date matches the source file",
        )

        # Raw values kept: each row's source columns equal the parsed source line,
        # types included (strings stay strings, integers stay integers).
        lines: dict[tuple[str, int], dict[str, Any]] = {}
        for rel in {r["_mg_source_file"] for r in rows}:
            for n, line in enumerate((LANDING / rel).read_text(encoding="utf-8").splitlines(), start=1):
                lines[(rel, n)] = json.loads(line)
        different = 0
        for r in rows:
            source = {k: v for k, v in r.items() if not k.startswith(("_mg_", "_dlt_"))}
            if source != lines[(r["_mg_source_file"], r["_mg_source_line"])]:
                different += 1
        report(different == 0, f"{name}: every row equals its source line ({different} differ)")

        try:
            orphans = unreferenced_data_files(iceberg)
            unreferenced += orphans
            print(f"# {name}: {orphans} data file(s) in its location that no snapshot references")
        except Exception as exc:  # noqa: BLE001 - informational only; the message could hold the endpoint
            print(f"# {name}: data files not listed ({type(exc).__name__})")

        types = {f.name: str(f.field_type) for f in iceberg.schema().fields if not f.name.startswith(("_mg_", "_dlt_"))}
        guessed = {k: v for k, v in types.items() if v not in SOURCE_TYPES}
        report(not guessed, f"{name}: source columns are string or long, no guessed types {guessed or ''}")

        columns = {f.name: str(f.field_type) for f in iceberg.schema().fields if f.name in CHANGE_COLUMNS}
        if table in change_logs:
            report(columns == CHANGE_COLUMNS, f"{name}: change-event columns {CHANGE_COLUMNS}")
            differ = sum(
                1
                for r in rows
                if (r["_mg_op"], r["_mg_seq"], r["_mg_source_ts"], r["_mg_tx_id"])
                != (r["change_op"], r["change_seq"], r["updated_at"], r["_mg_batch_date"])
            )
            report(differ == 0, f"{name}: change-event columns equal change_op, change_seq, updated_at, batch ({differ} differ)")
            ops = dict(Counter(r["_mg_op"] for r in rows))
            expected_ops = {op: n for op, n in cdc_truth["changes"][table].items() if n}
            report(ops == expected_ops and ops.get("delete", 0) > 0, f"{name}: operations {ops}, ground truth {expected_ops}")
            seqs.extend(r["_mg_seq"] for r in rows)
            late = cdc_truth.get("fixtures", {}).get("late_delete")
            if table == "customers" and late:
                hits = [r for r in rows if r["customer_id"] == late["customer_id"] and r["_mg_op"] == "delete"]
                report(
                    [(r["_mg_source_ts"], r["_mg_tx_id"]) for r in hits] == [(late["deleted_at"], late["arrival_batch_date"])],
                    f"{name}: the late delete of {late['customer_id']} keeps its source time and arrives in a later batch",
                )
        else:
            report(not columns, f"{name}: no change-event columns")
        # The capture mode each row was loaded under (bronze.toml [capture]; README.md, "Capture modes").
        mode = "change_log" if table in change_logs else "timestamp"
        capture_type = {f.name: str(f.field_type) for f in iceberg.schema().fields}.get("_mg_capture")
        modes = dict(Counter(r["_mg_capture"] for r in rows))
        report(
            capture_type == "string" and modes == {mode: len(rows)},
            f"{name}: every row records capture mode {mode} in _mg_capture {modes}",
        )

        if table == "orders":
            # Late arrivals: orders whose first ("placed") row reached a later batch
            # than the day they were placed. A load that tracked a cursor on
            # updated_at would have missed them; the batch-file ledger does not.
            late = {r["order_id"] for r in rows if r["status"] == "placed" and r["_mg_batch_date"] > r["ordered_at"][:10]}
            expected = last["truth_through_batch"]["orders"]["late_arrivals"]
            report(
                len(late) == expected and expected > 0,
                f"{name}: {len(late)} late-arriving orders, ground truth {expected}",
            )
    if change_logs:
        report(
            len(seqs) == len(set(seqs)) and min(seqs) >= 1,
            f"change logs {sorted(change_logs)}: {len(seqs)} changes, each _mg_seq once",
        )
    print(f"# {unreferenced} data file(s) in total that no snapshot references (left by interrupted appends)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
