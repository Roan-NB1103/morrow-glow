"""From the SQL a person writes to the SQL of a dbt model (ADR-0024).

    resolve(sql, tables)       text -> Text: plain SQL, with the templates ref(),
                               source() and local_date() written out and the
                               Jinja comments left out
    split(text)                Text -> its SELECT, and the table that a leading
                               create table NAME as names
    trace(con, sql, ...)       that SELECT -> Traced: the SQL with full table
                               names, the dbt model, the tables it needs, and
                               why it cannot be saved, if so
    warnings(text, ...)        what the person should know about the table names,
                               each with its place in the text that was sent

A table is identified by its schema and name ("gold.orders"); the same name may
exist in several schemas. A saved model runs in the pipeline as the writer
principal, so trace() lets through only what cannot act there: DuckDB's own
parser reads the statement (json_serialize_sql), and it may name declared tables,
three harmless table functions, and scalar functions that read nothing but their
arguments. The dbt model holds no template but the ref() and source() calls
written here. SQL that reads a Bronze table is a Silver model, and works on the
rows of that one table (ADR-0026, decision 2).
"""

from __future__ import annotations

import json
import re
import string
from collections.abc import Callable
from dataclasses import dataclass, field

CATALOG = "lake"
# Where a table without a schema is looked up. A run takes the first table that
# exists, in this order (query.py sets the same search path); a saved model
# needs exactly one that is declared.
SCHEMAS = ("gold", "silver", "bronze")
# The schemas that hold models.
LAYERS = ("silver", "gold")

# {{ ref('x') }}, {{ source('a', 'b') }}, {{ local_date('ts', 'tz') }}.
TEXT = r"'[^'\\{}]*'|\"[^\"\\{}]*\""
TEMPLATE = rf"\{{\{{-?\s*(?P<call>ref|source|local_date)\(\s*(?P<a>{TEXT})(?:\s*,\s*(?P<b>{TEXT}))?\s*\)\s*-?\}}\}}"
OPENING = r"\{\{|\{%|\{#"
# One pass, left to right: what a comment holds is never read as a template,
# and a comment mark inside a template never hides anything.
SCAN = re.compile(rf"(?P<comment>\{{#.*?#\}})|{TEMPLATE}|(?P<other>{OPENING})", re.DOTALL)
MARKS = re.compile(OPENING)
# The values in quotes, told from the quotes in templates, comments and names.
VALUES = re.compile(
    rf"\{{#.*?#\}}|{TEMPLATE}|--[^\n]*|/\*.*?\*/|\"[^\"]*\"|(?P<value>'[^']*'|\$\$.*?\$\$)", re.DOTALL
)
UPPER = {ord(c): ord(c.lower()) for c in string.ascii_uppercase}


def lower(name: str) -> str:
    """The name in lower case as DuckDB compares names: only A to Z. Python's
    own would make one name of two that DuckDB tells apart."""
    return name.translate(UPPER)

# White space and comments (possessive: a long text without the rest of the
# statement must not backtrack).
GAP = r"(?:\s|--[^\n]*+(?:\n|$)|(?>/\*.*?\*/))"
IDENTIFIER = r"(?:\"(?:[^\"]|\"\")+\"|[^\W\d]\w*)"
CREATE = re.compile(rf"{GAP}*+create\b", re.IGNORECASE)
CREATE_AS = re.compile(
    rf"(?P<before>{GAP}*+)create{GAP}++(?:or{GAP}++replace{GAP}++)?table{GAP}++(?:if{GAP}++not{GAP}++exists{GAP}++)?"
    rf"(?P<name>{IDENTIFIER}(?:\s*\.\s*{IDENTIFIER}){{0,2}}){GAP}*+as\b",
    re.IGNORECASE | re.DOTALL,
)

# A table's name as it is written, with its schema and catalog.
TABLE_NAME = re.compile(rf"{IDENTIFIER}(?:{GAP}*+\.{GAP}*+{IDENTIFIER}){{0,2}}", re.DOTALL)
# The table of TABLE x, SUMMARIZE x and DESCRIBE x, for which DuckDB gives no place.
SHORT_FORM = re.compile(rf"{GAP}*+\w++{GAP}++(?P<name>{TABLE_NAME.pattern})", re.DOTALL)

TABLE_FUNCTIONS = ("range", "generate_series", "unnest")
# What a FROM clause may hold besides tables and table functions.
TABLE_NODES = {"BASE_TABLE", "TABLE_FUNCTION", "SUBQUERY", "JOIN", "EXPRESSION_LIST", "EMPTY", "PIVOT"}
# Every function DuckDB has, except those that only compute: a scalar one that
# changes something or answers differently each time (VOLATILE), the two that
# read the session, the macros that hide such a call (PostgreSQL's names, and
# those with a query of their own), and all table functions and pragmas.
REFUSED_FUNCTIONS = """
    SELECT DISTINCT lower(function_name) FROM duckdb_functions()
    WHERE lower(function_name) NOT IN ('random', 'uuid', 'uuidv4', 'uuidv7', 'gen_random_uuid', 'unnest')
    GROUP BY ALL
    HAVING bool_or(coalesce(stability, '') = 'VOLATILE')
        OR bool_and(function_type NOT IN ('scalar', 'aggregate', 'window', 'macro'))
        OR lower(function_name) IN ('current_setting', 'getvariable')
        OR bool_or(function_type = 'macro' AND lower(function_name) <> 'pg_typeof'
            AND (schema_name = 'pg_catalog' OR macro_definition LIKE '%(SELECT %'))
"""
# The window functions of SQL that reads Bronze: they rank rows, or take the
# first, last, smallest or largest value.
RANKING = {
    *("row_number", "rank", "dense_rank", "rank_dense", "percent_rank", "cume_dist", "ntile"),
    *("first", "first_value", "last", "last_value", "any_value", "min", "max"),
    *("arg_min", "arg_max", "argmin", "argmax", "min_by", "max_by", "arg_min_null", "arg_max_null"),
}
AGGREGATES = "SELECT DISTINCT lower(function_name) FROM duckdb_functions() WHERE function_type = 'aggregate'"
NEXT_STEP = "Make the clean table first; then join and sum in the next model, which reads the new Silver table."
# Words that cannot name a column of a table without quotes, which dbt does
# not write.
RESERVED = "SELECT keyword_name FROM duckdb_keywords() WHERE keyword_category IN ('reserved', 'type_function')"


class Invalid(Exception):
    """The SQL cannot be used; the text says what to change."""

    def __init__(self, detail: str, code: str = "invalid_sql") -> None:
        super().__init__(detail)
        self.code = code


@dataclass
class Tables:
    """Every table that the pipeline declares."""

    project: dict[str, list[str]]  # schema -> the names of the project's models and sources
    saved: list[str] = field(default_factory=list)  # "gold.x": the models that people saved
    silver_of: dict[str, str] = field(default_factory=dict)  # "bronze.x" -> the Silver table made from it

    def declared(self, table: str) -> bool:
        schema, _, name = table.partition(".")
        return table in self.saved or name in self.project.get(schema, ())

    def named(self, name: str) -> list[str]:
        """The tables of this name, in the order of SCHEMAS."""
        return [table for schema in SCHEMAS if self.declared(table := f"{schema}.{name}")]


def dbt_name(table: str) -> str:
    """The dbt name of a saved model: dbt wants names that are unique across schemas."""
    return table.replace(".", "__", 1)  # the dot between schema and name


@dataclass
class Text:
    """SQL as it was sent, and as it runs. Line breaks stay where they are, so a
    line has the same number in both."""

    sent: str
    plain: str
    # The replaced parts in order: start and end in `plain`, start and end in `sent`.
    edits: list[tuple[int, int, int, int]] = field(default_factory=list)

    def span(self, start: int, end: int) -> tuple[int, int]:
        """The part of `sent` from which this part of `plain` comes."""
        first, last = self._sent(start), self._sent(end - 1)
        return first[0], last[1]

    def _sent(self, offset: int) -> tuple[int, int]:
        after = at = 0
        for start, end, sent_start, sent_end in self.edits:
            if end <= offset:
                after, at = end, sent_end
            elif start <= offset:
                return sent_start, sent_end
        place = at + offset - after
        return place, place + 1

    def cut(self, start: int, end: int) -> Text:
        """Without this part of `plain`, but with its line breaks."""
        breaks = "\n" * self.plain.count("\n", start, end)
        shift = len(breaks) - (end - start)
        edits = [e for e in self.edits if e[1] <= start]
        edits.append((start, start + len(breaks), *self.span(start, end)))
        edits += [(a + shift, b + shift, c, d) for a, b, c, d in self.edits if a >= end]
        return Text(self.sent, self.plain[:start] + breaks + self.plain[end:], edits)


def resolve(sql: str, tables: Tables) -> Text:
    """The plain SQL."""

    def model(name: str) -> str:
        """The table of ref('name'): a project's model by its name in dbt, a saved one also by its table's name."""
        found = [f"{schema}.{name}" for schema in LAYERS if name in tables.project[schema]]
        found = found or [table for table in tables.saved if name == dbt_name(table)]
        found = found or [table for table in tables.saved if name == table.partition(".")[2]]
        if len(found) > 1:
            raise Invalid(f"{name} is the name of {listed(found)}: write the table's full name instead of ref().")
        if not found:
            raise Invalid(f"No model is named {name}.")
        return found[0]

    def written_out(match: re.Match[str]) -> str:
        if match["comment"]:
            return ""
        first, second = ((match[g] or "")[1:-1] for g in ("a", "b"))
        two = match["b"] is not None
        if match["call"] == "local_date" and two:
            # The project's macro (macros/gold.sql); a unit test compares them.
            return f"cast(timezone({second}, {first}) as date)"
        if match["call"] == "ref" and not two:
            return f"{CATALOG}.{model(first)}"
        if match["call"] == "source" and two:
            if first == "bronze" and second in tables.project["bronze"]:
                return f"{CATALOG}.bronze.{second}"
            raise Invalid(f"There is no source {first}.{second}.")
        line = sql.count("\n", 0, match.start()) + 1
        raise Invalid(
            f"Line {line}: write table names as they are, for example gold.fct_order_items. The only templates are "
            "ref('model'), source('bronze', 'table') and local_date('timestamp', 'time zone'), with plain text arguments."
        )

    for match in VALUES.finditer(sql):
        if match["value"] and MARKS.search(match["value"]):
            line = sql.count("\n", 0, match.start()) + 1
            raise Invalid(f"Line {line}: a value in quotes cannot hold the template marks {{{{, {{% and {{#.")
    plain, last, edits = "", 0, []
    for match in SCAN.finditer(sql):
        plain += sql[last : match.start()]
        start, last = len(plain), match.end()
        plain += written_out(match) + "\n" * match[0].count("\n")
        edits.append((start, len(plain), match.start(), match.end()))
    plain += sql[last:]
    if MARKS.search(plain):  # put together by what was left out
        raise Invalid("Leave out the template marks {{, {% and {#.")
    return Text(sql, plain, edits)


def listed(tables: list[str]) -> str:
    return " and ".join([", ".join(tables[:-1]), tables[-1]] if len(tables) > 1 else tables)


def split(text: Text) -> tuple[Text, list[str] | None]:
    """The query, comments included, and the parts of the name that a leading
    CREATE TABLE ... AS gives. Another CREATE stays as it is: it is no query."""
    match = CREATE_AS.match(text.plain)
    if not match:
        return text, None
    parts = [lower(p.strip('"')) for p in re.findall(IDENTIFIER, match["name"])]
    return text.cut(match.end("before"), match.end()), parts


def target(created: list[str] | None) -> tuple[str | None, str | None]:
    """The schema and the name of the model, where the SQL gives them."""
    if created is None:
        return None, None
    *namespace, name = created
    if not namespace:
        return None, name
    schema = namespace[-1]
    if schema not in LAYERS or namespace[:-1] not in ([], [CATALOG]):
        raise Invalid(
            f"The statement creates {'.'.join(created)}, but a saved model is a table of gold or silver: "
            f"write create table gold.{name} as select ..."
        )
    return schema, name


@dataclass
class Name:
    """A table's name in the SQL, in lower case, and its place, if it is known."""

    path: list[str]
    start: int = 0
    end: int = 0
    problem: str | None = None  # why it cannot be replaced

    @property
    def table(self) -> str | None:
        """The table, if its schema is written."""
        *catalog, name = self.path
        *catalog, schema = catalog or [None]
        return f"{schema}.{name}" if schema and catalog in ([], [CATALOG]) else None


@dataclass
class Traced:
    names: list[Name]
    found: list[tuple[Name, str]]  # the names of declared tables, and which table each means
    depends_on: list[str]
    problem: str | None  # why the SQL cannot be saved
    schema: str = "gold"  # where the model belongs
    bronze: str | None = None  # the Bronze table that it reads
    compiled: str = ""  # the SQL that dbt will make of the model
    model: str = ""  # the model's text for dbt


def strip_end(sql: str) -> str:
    """The statement without its closing semicolon: it runs as a subquery."""
    import duckdb

    text = sql.encode()
    for offset, kind in reversed(duckdb.tokenize(sql)):
        if kind == duckdb.token_type.comment:
            continue
        if text[offset : offset + 1] != b";":
            break
        text = text[:offset] + text[offset + 1 :]
    return text.decode().rstrip()


def same(written: str, path: list[str]) -> bool:
    return lower(re.sub(GAP, "", written).replace('"', "")) == ".".join(path)


def as_declared(sql: str, names: list[Name], tables: Tables) -> str:
    """The SQL with declared tables in lower case, as they are stored: DuckDB
    ignores the case of a name, but the catalog does not."""
    for name in names:
        written = sql[name.start : name.end]
        known = tables.declared(name.table) if name.table else tables.named(name.path[-1])
        if known:
            sql = sql[: name.start] + lower(written) + sql[name.end :]
    return sql


def read(con, sql: str) -> tuple[list[Name], str | None, str | None]:
    """The table names of one SELECT, without those that a WITH defines; the
    first thing in it that a saved model may not have; and the first one that a
    model of a Bronze table may not have."""
    parsed = json.loads(con.execute("SELECT json_serialize_sql(?::varchar)", [sql]).fetchone()[0])
    if parsed["error"]:
        if parsed["error_type"] == "not implemented":
            return [], "A saved model is one SELECT statement.", None
        return [], f"{parsed['error_type'].capitalize()} error: {parsed['error_message']}", None
    if len(parsed["statements"]) != 1:
        return [], "A saved model is one SELECT statement.", None
    text = sql.encode()  # DuckDB counts in bytes
    functions = {name for (name,) in con.execute(REFUSED_FUNCTIONS).fetchall()}
    aggregates = {name for (name,) in con.execute(AGGREGATES).fetchall()}
    names: list[Name] = []
    problems: list[str] = []
    grouped: list[str] = []

    def table(node: dict) -> None:
        path = [lower(node[k]) for k in ("catalog_name", "schema_name", "table_name") if node[k]]
        start, length = node["query_location"], node["query_location_length"]
        name = Name(path)
        names.append(name)
        if start + length > len(text):
            if (short := SHORT_FORM.match(sql)) and same(short["name"], path):
                name.start, name.end = short.span("name")
            name.problem = f"Write `select * from {'.'.join(path)}`: the editor cannot follow this short form."
            return
        # The place that DuckDB gives includes an alias.
        written = TABLE_NAME.match(text[start : start + length].decode())
        if not written or not same(written[0], path):
            name.problem = f"Write the table name {'.'.join(path)} without comments or special characters."
            return
        name.start = len(text[:start].decode())
        name.end = name.start + len(written[0])

    def walk(node: object, ctes: frozenset[str]) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item, ctes)
        if not isinstance(node, dict):
            return
        kind = node.get("type")
        # A WITH query is visible after its own text; a recursive one also in
        # its second half.
        for cte in node.get("cte_map", {}).get("map", ()):
            walk(cte["value"], ctes)
            ctes |= {lower(cte["key"])}
        function = lower(str(node.get("function_name", "")))
        if node.get("group_expressions") or node.get("aggregate_handling") == "FORCE_AGGREGATES":
            grouped.append("GROUP BY")
        elif node.get("class") == "WINDOW" and function not in RANKING:
            grouped.append(f"{function}() over (...)")
        elif node.get("class") == "FUNCTION" and function in aggregates:
            grouped.append("count(*)" if function == "count_star" else f"{function}()")
        if "alias" in node and "sample" in node and kind not in TABLE_NODES:
            problems.append("DESCRIBE, SHOW and SUMMARIZE cannot be saved: a saved model is one SELECT.")
        if kind == "BASE_TABLE" and (node["schema_name"] or lower(node["table_name"]) not in ctes):
            table(node)
        elif kind == "TABLE_FUNCTION":
            name = lower(node["function"].get("function_name", ""))
            if name not in TABLE_FUNCTIONS:
                problems.append(f"A saved model cannot use {name}() as a table, only {', '.join(TABLE_FUNCTIONS)}.")
            walk(node["function"]["arguments"], ctes)
            return
        elif function in functions:
            problems.append(
                f"A saved model cannot use the function {node['function_name']}: it does more than compute a value "
                "from its arguments."
            )
        for key, value in node.items():
            if key == "right" and kind == "RECURSIVE_CTE_NODE":
                walk(value, ctes | {lower(node["cte_name"])})
            elif key != "cte_map":
                walk(value, ctes)

    try:
        walk(parsed["statements"], frozenset())
    except RecursionError:
        return [], "The SQL is nested too deeply.", None
    return names, problems[0] if problems else None, grouped[0] if grouped else None


def made_up(con, sql: str, key: list[str]) -> str | None:
    """The first key column that the SQL computes instead of taking it from its
    table: such a key can be different in every row, or belong to another one,
    and then no check of its values shows a repeated row. A cast stays."""

    def taken(node: dict, name: str) -> bool:
        while node.get("class") == "CAST":
            node = node["child"]
        return node.get("class") == "COLUMN_REF" and lower(node["column_names"][-1]) == name

    todo = [json.loads(con.execute("SELECT json_serialize_sql(?::varchar)", [sql]).fetchone()[0])["statements"]]
    while todo:
        node = todo.pop()
        if isinstance(node, list):
            todo += node
        if not isinstance(node, dict):
            continue
        named = [(node["alias"], node)] if "class" in node and node.get("alias") else []
        named += [(entry["key"], entry["value"]) for entry in node.get("replace_list") or ()]  # * replace (x as a)
        for name, value in named:
            if lower(name) in key and not taken(value, lower(name)):
                return lower(name)
        # * rename (x as a), and names by their place: t(a, b).
        given = [entry["value"] for entry in node.get("rename_list") or ()]
        given += [*(node.get("column_name_alias") or ()), *(node.get("aliases") or ())]
        if found := [lower(name) for name in given if lower(name) in key]:
            return found[0]
        todo += node.values()
    return None


def trace(
    con, sql: str, tables: Tables, schema: str | None = None, own: str | None = None, refused: dict[str, str] | None = None
) -> Traced:
    """The dbt model of one SELECT. schema: where the SQL itself says that it
    belongs, else Silver when it reads Bronze and Gold otherwise. own: the
    model's own table. refused: tables it may not read, each with the reason."""
    sql = strip_end(sql)
    names, problem, grouped = read(con, sql)
    problems = [problem] if problem else []
    found: list[tuple[Name, str]] = []
    for name in names:
        written = ".".join(name.path)
        if len(name.path) == 1:
            # A model never means its own table when another one has the name.
            named = tables.named(written)
            matches = [table for table in named if table != own] or named
        else:
            matches = [name.table] if name.table and (tables.declared(name.table) or name.table == own) else []
        if len(matches) > 1:
            problems.append(f"{written} is the name of {listed(matches)}: write the one you mean with its schema.")
            continue
        if not matches:
            problems.append(
                f"{written} is not a table that the pipeline builds: a saved model reads the tables of gold and silver, by name."
            )
            continue
        table = matches[0]
        found.append((name, table))
        if name.problem:
            problems.append(name.problem)
        if table in (refused or {}):
            problems.append((refused or {})[table])
        elif schema == "silver" and table.startswith("gold."):
            problems.append(f"A Silver model reads Silver only, and {table} is Gold: save this SQL as a Gold model.")
    reads = sorted({table for _, table in found})
    bronze = [table for table in reads if table.startswith("bronze.")]
    if bronze:
        if schema == "gold":
            problems.append(f"A Gold model reads Silver and Gold, and {bronze[0]} is Bronze: write create table silver.NAME as ...")
        if len(reads) > 1:
            problems.append(f"SQL that reads Bronze reads one table and nothing else, but this reads {listed(reads)}. {NEXT_STEP}")
        if grouped:
            problems.append(f"SQL that reads Bronze works row by row, without {grouped}: it holds old versions. {NEXT_STEP}")
    traced = Traced(
        names,
        found,
        reads,
        problems[0] if problems else None,
        schema or ("silver" if bronze else "gold"),
        bronze[0] if bronze else None,
    )
    if problems:
        return traced
    kept, last = [], 0
    for start, end, table in sorted({(name.start, name.end, table) for name, table in found}):
        kept.append(sql[last:start])
        traced.compiled += kept[-1] + ".".join(f'"{part}"' for part in (CATALOG, *table.split(".")))
        layer, _, own_name = table.partition(".")
        ref = dbt_name(table) if table in tables.saved else own_name
        call = f"source('bronze', '{own_name}')" if layer == "bronze" else f"ref('{ref}')"
        traced.model += f"{kept[-1]}{{{{ {call} }}}}"
        last = end
    kept.append(sql[last:])
    # No part between the calls may open a template, alone or with the call's own marks.
    if any(MARKS.search(part + "{") for part in kept):
        traced.problem = "Leave out the template marks {{, {% and {#."
    traced.compiled += kept[-1]
    traced.model += kept[-1]
    return traced


def warnings(text: Text, names: list[Name], tables: Tables, matches: Callable[[str], list[str]]) -> list[dict[str, object]]:
    """matches: the tables that a name without a schema may mean, first the one that is read."""
    found = []

    def warn(name: Name, code: str, message: str, replacement: str | None) -> None:
        if name.end == 0:
            return  # no place to show
        start, end = text.span(name.start, name.end)
        found.append(
            {
                "code": code,
                "message": message,
                "line": text.sent.count("\n", 0, start) + 1,
                "column": start - text.sent.rfind("\n", 0, start),
                "name": text.sent[start:end],
                "replacement": replacement,
            }
        )

    for name in sorted(names, key=lambda n: n.start):
        table = name.table
        if len(name.path) == 1:
            [table, *others] = matches(name.path[0]) or [None]
            if others:
                message = f"{name.path[0]} is the name of {listed([table, *others])}. This query read {table}."
                warn(name, "schema_ambiguous", message, table)
            elif table:
                warn(name, "schema_missing", f"Write the table with its schema: {table}.", table)
        if table and table.startswith("bronze."):
            silver = tables.silver_of.get(table)
            message = f"{table} holds every version of its rows, and repeated rows, so counts and totals can be too high."
            warn(name, "reads_bronze", message + (f" Read {silver}, which is made from it." if silver else ""), silver)
    return found
