"""Unit tests of the SQL editor (editor/): what it accepts before anything
runs, the dbt models it writes, and which saved models it leaves out. The
queries themselves are tested on a real stack (demo/dagster/tests/check_editor.py).

DuckDB is only in the pipeline image, so the tests of its parser are skipped
in pre-commit; demo/dagster/tests/integration.sh runs this file in the image."""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

DBT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DBT / "editor"))
import model_sql  # noqa: E402
import saved_models  # noqa: E402
import server  # noqa: E402

try:
    import duckdb
except ImportError:
    duckdb = None

PROJECT = {
    "gold": ["fct_order_items", "dim_store"],
    "silver": ["orders", "stores", "customers"],
    "bronze": ["raw_orders", "raw_log"],
}
# gold.customers has the name of a project's table in another schema.
SAVED = ["silver.steps", "gold.mine", "gold.customers"]
TABLES = model_sql.Tables(PROJECT, SAVED, {"bronze.raw_orders": "silver.orders"})


def column(name: str, kind: str) -> dict[str, str]:
    return {"name": name, "type": kind}


class Templates(unittest.TestCase):
    def test_accepted(self) -> None:
        for sql, plain in (
            ("select 1", "select 1"),
            ("select * from {{ ref('dim_store') }}", "select * from lake.gold.dim_store"),
            ("select * from {{ ref(\n  'orders'\n) }}", "select * from lake.silver.orders\n\n"),
            ("select * from {{ ref('gold__customers') }}", "select * from lake.gold.customers"),
            ("select * from {{ ref('customers') }}", "select * from lake.silver.customers"),
            ("select * from {{ ref('mine') }}, {{ ref('steps') }}", "select * from lake.gold.mine, lake.silver.steps"),
            ('select * from {{ source("bronze", "raw_orders") }}', "select * from lake.bronze.raw_orders"),
            ("select {{ local_date('o.at', 's.tz') }}", "select cast(timezone(s.tz, o.at) as date)"),
            ("{# a note with {{ anything }} #} select 1", " select 1"),
            ("select 1 -- don't {{ ref('dim_store') }}", "select 1 -- don't lake.gold.dim_store"),
            ("{# don't #}select 'a''b', \"it's\" /* isn't */", "select 'a''b', \"it's\" /* isn't */"),
            ("select '100%' as a, '{' as b, {'a': {'b': 1}} as c", None),
        ):
            with self.subTest(sql=sql):
                self.assertEqual(model_sql.resolve(sql, TABLES).plain, plain or sql)

    def test_refused(self) -> None:
        for sql in (
            "select '{{ env_var('HOME') }}'",
            # In a value a template would change what the query says.
            "select '{# secret #}x' as c",
            """select '{{ ref("dim_store") }}' as c""",
            "select $${# x #}$$",
            "{{ config(post_hook='drop table x') }} select 1",
            "{% set x = run_query('select 1') %} select 1",
            "select * from {{ ref('a' ~ var('b')) }}",
            "select * from {{ ref('dim_store').include(database=false) }}",
            "select * from {{ ref('{{ x }}') }}",
            "select 1 {# open",
            "{{ ref('dim_store', 'b', 'c') }}",
            "{{ ref('dim_store', 'b') }}",
            "{{ local_date('a') }}",
            "{{ ref('unknown') }}",
            "{{ source('silver', 'orders') }}",
            # Comment marks inside an argument, and marks that a comment splits.
            "select {{ local_date('{#', 'a') }} {{ var('x') }} {{ local_date('#}', 'a') }}",
            "select {{ local_date('a#}', 'b') }}, {{ var('x') }}",
            "select {{# #}{ var('x') }}",
            "select {{# x #}% set x = 1 %}",
            "select {{#}#}{{ var('x') }}",
        ):
            with self.subTest(sql=sql), self.assertRaises(model_sql.Invalid):
                model_sql.resolve(sql, TABLES)

    def test_line_of_the_problem(self) -> None:
        with self.assertRaisesRegex(model_sql.Invalid, "^Line 3:"):
            model_sql.resolve("select 1\n,{{ ref('orders') }}\n,{{ var('b') }}", TABLES)

    def test_local_date_is_the_projects_macro(self) -> None:
        text = (DBT / "macros/gold.sql").read_text(encoding="utf-8")
        body = re.search(r"macro local_date\(ts, tz\) -%\}(.*?)\{%- endmacro", text, re.DOTALL)[1].strip()
        macro = body.replace("{{ tz }}", "TZ").replace("{{ ts }}", "TS")
        self.assertEqual(model_sql.resolve("{{ local_date('TS', 'TZ') }}", TABLES).plain, macro)

    def test_two_saved_models_of_one_name(self) -> None:
        tables = model_sql.Tables(PROJECT, ["silver.x", "gold.x"])
        with self.assertRaisesRegex(model_sql.Invalid, "silver.x and gold.x"):
            model_sql.resolve("from {{ ref('x') }}", tables)
        self.assertEqual(model_sql.resolve("from {{ ref('silver__x') }}", tables).plain, "from lake.silver.x")

    def test_text(self) -> None:
        for sql in ("", " \n", "select '\0'", "x" * (server.SQL_MAX_BYTES + 1)):
            with self.assertRaises(server.Refused):
                server.check_text(sql)


class ProjectTables(unittest.TestCase):
    def setUp(self) -> None:
        patch = mock.patch.object(saved_models, "project_tables", return_value=PROJECT)
        patch.start()
        self.addCleanup(patch.stop)


class CreateTableAs(ProjectTables):
    def test_accepted(self) -> None:
        for sql, query, target in (
            ("select 1 as created", "select 1 as created", ("gold", None)),
            ("create table m as select 1", " select 1", ("gold", "m")),
            ("Create Or Replace Table gold.M AS\nselect 1", "\nselect 1", ("gold", "m")),
            ('create table if not exists lake . silver."m" as (select 1)', " (select 1)", ("silver", "m")),
            (
                "-- why\n/* x */ create /* y */ table m -- z\n as with a as (select 1) from a",
                "-- why\n/* x */ \n with a as (select 1) from a",
                ("gold", "m"),
            ),
        ):
            with self.subTest(sql=sql):
                text, created = model_sql.split(model_sql.resolve(sql, TABLES))
                self.assertEqual((text.plain, model_sql.target(created)), (query, target))

    def save(self, schema: str, name: str, sql: str) -> server.Refused:
        """The refusal of a save that never comes to run the SQL."""
        with (
            mock.patch.object(server, "tables", return_value=TABLES),
            mock.patch.object(server, "query", side_effect=AssertionError("it ran")),
            self.assertRaises(server.Refused) as refused,
        ):
            server.save(schema, name, sql)
        return refused.exception

    def test_refused(self) -> None:
        for sql, message in (
            ("create table other as select 1", "one name in both"),
            ("create table bronze.m as select 1", "table of gold or silver"),
            ("create table x.gold.m as select 1", "table of gold or silver"),
            ("create table silver.m as select 1", "a table of silver, not of gold"),
            ("create view m as select 1", "not as a view"),
            ("create temp table m as select 1", "not as a view"),
            ("create table m (a) as select 1", "without a column list"),
            ("create table m (a int)", "without a column list"),
        ):
            with self.subTest(sql=sql):
                self.assertIn(message, self.save("gold", "m", sql).detail)
        for sql in ("select 1 as a", "create table m as select 1 as a", "create table gold.m as select 1 as a"):
            with self.subTest(sql=sql):
                self.assertIn("a table of gold, not of silver", self.save("silver", "m", sql).detail)

    def test_long_text_ends_quickly(self) -> None:
        text = model_sql.Text("", "create table " + "/**/" * 10_000 + " x")
        self.assertIsNone(model_sql.split(text)[1])

    def test_a_run_says_how_it_would_be_saved(self) -> None:
        asked = []

        def query(request: dict) -> dict:
            asked.append(request)
            return {"columns": [column("a", "BIGINT")], "model": {"schema": request["schema"], "problem": None}}

        for sql, model, problem in (
            ("select 1 as a", ("gold", None), None),
            ("create table silver.new as select 1 as a", ("silver", "silver.new"), None),
            ("create table silver.orders as select 1 as a", ("silver", "silver.orders"), "table of the project"),
            ("create table gold.orders as select 1 as a", ("gold", "gold.orders"), None),
            ("create table bronze.new as select 1 as a", ("gold", None), "gold or silver"),
            ('create table "New one" as select 1 as a', ("gold", "gold.new one"), "lower-case letter"),
        ):
            with (
                self.subTest(sql=sql),
                mock.patch.object(server, "tables", return_value=TABLES),
                mock.patch.object(server, "query", side_effect=query),
                mock.patch.object(server, "all_uses", return_value={}),
            ):
                answer = server.run(sql)["model"]
                self.assertEqual((asked[-1]["schema"], asked[-1]["own"]), model)
                self.assertTrue(asked[-1]["text"]["plain"].strip().startswith("select 1"))
                if problem:
                    self.assertIn(problem, answer["problem"])
                else:
                    self.assertIsNone(answer["problem"])


class Places(unittest.TestCase):
    def test_a_place_in_the_text_that_was_sent(self) -> None:
        sent = (
            "{# ü\n #}create table m\n as select {{ local_date('a', 'b') }},\t'円' "
            "from {{ ref('orders') }} o, stores{# x #}, dim_store"
        )
        text, _ = model_sql.split(model_sql.resolve(sent, TABLES))
        self.assertEqual(sent.count("\n"), text.plain.count("\n"))
        for name, found in (
            ("lake.silver.orders", "{{ ref('orders') }}"),
            ("stores", "stores"),
            ("dim_store", "dim_store"),
            ("'円'", "'円'"),
        ):
            with self.subTest(name=name):
                start = text.plain.rindex(name)
                a, b = text.span(start, start + len(name))
                self.assertEqual((sent[a:b], a), (found, sent.rindex(found)))

    def test_the_line_of_an_error(self) -> None:
        import query

        for message, expected in (
            ("Error: x\n\nLINE 3: foo bar\n            ^^^", "Error: x\n\nLINE 2: foo bar\n            ^^^"),
            ("Error: x\n\nLINE 10: foo bar\n             ^^^", "Error: x\n\nLINE 9: foo bar\n            ^^^"),
            ("Error: 'LINE 5: y\n'\n\nLINE 3: foo\n        ^", "Error: 'LINE 5: y\n'\n\nLINE 2: foo\n        ^"),
            ("Error: no place", "Error: no place"),
        ):
            with self.subTest(message=message):
                self.assertEqual(query.one_line_up(message), expected)


@unittest.skipUnless(duckdb, "needs DuckDB: runs in the pipeline image")
class Tracing(unittest.TestCase):
    def setUp(self) -> None:
        self.con = duckdb.connect()

    def trace(self, sql: str, **options: object) -> model_sql.Traced:
        traced = model_sql.trace(self.con, sql, TABLES, **options)
        if traced.problem:
            raise model_sql.Invalid(traced.problem)
        return traced

    def test_the_text_stays_but_the_names(self) -> None:
        traced = self.trace(
            "-- é 円\nselect i.*, 'gold.dim_store' as t -- gold.dim_store\n"
            'from /* ü */ Gold."fct_order_items" i\njoin dim_store using (store_id) , '
            "lake . silver /* . */ . orders as r, gold.customers ; -- end;"
        )
        self.assertEqual(
            traced.model,
            "-- é 円\nselect i.*, 'gold.dim_store' as t -- gold.dim_store\n"
            "from /* ü */ {{ ref('fct_order_items') }} i\njoin {{ ref('dim_store') }} using (store_id) , "
            "{{ ref('orders') }} as r, {{ ref('gold__customers') }}  -- end;",
        )
        self.assertEqual(traced.depends_on, ["gold.customers", "gold.dim_store", "gold.fct_order_items", "silver.orders"])
        self.assertIn('"lake"."silver"."orders"', traced.compiled)
        self.assertIn('"lake"."gold"."customers"', traced.compiled)

    def test_with_names_are_not_tables(self) -> None:
        for sql, tables in (
            ("with orders as (select * from orders) select * from orders", ["silver.orders"]),
            ("with orders as (select 1) select * from Orders", []),
            ("with orders as (select 1) select * from silver.orders", ["silver.orders"]),
            ("with a as (select * from orders), orders as (select 1) select * from a, orders", ["silver.orders"]),
            ("with orders as (select 1) select * from (with a as (from orders) from a)", []),
            (
                "select (with orders as (select 1 v) select v from orders), (select max(v) from orders)",
                ["silver.orders"],
            ),
            ("with recursive orders as (select 1 x union all select x + 1 from orders where x < 3) from orders", []),
            (
                "with recursive orders as (select x from orders union all select x + 1 from orders where x < 3) from orders",
                ["silver.orders"],
            ),
            (
                "from stores where exists (from orders) order by (select max(x) from mine)",
                ["gold.mine", "silver.orders", "silver.stores"],
            ),
            ("from orders union all (from stores)", ["silver.orders", "silver.stores"]),
            ("select * from (pivot orders on x in (1, 2) using sum(y))", ["silver.orders"]),
        ):
            with self.subTest(sql=sql):
                self.assertEqual(self.trace(sql).depends_on, tables)

    def test_the_rows_are_those_of_the_text(self) -> None:
        """The traced SQL gives what DuckDB gives for the SQL as it was written."""
        self.con.execute("attach ':memory:' as lake")
        for schema in model_sql.SCHEMAS:
            self.con.execute(f"create schema lake.{schema}")
            for name in ("orders", "stores", "dim_store", "mine"):
                if f"{schema}.{name}" not in TABLES.named(name):
                    continue
                self.con.execute(f"create table lake.{schema}.{name} as select '{name}' as v, 1 as x")
        self.con.execute("set search_path = 'lake.gold,lake.silver,lake.bronze'")
        for sql in (
            "with orders as (select v || '+' as v from orders) select * from orders, stores",
            "with a as (select * from orders), orders as (select 'cte' as v) select a.v, orders.v from a, orders",
            "with recursive orders as (select x from orders union all select x + 1 from orders where x < 3) from orders",
            "select gold.dim_store.v, dim_store.x from gold.dim_store",
            "select lake.gold.dim_store.v, m.v from lake.gold.dim_store, MINE m",
            "select r.i, u from range(2) r(i), unnest([1, 2]) t(u), generate_series(1, 2) order by all",
        ):
            with self.subTest(sql=sql):
                traced = self.con.execute(self.trace(sql).compiled).fetchall()
                self.assertEqual(traced, self.con.execute(sql).fetchall())

    def test_refused(self) -> None:
        for sql, message in (
            ("select 1; select 2", "one SELECT"),
            ("drop table orders", "one SELECT"),
            ("pivot orders on x using sum(y)", "one SELECT"),
            ("selec 1", "Parser error"),
            ("describe select 1", "DESCRIBE"),
            ("summarize orders", "DESCRIBE"),
            ("select * from (show tables)", "DESCRIBE"),
            ("table orders", "select \\* from orders"),
            ("from customers", "gold.customers and silver.customers: write the one you mean"),
            ("from bronze.raw_orders", "reads bronze.raw_orders cannot be saved.*Read silver.orders"),
            ("from raw_orders", "Read silver.orders"),
            ("from bronze.raw_log", "reads silver and gold"),
            ("select * from unknown", "unknown is not a table"),
            ("select * from other.orders", "not a table"),
            ("select * from memory.gold.mine", "not a table"),
            ("select * from 'a.csv'", "not a table"),
            ("select * from duckdb_settings", "not a table"),
            ("select * from duckdb_settings()", "cannot use duckdb_settings"),
            ("select * from query('select 1')", "cannot use query"),
            ("select * from system.main.query_table(['orders'])", "cannot use query_table"),
            ("with a as (from read_text('x')) select 1", "cannot use read_text"),
            ("select * from orders, lateral (from glob(v))", "cannot use glob"),
            ("select current_setting('x')", "function current_setting"),
            ("select 'x'.CURRENT_SETTING()", "function"),
            ("select getvariable('x')", "function getvariable"),
            ("select pg_sleep(1)", "function pg_sleep"),
            ("select get_block_size('lake')", "function get_block_size"),
            ("select format_type(1, 2)", "function format_type"),
            # DuckDB does not take the Kelvin sign for a k.
            ('with "\u212ax" as (select 1) select * from kx', "kx is not a table"),
            ("select list_transform([1], x -> write_log('a'))", "function write_log"),
            ("select max(x) over (order by nextval('s')) from orders", "function nextval"),
            ("select * from orders at (version => cast(getvariable('v') as int))", "function getvariable"),
            ("select '{', '{ x }}' from orders", None),
            ("select '{{ x }}'", "template marks"),
            ("select '{% x' from orders", "template marks"),
        ):
            with self.subTest(sql=sql):
                if message is None:
                    self.trace(sql)
                    continue
                with self.assertRaisesRegex(model_sql.Invalid, message):
                    self.trace(sql)

    def test_functions_that_compute_stay(self) -> None:
        self.trace(
            "select now(), random(), uuid(), nullif(a, 1), split_part(b, '-', 1), date_trunc('month', c), unnest([1]), "
            "row_number() over (), sum(a) filter (a > 1), coalesce(a, 1), json_extract(b, '$.x'), a::decimal(10, 2), "
            "strftime(c, '%Y'), list_transform([1], x -> x + 1), approx_quantile(a, 0.5), pg_typeof(a), list_sum([1]) from orders"
        )

    def test_refused_tables(self) -> None:
        with self.assertRaisesRegex(model_sql.Invalid, "^because$"):
            self.trace("from mine", refused={"gold.mine": "because"})

    def test_silver_reads_silver_only(self) -> None:
        self.assertEqual(self.trace("from orders, steps", schema="silver").depends_on, ["silver.orders", "silver.steps"])
        with self.assertRaisesRegex(model_sql.Invalid, "gold.dim_store is Gold"):
            self.trace("from orders, dim_store", schema="silver")

    def test_a_model_never_means_itself(self) -> None:
        """gold.customers from customers is the Silver table, at the first save and at every later one."""
        for tables in (TABLES, model_sql.Tables(PROJECT)):
            traced = model_sql.trace(self.con, "from customers", tables, own="gold.customers")
            self.assertEqual((traced.depends_on, traced.problem), (["silver.customers"], None))
        with self.assertRaisesRegex(model_sql.Invalid, "^itself$"):
            self.trace("from mine", own="gold.mine", refused={"gold.mine": "itself"})

    def warnings(self, sent: str, exist: list[str]) -> list[tuple]:
        """exist: the tables in the lakehouse, in the order of DuckDB's search path."""
        text, _ = model_sql.split(model_sql.resolve(sent, TABLES))
        names = model_sql.trace(self.con, text.plain, TABLES).names
        found = model_sql.warnings(text, names, TABLES, lambda name: [t for t in exist if t.endswith(f".{name}")])
        for warning in found:
            line = sent.split("\n")[warning["line"] - 1]
            name = warning["name"].split("\n")[0]
            self.assertEqual(line[warning["column"] - 1 :][: len(name)], name)
        return [(w["code"], w["line"], w["column"], w["name"], w["replacement"]) for w in found]

    def test_warnings(self) -> None:
        exist = ["gold.customers", "gold.dim_store", "silver.customers", "silver.orders", "bronze.raw_orders"]
        for sent, expected in (
            ("from silver.orders, lake.gold.dim_store, {{ ref('mine') }}", []),
            ("with orders as (select 1) from orders", []),
            ("from range(3)", []),
            ("from orders o", [("schema_missing", 1, 6, "orders", "silver.orders")]),
            (
                "-- é 円\n{# ü\n#}select\t'円', {{ local_date('a', 'b') }} from /* ü */ \"Orders\" o,\n\tdim_store;",
                [
                    ("schema_missing", 3, 55, '"Orders"', "silver.orders"),
                    ("schema_missing", 4, 2, "dim_store", "gold.dim_store"),
                ],
            ),
            ("create table silver.x\nas from orders", [("schema_missing", 2, 9, "orders", "silver.orders")]),
            ("from customers", [("schema_ambiguous", 1, 6, "customers", "gold.customers")]),
            (
                "from raw_orders, Bronze . raw_log",
                [
                    ("schema_missing", 1, 6, "raw_orders", "bronze.raw_orders"),
                    ("reads_bronze", 1, 6, "raw_orders", "silver.orders"),
                    ("reads_bronze", 1, 18, "Bronze . raw_log", None),
                ],
            ),
            (
                "from {{ source('bronze',\n'raw_orders') }}",
                [("reads_bronze", 1, 6, "{{ source('bronze',\n'raw_orders') }}", "silver.orders")],
            ),
            ("summarize bronze.raw_orders", [("reads_bronze", 1, 11, "bronze.raw_orders", "silver.orders")]),
            ("table bronze.raw_orders", [("reads_bronze", 1, 7, "bronze.raw_orders", "silver.orders")]),
        ):
            with self.subTest(sent=sent):
                self.assertEqual(self.warnings(sent, exist), expected)

    def test_declared_tables_in_lower_case(self) -> None:
        sql = 'select Orders.V from Orders, GOLD."Dim_Store", Gold.Unknown, (from Orders) O'
        names, _ = model_sql.read(self.con, sql)
        self.assertEqual(
            model_sql.as_declared(sql, names, TABLES),
            'select Orders.V from orders, gold."dim_store", Gold.Unknown, (from orders) O',
        )

    def test_deep_nesting(self) -> None:
        with self.assertRaises(model_sql.Invalid):
            self.trace("select " + "+".join(["1"] * 20_000))


class SavedModels(unittest.TestCase):
    """Which saved models are left out, with a dbt that refuses some of them."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        models = Path(directory.name)
        paths = {"MODELS": models, "BUILD": models / "build", "PREVIOUS": models / "previous"}
        patches = [mock.patch.multiple(saved_models, **paths), mock.patch.object(server, "PREVIOUS", paths["PREVIOUS"])]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.tables = PROJECT
        for target, value in (("project_tables", lambda: self.tables), ("dbt", self.dbt)):
            patch = mock.patch.object(saved_models, target, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.unreadable: set[str] = set()
        server.problems.forget()

    def dbt(self, project: Path, *args: str, seconds: int = 0) -> None:
        for path in (project / "models/custom").glob("*.sql"):
            if path.stem in self.unreadable:
                raise saved_models.DbtError(f"cannot read {path.stem}")

    def write(self, table: str, *reads: str) -> None:
        """reads: the names of models in dbt."""
        text = "select 1 " + " ".join(f"{{{{ ref('{name}') }}}}" for name in reads)
        server.replace(saved_models.build_file(table, "yml"), "{}")
        server.replace(saved_models.build_file(table, "sql"), text)
        server.replace(saved_models.text_file(table), f"select {table}")

    def test_only_the_broken_ones_are_left_out(self) -> None:
        self.write("gold.fine", "orders", "gold__also_fine")
        self.write("gold.also_fine", "dim_store")
        self.write("gold.orders", "orders")
        self.write("silver.orders2")
        self.write("gold.gone", "dropped_model")
        self.write("gold.reads_gone", "gold__gone")
        self.write("gold.reads_deleted", "silver__deleted")
        self.write("silver.stores")
        self.write("gold.old_format")
        saved_models.build_file("gold.old_format", "sql").unlink()
        self.assertEqual(
            saved_models.problems(self.tables),
            {
                "gold.gone": "It reads dropped_model, which no longer exists.",
                "gold.reads_gone": "It reads gold.gone, which is itself left out.",
                "gold.reads_deleted": "It reads silver.deleted, which no longer exists.",
                "silver.stores": "The project itself now has this table: save the model under another name.",
                "gold.old_format": "It has no dbt model: save it again.",
            },
        )

    def test_dbt_decides_last(self) -> None:
        for table, reads in (("gold.a", ()), ("gold.b", ("gold__a",)), ("silver.a", ())):
            self.write(table, *reads)
        self.unreadable = {"gold__a"}
        self.assertEqual(
            saved_models.problems(self.tables),
            {"gold.a": "cannot read gold__a", "gold.b": "It reads gold.a, which is itself left out."},
        )

    def test_install(self) -> None:
        self.write("gold.a")
        self.write("silver.a")
        self.write("gold.b", "missing")
        with tempfile.TemporaryDirectory() as directory, mock.patch("sys.stderr"):
            custom = Path(directory) / "models/custom"
            custom.mkdir(parents=True)
            (custom / "deleted.sql").touch()
            saved_models.install(Path(directory))
            self.assertEqual(
                sorted(p.name for p in custom.iterdir()),
                ["gold__a.sql", "gold__a.yml", "silver__a.sql", "silver__a.yml"],
            )
            self.assertEqual([p.name for p in Path(directory).iterdir()], ["models"])

    def test_list_and_delete(self) -> None:
        self.write("gold.orders", "orders", "dim_store")
        self.write("silver.b", "orders")
        self.write("gold.b", "gold__orders", "silver__b")
        self.write("gold.broken", "missing")
        with mock.patch.object(server.project_reads, "reads", {"gold.dim_store": ["silver.stores"]}):
            listed = {f"{m['schema']}.{m['name']}": m for m in server.models()["models"]}
        self.assertEqual(
            [table for table in listed if listed[table]["custom"]], ["silver.b", "gold.b", "gold.broken", "gold.orders"]
        )
        self.assertFalse(listed["silver.orders"]["custom"])
        self.assertEqual(listed["gold.dim_store"]["depends_on"], ["silver.stores"])
        self.assertEqual(listed["gold.orders"]["sql"], "select gold.orders")
        self.assertEqual(listed["gold.orders"]["depends_on"], ["gold.dim_store", "silver.orders"])
        self.assertIsNone(listed["gold.orders"]["problem"])
        self.assertIn("missing", listed["gold.broken"]["problem"])
        with self.assertRaises(server.Refused) as refused:
            server.delete("gold", "orders")
        self.assertEqual((refused.exception.code, refused.exception.status), ("invalid_sql", 422))
        self.assertIn("gold.orders is read by gold.b", refused.exception.detail)
        with self.assertRaises(server.Refused) as refused:
            server.delete("silver", "orders")
        self.assertEqual(refused.exception.code, "model_not_found")
        for schema, name in (("gold", "b"), ("gold", "orders"), ("silver", "b"), ("gold", "broken")):
            self.assertEqual(server.delete(schema, name), {"schema": schema, "name": name})
        self.assertEqual(saved_models.saved(), [])
        self.assertEqual([p for p in saved_models.MODELS.rglob("*") if p.is_file()], [])

    def test_circles(self) -> None:
        self.write("gold.a", "gold__b")
        self.write("gold.c", "gold__a")
        self.write("silver.b")
        refused = server.refusals("gold.b", {"gold.x": "why"})
        self.assertEqual(sorted(refused), ["gold.a", "gold.b", "gold.c", "gold.x"])
        self.assertIn("gold.c itself reads gold.a", refused["gold.c"])
        self.assertEqual(list(server.refusals("silver.b", {})), ["silver.b"])

    def test_tables(self) -> None:
        """The names are never old; the columns are read again when a table or a column may be new."""
        built = {"silver.orders": [column("a", "BIGINT")]}
        asked = []

        def query(request: dict) -> dict:
            asked.append(request["describe"])
            return {table: built[table] for table in request["describe"] if table in built}

        def listed() -> dict:
            return {(t["schema"], t["name"]): (t["kind"], t["columns"]) for t in server.all_tables()["tables"]}

        with (
            mock.patch.dict(PROJECT, {"gold": [], "silver": ["orders"], "bronze": ["raw_log"]}),
            mock.patch.object(server, "query", query),
            mock.patch.object(server, "columns_of", server.Columns()),
        ):
            self.assertEqual(
                list(listed().items()),
                [(("silver", "orders"), ("model", built["silver.orders"])), (("bronze", "raw_log"), ("source", None))],
            )
            built["bronze.raw_log"] = [column("b", "DATE")]
            self.assertEqual(listed()["bronze", "raw_log"], ("source", built["bronze.raw_log"]))
            asked.clear()
            listed()
            self.assertEqual(asked, [])  # nothing can have changed
            self.write("gold.orders", "orders")
            self.assertEqual(listed()["gold", "orders"], ("saved", None))
            built["gold.orders"] = [column("a", "BIGINT")]
            self.assertEqual(listed()["gold", "orders"], ("saved", built["gold.orders"]))
            asked.clear()
            more = [column("a", "BIGINT"), column("c", "DATE")]
            yaml = server.properties("orders", "gold", more, None)
            server.replace(saved_models.build_file("gold.orders", "yml"), yaml)
            listed()  # saved with one more column, not built
            built["gold.orders"] = more
            self.assertEqual(listed()["gold", "orders"], ("saved", more))
            self.assertEqual([t[0] for t in listed()], ["silver", "gold", "bronze"])
            server.delete("gold", "orders")
            self.assertNotIn(("gold", "orders"), listed())


class ProjectReads(unittest.TestCase):
    def test_the_silver_table_of_a_bronze_one(self) -> None:
        """From the manifest: the only reader, or the only one with a row per key."""

        def model(table: str, macros: list[str], *reads: str) -> tuple[str, dict]:
            schema, name = table.split(".")
            node = {"schema": schema, "name": f"m_{name}", "alias": name, "resource_type": "model"}
            return f"model.p.{name}", {**node, "depends_on": {"macros": macros, "nodes": [f"source.p.{r}" for r in reads]}}

        names = ("raw_a", "raw_b", "raw_c", "commits")
        state = [saved_models.CURRENT_STATE]
        manifest = {
            "sources": {f"source.p.{n}": {"schema": "bronze", "name": n, "resource_type": "source"} for n in names},
            "nodes": dict(
                [
                    model("silver.first", state, "raw_a", "commits"),
                    model("silver.first_versions", [], "raw_a", "commits"),
                    model("silver.second", [], "raw_b", "commits"),
                    model("silver.third", state, "commits"),
                    ("test.p.t", {"schema": "x", "name": "t", "resource_type": "test"}),
                ]
            ),
        }

        def dbt(project: Path, *args: str, seconds: int) -> None:
            (project / "target").mkdir()
            (project / "target/manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        with mock.patch.object(saved_models, "dbt", dbt):
            reads, silver_of = saved_models.project_reads()
        self.assertEqual(silver_of, {"bronze.raw_a": "silver.first", "bronze.raw_b": "silver.second"})
        self.assertEqual(reads["silver.first"], ["bronze.commits", "bronze.raw_a"])

    def test_the_projects_macro(self) -> None:
        text = (DBT / "macros/silver.sql").read_text(encoding="utf-8")
        self.assertIn(f"macro {saved_models.CURRENT_STATE.rpartition('.')[2]}(", text)


class Properties(unittest.TestCase):
    def test_types_and_config(self) -> None:
        columns = [column("a", "BIGINT"), column("b", "DECIMAL(38,2)"), column("c", "TIMESTAMP WITH TIME ZONE")]
        for schema in ("silver", "gold"):
            model = json.loads(server.properties("orders", schema, columns, None))["models"][0]
            self.assertEqual([c["data_type"] for c in model["columns"]], ["bigint", "decimal(38,2)", "timestamptz"])
            self.assertEqual(
                (model["name"], model["config"]["alias"], model["config"]["schema"]),
                (f"{schema}__orders", "orders", schema),
            )

    def test_refused_columns(self) -> None:
        for columns in (
            [column("count_star()", "BIGINT")],
            [column("Upper", "BIGINT")],
            [column("a", "HUGEINT")],
            [column("a", "INTEGER[]")],
            [column("a", "BIGINT"), column("a", "BIGINT")],
        ):
            with self.subTest(columns=columns), self.assertRaises(server.Refused):
                server.properties("m", "gold", columns, None)

    def test_a_built_table_only_gains_columns(self) -> None:
        table = [column("a", "BIGINT")]
        server.properties("m", "gold", [column("a", "BIGINT"), column("b", "DATE")], table)
        for columns in ([column("b", "DATE")], [column("a", "VARCHAR")]):
            with self.subTest(columns=columns), self.assertRaises(server.Refused):
                server.properties("m", "gold", columns, table)


class Names(ProjectTables):
    def test_names(self) -> None:
        for schema, name in (("gold", "daily_sales"), ("silver", "daily_sales"), ("gold", "orders")):
            server.check_name(schema, name)
        for name in ("", "../x", "A", "1a", "a-b", "a.b", "a\n", "a" * 64):
            with self.subTest(name=name), self.assertRaises(server.Refused):
                server.check_name("gold", name)
        with self.assertRaises(server.Refused):
            server.check_name("bronze", "a")

    def test_only_the_projects_schema_and_name_are_taken(self) -> None:
        for schema, name in (("gold", "dim_store"), ("silver", "orders")):
            with self.assertRaises(server.Refused) as refused:
                server.check_name(schema, name)
            self.assertEqual(refused.exception.code, "model_name_taken")


if __name__ == "__main__":
    unittest.main()
