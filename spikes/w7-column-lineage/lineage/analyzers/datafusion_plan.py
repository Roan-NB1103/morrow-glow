"""Analyzer 1: DataFusion's SQL planner, through the Rust binary in
datafusion/ (README.md, "Analyzers"). This module only passes the fixture to
it: the SQL, the tables, and the names of the user-defined macros that DuckDB
lists after the fixture's setup (so that they count as unresolved, as in the
own IR).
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


def macros(case: Case) -> list[str]:
    con = session(case)
    try:
        rows = con.execute(
            "select lower(function_name) from duckdb_functions()"
            " where not internal and function_type in ('macro', 'table_macro')"
        ).fetchall()
    finally:
        con.close()
    return sorted(r[0] for r in rows)


def analyze(case: Case) -> Result:
    global _version
    request = {"sql": case.sql, "tables": case.schema, "macros": macros(case)}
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
