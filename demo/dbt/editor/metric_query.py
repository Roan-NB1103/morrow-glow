"""Runs the SQL that metrics.py makes, in the closed DuckDB session of query.py.

    metric_query.py < {"ranges": {"gold.x": SQL}, "query": {"sql", "values"} or null,
                       "values": SQL or null}                                (JSON on stdin)

A child process of server.py, as query.py is. Prints {"ranges": {"gold.x": its one
row, or null when the table is not built}, "query": rows, "values": rows}, every
value as text or null, whole numbers as they are; or {"error", "code"}.
"""

from __future__ import annotations

import datetime
import json
import sys

import query


def rows(con, sql: str, values: dict[str, str] | None = None) -> list[list]:
    found = con.execute(sql, values or None).fetchall()
    return [[v.isoformat() if isinstance(v, datetime.date) else v for v in row] for row in found]


def answer(request: dict) -> dict[str, object]:
    import duckdb

    con = query.connect()
    try:
        there = {f"{s}.{n}" for s, n in con.execute("SELECT schema_name, table_name FROM duckdb_tables()").fetchall()}
        ranges = {table: rows(con, sql)[0] if table in there else None for table, sql in request["ranges"].items()}
        asked = request.get("query")
        return {
            "ranges": ranges,
            "query": rows(con, asked["sql"], asked["values"]) if asked else None,
            "values": rows(con, request["values"]) if request.get("values") else None,
        }
    except duckdb.CatalogException as error:
        print(error, file=sys.stderr)
        return {"error": "A table of this metric is not built yet: run its pipeline first.", "code": "table_not_built"}


if __name__ == "__main__":
    print(json.dumps(answer(json.load(sys.stdin))))
