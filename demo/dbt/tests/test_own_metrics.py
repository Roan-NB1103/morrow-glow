"""Tests of people's own metrics and charts (editor/own_metrics.py, ADR-0025).

They go through the service's routes, with the image's dbt and MetricFlow, on a
small lakehouse in a DuckDB file; the numbers are compared with direct SQL and
exact fractions. dbt, MetricFlow and DuckDB are only in the pipeline image, so
most are skipped in pre-commit; demo/dagster/tests/integration.sh runs this file."""

from __future__ import annotations

import datetime
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from fractions import Fraction
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

DBT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DBT / "editor"))
import metric_query  # noqa: E402
import metrics  # noqa: E402
import own_metrics  # noqa: E402
import query  # noqa: E402
import saved_models  # noqa: E402
import server  # noqa: E402

try:
    import duckdb
    import metricflow
except ImportError:
    duckdb = metricflow = None

OPENAPI = DBT.parents[1] / "crates/control-plane/src/openapi.json"
FORM = {"label": "Amount", "table": "gold.sales", "calculation": "sum", "column": "amount", "unit": {"kind": "number"}}
SETTINGS = {"name": "Mine", "metric": "total_revenue", "grain": "day", "period": {"kind": "last", "days": 30}, "chart": "line"}


class Shapes(unittest.TestCase):
    def refused(self, shape, base: dict, **changed: object) -> str:
        with self.assertRaises(metrics.Refused) as caught:
            shape({**base, **changed})
        return caught.exception.code

    def test_forms(self) -> None:
        self.assertEqual(own_metrics.form_in(FORM)["description"], "")
        ratio = {"label": "R", "calculation": "ratio", "parts": ["a", "b"], "unit": {"kind": "percentage"}}
        self.assertEqual(own_metrics.form_in(ratio)["table"], None)
        for base, changed in (
            (FORM, {"label": " "}),
            (FORM, {"label": "x" * 81}),
            (FORM, {"calculation": "median"}),
            (FORM, {"calculation": ["sum"]}),
            (FORM, {"calculation": "count"}),
            (FORM, {"column": None}),
            (FORM, {"unit": None}),
            (FORM, {"unit": {}}),
            (FORM, {"unit": {"kind": "currency"}}),
            (FORM, {"unit": {"kind": "number", "column": "currency"}}),
            (FORM, {"calculation": "count_distinct"}),  # with a unit
            (FORM, {"parts": ["a", "b"]}),
            (FORM, {"filters": [{"operator": "any_of", "values": ["x"]}]}),
            (FORM, {"sql": "1"}),
            (ratio, {"parts": ["a"]}),
            (ratio, {"table": "gold.sales"}),
            (ratio, {"unit": {"kind": "number"}}),
        ):
            with self.subTest(changed=changed):
                self.assertEqual(self.refused(own_metrics.form_in, base, **changed), "invalid_body")

    def test_charts(self) -> None:
        self.assertIsNone(own_metrics.settings_in(SETTINGS)["dimension"])
        for period in (
            {"kind": "all"},
            {"kind": "year", "year": 2026},
            {"kind": "dates", "start": "2026-01-01", "end": "2026-01-02"},
        ):
            self.assertEqual(own_metrics.settings_in({**SETTINGS, "period": period})["period"], period)
        for changed in (
            {"name": ""},
            {"chart": "pie"},
            {"grain": "year"},
            {"metric": None},
            {"period": "all"},
            {"period": {"kind": "all", "days": 7}},
            {"period": {"kind": "last", "days": 8}},
            {"period": {"kind": "year", "year": "2026"}},
            {"rows": []},
        ):
            with self.subTest(changed=changed):
                self.assertEqual(self.refused(own_metrics.settings_in, SETTINGS, **changed), "invalid_body")

    def test_limits_match_the_document(self) -> None:
        if not OPENAPI.exists():
            return  # the image has no contract; pre-commit compares them
        schemas = json.loads(OPENAPI.read_text(encoding="utf-8"))["components"]["schemas"]
        form, chart = schemas["MetricForm"]["properties"], schemas["ChartSettings"]["properties"]
        self.assertEqual(form["label"]["maxLength"], own_metrics.TEXT_MAX_CHARS)
        self.assertEqual(form["description"]["maxLength"], own_metrics.DESCRIPTION_MAX_CHARS)
        self.assertEqual(form["calculation"]["enum"], [*own_metrics.AGGREGATIONS, "ratio"])
        self.assertEqual(chart["name"]["maxLength"], own_metrics.TEXT_MAX_CHARS)
        self.assertEqual(chart["chart"]["enum"], list(own_metrics.CHART_KINDS))
        self.assertEqual(schemas["ChartPeriod"]["properties"]["days"]["enum"], list(own_metrics.LAST_DAYS))
        self.assertEqual(schemas["TableMeaning"]["properties"]["group_by"]["maxItems"], own_metrics.COLUMNS_MAX_COUNT)


# The project's tables, as far as its metrics need them, then people's.
LAKE = """
create schema gold; create schema silver;
create table gold.dim_date as select unnest(generate_series(date '2025-12-01', date '2026-03-31', interval 1 day))::date as date_day;
create table gold.dim_store as select * from (values ('S1', 'Same name', 'online', 'UTC'), ('S2', 'Same name', 'physical', 'Asia/Tokyo'),
    ('S3', 'Third', 'physical', 'UTC')) as t(store_id, store_name, store_type, timezone);
create table gold.dim_product (product_id varchar, product_name varchar, category varchar);
create table gold.dim_customer_scd2 (customer_version_id varchar, segment varchar, city varchar);
create table gold.fct_order_items as select i as order_item_id, 'O' || (i // 2) as order_id, 'S' || (1 + i % 3) as store_id,
    'P1' as product_id, 'V1' as customer_version_id, if(i % 5 = 0, 'cancelled', 'completed') as order_status,
    date '2026-01-01' + (i % 20)::int as payment_completed_date_local,
    (date '2026-01-01' + (i % 20)::int)::timestamptz as payment_completed_at,
    (i * 1.37)::decimal(12, 2) as line_amount, (i % 7)::decimal(12, 2) as refund_amount, 'USD' as currency from range(200) as r(i);
create table gold.sales as select i as sale, date '2026-01-01' + (i % 25)::int as day, if(i % 11 = 0, null, 'S' || (1 + i % 3)) as shop,
    if(i % 6 = 0, null, (i * 0.77 - 20)::decimal(12, 2)) as amount, (i % 4)::int as quantity, 'USD' as currency,
    ['paid', 'open', '{{ 7 * 7 }}'][1 + i % 3] as month, i % 2 = 0 as is_gift, 0.5::double as weight,
    date '2026-01-01' as "a__b" from range(300) as r(i);
create table gold.shops as select * from (values ('S1', 'north'), ('S2', 'south'), ('S3', 'south')) as t(shop, region);
create table gold.visits as select i as visit, date '2025-12-28' + (i % 20)::int as on_day, 'S' || (1 + i % 3) as shop,
    (i % 9)::bigint as visitors, 'EUR' as money from range(100) as r(i);
"""
SALES = {
    "key": ["sale"],
    "date_column": "day",
    "group_by": ["month", "is_gift"],
    "links": [{"column": "shop", "table": "gold.shops"}],
}
SHOPS = {"key": ["shop"], "date_column": None, "group_by": ["region"], "links": []}
VISITS = {"key": [], "date_column": "on_day", "group_by": [], "links": [{"column": "shop", "table": "gold.shops"}]}
OWN = {"gold.sales": SALES, "gold.shops": SHOPS, "gold.visits": VISITS}
MONEY = {"kind": "currency", "column": "currency"}


@unittest.skipIf(metricflow is None, "DuckDB and MetricFlow are only in the pipeline image")
class Service(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.semantic = saved_models.project_reads()[2]

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        models = Path(directory.name) / "models"
        self.lake = duckdb.connect(str(Path(directory.name) / "lake.duckdb"))
        self.addCleanup(self.lake.close)
        self.lake.execute("SET TimeZone = 'UTC'")
        self.lake.execute(LAKE)
        for name, path in {"MODELS": models, "BUILD": models / "build", "PREVIOUS": models / "previous"}.items():
            patcher = patch.object(saved_models, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)
        for table in OWN:
            columns = [{"name": c} for c in self.lake.table(f"lake.{table}").columns]
            saved_models.replace(saved_models.text_file(table), "select 1")
            saved_models.replace(saved_models.build_file(table, "sql"), "select 1")
            saved_models.replace(saved_models.build_file(table, "yml"), json.dumps({"models": [{"columns": columns}]}))
        self.log = StringIO()
        for patcher in (
            patch.object(server, "child", self.child),
            patch.object(server.problems, "known", {}),
            patch.object(metric_query.query, "connect", lambda: self.lake),
            redirect_stderr(self.log),
        ):
            patcher.__enter__()
            self.addCleanup(patcher.__exit__, None, None, None)
        self.start()

    def start(self) -> None:
        patcher = patch.object(server, "people", own_metrics.Own())
        patcher.start()
        self.addCleanup(patcher.stop)
        with patch.object(own_metrics.threading.Thread, "start", lambda thread: thread._target()):
            server.people.start(self.semantic)
        server.columns_of.known = {}

    def child(self, script: str, request: dict, late: str) -> dict:
        if script == "query.py":
            return query.describe_all(self.lake, request["describe"])
        result = metric_query.answer(json.loads(json.dumps(request)))
        if "error" in result:
            raise server.Refused(422, result["code"], result["error"])
        return json.loads(json.dumps(result))

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        return server.metric_request(method, f"/metrics{path}", "", body or {})

    def refused(self, method: str, path: str, body: dict | None = None) -> tuple[str, str]:
        with self.assertRaises((metrics.Refused, server.Refused)) as caught:
            self.call(method, path, body)
        return caught.exception.code, str(caught.exception)

    def mean(self, *tables: str) -> None:
        for table in tables or ("gold.shops", "gold.sales", "gold.visits"):
            self.call("PUT", f"/tables/{table.replace('.', '/')}", OWN[table])

    def define(self, name: str, **changed: object) -> dict:
        return self.call("PUT", f"/definitions/{name}", {**FORM, **changed})

    def ratio(self, name: str, *parts: str, unit: dict | None = None) -> dict:
        return self.call("PUT", f"/definitions/{name}", {"label": name, "calculation": "ratio", "parts": list(parts), "unit": unit})

    def ask(self, metric: str, by: str | None = None, grain: str = "day", filters: tuple = (), **period: str) -> dict:
        body = {
            "metrics": [metric],
            "dimensions": [by] if by else [],
            "grain": grain,
            "period": {"start": "2025-12-01", "end": "2026-02-28", **period},
            "filters": [{"dimension": d, "operator": o, "values": v} for d, o, v in filters],
        }
        return self.call("POST", "/query", body)

    # --- Tables.

    def test_the_tables_and_a_proposal(self) -> None:
        listed = {t["table"]: t for t in self.call("GET", "/tables")["tables"]}
        self.assertEqual(set(OWN), {name for name, t in listed.items() if not t["declared"]})
        lines = listed["gold.fct_order_items"]
        self.assertEqual(
            (lines["meaning"]["key"], lines["meaning"]["date_column"]), (["order_item_id"], "payment_completed_date_local")
        )
        self.assertIn({"column": "store_id", "table": "gold.dim_store"}, lines["meaning"]["links"])
        self.assertEqual(
            lines["filters"], [{"dimension": "gold.fct_order_items.order_status", "operator": "none_of", "values": ["cancelled"]}]
        )
        self.assertIsNone(listed["gold.sales"]["meaning"])
        self.mean("gold.shops")
        found = self.call("GET", "/tables/gold/sales")
        self.assertEqual((found["rows"], found["keys"], found["dates"]), (300, ["sale"], ["day", "a__b"]))
        self.assertEqual(
            found["links"],
            [
                {"column": "shop", "table": "gold.shops", "unmatched": 0},
                {"column": "shop", "table": "gold.dim_store", "unmatched": 0},
            ],
        )
        self.assertEqual(self.refused("GET", "/tables/gold/dim_date")[0], "table_not_found")
        self.assertIsNone(next(t for t in self.call("GET", "/tables")["tables"] if t["table"] == "gold.sales")["meaning"])

    def test_a_wrong_meaning_is_refused(self) -> None:
        self.mean("gold.shops")
        for says, changed in (
            ("no column gone", {"group_by": ["gone"]}),
            ("does not identify a row: 28 rows have no value", {"key": ["shop"], "links": []}),
            ("does not identify a row: 4 keys are there more than once", {"key": ["quantity"]}),
            ("is not a column of type DATE", {"date_column": "month"}),
            ("the date column", {"group_by": ["day"]}),
            ("type DOUBLE", {"group_by": ["weight"]}),
            ("two underscores", {"date_column": "a__b"}),
            ("twice", {"group_by": ["month", "month"]}),
            ("same table", {"links": [{"column": c, "table": "gold.shops"} for c in ("shop", "month")]}),
            ("to itself", {"links": [{"column": "shop", "table": "gold.sales"}]}),
            ("first which one column", {"links": [{"column": "shop", "table": "gold.visits"}]}),
            ("the key of gold.shops VARCHAR", {"links": [{"column": "quantity", "table": "gold.shops"}]}),
            ("cannot be a link too", {"links": [{"column": "sale", "table": "gold.shops"}]}),
        ):
            with self.subTest(says=says):
                code, detail = self.refused("PUT", "/tables/gold/sales", {**SALES, **changed})
                self.assertEqual(code, "invalid_meaning")
                self.assertIn(says, detail)
        self.assertEqual(self.refused("PUT", "/tables/gold/dim_store", SHOPS)[0], "table_declared")
        self.assertFalse(own_metrics.file("meanings", "gold.sales").exists())

    # --- Metrics.

    def test_every_calculation(self) -> None:
        self.mean()
        paid = [{"dimension": "gold.sales.month", "operator": "none_of", "values": ["{{ 7 * 7 }}"]}]
        for name, form, sql in (
            ("sold", {"unit": MONEY}, "sum(amount)"),
            ("smallest", {"calculation": "smallest"}, "min(amount)"),
            ("select", {"calculation": "largest", "column": "quantity"}, "max(quantity)"),
            ("month", {"calculation": "count", "column": None, "unit": None}, "count(*)"),
            ("shops", {"calculation": "count_distinct", "column": "shop", "unit": None}, "count(distinct shop)"),
        ):
            for filters, where in (([], "true"), (paid, "month <> '{{ 7 * 7 }}'")):
                with self.subTest(name=name, filters=filters):
                    made = self.define(f"{name}_{len(filters)}", filters=filters, **form)
                    self.assertEqual((made["custom"], made["stage"], made["table"]), (True, None, "gold.sales"))
                    self.assertEqual(made["form"]["filters"], filters)
                    found = self.ask(made["name"], by="gold.shops.region")
                    total, *_ = self.lake.execute(f"select ({sql})::varchar from gold.sales where {where}").fetchone()
                    self.assertEqual(found["total"], [total])
                    truth = self.lake.execute(
                        f"select region, ({sql})::varchar from gold.sales left join gold.shops using (shop) where {where} group by 1"
                    ).fetchall()
                    self.assertEqual({g["keys"][0]: g["values"][0] for g in found["groups"]}, dict(truth))
        self.assertEqual(self.ask("sold_0")["metrics"][0]["unit"], {"kind": "currency", "code": "USD"})

    def test_groups_by_the_key_of_a_linked_table(self) -> None:
        self.mean()
        names = {d["name"] for d in self.define("sold")["dimensions"]}
        self.assertEqual(names, {"gold.sales.month", "gold.sales.is_gift", "gold.shops.shop", "gold.shops.region"})
        self.assertEqual(len(self.ask("sold", by="gold.shops.shop")["groups"]), 4)  # three shops and no value
        self.lake.execute("insert into gold.shops values ('S1', 'again')")
        self.assertEqual(self.ask("sold")["metrics"][0]["name"], "sold")
        with self.assertRaisesRegex(metrics.Refused, "gold.shops.shop is there more than once"):
            self.ask("sold", by="gold.shops.region")

    def test_a_metric_on_a_table_of_the_project(self) -> None:
        made = self.define("lines", table="gold.fct_order_items", column="line_amount", unit=MONEY)
        self.assertIn("gold.dim_store.store_id", {d["name"] for d in made["dimensions"]})
        truth = self.lake.execute("select sum(line_amount)::varchar from gold.fct_order_items").fetchone()[0]
        self.assertEqual(self.ask("lines")["total"], [truth])
        before = self.ask("total_revenue", by="gold.dim_store.store_id")
        self.assertEqual({len(before["groups"]), before["groups_count"]}, {3})

    def test_averages_and_ratios_are_exact(self) -> None:
        self.mean()
        self.define("sold", unit=MONEY)
        self.define("open", calculation="count", column=None, unit=None,
                    filters=[{"dimension": "gold.sales.month", "operator": "any_of", "values": ["open"]}])  # fmt: skip
        self.define("rows", calculation="count", column=None, unit=None)
        self.define("average", calculation="average", unit=MONEY)
        self.define("visitors", table="gold.visits", column="visitors")
        self.ratio("open_share", "open", "rows", unit={"kind": "percentage"})
        self.ratio("sold_per_visitor", "sold", "visitors")
        self.ratio("sold_per_revenue", "sold", "total_revenue")
        sales, visits = "gold.sales", "gold.visits"
        revenue = "(select * from gold.fct_order_items where order_status <> 'cancelled')"
        # Their dividend and divisor, each with its table and date, and the days that both have.
        cases = {
            "average": (("sum(amount)", sales, "day"), ("count(amount)", sales, "day"), ("2026-01-01", "2026-01-25")),
            "open_share": (("count(*) filter (month = 'open')", sales, "day"), ("count(*)", sales, "day"), ("2026-01-01", "2026-01-25")),
            "sold_per_visitor": (("sum(amount)", sales, "day"), ("sum(visitors)", visits, "on_day"), ("2026-01-01", "2026-01-16")),
            "sold_per_revenue": (("sum(amount)", sales, "day"),
                                 ("sum(line_amount - refund_amount)", revenue, "payment_completed_date_local"),
                                 ("2026-01-01", "2026-01-20")),
        }  # fmt: skip
        compared = 0
        for name, (dividend, divisor, (first, last)) in cases.items():
            for grain in ("day", "week", "month"):
                found = self.ask(name, grain=grain)
                parts = [
                    dict(
                        self.lake.execute(
                            f"select coalesce(date_trunc('{grain}', {date})::date::varchar, 'total'), {value} from {table} "
                            f"where {date} between '{first}' and '{last}' group by grouping sets ((date_trunc('{grain}', {date})), ())"
                        ).fetchall()
                    )
                    for value, table, date in (dividend, divisor)
                ]
                shown = {p["start"]: p["values"][0] for p in found["line"]} | {"total": found["total"][0]}
                self.assertEqual(set(shown), {*parts[0], *parts[1]})
                for start, value in shown.items():
                    of, to = parts[0].get(start, 0), parts[1].get(start)
                    compared += 1
                    if of is None or not to:
                        self.assertIsNone(value, (name, start))
                    else:
                        self.assertLessEqual(
                            abs(Fraction(value) - Fraction(of) / Fraction(to)), Fraction(1, 2 * 10**6), (name, start)
                        )
        self.assertGreater(compared, 80)
        share, per_visitor = self.ask("open_share"), self.ask("sold_per_visitor", by="gold.shops.region")
        self.assertEqual((share["total"], share["metrics"][0]["unit"]), (["0.333333"], {"kind": "percentage"}))
        self.assertEqual(share["metrics"][0]["stage"], "in_development")
        self.assertEqual(share["metrics"][0]["warnings"], [])
        self.assertEqual(per_visitor["metrics"][0]["unit"], {"kind": "currency", "code": "USD"})
        self.assertEqual([w["code"] for w in per_visitor["metrics"][0]["warnings"]], ["days_left_out"])
        self.assertIn("only 2026-01-01 to 2026-01-16 counts", per_visitor["metrics"][0]["warnings"][0]["message"])
        listed = {m["name"]: m for m in self.call("GET", "")["metrics"]}
        self.assertEqual((listed["sold_per_visitor"]["table"], listed["average"]["table"]), (None, "gold.sales"))
        self.assertEqual(listed["sold_per_visitor"]["data"]["from"], "2026-01-01")
        self.assertEqual({d["name"] for d in listed["sold_per_visitor"]["dimensions"]}, {"gold.shops.shop", "gold.shops.region"})
        # The SQL for the editor stands on its own.
        shown = self.lake.execute(per_visitor["sql"])
        place = [c[0] for c in shown.description].index("sold_per_visitor")
        self.assertEqual(
            [row[place] and str(row[place]) for row in shown.fetchall()], [g["values"][0] for g in per_visitor["groups"]]
        )

    def test_zero_and_nothing(self) -> None:
        self.mean()
        self.define("sold")
        self.define("rows", calculation="count", column=None, unit=None)
        self.define("open", filters=[{"dimension": "gold.sales.month", "operator": "any_of", "values": ["nowhere"]}])
        self.ratio("nothing", "open", "rows")
        self.ratio("by_nothing", "rows", "open")
        self.ratio("empty", "sold", "rows")
        self.assertEqual(self.ask("nothing")["total"], ["0.000000"])  # a dividend without rows
        self.assertEqual({p["values"][0] for p in self.ask("nothing")["line"]}, {"0.000000"})
        self.assertEqual(self.ask("by_nothing")["total"], [None])  # a divisor without rows
        self.lake.execute("update gold.sales set amount = null")
        self.assertEqual(self.ask("empty")["total"], [None])  # rows with only empty values
        self.lake.execute("update gold.sales set amount = 0")
        self.assertEqual(self.ask("empty")["total"], ["0.000000"])
        self.assertEqual(self.ask("empty", start="2027-01-01", end="2027-01-02")["total"], [None])

    def test_currencies_of_both_parts(self) -> None:
        self.mean()
        self.define("sold", unit=MONEY)
        self.define("spent", table="gold.visits", column="visitors", unit={"kind": "currency", "column": "money"})
        self.define("rows", calculation="count", column=None, unit=None)
        self.ratio("odd", "sold", "spent")
        self.ratio("rows_per_spent", "rows", "spent")
        for name in ("odd",):
            with self.assertRaisesRegex(metrics.Refused, "EUR, USD"):
                self.ask(name)
        self.assertEqual(self.ask("rows_per_spent")["metrics"][0]["unit"], {"kind": "number"})
        self.assertEqual(self.refused("PUT", "/definitions/share",
                                      {"label": "x", "calculation": "ratio", "parts": ["rows", "sold"], "unit": {"kind": "percentage"}}),
                         ("invalid_definition", "A percentage needs two parts of the same kind: two amounts or two counts."))  # fmt: skip

    def test_a_wrong_definition_is_refused_and_stores_nothing(self) -> None:
        self.mean("gold.shops", "gold.sales")
        self.define("average", calculation="average")
        for code, says, changed in (
            ("invalid_definition", "no column gone", {"column": "gone"}),
            ("invalid_definition", "type DOUBLE", {"column": "weight"}),
            ("invalid_definition", "type VARCHAR", {"calculation": "average", "column": "month"}),
            ("invalid_definition", "not a text", {"unit": {"kind": "currency", "column": "quantity"}}),
            ("invalid_definition", "no meaning yet", {"table": "gold.visits", "column": "visitors"}),
            ("invalid_definition", "no date column", {"table": "gold.shops", "calculation": "count", "column": None, "unit": None}),
            ("table_not_built", "not built", {"table": "gold.gone"}),
            ("unknown_dimension", "no dimension gold.sales.shop",
             {"filters": [{"dimension": "gold.sales.shop", "operator": "any_of", "values": ["S1"]}]}),
        ):  # fmt: skip
            with self.subTest(says=says):
                found, detail = self.refused("PUT", "/definitions/wrong", {**FORM, **changed})
                self.assertEqual(found, code)
                self.assertIn(says, detail)
        for name, parts in (
            ("wrong", ["average", "order_count"]),
            ("wrong", ["average_order_value", "order_count"]),
            ("wrong", ["gone", "gone"]),
        ):
            self.assertEqual(self.refused("PUT", f"/definitions/{name}", {"label": "x", "calculation": "ratio", "parts": parts})[0],
                             "invalid_definition")  # fmt: skip
        self.assertEqual(self.refused("PUT", "/definitions/order_count", FORM)[0], "metric_name_taken")
        self.assertEqual(self.refused("PUT", "/definitions/Wrong", FORM)[0], "invalid_definition")
        self.assertEqual(self.refused("DELETE", "/definitions/wrong")[0], "metric_not_found")
        self.assertFalse(own_metrics.file("metrics", "wrong").exists())
        self.assertEqual(self.ask("average")["metrics"][0]["name"], "average")

    def test_a_file_too_large_for_a_backup_is_refused(self) -> None:
        self.mean()
        long = [{"dimension": "gold.sales.month", "operator": "none_of", "values": [f"{i}" * 400 for i in range(100, 200)]}]
        self.assertEqual(self.refused("PUT", "/definitions/long", {**FORM, "filters": long})[0], "too_large")
        self.assertEqual([m["name"] for m in self.call("GET", "")["metrics"] if m["custom"]], [])

    def test_a_metric_can_have_the_name_of_a_column_beside_it(self) -> None:
        """`store` is what the form makes of the label Store, and the project's name for the stores."""
        self.mean()
        store = "gold.dim_store.store_id"
        of_orders = {"table": "gold.fct_order_items", "column": "line_amount"}
        self.define("right", **of_orders)
        self.ratio("right_each", "right", "order_count")
        parts = ("total", "line", "groups", "groups_count", "points")
        one, each = ({p: self.ask(m, by=store)[p] for p in parts} for m in ("right", "right_each"))
        self.assertTrue(one["points"] and each["points"])
        for name in ("store", "place", "metric_time__day", "currency", "key", "dividend"):
            self.define(name, **of_orders)
            answer = self.ask(name, by=store)
            self.assertEqual({p: answer[p] for p in parts}, one, name)
            shown = self.lake.execute(answer["sql"]).fetchall()
            self.assertEqual(sorted(str(row[-1]) for row in shown), sorted(g["values"][0] for g in one["groups"]), name)
            self.call("DELETE", f"/definitions/{name}")
            self.ratio(name, "right", "order_count")
            answer = self.ask(name, by=store)
            self.assertEqual({p: answer[p] for p in parts}, each, name)
            self.call("DELETE", f"/definitions/{name}")

    def test_a_bad_one_does_not_stop_what_comes_before_what_it_needs(self) -> None:
        self.mean()
        self.define("sold")
        self.define("bad")
        broken = {**server.people.forms["bad"], "filters": [{"dimension": "gold.gone.x", "operator": "any_of", "values": ["a"]}]}
        own_metrics.write("metrics", "bad", broken)
        self.start()
        self.assertEqual([key for key in server.people.problems], [("metric", "bad")])
        self.assertTrue(self.ask("sold", by="gold.shops.region")["groups"])

    def test_the_projects_metric_wins_over_one_of_the_same_name(self) -> None:
        self.mean()
        project = self.ask("order_count")["total"]
        self.define("sold")
        own_metrics.write("metrics", "order_count", server.people.forms["sold"])
        ratio = {"label": "Each", "description": "", "calculation": "ratio", "parts": ["sold", "order_count"]}
        own_metrics.write("metrics", "each", own_metrics.form_in(ratio))
        self.start()
        self.assertEqual(self.ask("order_count")["total"], project)
        listed = [m for m in self.call("GET", "")["metrics"] if m["name"] == "order_count"]
        self.assertEqual([(m["custom"], m["problem"] is None) for m in listed], [(False, True), (True, False)])
        self.assertEqual(self.refused("POST", "/query", {"metrics": ["each"]})[0], "metric_has_problem")
        self.assertEqual(self.refused("DELETE", "/definitions/order_count")[0], "in_use")
        self.call("DELETE", "/definitions/each")
        self.call("DELETE", "/definitions/order_count")
        self.assertEqual(self.ask("order_count")["total"], project)
        self.assertEqual(self.refused("DELETE", "/definitions/order_count")[0], "metric_name_taken")

    def test_a_spoilt_file_stops_nothing_else(self) -> None:
        self.mean()
        self.define("sold")
        saved_models.replace(own_metrics.file("charts", "0123456789ab"), "[]")
        saved_models.replace(own_metrics.file("metrics", "half"), json.dumps({**server.people.forms["sold"], "label": "\ud800"}))
        self.start()
        self.assertEqual([m["name"] for m in self.call("GET", "")["metrics"] if m["custom"]], ["sold"])
        self.define("more")

    def test_nothing_is_deleted_while_the_check_at_start_reads_it(self) -> None:
        self.mean()
        self.define("sold", table="gold.visits", column="visitors")
        with patch.object(server, "people", own_metrics.Own()):
            with patch.object(own_metrics.threading.Thread, "start", lambda thread: None):
                server.people.start(self.semantic)
            for path in ("/definitions/sold", "/tables/gold/visits"):
                self.assertEqual(self.refused("DELETE", path)[0], "metrics_unavailable")
            with patch.object(server.people, "usable", side_effect=RuntimeError("a mistake of ours")):
                server.people.check()
            self.assertEqual(self.refused("POST", "/query", {"metrics": ["sold"]})[0], "metric_has_problem")
            self.call("DELETE", "/definitions/sold")

    def test_a_table_is_behind_when_one_that_it_reads_is(self) -> None:
        uses = {"gold.top": ["silver.base"], "silver.base": []}
        with (
            patch.object(server, "all_uses", lambda: uses),
            patch.object(server, "own_tables", lambda tables: tables),
            patch.object(server.problems, "get", dict),
            patch.object(saved_models, "text_file", lambda table: Mock(**{"stat.return_value.st_mtime": 100})),
        ):

            def behind(top: int, base: int) -> list[str]:
                times = {"gold.top": top, "silver.base": base}
                built = {
                    t: datetime.datetime.fromtimestamp(v, datetime.UTC).replace(tzinfo=None).isoformat() for t, v in times.items()
                }
                return [w["code"] for w in server.old_rows(["gold.top"], built)]

            self.assertEqual(server.with_reads(["gold.top"]), ["gold.top", "silver.base"])
            self.assertEqual(behind(top=300, base=200), [])
            self.assertEqual(behind(top=300, base=50), ["table_behind"])
            self.assertEqual(behind(top=50, base=200), ["table_behind"])

    def test_what_others_need_stays(self) -> None:
        self.mean()
        month = [{"dimension": "gold.sales.month", "operator": "any_of", "values": ["open"]}]
        sold = self.define("sold", filters=month)
        self.define("rows", calculation="count", column=None, unit=None)
        self.ratio("each", "sold", "rows")
        tables = {t["table"]: t["version"] for t in self.call("GET", "/tables")["tables"]}
        code, detail = self.refused("PUT", "/tables/gold/sales", {**SALES, "group_by": [], "version": tables["gold.sales"]})
        self.assertEqual(code, "in_use")
        self.assertIn("sold", detail)
        self.assertEqual(
            self.refused("PUT", "/tables/gold/shops", {**SHOPS, "key": [], "version": tables["gold.shops"]})[0], "in_use"
        )
        average = {**FORM, "calculation": "average", "version": sold["version"]}
        self.assertEqual(self.refused("PUT", "/definitions/sold", average)[0], "in_use")
        self.assertEqual(self.refused("DELETE", "/definitions/sold")[0], "in_use")
        self.assertEqual(self.refused("DELETE", "/tables/gold/shops")[0], "in_use")
        with self.assertRaisesRegex(server.Refused, "used by rows, sold") as refused:
            server.delete("gold", "sales")
        self.assertEqual((refused.exception.code, refused.exception.status), ("in_use", 422))
        for name in ("each", "sold", "rows"):
            self.call("DELETE", f"/definitions/{name}")
        server.delete("gold", "sales")
        self.assertFalse(own_metrics.file("meanings", "gold.sales").exists())
        self.assertEqual([m["name"] for m in self.call("GET", "")["metrics"] if m["custom"]], [])

    def test_two_tabs(self) -> None:
        self.mean("gold.shops", "gold.sales")
        first = self.define("sold")["version"]
        self.assertEqual(self.define("sold")["version"], first)  # the same again
        self.assertEqual(self.refused("PUT", "/definitions/sold", {**FORM, "label": "Other"})[0], "changed_meanwhile")
        second = self.define("sold", label="Mine", version=first)["version"]
        self.assertEqual(
            self.refused("PUT", "/definitions/sold", {**FORM, "label": "Theirs", "version": first})[0], "changed_meanwhile"
        )
        self.assertNotEqual(first, second)
        before = saved_models.PREVIOUS / "metrics" / "sold.json"
        self.assertEqual(json.loads(before.read_text(encoding="utf-8"))["label"], "Amount")

    def test_after_a_start(self) -> None:
        self.mean()
        self.define("sold")
        self.define("visitors", table="gold.visits", column="visitors")
        self.ratio("each", "sold", "visitors")
        form = own_metrics.form_in(FORM)
        saved_models.replace(own_metrics.file("metrics", "bad"), json.dumps({**form, "table": "gold.fct_payments"}))
        saved_models.replace(own_metrics.file("metrics", "gone"), json.dumps({**form, "column": "gone"}))
        # As from a damaged backup: no text of a file may reach SQL.
        saved_models.replace(own_metrics.file("metrics", "hostile"), json.dumps({**form, "column": "amount) + (1"}))
        saved_models.replace(own_metrics.file("metrics", "shapeless"), "[]")
        saved_models.replace(own_metrics.file("meanings", "gold.gone"), json.dumps(SHOPS))
        with patch.object(own_metrics.Own, "check", lambda own: None):
            self.start()
            self.assertEqual(self.ask("order_count")["metrics"][0]["name"], "order_count")
            self.assertEqual({m["problem"] for m in self.call("GET", "")["metrics"] if m["custom"]}, {own_metrics.CHECKING})
            self.assertEqual(self.refused("PUT", "/definitions/new", FORM)[0], "metrics_unavailable")
        self.start()
        listed = {m["name"]: m["problem"] for m in self.call("GET", "")["metrics"] if m["custom"]}
        self.assertEqual({name for name, problem in listed.items() if problem is None}, {"sold", "visitors", "each"})
        self.assertEqual(set(listed), {"sold", "visitors", "each", "bad", "gone"})
        self.assertEqual(listed["gone"], "gold.sales has no column gone.")
        with self.assertRaises(metrics.Refused) as caught:
            self.ask("bad")
        self.assertEqual(caught.exception.code, "metric_has_problem")
        # A table that lost a column takes its metrics with it, and nothing else.
        saved_models.replace(
            saved_models.build_file("gold.sales", "yml"), json.dumps({"models": [{"columns": [{"name": "sale"}]}]})
        )
        self.start()
        listed = {m["name"]: m["problem"] for m in self.call("GET", "")["metrics"] if m["custom"]}
        self.assertEqual({name for name, problem in listed.items() if problem is None}, {"visitors"})
        self.call("DELETE", "/definitions/bad")

    def test_old_tables_are_said(self) -> None:
        self.mean()
        self.define("sold")
        with patch.object(metric_query, "built", lambda con, table: "2026-01-01T00:00:00"):
            self.assertEqual([w["code"] for w in self.ask("sold")["metrics"][0]["warnings"]], ["table_behind"])
            os.utime(saved_models.text_file("gold.sales"), (0, 0))
            self.assertEqual(self.ask("sold")["metrics"][0]["warnings"], [])
        with patch.object(server.problems, "known", {"gold.sales": "It is broken."}):
            listed = next(m for m in self.call("GET", "")["metrics"] if m["name"] == "sold")
            self.assertEqual([w["code"] for w in listed["warnings"]], ["table_left_out"])

    # --- Charts.

    def test_a_chart(self) -> None:
        self.mean()
        version = self.define("sold")["version"]
        month = {"dimension": "gold.sales.month", "operator": "any_of", "values": ["open"]}
        saved = self.call("POST", "/charts", {**SETTINGS, "metric": "sold", "dimension": "gold.shops.region", "filters": [month]})
        self.assertRegex(saved["id"], own_metrics.CHART_ID)
        self.assertEqual((saved["problem"], saved["definition_changed"]), (None, False))
        self.assertEqual(self.refused("POST", "/charts", {**SETTINGS, "name": "MINE"})[0], "chart_name_taken")
        self.assertEqual(self.refused("POST", "/charts", {**SETTINGS, "name": "x", "dimension": "gold.gone.x"})[0], "invalid_chart")
        self.assertEqual(self.refused("POST", "/charts", {**SETTINGS, "name": "x", "metric": "gone"})[0], "invalid_chart")
        path = f"/charts/{saved['id']}"
        renamed = self.call(
            "PUT", path, {**SETTINGS, "name": "Other", "metric": "sold", "filters": [month], "version": saved["version"]}
        )
        self.assertEqual(self.refused("PUT", path, {**SETTINGS, "version": saved["version"]})[0], "changed_meanwhile")
        # A new label changes nothing in the numbers; a new column does.
        version = self.define("sold", label="Sold", version=version)["version"]
        self.assertFalse(self.call("GET", "/charts")["charts"][0]["definition_changed"])
        self.define("sold", column="quantity", version=version)
        self.assertTrue(self.call("GET", "/charts")["charts"][0]["definition_changed"])
        again = {k: v for k, v in renamed.items() if k not in ("id", "problem", "definition_changed")}
        self.assertFalse(self.call("PUT", path, again)["definition_changed"])
        tables = {t["table"]: t["version"] for t in self.call("GET", "/tables")["tables"]}
        self.call("PUT", "/tables/gold/sales", {**SALES, "group_by": ["is_gift"], "version": tables["gold.sales"]})
        self.assertIn("gold.sales.month", self.call("GET", "/charts")["charts"][0]["problem"])
        self.call("DELETE", "/definitions/sold")
        self.start()
        self.assertEqual(self.call("GET", "/charts")["charts"][0]["problem"], "The metric sold was deleted.")
        self.call("DELETE", path)
        self.assertEqual(self.refused("DELETE", path)[0], "chart_not_found")


if __name__ == "__main__":
    unittest.main()
