"""The SQL editor's server: runs the SQL that people write in the web UI and
saves it as dbt models (ADR-0024). The Control Plane is its only client (docs/architecture/interfaces.md,
IF-EDITOR); it listens on the internal networks only and publishes no port.

    GET    /health
    GET    /models            the Gold models: the project's and the user's
    POST   /query             {"sql"} -> columns, rows; any SELECT
    PUT    /models/NAME       {"sql"} -> runs it as a query, then saves
    DELETE /models/NAME       removes the definition; the table stays

A person writes ordinary SQL: a SELECT, or to save it also create table NAME
as SELECT. model_sql.py makes the dbt model from DuckDB's own reading of the
statement, so the SQL that the pipeline runs is the SQL that was checked here,
and nothing a person wrote is a template to dbt. saved_models.py keeps both
texts. dbt compiles with a profile that has no secret and whose DuckDB is
locked; query.py runs every SQL as the reader principal, so none of it can
write. This container never holds the writer's secret.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import model_sql
import saved_models
from saved_models import BUILD, MODELS, PREVIOUS, PROJECT, SITE

# Measured on the demo on 2026-12-30: 0.5 s with its start.
QUERY_TIMEOUT_SECONDS = 8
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


class Refused(Exception):
    """The request cannot be done; the text says what to change."""

    def __init__(self, status: HTTPStatus, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


def invalid(detail: str) -> Refused:
    return Refused(HTTPStatus.UNPROCESSABLE_ENTITY, "invalid_sql", detail)


def check_text(sql: str) -> None:
    if len(sql.encode()) > SQL_MAX_BYTES:
        raise invalid(f"The SQL has more than {SQL_MAX_BYTES} bytes.")
    if not sql.strip():
        raise invalid("The SQL is empty.")
    if "\0" in sql:
        raise invalid("The SQL contains a null character.")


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
    and how its table is refreshed: emptied and filled again in one
    transaction (macros/saved_models.sql), because the writer principal may
    not drop a table (ADR-0013, decision 2)."""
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
            "incremental_strategy": "mg_refill",
            "pre_hook": "{{ mg_saved_model_setup() }}",
        },
        "columns": declared,
    }
    return json.dumps({"version": PROPERTIES_VERSION, "models": [model]}, indent=JSON_INDENT) + "\n"


def query(sql: str, model: dict[str, object] | None = None) -> dict[str, object]:
    env = {"PATH": os.environ.get("PATH", ""), "HOME": "/tmp", "PYTHONPATH": SITE, "PYTHONDONTWRITEBYTECODE": "1"}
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


def plain(sql: str, tables: dict[str, list[str]]) -> str:
    check_text(sql)
    try:
        return model_sql.resolve(sql, tables)
    except model_sql.Invalid as error:
        raise invalid(str(error)) from None


def tables() -> dict[str, list[str]]:
    """Every table that a query may name by a template, saved models included."""
    known = saved_models.project_tables()
    return {**known, "gold": sorted({*known["gold"], *saved_models.names()})}


def run(sql: str) -> dict[str, object]:
    started = time.monotonic()
    text = plain(sql, tables())
    if table := model_sql.created_table(text):
        name = table.replace('"', "").rpartition(".")[2].strip()
        raise invalid(
            f'Run only reads. To make the table {table}, use "Save as model" with the name {name}: '
            "the pipeline then builds it and keeps it up to date."
        )
    result = query(text)
    return {**result, "compiled_sql": text, "elapsed_ms": elapsed(started)}


def elapsed(started: float) -> int:
    return round((time.monotonic() - started) * MILLISECONDS)


# The end of a failed query process's error output that goes to the log.
CHILD_LOG_CHARS = 2000
MILLISECONDS = 1000


def replace(path: Path, text: str) -> None:
    path.parent.mkdir(exist_ok=True)
    new = path.with_name(f".{path.name}.new")
    new.write_text(text, encoding="utf-8")
    new.replace(path)


def models() -> dict[str, object]:
    listed: list[dict[str, object]] = [
        {
            "name": path.stem,
            "custom": False,
            "sql": CONFIG.sub("", path.read_text(encoding="utf-8")),
            "depends_on": None,
            "problem": None,
        }
        for path in sorted((PROJECT / "models" / "gold").glob("*.sql"))
    ]
    project = saved_models.project_tables()
    left_out = problems.get()
    listed += [
        {
            "name": name,
            "custom": True,
            "sql": (MODELS / f"{name}.sql").read_text(encoding="utf-8"),
            "depends_on": saved_models.depends_on(name, project),
            "problem": left_out.get(name),
        }
        for name in saved_models.names()
    ]
    return {"models": listed}


class Problems:
    """saved_models.problems(), asked again only after a change."""

    known: dict[str, str] | None = None

    def get(self) -> dict[str, str]:
        if self.known is None:
            self.known = saved_models.problems(saved_models.project_tables())
        return self.known

    def forget(self) -> None:
        self.known = None


problems = Problems()


def model_name(text: str) -> str:
    if not NAME.fullmatch(text):
        raise invalid("A model's name starts with a lower-case letter and has only lower-case letters, digits and _.")
    if (PROJECT / "models/gold" / f"{text}.sql").is_file() or (PROJECT / "models/silver" / f"{text}.sql").is_file():
        raise Refused(
            HTTPStatus.CONFLICT, "model_name_taken", f"{text} is a model of the project: save under another name."
        )
    return text


def readers(name: str, uses: dict[str, list[str]]) -> dict[str, str]:
    """The saved models that read `name`, directly or not -> the table through which."""
    found: dict[str, str] = {}
    todo = [name]
    while todo:
        table = f"gold.{todo.pop()}"
        for reader in uses:
            if table in uses[reader] and reader not in found:
                found[reader] = table
                todo.append(reader)
    return found


def save(name: str, sql: str) -> dict[str, object]:
    started = time.monotonic()
    known = tables()
    project = saved_models.project_tables()
    uses = {other: saved_models.depends_on(other, project) for other in saved_models.names()}
    # What this model may not read, with the reason.
    refused = {f"gold.{other}": f"gold.{other} is not built: {why}" for other, why in problems.get().items()}
    for other, through in readers(name, uses).items():
        refused[f"gold.{other}"] = (
            f"gold.{other} itself reads {through}, so this would be a circle: neither table could be built first."
        )
    refused[f"gold.{name}"] = f"gold.{name} is the model itself, which cannot read its own table."
    known["gold"] = sorted({*known["gold"], name})
    try:
        select = model_sql.select_of(plain(sql, known), name)
    except model_sql.Invalid as error:
        raise invalid(str(error)) from None
    result = query(select, {"name": name, "tables": known, "refused": refused})
    model, compiled = str(result.pop("model")), str(result.pop("compiled_sql"))
    yaml = properties(name, result["columns"], result.pop("table"))
    # Only the saved models it reads: another one cannot stand in the way.
    needs: list[str] = []
    todo = list(result["depends_on"])
    while todo:
        needed = todo.pop().partition(".")[2]
        if needed in uses and needed not in needs:
            needs.append(needed)
            todo += uses[needed]
    with tempfile.TemporaryDirectory(prefix="edit-") as directory:
        custom = saved_models.copy_project(Path(directory), needs)
        (custom / f"{name}.sql").write_text(model, encoding="utf-8")
        (custom / f"{name}.yml").write_text(yaml, encoding="utf-8")
        try:
            saved_models.dbt(Path(directory), "compile", "--select", name)
        except saved_models.DbtError as error:
            raise invalid(str(error)) from None
        output = Path(directory) / "target/compiled/mg_retail/models/custom" / f"{name}.sql"
        if output.read_text(encoding="utf-8").strip() != compiled.strip():
            raise Refused(HTTPStatus.BAD_GATEWAY, "query_failed", "dbt made another SQL of this model than the editor.")
    written = MODELS / f"{name}.sql"
    if written.is_file() and (before := written.read_text(encoding="utf-8")) != sql:
        replace(PREVIOUS / f"{name}.sql", before)
    # The YAML first: alone it is only a warning to dbt, while a model without
    # it would be built with other settings.
    replace(BUILD / f"{name}.yml", yaml)
    replace(BUILD / f"{name}.sql", model)
    replace(written, sql)
    problems.forget()
    return {"name": name, **result, "compiled_sql": compiled, "elapsed_ms": elapsed(started)}


def delete(name: str) -> dict[str, object]:
    if name not in saved_models.names():
        raise Refused(HTTPStatus.NOT_FOUND, "model_not_found", f"No model of yours is named {name}.")
    project = saved_models.project_tables()
    users = [o for o in saved_models.names() if f"gold.{name}" in saved_models.depends_on(o, project)]
    if users:
        raise Refused(
            HTTPStatus.CONFLICT,
            "model_in_use",
            f"{name} is read by {', '.join(users)}: delete or change {'it' if len(users) == 1 else 'them'} first.",
        )
    for path in (MODELS / f"{name}.sql", BUILD / f"{name}.sql", BUILD / f"{name}.yml", PREVIOUS / f"{name}.sql"):
        path.unlink(missing_ok=True)
    problems.forget()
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
            json.dumps(body, ensure_ascii=False).encode()  # half a character cannot be stored
        except ValueError:
            body = None
        if not isinstance(body, dict) or set(body) != {"sql"} or not isinstance(body["sql"], str):
            raise Refused(HTTPStatus.BAD_REQUEST, "invalid_body", 'The body is {"sql": text}.')
        return re.sub("\r\n?", "\n", body["sql"])  # as the files are read back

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
