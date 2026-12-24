"""The demo's dbt project as a Dagster component that keeps dbt's run
directories bounded."""

import importlib.util
import os
from collections.abc import Iterator
from pathlib import Path

import dagster as dg
from dagster_dbt import DbtCliResource, DbtProjectComponent

# scripts/dbt_runs.py: in the container the read-only mounted copy
# (scripts/entry.sh sets MG_DBT_RUNS_SCRIPT; the code location itself runs
# from a copy of src/ only), elsewhere the one next to src/.
_DBT_RUNS = Path(
    os.environ.get("MG_DBT_RUNS_SCRIPT") or Path(__file__).resolve().parents[2] / "scripts" / "dbt_runs.py"
)
# Run directories to keep before a dbt invocation adds its own: 50 in all
# afterwards (ADR-0014, decision 6).
KEEP_BEFORE_RUN = 49


def _dbt_runs():
    spec = importlib.util.spec_from_file_location("mg_dbt_runs", _DBT_RUNS)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(_DBT_RUNS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WarehouseDbtProject(DbtProjectComponent):
    """Before each dbt invocation, keeps the newest 49 run directories in
    DBT_TARGET_PATH, so that with the new one at most 50 remain. It runs in
    the run itself, however the run was started: `scripts/dagster.sh launch`,
    the Control Plane's runs API, or a retry by the daemon."""

    def execute(self, context: dg.AssetExecutionContext, dbt: DbtCliResource) -> Iterator:
        root = os.environ.get("DBT_TARGET_PATH")
        if root:
            result = _dbt_runs().prune(Path(root), KEEP_BEFORE_RUN)
            if result["removed"]:
                context.log.info(f"removed {len(result['removed'])} old dbt run directories")
        yield from super().execute(context, dbt)
