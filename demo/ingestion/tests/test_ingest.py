"""Unit tests of the Bronze ingestion's checks and configuration (no dlt needed).

Run from the repository root:

    python3 -m unittest discover -s demo/ingestion/tests -v

The load itself (dlt, Polaris, RustFS) is covered by tests/integration.sh.
"""

from __future__ import annotations

import contextlib
import copy
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import tomllib
import types
import unittest
from collections import Counter
from pathlib import Path
from typing import Any
from unittest import mock

HERE = Path(__file__).resolve().parent
INGESTION_DIR = HERE.parent
REPO = INGESTION_DIR.parent.parent
sys.path.insert(0, str(INGESTION_DIR))
sys.path.insert(0, str(REPO / "demo" / "generator"))

import generate as gen  # noqa: E402
import ingest as ing  # noqa: E402

try:  # Only for CommitRecordsInACatalog; the other tests need the standard library only.
    import pyarrow as pa
    from pyiceberg.catalog.sql import SqlCatalog  # needs SQLAlchemy
    from pyiceberg.expressions import EqualTo

    HAVE_PYICEBERG = True
except ImportError:
    HAVE_PYICEBERG = False

# The shipped configuration, as demo/generator/generator.toml with [cdc]: customers and products
# declared change_log. It is also the one that matches small-cdc.
SHIPPED = INGESTION_DIR / "bronze.toml"
# Every table declared timestamp: the configuration that matches small (no [cdc]).
CONFIG = HERE / "bronze-timestamp.toml"
SCHEMA = INGESTION_DIR / "bronze.schema.json"
SMALL = REPO / "demo" / "generator" / "tests" / "small.toml"
SMALL_CDC = REPO / "demo" / "generator" / "tests" / "small-cdc.toml"
CONFIG_CDC = SHIPPED
DEFAULT_GENERATOR = REPO / "demo" / "generator" / "generator.toml"


def run_cli(*args: str, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    # The generated landing data of these tests is small.toml's (no [cdc]); without --config the
    # command would read the shipped bronze.toml, which declares customers and products change_log.
    if "--config" not in args:
        args = ("--config", str(CONFIG), *args)
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.dict(os.environ, env or {}), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = ing.main(list(args))
    return code, out.getvalue(), err.getvalue()


def raw_config() -> dict[str, Any]:
    with CONFIG.open("rb") as fh:
        return tomllib.load(fh)


class Configuration(unittest.TestCase):
    def test_shipped_config_is_valid(self) -> None:
        self.assertEqual(ing.DEFAULT_CONFIG, SHIPPED)
        config = ing.load_config(SHIPPED)
        self.assertEqual(config["bronze"]["tables"], list(ing.SOURCE_TABLES))
        self.assertEqual(config["catalog"]["principal"], "mg_writer")
        self.assertIs(config["landing"]["require_synthetic"], True)
        self.assertEqual(config["capture"]["order_items"].key, "order_item_id")
        # As demo/generator/generator.toml: the tables its manifests list as change logs are
        # declared change_log, every other table timestamp.
        with tempfile.TemporaryDirectory() as tmp:
            gen.generate(gen.load_config(DEFAULT_GENERATOR), Path(tmp), through=1)
            manifest = json.loads(next((Path(tmp) / ing.MANIFEST_DIR).glob("*.json")).read_text(encoding="utf-8"))
        expected = {t: ing.CHANGE_LOG if t in manifest["cdc"]["tables"] else ing.TIMESTAMP for t in ing.SOURCE_TABLES}
        self.assertEqual({t: c.mode for t, c in config["capture"].items()}, expected)

    def test_name_length_comes_from_the_defaults_file(self) -> None:
        # config/defaults.env MG_DLT_NAME_MAX_CHARS, which connectors/dlt reads too.
        self.assertEqual(ing.NAME_MAX_CHARS, 63)
        self.assertRegex("a" * 63, ing.NAME)
        self.assertNotRegex("a" * 64, ing.NAME)

    def test_connection_comes_from_the_defaults_file_unless_the_config_names_it(self) -> None:
        shared = dict(
            line.split("=", 1)
            for line in (REPO / "config" / "defaults.env").read_text(encoding="utf-8").splitlines()
            if line.startswith("MG_")
        )
        for path in (SHIPPED, CONFIG):
            config = ing.load_config(path)
            port = shared["MG_POLARIS_CATALOG_CONTAINER_PORT"]
            self.assertEqual(config["catalog"]["uri"], f"http://polaris:{port}/api/catalog")
            self.assertEqual(config["storage"]["endpoint"], f"http://rustfs:{shared['MG_RUSTFS_S3_CONTAINER_PORT']}")
            self.assertEqual(config["storage"]["region"], shared["MG_RUSTFS_REGION"])
        named = raw_config()
        named["catalog"]["uri"] = "https://catalog.example/api"
        named["storage"].update(endpoint="https://s3.example", region="eu-west-1")
        config = ing.parse_config(named)
        self.assertEqual(config["catalog"]["uri"], "https://catalog.example/api")
        self.assertEqual((config["storage"]["endpoint"], config["storage"]["region"]), ("https://s3.example", "eu-west-1"))

    def test_timestamp_config_differs_only_in_the_change_log_tables(self) -> None:
        timestamp_only, cdc = ing.load_config(CONFIG), ing.load_config(CONFIG_CDC)
        self.assertEqual({t: c.mode for t, c in timestamp_only["capture"].items()}, {t: ing.TIMESTAMP for t in ing.SOURCE_TABLES})
        self.assertEqual(
            {k: v for k, v in cdc.items() if k != "capture"}, {k: v for k, v in timestamp_only.items() if k != "capture"}
        )
        changed = {t: c.mode for t, c in cdc["capture"].items() if c != timestamp_only["capture"][t]}
        self.assertEqual(changed, {"customers": ing.CHANGE_LOG, "products": ing.CHANGE_LOG})
        # The tables that small-cdc writes as change logs, from its manifests.
        with tempfile.TemporaryDirectory() as tmp:
            config = gen.load_config(SMALL_CDC)
            gen.generate(config, Path(tmp), through=1)
            manifest = json.loads(next((Path(tmp) / ing.MANIFEST_DIR).glob("*.json")).read_text(encoding="utf-8"))
        self.assertEqual(sorted(changed), sorted(manifest["cdc"]["tables"]))

    def test_schema_file_is_current(self) -> None:
        self.assertEqual(json.loads(SCHEMA.read_text(encoding="utf-8")), ing.json_schema())

    def test_config_holds_no_secret_values(self) -> None:
        for path in (SHIPPED, CONFIG):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"(?im)^\s*(password|secret|access_key|secret_key|credential)\s*=", path.name)

    def bad(self, change: Any, message: str) -> None:
        data = raw_config()
        change(data)
        with self.assertRaisesRegex(ing.IngestError, message):
            ing.parse_config(data)

    def test_rejections(self) -> None:
        cases: list[tuple[Any, str]] = [
            (lambda d: d.update(schema_version=1), "schema_version"),
            (lambda d: d.update(schema_version=True), "schema_version"),
            (lambda d: d.update(extra=1), "unknown key"),
            (lambda d: d["bronze"].update(mode="replace"), "unknown key"),
            (lambda d: d.pop("storage"), r"missing table \[storage\]"),
            (lambda d: d["catalog"].pop("principal"), "catalog.principal: missing"),
            (lambda d: d["landing"].update(require_synthetic=False), "must be true"),
            (lambda d: d["landing"].update(require_synthetic="true"), "true or false"),
            (lambda d: d["landing"].update(format="csv"), "landing.format"),
            (lambda d: d["bronze"].update(tables=[]), "non-empty list"),
            (lambda d: d["bronze"].update(tables=["orders", "orders"]), "listed twice"),
            (lambda d: d["bronze"].update(tables=["accounts"]), "unknown table"),
            (lambda d: d["bronze"].update(dataset="Bronze"), "invalid value"),
            (lambda d: d["bronze"].update(pipeline_name=7), "must be a string"),
            (lambda d: d["catalog"].update(uri="http://polaris:8181/api catalog"), "invalid value"),
            (lambda d: d["catalog"].update(uri="file:///etc/passwd"), "invalid value"),
            (lambda d: d["catalog"].update(secret_ref="../polaris_root_secret"), "invalid value"),
            (lambda d: d["storage"].update(bucket_url="s3://warehouse/../other"), "invalid value"),
            (lambda d: d["storage"].update(bucket_url="file:///tmp/x"), "invalid value"),
            (lambda d: d.pop("capture"), r"missing table \[capture\]"),
            (lambda d: d["capture"].pop("orders"), "no entry for table"),
            (lambda d: d["bronze"].update(tables=["orders"]), "not in bronze.tables"),
            (lambda d: d["capture"].update(orders="timestamp"), "must be a table with mode and key"),
            (lambda d: d["capture"]["orders"].update(mode="snapshot"), "capture.orders.mode: must be one of"),
            (lambda d: d["capture"]["orders"].update(mode="TIMESTAMP"), "capture.orders.mode: must be one of"),
            (lambda d: d["capture"]["orders"].pop("key"), "capture.orders.key: missing"),
            (lambda d: d["capture"]["orders"].update(key="Order ID"), "capture.orders.key: invalid"),
            (lambda d: d["capture"]["orders"].update(key="_mg_seq"), "capture.orders.key: invalid"),
            (lambda d: d["capture"]["orders"].update(key=["order_id"]), "capture.orders.key: invalid"),
            (lambda d: d["capture"]["orders"].update(order_column="updated_at"), "capture.orders: unknown key"),
        ]
        for change, message in cases:
            with self.subTest(message=message):
                self.bad(change, message)

    def test_invalid_toml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.toml"
            path.write_text("schema_version = \n", encoding="utf-8")
            with self.assertRaisesRegex(ing.IngestError, "invalid TOML"):
                ing.load_config(path)

    def test_dlt_telemetry_off_in_dlt_config(self) -> None:
        with (INGESTION_DIR / ".dlt" / "config.toml").open("rb") as fh:
            dlt_config = tomllib.load(fh)
        self.assertIs(dlt_config["runtime"]["dlthub_telemetry"], False)
        self.assertNotIn("secrets", [p.stem for p in (INGESTION_DIR / ".dlt").iterdir()])

    def test_load_sets_dlt_environment_before_importing_dlt(self) -> None:
        source = (INGESTION_DIR / "ingest.py").read_text(encoding="utf-8")
        first_import = source.index("import dlt\n")
        self.assertEqual(source.count("import dlt\n"), 1)
        for setting in ('os.environ["RUNTIME__DLTHUB_TELEMETRY"] = "false"', 'os.environ["DLT_USE_JSON"] = "simplejson"'):
            with self.subTest(setting=setting):
                self.assertLess(source.index(setting), first_import)


class Packaging(unittest.TestCase):
    def test_requirements_are_pinned_with_hashes(self) -> None:
        lines = (INGESTION_DIR / "requirements.txt").read_text(encoding="utf-8").splitlines()
        pins = [line for line in lines if line and not line[0].isspace() and not line.startswith("#")]
        self.assertGreater(len(pins), 10)
        # orjson 3.13.0 has unfixed advisories (PYSEC-2026-4403 to -4406); dlt uses simplejson instead.
        self.assertFalse([p for p in pins if p.lower().startswith("orjson==")])
        self.assertTrue([p for p in pins if p.startswith("simplejson==")])
        for i, line in enumerate(lines):
            if line in pins:
                with self.subTest(pin=line):
                    self.assertRegex(line, r"^[A-Za-z0-9_.\[\],-]+==[^ ]+( ;.*)? \\$")
                    self.assertIn("--hash=sha256:", lines[i + 1])
        top = (INGESTION_DIR / "requirements.in").read_text(encoding="utf-8")
        for name, version in re.findall(r"(?m)^([a-z0-9-]+)\[[^\]]*\]==([0-9.]+)$", top):
            with self.subTest(package=name):
                self.assertTrue(any(p.startswith(f"{name}=={version} ") for p in pins))

    def test_compose_service_is_confined(self) -> None:
        for path in (INGESTION_DIR / "compose.ingest.yaml", HERE / "compose.test.yaml"):
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertRegex(text, r"image: python:[0-9.]+-slim@sha256:[0-9a-f]{64}\n")
                self.assertNotIn("ports:", text)
                self.assertNotIn("privileged", text)
                self.assertIn("cap_drop: [ALL]", text)
                self.assertIn('security_opt: ["no-new-privileges:true"]', text)
                self.assertIn("networks: [internal]", text)
                # A non-root user and group from config/defaults.env (ADR-0022).
                self.assertIn('user: "${MG_INGEST_UID:?}:${MG_INGEST_GID:?}"', text)
                self.assertGreater(int(ing._shared_default("MG_INGEST_UID")), 0)
                self.assertGreater(int(ing._shared_default("MG_INGEST_GID")), 0)
                if path.name == "compose.ingest.yaml":
                    self.assertIn("DLT_USE_JSON: simplejson", text)
                    self.assertIn('RUNTIME__DLTHUB_TELEMETRY: "false"', text)
                for mount in re.findall(r"(?m)^      - (\$\{[A-Z_]+:\?\}:[^ \n]+)$", text):
                    self.assertTrue(mount.endswith(":ro"), mount)


class LandingBatches(unittest.TestCase):
    """check_batch and list_batches on a generated copy of the small configuration."""

    GENERATOR_CONFIG = SMALL
    INGEST_CONFIG = CONFIG
    CHANGE_LOG_TABLES: frozenset[str] = frozenset()

    _tmp: tempfile.TemporaryDirectory[str]
    source: Path
    config: gen.Config
    dates: list[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.source = Path(cls._tmp.name) / "landing"
        cls.config = gen.load_config(cls.GENERATOR_CONFIG)
        gen.generate(cls.config, cls.source)
        cls.dates = [cls.config.date_of(d).isoformat() for d in range(1, cls.config.days + 1)]
        cls.capture = ing.load_config(cls.INGEST_CONFIG)["capture"]

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def check_batch(self, date: str, require_synthetic: bool = True, capture: dict[str, ing.Capture] | None = None) -> ing.Batch:
        return ing.check_batch(self.landing, date, require_synthetic, capture=self.capture if capture is None else capture)

    def list_batches(self, landing: Path) -> tuple[list[ing.Batch], list[str]]:
        return ing.list_batches(landing, capture=self.capture)

    def setUp(self) -> None:
        self._work = tempfile.TemporaryDirectory()
        self.landing = Path(self._work.name) / "landing"
        # A fresh copy per test, so that tampering stays local.
        for path in self.source.rglob("*"):
            target = self.landing / path.relative_to(self.source)
            if path.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(path.read_bytes())

    def tearDown(self) -> None:
        self._work.cleanup()

    def manifest_path(self, date: str) -> Path:
        return self.landing / ing.MANIFEST_DIR / f"{date}.json"

    def edit_manifest(self, date: str, change: Any) -> None:
        path = self.manifest_path(date)
        manifest = json.loads(path.read_text(encoding="utf-8"))
        change(manifest)
        path.write_text(json.dumps(manifest), encoding="utf-8")

    def test_generated_batches_pass(self) -> None:
        batches, problems = self.list_batches(self.landing)
        self.assertEqual(problems, [])
        self.assertEqual([b.date for b in batches], self.dates)
        first = batches[0]
        self.assertLessEqual({"stores", "products", "customers", "orders"}, {f.table for f in first.files})
        self.assertLessEqual({f.table for f in first.files}, set(ing.SOURCE_TABLES))
        for f in first.files:
            self.assertEqual(f.rel, f"{f.table}/{first.date}.jsonl")
            self.assertEqual(f.rows, len(f.path.read_bytes().splitlines()))
        self.assertEqual({f.table for b in batches for f in b.files if f.cdc}, set(self.CHANGE_LOG_TABLES))

    def test_changed_file_is_refused(self) -> None:
        date = self.dates[-1]
        path = self.landing / "orders" / f"{date}.jsonl"
        path.write_bytes(path.read_bytes().replace(b'"USD"', b'"usd"', 1))
        with self.assertRaisesRegex(ing.IngestError, "SHA-256 differs"):
            self.check_batch(date)
        batches, problems = self.list_batches(self.landing)
        self.assertEqual(len(batches), len(self.dates) - 1)
        self.assertEqual(len(problems), 1)
        self.assertIn(date, problems[0])

    def test_row_count_must_match(self) -> None:
        date = self.dates[0]
        self.edit_manifest(date, lambda m: m["files"][0].update(rows=m["files"][0]["rows"] + 1))
        with self.assertRaisesRegex(ing.IngestError, "row count differs"):
            self.check_batch(date)

    def test_unsynthetic_batch_is_refused(self) -> None:
        date = self.dates[0]
        for value in (False, "true", None):
            with self.subTest(synthetic=value):
                self.edit_manifest(date, lambda m, v=value: m.update(synthetic=v))
                with self.assertRaisesRegex(ing.IngestError, "not labeled synthetic"):
                    self.check_batch(date)
                self.check_batch(date, require_synthetic=False)

    def test_batch_date_must_match(self) -> None:
        date = self.dates[0]
        self.edit_manifest(date, lambda m: m.update(batch_date=self.dates[1]))
        with self.assertRaisesRegex(ing.IngestError, "batch_date"):
            self.check_batch(date)

    def test_file_entries_stay_in_their_table_directory(self) -> None:
        date = self.dates[0]
        for path, table in (
            (f"../orders/{date}.jsonl", "orders"),
            (f"customers/{date}.jsonl", "orders"),
            (f"orders/{self.dates[1]}.jsonl", "orders"),
            (f"accounts/{date}.jsonl", "accounts"),
            ("/etc/passwd", "orders"),
        ):
            with self.subTest(path=path):
                self.edit_manifest(date, lambda m, p=path, t=table: m["files"][0].update(path=p, table=t))
                with self.assertRaisesRegex(ing.IngestError, "unexpected file entry"):
                    self.check_batch(date)

    def test_symlinks_are_refused(self) -> None:
        date = self.dates[0]
        orders = self.landing / "orders" / f"{date}.jsonl"
        moved = self.landing / "elsewhere.jsonl"
        orders.rename(moved)
        orders.symlink_to(moved)
        with self.assertRaisesRegex(ing.IngestError, "not a regular file"):
            self.check_batch(date)
        manifest = self.manifest_path(self.dates[1])
        manifest.rename(self.landing / "m.json")
        manifest.symlink_to(self.landing / "m.json")
        with self.assertRaisesRegex(ing.IngestError, "no manifest"):
            self.check_batch(self.dates[1])

    def test_dates_are_strict(self) -> None:
        for value in ("2026-4-1", "20260401", "2026-02-30", "../x", ""):
            with self.subTest(value=value), self.assertRaisesRegex(ing.IngestError, "not a batch date"):
                self.check_batch(value)
        with self.assertRaisesRegex(ing.IngestError, "no manifest"):
            self.check_batch("2030-01-01")

    def test_missing_manifest_directory(self) -> None:
        batches, problems = self.list_batches(self.landing / "nothing")
        self.assertEqual(batches, [])
        self.assertIn("no manifests", problems[0])

    def test_rows_carry_provenance(self) -> None:
        batch = self.check_batch(self.dates[0])
        orders = next(f for f in batch.files if f.table == "orders")
        source_lines = orders.path.read_text(encoding="utf-8").splitlines()
        rows = list(ing.rows_of(orders, batch.date))
        self.assertEqual(len(rows), len(source_lines))
        for number, (row, line) in enumerate(zip(rows, source_lines, strict=True), start=1):
            expected = json.loads(line)
            expected.update(
                _mg_batch_date=batch.date,
                _mg_source_file=orders.rel,
                _mg_source_line=number,
                _mg_source_sha256=orders.sha256,
                _mg_capture=ing.TIMESTAMP,
            )
            self.assertEqual(row, expected)

    def test_reserved_column_names_are_refused(self) -> None:
        batch = self.check_batch(self.dates[0])
        orders = next(f for f in batch.files if f.table == "orders")
        for content in ('{"_mg_source_line": 1}\n', '{"_mg_op": "insert"}\n', '{"_mg_later": 1}\n', '{"_dlt_id": "x"}\n'):
            with self.subTest(content=content):
                orders.path.write_text(content, encoding="utf-8")
                with self.assertRaisesRegex(ing.IngestError, "reserved column name"):
                    list(ing.rows_of(orders, batch.date))
        orders.path.write_text("[1, 2]\n", encoding="utf-8")
        with self.assertRaisesRegex(ing.IngestError, "not a JSON object"):
            list(ing.rows_of(orders, batch.date))

    def test_change_log_tables_must_carry_change_columns(self) -> None:
        date = self.dates[0]
        cdc = {"tables": ["orders", *sorted(self.CHANGE_LOG_TABLES)], "op_column": "change_op", "seq_column": "change_seq"}
        self.edit_manifest(date, lambda m: m.update(cdc=cdc))
        capture = {**self.capture, "orders": ing.Capture(ing.CHANGE_LOG, "order_id")}
        with self.assertRaisesRegex(ing.IngestError, rf"orders/{date}\.jsonl:1: change_op must be one of"):
            self.check_batch(date, capture=capture)

    def test_a_batch_must_match_the_declared_capture_modes(self) -> None:
        date = self.dates[0]
        # The manifest says orders are change events; the configuration declares them timestamp.
        cdc = {"tables": ["orders", *self.CHANGE_LOG_TABLES], "op_column": "change_op", "seq_column": "change_seq"}
        self.edit_manifest(date, lambda m: m.update(cdc=cdc))
        with self.assertRaisesRegex(ing.IngestError, "declares orders as timestamp, but the batch carries change events"):
            self.check_batch(date)
        batches, problems = self.list_batches(self.landing)
        self.assertNotIn(date, [b.date for b in batches])
        self.assertEqual(len(problems), 1)
        # The configuration declares stores change_log; the manifest has no change events for them.
        self.edit_manifest(
            date, lambda m: m["cdc"].update(tables=sorted(self.CHANGE_LOG_TABLES)) if self.CHANGE_LOG_TABLES else m.pop("cdc")
        )
        capture = {**self.capture, "stores": ing.Capture(ing.CHANGE_LOG, "store_id")}
        with self.assertRaisesRegex(ing.IngestError, "declares stores as change_log, but the batch's manifest has no change"):
            self.check_batch(date, capture=capture)

    def test_the_declaration_applies_to_the_files_still_to_load(self) -> None:
        # stores switch to change_log after this batch was loaded as timestamp rows:
        # read_batch keeps the manifest's mode, and only files still to load are checked.
        date = self.dates[0]
        capture = {**self.capture, "stores": ing.Capture(ing.CHANGE_LOG, "store_id")}
        batch = ing.read_batch(self.landing, date)
        stores = next(f for f in batch.files if f.table == "stores")
        self.assertFalse(stores.cdc)
        self.assertEqual(ing.check_capture(batch, [], capture), ())
        with self.assertRaisesRegex(ing.IngestError, "declares stores as change_log"):
            ing.check_capture(batch, [stores], capture)
        with self.assertRaisesRegex(ing.IngestError, "declares stores as change_log"):
            self.check_batch(date, capture=capture)
        # check_capture re-reads the file: a file changed after read_batch is refused.
        stores.path.write_bytes(stores.path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ing.IngestError, "SHA-256 differs"):
            ing.check_capture(batch, [stores], self.capture)

    def replace_orders(self, date: str, lines: list[str]) -> None:
        content = "".join(line + "\n" for line in lines).encode("utf-8")
        (self.landing / "orders" / f"{date}.jsonl").write_bytes(content)

        def fix(manifest: dict[str, Any]) -> None:
            entry = next(e for e in manifest["files"] if e["table"] == "orders")
            entry.update(sha256=hashlib.sha256(content).hexdigest(), rows=content.count(b"\n"))

        self.edit_manifest(date, fix)

    def test_every_row_has_its_key_and_a_utc_updated_at(self) -> None:
        date = self.dates[0]
        good = (self.landing / "orders" / f"{date}.jsonl").read_text(encoding="utf-8").splitlines()
        first = json.loads(good[0])
        cases: list[tuple[dict[str, Any], str]] = [
            ({"order_id": ""}, "key column order_id must be"),
            ({"order_id": None}, "key column order_id must be"),
            ({"order_id": 1.5}, "key column order_id must be"),
            ({"order_id": True}, "key column order_id must be"),
            ({"updated_at": "2026-03-28 09:00:00"}, "updated_at must be a UTC time"),
            ({"updated_at": None}, "updated_at must be a UTC time"),
        ]
        for change, message in cases:
            with self.subTest(change=change):
                self.replace_orders(date, [json.dumps({**first, **change}), *good[1:]])
                with self.assertRaisesRegex(ing.IngestError, rf"orders/{date}\.jsonl:1: {re.escape(message)}"):
                    self.check_batch(date)
        missing = {k: v for k, v in first.items() if k != "order_id"}
        self.replace_orders(date, [json.dumps(missing), *good[1:]])
        with self.assertRaisesRegex(ing.IngestError, "key column order_id must be"):
            self.check_batch(date)
        # An integer key is a key too.
        self.replace_orders(date, [json.dumps({**first, "order_id": 7}), *good[1:]])
        self.check_batch(date)

    def test_rows_carry_their_capture_mode(self) -> None:
        batches, problems = self.list_batches(self.landing)
        self.assertEqual(problems, [])
        for batch in batches:
            for f in batch.files:
                expected = self.capture[f.table]
                self.assertEqual((f.capture, f.key), (expected.mode, expected.key))
                self.assertEqual({row["_mg_capture"] for row in ing.rows_of(f, batch.date)}, {expected.mode})

    # Full loads: every row of a table as of a time (the manifest's "full_load")

    def full_load(self, date: str, tables: list[str], as_of: str) -> None:
        """List tables of the batch under the manifest's full_load (and no longer under its cdc)."""

        def change(manifest: dict[str, Any]) -> None:
            manifest["full_load"] = {"tables": tables, "as_of": as_of}
            if "cdc" in manifest:
                rest = [t for t in manifest["cdc"]["tables"] if t not in tables]
                if rest:
                    manifest["cdc"]["tables"] = rest
                else:
                    manifest.pop("cdc")

        self.edit_manifest(date, change)

    def test_a_full_load_is_accepted_under_either_mode(self) -> None:
        date = self.dates[0]
        as_of = f"{date}T23:59:59Z"
        stores_rows = self.landing / "stores" / f"{date}.jsonl"
        if self.CHANGE_LOG_TABLES:
            return  # the change-log tables' rows carry change columns; the timestamp case below covers the checks
        self.full_load(date, ["stores"], as_of)
        for mode in (ing.TIMESTAMP, ing.CHANGE_LOG):
            with self.subTest(mode=mode):
                batch = self.check_batch(date, capture={**self.capture, "stores": ing.Capture(mode, "store_id")})
                stores = next(f for f in batch.files if f.table == "stores")
                self.assertEqual((stores.capture, stores.as_of, stores.key), (ing.FULL_LOAD, as_of, "store_id"))
                rows = list(ing.rows_of(stores, batch.date))
                self.assertEqual(len(rows), len(stores_rows.read_bytes().splitlines()))
                self.assertEqual({(r["_mg_capture"], r["_mg_full_load_at"]) for r in rows}, {(ing.FULL_LOAD, as_of)})
                self.assertEqual({k for r in rows for k in r} & set(ing.CHANGE_COLUMNS), set())
        others = [f for f in self.check_batch(date).files if f.table != "stores"]
        self.assertTrue(others)
        for f in others:
            self.assertNotIn("_mg_full_load_at", next(ing.rows_of(f, date)))

    def test_a_full_load_is_checked(self) -> None:
        date = self.dates[0]
        cases: list[tuple[Any, str]] = [
            ({"tables": ["stores"]}, "full_load must be an object with exactly tables and as_of"),
            ({"tables": [], "as_of": f"{date}T23:59:59Z"}, "full_load.tables must be a non-empty list"),
            ({"tables": ["stores", "stores"], "as_of": f"{date}T23:59:59Z"}, "full_load.tables must be a non-empty list"),
            ({"tables": ["nope"], "as_of": f"{date}T23:59:59Z"}, "full_load.tables must be a non-empty list"),
            ({"tables": ["stores"], "as_of": f"{date} 23:59:59"}, "full_load.as_of must be a UTC time"),
        ]
        for spec, message in cases:
            with self.subTest(spec=spec):
                self.edit_manifest(date, lambda m, v=spec: m.update(full_load=v))
                with self.assertRaisesRegex(ing.IngestError, re.escape(message)):
                    self.check_batch(date)
        # A table of the full load without a file in the batch.
        self.edit_manifest(date, lambda m: m.update(full_load={"tables": ["returns"], "as_of": f"{date}T23:59:59Z"}))
        if not any(f.table == "returns" for f in ing.read_batch(self.landing, self.dates[1]).files):
            with self.assertRaisesRegex(ing.IngestError, "full_load lists table.s. returns without a file"):
                self.check_batch(date)
        # A row changed after the full load's time cannot be in it.
        self.edit_manifest(date, lambda m: m.update(full_load={"tables": ["stores"], "as_of": "2000-01-01T00:00:00Z"}))
        later = rf"stores/{date}\.jsonl:1: updated_at .* is later than the full load's time"
        with self.assertRaisesRegex(ing.IngestError, later):
            self.check_batch(date)
        # A table cannot be both a change log and a full load in one batch.
        if self.CHANGE_LOG_TABLES:
            table = sorted(self.CHANGE_LOG_TABLES)[0]
            self.edit_manifest(date, lambda m: m.update(full_load={"tables": [table], "as_of": f"{date}T23:59:59Z"}))
            with self.assertRaisesRegex(ing.IngestError, f"table.s. {table} listed under both cdc and full_load"):
                self.check_batch(date)


class ChangeEventBatches(LandingBatches):
    """The same checks with [cdc] (ADR-0016), and the change-event columns of customers and products."""

    GENERATOR_CONFIG = SMALL_CDC
    INGEST_CONFIG = CONFIG_CDC
    CHANGE_LOG_TABLES = frozenset({"customers", "products"})
    SPEC: dict[str, Any] = {"tables": ["customers", "products"], "op_column": "change_op", "seq_column": "change_seq"}

    def lines(self, date: str, table: str) -> list[str]:
        return (self.landing / table / f"{date}.jsonl").read_text(encoding="utf-8").splitlines()

    def write_file(self, date: str, table: str, content: bytes) -> None:
        """Replace a landing file and update its manifest entry, so that only the row checks can refuse it."""
        rel = f"{table}/{date}.jsonl"
        (self.landing / rel).write_bytes(content)

        def change(manifest: dict[str, Any]) -> None:
            entry = next(e for e in manifest["files"] if e["path"] == rel)
            entry.update(sha256=hashlib.sha256(content).hexdigest(), rows=content.count(b"\n"))

        self.edit_manifest(date, change)

    def write_lines(self, date: str, table: str, lines: list[str]) -> None:
        self.write_file(date, table, "".join(line + "\n" for line in lines).encode("utf-8"))

    def test_manifest_declares_the_change_log_tables(self) -> None:
        for date in self.dates:
            manifest = json.loads(self.manifest_path(date).read_text(encoding="utf-8"))
            self.assertEqual(manifest["cdc"], self.SPEC)

    def test_change_rows_carry_change_columns(self) -> None:
        batches, problems = self.list_batches(self.landing)
        self.assertEqual(problems, [])
        ops: Counter[tuple[str, str]] = Counter()
        seqs: list[int] = []
        for batch in batches:
            for f in batch.files:
                source = [json.loads(line) for line in f.path.read_text(encoding="utf-8").splitlines()]
                for row, line in zip(ing.rows_of(f, batch.date), source, strict=True):
                    where = f"{f.rel}:{row['_mg_source_line']}"
                    # The source columns stay as they arrived, change_op and change_seq included.
                    self.assertEqual({k: v for k, v in row.items() if not k.startswith("_mg_")}, line, where)
                    if not f.cdc:
                        self.assertFalse(set(ing.CHANGE_COLUMNS) & row.keys(), where)
                        continue
                    self.assertEqual(list(row)[-4:], list(ing.CHANGE_COLUMNS), where)
                    expected = {
                        "_mg_op": line["change_op"],
                        "_mg_seq": line["change_seq"],
                        "_mg_source_ts": line["updated_at"],
                        "_mg_tx_id": batch.date,
                    }
                    self.assertEqual({c: row[c] for c in ing.CHANGE_COLUMNS}, expected, where)
                    ops[(f.table, row["_mg_op"])] += 1
                    seqs.append(row["_mg_seq"])
        truth = json.loads(self.manifest_path(self.dates[-1]).read_text(encoding="utf-8"))["truth_through_batch"]["cdc"]
        self.assertEqual(dict(ops), {(t, op): n for t, by_op in truth["changes"].items() for op, n in by_op.items() if n})
        self.assertGreater(ops[("customers", "delete")], 0)
        self.assertGreater(ops[("products", "delete")], 0)
        # One sequence over both tables and all batches, each number once. Numbers
        # can be missing: they belong to changes that arrive after the last batch.
        self.assertEqual(len(set(seqs)), len(seqs))
        self.assertEqual(min(seqs), 1)

    def test_a_late_delete_keeps_its_source_time(self) -> None:
        manifest = json.loads(self.manifest_path(self.dates[-1]).read_text(encoding="utf-8"))
        late = manifest["truth_through_batch"]["cdc"]["fixtures"]["late_delete"]
        batch = self.check_batch(late["arrival_batch_date"])
        customers = next(f for f in batch.files if f.table == "customers")
        row = next(r for r in ing.rows_of(customers, batch.date) if r["customer_id"] == late["customer_id"])
        self.assertEqual(row["_mg_op"], "delete")
        self.assertEqual(row["_mg_seq"], late["change_seq"])
        self.assertEqual(row["_mg_source_ts"], late["deleted_at"])
        self.assertEqual(row["_mg_tx_id"], late["arrival_batch_date"])
        self.assertLess(row["_mg_source_ts"][:10], row["_mg_tx_id"])

    def test_invalid_change_events_are_refused(self) -> None:
        date = self.dates[0]
        good = self.lines(date, "customers")
        first = json.loads(good[0])
        taken = json.loads(self.lines(date, "products")[0])["change_seq"]
        invalid_op = "change_op must be one of"
        invalid_seq = "change_seq must be an integer"
        invalid_time = "updated_at must be a UTC time"
        cases: list[tuple[dict[str, Any], str]] = [
            ({"change_op": "upsert"}, invalid_op),
            ({"change_op": "DELETE"}, invalid_op),
            ({"change_op": None}, invalid_op),
            ({"change_op": ["insert"]}, invalid_op),
            ({"change_seq": "7"}, invalid_seq),
            ({"change_seq": True}, invalid_seq),
            ({"change_seq": 1.0}, invalid_seq),
            ({"change_seq": 0}, invalid_seq),
            ({"change_seq": -1}, invalid_seq),
            ({"change_seq": 2**63}, invalid_seq),
            ({"change_seq": None}, invalid_seq),
            ({"updated_at": "2026-03-28 09:00:00"}, invalid_time),
            ({"updated_at": "2026-03-28T09:00:00+09:00"}, invalid_time),
            ({"updated_at": "2026-02-30T09:00:00Z"}, invalid_time),
            ({"updated_at": 1774688400}, invalid_time),
            ({"updated_at": None}, invalid_time),
            ({"change_seq": taken}, f"change_seq {taken} is used by another change of the batch"),
        ]
        for change, message in cases:
            with self.subTest(change=change):
                self.write_lines(date, "customers", [json.dumps({**first, **change}), *good[1:]])
                with self.assertRaisesRegex(ing.IngestError, rf"customers/{date}\.jsonl:1: {re.escape(message)}"):
                    self.check_batch(date)
                batches, problems = self.list_batches(self.landing)
                self.assertNotIn(date, [b.date for b in batches])
                self.assertEqual(len(problems), 1)
        for column in ("change_op", "change_seq", "updated_at"):
            with self.subTest(missing=column):
                row = {k: v for k, v in first.items() if k != column}
                self.write_lines(date, "customers", [json.dumps(row), *good[1:]])
                with self.assertRaisesRegex(ing.IngestError, rf"customers/{date}\.jsonl:1: {column} must"):
                    self.check_batch(date)
        # Twice in one file.
        second = json.loads(good[1])
        self.write_lines(date, "customers", [good[0], json.dumps({**second, "change_seq": first["change_seq"]}), *good[2:]])
        with self.assertRaisesRegex(ing.IngestError, rf"customers/{date}\.jsonl:2: change_seq {first['change_seq']} is used"):
            self.check_batch(date)
        for content, message in ((b"{\n", "not JSON"), (b"[1]\n", "not a JSON object"), (b"\xff\n", "not UTF-8")):
            with self.subTest(content=content):
                self.write_file(date, "customers", content)
                with self.assertRaisesRegex(ing.IngestError, message):
                    self.check_batch(date)

    def test_rows_of_checks_change_events_again(self) -> None:
        date = self.dates[0]
        batch = self.check_batch(date)
        customers = next(f for f in batch.files if f.table == "customers")
        self.assertTrue(customers.cdc)
        first = json.loads(self.lines(date, "customers")[0])
        customers.path.write_text(json.dumps({**first, "change_op": "upsert"}) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(ing.IngestError, "change_op must be one of"):
            list(ing.rows_of(customers, batch.date))

    def test_manifest_cdc_must_have_its_exact_shape(self) -> None:
        date = self.dates[0]
        spec = self.SPEC
        cases: list[tuple[Any, str]] = [
            ([], "cdc must be an object"),
            (None, "cdc must be an object"),
            ({k: v for k, v in spec.items() if k != "seq_column"}, "cdc must be an object"),
            ({**spec, "time_column": "updated_at"}, "cdc must be an object"),
            ({**spec, "op_column": "op"}, "op_column and seq_column must be"),
            ({**spec, "seq_column": "lsn"}, "op_column and seq_column must be"),
            ({**spec, "tables": []}, "cdc.tables must be"),
            ({**spec, "tables": "customers"}, "cdc.tables must be"),
            ({**spec, "tables": ["accounts"]}, "cdc.tables must be"),
            ({**spec, "tables": ["customers", "customers"]}, "cdc.tables must be"),
            ({**spec, "tables": [["customers"]]}, "cdc.tables must be"),
        ]
        for value, message in cases:
            with self.subTest(cdc=value):
                self.edit_manifest(date, lambda m, v=value: m.update(cdc=v))
                with self.assertRaisesRegex(ing.IngestError, message):
                    self.check_batch(date)

    def test_without_cdc_in_the_manifest_the_change_logs_are_refused(self) -> None:
        date = self.dates[0]
        self.edit_manifest(date, lambda m: m.pop("cdc"))
        with self.assertRaisesRegex(ing.IngestError, "declares (customers|products) as change_log"):
            self.check_batch(date)

    def test_change_events_declared_timestamp_are_refused(self) -> None:
        # tests/bronze-timestamp.toml (every table timestamp) does not fit small-cdc: loading
        # its change events as timestamp rows would lose the deletes.
        timestamp_only = ing.load_config(CONFIG)["capture"]
        with self.assertRaisesRegex(ing.IngestError, "declares (customers|products) as timestamp"):
            self.check_batch(self.dates[0], capture=timestamp_only)
        # Declared timestamp and with "cdc" removed from the manifest, the same rows load as
        # plain rows: change_op and change_seq stay source columns, no change-event column is added.
        self.edit_manifest(self.dates[0], lambda m: m.pop("cdc"))
        batch = self.check_batch(self.dates[0], capture=timestamp_only)
        customers = next(f for f in batch.files if f.table == "customers")
        for row in ing.rows_of(customers, self.dates[0]):
            self.assertIn("change_op", row)
            self.assertEqual(row["_mg_capture"], ing.TIMESTAMP)
            self.assertFalse(set(ing.CHANGE_COLUMNS) & row.keys())


class Secrets(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        for name, value in (
            ("polaris_writer_secret", "writer-secret\n"),
            ("rustfs_access_key", "access"),
            ("rustfs_secret_key", "secret-key"),
        ):
            (self.dir / name).write_text(value, encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_read_secret(self) -> None:
        self.assertEqual(ing.read_secret(self.dir, "polaris_writer_secret"), "writer-secret")
        (self.dir / "empty").write_text("\n", encoding="utf-8")
        for ref, message in (
            ("../polaris_writer_secret", "invalid secret reference"),
            ("Polaris", "invalid secret reference"),
            ("missing", "not readable"),
            ("empty", "is empty"),
        ):
            with self.subTest(ref=ref), self.assertRaisesRegex(ing.IngestError, message) as caught:
                ing.read_secret(self.dir, ref)
            self.assertNotIn("writer-secret", str(caught.exception))

    def test_catalog_properties(self) -> None:
        props = ing.catalog_properties(ing.load_config(CONFIG), self.dir)
        self.assertEqual(props["credential"], "mg_writer:writer-secret")
        self.assertEqual(props["scope"], "PRINCIPAL_ROLE:ALL")
        self.assertEqual(props["header.X-Iceberg-Access-Delegation"], "")  # no credential vending
        self.assertEqual(props["s3.access-key-id"], "access")
        self.assertEqual(props["s3.secret-access-key"], "secret-key")
        self.assertEqual(props["s3.force-virtual-addressing"], "false")
        self.assertEqual(props["warehouse"], "playground")


class CommandLine(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory[str]
    landing: Path
    dates: list[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.landing = Path(cls._tmp.name) / "landing"
        config = gen.load_config(SMALL)
        gen.generate(config, cls.landing, through=2)
        cls.dates = [config.date_of(d).isoformat() for d in (1, 2)]

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_check_config_and_schema(self) -> None:
        for path in (SHIPPED, CONFIG):
            self.assertEqual(run_cli("--config", str(path), "check-config")[0], 0, path.name)
        code, out, _ = run_cli("schema")
        self.assertEqual((code, json.loads(out)), (0, ing.json_schema()))
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bronze.toml"
            bad.write_text(CONFIG.read_text(encoding="utf-8").replace('"mg_writer"', '"MG writer"'), encoding="utf-8")
            code, _, err = run_cli("--config", str(bad), "check-config")
            self.assertEqual(code, 1)
            self.assertIn("catalog.principal", err)

    def test_batches(self) -> None:
        code, out, err = run_cli("batches", "--landing", str(self.landing))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual([line.split()[0] for line in out.splitlines()], self.dates)
        code, out, _ = run_cli("batches", env={"MG_LANDING_DIR": str(self.landing)})
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 2)

    def test_load_refuses_before_reading_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run_cli("load", "--landing", str(self.landing), "--batch", "2026-13-01", env={"MG_SECRETS_DIR": tmp})
            self.assertEqual((code, out), (1, ""))
            self.assertIn("not a batch date", err)
            code, _, err = run_cli("load", "--landing", str(self.landing), "--batch", self.dates[0], env={"MG_SECRETS_DIR": tmp})
            self.assertEqual(code, 1)
            self.assertIn("secret 'polaris_writer_secret' not readable", err)

    def test_unexpected_errors_exit_2_without_traceback(self) -> None:
        def boom(*_args: Any) -> None:
            raise ConnectionError("catalog unreachable")

        with mock.patch.object(ing, "load_batch", boom):
            code, out, err = run_cli("load", "--landing", str(self.landing), "--batch", self.dates[0])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "could not run: ConnectionError: catalog unreachable\n")

    def test_config_is_not_mutated(self) -> None:
        config = ing.load_config(CONFIG)
        before = copy.deepcopy(config)
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("polaris_writer_secret", "rustfs_access_key", "rustfs_secret_key"):
                (Path(tmp) / name).write_text("x", encoding="utf-8")
            ing.catalog_properties(config, Path(tmp))
        self.assertEqual(config, before)


def full_ledger(batches: list[ing.Batch]) -> ing.Ledger:
    """The ledger Bronze would show after every given batch was loaded once."""
    ledger: ing.Ledger = {}
    for batch in batches:
        for f in batch.files:
            ledger.setdefault(f.table, Counter())[(f.rel, f.sha256)] += f.rows
    return ledger


class IncrementalLoad(unittest.TestCase):
    """plan_batch, load, sync and status, with the catalog and dlt replaced by an in-memory ledger."""

    _tmp: tempfile.TemporaryDirectory[str]
    source: Path
    dates: list[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.source = Path(cls._tmp.name) / "landing"
        config = gen.load_config(SMALL)
        gen.generate(config, cls.source)
        cls.dates = [config.date_of(d).isoformat() for d in range(1, config.days + 1)]

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def setUp(self) -> None:
        self._work = tempfile.TemporaryDirectory()
        work = Path(self._work.name)
        self.landing = work / "landing"
        for path in self.source.rglob("*"):
            target = self.landing / path.relative_to(self.source)
            if path.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(path.read_bytes())
        self.secrets = work / "secrets"
        self.secrets.mkdir()
        for name in ("polaris_writer_secret", "rustfs_access_key", "rustfs_secret_key"):
            (self.secrets / name).write_text("x", encoding="utf-8")
        self.config = ing.load_config(CONFIG)
        self.tables = self.config["bronze"]["tables"]
        # Bronze, as the ledger that read_ledger would return; run_dlt "loads" by recording calls.
        self.ledger: ing.Ledger = {}
        # The capture mode of each table's latest load, as read_ledger reads it from Bronze.
        self.modes: dict[str, str] = {}
        self.dlt_calls: list[tuple[str, list[str]]] = []
        self.runs_dirs: list[Path | None] = []
        self.fail_on: str | None = None
        # Commit records (ADR-0016 decision 7): the calls, and the loads that have one.
        self.commit_calls: list[dict[str, set[str]] | None] = []
        self.recorded: set[tuple[str, str]] = set()
        self.commit_problem: str | None = None
        for name, fake in (
            ("read_ledger", self.fake_read_ledger),
            ("run_dlt", self.fake_run_dlt),
            ("record_commits", self.fake_record_commits),
            ("commit_gaps", self.fake_commit_gaps),
            ("dlt_report", lambda: {"telemetry": {}, "json_library": "test"}),
        ):
            self.enterContext(mock.patch.object(ing, name, fake))

    def tearDown(self) -> None:
        self._work.cleanup()

    def fake_read_ledger(self, _config: Any, _props: Any) -> tuple[ing.Ledger, dict[str, int | None], dict[str, str]]:
        # A copy, as a fresh read from the catalog would be.
        return {t: Counter(c) for t, c in self.ledger.items()}, {t: None for t in self.tables}, dict(self.modes)

    def fake_run_dlt(self, _config: Any, _props: Any, batch: ing.Batch, files: Any, runs_dir: Path | None = None) -> list[str]:
        date = batch.date
        if date == self.fail_on:
            raise ConnectionError("catalog unreachable")
        self.dlt_calls.append((date, [f.rel for f in files]))
        self.runs_dirs.append(runs_dir)
        for f in files:
            self.ledger.setdefault(f.table, Counter())[(f.rel, f.sha256)] += f.rows
            self.modes[f.table] = f.capture
        return [f"load-{date}"]

    def bronze_loads(self) -> set[tuple[str, str]]:
        return {(table, f"load-{rel.split('/')[1][:10]}") for table, held in self.ledger.items() for (rel, _sha) in held}

    def fake_record_commits(self, _config: Any, _props: Any, loads: dict[str, set[str]] | None = None) -> list[str]:
        self.commit_calls.append(copy.deepcopy(loads))
        if self.commit_problem:
            raise ing.IngestError(self.commit_problem)
        wanted = {(t, i) for t, ids in loads.items() for i in ids} if loads is not None else self.bronze_loads()
        new = sorted(wanted - self.recorded)
        self.recorded |= set(new)
        return [f"bronze.raw_{t} {i}" for t, i in new]

    def fake_commit_gaps(self, _config: Any, _props: Any) -> list[str]:
        return [f"bronze.raw_{t} {i}" for t, i in sorted(self.bronze_loads() - self.recorded)]

    def batch(self, date: str) -> ing.Batch:
        return ing.check_batch(self.landing, date, capture=self.config["capture"])

    def cli(self, *args: str) -> tuple[int, str, str]:
        return run_cli(*args, "--landing", str(self.landing), env={"MG_SECRETS_DIR": str(self.secrets)})

    def test_plan_of_a_new_batch_and_of_a_loaded_one(self) -> None:
        batch = self.batch(self.dates[0])
        plan = ing.plan_batch(batch, {}, self.tables)
        self.assertEqual((plan.state, len(plan.pending), plan.loaded), (ing.PENDING, len(batch.files), ()))
        plan = ing.plan_batch(batch, full_ledger([batch]), self.tables)
        self.assertEqual((plan.state, plan.pending, len(plan.loaded)), (ing.LOADED, (), len(batch.files)))

    def test_plan_resumes_a_batch_whose_load_stopped_between_tables(self) -> None:
        batch = self.batch(self.dates[0])
        ledger = full_ledger([batch])
        del ledger["orders"], ledger["payments"]
        plan = ing.plan_batch(batch, ledger, self.tables)
        self.assertEqual(plan.state, ing.PENDING)
        self.assertEqual(sorted(f.table for f in plan.pending), ["orders", "payments"])

    def test_plan_conflicts(self) -> None:
        batch = self.batch(self.dates[0])
        orders = next(f for f in batch.files if f.table == "orders")
        cases = {
            "some rows": (orders.rel, orders.sha256, orders.rows - 1, f"holds {orders.rows - 1} row"),
            "loaded twice": (orders.rel, orders.sha256, 2 * orders.rows, f"holds {2 * orders.rows} row"),
            "another version": (orders.rel, "0" * 64, orders.rows, "another version"),
        }
        for name, (rel, sha, rows, message) in cases.items():
            with self.subTest(case=name):
                ledger: ing.Ledger = {"orders": Counter({(rel, sha): rows})}
                plan = ing.plan_batch(batch, ledger, self.tables)
                self.assertEqual(plan.state, ing.CONFLICT)
                self.assertEqual(len(plan.conflicts), 1)
                self.assertIn(orders.rel, plan.conflicts[0])
                self.assertIn(message, plan.conflicts[0])

    def test_plan_only_covers_the_configured_tables(self) -> None:
        batch = self.batch(self.dates[0])
        plan = ing.plan_batch(batch, {}, ["orders"])
        self.assertEqual([f.table for f in plan.pending], ["orders"])

    def test_sync_loads_each_batch_once_in_date_order(self) -> None:
        code, out, err = self.cli("sync")
        self.assertEqual((code, err), (0, ""))
        summary = json.loads(out)
        self.assertEqual([b["batch"] for b in summary["loaded"]], self.dates)
        self.assertEqual([date for date, _ in self.dlt_calls], self.dates)
        self.assertIsNone(summary["stopped"])
        # Again: nothing is loaded, every batch is reported as already loaded.
        code, out, _ = self.cli("sync")
        summary = json.loads(out)
        self.assertEqual((code, summary["loaded"], summary["already_loaded"]), (0, [], self.dates))
        self.assertEqual(len(self.dlt_calls), len(self.dates))
        self.assertEqual(self.ledger, full_ledger([self.batch(d) for d in self.dates]))

    def test_sync_picks_up_new_batches(self) -> None:
        manifests = self.landing / ing.MANIFEST_DIR
        later = {d: (manifests / f"{d}.json").read_bytes() for d in self.dates[5:]}
        for date in later:
            (manifests / f"{date}.json").unlink()
        self.assertEqual(self.cli("sync")[0], 0)
        for date, content in later.items():
            (manifests / f"{date}.json").write_bytes(content)
        code, out, _ = self.cli("sync")
        summary = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual([b["batch"] for b in summary["loaded"]], self.dates[5:])
        self.assertEqual(summary["already_loaded"], self.dates[:5])

    def test_load_twice_loads_once(self) -> None:
        date = self.dates[2]
        code, out, _ = self.cli("load", "--batch", date)
        first = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(sum(first["loaded"].values()), sum(f.rows for f in self.batch(date).files))
        code, out, _ = self.cli("load", "--batch", date)
        second = json.loads(out)
        self.assertEqual((code, second["loaded"], second["load_ids"]), (0, {}, []))
        self.assertEqual(second["already_loaded"], first["loaded"])
        self.assertEqual(len(self.dlt_calls), 1)

    def test_sync_stops_at_a_batch_that_fails_its_checks(self) -> None:
        bad = self.dates[3]
        path = self.landing / "orders" / f"{bad}.jsonl"
        path.write_bytes(path.read_bytes().replace(b'"USD"', b'"usd"', 1))
        code, out, err = self.cli("sync")
        summary = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual([b["batch"] for b in summary["loaded"]], self.dates[:3])
        self.assertIn("SHA-256 differs", summary["stopped"])
        self.assertIn("SHA-256 differs", err)
        self.assertEqual([d for d, _ in self.dlt_calls], self.dates[:3])

    def test_a_changed_file_of_a_loaded_batch_is_a_conflict(self) -> None:
        # A batch re-delivered with other content and a consistent manifest.
        self.assertEqual(self.cli("sync")[0], 0)
        date = self.dates[1]
        path = self.landing / "orders" / f"{date}.jsonl"
        content = path.read_bytes().replace(b'"USD"', b'"usd"', 1)
        path.write_bytes(content)
        manifest_path = self.landing / ing.MANIFEST_DIR / f"{date}.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for entry in manifest["files"]:
            if entry["table"] == "orders":
                entry["sha256"] = hashlib.sha256(content).hexdigest()
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        calls = len(self.dlt_calls)
        for args in (("load", "--batch", date), ("sync",)):
            with self.subTest(command=args[0]):
                code, _, err = self.cli(*args)
                self.assertEqual(code, 1)
                self.assertIn("another version", err)
                self.assertEqual(len(self.dlt_calls), calls)
        code, out, _ = self.cli("status")
        self.assertEqual(code, 1)
        states = {b["batch"]: b["state"] for b in json.loads(out)["batches"]}
        self.assertEqual(states[date], ing.CONFLICT)

    def test_a_failed_load_is_resumed_by_the_next_sync(self) -> None:
        self.fail_on = self.dates[4]
        code, _, err = self.cli("sync")
        self.assertEqual(code, 2)
        self.assertEqual(err, "could not run: ConnectionError: catalog unreachable\n")
        self.assertEqual([d for d, _ in self.dlt_calls], self.dates[:4])
        self.fail_on = None
        code, out, _ = self.cli("sync")
        summary = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual([b["batch"] for b in summary["loaded"]], self.dates[4:])
        self.assertEqual(self.ledger, full_ledger([self.batch(d) for d in self.dates]))

    def test_runs_dir_is_passed_on_and_named_in_the_summary(self) -> None:
        runs = Path(self._work.name) / "runs"
        runs.mkdir()
        code, out, _ = self.cli("load", "--batch", self.dates[0], "--runs-dir", str(runs))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["run_reports"], [f"synthetic_retail_bronze/load-{self.dates[0]}"])
        code, out, _ = run_cli(
            "sync", "--landing", str(self.landing), env={"MG_SECRETS_DIR": str(self.secrets), "MG_DLT_RUNS_DIR": str(runs)}
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.runs_dirs, [runs] * len(self.dates))
        # Without the option and without $MG_DLT_RUNS_DIR: no reports, no key.
        self.ledger.clear()
        code, out, _ = self.cli("load", "--batch", self.dates[0])
        self.assertEqual((code, self.runs_dirs[-1]), (0, None))
        self.assertNotIn("run_reports", json.loads(out))

    def test_an_unusable_runs_dir_is_refused_before_anything_is_loaded(self) -> None:
        missing = Path(self._work.name) / "missing"
        for command in (["load", "--batch", self.dates[0]], ["sync"]):
            with self.subTest(command=command[0]):
                code, out, err = self.cli(*command, "--runs-dir", str(missing))
                self.assertEqual((code, out), (1, ""))
                self.assertIn("not a directory", err)
        self.assertEqual(self.dlt_calls, [])

    def test_a_mode_switch_applies_to_the_batches_still_to_load(self) -> None:
        # Five batches loaded with orders declared timestamp, then bronze.toml declares
        # them change_log: the loaded batches are not judged again; the next one,
        # still without change events, is refused, and status names it.
        manifests = self.landing / ing.MANIFEST_DIR
        later = {d: (manifests / f"{d}.json").read_bytes() for d in self.dates[5:]}
        for date in later:
            (manifests / f"{date}.json").unlink()
        self.assertEqual(self.cli("sync")[0], 0)
        for date, content in later.items():
            (manifests / f"{date}.json").write_bytes(content)
        switched = Path(self._work.name) / "switched.toml"
        text = CONFIG.read_text(encoding="utf-8")
        old = 'orders = { mode = "timestamp", key = "order_id" }'
        self.assertEqual(text.count(old), 1)
        switched.write_text(text.replace(old, 'orders = { mode = "change_log", key = "order_id" }'), encoding="utf-8")
        env = {"MG_SECRETS_DIR": str(self.secrets)}
        code, out, _ = run_cli("--config", str(switched), "sync", "--landing", str(self.landing), env=env)
        summary = json.loads(out)
        self.assertEqual((code, summary["loaded"], summary["already_loaded"]), (1, [], self.dates[:5]))
        self.assertIn(f"orders/{self.dates[5]}.jsonl: bronze.toml declares orders as change_log", summary["stopped"])
        code, out, _ = run_cli("--config", str(switched), "status", "--landing", str(self.landing), env=env)
        states = [b["state"] for b in json.loads(out)["batches"]]
        self.assertEqual((code, states), (1, [ing.LOADED] * 5 + [ing.INVALID] * (len(self.dates) - 5)))

    def edit_manifest(self, date: str, change: Any) -> None:
        path = self.landing / ing.MANIFEST_DIR / f"{date}.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        change(manifest)
        path.write_text(json.dumps(manifest), encoding="utf-8")

    def orders_as_change_log(self, date: str) -> None:
        """Rewrite the batch's orders as change events (inserts, numbered from 1)."""
        path = self.landing / "orders" / f"{date}.jsonl"
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        content = "".join(json.dumps({**r, "change_op": "insert", "change_seq": n}) + "\n" for n, r in enumerate(rows, 1))
        path.write_bytes(content.encode("utf-8"))

        def change(manifest: dict[str, Any]) -> None:
            entry = next(e for e in manifest["files"] if e["table"] == "orders")
            entry["sha256"] = hashlib.sha256(content.encode("utf-8")).hexdigest()
            manifest["cdc"] = {"tables": ["orders"], "op_column": "change_op", "seq_column": "change_seq"}

        self.edit_manifest(date, change)

    def test_a_mode_switch_starts_with_a_full_load(self) -> None:
        # Days 1 to 5 loaded with orders as timestamp rows; then bronze.toml declares
        # them change_log and day 6 brings orders as change events: refused, because
        # the latest load of orders in Bronze is timestamp. Day 6 as a full load of
        # orders is accepted, and day 7's change events after it.
        manifests = self.landing / ing.MANIFEST_DIR
        later = {d: (manifests / f"{d}.json").read_bytes() for d in self.dates[5:]}
        for date in later:
            (manifests / f"{date}.json").unlink()
        self.assertEqual(self.cli("sync")[0], 0)
        self.assertEqual(self.modes["orders"], ing.TIMESTAMP)
        (manifests / f"{self.dates[5]}.json").write_bytes(later[self.dates[5]])
        orders_day6 = self.landing / "orders" / f"{self.dates[5]}.jsonl"
        original = orders_day6.read_bytes()
        self.orders_as_change_log(self.dates[5])
        switched = Path(self._work.name) / "switched.toml"
        text = CONFIG.read_text(encoding="utf-8")
        old = 'orders = { mode = "timestamp", key = "order_id" }'
        switched.write_text(text.replace(old, 'orders = { mode = "change_log", key = "order_id" }'), encoding="utf-8")
        env = {"MG_SECRETS_DIR": str(self.secrets)}

        def run(*args: str) -> tuple[int, dict[str, Any]]:
            code, out, _ = run_cli("--config", str(switched), *args, "--landing", str(self.landing), env=env)
            return code, json.loads(out)

        code, summary = run("sync")
        self.assertEqual((code, summary["loaded"]), (1, []))
        self.assertIn(
            f"orders/{self.dates[5]}.jsonl: bronze.toml declares orders as change_log, but its latest load in Bronze is "
            "timestamp; a change of capture mode starts with a full load",
            summary["stopped"],
        )
        code, report = run("status")
        self.assertEqual((code, report["batches"][5]["state"]), (1, ing.INVALID))
        # Day 6 again, as a full load of orders (timestamp rows), then day 7 as change events.
        (manifests / f"{self.dates[5]}.json").write_bytes(later[self.dates[5]])
        orders_day6.write_bytes(original)
        full = {"tables": ["orders"], "as_of": f"{self.dates[5]}T23:59:59Z"}
        self.edit_manifest(self.dates[5], lambda m: m.update(full_load=full))
        (manifests / f"{self.dates[6]}.json").write_bytes(later[self.dates[6]])
        self.orders_as_change_log(self.dates[6])
        code, report = run("status")
        self.assertEqual((code, [b["state"] for b in report["batches"]]), (0, [ing.LOADED] * 5 + [ing.PENDING] * 2))
        code, summary = run("sync")
        self.assertEqual((code, [r["batch"] for r in summary["loaded"]]), (0, self.dates[5:7]))
        self.assertEqual(self.modes["orders"], ing.CHANGE_LOG)

    def test_status(self) -> None:
        self.assertEqual(self.cli("load", "--batch", self.dates[0])[0], 0)
        code, out, _ = self.cli("status")
        report = json.loads(out)
        self.assertEqual(code, 0)
        states = [b["state"] for b in report["batches"]]
        self.assertEqual(states, [ing.LOADED] + [ing.PENDING] * (len(self.dates) - 1))
        self.assertEqual(report["unknown_source_files"], [])
        rows = sum(f.rows for f in self.batch(self.dates[0]).files)
        self.assertEqual(sum(t["rows"] for t in report["tables"].values()), rows)
        # Rows from a file that no manifest lists.
        self.ledger.setdefault("orders", Counter())[("orders/2020-01-01.jsonl", "0" * 64)] = 3
        code, out, _ = self.cli("status")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["unknown_source_files"], ["orders/2020-01-01.jsonl"])

    # Commit records (ADR-0016 decision 7)

    def test_sync_fills_first_then_records_each_load(self) -> None:
        code, out, _ = self.cli("sync")
        self.assertEqual(code, 0)
        summary = json.loads(out)
        self.assertEqual(summary["commit_records_filled"], [])
        self.assertIsNone(self.commit_calls[0])
        self.assertEqual(len(self.commit_calls), 1 + len(self.dates))
        for call, loaded, date in zip(self.commit_calls[1:], summary["loaded"], self.dates, strict=True):
            tables = {f.table for f in self.batch(date).files}
            self.assertEqual(call, {t: {f"load-{date}"} for t in tables})
            self.assertEqual(loaded["commit_records"], [f"bronze.raw_{t} load-{date}" for t in sorted(tables)])
        self.assertEqual(json.loads(self.cli("status")[1])["loads_without_commit_record"], [])

    def test_a_load_left_without_records_is_filled_by_the_next_sync(self) -> None:
        # A crash between the data commits and their records: day 1 is in Bronze, without records.
        self.ledger = full_ledger([self.batch(self.dates[0])])
        code, out, _ = self.cli("status")
        self.assertEqual(code, 0)
        tables = sorted(f.table for f in self.batch(self.dates[0]).files)
        expected = [f"bronze.raw_{t} load-{self.dates[0]}" for t in tables]
        self.assertEqual(json.loads(out)["loads_without_commit_record"], expected)
        code, out, _ = self.cli("sync")
        self.assertEqual(code, 0)
        summary = json.loads(out)
        self.assertEqual(summary["commit_records_filled"], expected)
        self.assertEqual(summary["already_loaded"], [self.dates[0]])
        self.assertEqual(json.loads(self.cli("status")[1])["loads_without_commit_record"], [])

    def test_load_fills_first_too(self) -> None:
        self.ledger = full_ledger([self.batch(self.dates[0])])
        code, out, _ = self.cli("load", "--batch", self.dates[1])
        self.assertEqual(code, 0)
        summary = json.loads(out)
        self.assertEqual(len(summary["commit_records_filled"]), len(self.batch(self.dates[0]).files))
        self.assertEqual(len(summary["commit_records"]), len(self.batch(self.dates[1]).files))
        self.assertIsNone(self.commit_calls[0])

    def test_a_commit_that_cannot_be_recorded_stops_before_loading(self) -> None:
        self.commit_problem = "Bronze loads without a commit record: raw_orders: load x: ..."
        code, out, err = self.cli("sync")
        self.assertEqual(code, 1)
        self.assertEqual(self.dlt_calls, [])
        self.assertIn("raw_orders: load x", json.loads(out)["stopped"])
        self.assertIn("without a commit record", err)
        self.assertEqual(self.cli("load", "--batch", self.dates[0])[0], 1)
        self.assertEqual(self.dlt_calls, [])

    def test_a_failed_record_after_a_load_stops_the_sync_and_keeps_the_data(self) -> None:
        def fail_after_first_load(config: Any, props: Any, loads: dict[str, set[str]] | None = None) -> list[str]:
            if loads is not None:
                self.commit_problem = "raw_stores: load load-x: its rows were added by 2 snapshots"
            return self.fake_record_commits(config, props, loads)

        with mock.patch.object(ing, "record_commits", fail_after_first_load):
            code, out, _ = self.cli("sync")
        self.assertEqual(code, 1)
        self.assertEqual([d for d, _ in self.dlt_calls], [self.dates[0]])
        self.assertIn(self.dates[0], {k.split("/")[1][:10] for held in self.ledger.values() for k, _ in held})
        self.assertIn("2 snapshots", json.loads(out)["stopped"])


def snapshot(
    sid: int, parent: int | None, ms: int, operation: str | None = "append", added: int | None = None
) -> ing.SnapshotInfo:
    return ing.SnapshotInfo(snapshot_id=sid, parent_id=parent, timestamp_ms=ms, operation=operation, added_records=added)


class CommitRecords(unittest.TestCase):
    """derive_commits: a load's commit record from the data files that hold its rows (no catalog)."""

    NOW = dt.datetime(2026, 12, 16, 9, 0, tzinfo=dt.UTC)
    # Three loads, one snapshot each; snapshot 3 wrote two files.
    FILES = [("f1", 1), ("f2", 2), ("f3a", 3), ("f3b", 3)]
    LOADS = {"f1": Counter({"L1": 4}), "f2": Counter({"L2": 2}), "f3a": Counter({"L3": 1}), "f3b": Counter({"L3": 5})}
    SNAPSHOTS = {
        1: snapshot(1, None, 1797409275849, added=4),
        2: snapshot(2, 1, 1797409275870, added=2),
        3: snapshot(3, 2, 1797409275887),
    }

    def derive(
        self, missing: set[str], files: list[tuple[str, int]] | None = None, snapshots: dict[int, ing.SnapshotInfo] | None = None
    ) -> tuple[list[dict[str, Any]], list[str]]:
        return ing.derive_commits(
            "raw_orders",
            "uuid-1",
            missing,
            self.FILES if files is None else files,
            lambda path: self.LOADS[path],
            self.SNAPSHOTS if snapshots is None else snapshots,
            self.NOW,
        )

    def test_one_record_per_load_from_the_snapshot_that_added_its_rows(self) -> None:
        records, problems = self.derive({"L2", "L3"})
        self.assertEqual(problems, [])
        self.assertEqual(
            records,
            [
                {
                    "load_id": "L2",
                    "table_name": "raw_orders",
                    "table_uuid": "uuid-1",
                    "snapshot_id": 2,
                    "parent_snapshot_id": 1,
                    "committed_at": dt.datetime(2026, 12, 16, 8, 21, 15, 870000, tzinfo=dt.UTC),
                    "operation": "append",
                    "rows": 2,
                    "rule": "iceberg-added-files/v1",
                    "recorded_at": self.NOW,
                },
                {
                    "load_id": "L3",
                    "table_name": "raw_orders",
                    "table_uuid": "uuid-1",
                    "snapshot_id": 3,
                    "parent_snapshot_id": 2,
                    "committed_at": dt.datetime(2026, 12, 16, 8, 21, 15, 887000, tzinfo=dt.UTC),
                    "operation": "append",
                    "rows": 6,
                    "rule": "iceberg-added-files/v1",
                    "recorded_at": self.NOW,
                },
            ],
        )
        self.assertEqual([c[0] for c in ing.COMMIT_COLUMNS], list(records[0]))

    def test_nothing_missing_nothing_derived(self) -> None:
        self.assertEqual(self.derive(set()), ([], []))

    def test_loads_that_cannot_be_told_exactly_get_no_record(self) -> None:
        cases: list[tuple[str, list[tuple[str, int]], dict[int, ing.SnapshotInfo], str]] = [
            ("not in any file", self.FILES, self.SNAPSHOTS, "added by 0 snapshots"),
            ("two snapshots", [*self.FILES, ("f4", 4)], {**self.SNAPSHOTS, 4: snapshot(4, 3, 1)}, "added by 2 snapshots"),
            (
                "expired snapshot",
                self.FILES,
                {k: v for k, v in self.SNAPSHOTS.items() if k != 2},
                "no longer in the table's metadata",
            ),
            (
                "not an append",
                self.FILES,
                {**self.SNAPSHOTS, 2: snapshot(2, 1, 1, "overwrite")},
                "has operation overwrite, not append",
            ),
            (
                "compacted by Spark or Trino",
                self.FILES,
                {**self.SNAPSHOTS, 2: snapshot(2, 1, 1, "replace")},
                "has operation replace, not append",
            ),
            (
                "added rows differ",
                self.FILES,
                {**self.SNAPSHOTS, 2: snapshot(2, 1, 1, added=3)},
                "added 3 rows, 2 with this load ID",
            ),
        ]
        loads = dict(self.LOADS, f4=Counter({"L2": 1}))
        for name, files, snapshots, message in cases:
            with self.subTest(name):
                missing = {"L9"} if name == "not in any file" else {"L2"}
                records, problems = ing.derive_commits(
                    "raw_orders", "uuid-1", missing, files, lambda path, m=loads: m[path], snapshots, self.NOW
                )
                self.assertEqual(records, [])
                self.assertEqual(len(problems), 1)
                self.assertIn(message, problems[0])
                self.assertTrue(problems[0].startswith("raw_orders: load "))

    def test_a_snapshot_with_rows_of_two_loads_records_neither(self) -> None:
        loads = dict(self.LOADS, f2=Counter({"L2": 1, "L4": 1}))
        records, problems = ing.derive_commits(
            "raw_orders", "uuid-1", {"L2", "L4", "L1"}, self.FILES, lambda p: loads[p], self.SNAPSHOTS, self.NOW
        )
        self.assertEqual([r["load_id"] for r in records], ["L1"])
        self.assertEqual(len(problems), 2)
        self.assertTrue(all("also added rows of 1 other load(s)" in p for p in problems))

    def test_commit_time_keeps_milliseconds(self) -> None:
        self.assertEqual(ing._from_ms(1797409275849), dt.datetime(2026, 12, 16, 8, 21, 15, 849000, tzinfo=dt.UTC))
        self.assertEqual(ing._from_ms(0), dt.datetime(1970, 1, 1, tzinfo=dt.UTC))


@unittest.skipUnless(HAVE_PYICEBERG, "needs PyIceberg with SQLAlchemy and PyArrow (scripts/install-packages.sh)")
class CommitRecordsInACatalog(unittest.TestCase):
    """record_commits and commit_gaps against real Iceberg tables in a local SQLite catalog."""

    def setUp(self) -> None:
        self._work = tempfile.TemporaryDirectory()
        warehouse = Path(self._work.name)
        self.catalog = SqlCatalog("test", uri=f"sqlite:///{warehouse}/catalog.db", warehouse=warehouse.as_uri())
        self.catalog.create_namespace("bronze")
        self.config = ing.load_config(CONFIG)
        self.enterContext(mock.patch.object(ing, "open_catalog", lambda _config, _props: self.catalog))

    def tearDown(self) -> None:
        self.catalog.engine.dispose()
        self._work.cleanup()

    def append(self, table: str, load_id: str, rows: int) -> int:
        """Append rows as dlt would (a load ID per row); return the new snapshot's ID."""
        data = pa.table(
            {
                "id": pa.array(range(rows), pa.int64()),
                "_mg_source_file": pa.array([f"{table}/x.jsonl"] * rows),
                "_dlt_load_id": pa.array([load_id] * rows),
            }
        )
        name = ("bronze", f"raw_{table}")
        iceberg_table = self.catalog.create_table_if_not_exists(name, schema=data.schema)
        iceberg_table.append(data)
        return int(self.catalog.load_table(name).current_snapshot().snapshot_id)

    def records(self) -> list[dict[str, Any]]:
        table = self.catalog.load_table(("bronze", ing.COMMIT_TABLE))
        return sorted(table.scan().to_arrow().to_pylist(), key=lambda r: (r["table_name"], r["load_id"]))

    def test_records_match_the_snapshots_and_are_written_once(self) -> None:
        before = dt.datetime.now(dt.UTC)
        ids = {("orders", "100.1"): self.append("orders", "100.1", 3), ("orders", "100.2"): self.append("orders", "100.2", 2)}
        ids[("stores", "100.1")] = self.append("stores", "100.1", 1)
        self.assertEqual(
            ing.commit_gaps(self.config, {}), ["bronze.raw_stores 100.1", "bronze.raw_orders 100.1", "bronze.raw_orders 100.2"]
        )
        written = ing.record_commits(self.config, {})
        self.assertEqual(written, ["bronze.raw_stores 100.1", "bronze.raw_orders 100.1", "bronze.raw_orders 100.2"])
        records = self.records()
        self.assertEqual(len(records), 3)
        for record in records:
            table = self.catalog.load_table(("bronze", record["table_name"]))
            snap = table.snapshot_by_id(record["snapshot_id"])
            self.assertEqual(record["snapshot_id"], ids[(record["table_name"][4:], record["load_id"])])
            self.assertEqual(record["table_uuid"], str(table.metadata.table_uuid))
            self.assertEqual(record["parent_snapshot_id"], snap.parent_snapshot_id)
            self.assertEqual(record["committed_at"], ing._from_ms(snap.timestamp_ms))
            self.assertEqual((record["operation"], record["rule"]), ("append", "iceberg-added-files/v1"))
            self.assertEqual(record["rows"], int(snap.summary.additional_properties["added-records"]))
            self.assertGreaterEqual(record["recorded_at"], before)
        self.assertEqual(ing.record_commits(self.config, {}), [])
        self.assertEqual(ing.commit_gaps(self.config, {}), [])
        commits = self.catalog.load_table(("bronze", ing.COMMIT_TABLE))
        self.assertEqual(commits.schema(), ing.commit_schema())
        self.assertEqual(commits.metadata.format_version, 2)
        self.assertEqual(len(commits.metadata.snapshots), 1)

    def test_a_load_left_without_a_record_is_filled_later(self) -> None:
        self.append("orders", "100.1", 3)
        self.assertEqual(ing.record_commits(self.config, {}, {"orders": {"100.1"}}), ["bronze.raw_orders 100.1"])
        self.append("orders", "100.2", 2)  # as if the process died before its record
        self.append("orders", "100.3", 4)
        self.assertEqual(ing.commit_gaps(self.config, {}), ["bronze.raw_orders 100.2", "bronze.raw_orders 100.3"])
        self.assertEqual(ing.record_commits(self.config, {}, {"orders": {"100.3"}}), ["bronze.raw_orders 100.3"])
        self.assertEqual(ing.record_commits(self.config, {}), ["bronze.raw_orders 100.2"])
        self.assertEqual([r["load_id"] for r in self.records()], ["100.1", "100.2", "100.3"])
        self.assertEqual([r["rows"] for r in self.records()], [3, 2, 4])

    def test_a_load_in_two_snapshots_gets_no_record_and_the_others_do(self) -> None:
        self.append("orders", "100.1", 3)
        self.append("orders", "100.1", 1)  # the same load ID twice: which commit is it?
        self.append("stores", "100.1", 1)
        with self.assertRaisesRegex(ing.IngestError, r"1 other record\(s\) written(.|\n)*raw_orders: load 100.1: .*2 snapshots"):
            ing.record_commits(self.config, {})
        self.assertEqual([(r["table_name"], r["load_id"]) for r in self.records()], [("raw_stores", "100.1")])
        self.assertEqual(ing.commit_gaps(self.config, {}), ["bronze.raw_orders 100.1"])

    def test_a_table_missing_after_its_load_is_a_problem(self) -> None:
        with self.assertRaisesRegex(ing.IngestError, "raw_orders: not in the catalog after its load"):
            ing.record_commits(self.config, {}, {"orders": {"100.1"}})
        self.assertEqual(ing.record_commits(self.config, {}), [])  # nothing in Bronze, nothing to record

    # Table maintenance between a load's commit and its record (README.md, "Known limitations",
    # "Commit records"; decided on 2026-12-20: tested and documented, no repair yet).

    def orders(self) -> Any:
        return self.catalog.load_table(("bronze", "raw_orders"))

    def test_maintenance_expiry_of_an_unrecorded_snapshot_stops_every_fill(self) -> None:
        first = self.append("orders", "100.1", 3)
        self.assertEqual(ing.record_commits(self.config, {}), ["bronze.raw_orders 100.1"])
        lost = self.append("orders", "100.2", 2)  # as if the process died before its record
        self.append("orders", "100.3", 4)  # a later commit: the current snapshot is never expired
        self.orders().maintenance.expire_snapshots().older_than(dt.datetime.now(dt.UTC)).commit()
        self.assertEqual({s.snapshot_id for s in self.orders().metadata.snapshots} & {first, lost}, set())
        problem = rf"raw_orders: load 100.2: snapshot {lost} is no longer in the table's metadata"
        with self.assertRaisesRegex(ing.IngestError, rf"1 other record\(s\) written(.|\n)*{problem}"):
            ing.record_commits(self.config, {})
        records = self.records()
        self.assertEqual([r["load_id"] for r in records], ["100.1", "100.3"])
        self.assertEqual(records[0]["snapshot_id"], first)  # a record outlives its snapshot
        self.assertEqual(ing.commit_gaps(self.config, {}), ["bronze.raw_orders 100.2"])
        with self.assertRaisesRegex(ing.IngestError, rf"0 other record\(s\) written(.|\n)*{problem}"):
            ing.record_commits(self.config, {})  # the start of every load and sync stops here again

    def test_maintenance_rewrite_of_several_loads_leaves_the_unrecorded_one_without_a_record(self) -> None:
        first = self.append("orders", "100.1", 3)
        ing.record_commits(self.config, {})
        self.append("orders", "100.2", 2)  # not recorded
        table = self.orders()
        table.overwrite(table.scan().to_arrow())  # PyIceberg commits a delete, then an append of every row
        problem = r"raw_orders: load 100.2: snapshot \d+ also added rows of 1 other load\(s\)"
        with self.assertRaisesRegex(ing.IngestError, problem):
            ing.record_commits(self.config, {})
        self.assertEqual([(r["load_id"], r["snapshot_id"]) for r in self.records()], [("100.1", first)])
        self.assertEqual(ing.commit_gaps(self.config, {}), ["bronze.raw_orders 100.2"])

        reads: list[str] = []
        reader = ing._load_ids_reader

        def counting(iceberg_table: Any) -> Any:
            read = reader(iceberg_table)

            def load_ids_in(path: str) -> Counter[str]:
                reads.append(path)
                return read(path)

            return load_ids_in

        new = self.append("orders", "100.3", 4)
        with mock.patch.object(ing, "_load_ids_reader", counting):
            self.assertEqual(ing.record_commits(self.config, {}, {"orders": {"100.3"}}), ["bronze.raw_orders 100.3"])
        self.assertEqual(self.records()[-1]["snapshot_id"], new)  # later loads are recorded as usual
        self.assertEqual(len(reads), 2)  # known cost: the rewritten file is read again for each later record

    def test_known_issue_a_rewrite_of_one_unrecorded_load_is_recorded_with_the_rewrite(self) -> None:
        self.append("orders", "100.1", 3)
        ing.record_commits(self.config, {})
        original = self.append("orders", "100.2", 2)  # not recorded
        table = self.orders()
        only = EqualTo("_dlt_load_id", "100.2")
        table.overwrite(table.scan(row_filter=only).to_arrow(), overwrite_filter=only)
        rewrite = self.orders().current_snapshot()
        self.assertEqual(ing.record_commits(self.config, {}), ["bronze.raw_orders 100.2"])
        record = self.records()[-1]
        self.assertEqual(record["load_id"], "100.2")
        self.assertNotEqual(record["snapshot_id"], original)  # not the load's own commit: not caught yet
        self.assertEqual(record["snapshot_id"], rewrite.snapshot_id)
        self.assertEqual(record["committed_at"], ing._from_ms(rewrite.timestamp_ms))


class DltWorkingDirectory(unittest.TestCase):
    """run_dlt with dlt replaced: each run gets its own, new, empty dlt working directory."""

    def test_each_run_gets_a_new_working_directory_that_is_removed(self) -> None:
        seen: list[str] = []

        def pipeline(**kwargs: Any) -> Any:
            directory = kwargs["pipelines_dir"]
            # A leftover of an earlier run would be found here; the directory must be new.
            self.assertTrue(Path(directory).is_dir())
            self.assertEqual(list(Path(directory).iterdir()), [])
            seen.append(directory)
            run = mock.MagicMock()
            run.return_value.loads_ids = [f"load-{len(seen)}"]
            return mock.MagicMock(run=run)

        fake_dlt = mock.MagicMock(secrets={}, config={})
        fake_dlt.pipeline.side_effect = pipeline
        fake_dlt.source.side_effect = lambda **_: lambda _fn: lambda: types.SimpleNamespace(schema=mock.MagicMock(settings={}))
        specs = types.ModuleType("dlt.common.configuration.specs")
        specs.AwsCredentials = mock.MagicMock()  # type: ignore[attr-defined]
        modules = {name: types.ModuleType(name) for name in ("dlt", "dlt.common", "dlt.common.configuration")}
        modules["dlt.common.configuration.specs"] = specs
        config = ing.load_config(CONFIG)
        props = {"s3.access-key-id": "x", "s3.secret-access-key": "x"}
        with mock.patch.dict(sys.modules, modules), mock.patch.object(ing, "import_dlt", lambda: fake_dlt):
            first = ing.run_dlt(config, props, ing.Batch("2026-01-01", "0" * 64, ()), [])
            second = ing.run_dlt(config, props, ing.Batch("2026-01-02", "0" * 64, ()), [])
        self.assertEqual((first, second), (["load-1"], ["load-2"]))
        self.assertEqual(len(set(seen)), 2)
        self.assertFalse(any(Path(d).exists() for d in seen))


def fake_dlt_module(pipeline: Any) -> tuple[Any, dict[str, types.ModuleType]]:
    """dlt replaced: `pipeline` builds the pipeline object that run_dlt uses."""
    fake_dlt = mock.MagicMock(secrets={}, config={}, __version__="1.33.0")
    fake_dlt.pipeline.side_effect = pipeline
    fake_dlt.source.side_effect = lambda **_: lambda _fn: lambda: types.SimpleNamespace(schema=mock.MagicMock(settings={}))
    specs = types.ModuleType("dlt.common.configuration.specs")
    specs.AwsCredentials = mock.MagicMock()  # type: ignore[attr-defined]
    modules = {name: types.ModuleType(name) for name in ("dlt", "dlt.common", "dlt.common.configuration")}
    modules["dlt.common.configuration.specs"] = specs
    return fake_dlt, modules


T0 = dt.datetime(2026, 12, 13, 20, 0, 0, 123456, tzinfo=dt.UTC)
T1 = dt.datetime(2026, 12, 13, 20, 0, 9, 5, tzinfo=dt.UTC)


class NoSuchTableError(Exception):
    pass


class NoSuchNamespaceError(Exception):
    pass


def fake_pyiceberg_modules() -> dict[str, types.ModuleType]:
    """pyiceberg.exceptions replaced (PyIceberg is installed only in the ingestion's image)."""
    exceptions = types.ModuleType("pyiceberg.exceptions")
    exceptions.NoSuchTableError = NoSuchTableError  # type: ignore[attr-defined]
    exceptions.NoSuchNamespaceError = NoSuchNamespaceError  # type: ignore[attr-defined]
    return {"pyiceberg": types.ModuleType("pyiceberg"), "pyiceberg.exceptions": exceptions}


def fake_snapshot(snapshot_id: int, parent: int | None, timestamp_ms: int, added: str | None = "3") -> Any:
    props = {} if added is None else {"added-records": added}
    summary = types.SimpleNamespace(operation=types.SimpleNamespace(value="append"), additional_properties=props)
    return types.SimpleNamespace(snapshot_id=snapshot_id, parent_snapshot_id=parent, timestamp_ms=timestamp_ms, summary=summary)


class FakeTable:
    def __init__(self, uuid: str) -> None:
        self.metadata = types.SimpleNamespace(table_uuid=uuid, snapshots=[])
        self.current: int | None = None

    def commit(self, snapshot_id: int, timestamp_ms: int) -> None:
        self.metadata.snapshots.append(fake_snapshot(snapshot_id, self.current, timestamp_ms))
        self.current = snapshot_id

    def current_snapshot(self) -> Any:
        return next((s for s in self.metadata.snapshots if s.snapshot_id == self.current), None)


class FakeCatalog:
    """Tables by (namespace, name); a missing one raises NoSuchTableError, as PyIceberg's REST catalog does."""

    def __init__(self) -> None:
        self.tables: dict[tuple[str, str], FakeTable] = {}

    def load_table(self, identifier: tuple[str, str]) -> FakeTable:
        if identifier not in self.tables:
            raise NoSuchTableError(identifier)
        return self.tables[identifier]


def info(snapshot_id: int, parent: int | None, timestamp_ms: int = 1_765_656_000_123) -> ing.SnapshotInfo:
    return ing.SnapshotInfo(snapshot_id, parent, timestamp_ms, "append", 3)


class SnapshotRecords(unittest.TestCase):
    """ADR-0015 decision 3: the snapshots that one load committed to one table."""

    @staticmethod
    def chain(*infos: ing.SnapshotInfo) -> Any:
        known = {i.snapshot_id: i for i in infos}
        return known.get

    def test_one_new_snapshot_is_exact(self) -> None:
        got = ing.new_snapshots(("u", 1), ("u", 2), self.chain(info(2, 1)))
        self.assertEqual((got["confidence"], got["chain_complete"], got["before"], got["after"]), ("exact", True, 1, 2))
        self.assertEqual(got["rule"], "dlt-load-report/v1")
        self.assertEqual(got["table_uuid"], "u")
        self.assertEqual(
            got["new"],
            [
                {
                    "snapshot_id": 2,
                    "parent_snapshot_id": 1,
                    "committed_at": "2025-12-13T20:00:00.123000Z",
                    "operation": "append",
                    "added_records": 3,
                }
            ],
        )

    def test_a_table_created_by_the_load(self) -> None:
        got = ing.new_snapshots((None, None), ("u", 5), self.chain(info(5, None)))
        self.assertEqual((got["confidence"], got["chain_complete"], [n["snapshot_id"] for n in got["new"]]), ("exact", True, [5]))

    def test_a_second_commit_between_the_reads_is_ambiguous(self) -> None:
        got = ing.new_snapshots(("u", 1), ("u", 3), self.chain(info(2, 1), info(3, 2)))
        self.assertEqual((got["confidence"], got["chain_complete"]), ("ambiguous", True))
        self.assertEqual([n["snapshot_id"] for n in got["new"]], [2, 3])

    def test_no_new_snapshot(self) -> None:
        got = ing.new_snapshots(("u", 4), ("u", 4), self.chain())
        self.assertEqual((got["confidence"], got["chain_complete"], got["new"]), ("none", True, []))
        missing = ing.new_snapshots((None, None), (None, None), self.chain())
        self.assertEqual((missing["confidence"], missing["table_uuid"], missing["new"]), ("none", None, []))

    def test_a_replaced_table_is_ambiguous(self) -> None:
        got = ing.new_snapshots(("old", 1), ("new", 7), self.chain(info(7, None)))
        self.assertEqual((got["confidence"], got["chain_complete"]), ("ambiguous", False))

    def test_a_chain_that_does_not_reach_the_earlier_snapshot(self) -> None:
        expired = ing.new_snapshots(("u", 1), ("u", 3), self.chain(info(3, 2)))
        self.assertEqual((expired["confidence"], expired["chain_complete"], len(expired["new"])), ("ambiguous", False, 1))
        unrelated = ing.new_snapshots(("u", 1), ("u", 3), self.chain(info(3, None)))
        self.assertEqual((unrelated["confidence"], unrelated["chain_complete"]), ("ambiguous", False))

    def test_the_chain_is_bounded(self) -> None:
        infos = [info(n, n - 1) for n in range(2, 12)]
        got = ing.new_snapshots(("u", 1), ("u", 11), self.chain(*infos), limit=4)
        self.assertEqual((got["confidence"], got["chain_complete"]), ("ambiguous", False))
        self.assertEqual([n["snapshot_id"] for n in got["new"]], [8, 9, 10, 11])

    def test_a_snapshot_without_a_summary_or_count(self) -> None:
        bare = types.SimpleNamespace(snapshot_id=9, parent_snapshot_id=None, timestamp_ms=1, summary=None)
        self.assertEqual(ing.snapshot_info(bare), ing.SnapshotInfo(9, None, 1, None, None))
        self.assertEqual(ing.snapshot_info(fake_snapshot(9, 8, 1, added=None)).added_records, None)

    def test_load_snapshots_reads_the_table_again(self) -> None:
        catalog = FakeCatalog()
        table = catalog.tables[("bronze", "raw_stores")] = FakeTable("u-1")
        table.commit(10, 1_765_656_000_000)
        with mock.patch.dict(sys.modules, fake_pyiceberg_modules()):
            before = ing.table_state(catalog, "bronze", "raw_stores")
            absent = ing.table_state(catalog, "bronze", "raw_orders")
            table.commit(11, 1_765_656_001_000)
            got = ing.load_snapshots(catalog, "bronze", "raw_stores", before)
            gone = ing.load_snapshots(catalog, "bronze", "raw_orders", absent)
        self.assertEqual((before, absent), (("u-1", 10), (None, None)))
        self.assertEqual((got["confidence"], [n["snapshot_id"] for n in got["new"]]), ("exact", [11]))
        self.assertEqual(gone["confidence"], "none")


class RunReports(unittest.TestCase):
    """The run report of a load (ADR-0014) and how it is written."""

    def setUp(self) -> None:
        self._work = tempfile.TemporaryDirectory()
        self.runs = Path(self._work.name) / "runs"
        self.runs.mkdir()
        self.config = ing.load_config(CONFIG)
        self.batch = ing.Batch(
            "2026-01-02",
            "a" * 64,
            (
                ing.BatchFile("stores", Path("/landing/stores/2026-01-02.jsonl"), "stores/2026-01-02.jsonl", 3, "b" * 64),
                ing.BatchFile("orders", Path("/landing/orders/2026-01-02.jsonl"), "orders/2026-01-02.jsonl", 7, "c" * 64),
            ),
        )

        self.snapshots = {
            "raw_stores": ing.new_snapshots(("u-s", 10), ("u-s", 11), {11: info(11, 10)}.get),
            "raw_orders": ing.new_snapshots((None, None), ("u-o", 21), {21: info(21, None)}.get),
        }

    def tearDown(self) -> None:
        self._work.cleanup()

    def report(self, load_id: str = "1765656000.123456") -> dict[str, Any]:
        return ing.run_report(
            self.config,
            self.batch,
            self.batch.files,
            load_id=load_id,
            status="loaded",
            started_at=T0,
            finished_at=T1,
            dlt_version="1.33.0",
            schema_name="synthetic_retail",
            schema_version_hash="hash=",
            snapshots=self.snapshots,
        )

    def test_report_names_tables_rows_and_sources_only(self) -> None:
        report = self.report()
        self.assertEqual(report["format"], "morrow-glow/dlt-load-report")
        self.assertEqual(report["format_version"], 2)
        self.assertEqual(
            (report["pipeline"], report["load_id"], report["status"]), ("synthetic_retail_bronze", "1765656000.123456", "loaded")
        )
        self.assertEqual(
            (report["started_at"], report["finished_at"]), ("2026-12-13T20:00:00.123456Z", "2026-12-13T20:00:09.000005Z")
        )
        self.assertEqual(
            report["destination"], {"type": "filesystem", "table_format": "iceberg", "catalog": "playground", "dataset": "bronze"}
        )
        self.assertEqual(
            report["schema"], {"name": "synthetic_retail", "file": "synthetic_retail.schema.json", "version_hash": "hash="}
        )
        self.assertEqual(report["batch"], {"date": "2026-01-02", "manifest_sha256": "a" * 64})
        self.assertEqual(
            report["tables"],
            [
                {
                    "name": "raw_stores",
                    "rows": 3,
                    "source_file": "stores/2026-01-02.jsonl",
                    "source_sha256": "b" * 64,
                    "snapshots": self.snapshots["raw_stores"],
                },
                {
                    "name": "raw_orders",
                    "rows": 7,
                    "source_file": "orders/2026-01-02.jsonl",
                    "source_sha256": "c" * 64,
                    "snapshots": self.snapshots["raw_orders"],
                },
            ],
        )
        with self.assertRaisesRegex(ValueError, "snapshots for"):
            ing.run_report(
                self.config,
                self.batch,
                self.batch.files,
                load_id="1.1",
                status="loaded",
                started_at=T0,
                finished_at=T1,
                dlt_version="x",
                schema_name="s",
                schema_version_hash="h",
                snapshots={"raw_stores": self.snapshots["raw_stores"]},
            )
        text = json.dumps(report)
        for absent in ("/landing", "http://polaris", "rustfs", "mg_writer", "secret", "s3://"):
            self.assertNotIn(absent, text)
        naive = T0.replace(tzinfo=None)
        with self.assertRaises(ValueError):
            ing.run_report(
                self.config,
                self.batch,
                (),
                load_id="1.1",
                status="loaded",
                started_at=naive,
                finished_at=T1,
                dlt_version="x",
                schema_name="s",
                schema_version_hash="h",
                snapshots={},
            )

    def test_written_whole_and_never_replaced(self) -> None:
        report = self.report()
        path = ing.write_run(self.runs, report, '{"name": "synthetic_retail"}')
        self.assertEqual(path, self.runs / "synthetic_retail_bronze" / "1765656000.123456")
        self.assertEqual(sorted(p.name for p in path.iterdir()), ["load.json", "synthetic_retail.schema.json"])
        self.assertEqual(json.loads((path / "load.json").read_text()), report)
        self.assertEqual((path / "synthetic_retail.schema.json").read_text(), '{"name": "synthetic_retail"}\n')
        self.assertEqual([p.name for p in path.parent.iterdir()], ["1765656000.123456"])
        with self.assertRaisesRegex(ing.IngestError, "exists already"):
            ing.write_run(self.runs, report, "{}")
        self.assertEqual(json.loads((path / "load.json").read_text()), report)

    def test_a_failed_write_leaves_nothing(self) -> None:
        with mock.patch.object(json, "dumps", side_effect=OSError("disk full")), self.assertRaises(OSError):
            ing.write_run(self.runs, self.report(), "{}")
        self.assertEqual(list((self.runs / "synthetic_retail_bronze").iterdir()), [])

    def test_unexpected_names_are_refused(self) -> None:
        for field, value in (("load_id", "../x"), ("load_id", "1"), ("pipeline", "a/b"), ("pipeline", "..")):
            with self.subTest(field=field, value=value):
                report = self.report()
                report[field] = value
                with self.assertRaisesRegex(ing.IngestError, "unexpected"):
                    ing.write_run(self.runs, report, "{}")
        self.assertEqual(list(self.runs.iterdir()), [])

    def test_runs_dir_checks(self) -> None:
        ing.check_runs_dir(self.runs)
        with self.assertRaisesRegex(ing.IngestError, "not a directory"):
            ing.check_runs_dir(self.runs / "missing")
        if os.geteuid() != 0:  # root may write anyway
            self.runs.chmod(0o500)
            try:
                with self.assertRaisesRegex(ing.IngestError, "not writable"):
                    ing.check_runs_dir(self.runs)
            finally:
                self.runs.chmod(0o700)

    def test_run_dlt_writes_the_report_of_its_load(self) -> None:
        schema = mock.MagicMock(version_hash="hash=")
        schema.name = "synthetic_retail"
        schema.to_pretty_json.return_value = '{\n  "name": "synthetic_retail"\n}'

        catalog = FakeCatalog()
        stores = catalog.tables[("bronze", "raw_stores")] = FakeTable("u-s")
        stores.commit(10, 1_765_655_000_000)

        def load(*_: Any, **__: Any) -> Any:
            # The load commits one snapshot to each table; raw_orders is created by it.
            stores.commit(11, 1_765_656_000_250)
            orders = catalog.tables[("bronze", "raw_orders")] = FakeTable("u-o")
            orders.commit(21, 1_765_656_000_500)
            result = mock.MagicMock(loads_ids=["1765656000.5"], started_at=T0, finished_at=T1)
            result.load_packages = [mock.MagicMock(state="loaded")]
            return result

        def pipeline(**_: Any) -> Any:
            return mock.MagicMock(run=mock.MagicMock(side_effect=load), default_schema=schema)

        fake_dlt, modules = fake_dlt_module(pipeline)
        props = {"s3.access-key-id": "x", "s3.secret-access-key": "x"}
        with (
            mock.patch.dict(sys.modules, {**modules, **fake_pyiceberg_modules()}),
            mock.patch.object(ing, "import_dlt", lambda: fake_dlt),
            mock.patch.object(ing, "open_catalog", lambda *_: catalog),
        ):
            load_ids = ing.run_dlt(self.config, props, self.batch, self.batch.files, self.runs)
        self.assertEqual(load_ids, ["1765656000.5"])
        run = self.runs / "synthetic_retail_bronze" / "1765656000.5"
        report = json.loads((run / "load.json").read_text())
        self.assertEqual((report["load_id"], report["dlt_version"], report["status"]), ("1765656000.5", "1.33.0", "loaded"))
        self.assertEqual([t["name"] for t in report["tables"]], ["raw_stores", "raw_orders"])
        snaps = {t["name"]: t["snapshots"] for t in report["tables"]}
        self.assertEqual(
            (snaps["raw_stores"]["before"], snaps["raw_stores"]["after"], snaps["raw_stores"]["confidence"]), (10, 11, "exact")
        )
        self.assertEqual(
            (snaps["raw_orders"]["before"], snaps["raw_orders"]["after"], snaps["raw_orders"]["confidence"]),
            (None, 21, "exact"),
        )
        self.assertEqual(snaps["raw_orders"]["new"][0]["committed_at"], "2025-12-13T20:00:00.500000Z")
        self.assertEqual((run / "synthetic_retail.schema.json").read_text(), '{\n  "name": "synthetic_retail"\n}\n')

    def test_run_dlt_refuses_to_guess_with_several_load_packages(self) -> None:
        def pipeline(**_: Any) -> Any:
            info = mock.MagicMock(loads_ids=["1.1", "1.2"], started_at=T0, finished_at=T1)
            info.load_packages = [mock.MagicMock(state="loaded")] * 2
            return mock.MagicMock(run=mock.MagicMock(return_value=info))

        fake_dlt, modules = fake_dlt_module(pipeline)
        props = {"s3.access-key-id": "x", "s3.secret-access-key": "x"}
        with (
            mock.patch.dict(sys.modules, {**modules, **fake_pyiceberg_modules()}),
            mock.patch.object(ing, "import_dlt", lambda: fake_dlt),
            mock.patch.object(ing, "open_catalog", lambda *_: FakeCatalog()),
            self.assertRaisesRegex(ing.IngestError, "2 load packages; no run report"),
        ):
            ing.run_dlt(self.config, props, self.batch, self.batch.files, self.runs)
        self.assertEqual(list(self.runs.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
