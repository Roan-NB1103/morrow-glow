"""What an analyzer reports (README.md, "Lineage data model")."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

# exact: the analyzer resolved every construct on the column's path.
# conservative: it applied "depends on every argument" to something it does
#   not know, so the set may hold more than the truth but should not hold less.
# unresolved: it cannot tell (shape-changing construct it does not know).
Kind = Literal["exact", "conservative", "unresolved"]


@dataclass
class Column:
    name: str
    value: frozenset[str] = frozenset()
    control: frozenset[str] | None = None  # None: the analyzer does not report it
    kind: Kind = "exact"


@dataclass
class Result:
    analyzer: str
    version: str
    status: Literal["ok", "unresolved", "failed"]
    columns: list[Column] = field(default_factory=list)
    message: str = ""
