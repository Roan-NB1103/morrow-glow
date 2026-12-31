"""Runs the SQL that metrics.py and own_metrics.py make, in the closed DuckDB session of query.py.

    metric_query.py < {"ranges"?: {"gold.x": SQL}, "query"?: {"sql", "values", "within"},
                       "reads"?: {"name": SQL}, "tried"?: [{"sql", "values"}], "built"?: ["gold.x"]}

A child process of server.py, as query.py is; JSON on stdin. Prints
    ranges   {"gold.x": its one row, or null when the table is not built}
    behind   those of the tables that lack a column
    built    {"gold.x": the time of its newest snapshot (UTC), or null}
    period   the first and last day of the query: with "within", tables of
             `ranges`, only days that are in the data of all of them
    query    rows; reads: {"name": rows}
every value as text or null, whole numbers as they are; or {"error", "code"}.
"tried" is only planned (EXPLAIN): it fails as a query would.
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


def built(con, table: str) -> str | None:
    """When the table got its rows: a run writes a snapshot, also when nothing changed."""
    import duckdb

    schema, _, name = table.partition(".")
    try:
        found = con.execute(f"SELECT max(timestamp_ms) FROM iceberg_snapshots('lake.{schema}.{name}')").fetchone()[0]
    except duckdb.Error as error:
        print(error, file=sys.stderr)
        return None
    return found and found.isoformat()


def answer(request: dict) -> dict[str, object]:
    import duckdb

    con = query.connect()
    try:
        ranges, behind = {}, []
        for table, sql in request.get("ranges", {}).items():
            ranges[table] = None
            try:
                ranges[table] = rows(con, sql)[0]
            except duckdb.CatalogException:
                pass
            except duckdb.BinderException as error:
                print(error, file=sys.stderr)
                behind.append(table)
        asked = request.get("query") or {}
        values = asked.get("values", {})
        for table in asked.get("within", []):
            if ranges[table] and ranges[table][0]:
                values["mg_start"] = max(values["mg_start"], ranges[table][0])
                values["mg_end"] = min(values["mg_end"], ranges[table][1])
        for tried in request.get("tried", []):
            con.execute(f"EXPLAIN {tried['sql']}", tried["values"])
        return {
            "ranges": ranges,
            "behind": behind,
            "built": {table: built(con, table) for table in request.get("built", [])},
            "period": [values["mg_start"], values["mg_end"]] if asked else None,
            "query": rows(con, asked["sql"], values) if asked else None,
            "reads": {name: rows(con, sql) for name, sql in request.get("reads", {}).items()},
        }
    except duckdb.CatalogException as error:
        print(error, file=sys.stderr)
        return {"error": "A table of this metric is not built yet: run its pipeline first.", "code": "table_not_built"}
    except duckdb.BinderException as error:
        print(error, file=sys.stderr)
        return {"error": BEHIND, "code": "column_missing"}
    except (duckdb.OutOfRangeException, duckdb.ConversionException) as error:
        print(error, file=sys.stderr)
        return {"error": "A number of this metric is too large to be computed exactly.", "code": "value_too_large"}


if __name__ == "__main__":
    print(json.dumps(answer(json.load(sys.stdin))))
