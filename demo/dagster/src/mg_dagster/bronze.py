"""Bronze: the dlt ingestion (demo/ingestion/ingest.py) as Dagster assets.

One asset per Bronze table, keyed as dbt names its sources (bronze/raw_<table>,
bronze/mg_load_commits), so the dbt models depend on them. Materializing them
runs `ingest.py sync`: every batch in the landing directory that Bronze does
not fully hold yet is loaded, oldest first (demo/ingestion/README.md). The
command runs in the code location's container as the catalog principal
mg_writer, with the ingestion's own packages (mounted read-only), the same
settings as demo/ingestion/compose.ingest.yaml, and its run report per dlt load
in the dlt-runs volume.
"""

import json
import os
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Iterator
from pathlib import Path

import dagster as dg

# The ingestion's directory: mounted at MG_INGESTION_DIR in the container,
# next to demo/dagster elsewhere (definitions only, e.g. `dg check defs`).
# Last lines of ingest.py's stderr repeated as Dagster events, enough for a
# failure's cause; the whole output stays in the run's captured logs.
STDERR_EVENT_LINES = 20

INGESTION_DIR = Path(os.environ.get("MG_INGESTION_DIR") or Path(__file__).resolve().parents[3] / "ingestion")
COMMIT_TABLE = "mg_load_commits"  # ingest.py's commit records (ADR-0016, decision 7)
TIMEOUT = 1800


def _tables() -> tuple[str, list[str]]:
    """Bronze's namespace and its table names, from the ingestion's configuration."""
    bronze = tomllib.loads((INGESTION_DIR / "bronze.toml").read_text())["bronze"]
    tables = [f"{bronze['table_prefix']}{table}" for table in bronze["tables"]]
    return bronze["dataset"], [*tables, COMMIT_TABLE]


NAMESPACE, TABLES = _tables()
SPECS = [
    dg.AssetSpec(
        key=dg.AssetKey([NAMESPACE, table]),
        group_name="bronze",
        kinds={"dlt", "iceberg"},
        # A table appears with the first batch that has rows for it.
        skippable=True,
        description=(
            "Commit records of the Bronze loads." if table == COMMIT_TABLE else f"Bronze table {NAMESPACE}.{table}."
        ),
    )
    for table in TABLES
]


def _ingest(context: dg.AssetExecutionContext, command: str) -> dict:
    """Runs `ingest.py COMMAND` with the ingestion's packages and settings; its JSON output."""
    with tempfile.TemporaryDirectory(prefix="ingest-") as home:
        env = {
            "PATH": os.environ["PATH"],
            "HOME": home,
            "PYTHONPATH": os.environ["MG_INGEST_SITE_DIR"],
            "PYTHONDONTWRITEBYTECODE": "1",
            "MG_LANDING_DIR": os.environ["MG_LANDING_DIR"],
            "MG_SECRETS_DIR": "/run/secrets",
            "MG_DLT_RUNS_DIR": os.environ["MG_DLT_RUNS_DIR"],
            "RUNTIME__DLTHUB_TELEMETRY": "false",
            "DLT_USE_JSON": "simplejson",
        }
        result = subprocess.run(
            ["python3", "-s", str(INGESTION_DIR / "ingest.py"), command],
            cwd=INGESTION_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            check=False,
        )
    # The step's raw output (the run page's "Raw output"): what ingest.py
    # reported, as it wrote it; its last lines also become events.
    sys.stdout.write(f"$ ingest.py {command}\n{result.stdout}")
    sys.stderr.write(result.stderr)
    sys.stdout.flush()
    sys.stderr.flush()
    for line in result.stderr.strip().splitlines()[-STDERR_EVENT_LINES:]:
        context.log.info(line)
    if result.returncode != 0:
        last = (result.stderr.strip().splitlines() or ["no output"])[-1]
        raise dg.Failure(description=f"ingest.py {command} failed (exit {result.returncode}): {last}")
    return json.loads(result.stdout)


@dg.multi_asset(specs=SPECS, name="bronze_ingestion", can_subset=False)
def bronze_ingestion(context: dg.AssetExecutionContext) -> Iterator[dg.MaterializeResult]:
    summary = _ingest(context, "sync")
    loaded = [entry["batch"] for entry in summary.get("loaded", [])]
    # Rows this run appended, per table (bronze.raw_<table>).
    appended: dict[str, int] = {}
    for entry in summary.get("loaded", []):
        for name, rows in entry.get("loaded", {}).items():
            appended[name] = appended.get(name, 0) + rows
    context.log.info(f"loaded {len(loaded)} batch(es): {', '.join(map(str, loaded)) or 'none new'}")
    tables = _ingest(context, "status")["tables"]
    for table in TABLES:
        key = dg.AssetKey([NAMESPACE, table])
        if table == COMMIT_TABLE:
            if tables:
                yield dg.MaterializeResult(
                    asset_key=key,
                    metadata={"commit_records_filled": len(summary.get("commit_records_filled", []))},
                )
            continue
        held = tables.get(f"{NAMESPACE}.{table}")
        if held is not None:
            yield dg.MaterializeResult(
                asset_key=key,
                metadata={
                    "rows": held["rows"],
                    "rows_appended": appended.get(f"{NAMESPACE}.{table}", 0),
                    "snapshot_id": dg.MetadataValue.text(str(held["snapshot_id"])),
                    "batches_loaded": len(loaded),
                },
            )
