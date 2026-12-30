"""Unit tests of the model editor (editor/server.py): what it accepts before
anything runs, and the YAML it writes. The queries themselves are tested on a
real stack (demo/dagster/tests/integration.sh)."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "editor"))
import server  # noqa: E402


def column(name: str, kind: str) -> dict[str, str]:
    return {"name": name, "type": kind}


class Templates(unittest.TestCase):
    def test_accepted(self) -> None:
        for sql in (
            "select 1",
            "select * from {{ ref('dim_store') }}",
            'select * from {{ source("bronze", "raw_orders") }}',
            "select {{ local_date('o.ordered_at', 's.timezone') }} from {{ref('orders')}} o",
            "{# a note with {{ anything }} #} select 1",
            "select '100%' as a, '{' as b",
        ):
            with self.subTest(sql=sql):
                server.check_templates(sql)

    def test_refused(self) -> None:
        for sql in (
            "select '{{ env_var('HOME') }}'",
            "{{ config(post_hook='drop table x') }} select 1",
            "{% set x = run_query('select 1') %} select 1",
            "select * from {{ ref('a' ~ var('b')) }}",
            "select * from {{ ref('a').include(database=false) }}",
            "select * from {{ ref('{{ x }}') }}",
            "select 1 {# open",
            "{{ ref('a', 'b', 'c') }}",
        ):
            with self.subTest(sql=sql), self.assertRaises(server.Refused) as refused:
                server.check_templates(sql)
            self.assertEqual(refused.exception.code, "invalid_sql")

    def test_line_of_the_problem(self) -> None:
        with self.assertRaises(server.Refused) as refused:
            server.check_templates("select 1\n,{{ ref('a') }}\n,{{ var('b') }}")
        self.assertTrue(refused.exception.detail.startswith("Line 3:"))

    def test_text(self) -> None:
        for sql in ("", " \n", "select '\0'", "x" * (server.SQL_MAX_BYTES + 1)):
            with self.assertRaises(server.Refused):
                server.check_text(sql)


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
        for name in ("", "../x", "A", "1a", "a-b", "a.b", "a\n", "a" * 64, server.DRAFT):
            with self.subTest(name=name), self.assertRaises(server.Refused):
                server.model_name(name)

    def test_project_models_are_taken(self) -> None:
        with self.assertRaises(server.Refused) as refused:
            server.model_name("fct_order_items")
        self.assertEqual(refused.exception.code, "model_name_taken")


if __name__ == "__main__":
    unittest.main()
