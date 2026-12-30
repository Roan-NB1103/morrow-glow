"""Runs the SQL that metrics.py makes, in the closed DuckDB session of query.py.

    metric_query.py < {"ranges": {"gold.x": SQL}, "query": {"sql", "values"} or null,
                       "values": SQL or null}                                (JSON on stdin)

A child process of server.py, as query.py is. Prints {"ranges": {"gold.x": its one
row, or null when the table is not built}, "behind": the tables that lack a column,
"query": rows, "values": rows}, every value as text or null, whole numbers as they
are; or {"error", "code"}.
"""

from __future__ import annotations

import datetime
import json
import sys

import query

# As after an update that adds a column: the next run of the pipeline adds and fills it.
BEHIND = "The table lacks a column of this metric, because it was built before the column was added: run its pipeline."


def rows(con, sql: str, values: dict[str, str] | None = None) -> list[list]:
    found = con.execute(sql, values or None).fetchall()
    return [[v.isoformat() if isinstance(v, datetime.date) else v for v in row] for row in found]


def answer(request: dict) -> dict[str, object]:
    import duckdb

    con = query.connect()
    try:
        ranges, behind = {}, []
        for table, sql in request["ranges"].items():
            ranges[table] = None
            try:
                ranges[table] = rows(con, sql)[0]
            except duckdb.CatalogException:
                pass
            except duckdb.BinderException as error:
                print(error, file=sys.stderr)
                behind.append(table)
        asked = request.get("query")
        return {
            "ranges": ranges,
            "behind": behind,
            "query": rows(con, asked["sql"], asked["values"]) if asked else None,
            "values": rows(con, request["values"]) if request.get("values") else None,
        }
    except duckdb.CatalogException as error:
        print(error, file=sys.stderr)
        return {"error": "A table of this metric is not built yet: run its pipeline first.", "code": "table_not_built"}
    except duckdb.BinderException as error:
        print(error, file=sys.stderr)
        return {"error": BEHIND, "code": "column_missing"}


if __name__ == "__main__":
    print(json.dumps(answer(json.load(sys.stdin))))
