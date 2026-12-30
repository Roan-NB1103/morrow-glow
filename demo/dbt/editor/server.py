"""The SQL editor's server: runs the SQL that people write in the web UI and
saves it as dbt models (ADR-0024). The Control Plane is its only client (docs/architecture/interfaces.md,
IF-EDITOR); it listens on the internal networks only and publishes no port.

    GET    /health
    GET    /models            the Gold models: the project's and the user's
    POST   /query             {"sql"} -> columns, rows; any SELECT, with or
                              without the templates below
    PUT    /models/NAME       {"sql"} -> runs it as a query, then saves
    DELETE /models/NAME       removes the definition; the table stays

A saved model is one SELECT whose only templates are ref(), source() and
local_date() with plain text arguments. So the SQL that the pipeline runs is
the SQL that was checked here, and nothing in it can run while dbt compiles.
dbt compiles with a profile that has no secret and whose DuckDB is locked;
query.py runs every SQL as the reader principal, so none of it can write. This container never holds
the writer's secret.

The user's models are NAME.sql and NAME.yml in MODELS (the volume
user-models), which the code location sees as models/custom.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
MODELS = Path(os.environ.get("MG_USER_MODELS_DIR") or "/var/lib/mg-user-models")
# The packages of the pipeline image (dbt, DuckDB).
SITE = "/opt/morrow-glow/site"
DBT = [sys.executable, "-s", "-c", 'import sys; sys.argv[0] = "dbt"; from dbt.cli.main import cli; cli()']
# Together below the Control Plane's 15 s for one exchange (http1::TIMEOUT).
# Measured on the demo on 2026-12-30: dbt 0.6 s, a query with its start 0.5 s.
DBT_TIMEOUT_SECONDS = 5
QUERY_TIMEOUT_SECONDS = 8
DRAFT = "mg_query_draft"
JSON_INDENT = 2
# The version of dbt's properties files, the only one there is.
PROPERTIES_VERSION = 2


def shared(key: str) -> int:
    """A whole-number value of config/defaults.env (ADR-0022)."""
    for parent in PROJECT.parents:
        path = parent / "config" / "defaults.env"
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                name, sep, value = line.partition("=")
                if sep and name == key:
                    return int(value)
            raise LookupError(f"{path}: no {key}")
    raise FileNotFoundError(f"no config/defaults.env above {__file__}")


PORT = shared("MG_MODEL_EDITOR_CONTAINER_PORT")
SQL_MAX_BYTES = shared("MG_MODEL_SQL_MAX_BYTES")
PREVIEW_ROWS = shared("MG_MODEL_PREVIEW_MAX_COUNT")
NAME = re.compile(rf"[a-z][a-z0-9_]{{0,{shared('MG_MODEL_NAME_MAX_CHARS') - 1}}}")
COLUMN = re.compile(r"[a-z_][a-z0-9_]*")
# JSON around the SQL: every character may become an escape of six (\u0000).
BODY_MAX_BYTES = 6 * SQL_MAX_BYTES + 1024  # and the field's name
# {{ ref('x') }}, {{ source('a', 'b') }}, {{ local_date('ts', 'tz') }}.
TEXT = r"(?:'[^'\\{}]*'|\"[^\"\\{}]*\")"
TEMPLATE = re.compile(rf"\{{\{{-?\s*(?:ref|source|local_date)\(\s*{TEXT}(?:\s*,\s*{TEXT})?\s*\)\s*-?\}}\}}")
USES = re.compile(r"\{\{-?\s*(?:ref|source)\(.*?(?:'([^']*)'|\"([^\"]*)\")\s*\)")
MARKS = re.compile(r"\{\{|\{%|\{#|#\}|%\}|\}\}")
COMMENT = re.compile(r"\{#.*?#\}", re.DOTALL)
CONFIG = re.compile(r"\{\{\s*config\(.*?\)\s*\}\}\n*", re.DOTALL)
# DuckDB's type names -> the declared types that dbt writes to Iceberg.
STORABLE = {
    "BOOLEAN": "boolean",
    "INTEGER": "integer",
    "BIGINT": "bigint",
    "FLOAT": "float",
    "DOUBLE": "double",
    "DATE": "date",
    "TIMESTAMP": "timestamp",
    "TIMESTAMP WITH TIME ZONE": "timestamptz",
    "VARCHAR": "varchar",
}
# No secret and a DuckDB that can reach nothing: a compile that asks the
# database anything fails.
PROFILE = """mg_retail:
  target: playground
  outputs:
    playground:
      type: duckdb
      path: ":memory:"
      threads: 1
      settings:
        enable_external_access: false
        lock_configuration: true
"""


class Refused(Exception):
    """The request cannot be done; the text says what to change."""

    def __init__(self, status: HTTPStatus, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


def invalid(detail: str) -> Refused:
    return Refused(HTTPStatus.UNPROCESSABLE_ENTITY, "model_invalid", detail)


def check_text(sql: str) -> None:
    if len(sql.encode()) > SQL_MAX_BYTES:
        raise invalid(f"The SQL has more than {SQL_MAX_BYTES} bytes.")
    if not sql.strip():
        raise invalid("The SQL is empty.")
    if "\0" in sql:
        raise invalid("The SQL contains a null character.")


def check_templates(sql: str) -> None:
    rest = TEMPLATE.sub("", COMMENT.sub("", sql))
    if found := MARKS.search(rest):
        line = rest[: found.start()].count("\n") + 1
        raise invalid(
            f"Line {line}: the editor accepts only the templates ref('model'), source('bronze', 'table') and "
            "local_date('timestamp', 'time zone'), each with plain text arguments."
        )


def stored_type(column: dict[str, str]) -> str:
    kind = column["type"]
    if kind in STORABLE:
        return STORABLE[kind]
    if re.fullmatch(r"DECIMAL\(\d+,\d+\)", kind):
        return kind.lower()
    raise invalid(
        f"Column {column['name']} has the type {kind}, which an Iceberg table cannot hold here. "
        f"Convert it, for example: cast(... as bigint) as {column['name']}."
    )


def properties(name: str, columns: list[dict[str, str]], table: list[dict[str, str]] | None) -> str:
    """The model's YAML (written as JSON, which is YAML): its columns and types,
    and how its table is refreshed: emptied and filled again on every run,
    because the writer principal may not drop a table (ADR-0013, decision 2)."""
    seen: set[str] = set()
    for column in columns:
        if not COLUMN.fullmatch(column["name"]):
            raise invalid(
                f"Column {column['name']!r} needs a name of lower-case letters, digits and _: add `as name` to it."
            )
        if column["name"] in seen:
            raise invalid(f"Two columns are named {column['name']}.")
        seen.add(column["name"])
    declared = [{"name": c["name"], "data_type": stored_type(c)} for c in columns]
    new = {c["name"]: c["type"] for c in columns}
    for old in table or []:
        if new.get(old["name"]) != old["type"]:
            now = new.get(old["name"], "missing")
            raise invalid(
                f"The table {name} already has the column {old['name']} with the type {old['type']}; here it is {now}. "
                "A built table can only gain columns: keep this one, or save under another name."
            )
    model = {
        "name": name,
        "config": {
            "schema": "gold",
            "incremental_strategy": "append",
            "pre_hook": "{% if is_incremental() %}delete from {{ this }}{% endif %}",
        },
        "columns": declared,
    }
    return json.dumps({"version": PROPERTIES_VERSION, "models": [model]}, indent=JSON_INDENT) + "\n"


def project_models() -> set[str]:
    return {path.stem for path in (PROJECT / "models").rglob("*.sql")}


def user_models() -> dict[str, Path]:
    return {path.stem: path for path in sorted(MODELS.glob("*.sql"))}


def copy_project(target: Path) -> Path:
    """The dbt project with the user's models; its models/custom directory."""
    for part in ("macros", "models", "data-tests"):
        shutil.copytree(PROJECT / part, target / part)
    for part in ("dbt_project.yml", "catalogs.yml"):
        shutil.copy(PROJECT / part, target / part)
    (target / "profiles.yml").write_text(PROFILE, encoding="utf-8")
    custom = target / "models" / "custom"
    custom.mkdir()
    for path in [*MODELS.glob("*.sql"), *MODELS.glob("*.yml")]:
        shutil.copy(path, custom / path.name)
    return custom


def dbt(project: Path, *args: str) -> None:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(project),
        "PYTHONPATH": SITE,
        "PYTHONDONTWRITEBYTECODE": "1",
        "DBT_PROFILES_DIR": str(project),
        "DO_NOT_TRACK": "1",
        "DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS": "false",
    }
    try:
        done = subprocess.run(
            [*DBT, *args], cwd=project, env=env, capture_output=True, text=True, timeout=DBT_TIMEOUT_SECONDS, check=False
        )
    except subprocess.TimeoutExpired:
        raise invalid(f"dbt did not finish within {DBT_TIMEOUT_SECONDS} s.") from None
    if done.returncode != 0:
        raise invalid(dbt_errors(done.stdout + done.stderr))


def dbt_errors(output: str) -> str:
    """The errors of dbt's output, without its headings and summary."""
    _, found, errors = output.partition("Errors and Warnings")
    lines = (errors if found else output).splitlines()
    kept = []
    for line in lines[1:] if found else lines:
        if line.startswith("===="):
            break
        kept.append(re.sub(r"^\[error\] (?:\[[^\]]*\]: )?", "", line))
    return "\n".join(kept).strip() or "dbt could not read the model."


def compile_sql(project: Path, custom: Path, name: str, sql: str) -> str:
    check_templates(sql)
    # Without an earlier version's YAML: its columns may differ.
    (custom / f"{name}.yml").unlink(missing_ok=True)
    (custom / f"{name}.sql").write_text(sql, encoding="utf-8")
    dbt(project, "compile", "--select", name)
    return (project / "target/compiled/mg_retail/models/custom" / f"{name}.sql").read_text(encoding="utf-8")


def query(sql: str, home: str, model: dict[str, object] | None) -> dict[str, object]:
    env = {"PATH": os.environ.get("PATH", ""), "HOME": home, "PYTHONPATH": SITE, "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        done = subprocess.run(
            [sys.executable, "-s", str(Path(__file__).with_name("query.py"))],
            input=json.dumps({"sql": sql, "limit": PREVIEW_ROWS, "model": model}),
            env=env,
            capture_output=True,
            text=True,
            timeout=QUERY_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise invalid(f"The query did not finish within {QUERY_TIMEOUT_SECONDS} s.") from None
    if done.returncode != 0:
        # Its text could name a credential: into this log, not the answer.
        print(done.stderr[-CHILD_LOG_CHARS:], file=sys.stderr, flush=True)
        raise Refused(HTTPStatus.BAD_GATEWAY, "query_failed", "The query process failed; see the editor's log.")
    result = json.loads(done.stdout)
    if "error" in result:
        raise invalid(str(result["error"]))
    return result


def run(sql: str) -> dict[str, object]:
    """A query: as it is, or compiled by dbt when it has templates."""
    check_text(sql)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="edit-") as directory:
        compiled = sql
        if MARKS.search(sql):
            compiled = compile_sql(Path(directory), copy_project(Path(directory)), DRAFT, sql)
        result = query(compiled, directory, None)
    result.pop("table")
    return {**result, "compiled_sql": compiled, "elapsed_ms": elapsed(started)}


def elapsed(started: float) -> int:
    return round((time.monotonic() - started) * MILLISECONDS)


# The end of a failed query process's error output that goes to the log.
CHILD_LOG_CHARS = 2000
MILLISECONDS = 1000


def replace(path: Path, text: str) -> None:
    new = path.with_name(f".{path.name}.new")
    new.write_text(text, encoding="utf-8")
    new.replace(path)


def models() -> dict[str, object]:
    listed = [
        {"name": path.stem, "custom": False, "sql": CONFIG.sub("", path.read_text(encoding="utf-8"))}
        for path in sorted((PROJECT / "models" / "gold").glob("*.sql"))
    ]
    listed += [
        {"name": name, "custom": True, "sql": path.read_text(encoding="utf-8")} for name, path in user_models().items()
    ]
    return {"models": listed}


def model_name(text: str) -> str:
    if not NAME.fullmatch(text) or text == DRAFT:
        raise invalid("A model's name starts with a lower-case letter and has only lower-case letters, digits and _.")
    if text in project_models():
        raise Refused(
            HTTPStatus.CONFLICT, "model_name_taken", f"{text} is a model of the project: save under another name."
        )
    return text


def save(name: str, sql: str) -> dict[str, object]:
    check_text(sql)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="edit-") as directory:
        project = Path(directory)
        custom = copy_project(project)
        compiled = compile_sql(project, custom, name, sql)
        uses = [single or double for single, double in USES.findall(COMMENT.sub("", sql))]
        result = query(compiled, directory, {"name": name, "uses": uses})
        yaml = properties(name, result["columns"], result.pop("table"))
        (custom / f"{name}.yml").write_text(yaml, encoding="utf-8")
        dbt(project, "parse")  # the whole project, as Dagster will read it
    # The YAML first: alone it is only a warning to dbt, while a model without
    # it would be built with other settings.
    replace(MODELS / f"{name}.yml", yaml)
    replace(MODELS / f"{name}.sql", sql)
    return {"name": name, **result, "compiled_sql": compiled, "elapsed_ms": elapsed(started)}


def delete(name: str) -> dict[str, object]:
    if name not in user_models():
        raise Refused(HTTPStatus.NOT_FOUND, "model_not_found", f"No model of yours is named {name}.")
    with tempfile.TemporaryDirectory(prefix="edit-") as directory:
        custom = copy_project(Path(directory))
        (custom / f"{name}.sql").unlink()
        (custom / f"{name}.yml").unlink(missing_ok=True)
        dbt(Path(directory), "parse")  # fails when another model still uses it
    (MODELS / f"{name}.sql").unlink()
    (MODELS / f"{name}.yml").unlink(missing_ok=True)
    return {"name": name}


class Handler(BaseHTTPRequestHandler):
    # One at a time: each takes a few hundred MiB, and saves must not mix.
    lock = threading.Lock()
    timeout = QUERY_TIMEOUT_SECONDS

    def answer(self, status: HTTPStatus, body: dict[str, object]) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def sql(self) -> str:
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or int(length) > BODY_MAX_BYTES:
            raise Refused(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "payload_too_large", "The body is too large.")
        try:
            body = json.loads(self.rfile.read(int(length)))
        except ValueError:
            body = None
        if not isinstance(body, dict) or set(body) != {"sql"} or not isinstance(body["sql"], str):
            raise Refused(HTTPStatus.BAD_REQUEST, "invalid_body", 'The body is {"sql": text}.')
        return body["sql"]

    def handle_request(self) -> dict[str, object]:
        method, path = self.command, self.path
        if (method, path) == ("GET", "/health"):
            return {"status": "ok"}
        name = path.removeprefix("/models/") if path.startswith("/models/") else None
        sql = self.sql() if method in ("POST", "PUT") else ""
        with self.lock:
            if (method, path) == ("GET", "/models"):
                return models()
            if (method, path) == ("POST", "/query"):
                return run(sql)
            if method == "PUT" and name:
                return save(model_name(name), sql)
            if method == "DELETE" and name:
                return delete(name)
        raise Refused(HTTPStatus.NOT_FOUND, "not_found", "No resource at this path.")

    def do_GET(self) -> None:
        try:
            self.answer(HTTPStatus.OK, self.handle_request())
        except Refused as refused:
            self.answer(refused.status, {"code": refused.code, "detail": refused.detail})

    do_POST = do_PUT = do_DELETE = do_GET

    def log_message(self, format: str, *args: object) -> None:
        if self.path != "/health":
            super().log_message(format, *args)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
