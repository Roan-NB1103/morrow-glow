"""W3 Iceberg writer spike: PyIceberg 0.12.0 and DuckDB 2.0.1 through Polaris on RustFS.

Runs inside the Playground's internal network (see compose.writer.yaml). Secrets
come from /run/secrets files, never from the environment or the command line.

Modes:
  offline   the container has no route to the internet (no DNS for public names)
  probe     one connection attempt to 192.0.2.1 (control for run.sh's capture)
  write     set up the bucket and catalog, then write and read tables with both
            candidates and check that each reads the other's tables (default)
  verify    after a restart of the stack: the tables and rows are still there
  licenses  print name, version, license and installed size of every package

Prints one "ok"/"not ok" line per check and exits 1 if any check fails.
Synthetic data only.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, "/opt/spike/site")

POLARIS = "http://polaris:8181"
S3_HOST = "rustfs:9000"
BUCKET = "warehouse"
CATALOG = os.environ.get("SPIKE_CATALOG", "writer_spike")
EXTENSIONS = "/opt/spike/duckdb-extensions"

failures = 0


def report(description: str, condition: bool, detail: str = "") -> None:
    global failures
    if condition:
        print(f"ok - {description}", flush=True)
    else:
        failures += 1
        print(f"not ok - {description} {detail}".rstrip(), flush=True)


def attempt(description: str, action):
    """Run action(); a raised exception is a failed check. Returns the result or None."""
    try:
        result = action()
    except Exception as error:  # noqa: BLE001 - every failure is reported, not raised
        report(description, False, f"({type(error).__name__}: {str(error)[:300]})")
        return None
    report(description, True)
    return result


def refused(description: str, action, needle: str) -> None:
    """The action must fail, with `needle` in the error message."""
    try:
        action()
    except Exception as error:  # noqa: BLE001
        text = f"{type(error).__name__}: {error}"
        report(description, needle.lower() in text.lower(), f"(unexpected error {text[:300]})")
        if needle.lower() in text.lower():
            print(f"#   refused with: {text[:200]}")
        return
    report(description, False, "(the request succeeded)")


def secret(name: str) -> str:
    with open(f"/run/secrets/{name}", encoding="utf-8") as handle:
        value = handle.read().strip()
    # The Playground generates [A-Za-z0-9] values; anything else would need
    # escaping in the DuckDB secret statements below.
    if not value.isalnum():
        raise SystemExit(f"error: secret {name} is not alphanumeric")
    return value


ROOT_SECRET = secret("polaris_root_secret")
S3_KEY = secret("rustfs_access_key")
S3_SECRET = secret("rustfs_secret_key")


# --- Polaris management API (urllib, no extra dependency) -----------------------


def token() -> str:
    form = urllib.parse.urlencode(
        {
            "grant_type": "client_credentials",
            "client_id": "root",
            "client_secret": ROOT_SECRET,
            "scope": "PRINCIPAL_ROLE:ALL",
        }
    ).encode()
    with urllib.request.urlopen(f"{POLARIS}/api/catalog/v1/oauth/tokens", data=form, timeout=10) as response:
        return json.load(response)["access_token"]


def management(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    request = urllib.request.Request(
        f"{POLARIS}/api/management/v1{path}",
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token()}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            text = response.read()
            return response.status, json.loads(text) if text else {}
    except urllib.error.HTTPError as error:
        return error.code, {}


# --- Clients -------------------------------------------------------------------


def pyiceberg_catalog(delegation: str = ""):
    from pyiceberg.catalog import load_catalog

    return load_catalog(
        "polaris",
        type="rest",
        uri=f"{POLARIS}/api/catalog",
        credential=f"root:{ROOT_SECRET}",
        scope="PRINCIPAL_ROLE:ALL",
        warehouse=CATALOG,
        **{
            # Polaris refuses requests for vended credentials (stsUnavailable), and
            # PyIceberg asks for them by default; the client brings its own.
            "header.X-Iceberg-Access-Delegation": delegation,
            "s3.endpoint": f"http://{S3_HOST}",
            "s3.access-key-id": S3_KEY,
            "s3.secret-access-key": S3_SECRET,
            "s3.region": "us-east-1",
            "s3.force-virtual-addressing": "false",
        },
    )


def duckdb_connection(delegation: str = "none"):
    import duckdb

    con = duckdb.connect(
        config={
            # Extensions only from the read-only, checksummed directory; never
            # downloaded or loaded implicitly.
            "extension_directory": EXTENSIONS,
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
        }
    )
    for extension in ("httpfs", "avro", "iceberg"):
        con.execute(f"LOAD {extension}")
    con.execute(
        "CREATE SECRET rustfs (TYPE s3, KEY_ID '%s', SECRET '%s', ENDPOINT '%s', "
        "URL_STYLE 'path', USE_SSL false, REGION 'us-east-1')" % (S3_KEY, S3_SECRET, S3_HOST)
    )
    con.execute(
        "CREATE SECRET polaris (TYPE iceberg, CLIENT_ID 'root', CLIENT_SECRET '%s', "
        "OAUTH2_SERVER_URI '%s/api/catalog/v1/oauth/tokens', OAUTH2_SCOPE 'PRINCIPAL_ROLE:ALL')"
        % (ROOT_SECRET, POLARIS)
    )
    con.execute(
        f"ATTACH '{CATALOG}' AS lake (TYPE iceberg, SECRET polaris, "
        f"URI '{POLARIS}/api/catalog', ACCESS_DELEGATION_MODE '{delegation}')"
    )
    return con


def scalar(con, sql: str):
    return con.execute(sql).fetchone()[0]


def ts(day: int) -> datetime:
    return datetime(2026, 1, day, 12, 0, tzinfo=timezone.utc)


# --- Modes ---------------------------------------------------------------------


def setup() -> None:
    import pyarrow.fs as pafs

    s3 = pafs.S3FileSystem(
        access_key=S3_KEY,
        secret_key=S3_SECRET,
        endpoint_override=S3_HOST,
        scheme="http",
        region="us-east-1",
        allow_bucket_creation=True,
    )
    attempt("warehouse bucket created in RustFS", lambda: s3.create_dir(BUCKET))

    catalog = {
        "catalog": {
            "name": CATALOG,
            "type": "INTERNAL",
            "properties": {"default-base-location": f"s3://{BUCKET}/{CATALOG}"},
            "storageConfigInfo": {
                "storageType": "S3",
                "allowedLocations": [f"s3://{BUCKET}/{CATALOG}/"],
                # Clients and Polaris are on the same network here.
                "endpoint": f"http://{S3_HOST}",
                "endpointInternal": f"http://{S3_HOST}",
                "pathStyleAccess": True,
                "stsUnavailable": True,
                "region": "us-east-1",
            },
        }
    }
    status, _ = management("POST", "/catalogs", catalog)
    report(f"catalog {CATALOG} created with stsUnavailable (HTTP {status})", status == 201)


def pyiceberg_writes() -> None:
    import pyarrow as pa
    from pyiceberg.partitioning import PartitionField, PartitionSpec
    from pyiceberg.schema import Schema
    from pyiceberg.transforms import IdentityTransform
    from pyiceberg.types import DoubleType, LongType, NestedField, StringType, TimestamptzType

    print("# PyIceberg 0.12.0")
    cat = pyiceberg_catalog()
    attempt("pyiceberg: namespace py created", lambda: cat.create_namespace("py"))
    schema = Schema(
        NestedField(1, "id", LongType(), required=False),
        NestedField(2, "ts", TimestamptzType(), required=False),
        NestedField(3, "amount", DoubleType(), required=False),
        NestedField(4, "region", StringType(), required=False),
    )
    spec = PartitionSpec(PartitionField(source_id=4, field_id=1000, transform=IdentityTransform(), name="region"))
    table = attempt(
        "pyiceberg: table py.orders created, partitioned by region",
        lambda: cat.create_table("py.orders", schema=schema, partition_spec=spec),
    )
    if table is None:
        return
    arrow_schema = table.schema().as_arrow()

    def rows(ids, days, amounts, regions):
        return pa.table(
            {"id": ids, "ts": [ts(d) for d in days], "amount": amounts, "region": regions}, schema=arrow_schema
        )

    attempt(
        "pyiceberg: first append (3 rows, 2 partitions)",
        lambda: table.append(rows([1, 2, 3], [1, 2, 3], [10.5, 20.0, 30.25], ["eu", "us", "eu"])),
    )
    attempt("pyiceberg: second append (2 rows)", lambda: table.append(rows([4, 5], [4, 5], [5.0, 7.5], ["us", "jp"])))
    attempt("pyiceberg: delete id = 2 (copy-on-write)", lambda: table.delete("id == 2"))
    attempt(
        "pyiceberg: schema evolution adds column note",
        lambda: table.update_schema().add_column("note", StringType()).commit(),
    )
    back = cat.load_table("py.orders").scan().to_arrow()
    report("pyiceberg: 4 rows read back", back.num_rows == 4, f"(got {back.num_rows})")
    report(
        "pyiceberg: values unchanged",
        sorted(back.column("amount").to_pylist()) == [5.0, 7.5, 10.5, 30.25],
        f"(got {sorted(back.column('amount').to_pylist())})",
    )
    loaded = cat.load_table("py.orders")
    print(f"#   format-version {loaded.metadata.format_version}, snapshots {len(loaded.metadata.snapshots)}")
    print(f"#   location {loaded.metadata.location}")
    report(
        "pyiceberg: table lives in the RustFS warehouse bucket",
        loaded.metadata.location.startswith(f"s3://{BUCKET}/{CATALOG}/"),
    )

    # Vended credentials are refused: the catalog has no STS to vend from.
    vended = pyiceberg_catalog("vended-credentials")
    refused(
        "pyiceberg: Polaris refuses to create a table with vended credentials",
        lambda: vended.create_table("py.vended", schema=schema),
        "Forbidden",
    )
    refused(
        "pyiceberg: Polaris refuses to load a table with vended credentials",
        lambda: vended.load_table("py.orders"),
        "Forbidden",
    )


def duckdb_writes() -> None:
    print("# DuckDB 2.0.1 with the iceberg extension")
    con = attempt("duckdb: extensions load offline from the checksummed directory; catalog attached", duckdb_connection)
    if con is None:
        return
    print(f"#   extensions loaded: {con.execute('SELECT list(extension_name ORDER BY 1) FROM duckdb_extensions() WHERE loaded').fetchone()[0]}")
    attempt("duckdb: CREATE SCHEMA lake.ddb", lambda: con.execute("CREATE SCHEMA lake.ddb"))
    attempt(
        "duckdb: CREATE TABLE lake.ddb.events",
        lambda: con.execute(
            "CREATE TABLE lake.ddb.events (id BIGINT, ts TIMESTAMPTZ, amount DOUBLE, region VARCHAR)"
        ),
    )
    attempt(
        "duckdb: INSERT 3 rows",
        lambda: con.execute(
            "INSERT INTO lake.ddb.events VALUES "
            "(1, TIMESTAMPTZ '2026-01-01 12:00:00+00', 10.5, 'eu'), "
            "(2, TIMESTAMPTZ '2026-01-02 12:00:00+00', 20.0, 'us'), "
            "(3, TIMESTAMPTZ '2026-01-03 12:00:00+00', 30.25, 'eu')"
        ),
    )
    attempt(
        "duckdb: INSERT 2 more rows",
        lambda: con.execute(
            "INSERT INTO lake.ddb.events VALUES "
            "(4, TIMESTAMPTZ '2026-01-04 12:00:00+00', 5.0, 'us'), "
            "(5, TIMESTAMPTZ '2026-01-05 12:00:00+00', 7.5, 'jp')"
        ),
    )
    attempt("duckdb: DELETE id = 2 (positional delete)", lambda: con.execute("DELETE FROM lake.ddb.events WHERE id = 2"))
    attempt("duckdb: UPDATE id = 1", lambda: con.execute("UPDATE lake.ddb.events SET amount = 11.0 WHERE id = 1"))
    attempt("duckdb: ALTER TABLE adds column note", lambda: con.execute("ALTER TABLE lake.ddb.events ADD COLUMN note VARCHAR"))
    count = attempt("duckdb: read back", lambda: scalar(con, "SELECT count(*) FROM lake.ddb.events"))
    total = scalar(con, "SELECT sum(amount) FROM lake.ddb.events")
    report("duckdb: 4 rows with the updated values", (count, total) == (4, 53.75), f"(got {count}, {total})")

    # DuckDB writes into the partitioned table PyIceberg created.
    attempt(
        "duckdb: INSERT into the partitioned table py.orders written by PyIceberg",
        lambda: con.execute(
            "INSERT INTO lake.py.orders (id, ts, amount, region) "
            "VALUES (6, TIMESTAMPTZ '2026-01-06 12:00:00+00', 1.25, 'jp')"
        ),
    )
    count = attempt("duckdb: reads py.orders", lambda: scalar(con, "SELECT count(*) FROM lake.py.orders"))
    report("duckdb: py.orders has 5 rows (4 from PyIceberg, 1 from DuckDB)", count == 5, f"(got {count})")
    con.close()

    refused(
        "duckdb: Polaris refuses to create a table with vended credentials",
        lambda: duckdb_connection("vended_credentials").execute(
            "CREATE TABLE lake.ddb.vended (id BIGINT)"
        ),
        "forbidden",
    )


def cross_reads() -> None:
    print("# Each candidate reads the other's tables")
    cat = pyiceberg_catalog()
    events = attempt("pyiceberg: loads ddb.events written by DuckDB", lambda: cat.load_table("ddb.events"))
    if events is not None:
        print(f"#   ddb.events format-version {events.metadata.format_version}, snapshots {len(events.metadata.snapshots)}")
        back = attempt("pyiceberg: scans ddb.events (with DuckDB's positional deletes)", lambda: events.scan().to_arrow())
        if back is not None:
            report(
                "pyiceberg: sees DuckDB's delete, update and new column",
                (back.num_rows, sorted(back.column("amount").to_pylist()), "note" in back.column_names)
                == (4, [5.0, 7.5, 11.0, 30.25], True),
                f"(got {back.num_rows} rows, {sorted(back.column('amount').to_pylist())}, columns {back.column_names})",
            )
    orders = attempt("pyiceberg: scans py.orders after DuckDB's insert", lambda: cat.load_table("py.orders").scan().to_arrow())
    if orders is not None:
        report("pyiceberg: py.orders has 5 rows", orders.num_rows == 5, f"(got {orders.num_rows})")
    namespaces = sorted(cat.list_namespaces())
    report("both namespaces listed in Polaris", namespaces == [("ddb",), ("py",)], f"(got {namespaces})")


def stored_objects() -> None:
    import pyarrow.fs as pafs

    s3 = pafs.S3FileSystem(
        access_key=S3_KEY, secret_key=S3_SECRET, endpoint_override=S3_HOST, scheme="http", region="us-east-1"
    )
    files = s3.get_file_info(pafs.FileSelector(f"{BUCKET}/{CATALOG}", recursive=True))
    for table in ("py/orders", "ddb/events"):
        mine = [f for f in files if f"/{table}/" in f.path and f.type == pafs.FileType.File]
        data = [f for f in mine if "/data/" in f.path and f.path.endswith(".parquet")]
        metadata = [f for f in mine if f.path.endswith(".metadata.json")]
        print(f"#   {table}: {len(data)} Parquet data files, {len(metadata)} metadata files, {len(mine)} objects")
        report(f"RustFS holds Parquet data and metadata files of {table}", bool(data) and bool(metadata))


def verify() -> None:
    print("# After a restart of the stack")
    cat = pyiceberg_catalog()
    tables = sorted(cat.list_tables("py") + cat.list_tables("ddb"))
    report("tables still listed", tables == [("ddb", "events"), ("py", "orders")], f"(got {tables})")
    rows = {name: cat.load_table(name).scan().to_arrow().num_rows for name in ("py.orders", "ddb.events")}
    report("rows still there (py.orders 5, ddb.events 4)", rows == {"py.orders": 5, "ddb.events": 4}, f"(got {rows})")
    con = duckdb_connection()
    count = scalar(con, "SELECT count(*) FROM lake.ddb.events")
    report("duckdb reads ddb.events after the restart", count == 4, f"(got {count})")


def licenses() -> None:
    from importlib import metadata

    for dist in sorted(metadata.distributions(path=["/opt/spike/site"]), key=lambda d: d.metadata["Name"].lower()):
        meta = dist.metadata
        license_ = meta.get("License-Expression") or ""
        if not license_:
            classifiers = [c.split(" :: ")[-1] for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
            license_ = "; ".join(classifiers) or (meta.get("License") or "").splitlines()[0][:60]
        size = sum(os.path.getsize(f.locate()) for f in dist.files or [] if os.path.isfile(f.locate()))
        print(f"{meta['Name']}|{dist.version}|{license_}|{size / 1e6:.1f} MB")


mode = sys.argv[1] if len(sys.argv) > 1 else "write"
if mode == "offline":
    try:
        socket.getaddrinfo("extensions.duckdb.org", 443)
        resolved = True
    except OSError:
        resolved = False
    report("no route to the internet: extensions.duckdb.org does not resolve", not resolved)
elif mode == "probe":
    # Control for run.sh's capture: one deliberate attempt to a documentation address.
    try:
        socket.create_connection(("192.0.2.1", 9), timeout=1).close()
    except OSError:
        pass
elif mode == "write":
    setup()
    pyiceberg_writes()
    duckdb_writes()
    cross_reads()
    stored_objects()
elif mode == "verify":
    verify()
elif mode == "licenses":
    licenses()
else:
    raise SystemExit(f"usage: writer.py [offline|probe|write|verify|licenses], got {mode}")
sys.exit(1 if failures else 0)
