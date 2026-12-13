"""An in-memory DuckDB session with a fixture's tables, empty, and no file or
network access (the fixtures never need data)."""

from __future__ import annotations

import duckdb

from .cases import Case


def session(case: Case) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(
        config={
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
            "enable_external_access": False,
        }
    )
    for table in case.schema:
        con.execute(f"create schema if not exists {table.split('.')[0]}")
    for table, columns in case.schema.items():
        body = ", ".join(f"{c} {t}" for c, t in columns)
        con.execute(f"create table {table} ({body})")
    for statement in case.setup:
        con.execute(statement)
    return con


def output_columns(case: Case) -> list[str]:
    """The query's output column names, as DuckDB binds it."""
    con = session(case)
    try:
        return [row[0] for row in con.execute(f"describe {case.sql}").fetchall()]
    finally:
        con.close()
