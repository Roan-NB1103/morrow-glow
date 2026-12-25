"""Tests of the synthetic retail data generator.

Run from the repository root:

    python3 -m unittest discover -s demo/generator/tests -v

To refresh the golden checksums after an intended change of the output
(and a bump of GENERATOR_VERSION), run with UPDATE_GOLDEN=1 and commit the
new golden file with the reason.
"""

from __future__ import annotations

import contextlib
import dataclasses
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
SMALL_CDC = HERE / "small-cdc.toml"
DEFAULT = GENERATOR_DIR / "generator.toml"
GOLDEN = HERE / "golden-small.json"
GOLDEN_CDC = HERE / "golden-small-cdc.json"
SCHEMA = GENERATOR_DIR / "generator.schema.json"
DEMAND: dict[str, Any] = {
    "long_sellers": 2,
    "long_seller_weight_per_mille": 2500,
    "popularity_decay_per_mille": 900,
    "seasonal_amplitude_per_mille": 600,
    "long_seller_amplitude_per_mille": 100,
    "spike_per_mille": 10,
    "spike_days": 5,
    "spike_uplift_per_mille": 4000,
    "launch_per_mille": 0,
    "discontinue_per_mille": 0,
    "holidays": [
        {"name": "year_end", "start": "12-20", "end": "01-03", "uplift_per_mille": 1500},
        {"name": "golden_week", "start": "04-29", "end": "05-05", "uplift_per_mille": 1300},
    ],
}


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

    CONFIG = SMALL
    GOLDEN_FILE = GOLDEN

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls._tmp.name) / "data"
        cls.config = g.load_config(cls.CONFIG)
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
            self.GOLDEN_FILE.write_text(json.dumps(actual, indent=2, sort_keys=True) + "\n")
        expected = json.loads(self.GOLDEN_FILE.read_text())
        self.assertEqual(expected, actual, "output changed; see the module docstring")

    def test_files_are_readable_by_other_users(self) -> None:
        # The pipeline reads the batches as another user than the generator's.
        modes = {f.stat().st_mode & 0o777 for f in self.out.rglob("*") if f.is_file()}
        self.assertEqual(modes, {0o644})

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
            if row.get(g.CHANGE_OP) == "delete":
                self.assertIsNone(row["email"])
                continue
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


CDC_FIXTURE_KEYS = {g.CDC_REINSERT_CUSTOMER, g.CDC_SAME_SECOND_CUSTOMER, g.CDC_LATE_DELETE_CUSTOMER}


def changes(out: Path) -> list[tuple[str, str, dict[str, Any]]]:
    """(batch date, table, row) of every customer and product change, in change_seq order."""
    found = [(batch, table, row) for table in g.CDC_TABLES for batch, row in read_rows(out, table)]
    return sorted(found, key=lambda item: item[2][g.CHANGE_SEQ])


class GeneratedSmallCdc(GeneratedSmall):
    """The small configuration with [cdc]: every check above, and the CDC cases (ADR-0016)."""

    CONFIG = SMALL_CDC
    GOLDEN_FILE = GOLDEN_CDC

    def truth(self) -> dict[str, Any]:
        return self.last_manifest["truth_through_batch"]["cdc"]

    def test_existing_rows_are_unchanged(self) -> None:
        """Without the CDC events and columns, the output equals the one of the same configuration without [cdc]."""
        plain_config = dataclasses.replace(g.load_config(SMALL_CDC), cdc=None)
        self.assertIsNotNone(plain_config.demand)
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp)
            g.generate(plain_config, plain)
            ours, theirs = tree(self.out), tree(plain)
            other = {p: h for p, h in ours.items() if p.split("/")[0] not in (*g.CDC_TABLES, g.MANIFEST_DIR)}
            self.assertEqual(other, {p: h for p, h in theirs.items() if p.split("/")[0] not in (*g.CDC_TABLES, g.MANIFEST_DIR)})
            self.assertGreater(len(other), 30)
            for table in g.CDC_TABLES:
                kept = [
                    (batch, {k: v for k, v in row.items() if k not in (g.CHANGE_OP, g.CHANGE_SEQ)})
                    for batch, row in read_rows(self.out, table)
                    if row[g.CHANGE_OP] != "delete" and row[g.PRIMARY_KEYS[table]] not in CDC_FIXTURE_KEYS
                ]
                with self.subTest(table=table):
                    self.assertEqual(read_rows(plain, table), kept)
            for path in sorted((plain / g.MANIFEST_DIR).glob("*.json")):
                manifest = json.loads(path.read_text())
                self.assertNotIn("cdc", manifest)
                self.assertNotIn("cdc", manifest["truth_through_batch"])
            for _, row in read_rows(plain, "customers") + read_rows(plain, "products"):
                self.assertNotIn(g.CHANGE_OP, row)

    def test_manifests_declare_the_change_columns(self) -> None:
        for path in sorted((self.out / g.MANIFEST_DIR).glob("*.json")):
            manifest = json.loads(path.read_text())
            self.assertEqual(
                {"tables": ["customers", "products"], "op_column": "change_op", "seq_column": "change_seq"},
                manifest["cdc"],
            )

    def test_change_columns(self) -> None:
        """Every change has an operation and a sequence number; the sequence follows source time."""
        found = changes(self.out)
        for table in g.CDC_TABLES:
            shapes = {tuple(row) for _, t, row in found if t == table}
            self.assertEqual({(*g.ROW_COLUMNS[table], g.CHANGE_OP, g.CHANGE_SEQ)}, shapes, table)
        seqs = [row[g.CHANGE_SEQ] for _, _, row in found]
        self.assertEqual(len(seqs), len(set(seqs)))
        self.assertTrue(all(isinstance(s, int) and not isinstance(s, bool) and s > 0 for s in seqs))
        times = [row["updated_at"] for _, _, row in found]
        self.assertEqual(sorted(times), times)
        self.assertEqual({"insert", "update", "delete"}, {row[g.CHANGE_OP] for _, _, row in found})

    def test_change_op_follows_each_keys_history(self) -> None:
        state: dict[tuple[str, str], str] = {}
        for _, table, row in changes(self.out):
            key = (table, row[g.PRIMARY_KEYS[table]])
            previous = state.get(key)
            op = row[g.CHANGE_OP]
            with self.subTest(key=key, seq=row[g.CHANGE_SEQ]):
                if previous in (None, "delete"):
                    self.assertEqual("insert", op)
                else:
                    self.assertIn(op, ("update", "delete"))
                empty = {c for c, v in row.items() if v is None}
                if op == "delete":
                    self.assertEqual(set(g.ROW_COLUMNS[table]) - {g.PRIMARY_KEYS[table], "updated_at"}, empty)
                else:
                    self.assertEqual(set(), empty)
            state[key] = op

    def test_nothing_refers_to_an_entity_after_its_delete(self) -> None:
        """A delete comes after the entity's last activity: no later row of any table refers to it."""
        order_customer = {r["order_id"]: r["customer_id"] for _, r in read_rows(self.out, "orders")}
        item_product = {r["order_item_id"]: r["product_id"] for _, r in read_rows(self.out, "order_items")}
        refs: dict[tuple[str, str], list[str]] = defaultdict(list)
        for _, r in read_rows(self.out, "orders"):
            refs[("customers", r["customer_id"])].append(r["updated_at"])
        for _, r in read_rows(self.out, "order_items"):
            refs[("customers", order_customer[r["order_id"]])].append(r["updated_at"])
            refs[("products", r["product_id"])].append(r["updated_at"])
        for _, r in read_rows(self.out, "payments"):
            refs[("customers", order_customer[r["order_id"]])].append(r["updated_at"])
        for _, r in read_rows(self.out, "returns"):
            refs[("customers", order_customer[r["order_id"]])].append(r["updated_at"])
            refs[("products", item_product[r["order_item_id"]])].append(r["updated_at"])
        deletes = 0
        for _, table, row in changes(self.out):
            if row[g.CHANGE_OP] != "delete":
                continue
            deletes += 1
            key = (table, row[g.PRIMARY_KEYS[table]])
            self.assertLess(max(refs.get(key, []), default=""), row["updated_at"], key)
        self.assertGreater(deletes, 3)
        fixtures_referred = sorted(k for _, k in refs if k in CDC_FIXTURE_KEYS)
        self.assertEqual([], fixtures_referred)

    def test_random_deletes_occur(self) -> None:
        random = [k for k in self.truth()["deleted_keys"]["customers"] if k not in CDC_FIXTURE_KEYS]
        self.assertGreater(len(random), 1)
        self.assertNotIn(g.SCD2_CUSTOMER, random)

    def test_reinsert_fixture(self) -> None:
        cfg = self.config.cdc
        assert cfg is not None
        fixture = self.truth()["fixtures"]["reinsert"]
        rows = [(b, r) for b, t, r in changes(self.out) if r.get("customer_id") == g.CDC_REINSERT_CUSTOMER]
        self.assertEqual(["insert", "delete", "insert"], [r[g.CHANGE_OP] for _, r in rows])
        self.assertEqual(fixture["change_seqs"], [r[g.CHANGE_SEQ] for _, r in rows])
        times = [fixture["inserted_at"], fixture["deleted_at"], fixture["reinserted_at"]]
        self.assertEqual(times, [r["updated_at"] for _, r in rows])
        days = [1, cfg.reinsert_delete_day, cfg.reinsert_day]
        self.assertEqual([self.config.date_of(d).isoformat() for d in days], [b for b, _ in rows])
        self.assertEqual(f"{self.config.date_of(cfg.reinsert_delete_day).isoformat()}T10:00:00Z", fixture["deleted_at"])
        self.assertEqual([fixture["old_segment"], fixture["new_segment"]], [rows[0][1]["segment"], rows[2][1]["segment"]])
        self.assertNotEqual(fixture["old_segment"], fixture["new_segment"])

    def test_same_second_fixture(self) -> None:
        cfg = self.config.cdc
        assert cfg is not None
        fixture = self.truth()["fixtures"]["same_second"]
        rows = [r for _, _, r in changes(self.out) if r.get("customer_id") == g.CDC_SAME_SECOND_CUSTOMER]
        self.assertEqual(["insert", "update", "update"], [r[g.CHANGE_OP] for r in rows])
        first, second = rows[1], rows[2]
        changed_at = f"{self.config.date_of(cfg.same_second_day).isoformat()}T14:00:00Z"
        self.assertEqual([changed_at, changed_at], [first["updated_at"], second["updated_at"]])
        self.assertEqual(fixture["change_seqs"], [first[g.CHANGE_SEQ], second[g.CHANGE_SEQ]])
        self.assertLess(first[g.CHANGE_SEQ], second[g.CHANGE_SEQ])
        # The first change sets the segment, the second the city; only change_seq orders them.
        self.assertNotEqual(rows[0]["segment"], first["segment"])
        self.assertEqual(rows[0]["city"], first["city"])
        self.assertEqual(first["segment"], second["segment"])
        self.assertNotEqual(first["city"], second["city"])
        self.assertEqual((fixture["segment"], fixture["city"]), (second["segment"], second["city"]))
        lines = (self.out / "customers" / f"{self.config.date_of(cfg.same_second_day).isoformat()}.jsonl").read_text()
        ids = [json.loads(line)[g.CHANGE_SEQ] for line in lines.splitlines() if g.CDC_SAME_SECOND_CUSTOMER in line]
        self.assertEqual(fixture["change_seqs"], ids)

    def test_late_delete_fixture(self) -> None:
        cfg = self.config.cdc
        assert cfg is not None
        fixture = self.truth()["fixtures"]["late_delete"]
        batch, row = next(
            (b, r)
            for b, _, r in changes(self.out)
            if r.get("customer_id") == g.CDC_LATE_DELETE_CUSTOMER and r[g.CHANGE_OP] == "delete"
        )
        self.assertEqual(self.config.date_of(cfg.late_delete_day + g.LATE_DELETE_DELAY).isoformat(), batch)
        self.assertEqual(fixture["arrival_batch_date"], batch)
        self.assertEqual(fixture["source_batch_date"], row["updated_at"][:10])
        self.assertEqual(fixture["deleted_at"], row["updated_at"])
        self.assertEqual(fixture["change_seq"], row[g.CHANGE_SEQ])
        # Changes made after the delete but delivered before it have higher sequence numbers.
        delivered_first = [r for b, _, r in changes(self.out) if b < batch and r["updated_at"] > row["updated_at"]]
        self.assertTrue(delivered_first)
        self.assertTrue(all(r[g.CHANGE_SEQ] > row[g.CHANGE_SEQ] for r in delivered_first))

    def test_product_deletes_follow_discontinuation(self) -> None:
        sim = g.Simulation(self.config)
        for day in range(1, self.config.days + 1):
            sim.run_day(day)
        assert sim.demand is not None
        deleted = self.truth()["deleted_keys"]["products"]
        self.assertTrue(deleted, "small-cdc.toml must delete products")
        self.assertLessEqual(set(deleted), set(sim.demand.discontinued))
        sold = {item["product_id"] for _, item in read_rows(self.out, "order_items")}
        self.assertTrue(set(deleted) & sold, "a deleted product with sales before its delete")
        launched = [pid for pid in sim.product_ids if pid > f"P{self.config.products:04d}"]
        self.assertTrue(set(launched) & set(deleted), "a product launched and deleted within the period")

    def test_fixture_truth_appears_once_every_event_has_arrived(self) -> None:
        cfg = self.config.cdc
        assert cfg is not None
        complete = {
            "reinsert": cfg.reinsert_day,
            "same_second": cfg.same_second_day,
            "late_delete": cfg.late_delete_day + g.LATE_DELETE_DELAY,
        }
        for day in range(1, self.config.days + 1):
            path = self.out / g.MANIFEST_DIR / f"{self.config.date_of(day).isoformat()}.json"
            present = set(json.loads(path.read_text())["truth_through_batch"]["cdc"]["fixtures"])
            self.assertEqual({n for n, d in complete.items() if d <= day}, present, day)

    def test_cdc_truth_matches_rows(self) -> None:
        """Recompute every batch's CDC ground truth from the files up to that batch."""
        found = changes(self.out)
        for day in range(1, self.config.days + 1):
            date = self.config.date_of(day).isoformat()
            arrived = [(b, t, r) for b, t, r in found if b <= date]
            counts = {t: {"insert": 0, "update": 0, "delete": 0} for t in g.CDC_TABLES}
            latest: dict[tuple[str, str], str] = {}
            for _, table, row in arrived:  # in change_seq order
                counts[table][row[g.CHANGE_OP]] += 1
                latest[(table, row[g.PRIMARY_KEYS[table]])] = row[g.CHANGE_OP]
            deleted = {t: sorted(k for (tt, k), op in latest.items() if tt == t and op == "delete") for t in g.CDC_TABLES}
            late = sum(1 for b, _, r in arrived if r[g.CHANGE_OP] == "delete" and r["updated_at"][:10] < b)
            truth = json.loads((self.out / g.MANIFEST_DIR / f"{date}.json").read_text())["truth_through_batch"]["cdc"]
            with self.subTest(day=day):
                self.assertEqual(counts, truth["changes"])
                self.assertEqual(deleted, truth["deleted_keys"])
                self.assertEqual(late, truth["late_deletes"])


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
        last = config.date_of(config.days)
        self.assertEqual("2026-01-04", last.isoformat(), "the demo's 28 days end after the year-end holidays")
        manifest = json.loads((self.tmp / "default" / g.MANIFEST_DIR / f"{last.isoformat()}.json").read_text())
        self.assertEqual({"scd2", "price_change"}, set(manifest["truth_through_batch"]["fixtures"]))
        self.assertEqual(["customers", "products"], manifest["cdc"]["tables"])
        self.assertIsNotNone(config.demand)

    def test_demand_batches_written_day_by_day_equal_one_run(self) -> None:
        config = g.parse_config({**tomllib.loads(SMALL_CDC.read_text()), "demand": DEMAND})
        for day in range(1, config.days + 1):
            g.generate(config, self.tmp / "steps", through=day)
        g.generate(config, self.tmp / "once")
        self.assertEqual(tree(self.tmp / "once"), tree(self.tmp / "steps"))
        self.assertEqual([], g.verify(self.tmp / "once"))

    def test_cdc_batches_written_day_by_day_equal_one_run(self) -> None:
        """Deletes look at the whole period, yet incremental generation still gives the same files."""
        config = g.load_config(SMALL_CDC)
        for day in range(1, config.days + 1):
            g.generate(config, self.tmp / "steps", through=day)
            self.assertEqual([], g.verify(self.tmp / "steps"))
        g.generate(config, self.tmp / "once")
        self.assertEqual(tree(self.tmp / "once"), tree(self.tmp / "steps"))

    def test_default_config_with_cdc(self) -> None:
        """The demo's configuration has [cdc]: random deletes, some of them late, and the fixtures."""
        config = g.load_config(DEFAULT)
        g.generate(config, self.tmp / "default")
        self.assertEqual([], g.verify(self.tmp / "default"))
        last = config.date_of(config.days).isoformat()
        manifest = json.loads((self.tmp / "default" / g.MANIFEST_DIR / f"{last}.json").read_text())
        cdc = manifest["truth_through_batch"]["cdc"]
        self.assertEqual({"reinsert", "same_second", "late_delete"}, set(cdc["fixtures"]))
        random = [k for k in cdc["deleted_keys"]["customers"] if not k.startswith("CF")]
        self.assertGreater(len(random), 5)
        self.assertGreater(cdc["late_deletes"], 1, "no random late delete")
        # Without [cdc], every table other than customers and products is byte-identical.
        plain = g.parse_config({k: v for k, v in tomllib.loads(DEFAULT.read_text()).items() if k != "cdc"})
        g.generate(plain, self.tmp / "plain")
        ours, theirs = tree(self.tmp / "default"), tree(self.tmp / "plain")
        for path, digest in theirs.items():
            if path.split("/")[0] not in ("customers", "products", g.MANIFEST_DIR):
                self.assertEqual(digest, ours[path], path)

    def test_products_are_deleted_after_their_last_sale(self) -> None:
        """With many products, many are discontinued; their deletes follow their last sale."""
        data = tomllib.loads(SMALL_CDC.read_text())
        config = g.parse_config({**data, "products": 300})
        g.generate(config, self.tmp / "products")
        last = json.loads((self.tmp / "products" / g.MANIFEST_DIR / "2026-04-05.json").read_text())
        deleted = last["truth_through_batch"]["cdc"]["deleted_keys"]["products"]
        self.assertGreater(len(deleted), 10)
        self.assertNotIn(g.PRICE_PRODUCT, deleted)
        self.assertNotIn(g.FIXTURE_PRODUCT, deleted)
        sold_after: list[str] = []
        delete_at = {}
        for _, row in read_rows(self.tmp / "products", "products"):
            if row[g.CHANGE_OP] == "delete":
                delete_at[row["product_id"]] = row["updated_at"]
        for _, item in read_rows(self.tmp / "products", "order_items"):
            if item["product_id"] in delete_at and item["updated_at"] >= delete_at[item["product_id"]]:
                sold_after.append(item["order_item_id"])
        self.assertEqual([], sold_after)


class DemandModel(unittest.TestCase):
    """One simulated year with [demand], in memory: the properties README.md, "Demand", promises."""

    @classmethod
    def setUpClass(cls) -> None:
        data = tomllib.loads(SMALL.read_text())
        data.update(start_date="2026-01-01", days=366, products=30, orders_per_day=60, initial_customers=50, demand=DEMAND)
        cls.config = g.parse_config(data)
        sim = g.Simulation(cls.config)
        ordered_on: dict[str, str] = {}
        items: dict[str, tuple[str, str]] = {}
        for day in range(1, cls.config.days + 1):
            for e in sim.run_day(day):
                if e.table == "orders":
                    ordered_on[e.row["order_id"]] = e.row["ordered_at"][:10]
                elif e.table == "order_items":
                    items[e.row["order_item_id"]] = (e.row["order_id"], e.row["product_id"])
        cls.sim = sim
        cls.demand = sim.demand
        cls.dates = [cls.config.date_of(d).isoformat() for d in range(1, cls.config.days + 1)]
        cls.orders_per_date = Counter(ordered_on.values())
        cls.sales: dict[str, Counter[str]] = defaultdict(Counter)  # product -> date -> lines
        for order_id, product_id in items.values():
            if order_id in ordered_on:
                cls.sales[product_id][ordered_on[order_id]] += 1

    def others(self) -> list[str]:
        return [p for p in self.sim.product_ids if p not in self.demand.long_sellers]

    def test_long_sellers_sell_almost_every_day(self) -> None:
        self.assertEqual(("P0001", 2), (self.demand.long_sellers[0], len(self.demand.long_sellers)))
        busiest_other = max(sum(self.sales[p].values()) for p in self.others())
        for pid in self.demand.long_sellers:
            self.assertGreaterEqual(len(self.sales[pid]), 0.95 * len(self.dates), pid)
            self.assertGreater(sum(self.sales[pid].values()), busiest_other, pid)
            self.assertEqual(frozenset(), self.demand.trend_days[pid], "long-sellers have no short trends")

    def test_long_tail(self) -> None:
        others = sorted(self.others(), key=lambda p: -self.demand.base[p])
        idle = [p for p in others if len(self.sales[p]) < len(self.dates)]
        self.assertGreater(len(idle), len(others) // 3, "most products should have days without a sale")
        top, bottom = sum(self.sales[others[0]].values()), sum(self.sales[others[-1]].values())
        self.assertGreater(top, 10 * max(1, bottom), (others[0], top, others[-1], bottom))

    def test_holidays_have_more_orders(self) -> None:
        demand = self.config.demand
        holiday = [n for d, n in self.orders_per_date.items() if demand.holiday_uplift(dt.date.fromisoformat(d)) > 1000]
        other = [n for d, n in self.orders_per_date.items() if demand.holiday_uplift(dt.date.fromisoformat(d)) == 1000]
        self.assertTrue(holiday and other, "the year has holiday and ordinary days")
        self.assertGreater(sum(holiday) / len(holiday), 1.25 * sum(other) / len(other))

    def test_yearly_swing(self) -> None:
        near = far = 0
        for pid in self.others():
            if self.demand.amplitude[pid] < 300:
                continue
            for d, n in self.sales[pid].items():
                doy = (dt.date.fromisoformat(d).timetuple().tm_yday - 1) % g.DAYS_PER_YEAR
                distance = min(abs(doy - self.demand.peak[pid]), g.DAYS_PER_YEAR - abs(doy - self.demand.peak[pid]))
                near += n if distance <= 30 else 0
                far += n if distance >= g.HALF_YEAR - 30 else 0
        self.assertGreater(near, 1.4 * far, (near, far))

    def test_short_trends(self) -> None:
        in_trend = in_trend_days = rest = rest_days = 0
        for pid in self.others():
            days = self.demand.trend_days[pid]
            for day, d in enumerate(self.dates, start=1):
                if day in days:
                    in_trend, in_trend_days = in_trend + self.sales[pid][d], in_trend_days + 1
                else:
                    rest, rest_days = rest + self.sales[pid][d], rest_days + 1
        self.assertGreater(in_trend_days, 20, "too few trends to judge")
        self.assertGreater(in_trend / in_trend_days, 2 * rest / rest_days)


class ProductLifecycle(unittest.TestCase):
    """120 simulated days with launches and discontinuation, in memory (README.md, "Demand")."""

    @classmethod
    def setUpClass(cls) -> None:
        data = tomllib.loads(SMALL.read_text())
        demand = {**DEMAND, "launch_per_mille": 100, "discontinue_per_mille": 10}
        data.update(start_date="2026-01-01", days=120, products=30, orders_per_day=60, initial_customers=50, demand=demand)
        cls.config = g.parse_config(data)
        sim = g.Simulation(cls.config)
        cls.listed: dict[str, int] = {}  # product -> day of its first row
        ordered_on: dict[str, int] = {}
        items: dict[str, tuple[str, str]] = {}
        for day in range(1, cls.config.days + 1):
            for e in sim.run_day(day):
                if e.table == "products":
                    cls.listed.setdefault(e.row["product_id"], day)
                elif e.table == "orders":
                    ordered = dt.date.fromisoformat(e.row["ordered_at"][:10])
                    ordered_on[e.row["order_id"]] = (ordered - cls.config.start_date).days + 1
                elif e.table == "order_items":
                    items[e.row["order_item_id"]] = (e.row["order_id"], e.row["product_id"])
        cls.sim = sim
        cls.demand = sim.demand
        cls.sale_days: dict[str, set[int]] = defaultdict(set)
        for order_id, product_id in items.values():
            if order_id in ordered_on:
                cls.sale_days[product_id].add(ordered_on[order_id])

    def launched(self) -> list[str]:
        return self.sim.product_ids[self.config.products :]

    def test_launched_products_sell_from_the_next_day(self) -> None:
        launched = self.launched()
        self.assertGreater(len(launched), 5, "too few launches to judge")
        self.assertTrue(any(self.sale_days[p] for p in launched), "some launched product sells")
        for pid in launched:
            day = self.listed[pid]
            self.assertGreater(day, 1, pid)
            self.assertEqual(day + 1, self.demand.sells_from[pid], pid)
            self.assertTrue(all(d > day for d in self.sale_days[pid]), pid)

    def test_discontinued_products_sell_no_more(self) -> None:
        discontinued = self.demand.discontinued
        self.assertGreater(len(discontinued), 5, "too few discontinued products to judge")
        self.assertTrue(any(self.sale_days[p] for p in discontinued), "some discontinued product sold before")
        for pid, day in discontinued.items():
            self.assertTrue(all(d < day for d in self.sale_days[pid]), pid)

    def test_long_sellers_and_fixture_product_stay_on_sale(self) -> None:
        for pid in (*self.demand.long_sellers, g.FIXTURE_PRODUCT):
            self.assertNotIn(pid, self.demand.discontinued, pid)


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
        for path in (SMALL, SMALL_CDC, DEFAULT):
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

    def cdc(self, **changes: Any) -> dict[str, Any]:
        data = tomllib.loads(SMALL_CDC.read_text())
        data["cdc"].update(changes)
        return data

    def test_cdc_is_optional_and_hash_neutral(self) -> None:
        plain = g.load_config(SMALL)
        self.assertIsNone(plain.cdc)
        self.assertNotIn("cdc", plain.canonical())
        with_cdc = g.load_config(SMALL_CDC)
        self.assertIsNotNone(with_cdc.cdc)
        self.assertNotEqual(plain.sha256(), with_cdc.sha256())
        # small.toml's hash is in its manifests, so test_golden_checksums also
        # fails if adding the option had changed the hash of a configuration without it.

    def test_cdc_rules(self) -> None:
        self.assertRejected({**self.base(), "cdc": 1}, "must be a table")
        self.assertRejected(self.cdc(extra=1), "unknown key")
        data = self.cdc()
        del data["cdc"]["reinsert_day"]
        self.assertRejected(data, "missing key: reinsert_day")
        self.assertRejected(self.cdc(customer_delete_per_mille=1001), "between")
        self.assertRejected(self.cdc(late_delete_per_mille=True), "integer")
        self.assertRejected(self.cdc(reinsert_delete_day=1), "between")
        self.assertRejected(self.cdc(same_second_day=10), "not be later than days")
        self.assertRejected(self.cdc(reinsert_day=3), "later than cdc.reinsert_delete_day")
        self.assertRejected(self.cdc(reinsert_day=2, reinsert_delete_day=2), "between|later than")
        self.assertRejected(self.cdc(late_delete_day=8), "at most days - 2")
        g.parse_config(self.cdc(late_delete_day=7))

    def demand(self, **changes: Any) -> dict[str, Any]:
        return {**self.base(), "demand": {**DEMAND, **changes}}

    def test_demand_is_optional_and_hash_neutral(self) -> None:
        self.assertIsNone(g.load_config(SMALL).demand)
        self.assertNotIn("demand", g.load_config(SMALL).canonical())
        with_demand = g.parse_config(self.demand())
        self.assertEqual(["year_end", "golden_week"], [h.name for h in with_demand.demand.holidays])
        self.assertNotEqual(g.load_config(SMALL).sha256(), with_demand.sha256())
        holidays = [{**DEMAND["holidays"][0], "uplift_per_mille": 1600}]
        self.assertNotEqual(with_demand.sha256(), g.parse_config(self.demand(holidays=holidays)).sha256())

    def test_demand_rules(self) -> None:
        self.assertRejected({**self.base(), "demand": 1}, "must be a table")
        self.assertRejected(self.demand(extra=1), "unknown key")
        self.assertRejected(self.demand(long_sellers=0), "between")
        self.assertRejected(self.demand(long_sellers=8), "fewer than products")
        self.assertRejected(self.demand(popularity_decay_per_mille=1001), "between")
        self.assertRejected(self.demand(spike_days=True), "integer")
        holiday = DEMAND["holidays"][0]
        self.assertRejected(self.demand(holidays=holiday), "at most")
        self.assertRejected(self.demand(holidays=[1]), "must be a table")
        self.assertRejected(self.demand(holidays=[{**holiday, "extra": 1}]), "unknown key")
        self.assertRejected(self.demand(holidays=[{k: v for k, v in holiday.items() if k != "end"}]), "missing key: end")
        self.assertRejected(self.demand(holidays=[{**holiday, "name": "Year End"}]), "lower-case")
        self.assertRejected(self.demand(holidays=[holiday, holiday]), "used twice")
        self.assertRejected(self.demand(holidays=[{**holiday, "start": "02-30"}]), "not a valid month and day")
        self.assertRejected(self.demand(holidays=[{**holiday, "start": "2-03"}]), "month and day")
        self.assertRejected(self.demand(holidays=[{**holiday, "uplift_per_mille": 999}]), "between 1000 and 5000")
        g.parse_config(self.demand(holidays=[{**holiday, "start": "02-29", "end": "02-29"}]))
        g.parse_config(self.demand(holidays=[]))

    def test_holiday_periods(self) -> None:
        across = g.Holiday("year_end", (12, 20), (1, 3), 1500)
        within = g.Holiday("golden_week", (4, 29), (5, 5), 1300)
        demand = g.DemandConfig(**{f.name: DEMAND[f.name] for f in g.DEMAND_FIELDS}, holidays=(across, within))
        for day, uplift in (
            ("2025-12-19", 1000),
            ("2025-12-20", 1500),
            ("2026-01-03", 1500),
            ("2026-01-04", 1000),
            ("2026-04-28", 1000),
            ("2026-04-29", 1300),
            ("2026-05-05", 1300),
            ("2026-05-06", 1000),
        ):
            self.assertEqual(uplift, demand.holiday_uplift(dt.date.fromisoformat(day)), day)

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
        for table, fields in (("fixtures", g.FIXTURE_FIELDS), ("cdc", g.CDC_FIELDS), ("demand", g.DEMAND_FIELDS)):
            for f in fields:
                nested = props[table]["properties"][f.name]
                self.assertEqual((f.minimum, f.maximum), (nested["minimum"], nested["maximum"]), f.name)
        self.assertEqual(set(props), {f.name for f in g.TOP_FIELDS} | {"fixtures", "cdc", "demand"})
        self.assertNotIn("demand", schema["required"])
        self.assertNotIn("holidays", props["demand"]["required"])
        self.assertFalse(schema["additionalProperties"])
        self.assertNotIn("cdc", schema["required"])
        self.assertFalse(props["cdc"]["additionalProperties"])
        self.assertEqual([f.name for f in g.CDC_FIELDS], props["cdc"]["required"])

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

    def test_weighted_distinct(self) -> None:
        items = ["a", "b", "c", "d"]
        cumulative = [1, 4, 5, 15]  # weights 1, 3, 1, 10
        rng = g.Rng(42)
        counts: Counter[str] = Counter()
        for _ in range(6000):
            pick = rng.weighted_distinct(items, cumulative, 2)
            self.assertEqual(2, len(set(pick)))
            counts.update(pick[:1])
        self.assertTrue(3.0 < counts["d"] / counts["b"] < 3.7, counts)  # 10 : 3 for the first pick
        self.assertEqual(sorted(items), sorted(g.Rng(1).weighted_distinct(items, cumulative, 9)))
        self.assertEqual(g.Rng(7).weighted_distinct(items, cumulative, 3), g.Rng(7).weighted_distinct(items, cumulative, 3))

    def test_money(self) -> None:
        self.assertEqual("0.05", g.money(5))
        self.assertEqual("-12.30", g.money(-1230))
        self.assertEqual(-1230, g.to_cents("-12.30"))


if __name__ == "__main__":
    unittest.main()
