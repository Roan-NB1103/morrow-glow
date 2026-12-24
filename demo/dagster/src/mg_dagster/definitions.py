"""Entry point of the code location: every Component under defs/, and the
sensors that keep the dbt-runs volume bounded."""

import os
import subprocess
import sys
from pathlib import Path

import dagster as dg

# scripts/dbt_runs.py, next to src/ in this directory (mounted read-only).
DBT_RUNS = Path(__file__).resolve().parents[2] / "scripts" / "dbt_runs.py"


def prune_dbt_runs(context: dg.RunStatusSensorContext) -> dg.SkipReason:
    """Each run adds a dbt target directory to the dbt-runs volume; keep the
    newest 50 (ADR-0014, decision 6) after every run that ended, however it
    was started: from the command line (scripts/dagster.sh) or through the
    Control Plane's runs API. Export them first to keep more."""
    root = os.environ.get("DBT_TARGET_PATH", "")
    if not root:
        return dg.SkipReason("DBT_TARGET_PATH is not set")
    result = subprocess.run(
        [sys.executable, "-I", str(DBT_RUNS), "prune", root],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if result.returncode != 0:
        context.log.warning("pruning dbt runs failed: %s", result.stderr.strip()[-500:])
        return dg.SkipReason("pruning dbt runs failed")
    return dg.SkipReason(f"run {context.dagster_run.run_id} ended; dbt runs pruned")


@dg.run_status_sensor(
    run_status=dg.DagsterRunStatus.SUCCESS,
    name="prune_dbt_runs_after_success",
    default_status=dg.DefaultSensorStatus.RUNNING,
)
def prune_after_success(context: dg.RunStatusSensorContext) -> dg.SkipReason:
    return prune_dbt_runs(context)


@dg.run_status_sensor(
    run_status=dg.DagsterRunStatus.FAILURE,
    name="prune_dbt_runs_after_failure",
    default_status=dg.DefaultSensorStatus.RUNNING,
)
def prune_after_failure(context: dg.RunStatusSensorContext) -> dg.SkipReason:
    return prune_dbt_runs(context)


@dg.definitions
def defs() -> dg.Definitions:
    components = dg.load_from_defs_folder(path_within_project=Path(__file__).parent)
    return dg.Definitions.merge(components, dg.Definitions(sensors=[prune_after_success, prune_after_failure]))
