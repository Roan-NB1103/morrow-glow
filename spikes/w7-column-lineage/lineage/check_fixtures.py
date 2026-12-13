"""Checks that every fixture is valid SQL for DuckDB and that its labels name
the columns DuckDB returns (README.md, "Fixtures")."""

from __future__ import annotations

from .cases import Case, load_cases
from .duck import output_columns


def contract(case: Case) -> list[str] | None:
    """The demo model's contract columns (silver_orders_incremental -> silver.orders)."""
    if case.group != "demo":
        return None
    layer, _, model = case.name.split("/")[1].partition("_")
    table = f"{layer}.{model.removesuffix('_incremental')}"
    return [c for c, _ in case.schema[table]]


def check(case: Case) -> list[str]:
    try:
        columns = output_columns(case)
    except Exception as error:  # noqa: BLE001 - reported as the check's result
        if case.unresolved:
            return []
        return [f"DuckDB does not bind it: {str(error).splitlines()[0]}"]
    problems = []
    if case.unresolved:
        # A dynamic PIVOT binds on empty tables (no values, so no pivoted columns).
        return problems
    if columns != list(case.columns):
        problems.append(f"labels {list(case.columns)} != DuckDB {columns}")
    expected = contract(case)
    if expected is not None and columns != expected:
        problems.append(f"DuckDB {columns} != model contract {expected}")
    return problems


def main() -> int:
    cases = load_cases()
    failed = 0
    for case in cases:
        problems = check(case)
        failed += bool(problems)
        print(("not ok" if problems else "ok"), "-", case.name)
        for problem in problems:
            print("   ", problem)
    labelled = sum(len(c.columns) for c in cases)
    print(f"{len(cases)} fixtures, {labelled} labelled columns, {failed} failed")
    return 1 if failed else 0
