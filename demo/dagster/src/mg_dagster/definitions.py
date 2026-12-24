"""Entry point of the code location: every Component under defs/, and the
pipeline that people and the Control Plane start by name."""

from pathlib import Path

import dagster as dg

# Builds Silver and Gold with dbt from the Bronze tables already loaded and
# runs every dbt test as an asset check, Bronze's source tests included
# (they are checks of the external Bronze assets, which a job cannot
# materialize). The Control Plane starts it by this name.
refresh_warehouse = dg.define_asset_job(
    name="refresh_warehouse",
    selection=dg.AssetSelection.all() | dg.AssetSelection.all_asset_checks(),
    description="Warehouse refresh: build Silver and Gold from Bronze with dbt and run every test.",
)


@dg.definitions
def defs() -> dg.Definitions:
    components = dg.load_from_defs_folder(path_within_project=Path(__file__).parent)
    return dg.Definitions.merge(components, dg.Definitions(jobs=[refresh_warehouse]))
