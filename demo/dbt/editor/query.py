"""Run one SELECT of the model editor in a closed DuckDB session.

    query.py < {"text": model_sql.Text, "limit": N, "tables": model_sql.Tables, "save": true or false,
                "schema", "own", "refused": as model_sql.trace() takes them}      (JSON on stdin)
    query.py < {"describe": ["gold.x", ...]}

A child process of server.py, so that a query that takes too long or too much
memory ends with its process. The session is the sandbox of
spikes/w4-duckdb-sandbox (threat model TM-D1): the catalog principal mg_reader,
which Polaris lets change nothing, and the storage user that may only read
the bucket warehouse (TM-E6); external access and local files off;
extensions only from the image's checked files; configuration locked. The text
must be exactly one SELECT (DESCRIBE, SUMMARIZE and SHOW count as one), and
runs as a subquery, so COPY, ATTACH or a second statement cannot reach the
session. Tables may be named without their namespace or catalog.

With "save", what runs is the SQL that dbt will make of the text, and what
model_sql.trace() says against it is an error. Without, the text runs as it is,
and the answer says how it would be saved.

Prints one JSON object: {"columns": [{"name", "type"}], "rows", "truncated",
"compiled_sql", "warnings"}, without "save" also {"model": {"schema",
"depends_on", "problem"}}, with it {"model": the dbt model, "depends_on",
"table": the columns of the stored table or null}; for "describe" the columns of
each table that exists; or {"error": text}.
"""

from __future__ import annotations

import datetime
import decimal
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_sql  # noqa: E402
import render_config  # noqa: E402

# A statement of the largest size nests at most DuckDB's 1,000 levels deep, each
# a few calls of model_sql.trace().
RECURSION_LIMIT = 20_000
EXTENSIONS = "/opt/morrow-glow/duckdb-extensions"
CATALOG = "playground"
PREFIX = f"s3://warehouse/{CATALOG}/"
# Memory of one query: the container has room for one query and dbt
# (project choice, as the sandbox spike measured).
MEMORY_LIMIT = "512MB"
# Whole numbers above this lose digits in a browser (IEEE 754 double, 2^53 - 1).
JSON_SAFE_INTEGER = 9007199254740991
# Characters of one text value that a preview shows.
CELL_MAX_CHARS = 500
# Size of all rows together, below the Control Plane's limit for one answer (4 MiB).
ROWS_MAX_BYTES = 2 << 20
# Tables whose columns are read at once; each is one short request to Polaris.
# Measured on the demo on 2026-12-30: 33 tables in 0.15 to 0.3 s, one by one 0.5 s.
DESCRIBE_THREADS_COUNT = 8
# DuckDB's place of an error, with the line it quotes and the mark below it.
PLACE = re.compile(r"^LINE (?P<line>\d+): .*\n?(?P<gap> *)", re.MULTILINE)


def connect():
    import duckdb

    shared = render_config.shared_defaults()
    polaris = f"http://polaris:{shared['MG_POLARIS_CATALOG_CONTAINER_PORT']}/api/catalog"
    con = duckdb.connect(
        config={
            "extension_directory": EXTENSIONS,
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
            "allow_community_extensions": False,
            "allow_persistent_secrets": False,
            # A name that is no table is an error, not a variable of this program.
            "python_enable_replacements": False,
        }
    )
    for extension in ("httpfs", "avro", "iceberg"):
        con.execute(f"LOAD {extension}")
    # secret() accepts only letters and digits, so nothing needs quoting here.
    con.execute(
        f"CREATE SECRET rustfs (TYPE s3, KEY_ID '{render_config.secret('rustfs_reader_access_key')}', "
        f"SECRET '{render_config.secret('rustfs_reader_secret_key')}', "
        f"ENDPOINT 'rustfs:{shared['MG_RUSTFS_S3_CONTAINER_PORT']}', URL_STYLE 'path', USE_SSL false, "
        f"REGION '{shared['MG_RUSTFS_REGION']}', SCOPE '{PREFIX}')"
    )
    con.execute(
        "CREATE SECRET polaris (TYPE iceberg, CLIENT_ID 'mg_reader', "
        f"CLIENT_SECRET '{render_config.secret('polaris_reader_secret')}', "
        f"OAUTH2_SERVER_URI '{polaris}/v1/oauth/tokens', OAUTH2_SCOPE 'PRINCIPAL_ROLE:ALL')"
    )
    con.execute(f"ATTACH '{CATALOG}' AS lake (TYPE iceberg, SECRET polaris, ENDPOINT '{polaris}', ACCESS_DELEGATION_MODE 'none')")
    # The order matters: nothing can be changed after the lock.
    for setting in (
        "TimeZone = 'UTC'",
        f"memory_limit = '{MEMORY_LIMIT}'",
        f"allowed_directories = ['{PREFIX}', '{polaris}/']",
        "enable_external_access = false",
        "disabled_filesystems = 'LocalFileSystem'",
        "search_path = 'lake.gold,lake.silver,lake.bronze'",
        "lock_configuration = true",
    ):
        con.execute(f"SET {setting}")
    return con


def cell(value: object) -> object:
    """A value as JSON: numbers a browser holds exactly stay numbers."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int) and abs(value) <= JSON_SAFE_INTEGER:
        return value
    if isinstance(value, float) and value == value and abs(value) != float("inf"):
        return value
    if isinstance(value, decimal.Decimal):
        return format(value, "f")
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    text = str(value)
    return text if len(text) <= CELL_MAX_CHARS else text[:CELL_MAX_CHARS] + "…"


def columns(description) -> list[dict[str, str]]:
    return [{"name": c[0], "type": str(c[1])} for c in description]


def one_line_up(message: str) -> str:
    """The error of a query that ran one line further down than it was written."""
    if not (places := list(PLACE.finditer(message))):
        return message
    place = places[-1]  # an earlier one is a text that the error quotes
    line = str(int(place["line"]) - 1)
    shorter = len(place["line"]) - len(line)
    quoted = message[place.end("line") : place.start("gap")] + place["gap"][shorter:]
    return message[: place.start("line")] + line + quoted + message[place.end() :]


def check(sql: str) -> None:
    """One SELECT, or the reason why not, with DuckDB's own line numbers."""
    import duckdb

    try:
        statements = duckdb.extract_statements(sql)
    except duckdb.Error as error:
        raise model_sql.Invalid(str(error)) from None
    if len(statements) != 1:
        raise model_sql.Invalid("Write one SELECT statement.")
    if statements[0].type != duckdb.StatementType.SELECT:
        raise model_sql.Invalid(
            "The editor only reads: write one SELECT statement. A table is made by saving a model, and the pipeline fills it."
        )


def run(con, sql: str, limit: int) -> dict[str, object]:
    """The rows of one SELECT."""
    import duckdb

    try:
        result = con.execute(f"SELECT * FROM (\n{model_sql.strip_end(sql)}\n) LIMIT {limit + 1}")
        described = columns(result.description)
        rows: list[list[object]] = []
        size = 0
        for row in iter(result.fetchone, None):
            cells = [cell(v) for v in row]
            size += len(json.dumps(cells))
            if len(rows) == limit or size > ROWS_MAX_BYTES:
                return {"columns": described, "rows": rows, "truncated": True}
            rows.append(cells)
    except duckdb.Error as error:
        message = one_line_up(str(error))
        if message.startswith("Catalog Error: Table with name"):
            message += "\nThe table of a model exists after the model's first run."
        raise model_sql.Invalid(message) from None
    return {"columns": described, "rows": rows, "truncated": False}


def reserved_name(con, described: list[dict[str, str]]) -> str | None:
    reserved = {word for (word,) in con.execute(model_sql.RESERVED).fetchall()}
    for column in described:
        if column["name"].lower() in reserved:
            return f"{column['name']} is a word of SQL and cannot name a column of a table: rename it."
    return None


def existing(con, names: list[str]) -> dict[str, list[str]]:
    """The tables of these names in the lakehouse, each name's in the order in which a run looks them up."""
    rows = con.execute(
        "SELECT lower(schema_name), lower(table_name) FROM duckdb_tables() "
        "WHERE database_name = ? AND lower(table_name) IN (SELECT unnest(?::varchar[]))",
        [model_sql.CATALOG, names],
    ).fetchall()
    return {name: [f"{s}.{name}" for s in model_sql.SCHEMAS if (s, name) in rows] for name in names}


def try_query(con, request: dict, text: model_sql.Text, tables: model_sql.Tables) -> dict[str, object]:
    """The rows of a query, what to know about its tables, and how it would be
    saved. The query runs also when the editor cannot follow it."""
    sql, warnings = text.plain, []
    model = {"depends_on": [], "problem": "The editor could not find out how to save this SQL."}
    try:
        traced = model_sql.trace(con, sql, tables, request["schema"], request["own"], request["refused"])
        model = {"depends_on": traced.depends_on, "problem": traced.problem}
        sql = model_sql.as_declared(sql, traced.names, tables)
        short = sorted({name.path[0] for name in traced.names if len(name.path) == 1})
        there = existing(con, short) if short else {}
        # First the tables that exist, of which DuckDB reads the first; then the ones that are only declared.
        warnings = model_sql.warnings(
            text, traced.names, tables, lambda name: list(dict.fromkeys(there[name] + tables.named(name)))
        )
    except Exception as error:  # noqa: BLE001 - see above
        print(f"a query that the editor cannot follow: {type(error).__name__}", file=sys.stderr)
    result = run(con, sql, request["limit"])
    model["problem"] = model["problem"] or reserved_name(con, result["columns"])
    return {**result, "compiled_sql": sql, "warnings": warnings, "model": {"schema": request["schema"], **model}}


def try_model(con, request: dict, text: model_sql.Text, tables: model_sql.Tables) -> dict[str, object]:
    """The rows of a query that is about to be saved, and its dbt model."""
    import duckdb

    traced = model_sql.trace(con, text.plain, tables, request["schema"], request["own"], request["refused"])
    if traced.problem:
        raise model_sql.Invalid(traced.problem)
    result = run(con, traced.compiled, request["limit"])
    if problem := reserved_name(con, result["columns"]):
        raise model_sql.Invalid(problem)
    try:
        table = describe(con, request["own"])
    except duckdb.CatalogException:
        table = None  # not built yet
    chosen = {name.path[0]: [table] for name, table in traced.found if len(name.path) == 1}
    return {
        **result,
        "compiled_sql": traced.compiled,
        "warnings": model_sql.warnings(text, traced.names, tables, chosen.__getitem__),
        "model": traced.model,
        "depends_on": traced.depends_on,
        "table": table,
    }


def describe(con, table: str) -> list[dict[str, str]]:
    schema, _, name = table.partition(".")
    return columns(con.execute(f'SELECT * FROM {model_sql.CATALOG}."{schema}"."{name}" LIMIT 0').description)


def describe_all(con, tables: list[str]) -> dict[str, object]:
    """The columns of those of the tables that exist."""
    there = {f"{s}.{n}" for s, n in con.execute("SELECT schema_name, table_name FROM duckdb_tables()").fetchall()}
    wanted = [table for table in tables if table in there]
    with ThreadPoolExecutor(DESCRIBE_THREADS_COUNT) as pool:
        return dict(zip(wanted, pool.map(lambda table: describe(con.cursor(), table), wanted), strict=True))


def answer(request: dict) -> dict[str, object]:
    import duckdb

    con = connect()
    try:
        if "describe" in request:
            return describe_all(con, request["describe"])
        text, tables = model_sql.Text(**request["text"]), model_sql.Tables(**request["tables"])
        check(text.plain)
        return (try_model if request["save"] else try_query)(con, request, text, tables)
    except (duckdb.Error, model_sql.Invalid) as error:
        return {"error": str(error)}


if __name__ == "__main__":
    sys.setrecursionlimit(RECURSION_LIMIT)
    print(json.dumps(answer(json.load(sys.stdin))))
