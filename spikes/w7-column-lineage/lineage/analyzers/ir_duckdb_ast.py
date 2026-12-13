"""Analyzer 4: the project's own lineage IR (lineage/ir.py), fed by DuckDB's
parser (`json_serialize_sql`) (README.md, "Analyzers").

This front end resolves names itself against the fixture's schema: scopes,
aliases, CTEs, star expansion, USING, lateral aliases, correlation. It uses
DuckDB only to parse and to list the functions of the session
(`duckdb_functions()`): built-in functions are exact, user-defined macros are
unresolved, anything else is conservative.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

import duckdb

from .. import ir
from ..cases import Case
from ..duck import session
from ..model import Column, Kind, Result

NAME = "ir_duckdb_ast"
Node = dict[str, Any]


def version() -> str:
    return f"own IR; parser duckdb {duckdb.__version__}"


class Unresolved(Exception):
    """A construct the IR does not know: the answer is "unresolved"."""


@dataclass
class Catalog:
    tables: dict[str, list[tuple[str, str]]]
    builtin: set[str]
    aggregates: set[str]
    macros: set[str]  # user-defined scalar macros


@dataclass
class Entry:
    qualifier: str
    name: str
    expr: ir.Expr
    type: str = ""
    hidden: bool = False  # the right side of USING: reachable only when qualified


@dataclass
class Scope:
    entries: list[Entry]
    open: bool = False  # the relation's columns are unknown (opaque source)


@dataclass
class Ctx:
    catalog: Catalog
    ctes: dict[str, list[str]] = field(default_factory=dict)
    outer: list[Scope] = field(default_factory=list)  # enclosing scopes, inner first
    aliases: dict[str, ir.Expr] = field(default_factory=dict)
    lambdas: list[set[str]] = field(default_factory=list)


NO_DEPS = ir.Call()

# -- expressions -------------------------------------------------------------


def children(n: Any) -> list[Node]:
    """The sub-expressions of a node: nested dicts that have a class."""
    out: list[Node] = []
    if isinstance(n, dict):
        for key, v in n.items():
            if key == "type_expr":
                continue
            if isinstance(v, dict) and "class" in v:
                out.append(v)
            else:
                out += children(v)
    elif isinstance(n, list):
        for v in n:
            out += children(v) if not (isinstance(v, dict) and "class" in v) else [v]
    return out


def shift(e: ir.Expr, by: int) -> ir.Expr:
    """The same expression seen from `by` scopes further in (correlation)."""
    if isinstance(e, ir.Ref):
        return ir.Ref(e.index, e.depth + by)
    if isinstance(e, ir.Call):
        return ir.Call(tuple(shift(a, by) for a in e.args), e.kind)
    raise Unresolved("correlated reference to a computed column")


def resolve(names: list[str], scope: Scope, ctx: Ctx) -> ir.Expr:
    lowered = [n.lower() for n in names]
    if len(lowered) == 1 and any(lowered[0] in s for s in ctx.lambdas):
        return NO_DEPS
    for depth, s in enumerate([scope, *ctx.outer]):
        e = lookup(lowered, s)
        if e is not None:
            return shift(e, depth) if depth else e
        if depth == 0 and len(lowered) == 1 and lowered[0] in ctx.aliases:
            return ctx.aliases[lowered[0]]  # lateral alias
        if s.open:
            return ir.Call(kind="unresolved")
    raise Unresolved(f"unknown column {'.'.join(names)}")


def lookup(names: list[str], scope: Scope) -> ir.Expr | None:
    entries = scope.entries
    if len(names) == 1:
        hits = [e for e in entries if e.name == names[0] and not e.hidden]
    else:
        hits = [e for e in entries if e.qualifier == names[-2] and e.name == names[-1]]
        if not hits:  # struct field: column.field
            base = [e for e in entries if e.name == names[0] and not e.hidden]
            if len(base) == 1:
                return ir.Call((base[0].expr,))
            base = [e for e in entries if e.qualifier == names[0] and e.name == names[1]]
            if len(base) == 1 and len(names) == 3:
                return ir.Call((base[0].expr,))
    if len(hits) > 1:
        raise Unresolved(f"ambiguous column {'.'.join(names)}")
    return hits[0].expr if hits else None


def function(n: Node, scope: Scope, ctx: Ctx) -> ir.Expr:
    name = n.get("function_name", "").lower()
    cat = ctx.catalog
    args = []
    for a in children(n.get("arguments", [])) + children(n.get("children", [])):
        args.append(expr(a, scope, ctx))
    order = [expr(o, scope, ctx) for o in children(n.get("order_bys", {}))]
    flt = expr(n["filter"], scope, ctx) if n.get("filter") else None
    if name in cat.aggregates or name == "count_star":
        return ir.Agg(tuple(args + order), flt)
    kind: Kind = "exact"
    if name in cat.macros:
        kind = "unresolved"  # its body may read tables: never guessed
    elif name not in cat.builtin:
        kind = "conservative"
    return ir.Call(tuple(args + order + ([flt] if flt else [])), kind)


def expr(n: Node, scope: Scope, ctx: Ctx) -> ir.Expr:
    cls = n.get("class")
    if cls == "COLUMN_REF":
        return resolve(n["column_names"], scope, ctx)
    if cls in ("CONSTANT", "PARAMETER", "DEFAULT"):
        return NO_DEPS
    if cls == "FUNCTION":
        return function(n, scope, ctx)
    if cls == "LAMBDA" and n.get("syntax_type") != "LAMBDA_KEYWORD":
        # `x -> 'key'`: DuckDB 2.0 refuses arrow lambdas, so this is the JSON
        # operator, which the parser returns as a lambda node.
        return ir.Call((expr(n["lhs"], scope, ctx), expr(n["expr"], scope, ctx)))
    if cls == "LAMBDA":
        lhs = n["lhs"]
        params = {c["column_names"][-1].lower() for c in [lhs, *children(lhs)] if c.get("class") == "COLUMN_REF"}
        ctx.lambdas.append(params)
        try:
            return ir.Call((expr(n["expr"], scope, ctx),))
        finally:
            ctx.lambdas.pop()
    if cls == "SUBQUERY":
        inner = Ctx(ctx.catalog, dict(ctx.ctes), [scope, *ctx.outer])
        rel, _ = query(n["subquery"]["node"], inner)
        probe = expr(n["child"], scope, ctx) if n.get("child") else None
        return ir.Sub(rel, probe)
    if cls == "STAR":
        raise Unresolved("star expression inside an expression")
    if cls in (
        "WINDOW", "CASE", "CAST", "COMPARISON", "CONJUNCTION", "OPERATOR",
        "BETWEEN", "COLLATE",
    ):
        return ir.Call(tuple(expr(c, scope, ctx) for c in children(n)))
    raise Unresolved(f"expression class {cls}")


def unnests(n: Node) -> bool:
    """Whether an expression produces rows (UNNEST outside a subquery)."""
    if n.get("class") == "FUNCTION" and n.get("function_name", "").lower() == "unnest":
        return True
    return n.get("class") != "SUBQUERY" and any(unnests(c) for c in children(n))


def has_agg(e: ir.Expr) -> bool:
    if isinstance(e, ir.Agg):
        return True
    return isinstance(e, ir.Call) and any(has_agg(a) for a in e.args)


# -- relations ---------------------------------------------------------------


def struct_fields(type_: str) -> list[str]:
    m = re.fullmatch(r"struct\((.*)\)", type_.strip(), re.IGNORECASE)
    if not m:
        raise Unresolved(f"star over a non-struct column of type '{type_}'")
    fields, depth, part = [], 0, ""
    for ch in m.group(1) + ",":
        if ch == "," and depth == 0:
            fields.append(part.strip().split()[0].lower())
            part = ""
            continue
        depth += (ch == "(") - (ch == ")")
        part += ch
    return fields


def table_ref(n: Node, ctx: Ctx) -> tuple[ir.Rel, Scope]:
    kind = n["type"]
    alias = (n.get("alias") or "").lower()
    renames = [c.lower() for c in n.get("column_name_alias", [])]
    if kind == "BASE_TABLE":
        name = n["table_name"].lower()
        schema = (n.get("schema_name") or "").lower()
        if not schema and name in ctx.ctes:
            cols = ctx.ctes[name]
            rel: ir.Rel = ir.CteRef(name)
            types = [""] * len(cols)
        else:
            full = f"{schema}.{name}" if schema else name
            if full not in ctx.catalog.tables:
                raise Unresolved(f"unknown table {full}")
            cols = [c for c, _ in ctx.catalog.tables[full]]
            types = [t for _, t in ctx.catalog.tables[full]]
            rel = ir.Table(full, tuple(cols))
        names = renames + cols[len(renames) :]
        q = alias or name
        return rel, Scope([Entry(q, c, ir.Ref(i), t) for i, (c, t) in enumerate(zip(names, types, strict=True))])
    if kind == "SUBQUERY":
        rel, cols = query(n["subquery"]["node"], Ctx(ctx.catalog, dict(ctx.ctes), ctx.outer))
        names = renames + cols[len(renames) :]
        return rel, Scope([Entry(alias, c, ir.Ref(i)) for i, c in enumerate(names)])
    if kind == "JOIN":
        return join(n, ctx)
    if kind == "TABLE_FUNCTION":
        fn = n["function"]
        name = fn.get("function_name", "").lower()
        if name in ("unnest", "range", "generate_series"):
            args = tuple(expr(a, Scope([]), ctx) for a in children(fn.get("arguments", [])))
            out = renames[0] if renames else name
            rel = ir.Select(ir.Table("", ()), (ir.Call(args),), rows=args)
            return rel, Scope([Entry(alias or name, out, ir.Ref(0))])
        # A table macro, a file reader or an unknown table function: the
        # columns are not known without running it.
        return ir.Opaque(0, f"table function {name}"), Scope([], open=True)
    if kind == "PIVOT":
        return pivot(n, ctx)
    if kind == "EMPTY":
        return ir.Table("", ()), Scope([])
    raise Unresolved(f"table reference {kind}")


def join(n: Node, ctx: Ctx) -> tuple[ir.Rel, Scope]:
    left, ls = table_ref(n["left"], ctx)
    right_node = n["right"]
    if right_node["type"] == "TABLE_FUNCTION" and n.get("ref_type") in ("CROSS", "DEPENDENT"):
        fn = right_node["function"]
        if fn.get("function_name", "").lower() == "unnest":  # lateral UNNEST
            args = tuple(expr(a, ls, ctx) for a in children(fn.get("arguments", [])))
            alias = (right_node.get("alias") or "unnest").lower()
            names = [c.lower() for c in right_node.get("column_name_alias", [])] or ["unnest"]
            width = len(ls.entries)
            items = tuple(ir.Ref(i) for i in range(width)) + (ir.Call(args),)
            scope = Scope(ls.entries + [Entry(alias, names[0], ir.Ref(width))], ls.open)
            return ir.Select(left, items, rows=args), scope
    right, rs = table_ref(right_node, ctx)
    width = len(ls.entries)
    rs = Scope([Entry(e.qualifier, e.name, shifted(e.expr, width), e.type, e.hidden) for e in rs.entries], rs.open)
    scope = Scope(ls.entries + rs.entries, ls.open or rs.open)
    on: list[ir.Expr] = []
    if n.get("condition"):
        on.append(expr(n["condition"], scope, ctx))
    using = [u.lower() for u in n.get("using_columns", [])]
    jt = n.get("join_type", "INNER")
    for u in using:
        l = [e for e in ls.entries if e.name == u]
        r = [e for e in rs.entries if e.name == u]
        if len(l) != 1 or len(r) != 1:
            raise Unresolved(f"USING column {u}")
        on.append(ir.Call((l[0].expr, r[0].expr)))
        # The unqualified column: the left one, the right one for RIGHT JOIN,
        # and both (coalesced) for FULL JOIN.
        l[0].expr = {"FULL": ir.Call((l[0].expr, r[0].expr)), "RIGHT": r[0].expr}.get(jt, l[0].expr)
        r[0].hidden = True
    if n.get("ref_type") not in ("REGULAR", "CROSS", "ASOF", None):
        raise Unresolved(f"join {n.get('ref_type')}")
    rel = ir.Join(left, right, tuple(on))
    if jt in ("SEMI", "ANTI"):
        items = tuple(ir.Ref(i) for i in range(width))
        return ir.Select(rel, items), Scope(ls.entries, ls.open)
    return rel, scope


def shifted(e: ir.Expr, by: int) -> ir.Expr:
    if isinstance(e, ir.Ref) and e.depth == 0:
        return ir.Ref(e.index + by)
    if isinstance(e, ir.Call):
        return ir.Call(tuple(shifted(a, by) for a in e.args), e.kind)
    return e


def pivot(n: Node, ctx: Ctx) -> tuple[ir.Rel, Scope]:
    src, scope = table_ref(n["source"], ctx)
    if len(n.get("pivots", [])) != 1 or not n["pivots"][0].get("entries"):
        raise Unresolved("PIVOT without an IN list: the columns depend on the data")
    p = n["pivots"][0]
    on = ir.Call(tuple(expr(e, scope, ctx) for e in p["pivot_expressions"]))
    aggs = [expr(a, scope, ctx) for a in n["aggregates"]]
    groups = [g.lower() for g in n.get("groups", [])]
    if not groups:
        used = {c["column_names"][-1].lower() for c in children(n) if c.get("class") == "COLUMN_REF"}
        groups = [e.name for e in scope.entries if e.name not in used]
    keys = [resolve([g], scope, ctx) for g in groups]
    items, names = list(keys), list(groups)
    for entry in p["entries"]:
        label = "_".join(v["literal"]["text"] for v in children(entry))
        for i, a in enumerate(aggs):
            if not isinstance(a, ir.Agg):
                raise Unresolved("PIVOT USING without an aggregate")
            items.append(ir.Agg(a.args, on))
            names.append(label if len(aggs) == 1 else f"{label}_{i}")
    rel = ir.Select(src, tuple(items), where=tuple(keys))
    return rel, Scope([Entry("", c, ir.Ref(i)) for i, c in enumerate(names)])


def star(n: Node, scope: Scope, ctx: Ctx) -> list[tuple[str, ir.Expr]]:
    exclude = {x.lower() for x in n.get("exclude_list", [])}
    exclude |= {q["column_names"][-1].lower() if isinstance(q, dict) and "column_names" in q else str(q).lower() for q in n.get("qualified_exclude_list", [])}
    replace = {r["key"].lower(): r["value"] for r in n.get("replace_list", [])}
    if scope.open:
        raise Unresolved("star over columns of unknown origin")
    rel_name = (n.get("relation_name") or "").lower()
    if n.get("columns"):
        pattern = n["expr"]["literal"]["text"] if n.get("expr", {}).get("class") == "CONSTANT" else None
        if pattern is None:
            raise Unresolved("COLUMNS with a non-constant argument")
        chosen = [e for e in scope.entries if not e.hidden and re.search(pattern, e.name)]
    elif rel_name and not any(e.qualifier == rel_name for e in scope.entries):
        base = [e for e in scope.entries if e.name == rel_name and not e.hidden]
        if len(base) != 1:
            raise Unresolved(f"star over {rel_name}")
        return [(f, ir.Call((base[0].expr,))) for f in struct_fields(base[0].type)]
    else:
        chosen = [e for e in scope.entries if not e.hidden and (not rel_name or e.qualifier == rel_name)]
    out = []
    for e in chosen:
        if e.name in exclude:
            continue
        value = expr(replace[e.name], scope, ctx) if e.name in replace else e.expr
        out.append((e.name, value))
    return out


def select(n: Node, ctx: Ctx) -> tuple[ir.Rel, list[str]]:
    if n.get("from_table"):
        src, scope = table_ref(n["from_table"], ctx)
    else:
        src, scope = ir.Table("", ()), Scope([])
    ctx = Ctx(ctx.catalog, ctx.ctes, ctx.outer)
    items: list[ir.Expr] = []
    names: list[str] = []
    rows: list[ir.Expr] = []
    for item in n["select_list"]:
        if item.get("class") == "STAR":
            for name, e in star(item, scope, ctx):
                items.append(e)
                names.append(name)
            continue
        e = expr(item, scope, ctx)
        if unnests(item):  # one row per element: the list decides the rows
            rows.append(e)
        name = (item.get("alias") or (item["column_names"][-1] if item.get("class") == "COLUMN_REF" else item.get("function_name", "?"))).lower()
        items.append(e)
        names.append(name)
        ctx.aliases[name] = e
    where: list[ir.Expr] = []
    if n.get("where_clause"):
        where.append(expr(n["where_clause"], scope, ctx))
    for g in n.get("group_expressions", []):
        if g.get("class") == "CONSTANT" and g["literal"]["kind"] == "INTEGER":
            where.append(items[int(g["literal"]["text"]) - 1])
        else:
            where.append(expr(g, scope, ctx))
    if n.get("aggregate_handling") == "FORCE_AGGREGATES":  # GROUP BY ALL
        where += [e for e in items if not has_agg(e) and e != NO_DEPS]
    for key in ("having", "qualify"):
        if n.get(key):
            where.append(expr(n[key], scope, ctx))
    where += modifiers(n.get("modifiers", []), scope, ctx)
    return ir.Select(src, tuple(items), tuple(where), tuple(rows)), names


def modifiers(mods: list[Node], scope: Scope, ctx: Ctx) -> list[ir.Expr]:
    """DISTINCT ON targets, and ORDER BY keys when they select rows."""
    distinct_on = [m for m in mods if m["type"] == "DISTINCT_MODIFIER" and m.get("distinct_on_targets")]
    limited = any(m["type"] in ("LIMIT_MODIFIER", "LIMIT_PERCENT_MODIFIER") for m in mods)
    out = []
    for m in distinct_on:
        out += [expr(t, scope, ctx) for t in m["distinct_on_targets"]]
    if distinct_on or limited:
        for m in mods:
            if m["type"] == "ORDER_MODIFIER":
                out += [expr(o["expression"], scope, ctx) for o in m.get("orders", [])]
    return out


def query(n: Node, ctx: Ctx) -> tuple[ir.Rel, list[str]]:
    ctx = Ctx(ctx.catalog, dict(ctx.ctes), ctx.outer)
    ctes = n.get("cte_map", {}).get("map", [])
    defs = []
    for cte in ctes:
        name = cte["key"].lower()
        node = cte["value"].get("query_node") or cte["value"]["query"]["node"]
        if node["type"] == "RECURSIVE_CTE_NODE":
            anchor, cols = query(node["left"], ctx)
            aliases = node.get("aliases") or cte["value"].get("aliases", [])
            ctx.ctes[name] = [a.lower() for a in aliases] or cols
            step, _ = query(node["right"], ctx)
            defs.append((name, ir.Union((anchor, step)), True))
        else:
            rel, cols = query(node, ctx)
            aliases = [a.lower() for a in cte["value"].get("aliases", [])]
            ctx.ctes[name] = aliases + cols[len(aliases) :]
            defs.append((name, rel, False))
    kind = n["type"]
    if kind == "SELECT_NODE":
        rel, names = select(n, ctx)
    elif kind == "SET_OPERATION_NODE":
        rel, names = setop(n, ctx)
    else:
        raise Unresolved(f"query node {kind}")
    for name, definition, recursive in reversed(defs):
        rel = ir.With(name, definition, rel, recursive)
    return rel, names


def setop(n: Node, ctx: Ctx) -> tuple[ir.Rel, list[str]]:
    parts = [query(c, ctx) for c in n.get("children") or [n["left"], n["right"]]]
    kind = n["setop_type"]
    if kind == "UNION":
        return ir.Union(tuple(r for r, _ in parts)), parts[0][1]
    if kind == "UNION_BY_NAME":
        names: list[str] = []
        for _, cols in parts:
            names += [c for c in cols if c not in names]
        aligned = []
        for r, cols in parts:
            items = tuple(ir.Ref(cols.index(c)) if c in cols else NO_DEPS for c in names)
            aligned.append(ir.Select(r, items))
        return ir.Union(tuple(aligned)), names
    if kind in ("EXCEPT", "INTERSECT"):
        (left, names), (right, _) = parts
        items = tuple(ir.Ref(i) for i in range(len(names)))
        return ir.Select(left, items, where=(ir.Sub(right),)), names
    raise Unresolved(f"set operation {kind}")


# -- the analyzer ------------------------------------------------------------


def catalog(case: Case, con: duckdb.DuckDBPyConnection) -> Catalog:
    rows = con.execute(
        "select lower(function_name), function_type, internal from duckdb_functions()"
    ).fetchall()
    return Catalog(
        tables={k.lower(): v for k, v in case.schema.items()},
        builtin={n for n, _, internal in rows if internal},
        aggregates={n for n, t, internal in rows if internal and t == "aggregate"},
        macros={n for n, t, internal in rows if not internal and t == "macro"},
    )


def analyze(case: Case) -> Result:
    con = session(case)
    try:
        parsed = json.loads(con.execute("select json_serialize_sql(?)", [case.sql]).fetchone()[0])
        cat = catalog(case, con)
    finally:
        con.close()
    if parsed.get("error"):
        return Result(NAME, version(), "failed", message=parsed.get("error_message", ""))
    try:
        rel, names = query(parsed["statements"][0]["node"], Ctx(cat))
    except Unresolved as reason:
        return Result(NAME, version(), "unresolved", message=str(reason))
    out = ir.evaluate(rel)
    columns = [
        Column(name, c.value, c.control | out.rows.control, ir.worst(c.kind, out.rows.kind))
        for name, c in zip(names, out.cols, strict=True)
    ]
    return Result(NAME, version(), "ok", columns)
