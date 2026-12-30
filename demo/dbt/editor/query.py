"""Run one SELECT of the model editor in a closed DuckDB session.

    query.py < {"sql": ..., "limit": N, "model": null or {"name", "tables", "refused"}}   (JSON on stdin)

A child process of server.py, so that a query that takes too long or too much
memory ends with its process. The session is the sandbox of
spikes/w4-duckdb-sandbox (threat model TM-D1): the catalog principal mg_reader,
which Polaris lets change nothing, and the storage user that may only read
the bucket warehouse (TM-E6); external access and local files off;
extensions only from the image's checked files; configuration locked. The text
must be exactly one SELECT (DESCRIBE, SUMMARIZE and SHOW count as one), and
runs as a subquery, so COPY, ATTACH or a second statement cannot reach the
session. Tables may be named without their namespace or catalog.

With "model", the SQL is about to be saved under that name: model_sql.trace()
decides what it may read, and the SQL that dbt will make of it is what runs.

Prints one JSON object: {"columns": [{"name", "type"}], "rows", "truncated"},
with "model" also {"compiled_sql", "model", "depends_on", "table": the columns
of the stored table or null}; or {"error": text}.
"""

from __future__ import annotations

import datetime
import decimal
import json
import sys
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
    con.execute(
        f"ATTACH '{CATALOG}' AS lake (TYPE iceberg, SECRET polaris, ENDPOINT '{polaris}', ACCESS_DELEGATION_MODE 'none')"
    )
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


def run(con, sql: str, limit: int) -> dict[str, object]:
    """The rows of one SELECT."""
    import duckdb

    statements = duckdb.extract_statements(sql)
    if len(statements) != 1:
        raise model_sql.Invalid("Write one SELECT statement.")
    if statements[0].type != duckdb.StatementType.SELECT:
        raise model_sql.Invalid(
            "The editor only reads: write one SELECT statement. A table is made by saving a model, and the pipeline "
            "fills it."
        )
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
    return {"columns": described, "rows": rows, "truncated": False}


def try_model(con, sql: str, limit: int, model: dict) -> dict[str, object]:
    """The rows of a query that is about to be saved, and its dbt model."""
    import duckdb

    traced = model_sql.trace(con, sql, model["tables"], model["refused"])
    try:
        result = run(con, traced.compiled, limit)
    except duckdb.CatalogException as error:
        raise model_sql.Invalid(f"{error}\nThe table of a model exists after the model's first run.") from None
    reserved = {word for (word,) in con.execute(model_sql.RESERVED).fetchall()}
    for column in result["columns"]:
        if column["name"].lower() in reserved:
            raise model_sql.Invalid(
                f"{column['name']} is a word of SQL and cannot name a column of a table: rename it."
            )
    try:
        table = columns(con.execute(f'SELECT * FROM lake.gold."{model["name"]}" LIMIT 0').description)
    except duckdb.CatalogException:
        table = None  # not built yet
    return {
        **result,
        "compiled_sql": traced.compiled,
        "model": traced.model,
        "depends_on": traced.depends_on,
        "table": table,
    }


def answer(request: dict) -> dict[str, object]:
    import duckdb

    con = connect()
    try:
        if request["model"]:
            return try_model(con, request["sql"], request["limit"], request["model"])
        return run(con, request["sql"], request["limit"])
    except (duckdb.Error, model_sql.Invalid) as error:
        return {"error": str(error)}


if __name__ == "__main__":
    sys.setrecursionlimit(RECURSION_LIMIT)
    print(json.dumps(answer(json.load(sys.stdin))))
