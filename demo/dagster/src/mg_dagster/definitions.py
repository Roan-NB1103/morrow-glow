"""Entry point of the code location: the dbt project (defs/), the Bronze
ingestion, the retail pipeline with its (stopped) schedule, and the run history
maintenance."""

import os
from pathlib import Path

import dagster as dg

from mg_dagster.bronze import bronze_ingestion
from mg_dagster.maintenance import run_history_maintenance, run_history_maintenance_schedule

# The pipeline: load the new landing batches into Bronze (dlt), build Silver
# and Gold from Bronze (dbt), run every dbt test as an asset check. Started
# by people through the Control Plane, or from the
# command line (scripts/dagster.sh launch). A failed run is retried up to
# twice from the assets that failed (instance/dagster.yaml).
retail_daily = dg.define_asset_job(
    name="retail_daily",
    selection=dg.AssetSelection.all() | dg.AssetSelection.all_asset_checks(),
    description="Retail daily load: load new batches into Bronze, build Silver and Gold, run every test.",
    tags={"dagster/retry_strategy": "FROM_ASSET_FAILURE"},
)

# Stopped until v1.0.0 (founder, 2026-12-30): until then the platform runs on a
# person's own computer, and people start runs by hand.
retail_daily_schedule = dg.ScheduleDefinition(
    name="retail_daily_schedule",
    job=retail_daily,
    cron_schedule=os.environ.get("MG_PIPELINE_SCHEDULE") or "0 6 * * *",
    execution_timezone=os.environ.get("MG_SCHEDULE_TIMEZONE") or "UTC",
    default_status=dg.DefaultScheduleStatus.STOPPED,
    tags={"morrow-glow/trigger": "schedule"},
)


@dg.definitions
def defs() -> dg.Definitions:
    components = dg.load_from_defs_folder(path_within_project=Path(__file__).parent)
    return dg.Definitions.merge(
        components,
        dg.Definitions(
            assets=[bronze_ingestion],
            jobs=[retail_daily, run_history_maintenance],
            schedules=[retail_daily_schedule, run_history_maintenance_schedule],
        ),
    )
