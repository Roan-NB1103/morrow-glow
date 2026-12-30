"""The models people saved in the editor, and which of them the pipeline can
use (ADR-0024). In MODELS, the volume user-models:

    NAME.sql           what the person wrote
    previous/NAME.sql  the text it replaced
    build/NAME.sql     the dbt model made from it (model_sql.py)
    build/NAME.yml     its columns, types and settings

    saved_models.py install PROJECT   (demo/dagster/scripts/dbt)

copies the usable models into the dbt project PROJECT as models/custom. A
model that no longer fits the project, for example after an upgrade, is left
out alone, with the models that read it; the editor shows the same reasons,
because it asks the same function, problems().
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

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
USES = re.compile(r"\{\{ (ref|source)\((?:'bronze', )?'(\w+)'\) \}\}")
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


def project_tables() -> dict[str, list[str]]:
    """The tables that the project itself builds or loads, by schema."""
    import yaml  # in the pipeline image; unit tests without it pass their own tables

    sources = yaml.safe_load((PROJECT / "models/silver/_bronze_sources.yml").read_text(encoding="utf-8"))["sources"]
    layers = {layer: sorted(p.stem for p in (PROJECT / "models" / layer).glob("*.sql")) for layer in ("gold", "silver")}
    return {**layers, "bronze": [table["name"] for source in sources for table in source["tables"]]}


def names() -> list[str]:
    return sorted(path.stem for path in MODELS.glob("*.sql"))


def depends_on(name: str, tables: dict[str, list[str]]) -> list[str]:
    """The tables a saved model reads, as "schema.name"."""
    path = BUILD / f"{name}.sql"
    calls = USES.findall(path.read_text(encoding="utf-8")) if path.is_file() else []
    return sorted(
        {f"{'bronze' if c == 'source' else 'silver' if t in tables['silver'] else 'gold'}.{t}" for c, t in calls}
    )


def copy_project(target: Path, models: list[str]) -> Path:
    """The dbt project with these saved models; its models/custom directory."""
    for part in ("macros", "models", "data-tests"):
        shutil.copytree(PROJECT / part, target / part)
    for part in ("dbt_project.yml", "catalogs.yml"):
        shutil.copy(PROJECT / part, target / part)
    (target / "profiles.yml").write_text(PROFILE, encoding="utf-8")
    custom = target / "models" / "custom"
    custom.mkdir()
    for name in models:
        add(custom, name)
    return custom


def add(custom: Path, name: str) -> None:
    for kind in ("sql", "yml"):
        shutil.copy(BUILD / f"{name}.{kind}", custom)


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


def in_order(models: list[str], uses: dict[str, list[str]]) -> list[str]:
    """Each model after the saved models that it reads."""
    ordered: list[str] = []
    seen: set[str] = set()

    def visit(name: str) -> None:
        if name in models and name not in seen:
            seen.add(name)
            for table in uses[name]:
                visit(table.partition(".")[2])
            ordered.append(name)

    for name in models:
        visit(name)
    return ordered


def problems(tables: dict[str, list[str]], seconds: int = DBT_TIMEOUT_SECONDS) -> dict[str, str]:
    """The saved models that the pipeline leaves out, each with the reason."""
    known = {f"{schema}.{name}" for schema in tables for name in tables[schema]}
    uses = {name: depends_on(name, tables) for name in names()}
    found: dict[str, str] = {}
    usable: list[str] = []
    for name in in_order(list(uses), uses):
        if name in tables["gold"] or name in tables["silver"]:
            found[name] = "The project itself now has a model of this name: save this one under another name."
        elif not all((BUILD / f"{name}.{kind}").is_file() for kind in ("sql", "yml")):
            found[name] = "It has no dbt model: save it again."
        elif missing := [t for t in uses[name] if t not in known and t.partition(".")[2] not in usable]:
            why = "is itself left out" if missing[0].partition(".")[2] in uses else "no longer exists"
            found[name] = f"It reads {missing[0]}, which {why}."
        else:
            usable.append(name)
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
            for name in usable:
                if left_out := [t for t in uses[name] if t not in known and t.partition(".")[2] in found]:
                    found[name] = f"It reads {left_out[0]}, which is itself left out."
                    continue
                add(custom, name)
                try:
                    dbt(project, "parse", seconds=seconds)
                except DbtError as error:
                    found[name] = str(error)
                    for kind in ("sql", "yml"):
                        (custom / f"{name}.{kind}").unlink()
    return found


def install(project: Path) -> None:
    """Replaces PROJECT/models/custom: the new directory is complete before it
    takes the old one's name."""
    left_out = problems(project_tables(), INSTALL_TIMEOUT_SECONDS)
    for name, why in left_out.items():
        print(f"warning: the saved model {name} is left out: {why}", file=sys.stderr)
    custom, new, old = project / "models/custom", project / ".custom.new", project / ".custom.old"
    for path in (new, old):
        shutil.rmtree(path, ignore_errors=True)
    new.mkdir()
    for name in names():
        if name not in left_out:
            add(new, name)
    if custom.exists():
        custom.rename(old)
    new.rename(custom)
    shutil.rmtree(old, ignore_errors=True)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "install":  # program, command, project
        sys.exit("usage: saved_models.py install PROJECT")
    install(Path(sys.argv[2]))
