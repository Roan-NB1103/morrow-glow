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

Optional change data capture (ADR-0016 stage 1): with a [cdc] table in the
configuration, rows of customers and products carry change_op and change_seq,
and delete events and their fixtures are added (README.md, "Change data
capture"). Without it the output is the same as before the option existed.

Optional demand model: with a [demand] table, products sell unevenly, as in
retail: a few long-sellers, a long tail of products that sell only now and
then, holiday periods with more orders, a yearly swing per product and short
random trends (README.md, "Demand"). Without it every order draws its
products uniformly, as before the option existed.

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
import bisect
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
SECONDS_PER_HOUR = 3600
DATE_CHARS = len("YYYY-MM-DD")  # the date part of a timestamp
CENTS_PER_UNIT = 100
PERCENT = 100
# Shares are given per mille: an integer out of 1000.
PER_MILLE = 1000
FIRST_DAY = 1

# The simulated shop (README.md, "What it generates"). Values chosen for the
# demo's look; the golden files pin the output they give.
CITIES = 12
CITY_SYLLABLES = 2
FIRST_NAME_SYLLABLES = 2
LAST_NAME_SYLLABLES = 3
STORE_AGE_DAYS = (400, 2000)  # a store opened this many days before the first batch
ONLINE_STORE_WEIGHT = 40  # share of orders, against each physical store's
PHYSICAL_STORE_WEIGHT = 60
FIRST_PHYSICAL_STORE = 2  # store S01 is the online store
STORE_UPDATE_SECOND = 9 * SECONDS_PER_HOUR
PRODUCT_AGE_DAYS = (30, 900)  # a product created this many days before the first batch
PRICE_UNITS = (3, 120)  # whole currency units; a price is one cent less (2.99 to 119.99)
PRICE_CHANGE_PERCENT = 110  # the price fixture's rise
MAX_SIGNUP_AGE_DAYS = 730  # initial customers signed up up to two years before
SEGMENT_CHANGE_PER_MILLE = 500  # a daily customer change is a segment change, else a city change
WEEKDAY_NOISE_PERCENT = 10  # orders of a day vary by up to this around the weekday's share
SCD2_BEFORE_ORDER_SECOND = 15 * SECONDS_PER_HOUR  # the day before the change
SCD2_AFTER_ORDER_SECOND = 18 * SECONDS_PER_HOUR  # the day of the change, after it
QUANTITIES = (1, 2, 3)
QUANTITY_WEIGHTS = (70, 22, 8)
MAX_LATE_DAYS = 3  # a late order reaches a batch up to this many days after it was placed
GIFT_CARD_PER_MILLE = 80
# Order lifecycle, days after the order: shipped or cancelled, delivered, returned.
SHIP_DAYS = 1
DELIVERY_DAYS = 3
RETURN_DAYS = 5
# A random CDC delete: between one hour and two days after the last activity.
CDC_DELETE_OFFSET_SECONDS = (SECONDS_PER_HOUR, 2 * SECONDS_PER_DAY)
MAX_LATE_DELETE_DAYS = 2
# Holidays of [demand].
MAX_HOLIDAY_NAME_CHARS = 40
# A holiday's orders: from an ordinary day's up to five times as many.
MIN_HOLIDAY_UPLIFT_PER_MILLE = PER_MILLE
MAX_HOLIDAY_UPLIFT_PER_MILLE = 5000
HOLIDAY_NAME = f"^[a-z][a-z0-9_]{{0,{MAX_HOLIDAY_NAME_CHARS - 1}}}$"
JSON_INDENT = 2
MAX_SHOWN_CONFLICTS = 5  # differing files named in the error; the rest are counted
EXIT_USAGE = 2  # a usage error or a run that could not start (as Rust's EXIT_USAGE)

# Fixed fixture entities (README.md, "Fixtures").
SCD2_CUSTOMER = "C000001"
SCD2_OLD_SEGMENT = "standard"
SCD2_NEW_SEGMENT = "gold"
SCD2_CHANGE_SECOND = 12 * SECONDS_PER_HOUR
PRICE_PRODUCT = "P0001"
PRICE_CHANGE_SECOND = 6 * SECONDS_PER_HOUR
FIXTURE_PRODUCT = "P0002"
FIXTURE_STORE = "S01"

# Change data capture (ADR-0016 stage 1), only with a [cdc] table in the
# configuration (README.md, "Change data capture"). Without it the output is
# the same as before the option existed.
CDC_TABLES = ("customers", "products")
CHANGE_OP = "change_op"
CHANGE_SEQ = "change_seq"
ROW_COLUMNS = {
    "customers": (
        "customer_id",
        "first_name",
        "last_name",
        "email",
        "segment",
        "city",
        "signup_date",
        "created_at",
        "updated_at",
    ),
    "products": ("product_id", "product_name", "category", "unit_price", "currency", "updated_at"),
}
# Fixture entities of the CDC cases. They never order and are never sold, so
# that the orders, their lines, payments and returns stay byte-identical.
CDC_REINSERT_CUSTOMER = "CF00001"
CDC_SAME_SECOND_CUSTOMER = "CF00002"
CDC_LATE_DELETE_CUSTOMER = "CF00003"
CDC_INSERT_SECOND = 9 * SECONDS_PER_HOUR
CDC_DELETE_SECOND = 10 * SECONDS_PER_HOUR
CDC_REINSERT_SECOND = 11 * SECONDS_PER_HOUR
CDC_SAME_SECOND = 14 * SECONDS_PER_HOUR
LATE_DELETE_DELAY = 2  # days between the late fixture delete and its batch


class GeneratorError(Exception):
    """A problem the user can fix: invalid configuration, conflict, failed check."""


# --------------------------------------------------------------------------------------
# Random numbers
# --------------------------------------------------------------------------------------

U64_RANGE = 1 << 64
MASK64 = U64_RANGE - 1
U64_BYTES = 8
# Shift amounts of SplitMix64's output function (Steele, Lea and Flood, 2014).
SPLITMIX64_SHIFTS = (30, 27, 31)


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
        first, second, third = SPLITMIX64_SHIFTS
        z = ((z ^ (z >> first)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> second)) * 0x94D049BB133111EB) & MASK64
        return z ^ (z >> third)

    def below(self, n: int) -> int:
        """Uniform integer in [0, n), by rejection sampling."""
        if n <= 0:
            raise ValueError("n must be positive")
        limit = U64_RANGE - (U64_RANGE % n)
        while True:
            x = self.next_u64()
            if x < limit:
                return x % n

    def between(self, low: int, high: int) -> int:
        """Uniform integer in [low, high]."""
        return low + self.below(high - low + 1)

    def per_mille(self, rate: int) -> bool:
        """True with probability rate / PER_MILLE."""
        return self.below(PER_MILLE) < rate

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

    def weighted_distinct(self, items: Sequence[Any], cumulative: Sequence[int], k: int) -> list[Any]:
        """k distinct items drawn by weight without replacement.

        `cumulative` holds the running sums of the items' weights (each at least 1).
        Each draw maps a point of the remaining weight past the items already chosen.
        """
        k = min(k, len(items))
        chosen: list[int] = []
        removed = 0
        for _ in range(k):
            x = self.below(cumulative[-1] - removed)
            for i in sorted(chosen):
                start = cumulative[i - 1] if i else 0
                if start > x:
                    break
                x += cumulative[i] - start
            index = bisect.bisect_right(cumulative, x)
            chosen.append(index)
            removed += cumulative[index] - (cumulative[index - 1] if index else 0)
        return [items[i] for i in chosen]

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
    return Rng(int.from_bytes(digest[:U64_BYTES], "big"))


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
CDC_FIELDS = (
    Field(
        "customer_delete_per_mille",
        "int",
        "Customers deleted after their last activity, per 1000; a delete that would fall after the last day is not made.",
        0,
        1000,
    ),
    Field(
        "product_delete_per_mille",
        "int",
        "Products deleted after their last sale or return, per 1000; with [demand], only discontinued products. "
        "A delete that would fall after the last day is not made.",
        0,
        1000,
    ),
    Field(
        "late_delete_per_mille",
        "int",
        "Random deletes that reach a batch 1-2 days after the day of the delete, per 1000.",
        0,
        1000,
    ),
    Field("reinsert_delete_day", "int", f"Day on which fixture customer {CDC_REINSERT_CUSTOMER} is deleted (10:00 UTC).", 2, 366),
    Field(
        "reinsert_day",
        "int",
        f"Day on which customer {CDC_REINSERT_CUSTOMER} is inserted again (11:00 UTC); later than reinsert_delete_day.",
        3,
        366,
    ),
    Field(
        "same_second_day",
        "int",
        f"Day on which fixture customer {CDC_SAME_SECOND_CUSTOMER} changes segment, then city, "
        "in the same second (14:00:00 UTC).",
        2,
        366,
    ),
    Field(
        "late_delete_day",
        "int",
        f"Day on which fixture customer {CDC_LATE_DELETE_CUSTOMER} is deleted (10:00 UTC); "
        f"the delete reaches the batch {LATE_DELETE_DELAY} days later, which must be at most `days`.",
        2,
        366 - LATE_DELETE_DELAY,
    ),
)


@dataclass(frozen=True)
class CdcConfig:
    customer_delete_per_mille: int
    product_delete_per_mille: int
    late_delete_per_mille: int
    reinsert_delete_day: int
    reinsert_day: int
    same_second_day: int
    late_delete_day: int


# Demand model (README.md, "Demand"), only with a [demand] table in the configuration.
DAYS_PER_YEAR = 365
HALF_YEAR = 182  # largest distance in days between two days of the year
TOP_WEIGHT = 1_000_000  # weight of the most popular product that is not a long-seller
MAX_HOLIDAYS = 20
HOLIDAY_KEYS = ("name", "start", "end", "uplift_per_mille")
DEMAND_FIELDS = (
    Field(
        "long_sellers",
        "int",
        f"Products that sell steadily all year; the first is {PRICE_PRODUCT}, the product of the price change fixture. "
        "Fewer than `products`.",
        1,
        4_999,
    ),
    Field(
        "long_seller_weight_per_mille",
        "int",
        "Weight of a long-seller relative to the most popular other product, per 1000.",
        1000,
        20_000,
    ),
    Field(
        "popularity_decay_per_mille",
        "int",
        "Weight of each other product relative to the one ranked just above it, per 1000 (the long tail).",
        500,
        1000,
    ),
    Field(
        "seasonal_amplitude_per_mille",
        "int",
        "Largest yearly swing of another product's weight around its average, per 1000; "
        "each product draws its own swing and peak day.",
        0,
        900,
    ),
    Field("long_seller_amplitude_per_mille", "int", "Largest yearly swing of a long-seller's weight, per 1000.", 0, 900),
    Field(
        "spike_per_mille",
        "int",
        "Chance per day that a short trend starts for a product that is not a long-seller, per 1000.",
        0,
        1000,
    ),
    Field("spike_days", "int", "Longest trend in days; each lasts 1 to spike_days days.", 1, 60),
    Field(
        "spike_uplift_per_mille",
        "int",
        "Weight of a product during a trend relative to its usual weight, per 1000.",
        1000,
        20_000,
    ),
    Field(
        "launch_per_mille",
        "int",
        "Chance per day after the first that a new product is launched, per 1000; it is listed that day and sells from the next.",
        0,
        1000,
    ),
    Field(
        "discontinue_per_mille",
        "int",
        "Chance per day after the first that a product on sale is discontinued, per 1000; it sells no more from that day. "
        "Long-sellers and the fixtures' products are never discontinued.",
        0,
        1000,
    ),
)


@dataclass(frozen=True)
class Holiday:
    """A period of every year with more orders; it may cross the year end."""

    name: str
    start: tuple[int, int]  # (month, day)
    end: tuple[int, int]
    uplift_per_mille: int

    def covers(self, date: dt.date) -> bool:
        md = (date.month, date.day)
        if self.start <= self.end:
            return self.start <= md <= self.end
        return md >= self.start or md <= self.end

    def canonical(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "start": f"{self.start[0]:02d}-{self.start[1]:02d}",
            "end": f"{self.end[0]:02d}-{self.end[1]:02d}",
            "uplift_per_mille": self.uplift_per_mille,
        }


@dataclass(frozen=True)
class DemandConfig:
    long_sellers: int
    long_seller_weight_per_mille: int
    popularity_decay_per_mille: int
    seasonal_amplitude_per_mille: int
    long_seller_amplitude_per_mille: int
    spike_per_mille: int
    spike_days: int
    spike_uplift_per_mille: int
    launch_per_mille: int
    discontinue_per_mille: int
    holidays: tuple[Holiday, ...] = ()

    def holiday_uplift(self, date: dt.date) -> int:
        """Orders of a day relative to an ordinary day, per 1000 (the largest uplift if periods overlap)."""
        return max((h.uplift_per_mille for h in self.holidays if h.covers(date)), default=PER_MILLE)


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
    cdc: CdcConfig | None = None
    demand: DemandConfig | None = None

    def canonical(self) -> dict[str, Any]:
        """The configuration as written, in a stable form (for its hash).

        Without [cdc] or [demand] it has no `cdc` or `demand` key, so the hash
        of an existing configuration did not change when the options were added.
        """
        top = {f.name: getattr(self, f.name) for f in TOP_FIELDS}
        top["start_date"] = self.start_date.isoformat()
        top["fixtures"] = {f.name: getattr(self, f.name) for f in FIXTURE_FIELDS}
        if self.cdc is not None:
            top["cdc"] = {f.name: getattr(self.cdc, f.name) for f in CDC_FIELDS}
        if self.demand is not None:
            top["demand"] = {f.name: getattr(self.demand, f.name) for f in DEMAND_FIELDS}
            top["demand"]["holidays"] = [h.canonical() for h in self.demand.holidays]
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


def _month_day(value: Any, where: str) -> tuple[int, int]:
    if not isinstance(value, str):
        raise GeneratorError(f"{where}: must be a quoted month and day MM-DD")
    try:
        parsed = dt.date.fromisoformat(f"2024-{value}")  # a leap year, so 02-29 is valid
    except ValueError:
        raise GeneratorError(f"{where}: not a valid month and day: {value!r}") from None
    if f"{parsed.month:02d}-{parsed.day:02d}" != value:
        raise GeneratorError(f"{where}: write the month and day as MM-DD")
    return (parsed.month, parsed.day)


def _parse_demand(table: Any, products: int) -> DemandConfig:
    if not isinstance(table, dict):
        raise GeneratorError("config: demand must be a table [demand]")
    values = _check_fields({k: v for k, v in table.items() if k != "holidays"}, DEMAND_FIELDS, "demand")
    if values["long_sellers"] >= products:
        raise GeneratorError(f"demand.long_sellers: must be fewer than products ({products})")
    raw = table.get("holidays", [])
    if not isinstance(raw, list) or len(raw) > MAX_HOLIDAYS:
        raise GeneratorError(f"demand.holidays: must be at most {MAX_HOLIDAYS} tables [[demand.holidays]]")
    holidays: list[Holiday] = []
    for i, entry in enumerate(raw):
        where = f"demand.holidays[{i}]"
        if not isinstance(entry, dict):
            raise GeneratorError(f"{where}: must be a table [[demand.holidays]]")
        unknown = sorted(set(entry) - set(HOLIDAY_KEYS))
        if unknown:
            raise GeneratorError(f"{where}: unknown key(s): {', '.join(unknown)}")
        missing = [k for k in HOLIDAY_KEYS if k not in entry]
        if missing:
            raise GeneratorError(f"{where}: missing key: {missing[0]}")
        name = entry["name"]
        if (
            not isinstance(name, str)
            or not name
            or len(name) > MAX_HOLIDAY_NAME_CHARS
            or not name.isascii()
            or not (name[0].islower() and all(ch.islower() or ch.isdigit() or ch == "_" for ch in name))
        ):
            raise GeneratorError(
                f"{where}.name: lower-case letters, digits and _, starting with a letter, at most {MAX_HOLIDAY_NAME_CHARS}"
            )
        if name in {h.name for h in holidays}:
            raise GeneratorError(f"{where}.name: {name!r} is used twice")
        uplift = entry["uplift_per_mille"]
        low, high = MIN_HOLIDAY_UPLIFT_PER_MILLE, MAX_HOLIDAY_UPLIFT_PER_MILLE
        if isinstance(uplift, bool) or not isinstance(uplift, int) or not low <= uplift <= high:
            raise GeneratorError(f"{where}.uplift_per_mille: must be an integer between {low} and {high}")
        start, end = _month_day(entry["start"], f"{where}.start"), _month_day(entry["end"], f"{where}.end")
        holidays.append(Holiday(name, start, end, uplift))
    return DemandConfig(**values, holidays=tuple(holidays))


def parse_config(data: dict[str, Any]) -> Config:
    """Validate a parsed TOML document. Unknown keys are errors."""
    top_table = {k: v for k, v in data.items() if k not in ("fixtures", "cdc", "demand")}
    fixtures = data.get("fixtures")
    if not isinstance(fixtures, dict):
        raise GeneratorError("config: missing table [fixtures]")
    values = _check_fields(top_table, TOP_FIELDS, "config")
    values.update(_check_fields(fixtures, FIXTURE_FIELDS, "fixtures"))
    days = values["days"]
    for name in ("scd2_change_day", "price_change_day"):
        if values[name] > days:
            raise GeneratorError(f"fixtures.{name}: must not be later than days ({days})")
    if "cdc" in data:
        if not isinstance(data["cdc"], dict):
            raise GeneratorError("config: cdc must be a table [cdc]")
        cdc = CdcConfig(**_check_fields(data["cdc"], CDC_FIELDS, "cdc"))
        for name in ("reinsert_delete_day", "reinsert_day", "same_second_day", "late_delete_day"):
            if getattr(cdc, name) > days:
                raise GeneratorError(f"cdc.{name}: must not be later than days ({days})")
        if cdc.reinsert_day <= cdc.reinsert_delete_day:
            raise GeneratorError("cdc.reinsert_day: must be later than cdc.reinsert_delete_day")
        if cdc.late_delete_day + LATE_DELETE_DELAY > days:
            raise GeneratorError(
                f"cdc.late_delete_day: its delete reaches the batch {LATE_DELETE_DELAY} days later, "
                f"so it must be at most days - {LATE_DELETE_DELAY} ({days - LATE_DELETE_DELAY})"
            )
        values["cdc"] = cdc
    if "demand" in data:
        values["demand"] = _parse_demand(data["demand"], values["products"])
    try:
        values["start_date"] + dt.timedelta(days=values["days"] + RETURN_DAYS)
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
    properties["cdc"] = {
        "type": "object",
        "description": (
            "Optional change data capture (ADR-0016): change columns on customers and products, "
            "delete events and their fixtures. Without this table the output has neither."
        ),
        "additionalProperties": False,
        "required": [f.name for f in CDC_FIELDS],
        "properties": {f.name: prop(f) for f in CDC_FIELDS},
    }
    demand_props: dict[str, Any] = {f.name: prop(f) for f in DEMAND_FIELDS}
    month_day = {"type": "string", "pattern": "^[0-9]{2}-[0-9]{2}$"}
    demand_props["holidays"] = {
        "type": "array",
        "maxItems": MAX_HOLIDAYS,
        "description": "Periods of every year with more orders (inclusive; a period may cross the year end).",
        "items": {
            "type": "object",
            "additionalProperties": False,
            "required": list(HOLIDAY_KEYS),
            "properties": {
                "name": {"type": "string", "pattern": HOLIDAY_NAME, "description": "Unique name of the period."},
                "start": {**month_day, "description": "First day of the period (MM-DD)."},
                "end": {**month_day, "description": "Last day of the period (MM-DD)."},
                "uplift_per_mille": {
                    "type": "integer",
                    "minimum": MIN_HOLIDAY_UPLIFT_PER_MILLE,
                    "maximum": MAX_HOLIDAY_UPLIFT_PER_MILLE,
                    "description": "Orders of a day in the period relative to an ordinary day, per 1000.",
                },
            },
        },
    }
    properties["demand"] = {
        "type": "object",
        "description": (
            "Optional demand model: long-sellers, a long tail, holidays, a yearly swing per product and short trends. "
            "Without this table every order draws its products uniformly."
        ),
        "additionalProperties": False,
        "required": [f.name for f in DEMAND_FIELDS],
        "properties": demand_props,
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Synthetic retail data generator configuration",
        "description": (
            "Configuration of demo/generator/generate.py. The generator also checks that "
            "fixture and cdc days are not later than `days`, that cdc.reinsert_day is later than "
            "cdc.reinsert_delete_day, that the late delete of cdc.late_delete_day arrives by `days`, "
            "that demand.long_sellers is fewer than `products`, and that holiday names are unique and their dates "
            "valid; this schema does not express those rules."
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


@dataclass(frozen=True)
class Demand:
    """How each product sells (README.md, "Demand"), fixed when the products are created."""

    long_sellers: tuple[str, ...]
    base: dict[str, int]  # weight before the yearly swing and trends
    amplitude: dict[str, int]  # yearly swing, per 1000
    peak: dict[str, int]  # day of the year with the largest weight, 0..364
    trend_days: dict[str, frozenset[int]]  # simulation days within a short trend
    sells_from: dict[str, int]  # first simulation day with sales (the day after a launch)
    discontinued: dict[str, int]  # simulation day from which a product sells no more

    @classmethod
    def build(cls, config: Config, product_ids: Sequence[str]) -> Demand:
        d = config.demand
        assert d is not None
        others = [pid for pid in product_ids if pid != PRICE_PRODUCT]
        ranked = stream(config.seed, "demand", "ranks").sample(others, len(others))
        long_sellers = (PRICE_PRODUCT, *ranked[: d.long_sellers - 1])
        base: dict[str, int] = {}
        weight = TOP_WEIGHT
        for pid in ranked[d.long_sellers - 1 :]:
            base[pid] = max(1, weight)
            weight = weight * d.popularity_decay_per_mille // PER_MILLE
        for pid in long_sellers:
            base[pid] = TOP_WEIGHT * d.long_seller_weight_per_mille // PER_MILLE
        demand = cls(long_sellers, base, {}, {}, {}, {}, {})
        for pid in product_ids:
            demand._shape(config, pid, 1)
        return demand

    def launch(self, config: Config, pid: str, day: int) -> None:
        """Add a product launched on `day`: a base weight at a random rank of the long tail; sales from the next day."""
        d = config.demand
        assert d is not None
        rank = stream(config.seed, "demand-launch", pid).below(len(self.base) - len(self.long_sellers) + 1)
        weight = TOP_WEIGHT
        for _ in range(rank):
            weight = weight * d.popularity_decay_per_mille // PER_MILLE
        self.base[pid] = max(1, weight)
        self._shape(config, pid, day + 1)

    def _shape(self, config: Config, pid: str, sells_from: int) -> None:
        d = config.demand
        assert d is not None
        rng = stream(config.seed, "demand", pid)
        steady = pid in self.long_sellers
        self.amplitude[pid] = rng.between(0, d.long_seller_amplitude_per_mille if steady else d.seasonal_amplitude_per_mille)
        self.peak[pid] = rng.below(DAYS_PER_YEAR)
        days: set[int] = set()
        left = 0
        for day in range(1, config.days + 1):
            if steady:
                break
            if left:
                left -= 1
                days.add(day)
            elif rng.per_mille(d.spike_per_mille):
                left = rng.between(1, d.spike_days) - 1
                days.add(day)
        self.trend_days[pid] = frozenset(days)
        self.sells_from[pid] = sells_from
        if steady or pid == FIXTURE_PRODUCT:
            return
        life = stream(config.seed, "lifecycle", pid)
        for day in range(max(FIRST_DAY + 1, sells_from), config.days + 1):
            if life.per_mille(d.discontinue_per_mille):
                self.discontinued[pid] = day
                break

    def on_sale(self, pid: str, day: int) -> bool:
        """Whether product `pid` can be sold on simulation day `day`."""
        return self.sells_from[pid] <= day < self.discontinued.get(pid, day + 1)

    def weight(self, pid: str, date: dt.date, day: int, trend_uplift: int) -> int:
        """Relative chance that an order line of `date` (simulation day `day`) is product `pid`."""
        doy = (date.timetuple().tm_yday - 1) % DAYS_PER_YEAR
        distance = abs(doy - self.peak[pid])
        distance = min(distance, DAYS_PER_YEAR - distance)
        # From +amplitude at the peak to -amplitude half a year away.
        season = PER_MILLE + self.amplitude[pid] * (HALF_YEAR - distance - distance) // HALF_YEAR
        weight = self.base[pid] * season // PER_MILLE
        if day in self.trend_days[pid]:
            weight = weight * trend_uplift // PER_MILLE
        return max(1, weight)


class Simulation:
    """Day-by-day simulation. Batch j depends only on days 1..j (without [cdc]; see apply_cdc)."""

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
        # With [demand]: how products sell, and the running sums of today's product weights.
        self.demand: Demand | None = None
        self.day_products: list[str] = []
        self.day_weights: list[int] = []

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
        while len(names) < CITIES:
            name = word(rng, CITY_SYLLABLES) + rng.choice(CITY_SUFFIXES)
            if name not in names:
                names.append(name)
        self.cities = names

        for n in range(1, c.stores + 1):
            store_id = f"S{n:02d}"
            rng = stream(self.seed, "store", store_id)
            online = n == 1
            opened = first - dt.timedelta(days=rng.between(*STORE_AGE_DAYS))
            self.store_ids.append(store_id)
            self.store_weights.append(ONLINE_STORE_WEIGHT if online else PHYSICAL_STORE_WEIGHT)
            self.emit(
                1,
                "stores",
                {
                    "store_id": store_id,
                    "store_name": "Online store" if online else f"{rng.choice(self.cities)} store",
                    "store_type": "online" if online else "physical",
                    "timezone": "UTC" if online else TIMEZONES[(n - FIRST_PHYSICAL_STORE) % len(TIMEZONES)],
                    "opened_on": opened.isoformat(),
                    "updated_at": timestamp(opened, STORE_UPDATE_SECOND),
                },
            )

        for n in range(1, c.products + 1):
            self._new_product(n, 1)
        if c.demand is not None:
            self.demand = Demand.build(c, self.product_ids)

        for n in range(1, c.initial_customers + 1):
            created = first - dt.timedelta(days=rng_days(self.seed, n))
            self._new_customer(n, created, 1)

    def _new_product(self, n: int, emit_day: int, launched_on: dt.date | None = None) -> str:
        product_id = f"P{n:04d}"
        rng = stream(self.seed, "product", product_id)
        category = rng.choice(sorted(CATEGORIES))
        created = self.c.date_of(1) - dt.timedelta(days=rng.between(*PRODUCT_AGE_DAYS))
        product = Product(
            product_id=product_id,
            product_name=f"{rng.choice(ADJECTIVES)} {rng.choice(CATEGORIES[category])}",
            category=category,
            price_cents=rng.between(*PRICE_UNITS) * CENTS_PER_UNIT - 1,
            updated_at=timestamp(launched_on or created, rng.below(SECONDS_PER_DAY)),
        )
        self.products[product_id] = product
        self.product_ids.append(product_id)
        self.base_prices[product_id] = product.price_cents
        self.emit(emit_day, "products", product.row())
        return product_id

    def _new_customer(self, n: int, created_on: dt.date, emit_day: int) -> None:
        customer_id = f"C{n:06d}"
        rng = stream(self.seed, "customer", customer_id)
        first_name = word(rng, FIRST_NAME_SYLLABLES)
        last_name = word(rng, LAST_NAME_SYLLABLES)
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
            return base * PRICE_CHANGE_PERCENT // PERCENT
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
            if crng.per_mille(SEGMENT_CHANGE_PER_MILLE):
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

        # A product launch (README.md, "Demand"): listed today, on sale from tomorrow.
        if (
            self.demand is not None
            and c.demand is not None
            and day > 1
            and stream(self.seed, "launch", day).per_mille(c.demand.launch_per_mille)
        ):
            pid = self._new_product(len(self.product_ids) + 1, day, launched_on=date)
            self.demand.launch(c, pid, day)

        # Orders of the day, in time order.
        percent = WEEKDAY_PERCENT[date.weekday()] + rng.between(-WEEKDAY_NOISE_PERCENT, WEEKDAY_NOISE_PERCENT)
        count = max(1, c.orders_per_day * percent // PERCENT)
        if self.demand is not None and c.demand is not None:
            count = max(1, count * c.demand.holiday_uplift(date) // PER_MILLE)
            total = 0
            self.day_products = [pid for pid in self.product_ids if self.demand.on_sale(pid, day)]
            self.day_weights = []
            for pid in self.day_products:
                total += self.demand.weight(pid, date, day, c.demand.spike_uplift_per_mille)
                self.day_weights.append(total)
        seconds = sorted(rng.below(SECONDS_PER_DAY) for _ in range(count))
        for second in seconds:
            self._order(day, second, rng.choice(orderable), fixture=None)

        # Fixed orders of the SCD2 customer: one before the change, one after.
        if day == c.scd2_change_day - 1:
            self._order(day, SCD2_BEFORE_ORDER_SECOND, SCD2_CUSTOMER, fixture="scd2_before")
        if day == c.scd2_change_day:
            self._order(day, SCD2_AFTER_ORDER_SECOND, SCD2_CUSTOMER, fixture="scd2_after")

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
            if self.demand is not None:
                products = rng.weighted_distinct(self.day_products, self.day_weights, min(n_items, len(self.day_products)))
            else:
                products = rng.sample(self.product_ids, n_items)
            lines = [(pid, rng.weighted(QUANTITIES, QUANTITY_WEIGHTS)) for pid in products]
            late_by = rng.between(1, MAX_LATE_DAYS) if rng.per_mille(c.late_arrival_per_mille) else 0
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
        if not fixture and rng.per_mille(GIFT_CARD_PER_MILLE):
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
        next_date = c.date_of(day + SHIP_DAYS)
        update_at = timestamp(next_date, rng.below(SECONDS_PER_DAY))
        if cancelled:
            self.emit(at(day + SHIP_DAYS), "orders", order_row("cancelled", update_at))
            for method, cents in payments:
                self._payment(at(day + SHIP_DAYS), order_id, "refund", method, cents, update_at)
            return
        self.emit(at(day + SHIP_DAYS), "orders", order_row("shipped", update_at))
        delivered_at = timestamp(c.date_of(day + DELIVERY_DAYS), rng.below(SECONDS_PER_DAY))
        self.emit(at(day + DELIVERY_DAYS), "orders", order_row("delivered", delivered_at))

        if not fixture and rng.per_mille(c.return_per_mille):
            item = rng.choice(items)
            quantity = rng.between(1, item["quantity"])
            refund = self.price_at(item["product_id"], day, second) * quantity
            returned_at = timestamp(c.date_of(day + RETURN_DAYS), rng.below(SECONDS_PER_DAY))
            self.return_seq += 1
            self.emit(
                at(day + RETURN_DAYS),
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
            self._payment(at(day + RETURN_DAYS), order_id, "refund", payments[-1][0], refund, returned_at)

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
    return stream(seed, "signup", n).between(1, MAX_SIGNUP_AGE_DAYS)


# --------------------------------------------------------------------------------------
# Change data capture (ADR-0016 stage 1, only with [cdc])
# --------------------------------------------------------------------------------------

TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


@dataclass(frozen=True)
class Change:
    """One change of a customer or product at the source; `row` is None for a delete."""

    at: str  # source time (UTC), the row's updated_at
    order: int  # the order in which the change was made; breaks ties within one second
    table: str
    key: str
    row: dict[str, Any] | None
    arrival: int  # day of the batch the change reaches


@dataclass(frozen=True)
class CdcFixture:
    name: str
    complete_day: int  # the batch from which every event of the fixture has arrived
    facts: dict[str, Any]


def _shift(ts: str, seconds: int) -> str:
    moment = dt.datetime.strptime(ts, TIME_FORMAT) + dt.timedelta(seconds=seconds)
    return moment.strftime(TIME_FORMAT)


def _day_of(config: Config, ts: str) -> int:
    return (dt.date.fromisoformat(ts[:DATE_CHARS]) - config.start_date).days + 1


def _last_activity(days: Sequence[list[Emission]]) -> dict[tuple[str, str], str]:
    """Latest source time of every customer and product over the whole period.

    It counts the entity's own rows and every row that refers to it: a customer
    through its orders and their lines, payments and returns; a product through
    its order lines and their returns.
    """
    order_customer: dict[str, str] = {}
    item_product: dict[str, str] = {}
    for emissions in days:
        for e in emissions:
            if e.table == "orders":
                order_customer[e.row["order_id"]] = e.row["customer_id"]
            elif e.table == "order_items":
                item_product[e.row["order_item_id"]] = e.row["product_id"]
    last: dict[tuple[str, str], str] = {}

    def touch(table: str, key: str, ts: str) -> None:
        if ts > last.get((table, key), ""):
            last[(table, key)] = ts

    for emissions in days:
        for e in emissions:
            row, ts = e.row, e.row["updated_at"]
            if e.table in CDC_TABLES:
                touch(e.table, row[PRIMARY_KEYS[e.table]], ts)
            elif e.table == "orders":
                touch("customers", row["customer_id"], ts)
            elif e.table == "order_items":
                touch("customers", order_customer[row["order_id"]], ts)
                touch("products", row["product_id"], ts)
            elif e.table == "payments":
                touch("customers", order_customer[row["order_id"]], ts)
            elif e.table == "returns":
                touch("customers", order_customer[row["order_id"]], ts)
                touch("products", item_product[row["order_item_id"]], ts)
    return last


def _fixture_customer(sim: Simulation, customer_id: str) -> Customer:
    """A customer who exists from 09:00 UTC on day 1 and never orders."""
    rng = stream(sim.seed, "customer", customer_id)
    first_name = word(rng, FIRST_NAME_SYLLABLES)
    last_name = word(rng, LAST_NAME_SYLLABLES)
    created_at = timestamp(sim.c.date_of(1), CDC_INSERT_SECOND)
    return Customer(
        customer_id=customer_id,
        first_name=first_name,
        last_name=last_name,
        email=f"{first_name}.{last_name}.{customer_id}@example.com".lower(),
        segment=rng.weighted(SEGMENTS, SEGMENT_WEIGHTS),
        city=rng.choice(sim.cities),
        signup_date=sim.c.date_of(1).isoformat(),
        created_at=created_at,
        updated_at=created_at,
    )


def _tombstone(table: str, key: str, at: str) -> dict[str, Any]:
    """A delete event: the key and the source time; the other columns are empty."""
    row: dict[str, Any] = dict.fromkeys(ROW_COLUMNS[table])
    row[PRIMARY_KEYS[table]] = key
    row["updated_at"] = at
    return row


def apply_cdc(config: Config, sim: Simulation) -> tuple[list[list[Emission]], list[CdcFixture]]:
    """Every day's rows with change columns and delete events (ADR-0016 stage 1).

    The simulation runs over the whole period first, because a delete is placed
    after the entity's last activity in the period: no row refers to an entity
    after it was deleted, and the rows of every other table stay byte-identical
    to the output without [cdc]. Batch j therefore depends on the whole period;
    writing with --through-day still gives the same files as one run.

    `change_seq` numbers all changes of customers and products in one sequence,
    in the order of their source time (ties: the order in which they were made),
    as a database log does. It is unique and increasing but has gaps where a
    change reaches a batch after the last day. `change_op` is `insert` for the
    first change of a key and for the first change after a delete, `delete` for
    a delete and `update` otherwise.
    """
    cdc = config.cdc
    if cdc is None:  # pragma: no cover - programming error
        raise AssertionError("apply_cdc needs [cdc]")
    days = [sim.run_day(day) for day in range(1, config.days + 1)]
    changes: list[Change] = []

    def add(at: str, table: str, key: str, row: dict[str, Any] | None, arrival: int) -> Change:
        change = Change(at, len(changes), table, key, row, arrival)
        changes.append(change)
        return change

    for emissions in days:
        for e in emissions:
            if e.table in CDC_TABLES:
                add(e.row["updated_at"], e.table, e.row[PRIMARY_KEYS[e.table]], e.row, e.day)

    # Fixtures. Their entities never order and are not in sim.customer_ids or
    # sim.product_ids, so the random choices of the simulation do not change.
    def at(day: int, second: int) -> str:
        return timestamp(config.date_of(day), second)

    first = _fixture_customer(sim, CDC_REINSERT_CUSTOMER)
    reinsert = [
        add(first.updated_at, "customers", first.customer_id, first.row(), 1),
        add(at(cdc.reinsert_delete_day, CDC_DELETE_SECOND), "customers", first.customer_id, None, cdc.reinsert_delete_day),
    ]
    old_segment = first.segment
    first.segment = SEGMENTS[(SEGMENTS.index(old_segment) + 1) % len(SEGMENTS)]
    first.signup_date = config.date_of(cdc.reinsert_day).isoformat()
    first.created_at = first.updated_at = at(cdc.reinsert_day, CDC_REINSERT_SECOND)
    reinsert.append(add(first.updated_at, "customers", first.customer_id, first.row(), cdc.reinsert_day))

    same = _fixture_customer(sim, CDC_SAME_SECOND_CUSTOMER)
    same_changes = [add(same.updated_at, "customers", same.customer_id, same.row(), 1)]
    same.updated_at = at(cdc.same_second_day, CDC_SAME_SECOND)
    same.segment = SEGMENTS[(SEGMENTS.index(same.segment) + 1) % len(SEGMENTS)]
    same_changes.append(add(same.updated_at, "customers", same.customer_id, same.row(), cdc.same_second_day))
    same.city = sim.cities[(sim.cities.index(same.city) + 1) % len(sim.cities)]
    same_changes.append(add(same.updated_at, "customers", same.customer_id, same.row(), cdc.same_second_day))

    late = _fixture_customer(sim, CDC_LATE_DELETE_CUSTOMER)
    add(late.updated_at, "customers", late.customer_id, late.row(), 1)
    late_delete = add(
        at(cdc.late_delete_day, CDC_DELETE_SECOND),
        "customers",
        late.customer_id,
        None,
        cdc.late_delete_day + LATE_DELETE_DELAY,
    )

    # Random deletes, each from the entity's own stream, an hour to two days
    # after its last activity and never before the first day. A delete that
    # would fall after the last day is not made.
    last = _last_activity(days)
    period_start = at(1, 0)
    period_end = at(config.days + 1, 0)
    candidates = [("customers", cid) for cid in sim.customer_ids if cid != SCD2_CUSTOMER]
    # With [demand], a product is deleted only once discontinued (README.md, "Demand").
    discontinued = sim.demand.discontinued if sim.demand is not None else None
    candidates += [
        ("products", pid)
        for pid in sim.product_ids
        if pid not in (PRICE_PRODUCT, FIXTURE_PRODUCT) and (discontinued is None or pid in discontinued)
    ]
    for table, key in candidates:
        rng = stream(config.seed, "cdc-delete", key)
        rate = cdc.customer_delete_per_mille if table == "customers" else cdc.product_delete_per_mille
        if not rng.per_mille(rate):
            continue
        offset = rng.between(*CDC_DELETE_OFFSET_SECONDS)
        delay = rng.between(1, MAX_LATE_DELETE_DAYS) if rng.per_mille(cdc.late_delete_per_mille) else 0
        deleted_at = _shift(max(last[(table, key)], period_start), offset)
        if deleted_at >= period_end:
            continue
        add(deleted_at, table, key, None, _day_of(config, deleted_at) + delay)

    # One sequence in source-time order; operation types from each key's history.
    seq_of: dict[int, int] = {}
    state: dict[tuple[str, str], str] = {}
    out = [[e for e in emissions if e.table not in CDC_TABLES] for emissions in days]
    for seq, change in enumerate(sorted(changes, key=lambda ch: (ch.at, ch.order)), start=1):
        seq_of[change.order] = seq
        previous = state.get((change.table, change.key))
        if change.row is None:
            if previous in (None, "delete"):  # pragma: no cover - programming error
                raise AssertionError(f"delete of a missing {change.table} key {change.key}")
            op = "delete"
        else:
            op = "insert" if previous in (None, "delete") else "update"
        state[(change.table, change.key)] = op
        row = dict(change.row) if change.row is not None else _tombstone(change.table, change.key, change.at)
        row[CHANGE_OP] = op
        row[CHANGE_SEQ] = seq
        if change.arrival <= config.days:
            out[change.arrival - 1].append(Emission(change.arrival, change.table, row))

    fixtures = [
        CdcFixture(
            "reinsert",
            cdc.reinsert_day,
            {
                "customer_id": CDC_REINSERT_CUSTOMER,
                "inserted_at": reinsert[0].at,
                "deleted_at": reinsert[1].at,
                "reinserted_at": reinsert[2].at,
                "old_segment": old_segment,
                "new_segment": first.segment,
                "change_seqs": [seq_of[ch.order] for ch in reinsert],
            },
        ),
        CdcFixture(
            "same_second",
            cdc.same_second_day,
            {
                "customer_id": CDC_SAME_SECOND_CUSTOMER,
                "changed_at": same.updated_at,
                "segment": same.segment,
                "city": same.city,
                "change_seqs": [seq_of[ch.order] for ch in same_changes[1:]],
            },
        ),
        CdcFixture(
            "late_delete",
            late_delete.arrival,
            {
                "customer_id": CDC_LATE_DELETE_CUSTOMER,
                "deleted_at": late_delete.at,
                "source_batch_date": config.date_of(cdc.late_delete_day).isoformat(),
                "arrival_batch_date": config.date_of(late_delete.arrival).isoformat(),
                "change_seq": seq_of[late_delete.order],
            },
        ),
    ]
    return out, fixtures


# --------------------------------------------------------------------------------------
# Batches and ground truth
# --------------------------------------------------------------------------------------


def dumps_row(row: dict[str, Any]) -> str:
    return json.dumps(row, ensure_ascii=False, separators=(",", ":"))


def to_cents(text: str) -> int:
    negative = text.startswith("-")
    whole, _, frac = text.lstrip("-").partition(".")
    cents = int(whole) * CENTS_PER_UNIT + int(frac)
    return -cents if negative else cents


class Truth:
    """Cumulative ground truth, counted from the rows a loader receives."""

    def __init__(self, cdc: bool = False) -> None:
        self.cdc = cdc
        self.rows = {t: 0 for t in TABLES}
        self.duplicates = {t: 0 for t in TABLES}
        self.keys: dict[str, set[str]] = {t: set() for t in TABLES}
        self.order_latest: dict[str, tuple[str, str]] = {}
        self.late_orders: set[str] = set()
        self.payments_cents = 0
        self.refunds_cents = 0
        # With [cdc]: change counts, the latest change of each key, late deletes.
        self.ops = {t: {"insert": 0, "update": 0, "delete": 0} for t in CDC_TABLES}
        self.latest_change: dict[tuple[str, str], tuple[int, str]] = {}
        self.late_deletes = 0

    def add(self, table: str, row: dict[str, Any], duplicate: bool) -> None:
        self.rows[table] += 1
        if duplicate:
            self.duplicates[table] += 1
            return
        self.keys[table].add(row[PRIMARY_KEYS[table]])
        if self.cdc and table in CDC_TABLES:
            op, seq = row[CHANGE_OP], row[CHANGE_SEQ]
            self.ops[table][op] += 1
            key = (table, row[PRIMARY_KEYS[table]])
            if key not in self.latest_change or seq > self.latest_change[key][0]:
                self.latest_change[key] = (seq, op)
        if table == "orders":
            latest = self.order_latest.get(row["order_id"])
            if latest is None or row["updated_at"] > latest[0]:
                self.order_latest[row["order_id"]] = (row["updated_at"], row["status"])
        elif table == "payments":
            if row["payment_type"] == "payment":
                self.payments_cents += to_cents(row["amount"])
            else:
                self.refunds_cents += to_cents(row["amount"])

    def summary(self, fixtures: dict[str, Any], cdc_fixtures: dict[str, Any] | None = None) -> dict[str, Any]:
        statuses: dict[str, int] = {}
        for _, status in self.order_latest.values():
            statuses[status] = statuses.get(status, 0) + 1
        result: dict[str, Any] = {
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
        if self.cdc:
            result["cdc"] = {
                "changes": {t: dict(self.ops[t]) for t in CDC_TABLES},
                # Keys whose latest change that has arrived (highest change_seq) is a delete.
                "deleted_keys": {
                    t: sorted(k for (table, k), (_, op) in self.latest_change.items() if table == t and op == "delete")
                    for t in CDC_TABLES
                },
                "late_deletes": self.late_deletes,
                "fixtures": cdc_fixtures or {},
            }
        return result


@dataclass
class Batch:
    day: int
    date: dt.date
    files: dict[str, bytes]  # relative path -> content
    manifest: bytes


def _row_sort_key(row: dict[str, Any], table: str) -> tuple[str, str, int]:
    # change_seq orders two changes of one key in the same second (only with [cdc]).
    return (row["updated_at"], row[PRIMARY_KEYS[table]], row.get(CHANGE_SEQ, 0))


def build_batches(config: Config, through: int | None = None) -> Iterable[Batch]:
    """Yield the batches of days 1..through, each with its files and manifest."""
    last = config.days if through is None else through
    sim = Simulation(config)
    truth = Truth(cdc=config.cdc is not None)
    cdc_fixtures: list[CdcFixture] = []
    if config.cdc is None:
        per_day: Iterable[list[Emission]] = (sim.run_day(day) for day in range(1, last + 1))
    else:
        all_days, cdc_fixtures = apply_cdc(config, sim)
        per_day = all_days[:last]
    for day, emissions in enumerate(per_day, start=1):
        date = config.date_of(day)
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
                if row.get(CHANGE_OP) == "delete" and row["updated_at"][:DATE_CHARS] < date.isoformat():
                    truth.late_deletes += 1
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
            # With [cdc] the simulation has already run every day.
            if name in sim.fixtures and sim.fixtures[name]["batch_date"] <= date.isoformat():
                fixtures[name] = dict(sim.fixtures[name])
        if "scd2" in fixtures:
            fixtures["scd2"]["orders"] = dict(sorted(sim.fixtures.get("scd2_orders", {}).items()))
        manifest: dict[str, Any] = {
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
        }
        if config.cdc is not None:
            manifest["cdc"] = {"tables": list(CDC_TABLES), "op_column": CHANGE_OP, "seq_column": CHANGE_SEQ}
        manifest["files"] = entries
        manifest["truth_through_batch"] = truth.summary(
            fixtures, {f.name: f.facts for f in cdc_fixtures if f.complete_day <= day} if config.cdc is not None else None
        )
        manifest_bytes = (json.dumps(manifest, indent=JSON_INDENT, ensure_ascii=False) + "\n").encode("utf-8")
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
            # mkstemp creates 0600; the batches are synthetic and public, and the
            # pipeline reads them as another user (demo/dagster/compose.dagster.yaml).
            os.fchmod(fh.fileno(), 0o644)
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
        shown = "\n  ".join(str(p) for p in conflicts[:MAX_SHOWN_CONFLICTS])
        more = f"\n  ... and {len(conflicts) - MAX_SHOWN_CONFLICTS} more" if len(conflicts) > MAX_SHOWN_CONFLICTS else ""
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
            match Path(rel).parts:  # <table>/<file>.jsonl
                case [table, _file] if table in TABLES and rel.endswith(".jsonl"):
                    pass
                case _:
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
            print(json.dumps(json_schema(), indent=JSON_INDENT))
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
        return EXIT_USAGE
    return EXIT_USAGE  # pragma: no cover


if __name__ == "__main__":
    sys.exit(main())
