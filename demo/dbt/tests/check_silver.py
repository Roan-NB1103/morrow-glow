"""Check the Silver tables against the landing files and the generator's ground truth.

Used by tests/integration.sh (README.md, "Tests"). Standard library only.

  check_silver.py dump-sql [--suffix S]
      Print the SQL that dumps every Silver table (namespace silver, or
      silver<S> for a rebuild, scripts/rebuild.sh), one JSON object per row with each value written as in the landing files,
      for `dbt show --output json`.
  check_silver.py types-sql
      Print the SQL that lists the Silver tables' column types.
  check_silver.py check --landing DIR --dump FILE [--types FILE] [--batches D1,D2,...] [--truth]
      Compare a dump with what the landing files say Silver must hold, given
      the batches loaded (default: all): for each key of a timestamp source,
      the row with the latest updated_at; for a change log (ADR-0016), the
      current state after the latest change; for customers and products every
      version (every change of a change log, deletes included; every distinct
      updated_at and attributes of a timestamp source). With --truth, also compare with the ground truth in the
      manifest of the latest batch (only meaningful when every batch up to it
      is loaded). Prints TAP-style lines; exits 1 if any check fails.

The expected rows are computed here, independently of the dbt models: a plain
reading of the landing files, not a second copy of the SQL. The record time of
each change is checked against the commit records in bronze.mg_load_commits,
which the dump includes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

# table: (key, source columns in landing order, timestamp columns, money columns, date columns)
TABLES: dict[str, tuple[str, list[str], set[str], set[str], set[str]]] = {
    "stores": (
        "store_id",
        ["store_id", "store_name", "store_type", "timezone", "opened_on", "updated_at"],
        {"updated_at"},
        set(),
        {"opened_on"},
    ),
    "products": (
        "product_id",
        ["product_id", "product_name", "category", "unit_price", "currency", "updated_at"],
        {"updated_at"},
        {"unit_price"},
        set(),
    ),
    "customers": (
        "customer_id",
        ["customer_id", "first_name", "last_name", "email", "segment", "city", "signup_date", "created_at", "updated_at"],
        {"created_at", "updated_at"},
        set(),
        {"signup_date"},
    ),
    "orders": (
        "order_id",
        ["order_id", "customer_id", "store_id", "ordered_at", "status", "order_total", "currency", "updated_at"],
        {"ordered_at", "updated_at"},
        {"order_total"},
        set(),
    ),
    "order_items": (
        "order_item_id",
        ["order_item_id", "order_id", "line_number", "product_id", "quantity", "unit_price", "line_amount", "updated_at"],
        {"updated_at"},
        {"unit_price", "line_amount"},
        set(),
    ),
    "payments": (
        "payment_id",
        ["payment_id", "order_id", "payment_type", "method", "amount", "currency", "paid_at", "updated_at"],
        {"paid_at", "updated_at"},
        {"amount"},
        set(),
    ),
    "returns": (
        "return_id",
        ["return_id", "order_item_id", "order_id", "quantity", "reason", "refund_amount", "returned_at", "updated_at"],
        {"returned_at", "updated_at"},
        {"refund_amount"},
        set(),
    ),
}
PROVENANCE = ["_mg_batch_date", "_mg_source_file", "_mg_source_line"]
TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
RECORD_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%gZ"  # milliseconds, as the commit records keep them

# The tables whose source can be a change log: the generator's [cdc] writes
# customers and products with change_op and change_seq, and its manifest lists
# them under "cdc" (each Bronze row records its mode in _mg_capture).
CHANGE_LOGS = ("customers", "products")
# Columns of the current state, compared with what the landing files say.
STATE = ["is_deleted", "deleted_at", "_mg_seq"]
# Columns compared with the commit records: the load and its record time.
RECORD = ["_dlt_load_id", "_mg_committed_at"]
# The capture mode and segment of each row (README.md, "Capture modes").
CAPTURE = ["_mg_capture", "_mg_capture_segment"]
# versions table: (Silver table of the entity, version key, columns before provenance, attributes in the version key)
VERSIONS: dict[str, tuple[str, str, list[str], list[str]]] = {
    "customer_versions": (
        "customers",
        "customer_version_id",
        ["customer_id", "segment", "city", "signup_date", "created_at", "updated_at"],
        ["segment", "city", "signup_date", "created_at"],
    ),
    "product_versions": (
        "products",
        "product_version_id",
        ["product_id", "product_name", "category", "unit_price", "currency", "updated_at"],
        ["product_name", "category", "unit_price", "currency"],
    ),
}
CHANGE = ["_mg_op", "_mg_seq"]
COMMITS = "_commits"  # the commit records in the dump


def dumped_columns(table: str) -> list[str]:
    """The columns of a Silver table that the dump holds, in model order."""
    if table in VERSIONS:
        _, key, columns, _attributes = VERSIONS[table]
        return [key, *columns, *PROVENANCE, *CHANGE, *RECORD, *CAPTURE]
    return TABLES[table][1] + PROVENANCE + STATE + RECORD + CAPTURE


def base_table(table: str) -> str:
    return VERSIONS[table][0] if table in VERSIONS else table


def dump_sql(suffix: str = "") -> str:
    parts = []
    for table in [*TABLES, *VERSIONS]:
        key = VERSIONS[table][1] if table in VERSIONS else TABLES[table][0]
        _, _, timestamps, money, dates = TABLES[base_table(table)]
        fields = []
        for column in dumped_columns(table):
            if column == "_mg_committed_at":
                expr = f"strftime({column}, '{RECORD_TIME_FORMAT}')"
            elif column in timestamps or column == "deleted_at":
                expr = f"strftime({column}, '{TIMESTAMP_FORMAT}')"
            elif column in money or column in dates or column == "_mg_batch_date":
                expr = f"cast({column} as varchar)"
            else:
                expr = column
            fields.append(f"{column} := {expr}")
        parts.append(
            f"select '{table}' as t, {key} as k, to_json(struct_pack({', '.join(fields)}))::varchar as j "
            f"from lake.silver{suffix}.{table}"
        )
    parts.append(
        f"select '{COMMITS}' as t, table_name || ' ' || load_id as k, "
        f"to_json(struct_pack(committed_at := strftime(committed_at, '{RECORD_TIME_FORMAT}')))::varchar as j "
        "from lake.bronze.mg_load_commits"
    )
    return " union all ".join(parts) + " order by t, k"


def suffix_arg(value: str) -> str:
    """A namespace suffix: empty, or an underscore and lower-case letters and digits (scripts/rebuild.sh)."""
    if value and not re.fullmatch(r"_[a-z0-9]{1,30}", value):
        raise argparse.ArgumentTypeError(f"invalid namespace suffix {value!r}")
    return value


def types_sql() -> str:
    return " union all ".join(
        f"select '{table}' as t, column_name as c, column_type as ty from (describe lake.silver.{table})"
        for table in [*TABLES, *VERSIONS]
    )


def expected_type(table: str, column: str) -> str:
    _, columns, timestamps, money, dates = TABLES[base_table(table)]
    if column in timestamps or column in {"deleted_at", "_mg_committed_at"}:
        return "TIMESTAMP WITH TIME ZONE"
    if column == "is_deleted":
        return "BOOLEAN"
    if column in money:
        return "DECIMAL(18,2)"
    if column in dates or column == "_mg_batch_date":
        return "DATE"
    if column in {"line_number", "quantity", "_mg_source_line", "_mg_seq", "_mg_capture_segment"}:
        return "BIGINT"
    return "VARCHAR"


def read_json_rows(path: Path) -> list[dict[str, Any]]:
    """The JSON array that `dbt show --output json` prints among its log lines."""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("["):
            rows: list[dict[str, Any]] = json.loads(line)
            return rows
    raise SystemExit(f"error: no JSON result in {path}")


class Report:
    def __init__(self) -> None:
        self.failures = 0

    def check(self, passed: bool, text: str, detail: str = "") -> None:
        if passed:
            print(f"ok - {text}")
        else:
            self.failures += 1
            print(f"not ok - {text}")
            if detail:
                for line in detail.splitlines()[:10]:
                    print(f"#   {line}")


def landing_rows(landing: Path, batches: list[str]) -> dict[str, list[dict[str, Any]]]:
    rows: dict[str, list[dict[str, Any]]] = {table: [] for table in TABLES}
    for table in TABLES:
        for batch in batches:
            path = landing / table / f"{batch}.jsonl"
            if not path.exists():
                continue
            with path.open(encoding="utf-8") as handle:
                for number, line in enumerate(handle, start=1):
                    row = json.loads(line)
                    row["_mg_batch_date"] = batch
                    row["_mg_source_file"] = f"{table}/{batch}.jsonl"
                    row["_mg_source_line"] = number
                    rows[table].append(row)
    return rows


def change_rank(row: dict[str, Any]) -> tuple[int, str, str, int]:
    """Order of a key's changes, latest last: by change_seq where the source has
    change events (ADR-0016), else by updated_at; ties by provenance."""
    return (row.get("change_seq") or 0, row["updated_at"], row["_mg_source_file"], row["_mg_source_line"])


def current_state(table: str, rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The current state of each key: the latest change decides whether a key is
    deleted; the latest change that is not a delete gives its attributes. Rows of
    a timestamp source are never deletes, so this is the latest row. One capture
    segment: every batch of a generator configuration has the same modes."""
    key, columns = TABLES[table][0], TABLES[table][1]
    latest: dict[str, dict[str, Any]] = {}
    state: dict[str, dict[str, Any]] = {}
    for row in rows:
        k = row[key]
        if k not in latest or change_rank(row) > change_rank(latest[k]):
            latest[k] = row
        if row.get("change_op") != "delete" and (k not in state or change_rank(row) > change_rank(state[k])):
            state[k] = row
    out: dict[str, dict[str, Any]] = {}
    for k, change in latest.items():
        deleted = change.get("change_op") == "delete"
        out[k] = (
            {c: state.get(k, {}).get(c) for c in columns}
            | {key: k, "updated_at": change["updated_at"]}
            | {c: change[c] for c in PROVENANCE}
            | {
                "is_deleted": deleted,
                "deleted_at": change["updated_at"] if deleted else None,
                "_mg_seq": change.get("change_seq"),
                "_mg_capture": capture_of(change),
                "_mg_capture_segment": 1,
            }
        )
    return out


def capture_of(row: dict[str, Any]) -> str:
    return "change_log" if "change_op" in row else "timestamp"


def attributes_digest(row: dict[str, Any], attributes: list[str]) -> str:
    """MD5 of a version's attributes as JSON, as the source wrote them (the version key's last part)."""
    text = json.dumps({a: row.get(a) for a in attributes}, separators=(",", ":"), ensure_ascii=False)
    return hashlib.md5(text.encode("utf-8"), usedforsecurity=False).hexdigest()


def versions(table: str, rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Every version: one per change of a change log (deletes as tombstones); one
    per distinct (key, updated_at, attributes) of a timestamp source, so two rows
    with the same updated_at and different attributes are two versions. Grouped
    here by those values; the version key is the documented format built from
    them (macros/silver.sql, version_key). Exact duplicates give one version, the
    last by provenance."""
    entity, version_key, columns, attributes = VERSIONS[table]
    key = TABLES[entity][0]
    chosen: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        seq = row.get("change_seq")
        identity = (row[key], seq) if seq is not None else (row[key], row["updated_at"], *(row.get(a) for a in attributes))
        current = chosen.get(identity)
        if current is None or (row["_mg_source_file"], row["_mg_source_line"]) > (
            current["_mg_source_file"],
            current["_mg_source_line"],
        ):
            chosen[identity] = row
    out: dict[str, dict[str, Any]] = {}
    for row in chosen.values():
        seq = row.get("change_seq")
        vid = f"{row[key]}#{seq}" if seq is not None else f"{row[key]}@{row['updated_at']}#{attributes_digest(row, attributes)}"
        out[vid] = (
            {version_key: vid}
            | {c: row.get(c) for c in columns + PROVENANCE}
            | {"_mg_op": row.get("change_op"), "_mg_seq": seq, "_mg_capture": capture_of(row), "_mg_capture_segment": 1}
        )
    return out


def latest_per_key(table: str, rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    key = TABLES[table][0]
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        current = latest.get(row[key])
        rank = (row["updated_at"], row["_mg_source_file"], row["_mg_source_line"])
        if current is None or rank > (current["updated_at"], current["_mg_source_file"], current["_mg_source_line"]):
            latest[row[key]] = row
    return latest


def check(args: argparse.Namespace) -> int:
    landing = Path(args.landing)
    all_batches = sorted(p.stem for p in (landing / "_manifests").glob("*.json"))
    batches = args.batches.split(",") if args.batches else all_batches
    unknown = sorted(set(batches) - set(all_batches))
    if unknown:
        raise SystemExit(f"error: no manifest for batch(es) {', '.join(unknown)}")
    dump: dict[str, dict[str, dict[str, Any]]] = {table: {} for table in [*TABLES, *VERSIONS, COMMITS]}
    for record in read_json_rows(Path(args.dump)):
        value = record["j"]
        dump[record["t"]][record["k"]] = json.loads(value) if isinstance(value, str) else value
    source = landing_rows(landing, batches)
    report = Report()

    change_logs = sorted(t for t in CHANGE_LOGS if any("change_op" in row for row in source[t]))
    print(f"# change logs with change events in the landing files: {change_logs or 'none'}")

    # 1. Each table holds one row per key: its current state after its latest
    #    change (a timestamp source: the latest version by updated_at; a change
    #    log: soft deletes keep the last known attributes), with its capture mode.
    for table, (_key, columns, *_rest) in TABLES.items():
        mode = "change log" if table in change_logs else "timestamp source"
        expected = current_state(table, source[table])
        compared = columns + PROVENANCE + STATE + CAPTURE
        what = f"the current state after the latest change ({mode})"
        compare(report, f"silver.{table}", expected, dump[table], compared, f"{len(source[table])} rows", what)

    # 1b. The versions tables: one row per change of a change log (deletes as
    #     tombstones), one per distinct updated_at and attributes of a timestamp source.
    for table, (entity, _key, _columns, _attributes) in VERSIONS.items():
        expected = versions(table, source[entity])
        compared = [c for c in dumped_columns(table) if c not in RECORD]
        compare(
            report, f"silver.{table}", expected, dump[table], compared, f"{len(source[entity])} rows", "one version per change"
        )

    # 1c. Record time: every row carries the commit time of the Bronze load that
    #     brought its change (bronze.mg_load_commits).
    for table in [*TABLES, *VERSIONS]:
        bronze = f"raw_{base_table(table)}"
        rows = dump[table]
        wrong_time = [
            k
            for k, row in sorted(rows.items())
            if row.get("_mg_committed_at") is None
            or row["_mg_committed_at"] != dump[COMMITS].get(f"{bronze} {row['_dlt_load_id']}", {}).get("committed_at")
        ]
        loads = {row["_dlt_load_id"] for row in rows.values()}
        detail = f"{wrong_time[0]}: {json.dumps(rows[wrong_time[0]])}" if wrong_time else ""
        # Empty only where the landing files have no rows for the table yet (returns before day 6).
        report.check(
            (bool(rows) or not source[base_table(table)]) and not wrong_time,
            f"silver.{table}: every row's record time is the commit time of its load in bronze.mg_load_commits "
            f"({len(loads)} loads)",
            detail,
        )

    # 2. Column types.
    if args.types:
        types: dict[str, dict[str, str]] = {table: {} for table in [*TABLES, *VERSIONS]}
        for record in read_json_rows(Path(args.types)):
            types[record["t"]][record["c"]] = record["ty"]
        wrong_types = [
            f"{table}.{column}: {types[table].get(column)} (expected {expected_type(table, column)})"
            for table in [*TABLES, *VERSIONS]
            for column in dumped_columns(table)
            if types[table].get(column) != expected_type(table, column)
        ]
        report.check(
            not wrong_types,
            "column types: timestamps with time zone, money DECIMAL(18,2), dates DATE, counts and sequence numbers BIGINT, "
            "flags BOOLEAN",
            "\n".join(wrong_types),
        )

    # 3. Late-arriving orders: placed on one day, delivered in a later batch.
    first_batch: dict[str, str] = {}
    ordered_on: dict[str, str] = {}
    for row in source["orders"]:
        first_batch.setdefault(row["order_id"], row["_mg_batch_date"])
        first_batch[row["order_id"]] = min(first_batch[row["order_id"]], row["_mg_batch_date"])
        ordered_on[row["order_id"]] = row["ordered_at"][:10]
    late = sorted(o for o in first_batch if first_batch[o] > ordered_on[o])
    report.check(
        bool(late) and all(o in dump["orders"] for o in late),
        f"all {len(late)} late-arriving orders are in silver.orders",
    )

    # 4. The generator's ground truth, from the manifest of the latest batch.
    if args.truth:
        if batches != all_batches[: len(batches)]:
            raise SystemExit("error: --truth needs every batch up to the latest one")
        manifest = json.loads((landing / "_manifests" / f"{batches[-1]}.json").read_text(encoding="utf-8"))
        truth = manifest["truth_through_batch"]
        counts = {table: len(dump[table]) for table in TABLES}
        expected_counts = {table: truth["tables"][table]["distinct_keys"] for table in TABLES}
        report.check(
            counts == expected_counts,
            f"row counts equal the ground truth's distinct keys per table {sorted(counts.items())}",
            f"expected {sorted(expected_counts.items())}",
        )
        duplicates = {t: v["duplicate_rows"] for t, v in truth["tables"].items() if v["duplicate_rows"]}
        late_truth = truth["orders"]["late_arrivals"]
        print(f"# ground truth: duplicate rows in Bronze {sorted(duplicates.items())}, late arrivals {late_truth}")
        statuses = dict(sorted(Counter(row["status"] for row in dump["orders"].values()).items()))
        report.check(
            statuses == truth["orders"]["latest_status"],
            f"latest order status counts equal the ground truth {statuses}",
            f"expected {truth['orders']['latest_status']}",
        )
        report.check(
            len(late) == truth["orders"]["late_arrivals"],
            f"late-arriving orders in the landing files equal the ground truth ({truth['orders']['late_arrivals']})",
        )
        payments = sum(Decimal(r["amount"]) for r in dump["payments"].values() if r["payment_type"] == "payment")
        refunds = sum(Decimal(r["amount"]) for r in dump["payments"].values() if r["payment_type"] == "refund")
        totals = {"payments_total": str(payments), "refunds_total": str(refunds), "net_total": str(payments - refunds)}
        report.check(
            totals == truth["payments"],
            f"payment, refund and net totals equal the ground truth {totals}",
            f"expected {truth['payments']}",
        )
        fixtures = truth["fixtures"]
        if "price_change" in fixtures:
            fixture = fixtures["price_change"]
            price = dump["products"].get(fixture["product_id"], {}).get("unit_price")
            report.check(
                price == fixture["new_unit_price"],
                f"price change fixture: {fixture['product_id']} lists its new price {fixture['new_unit_price']}",
                f"got {price}",
            )
        if "scd2" in fixtures:
            fixture = fixtures["scd2"]
            segment = dump["customers"].get(fixture["customer_id"], {}).get("segment")
            report.check(
                segment == fixture["new_segment"],
                f"SCD2 fixture: {fixture['customer_id']} is in its new segment {fixture['new_segment']} (latest state)",
                f"got {segment}",
            )
        if "cdc" in truth:
            check_change_truth(report, truth["cdc"], dump)
    return 1 if report.failures else 0


def compare(
    report: Report,
    name: str,
    expected: dict[str, dict[str, Any]],
    got: dict[str, dict[str, Any]],
    columns: list[str],
    source: str,
    what: str,
) -> None:
    """Exactly the expected keys, and every given column equal."""
    missing = sorted(set(expected) - set(got))
    extra = sorted(set(got) - set(expected))
    report.check(
        not missing and not extra,
        f"{name}: one row per key, {len(got)} keys as in the landing files ({source})",
        f"missing: {missing[:5]} extra: {extra[:5]}",
    )
    wrong = [
        k for k in sorted(set(expected) & set(got)) if {c: expected[k][c] for c in columns} != {c: got[k].get(c) for c in columns}
    ]
    detail = ""
    if wrong:
        k = wrong[0]
        detail = f"{k}: expected {json.dumps({c: expected[k][c] for c in columns})}\n{k}: got      {json.dumps(got[k])}"
    report.check(not wrong, f"{name}: every row is {what}, all columns and provenance equal", detail)


def check_change_truth(report: Report, truth: dict[str, Any], dump: dict[str, dict[str, dict[str, Any]]]) -> None:
    """The ground truth of the change logs (ADR-0016) and their fixtures."""
    for entity, table in (("customers", "customer_versions"), ("products", "product_versions")):
        ops = dict(sorted(Counter(row["_mg_op"] for row in dump[table].values()).items()))
        # The ground truth counts every operation, zero included; the table has no row for an operation it never saw.
        truth_ops = {op: n for op, n in sorted(truth["changes"][entity].items()) if n}
        report.check(
            ops == truth_ops,
            f"silver.{table}: changes per operation equal the ground truth {ops}",
            f"expected {truth_ops}",
        )
        deleted = sorted(k for k, row in dump[entity].items() if row["is_deleted"])
        report.check(
            deleted == sorted(truth["deleted_keys"][entity]),
            f"silver.{entity}: the deleted keys are those of the ground truth {deleted}",
            f"expected {truth['deleted_keys'][entity]}",
        )
    customers, history = dump["customers"], dump["customer_versions"]

    def changes_of(customer_id: str) -> list[dict[str, Any]]:
        return sorted((v for v in history.values() if v["customer_id"] == customer_id), key=lambda v: v["_mg_seq"])

    fixtures = truth["fixtures"]
    if "reinsert" in fixtures:
        fixture = fixtures["reinsert"]
        shape = [(v["_mg_op"], v["_mg_seq"], v["segment"]) for v in changes_of(fixture["customer_id"])]
        seqs = fixture["change_seqs"]
        want = [
            ("insert", seqs[0], fixture["old_segment"]),
            ("delete", seqs[1], None),
            ("insert", seqs[2], fixture["new_segment"]),
        ]
        report.check(
            shape == want,
            f"delete then re-insert fixture: {fixture['customer_id']} has an insert, a tombstone and a re-insert, "
            "in sequence order",
            f"got {shape}",
        )
        row = customers.get(fixture["customer_id"], {})
        reinsert_state = (row.get("is_deleted"), row.get("segment"), row.get("updated_at"))
        report.check(
            reinsert_state == (False, fixture["new_segment"], fixture["reinserted_at"]),
            f"delete then re-insert fixture: {fixture['customer_id']} is live again, {fixture['new_segment']} from "
            f"{fixture['reinserted_at']}",
            f"got {reinsert_state}",
        )
    if "same_second" in fixtures:
        fixture = fixtures["same_second"]
        same = [v["_mg_seq"] for v in changes_of(fixture["customer_id"]) if v["updated_at"] == fixture["changed_at"]]
        row = customers.get(fixture["customer_id"], {})
        same_state = (row.get("segment"), row.get("city"), row.get("_mg_seq"))
        report.check(
            same == fixture["change_seqs"] and same_state == (fixture["segment"], fixture["city"], max(fixture["change_seqs"])),
            f"same-second fixture: {fixture['customer_id']} has two versions at {fixture['changed_at']}, and the later "
            f"sequence number ({max(fixture['change_seqs'])}, city {fixture['city']}) is the current state",
            f"got versions {same}, state {same_state}",
        )
    if "late_delete" in fixtures:
        fixture = fixtures["late_delete"]
        row = customers.get(fixture["customer_id"], {})
        tombstones = [v["_mg_batch_date"] for v in changes_of(fixture["customer_id"]) if v["_mg_op"] == "delete"]
        late_state = (row.get("is_deleted"), row.get("deleted_at"), row.get("_mg_batch_date"))
        report.check(
            late_state == (True, fixture["deleted_at"], fixture["arrival_batch_date"])
            and tombstones == [fixture["arrival_batch_date"]],
            f"late delete fixture: {fixture['customer_id']} is deleted at its source time {fixture['deleted_at']}, "
            f"from the batch of {fixture['arrival_batch_date']}",
            f"got state {late_state}, tombstones from {tombstones}",
        )
    if "product_delete" in fixtures:
        fixture = fixtures["product_delete"]
        row = dump["products"].get(fixture["product_id"], {})
        product_state = (row.get("is_deleted"), row.get("deleted_at"), row.get("_mg_seq"), row.get("unit_price") is not None)
        report.check(
            product_state == (True, fixture["deleted_at"], fixture["change_seq"], True),
            f"product delete fixture: {fixture['product_id']} is deleted at {fixture['deleted_at']} and keeps its last "
            "known price",
            f"got {product_state}",
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    d = sub.add_parser("dump-sql")
    d.add_argument("--suffix", default="", type=suffix_arg)
    sub.add_parser("types-sql")
    p = sub.add_parser("check")
    p.add_argument("--landing", required=True)
    p.add_argument("--dump", required=True)
    p.add_argument("--types")
    p.add_argument("--batches")
    p.add_argument("--truth", action="store_true")
    args = parser.parse_args()
    if args.command == "dump-sql":
        print(dump_sql(args.suffix))
        return 0
    if args.command == "types-sql":
        print(types_sql())
        return 0
    return check(args)


if __name__ == "__main__":
    sys.exit(main())
