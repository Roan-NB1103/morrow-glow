"""Outcome of each labelled column for one analyzer (README.md, "Acceptance test")."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .cases import Case
from .model import Column, Result

OUTCOMES = ("exact", "superset", "unresolved", "failed", "missing", "absent")
SAFE = ("exact", "superset", "unresolved", "failed")
CONTROL = ("exact", "superset", "missing", "n/a")


@dataclass
class CaseScore:
    case: str
    group: str
    value: Counter[str] = field(default_factory=Counter)
    control: Counter[str] = field(default_factory=Counter)
    extra: int = 0  # reported columns that the labels do not have
    false_exact: int = 0  # claimed exact, but not exact
    unresolved_case: str = ""  # for unresolved fixtures: correct/failed/overclaimed
    notes: list[str] = field(default_factory=list)


def compare(reported: frozenset[str], expected: frozenset[str]) -> str:
    if reported == expected:
        return "exact"
    return "superset" if reported > expected else "missing"


def match(result: Result, names: list[str]) -> tuple[dict[str, Column], int]:
    """Reported columns by expected name (case-insensitive, in order)."""
    pool = list(result.columns)
    found = {}
    for name in names:
        for i, column in enumerate(pool):
            if column.name.lower() == name.lower():
                found[name] = pool.pop(i)
                break
    return found, len(pool)


def score(case: Case, result: Result) -> CaseScore:
    s = CaseScore(case=case.name, group=case.group)
    if case.unresolved:
        s.unresolved_case = {
            "unresolved": "correct",
            "failed": "failed",
            "ok": "overclaimed",
        }[result.status]
        if result.status == "ok":
            s.notes.append(f"reported {[c.name for c in result.columns]}")
        return s
    if result.status != "ok":
        s.value["failed" if result.status == "failed" else "unresolved"] += len(
            case.columns
        )
        s.control["n/a"] += len(case.columns)
        s.notes.append(result.message.splitlines()[0][:160] if result.message else "")
        return s
    found, s.extra = match(result, list(case.columns))
    for name, expect in case.columns.items():
        column = found.get(name)
        if column is None:
            s.value["absent"] += 1
            s.control["n/a"] += 1
            continue
        if column.kind == "unresolved":
            s.value["unresolved"] += 1
            s.control["n/a"] += 1
            continue
        outcome = compare(column.value, expect.value)
        s.value[outcome] += 1
        if column.kind == "exact" and outcome != "exact":
            s.false_exact += 1
        if outcome != "exact":
            s.notes.append(diff(name, "value", column.value, expect.value))
        if column.control is None:
            s.control["n/a"] += 1
        else:
            c = compare(column.control, expect.control)
            s.control[c] += 1
            if c != "exact":
                s.notes.append(diff(name, "control", column.control, expect.control))
    return s


def diff(name: str, what: str, got: frozenset[str], want: frozenset[str]) -> str:
    parts = []
    if want - got:
        parts.append(f"missing {sorted(want - got)}")
    if got - want:
        parts.append(f"extra {sorted(got - want)}")
    return f"{name} {what}: " + ", ".join(parts)
