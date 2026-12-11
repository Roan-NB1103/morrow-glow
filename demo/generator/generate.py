#!/usr/bin/env python3
"""Deterministic synthetic retail data for the demo (GRAND_DESIGN.md §5, D005).

The generator simulates a small retail business day by day and writes one
batch per day, as a source system's daily extract would arrive:

    <out>/SYNTHETIC-DATA.txt                 label and data license
    <out>/<table>/<YYYY-MM-DD>.jsonl         rows of one table in one batch
    <out>/_manifests/<YYYY-MM-DD>.json       files, SHA-256, row counts and
                                             the ground truth through that batch

Tables: stores, products, customers, orders, order_items, payments, returns.
Every value is synthetic: names are made of syllables, e-mail addresses use
the reserved domain example.com, and no third-party dataset is used.

The batches contain the cases the pipeline must handle (README.md):
updates and corrections, a fixed SCD Type 2 change, a fixed price change,
late-arriving orders and exact duplicate rows. Each manifest records the
ground truth through its batch, so that later stages can be checked against
an independent result.

Determinism: the same configuration gives byte-identical files on every
platform and supported Python version. The generator uses its own random
number generator (SplitMix64, seeded per entity through SHA-256), integer
arithmetic only, and no clock or environment input.

Commands:
  generate --config FILE --out DIR [--through-day N]
            Write the batches up to day N (default: all). Batches that
            already exist must be byte-identical (they are verified, not
            rewritten); a difference stops the run before anything is
            written. Missing files are written atomically, the manifest last.
  verify --out DIR
            Check every manifest against its files (SHA-256, row counts)
            and refuse data files that no manifest lists.
  check-config --config FILE
            Validate a configuration file.
  schema    Print the JSON Schema of the configuration file.

Exit codes: 0 ok, 1 a problem (invalid configuration, conflict, failed
verification), 2 could not run (for example an unreadable file).
Standard library only; Python 3.11+ (tomllib).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys
import tempfile
import tomllib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Bump when the output for an unchanged configuration changes.
GENERATOR_NAME = "morrow-glow synthetic retail generator"
GENERATOR_VERSION = 1
CONFIG_SCHEMA_VERSION = 1
# D005 data license, confirmed by the founder on 2026-12-11; see DATA-LICENSE.md.
DATA_LICENSE = "CC0-1.0"
DATA_LICENSE_URL = "https://creativecommons.org/publicdomain/zero/1.0/"

TABLES = ("stores", "products", "customers", "orders", "order_items", "payments", "returns")
PRIMARY_KEYS = {
    "stores": "store_id",
    "products": "product_id",
    "customers": "customer_id",
    "orders": "order_id",
    "order_items": "order_item_id",
    "payments": "payment_id",
    "returns": "return_id",
}
# Tables whose rows may be emitted twice in one batch (exact duplicates).
DUPLICATED_TABLES = ("orders", "order_items", "payments")
MANIFEST_DIR = "_manifests"
LABEL_FILE = "SYNTHETIC-DATA.txt"
CURRENCY = "USD"
SECONDS_PER_DAY = 86_400

# Fixed fixture entities (README.md, "Fixtures").
SCD2_CUSTOMER = "C000001"
SCD2_OLD_SEGMENT = "standard"
SCD2_NEW_SEGMENT = "gold"
SCD2_CHANGE_SECOND = 12 * 3600
PRICE_PRODUCT = "P0001"
PRICE_CHANGE_SECOND = 6 * 3600
FIXTURE_PRODUCT = "P0002"
FIXTURE_STORE = "S01"


class GeneratorError(Exception):
    """A problem the user can fix: invalid configuration, conflict, failed check."""


# --------------------------------------------------------------------------------------
# Random numbers
# --------------------------------------------------------------------------------------

MASK64 = (1 << 64) - 1


class Rng:
    """SplitMix64 (Steele, Lea and Flood, 2014) with unbiased integer helpers.

    Implemented here, not taken from the `random` module, whose algorithms
    other than random() may change between Python versions.
    """

    __slots__ = ("_state",)

    def __init__(self, seed: int) -> None:
        self._state = seed & MASK64

    def next_u64(self) -> int:
        self._state = (self._state + 0x9E3779B97F4A7C15) & MASK64
        z = self._state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
        return z ^ (z >> 31)

    def below(self, n: int) -> int:
        """Uniform integer in [0, n), by rejection sampling."""
        if n <= 0:
            raise ValueError("n must be positive")
        limit = (1 << 64) - ((1 << 64) % n)
        while True:
            x = self.next_u64()
            if x < limit:
                return x % n

    def between(self, low: int, high: int) -> int:
        """Uniform integer in [low, high]."""
        return low + self.below(high - low + 1)

    def per_mille(self, rate: int) -> bool:
        """True with probability rate / 1000."""
        return self.below(1000) < rate

    def choice(self, items: Sequence[Any]) -> Any:
        return items[self.below(len(items))]

    def weighted(self, items: Sequence[Any], weights: Sequence[int]) -> Any:
        total = sum(weights)
        x = self.below(total)
        for item, weight in zip(items, weights, strict=True):
            if x < weight:
                return item
            x -= weight
        raise AssertionError("unreachable")

    def sample(self, items: Sequence[Any], k: int) -> list[Any]:
        """k distinct items, in a deterministic order (partial Fisher-Yates)."""
        pool = list(items)
        k = min(k, len(pool))
        for i in range(k):
            j = i + self.below(len(pool) - i)
            pool[i], pool[j] = pool[j], pool[i]
        return pool[:k]


def stream(seed: int, *labels: object) -> Rng:
    """An independent random stream for one entity or decision.

    Deriving a stream per entity keeps a change in one table from shifting
    the values of another.
    """
    text = "|".join([str(seed), *(str(label) for label in labels)])
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return Rng(int.from_bytes(digest[:8], "big"))


# --------------------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Field:
    name: str
    kind: str  # "int" or "date"
    description: str
    minimum: int = 0
    maximum: int = 0


TOP_FIELDS = (
    Field("schema_version", "int", "Version of this configuration format.", 1, 1),
    Field("seed", "int", "Seed of all random choices.", 0, (1 << 63) - 1),
    Field("start_date", "date", "Date of the first daily batch (YYYY-MM-DD)."),
    Field("days", "int", "Number of daily batches.", 3, 366),
    Field("stores", "int", "Number of stores; store S01 is the online store.", 1, 50),
    Field("products", "int", "Number of products.", 2, 5_000),
    Field("initial_customers", "int", "Customers that exist before the first day.", 1, 200_000),
    Field("new_customers_per_day", "int", "Customers who sign up each day.", 0, 10_000),
    Field("orders_per_day", "int", "Average orders per day (varies by weekday).", 1, 5_000),
    Field("max_items_per_order", "int", "Maximum order lines in one order.", 1, 10),
    Field("customer_changes_per_day", "int", "Customers whose segment or city changes each day.", 0, 10_000),
    Field("late_arrival_per_mille", "int", "Orders that reach a later batch than the day they were placed, per 1000.", 0, 1000),
    Field("duplicate_per_mille", "int", "Rows of orders, order_items and payments emitted twice in a batch, per 1000.", 0, 1000),
    Field("cancellation_per_mille", "int", "Orders cancelled the day after they were placed, per 1000.", 0, 1000),
    Field("return_per_mille", "int", "Delivered orders with one returned line, per 1000.", 0, 1000),
)
FIXTURE_FIELDS = (
    Field(
        "scd2_change_day",
        "int",
        f"Day on which customer {SCD2_CUSTOMER} changes segment from {SCD2_OLD_SEGMENT!r} to {SCD2_NEW_SEGMENT!r}; "
        "at most `days`.",
        2,
        366,
    ),
    Field("price_change_day", "int", f"Day on which the price of product {PRICE_PRODUCT} rises by 10 %; at most `days`.", 1, 366),
)


@dataclass(frozen=True)
class Config:
    schema_version: int
    seed: int
    start_date: dt.date
    days: int
    stores: int
    products: int
    initial_customers: int
    new_customers_per_day: int
    orders_per_day: int
    max_items_per_order: int
    customer_changes_per_day: int
    late_arrival_per_mille: int
    duplicate_per_mille: int
    cancellation_per_mille: int
    return_per_mille: int
    scd2_change_day: int
    price_change_day: int

    def canonical(self) -> dict[str, Any]:
        """The configuration as written, in a stable form (for its hash)."""
        top = {f.name: getattr(self, f.name) for f in TOP_FIELDS}
        top["start_date"] = self.start_date.isoformat()
        top["fixtures"] = {f.name: getattr(self, f.name) for f in FIXTURE_FIELDS}
        return top

    def sha256(self) -> str:
        text = json.dumps(self.canonical(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def date_of(self, day: int) -> dt.date:
        return self.start_date + dt.timedelta(days=day - 1)


def _check_fields(table: dict[str, Any], fields: Sequence[Field], where: str) -> dict[str, Any]:
    known = {f.name for f in fields}
    unknown = sorted(set(table) - known)
    if unknown:
        raise GeneratorError(f"{where}: unknown key(s): {', '.join(unknown)}")
    values: dict[str, Any] = {}
    for f in fields:
        if f.name not in table:
            raise GeneratorError(f"{where}: missing key: {f.name}")
        value = table[f.name]
        if f.kind == "int":
            # bool is a subclass of int in Python; TOML true/false is not a number.
            if isinstance(value, bool) or not isinstance(value, int):
                raise GeneratorError(f"{where}.{f.name}: must be an integer")
            if not f.minimum <= value <= f.maximum:
                raise GeneratorError(f"{where}.{f.name}: must be between {f.minimum} and {f.maximum}, got {value}")
            values[f.name] = value
        elif f.kind == "date":
            # A quoted string, so that the JSON Schema and the GUI form see one type.
            if not isinstance(value, str):
                raise GeneratorError(f"{where}.{f.name}: must be a quoted date string YYYY-MM-DD")
            try:
                parsed = dt.date.fromisoformat(value)
            except ValueError:
                raise GeneratorError(f"{where}.{f.name}: not a valid date: {value!r}") from None
            if parsed.isoformat() != value:
                raise GeneratorError(f"{where}.{f.name}: write the date as YYYY-MM-DD")
            values[f.name] = parsed
        else:  # pragma: no cover - programming error
            raise AssertionError(f.kind)
    return values


def parse_config(data: dict[str, Any]) -> Config:
    """Validate a parsed TOML document. Unknown keys are errors."""
    top_table = {k: v for k, v in data.items() if k != "fixtures"}
    fixtures = data.get("fixtures")
    if not isinstance(fixtures, dict):
        raise GeneratorError("config: missing table [fixtures]")
    values = _check_fields(top_table, TOP_FIELDS, "config")
    values.update(_check_fields(fixtures, FIXTURE_FIELDS, "fixtures"))
    for name in ("scd2_change_day", "price_change_day"):
        if values[name] > values["days"]:
            raise GeneratorError(f"fixtures.{name}: must not be later than days ({values['days']})")
    try:
        values["start_date"] + dt.timedelta(days=values["days"] + 5)
    except OverflowError:
        raise GeneratorError("config: start_date is too late for the number of days") from None
    return Config(**values)


def load_config(path: Path) -> Config:
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise GeneratorError(f"{path}: invalid TOML: {exc}") from None
    return parse_config(data)


def json_schema() -> dict[str, Any]:
    """JSON Schema (2020-12) of the configuration, built from the same field list."""

    def prop(f: Field) -> dict[str, Any]:
        if f.kind == "int":
            return {"type": "integer", "minimum": f.minimum, "maximum": f.maximum, "description": f.description}
        return {
            "type": "string",
            "format": "date",
            "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$",
            "description": f.description,
        }

    properties: dict[str, Any] = {f.name: prop(f) for f in TOP_FIELDS}
    properties["schema_version"]["const"] = CONFIG_SCHEMA_VERSION
    properties["fixtures"] = {
        "type": "object",
        "description": "Fixed cases that tests downstream rely on.",
        "additionalProperties": False,
        "required": [f.name for f in FIXTURE_FIELDS],
        "properties": {f.name: prop(f) for f in FIXTURE_FIELDS},
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Synthetic retail data generator configuration",
        "description": (
            "Configuration of demo/generator/generate.py. The generator also checks that "
            "fixture days are not later than `days`, which this schema does not express."
        ),
        "type": "object",
        "additionalProperties": False,
        "required": [f.name for f in TOP_FIELDS] + ["fixtures"],
        "properties": properties,
    }


# --------------------------------------------------------------------------------------
# Value helpers
# --------------------------------------------------------------------------------------

SYLLABLES = ("ka", "lo", "mi", "ra", "ten", "so", "vi", "du", "ne", "ar", "el", "or", "quin", "ze", "ba", "fy", "ul", "po")
CITY_SUFFIXES = ("ford", "vale", "port", "ton", "mere", "wick")
TIMEZONES = ("Asia/Tokyo", "Europe/London", "America/New_York", "America/Los_Angeles", "Australia/Sydney")
SEGMENTS = ("standard", "plus", "gold")
SEGMENT_WEIGHTS = (70, 20, 10)
CATEGORIES = {
    "kitchen": ("Mug", "Bowl", "Kettle", "Board"),
    "home": ("Lamp", "Cushion", "Throw", "Vase"),
    "outdoor": ("Lantern", "Flask", "Chair", "Tarp"),
    "stationery": ("Notebook", "Pen", "Planner", "Folder"),
}
ADJECTIVES = ("Amber", "Birch", "Cobalt", "Dune", "Ember", "Fern", "Granite", "Harbor", "Ivory", "Juniper", "Kelp", "Linen")
METHODS = ("card", "wallet")
METHOD_WEIGHTS = (70, 30)
RETURN_REASONS = ("damaged", "wrong_size", "not_as_described", "changed_mind")
WEEKDAY_PERCENT = (90, 95, 100, 105, 115, 130, 120)  # Monday .. Sunday
GIFT_CARD_CENTS = 2_000


def word(rng: Rng, syllables: int) -> str:
    return "".join(rng.choice(SYLLABLES) for _ in range(syllables)).capitalize()


def money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}{cents // 100}.{cents % 100:02d}"


def timestamp(day_date: dt.date, second: int) -> str:
    """UTC timestamp `second` seconds after the start of `day_date`."""
    moment = dt.datetime(day_date.year, day_date.month, day_date.day) + dt.timedelta(seconds=second)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------------------
# Simulation
# --------------------------------------------------------------------------------------


@dataclass
class Customer:
    customer_id: str
    first_name: str
    last_name: str
    email: str
    segment: str
    city: str
    signup_date: str
    created_at: str
    updated_at: str

    def row(self) -> dict[str, Any]:
        return {
            "customer_id": self.customer_id,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "email": self.email,
            "segment": self.segment,
            "city": self.city,
            "signup_date": self.signup_date,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass
class Product:
    product_id: str
    product_name: str
    category: str
    price_cents: int
    updated_at: str

    def row(self) -> dict[str, Any]:
        return {
            "product_id": self.product_id,
            "product_name": self.product_name,
            "category": self.category,
            "unit_price": money(self.price_cents),
            "currency": CURRENCY,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class Emission:
    """A row that becomes visible in the batch of `day`."""

    day: int
    table: str
    row: dict[str, Any]


class Simulation:
    """Day-by-day simulation. Batch j depends only on days 1..j."""

    def __init__(self, config: Config) -> None:
        self.c = config
        self.seed = config.seed
        self.pending: dict[int, list[Emission]] = {}
        self.customers: dict[str, Customer] = {}
        self.customer_ids: list[str] = []
        self.products: dict[str, Product] = {}
        self.product_ids: list[str] = []
        self.base_prices: dict[str, int] = {}
        self.store_ids: list[str] = []
        self.store_weights: list[int] = []
        self.cities: list[str] = []
        self.order_seq = 0
        self.payment_seq = 0
        self.return_seq = 0
        # Ground-truth facts decided by the simulation (the rest is counted from rows).
        self.order_meta: dict[str, dict[str, Any]] = {}
        self.fixtures: dict[str, dict[str, Any]] = {}

    # -- scheduling ---------------------------------------------------------------

    def emit(self, day: int, table: str, row: dict[str, Any]) -> None:
        if day <= self.c.days:
            self.pending.setdefault(day, []).append(Emission(day, table, row))

    # -- reference data -----------------------------------------------------------

    def _setup(self) -> None:
        c = self.c
        first = c.date_of(1)
        rng = stream(self.seed, "cities")
        names: list[str] = []
        while len(names) < 12:
            name = word(rng, 2) + rng.choice(CITY_SUFFIXES)
            if name not in names:
                names.append(name)
        self.cities = names

        for n in range(1, c.stores + 1):
            store_id = f"S{n:02d}"
            rng = stream(self.seed, "store", store_id)
            online = n == 1
            opened = first - dt.timedelta(days=rng.between(400, 2000))
            self.store_ids.append(store_id)
            self.store_weights.append(40 if online else 60)
            self.emit(
                1,
                "stores",
                {
                    "store_id": store_id,
                    "store_name": "Online store" if online else f"{rng.choice(self.cities)} store",
                    "store_type": "online" if online else "physical",
                    "timezone": "UTC" if online else TIMEZONES[(n - 2) % len(TIMEZONES)],
                    "opened_on": opened.isoformat(),
                    "updated_at": timestamp(opened, 9 * 3600),
                },
            )

        categories = sorted(CATEGORIES)
        for n in range(1, c.products + 1):
            product_id = f"P{n:04d}"
            rng = stream(self.seed, "product", product_id)
            category = rng.choice(categories)
            created = first - dt.timedelta(days=rng.between(30, 900))
            product = Product(
                product_id=product_id,
                product_name=f"{rng.choice(ADJECTIVES)} {rng.choice(CATEGORIES[category])}",
                category=category,
                price_cents=rng.between(3, 120) * 100 - 1,
                updated_at=timestamp(created, rng.below(SECONDS_PER_DAY)),
            )
            self.products[product_id] = product
            self.product_ids.append(product_id)
            self.base_prices[product_id] = product.price_cents
            self.emit(1, "products", product.row())

        for n in range(1, c.initial_customers + 1):
            created = first - dt.timedelta(days=rng_days(self.seed, n))
            self._new_customer(n, created, 1)

    def _new_customer(self, n: int, created_on: dt.date, emit_day: int) -> None:
        customer_id = f"C{n:06d}"
        rng = stream(self.seed, "customer", customer_id)
        first_name = word(rng, 2)
        last_name = word(rng, 3)
        segment = rng.weighted(SEGMENTS, SEGMENT_WEIGHTS)
        if customer_id == SCD2_CUSTOMER:
            segment = SCD2_OLD_SEGMENT
        created_at = timestamp(created_on, rng.below(SECONDS_PER_DAY))
        customer = Customer(
            customer_id=customer_id,
            first_name=first_name,
            last_name=last_name,
            email=f"{first_name}.{last_name}.{n}@example.com".lower(),
            segment=segment,
            city=rng.choice(self.cities),
            signup_date=created_on.isoformat(),
            created_at=created_at,
            updated_at=created_at,
        )
        self.customers[customer_id] = customer
        self.customer_ids.append(customer_id)
        self.emit(emit_day, "customers", customer.row())

    def price_at(self, product_id: str, day: int, second: int) -> int:
        """Unit price in cents at a moment of the simulation."""
        base = self.base_prices[product_id]
        if product_id == PRICE_PRODUCT and (day, second) >= (self.c.price_change_day, PRICE_CHANGE_SECOND):
            return base * 110 // 100
        return base

    # -- one day ------------------------------------------------------------------

    def run_day(self, day: int) -> list[Emission]:
        c = self.c
        if day == 1:
            self._setup()
        date = c.date_of(day)
        rng = stream(self.seed, "day", day)

        # Customers who exist at the start of the day can order today.
        orderable = list(self.customer_ids)

        # New customers sign up during the day.
        next_n = len(self.customer_ids) + 1
        for i in range(c.new_customers_per_day):
            self._new_customer(next_n + i, date, day)

        # Segment and city changes (never the SCD2 fixture customer).
        candidates = [cid for cid in orderable if cid != SCD2_CUSTOMER]
        for cid in rng.sample(candidates, c.customer_changes_per_day):
            customer = self.customers[cid]
            crng = stream(self.seed, "change", day, cid)
            if crng.per_mille(500):
                customer.segment = crng.choice([s for s in SEGMENTS if s != customer.segment])
            else:
                customer.city = crng.choice([x for x in self.cities if x != customer.city])
            customer.updated_at = timestamp(date, crng.below(SECONDS_PER_DAY))
            self.emit(day, "customers", customer.row())

        # Fixed SCD2 change.
        if day == c.scd2_change_day:
            customer = self.customers[SCD2_CUSTOMER]
            customer.segment = SCD2_NEW_SEGMENT
            customer.updated_at = timestamp(date, SCD2_CHANGE_SECOND)
            self.emit(day, "customers", customer.row())
            self.fixtures["scd2"] = {
                "customer_id": SCD2_CUSTOMER,
                "old_segment": SCD2_OLD_SEGMENT,
                "new_segment": SCD2_NEW_SEGMENT,
                "changed_at": customer.updated_at,
                "batch_date": date.isoformat(),
            }

        # Fixed price change.
        if day == c.price_change_day:
            product = self.products[PRICE_PRODUCT]
            old = self.base_prices[PRICE_PRODUCT]
            product.price_cents = self.price_at(PRICE_PRODUCT, day, PRICE_CHANGE_SECOND)
            product.updated_at = timestamp(date, PRICE_CHANGE_SECOND)
            self.emit(day, "products", product.row())
            self.fixtures["price_change"] = {
                "product_id": PRICE_PRODUCT,
                "old_unit_price": money(old),
                "new_unit_price": money(product.price_cents),
                "changed_at": product.updated_at,
                "batch_date": date.isoformat(),
            }

        # Orders of the day, in time order.
        percent = WEEKDAY_PERCENT[date.weekday()] + rng.between(-10, 10)
        count = max(1, c.orders_per_day * percent // 100)
        seconds = sorted(rng.below(SECONDS_PER_DAY) for _ in range(count))
        for second in seconds:
            self._order(day, second, rng.choice(orderable), fixture=None)

        # Fixed orders of the SCD2 customer: one before the change, one after.
        if day == c.scd2_change_day - 1:
            self._order(day, 15 * 3600, SCD2_CUSTOMER, fixture="scd2_before")
        if day == c.scd2_change_day:
            self._order(day, 18 * 3600, SCD2_CUSTOMER, fixture="scd2_after")

        return self.pending.pop(day, [])

    def _order(self, day: int, second: int, customer_id: str, fixture: str | None) -> None:
        c = self.c
        self.order_seq += 1
        order_id = f"O{self.order_seq:08d}"
        rng = stream(self.seed, "order", order_id)
        date = c.date_of(day)
        ordered_at = timestamp(date, second)

        if fixture:
            store_id = FIXTURE_STORE
            lines = [(FIXTURE_PRODUCT, 1)]
            late_by = 0
            cancelled = False
        else:
            store_id = rng.weighted(self.store_ids, self.store_weights)
            n_items = rng.weighted(
                list(range(1, c.max_items_per_order + 1)),
                [c.max_items_per_order - k + 1 for k in range(1, c.max_items_per_order + 1)],
            )
            products = rng.sample(self.product_ids, n_items)
            lines = [(pid, rng.weighted((1, 2, 3), (70, 22, 8))) for pid in products]
            late_by = rng.between(1, 3) if rng.per_mille(c.late_arrival_per_mille) else 0
            cancelled = rng.per_mille(c.cancellation_per_mille)

        items = []
        total = 0
        for line_number, (product_id, quantity) in enumerate(lines, start=1):
            unit = self.price_at(product_id, day, second)
            amount = unit * quantity
            total += amount
            items.append(
                {
                    "order_item_id": f"{order_id}-{line_number}",
                    "order_id": order_id,
                    "line_number": line_number,
                    "product_id": product_id,
                    "quantity": quantity,
                    "unit_price": money(unit),
                    "line_amount": money(amount),
                    "updated_at": ordered_at,
                }
            )

        def order_row(status: str, updated_at: str) -> dict[str, Any]:
            return {
                "order_id": order_id,
                "customer_id": customer_id,
                "store_id": store_id,
                "ordered_at": ordered_at,
                "status": status,
                "order_total": money(total),
                "currency": CURRENCY,
                "updated_at": updated_at,
            }

        arrival = day + late_by

        # A late order's first rows, and any later rows due before it arrives,
        # reach the batch of its arrival day.
        def at(d: int) -> int:
            return max(d, arrival)

        self.emit(at(day), "orders", order_row("placed", ordered_at))
        for item in items:
            self.emit(at(day), "order_items", item)

        # Payment at checkout: one method, or a gift card plus a card.
        payments: list[tuple[str, int]] = []
        if not fixture and rng.per_mille(80):
            gift = min(total, GIFT_CARD_CENTS)
            payments.append(("gift_card", gift))
            if total > gift:
                payments.append(("card", total - gift))
        else:
            payments.append((rng.weighted(METHODS, METHOD_WEIGHTS) if not fixture else "card", total))
        for method, cents in payments:
            self._payment(at(day), order_id, "payment", method, cents, ordered_at)

        self.order_meta[order_id] = {"ordered_day": day, "arrival_day": arrival, "fixture": fixture}
        if fixture:
            self.fixtures.setdefault("scd2_orders", {})[fixture] = order_id

        # Lifecycle: shipped or cancelled the next day, delivered two days after shipping.
        next_date = c.date_of(day + 1)
        update_at = timestamp(next_date, rng.below(SECONDS_PER_DAY))
        if cancelled:
            self.emit(at(day + 1), "orders", order_row("cancelled", update_at))
            for method, cents in payments:
                self._payment(at(day + 1), order_id, "refund", method, cents, update_at)
            return
        self.emit(at(day + 1), "orders", order_row("shipped", update_at))
        delivered_at = timestamp(c.date_of(day + 3), rng.below(SECONDS_PER_DAY))
        self.emit(at(day + 3), "orders", order_row("delivered", delivered_at))

        if not fixture and rng.per_mille(c.return_per_mille):
            item = rng.choice(items)
            quantity = rng.between(1, item["quantity"])
            refund = self.price_at(item["product_id"], day, second) * quantity
            returned_at = timestamp(c.date_of(day + 5), rng.below(SECONDS_PER_DAY))
            self.return_seq += 1
            self.emit(
                at(day + 5),
                "returns",
                {
                    "return_id": f"R{self.return_seq:08d}",
                    "order_item_id": item["order_item_id"],
                    "order_id": order_id,
                    "quantity": quantity,
                    "reason": rng.choice(RETURN_REASONS),
                    "refund_amount": money(refund),
                    "returned_at": returned_at,
                    "updated_at": returned_at,
                },
            )
            self._payment(at(day + 5), order_id, "refund", payments[-1][0], refund, returned_at)

    def _payment(self, day: int, order_id: str, kind: str, method: str, cents: int, at: str) -> None:
        self.payment_seq += 1
        self.emit(
            day,
            "payments",
            {
                "payment_id": f"Y{self.payment_seq:08d}",
                "order_id": order_id,
                "payment_type": kind,
                "method": method,
                "amount": money(cents),
                "currency": CURRENCY,
                "paid_at": at,
                "updated_at": at,
            },
        )


def rng_days(seed: int, n: int) -> int:
    """Days before the first batch on which initial customer n signed up."""
    return stream(seed, "signup", n).between(1, 730)


# --------------------------------------------------------------------------------------
# Batches and ground truth
# --------------------------------------------------------------------------------------


def dumps_row(row: dict[str, Any]) -> str:
    return json.dumps(row, ensure_ascii=False, separators=(",", ":"))


def to_cents(text: str) -> int:
    negative = text.startswith("-")
    whole, _, frac = text.lstrip("-").partition(".")
    cents = int(whole) * 100 + int(frac)
    return -cents if negative else cents


class Truth:
    """Cumulative ground truth, counted from the rows a loader receives."""

    def __init__(self) -> None:
        self.rows = {t: 0 for t in TABLES}
        self.duplicates = {t: 0 for t in TABLES}
        self.keys: dict[str, set[str]] = {t: set() for t in TABLES}
        self.order_latest: dict[str, tuple[str, str]] = {}
        self.late_orders: set[str] = set()
        self.payments_cents = 0
        self.refunds_cents = 0

    def add(self, table: str, row: dict[str, Any], duplicate: bool) -> None:
        self.rows[table] += 1
        if duplicate:
            self.duplicates[table] += 1
            return
        self.keys[table].add(row[PRIMARY_KEYS[table]])
        if table == "orders":
            latest = self.order_latest.get(row["order_id"])
            if latest is None or row["updated_at"] > latest[0]:
                self.order_latest[row["order_id"]] = (row["updated_at"], row["status"])
        elif table == "payments":
            if row["payment_type"] == "payment":
                self.payments_cents += to_cents(row["amount"])
            else:
                self.refunds_cents += to_cents(row["amount"])

    def summary(self, fixtures: dict[str, Any]) -> dict[str, Any]:
        statuses: dict[str, int] = {}
        for _, status in self.order_latest.values():
            statuses[status] = statuses.get(status, 0) + 1
        return {
            "tables": {
                t: {
                    "rows": self.rows[t],
                    "duplicate_rows": self.duplicates[t],
                    # Every emitted row differs from the others except the injected duplicates.
                    "distinct_rows": self.rows[t] - self.duplicates[t],
                    "distinct_keys": len(self.keys[t]),
                }
                for t in TABLES
            },
            "orders": {
                "late_arrivals": len(self.late_orders),
                "latest_status": dict(sorted(statuses.items())),
            },
            "payments": {
                "payments_total": money(self.payments_cents),
                "refunds_total": money(self.refunds_cents),
                "net_total": money(self.payments_cents - self.refunds_cents),
            },
            "fixtures": fixtures,
        }


@dataclass
class Batch:
    day: int
    date: dt.date
    files: dict[str, bytes]  # relative path -> content
    manifest: bytes


def _row_sort_key(row: dict[str, Any], table: str) -> tuple[str, str]:
    return (row["updated_at"], row[PRIMARY_KEYS[table]])


def build_batches(config: Config, through: int | None = None) -> Iterable[Batch]:
    """Yield the batches of days 1..through, each with its files and manifest."""
    last = config.days if through is None else through
    sim = Simulation(config)
    truth = Truth()
    for day in range(1, last + 1):
        date = config.date_of(day)
        emissions = sim.run_day(day)
        by_table: dict[str, list[dict[str, Any]]] = {t: [] for t in TABLES}
        for e in emissions:
            by_table[e.table].append(e.row)
        files: dict[str, bytes] = {}
        entries = []
        for table in TABLES:
            rows = sorted(by_table[table], key=lambda r: _row_sort_key(r, table))
            if not rows:
                continue
            dup_rng = stream(config.seed, "duplicates", day, table)
            lines: list[str] = []
            for row in rows:
                line = dumps_row(row)
                lines.append(line)
                truth.add(table, row, duplicate=False)
                if table == "orders" and row["status"] == "placed":
                    meta = sim.order_meta[row["order_id"]]
                    if meta["arrival_day"] > meta["ordered_day"]:
                        truth.late_orders.add(row["order_id"])
                if table in DUPLICATED_TABLES and dup_rng.per_mille(config.duplicate_per_mille):
                    lines.append(line)
                    truth.add(table, row, duplicate=True)
            content = ("\n".join(lines) + "\n").encode("utf-8")
            path = f"{table}/{date.isoformat()}.jsonl"
            files[path] = content
            entries.append(
                {
                    "table": table,
                    "path": path,
                    "rows": len(lines),
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
            )
        fixtures: dict[str, Any] = {}
        for name in ("scd2", "price_change"):
            if name in sim.fixtures:
                fixtures[name] = dict(sim.fixtures[name])
        if "scd2" in fixtures:
            fixtures["scd2"]["orders"] = dict(sorted(sim.fixtures.get("scd2_orders", {}).items()))
        manifest = {
            "generator": GENERATOR_NAME,
            "generator_version": GENERATOR_VERSION,
            "synthetic": True,
            "data_license": DATA_LICENSE,
            "data_license_url": DATA_LICENSE_URL,
            "config_sha256": config.sha256(),
            "seed": config.seed,
            "batch_day": day,
            "batch_date": date.isoformat(),
            "days": config.days,
            "files": entries,
            "truth_through_batch": truth.summary(fixtures),
        }
        manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        yield Batch(day=day, date=date, files=files, manifest=manifest_bytes)


def label_text() -> bytes:
    text = f"""SYNTHETIC DATA - NOT REAL

Every record in this directory was produced by the {GENERATOR_NAME}
(demo/generator/generate.py in the morrow-glow repository) from a fixed seed.
No record describes a real person, customer, store, product or transaction.
Names are made of syllables, and e-mail addresses use the reserved domain
example.com.

Data license: {DATA_LICENSE} ({DATA_LICENSE_URL}).
See demo/generator/DATA-LICENSE.md in the repository.

The manifests in {MANIFEST_DIR}/ list every file with its SHA-256 and the
ground truth through each batch.
"""
    return text.encode("utf-8")


# --------------------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------------------


def _safe_dir(out: Path, sub: str) -> Path:
    path = out / sub
    if path.is_symlink():
        raise GeneratorError(f"{path}: is a symbolic link; refusing to write through it")
    return path


def _write_atomic(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def generate(config: Config, out: Path, through: int | None = None) -> dict[str, int]:
    """Write batches 1..through into `out`. Returns counts of written and verified files."""
    if through is not None and not 1 <= through <= config.days:
        raise GeneratorError(f"--through-day must be between 1 and {config.days}")
    if out.is_symlink():
        raise GeneratorError(f"{out}: is a symbolic link; refusing to write through it")
    if out.exists() and not out.is_dir():
        raise GeneratorError(f"{out}: exists and is not a directory")
    for sub in (*TABLES, MANIFEST_DIR):
        _safe_dir(out, sub)

    def planned() -> Iterable[list[tuple[Path, bytes]]]:
        """Files per step, in write order: the label, then each batch's data files and its manifest."""
        yield [(out / LABEL_FILE, label_text())]
        for batch in build_batches(config, through):
            step = [(out / rel, content) for rel, content in batch.files.items()]
            step.append((out / MANIFEST_DIR / f"{batch.date.isoformat()}.json", batch.manifest))
            yield step

    def state(path: Path, content: bytes) -> str:
        if path.is_symlink():
            raise GeneratorError(f"{path}: is a symbolic link; refusing to replace it")
        if not path.exists():
            return "missing"
        return "same" if path.read_bytes() == content else "differs"

    # Pass 1: check every existing file, so that a conflict writes nothing.
    # The simulation runs twice instead of keeping every batch in memory.
    conflicts = [p for step in planned() for p, c in step if state(p, c) == "differs"]
    if conflicts:
        shown = "\n  ".join(str(p) for p in conflicts[:5])
        more = f"\n  ... and {len(conflicts) - 5} more" if len(conflicts) > 5 else ""
        raise GeneratorError(
            "existing files differ from this configuration (another seed or configuration?); "
            f"nothing was written. Use a new output directory.\n  {shown}{more}"
        )

    # Pass 2: write the missing files. A batch's manifest comes after its data
    # files, so a manifest only exists once its batch is complete.
    written = unchanged = 0
    for step in planned():
        for path, content in step:
            status = state(path, content)
            if status == "missing":
                _write_atomic(path, content)
                written += 1
            elif status == "same":
                unchanged += 1
            else:  # pragma: no cover - changed between the passes
                raise GeneratorError(f"{path}: changed while the generator was running")
    return {"written": written, "unchanged": unchanged}


def verify(out: Path) -> list[str]:
    """Problems found in `out` (empty when everything matches its manifests)."""
    problems: list[str] = []
    manifest_dir = out / MANIFEST_DIR
    if not manifest_dir.is_dir():
        return [f"{manifest_dir}: no manifests"]
    if not (out / LABEL_FILE).is_file():
        problems.append(f"{out / LABEL_FILE}: missing synthetic-data label")
    listed: set[str] = set()
    config_hashes: set[str] = set()
    for manifest_path in sorted(manifest_dir.glob("*.json")):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            problems.append(f"{manifest_path}: unreadable: {exc}")
            continue
        if manifest.get("synthetic") is not True:
            problems.append(f"{manifest_path}: not labeled synthetic")
        if manifest.get("data_license") != DATA_LICENSE:
            problems.append(f"{manifest_path}: unexpected data license {manifest.get('data_license')!r}")
        config_hashes.add(str(manifest.get("config_sha256")))
        for entry in manifest.get("files", []):
            rel = str(entry.get("path", ""))
            parts = Path(rel).parts
            if len(parts) != 2 or parts[0] not in TABLES or not rel.endswith(".jsonl"):
                problems.append(f"{manifest_path}: unexpected path {rel!r}")
                continue
            listed.add(rel)
            path = out / rel
            if path.is_symlink() or not path.is_file():
                problems.append(f"{path}: missing or not a regular file")
                continue
            content = path.read_bytes()
            if hashlib.sha256(content).hexdigest() != entry.get("sha256"):
                problems.append(f"{path}: SHA-256 differs from {manifest_path.name}")
            if content.count(b"\n") != entry.get("rows"):
                problems.append(f"{path}: row count differs from {manifest_path.name}")
    if len(config_hashes) > 1:
        problems.append("manifests come from more than one configuration")
    for table in TABLES:
        table_dir = out / table
        if not table_dir.is_dir():
            continue
        for path in sorted(table_dir.glob("*.jsonl")):
            rel = f"{table}/{path.name}"
            if rel not in listed:
                problems.append(f"{path}: not listed in any manifest")
    return problems


# --------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate", help="write the daily batches")
    gen.add_argument("--config", type=Path, required=True)
    gen.add_argument("--out", type=Path, required=True)
    gen.add_argument("--through-day", type=int, default=None)
    ver = sub.add_parser("verify", help="check files against their manifests")
    ver.add_argument("--out", type=Path, required=True)
    chk = sub.add_parser("check-config", help="validate a configuration file")
    chk.add_argument("--config", type=Path, required=True)
    sub.add_parser("schema", help="print the JSON Schema of the configuration")
    args = parser.parse_args(argv)

    try:
        if args.command == "schema":
            print(json.dumps(json_schema(), indent=2))
            return 0
        if args.command == "check-config":
            config = load_config(args.config)
            print(f"ok: {args.config} (config_sha256 {config.sha256()})")
            return 0
        if args.command == "generate":
            config = load_config(args.config)
            counts = generate(config, args.out, args.through_day)
            print(f"ok: {counts['written']} file(s) written, {counts['unchanged']} already present and identical")
            return 0
        if args.command == "verify":
            problems = verify(args.out)
            for problem in problems:
                print(f"problem: {problem}", file=sys.stderr)
            if problems:
                return 1
            print(f"ok: {args.out} matches its manifests")
            return 0
    except GeneratorError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"could not run: {exc}", file=sys.stderr)
        return 2
    return 2  # pragma: no cover


if __name__ == "__main__":
    sys.exit(main())
