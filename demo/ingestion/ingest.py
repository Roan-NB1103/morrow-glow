#!/usr/bin/env python3
"""Load the synthetic retail batches into Bronze Iceberg tables with dlt.

Input: the landing directory that demo/generator/generate.py writes
(<table>/<YYYY-MM-DD>.jsonl and _manifests/<YYYY-MM-DD>.json).
Output: one Iceberg table per source table, `<dataset>.<table_prefix><table>`,
created and appended through the Polaris REST catalog (PyIceberg), with data
files in the RustFS bucket. ADR-0006 (writers), ADR-0012 (layout).

Bronze keeps every source row as it arrived:
  * values keep their JSON types: strings stay strings (timestamps and money
    included), integers stay integers; dlt's type detection is switched off;
  * duplicates and superseded versions stay; cleaning happens in Silver;
  * each row gets provenance columns: _mg_batch_date, _mg_source_file,
    _mg_source_line and _mg_source_sha256 (besides dlt's _dlt_load_id, _dlt_id);
  * each row gets _mg_capture, the capture mode that bronze.toml declares for
    its table ([capture]) when it was loaded: "timestamp" (each row is the
    whole source row as of its updated_at; deletes are not visible) or
    "change_log" (each row is one change event, deletes included). Silver
    reads the mode of each row from here, not from the configuration, because
    a table's mode can change between loads;
  * rows of change-log tables are change events (ADR-0016: Bronze is an
    append-only change log, deletes included) and also get _mg_op, _mg_seq,
    _mg_source_ts and _mg_tx_id, from the source columns change_op, change_seq
    and updated_at and the batch date. The source columns stay as they are;
  * rows of a full load (the manifest's "full_load": every row of the table as
    of a time, as AWS DMS's full load or Airbyte's refresh) get _mg_capture
    "full_load" and _mg_full_load_at, that time. Silver reads a key that the
    full load does not have as deleted at that time.

Before anything is loaded, every file of the batch is checked against its
manifest (SHA-256 and row count), and the manifest must be labeled synthetic.
The files to be loaded must match the declared capture modes: a table declared
change_log must be listed under the manifest's "cdc", and a table declared
timestamp must not be (its deletes would be lost). Every row of such a file is
checked too: a key (the declared column, a non-empty string or an integer)
and a UTC updated_at; in a change-log table also an operation (insert, update
or delete) and a sequence number that no other change of the batch has.
bronze.toml declares how the source delivers now: load, sync and status apply
it to the files that Bronze does not hold yet, and files already in Bronze
keep the mode recorded with their rows, so a table can switch modes. A switch
starts with a full load: a file whose table's latest load in Bronze is in the
other mode is refused unless it is a full load (Airbyte's refresh after a sync
mode change, Debezium's initial snapshot). A full load is accepted under
either mode; each of its rows is checked for a key and a UTC updated_at no
later than the full load's time. batches applies the declaration to every
batch, as for an empty Bronze.

Commands:
  batches [--landing DIR]    List the batches whose manifest and files check out
                             against the current declaration.
  load [--landing DIR] --batch YYYY-MM-DD
                             Check one batch, then append the files of it that
                             Bronze does not hold yet.
  sync [--landing DIR]       Load every batch that Bronze does not fully hold,
                             oldest first; stop at the first problem.
  status [--landing DIR]     Compare each batch with what Bronze holds.
  check-config               Validate bronze.toml.
  schema                     Print the JSON Schema of bronze.toml.

Loading is idempotent per source file: what Bronze holds is read from its own
provenance columns (rows per source file and SHA-256), and a file whose rows are
all there is skipped. A file of which Bronze holds only some rows, too many, or
rows of another version is a conflict: nothing of that batch is loaded, and the
command exits 1. Run one load at a time (README.md, "Incremental load").

--landing defaults to $MG_LANDING_DIR. Secrets are named in bronze.toml (`*_ref`) and read from files in
MG_SECRETS_DIR (default /run/secrets), never from the configuration.

Run reports (ADR-0014): with --runs-dir (default: $MG_DLT_RUNS_DIR; none if
unset), each dlt load that succeeds leaves <runs dir>/<pipeline>/<load id>/ with
load.json (this script's report: tables, rows, source files, times) and dlt's
schema as JSON (<schema>.schema.json), for the metadata extractor
(connectors/dlt). The directory appears complete or not at all. A load that
fails or is killed leaves no report.

Commit records (ADR-0016 decision 7): the Iceberg table <dataset>.mg_load_commits
holds, per load and Bronze table, the snapshot that committed the load's rows
and its commit time, for Silver's record time. Each record is read from the
table's own metadata: the one append snapshot whose added data files hold the
load's rows. `load` and `sync` write the records of each load right after it,
and first fill those of any earlier load that has none (a crash between a data
commit and its record). `status` lists the loads that have none.

Exit codes: 0 ok, 1 a problem (invalid configuration, a batch that fails its
checks), 2 could not run (for example the catalog is unreachable).
The checks and the configuration need only the standard library; `load`,
`sync` and `status` import PyIceberg, and `load` and `sync` also dlt. Python 3.11+.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import tempfile
import tomllib
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
# Exit status for a usage error or a run that could not start (as Rust's EXIT_USAGE).
EXIT_USAGE = 2
# Indentation of printed JSON, for people to read.
JSON_INDENT = 2
DEFAULT_CONFIG = HERE / "bronze.toml"
# Version 2 adds [capture], the capture mode and key of each table.
CONFIG_SCHEMA_VERSION = 2
LANDING_FORMAT = "synthetic-retail-v1"
SOURCE_TABLES = ("stores", "products", "customers", "orders", "order_items", "payments", "returns")
PROVENANCE_COLUMNS = ("_mg_batch_date", "_mg_source_file", "_mg_source_line", "_mg_source_sha256")
# Change events (ADR-0016). Source rows may use no column name that starts with
# one of RESERVED_PREFIXES.
CHANGE_COLUMNS = ("_mg_op", "_mg_seq", "_mg_source_ts", "_mg_tx_id")
RESERVED_PREFIXES = ("_mg_", "_dlt_")
CHANGE_OPS = ("insert", "update", "delete")
# Capture modes (ADR-0016; README.md, "Capture modes"), and the column that
# records each row's mode in Bronze.
TIMESTAMP, CHANGE_LOG = "timestamp", "change_log"
CAPTURE_MODES = (TIMESTAMP, CHANGE_LOG)
CAPTURE_COLUMN = "_mg_capture"
# A full load: every row of a table as of a time (the manifest's "full_load"),
# recorded with that time. It starts a change of capture mode.
FULL_LOAD = "full_load"
FULL_LOAD_COLUMN = "_mg_full_load_at"
# The landing format's change columns (the manifest's "cdc" must name these) and
# the source time of each change, also of a delete.
CHANGE_OP_COLUMN = "change_op"
CHANGE_SEQ_COLUMN = "change_seq"
SOURCE_TIME_COLUMN = "updated_at"
UTC_TIMESTAMP = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z$"
MAX_SEQ = 2**63 - 1  # an Iceberg long
UNIX_EPOCH = dt.datetime.fromtimestamp(0, dt.UTC)  # Iceberg times are milliseconds from it
MANIFEST_DIR = "_manifests"
RUN_REPORT_FILE = "load.json"
RUN_REPORT_FORMAT = "morrow-glow/dlt-load-report"
# Version 2 (ADR-0015 decision 3) adds each table's snapshots to version 1.
RUN_REPORT_VERSION = 2
SNAPSHOT_RULE = "dlt-load-report/v1"  # ADR-0015's mapping rule for Bronze
MAX_NEW_SNAPSHOTS = 64  # more new snapshots than this per load: the chain is not followed further
LOAD_ID = r"^[0-9]{1,12}\.[0-9]{1,9}$"


class IngestError(Exception):
    """A problem the user can fix: invalid configuration or a batch that fails its checks."""


# --------------------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------------------


def _shared_default(key: str) -> str:
    """A value of config/defaults.env (ADR-0022), from the nearest
    config/defaults.env above this file: the repository, or /opt/morrow-glow
    in the pipeline image. Rust reads the same value through morrow-glow-defaults."""
    for parent in Path(__file__).resolve().parents:
        path = parent / "config" / "defaults.env"
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                name, sep, value = line.partition("=")
                if sep and name == key:
                    return value
            raise LookupError(f"{path}: no {key}")
    raise FileNotFoundError(f"no config/defaults.env above {__file__}")


# The dlt extractor in connectors/dlt accepts the same names.
NAME_MAX_CHARS = int(_shared_default("MG_DLT_NAME_MAX_CHARS"))
NAME = rf"^[a-z][a-z0-9_]{{0,{NAME_MAX_CHARS - 1}}}$"
SECRET_REF = r"^[a-z][a-z0-9_]{0,62}$"
# Path segments may not start with a dot, so neither "." nor ".." can appear.
URL = r"^https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9_~-][A-Za-z0-9._~-]*)*/?$"
BUCKET_URL = r"^s3://[a-z0-9][a-z0-9.-]{1,61}[a-z0-9](/[A-Za-z0-9_-][A-Za-z0-9._-]*)*$"


@dataclass(frozen=True)
class Field:
    name: str
    kind: str  # "string", "bool", "tables"
    description: str
    pattern: str = ""
    const: Any = None
    default: str | None = None  # the value when the file leaves the key out; None: the key is required


SECTIONS: dict[str, tuple[Field, ...]] = {
    "landing": (
        Field("format", "string", "Layout of the landing directory.", const=LANDING_FORMAT),
        Field("require_synthetic", "bool", "Refuse batches whose manifest is not labeled synthetic.", const=True),
    ),
    "bronze": (
        Field("pipeline_name", "string", "dlt pipeline name; also names the pipeline state.", NAME),
        Field("dataset", "string", "Iceberg namespace of the Bronze tables.", NAME),
        Field("table_prefix", "string", "Prefix of each Bronze table name.", r"^[a-z][a-z0-9_]{0,15}$"),
        Field("tables", "tables", "Source tables to load, in load order."),
    ),
    "catalog": (
        Field(
            "uri",
            "string",
            "Iceberg REST catalog endpoint. Left out: the Playground's Polaris.",
            URL,
            default=f"http://polaris:{_shared_default('MG_POLARIS_CATALOG_CONTAINER_PORT')}/api/catalog",
        ),
        Field("warehouse", "string", "Polaris catalog name.", NAME),
        Field("principal", "string", "Client ID of the catalog principal that writes.", NAME),
        Field("secret_ref", "string", "Name of the secret file with the principal's client secret.", SECRET_REF),
    ),
    "storage": (
        Field("bucket_url", "string", "Base location of the tables; inside the catalog's allowed location.", BUCKET_URL),
        Field(
            "endpoint",
            "string",
            "S3 endpoint of the object store. Left out: the Playground's RustFS.",
            URL,
            default=f"http://rustfs:{_shared_default('MG_RUSTFS_S3_CONTAINER_PORT')}",
        ),
        Field(
            "region",
            "string",
            "S3 region name. Left out: the Playground's (MG_RUSTFS_REGION in config/defaults.env).",
            r"^[a-z0-9-]{1,32}$",
            default=_shared_default("MG_RUSTFS_REGION"),
        ),
        Field("access_key_ref", "string", "Name of the secret file with the S3 access key ID.", SECRET_REF),
        Field("secret_key_ref", "string", "Name of the secret file with the S3 secret access key.", SECRET_REF),
    ),
}


@dataclass(frozen=True)
class Capture:
    """How a source table delivers its changes ([capture] in bronze.toml)."""

    mode: str  # TIMESTAMP or CHANGE_LOG
    key: str  # the column that identifies a row of the table


CAPTURE_FIELDS = {
    "mode": "timestamp: each row is the whole row as of its updated_at (deletes are not visible); "
    "change_log: each row is a change event with change_op and change_seq (deletes included).",
    "key": "Column that identifies a row of the table.",
}


def parse_capture(value: Any, tables: Sequence[str]) -> dict[str, Capture]:
    """[capture]: exactly one entry per table of [bronze].tables."""
    if not isinstance(value, dict):
        raise IngestError("config: missing table [capture]")
    missing = [t for t in tables if t not in value]
    extra = sorted(set(value) - set(tables))
    if missing:
        raise IngestError(f"capture: no entry for table(s) {', '.join(missing)} of bronze.tables")
    if extra:
        raise IngestError(f"capture: table(s) not in bronze.tables: {', '.join(extra)}")
    result: dict[str, Capture] = {}
    for table in tables:
        entry = value[table]
        where = f"capture.{table}"
        if not isinstance(entry, dict):
            raise IngestError(f"{where}: must be a table with mode and key")
        unknown = sorted(set(entry) - set(CAPTURE_FIELDS))
        if unknown:
            raise IngestError(f"{where}: unknown key(s): {', '.join(unknown)}")
        for name in CAPTURE_FIELDS:
            if name not in entry:
                raise IngestError(f"{where}.{name}: missing")
        mode, key = entry["mode"], entry["key"]
        if mode not in CAPTURE_MODES:
            raise IngestError(f"{where}.mode: must be one of {', '.join(CAPTURE_MODES)}")
        if not isinstance(key, str) or not re.fullmatch(NAME, key) or key.startswith(RESERVED_PREFIXES):
            raise IngestError(f"{where}.key: invalid column name {key!r}")
        result[table] = Capture(mode, key)
    return result


def parse_config(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Validate a parsed bronze.toml. Unknown keys are errors."""
    top = dict(data)
    version = top.pop("schema_version", None)
    if isinstance(version, bool) or version != CONFIG_SCHEMA_VERSION:
        raise IngestError(f"config.schema_version: must be {CONFIG_SCHEMA_VERSION}")
    capture = top.pop("capture", None)
    unknown = sorted(set(top) - set(SECTIONS))
    if unknown:
        raise IngestError(f"config: unknown key(s): {', '.join(unknown)}")
    result: dict[str, dict[str, Any]] = {}
    for section, fields in SECTIONS.items():
        table = top.get(section)
        if not isinstance(table, dict):
            raise IngestError(f"config: missing table [{section}]")
        extra = sorted(set(table) - {f.name for f in fields})
        if extra:
            raise IngestError(f"{section}: unknown key(s): {', '.join(extra)}")
        values: dict[str, Any] = {}
        for f in fields:
            where = f"{section}.{f.name}"
            value = table.get(f.name, f.default)
            if value is None:
                raise IngestError(f"{where}: missing")
            if f.kind == "bool":
                if not isinstance(value, bool):
                    raise IngestError(f"{where}: must be true or false")
            elif f.kind == "string":
                if not isinstance(value, str):
                    raise IngestError(f"{where}: must be a string")
                if f.pattern and not re.fullmatch(f.pattern, value):
                    raise IngestError(f"{where}: invalid value {value!r}")
            elif f.kind == "tables":
                if not isinstance(value, list) or not value or not all(isinstance(t, str) for t in value):
                    raise IngestError(f"{where}: must be a non-empty list of table names")
                bad = [t for t in value if t not in SOURCE_TABLES]
                if bad:
                    raise IngestError(f"{where}: unknown table(s): {', '.join(bad)}")
                if len(set(value)) != len(value):
                    raise IngestError(f"{where}: a table is listed twice")
            if f.const is not None and value != f.const:
                raise IngestError(f"{where}: must be {json.dumps(f.const)}")
            values[f.name] = value
        result[section] = values
    result["capture"] = parse_capture(capture, result["bronze"]["tables"])
    return result


def load_config(path: Path) -> dict[str, dict[str, Any]]:
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise IngestError(f"{path}: invalid TOML: {exc}") from None
    return parse_config(data)


def json_schema() -> dict[str, Any]:
    """JSON Schema (2020-12) of bronze.toml, built from the same field list."""

    def prop(f: Field) -> dict[str, Any]:
        out: dict[str, Any]
        if f.kind == "bool":
            out = {"type": "boolean"}
        elif f.kind == "tables":
            out = {
                "type": "array",
                "minItems": 1,
                "uniqueItems": True,
                "items": {"type": "string", "enum": list(SOURCE_TABLES)},
            }
        else:
            out = {"type": "string"}
            if f.pattern:
                out["pattern"] = f.pattern
        if f.const is not None:
            out["const"] = f.const
        out["description"] = f.description
        return out

    properties: dict[str, Any] = {
        "schema_version": {"type": "integer", "const": CONFIG_SCHEMA_VERSION, "description": "Version of this format."}
    }
    for section, fields in SECTIONS.items():
        properties[section] = {
            "type": "object",
            "additionalProperties": False,
            "required": [f.name for f in fields if f.default is None],
            "properties": {f.name: prop(f) for f in fields},
        }
    entry = {
        "type": "object",
        "additionalProperties": False,
        "required": list(CAPTURE_FIELDS),
        "properties": {
            "mode": {"type": "string", "enum": list(CAPTURE_MODES), "description": CAPTURE_FIELDS["mode"]},
            "key": {"type": "string", "pattern": NAME, "description": CAPTURE_FIELDS["key"]},
        },
    }
    properties["capture"] = {
        "type": "object",
        "additionalProperties": False,
        "description": "Capture mode and key of each source table; ingest.py requires exactly one entry per table "
        "of bronze.tables.",
        "properties": {table: entry for table in SOURCE_TABLES},
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Bronze ingestion configuration",
        "description": "Configuration of demo/ingestion/ingest.py. Secrets are named by reference only.",
        "type": "object",
        "additionalProperties": False,
        "required": ["schema_version", *SECTIONS, "capture"],
        "properties": properties,
    }


# --------------------------------------------------------------------------------------
# Landing batches
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class BatchFile:
    table: str
    path: Path
    rel: str
    rows: int
    sha256: str
    capture: str = TIMESTAMP  # change_log under the manifest's "cdc", full_load under its "full_load"
    key: str = ""  # the table's declared key column; empty: rows not checked yet (check_capture)
    as_of: str = ""  # a full load's time (the manifest's full_load.as_of)

    @property
    def cdc(self) -> bool:
        """Rows are change events: the manifest lists the table under "cdc"."""
        return self.capture == CHANGE_LOG

    @property
    def full_load(self) -> bool:
        """Every row of the table as of as_of: the manifest lists the table under "full_load"."""
        return self.capture == FULL_LOAD


@dataclass(frozen=True)
class Batch:
    date: str
    manifest_sha256: str
    files: tuple[BatchFile, ...]


def _check_date(value: str) -> str:
    try:
        if dt.date.fromisoformat(value).isoformat() == value:
            return value
    except ValueError:
        pass
    raise IngestError(f"not a batch date (YYYY-MM-DD): {value!r}")


def read_batch(landing: Path, date: str, require_synthetic: bool = True) -> Batch:
    """Read one batch's manifest and check every file it lists against it (path,
    SHA-256, row count). Each file's mode comes from the manifest. Raises IngestError."""
    _check_date(date)
    manifest_path = landing / MANIFEST_DIR / f"{date}.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise IngestError(f"{manifest_path}: no manifest for batch {date}")
    raw = manifest_path.read_bytes()
    try:
        manifest = json.loads(raw)
    except ValueError as exc:
        raise IngestError(f"{manifest_path}: not JSON: {exc}") from None
    if manifest.get("batch_date") != date:
        raise IngestError(f"{manifest_path}: batch_date is {manifest.get('batch_date')!r}, expected {date}")
    if require_synthetic and manifest.get("synthetic") is not True:
        raise IngestError(f"{manifest_path}: not labeled synthetic; refusing to load it into the demo")
    cdc_tables = change_log_tables(manifest, manifest_path)
    full_tables, as_of = full_load_tables(manifest, manifest_path)
    if cdc_tables & full_tables:
        both = ", ".join(sorted(cdc_tables & full_tables))
        raise IngestError(f"{manifest_path}: table(s) {both} listed under both cdc and full_load")
    files = []
    for entry in manifest.get("files", []):
        rel = str(entry.get("path", ""))
        table = str(entry.get("table", ""))
        if table not in SOURCE_TABLES or rel != f"{table}/{date}.jsonl":
            raise IngestError(f"{manifest_path}: unexpected file entry {rel!r} for table {table!r}")
        path = landing / rel
        content = read_listed(path, entry.get("sha256"))
        if content.count(b"\n") != entry.get("rows") or (content and not content.endswith(b"\n")):
            raise IngestError(f"{path}: row count differs from the manifest; refusing the batch")
        if table in full_tables:
            if not entry["rows"]:
                # Silver reads the full load's time from its rows; an empty table would delete every key.
                raise IngestError(f"{path}: a full load needs at least one row; refusing the batch")
            files.append(BatchFile(table, path, rel, int(entry["rows"]), str(entry["sha256"]), FULL_LOAD, as_of=as_of))
            continue
        mode = CHANGE_LOG if table in cdc_tables else TIMESTAMP
        files.append(BatchFile(table, path, rel, int(entry["rows"]), str(entry["sha256"]), mode))
    missing = sorted(full_tables - {f.table for f in files})
    if missing:
        raise IngestError(f"{manifest_path}: full_load lists table(s) {', '.join(missing)} without a file in the batch")
    return Batch(date, hashlib.sha256(raw).hexdigest(), tuple(files))


def read_listed(path: Path, sha256: object) -> bytes:
    """A file that a manifest lists, if it is a regular file with that SHA-256."""
    if path.is_symlink() or not path.is_file():
        raise IngestError(f"{path}: listed in the manifest but missing or not a regular file")
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != sha256:
        raise IngestError(f"{path}: SHA-256 differs from the manifest; refusing the batch")
    return content


def check_capture(batch: Batch, files: Sequence[BatchFile], capture: dict[str, Capture]) -> tuple[BatchFile, ...]:
    """Check files of a batch against the declared capture modes and keys
    (bronze.toml [capture]) and check their rows. Returns the files with their
    declared key. Raises IngestError."""
    seqs: set[int] = set()
    checked = []
    for f in files:
        declared = capture.get(f.table)
        if declared is None:
            # Not loaded: only the manifest's checks apply.
            checked.append(f)
            continue
        if f.full_load:
            # Whole rows, under either declared mode.
            content = read_listed(f.path, f.sha256)
            check_rows(f.path, content, batch.date, Capture(TIMESTAMP, declared.key), seqs, not_after=f.as_of)
            checked.append(replace(f, key=declared.key))
            continue
        if declared.mode == CHANGE_LOG and not f.cdc:
            raise IngestError(
                f"{f.path}: bronze.toml declares {f.table} as change_log, but the batch's manifest has no change events "
                "for it (cdc.tables); refusing the batch"
            )
        if declared.mode == TIMESTAMP and f.cdc:
            raise IngestError(
                f"{f.path}: bronze.toml declares {f.table} as timestamp, but the batch carries change events for it "
                "(manifest cdc.tables); loaded as timestamp rows their deletes would be lost; refusing the batch"
            )
        check_rows(f.path, read_listed(f.path, f.sha256), batch.date, declared, seqs)
        checked.append(replace(f, key=declared.key))
    return tuple(checked)


def check_switch(files: Sequence[BatchFile], capture: dict[str, Capture], modes: dict[str, str]) -> None:
    """A change of capture mode starts with a full load. modes: the capture mode of
    each table's latest load in Bronze (read_ledger). Raises IngestError."""
    for f in files:
        declared, latest = capture.get(f.table), modes.get(f.table)
        if f.full_load or declared is None or latest in (None, FULL_LOAD, declared.mode):
            continue
        raise IngestError(
            f"{f.path}: bronze.toml declares {f.table} as {declared.mode}, but its latest load in Bronze is {latest}; "
            f"a change of capture mode starts with a full load of the table (list {f.table} under the manifest's "
            "full_load, as Airbyte's refresh or Debezium's initial snapshot); refusing the batch"
        )


def full_load_tables(manifest: dict[str, Any], where: Path) -> tuple[frozenset[str], str]:
    """The tables of which the batch holds every row, and as of when, from the
    manifest's "full_load" (none without it)."""
    if "full_load" not in manifest:
        return frozenset(), ""
    full = manifest["full_load"]
    if not isinstance(full, dict) or set(full) != {"tables", "as_of"}:
        raise IngestError(f"{where}: full_load must be an object with exactly tables and as_of")
    tables, as_of = full["tables"], full["as_of"]
    if (
        not isinstance(tables, list)
        or not tables
        or not all(isinstance(t, str) and t in SOURCE_TABLES for t in tables)
        or len(set(tables)) != len(tables)
    ):
        raise IngestError(f"{where}: full_load.tables must be a non-empty list of source tables, each listed once")
    if not isinstance(as_of, str) or not re.fullmatch(UTC_TIMESTAMP, as_of) or not _is_time(as_of):
        raise IngestError(f"{where}: full_load.as_of must be a UTC time (YYYY-MM-DDTHH:MM:SS[.ffffff]Z)")
    return frozenset(tables), as_of


def _utc_time(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def check_batch(landing: Path, date: str, require_synthetic: bool = True, *, capture: dict[str, Capture]) -> Batch:
    """read_batch, then check_capture on every file: the batch as the current
    declaration would load it into an empty Bronze. Raises IngestError."""
    batch = read_batch(landing, date, require_synthetic)
    return replace(batch, files=check_capture(batch, batch.files, capture))


def change_log_tables(manifest: dict[str, Any], where: Path) -> frozenset[str]:
    """The tables whose rows are change events, from the manifest's "cdc" (none without it)."""
    if "cdc" not in manifest:
        return frozenset()
    cdc = manifest["cdc"]
    if not isinstance(cdc, dict) or set(cdc) != {"tables", "op_column", "seq_column"}:
        raise IngestError(f"{where}: cdc must be an object with exactly tables, op_column and seq_column")
    if cdc["op_column"] != CHANGE_OP_COLUMN or cdc["seq_column"] != CHANGE_SEQ_COLUMN:
        raise IngestError(f"{where}: cdc: op_column and seq_column must be {CHANGE_OP_COLUMN} and {CHANGE_SEQ_COLUMN}")
    tables = cdc["tables"]
    if (
        not isinstance(tables, list)
        or not tables
        or not all(isinstance(t, str) and t in SOURCE_TABLES for t in tables)
        or len(set(tables)) != len(tables)
    ):
        raise IngestError(f"{where}: cdc.tables must be a non-empty list of source tables, each listed once")
    return frozenset(tables)


def change_event(row: dict[str, Any], batch_date: str, where: str) -> dict[str, Any]:
    """The change-event columns of one row of a change-log table (ADR-0016). Raises IngestError."""
    op, seq, at = row.get(CHANGE_OP_COLUMN), row.get(CHANGE_SEQ_COLUMN), row.get(SOURCE_TIME_COLUMN)
    if not isinstance(op, str) or op not in CHANGE_OPS:
        raise IngestError(f"{where}: {CHANGE_OP_COLUMN} must be one of {', '.join(CHANGE_OPS)}")
    if type(seq) is not int or not 1 <= seq <= MAX_SEQ:
        raise IngestError(f"{where}: {CHANGE_SEQ_COLUMN} must be an integer from 1 to {MAX_SEQ}")
    if not isinstance(at, str) or not re.fullmatch(UTC_TIMESTAMP, at) or not _is_time(at):
        raise IngestError(f"{where}: {SOURCE_TIME_COLUMN} must be a UTC time (YYYY-MM-DDTHH:MM:SS[.ffffff]Z)")
    return {"_mg_op": op, "_mg_seq": seq, "_mg_source_ts": at, "_mg_tx_id": batch_date}


def _is_time(value: str) -> bool:
    try:
        dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def check_key(row: dict[str, Any], key: str, where: str) -> None:
    """The row's key: a non-empty string or an integer (a row without one cannot be placed in Silver)."""
    value = row.get(key)
    if not ((isinstance(value, str) and value) or type(value) is int):
        raise IngestError(f"{where}: key column {key} must be a non-empty string or an integer")


def check_rows(path: Path, content: bytes, batch_date: str, capture: Capture, seqs: set[int], not_after: str = "") -> None:
    """Check every row of a file against its table's capture mode and key; seqs
    collects the batch's sequence numbers. not_after: a full load's time, which
    no row's updated_at may pass."""
    try:
        lines = content.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        raise IngestError(f"{path}: not UTF-8") from None
    for number, line in enumerate(lines, start=1):
        where = f"{path}:{number}"
        try:
            row = json.loads(line)
        except ValueError:
            raise IngestError(f"{where}: not JSON") from None
        if not isinstance(row, dict):
            raise IngestError(f"{where}: not a JSON object")
        check_key(row, capture.key, where)
        if capture.mode == TIMESTAMP:
            at = row.get(SOURCE_TIME_COLUMN)
            if not isinstance(at, str) or not re.fullmatch(UTC_TIMESTAMP, at) or not _is_time(at):
                raise IngestError(f"{where}: {SOURCE_TIME_COLUMN} must be a UTC time (YYYY-MM-DDTHH:MM:SS[.ffffff]Z)")
            if not_after and _utc_time(at) > _utc_time(not_after):
                raise IngestError(f"{where}: {SOURCE_TIME_COLUMN} {at} is later than the full load's time {not_after}")
            continue
        seq = change_event(row, batch_date, where)["_mg_seq"]
        if seq in seqs:
            raise IngestError(f"{where}: {CHANGE_SEQ_COLUMN} {seq} is used by another change of the batch")
        seqs.add(seq)


def list_batches(landing: Path, require_synthetic: bool = True, *, capture: dict[str, Capture]) -> tuple[list[Batch], list[str]]:
    """All batches in date order, and the problems of those that fail their checks."""
    ok: list[Batch] = []
    problems: list[str] = []
    manifest_dir = landing / MANIFEST_DIR
    if not manifest_dir.is_dir():
        return ok, [f"{manifest_dir}: no manifests"]
    for path in sorted(manifest_dir.glob("*.json")):
        try:
            ok.append(check_batch(landing, path.stem, require_synthetic, capture=capture))
        except IngestError as exc:
            problems.append(str(exc))
    return ok, problems


def rows_of(batch_file: BatchFile, batch_date: str) -> Iterator[dict[str, Any]]:
    """The file's rows as JSON objects, each with its provenance columns, its
    capture mode and, in a change-log file (BatchFile.cdc), its change-event columns."""
    with batch_file.path.open("r", encoding="utf-8") as fh:
        for number, line in enumerate(fh, start=1):
            row = json.loads(line)
            if not isinstance(row, dict):
                raise IngestError(f"{batch_file.path}:{number}: not a JSON object")
            if any(k.startswith(RESERVED_PREFIXES) for k in row):
                raise IngestError(f"{batch_file.path}:{number}: reserved column name in the source row")
            # The file is read anew, so its change events are checked again.
            event = change_event(row, batch_date, f"{batch_file.path}:{number}") if batch_file.cdc else {}
            row["_mg_batch_date"] = batch_date
            row["_mg_source_file"] = batch_file.rel
            row["_mg_source_line"] = number
            row["_mg_source_sha256"] = batch_file.sha256
            row[CAPTURE_COLUMN] = batch_file.capture
            if batch_file.full_load:
                row[FULL_LOAD_COLUMN] = batch_file.as_of
            row.update(event)
            yield row


# --------------------------------------------------------------------------------------
# Loading with dlt
# --------------------------------------------------------------------------------------


def read_secret(directory: Path, ref: str) -> str:
    if not re.fullmatch(SECRET_REF, ref):
        raise IngestError(f"invalid secret reference {ref!r}")
    path = directory / ref
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError:
        raise IngestError(f"secret {ref!r} not readable in {directory}") from None
    if not value:
        raise IngestError(f"secret {ref!r} is empty")
    return value


def catalog_properties(config: dict[str, dict[str, Any]], secrets_dir: Path) -> dict[str, str]:
    """PyIceberg REST catalog properties (holds secret values: never print them)."""
    catalog, storage = config["catalog"], config["storage"]
    return {
        "type": "rest",
        "uri": catalog["uri"],
        "warehouse": catalog["warehouse"],
        "credential": f"{catalog['principal']}:{read_secret(secrets_dir, catalog['secret_ref'])}",
        "scope": "PRINCIPAL_ROLE:ALL",
        # The Playground catalog has no credential vending (TM-D7); Polaris refuses
        # requests that ask for it, so the client asks for none.
        "header.X-Iceberg-Access-Delegation": "",
        "s3.endpoint": storage["endpoint"],
        "s3.access-key-id": read_secret(secrets_dir, storage["access_key_ref"]),
        "s3.secret-access-key": read_secret(secrets_dir, storage["secret_key_ref"]),
        "s3.region": storage["region"],
        "s3.force-virtual-addressing": "false",
    }


def import_dlt() -> Any:
    """Import dlt with its telemetry off and simplejson as its JSON library."""
    # Telemetry off before dlt is imported (telemetry inventory; .dlt/config.toml says the same).
    os.environ["RUNTIME__DLTHUB_TELEMETRY"] = "false"
    # simplejson, not orjson: orjson 3.13.0 has unfixed advisories and is not installed
    # (scripts/lock.sh). dlt would fall back to simplejson anyway; this makes it explicit.
    os.environ["DLT_USE_JSON"] = "simplejson"
    import dlt

    return dlt


def dlt_report() -> dict[str, Any]:
    """dlt's telemetry state and JSON library, reported so that tests can check them.

    The packet capture in tests/integration.sh is the check that matters: no
    lookup outside the stack.
    """
    import_dlt()
    from dlt.common.configuration import resolve_configuration
    from dlt.common.configuration.specs import RuntimeConfiguration
    from dlt.common.json import json as dlt_json
    from dlt.common.runtime import anon_tracker

    return {
        "telemetry": {
            "dlthub_telemetry": bool(resolve_configuration(RuntimeConfiguration()).dlthub_telemetry),
            "anonymous_tracker_active": anon_tracker._ANON_TRACKER_ENDPOINT is not None,
        },
        "json_library": getattr(dlt_json, "__name__", type(dlt_json).__name__),
    }


def run_dlt(
    config: dict[str, dict[str, Any]],
    props: dict[str, str],
    batch: Batch,
    files: Sequence[BatchFile],
    runs_dir: Path | None = None,
) -> list[str]:
    """Append the given files of one batch to their Bronze tables. Returns dlt's load IDs.

    With runs_dir, the load's run report and dlt's schema are written there once
    the load has succeeded (write_run).

    dlt commits each table's rows of one run as one Iceberg append, so a table
    holds either all of the batch's rows for it or none (README.md, "Incremental load").

    Each run gets a new, empty dlt working directory. If dlt finds a load package
    that an interrupted run left in its working directory, it loads that package
    instead of the new data, and the package can hold an append that the catalog
    has already applied: it would be appended twice. What Bronze holds is read from
    Bronze (read_ledger); nothing of an earlier run is reused.
    """
    dlt = import_dlt()
    from dlt.common.configuration.specs import AwsCredentials

    bronze = config["bronze"]
    names = [f"{bronze['table_prefix']}{f.table}" for f in files]
    dlt.secrets["iceberg_catalog.iceberg_catalog_config"] = props
    dlt.config["iceberg_catalog.iceberg_catalog_name"] = config["catalog"]["warehouse"]
    dlt.config["iceberg_catalog.iceberg_catalog_type"] = "rest"

    destination = dlt.destinations.filesystem(
        bucket_url=config["storage"]["bucket_url"],
        credentials=AwsCredentials(
            aws_access_key_id=props["s3.access-key-id"],
            aws_secret_access_key=props["s3.secret-access-key"],
            region_name=config["storage"]["region"],
            endpoint_url=config["storage"]["endpoint"],
        ),
    )

    # Typed in dlt; untyped only when mypy runs without dlt installed.
    @dlt.source(name="synthetic_retail")  # type: ignore[untyped-decorator, unused-ignore]
    def source() -> Any:
        for batch_file in files:
            yield dlt.resource(
                rows_of(batch_file, batch.date),
                name=f"{bronze['table_prefix']}{batch_file.table}",
                write_disposition="append",
                table_format="iceberg",
            )

    src = source()
    # Bronze keeps values as they arrived: no timestamp detection, no type guessing.
    for detection in list(src.schema.settings.get("detections", [])):
        src.schema.remove_type_detection(detection)

    with tempfile.TemporaryDirectory(prefix="mg-dlt-") as pipelines_dir:
        pipeline = dlt.pipeline(
            pipeline_name=bronze["pipeline_name"],
            pipelines_dir=pipelines_dir,
            destination=destination,
            dataset_name=bronze["dataset"],
        )
        # ADR-0015 decision 3: each table's state right before the load, so that the
        # snapshots it commits can be told apart from earlier ones.
        catalog = open_catalog(config, props) if runs_dir is not None else None
        before = {name: table_state(catalog, bronze["dataset"], name) for name in names} if catalog else {}
        info = pipeline.run(src, loader_file_format="parquet")
        info.raise_on_failed_jobs()
        load_ids = [str(load_id) for load_id in info.loads_ids]
        if runs_dir is not None:
            # A new working directory holds exactly one load package.
            if len(load_ids) != 1 or len(info.load_packages) != 1:
                raise IngestError(f"batch {batch.date}: loaded, but {len(load_ids)} load packages; no run report written")
            if catalog is None:
                raise IngestError(f"batch {batch.date}: loaded, but the catalog was not read before the load")
            snapshots = {name: load_snapshots(catalog, bronze["dataset"], name, before[name]) for name in names}
            schema = pipeline.default_schema
            report = run_report(
                config,
                batch,
                files,
                load_id=load_ids[0],
                status=str(info.load_packages[0].state),
                started_at=info.started_at,
                finished_at=info.finished_at,
                dlt_version=str(dlt.__version__),
                schema_name=schema.name,
                schema_version_hash=schema.version_hash,
                snapshots=snapshots,
            )
            write_run(runs_dir, report, schema.to_pretty_json())
        return load_ids


# --------------------------------------------------------------------------------------
# Run reports for the metadata extractor (ADR-0014)
# --------------------------------------------------------------------------------------


def _utc(value: dt.datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("a run time without a time zone")
    return value.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def run_report(
    config: dict[str, dict[str, Any]],
    batch: Batch,
    files: Sequence[BatchFile],
    *,
    load_id: str,
    status: str,
    started_at: dt.datetime,
    finished_at: dt.datetime,
    dlt_version: str,
    schema_name: str,
    schema_version_hash: str,
    snapshots: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """The report of one successful load: what was written where, from which files.

    Only names, counts, hashes, snapshot IDs and times: no credentials, no endpoint,
    no row values. snapshots holds each table's entry from new_snapshots.
    """
    bronze = config["bronze"]
    names = [f"{bronze['table_prefix']}{f.table}" for f in files]
    if sorted(snapshots) != sorted(names):
        raise ValueError(f"snapshots for {sorted(snapshots)}, tables {sorted(names)}")
    return {
        "format": RUN_REPORT_FORMAT,
        "format_version": RUN_REPORT_VERSION,
        "pipeline": bronze["pipeline_name"],
        "load_id": load_id,
        "status": status,
        "started_at": _utc(started_at),
        "finished_at": _utc(finished_at),
        "dlt_version": dlt_version,
        "destination": {
            "type": "filesystem",
            "table_format": "iceberg",
            "catalog": config["catalog"]["warehouse"],
            "dataset": bronze["dataset"],
        },
        "schema": {
            "name": schema_name,
            "file": f"{schema_name}.schema.json",
            "version_hash": schema_version_hash,
        },
        "batch": {"date": batch.date, "manifest_sha256": batch.manifest_sha256},
        "tables": [
            {
                "name": f"{bronze['table_prefix']}{f.table}",
                "rows": f.rows,
                "source_file": f.rel,
                "source_sha256": f.sha256,
                "snapshots": snapshots[f"{bronze['table_prefix']}{f.table}"],
            }
            for f in files
        ],
    }


# --------------------------------------------------------------------------------------
# Snapshots that a load committed (ADR-0015 decision 3)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SnapshotInfo:
    snapshot_id: int
    parent_id: int | None
    timestamp_ms: int
    operation: str | None
    added_records: int | None


def snapshot_info(snapshot: Any) -> SnapshotInfo:
    """The parts of a PyIceberg snapshot that a run report keeps (no file paths)."""
    summary = snapshot.summary
    added = summary.additional_properties.get("added-records") if summary is not None else None
    return SnapshotInfo(
        snapshot_id=snapshot.snapshot_id,
        parent_id=snapshot.parent_snapshot_id,
        timestamp_ms=snapshot.timestamp_ms,
        operation=summary.operation.value if summary is not None else None,
        added_records=int(added) if added is not None else None,
    )


def open_catalog(config: dict[str, dict[str, Any]], props: dict[str, str]) -> Any:
    from pyiceberg.catalog import load_catalog

    return load_catalog(config["catalog"]["warehouse"], **props)


def _load_table(catalog: Any, dataset: str, name: str) -> Any | None:
    from pyiceberg.exceptions import NoSuchNamespaceError, NoSuchTableError

    try:
        return catalog.load_table((dataset, name))
    except (NoSuchTableError, NoSuchNamespaceError):
        return None


def table_state(catalog: Any, dataset: str, name: str) -> tuple[str | None, int | None]:
    """A table's UUID and current snapshot ID; (None, None) if it does not exist."""
    table = _load_table(catalog, dataset, name)
    if table is None:
        return None, None
    current = table.current_snapshot()
    return str(table.metadata.table_uuid), current.snapshot_id if current else None


def load_snapshots(catalog: Any, dataset: str, name: str, before: tuple[str | None, int | None]) -> dict[str, Any]:
    """Read the table again after a load and list the snapshots committed since before."""
    table = _load_table(catalog, dataset, name)
    if table is None:
        return new_snapshots(before, (None, None), lambda _id: None)
    known = {s.snapshot_id: s for s in table.metadata.snapshots}
    current = table.current_snapshot()
    after = (str(table.metadata.table_uuid), current.snapshot_id if current else None)
    return new_snapshots(before, after, lambda sid: snapshot_info(known[sid]) if sid in known else None)


def new_snapshots(
    before: tuple[str | None, int | None],
    after: tuple[str | None, int | None],
    lookup: Callable[[int], SnapshotInfo | None],
    limit: int = MAX_NEW_SNAPSHOTS,
) -> dict[str, Any]:
    """The snapshots of one table committed between two reads, oldest first.

    before and after are (table UUID, current snapshot ID) as table_state reads
    them. The chain is followed from the current snapshot through parent links
    back to the one current before. One new snapshot is "exact": the load
    committed it. More than one is "ambiguous": another writer may have committed
    in between, and no snapshot is chosen. None is "none". If the chain cannot be
    followed back (the table was replaced, a snapshot expired, more than limit
    snapshots), chain_complete is false and the result is "ambiguous" too.
    """
    chain: list[SnapshotInfo] = []
    complete = before[0] is None or before[0] == after[0]
    current = after[1]
    while current is not None and current != before[1]:
        if len(chain) == limit:
            complete = False
            break
        info = lookup(current)
        if info is None:
            complete = False
            break
        chain.append(info)
        current = info.parent_id
    if current is None and before[1] is not None:
        complete = False  # the snapshot current before is not an ancestor
    chain.reverse()
    confidence = {0: "none", 1: "exact"}.get(len(chain), "ambiguous") if complete else "ambiguous"
    return {
        "rule": SNAPSHOT_RULE,
        "table_uuid": after[0],
        "before": before[1],
        "after": after[1],
        "chain_complete": complete,
        "confidence": confidence,
        "new": [
            {
                "snapshot_id": i.snapshot_id,
                "parent_snapshot_id": i.parent_id,
                "committed_at": _utc(_from_ms(i.timestamp_ms)),
                "operation": i.operation,
                "added_records": i.added_records,
            }
            for i in chain
        ],
    }


# --------------------------------------------------------------------------------------
# Commit records: when each load's rows reached each Bronze table (ADR-0016 decision 7)
# --------------------------------------------------------------------------------------

COMMIT_TABLE = "mg_load_commits"
COMMIT_RULE = "iceberg-added-files/v1"
# (name, Iceberg type, required) in field-ID order.
COMMIT_COLUMNS = (
    ("load_id", "string", True),
    ("table_name", "string", True),
    ("table_uuid", "string", True),
    ("snapshot_id", "long", True),
    ("parent_snapshot_id", "long", False),
    ("committed_at", "timestamptz", True),
    ("operation", "string", True),
    ("rows", "long", True),
    ("rule", "string", True),
    ("recorded_at", "timestamptz", True),
)


def commit_schema() -> Any:
    """The Iceberg schema of the commit-record table."""
    from pyiceberg.schema import Schema
    from pyiceberg.types import LongType, NestedField, StringType, TimestamptzType

    types = {"string": StringType(), "long": LongType(), "timestamptz": TimestamptzType()}
    fields = (NestedField(i, name, types[kind], required=req) for i, (name, kind, req) in enumerate(COMMIT_COLUMNS, start=1))
    return Schema(*fields)


def _from_ms(ms: int) -> dt.datetime:
    return UNIX_EPOCH + dt.timedelta(milliseconds=ms)


def derive_commits(
    table_name: str,
    table_uuid: str,
    missing: set[str],
    files: Sequence[tuple[str, int]],
    load_ids_in: Callable[[str], Counter[str]],
    snapshots: dict[int, SnapshotInfo],
    recorded_at: dt.datetime,
) -> tuple[list[dict[str, Any]], list[str]]:
    """The commit records of the loads in missing, from one table's data files.

    files are (path, ID of the snapshot that added the file) for the table's live
    data files; load_ids_in(path) counts a file's rows per load ID. A load gets a
    record only if exactly one snapshot added its rows, that snapshot is an
    append still in the table's metadata, holds no other load's rows, and added
    as many rows as carry the load ID. Otherwise a problem says why.
    """
    rows_by_load: dict[str, Counter[int]] = {}
    loads_by_snapshot: dict[int, set[str]] = {}
    for path, snapshot_id in files:
        for load_id, rows in load_ids_in(path).items():
            loads_by_snapshot.setdefault(snapshot_id, set()).add(load_id)
            if load_id in missing:
                rows_by_load.setdefault(load_id, Counter())[snapshot_id] += rows
    records: list[dict[str, Any]] = []
    problems: list[str] = []
    for load_id in sorted(missing):
        where = f"{table_name}: load {load_id}"
        found = rows_by_load.get(load_id, Counter())
        if len(found) != 1:
            problems.append(f"{where}: its rows were added by {len(found)} snapshots, not by exactly one")
            continue
        ((snapshot_id, rows),) = found.items()
        info = snapshots.get(snapshot_id)
        others = loads_by_snapshot[snapshot_id] - {load_id}
        if info is None:
            problems.append(f"{where}: snapshot {snapshot_id} is no longer in the table's metadata")
        elif info.operation != "append":
            problems.append(f"{where}: snapshot {snapshot_id} has operation {info.operation}, not append")
        elif others:
            problems.append(f"{where}: snapshot {snapshot_id} also added rows of {len(others)} other load(s)")
        elif info.added_records is not None and info.added_records != rows:
            problems.append(f"{where}: snapshot {snapshot_id} added {info.added_records} rows, {rows} with this load ID")
        else:
            records.append(
                {
                    "load_id": load_id,
                    "table_name": table_name,
                    "table_uuid": table_uuid,
                    "snapshot_id": snapshot_id,
                    "parent_snapshot_id": info.parent_id,
                    "committed_at": _from_ms(info.timestamp_ms),
                    "operation": info.operation,
                    "rows": rows,
                    "rule": COMMIT_RULE,
                    "recorded_at": recorded_at,
                }
            )
    return records, problems


def _recorded(catalog: Any, dataset: str) -> tuple[Any | None, dict[tuple[str, str], set[str]], dict[tuple[str, str], set[int]]]:
    """The commit-record table (None before its first record), and per (table, UUID) its recorded loads and snapshots."""
    commits = _load_table(catalog, dataset, COMMIT_TABLE)
    loads: dict[tuple[str, str], set[str]] = {}
    snapshots: dict[tuple[str, str], set[int]] = {}
    if commits is not None:
        columns = ("table_name", "table_uuid", "load_id", "snapshot_id")
        for row in commits.scan(selected_fields=columns).to_arrow().to_pylist():
            key = (row["table_name"], row["table_uuid"])
            loads.setdefault(key, set()).add(row["load_id"])
            snapshots.setdefault(key, set()).add(row["snapshot_id"])
    return commits, loads, snapshots


def _bronze_load_ids(table: Any) -> set[str]:
    return set(table.scan(selected_fields=("_dlt_load_id",)).to_arrow().column("_dlt_load_id").to_pylist())


def _data_files(table: Any, skip: set[int]) -> list[tuple[str, int]]:
    """The table's live data files and the snapshot that added each, except those added by a snapshot in skip."""
    from pyiceberg.manifest import DataFileContent, ManifestEntryStatus

    entries = table.inspect.entries().select(["status", "snapshot_id", "data_file"]).to_pylist()
    return [
        (e["data_file"]["file_path"], e["snapshot_id"])
        for e in entries
        if e["status"] != ManifestEntryStatus.DELETED
        and e["data_file"]["content"] == DataFileContent.DATA
        and e["snapshot_id"] not in skip
    ]


def _load_ids_reader(table: Any) -> Callable[[str], Counter[str]]:
    import pyarrow.parquet as pq

    def load_ids_in(path: str) -> Counter[str]:
        with table.io.new_input(path).open() as fh:
            return Counter(pq.read_table(fh, columns=["_dlt_load_id"]).column(0).to_pylist())

    return load_ids_in


def record_commits(
    config: dict[str, dict[str, Any]], props: dict[str, str], loads: dict[str, set[str]] | None = None
) -> list[str]:
    """Write a commit record for each Bronze load that has none. Returns "<table> <load id>" per record.

    loads limits the check to these load IDs per source table (right after a
    load); None checks every load of every Bronze table. Records that can be read
    exactly are written even if others cannot; then IngestError names the loads
    left without one, and why.
    """
    bronze = config["bronze"]
    dataset = bronze["dataset"]
    catalog = open_catalog(config, props)
    commits, recorded_loads, recorded_snapshots = _recorded(catalog, dataset)
    recorded_at = dt.datetime.now(dt.UTC)
    records: list[dict[str, Any]] = []
    problems: list[str] = []
    for table in bronze["tables"]:
        if loads is not None and not loads.get(table):
            continue
        name = f"{bronze['table_prefix']}{table}"
        iceberg_table = _load_table(catalog, dataset, name)
        if iceberg_table is None:
            if loads is not None:
                problems.append(f"{name}: not in the catalog after its load")
            continue
        uuid = str(iceberg_table.metadata.table_uuid)
        present = loads[table] if loads is not None else _bronze_load_ids(iceberg_table)
        missing = set(present) - recorded_loads.get((name, uuid), set())
        if not missing:
            continue
        files = _data_files(iceberg_table, recorded_snapshots.get((name, uuid), set()))
        snapshots = {s.snapshot_id: snapshot_info(s) for s in iceberg_table.metadata.snapshots}
        found, why = derive_commits(name, uuid, missing, files, _load_ids_reader(iceberg_table), snapshots, recorded_at)
        records += found
        problems += why
    if records:
        import pyarrow as pa

        if commits is None:
            commits = catalog.create_table_if_not_exists((dataset, COMMIT_TABLE), schema=commit_schema())
        commits.append(pa.Table.from_pylist(records, schema=commits.schema().as_arrow()))
    written = [f"{dataset}.{r['table_name']} {r['load_id']}" for r in records]
    if problems:
        details = "\n  ".join(problems)
        raise IngestError(
            f"Bronze loads without a commit record ({len(written)} other record(s) written; README.md, "
            f'"Commit records"):\n  {details}'
        )
    return written


def commit_gaps(config: dict[str, dict[str, Any]], props: dict[str, str]) -> list[str]:
    """The loads in Bronze that have no commit record, as "<table> <load id>" (read only)."""
    bronze = config["bronze"]
    dataset = bronze["dataset"]
    catalog = open_catalog(config, props)
    _, recorded_loads, _ = _recorded(catalog, dataset)
    gaps: list[str] = []
    for table in bronze["tables"]:
        name = f"{bronze['table_prefix']}{table}"
        iceberg_table = _load_table(catalog, dataset, name)
        if iceberg_table is None:
            continue
        recorded = recorded_loads.get((name, str(iceberg_table.metadata.table_uuid)), set())
        gaps += [f"{dataset}.{name} {load_id}" for load_id in sorted(_bronze_load_ids(iceberg_table) - recorded)]
    return gaps


def check_runs_dir(runs_dir: Path) -> None:
    """Refuse before loading anything if the run reports could not be written."""
    if not runs_dir.is_dir():
        raise IngestError(f"runs directory {runs_dir}: not a directory")
    if not os.access(runs_dir, os.W_OK | os.X_OK):
        raise IngestError(f"runs directory {runs_dir}: not writable")


def write_run(runs_dir: Path, report: dict[str, Any], schema_json: str) -> Path:
    """Write <runs_dir>/<pipeline>/<load id>/ with the report and dlt's schema.

    The files are written into a hidden directory next to it and renamed into
    place, so a reader sees the whole directory or none of it. An existing
    report is never replaced.
    """
    pipeline: str = report["pipeline"]
    load_id: str = report["load_id"]
    schema_name: str = report["schema"]["name"]
    if not re.fullmatch(NAME, pipeline) or not re.fullmatch(LOAD_ID, load_id) or not re.fullmatch(NAME, schema_name):
        raise IngestError(f"run report: unexpected pipeline {pipeline!r}, load id {load_id!r} or schema {schema_name!r}")
    parent = runs_dir / pipeline
    # 0750: the Control Plane reads the reports through the volume's group.
    parent.mkdir(mode=0o750, exist_ok=True)
    final = parent / load_id
    if final.exists():
        raise IngestError(f"run report {pipeline}/{load_id} exists already")
    staging = Path(tempfile.mkdtemp(prefix=f".{load_id}.", dir=parent))
    try:
        for name, text in (
            (report["schema"]["file"], schema_json if schema_json.endswith("\n") else schema_json + "\n"),
            (RUN_REPORT_FILE, json.dumps(report, indent=JSON_INDENT, sort_keys=True) + "\n"),
        ):
            with open(staging / name, "x", encoding="utf-8") as out:
                out.write(text)
                out.flush()
                os.fsync(out.fileno())
        os.chmod(staging, 0o755)
        os.rename(staging, final)
    except BaseException:
        for child in staging.glob("*"):
            child.unlink()
        staging.rmdir()
        raise
    fd = os.open(parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return final


# --------------------------------------------------------------------------------------
# Incremental load: what Bronze already holds
# --------------------------------------------------------------------------------------

# Rows in Bronze per (source file, its SHA-256), per source table. It is read from the
# provenance columns of the Bronze tables themselves, so it cannot disagree with the
# data: there is no separate record of loaded batches to keep in step with them.
Ledger = dict[str, Counter[tuple[str, str]]]

LOADED, PENDING, CONFLICT, INVALID = "loaded", "pending", "conflict", "invalid"


@dataclass(frozen=True)
class BatchPlan:
    batch: Batch
    pending: tuple[BatchFile, ...]
    loaded: tuple[BatchFile, ...]
    conflicts: tuple[str, ...]

    @property
    def state(self) -> str:
        if self.conflicts:
            return CONFLICT
        return PENDING if self.pending else LOADED


def plan_batch(batch: Batch, ledger: Ledger, tables: Sequence[str]) -> BatchPlan:
    """Compare one checked batch with what Bronze holds, file by file.

    A file is loaded if Bronze holds exactly its rows (same SHA-256, same count),
    pending if Bronze holds none of them, and a conflict otherwise: some but not all
    of its rows, more rows than it has, or rows of another version of the file.
    """
    pending: list[BatchFile] = []
    loaded: list[BatchFile] = []
    conflicts: list[str] = []
    for table in tables:
        held = ledger.get(table, Counter())
        for f in batch.files:
            if f.table != table:
                continue
            same = held.get((f.rel, f.sha256), 0)
            other = sum(n for (rel, sha), n in held.items() if rel == f.rel and sha != f.sha256)
            if other:
                conflicts.append(f"{f.rel}: Bronze holds {other} row(s) of another version of this file (other SHA-256)")
            elif same == 0:
                pending.append(f)
            elif same == f.rows:
                loaded.append(f)
            else:
                conflicts.append(f"{f.rel}: Bronze holds {same} row(s) of this file, the manifest lists {f.rows}")
    return BatchPlan(batch, tuple(pending), tuple(loaded), tuple(conflicts))


def latest_mode(data: Any, columns: set[str]) -> str | None:
    """The capture mode of a Bronze table's latest load (the highest dlt load ID):
    _mg_capture, or for rows loaded before it existed, change_log if they have a
    sequence number. None for an empty table."""
    load_ids = data.column("_dlt_load_id").to_pylist()
    if not load_ids:
        return None
    latest = max(load_ids, key=Decimal)
    index = load_ids.index(latest)
    if CAPTURE_COLUMN in columns and data.column(CAPTURE_COLUMN)[index].as_py():
        return str(data.column(CAPTURE_COLUMN)[index].as_py())
    if "_mg_seq" in columns and data.column("_mg_seq")[index].as_py() is not None:
        return CHANGE_LOG
    return TIMESTAMP


def read_ledger(config: dict[str, dict[str, Any]], props: dict[str, str]) -> tuple[Ledger, dict[str, int | None], dict[str, str]]:
    """Rows per (source file, SHA-256) in each Bronze table, each table's current
    snapshot ID, and the capture mode of each table's latest load (latest_mode)."""
    from pyiceberg.catalog import load_catalog
    from pyiceberg.exceptions import NoSuchNamespaceError, NoSuchTableError

    bronze = config["bronze"]
    catalog = load_catalog(config["catalog"]["warehouse"], **props)
    ledger: Ledger = {}
    snapshots: dict[str, int | None] = {}
    modes: dict[str, str] = {}
    for table in bronze["tables"]:
        name = f"{bronze['table_prefix']}{table}"
        try:
            iceberg_table = catalog.load_table((bronze["dataset"], name))
        except (NoSuchTableError, NoSuchNamespaceError):
            ledger[table], snapshots[table] = Counter(), None
            continue
        snapshot = iceberg_table.current_snapshot()
        snapshots[table] = snapshot.snapshot_id if snapshot else None
        columns = {f.name for f in iceberg_table.schema().fields}
        if not {"_mg_source_file", "_mg_source_sha256"} <= columns:
            raise IngestError(f"{bronze['dataset']}.{name}: no provenance columns; not a Bronze table of this pipeline")
        fields: tuple[str, ...] = ("_mg_source_file", "_mg_source_sha256", "_dlt_load_id")
        fields += tuple(c for c in (CAPTURE_COLUMN, "_mg_seq") if c in columns)
        data = iceberg_table.scan(selected_fields=fields).to_arrow()
        files = data.column("_mg_source_file").to_pylist()
        digests = data.column("_mg_source_sha256").to_pylist()
        ledger[table] = Counter(zip(files, digests, strict=True))
        mode = latest_mode(data, columns)
        if mode is not None:
            modes[table] = mode
    return ledger, snapshots, modes


def manifest_dates(landing: Path) -> list[str]:
    """The batch dates that have a manifest, oldest first (unchecked)."""
    manifest_dir = landing / MANIFEST_DIR
    if not manifest_dir.is_dir():
        raise IngestError(f"{manifest_dir}: no manifests")
    return sorted(path.stem for path in manifest_dir.glob("*.json"))


def qualified(config: dict[str, dict[str, Any]], table: str) -> str:
    bronze = config["bronze"]
    return f"{bronze['dataset']}.{bronze['table_prefix']}{table}"


def load_one(
    config: dict[str, dict[str, Any]],
    props: dict[str, str],
    batch: Batch,
    ledger: Ledger,
    runs_dir: Path | None = None,
    modes: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Load the files of a batch (read_batch) that Bronze does not hold yet, after
    checking them against the declared capture modes and, with modes (the mode of
    each table's latest load, read_ledger), the switch rule; update the ledger and
    modes."""
    plan = plan_batch(batch, ledger, config["bronze"]["tables"])
    if plan.conflicts:
        details = "\n  ".join(plan.conflicts)
        raise IngestError(f"batch {batch.date}: Bronze does not match the manifest; nothing loaded:\n  {details}")
    plan = replace(plan, pending=check_capture(batch, plan.pending, config["capture"]))
    if modes is not None:
        check_switch(plan.pending, config["capture"], modes)
    summary: dict[str, Any] = {
        "batch": batch.date,
        "manifest_sha256": batch.manifest_sha256,
        "loaded": {qualified(config, f.table): f.rows for f in plan.pending},
        "already_loaded": {qualified(config, f.table): f.rows for f in plan.loaded},
        "load_ids": [],
    }
    if plan.pending:
        summary["load_ids"] = run_dlt(config, props, batch, plan.pending, runs_dir)
        if runs_dir is not None:
            pipeline = config["bronze"]["pipeline_name"]
            summary["run_reports"] = [f"{pipeline}/{load_id}" for load_id in summary["load_ids"]]
        for f in plan.pending:
            ledger.setdefault(f.table, Counter())[(f.rel, f.sha256)] += f.rows
            if modes is not None:
                modes[f.table] = f.capture
        # ADR-0016 decision 7. A crash before this leaves the load without records;
        # the next load or sync fills them.
        summary["commit_records"] = record_commits(config, props, {f.table: set(summary["load_ids"]) for f in plan.pending})
    return summary


def load_batch(
    config: dict[str, dict[str, Any]], landing: Path, date: str, secrets_dir: Path, runs_dir: Path | None = None
) -> dict[str, Any]:
    """Check one batch and append the files of it that Bronze does not hold yet."""
    if runs_dir is not None:
        check_runs_dir(runs_dir)
    batch = read_batch(landing, date, config["landing"]["require_synthetic"])
    props = catalog_properties(config, secrets_dir)
    ledger, _, modes = read_ledger(config, props)
    filled = record_commits(config, props)
    return {**load_one(config, props, batch, ledger, runs_dir, modes), "commit_records_filled": filled, **dlt_report()}


def sync(
    config: dict[str, dict[str, Any]], landing: Path, secrets_dir: Path, runs_dir: Path | None = None
) -> tuple[dict[str, Any], str | None]:
    """Load every batch that Bronze does not fully hold, oldest first.

    Stops at the first batch that fails its checks or conflicts with Bronze, so that
    batches are never loaded out of order past a problem. Returns the summary and
    the problem, if any; the batches loaded before it stay loaded.
    """
    if runs_dir is not None:
        check_runs_dir(runs_dir)
    dates = manifest_dates(landing)
    props = catalog_properties(config, secrets_dir)
    ledger, _, modes = read_ledger(config, props)
    loaded: list[dict[str, Any]] = []
    already: list[str] = []
    filled: list[str] = []
    problem = None
    try:
        filled = record_commits(config, props)
    except IngestError as exc:
        problem = str(exc)
        dates = []
    for date in dates:
        try:
            batch = read_batch(landing, date, config["landing"]["require_synthetic"])
            result = load_one(config, props, batch, ledger, runs_dir, modes)
        except IngestError as exc:
            problem = str(exc)
            break
        if result["loaded"]:
            loaded.append(result)
        else:
            already.append(date)
    summary = {"loaded": loaded, "already_loaded": already, "commit_records_filled": filled, "stopped": problem, **dlt_report()}
    return summary, problem


def status(config: dict[str, dict[str, Any]], landing: Path, secrets_dir: Path) -> tuple[dict[str, Any], bool]:
    """Each batch's state against Bronze, Bronze rows from unknown files, and each table's snapshot."""
    props = catalog_properties(config, secrets_dir)
    ledger, snapshots, modes = read_ledger(config, props)
    batches: list[dict[str, Any]] = []
    known: set[tuple[str, str]] = set()
    for date in manifest_dates(landing):
        try:
            batch = read_batch(landing, date, config["landing"]["require_synthetic"])
            known |= {(f.table, f.rel) for f in batch.files}
            plan = plan_batch(batch, ledger, config["bronze"]["tables"])
            if not plan.conflicts:
                check_capture(batch, plan.pending, config["capture"])
                # As sync would load them, oldest first: a full load before a batch in the new mode.
                check_switch(plan.pending, config["capture"], modes)
                modes.update({f.table: f.capture for f in plan.pending})
        except IngestError as exc:
            batches.append({"batch": date, "state": INVALID, "problems": [str(exc)]})
            continue
        entry: dict[str, Any] = {"batch": date, "state": plan.state}
        if plan.pending and plan.loaded:
            entry["pending_tables"] = [qualified(config, f.table) for f in plan.pending]
        if plan.conflicts:
            entry["problems"] = list(plan.conflicts)
        batches.append(entry)
    unknown = sorted({rel for table, held in ledger.items() for (rel, _sha) in held if (table, rel) not in known})
    tables = {
        qualified(config, table): {"rows": sum(held.values()), "snapshot_id": snapshots.get(table)}
        for table, held in ledger.items()
    }
    ok = all(b["state"] in (LOADED, PENDING) for b in batches) and not unknown
    # A load without a commit record is filled by the next load or sync, as a pending batch is loaded.
    report = {
        "batches": batches,
        "unknown_source_files": unknown,
        "tables": tables,
        "loads_without_commit_record": commit_gaps(config, props),
    }
    return report, ok


# --------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    # Run reports go to a directory that two writers share through its group
    # (the ingest container and the Dagster code location; compose.ingest.yaml).
    os.umask(0o007)
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    sub = parser.add_subparsers(dest="command", required=True)
    landing_default = os.environ.get("MG_LANDING_DIR")
    landing_help = "landing directory (default: $MG_LANDING_DIR)"
    b = sub.add_parser("batches", help="list the batches that pass their checks")
    b.add_argument("--landing", type=Path, default=landing_default, required=not landing_default, help=landing_help)
    ld = sub.add_parser("load", help="check one batch and append the files of it that Bronze does not hold yet")
    ld.add_argument("--landing", type=Path, default=landing_default, required=not landing_default, help=landing_help)
    ld.add_argument("--batch", required=True)
    sy = sub.add_parser("sync", help="load every batch that Bronze does not fully hold, oldest first")
    sy.add_argument("--landing", type=Path, default=landing_default, required=not landing_default, help=landing_help)
    runs_default = os.environ.get("MG_DLT_RUNS_DIR") or None
    for command in (ld, sy):
        command.add_argument(
            "--runs-dir",
            type=Path,
            default=runs_default,
            help="write a run report per dlt load here (default: $MG_DLT_RUNS_DIR; none if unset)",
        )
    st = sub.add_parser("status", help="compare each batch with what Bronze holds")
    st.add_argument("--landing", type=Path, default=landing_default, required=not landing_default, help=landing_help)
    sub.add_parser("check-config", help="validate the configuration")
    sub.add_parser("schema", help="print the JSON Schema of the configuration")
    args = parser.parse_args(argv)

    try:
        if args.command == "schema":
            print(json.dumps(json_schema(), indent=JSON_INDENT))
            return 0
        config = load_config(args.config)
        if args.command == "check-config":
            print(f"ok: {args.config}")
            return 0
        if args.command == "batches":
            batches, problems = list_batches(args.landing, config["landing"]["require_synthetic"], capture=config["capture"])
            for batch in batches:
                print(f"{batch.date} {sum(f.rows for f in batch.files)} rows in {len(batch.files)} file(s)")
            for problem in problems:
                print(f"problem: {problem}", file=sys.stderr)
            return 1 if problems else 0
        secrets_dir = Path(os.environ.get("MG_SECRETS_DIR", "/run/secrets"))
        if args.command == "load":
            print(json.dumps(load_batch(config, args.landing, args.batch, secrets_dir, args.runs_dir), indent=JSON_INDENT))
            return 0
        if args.command == "sync":
            summary, stopped = sync(config, args.landing, secrets_dir, args.runs_dir)
            print(json.dumps(summary, indent=JSON_INDENT))
            if stopped:
                print(f"error: {stopped}", file=sys.stderr)
                return 1
            return 0
        if args.command == "status":
            report, ok = status(config, args.landing, secrets_dir)
            print(json.dumps(report, indent=JSON_INDENT))
            return 0 if ok else 1
    except IngestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - dlt, PyIceberg and network errors
        # The type and message only: a traceback could include configuration values.
        print(f"could not run: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_USAGE
    return EXIT_USAGE  # pragma: no cover


if __name__ == "__main__":
    sys.exit(main())
