# 6. Data quality: dbt tests

## Purpose

Tests find errors in data before its users do. A run that finished without an error does not prove that the data is right.

## Place in the whole

Tests run right after each table is built.

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  B[(bronze)] --> T1[Tests]:::focus --> S[(silver)] --> T2[Tests]:::focus --> G[(gold)] --> T3[Tests]:::focus
  T3 --> U[Metrics and charts]
```

## Basics

### Data tests

A dbt data test is a query that looks for rows that break a rule. It passes if it finds none. Four tests are built in.

| Test | Checks that |
|---|---|
| `unique` | no value appears twice |
| `not_null` | no value is missing |
| `accepted_values` | every value is in a given list |
| `relationships` | a matching row exists in another table |

You write tests in the model's YAML file.

```yaml
models:
  - name: dim_store
    columns:
      - name: store_id
        data_tests:
          - unique
          - not_null
```

### Unit tests

A data test checks real data. A unit test checks that the SQL gives the expected result for input that you prepared.

### Where to begin

Give the primary key of every table a `unique` and a `not_null` test. These two find duplicates caused by a wrong grain.

## Use in morrow-glow

- A pipeline run tests each table automatically.
- There are also custom tests, for example that the periods of an SCD type 2 table do not overlap.
- A silver table of your own gets tests for the key you chose when you saved it.
- **Run this model** runs one model without tests.

## Try it

- **Where:** the [Model editor](../guide/model-editor.md) of morrow-glow
- **Data:** morrow-glow's demo data (after the first pipeline run)
- **Changes:** none (it only reads)

This query does what `unique` does. No rows means that the test passes.

```sql
select store_id, count(*) as row_count
from gold.dim_store
group by store_id
having count(*) > 1
```

## The code

[Transformation and tests](../implement/dbt.md)

## Official documentation

- [Data tests](https://docs.getdbt.com/docs/build/data-tests)
- [Unit tests](https://docs.getdbt.com/docs/build/unit-tests)
