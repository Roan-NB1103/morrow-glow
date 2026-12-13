"""Fixtures and their hand-labelled lineage (README.md, "Fixtures" and "Labels")."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
GROUPS = ("demo", "duckdb", "holdout")

Schema = dict[str, list[tuple[str, str]]]  # "schema.table" -> [(column, type)]


@dataclass(frozen=True)
class Expect:
    value: frozenset[str]
    control: frozenset[str]


@dataclass
class Case:
    name: str  # "<group>/<file stem>"
    group: str
    sql: str
    schema: Schema
    setup: list[str] = field(default_factory=list)
    unresolved: bool = False  # the correct answer is "unresolved"
    columns: dict[str, Expect] = field(default_factory=dict)  # in output order


def load_schema(path: Path) -> Schema:
    doc = tomllib.loads(path.read_text())
    return {table: list(cols.items()) for table, cols in doc.items()}


def qualify(ref: str, default: str | None, where: str) -> str:
    """'col' -> default table; 'schema.table.col' stays; anything else is an error."""
    parts = ref.split(".")
    if len(parts) == 1:
        if not default:
            raise ValueError(f"{where}: '{ref}' needs a default table")
        return f"{default}.{ref}".lower()
    if len(parts) == 3:
        return ref.lower()
    raise ValueError(f"{where}: '{ref}' is neither column nor schema.table.column")


def load_case(group: str, sql_path: Path, schema: Schema) -> Case:
    name = f"{group}/{sql_path.stem}"
    doc = tomllib.loads(sql_path.with_suffix(".toml").read_text())
    default = doc.get("default")
    shared = frozenset(qualify(r, default, name) for r in doc.get("control", []))
    columns = {}
    for column, spec in doc.get("columns", {}).items():
        if isinstance(spec, list):
            spec = {"value": spec}
        columns[column] = Expect(
            value=frozenset(qualify(r, default, name) for r in spec["value"]),
            control=shared
            | frozenset(qualify(r, default, name) for r in spec.get("control", [])),
        )
    known = {f"{t}.{c}".lower() for t, cols in schema.items() for c, _ in cols}
    for column, expect in columns.items():
        unknown = (expect.value | expect.control) - known
        if unknown:
            raise ValueError(f"{name}.{column}: not in the schema: {sorted(unknown)}")
    return Case(
        name=name,
        group=group,
        sql=sql_path.read_text(),
        schema=schema,
        setup=doc.get("setup", []),
        unresolved=doc.get("unresolved", False),
        columns=columns,
    )


def load_cases() -> list[Case]:
    cases = []
    for group in GROUPS:
        folder = FIXTURES / group
        schema = load_schema(folder / "schema.toml")
        cases += [load_case(group, p, schema) for p in sorted(folder.glob("*.sql"))]
    return cases
