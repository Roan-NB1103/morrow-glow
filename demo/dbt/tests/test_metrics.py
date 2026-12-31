"""Unit tests of the metrics (editor/metrics.py, ADR-0025).

The class Contract pins what the code relies on in dbt and MetricFlow: it reads
the project's own definitions with the image's dbt, and runs the SQL that comes
out on a small lakehouse in a DuckDB file, against numbers written here by hand.
dbt, MetricFlow and DuckDB are only in the pipeline image, so it is skipped in
pre-commit; demo/dagster/tests/integration.sh runs this file in the image."""

from __future__ import annotations

import copy
import datetime
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

DBT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DBT / "editor"))
import metric_query  # noqa: E402
import metrics  # noqa: E402
import model_sql  # noqa: E402
import saved_models  # noqa: E402

try:
    import duckdb
    import metricflow
except ImportError:
    duckdb = metricflow = None

OPENAPI = DBT.parents[1] / "crates/control-plane/src/openapi.json"
STORE, STATUS = "gold.dim_store.store_id", "gold.fct_order_items.order_status"
CATEGORY, SEGMENT = "gold.dim_product.category", "gold.dim_customer_scd2.segment"
STORES = metrics.Dimension("gold.dim_store", "store_id", "Store", "store", "store_name", "store__store_name", "store_id")
PART = metrics.Part("revenue", "gold.x", "day", currency="item__currency")
METRIC = metrics.Metric("revenue", "Revenue", "", "Sales", "currency", (PART,), {STORE: STORES})
ASKED = {"metrics": ["revenue"], "grain": "day", "period": {"start": "2026-01-01", "end": "2026-01-31"}}


class Questions(unittest.TestCase):
    def ask(self, **changed: object) -> metrics.Question:
        return metrics.question({**ASKED, **changed}, {"revenue": METRIC})

    def test_accepted(self) -> None:
        self.assertIsNone(self.ask().dimension)
        chosen = {"dimension": STORE, "operator": "none_of", "values": ["S1", None]}
        asked = self.ask(dimensions=[STORE], filters=[chosen])
        self.assertEqual((asked.dimension, asked.filters), (STORES, [metrics.Filter(STORES, "none_of", ["S1", None])]))

    def test_refused(self) -> None:
        period = ASKED["period"]
        chosen = {"dimension": STORE, "operator": "any_of", "values": ["S1"]}
        for code, changed in (
            ("invalid_body", {"filter": []}),
            ("invalid_body", {"metrics": "revenue"}),
            ("invalid_body", {"grain": "year"}),
            ("invalid_body", {"grain": ["day"]}),
            ("invalid_body", {"period": None}),
            ("invalid_body", {"period": {**period, "until": "x"}}),
            ("invalid_body", {"filters": {}}),
            ("invalid_body", {"filters": [{**chosen, "value": "S1"}]}),
            ("not_supported", {"metrics": []}),
            ("not_supported", {"metrics": ["revenue", "revenue"]}),
            ("not_supported", {"dimensions": [STORE, STORE]}),
            ("unknown_metric", {"metrics": ["profit"]}),
            ("unknown_dimension", {"dimensions": ["gold.dim_store.city"]}),
            ("unknown_dimension", {"filters": [{**chosen, "dimension": None}]}),
            ("invalid_period", {"period": {"start": "2026-01-02", "end": "2026-01-01"}}),
            ("invalid_period", {"period": {"start": "2026-01-01"}}),
            ("invalid_period", {"period": {"start": "2026-02-30", "end": "2026-03-01"}}),
            ("invalid_period", {"period": {"start": 20260101, "end": "2026-03-01"}}),
            ("invalid_period", {"period": {"start": "2025-01-01", "end": "2026-02-05"}}),
            ("invalid_filter", {"filters": [{**chosen, "operator": "like"}]}),
            ("invalid_filter", {"filters": [{**chosen, "values": []}]}),
            ("invalid_filter", {"filters": [{**chosen, "values": [1]}]}),
            ("invalid_filter", {"filters": [{**chosen, "values": ["a"] * (metrics.FILTER_VALUES_MAX_COUNT + 1)}]}),
            ("invalid_filter", {"filters": [chosen] * (metrics.FILTERS_MAX_COUNT + 1)}),
        ):
            with self.subTest(changed=changed), self.assertRaises(metrics.Refused) as refused:
                self.ask(**changed)
            self.assertEqual(refused.exception.code, code)

    def test_limits_match_the_document(self) -> None:
        if not OPENAPI.exists():
            return  # the image has no Control Plane
        schemas = json.loads(OPENAPI.read_text(encoding="utf-8"))["components"]["schemas"]
        filters, result = schemas["MetricQuery"]["properties"]["filters"], schemas["MetricResult"]["properties"]
        self.assertEqual(filters["maxItems"], metrics.FILTERS_MAX_COUNT)
        self.assertEqual(filters["items"]["properties"]["values"]["maxItems"], metrics.FILTER_VALUES_MAX_COUNT)
        self.assertEqual(result["line"]["maxItems"], metrics.POINTS_MAX_COUNT)
        self.assertEqual(result["groups"]["maxItems"], metrics.GROUPS_MAX_COUNT)
        self.assertEqual(result["points"]["items"]["properties"]["group"]["maximum"], metrics.SERIES_MAX_COUNT - 1)
        self.assertEqual(schemas["DimensionValues"]["properties"]["values"]["maxItems"], metrics.VALUES_MAX_COUNT + 1)


class Periods(unittest.TestCase):
    def test_periods(self) -> None:
        day = datetime.date
        for date, grain, first, last in (
            (day(2026, 1, 1), "day", day(2026, 1, 1), day(2026, 1, 1)),
            (day(2026, 1, 1), "week", day(2025, 12, 29), day(2026, 1, 4)),
            (day(2025, 12, 29), "week", day(2025, 12, 29), day(2026, 1, 4)),
            (day(2024, 2, 10), "month", day(2024, 2, 1), day(2024, 2, 29)),
            (day(2025, 12, 31), "month", day(2025, 12, 1), day(2025, 12, 31)),
        ):
            with self.subTest(date=date, grain=grain):
                start = metrics.bucket(date, grain)
                self.assertEqual((start, metrics.last_day(start, grain)), (first, last))
        self.assertEqual(metrics.buckets_count(day(2025, 12, 28), day(2026, 1, 5), "week"), 3)
        self.assertEqual(metrics.buckets_count(day(2024, 12, 31), day(2026, 1, 1), "month"), 14)

    def test_the_days_of_the_data(self) -> None:
        self.assertIsNone(metrics.data_range(None))
        self.assertIsNone(metrics.data_range([None, None, None, None]))
        whole = metrics.data_range(["2026-01-01", "2026-01-09", "2026-01-02", "2026-01-08"])
        self.assertEqual((whole["complete_from"], whole["complete_through"]), ("2026-01-02", "2026-01-08"))
        # A single day of data is never known to be complete.
        short = metrics.data_range(["2026-01-01", "2026-01-01", "2026-01-02", "2025-12-31"])
        self.assertEqual((short["through"], short["complete_from"], short["complete_through"]), ("2026-01-01", None, None))

    def test_which_points_are_complete(self) -> None:
        data = metrics.data_range(["2025-12-01", "2026-02-10", "2025-12-02", "2026-02-09"])

        def complete(grain: str, start: str, end: str, point: str) -> bool:
            asked = metrics.question({**ASKED, "grain": grain, "period": {"start": start, "end": end}}, {"revenue": METRIC})
            rows = [["total", None, None, None, "USD", "1", None], ["line", point, None, None, "USD", "1", None]]
            return metrics.answer(asked, rows, data, "")["line"][0]["complete"][0]

        for expected, asked in (
            (True, ("week", "2026-01-05", "2026-01-11", "2026-01-05")),
            (False, ("week", "2026-01-06", "2026-01-11", "2026-01-05")),  # the period starts later
            (False, ("week", "2026-01-05", "2026-01-10", "2026-01-05")),  # and ends earlier
            (False, ("week", "2026-02-01", "2026-02-28", "2026-02-09")),  # the data ends in it
            (True, ("day", "2026-02-01", "2026-02-28", "2026-02-09")),
            (False, ("day", "2026-02-01", "2026-02-28", "2026-02-10")),
            (False, ("month", "2025-12-01", "2026-01-31", "2025-12-01")),  # the data begins in it
            (True, ("month", "2025-12-01", "2026-01-31", "2026-01-01")),
        ):
            with self.subTest(asked=asked):
                self.assertEqual(complete(*asked), expected)

    def test_values_are_written_in_once(self) -> None:
        values = {"mg_0": "it's $mg_1", "mg_1": "x", "mg_10": "y"}
        self.assertEqual(metrics.written_in("a in ($mg_0, $mg_10) or $mg_1", values), "a in ('it''s $mg_1', 'y') or 'x'")

    def test_the_editor_accepts_a_value_with_template_marks(self) -> None:
        shown = metrics.written_in("select $mg_0 as a", {"mg_0": "{{{% it's {# }}"})
        self.assertEqual(shown, "select ('{' || '{' || '{' || '% it''s {' || '# }}') as a")
        self.assertIsNone(model_sql.MARKS.search(shown))


# order, store, product, customer version, status, day, amount, refund, currency
TEMPLATE = "{{ 7 * 7 }}"  # a value that MetricFlow would take for a template
LINES = [
    ("O1", "S1", "P1", "V1", "completed", "2026-01-01", "10.00", "0.00", "USD"),
    ("O1", "S1", "P2", "V1", "completed", "2026-01-01", "5.00", "5.00", "USD"),
    ("O2", "S2", "P1", "V2", "completed", "2026-01-02", "0.02", "0.00", "USD"),
    ("O3", "S2", "P3", "V2", "completed", "2026-01-05", "7.00", "0.00", "USD"),
    ("O4", None, "P1", "V1", "completed", "2026-01-05", "3.00", "0.00", "USD"),
    ("O5", "S9", "P2", "V1", "completed", "2026-01-12", "1.00", "0.00", "USD"),
    ("O6", "S1", "P1", "V1", "cancelled", "2026-01-02", "99.00", "0.00", "USD"),
    ("O7", "S1", "P1", "V1", "completed", None, "88.00", "0.00", "USD"),
    ("O8", "S1", "P1", "V1", "completed", "2026-03-01", "4.00", "0.00", "EUR"),
]
LAKE = """
create schema gold;
create table gold.dim_date as select unnest(generate_series(date '2025-12-01', date '2026-03-31', interval 1 day))::date as date_day;
create table gold.dim_store (store_id varchar, store_name varchar, store_type varchar, timezone varchar);
insert into gold.dim_store values ('S1', 'Same name', 'online', 'UTC'), ('S2', 'Same name', 'physical', 'Asia/Tokyo');
create table gold.dim_product (product_id varchar, product_name varchar, category varchar);
insert into gold.dim_product values ('P1', 'Pen', 'office'), ('P2', 'Cup', '{{ 7 * 7 }}'), ('P3', 'Hat', null);
create table gold.dim_customer_scd2 (customer_version_id varchar, segment varchar, city varchar);
insert into gold.dim_customer_scd2 values ('V1', 'gold', 'Oslo'), ('V2', 'plus', 'Rome');
create table gold.fct_order_items (
    order_item_id bigint, order_id varchar, store_id varchar, product_id varchar, customer_version_id varchar, order_status varchar,
    payment_completed_date_local date, payment_completed_at timestamptz, line_amount decimal(12, 2), refund_amount decimal(12, 2),
    currency varchar);
"""


@unittest.skipIf(metricflow is None, "DuckDB and MetricFlow are only in the pipeline image")
class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = saved_models.project_reads()[2]
        cls.engine = metrics.Engine(cls.manifest)
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        # The file's name is the catalog's: lake.
        cls.lake = duckdb.connect(str(Path(directory.name) / "lake.duckdb"))
        cls.addClassCleanup(cls.lake.close)
        cls.lake.execute("SET TimeZone = 'UTC'")
        cls.lake.execute(LAKE)
        for number, (order, store, product, version, status, day, amount, refund, currency) in enumerate(LINES):
            cls.lake.execute(
                "INSERT INTO gold.fct_order_items VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [number, order, store, product, version, status, day, day and f"{day} 12:00:00+00", amount, refund, currency],
            )

    def rows(self, sql: str, values: dict | None = None) -> list[list]:
        found = self.lake.execute(sql, values or None).fetchall()
        return [[v.isoformat() if isinstance(v, datetime.date) else v for v in row] for row in found]

    def ask(self, metric: str = "total_revenue", by: str | None = None, grain: str = "day", filters: tuple = (), **period) -> dict:
        body = {
            "metrics": [metric],
            "dimensions": [by] if by else [],
            "grain": grain,
            "period": {"start": "2026-01-01", "end": "2026-01-31", **period},
            "filters": [{"dimension": d, "operator": o, "values": v} for d, o, v in filters],
        }
        asked = metrics.question(body, self.engine.metrics)
        plan = self.engine.plan(asked)
        data = metrics.data_range(self.rows(metrics.range_sql(asked.metric.parts[0]))[0])
        shown = metrics.written_in(plan["shown"], plan["values"])
        return metrics.answer(asked, self.rows(plan["sql"], plan["values"]), data, shown)

    def test_the_definitions(self) -> None:
        self.assertEqual(
            sorted(self.engine.metrics), ["average_order_value", "gross_revenue", "order_count", "returned_amount", "total_revenue"]
        )
        found = metrics.definition(self.engine.metrics["average_order_value"], None)
        self.assertEqual((found["unit"], found["table"]), ({"kind": "currency"}, "gold.fct_order_items"))
        self.assertEqual(found["date_column"], "payment_completed_date_local")
        names = [d["name"] for d in found["dimensions"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertLessEqual({STORE, STATUS, CATEGORY, SEGMENT, "gold.dim_product.product_id"}, set(names))

    def test_every_metric(self) -> None:
        for metric, total, line in (
            ("gross_revenue", "26.02", ["15.00", "0.02", "10.00", "1.00"]),
            ("returned_amount", "5.00", ["5.00", "0.00", "0.00", "0.00"]),
            ("total_revenue", "21.02", ["10.00", "0.02", "10.00", "1.00"]),
            ("order_count", "5", ["1", "1", "2", "1"]),
            ("average_order_value", "4.20", ["10.00", "0.02", "5.00", "1.00"]),
        ):
            with self.subTest(metric=metric):
                found = self.ask(metric)
                self.assertEqual((found["total"], [p["values"][0] for p in found["line"]]), ([total], line))
                self.assertEqual([p["start"] for p in found["line"]], ["2026-01-01", "2026-01-02", "2026-01-05", "2026-01-12"])

    def test_half_a_cent_is_rounded_up(self) -> None:
        # 0.02 + 7.00 + 3.00 + 1.00 over 4 orders is 2.755.
        self.assertEqual(self.ask("average_order_value", start="2026-01-02")["total"], ["2.76"])

    def test_a_period_is_exact_within_a_week_and_a_month(self) -> None:
        week = self.ask(grain="week", start="2026-01-02", end="2026-01-05")
        self.assertEqual([(p["start"], p["values"]) for p in week["line"]], [("2025-12-29", ["0.02"]), ("2026-01-05", ["10.00"])])
        month = self.ask(grain="month", start="2026-01-02", end="2026-01-05")
        self.assertEqual([(p["start"], p["values"]) for p in month["line"]], [("2026-01-01", ["10.02"])])

    def test_groups_are_formed_by_key(self) -> None:
        found = self.ask(by=STORE)
        groups = [(g["keys"][0], g["labels"][0], g["values"][0]) for g in found["groups"]]
        # Two stores of one name stay two; an unknown key is shown as it is, no key is a group too.
        expected = [("S1", "Same name", "10.00"), ("S2", "Same name", "7.02"), (None, None, "3.00"), ("S9", "S9", "1.00")]
        self.assertEqual(groups, expected)
        self.assertEqual(found["groups_count"], len(expected))
        points = [(p["start"], p["group"], p["values"][0]) for p in found["points"] if p["group"] == 1]
        self.assertEqual(points, [("2026-01-02", 1, "0.02"), ("2026-01-05", 1, "7.00")])

    def test_orders_in_two_groups_count_once_in_total(self) -> None:
        found = self.ask("order_count", by=CATEGORY)
        self.assertEqual({g["keys"][0]: g["values"][0] for g in found["groups"]}, {"office": "3", TEMPLATE: "2", None: "1"})
        self.assertEqual(found["total"], ["5"])

    def test_filters(self) -> None:
        for expected, filters in (
            ("10.00", [(STORE, "any_of", ["S1"])]),
            ("13.00", [(STORE, "any_of", ["S1", None])]),
            ("11.02", [(STORE, "none_of", ["S1"])]),
            ("8.02", [(STORE, "none_of", ["S1", None])]),
            ("4.00", [("gold.dim_store.store_type", "any_of", [None])]),
            ("1.00", [(CATEGORY, "any_of", [TEMPLATE])]),
            ("3.00", [(CATEGORY, "none_of", [TEMPLATE]), (SEGMENT, "any_of", ["gold"]), (STORE, "none_of", ["S1"])]),
            (None, [(STORE, "any_of", ["x' or 1=1 --"])]),
            (None, [(STATUS, "any_of", ["cancelled"])]),
        ):
            with self.subTest(filters=filters):
                self.assertEqual(self.ask(filters=filters)["total"], [expected])

    def test_the_shown_sql_gives_the_same_numbers(self) -> None:
        filters = [(CATEGORY, "none_of", ["it's", TEMPLATE])]
        found = self.ask(by=STORE, filters=filters)
        shown = self.lake.execute(found["sql"])
        value = [c[0] for c in shown.description].index("total_revenue")
        self.assertEqual([str(row[value]) for row in shown.fetchall()], [g["values"][0] for g in found["groups"]])
        self.assertNotIn("$mg_", found["sql"])

    def test_every_dimension_of_every_metric_can_be_asked(self) -> None:
        for metric in self.engine.metrics.values():
            for name in metric.dimensions:
                with self.subTest(metric=metric.name, dimension=name):
                    found = self.ask(metric.name, by=name, filters=[(name, "none_of", ["-"])])
                    self.assertEqual(found["total"], self.ask(metric.name)["total"])
                    self.assertGreater(found["groups_count"], 0)

    def test_two_currencies_are_never_added(self) -> None:
        with self.assertRaises(metrics.Refused) as refused:
            self.ask(end="2026-03-31")
        self.assertEqual((refused.exception.code, "EUR, USD" in str(refused.exception)), ("mixed_currencies", True))
        currency = "gold.fct_order_items.currency"
        euros = self.ask(end="2026-03-31", by=currency, filters=[(currency, "any_of", ["EUR"])])
        self.assertEqual((euros["total"], euros["metrics"][0]["unit"]["code"]), (["4.00"], "EUR"))
        self.assertEqual(self.ask("order_count", end="2026-03-31")["total"], ["6"])

    def test_a_repeated_key_is_an_error(self) -> None:
        self.lake.execute("INSERT INTO gold.dim_store VALUES ('S2', 'Again', 'physical', 'UTC')")
        try:
            for asked in ({"by": STORE}, {"filters": [("gold.dim_store.store_type", "any_of", ["online"])]}):
                with self.subTest(asked=asked), self.assertRaises(metrics.Refused) as refused:
                    self.ask(**asked)
                self.assertEqual(refused.exception.code, "key_not_unique")
            self.assertEqual(self.ask(by=SEGMENT)["total"], ["21.02"])
        finally:
            self.lake.execute("DELETE FROM gold.dim_store WHERE store_name = 'Again'")

    def test_the_complete_days(self) -> None:
        # The first moment is 2026-01-01 12:00 UTC, the last one 2026-03-01 12:00 UTC: both
        # days are cut off in UTC and in Tokyo.
        data = metrics.data_range(self.rows(metrics.range_sql(self.engine.metrics["total_revenue"].parts[0]))[0])
        expected = {"from": "2026-01-01", "through": "2026-03-01", "complete_from": "2026-01-02", "complete_through": "2026-02-28"}
        self.assertEqual(data, expected)
        self.lake.execute("BEGIN")
        self.lake.execute("UPDATE gold.fct_order_items SET payment_completed_at = '2026-03-01 20:00:00+00' WHERE order_id = 'O8'")
        # In Tokyo it is the 2nd already; in UTC the 1st goes on.
        data = metrics.data_range(self.rows(metrics.range_sql(self.engine.metrics["total_revenue"].parts[0]))[0])
        self.lake.execute("ROLLBACK")
        self.assertEqual(data["complete_through"], "2026-02-28")

    def test_the_values_to_filter_by(self) -> None:
        dimensions = self.engine.metrics["total_revenue"].dimensions
        self.assertEqual(self.rows(metrics.values_sql(dimensions[STORE])), [["S1", "Same name"], ["S2", "Same name"]])
        self.assertEqual(self.rows(metrics.values_sql(dimensions[CATEGORY])), [["office", "office"], [TEMPLATE, TEMPLATE]])

    def test_a_formula_of_two_tables_is_refused(self) -> None:
        manifest = json.loads(self.manifest)
        other = copy.deepcopy(next(m for m in manifest["metrics"] if m["name"] == "order_count"))
        other["name"] = "stores"
        other["type_params"]["metric_aggregation_params"]["semantic_model"] = "dim_store"
        manifest["metrics"].append(other)
        formula = next(m for m in manifest["metrics"] if m["name"] == "average_order_value")
        formula["type_params"]["metrics"][1]["name"] = "stores"
        with self.assertRaises(ValueError):
            metrics.read(manifest)

    def test_a_table_without_a_new_column_stops_only_its_metrics(self) -> None:
        good = metrics.range_sql(self.engine.metrics["total_revenue"].parts[0])
        asked = {"ranges": {"a": good, "b": "SELECT gone FROM gold.dim_store", "c": "SELECT 1 FROM gold.gone"}}
        with patch.object(metric_query.query, "connect", return_value=self.lake), redirect_stderr(StringIO()) as log:
            found = metric_query.answer(asked)
            refused = metric_query.answer({"ranges": {}, "reads": {"a": "SELECT gone FROM gold.dim_store"}})
        self.assertIsNotNone(found["ranges"]["a"])
        self.assertEqual((found["ranges"]["b"], found["ranges"]["c"], found["behind"]), (None, None, ["b"]))
        self.assertEqual(refused["code"], "column_missing")
        self.assertIn("gone", log.getvalue())

    def test_amounts_are_exact(self) -> None:
        self.assertEqual(Decimal(self.ask()["total"][0]), sum(Decimal(p["values"][0]) for p in self.ask()["line"]))


if __name__ == "__main__":
    unittest.main()
