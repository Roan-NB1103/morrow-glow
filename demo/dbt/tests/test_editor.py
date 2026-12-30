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

TABLES = {
    "gold": ["fct_order_items", "dim_store", "mine"],
    "silver": ["orders", "stores"],
    "bronze": ["raw_orders"],
}


def column(name: str, kind: str) -> dict[str, str]:
    return {"name": name, "type": kind}


class Templates(unittest.TestCase):
    def test_accepted(self) -> None:
        for sql, plain in (
            ("select 1", "select 1"),
            ("select * from {{ ref('dim_store') }}", "select * from lake.gold.dim_store"),
            ("select * from {{ ref(\n  'orders'\n) }}", "select * from lake.silver.orders"),
            ('select * from {{ source("bronze", "raw_orders") }}', "select * from lake.bronze.raw_orders"),
            ("select {{ local_date('o.at', 's.tz') }}", "select cast(timezone(s.tz, o.at) as date)"),
            ("{# a note with {{ anything }} #} select 1", " select 1"),
            ("select '100%' as a, '{' as b, {'a': {'b': 1}} as c", None),
        ):
            with self.subTest(sql=sql):
                self.assertEqual(model_sql.resolve(sql, TABLES), plain or sql)

    def test_refused(self) -> None:
        for sql in (
            "select '{{ env_var('HOME') }}'",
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
        self.assertEqual(model_sql.resolve("{{ local_date('TS', 'TZ') }}", TABLES), macro)

    def test_text(self) -> None:
        for sql in ("", " \n", "select '\0'", "x" * (server.SQL_MAX_BYTES + 1)):
            with self.assertRaises(server.Refused):
                server.check_text(sql)


class CreateTableAs(unittest.TestCase):
    def test_accepted(self) -> None:
        for sql, query in (
            ("select 1 as created", "select 1 as created"),
            ("create table m as select 1", " select 1"),
            ("Create Or Replace Table gold.M AS\nselect 1", "\nselect 1"),
            ('create table if not exists lake . gold."m" as (select 1)', " (select 1)"),
            (
                "-- why\n/* x */ create /* y */ table m -- z\n as with a as (select 1) from a",
                "-- why\n/* x */  with a as (select 1) from a",
            ),
        ):
            with self.subTest(sql=sql):
                self.assertEqual(model_sql.select_of(sql, "m"), query)

    def test_refused(self) -> None:
        for sql, message in (
            ("create table other as select 1", "one name in both"),
            ("create table silver.m as select 1", "tables of gold"),
            ("create table x.gold.m as select 1", "tables of gold"),
            ("create view m as select 1", "not as a view"),
            ("create temp table m as select 1", "not as a view"),
            ("create table m (a) as select 1", "without a column list"),
            ("create table m (a int)", "without a column list"),
        ):
            with self.subTest(sql=sql), self.assertRaisesRegex(model_sql.Invalid, message):
                model_sql.select_of(sql, "m")

    def test_long_text_ends_quickly(self) -> None:
        self.assertIsNone(model_sql.created_table("create table " + "/**/" * 10_000 + " x"))

    def test_run_names_the_table(self) -> None:
        with mock.patch.object(server, "tables", return_value=TABLES), self.assertRaises(server.Refused) as refused:
            server.run("create or replace table gold.mine as select 1")
        self.assertEqual(refused.exception.code, "invalid_sql")
        self.assertIn("gold.mine", refused.exception.detail)
        self.assertIn('"Save as model" with the name mine', refused.exception.detail)


@unittest.skipUnless(duckdb, "needs DuckDB: runs in the pipeline image")
class Tracing(unittest.TestCase):
    def setUp(self) -> None:
        self.con = duckdb.connect()

    def trace(self, sql: str, refused: dict[str, str] | None = None) -> model_sql.Traced:
        return model_sql.trace(self.con, sql, TABLES, refused or {})

    def test_the_text_stays_but_the_names(self) -> None:
        traced = self.trace(
            "-- é 円\nselect i.*, 'gold.dim_store' as t -- gold.dim_store\n"
            'from /* ü */ Gold."fct_order_items" i\njoin dim_store using (store_id) , lake . bronze /* . */ . raw_orders as r ; -- end;'
        )
        self.assertEqual(
            traced.model,
            "-- é 円\nselect i.*, 'gold.dim_store' as t -- gold.dim_store\n"
            "from /* ü */ {{ ref('fct_order_items') }} i\njoin {{ ref('dim_store') }} using (store_id) , "
            "{{ source('bronze', 'raw_orders') }} as r  -- end;",
        )
        self.assertEqual(traced.depends_on, ["bronze.raw_orders", "gold.dim_store", "gold.fct_order_items"])
        self.assertIn('"lake"."bronze"."raw_orders"', traced.compiled)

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
            for name in TABLES[schema]:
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
            "strftime(c, '%Y'), list_transform([1], x -> x + 1), approx_quantile(a, 0.5) from orders"
        )

    def test_refused_tables(self) -> None:
        with self.assertRaisesRegex(model_sql.Invalid, "^because$"):
            self.trace("from mine", {"gold.mine": "because"})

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
        for module in (saved_models, server):
            patch = mock.patch.multiple(module, **paths)
            patch.start()
            self.addCleanup(patch.stop)
        self.tables = {**TABLES, "gold": ["fct_order_items", "dim_store"]}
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

    def write(self, name: str, *reads: str) -> None:
        text = "select 1 " + " ".join("{{ ref('%s') }}" % table for table in reads)
        server.replace(saved_models.BUILD / f"{name}.yml", "{}")
        server.replace(saved_models.BUILD / f"{name}.sql", text)
        server.replace(saved_models.MODELS / f"{name}.sql", f"select {name}")

    def test_only_the_broken_ones_are_left_out(self) -> None:
        self.write("fine", "orders", "also_fine")
        self.write("also_fine", "dim_store")
        self.write("gone", "dropped_model")
        self.write("reads_gone", "gone")
        self.write("stores")
        self.write("old_format")
        (saved_models.BUILD / "old_format.sql").unlink()
        self.assertEqual(
            saved_models.problems(self.tables),
            {
                "gone": "It reads gold.dropped_model, which no longer exists.",
                "reads_gone": "It reads gold.gone, which is itself left out.",
                "stores": "The project itself now has a model of this name: save this one under another name.",
                "old_format": "It has no dbt model: save it again.",
            },
        )

    def test_dbt_decides_last(self) -> None:
        for name, reads in (("a", ()), ("b", ("a",)), ("c", ())):
            self.write(name, *reads)
        self.unreadable = {"a"}
        self.assertEqual(
            saved_models.problems(self.tables),
            {"a": "cannot read a", "b": "It reads gold.a, which is itself left out."},
        )

    def test_install(self) -> None:
        self.write("a")
        self.write("b", "missing")
        with tempfile.TemporaryDirectory() as directory, mock.patch("sys.stderr"):
            custom = Path(directory) / "models/custom"
            custom.mkdir(parents=True)
            (custom / "deleted.sql").touch()
            saved_models.install(Path(directory))
            self.assertEqual(sorted(p.name for p in custom.iterdir()), ["a.sql", "a.yml"])
            self.assertEqual([p.name for p in Path(directory).iterdir()], ["models"])

    def test_list_and_delete(self) -> None:
        self.write("a", "orders", "dim_store")
        self.write("b", "a")
        self.write("broken", "missing")
        listed = {m["name"]: m for m in server.models()["models"] if m["custom"]}
        self.assertEqual(listed["a"]["sql"], "select a")
        self.assertEqual(listed["a"]["depends_on"], ["gold.dim_store", "silver.orders"])
        self.assertIsNone(listed["a"]["problem"])
        self.assertIn("gold.missing", listed["broken"]["problem"])
        with self.assertRaises(server.Refused) as refused:
            server.delete("a")
        self.assertEqual((refused.exception.code, refused.exception.detail[:14]), ("model_in_use", "a is read by b"))
        server.delete("b")
        server.delete("a")
        server.delete("broken")
        self.assertEqual(saved_models.names(), [])

    def test_circles(self) -> None:
        self.write("a", "b")
        self.write("c", "a")
        uses = {name: saved_models.depends_on(name, self.tables) for name in saved_models.names()}
        self.assertEqual(server.readers("b", uses), {"a": "gold.b", "c": "gold.a"})


class Properties(unittest.TestCase):
    def test_types_and_config(self) -> None:
        text = server.properties(
            "m", [column("a", "BIGINT"), column("b", "DECIMAL(38,2)"), column("c", "TIMESTAMP WITH TIME ZONE")], None
        )
        model = json.loads(text)["models"][0]
        self.assertEqual([c["data_type"] for c in model["columns"]], ["bigint", "decimal(38,2)", "timestamptz"])
        self.assertEqual(model["config"]["schema"], "gold")

    def test_refused_columns(self) -> None:
        for columns in (
            [column("count_star()", "BIGINT")],
            [column("Upper", "BIGINT")],
            [column("a", "HUGEINT")],
            [column("a", "INTEGER[]")],
            [column("a", "BIGINT"), column("a", "BIGINT")],
        ):
            with self.subTest(columns=columns), self.assertRaises(server.Refused):
                server.properties("m", columns, None)

    def test_a_built_table_only_gains_columns(self) -> None:
        table = [column("a", "BIGINT")]
        server.properties("m", [column("a", "BIGINT"), column("b", "DATE")], table)
        for columns in ([column("b", "DATE")], [column("a", "VARCHAR")]):
            with self.subTest(columns=columns), self.assertRaises(server.Refused):
                server.properties("m", columns, table)


class Names(unittest.TestCase):
    def test_names(self) -> None:
        self.assertEqual(server.model_name("store_daily_sales"), "store_daily_sales")
        for name in ("", "../x", "A", "1a", "a-b", "a.b", "a\n", "a" * 64):
            with self.subTest(name=name), self.assertRaises(server.Refused):
                server.model_name(name)

    def test_project_models_are_taken(self) -> None:
        with self.assertRaises(server.Refused) as refused:
            server.model_name("fct_order_items")
        self.assertEqual(refused.exception.code, "model_name_taken")


if __name__ == "__main__":
    unittest.main()
