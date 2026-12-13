"""Analyzer 3: DuckDB's own binder. The query is bound against the fixture's
empty tables and `json_serialize_plan(..., optimize := false)` returns the
logical plan; this module walks it bottom-up (README.md, "Analyzers").

Every operator yields its output columns, each with value sources and
column-specific control sources, plus the control sources of all its rows.
Expressions refer to their input by position (BOUND_REF) or, in a few
planner-generated subtrees, by binding (BOUND_COLUMN_REF).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import duckdb

from ..cases import Case
from ..duck import output_columns, session
from ..model import Column, Kind, Result

NAME = "duckdb_plan"
Node = dict[str, Any]


def version() -> str:
    return f"duckdb {duckdb.__version__}"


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

    def deps(self) -> frozenset[str]:
        """Everything a predicate on this column depends on."""
        return self.value | self.control


def worst(a: Kind, b: Kind) -> Kind:
    order = ("exact", "conservative", "unresolved")
    return a if order.index(a) >= order.index(b) else b


@dataclass
class Out:
    cols: list[Col]
    rows: frozenset[str] = frozenset()  # control sources of every row


@dataclass
class Walker:
    bindings: dict[tuple[int, int], Col] = field(default_factory=dict)
    ctes: dict[int, Out] = field(default_factory=dict)
    kind: Kind = "exact"

    # -- expressions --------------------------------------------------------

    def expr(self, e: Any, inputs: list[Col]) -> Col:
        """Value and control sources of one expression over its input columns."""
        if isinstance(e, list):
            out = Col()
            for item in e:
                out |= self.expr(item, inputs)
            return out
        if not isinstance(e, dict):
            return Col()
        cls = e.get("expression_class")
        if cls == "BOUND_REF":
            return inputs[e.get("index", 0)]
        if cls == "BOUND_COLUMN_REF":
            b = e["binding"]
            return self.bindings[(b["table_index"], b.get("column_index", 0))]
        if cls == "BOUND_LAMBDA":
            # The body refers to lambda parameters; captured columns are passed
            # to the function as extra arguments, which are walked anyway.
            return self.expr(e.get("captures", []), inputs)
        if cls == "BOUND_AGGREGATE":
            out = self.expr(e.get("children", []), inputs)
            out |= self.expr(e.get("order_bys", {}), inputs)
            if e.get("filter"):
                f = self.expr(e["filter"], inputs)
                out = Col(out.value, out.control | f.deps(), worst(out.kind, f.kind))
            return out
        out = Col()
        for key, item in e.items():
            if key not in ("return_type", "value", "function_data", "arguments"):
                out |= self.expr(item, inputs)
        return out

    # -- operators ----------------------------------------------------------

    def plan(self, n: Node) -> Out:
        kids = [self.plan(c) for c in n.get("children", [])]
        kind = n["type"].removeprefix("LOGICAL_")
        out = getattr(self, f"op_{kind.lower()}", self.op_unknown)(n, kids)
        self.register(n, kind, out)
        return out

    def register(self, n: Node, kind: str, out: Out) -> None:
        """Remember output columns by binding, for BOUND_COLUMN_REF."""
        if kind == "AGGREGATE_AND_GROUP_BY":
            g = len(n.get("groups", []))
            parts = [("group_index", out.cols[:g])]
            parts.append(("aggregate_index", out.cols[g : g + len(n.get("expressions", []))]))
        elif kind in ("WINDOW", "UNNEST"):
            added = out.cols[len(out.cols) - len(n.get("expressions", [])) :]
            parts = [(f"{kind.lower()}_index", added)]
        elif kind in ("MATERIALIZED_CTE", "UNION", "EXCEPT", "INTERSECT"):
            parts = []
        else:
            parts = [("table_index", out.cols)]
        for key, cols in parts:
            if isinstance(n.get(key), int):
                for i, col in enumerate(cols):
                    self.bindings[(n[key], i)] = col

    def op_unknown(self, n: Node, kids: list[Out]) -> Out:
        self.kind = "unresolved"
        return Out([Col(kind="unresolved")] * len(n.get("returned_types", [])))

    def op_get(self, n: Node, kids: list[Out]) -> Out:
        data = n.get("function_data", {})
        ids = [c.get("index", 0) for c in n.get("column_indexes", [])]
        if n.get("projection_ids"):
            ids = [ids[i] for i in n["projection_ids"]]
        if data.get("table"):  # a table scan
            table = f"{data['schema']}.{data['table']}"
            names = n["names"]
            return Out(  # an index past the columns is the row id
                [
                    Col(frozenset({f"{table}.{names[i]}".lower()}))
                    if i < len(names)
                    else Col()
                    for i in ids
                ]
            )
        # A table function. With an input table (a lateral UNNEST), its output
        # columns come from the input columns it reads, and projected_input
        # passes input columns through.
        if not kids:  # no input and no table: nothing known about its sources
            self.kind = "unresolved"
            return Out([Col(kind="unresolved")] * len(ids))
        src = kids[0]
        reads = src.cols[: len(n.get("input_table_names", []))] or src.cols
        known = (n.get("qname") or {}).get("path", [])[-1:] == ["unnest"]
        made = Col(kind="exact" if known else "conservative")
        for col in reads:
            made |= col
        self.kind = worst(self.kind, made.kind)
        passed = [src.cols[i] for i in n.get("projected_input", [])]
        return Out([made] * len(ids) + passed, src.rows)

    def op_projection(self, n: Node, kids: list[Out]) -> Out:
        src = kids[0]
        return Out([self.expr(e, src.cols) for e in n.get("expressions", [])], src.rows)

    def op_filter(self, n: Node, kids: list[Out]) -> Out:
        src = kids[0]
        rows = src.rows
        for e in n.get("expressions", []):
            rows |= self.expr(e, src.cols).deps()
        cols = src.cols
        if n.get("projection_map"):
            cols = [cols[i] for i in n["projection_map"]]
        return Out(cols, rows)

    def op_aggregate_and_group_by(self, n: Node, kids: list[Out]) -> Out:
        src = kids[0]
        groups = [self.expr(g, src.cols) for g in n.get("groups", [])]
        rows = src.rows
        for g in groups:
            rows |= g.deps()
        aggs = [self.expr(e, src.cols) for e in n.get("expressions", [])]
        grouping = [Col(control=rows)] * len(n.get("grouping_functions", []))
        return Out(groups + aggs + grouping, rows)

    def op_window(self, n: Node, kids: list[Out]) -> Out:
        src = kids[0]
        return Out(src.cols + [self.expr(e, src.cols) for e in n.get("expressions", [])], src.rows)

    def op_unnest(self, n: Node, kids: list[Out]) -> Out:
        # One row per element: the list also decides which rows exist.
        src = kids[0]
        made = [self.expr(e, src.cols) for e in n.get("expressions", [])]
        rows = src.rows
        for col in made:
            rows |= col.deps()
        return Out(src.cols + made, rows)

    def join(self, n: Node, left: Out, right: Out) -> Out:
        cond: frozenset[str] = frozenset()
        for c in n.get("conditions", []):
            if "right" in c:
                cond |= self.expr(c["left"], left.cols).deps()
                cond |= self.expr(c["right"], right.cols).deps()
            else:  # an arbitrary predicate over the left and right columns
                cond |= self.expr(c["left"], left.cols + right.cols).deps()
        lcols, rcols = left.cols, right.cols
        if n.get("left_projection_map"):
            lcols = [lcols[i] for i in n["left_projection_map"]]
        if n.get("right_projection_map"):
            rcols = [rcols[i] for i in n["right_projection_map"]]
        jt = n.get("join_type", "INNER")
        if jt in ("SEMI", "ANTI"):
            return Out(lcols, left.rows | right.rows | cond)
        if jt == "MARK":
            return Out(lcols + [Col(control=cond | right.rows)], left.rows)
        if jt == "SINGLE":  # scalar subquery: at most one match per left row
            extra = cond | right.rows
            return Out(
                lcols + [Col(c.value, c.control | extra, c.kind) for c in rcols],
                left.rows,
            )
        return Out(lcols + rcols, left.rows | right.rows | cond)

    def op_comparison_join(self, n: Node, kids: list[Out]) -> Out:
        return self.join(n, kids[0], kids[1])

    op_asof_join = op_comparison_join
    op_any_join = op_comparison_join
    op_delim_join = op_comparison_join

    def op_cross_product(self, n: Node, kids: list[Out]) -> Out:
        return Out(kids[0].cols + kids[1].cols, kids[0].rows | kids[1].rows)

    def op_union(self, n: Node, kids: list[Out]) -> Out:
        cols = [Col()] * len(kids[0].cols)
        rows: frozenset[str] = frozenset()
        for kid in kids:
            cols = [a | b for a, b in zip(cols, kid.cols, strict=True)]
            rows |= kid.rows
        return Out(cols, rows)

    op_except = op_union
    op_intersect = op_union

    def op_distinct(self, n: Node, kids: list[Out]) -> Out:
        src = kids[0]
        rows = src.rows
        if n.get("distinct_type") == "DISTINCT_ON":
            rows |= self.expr(n.get("distinct_targets", []), src.cols).deps()
            rows |= self.expr(n.get("order_by", {}), src.cols).deps()
        return Out(src.cols, rows)

    def op_order_by(self, n: Node, kids: list[Out]) -> Out:
        cols = kids[0].cols
        if n.get("projection_map"):
            cols = [cols[i] for i in n["projection_map"]]
        return Out(cols, kids[0].rows)

    def op_limit(self, n: Node, kids: list[Out]) -> Out:
        return kids[0]

    def op_materialized_cte(self, n: Node, kids: list[Out]) -> Out:
        # Children: the definition, then the query that uses it. The
        # definition was registered when it was walked (see plan()).
        return kids[1]

    def op_cte_ref(self, n: Node, kids: list[Out]) -> Out:
        return self.ctes[n["cte_index"]]

    def op_dummy_scan(self, n: Node, kids: list[Out]) -> Out:
        return Out([])

    def op_expression_get(self, n: Node, kids: list[Out]) -> Out:
        rows = [[self.expr(e, kids[0].cols if kids else []) for e in r] for r in n.get("expressions", [])]
        cols = [Col()] * (len(rows[0]) if rows else 0)
        for r in rows:
            cols = [a | b for a, b in zip(cols, r, strict=True)]
        return Out(cols)


class PlanWalker(Walker):
    """Handles CTE definitions before their users and recursive CTEs to a fixpoint."""

    def plan(self, n: Node) -> Out:
        kind = n["type"]
        if kind == "LOGICAL_MATERIALIZED_CTE":
            definition, body = n["children"]
            self.ctes[n["table_index"]] = self.plan(definition)
            return self.plan(body)
        if kind == "LOGICAL_RECURSIVE_CTE":
            return self.recursive(n)
        return super().plan(n)

    def recursive(self, n: Node) -> Out:
        anchor, step = n["children"]
        state = self.plan(anchor)
        for _ in range(50):
            self.ctes[n["table_index"]] = state
            more = self.plan(step)
            new = Out(
                [a | b for a, b in zip(state.cols, more.cols, strict=True)],
                state.rows | more.rows,
            )
            if new == state:
                return new
            state = new
        self.kind = "unresolved"
        return state


def analyze(case: Case) -> Result:
    con = session(case)
    try:
        raw = con.execute(
            "select json_serialize_plan(?, skip_null := true, skip_empty := true,"
            " optimize := false)",
            [case.sql],
        ).fetchone()
    except duckdb.Error as error:
        return Result(NAME, version(), "failed", message=str(error))
    finally:
        con.close()
    doc = json.loads(raw[0] if raw else "{}")
    if doc.get("error"):
        return Result(NAME, version(), "failed", message=doc.get("error_message", ""))
    walker = PlanWalker()
    out = walker.plan(doc["plans"][0])
    names = output_columns(case)
    if len(names) != len(out.cols):
        return Result(
            NAME,
            version(),
            "failed",
            message=f"plan has {len(out.cols)} columns, DESCRIBE {len(names)}",
        )
    columns = [
        Column(name, c.value, c.control | out.rows, c.kind)
        for name, c in zip(names, out.cols, strict=True)
    ]
    return Result(NAME, version(), "ok", columns)
