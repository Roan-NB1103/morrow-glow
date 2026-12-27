"""Housekeeping of the run records, apart from the pipelines.

dbt writes one directory per invocation to DBT_TARGET_PATH (manifest.json and
run_results.json: what ran and how each test ended), which the metadata
extractor and the Control Plane read. The run_history_maintenance job keeps
the newest MG_DBT_RUNS_KEEP of them (default 50; ADR-0014, decision 6) and
removes the others, once a day; `scripts/dagster.sh prune-runs` does the same
on demand.
"""

import os
import subprocess
import sys
from pathlib import Path

import dagster as dg

# scripts/dbt_runs.py: the read-only mounted copy in the container
# (scripts/entry.sh sets MG_DBT_RUNS_SCRIPT; the code location runs from a
# copy of src/ only), the one next to src/ elsewhere.
DBT_RUNS = Path(os.environ.get("MG_DBT_RUNS_SCRIPT") or Path(__file__).resolve().parents[2] / "scripts" / "dbt_runs.py")
# Run directories kept by default: about 50 days of the daily schedule.
DEFAULT_KEEP = 50
KEEP = int(os.environ.get("MG_DBT_RUNS_KEEP") or DEFAULT_KEEP)
# Upper bound for one prune; it lists and removes local directories only.
PRUNE_TIMEOUT_SECONDS = 300
# Characters of the prune's output kept in a failure and in the run log.
FAILURE_TAIL_CHARS = 500
LOG_TAIL_CHARS = 2000


@dg.op(description="Keep the newest dbt run directories, remove the others.")
def keep_newest_dbt_runs(context: dg.OpExecutionContext) -> None:
    root = os.environ["DBT_TARGET_PATH"]
    result = subprocess.run(
        [sys.executable, "-I", str(DBT_RUNS), "prune", "--keep", str(KEEP), root],
        capture_output=True,
        text=True,
        timeout=PRUNE_TIMEOUT_SECONDS,
        check=False,
    )
    if result.returncode != 0:
        raise dg.Failure(description=f"dbt_runs.py prune failed: {result.stderr.strip()[-FAILURE_TAIL_CHARS:]}")
    context.log.info(result.stdout.strip()[-LOG_TAIL_CHARS:])


@dg.job(
    name="run_history_maintenance",
    description=f"Run history maintenance: keep the newest {KEEP} dbt run records.",
)
def run_history_maintenance() -> None:
    keep_newest_dbt_runs()


run_history_maintenance_schedule = dg.ScheduleDefinition(
    name="run_history_maintenance_daily",
    job=run_history_maintenance,
    cron_schedule=os.environ.get("MG_MAINTENANCE_SCHEDULE") or "30 5 * * *",
    execution_timezone=os.environ.get("MG_SCHEDULE_TIMEZONE") or "UTC",
    default_status=dg.DefaultScheduleStatus.RUNNING,
    tags={"morrow-glow/trigger": "schedule"},
)
