"""Check the Silver tables against the landing files and the generator's ground truth.

Used by tests/integration.sh (README.md, "Tests"). Standard library only.

  check_silver.py dump-sql
      Print the SQL that dumps every Silver table, one JSON object per row with
      each value written as in the landing files, for `dbt show --output json`.
  check_silver.py types-sql
      Print the SQL that lists the Silver tables' column types.
  check_silver.py check --landing DIR --dump FILE [--types FILE] [--batches D1,D2,...] [--truth]
      Compare a dump with what the landing files say Silver must hold: for each
      key, the row with the latest updated_at among the given batches (default:
      all). With --truth, also compare with the ground truth in the manifest of
      the latest batch (only meaningful when every batch up to it is loaded).
      Prints TAP-style lines; exits 1 if any check fails.

The expected rows are computed here, independently of the dbt models: a plain
reading of the landing files, not a second copy of the SQL.
"""

from __future__ import annotations

import argparse
import json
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


def dump_sql() -> str:
    parts = []
    for table, (key, columns, timestamps, money, dates) in TABLES.items():
        fields = []
        for column in columns + PROVENANCE:
            if column in timestamps:
                expr = f"strftime({column}, '{TIMESTAMP_FORMAT}')"
            elif column in money or column in dates or column == "_mg_batch_date":
                expr = f"cast({column} as varchar)"
            else:
                expr = column
            fields.append(f"{column} := {expr}")
        parts.append(
            f"select '{table}' as t, {key} as k, to_json(struct_pack({', '.join(fields)}))::varchar as j from lake.silver.{table}"
        )
    return " union all ".join(parts) + " order by t, k"


def types_sql() -> str:
    return " union all ".join(
        f"select '{table}' as t, column_name as c, column_type as ty from (describe lake.silver.{table})" for table in TABLES
    )


def expected_type(table: str, column: str) -> str:
    _, columns, timestamps, money, dates = TABLES[table]
    if column in timestamps:
        return "TIMESTAMP WITH TIME ZONE"
    if column in money:
        return "DECIMAL(18,2)"
    if column in dates or column == "_mg_batch_date":
        return "DATE"
    if column in {"line_number", "quantity", "_mg_source_line"}:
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
    dump: dict[str, dict[str, dict[str, Any]]] = {table: {} for table in TABLES}
    for record in read_json_rows(Path(args.dump)):
        value = record["j"]
        dump[record["t"]][record["k"]] = json.loads(value) if isinstance(value, str) else value
    source = landing_rows(landing, batches)
    report = Report()

    # 1. Each table holds one row per key: the latest version, exactly.
    for table, (_key, columns, *_rest) in TABLES.items():
        expected = latest_per_key(table, source[table])
        got = dump[table]
        missing = sorted(set(expected) - set(got))
        extra = sorted(set(got) - set(expected))
        report.check(
            not missing and not extra,
            f"silver.{table}: one row per key, {len(got)} keys as in the landing files ({len(source[table])} rows)",
            f"missing: {missing[:5]} extra: {extra[:5]}",
        )
        wrong = [
            k
            for k in sorted(set(expected) & set(got))
            if {c: expected[k][c] for c in columns + PROVENANCE} != {c: got[k].get(c) for c in columns + PROVENANCE}
        ]
        detail = ""
        if wrong:
            k = wrong[0]
            want = {c: expected[k][c] for c in columns + PROVENANCE}
            detail = f"{k}: expected {json.dumps(want)}\n{k}: got      {json.dumps(got[k])}"
        report.check(
            not wrong,
            f"silver.{table}: every row is the latest version by updated_at, all columns and provenance equal",
            detail,
        )

    # 2. Column types.
    if args.types:
        types: dict[str, dict[str, str]] = {table: {} for table in TABLES}
        for record in read_json_rows(Path(args.types)):
            types[record["t"]][record["c"]] = record["ty"]
        wrong_types = [
            f"{table}.{column}: {types[table].get(column)} (expected {expected_type(table, column)})"
            for table, (_, columns, *_rest) in TABLES.items()
            for column in columns + PROVENANCE
            if types[table].get(column) != expected_type(table, column)
        ]
        report.check(
            not wrong_types,
            "column types: timestamps with time zone, money DECIMAL(18,2), dates DATE, counts BIGINT",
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
    return 1 if report.failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("dump-sql")
    sub.add_parser("types-sql")
    p = sub.add_parser("check")
    p.add_argument("--landing", required=True)
    p.add_argument("--dump", required=True)
    p.add_argument("--types")
    p.add_argument("--batches")
    p.add_argument("--truth", action="store_true")
    args = parser.parse_args()
    if args.command == "dump-sql":
        print(dump_sql())
        return 0
    if args.command == "types-sql":
        print(types_sql())
        return 0
    return check(args)


if __name__ == "__main__":
    sys.exit(main())
