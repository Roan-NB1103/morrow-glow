# Synthetic retail data generator

`generate.py` writes the demo's source data: a small retail business, simulated day by day, written as one batch per day, the way a source system's daily extract would arrive. Every value is synthetic (D005).

- Standard library only, Python 3.11 or later.
- Deterministic: the same configuration gives byte-identical files.
- Tests: 37 unit tests. On 2026-12-11 they passed locally on Python 3.11, 3.12, 3.13 and 3.14 with the same golden checksums. They do not run in CI yet: the workflow is staged in `.github/workflows-pending/demo.yml` for the founder to move.

What reads these files (dlt ingestion into Bronze, W5) is **planned, not implemented**.

## Usage

From the repository root:

```sh
# All batches of the default configuration (28 days, about 6 MB, under a second)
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
- the fixtures whose day has come.

Tests downstream compare their results with these numbers instead of with numbers computed by the code under test. The unit tests recompute them independently from the files.

## Determinism

- The generator has its own random number generator, SplitMix64. It does not use Python's `random` module, which only guarantees `random()` across versions.
- Each entity and decision gets its own stream, seeded from SHA-256 of the seed and a label. A change in one table does not shift the values of another.
- It uses integer arithmetic only, no floating point. It reads no clock, locale or environment.
- Batch *j* depends only on days 1 to *j*. Writing day by day with `--through-day` gives the same files as one run.

Re-running is idempotent:

- files that already exist must be byte-identical; they are verified, not rewritten;
- if any file differs (another seed or configuration), the run stops before writing anything;
- new files are written atomically, and each batch's manifest only after its data files.

`GENERATOR_VERSION` is bumped whenever the output for an unchanged configuration changes. The golden checksums in `tests/golden-small.json` catch an unintended change.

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

- dlt ingestion, Bronze tables and the incremental load that use these batches are planned (W5), not implemented.
- The data license (CC0-1.0) is a candidate until the founder confirms D005: see [`DATA-LICENSE.md`](DATA-LICENSE.md).
- Planned for later deliverables, not built yet:
  - records with prompt-injection text for the MCP exfiltration fixture (W11);
  - a bring-your-own-data path (W13).
- Lint (`ruff`, settings in `demo/ruff.toml`) and strict type checks (`mypy --strict`) were run locally and pass, but are not in CI.
