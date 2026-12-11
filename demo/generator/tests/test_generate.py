"""Tests of the synthetic retail data generator.

Run from the repository root:

    python3 -m unittest discover -s demo/generator/tests -v

To refresh the golden checksums after an intended change of the output
(and a bump of GENERATOR_VERSION), run with UPDATE_GOLDEN=1 and commit the
new golden file with the reason.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import io
import json
import os
import sys
import tempfile
import tomllib
import unittest
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
GENERATOR_DIR = HERE.parent
sys.path.insert(0, str(GENERATOR_DIR))

import generate as g  # noqa: E402

SMALL = HERE / "small.toml"
DEFAULT = GENERATOR_DIR / "generator.toml"
GOLDEN = HERE / "golden-small.json"
SCHEMA = GENERATOR_DIR / "generator.schema.json"


def tree(out: Path) -> dict[str, str]:
    """Relative path -> SHA-256 of every file under `out`."""
    return {str(p.relative_to(out)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.rglob("*")) if p.is_file()}


def read_rows(out: Path, table: str) -> list[tuple[str, dict[str, Any]]]:
    """(batch date, row) for every line of a table, in batch order."""
    rows = []
    for path in sorted((out / table).glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            rows.append((path.stem, json.loads(line)))
    return rows


def cents(text: str) -> int:
    return g.to_cents(text)


def run_cli(*args: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = g.main(list(args))
    return code, out.getvalue(), err.getvalue()


class GeneratedSmall(unittest.TestCase):
    """Checks on one generation of the small configuration."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls._tmp.name) / "data"
        cls.config = g.load_config(SMALL)
        g.generate(cls.config, cls.out)
        cls.last_manifest = json.loads(
            (cls.out / g.MANIFEST_DIR / f"{cls.config.date_of(cls.config.days).isoformat()}.json").read_text()
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_golden_checksums(self) -> None:
        actual = tree(self.out)
        if os.environ.get("UPDATE_GOLDEN") == "1":
            GOLDEN.write_text(json.dumps(actual, indent=2, sort_keys=True) + "\n")
        expected = json.loads(GOLDEN.read_text())
        self.assertEqual(expected, actual, "output changed; see the module docstring")

    def test_verify_passes(self) -> None:
        self.assertEqual([], g.verify(self.out))

    def test_labeled_synthetic_with_license(self) -> None:
        label = (self.out / g.LABEL_FILE).read_text()
        self.assertIn("SYNTHETIC DATA", label)
        self.assertIn("CC0-1.0", label)
        for path in sorted((self.out / g.MANIFEST_DIR).glob("*.json")):
            manifest = json.loads(path.read_text())
            self.assertIs(manifest["synthetic"], True)
            self.assertEqual("CC0-1.0", manifest["data_license"])
            self.assertEqual(self.config.sha256(), manifest["config_sha256"])

    def test_no_real_contact_data(self) -> None:
        for _, row in read_rows(self.out, "customers"):
            self.assertTrue(row["email"].endswith("@example.com"), row["email"])

    def test_ground_truth_matches_rows(self) -> None:
        """Recompute the last manifest's ground truth independently from the files."""
        truth = self.last_manifest["truth_through_batch"]
        for table in g.TABLES:
            rows = read_rows(self.out, table)
            lines = [json.dumps(r, separators=(",", ":"), ensure_ascii=False) for _, r in rows]
            counts = Counter(lines)
            key = g.PRIMARY_KEYS[table]
            expected = truth["tables"][table]
            with self.subTest(table=table):
                self.assertEqual(expected["rows"], len(rows))
                self.assertEqual(expected["distinct_rows"], len(counts))
                self.assertEqual(expected["duplicate_rows"], len(rows) - len(counts))
                self.assertEqual(expected["distinct_keys"], len({r[key] for _, r in rows}))
                if table not in g.DUPLICATED_TABLES:
                    self.assertEqual(0, expected["duplicate_rows"])
                # Duplicates are adjacent copies within one batch.
                for (b1, r1), (b2, r2) in zip(rows, rows[1:], strict=False):
                    if r1 == r2:
                        self.assertEqual(b1, b2)

        latest: dict[str, dict[str, Any]] = {}
        for _, row in read_rows(self.out, "orders"):
            if row["order_id"] not in latest or row["updated_at"] > latest[row["order_id"]]["updated_at"]:
                latest[row["order_id"]] = row
        statuses = Counter(r["status"] for r in latest.values())
        self.assertEqual(truth["orders"]["latest_status"], dict(sorted(statuses.items())))

        seen: set[str] = set()
        paid = refunded = 0
        for _, row in read_rows(self.out, "payments"):
            if row["payment_id"] in seen:
                continue
            seen.add(row["payment_id"])
            if row["payment_type"] == "payment":
                paid += cents(row["amount"])
            else:
                refunded += cents(row["amount"])
        self.assertEqual(truth["payments"]["payments_total"], g.money(paid))
        self.assertEqual(truth["payments"]["refunds_total"], g.money(refunded))
        self.assertEqual(truth["payments"]["net_total"], g.money(paid - refunded))

    def test_every_case_occurs(self) -> None:
        truth = self.last_manifest["truth_through_batch"]
        self.assertGreater(truth["orders"]["late_arrivals"], 0)
        for table in g.DUPLICATED_TABLES:
            self.assertGreater(truth["tables"][table]["duplicate_rows"], 0, table)
        self.assertGreater(truth["tables"]["returns"]["rows"], 0)
        self.assertIn("cancelled", truth["orders"]["latest_status"])
        self.assertIn("delivered", truth["orders"]["latest_status"])
        customers = Counter(r["customer_id"] for _, r in read_rows(self.out, "customers"))
        self.assertTrue(any(n > 1 for cid, n in customers.items() if cid != g.SCD2_CUSTOMER))

    def test_late_arrivals(self) -> None:
        """A late order's placed row reaches a batch after the day it was placed."""
        late = set()
        for batch, row in read_rows(self.out, "orders"):
            if row["status"] == "placed":
                placed_on = row["ordered_at"][:10]
                self.assertLessEqual(placed_on, batch)
                self.assertEqual(row["updated_at"], row["ordered_at"])
                if placed_on < batch:
                    late.add(row["order_id"])
        self.assertEqual(self.last_manifest["truth_through_batch"]["orders"]["late_arrivals"], len(late))

    def test_scd2_fixture(self) -> None:
        cfg = self.config
        versions = sorted(
            {json.dumps(r, sort_keys=True) for _, r in read_rows(self.out, "customers") if r["customer_id"] == g.SCD2_CUSTOMER}
        )
        rows = sorted((json.loads(v) for v in versions), key=lambda r: r["updated_at"])
        self.assertEqual(2, len(rows))
        self.assertEqual(["standard", "gold"], [r["segment"] for r in rows])
        change_at = f"{cfg.date_of(cfg.scd2_change_day).isoformat()}T12:00:00Z"
        self.assertEqual(change_at, rows[1]["updated_at"])
        fixture = self.last_manifest["truth_through_batch"]["fixtures"]["scd2"]
        self.assertEqual(change_at, fixture["changed_at"])
        orders = {r["order_id"]: r for _, r in read_rows(self.out, "orders")}
        before = orders[fixture["orders"]["scd2_before"]]
        after = orders[fixture["orders"]["scd2_after"]]
        self.assertEqual(g.SCD2_CUSTOMER, before["customer_id"])
        self.assertEqual(g.SCD2_CUSTOMER, after["customer_id"])
        self.assertLess(before["ordered_at"], change_at)
        self.assertGreater(after["ordered_at"], change_at)

    def test_price_change_fixture(self) -> None:
        cfg = self.config
        products = [r for _, r in read_rows(self.out, "products") if r["product_id"] == g.PRICE_PRODUCT]
        self.assertEqual(2, len(products))
        old, new = cents(products[0]["unit_price"]), cents(products[1]["unit_price"])
        self.assertEqual(old * 110 // 100, new)
        change_at = f"{cfg.date_of(cfg.price_change_day).isoformat()}T06:00:00Z"
        self.assertEqual(change_at, products[1]["updated_at"])
        ordered_at = {r["order_id"]: r["ordered_at"] for _, r in read_rows(self.out, "orders")}
        for _, item in read_rows(self.out, "order_items"):
            if item["product_id"] == g.PRICE_PRODUCT:
                expected = new if ordered_at[item["order_id"]] >= change_at else old
                self.assertEqual(expected, cents(item["unit_price"]), item["order_item_id"])

    def test_amounts_are_consistent(self) -> None:
        items = defaultdict(int)
        for _, item in read_rows(self.out, "order_items"):
            self.assertEqual(cents(item["unit_price"]) * item["quantity"], cents(item["line_amount"]))
        for item in {i["order_item_id"]: i for _, i in read_rows(self.out, "order_items")}.values():
            items[item["order_id"]] += cents(item["line_amount"])
        paid = defaultdict(int)
        for payment in {p["payment_id"]: p for _, p in read_rows(self.out, "payments")}.values():
            if payment["payment_type"] == "payment":
                paid[payment["order_id"]] += cents(payment["amount"])
        for _, order in read_rows(self.out, "orders"):
            self.assertEqual(items[order["order_id"]], cents(order["order_total"]), order["order_id"])
            self.assertEqual(paid[order["order_id"]], cents(order["order_total"]), order["order_id"])

    def test_references_are_known_when_loaded(self) -> None:
        """Every reference points to a row of the same or an earlier batch."""
        first_seen: dict[tuple[str, str], str] = {}
        for table in g.TABLES:
            for batch, row in read_rows(self.out, table):
                first_seen.setdefault((table, row[g.PRIMARY_KEYS[table]]), batch)
        refs = {
            "orders": (("customers", "customer_id"), ("stores", "store_id")),
            "order_items": (("orders", "order_id"), ("products", "product_id")),
            "payments": (("orders", "order_id"),),
            "returns": (("orders", "order_id"), ("order_items", "order_item_id")),
        }
        for table, links in refs.items():
            for batch, row in read_rows(self.out, table):
                for target, column in links:
                    with self.subTest(table=table, column=column, value=row[column]):
                        self.assertIn((target, row[column]), first_seen)
                        self.assertLessEqual(first_seen[(target, row[column])], batch)

    def test_rows_are_ordered_and_timestamps_utc(self) -> None:
        for table in g.TABLES:
            for path in sorted((self.out / table).glob("*.jsonl")):
                rows = [json.loads(line) for line in path.read_text().splitlines()]
                keys = [(r["updated_at"], r[g.PRIMARY_KEYS[table]]) for r in rows]
                self.assertEqual(sorted(keys), keys, path)
                for r in rows:
                    self.assertRegex(r["updated_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


class Determinism(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.config = g.load_config(SMALL)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_same_config_same_bytes(self) -> None:
        g.generate(self.config, self.tmp / "a")
        g.generate(self.config, self.tmp / "b")
        self.assertEqual(tree(self.tmp / "a"), tree(self.tmp / "b"))

    def test_other_seed_other_data(self) -> None:
        other = g.parse_config({**tomllib.loads(SMALL.read_text()), "seed": 8})
        g.generate(self.config, self.tmp / "a")
        g.generate(other, self.tmp / "b")
        a, b = tree(self.tmp / "a"), tree(self.tmp / "b")
        self.assertEqual(a[g.LABEL_FILE], b[g.LABEL_FILE])
        self.assertNotEqual(a["orders/2026-03-28.jsonl"], b["orders/2026-03-28.jsonl"])

    def test_batches_written_day_by_day_equal_one_run(self) -> None:
        """Batch j does not depend on later days: incremental generation gives the same files."""
        for day in range(1, self.config.days + 1):
            g.generate(self.config, self.tmp / "steps", through=day)
            self.assertEqual([], g.verify(self.tmp / "steps"))
        g.generate(self.config, self.tmp / "once")
        self.assertEqual(tree(self.tmp / "once"), tree(self.tmp / "steps"))

    def test_rerun_writes_nothing(self) -> None:
        out = self.tmp / "a"
        first = g.generate(self.config, out)
        mtimes = {p: p.stat().st_mtime_ns for p in out.rglob("*") if p.is_file()}
        second = g.generate(self.config, out)
        self.assertEqual(0, second["written"])
        self.assertEqual(first["written"], second["unchanged"])
        self.assertEqual(mtimes, {p: p.stat().st_mtime_ns for p in out.rglob("*") if p.is_file()})

    def test_conflict_writes_nothing(self) -> None:
        out = self.tmp / "a"
        g.generate(self.config, out, through=2)
        before = tree(out)
        other = g.parse_config({**tomllib.loads(SMALL.read_text()), "seed": 8})
        with self.assertRaisesRegex(g.GeneratorError, "nothing was written"):
            g.generate(other, out)
        self.assertEqual(before, tree(out))

    def test_default_config_generates_and_verifies(self) -> None:
        config = g.load_config(DEFAULT)
        g.generate(config, self.tmp / "default")
        self.assertEqual([], g.verify(self.tmp / "default"))
        manifest = json.loads((self.tmp / "default" / g.MANIFEST_DIR / "2026-02-01.json").read_text())
        self.assertEqual({"scd2", "price_change"}, set(manifest["truth_through_batch"]["fixtures"]))


class Verify(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.out = Path(self._tmp.name) / "data"
        g.generate(g.load_config(SMALL), self.out, through=3)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_tampered_file(self) -> None:
        path = self.out / "orders" / "2026-03-29.jsonl"
        path.write_bytes(path.read_bytes().replace(b'"placed"', b'"PLACED"', 1))
        problems = g.verify(self.out)
        self.assertTrue(any("SHA-256" in p for p in problems), problems)
        code, _, err = run_cli("verify", "--out", str(self.out))
        self.assertEqual(1, code)
        self.assertIn("SHA-256", err)

    def test_unlisted_file(self) -> None:
        (self.out / "orders" / "2026-12-31.jsonl").write_text("{}\n")
        self.assertTrue(any("not listed" in p for p in g.verify(self.out)))

    def test_missing_label(self) -> None:
        (self.out / g.LABEL_FILE).unlink()
        self.assertTrue(any("label" in p for p in g.verify(self.out)))

    def test_symlinked_table_directory_refused(self) -> None:
        target = Path(self._tmp.name) / "elsewhere"
        target.mkdir()
        out = Path(self._tmp.name) / "fresh"
        out.mkdir()
        (out / "orders").symlink_to(target, target_is_directory=True)
        with self.assertRaisesRegex(g.GeneratorError, "symbolic link"):
            g.generate(g.load_config(SMALL), out)
        self.assertEqual([], list(target.iterdir()))


class Configuration(unittest.TestCase):
    def base(self) -> dict[str, Any]:
        return tomllib.loads(SMALL.read_text())

    def assertRejected(self, data: dict[str, Any], message: str) -> None:
        with self.assertRaisesRegex(g.GeneratorError, message):
            g.parse_config(data)

    def test_valid_files(self) -> None:
        for path in (SMALL, DEFAULT):
            code, out, _ = run_cli("check-config", "--config", str(path))
            self.assertEqual(0, code, path)
            self.assertIn("ok", out)

    def test_unknown_key(self) -> None:
        self.assertRejected({**self.base(), "sed": 1}, "unknown key")
        data = self.base()
        data["fixtures"]["extra"] = 1
        self.assertRejected(data, "unknown key")

    def test_missing_key(self) -> None:
        data = self.base()
        del data["days"]
        self.assertRejected(data, "missing key: days")
        data = self.base()
        del data["fixtures"]
        self.assertRejected(data, "fixtures")

    def test_types(self) -> None:
        self.assertRejected({**self.base(), "days": True}, "integer")
        self.assertRejected({**self.base(), "days": 9.0}, "integer")
        self.assertRejected({**self.base(), "start_date": dt.date(2026, 3, 28)}, "quoted date")
        self.assertRejected({**self.base(), "start_date": "2026-3-28"}, "date")

    def test_ranges(self) -> None:
        self.assertRejected({**self.base(), "schema_version": 2}, "between 1 and 1")
        self.assertRejected({**self.base(), "days": 2}, "between")
        self.assertRejected({**self.base(), "duplicate_per_mille": 1001}, "between")
        self.assertRejected({**self.base(), "seed": -1}, "between")

    def test_fixture_days_within_days(self) -> None:
        data = self.base()
        data["fixtures"]["scd2_change_day"] = data["days"] + 1
        self.assertRejected(data, "not be later than days")

    def test_date_overflow(self) -> None:
        self.assertRejected({**self.base(), "start_date": "9999-12-25"}, "too late")

    def test_through_day_range(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(g.GeneratorError, "through-day"):
            g.generate(g.load_config(SMALL), Path(tmp), through=0)

    def test_committed_schema_is_current(self) -> None:
        self.assertEqual(g.json_schema(), json.loads(SCHEMA.read_text()))
        code, out, _ = run_cli("schema")
        self.assertEqual(0, code)
        self.assertEqual(g.json_schema(), json.loads(out))

    def test_schema_matches_validator_bounds(self) -> None:
        schema = g.json_schema()
        props = schema["properties"]
        for f in g.TOP_FIELDS:
            if f.kind == "int":
                self.assertEqual((f.minimum, f.maximum), (props[f.name]["minimum"], props[f.name]["maximum"]))
        self.assertEqual(set(props), {f.name for f in g.TOP_FIELDS} | {"fixtures"})
        self.assertFalse(schema["additionalProperties"])

    def test_config_hash_is_stable(self) -> None:
        self.assertEqual(g.load_config(SMALL).sha256(), g.load_config(SMALL).sha256())
        other = g.parse_config({**self.base(), "seed": 8})
        self.assertNotEqual(g.load_config(SMALL).sha256(), other.sha256())


class RandomNumbers(unittest.TestCase):
    def test_splitmix64_reference_values(self) -> None:
        # Reference outputs of SplitMix64 for seed 0 (published test vector).
        rng = g.Rng(0)
        self.assertEqual(
            [0xE220A8397B1DCDAF, 0x6E789E6AA1B965F4, 0x06C45D188009454F],
            [rng.next_u64() for _ in range(3)],
        )

    def test_below_is_in_range_and_unbiased_enough(self) -> None:
        rng = g.Rng(1)
        counts = Counter(rng.below(6) for _ in range(60_000))
        self.assertEqual(set(range(6)), set(counts))
        for value in counts.values():
            self.assertLess(abs(value - 10_000), 500)

    def test_streams_are_independent_of_order(self) -> None:
        a = g.stream(1, "order", "O1").next_u64()
        g.stream(1, "order", "O2").next_u64()
        self.assertEqual(a, g.stream(1, "order", "O1").next_u64())
        self.assertNotEqual(a, g.stream(2, "order", "O1").next_u64())

    def test_money(self) -> None:
        self.assertEqual("0.05", g.money(5))
        self.assertEqual("-12.30", g.money(-1230))
        self.assertEqual(-1230, g.to_cents("-12.30"))


if __name__ == "__main__":
    unittest.main()
