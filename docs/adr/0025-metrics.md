# ADR-0025: Metrics: defined once, explored and added on the screen

- Status: Proposed (2026-12-30). Scope, charts, filters, the meaning of revenue, the shape of the API and "people can define a metric on the screen" are the founder's decisions of 2026-12-30 (roadmap "Re-plan 2026-12-30"). The rest is the agent's proposal.
- Date: 2026-12-30
- Deciders: founder
- Related: closes D004; ADR-0012 (GUI editing), ADR-0013 (dbt-oss), ADR-0021 (environments), ADR-0023 (Light), ADR-0024 (SQL editor); threat model TM-C10, TM-D1, TM-E6

"Tested" below means tried on 2026-12-30 with dbt-oss 2.0.15, MetricFlow 0.214.0 and DuckDB 2.0.1 on the demo's data; everything else is design.

## Context

The Metrics screen shows a recorded result (`golden/demo.json`). People need metrics that are defined once and give the same number everywhere, a screen to look at them by time and by dimension, and a way to add their own, also on a Gold table that they made in the SQL editor.

## Decision

1. **Engine: MetricFlow 0.214.0, as a library in the service `model-editor`.** It reads the `semantic_manifest.json` that `dbt parse` writes and only makes SQL; it gets no database connection. The SQL runs where the editor's does: a closed DuckDB session with the read-only principal, one process per query (ADR-0024, decision 3). No new container and no new port. Tested: the recorded golden results are met exactly (demo with the payment day below; small and small-cdc with the order day, which is the same day there).
2. **The project's metrics live in the dbt project,** in dbt's current metrics format, in the YAML of the table that they measure (`_gold_models.yml`): `gross_revenue`, `returned_amount`, `total_revenue`, `order_count`, `average_order_value`.
3. **What the revenue metrics mean** (founder, 2026-12-30). Orders whose latest status is `cancelled` are left out. Returns are subtracted on the day of the sale, not of the refund. An order counts on the day on which its payment was completed; an order that is not fully paid does not count.
   - `gold.fct_order_items` gains `payment_completed_at` (timestamptz) and its date in the store's time zone, `payment_completed_date_local`, as it has `ordered_at` and `order_date_local`. Both may be empty.
   - *Paid* at a moment: the payments up to it minus the refunds, from `silver.payments` (`paid_at`), only in the order's currency. *Owed* at a moment: `order_total` minus the `refund_amount` of the lines returned up to it, from `silver.returns` (`returned_at`). Deleted rows are left out (from `refund_amount` of the same table too, which counts deleted returns today; no source deletes returns yet); events of the same moment are taken together. The payment is completed at the first moment at which *paid* is above zero and at least *owed*. Later refunds do not undo it. If there is no such moment, the columns are empty.
   - So an order of 100 that is paid with 60, has a line of 40 returned and refunded and then gets the last 40 counts on the day of those 40, with 60 of revenue. A refund *without* a return does not lower what is owed. An order returned in full before it was paid never counts.
   - Known limit: if an order is only partly paid and its return is recorded before the refund for it, the day of the return counts, which may be too early: at that moment the data cannot be told from a return credited against the rest of the price.
   - Tested on generated data: in all three data sets the moment equals `ordered_at` for every order (demo: 5,740 orders, 435 of them paid with two payments, 210 returns), so every golden value stays. Tested by hand-made cases: two payments on different days (the later one counts), part payment, no payment, overpayment, another currency, a deleted payment, a time that is the day before in the store's zone, and eight orders with refunds and returns before completion.
   - The revenue metrics leave out lines where the column is empty, in the definition itself.
4. **A person's metric is a filled-in form, not SQL.** The form asks for a name and label, a Gold table, a calculation (sum, number of rows, number of different values, smallest, largest) with its column, a date column, the unit, the dimensions and fixed filters. A calculation such as `price * quantity` is written as a column of a saved Gold model, in the SQL editor.
   - *A table that the project declares for metrics* (at first `gold.fct_order_items`): its dimensions are given. The date column starts with the payment day, and the form starts with the filter "Order status is none of: cancelled", which the project's YAML names for this table; the person sees it and may remove it.
   - *Any other built Gold table, so also a person's own saved model:* **date column:** the columns of type `DATE`; chosen for the person only when there is exactly one; without one the form says to add one to the model (`local_date()`). **Dimensions:** the person ticks columns of type text or yes/no; none is ticked for them. **Links:** a column named like the key of a declared dimension table (`store_id`, `product_id`, `customer_version_id`) is offered as "is this the store of `gold.dim_store`?". Only a confirmed link gives Store, Store type and so on, because an equal name proves nothing.
   - *A table for which the project's YAML already declares a primary key or a dimension* (such as `gold.dim_store`) keeps both, under their own names; only what is missing is generated. A second key stops MetricFlow for every metric (tested).
   - Sums need whole-number or decimal columns, so amounts stay exact. An amount of money names the column with its currency.
5. **Where it is stored.** One JSON file per metric, `metrics/NAME.json`, in the volume `user-models`; the definition that a save replaces is kept in `metrics/previous/`, and the form says before saving that it replaces one, both as the SQL editor does. The service makes the dbt YAML from it in a temporary copy of the project, and only there. **The pipeline never sees a person's metric,** so saving one needs no reload, works during a run and cannot stop a run.
   - The YAML must be merged into the table's own entry. Tested: a second file for the same model is refused (`dbt1005`); a top-level simple metric passes dbt and then stops MetricFlow for *every* metric.
   - A saved model enters this copy with its columns and a stub (`select 1`) instead of its SQL, so an error in its SQL does not matter here (tested).
   - The YAML holds only checked identifiers. Label, description and filter values stay in the JSON file. Tested: dbt evaluates templates in labels and descriptions, and `{{ env_var(…) }}` there returned the variable's value.
   - The generated entity is `gold_orders` for `gold.orders` and a dimension is `col_month` for the column `month`; without the prefix, columns named `week`, `month` or `store` fail (tested). MetricFlow splits names at `__`, so a table or column with `__` in its name cannot be used, and the form says so.
   - The metric itself is `own_NAME` there. Without the prefix, allowed names such as `store`, `order` or `select` fail with raw errors of MetricFlow or DuckDB; with it, 24 such names, `time` and `a__b` among them, gave the right values (tested). The API and the screens show only NAME.
6. **One bad definition stops only itself.** A save is refused unless dbt parses the copy (exit status 0; it can write a manifest although it failed, tested), MetricFlow starts, and the metric compiles and `EXPLAIN`s with each of its dimensions. dbt alone misses wrong columns, filters and date columns (tested). One that fails later is listed with its `problem` and cannot be queried.
   - *A save* tries the new definition together with those known to be good: one `dbt parse`, about 0.5 s also with 200 metrics (tested).
   - *At start and after a change of a saved model* the project's own are loaded first, then all of people's together. Only if that fails is the bad one searched, by halves: 1 bad of 60 took 11 calls and 5.5 s, 3 of 60 took 29 calls and 16 s, 1 of 200 took 17 calls and 11.4 s; one at a time, 60 took 33 s (tested, outside the container). The search does not hold the lock of the requests, so the editor and the good metrics keep working; until it ends, a metric not yet known to be good says that it is being checked.
   - The result is stored by the content of the definition, its table's columns, the project and the engine's version, so a bad one is not searched again until one of them changes. People can have at most 200 metrics.
   - The working engine is replaced only by a complete one. A saved model that a metric uses cannot be deleted.
7. **An old table is not passed off as current.** The pipeline leaves a saved model with a problem out, and its table stays with the last rows (ADR-0024); a changed model has its old rows until the next run. A metric on such a table still answers, with a warning: `table_left_out` with the model's problem, or `table_behind` when the model, or a saved model that it reads, was saved after the table was last built.
8. **The API is made to last** ([interfaces](../architecture/interfaces.md)): `GET /api/v1/metrics` becomes the list of definitions and `POST /api/v1/metrics/query` gives values. Metrics, dimensions and filters are lists, although v0.1.0 takes one metric and at most one dimension; what differs between metrics (unit, days with data, completeness, warnings) is given per metric. After this change only optional fields and new values are added; anything else goes to `/api/v2`. Tables and dimensions are named by schema, table and column (`gold.dim_store.store_id`), never by a prefix or by MetricFlow's own names, so the engine can be replaced.

## Rules against plausible but wrong numbers

| Trap | Rule |
|---|---|
| Two stores are both named "Ulviwick store" (S03, S05); by name, five stores become four | group and filter by key, show the name as label; equal labels get the key added |
| MetricFlow's own period option widens 10–20 December to whole weeks or months (367,998.02 or 703,560.27 instead of 284,909.19) | never use it; the period is a filter on the day. Tested for day, week, month, quarter and year: the parts add up to the exact total |
| The last day, week or month is only partly in the data and looks like a collapse | each point says whether it is `complete`; see below |
| MetricFlow evaluates a filter as a template: the value `{{ 7*7 }}` becomes `49` | values are bound parameters of DuckDB; the template holds only the names `$mg_0`, `$mg_1`, … Tested with 12 hostile values: the SQL text is the same for all, and each matches only itself |
| `not in` drops rows without a value | "none of" keeps them; "no value" can be chosen in both |
| A `ratio` metric divides as floating point | not used: the project's average is a `derived` metric with whole-number arithmetic, rounded half up to cents |
| MetricFlow's join over validity periods gives other customer segments (89,572.92 instead of 90,364.03 for gold) | join by `customer_version_id` only; the customer key and the validity columns are not declared |
| Orders per category add up to 9,515, but there are 5,570 orders | the total and each part are computed on their own, never added up |
| Two currencies in one sum | money is always also grouped by currency; more than one is an error, unless a filter leaves one |

**Which days are complete.** The first and last date in a table do not say so: the demo's data ends on 2026-01-04 at 23:56 UTC, so 5 January has only the 30 lines of the store in Tokyo (2,374.76, against 42,003.08 on the 3rd), and 4 January is cut off in every store. A day is complete when it began after the data's first moment and ended before its last one, in the time zone of *every* store:

- A table that the project declares for metrics names the moment behind its date column (`payment_completed_at`) in the YAML. In the demo, 9 December to 3 January are complete (tested).
- Another table has only dates. There the first two and the last two dates count as incomplete, because time zones can spread one moment over two dates. The same range results for `gold.orders` of the demo (tested). For a table of one time zone this is one day too careful.
- "Last 7, 30 or 90 days" end on the last complete day. "All", a year and own dates show the incomplete ones too, marked.
- This sees where the data ends, not a gap inside it or orders that arrive late.

## Security

- People send names, dates and values. Names are looked up in lists, dates are parsed, values are parameters. No text of a person reaches a template, YAML or SQL (TM-C10); the session is TM-D1's.
- "Open in SQL editor" is the one place where values are written into SQL, as quoted text, for the person to run as their own query under the editor's checks. The quoting is not built yet; it gets the same hostile values as a test.
- `dbt parse` runs without a database, without secrets and with the usage statistics off (`DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false`), as the editor already does. MetricFlow's code imports no network library (checked in the installed source).
- Local mode only, no approval, as ADR-0024. Each save and delete is an audit line.

## Licenses and pins

Added to the pipeline image, about 22 MB unpacked (measured): `metricflow` 0.214.0 (Apache-2.0), `rapidfuzz` 3.14.7 (MIT), `more-itertools` 10.8.0 (MIT), `importlib-metadata` 9.1.0 (Apache-2.0), `zipp` 4.1.2 (MIT). `importlib-metadata` stays below 10, because 10 brings `lazy-importer` 0.1.0, whose package names no author or repository; the demo's golden result was met without it. Wheels exist for x86-64 and arm64. MetricFlow was AGPL, then BSL, before Apache-2.0: the license is checked at every upgrade, and never go below 0.209.0. Its use as a library has no promise of stability, so a contract test runs our definitions against the pinned version.

## Left for v0.2.0

Charts saved as reports, pivots, comparisons, several metrics in one chart; averages and ratios defined by people; trying a metric before saving it; an "other" group; search in long value lists; numeric conditions and OR groups in filters; the read-only MCP on this API; metrics per environment (with ADR-0021).

## Consequences

- About 36 MiB more resident memory in `model-editor` (measured outside the container; measured inside before Accepted).
- The answer of `GET /api/v1/metrics` changes incompatibly, once. Only our own page and tests use it.
- With late payments, past days can still change, as they already do with late returns and cancellations.
- Backup must cover `metrics/` together with the saved models (ADR-0024).

## Alternatives

- *Our own SQL compiler* (300 lines, tried): about 30 MiB less, stops on duplicate keys, exact decimals. But we would maintain what MetricFlow does, and `GRAND_DESIGN.md` names it as the authority for definitions. Kept as the fallback: the API and the YAML do not depend on the engine.
- *Other semantic layers:* license (AGPL-3.0), no reading of dbt's current format, or a second server.
- *People's metrics inside the pipeline's dbt project:* a save would reload the code location, and a bad one could stop runs.
- *A free SQL expression in the form:* text that must be checked again; the SQL editor already does this for a model's columns.
- *Widening the period to whole weeks:* simpler for MetricFlow, but a year would then contain days of its neighbours.

## Validation

Before Accepted: the golden results in the real image; every metric with every dimension against direct SQL by key; the traps above as tests, with 4 and 5 January of the demo; the payment cases as dbt unit tests; that the time of a table's newest Iceberg snapshot shows a model saved after its last build; a metric on a person's own model from form to chart, beside a definition broken on purpose; the whole path in a browser on the real stack; memory in the container.
