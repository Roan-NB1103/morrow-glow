# Reading the dbt docs

The dbt docs are a site that dbt generates from the project: the description, columns, SQL, tests and dependencies of every model, in the browser.

> This page describes the site of **dbt-oss 2.0.15** (dbt Docs v2), the version that morrow-glow uses in January 2027. Other versions of dbt may look different or use other names. The [official documentation](#official-documentation) is always current.

## Opening them

Choose **dbt docs** (opens in a new tab) in the menu on the left. The screens of morrow-glow stay open in their own tab.

`morrow-glow up` generates the site. After that it is made again each time a pipeline ends or a model is saved or deleted, which can take some ten seconds to show. A tab that is open does not change by itself: reload it in the browser.

## The page

![The page of fct_order_items: the list of assets on the left, the description and the lineage on the right](../../../images/dbt-docs-model.png)

| Where | What |
|---|---|
| The box at the top | Search by name; press Enter to start |
| **Assets**, left | Models, sources, tests, metrics and more, by type |
| **Files**, left | The same in the folders of the project |
| **Filter**, left | Narrow down by type, materialization, package and more |
| **Light** / **Dark** / **System**, bottom left | The colors |

Start with these three:

- **Models:** the SQL that makes the silver and gold tables. Your own models are included.
- **Sources:** tables that dbt reads but does not make. In morrow-glow these are the bronze tables.
- **Metrics:** definitions such as `total_revenue`.

## The page of a model

Choose a model in the list. It has four tabs.

| Tab | What you see |
|---|---|
| **General** | The description, the lineage, the table it makes (**Relation**), what it reads (**Depends on**) and what reads it (**Referenced by**) |
| **Code** | The model's SQL as it is written, with `ref()` and other dbt syntax |
| **Columns** | Name, type and description of each column |
| **Config** | The materialization, how it is updated, its unique key and other settings |

Descriptions and columns come straight from dbt's YAML files. There is no second document to maintain, so code and description are less likely to drift apart.

## Lineage

The page of a model shows what it reads and what reads it. **Expand** opens the diagram in the whole window.

![The lineage of fct_order_items up to the sources](../../../images/dbt-docs-lineage.png)

| Control | What it does |
|---|---|
| **1+**, left of the name | How many steps upstream to show (**1+**, **3+**, **6+**, **max+**) |
| **+1**, right of the name | How many steps downstream to show |
| A table | Opens its description, columns, tests and other relations on the right |
| **Lenses** | Colors by type, materialization or layer |

### This or the Lineage screen of morrow-glow?

| You want to | Use |
|---|---|
| see everything from bronze to gold at once | [Lineage](catalog-lineage.md#lineage) |
| see what is around one model, with its SQL and columns | dbt docs |

### Column lineage

Dependencies between columns are not shown. dbt Docs v2 can show them, but the analysis that it needs is not part of the open source distribution that morrow-glow uses (dbt-oss 2.0.15).

## Try it

- **Where:** **dbt docs** in the menu of morrow-glow
- **Data:** morrow-glow's demo data
- **Changes:** none (you only look)

1. Type `fct_order_items` in the search box, press Enter and open the `fct_order_items` marked **Model**; tests and other results are listed too.
2. Find the models that it reads with `ref()` under **Code**.
3. Go back to **General** and find the same models on the left of the lineage.
4. Choose **Expand**, change **1+**, left of the name, to **max+** and follow the lineage to bronze.

## Good to know

- **Its look:** the site is dbt's own, so its colors and controls differ from morrow-glow's.
- **Upgrade:** an advertisement for the paid service of dbt Labs. morrow-glow does not need it.
- **The commands under Try running:** for working with dbt directly. morrow-glow runs it for you.
- **Network:** morrow-glow serves every file of the page, so it also works without the internet.

## Official documentation

Version in use: dbt-oss 2.0.15

- [View documentation](https://docs.getdbt.com/docs/build/view-documentation)
- [dbt docs commands](https://docs.getdbt.com/reference/commands/cmd-docs)
- [Documentation](https://docs.getdbt.com/docs/build/documentation) (how to write descriptions)
- [Column-level lineage](https://docs.getdbt.com/docs/explore/column-level-lineage)
