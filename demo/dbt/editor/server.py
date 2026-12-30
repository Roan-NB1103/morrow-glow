"""The SQL editor's server: runs the SQL that people write in the web UI and
saves it as dbt models (ADR-0024). The Control Plane is its only client (docs/architecture/interfaces.md,
IF-EDITOR); it listens on the internal networks only and publishes no port.

    GET    /health
    GET    /tables                every declared table with its columns
    GET    /models                the Silver and Gold models: the project's and the user's
    POST   /query                 {"sql"} -> columns, rows, warnings, how it would be saved
    PUT    /models/SCHEMA/NAME    {"sql"} -> runs it as a query, then saves
    DELETE /models/SCHEMA/NAME    removes the definition; the table stays

A person writes ordinary SQL: a SELECT, or create table NAME as SELECT, whose
SELECT is what runs here. model_sql.py makes the dbt model from DuckDB's own reading of the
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
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import model_sql
import saved_models
from saved_models import PREVIOUS, PROJECT, SITE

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


def properties(name: str, schema: str, columns: list[dict[str, str]], table: list[dict[str, str]] | None) -> str:
    """The model's YAML (written as JSON, which is YAML): its columns and types,
    and how its table is refreshed: emptied and filled again in one
    transaction (macros/saved_models.sql), because the writer principal may
    not drop a table (ADR-0013, decision 2)."""
    seen: set[str] = set()
    for column in columns:
        if not COLUMN.fullmatch(column["name"]):
            raise invalid(f"Column {column['name']!r} needs a name of lower-case letters, digits and _: add `as name` to it.")
        if column["name"] in seen:
            raise invalid(f"Two columns are named {column['name']}.")
        seen.add(column["name"])
    declared = [{"name": c["name"], "data_type": stored_type(c)} for c in columns]
    new = {c["name"]: c["type"] for c in columns}
    for old in table or []:
        if new.get(old["name"]) != old["type"]:
            now = new.get(old["name"], "missing")
            raise invalid(
                f"The table {schema}.{name} already has the column {old['name']} with the type {old['type']}; here it is "
                f"{now}. A built table can only gain columns: keep this one, or save under another name."
            )
    model = {
        "name": model_sql.dbt_name(f"{schema}.{name}"),
        "config": {
            "alias": name,
            "schema": schema,
            "incremental_strategy": "mg_refill",
            "pre_hook": ["{{ mg_saved_model_setup() }}", "{{ mg_saved_model_memory() }}"],
            "post_hook": "{{ mg_memory_limit_back() }}",
        },
        "columns": declared,
    }
    return json.dumps({"version": PROPERTIES_VERSION, "models": [model]}, indent=JSON_INDENT) + "\n"


def query(request: dict[str, object]) -> dict[str, object]:
    """One call of query.py."""
    env = {"PATH": os.environ.get("PATH", ""), "HOME": "/tmp", "PYTHONPATH": SITE, "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        done = subprocess.run(
            [sys.executable, "-s", str(Path(__file__).with_name("query.py"))],
            input=json.dumps(request),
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
    if done.stderr:
        print(done.stderr[-CHILD_LOG_CHARS:], file=sys.stderr, flush=True)
    return result


class ProjectReads:
    """What dbt says about the project's own models, which never change while
    this process runs. Asked before the first request; without an answer the
    editor works, but proposes no Silver table for a Bronze one."""

    reads: dict[str, list[str]] = {}
    silver_of: dict[str, str] = {}

    def load(self) -> None:
        for _ in range(PROJECT_ATTEMPTS_COUNT):
            try:
                self.reads, self.silver_of = saved_models.project_reads()
                return
            except saved_models.DbtError as error:
                print(f"the dbt project could not be read: {error}", file=sys.stderr, flush=True)


# At start-up the machine may be busy; the health check allows 20 s.
PROJECT_ATTEMPTS_COUNT = 3
project_reads = ProjectReads()


def tables() -> model_sql.Tables:
    return model_sql.Tables(saved_models.project_tables(), saved_models.saved(), project_reads.silver_of)


def prepare(sql: str, known: model_sql.Tables) -> tuple[model_sql.Text, list[str] | None]:
    """The query in the SQL, and the name of the table that it creates."""
    check_text(sql)
    try:
        return model_sql.split(model_sql.resolve(sql, known))
    except model_sql.Invalid as error:
        raise invalid(str(error)) from None


def run(sql: str) -> dict[str, object]:
    started = time.monotonic()
    known = tables()
    text, created = prepare(sql, known)
    problem = own = None
    schema = "gold"
    try:
        schema, name = model_sql.target(created)
        if name:
            own = f"{schema}.{name}"
            check_name(schema, name)
    except model_sql.Invalid as error:
        problem = str(error)
    except Refused as refused:
        problem = refused.detail
    # Only the problems that are known already: finding them takes dbt.
    against = refusals(own, problems.known or {})
    result = query(request(text, known, schema, own, against, save=False))
    model = result["model"]
    if not (problem := problem or model["problem"]):
        try:
            properties("name", schema, result["columns"], None)
        except Refused as refused:
            problem = refused.detail
    return {**result, "model": {**model, "problem": problem}, "elapsed_ms": elapsed(started)}


def request(
    text: model_sql.Text, known: model_sql.Tables, schema: str, own: str | None, refused: dict[str, str], save: bool
) -> dict[str, object]:
    return {
        "text": asdict(text),
        "limit": PREVIEW_ROWS,
        "tables": asdict(known),
        "save": save,
        "schema": schema,
        "own": own,
        "refused": refused,
    }


def elapsed(started: float) -> int:
    return round((time.monotonic() - started) * MILLISECONDS)


# The end of a failed query process's error output that goes to the log.
CHILD_LOG_CHARS = 2000
MILLISECONDS = 1000


def replace(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(f".{path.name}.new")
    new.write_text(text, encoding="utf-8")
    new.replace(path)


class Columns:
    """The columns of the declared tables, which only a pipeline run changes.
    Reading them takes 0.7 to 0.9 s (23 tables, measured on the demo on
    2026-12-30), too long for every page load. So the last answer is used while
    it holds every table that was asked for and, for the saved models, the
    columns that they now have; when it is old, it is read again for the next
    request."""

    known: dict[str, list[dict[str, str]]] = {}
    read_at = 0.0
    reading = threading.Lock()

    def get(self, tables: list[str]) -> dict[str, list[dict[str, str]]]:
        if not all(self.is_current(table) for table in tables):
            self.read(tables)
        elif time.monotonic() - self.read_at > COLUMNS_FRESH_SECONDS and self.reading.acquire(blocking=False):
            threading.Thread(target=self.read_later, args=(tables,), daemon=True).start()
        return self.known

    def is_current(self, table: str) -> bool:
        if table not in self.known:
            return False
        file = saved_models.build_file(table, "yml")
        if not file.is_file():
            return True
        declared = json.loads(file.read_text(encoding="utf-8"))["models"][0].get("columns", [])
        return {c["name"] for c in declared} <= {c["name"] for c in self.known[table]}

    def read(self, tables: list[str]) -> None:
        self.known = query({"describe": tables})
        self.read_at = time.monotonic()

    def read_later(self, tables: list[str]) -> None:
        try:
            with Handler.lock:
                self.read(tables)
        except Refused as refused:
            print(f"the tables' columns could not be read: {refused.detail}", file=sys.stderr, flush=True)
        finally:
            self.reading.release()


# A new column of a loaded table shows one page load later than this (project choice).
COLUMNS_FRESH_SECONDS = 30
columns_of = Columns()


def all_tables() -> dict[str, object]:
    """The names come from the files at every call, so a save shows at once."""
    known = tables()
    kinds = {f"{schema}.{name}": KINDS[schema] for schema in LISTED for name in known.project[schema]}
    kinds.update(dict.fromkeys(known.saved, "saved"))
    columns = columns_of.get(list(kinds))
    listed = sorted((LISTED.index(table.partition(".")[0]), table) for table in kinds)
    return {"tables": [{**identity(table), "kind": kinds[table], "columns": columns.get(table)} for _, table in listed]}


# The schemas in the order in which the page lists them, and what the project declares in each.
KINDS = {"silver": "model", "gold": "model", "bronze": "source"}
LISTED = tuple(KINDS)


def identity(table: str) -> dict[str, str]:
    schema, _, name = table.partition(".")
    return {"schema": schema, "name": name}


def models() -> dict[str, object]:
    project = saved_models.project_tables()
    listed: list[dict[str, object]] = [
        {
            **identity(table := f"{schema}.{name}"),
            "custom": False,
            "sql": CONFIG.sub("", (PROJECT / "models" / schema / f"{name}.sql").read_text(encoding="utf-8")),
            "depends_on": project_reads.reads.get(table, []),
            "problem": None,
        }
        for schema in model_sql.LAYERS
        for name in project[schema]
    ]
    left_out = problems.get()
    listed += [
        {
            **identity(table),
            "custom": True,
            "sql": saved_models.text_file(table).read_text(encoding="utf-8"),
            "depends_on": saved_models.depends_on(table, project),
            "problem": left_out.get(table),
        }
        for table in saved_models.saved()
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


def check_name(schema: str, name: str) -> None:
    if schema not in model_sql.LAYERS:
        raise invalid(f"A saved model is a table of gold or silver, not of {schema}.")
    if not NAME.fullmatch(name):
        raise invalid("A model's name starts with a lower-case letter and has only lower-case letters, digits and _.")
    if name in saved_models.project_tables()[schema]:
        raise Refused(
            HTTPStatus.CONFLICT,
            "model_name_taken",
            f"{schema}.{name} is a table of the project: save under another name.",
        )


def all_uses() -> dict[str, list[str]]:
    """The saved models, each with the tables that it reads."""
    project = saved_models.project_tables()
    return {table: saved_models.depends_on(table, project) for table in saved_models.saved()}


def readers(table: str, uses: dict[str, list[str]]) -> dict[str, str]:
    """The saved models that read `table`, directly or not -> the table through which."""
    found: dict[str, str] = {}
    todo = [table]
    while todo:
        read = todo.pop()
        for reader in uses:
            if read in uses[reader] and reader not in found:
                found[reader] = read
                todo.append(reader)
    return found


def refusals(own: str | None, left_out: dict[str, str]) -> dict[str, str]:
    """The tables that a model may not read, each with the reason."""
    refused = {table: f"{table} is not built: {why}" for table, why in left_out.items()}
    if own:
        for table, through in readers(own, all_uses()).items():
            refused[table] = f"{table} itself reads {through}, so this would be a circle: neither table could be built first."
        refused[own] = f"{own} is the model itself, which cannot read its own table."
    return refused


def save(schema: str, name: str, sql: str) -> dict[str, object]:
    started = time.monotonic()
    check_name(schema, name)
    own = f"{schema}.{name}"
    known = tables()
    text, created = prepare(sql, known)
    if created is None and model_sql.CREATE.match(text.plain):
        raise invalid(
            f"Write the model as a SELECT, or as `create table {own} as select ...`, without a column list, "
            "partitions or options, and not as a view or a temporary table."
        )
    try:
        layer, table = model_sql.target(created)
    except model_sql.Invalid as error:
        raise invalid(str(error)) from None
    if table and table != name:
        raise invalid(f"The statement creates the table {table}, but the model is named {name}: use one name in both.")
    if layer != schema:
        raise invalid(
            f"This SQL makes a table of {layer}, not of {schema}. A Silver model is written as "
            f"`create table silver.{name} as select ...`; everything else is Gold."
        )
    result = query(request(text, known, schema, own, refusals(own, problems.get()), save=True))
    model, compiled = str(result["model"]), str(result["compiled_sql"])
    yaml = properties(name, schema, result["columns"], result["table"])
    # Only the saved models it reads: another one cannot stand in the way.
    uses = all_uses()
    needs: list[str] = []
    todo = list(result["depends_on"])
    while todo:
        needed = todo.pop()
        if needed in uses and needed not in needs:
            needs.append(needed)
            todo += uses[needed]
    file = model_sql.dbt_name(own)
    with tempfile.TemporaryDirectory(prefix="edit-") as directory:
        custom = saved_models.copy_project(Path(directory), needs)
        (custom / f"{file}.sql").write_text(model, encoding="utf-8")
        (custom / f"{file}.yml").write_text(yaml, encoding="utf-8")
        try:
            saved_models.dbt(Path(directory), "compile", "--select", file)
        except saved_models.DbtError as error:
            raise invalid(str(error)) from None
        output = Path(directory) / "target/compiled/mg_retail/models/custom" / f"{file}.sql"
        if output.read_text(encoding="utf-8").strip() != compiled.strip():
            raise Refused(HTTPStatus.BAD_GATEWAY, "query_failed", "dbt made another SQL of this model than the editor.")
    written = saved_models.text_file(own)
    if written.is_file() and (before := written.read_text(encoding="utf-8")) != sql:
        replace(saved_models.text_file(own, PREVIOUS), before)
    # The YAML first: alone it is only a warning to dbt, while a model without
    # it would be built with other settings.
    replace(saved_models.build_file(own, "yml"), yaml)
    replace(saved_models.build_file(own, "sql"), model)
    replace(written, sql)
    problems.forget()
    answer = {key: value for key, value in result.items() if key not in ("model", "table")}
    return {**identity(own), **answer, "elapsed_ms": elapsed(started)}


def delete(schema: str, name: str) -> dict[str, object]:
    table = f"{schema}.{name}"
    if table not in saved_models.saved():
        raise Refused(HTTPStatus.NOT_FOUND, "model_not_found", f"No saved model is named {table}.")
    if users := [other for other, reads in all_uses().items() if table in reads]:
        raise invalid(f"{table} is read by {', '.join(users)}: delete or change {'it' if len(users) == 1 else 'them'} first.")
    texts = (saved_models.text_file(table), saved_models.text_file(table, PREVIOUS))
    for path in (*texts, *(saved_models.build_file(table, kind) for kind in ("sql", "yml"))):
        path.unlink(missing_ok=True)
    problems.forget()
    return identity(table)


# A model's path: its schema and its name.
PATH_PARTS_COUNT = 2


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
        model = path.removeprefix("/models/").split("/") if path.startswith("/models/") else []
        sql = self.sql() if method in ("POST", "PUT") else ""
        with self.lock:
            if (method, path) == ("GET", "/models"):
                return models()
            if (method, path) == ("GET", "/tables"):
                return all_tables()
            if (method, path) == ("POST", "/query"):
                return run(sql)
            if len(model) == PATH_PARTS_COUNT and method == "PUT":
                return save(*model, sql)
            if len(model) == PATH_PARTS_COUNT and method == "DELETE":
                return delete(*model)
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
    project_reads.load()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
