"""The models people saved in the editor, and which of them the pipeline can
use (ADR-0024). In MODELS, the volume user-models:

    SCHEMA/NAME.sql           what the person wrote
    SCHEMA/NAME.json          its key and what the last save found (bronze.py)
    previous/SCHEMA/NAME.sql  the text it replaced
    build/SCHEMA__NAME.sql    the dbt model made from it (model_sql.py)
    build/SCHEMA__NAME.yml    its columns, types and settings
    pipelines/NAME.json       an own pipeline (pipelines.py)
    meanings/, metrics/ and charts/  what own_metrics.py stores

A model is identified by its table, "gold.orders"; dbt, whose model names are
unique across schemas, knows it as gold__orders with the alias orders.

    saved_models.py install PROJECT   (demo/dagster/scripts/dbt)

copies the usable models into the dbt project PROJECT as models/custom. A
model that no longer fits the project, for example after an upgrade, is left
out alone, with the models that read it; the editor shows the same reasons,
because it asks the same function, problems().
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from model_sql import LAYERS, dbt_name

PROJECT = Path(__file__).resolve().parents[1]
MODELS = Path(os.environ.get("MG_USER_MODELS_DIR") or "/var/lib/mg-user-models")
BUILD = MODELS / "build"
PREVIOUS = MODELS / "previous"
# The packages of the pipeline image (dbt, DuckDB).
SITE = "/opt/morrow-glow/site"
DBT = [sys.executable, "-s", "-c", 'import sys; sys.argv[0] = "dbt"; from dbt.cli.main import cli; cli()']
# One dbt call of the editor; measured on the demo on 2026-12-30: 0.6 s.
DBT_TIMEOUT_SECONDS = 5
# The same when the pipeline starts: no request waits, and the machine is busy.
INSTALL_TIMEOUT_SECONDS = 60
# The calls that model_sql.py writes; nothing else in a dbt model looks like them.
CALLS = re.compile(r"\{\{ (?:ref\(|source\('(?P<source>\w+)', )'(?P<name>\w+)'\) \}\}")
# The macro that makes a Silver table of one row per key (macros/silver.sql).
CURRENT_STATE = "macro.mg_retail.current_state"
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


class DbtError(Exception):
    """dbt refused the project; the text is its reason."""


class DbtTimeout(DbtError):
    pass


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


def project_tables() -> dict[str, list[str]]:
    """The tables that the project itself builds or loads, by schema."""
    import yaml  # in the pipeline image; unit tests without it pass their own tables

    sources = yaml.safe_load((PROJECT / "models/silver/_bronze_sources.yml").read_text(encoding="utf-8"))["sources"]
    layers = {layer: sorted(p.stem for p in (PROJECT / "models" / layer).glob("*.sql")) for layer in ("gold", "silver")}
    return {**layers, "bronze": [table["name"] for source in sources for table in source["tables"]]}


def project_reads(seconds: int = DBT_TIMEOUT_SECONDS) -> tuple[dict[str, list[str]], dict[str, str], str]:
    """From dbt's manifests of the project alone: the tables that each of its
    models reads; for each Bronze table the Silver table made from it: of
    its Silver readers, the one with a row per key in its current state; and
    the semantic manifest, the definitions of its metrics."""
    with tempfile.TemporaryDirectory(prefix="project-") as directory:
        project = Path(directory)
        copy_project(project, [])
        dbt(project, "parse", seconds=seconds)
        manifest = json.loads((project / "target/manifest.json").read_text(encoding="utf-8"))
        semantic = (project / "target/semantic_manifest.json").read_text(encoding="utf-8")
    nodes = {**manifest["sources"], **manifest["nodes"]}
    table = {key: f"{n['schema']}.{n.get('alias') or n['name']}" for key, n in nodes.items()}
    models = {key: n["depends_on"] for key, n in nodes.items() if n["resource_type"] == "model"}
    reads = {table[key]: sorted(table[node] for node in uses["nodes"]) for key, uses in models.items()}
    silver_of = {}
    for bronze in (table[key] for key in manifest["sources"]):
        readers = [key for key in models if table[key].startswith("silver.") and bronze in reads[table[key]]]
        current = [key for key in readers if CURRENT_STATE in models[key]["macros"]]
        if len(made := current or readers) == 1:
            silver_of[bronze] = table[made[0]]
    return reads, silver_of, semantic


def saved() -> list[str]:
    """The tables of the saved models."""
    return [f"{schema}.{path.stem}" for schema in LAYERS for path in sorted((MODELS / schema).glob("*.sql"))]


def text_file(table: str, root: Path | None = None) -> Path:
    return (root or MODELS) / f"{table.replace('.', '/')}.sql"


def build_file(table: str, kind: str) -> Path:
    return BUILD / f"{dbt_name(table)}.{kind}"


def depends_on(table: str, tables: dict[str, list[str]]) -> list[str]:
    """The tables a saved model reads. One that is gone from the project has no
    schema any more: only its name is left."""

    def named(ref: str) -> str:
        schema, _, name = ref.partition("__")
        here = [layer for layer in LAYERS if ref in tables[layer]]
        return f"{here[0]}.{ref}" if here else f"{schema}.{name}" if schema in LAYERS and name else ref

    path = build_file(table, "sql")
    calls = CALLS.finditer(path.read_text(encoding="utf-8")) if path.is_file() else ()
    return sorted({f"{call['source']}.{call['name']}" if call["source"] else named(call["name"]) for call in calls})


def declared_columns(table: str) -> list[str]:
    """The columns that a saved model has, from its YAML."""
    try:
        return [c["name"] for c in json.loads(build_file(table, "yml").read_text(encoding="utf-8"))["models"][0]["columns"]]
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return []


def replace(path: Path, text: str) -> None:
    """Writes a file in one step. The same text again leaves it as it is, with its time:
    a table is behind its model only when the model has changed (own_metrics.py)."""
    if path.is_file() and path.read_text(encoding="utf-8", errors="replace") == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(f".{path.name}.new")
    new.write_text(text, encoding="utf-8")
    new.replace(path)


def details(table: str) -> dict[str, object]:
    """The key and the check of a saved model."""
    try:
        found = json.loads((MODELS / f"{table.replace('.', '/')}.json").read_text(encoding="utf-8"))
        return {"key": found["key"], "check": found["check"]}
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return {"key": None, "check": None}


def copy_project(target: Path, models: list[str]) -> Path:
    """The dbt project with these saved models; its models/custom directory."""
    for part in ("macros", "models", "data-tests"):
        shutil.copytree(PROJECT / part, target / part)
    for part in ("dbt_project.yml", "catalogs.yml"):
        shutil.copy(PROJECT / part, target / part)
    (target / "profiles.yml").write_text(PROFILE, encoding="utf-8")
    custom = target / "models" / "custom"
    custom.mkdir()
    for table in models:
        add(custom, table)
    return custom


def add(custom: Path, table: str) -> None:
    for kind in ("sql", "yml"):
        shutil.copy(build_file(table, kind), custom)


def dbt(project: Path, *args: str, seconds: int = DBT_TIMEOUT_SECONDS) -> None:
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
            [*DBT, *args],
            cwd=project,
            env=env,
            capture_output=True,
            text=True,
            timeout=seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise DbtTimeout(f"dbt did not finish within {seconds} s.") from None
    if done.returncode != 0:
        raise DbtError(dbt_errors(done.stdout + done.stderr))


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


def in_order(uses: dict[str, list[str]]) -> list[str]:
    """The saved models, each after those that it reads."""
    ordered: list[str] = []
    seen: set[str] = set()

    def visit(table: str) -> None:
        if table in uses and table not in seen:
            seen.add(table)
            for other in uses[table]:
                visit(other)
            ordered.append(table)

    for table in uses:
        visit(table)
    return ordered


def problems(tables: dict[str, list[str]], seconds: int = DBT_TIMEOUT_SECONDS) -> dict[str, str]:
    """The saved models that the pipeline leaves out, each with the reason."""
    known = {f"{schema}.{name}" for schema in tables for name in tables[schema]}
    uses = {table: depends_on(table, tables) for table in saved()}
    found: dict[str, str] = {}
    usable: list[str] = []
    for table in in_order(uses):
        if table in known:
            found[table] = "The project itself now has this table: save the model under another name."
        elif not all(build_file(table, kind).is_file() for kind in ("sql", "yml")):
            found[table] = "It has no dbt model: save it again."
        elif missing := [t for t in uses[table] if t not in known and t not in usable]:
            why = "is itself left out" if missing[0] in uses else "no longer exists"
            found[table] = f"It reads {missing[0]}, which {why}."
        else:
            usable.append(table)
    if not usable:
        return found
    with tempfile.TemporaryDirectory(prefix="models-") as directory:
        project = Path(directory)
        custom = copy_project(project, usable)
        try:
            dbt(project, "parse", seconds=seconds)
        except DbtTimeout:
            return found  # says nothing about the models
        except DbtError:
            # dbt names one error at a time at best: add the models one by one.
            shutil.rmtree(custom)
            custom.mkdir()
            for table in usable:
                if left_out := [t for t in uses[table] if t in found]:
                    found[table] = f"It reads {left_out[0]}, which is itself left out."
                    continue
                add(custom, table)
                try:
                    dbt(project, "parse", seconds=seconds)
                except DbtError as error:
                    found[table] = str(error)
                    for kind in ("sql", "yml"):
                        (custom / build_file(table, kind).name).unlink()
    return found


def install(project: Path) -> None:
    """Replaces PROJECT/models/custom: the new directory is complete before it
    takes the old one's name."""
    left_out = problems(project_tables(), INSTALL_TIMEOUT_SECONDS)
    for table, why in left_out.items():
        print(f"warning: the saved model {table} is left out: {why}", file=sys.stderr)
    custom, new, old = project / "models/custom", project / ".custom.new", project / ".custom.old"
    for path in (new, old):
        shutil.rmtree(path, ignore_errors=True)
    new.mkdir()
    for table in saved():
        if table not in left_out:
            add(new, table)
    if custom.exists():
        custom.rename(old)
    new.rename(custom)
    shutil.rmtree(old, ignore_errors=True)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "install":  # program, command, project
        sys.exit("usage: saved_models.py install PROJECT")
    install(Path(sys.argv[2]))
