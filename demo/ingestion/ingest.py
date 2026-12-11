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
    _mg_source_line and _mg_source_sha256 (besides dlt's _dlt_load_id, _dlt_id).

Before anything is loaded, every file of the batch is checked against its
manifest (SHA-256 and row count), and the manifest must be labeled synthetic.

Commands:
  batches [--landing DIR]    List the batches whose manifest and files check out.
  load [--landing DIR] --batch YYYY-MM-DD
                             Check one batch, then append it to Bronze.
  check-config               Validate bronze.toml.
  schema                     Print the JSON Schema of bronze.toml.

`load` appends: loading the same batch twice duplicates its rows. Tracking
which batches are loaded is the next W5 deliverable (incremental load).

--landing defaults to $MG_LANDING_DIR. Secrets are named in bronze.toml (`*_ref`) and read from files in
MG_SECRETS_DIR (default /run/secrets), never from the configuration.

Exit codes: 0 ok, 1 a problem (invalid configuration, a batch that fails its
checks), 2 could not run (for example the catalog is unreachable).
The checks and the configuration need only the standard library; `load`
imports dlt. Python 3.11+.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import tomllib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DEFAULT_CONFIG = HERE / "bronze.toml"
CONFIG_SCHEMA_VERSION = 1
LANDING_FORMAT = "synthetic-retail-v1"
SOURCE_TABLES = ("stores", "products", "customers", "orders", "order_items", "payments", "returns")
PROVENANCE_COLUMNS = ("_mg_batch_date", "_mg_source_file", "_mg_source_line", "_mg_source_sha256")
MANIFEST_DIR = "_manifests"


class IngestError(Exception):
    """A problem the user can fix: invalid configuration or a batch that fails its checks."""


# --------------------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------------------

NAME = r"^[a-z][a-z0-9_]{0,62}$"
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
        Field("uri", "string", "Iceberg REST catalog endpoint.", URL),
        Field("warehouse", "string", "Polaris catalog name.", NAME),
        Field("principal", "string", "Client ID of the catalog principal that writes.", NAME),
        Field("secret_ref", "string", "Name of the secret file with the principal's client secret.", SECRET_REF),
    ),
    "storage": (
        Field("bucket_url", "string", "Base location of the tables; inside the catalog's allowed location.", BUCKET_URL),
        Field("endpoint", "string", "S3 endpoint of the object store.", URL),
        Field("region", "string", "S3 region name.", r"^[a-z0-9-]{1,32}$"),
        Field("access_key_ref", "string", "Name of the secret file with the S3 access key ID.", SECRET_REF),
        Field("secret_key_ref", "string", "Name of the secret file with the S3 secret access key.", SECRET_REF),
    ),
}


def parse_config(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Validate a parsed bronze.toml. Unknown keys are errors."""
    top = dict(data)
    version = top.pop("schema_version", None)
    if isinstance(version, bool) or version != CONFIG_SCHEMA_VERSION:
        raise IngestError(f"config.schema_version: must be {CONFIG_SCHEMA_VERSION}")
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
            if f.name not in table:
                raise IngestError(f"{where}: missing")
            value = table[f.name]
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
            "required": [f.name for f in fields],
            "properties": {f.name: prop(f) for f in fields},
        }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Bronze ingestion configuration",
        "description": "Configuration of demo/ingestion/ingest.py. Secrets are named by reference only.",
        "type": "object",
        "additionalProperties": False,
        "required": ["schema_version", *SECTIONS],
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


def check_batch(landing: Path, date: str, require_synthetic: bool = True) -> Batch:
    """Read one batch's manifest and check every file it lists. Raises IngestError."""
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
    files = []
    for entry in manifest.get("files", []):
        rel = str(entry.get("path", ""))
        table = str(entry.get("table", ""))
        if table not in SOURCE_TABLES or rel != f"{table}/{date}.jsonl":
            raise IngestError(f"{manifest_path}: unexpected file entry {rel!r} for table {table!r}")
        path = landing / rel
        if path.is_symlink() or not path.is_file():
            raise IngestError(f"{path}: listed in the manifest but missing or not a regular file")
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        if digest != entry.get("sha256"):
            raise IngestError(f"{path}: SHA-256 differs from the manifest; refusing the batch")
        if content.count(b"\n") != entry.get("rows") or (content and not content.endswith(b"\n")):
            raise IngestError(f"{path}: row count differs from the manifest; refusing the batch")
        files.append(BatchFile(table, path, rel, int(entry["rows"]), digest))
    return Batch(date, hashlib.sha256(raw).hexdigest(), tuple(files))


def list_batches(landing: Path, require_synthetic: bool = True) -> tuple[list[Batch], list[str]]:
    """All batches in date order, and the problems of those that fail their checks."""
    ok: list[Batch] = []
    problems: list[str] = []
    manifest_dir = landing / MANIFEST_DIR
    if not manifest_dir.is_dir():
        return ok, [f"{manifest_dir}: no manifests"]
    for path in sorted(manifest_dir.glob("*.json")):
        try:
            ok.append(check_batch(landing, path.stem, require_synthetic))
        except IngestError as exc:
            problems.append(str(exc))
    return ok, problems


def rows_of(batch_file: BatchFile, batch_date: str) -> Iterator[dict[str, Any]]:
    """The file's rows as JSON objects, each with its provenance columns."""
    with batch_file.path.open("r", encoding="utf-8") as fh:
        for number, line in enumerate(fh, start=1):
            row = json.loads(line)
            if not isinstance(row, dict):
                raise IngestError(f"{batch_file.path}:{number}: not a JSON object")
            clash = [c for c in PROVENANCE_COLUMNS if c in row]
            if clash or any(k.startswith("_dlt_") for k in row):
                raise IngestError(f"{batch_file.path}:{number}: reserved column name in the source row")
            row["_mg_batch_date"] = batch_date
            row["_mg_source_file"] = batch_file.rel
            row["_mg_source_line"] = number
            row["_mg_source_sha256"] = batch_file.sha256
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


def load_batch(config: dict[str, dict[str, Any]], landing: Path, date: str, secrets_dir: Path) -> dict[str, Any]:
    """Check one batch and append it to Bronze. Returns a summary without secret values."""
    batch = check_batch(landing, date, config["landing"]["require_synthetic"])
    bronze = config["bronze"]
    wanted = [f for t in bronze["tables"] for f in batch.files if f.table == t]
    props = catalog_properties(config, secrets_dir)

    # Telemetry off before dlt is imported (telemetry inventory; .dlt/config.toml says the same).
    os.environ["RUNTIME__DLTHUB_TELEMETRY"] = "false"
    # simplejson, not orjson: orjson 3.13.0 has unfixed advisories and is not installed
    # (scripts/lock.sh). dlt would fall back to simplejson anyway; this makes it explicit.
    os.environ["DLT_USE_JSON"] = "simplejson"
    import dlt
    from dlt.common.configuration import resolve_configuration
    from dlt.common.configuration.specs import AwsCredentials, RuntimeConfiguration
    from dlt.common.json import json as dlt_json
    from dlt.common.runtime import anon_tracker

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
        for batch_file in wanted:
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

    pipeline = dlt.pipeline(
        pipeline_name=bronze["pipeline_name"],
        destination=destination,
        dataset_name=bronze["dataset"],
    )
    info = pipeline.run(src, loader_file_format="parquet")
    info.raise_on_failed_jobs()
    return {
        "batch": batch.date,
        "manifest_sha256": batch.manifest_sha256,
        "tables": {f"{bronze['dataset']}.{bronze['table_prefix']}{f.table}": f.rows for f in wanted},
        "load_ids": list(info.loads_ids),
        # dlt's own state, reported so that tests can check it. The packet capture in
        # tests/integration.sh is the check that matters: no lookup outside the stack.
        "telemetry": {
            "dlthub_telemetry": bool(resolve_configuration(RuntimeConfiguration()).dlthub_telemetry),
            "anonymous_tracker_active": anon_tracker._ANON_TRACKER_ENDPOINT is not None,
        },
        "json_library": getattr(dlt_json, "__name__", type(dlt_json).__name__),
    }


# --------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    sub = parser.add_subparsers(dest="command", required=True)
    landing_default = os.environ.get("MG_LANDING_DIR")
    landing_help = "landing directory (default: $MG_LANDING_DIR)"
    b = sub.add_parser("batches", help="list the batches that pass their checks")
    b.add_argument("--landing", type=Path, default=landing_default, required=not landing_default, help=landing_help)
    ld = sub.add_parser("load", help="check one batch and append it to Bronze")
    ld.add_argument("--landing", type=Path, default=landing_default, required=not landing_default, help=landing_help)
    ld.add_argument("--batch", required=True)
    sub.add_parser("check-config", help="validate the configuration")
    sub.add_parser("schema", help="print the JSON Schema of the configuration")
    args = parser.parse_args(argv)

    try:
        if args.command == "schema":
            print(json.dumps(json_schema(), indent=2))
            return 0
        config = load_config(args.config)
        if args.command == "check-config":
            print(f"ok: {args.config}")
            return 0
        if args.command == "batches":
            batches, problems = list_batches(args.landing, config["landing"]["require_synthetic"])
            for batch in batches:
                print(f"{batch.date} {sum(f.rows for f in batch.files)} rows in {len(batch.files)} file(s)")
            for problem in problems:
                print(f"problem: {problem}", file=sys.stderr)
            return 1 if problems else 0
        if args.command == "load":
            secrets_dir = Path(os.environ.get("MG_SECRETS_DIR", "/run/secrets"))
            summary = load_batch(config, args.landing, args.batch, secrets_dir)
            print(json.dumps(summary, indent=2))
            return 0
    except IngestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - dlt, PyIceberg and network errors
        # The type and message only: a traceback could include configuration values.
        print(f"could not run: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 2  # pragma: no cover


if __name__ == "__main__":
    sys.exit(main())
