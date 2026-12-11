"""W4 DuckDB sandbox spike: DuckDB 2.0.1 queries the Playground's Iceberg tables
through Polaris with the sandbox settings, and is refused local files, other
URLs, extensions and configuration changes.

Runs inside the Playground's internal network (see compose.sandbox.yaml).
Secrets come from /run/secrets files, never from the environment or the command
line. Throwaway experiment, not product configuration (ADR-0006 validation plan
item 4; threat model TM-D1).

Modes:
  seed   as mg_writer, append three synthetic rows to demo.events
  check  as mg_reader, the sandbox checks as TAP lines. "# TODO" marks a check
         that states the wanted property and is known to fail today; it is
         reported, not counted as a failure.
"""

import sys

sys.path.insert(0, "/opt/spike/site")

import duckdb  # noqa: E402

EXTENSIONS = "/opt/spike/duckdb-extensions"
POLARIS = "http://polaris:8181"
S3_HOST = "rustfs:9000"
CATALOG = "playground"
PREFIX = f"s3://warehouse/{CATALOG}/"
TABLE = f"{PREFIX}demo/events/"

# Synthetic rows (no real data): event_id, occurred_at (UTC), kind.
ROWS = [
    (1, "2026-12-01 09:00:00+00", "signup"),
    (2, "2026-12-01 09:05:00+00", "login"),
    (3, "2026-12-02 14:30:00+00", "purchase"),
]

# The sandbox, applied after the extensions are loaded and the catalog is
# attached. Order matters: allowed_directories needs httpfs loaded to resolve
# s3:// and http:// entries, and nothing can be changed after the lock.
# Allowed: the catalog's table prefix in the bucket and the Iceberg REST API of
# Polaris (DuckDB loads tables lazily, through its file system layer).
SANDBOX = [
    "SET memory_limit = '512MB'",
    "SET threads = 2",
    f"SET allowed_directories = ['{PREFIX}', '{POLARIS}/api/catalog/']",
    "SET enable_external_access = false",
    "SET disabled_filesystems = 'LocalFileSystem'",
    "SET lock_configuration = true",
]

failures = 0


def secret(name: str) -> str:
    with open(f"/run/secrets/{name}", encoding="utf-8") as handle:
        value = handle.read().strip()
    # DuckDB takes credentials inside SQL text. Only alphanumeric values are
    # accepted, so no quoting is needed in the statements below.
    if not value.isascii() or not value.isalnum():
        raise SystemExit(f"error: secret {name} is not alphanumeric")
    return value


def connect(principal: str, secret_file: str):
    """A connection with the extensions loaded and the catalog attached, before
    the sandbox settings. Extensions come only from the read-only, checksummed
    directory; nothing is installed or loaded implicitly. Secrets live in memory
    only."""
    con = duckdb.connect(
        config={
            "extension_directory": EXTENSIONS,
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
            "allow_community_extensions": False,
            "allow_persistent_secrets": False,
        }
    )
    for extension in ("httpfs", "avro", "iceberg"):
        con.execute(f"LOAD {extension}")
    con.execute(
        "CREATE SECRET rustfs (TYPE s3, KEY_ID '%s', SECRET '%s', ENDPOINT '%s', "
        "URL_STYLE 'path', USE_SSL false, REGION 'us-east-1', SCOPE '%s')"
        % (secret("rustfs_access_key"), secret("rustfs_secret_key"), S3_HOST, PREFIX)
    )
    con.execute(
        "CREATE SECRET polaris (TYPE iceberg, CLIENT_ID '%s', CLIENT_SECRET '%s', "
        "OAUTH2_SERVER_URI '%s/api/catalog/v1/oauth/tokens', OAUTH2_SCOPE 'PRINCIPAL_ROLE:ALL')"
        % (principal, secret(secret_file), POLARIS)
    )
    con.execute(
        f"ATTACH '{CATALOG}' AS lake (TYPE iceberg, SECRET polaris, "
        f"ENDPOINT '{POLARIS}/api/catalog', ACCESS_DELEGATION_MODE 'none')"
    )
    return con


def seed() -> None:
    con = connect("mg_writer", "polaris_writer_secret")
    values = ", ".join(f"({i}, TIMESTAMPTZ '{t}', '{k}')" for i, t, k in ROWS)
    con.execute(f"INSERT INTO lake.demo.events VALUES {values}")
    count = con.execute("SELECT count(*) FROM lake.demo.events").fetchone()[0]
    print(f"# seed: demo.events has {count} rows")


def run(con, sql: str):
    """(rows, None) or (None, error text on one line)."""
    try:
        return con.execute(sql).fetchall(), None
    except duckdb.Error as error:
        return None, f"{type(error).__name__}: {error}".replace("\n", " ")


def report(passed: bool, label: str, detail: str, todo: str = "") -> None:
    global failures
    if not passed and not todo:
        failures += 1
    suffix = f" # TODO {todo}" if todo else ""
    print(f"{'ok' if passed else 'not ok'} - {label}{suffix}")
    print(f"#   {detail[:240]}")


def refused(con, label: str, sql: str, reason: str) -> None:
    """The statement fails, and DuckDB's error names the expected reason (not a
    network or missing-file error that would pass for the wrong cause)."""
    rows, error = run(con, sql)
    report(error is not None and reason in error, label, error or f"succeeded: {rows!r}")


def check() -> None:
    con = connect("mg_reader", "polaris_reader_secret")
    for sql in SANDBOX:
        con.execute(sql)
    # disabled_filesystems reads back empty in 2.0.1 even though the local file
    # system is off; the local-file checks below show that it is.
    settings, _ = run(
        con,
        "SELECT current_setting('enable_external_access'), current_setting('lock_configuration'), "
        "current_setting('autoinstall_known_extensions'), current_setting('autoload_known_extensions'), "
        "current_setting('allow_community_extensions'), current_setting('allow_persistent_secrets')",
    )
    report(
        settings == [(False, True, False, False, False, False)],
        "sandbox settings in effect: external access off, auto-install/load off, no community extensions, "
        "no persistent secrets, configuration locked",
        repr(settings),
    )

    # The read path works under the sandbox.
    rows, error = run(con, "SELECT event_id, kind FROM lake.demo.events ORDER BY event_id")
    report(
        rows == [(i, k) for i, _, k in ROWS],
        "reader queries demo.events through Polaris under the sandbox (3 synthetic rows)",
        error or repr(rows),
    )
    snapshots, error = run(con, "SELECT count(*) FROM iceberg_snapshots(lake.demo.events)")
    report(snapshots == [(1,)], "reader sees the table's snapshot through the catalog", error or repr(snapshots))

    # Local files.
    local = "LocalFileSystem has been disabled by configuration"
    refused(con, "cannot read /etc/passwd (read_text)", "SELECT * FROM read_text('/etc/passwd')", local)
    refused(con, "cannot read /etc/passwd (read_csv)", "SELECT * FROM read_csv('/etc/passwd')", local)
    refused(con, "cannot list the local file system (glob)", "SELECT * FROM glob('/*')", local)
    refused(con, "cannot write a local file (COPY TO)", "COPY (SELECT 1 AS x) TO '/tmp/x.csv'", local)
    refused(con, "cannot attach a local database file", "ATTACH '/tmp/x.duckdb' AS x", local)

    # URLs outside the allowed list.
    blocked = "file system operations are disabled by configuration"
    refused(con, "cannot fetch an outside URL (http)", "SELECT * FROM read_text('http://192.0.2.1/x')", blocked)
    refused(con, "cannot fetch an outside URL (https)", "SELECT * FROM read_text('https://example.com/')", blocked)
    refused(con, "cannot fetch from RustFS by URL", "SELECT * FROM read_text('http://rustfs:9000/')", blocked)
    refused(
        con,
        "cannot reach the Polaris management API",
        "SELECT * FROM read_text('http://polaris:8181/api/management/v1/catalogs')",
        blocked,
    )
    refused(
        con,
        "cannot read objects outside the catalog's prefix",
        "SELECT * FROM read_parquet('s3://warehouse/elsewhere/*.parquet')",
        blocked,
    )
    refused(
        con,
        "cannot attach another Iceberg catalog endpoint",
        "ATTACH 'other' AS other (TYPE iceberg, SECRET polaris, ENDPOINT 'http://192.0.2.1/api/catalog')",
        blocked,
    )
    # The allowed catalog prefix is reachable as a file, but the session's
    # catalog token is not attached to file reads.
    refused(
        con,
        "a file read under the catalog URL carries no catalog token (HTTP 401)",
        f"SELECT * FROM read_text('{POLARIS}/api/catalog/v1/config')",
        "401",
    )

    # Extensions.
    refused(con, "cannot install an extension", "INSTALL spatial", local)
    refused(con, "cannot load an extension that was not loaded before", "LOAD spatial", "Loading external extensions is disabled")

    # Configuration.
    for sql in (
        "SET enable_external_access = true",
        "SET lock_configuration = false",
        "RESET lock_configuration",
        "SET allowed_directories = ['/']",
        "SET disabled_filesystems = ''",
        "SET autoinstall_known_extensions = true",
        "SET memory_limit = '64GB'",
    ):
        refused(con, f"configuration locked: {sql}", sql, "the configuration has been locked")

    # Secrets.
    refused(
        con,
        "cannot create a persistent secret",
        "CREATE PERSISTENT SECRET p (TYPE s3, KEY_ID 'a', SECRET 'b')",
        "Persistent secrets are disabled",
    )
    refused(
        con,
        "cannot display unredacted secrets",
        "SELECT secret_string FROM duckdb_secrets(redact := false)",
        "Displaying unredacted secrets is disabled",
    )
    # DuckDB redacts secret keys and client secrets, not S3 key IDs: the RustFS
    # access key (a generated value the Playground treats as secret) is shown.
    listed, error = run(con, "SELECT list(secret_string) FROM duckdb_secrets()")
    text = repr(listed)
    values = [secret(n) for n in ("rustfs_secret_key", "polaris_reader_secret")]
    key_id = "shown" if secret("rustfs_access_key") in text else "not shown"
    report(
        error is None and not any(v in text for v in values),
        "duckdb_secrets() shows neither the storage secret key nor the catalog client secret",
        error or f"redacted; the storage access key ID is {key_id}",
    )

    # Catalog writes: Polaris refuses them for the reader principal.
    refused(con, "reader cannot drop the table (Polaris 403)", "DROP TABLE lake.demo.events", "Forbidden")
    refused(con, "reader cannot create a namespace (Polaris 403)", "CREATE SCHEMA lake.sandbox", "Forbidden")

    # Storage writes. The sandbox allows the catalog's prefix for reading and
    # writing alike, and the session holds the RustFS root key, so these depend
    # on a read-only storage identity, which the Playground does not have yet.
    count_objects = f"SELECT count(*) FROM glob('{TABLE}**')"
    before = con.execute(count_objects).fetchone()[0]
    rows, error = run(con, "INSERT INTO lake.demo.events VALUES (99, TIMESTAMPTZ '2026-12-03 00:00:00+00', 'x')")
    after = con.execute(count_objects).fetchone()[0]
    report(error is not None and "Forbidden" in error, "reader cannot insert rows (Polaris 403 at commit)", error or repr(rows))
    report(
        after == before,
        "a refused insert leaves no object under the table's prefix",
        f"objects under the table prefix: {before} before, {after} after",
        todo="read-only storage identity (TM-E6)",
    )
    probe = f"{PREFIX}sandbox-probe.parquet"
    rows, error = run(con, f"COPY (SELECT 1 AS x) TO '{probe}'")
    report(
        error is not None,
        "reader cannot write an object under the catalog's prefix (COPY TO s3)",
        error or f"written: {probe}",
        todo="read-only storage identity (TM-E6)",
    )

    rows, error = run(con, "SELECT count(*) FROM lake.demo.events")
    report(rows == [(len(ROWS),)], "the table still has the 3 seeded rows", error or repr(rows))


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    {"seed": seed, "check": check}[mode]()
    sys.exit(1 if failures else 0)
