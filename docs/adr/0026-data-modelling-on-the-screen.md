# ADR-0026: Data modelling on the screen: own Silver tables and own pipelines

- Status: Proposed (2026-12-30). That people make and save their own Silver tables from Bronze and their own pipelines in v0.1.0, and that runs are started by hand until v1.0.0, are the founder's decisions of 2026-12-30 (roadmap "Re-plan 2026-12-30"). The design below is the agent's proposal.
- Date: 2026-12-30
- Deciders: founder
- Related: changes ADR-0024 (decision 2: SQL that reads Bronze); ADR-0012 (GUI editing), ADR-0013 (`mg_writer` cannot drop a table), ADR-0016 (change log, soft deletes), ADR-0021 (environments), ADR-0023 (Light)

"Tested" means tried on 2026-12-30: SQL on the running demo's Iceberg tables with the read-only principal; builds with dbt-oss 2.0.15 on a local DuckDB file; Dagster 1.13.33 in the pipeline image with the real Bronze asset and stand-ins for the dbt models. What was tested on a running stack is in "Validation".

## Context

Someone who learns data modelling must make a clean table from raw rows. Bronze keeps every version of a row and the source's repeated rows: `bronze.raw_orders` has 16,462 rows for 5,740 orders, and a plain sum of `order_total` is 2,527,032.59 instead of 880,074.43. A wrong model must not give such a number silently.

## Decision

### Own Silver tables

1. **SQL that reads Bronze is saved as Silver.** The person is not asked for a layer. `create table gold.x as … from bronze…` is refused: Gold reads Silver.
2. **It reads exactly one Bronze table and nothing else, row by row.** The same table may appear several times. No other table, no `GROUP BY`, no aggregate function; window functions may only rank or take the first, last, smallest or largest value. A join or a sum is the next model, which reads the new Silver table. dbt's guide has the same rule for staging models: one per source table, no joins, no aggregations. The refusal names the two steps.
3. **The person names the key: which columns identify one row.** It is a field beside the SQL (`key`), required for SQL that reads Bronze, with a proposal. A key column is a column of the Bronze table under its own name, not one that the loader adds (`_mg_…`, `_dlt_…`), and its values are the table's. Tested why: with an invented key (`row_number()`, `uuid()`) or the file's line number, all 16,462 rows pass a test for unique keys.
4. **The generated model checks the key itself.** The person's text is stored unchanged; the dbt file wraps it:

   ```sql
   select * from (
   <the person's SQL, the table name as source()>
   ) as mg_model
   qualify case
       when <a key column is null> then error('mg_key_null')
       when count(*) over (partition by <key>) > 1 then error('mg_key_twice: ' || <key>)
       else true
   end
   ```

   So saving, a pipeline run and a run of this table alone all refuse repeated keys, and the table keeps its rows from before. dbt's `unique` test alone is not enough. Tested: it fails only after the wrong rows are in the table, and a following run of the Gold table alone succeeds with 2,527,032.59. `not_null` and, for one column, `unique` are written too, as the convention that people should know.
5. **A save compares the result with the project's own way of reading this table.** The check of the key cannot see an old version, a filter in the wrong place or a key that is too fine. So the service makes the draft of decision 6 for the same key and compares. These are warnings, because each can be intended; they stay visible on the table until the next save:

   | Code | Example | Tested |
   |---|---|---|
   | `key_finer` | key `order_id, status`: 16,206 rows for 5,740 different `order_id`; sums count an order several times | found |
   | `key_coarser` | key `customer_id`: 699 rows for 5,740 `order_id` | found |
   | `not_newest` | the oldest version kept: 5,581 rows differ in `status`; `where status <> 'cancelled'` before the deduplication: 170 rows | found |
   | `deleted_rows` | 12 customers deleted at the source stay, without `is_deleted` | found |

   Correct drafts of all seven tables gave no warning. The comparison took 0.02 to 0.2 s. A column is compared when it keeps its Bronze name; the answer names the columns that were not. The answer always says "5,740 rows for 5,740 `order_id`; Bronze has 16,462 rows".
6. **A draft to start from.** "New Silver table" on a Bronze table proposes key, version column, types and name and writes ordinary, commented SQL into the editor. From there it is the normal *Run* and *Save*. For a change log (ADR-0016) it has two steps: the newest change decides whether the row is deleted, the newest change that is not a delete gives the values. Tested: for all seven tables the draft equals the project's Silver table in both directions, over the columns that both have. The key is the text or whole-number column that is never empty and has the most different values, `id` and `*_id` first; the person confirms it, because in `raw_returns` three columns fit equally well.
7. **The name is new.** `silver.orders` is the project's and stays refused; the draft proposes `silver.my_orders`. A second Silver table of one source departs from dbt's one-per-source rule on purpose, for learning, and the page says which table the project already makes. "Compare with silver.orders" writes an ordinary query that shows the rows that differ.
8. **Each run computes the table again from all of Bronze** (`mg_refill`, ADR-0024 decision 6), so late rows are right without a rule about "new" rows. Measured: 1.6 million raw rows in 0.9 s with 1 GB of memory (local storage, not Iceberg).

### Own pipelines

9. **A pipeline is a name and the tables that it brings up to date.** `retail_daily` stays: it is the project's, builds everything, every saved table included, and cannot be edited. Own pipelines are additional and narrower.
10. **Stored as one file,** `pipelines/NAME.json` in the volume `user-models`: `{"tables", "include_upstream", "load_new_data"}`. `tables` holds only the targets; what they read is worked out at each run, so a step added later joins by itself. `load_new_data` loads all Bronze tables or none, because the loader cannot load one alone (tested).
11. **No Dagster definition is made.** A run is a run of `retail_daily` limited to the pipeline's tables, as a run of one table is today, with a tag that names the pipeline. So a save needs no reload and works during a run, and a broken pipeline cannot stop another one. Tested why: one generated job that names a missing table makes *every* job unloadable, `retail_daily` too; the same missing table in a limited run is refused for that run only. The tests of the chosen tables run too, which is Dagster's default when no checks are named (tested).
12. **Nothing is left out silently.** When a table of the pipeline, or one that it needs, is gone or left out, the pipeline shows a `problem` and does not start. A table that a pipeline names cannot be deleted before the pipeline is changed. Without `include_upstream` or `load_new_data` the form says that the tables are used as they are.
13. **One run at a time,** as today (the queue's `max_concurrent_runs: 1`); a second one waits, and the card says so. Two pipelines may contain the same table.
14. **No schedule until v1.0.0.** The form shows it greyed out, "Planned for v1.0.0". A schedule needs a definition in Dagster; it comes then, with a loader that checks each file alone.

## Limits

- **A failing table of a person makes `retail_daily` show Failed** and start again up to twice, only for what failed. The project's tables are built all the same (tested with dbt: only what reads the failed table is skipped). The screen names the table.
- **Full loads:** a key that a newer full load no longer has is deleted in the project's Silver, but not by the generated SQL. The demo has no full load; the draft and the save warn (`full_load`) when the table holds one. A full load that comes after the save is not noticed.
- Loads without a commit record are left out by the project, not by the generated SQL. The demo has none.
- The comparison of decision 5 is made at the save. Later loads are covered by the check of the key only.
- When the very first build of a table fails, an empty table is left (tested on local DuckDB). The save has tried the same SQL before, so this needs a load in between.
- An error text can hold a key's value, for example an e-mail address when that is the key. It goes to the run's log, which only the local user sees.
- The drafts copy names and e-mail addresses. The demo's are synthetic; for own datasets the choice belongs to the form of v0.2.0.
- The backup holds the SQL, the keys and the pipelines, not the dbt models made from them (`build/`): an archive is not authenticated, and dbt runs those templates with the writer's credentials. The editor makes them again from the SQL, with every check; one that fails is named in its log and left out.

- A computed key is found by its name in the SQL (`… as order_id`, `* replace`, `* rename`, `t(order_id)`). A `union` can still give a column another value by its place; then the values must exist in Bronze and be unique.
- In a change log whose deletes have no time, a delete sorts as the oldest change and is not seen. The ingestion refuses such a row today; datasets of v0.2.0 need a rule.
- The platform's own Bronze table, `mg_load_commits`, gets no draft: its row is a load and a table, not a row of a source.
- The pipeline form does not ask before a page is left with unsaved choices.

## Not in this step

Loading new data into Bronze, replacing the project's models, incremental models and history (SCD2) from a form (v0.2.0); renaming a pipeline; schedules (v1.0.0). When environments come, saved tables and pipelines move to dev together (ADR-0021).

## Alternatives

- *Only dbt's tests as the gate:* least code, but wrong rows reach the table (decision 4).
- *Deduplicate for the person:* right counts, but it hides the lesson and changes SQL behind the person's back.
- *Refuse instead of warn in decision 5:* a history table or a filtered table is a sound model, and refusing would forbid it.
- *Joins of several Bronze tables:* fewer steps, but every model would repeat the deduplication, against dbt's rule.
- *One Dagster job per pipeline:* needed for schedules only. Without them it adds a reload of 5 to 6 s, a second place that works out the tables, and the risk in decision 11.
- *dbt selectors or tags as the stored form:* no place for `load_new_data`, and a change needs a `dbt parse`.
- *Each table in one pipeline only, not in `retail_daily`:* tables could end up built by nothing.

## Validation

Done on 2026-12-30 on the running demo, in a browser and through its routes:

| What | Result |
|---|---|
| Draft, save, build and compare `silver.my_orders` | 5,740 rows; no row differs from `silver.orders` |
| All seven drafts against the project's Silver | no row differs |
| 17 wrong models of decisions 3 and 5 | each refused or warned about as written there |
| A key that repeats only after the save | the run fails, the table keeps its 5,740 rows, the pipeline's other tables are built |
| Composite key | saved with `key_finer`, built |
| Own pipeline: with upstream, without, with loading | 2, 1 and 10 tables, as the page lists |
| A table that is gone | both pipelines that need it do not start (`pipeline_problem`); `retail_daily` succeeds |
| *Cancel* at four moments of a run with loading | row counts unchanged, the next run succeeds |
| `build/` removed, as after a restore | made again at the start; the code location waits for it |

The list that was asked for: save, build and rebuild an own Silver table, with a repeated key added in between (Iceberg keeps the old rows); the equality of all seven drafts; each wrong model of decisions 3 and 5; a composite key; a pipeline with and without upstream and loading, whose built tables equal the list on the card and whose tests ran; a pipeline with a missing table beside a working `retail_daily`; the whole path in a browser.
