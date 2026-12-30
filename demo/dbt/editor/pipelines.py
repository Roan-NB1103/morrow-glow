"""Own pipelines (ADR-0026, decisions 9 to 12): a name and the tables that it
brings up to date. Each is one file, pipelines/NAME.json in the volume
user-models: {"tables", "include_upstream", "load_new_data"}. What the tables
read is worked out at each run, so a step that is added later joins by itself.
"""

from __future__ import annotations

import json
from pathlib import Path

import saved_models
from model_sql import SCHEMAS, Tables

FLAGS = ("include_upstream", "load_new_data")


def file(name: str) -> Path:
    return saved_models.MODELS / "pipelines" / f"{name}.json"


def stored() -> dict[str, dict]:
    """The own pipelines by name. A file that is not one (the volume can come
    from a backup) is left out."""
    found = {}
    for path in sorted((saved_models.MODELS / "pipelines").glob("*.json")):
        try:
            pipeline = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, RecursionError):
            continue
        match pipeline:
            case {"tables": [str(), *_] as tables, "include_upstream": bool(), "load_new_data": bool()}:
                if all(isinstance(table, str) for table in tables):
                    found[path.stem] = {"tables": tables, **{flag: pipeline[flag] for flag in FLAGS}}
    return found


def plan(pipeline: dict, tables: Tables, reads: dict[str, list[str]], left_out: dict[str, str]) -> dict[str, object]:
    """builds: the tables that a run builds, each after those that it reads.
    problem: why it cannot run. reads: what each Silver and Gold table reads."""
    builds: list[str] = []
    problems: list[str] = []
    seen: set[str] = set()

    def visit(table: str, wanted: bool) -> None:
        if table in seen or table.startswith("bronze."):
            return
        seen.add(table)
        if not tables.declared(table):
            problems.append(f"{table} no longer exists.")
        elif table in left_out:
            problems.append(f"{table} is left out of every run: {left_out[table]}")
        elif table not in reads:
            problems.append(f"The model editor could not find out what {table} reads. Its log says why.")
        else:
            for other in reads[table]:
                # Without the steps before them, the chosen tables still have an order.
                visit(other, pipeline["include_upstream"] or other in pipeline["tables"])
        if wanted:
            builds.append(table)

    for table in pipeline["tables"]:
        visit(table, True)
    if pipeline["load_new_data"]:
        builds = [f"bronze.{name}" for name in tables.project[SCHEMAS[-1]]] + builds
    return {"builds": builds, "problem": problems[0] if problems else None}
