"""The lineage-only intermediate representation (IR) and its evaluation
(README.md, "Analyzer 4"). A front end lowers a parsed query into these nodes,
resolving every name; evaluation then needs no knowledge of the SQL dialect.

Rules (founder decision 2026-12-11):
- a function the analyzer does not know depends on all its arguments
  (kind "conservative");
- a construct that changes the shape of rows or columns and is not known is
  "unresolved", never guessed;
- value flow and control dependence (row selection) are kept apart.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import Kind

ORDER: tuple[Kind, ...] = ("exact", "conservative", "unresolved")


def worst(a: Kind, b: Kind) -> Kind:
    return a if ORDER.index(a) >= ORDER.index(b) else b


# -- expressions -------------------------------------------------------------


@dataclass(frozen=True)
class Ref:
    """Column `index` of the input row of the relation being evaluated."""

    index: int
    depth: int = 0  # > 0: the input row of an enclosing relation (correlation)


@dataclass(frozen=True)
class Call:
    """The value depends on every argument (also windows, CASE, operators)."""

    args: tuple[Expr, ...] = ()
    kind: Kind = "exact"


@dataclass(frozen=True)
class Agg:
    args: tuple[Expr, ...] = ()  # arguments and ORDER BY inside the aggregate
    filter: Expr | None = None  # FILTER (WHERE ...): control of this column


@dataclass(frozen=True)
class Sub:
    """A subquery in an expression; `probe` is the left side of IN/ANY."""

    rel: Rel
    probe: Expr | None = None


Expr = Ref | Call | Agg | Sub

# -- relations ---------------------------------------------------------------


@dataclass(frozen=True)
class Table:
    name: str  # schema.table
    columns: tuple[str, ...]


@dataclass(frozen=True)
class Opaque:
    """Columns of unknown origin (unknown table function, table macro, file)."""

    width: int
    reason: str


@dataclass(frozen=True)
class Select:
    input: Rel
    items: tuple[Expr, ...]
    where: tuple[Expr, ...] = ()  # WHERE, GROUP BY, HAVING, QUALIFY, DISTINCT ON
    rows: tuple[Expr, ...] = ()  # items that produce rows (UNNEST)


@dataclass(frozen=True)
class Join:
    left: Rel
    right: Rel
    on: tuple[Expr, ...] = ()  # over left columns followed by right columns
    single: bool = False  # scalar lookup: the condition is control of right only


@dataclass(frozen=True)
class Union:
    inputs: tuple[Rel, ...]  # aligned by position


@dataclass(frozen=True)
class With:
    name: str
    definition: Rel
    body: Rel
    recursive: bool = False  # definition is Union(anchor, step)


@dataclass(frozen=True)
class CteRef:
    name: str


Rel = Table | Opaque | Select | Join | Union | With | CteRef

# -- evaluation --------------------------------------------------------------


@dataclass(frozen=True)
class Col:
    value: frozenset[str] = frozenset()
    control: frozenset[str] = frozenset()
    kind: Kind = "exact"

    def __or__(self, other: Col) -> Col:
        return Col(
            self.value | other.value,
            self.control | other.control,
            worst(self.kind, other.kind),
        )

    def deps(self) -> Col:
        """As control: everything this column depends on."""
        return Col(control=self.value | self.control, kind=self.kind)


@dataclass(frozen=True)
class Out:
    cols: tuple[Col, ...]
    rows: Col = Col()  # control dependence of every row (value is unused)


@dataclass
class Evaluator:
    ctes: dict[str, Out] = field(default_factory=dict)

    def expr(self, e: Expr, scopes: list[tuple[Col, ...]]) -> Col:
        """scopes[0] is the current input row, scopes[1] the enclosing one, ..."""
        if isinstance(e, Ref):
            return scopes[e.depth][e.index]
        if isinstance(e, Call):
            out = Col(kind=e.kind)
            for a in e.args:
                out |= self.expr(a, scopes)
            return out
        if isinstance(e, Agg):
            out = Col()
            for a in e.args:
                out |= self.expr(a, scopes)
            if e.filter is not None:
                out |= self.expr(e.filter, scopes).deps()
            return out
        sub = self.rel(e.rel, scopes)
        out = sub.rows
        for c in sub.cols:
            out |= c
        if e.probe is not None:
            out |= self.expr(e.probe, scopes)
        return out

    def rel(self, r: Rel, outer: list[tuple[Col, ...]]) -> Out:
        if isinstance(r, Table):
            return Out(tuple(Col(frozenset({f"{r.name}.{c}".lower()})) for c in r.columns))
        if isinstance(r, Opaque):
            return Out((Col(kind="unresolved"),) * r.width)
        if isinstance(r, CteRef):
            return self.ctes[r.name]
        if isinstance(r, With):
            saved = self.ctes.get(r.name)
            self.ctes[r.name] = self.recursive(r, outer) if r.recursive else self.rel(
                r.definition, outer
            )
            try:
                return self.rel(r.body, outer)
            finally:
                if saved is None:
                    self.ctes.pop(r.name)
                else:
                    self.ctes[r.name] = saved
        if isinstance(r, Union):
            outs = [self.rel(i, outer) for i in r.inputs]
            cols = outs[0].cols
            rows = outs[0].rows
            for o in outs[1:]:
                cols = tuple(a | b for a, b in zip(cols, o.cols, strict=True))
                rows |= o.rows
            return Out(cols, rows)
        if isinstance(r, Join):
            left, right = self.rel(r.left, outer), self.rel(r.right, outer)
            scopes = [left.cols + right.cols, *outer]
            on = Col()
            for e in r.on:
                on |= self.expr(e, scopes).deps()
            if r.single:
                rcols = tuple(c | on | right.rows for c in right.cols)
                return Out(left.cols + rcols, left.rows)
            return Out(left.cols + right.cols, left.rows | right.rows | on)
        src = self.rel(r.input, outer)
        scopes = [src.cols, *outer]
        rows = src.rows
        for e in r.where + r.rows:
            rows |= self.expr(e, scopes).deps()
        return Out(tuple(self.expr(e, scopes) for e in r.items), rows)

    def recursive(self, r: With, outer: list[tuple[Col, ...]]) -> Out:
        assert isinstance(r.definition, Union)
        anchor, *steps = r.definition.inputs
        state = self.rel(anchor, outer)
        for _ in range(50):
            self.ctes[r.name] = state
            new = state
            for step in steps:
                more = self.rel(step, outer)
                new = Out(
                    tuple(a | b for a, b in zip(new.cols, more.cols, strict=True)),
                    new.rows | more.rows,
                )
            if new == state:
                return state
            state = new
        return Out(tuple(Col(kind="unresolved") for _ in state.cols), state.rows)


def evaluate(r: Rel) -> Out:
    return Evaluator().rel(r, [])
