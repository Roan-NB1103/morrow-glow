# Spike: column-level lineage, comparing four approaches (W7)

Roadmap W7, founder decision of 2026-12-11 (`docs/progress/2026-12-11-m2-approval.md`, "Column-level lineage"): the project builds column-level lineage with an open source SQL parser and its own logic. This spike compares the candidates on the same hand-labelled fixtures and proposes an approach. The choice is the founder's (see "Proposal").

This is a throwaway experiment, not product code. Measured 2026-12-13 on linux/amd64.

## Acceptance test

1. Every fixture is valid DuckDB 2.0.1 SQL: it binds against empty tables of the declared columns, and the labels name exactly the output columns DuckDB returns. For the demo models, these are also the columns of the model contract. `python -m lineage check-fixtures` checks both.
2. Each analyzer runs on every fixture. For each labelled output column the harness reports one outcome:
   - **exact**: the reported sources equal the label;
   - **superset**: more sources than the label, none missing (safe for impact analysis);
   - **unresolved**: the analyzer says it cannot tell (safe, not informative);
   - **failed**: the analyzer failed on the whole query (safe, not informative);
   - **missing**: at least one labelled source is not reported (unsafe);
   - **absent**: the column itself is not reported (unsafe).
3. The result table lists, per analyzer: the outcomes for the demo models and for the DuckDB-specific SQL, control dependence separately, the size of the project's own code, and what changes with the previous major version of the library.

Result: met. All four analyzers ran on all 52 fixtures (264 labelled columns); the numbers are below and in `results/`.

## Fixtures

- `fixtures/demo/`: the 14 Silver and Gold models of `demo/dbt/`, plus the incremental form of `orders`. `fixtures/render_demo.py` replaces each macro call with the text the macro produces (first build; for `orders_incremental`, the incremental branch) and writes `schema.toml` from the Bronze source declarations and the model contracts. `--check` fails when a file is stale.
- `fixtures/duckdb/`: 24 small synthetic queries on DuckDB-specific SQL: `SELECT * EXCLUDE/REPLACE`, `GROUP BY ALL`, `QUALIFY`, lambdas and list comprehensions, struct literals and `struct.*`, `UNNEST`, `ASOF JOIN`, `PIVOT`, user-defined scalar and table macros, `COLUMNS('regex')`, lateral column aliases, JSON operators, `FULL JOIN … USING`, recursive CTEs, correlated subqueries, `DISTINCT ON`, ordered and filtered aggregates, `UNION ALL BY NAME`.
- `fixtures/holdout/`: 13 more queries (35 columns), written and committed (d96dc7c) after the other fixtures were used to develop the analyzers and before any analyzer ran on them. Their results show how the analyzers do on SQL they were not fixed for. They ran once, on the frozen analyzers (4d65311); no analyzer and no label changed after that run (1cfe002).

All data is synthetic: the fixtures declare columns and run against empty tables.

## Labels

Each fixture `<name>.sql` has its hand-written labels in `<name>.toml`. A source column is written `schema.table.column`, or as a bare column name of the file's `default` table.

- **Value dependence:** the source columns whose values flow into the output column. Everything the output expression refers to counts, after names are resolved through CTEs and subqueries: function and operator arguments, `CASE` conditions, window partition and order keys, and the order of an ordered aggregate.
- **Control dependence:** the source columns that only decide which rows exist or how they are grouped: `WHERE`, join conditions, `GROUP BY`, `HAVING`, `QUALIFY`, `DISTINCT ON` with its `ORDER BY`, `ORDER BY` with `LIMIT`, and the list that `UNNEST` expands (it decides how many rows there are). A file's `control` applies to every column. A column can add its own, for example an aggregate's `FILTER` or the `WHERE` of a scalar subquery.
- **Unresolved:** `unresolved = true` marks a query whose output columns cannot be known without reading data, such as a `PIVOT` without an `IN` list or a file read.
- Lineage is labelled per column: a struct field read (`addr.zip`) depends on the column `addr`.

**Label correction during development.** The first labels left out the `UNNEST` rule above: an unnested list decides how many rows there are, so it is control dependence of every column. The first analyzer run (DuckDB plan) showed it; three files were corrected in the same commit as that analyzer (f51f5f5): `demo/gold_dim_date.toml`, `duckdb/unnest_select.toml`, `duckdb/unnest_lateral.toml`. No other label changed after an analyzer had run on it.

## Analyzers

| Name | What it does | Own code |
|---|---|---|
| `duckdb_plan` | Walks DuckDB's own logical plan (`json_serialize_plan(sql, optimize := false)`): DuckDB has already resolved every name. | 271 lines of Python |
| `sqlglot_lineage` | sqlglot's `lineage` module with the DuckDB dialect, used as is. Values only: no control dependence, no way to say "unresolved". | 29 lines of Python |
| `ir_duckdb_ast` | The project's own lineage IR (`lineage/ir.py`), fed by DuckDB's own parser (`json_serialize_sql`) and its function catalog. Rules from the founder decision: an unknown function depends on all its arguments ("conservative"); a construct that may change the result's shape and that the IR does not know (unknown table function, user-defined macro, unknown syntax) is "unresolved", never guessed; value and control dependence are kept apart; every result names the analyzer and its version. | 573 lines of Python (IR 160, DuckDB front end 413) |
| `datafusion_plan` | DataFusion 56's SQL planner (sqlparser 0.63, DuckDB dialect, no optimizer) plans the query; a Rust program walks the logical plan (`datafusion/`). | 728 lines of Rust and 56 lines of Python |

Lines are code lines: no blank lines, comments or docstrings. The shared harness (`lineage/` without `ir.py` and `analyzers/`: fixtures, scoring, report) is 366 more lines and is not counted.

**DataFusion adapter.** DataFusion plans DuckDB SQL with its own function catalog and semantics. The adapter has five rules, each general rather than written for one fixture, all fixed on the development fixtures before the held-out run:

1. A DuckDB scalar function that DataFusion lacks is planned as a stub that returns the type of its first argument; a column through one is "conservative". A user-defined macro is "unresolved" (as in the IR).
2. A name that is neither a DataFusion function nor a DuckDB scalar function (for example `COLUMNS(...)`, which is syntax in DuckDB) may change the result's shape: the whole statement is "unresolved".
3. `unnest` is left to DataFusion's planner.
4. When planning fails, it is tried once more with DataFusion's own functions made lenient: any arguments, and a return type of `Null` where the function rejects them. Needed for `timezone(column, ts)`: DataFusion's `timezone` requires a constant zone, DuckDB's does not.
5. A `USING` key of a `FULL` or `RIGHT` join depends on both sides' keys: in DuckDB it is `COALESCE(left, right)`, DataFusion's plan reads one side. Without this rule the first run reported `full_join_using.id` as exact with a source missing.

## Results

`python -m lineage run`, DuckDB 2.0.1, sqlglot 30.40.0, DataFusion 56.0.0. Columns: labelled output columns. "Safe" counts exact, superset, unresolved and failed. "Claimed exact, wrong" counts columns that the analyzer marked exact although they are not. Control dependence is scored separately; "n/a" means the analyzer gave none for that column (unresolved, failed, or not supported). Full per-fixture notes: `results/summary.md`.

### Development fixtures (used to build the analyzers)

| Analyzer | Group | exact | superset | unresolved | failed | missing | absent | safe | claimed exact, wrong | control exact / missing / n/a |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| duckdb_plan | demo (164) | 164 | 0 | 0 | 0 | 0 | 0 | 164 | 0 | 164 / 0 / 0 |
| sqlglot_lineage | demo (164) | 161 | 0 | 0 | 0 | 3 | 0 | 161 | 3 | 0 / 0 / 164 |
| ir_duckdb_ast | demo (164) | 164 | 0 | 0 | 0 | 0 | 0 | 164 | 0 | 164 / 0 / 0 |
| datafusion_plan | demo (164) | 164 | 0 | 0 | 0 | 0 | 0 | 164 | 0 | 164 / 0 / 0 |
| duckdb_plan | duckdb (65) | 65 | 0 | 0 | 0 | 0 | 0 | 65 | 0 | 65 / 0 / 0 |
| sqlglot_lineage | duckdb (65) | 50 | 2 | 0 | 6 | 3 | 4 | 58 | 5 | 0 / 0 / 65 |
| ir_duckdb_ast | duckdb (65) | 62 | 0 | 3 | 0 | 0 | 0 | 65 | 0 | 62 / 0 / 3 |
| datafusion_plan | duckdb (65) | 36 | 0 | 4 | 25 | 0 | 0 | 65 | 0 | 36 / 0 / 29 |

### Held-out fixtures (run once, on the frozen analyzers)

| Analyzer | exact | superset | unresolved | failed | missing | absent | safe | claimed exact, wrong | control exact / missing / n/a |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| duckdb_plan | 34 | 1 | 0 | 0 | 0 | 0 | 35 | 1 | 33 / **2** / 0 |
| sqlglot_lineage | 32 | 1 | 0 | 0 | **2** | 0 | 33 | 3 | 0 / 0 / 35 |
| ir_duckdb_ast | 31 | 1 | 3 | 0 | 0 | 0 | 35 | 1 | 32 / 0 / 3 |
| datafusion_plan | 27 | 0 | 0 | 8 | 0 | 0 | 35 | 0 | 25 / **2** / 8 |

What the held-out run found:

- `order_limit` (`ORDER BY amount LIMIT 3`): **duckdb_plan and datafusion_plan miss the control dependence** on `amount`. Both walkers pass `LIMIT` through without the order that decides which rows it keeps. The gap was known for duckdb_plan before the run and left as it was.
- `window_frame_lag`: **sqlglot drops the window's `PARTITION BY` and `ORDER BY` columns** from the value sources (the same fault as the named `WINDOW` in `dim_customer_scd2` among the demo models).
- `struct_in_cte`: all three that answer report `qty` as a source of a field built from `price` alone (superset): they track a struct as one column. Safe, as the label notes.
- ir_duckdb_ast says "unresolved" for the macro call `is_big(amount)` (by rule) and for a `VALUES` list as a table, which its front end does not handle: safe, not informative.
- datafusion_plan fails on four queries, each a difference between DataFusion and DuckDB: a `SELECT` alias used in `WHERE`, DuckDB's `list()` aggregate (DataFusion has no aggregate of that name, so the stub is scalar and the `GROUP BY` check fails), a scalar macro used as a boolean `WHERE` (the stub's type is its argument's), and `struct_pack` with named arguments.

### Where each analyzer is unsafe (all groups)

| Analyzer | Value: missing or absent | Control: missing | Claimed exact, wrong |
|---|---:|---:|---:|
| duckdb_plan | 0 | 2 | 1 |
| sqlglot_lineage | 12 | (none given) | 11 |
| ir_duckdb_ast | 0 | 0 | 1 |
| datafusion_plan | 0 (1 before adapter rule 5) | 2 | 0 |

"Claimed exact, wrong" for duckdb_plan and ir_duckdb_ast is the `struct_in_cte` superset above: safe, but marked exact.

### What DataFusion cannot plan (DuckDB fixtures)

25 of 65 columns failed, from 10 of 24 fixtures: the parser rejects `ASOF JOIN … ON`, `PIVOT`, list comprehensions, and reads `payload -> 'lines'` as a lambda; the planner has no lateral column aliases, no table functions (`unnest` in `FROM`, table macros, file reads) and rejects `info.*` on a struct column. Every failure is safe, but none gives lineage.

## Previous major version

Each analyzer was run once more with the previous major version of its library, in scratch environments (exact versions, not hash-pinned; measurement only). Labels and fixtures as above; DuckDB 1.5.6 also binds all 52 fixtures.

| Analyzer | Previous version | API break | Results compared with the current version |
|---|---|---|---|
| sqlglot_lineage | sqlglot 29.0.1 | Yes: `lineage(None, …)` (all columns at once) is new in 30; every fixture failed. With one call per output column (a 3-line change): runs | demo unchanged; duckdb 46 exact, 12 failed, 5 unsafe (7 on 30.40.0); held-out 30 exact, 2 unsafe |
| duckdb_plan | DuckDB 1.5.6 | No (same SQL functions) | The plan JSON differs: 5 more fixtures crash (9 columns, safe); **`fct_order_items` loses the control dependence of its SCD2 range join on 17 columns without an error** |
| ir_duckdb_ast | DuckDB 1.5.6 (parser) | No | The AST JSON differs: 2 fixtures crash (6 columns) and `lambda_list` turns unresolved (4 columns), both safe; **`pivot_static` reports two wrong column names and `unnest_lateral` misses `scores`, without an error** |
| datafusion_plan | DataFusion 55.3.0 (sqlparser 0.62.0) | No: the Rust program compiles unchanged | demo and DuckDB fixtures unchanged; held out: **`running_total` (`sum(amount) OVER (w ROWS …)`, extending a named window) misses the window's `PARTITION BY` and `ORDER BY` columns, without an error** (exact on 56.0.0) |

Both DuckDB-based analyzers read JSON that DuckDB does not promise to keep stable (`json_serialize_plan`, `json_serialize_sql`). DataFusion's Rust API stayed compatible, but its plan for one query changed. In every case a version change made an analyzer wrong without an error, and the fixtures caught it. So whichever approach is chosen, the labelled fixtures are its upgrade gate: an upgrade of the parser or engine is accepted only when they still pass.

## Proposal (founder decision pending)

**Proposed: the project's own IR on DuckDB's parser (`ir_duckdb_ast`) as the lineage engine, with the labelled fixtures as its contract test.**

- It is the only analyzer with no unsafe column on either fixture set, and it reports control dependence and "unresolved" as the founder decision asks.
- It reads DuckDB's own parse tree, so DuckDB-specific SQL needs no second parser; DuckDB is the platform's default query engine (ADR-0001) and runs the demo's dbt models (ADR-0013, proposed).
- Its weak point is the unstable AST JSON (previous section). Proposed mitigations: DuckDB stays pinned; the fixtures run in CI on every DuckDB upgrade, and a failure stops the upgrade (escalation trigger "DuckDB compatibility unsupported"); every node type and field the front end does not know leads to "unresolved"; new fixtures for every bug.
- Optional second opinion: `duckdb_plan` reads DuckDB's resolved plan. On the 258 columns that both resolved it agreed with the IR everywhere except the ORDER BY/LIMIT control of `order_limit`. Running both on the demo models in CI and flagging disagreements would catch front-end errors early. It needs the tables' schemas, which dbt provides.

Not proposed:

- **DataFusion (the first candidate):** DataFusion plans SQL with its own parser and semantics. Of the 100 columns outside the demo models (DuckDB fixtures and held-out), 37 gave no lineage (33 failed, 4 unresolved), and its semantics differ from DuckDB's in ways that produce confident wrong answers unless the adapter knows each one (`USING` joins). Its 728 lines of adapter are the most own code of the four.
- **sqlglot alone:** 12 confidently wrong columns, no control dependence and no "unresolved". It may still be useful for engines other than DuckDB later.

Open after the decision: the production language. The IR is Python here; the platform's core is Rust. `json_serialize_sql` is an SQL function, so the same front end works from the Rust `duckdb` crate; porting is a later issue.

## Limitations

- The development fixtures were used to build `duckdb_plan`, `ir_duckdb_ast` and the DataFusion adapter, so their results there are fitted. sqlglot ran as is. The held-out set (13 queries, 35 columns) is small; it shows how the analyzers generalize, not a rate.
- One person wrote the labels and the IR, so they share one reading of SQL. In `duckdb_plan` DuckDB itself resolves every name; it agreed with the labels on every value dependence except the struct field of `struct_in_cte` (superset).
- Scope: single `SELECT` statements and dbt models after macro expansion. Not covered: `INSERT`/`MERGE`, Python models, dbt's own macro expansion (the fixtures expand macros by hand), lineage across models (each model is analyzed against its inputs).
- Lineage tracks whole columns: struct fields and JSON paths are not followed.

## Reproduce

```sh
cd spikes/w7-column-lineage
uv venv -p 3.13 .venv
uv pip install -p .venv --require-hashes -r requirements.txt
cargo build --release --manifest-path datafusion/Cargo.toml   # toolchain from rust-toolchain.toml
.venv/bin/python fixtures/render_demo.py --check
.venv/bin/python -m lineage check-fixtures
.venv/bin/python -m lineage run                 # writes results/
```

`python -m lineage run --groups demo,duckdb datafusion_plan` runs a subset and writes `results/summary-<analyzers>.md`.

## Dependencies and licenses

| Package | Version | License | Use |
|---|---|---|---|
| duckdb (Python) | 2.0.1 | MIT | fixtures check, `duckdb_plan`, `ir_duckdb_ast` |
| sqlglot | 30.40.0 | MIT | `sqlglot_lineage` |
| PyYAML | 6.0.4 | MIT | dbt YAML for `render_demo.py` |
| datafusion-common, -expr, -sql, -functions, -functions-aggregate, -functions-window, -functions-nested | 56.0.0 | Apache-2.0 | `datafusion_plan` |
| sqlparser (through datafusion-sql) | 0.63.0 | Apache-2.0 | `datafusion_plan` |
| serde, serde_json | lockfile | MIT OR Apache-2.0 | `datafusion_plan` |

Python dependencies are pinned with hashes in `requirements.txt` (`uv pip compile --generate-hashes`); Rust dependencies by `datafusion/Cargo.lock`. Security notices, 2026-12-13: PyPI lists no vulnerability for the three Python packages; `cargo audit` (RustSec database of 2026-12-11) finds no vulnerability in the 224 crates and three "unmaintained" warnings for indirect dependencies of DataFusion and Arrow (`chrono` RUSTSEC-2026-0543, `chrono-tz` RUSTSEC-2026-0555, `humantime` RUSTSEC-2026-0542). Nothing here is redistributed; the spike is not part of any image.
