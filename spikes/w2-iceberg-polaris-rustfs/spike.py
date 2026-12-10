"""Iceberg round trip through Polaris on RustFS with PyIceberg (W2 spike).

Reads its connection settings from environment variables set by run.sh, creates a
namespace and a table, appends rows twice, reads them back, evolves the schema and
checks the snapshot history. Prints one "ok"/"not ok" line per step and exits 1 if any
step fails. Synthetic data only.
"""

from __future__ import annotations

import os
import sys

import pyarrow as pa
from pyiceberg.catalog import load_catalog
from pyiceberg.types import StringType

failures = 0


def step(description: str, condition: bool, detail: str = "") -> None:
    global failures
    if condition:
        print(f"ok - {description}")
    else:
        failures += 1
        print(f"not ok - {description} {detail}".rstrip())


env = os.environ
catalog = load_catalog(
    "polaris",
    type="rest",
    uri=f"http://127.0.0.1:{env['SPIKE_POLARIS_PORT']}/api/catalog",
    credential=f"{env['SPIKE_ROOT_ID']}:{env['SPIKE_ROOT_SECRET']}",
    scope="PRINCIPAL_ROLE:ALL",
    warehouse=env["SPIKE_CATALOG"],
    **{
        # stsUnavailable: Polaris refuses requests for vended credentials, and
        # PyIceberg asks for them by default; the client brings its own instead.
        "header.X-Iceberg-Access-Delegation": "",
        "s3.endpoint": f"http://127.0.0.1:{env['SPIKE_S3_PORT']}",
        "s3.access-key-id": env["SPIKE_S3_ACCESS_KEY"],
        "s3.secret-access-key": env["SPIKE_S3_SECRET_KEY"],
        "s3.region": "us-east-1",
        "s3.force-virtual-addressing": "false",
    },
)

catalog.create_namespace("spike")
step("namespace created", ("spike",) in catalog.list_namespaces())

rows = pa.table(
    {
        "id": pa.array([1, 2, 3], pa.int64()),
        "amount": pa.array([10.5, 20.0, 30.25], pa.float64()),
    }
)
table = catalog.create_table("spike.orders", schema=rows.schema)
step("table created", ("spike", "orders") in catalog.list_tables("spike"))

table.append(rows)
table.append(pa.table({"id": pa.array([4], pa.int64()), "amount": pa.array([5.0], pa.float64())}))
read = catalog.load_table("spike.orders").scan().to_arrow()
step("4 rows read back after two appends", read.num_rows == 4, f"(got {read.num_rows})")
step(
    "values survive the round trip",
    sorted(read.column("amount").to_pylist()) == [5.0, 10.5, 20.0, 30.25],
)

with table.update_schema() as update:
    update.add_column("note", StringType())
table = catalog.load_table("spike.orders")
step("schema evolution adds a column", "note" in table.schema().column_names)

snapshots = table.metadata.snapshots
step("two snapshots recorded", len(snapshots) == 2, f"(got {len(snapshots)})")
location = table.metadata.location
step(
    "table lives in the RustFS warehouse bucket",
    location.startswith(f"s3://{env['SPIKE_BUCKET']}/"),
    f"(location {location})",
)
print(f"# table location: {location}")
print(f"# metadata file: {table.metadata_location}")

sys.exit(1 if failures else 0)
