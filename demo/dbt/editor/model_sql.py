"""From the SQL a person writes to the SQL of a dbt model (ADR-0024).

    resolve(sql, tables)       text -> plain SQL: the templates ref(), source()
                               and local_date() written out, Jinja comments left out
    select_of(sql, name)       plain SQL -> its SELECT, without a leading
                               create table NAME as
    trace(con, sql, ...)       that SELECT -> Traced: the SQL with full table
                               names, the dbt model, the tables it needs

A saved model runs in the pipeline as the writer principal, so trace() lets
through only what cannot act there: DuckDB's own parser reads the statement
(json_serialize_sql), and it may name lakehouse tables, three harmless table
functions, and scalar functions that read nothing but their arguments. The dbt
model holds no template but the ref() and source() calls written here.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

CATALOG = "lake"
# Where a table without a schema is looked up, in this order (query.py sets the
# same search path).
SCHEMAS = ("gold", "silver", "bronze")

# {{ ref('x') }}, {{ source('a', 'b') }}, {{ local_date('ts', 'tz') }}.
TEXT = r"'[^'\\{}]*'|\"[^\"\\{}]*\""
TEMPLATE = rf"\{{\{{-?\s*(?P<call>ref|source|local_date)\(\s*(?P<a>{TEXT})(?:\s*,\s*(?P<b>{TEXT}))?\s*\)\s*-?\}}\}}"
OPENING = r"\{\{|\{%|\{#"
# One pass, left to right: what a comment holds is never read as a template,
# and a comment mark inside a template never hides anything.
SCAN = re.compile(rf"(?P<comment>\{{#.*?#\}})|{TEMPLATE}|(?P<other>{OPENING})", re.DOTALL)
MARKS = re.compile(OPENING)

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

TABLE_FUNCTIONS = ("range", "generate_series", "unnest")
# What a FROM clause may hold besides tables and table functions.
TABLE_NODES = {"BASE_TABLE", "TABLE_FUNCTION", "SUBQUERY", "JOIN", "EXPRESSION_LIST", "EMPTY", "PIVOT"}
# Every function DuckDB has, except those that only compute: a scalar one that
# changes something or answers differently each time (VOLATILE), the two that
# read the session, and all table functions and pragmas.
REFUSED_FUNCTIONS = """
    SELECT DISTINCT lower(function_name) FROM duckdb_functions()
    WHERE lower(function_name) NOT IN ('random', 'uuid', 'uuidv4', 'uuidv7', 'gen_random_uuid', 'unnest')
    GROUP BY ALL
    HAVING bool_or(coalesce(stability, '') = 'VOLATILE')
        OR bool_and(function_type NOT IN ('scalar', 'aggregate', 'window', 'macro'))
        OR lower(function_name) IN ('current_setting', 'getvariable')
"""
# Words that cannot name a column of a table without quotes, which dbt does
# not write.
RESERVED = "SELECT keyword_name FROM duckdb_keywords() WHERE keyword_category IN ('reserved', 'type_function')"


class Invalid(Exception):
    """The SQL cannot be used; the text says what to change."""


def resolve(sql: str, tables: dict[str, list[str]]) -> str:
    """The plain SQL. tables: the names of each schema of SCHEMAS."""

    def written_out(match: re.Match[str]) -> str:
        if match["comment"]:
            return ""
        first, second = ((match[g] or "")[1:-1] for g in ("a", "b"))
        two = match["b"] is not None
        if match["call"] == "local_date" and two:
            # The project's macro (macros/gold.sql); a unit test compares them.
            return f"cast(timezone({second}, {first}) as date)"
        if match["call"] == "ref" and not two:
            for schema in ("gold", "silver"):
                if first in tables[schema]:
                    return f"{CATALOG}.{schema}.{first}"
            raise Invalid(f"No model is named {first}.")
        if match["call"] == "source" and two:
            if first == "bronze" and second in tables["bronze"]:
                return f"{CATALOG}.bronze.{second}"
            raise Invalid(f"There is no source {first}.{second}.")
        line = sql.count("\n", 0, match.start()) + 1
        raise Invalid(
            f"Line {line}: write table names as they are, for example gold.fct_order_items. The only templates are "
            "ref('model'), source('bronze', 'table') and local_date('timestamp', 'time zone'), with plain text arguments."
        )

    plain = SCAN.sub(written_out, sql)
    if MARKS.search(plain):  # put together by what was left out
        raise Invalid("Leave out the template marks {{, {% and {#.")
    return plain


def created_table(sql: str) -> str | None:
    """The name that a CREATE TABLE ... AS gives, as it is written."""
    match = CREATE_AS.match(sql)
    return match["name"] if match else None


def select_of(sql: str, name: str) -> str:
    """The query to save as the model `name`, comments included."""
    if not CREATE.match(sql):
        return sql
    match = CREATE_AS.match(sql)
    if not match:
        raise Invalid(
            f"Write the model as a SELECT, or as `create table {name} as select ...`, without a column list, "
            "partitions or options, and not as a view or a temporary table."
        )
    parts = [p.strip().strip('"').lower() for p in re.findall(IDENTIFIER, match["name"])]
    *namespace, table = parts
    if namespace not in ([], ["gold"], [CATALOG, "gold"]):
        raise Invalid(f"The statement creates {match['name']}; saved models are tables of gold: write gold.{name}.")
    if table != name:
        raise Invalid(f"The statement creates the table {table}, but the model is named {name}: use one name in both.")
    return match["before"] + sql[match.end() :]


@dataclass
class Traced:
    compiled: str  # the SQL that dbt will make of the model
    model: str  # the model's text for dbt
    depends_on: list[str]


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


def trace(con, sql: str, tables: dict[str, list[str]], refused: dict[str, str]) -> Traced:
    """refused: tables this model may not read ("gold.x"), each with the reason."""
    sql = strip_end(sql)
    parsed = json.loads(con.execute("SELECT json_serialize_sql(?::varchar)", [sql]).fetchone()[0])
    if parsed["error"]:
        if parsed["error_type"] == "not implemented":
            raise Invalid("A saved model is one SELECT statement.")
        raise Invalid(f"{parsed['error_type'].capitalize()} error: {parsed['error_message']}")
    if len(parsed["statements"]) != 1:
        raise Invalid("A saved model is one SELECT statement.")
    text = sql.encode()  # DuckDB counts in bytes
    functions = {name for (name,) in con.execute(REFUSED_FUNCTIONS).fetchall()}
    found: list[tuple[int, int, str, str]] = []

    def table(node: dict) -> None:
        *namespace, name = path = [node[k].lower() for k in ("catalog_name", "schema_name", "table_name") if node[k]]
        start, length = node["query_location"], node["query_location_length"]
        if start + length > len(text):  # `TABLE x`: DuckDB gives no place
            raise Invalid(f"Write `select * from {'.'.join(path)}`: the editor cannot follow this short form.")
        for schema in namespace[-1:] or SCHEMAS:
            table = f"{schema}.{name}"
            if namespace[:-1] in ([], [CATALOG]) and name in tables.get(schema, ()):
                if table in refused:
                    raise Invalid(refused[table])
                # The place that DuckDB gives includes an alias.
                written = TABLE_NAME.match(text[start : start + length].decode())
                parts = re.sub(GAP, "", written[0]).replace('"', "").lower() if written else ""
                if parts != ".".join(path):
                    raise Invalid(f"Write the table name {'.'.join(path)} without comments or special characters.")
                found.append((start, len(written[0].encode()), schema, name))
                return
        raise Invalid(
            f"{'.'.join(path)} is not a table that the pipeline builds: a saved model reads the tables of gold, "
            "silver and bronze, by name."
        )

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
            ctes |= {cte["key"].lower()}
        if "alias" in node and "sample" in node and kind not in TABLE_NODES:
            raise Invalid("DESCRIBE, SHOW and SUMMARIZE cannot be saved: a saved model is one SELECT.")
        if kind == "BASE_TABLE" and (node["schema_name"] or node["table_name"].lower() not in ctes):
            table(node)
        elif kind == "TABLE_FUNCTION":
            name = node["function"].get("function_name", "").lower()
            if name not in TABLE_FUNCTIONS:
                raise Invalid(f"A saved model cannot use {name}() as a table, only {', '.join(TABLE_FUNCTIONS)}.")
            walk(node["function"]["arguments"], ctes)
            return
        elif str(node.get("function_name", "")).lower() in functions:
            raise Invalid(
                f"A saved model cannot use the function {node['function_name']}: it does more than compute a value "
                "from its arguments."
            )
        for key, value in node.items():
            if key == "right" and kind == "RECURSIVE_CTE_NODE":
                walk(value, ctes | {node["cte_name"].lower()})
            elif key != "cte_map":
                walk(value, ctes)

    try:
        walk(parsed["statements"], frozenset())
    except RecursionError:
        raise Invalid("The SQL is nested too deeply.") from None
    compiled = model = ""
    kept, last = [], 0
    for start, length, schema, name in sorted(set(found)):
        kept.append(text[last:start].decode())
        compiled += f'{kept[-1]}"{CATALOG}"."{schema}"."{name}"'
        model += kept[-1] + (
            f"{{{{ source('bronze', '{name}') }}}}" if schema == "bronze" else f"{{{{ ref('{name}') }}}}"
        )
        last = start + length
    kept.append(text[last:].decode())
    # No part between the calls may open a template, alone or with the call's own marks.
    if any(MARKS.search(part + "{") for part in kept):
        raise Invalid("Leave out the template marks {{, {% and {#.")
    return Traced(compiled + kept[-1], model + kept[-1], sorted({f"{s}.{n}" for _, _, s, n in found}))
