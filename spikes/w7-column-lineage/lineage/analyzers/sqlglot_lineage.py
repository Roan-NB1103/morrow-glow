"""Analyzer 2: sqlglot's lineage module, DuckDB dialect, used as is
(README.md, "Analyzers"). It traces the value sources of each output column.
It has no notion of control dependence (reported as not provided) and no way
to say "unresolved": every column it returns is claimed exact. It sees the
query only, so the fixture's macros are unknown to it.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp
from sqlglot.lineage import Node, lineage

from ..cases import Case
from ..model import Column, Result

NAME = "sqlglot_lineage"


def version() -> str:
    return f"sqlglot {sqlglot.__version__}"


def schema(case: Case) -> dict[str, dict[str, dict[str, str]]]:
    out: dict[str, dict[str, dict[str, str]]] = {}
    for table, columns in case.schema.items():
        db, name = table.split(".")
        out.setdefault(db, {})[name] = dict(columns)
    return out


def sources(node: Node) -> frozenset[str]:
    found = set()
    for n in node.walk():
        if not n.downstream and isinstance(n.source, exp.Table):
            table = n.source
            found.add(f"{table.db}.{table.name}.{n.name.split('.')[-1]}".lower())
    return frozenset(found)


def analyze(case: Case) -> Result:
    try:
        nodes = lineage(None, case.sql, schema(case), dialect="duckdb")
    except Exception as error:  # noqa: BLE001 - any refusal is the result
        return Result(NAME, version(), "failed", message=f"{type(error).__name__}: {error}")
    columns = [Column(name, sources(node), None, "exact") for name, node in nodes.items()]
    return Result(NAME, version(), "ok", columns)
