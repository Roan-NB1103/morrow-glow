# Synthetic retail data generator

`generate.py` writes the demo's source data: a small retail business, simulated day by day, written as one batch per day, the way a source system's daily extract would arrive. Every value is synthetic (D005).

- Standard library only, Python 3.11 or later.
- Deterministic: the same configuration gives byte-identical files.
- Tests: 76 unit tests. On 2026-12-21 they passed locally on Python 3.11, 3.12, 3.13 and 3.14 with the same golden checksums. They do not run in CI yet: the workflow is staged in `.github/workflows-pending/demo.yml` for the founder to move. The pre-commit hook runs them.
- Change data capture (`[cdc]`, ADR-0016 stage 1): change columns and delete events on customers and products, with four fixtures. It is on in `generator.toml`; a configuration without it writes customers and products as plain rows ("Change data capture" below).
- Demand (`[demand]`): long-sellers, a long tail, holidays with more orders, a yearly swing per product and short trends. It is on in `generator.toml`; without it every order draws its products uniformly ("Demand" below).

What reads these files (dlt ingestion into Bronze, W5) is **planned, not implemented**.

## Usage

From the repository root:

```sh
# All batches of the default configuration (28 days, about 7 MB, under two seconds)
python3 demo/generator/generate.py generate --config demo/generator/generator.toml --out data/local/landing

# Only the first 3 days; run again later with a higher day to add the next batches
python3 demo/generator/generate.py generate --config demo/generator/generator.toml --out data/local/landing --through-day 3

# Check every file against its manifest
python3 demo/generator/generate.py verify --out data/local/landing

# Validate a configuration; print the configuration's JSON Schema
python3 demo/generator/generate.py check-config --config demo/generator/generator.toml
python3 demo/generator/generate.py schema
```

`data/local/` is ignored by git, so generated data is never committed.

Exit codes: 0 ok; 1 a problem (invalid configuration, conflicting files, failed verification); 2 could not run (for example, an unreadable file).

## Output

```text
<out>/SYNTHETIC-DATA.txt               label and data license
<out>/<table>/<YYYY-MM-DD>.jsonl       one table's rows in one daily batch (UTF-8, one JSON object per line)
<out>/_manifests/<YYYY-MM-DD>.json     the batch's files with SHA-256 and row counts, and the ground truth
```

A table has no file in a batch with no rows for it.

| Table | Key | Rows | Changes over time |
|---|---|---|---|
| `stores` | `store_id` | `S01` is the online store (`UTC`); the others are physical stores with an IANA time zone | none (first batch only) |
| `products` | `product_id` | name, category, `unit_price` | one price change (fixture) |
| `customers` | `customer_id` | names made of syllables, e-mail at `example.com`, `segment`, `city` | segment and city changes; one SCD Type 2 change (fixture) |
| `orders` | `order_id` | `customer_id`, `store_id`, `ordered_at`, `status`, `order_total` | `placed` → `shipped` (next day) → `delivered` (two days later), or `placed` → `cancelled` |
| `order_items` | `order_item_id` | `order_id`, `product_id`, `quantity`, `unit_price` at order time, `line_amount` | none |
| `payments` | `payment_id` | events: `payment` at checkout (some orders pay with a gift card and a card), `refund` on cancellation or return | none (events) |
| `returns` | `return_id` | one returned line of a delivered order, `refund_amount` | none |

Conventions:

- Timestamps are UTC, written as `YYYY-MM-DDTHH:MM:SSZ`.
- Money is a decimal string with two digits (`"12.50"`) in `USD`.
- Every row has `updated_at`, the moment of the change at the source.
- A row that changes is emitted again in full, with a later `updated_at`.
- With `[cdc]`, rows of `customers` and `products` also carry `change_op` and `change_seq`, and those tables get delete events ("Change data capture").

### Cases the pipeline must handle

| Case | How it appears | Ground truth |
|---|---|---|
| Updates and corrections | Order status changes; customer segment and city changes | `latest_status` per order |
| SCD Type 2 | Customer `C000001` changes segment from `standard` to `gold` at 12:00 UTC on `scd2_change_day`. That customer has two fixture orders: one at 15:00 UTC on the day before the change, and one at 18:00 UTC on the day of the change. No other change touches this customer. | `fixtures.scd2` (change time, both order IDs) |
| Price change | Product `P0001` costs 10 % more (rounded down to the cent) from 06:00 UTC on `price_change_day`. Order lines carry the price at order time. | `fixtures.price_change` |
| Late-arriving data | An order (with its lines and payments) reaches a batch 1–3 days after it was placed, with its original `updated_at`. A load that only takes rows newer than the last `updated_at` it saw misses it. | `orders.late_arrivals` |
| Duplicates | Some rows of `orders`, `order_items` and `payments` appear twice in a row in the same file | `duplicate_rows` per table |
| Time zones | Orders are in UTC; physical stores are in other time zones, so an order's local date can differ from its UTC date | — |

### Ground truth

Each manifest has `truth_through_batch`, counted from the rows written up to and including that batch:

- rows, duplicate rows, distinct rows and distinct keys per table;
- late arrivals and the latest status of each order;
- totals of payments, refunds and their difference (distinct payment IDs only);
- the fixtures whose day has come;
- with `[cdc]`, a `cdc` section (below).

Tests downstream compare their results with these numbers instead of with numbers computed by the code under test. The unit tests recompute them independently from the files.

## Determinism

- The generator has its own random number generator, SplitMix64. It does not use Python's `random` module, which only guarantees `random()` across versions.
- Each entity and decision gets its own stream, seeded from SHA-256 of the seed and a label. A change in one table does not shift the values of another.
- It uses integer arithmetic only, no floating point. It reads no clock, locale or environment.
- Without `[cdc]`, batch *j* depends only on days 1 to *j*. With `[cdc]`, deletes are placed after each entity's last activity in the whole period, so an earlier batch can depend on later days. In both cases, writing day by day with `--through-day` gives the same files as one run.

Re-running is idempotent:

- files that already exist must be byte-identical; they are verified, not rewritten;
- if any file differs (another seed or configuration), the run stops before writing anything;
- new files are written atomically, and each batch's manifest only after its data files.

`GENERATOR_VERSION` is bumped whenever the output for an unchanged configuration changes. The golden checksums in `tests/golden-small.json` catch an unintended change.

## Demand (optional)

Retail sales are uneven: a few products sell every day, most sell now and then, and the whole business sells more in holiday periods. A `[demand]` table turns this on; without it every order draws its products uniformly, as before the option existed (`tests/golden-small.json` did not change).

With `[demand]`, each order line draws its product by weight, without repeating a product in one order. A product's weight on a day is its base weight × its yearly swing × its short trend:

- **Long-sellers** (`long_sellers`): a base weight of `long_seller_weight_per_mille` of the most popular other product, a small yearly swing (up to `long_seller_amplitude_per_mille`) and no short trends. The first is `P0001`, the product of the price change fixture, so that it has lines before and after the change.
- **Long tail:** the other products are ranked at random; each has `popularity_decay_per_mille` of the base weight of the one above it, so the last ones sell only on some days.
- **Yearly swing:** each other product draws a peak day of the year and a swing of up to `seasonal_amplitude_per_mille`; its weight rises towards the peak and falls towards the opposite day of the year (a triangle wave).
- **Short trends:** on each day, a product that is not a long-seller starts a trend with chance `spike_per_mille`; for 1 to `spike_days` days its weight is `spike_uplift_per_mille` of the usual.
- **Launches** (`launch_per_mille`): on each day after the first, a new product is launched with this chance. Its row is listed that day, with `updated_at` on that day; it gets a base weight at a random rank of the long tail and its own swing and trends, and it sells from the next day.
- **Discontinuation** (`discontinue_per_mille`): on each day from the second (for a launched product, from its first day on sale), a product that is not a long-seller and not `P0002` (the product of the late-arrival and return fixtures) is discontinued with this chance; it sells no more from that day. The source has no column for it: it shows only as the end of a product's sales and, with `[cdc]`, as its delete after the last sale.
- **Holidays** (`[[demand.holidays]]` with `name`, `start` and `end` as `MM-DD`, inclusive, and `uplift_per_mille`; a period may cross the year end): the number of orders of a day in a period is multiplied by its uplift (the largest, if periods overlap), on top of the weekday pattern. All stores share one calendar.

The ranking and each product's swing and trends come from their own random streams, and the weights are integers, so the output stays byte-identical across platforms. The tests simulate one year with `[demand]` and check that the long-sellers sell on almost every day and more than any other product, that most other products have days without a sale, that holidays have more than 1.25 times the orders of ordinary days, and that a product sells more near its peak and during its trends. With uniform weights and no holidays, all five checks fail. They also simulate 120 days with launches and discontinuation and check that a launched product sells only after the day it is listed and a discontinued product only before the day it is discontinued; with every product always on sale, both checks fail.

`generator.toml` has `[demand]`: 3 long-sellers among its 60 products, and the year end (12-20 to 01-03), Golden Week (04-29 to 05-05) and summer (08-10 to 08-16) holidays. Its 28 days start on 2025-12-08 and end on 2026-01-04, so that they cover the year end. Launches (70 per 1000 days) add `P0061` to `P0063`, and discontinuation (3 per 1000 a day) ends the sales of 6 products.

## Change data capture (optional)

ADR-0016 (Proposed, decisions taken on 2026-12-14 and 2026-12-15) makes Bronze an append-only change log: every change of a source row, including deletes, is kept, and Silver and Gold apply them. Stage 1 extends this generator. A `[cdc]` table in the configuration turns it on; without it the output is byte-identical to the output before the option existed (`tests/golden-small.json` did not change).

With `[cdc]`, every row of `customers` and `products` has two more columns:

| Column | Meaning |
|---|---|
| `change_op` | `insert` for the first change of a key and for the first change after a delete, `delete` for a delete, `update` otherwise |
| `change_seq` | one sequence over both tables, in the order of the changes' source time (`updated_at`); two changes in the same second keep the order in which they were made. Unique and increasing, with gaps where a change reaches a batch after the last day, as in a database log |

A delete event has the key, `updated_at` (the time of the delete) and the change columns; its other columns are empty (`null`). The Bronze ingestion maps them to the platform's `_mg_op`, `_mg_seq` and `_mg_source_ts` ([ingestion README](../ingestion/README.md), "Bronze contract").

Deletes:

- **Random deletes**, from each entity's own random stream, at `customer_delete_per_mille` and `product_delete_per_mille`; with `[demand]`, only discontinued products are deleted. A delete is placed an hour to two days after the entity's last activity in the whole period: its own changes and every row that refers to it (a customer's orders, order lines, payments and returns; a product's order lines and returns). No row refers to an entity after its delete, so the orders, order lines, payments and returns are byte-identical to the output without `[cdc]`, and every existing customer and product row is unchanged apart from the two columns. A delete that would fall after the last day is not made. Customer `C000001` (SCD2 fixture) and products `P0001` and `P0002` are never deleted.
- **Late deletes:** `late_delete_per_mille` of the random deletes reach a batch one or two days after the day of the delete.
- With `[demand]`, a discontinued product makes its last sale before the period ends, so its delete falls inside it: `generator.toml` deletes every discontinued product (`product_delete_per_mille = 1000`), the 6 above, each after its sales. Without `[demand]`, products sell almost every day and random product deletes hardly ever happen (none did at 20, 50 or 100 per 1000).

Fixtures (the customers `CF…` never order):

| Fixture | How it appears | Ground truth |
|---|---|---|
| Delete, then re-insert | Customer `CF00001` exists from 09:00 UTC on day 1, is deleted at 10:00 UTC on `reinsert_delete_day` and inserted again at 11:00 UTC on `reinsert_day`, in another segment | `cdc.fixtures.reinsert` |
| Two changes in the same second | Customer `CF00002` changes segment, then city, both at 14:00:00 UTC on `same_second_day`; only `change_seq` orders them | `cdc.fixtures.same_second` |
| Late delete | Customer `CF00003` is deleted at 10:00 UTC on `late_delete_day`; the delete reaches the batch two days later, so changes made after it can arrive first | `cdc.fixtures.late_delete` |

With `[cdc]` each manifest also has `"cdc": {"tables": [...], "op_column": "change_op", "seq_column": "change_seq"}`, and `truth_through_batch.cdc` has, counted from the rows up to that batch:

- changes per table and operation;
- the keys whose latest change that has arrived (highest `change_seq`) is a delete;
- the number of deletes that reached a batch after the day of the delete;
- each fixture, from the batch in which all its events have arrived.

`tests/small-cdc.toml` is `tests/small.toml` with `[demand]`, including launches and discontinuation, and `[cdc]`; its golden checksums are in `tests/golden-small-cdc.json`. It deletes 3 of its 5 discontinued products, 2 of them launched in the period; the other deletes would fall after the last day. The tests check, among other things, that the output without the change events and columns equals the output of the same configuration without `[cdc]`, and that every deleted product was discontinued, some after sales.

Where it stands (ADR-0016 stage 1): `generator.toml` has `[cdc]`, with the fixtures on days 10 to 20 of its 28 days (the late delete arrives on day 22). The Bronze ingestion keeps these batches as change logs (its `bronze.toml` declares customers and products `change_log`; item 2), Silver applies them with soft deletes and every version (item 3), and Gold closes a deleted customer's last window and shows a product's delete (item 4) ([dbt README](../dbt/README.md), "Change events"). The as-of reads are checked end to end on `tests/small.toml` and `tests/small-cdc.toml` ([dbt README](../dbt/README.md), "Tests").

## Configuration

`generator.toml` is the demo's configuration. `generator.schema.json` is its JSON Schema, generated from the same field list as the validator (`generate.py schema`); a test fails if the committed file is out of date.

- The schema is there so that the GUI can show a form later (ADR-0012).
- Unknown keys, booleans in place of numbers and out-of-range values are refused.
- Rates are integers per 1000, so the configuration needs no floating point.
- Changing any value changes the data.

The schema is not checked with a JSON Schema validator yet; that arrives with the ADR-0012 check script.

## Security and privacy

- **No real data:**
  - every record is synthetic;
  - names are made of syllables;
  - e-mail addresses use the reserved domain `example.com` (RFC 2606).
- **Labels:** the output and every manifest are labeled synthetic and carry the data license.
- **Files:** the generator writes only under `--out`, and refuses to write through a symbolic link.
- **Bounded size:** the configuration's maximum values cap the work.

## Limitations

- The Bronze ingestion of these batches is in [`../ingestion/`](../ingestion/). The incremental load is planned (W5), not implemented.
- Planned for later deliverables, not built yet:
  - records with prompt-injection text for the MCP exfiltration fixture (W11);
  - a bring-your-own-data path (W13).
- Lint (`ruff`, settings in `demo/ruff.toml`) and strict type checks (`mypy --strict`) were run locally and pass, but are not in CI.
