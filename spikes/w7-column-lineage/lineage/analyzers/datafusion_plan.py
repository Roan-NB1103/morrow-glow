"""Analyzer 1: DataFusion's SQL planner, through the Rust binary in
datafusion/ (README.md, "Analyzers"). This module only passes the fixture to
it: the SQL, the tables, the names of the user-defined macros that DuckDB
lists after the fixture's setup (so that they count as unresolved, as in the
own IR) and the names of DuckDB's scalar functions (so that a call of any
other name counts as unknown syntax).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from ..cases import Case
from ..duck import session
from ..model import Column, Result

NAME = "datafusion_plan"
BINARY = (
    Path(__file__).resolve().parents[2]
    / "datafusion"
    / "target"
    / "release"
    / "lineage-datafusion"
)
_version = "datafusion (not run)"


def version() -> str:
    return _version


def catalog(case: Case) -> tuple[list[str], list[str]]:
    """The user-defined macros and DuckDB's scalar functions, by name."""
    con = session(case)
    try:
        macros = con.execute(
            "select distinct lower(function_name) from duckdb_functions()"
            " where not internal and function_type in ('macro', 'table_macro')"
        ).fetchall()
        functions = con.execute(
            "select distinct lower(function_name) from duckdb_functions()"
            " where function_type = 'scalar'"
        ).fetchall()
    finally:
        con.close()
    return sorted(r[0] for r in macros), sorted(r[0] for r in functions)


def analyze(case: Case) -> Result:
    global _version
    macros, functions = catalog(case)
    request = {
        "sql": case.sql,
        "tables": case.schema,
        "macros": macros,
        "functions": functions,
    }
    done = subprocess.run(
        [str(BINARY)],
        input=json.dumps(request),
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    doc = json.loads(done.stdout)
    _version = doc["version"]
    columns = [
        Column(c["name"], frozenset(c["value"]), frozenset(c["control"]), c["kind"])
        for c in doc["columns"]
    ]
    return Result(NAME, _version, doc["status"], columns, doc["message"])
