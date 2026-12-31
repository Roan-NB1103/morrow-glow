# ADR-0025: Metrics: defined once, explored and added on the screen

- Status: Proposed (2026-12-30). Scope, charts, filters, the meaning of revenue, the shape of the API, "people can define a metric on the screen", saving one chart, a table's meaning as a step of its own, and averages and ratios in v0.1.0 are the founder's decisions of 2026-12-30. The rest is the agent's proposal.
- Date: 2026-12-30
- Deciders: founder
- Related: closes D004; ADR-0012 (GUI editing), ADR-0013 (dbt-oss), ADR-0021 (environments), ADR-0023 (Light), ADR-0024 (SQL editor), ADR-0026 (own Silver tables, planned); threat model TM-C10, TM-D1, TM-E6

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
4. **Two steps: first what a table means, then its metrics.** The meaning belongs to the table and all its metrics use it; asked inside each metric, two metrics of one table could disagree about the same column.
   - **The meaning** (a form on the table) has the *key* (the columns that identify one row, or none), one *date column*, the *columns to group by* and the *links* to other tables. It can be given to every built table that a person saved, Silver or Gold. The project declares the meaning of its own Gold tables in its YAML (all but `gold.dim_date`); people see it and cannot change it, so nobody can add a second key, which stops MetricFlow for every metric (tested).
   - **It is proposed and never assumed.** What the data shows can be chance: in the demo `dim_store.timezone` and `dim_date.day_of_month` are unique too (measured).

     | Part | Proposed | Checked when saving |
     |---|---|---|
     | key | the key that the saved model has (ADR-0026); else the columns that are unique and never empty now, none chosen | unique and never empty |
     | date column | chosen only when there is exactly one column of type `DATE`; without one the form says to add one to the model (`local_date()`). It may be left out: other tables can then link to this one, but it has no metrics | type `DATE` |
     | group by | columns of type text or yes/no, none ticked; whole numbers can be ticked too | type |
     | links | a column of the same type as another table's one-column key, all of whose values are found there; the same name first; none ticked | the same type; the form says how many rows find no partner (they are "no value") |

   - One link per target table, and none to the table itself. Tested: with two, grouping fails; with a link to itself, MetricFlow silently groups by the row's own column. Different types either fail or match by chance (tested).
   - **A repeated key in a linked table gives wrong sums without an error** (tested: 700,958.40 instead of 506,393.37). Data changes after the save, so every query that uses a link also counts the repeated keys of that table, in the same statement, and answers `key_not_unique` instead of a number. The count took 6 ms for 11,582 rows (measured, local file).
   - **A metric** is then a short form, not SQL: name and label, the table, a calculation (sum, average, number of rows, number of different values, smallest, largest) with its column, the unit and fixed filters; or a ratio of two metrics (decision 10). `price * quantity` is written as a column of a saved model, in the SQL editor. On `gold.fct_order_items` the form starts with the filter "Order status is none of: cancelled", which the project's YAML names; the person sees it and may remove it.
   - Sums and averages need whole-number or decimal columns, so amounts stay exact. An amount of money names the column with its currency.
   - **When something changes.** A saved model can only gain columns (ADR-0024), so its meaning stays valid. A change of the meaning reaches all metrics of the table at once: before saving, the form names the metrics and charts whose numbers a new date column changes. Taking away what a metric's filter or another table's link needs is refused, with their names. A saved model cannot be deleted while a metric uses it or a table links to it; otherwise its meaning goes with it.
5. **Where it is stored.** One JSON file each, `meanings/SCHEMA/NAME.json`, `metrics/NAME.json` and `charts/ID.json`, in the volume `user-models` of the saved models, under the same backup. The text that a save replaces is kept in `previous/`, and the form says before saving that it replaces one, both as the SQL editor does. The service makes the dbt YAML from the files in a temporary copy of the project, and only there. **The pipeline never sees them,** so saving needs no reload, works during a run and cannot stop a run.
   - **Two tabs:** every file has a `version`, a hash of its content. A save sends the version that it opened; when another one is stored, it is refused (`changed_meanwhile`) and nothing is lost. The same save again changes nothing.
   - The YAML must be merged into the table's own entry. Tested: a second file for the same model is refused (`dbt1005`); a top-level simple metric passes dbt and then stops MetricFlow for *every* metric.
   - A saved model enters this copy with its columns and a stub (`select 1`) instead of its SQL, so an error in its SQL does not matter here (tested).
   - The YAML holds only checked identifiers. Label, description and filter values stay in the JSON file. Tested: dbt evaluates templates in labels and descriptions, and `{{ env_var(…) }}` there returned the variable's value.
   - The generated entity is `gold_orders` for `gold.orders` and a dimension is `col_month` for the column `month`; without the prefix, columns named `week`, `month` or `store` fail (tested). MetricFlow splits names at `__`, so a table or column with `__` in its name cannot be used, and the form says so.
   - The metric itself is `own_NAME` there. Without the prefix, allowed names such as `store`, `order` or `select` fail with raw errors of MetricFlow or DuckDB; with it, 24 such names, `time` and `a__b` among them, gave the right values (tested). An average is two metrics there, `own_NAME` (the sum) and `filled_NAME` (the number of values); a ratio is none. The API and the screens show only NAME. In the statement the value has a fixed column name that no person can give: with NAME there, a metric named `store` grouped by the store returned the store's ID as its value (found in the review of the PR, tested).
6. **One bad definition stops only itself.** A save is refused unless dbt parses the copy (exit status 0; it can write a manifest although it failed, tested), MetricFlow starts, and the metric compiles and `EXPLAIN`s with each of its dimensions. dbt alone misses wrong columns, filters and date columns (tested). One that fails later is listed with its `problem` and cannot be queried.
   - *A save* tries the new definition together with those known to be good: one `dbt parse`, about 0.5 s also with 200 metrics (tested).
   - *At start* the project's own are loaded first, then all of people's together, each table's meaning before its metrics (a meaning with a missing date column stops MetricFlow for all, tested). Only if that fails is the bad one searched, by halves: 1 bad of 60 took 11 calls and 5.5 s, 3 of 60 took 29 calls and 16 s, 1 of 200 took 17 calls and 11.4 s; one at a time, 60 took 33 s (tested, outside the container). The search does not hold the lock of the requests, so the editor and the project's metrics keep working; until it ends, people's say that they are being checked, and saving or deleting one is refused with that reason. One that failed only because what it needs was tried after it is tried again together with that.
   - *After a save or a deletion* only those with a problem are tried again, not the ones known to be good; this holds the lock.
   - *A metric of the project with the same name*, after an update, wins. The person's keeps its file and says so, also in ratios that divide it, and can be deleted.
   - The result is not stored: a start checks again, which takes about a second when all are good. People can have at most 200 metrics.
   - The working engine is replaced only by a complete one.
7. **An old table is not passed off as current.** The pipeline leaves a saved model with a problem out, and its table stays with the last rows (ADR-0024); a changed model has its old rows until the next run. A metric on such a table still answers, with a warning: `table_left_out` with the model's problem, or `table_behind` when the model, was saved after the table was last built, or a saved model that it reads was saved after either of the two was built. After a restore from a backup every own table says so until its next run, because the restored files are new.
8. **The API is made to last** ([interfaces](../architecture/interfaces.md)): `GET /api/v1/metrics` becomes the list of definitions and `POST /api/v1/metrics/query` gives values. Metrics, dimensions and filters are lists, although v0.1.0 takes one metric and at most one dimension; what differs between metrics (unit, days with data, completeness, warnings) is given per metric. After this change only optional fields and new values are added; anything else goes to `/api/v2`. Tables and dimensions are named by schema, table and column (`gold.dim_store.store_id`), never by a prefix or by MetricFlow's own names, so the engine can be replaced.

9. **A person can save a chart** (founder, 2026-12-30): one metric with its settings, under a name, listed on the Metrics page and opened again in Explore.
   - **It holds the settings and never rows, values or SQL:** name, metric, grain, period, dimension, filters (with the keys that the person chose) and chart type. Opening it asks for today's numbers.
   - **Period:** "last 7, 30 or 90 days" is stored as such and moves with the data (complete days only, as below); "all" grows with it; a year and own dates stay fixed. The form shows which it is: "Last 30 complete days, today 5 December to 3 January".
   - **Its address** is an ID that never changes; the name (1 to 80 characters, any language, used once) can be changed. At most 200 charts.
   - **What is gone is said and never dropped,** because a chart without its filter shows a bigger number that looks right:

     | Gone or changed | Opening shows |
     |---|---|
     | the metric, or it has a `problem` | the name, the settings and the reason, no number; choose another metric or delete the chart |
     | the dimension, or that of a filter | the same; the person takes it out |
     | a filter's value is no longer in the data | the chart, with that value marked "not in the data" |
     | the definition of the metric or its table | today's numbers, with "The definition changed after this chart was saved" until it is saved again |

   - A metric that charts use can be deleted; the question before it names them. If a metric of that name is defined again, they work again, with the note.
10. **Averages and ratios** (founder, 2026-12-30), marked as in development; v0.2.0 reviews them.
   - **MetricFlow computes the parts, our SQL divides them.** An average is the sum of a column divided by the number of its values; empty ones count in neither. A ratio is one metric divided by another. Not used: MetricFlow's `average` and `ratio`, which divide as floating point (tested: 1 of 172 averages was a cent off), and its joined metrics, which leave a store without refunds empty instead of 0 and divide sums over different days (tested).
   - **Exact:** both parts are whole numbers of their smallest unit (128 bits); the result has six decimal places, rounded half away from zero. Too large is an error, not a wrong number (tested). The page shows money in the currency's usual places, and more when it would otherwise read 0.00.
   - **Always from the parts:** the total, each point and each group divide their own sums; averages are never averaged. In the test data the total is 76.02, the mean of the daily averages 75.86 and that of the stores 74.89.
   - **Which metrics can be parts:** the project's and one's own sums, numbers of rows and numbers of different values. Not an average, a ratio, a smallest or a largest; that is refused.
   - **Different tables and dates:** each part counts on its own table's date; the form names both. The parts are joined by time and by the key of the dimension, "no value" included. Only dimensions that both have can be chosen, so mostly those of linked tables. Filters in Explore are on these and apply to both parts; a filter for one part only is a fixed filter in that part's own definition (cancelled orders ÷ all orders).
   - **Different data ranges:** only days inside the data of *both* tables count, in both parts, and a warning names them. Without this, sales per visitor came to 625.27 instead of 476.46, because the visits ended on 25 December (tested). A table with few rows, such as refunds, looks shorter than it is; the warning shows this too. A day is complete when it is in both.
   - **Zero and nothing:** a divisor of zero or without rows gives no value. A dividend without rows is 0; with rows whose values are all empty, it is no value.
   - **Unit:** money ÷ something else is money; everything else is a number, or a percentage if the person chooses so for two parts of the same kind. Each part must be in one currency, and two amounts of money in the same one, else `mixed_currencies`.
   - **A part changes:** the ratio follows. A part cannot be deleted, or changed into something that cannot be a part, while a ratio uses it. If a part has a `problem`, so has the ratio, and it names the part.
   - **The label** is the field `stage: "in_development"` in the definition and in the results, never text in a name. The form, the catalog and the chart show "In development" from it. The project's `average_order_value` does not have it: the golden results test it.
   - Tested: eight averages and ratios (own columns, own and project metrics, across one and two tables; by day, week, month, store, status and in total; with and without filter) against direct SQL and exact fractions: 4,672 values, none wrong. The division alone: 98,000 random pairs of seven column types, none wrong.

## Rules against plausible but wrong numbers

| Trap | Rule |
|---|---|
| Two stores are both named "Ulviwick store" (S03, S05); by name, five stores become four | group and filter by key, show the name as label; equal labels get the key added |
| MetricFlow's own period option widens 10–20 December to whole weeks or months (367,998.02 or 703,560.27 instead of 284,909.19) | never use it; the period is a filter on the day. Tested for day, week, month, quarter and year: the parts add up to the exact total |
| The last day, week or month is only partly in the data and looks like a collapse | each point says whether it is `complete`; see below |
| MetricFlow evaluates a filter as a template: the value `{{ 7*7 }}` becomes `49` | values are bound parameters of DuckDB; the template holds only the names `$mg_0`, `$mg_1`, … Tested with 12 hostile values: the SQL text is the same for all, and each matches only itself |
| `not in` drops rows without a value | "none of" keeps them; "no value" can be chosen in both |
| MetricFlow's `average` and `ratio` divide as floating point | not used: people's as in decision 10; the project's average is a `derived` metric with whole-number arithmetic, rounded half up to cents |
| A linked table with a repeated key doubles rows | counted in every query that uses the link; an error instead of a number |
| MetricFlow returns the columns in another order than asked (tested) | columns are read by name |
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
- "Open in SQL editor" is the one place where values are written into SQL, as quoted text, for the person to run as their own query under the editor's checks. Values with template marks, which the editor refuses, are written in two parts. Tested with the same hostile values.
- `dbt parse` runs without a database, without secrets and with the usage statistics off (`DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false`), as the editor already does. MetricFlow's code imports no network library (checked in the installed source).
- Local mode only, no approval, as ADR-0024. Each save and delete is an audit line.

## Licenses and pins

Added to the pipeline image, about 22 MB unpacked (measured): `metricflow` 0.214.0 (Apache-2.0), `rapidfuzz` 3.14.7 (MIT), `more-itertools` 10.8.0 (MIT), `importlib-metadata` 9.1.0 (Apache-2.0), `zipp` 4.1.2 (MIT). `importlib-metadata` stays below 10, because 10 brings `lazy-importer` 0.1.0, whose package names no author or repository; the demo's golden result was met without it. Wheels exist for x86-64 and arm64. MetricFlow was AGPL, then BSL, before Apache-2.0: the license is checked at every upgrade, and never go below 0.209.0. Its use as a library has no promise of stability, so a contract test runs our definitions against the pinned version.

## Left for v0.2.0

Dashboards (several charts together), pivots, comparisons, several metrics in one chart; the review of averages and ratios, and ratios of averages; more than one date column per table; trying a metric before saving it; an "other" group; search in long value lists; numeric conditions and OR groups in filters; the read-only MCP on this API; metrics per environment (with ADR-0021). Schedules come in v1.0.0, and phone widths are no goal before it: runs are started by hand.

## Consequences

- About 36 MiB more resident memory in `model-editor` (measured outside the container; measured inside before Accepted).
- The answer of `GET /api/v1/metrics` changes incompatibly, once. Only our own page and tests use it.
- With late payments, past days can still change, as they already do with late returns and cancellations.
- The backup takes every file that people saved from the volume `user-models` ([`archive.py`](../../deployments/compose/backup/archive.py)), and stops at a kind of file that it does not know; `meanings/`, `metrics/`, `charts/` and what they replace in `previous/` are added there. A file is at most as large as a model's SQL.
- An average or ratio reads its tables once more per part: 11 ms instead of 3 ms for the whole statement on a local file (measured); the real stack is not measured yet.
- In rare cases a person's average can differ by a cent from the project's, which rounds once, directly to cents; none of 201 values did (tested).

## Alternatives

- *Our own SQL compiler* (300 lines, tried): about 30 MiB less, stops on duplicate keys, exact decimals. But we would maintain what MetricFlow does, and `GRAND_DESIGN.md` names it as the authority for definitions. Kept as the fallback: the API and the YAML do not depend on the engine.
- *Other semantic layers:* license (AGPL-3.0), no reading of dbt's current format, or a second server.
- *The table's meaning inside each metric* (this record's first version): one form less, but the same questions for every metric, and room for contradictions.
- *Ratios as MetricFlow's `derived` metrics with our arithmetic:* all in one engine, but the zero, the common days and the currency of each part cannot be expressed, and one bad ratio could stop the engine.
- *A chart that stores its numbers:* it would show old numbers as if they were current, and copy data out of the lakehouse.
- *People's metrics inside the pipeline's dbt project:* a save would reload the code location, and a bad one could stop runs.
- *A free SQL expression in the form:* text that must be checked again; the SQL editor already does this for a model's columns.
- *Widening the period to whole weeks:* simpler for MetricFlow, but a year would then contain days of its neighbours.

## Validation

Before Accepted: the golden results in the real image; every metric with every dimension against direct SQL by key; the traps above as tests, with 4 and 5 January of the demo; the payment cases as dbt unit tests; that the time of a table's newest Iceberg snapshot shows a model saved after its last build; meaning, metric and saved chart on a person's own Gold and Silver model from form to chart; a key that is repeated by a later run; every average and ratio of decision 10 against direct SQL through the API; each row of the table in decision 9; two tabs; beside a definition broken on purpose; the whole path in a browser on the real stack; memory in the container.
