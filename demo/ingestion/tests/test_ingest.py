"""Unit tests of the Bronze ingestion's checks and configuration (no dlt needed).

Run from the repository root:

    python3 -m unittest discover -s demo/ingestion/tests -v

The load itself (dlt, Polaris, RustFS) is covered by tests/integration.sh.
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import re
import sys
import tempfile
import tomllib
import unittest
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

CONFIG = INGESTION_DIR / "bronze.toml"
SCHEMA = INGESTION_DIR / "bronze.schema.json"
SMALL = REPO / "demo" / "generator" / "tests" / "small.toml"


def run_cli(*args: str, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.dict(os.environ, env or {}), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = ing.main(list(args))
    return code, out.getvalue(), err.getvalue()


def raw_config() -> dict[str, Any]:
    with CONFIG.open("rb") as fh:
        return tomllib.load(fh)


class Configuration(unittest.TestCase):
    def test_shipped_config_is_valid(self) -> None:
        config = ing.load_config(CONFIG)
        self.assertEqual(config["bronze"]["tables"], list(ing.SOURCE_TABLES))
        self.assertEqual(config["catalog"]["principal"], "mg_writer")
        self.assertIs(config["landing"]["require_synthetic"], True)

    def test_schema_file_is_current(self) -> None:
        self.assertEqual(json.loads(SCHEMA.read_text(encoding="utf-8")), ing.json_schema())

    def test_config_holds_no_secret_values(self) -> None:
        text = CONFIG.read_text(encoding="utf-8")
        self.assertNotRegex(text, r"(?im)^\s*(password|secret|access_key|secret_key|credential)\s*=")

    def bad(self, change: Any, message: str) -> None:
        data = raw_config()
        change(data)
        with self.assertRaisesRegex(ing.IngestError, message):
            ing.parse_config(data)

    def test_rejections(self) -> None:
        cases: list[tuple[Any, str]] = [
            (lambda d: d.update(schema_version=2), "schema_version"),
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
                self.assertRegex(text, r'user: "[1-9][0-9]+:[1-9][0-9]+"')
                if path.name == "compose.ingest.yaml":
                    self.assertIn("DLT_USE_JSON: simplejson", text)
                    self.assertIn('RUNTIME__DLTHUB_TELEMETRY: "false"', text)
                for mount in re.findall(r"(?m)^      - (\$\{[A-Z_]+:\?\}:[^ \n]+)$", text):
                    self.assertTrue(mount.endswith(":ro"), mount)


class LandingBatches(unittest.TestCase):
    """check_batch and list_batches on a generated copy of the small configuration."""

    _tmp: tempfile.TemporaryDirectory[str]
    source: Path
    config: gen.Config
    dates: list[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.source = Path(cls._tmp.name) / "landing"
        cls.config = gen.load_config(SMALL)
        gen.generate(cls.config, cls.source)
        cls.dates = [cls.config.date_of(d).isoformat() for d in range(1, cls.config.days + 1)]

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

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
        batches, problems = ing.list_batches(self.landing)
        self.assertEqual(problems, [])
        self.assertEqual([b.date for b in batches], self.dates)
        first = batches[0]
        self.assertLessEqual({"stores", "products", "customers", "orders"}, {f.table for f in first.files})
        self.assertLessEqual({f.table for f in first.files}, set(ing.SOURCE_TABLES))
        for f in first.files:
            self.assertEqual(f.rel, f"{f.table}/{first.date}.jsonl")
            self.assertEqual(f.rows, len(f.path.read_bytes().splitlines()))

    def test_changed_file_is_refused(self) -> None:
        date = self.dates[-1]
        path = self.landing / "orders" / f"{date}.jsonl"
        path.write_bytes(path.read_bytes().replace(b'"USD"', b'"usd"', 1))
        with self.assertRaisesRegex(ing.IngestError, "SHA-256 differs"):
            ing.check_batch(self.landing, date)
        batches, problems = ing.list_batches(self.landing)
        self.assertEqual(len(batches), len(self.dates) - 1)
        self.assertEqual(len(problems), 1)
        self.assertIn(date, problems[0])

    def test_row_count_must_match(self) -> None:
        date = self.dates[0]
        self.edit_manifest(date, lambda m: m["files"][0].update(rows=m["files"][0]["rows"] + 1))
        with self.assertRaisesRegex(ing.IngestError, "row count differs"):
            ing.check_batch(self.landing, date)

    def test_unsynthetic_batch_is_refused(self) -> None:
        date = self.dates[0]
        for value in (False, "true", None):
            with self.subTest(synthetic=value):
                self.edit_manifest(date, lambda m, v=value: m.update(synthetic=v))
                with self.assertRaisesRegex(ing.IngestError, "not labeled synthetic"):
                    ing.check_batch(self.landing, date)
                ing.check_batch(self.landing, date, require_synthetic=False)

    def test_batch_date_must_match(self) -> None:
        date = self.dates[0]
        self.edit_manifest(date, lambda m: m.update(batch_date=self.dates[1]))
        with self.assertRaisesRegex(ing.IngestError, "batch_date"):
            ing.check_batch(self.landing, date)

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
                    ing.check_batch(self.landing, date)

    def test_symlinks_are_refused(self) -> None:
        date = self.dates[0]
        orders = self.landing / "orders" / f"{date}.jsonl"
        moved = self.landing / "elsewhere.jsonl"
        orders.rename(moved)
        orders.symlink_to(moved)
        with self.assertRaisesRegex(ing.IngestError, "not a regular file"):
            ing.check_batch(self.landing, date)
        manifest = self.manifest_path(self.dates[1])
        manifest.rename(self.landing / "m.json")
        manifest.symlink_to(self.landing / "m.json")
        with self.assertRaisesRegex(ing.IngestError, "no manifest"):
            ing.check_batch(self.landing, self.dates[1])

    def test_dates_are_strict(self) -> None:
        for value in ("2026-4-1", "20260401", "2026-02-30", "../x", ""):
            with self.subTest(value=value), self.assertRaisesRegex(ing.IngestError, "not a batch date"):
                ing.check_batch(self.landing, value)
        with self.assertRaisesRegex(ing.IngestError, "no manifest"):
            ing.check_batch(self.landing, "2030-01-01")

    def test_missing_manifest_directory(self) -> None:
        batches, problems = ing.list_batches(self.landing / "nothing")
        self.assertEqual(batches, [])
        self.assertIn("no manifests", problems[0])

    def test_rows_carry_provenance(self) -> None:
        batch = ing.check_batch(self.landing, self.dates[0])
        orders = next(f for f in batch.files if f.table == "orders")
        source_lines = orders.path.read_text(encoding="utf-8").splitlines()
        rows = list(ing.rows_of(orders, batch.date))
        self.assertEqual(len(rows), len(source_lines))
        for number, (row, line) in enumerate(zip(rows, source_lines, strict=True), start=1):
            expected = json.loads(line)
            expected.update(
                _mg_batch_date=batch.date, _mg_source_file=orders.rel, _mg_source_line=number, _mg_source_sha256=orders.sha256
            )
            self.assertEqual(row, expected)

    def test_reserved_column_names_are_refused(self) -> None:
        batch = ing.check_batch(self.landing, self.dates[0])
        orders = next(f for f in batch.files if f.table == "orders")
        for content in ('{"_mg_source_line": 1}\n', '{"_dlt_id": "x"}\n'):
            with self.subTest(content=content):
                orders.path.write_text(content, encoding="utf-8")
                with self.assertRaisesRegex(ing.IngestError, "reserved column name"):
                    list(ing.rows_of(orders, batch.date))
        orders.path.write_text("[1, 2]\n", encoding="utf-8")
        with self.assertRaisesRegex(ing.IngestError, "not a JSON object"):
            list(ing.rows_of(orders, batch.date))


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
        self.assertEqual(run_cli("--config", str(CONFIG), "check-config")[0], 0)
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


if __name__ == "__main__":
    unittest.main()
