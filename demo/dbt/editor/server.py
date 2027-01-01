"""The SQL editor's server: runs the SQL that people write in the web UI and
saves it as dbt models (ADR-0024). The Control Plane is its only client (docs/architecture/interfaces.md,
IF-EDITOR); it listens on the internal networks only and publishes no port.

    GET    /health
    GET    /tables                every declared table with its columns
    GET    /models                the Silver and Gold models: the project's and the user's
    POST   /query                 {"sql"} -> columns, rows, warnings, how it would be saved
    POST   /models/draft          {"table", "name"?, "key"?, "version"?} -> SQL of a Silver table (bronze.py)
    PUT    /models/SCHEMA/NAME    {"sql", "key"?} -> runs it as a query, then saves
    DELETE /models/SCHEMA/NAME    removes the definition; the table stays
    GET    /pipelines             the own pipelines (pipelines.py)
    PUT    /pipelines/NAME        {"tables", "include_upstream", "load_new_data"}
    DELETE /pipelines/NAME
    GET    /metrics               the metrics' definitions (metrics.py)
    POST   /metrics/query         {"metrics", "dimensions"?, "grain", "period", "filters"?} -> values
    GET    /metrics/values?dimension=TABLE.COLUMN   the values to filter by
    GET    /metrics/tables        the tables and what they mean (own_metrics.py)
    GET    /metrics/tables/SCHEMA/NAME   what a table's data and columns suggest
    PUT    /metrics/tables/SCHEMA/NAME   {"key", "date_column", "group_by", "links", "version"} -> saved
    DELETE /metrics/tables/SCHEMA/NAME
    PUT    /metrics/definitions/NAME     a metric's form with its version -> saved
    DELETE /metrics/definitions/NAME
    GET    /metrics/charts        the saved charts
    POST   /metrics/charts        a chart's settings -> saved under a new ID
    PUT    /metrics/charts/ID     the settings with their version -> saved
    DELETE /metrics/charts/ID

A person writes ordinary SQL: a SELECT, or create table NAME as SELECT, whose
SELECT is what runs here. model_sql.py makes the dbt model from DuckDB's own reading of the
statement, so the SQL that the pipeline runs is the SQL that was checked here,
and nothing a person wrote is a template to dbt. saved_models.py keeps both
texts. dbt compiles with a profile that has no secret and whose DuckDB is
locked; query.py runs every SQL as the reader principal, so none of it can
write. This container never holds the writer's secret.
"""

from __future__ import annotations

import datetime
import itertools
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import metric_query
import metrics
import own_metrics
import model_sql
import pipelines
import saved_models
from saved_models import PREVIOUS, PROJECT, SITE, shared

# Measured on the demo on 2026-12-30: 0.5 s with its start.
QUERY_TIMEOUT_SECONDS = 8
JSON_INDENT = 2
# The version of dbt's properties files, the only one there is.
PROPERTIES_VERSION = 2


PORT = shared("MG_MODEL_EDITOR_CONTAINER_PORT")
SQL_MAX_BYTES = shared("MG_MODEL_SQL_MAX_BYTES")
PREVIEW_ROWS = shared("MG_MODEL_PREVIEW_MAX_COUNT")
NAME_MAX_CHARS = shared("MG_MODEL_NAME_MAX_CHARS")
NAME = re.compile(rf"[a-z][a-z0-9_]{{0,{NAME_MAX_CHARS - 1}}}")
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


def properties(
    name: str, schema: str, columns: list[dict[str, str]], table: list[dict[str, str]] | None, key: list[str] | None = None
) -> str:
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
    declared: list[dict[str, object]] = [{"name": c["name"], "data_type": stored_type(c)} for c in columns]
    # The model checks its key itself (bronze.guard); the tests say it to dbt and its readers.
    for entry in declared:
        if key and entry["name"] in key:
            entry["data_tests"] = ["not_null", "unique"] if len(key) == 1 else ["not_null"]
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
    return child("query.py", request, "invalid_sql")


def child(script: str, request: dict[str, object], late: str) -> dict[str, object]:
    """One call of a script that answers in JSON; `late` is the code when it takes too long."""
    env = {"PATH": os.environ.get("PATH", ""), "HOME": "/tmp", "PYTHONPATH": SITE, "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        done = subprocess.run(
            [sys.executable, "-s", str(Path(__file__).with_name(script))],
            input=json.dumps(request),
            env=env,
            capture_output=True,
            text=True,
            timeout=QUERY_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        detail = f"The query did not finish within {QUERY_TIMEOUT_SECONDS} s."
        raise Refused(HTTPStatus.UNPROCESSABLE_ENTITY, late, detail) from None
    if done.returncode != 0:
        # Its text could name a credential: into this log, not the answer.
        print(done.stderr[-CHILD_LOG_CHARS:], file=sys.stderr, flush=True)
        raise Refused(HTTPStatus.BAD_GATEWAY, "query_failed", "The query process failed; see the editor's log.")
    result = json.loads(done.stdout)
    if "error" in result:
        raise Refused(HTTPStatus.UNPROCESSABLE_ENTITY, result["code"], str(result["error"]))
    if done.stderr:
        print(done.stderr[-CHILD_LOG_CHARS:], file=sys.stderr, flush=True)
    return result


class ProjectReads:
    """What dbt says about the project's own models, which never change while
    this process runs. Asked before the first request; without an answer the
    editor works, but proposes no Silver table for a Bronze one."""

    reads: dict[str, list[str]] = {}
    silver_of: dict[str, str] = {}
    semantic: str | None = None

    def load(self) -> None:
        for _ in range(PROJECT_ATTEMPTS_COUNT):
            try:
                self.reads, self.silver_of, self.semantic = saved_models.project_reads()
                break
            except saved_models.DbtError as error:
                print(f"the dbt project could not be read: {error}", file=sys.stderr, flush=True)

    def start_metrics(self) -> None:
        """After rebuild(): a table's meaning needs the columns of its saved model."""
        if self.semantic is None or not METRICS_INSTALLED:
            return
        try:
            people.start(self.semantic)
        except Exception:  # noqa: BLE001 - a metric that MetricFlow refuses must not stop the editor
            print(f"the metrics could not be read:\n{traceback.format_exc()}", file=sys.stderr, flush=True)


people = own_metrics.Own()
# The optional features of this installation (`morrow-glow up`); unset means all.
METRICS_INSTALLED = "metrics" in os.environ.get("MG_FEATURES", "metrics").split(",")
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
    problem = own = schema = name = None
    try:
        schema, name = model_sql.target(created)
        own = f"{schema or 'gold'}.{name}" if name else None
    except model_sql.Invalid as error:
        problem = str(error)
    # Only the problems that are known already: finding them takes dbt.
    against = refusals(own, problems.known or {})
    result = query(request(text, known, schema, own, against, save=False))
    model = result["model"]
    if not (problem := problem or model["problem"]):
        try:
            if name:
                check_name(model["schema"], name)
            properties("name", model["schema"], result["columns"], None)
        except Refused as refused:
            problem = refused.detail
    return {**result, "model": {**model, "problem": problem}, "elapsed_ms": elapsed(started)}


def request(
    text: model_sql.Text,
    known: model_sql.Tables,
    schema: str | None,
    own: str | None,
    refused: dict[str, str],
    save: bool,
    key: list[str] | None = None,
) -> dict[str, object]:
    return {
        "text": asdict(text),
        "limit": PREVIEW_ROWS,
        "tables": asdict(known),
        "save": save,
        "schema": schema,
        "own": own,
        "refused": refused,
        "key": key,
    }


def elapsed(started: float) -> int:
    return round((time.monotonic() - started) * MILLISECONDS)


# The end of a failed query process's error output that goes to the log.
CHILD_LOG_CHARS = 2000
MILLISECONDS = 1000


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
            "key": None,
            "check": None,
        }
        for schema in model_sql.LAYERS
        for name in project[schema]
    ]
    left_out = problems.get()
    listed += [
        {
            **identity(table),
            "custom": True,
            "sql": saved_models.text_file(table).read_text(encoding="utf-8", errors="replace"),
            "depends_on": saved_models.depends_on(table, project),
            "problem": left_out.get(table),
            **saved_models.details(table),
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


def draft(table: str, name: str | None, key: list[str] | None, version: str | None) -> dict[str, object]:
    """The SQL of a Silver table from one Bronze table. Nothing is stored."""

    def refused(detail: str) -> Refused:
        return Refused(HTTPStatus.UNPROCESSABLE_ENTITY, "invalid_draft", detail)

    known = tables()
    layer, _, source = table.partition(".")
    if layer != "bronze" or not known.declared(table):
        raise refused(f"{table} is not a table of bronze.")
    if source.startswith("mg_"):
        raise refused(f"{table} is the platform's own record of its loads, not rows of a source.")
    if name is None:
        taken = {*known.project["silver"], *(t.partition(".")[2] for t in known.saved if t.startswith("silver."))}
        base = f"my_{source.removeprefix('raw_')}"[: NAME_MAX_CHARS - NUMBER_MAX_CHARS]
        name = next(n for i in itertools.count(1) if (n := base if i == 1 else f"{base}_{i}") not in taken)
    try:
        check_name("silver", name)
    except Refused as error:
        raise refused(error.detail) from None
    answer = query({"draft": table, "name": name, "key": key, "version": version})
    return {"name": name, "project_table": known.silver_of.get(table), **answer}


# Room for the number of a draft's name, "_99".
NUMBER_MAX_CHARS = 3


def save(schema: str, name: str, sql: str, key: list[str] | None = None) -> dict[str, object]:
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
    if layer and layer != schema:
        raise invalid(f"This SQL makes a table of {layer}, not of {schema}.")
    result = query(request(text, known, layer, own, refusals(own, problems.get()), save=True, key=key))
    model, compiled = str(result["model"]), str(result["compiled_model"])
    yaml = properties(name, schema, result["columns"], result["table"], key)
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
        saved_models.replace(saved_models.text_file(own, PREVIOUS), before)
    # The YAML first: alone it is only a warning to dbt, while a model without
    # it would be built with other settings.
    saved_models.replace(saved_models.build_file(own, "yml"), yaml)
    saved_models.replace(saved_models.build_file(own, "sql"), model)
    saved_models.replace(
        written.with_suffix(".json"), json.dumps({"key": key, "check": result["check"]}, indent=JSON_INDENT) + "\n"
    )
    saved_models.replace(written, sql)
    problems.forget()
    answer = {part: value for part, value in result.items() if part not in ("model", "compiled_model", "table")}
    return {**identity(own), **answer, "elapsed_ms": elapsed(started)}


def delete(schema: str, name: str) -> dict[str, object]:
    table = f"{schema}.{name}"
    if table not in saved_models.saved():
        raise Refused(HTTPStatus.NOT_FOUND, "model_not_found", f"No saved model is named {table}.")
    if users := [other for other, reads in all_uses().items() if table in reads]:
        raise invalid(f"{table} is read by {', '.join(users)}: delete or change {'it' if len(users) == 1 else 'them'} first.")
    if named := [name for name, pipeline in pipelines.stored().items() if table in pipeline["tables"]]:
        raise invalid(f"The pipeline {', '.join(named)} builds {table}: take it out of the pipeline first.")
    if users := people.users("meaning", table):
        raise Refused(
            HTTPStatus.UNPROCESSABLE_ENTITY,
            "in_use",
            f"{table} is used by {', '.join(users)} in Metrics: change or delete {'it' if len(users) == 1 else 'them'} first.",
        )
    if table in people.meanings:
        people.delete_meaning(table)
    written = saved_models.text_file(table)
    texts = (written, written.with_suffix(".json"), saved_models.text_file(table, PREVIOUS))
    for path in (*texts, *(saved_models.build_file(table, kind) for kind in ("sql", "yml"))):
        path.unlink(missing_ok=True)
    problems.forget()
    return identity(table)


def own_pipeline(name: str) -> dict[str, object]:
    pipeline = pipelines.stored()[name]
    known, reads = tables(), {**project_reads.reads, **all_uses()}
    return {"name": name, **pipeline, **pipelines.plan(pipeline, known, reads, problems.get())}


def save_pipeline(name: str, asked: dict[str, object]) -> dict[str, object]:
    def refused(detail: str) -> Refused:
        return Refused(HTTPStatus.UNPROCESSABLE_ENTITY, "invalid_pipeline", detail)

    if not NAME.fullmatch(name):
        raise refused("A pipeline's name starts with a lower-case letter and has only lower-case letters, digits and _.")
    chosen, known = list(dict.fromkeys(asked["tables"] or [])), tables()
    if not chosen:
        raise refused("Choose at least one table.")
    if wrong := [t for t in chosen if t.startswith("bronze.") or not known.declared(t)]:
        raise refused(f"{wrong[0]} is not a table of silver or gold that the project declares or that you saved.")
    pipeline = {**asked, "tables": chosen}
    saved_models.replace(pipelines.file(name), json.dumps(pipeline, indent=JSON_INDENT) + "\n")
    return own_pipeline(name)


def delete_pipeline(name: str) -> dict[str, object]:
    if name not in pipelines.stored():
        raise Refused(HTTPStatus.NOT_FOUND, "pipeline_not_found", f"No pipeline of yours is named {name}.")
    pipelines.file(name).unlink()
    return {"name": name}


def metric_engine() -> metrics.Engine:
    if not METRICS_INSTALLED:
        raise Refused(
            HTTPStatus.SERVICE_UNAVAILABLE,
            "metrics_not_installed",
            "Metrics are an optional feature that is not installed. `morrow-glow up --select` adds them; the data is kept.",
        )
    if people.engine is None:
        raise Refused(HTTPStatus.SERVICE_UNAVAILABLE, "metrics_unavailable", "The metrics could not be read; see the editor's log.")
    return people.engine


def measure(request: dict[str, object]) -> dict[str, object]:
    return child("metric_query.py", request, "query_timeout")


def own_tables(tables: list[str]) -> list[str]:
    return [table for table in tables if table not in metric_engine().tables or table in people.meanings]


def own_reads(table: str, uses: dict[str, list[str]]) -> list[str]:
    """The saved models that `table` reads, directly or not."""
    reads, todo = [], list(uses.get(table, []))
    while todo:
        if (one := todo.pop()) in uses and one not in reads:
            reads.append(one)
            todo += uses[one]
    return reads


def with_reads(tables: list[str]) -> list[str]:
    """People's own among these tables, and the saved models that they read."""
    own, uses = own_tables(tables), all_uses()
    return list(dict.fromkeys([*own, *(one for table in own for one in own_reads(table, uses))]))


def made_at(snapshot: str | None) -> float | None:
    return datetime.datetime.fromisoformat(snapshot).replace(tzinfo=datetime.UTC).timestamp() if snapshot else None


def old_rows(tables: list[str], built: dict[str, str | None]) -> list[dict[str, str]]:
    """The warnings about people's tables whose rows are not those of the model as it is now (ADR-0025, decision 7)."""
    found, uses = [], all_uses()
    for table in own_tables(tables):
        if why := problems.get().get(table):
            found.append({"code": "table_left_out", "message": f"{table} keeps its old rows, because no run builds it: {why}"})
            continue
        # A table that it reads can be behind too, and then the rows of this one are.
        since = {one: made_at(built.get(one)) for one in (table, *own_reads(table, uses))}
        if since[table] and (
            changed := [
                one
                for one in since
                if one in uses and saved_models.text_file(one).stat().st_mtime > min(since[table], since[one] or since[table])
            ]
        ):
            what = "it" if changed == [table] else " and ".join(changed)
            message = f"{table} has the rows of its last run, and {what} was changed after that: run its pipeline."
            found.append({"code": "table_behind", "message": message})
    return found


def all_metrics() -> dict[str, object]:
    listed = metric_engine().metrics.values()
    parts = {part.table: part for m in listed for part in m.parts}
    found = measure({"ranges": {t: metrics.range_sql(p) for t, p in parts.items()}, "built": with_reads(list(parts))})
    ranges = {table: metrics.data_range(row) for table, row in found["ranges"].items()}
    definitions = people.broken() + [
        metrics.definition(
            m,
            metrics.common([ranges[table] for table in m.tables]),
            metric_query.BEHIND if set(m.tables) & set(found["behind"]) else None,
            old_rows(m.tables, found["built"]),
        )
        for m in listed
    ]
    # The first of a name is the one that answers: the project's.
    unused = [d for d in definitions if d["custom"] and d["name"] in people.base.metrics]
    used = [d for d in definitions if d not in unused]
    return {"metrics": [d for of in (used, unused) for d in sorted(of, key=lambda d: (d["category"], d["label"]))]}


def metric_answer(body: dict[str, object]) -> dict[str, object]:
    started = time.monotonic()
    engine = metric_engine()
    for name in metrics.texts(body.get("metrics", []), "metrics"):
        if name not in people.base.metrics and (why := people.problems.get(("metric", name))):
            raise metrics.Refused("metric_has_problem", why)
    asked = metrics.question(body, engine.metrics)
    plan, tables = engine.plan(asked), asked.metric.tables
    found = measure(
        {
            "ranges": {part.table: metrics.range_sql(part) for part in asked.metric.parts},
            "built": with_reads(tables),
            "query": {"sql": plan["sql"], "values": plan["values"], "within": tables if len(tables) > 1 else []},
        }
    )
    ranges = {table: metrics.data_range(row) for table, row in found["ranges"].items()}
    start, end = found["period"]
    shown = metrics.written_in(plan["shown"], {**plan["values"], "mg_start": start, "mg_end": end})
    warnings = metrics.left_out(asked, ranges) + old_rows(tables, found["built"])
    result = metrics.answer(asked, found["query"], metrics.common([ranges[table] for table in tables]), shown, warnings)
    return {**result, "elapsed_ms": elapsed(started)}


def metric_values(name: str) -> dict[str, object]:
    known = {d.name: d for m in metric_engine().metrics.values() for d in m.dimensions.values()}
    known |= {d.name: d for t in metric_engine().tables.values() for d in metrics.dimensions_of(t, []).values()}
    if name not in known:
        raise metrics.Refused("unknown_dimension", f"No metric has the dimension {name}.")
    rows = measure({"reads": {"values": metrics.values_sql(known[name])}})["reads"]["values"]
    values = [{"key": key, "label": label} for key, label in rows[: metrics.VALUES_MAX_COUNT]]
    # A row may have no value, or one that its linked table does not know.
    return {"values": [*values, {"key": None, "label": None}], "truncated": len(rows) > metrics.VALUES_MAX_COUNT}


def built_columns(names: list[str]) -> dict[str, dict[str, str]]:
    """Of these tables, those that are built, with their columns and types."""
    known = columns_of.get(names)
    return {table: {c["name"]: c["type"] for c in known[table]} for table in names if table in known}


def table_columns(table: str) -> dict[str, str]:
    if table not in people.base.tables and table not in saved_models.saved():
        raise metrics.Refused("table_not_found", f"{table} is neither a table with metrics nor one that you saved.")
    if table not in (columns := built_columns([table])):
        raise metrics.Refused("table_not_built", f"{table} is not built yet: run its pipeline first.")
    return columns[table]


def metric_tables() -> dict[str, object]:
    metric_engine()
    return {"tables": people.tables(built_columns(sorted({*people.base.tables, *saved_models.saved()})))}


def metric_request(method: str, path: str, asked: str, body: dict[str, object]) -> dict[str, object]:
    """The routes of /metrics."""
    metric_engine()
    match method, *path.removeprefix("/metrics").split("/")[1:]:
        case ("GET",):
            return all_metrics()
        case "POST", "query":
            return metric_answer(body)
        case "GET", "values":
            return metric_values(parse_qs(asked).get("dimension", [""])[0])
        case "GET", "tables":
            return metric_tables()
        case "GET", "tables", schema, name:
            table = f"{schema}.{name}"
            columns = table_columns(table)
            listed = [{"name": column, "type": kind} for column, kind in columns.items()]
            key = saved_models.details(table)["key"]
            return {"table": table, "columns": listed, "saved_key": key, **people.propose(table, columns, measure)}
        case "PUT", "tables", schema, name:
            table = f"{schema}.{name}"
            people.save_meaning(table, body, table_columns(table), measure)
            return next(entry for entry in metric_tables()["tables"] if entry["table"] == table)
        case "DELETE", "tables", schema, name:
            people.delete_meaning(f"{schema}.{name}")
            return {"table": f"{schema}.{name}"}
        case "PUT", "definitions", name:
            if not NAME.fullmatch(name):
                raise metrics.Refused(
                    "invalid_definition", "A name starts with a lower-case letter and has only those, digits and _."
                )
            table = body.get("table")
            people.save_metric(name, body, built_columns([table]) if isinstance(table, str) else {}, measure)
            return next(entry for entry in all_metrics()["metrics"] if entry["name"] == name)
        case "DELETE", "definitions", name:
            people.delete_metric(name)
            return {"name": name}
        case "GET", "charts":
            return {"charts": sorted(map(people.chart, people.charts), key=lambda chart: chart["name"].casefold())}
        case "POST", "charts":
            return people.save_chart(None, body)
        case "PUT", "charts", chart:
            return people.save_chart(chart, body)
        case "DELETE", "charts", chart:
            people.delete_chart(chart)
            return {"id": chart}
    raise Refused(HTTPStatus.NOT_FOUND, "not_found", "No resource at this path.")


# The codes of own_metrics.py and metrics.py that are not 422.
STATUS = {
    "invalid_body": HTTPStatus.BAD_REQUEST,
    "table_not_found": HTTPStatus.NOT_FOUND,
    "meaning_not_found": HTTPStatus.NOT_FOUND,
    "metric_not_found": HTTPStatus.NOT_FOUND,
    "chart_not_found": HTTPStatus.NOT_FOUND,
    "table_declared": HTTPStatus.CONFLICT,
    "metric_name_taken": HTTPStatus.CONFLICT,
    "changed_meanwhile": HTTPStatus.CONFLICT,
    "metrics_unavailable": HTTPStatus.SERVICE_UNAVAILABLE,
}


def rebuild() -> None:
    """Makes the dbt models that are missing beside their text: a restored
    backup holds only what people wrote (ADR-0010). A model that reads another
    one waits for it."""
    waiting = {
        table: saved_models.details(table)["key"]
        for table in saved_models.saved()
        if not all(saved_models.build_file(table, kind).is_file() for kind in ("sql", "yml"))
    }
    while waiting:
        failed = {}
        for table, key in waiting.items():
            schema, _, name = table.partition(".")
            try:
                save(schema, name, saved_models.text_file(table).read_text(encoding="utf-8"), key)
                print(f"made the dbt model of {table} again", file=sys.stderr, flush=True)
            except (Refused, OSError, ValueError) as error:
                failed[table] = str(error)
        if len(failed) == len(waiting):
            for table, why in failed.items():
                print(f"the dbt model of {table} could not be made: {why}", file=sys.stderr, flush=True)
            return
        waiting = {table: waiting[table] for table in failed}


OPTIONAL_TEXT = (str, type(None))
# A list of names, or nothing.
NAMES = (list, type(None))


def bad_body(detail: str) -> Refused:
    return Refused(HTTPStatus.BAD_REQUEST, "invalid_body", detail)


def fields(body: dict[str, object], **kinds) -> dict:
    """The fields of a body, each of its kind; one that may be null may be left out."""
    for name in body:
        if name not in kinds:
            raise bad_body(f"Unknown field {name}.")
    found = {name: body.get(name) for name in kinds}
    for name, kind in kinds.items():
        value = found[name]
        if not isinstance(value, kind) or isinstance(value, list) and not all(isinstance(v, str) for v in value):
            raise bad_body(f"The field {name} is missing or not of its type.")
        if isinstance(value, list) and kind is NAMES and len(value) > NAMES_MAX_COUNT:
            raise bad_body(f"The field {name} has more than {NAMES_MAX_COUNT} names.")
    return found


def sql_of(body: dict) -> str:
    return re.sub("\r\n?", "\n", body["sql"])  # as the files are read back


# More than the demo's 30 tables; a body stays small (project choice).
NAMES_MAX_COUNT = 200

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

    def body(self) -> dict[str, object]:
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or int(length) > BODY_MAX_BYTES:
            raise Refused(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "payload_too_large", "The body is too large.")
        try:
            body = json.loads(self.rfile.read(int(length)))
            json.dumps(body, ensure_ascii=False).encode()  # half a character cannot be stored
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise bad_body("The body is a JSON object.")
        return body

    def handle_request(self) -> dict[str, object]:
        method, path = self.command, self.path
        if (method, path) == ("GET", "/health"):
            return {"status": "ok"}
        model = path.removeprefix("/models/").split("/") if path.startswith("/models/") else []
        pipeline = path.removeprefix("/pipelines/") if path.startswith("/pipelines/") else ""
        body = self.body() if method in ("POST", "PUT") else {}
        with self.lock:
            if (address := urlsplit(path)).path.split("/")[1] == "metrics":
                try:
                    return metric_request(method, address.path, address.query, body)
                except metrics.Refused as error:
                    status = STATUS.get(error.code, HTTPStatus.UNPROCESSABLE_ENTITY)
                    raise Refused(status, error.code, str(error)) from None
            if (method, path) == ("GET", "/models"):
                return models()
            if (method, path) == ("GET", "/tables"):
                return all_tables()
            if (method, path) == ("POST", "/query"):
                return run(sql_of(fields(body, sql=str)))
            if (method, path) == ("POST", "/models/draft"):
                asked = fields(body, table=str, name=OPTIONAL_TEXT, key=NAMES, version=OPTIONAL_TEXT)
                return draft(asked["table"], asked["name"], asked["key"], asked["version"])
            if len(model) == PATH_PARTS_COUNT and method == "PUT":
                asked = fields(body, sql=str, key=NAMES)
                return save(*model, sql_of(asked), asked["key"])
            if len(model) == PATH_PARTS_COUNT and method == "DELETE":
                return delete(*model)
            if (method, path) == ("GET", "/pipelines"):
                return {"pipelines": [own_pipeline(name) for name in pipelines.stored()]}
            if pipeline and method == "PUT":
                asked = fields(body, tables=NAMES, include_upstream=bool, load_new_data=bool)
                return save_pipeline(pipeline, asked)
            if pipeline and method == "DELETE":
                return delete_pipeline(pipeline)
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
    rebuild()
    project_reads.start_metrics()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
