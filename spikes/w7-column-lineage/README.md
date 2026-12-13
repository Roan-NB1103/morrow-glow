# Spike: column-level lineage, comparing four approaches (W7)

Roadmap W7, founder decision of 2026-12-11 (`docs/progress/2026-12-11-m2-approval.md`, "Column-level lineage"): the project builds column-level lineage with an open source SQL parser and its own logic. This spike compares the candidates on the same hand-labelled fixtures and chooses the approach.

This is a throwaway experiment, not product code. Work in progress: results follow when every analyzer has run.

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

## Fixtures

- `fixtures/demo/`: the 14 Silver and Gold models of `demo/dbt/`, plus the incremental form of `orders`. `fixtures/render_demo.py` replaces each macro call with the text the macro produces (first build; for `orders_incremental`, the incremental branch) and writes `schema.toml` from the Bronze source declarations and the model contracts. `--check` fails when a file is stale.
- `fixtures/duckdb/`: 24 small synthetic queries on DuckDB-specific SQL: `SELECT * EXCLUDE/REPLACE`, `GROUP BY ALL`, `QUALIFY`, lambdas and list comprehensions, struct literals and `struct.*`, `UNNEST`, `ASOF JOIN`, `PIVOT`, user-defined scalar and table macros, `COLUMNS('regex')`, lateral column aliases, JSON operators, `FULL JOIN … USING`, recursive CTEs, correlated subqueries, `DISTINCT ON`, ordered and filtered aggregates, `UNION ALL BY NAME`.

## Labels

Each fixture `<name>.sql` has its hand-written labels in `<name>.toml`. A source column is written `schema.table.column`, or as a bare column name of the file's `default` table.

- **Value dependence:** the source columns whose values flow into the output column. Everything the output expression refers to counts, after names are resolved through CTEs and subqueries: function and operator arguments, `CASE` conditions, window partition and order keys, and the order of an ordered aggregate.
- **Control dependence:** the source columns that only decide which rows exist or how they are grouped: `WHERE`, join conditions, `GROUP BY`, `HAVING`, `QUALIFY`, `DISTINCT ON` with its `ORDER BY`. A file's `control` applies to every column. A column can add its own, for example an aggregate's `FILTER` or the `WHERE` of a scalar subquery.
- **Unresolved:** `unresolved = true` marks a query whose output columns cannot be known without reading data, such as a `PIVOT` without an `IN` list or a file read.
- Lineage is labelled per column: a struct field read (`addr.zip`) depends on the column `addr`.
- `fixtures/holdout/`: 13 more queries, written and committed after the other fixtures were used to develop the analyzers and before any analyzer ran on them. Their results show how the analyzers do on SQL they were not fixed for; no analyzer is changed after that run.
