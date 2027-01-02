# Catalog and Lineage

## Catalog

The list of tables on the platform. **Filter by name** narrows it down.

| Column | Meaning |
|---|---|
| **Name** | The table's name |
| **Layer** | bronze, silver or gold |
| **Kind** | What it is in dbt: a model, a source and so on |
| **Materialized** | How dbt stores it |
| **Upstream** / **Downstream** | How many tables it reads, and how many read it |

Columns are listed under **Tables** on the left of the [Model editor](model-editor.md).

## Lineage

A diagram of how tables depend on each other: **Upstream**, the tables it reads, on the left and **Downstream**, the tables that read it, on the right. Your own tables are included.

![The tables of bronze, silver and gold and how they depend on each other](../../../images/lineage.png)

Use it to

- see what a change to a table would affect, and
- trace a wrong value back to its source.

To see dependencies together with a model's SQL and columns, open **dbt docs** in the menu. [Reading the dbt docs](dbt-docs.md) shows how.

[Chapter 8, Lineage](../learn/lineage.md) explains the idea.
