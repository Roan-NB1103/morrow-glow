"""Run one SELECT of the model editor in a closed DuckDB session.

    query.py < {"sql": ..., "limit": N, "model": null or {"name", "uses"}}   (JSON on stdin)

A child process of server.py, so that a query that takes too long or too much
memory ends with its process. The session is the sandbox of
spikes/w4-duckdb-sandbox (threat model TM-D1): the catalog principal mg_reader,
which Polaris lets change nothing, and the storage user that may only read
the bucket warehouse (TM-E6); external access and local files off;
extensions only from the image's checked files; configuration locked. The text
must be exactly one SELECT (DESCRIBE, SUMMARIZE and SHOW count as one), and
runs as a subquery, so COPY, ATTACH or a second statement cannot reach the
session. Tables may be named without their namespace or catalog.

With "model", the SQL is about to be saved under that name: a table that is
not in "uses" (the names its ref() and source() templates give) is an error.

Prints one JSON object: {"columns": [{"name", "type"}], "rows", "truncated",
"table": the columns of the stored table or null}, or {"error": text}.
"""

from __future__ import annotations

import datetime
import decimal
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import render_config  # noqa: E402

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


def direct_table(con, sql: str, uses: list[str]) -> str | None:
    """What to write instead of a table that the SQL names itself: dbt would
    not know that the model depends on it, and could build it too late."""
    for table in sorted(con.get_table_names(sql, qualified=True)):
        table = table.partition(" AS ")[0]  # DuckDB adds the alias
        *namespace, name = table.replace('"', "").split(".")
        if name not in uses:
            bronze = namespace[-1:] == ["bronze"] or name.startswith("raw_")
            template = f"source('bronze', '{name}')" if bronze else f"ref('{name}')"
            return (
                f"This SQL names the table {table} itself. In a saved model, write {{{{ {template} }}}} instead, "
                "so that the pipeline knows what the model needs and builds it first."
            )
    return None


def run(con, sql: str, limit: int, model: dict | None = None) -> dict[str, object]:
    import duckdb

    try:
        statements = duckdb.extract_statements(sql)
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            return {"error": "The SQL is exactly one SELECT statement: this session only reads."}
        if model and (problem := direct_table(con, sql, model["uses"])):
            return {"error": problem}
        result = con.execute(f"SELECT * FROM (\n{statements[0].query.rstrip().rstrip(';')}\n) LIMIT {limit + 1}")
        described = columns(result.description)
        rows: list[list[object]] = []
        size = 0
        truncated = False
        for row in iter(result.fetchone, None):
            cells = [cell(v) for v in row]
            size += len(json.dumps(cells))
            if len(rows) == limit or size > ROWS_MAX_BYTES:
                truncated = True
                break
            rows.append(cells)
    except duckdb.Error as error:
        return {"error": str(error)}
    stored = None
    if model:
        try:
            stored = columns(con.execute(f'SELECT * FROM lake.gold."{model['name']}" LIMIT 0').description)
        except duckdb.CatalogException:
            pass  # not built yet
    return {"columns": described, "rows": rows, "truncated": truncated, "table": stored}


if __name__ == "__main__":
    request = json.load(sys.stdin)
    print(json.dumps(run(connect(), request["sql"], request["limit"], request["model"])))
