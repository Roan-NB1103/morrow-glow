"""Check the Gold tables against the landing files.

Used by tests/integration.sh (README.md, "Tests"). Standard library only; reads
the landing files with the helpers of check_silver.py.

  check_gold.py dump-sql [--suffix S]
      Print the SQL that dumps every table checked here, one JSON object per
      row, for `dbt show --output json`.
  check_gold.py types-sql
      Print the SQL that lists those tables' column types.
  check_gold.py check --landing DIR --dump FILE [--types FILE] [--batches D1,D2,...] [--truth]
      Compare a dump with what the landing files say the tables must hold,
      given the batches loaded (default: all). With --truth, also compare with
      the ground truth and the fixtures in the manifest of the latest batch.
      Prints TAP-style lines; exits 1 if any check fails.

The expected rows are computed here from a plain reading of the landing files
(latest version per key, the current state and every version of the change
logs, local dates with zoneinfo), not from a second copy of the dbt SQL.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from check_silver import (
    TIMESTAMP_FORMAT,
    Report,
    current_state,
    landing_rows,
    latest_per_key,
    read_json_rows,
    suffix_arg,
    versions,
)

# table: (namespace, key, [(column, DuckDB type)]) in model column order.
TABLES: dict[str, tuple[str, str, list[tuple[str, str]]]] = {
    "dim_date": (
        "gold",
        "date_day",
        [
            ("date_day", "DATE"),
            ("year", "BIGINT"),
            ("quarter", "BIGINT"),
            ("month", "BIGINT"),
            ("month_name", "VARCHAR"),
            ("day_of_month", "BIGINT"),
            ("iso_day_of_week", "BIGINT"),
            ("day_name", "VARCHAR"),
            ("iso_year", "BIGINT"),
            ("iso_week", "BIGINT"),
            ("is_weekend", "BOOLEAN"),
        ],
    ),
    "dim_store": (
        "gold",
        "store_id",
        [
            ("store_id", "VARCHAR"),
            ("store_name", "VARCHAR"),
            ("store_type", "VARCHAR"),
            ("timezone", "VARCHAR"),
            ("opened_on", "DATE"),
            ("updated_at", "TIMESTAMP WITH TIME ZONE"),
        ],
    ),
    "dim_product": (
        "gold",
        "product_id",
        [
            ("product_id", "VARCHAR"),
            ("product_name", "VARCHAR"),
            ("category", "VARCHAR"),
            ("current_unit_price", "DECIMAL(18,2)"),
            ("currency", "VARCHAR"),
            ("updated_at", "TIMESTAMP WITH TIME ZONE"),
            ("is_deleted", "BOOLEAN"),
            ("deleted_at", "TIMESTAMP WITH TIME ZONE"),
        ],
    ),
    "dim_customer_scd2": (
        "gold",
        "customer_version_id",
        [
            ("customer_version_id", "VARCHAR"),
            ("customer_id", "VARCHAR"),
            ("version_number", "BIGINT"),
            ("segment", "VARCHAR"),
            ("city", "VARCHAR"),
            ("signup_date", "DATE"),
            ("valid_from", "TIMESTAMP WITH TIME ZONE"),
            ("valid_to", "TIMESTAMP WITH TIME ZONE"),
            ("is_current", "BOOLEAN"),
        ],
    ),
    "fct_order_items": (
        "gold",
        "order_item_id",
        [
            ("order_item_id", "VARCHAR"),
            ("order_id", "VARCHAR"),
            ("line_number", "BIGINT"),
            ("product_id", "VARCHAR"),
            ("customer_id", "VARCHAR"),
            ("customer_version_id", "VARCHAR"),
            ("store_id", "VARCHAR"),
            ("ordered_at", "TIMESTAMP WITH TIME ZONE"),
            ("order_date_local", "DATE"),
            ("order_status", "VARCHAR"),
            ("quantity", "BIGINT"),
            ("unit_price", "DECIMAL(18,2)"),
            ("line_amount", "DECIMAL(18,2)"),
            ("returned_quantity", "BIGINT"),
            ("refund_amount", "DECIMAL(18,2)"),
            ("currency", "VARCHAR"),
            ("order_updated_at", "TIMESTAMP WITH TIME ZONE"),
            ("payment_completed_at", "TIMESTAMP WITH TIME ZONE"),
            ("payment_completed_date_local", "DATE"),
        ],
    ),
    "fct_payments": (
        "gold",
        "payment_id",
        [
            ("payment_id", "VARCHAR"),
            ("order_id", "VARCHAR"),
            ("customer_id", "VARCHAR"),
            ("store_id", "VARCHAR"),
            ("payment_type", "VARCHAR"),
            ("method", "VARCHAR"),
            ("amount", "DECIMAL(18,2)"),
            ("signed_amount", "DECIMAL(18,2)"),
            ("currency", "VARCHAR"),
            ("paid_at", "TIMESTAMP WITH TIME ZONE"),
            ("paid_date_local", "DATE"),
        ],
    ),
}
MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

Row = dict[str, Any]


def dump_sql(suffix: str = "") -> str:
    parts = []
    for table, (namespace, key, columns) in TABLES.items():
        fields = []
        for column, column_type in columns:
            if column_type == "TIMESTAMP WITH TIME ZONE":
                expr = f"strftime({column}, '{TIMESTAMP_FORMAT}')"
            elif column_type in {"DATE", "DECIMAL(18,2)"}:
                expr = f"cast({column} as varchar)"
            else:
                expr = column
            fields.append(f"{column} := {expr}")
        parts.append(
            f"select '{table}' as t, cast({key} as varchar) as k, "
            f"to_json(struct_pack({', '.join(fields)}))::varchar as j from lake.{namespace}{suffix}.{table}"
        )
    return " union all ".join(parts) + " order by t, k"


def types_sql() -> str:
    return " union all ".join(
        f"select '{table}' as t, column_name as c, column_type as ty from (describe lake.{namespace}.{table})"
        for table, (namespace, _, _) in TABLES.items()
    )


def utc(text: str) -> datetime:
    return datetime.strptime(text, TIMESTAMP_FORMAT).replace(tzinfo=UTC)


def local_date(timestamp: str, zone: str) -> str:
    return utc(timestamp).astimezone(ZoneInfo(zone)).date().isoformat()


def money(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01")))


def expected_tables(source: dict[str, list[Row]]) -> dict[str, dict[str, Row]]:
    """What every table checked here must hold, from the landing rows of the loaded batches."""
    stores = latest_per_key("stores", source["stores"])
    products = current_state("products", source["products"])
    orders = latest_per_key("orders", source["orders"])
    items = latest_per_key("order_items", source["order_items"])
    payments = latest_per_key("payments", source["payments"])
    returns = latest_per_key("returns", source["returns"])
    out: dict[str, dict[str, Row]] = {}

    # dim_customer_scd2, by the rules of Databricks AUTO CDC (SCD Type 2): a
    # customer's changes, deletes included, in one sequence (source time, then
    # the change sequence, a row without one first, then provenance). A change
    # opens a version when it is the first, follows a delete, or changes a
    # tracked column (segment, city, signup_date); a version ends at the next
    # opening change or at a delete; the version without an end is current.
    tracked = ("segment", "city", "signup_date")
    changes: dict[str, list[tuple[str, Row]]] = defaultdict(list)
    for key, row in versions("customer_versions", source["customers"]).items():
        changes[row["customer_id"]].append((key, row))
    scd2: dict[str, Row] = {}
    history: dict[str, list[str]] = defaultdict(list)
    for customer_id, customer_changes in changes.items():
        customer_changes.sort(
            key=lambda item: (
                item[1]["updated_at"],
                -1 if item[1]["_mg_seq"] is None else item[1]["_mg_seq"],
                item[1]["_mg_source_file"],
                item[1]["_mg_source_line"],
            )
        )
        opened: list[tuple[str, Row]] = []
        ends: dict[str, str] = {}
        previous: Row | None = None
        for key, row in customer_changes:
            deleted = row["_mg_op"] == "delete"
            if deleted:
                if opened and opened[-1][0] not in ends:
                    ends[opened[-1][0]] = row["updated_at"]
            elif previous is None or previous["_mg_op"] == "delete" or any(row[c] != previous[c] for c in tracked):
                if opened and opened[-1][0] not in ends:
                    ends[opened[-1][0]] = row["updated_at"]
                opened.append((key, row))
            previous = row
        for number, (key, row) in enumerate(opened, start=1):
            scd2[key] = {
                "customer_version_id": key,
                "customer_id": customer_id,
                "version_number": number,
                "segment": row["segment"],
                "city": row["city"],
                "signup_date": row["signup_date"],
                "valid_from": row["updated_at"],
                "valid_to": ends.get(key),
                "is_current": key not in ends,
            }
            history[customer_id].append(key)
    out["dim_customer_scd2"] = scd2

    def version_at(customer_id: str | None, moment: str) -> str | None:
        for key in history.get(customer_id or "", []):
            if scd2[key]["valid_from"] <= moment and (scd2[key]["valid_to"] is None or moment < scd2[key]["valid_to"]):
                return key
        return None

    out["dim_store"] = {k: {c: r[c] for c, _ in TABLES["dim_store"][2]} for k, r in stores.items()}
    out["dim_product"] = {
        k: {
            "product_id": r["product_id"],
            "product_name": r["product_name"],
            "category": r["category"],
            "current_unit_price": r["unit_price"],
            "currency": r["currency"],
            "updated_at": r["updated_at"],
            "is_deleted": r["is_deleted"],
            "deleted_at": r["deleted_at"],
        }
        for k, r in products.items()
    }

    returned: dict[str, tuple[int, Decimal]] = {}
    for r in returns.values():
        quantity, amount = returned.get(r["order_item_id"], (0, Decimal(0)))
        returned[r["order_item_id"]] = (quantity + r["quantity"], amount + Decimal(r["refund_amount"]))

    # When each order was paid in full: money in and out and the price of what
    # was returned, moment by moment (ADR-0025, decision 3).
    events: dict[str, dict[str, list[Decimal]]] = defaultdict(lambda: defaultdict(lambda: [Decimal(0), Decimal(0)]))
    for p in payments.values():
        if p["order_id"] in orders and p["currency"] == orders[p["order_id"]]["currency"]:
            events[p["order_id"]][p["paid_at"]][0] += Decimal(p["amount"]) * (-1 if p["payment_type"] == "refund" else 1)
    for r in returns.values():
        events[r["order_id"]][r["returned_at"]][1] += Decimal(r["refund_amount"])
    completed: dict[str, str] = {}
    for order_id, moments in events.items():
        paid = owed = Decimal(0)
        owed = Decimal(orders[order_id]["order_total"]) if order_id in orders else owed
        for moment, (money_in, credited) in sorted(moments.items(), key=lambda item: utc(item[0])):
            paid, owed = paid + money_in, owed - credited
            if order_id in orders and paid > 0 and paid >= owed:
                completed[order_id] = moment
                break

    facts: dict[str, Row] = {}
    for key, item in items.items():
        order = orders.get(item["order_id"], {})
        store = stores.get(order.get("store_id", ""), {})
        quantity, refund = returned.get(key, (0, Decimal(0)))
        ordered_at = order.get("ordered_at")
        paid_up_at = completed.get(item["order_id"])
        facts[key] = {
            "order_item_id": key,
            "order_id": item["order_id"],
            "line_number": item["line_number"],
            "product_id": item["product_id"],
            "customer_id": order.get("customer_id"),
            "customer_version_id": version_at(order.get("customer_id"), ordered_at) if ordered_at else None,
            "store_id": order.get("store_id"),
            "ordered_at": ordered_at,
            "order_date_local": local_date(ordered_at, store["timezone"]) if ordered_at and store else None,
            "order_status": order.get("status"),
            "quantity": item["quantity"],
            "unit_price": item["unit_price"],
            "line_amount": item["line_amount"],
            "returned_quantity": quantity,
            "refund_amount": money(refund),
            "currency": order.get("currency"),
            "order_updated_at": order.get("updated_at"),
            "payment_completed_at": paid_up_at,
            "payment_completed_date_local": local_date(paid_up_at, store["timezone"]) if paid_up_at and store else None,
        }
    out["fct_order_items"] = facts

    payment_facts: dict[str, Row] = {}
    for key, p in payments.items():
        order = orders.get(p["order_id"], {})
        store = stores.get(order.get("store_id", ""), {})
        amount = Decimal(p["amount"])
        payment_facts[key] = {
            "payment_id": key,
            "order_id": p["order_id"],
            "customer_id": order.get("customer_id"),
            "store_id": order.get("store_id"),
            "payment_type": p["payment_type"],
            "method": p["method"],
            "amount": p["amount"],
            "signed_amount": money(-amount if p["payment_type"] == "refund" else amount),
            "currency": p["currency"],
            "paid_at": p["paid_at"],
            "paid_date_local": local_date(p["paid_at"], store["timezone"]) if store else None,
        }
    out["fct_payments"] = payment_facts

    # dim_date: every day between the earliest and the latest local date of an
    # order (with its store) or a payment (with its order and store).
    days = [local_date(o["ordered_at"], stores[o["store_id"]]["timezone"]) for o in orders.values() if o["store_id"] in stores]
    days += [f["paid_date_local"] for f in payment_facts.values() if f["paid_date_local"]]
    calendar: dict[str, Row] = {}
    if days:
        day = date.fromisoformat(min(days))
        while day <= date.fromisoformat(max(days)):
            iso = day.isocalendar()
            calendar[day.isoformat()] = {
                "date_day": day.isoformat(),
                "year": day.year,
                "quarter": (day.month - 1) // 3 + 1,
                "month": day.month,
                "month_name": MONTHS[day.month - 1],
                "day_of_month": day.day,
                "iso_day_of_week": iso.weekday,
                "day_name": DAYS[iso.weekday - 1],
                "iso_year": iso.year,
                "iso_week": iso.week,
                "is_weekend": iso.weekday >= 6,
            }
            day += timedelta(days=1)
    out["dim_date"] = calendar
    return out


def check(args: argparse.Namespace) -> int:
    landing = Path(args.landing)
    all_batches = sorted(p.stem for p in (landing / "_manifests").glob("*.json"))
    batches = args.batches.split(",") if args.batches else all_batches
    unknown = sorted(set(batches) - set(all_batches))
    if unknown:
        raise SystemExit(f"error: no manifest for batch(es) {', '.join(unknown)}")
    dump: dict[str, dict[str, Row]] = {table: {} for table in TABLES}
    for record in read_json_rows(Path(args.dump)):
        value = record["j"]
        dump[record["t"]][record["k"]] = json.loads(value) if isinstance(value, str) else value
    expected = expected_tables(landing_rows(landing, batches))
    report = Report()

    # 1. Each table holds exactly the expected keys, with every column equal.
    for table, (namespace, _key, columns) in TABLES.items():
        want, got = expected[table], dump[table]
        missing = sorted(set(want) - set(got))
        extra = sorted(set(got) - set(want))
        report.check(
            not missing and not extra,
            f"{namespace}.{table}: {len(got)} rows, the keys computed from the landing files",
            f"missing: {missing[:5]} extra: {extra[:5]}",
        )
        names = [c for c, _ in columns]
        wrong = [k for k in sorted(set(want) & set(got)) if {c: want[k][c] for c in names} != {c: got[k].get(c) for c in names}]
        detail = ""
        if wrong:
            k = wrong[0]
            detail = f"{k}: expected {json.dumps({c: want[k][c] for c in names})}\n{k}: got      {json.dumps(got[k])}"
        report.check(not wrong, f"{namespace}.{table}: every column equal ({len(wrong)} rows differ)", detail)

    # 2. Column types.
    if args.types:
        types: dict[str, dict[str, str]] = {table: {} for table in TABLES}
        for record in read_json_rows(Path(args.types)):
            types[record["t"]][record["c"]] = record["ty"]
        wrong_types = [
            f"{table}.{column}: {types[table].get(column)} (expected {column_type})"
            for table, (_, _, columns) in TABLES.items()
            for column, column_type in columns
            if types[table].get(column) != column_type
        ]
        report.check(
            not wrong_types,
            "Gold column types as declared: timestamps with time zone, money DECIMAL(18,2), dates DATE, BIGINT, BOOLEAN",
            "\n".join(wrong_types),
        )

    facts, payments, scd2 = dump["fct_order_items"], dump["fct_payments"], dump["dim_customer_scd2"]

    # 3. The store's time zone decides the local date: some lines fall on another day than in UTC.
    shifted = [f for f in facts.values() if f["order_date_local"] and f["order_date_local"] != f["ordered_at"][:10]]
    print(f"# order lines whose local date differs from their UTC date: {len(shifted)}")

    # 4. The generator's ground truth and fixtures, from the manifest of the latest batch.
    if args.truth:
        if batches != all_batches[: len(batches)]:
            raise SystemExit("error: --truth needs every batch up to the latest one")
        manifest = json.loads((landing / "_manifests" / f"{batches[-1]}.json").read_text(encoding="utf-8"))
        truth = manifest["truth_through_batch"]
        counts = {
            "fct_order_items": len(facts),
            "fct_payments": len(payments),
            "current customer versions": sum(1 for v in scd2.values() if v["is_current"]),
        }
        expected_counts = {
            "fct_order_items": truth["tables"]["order_items"]["distinct_keys"],
            "fct_payments": truth["tables"]["payments"]["distinct_keys"],
            # A deleted customer has no current version (its last window ends at the delete).
            "current customer versions": truth["tables"]["customers"]["distinct_keys"]
            - len(truth.get("cdc", {}).get("deleted_keys", {}).get("customers", [])),
        }
        report.check(
            counts == expected_counts,
            f"Gold row counts equal the ground truth {counts}",
            f"expected {expected_counts}",
        )
        net = sum((Decimal(p["signed_amount"]) for p in payments.values()), Decimal(0))
        report.check(
            money(net) == truth["payments"]["net_total"],
            f"net amount received (sum of fct_payments.signed_amount) equals the ground truth {money(net)}",
            f"expected {truth['payments']['net_total']}",
        )
        report.check(bool(shifted), "the time zone case is exercised: some order lines have a local date other than the UTC date")
        fixtures = truth["fixtures"]
        if "scd2" in fixtures:
            fixture = fixtures["scd2"]
            versions = sorted(
                (v for v in scd2.values() if v["customer_id"] == fixture["customer_id"]), key=lambda v: v["version_number"]
            )
            shape = [(v["segment"], v["valid_to"], v["is_current"]) for v in versions]
            report.check(
                shape == [(fixture["old_segment"], fixture["changed_at"], False), (fixture["new_segment"], None, True)],
                f"SCD2 fixture: {fixture['customer_id']} has two versions, {fixture['old_segment']} until "
                f"{fixture['changed_at']} and {fixture['new_segment']} (current) from then on",
                f"got {shape}",
            )
            for label, segment in (("scd2_before", fixture["old_segment"]), ("scd2_after", fixture["new_segment"])):
                order_id = fixture["orders"][label]
                lines = [f for f in facts.values() if f["order_id"] == order_id]
                segments = sorted({scd2[f["customer_version_id"]]["segment"] for f in lines if f["customer_version_id"] in scd2})
                report.check(
                    bool(lines) and segments == [segment],
                    f"SCD2 fixture: the lines of order {order_id} ({label}) resolve to the {segment} version",
                    f"got {segments} for {len(lines)} lines",
                )
        if "price_change" in fixtures:
            fixture = fixtures["price_change"]
            lines = [f for f in facts.values() if f["product_id"] == fixture["product_id"]]
            before = [f for f in lines if f["ordered_at"] < fixture["changed_at"]]
            after = [f for f in lines if f["ordered_at"] >= fixture["changed_at"]]
            report.check(
                bool(after)
                and all(f["unit_price"] == fixture["old_unit_price"] for f in before)
                and all(f["unit_price"] == fixture["new_unit_price"] for f in after),
                f"price change fixture: {fixture['product_id']} lines carry the price at order time "
                f"({len(before)} at {fixture['old_unit_price']}, {len(after)} at {fixture['new_unit_price']})",
            )
        # Deleted products keep their past sales: section 1 and the data test
        # gold_deleted_products_keep_their_sales check every line; over the whole
        # period the data must have such sales, so that they check something.
        deleted = set(truth.get("cdc", {}).get("deleted_keys", {}).get("products", []))
        lines = [f for f in facts.values() if f["product_id"] in deleted]
        sold = sorted({f["product_id"] for f in lines})
        amount = money(sum((Decimal(f["line_amount"]) for f in lines), Decimal(0)))
        if "cdc" in truth and manifest["batch_day"] == manifest["days"]:
            report.check(
                bool(sold),
                f"deleted products keep their past sales in fct_order_items: {len(sold)} of the {len(deleted)} deleted "
                f"products, {len(lines)} lines, {amount}",
            )
        elif deleted:
            print(f"# deleted products with sales in fct_order_items: {len(sold)} of {len(deleted)}, {amount}")
    return 1 if report.failures else 0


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
