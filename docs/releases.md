# Releases

[日本語](releases.ja.md)

What each version brings, with pictures of the screens. The newest version is on top. How a version was planned is in the [roadmap](../ROADMAP_16_WEEKS.md); the evidence of each change is in its file under [`progress/`](progress/).

| Version | State | In one line |
|---|---|---|
| [v0.1.0](#v010-preview) | Preview. All features are on `main` since 2026-12-31; the last check of the screens is under way; no tag and no published packages | From SQL in the browser to a pipeline, a metric and a chart, on your own computer |
| v0.2.0 | Planned | Bring your own dataset, the ontology screen, read-only access for AI agents, separate environments, release packages |
| v1.0.0 | Planned | The complete Light edition on Docker Compose: exercises by level, scheduled runs |
| v2.0.0 | Planned | The Full edition: a Kubernetes cluster in your own environment, extended from Light |

## v0.1.0 (preview)

A learning playground for engineers who learn the modern data stack: you start it with one command and use it in the browser. It comes with synthetic retail data, so everything below can be tried without an account or data of your own. It is a **local development preview**: not for production, no high availability, no support commitment.

### Write SQL and see the result

![The model editor with a query and its result as a line chart](releases/v0.1.0/sql-editor-chart.png)

Write a query in the **Model editor**, run it, and see it as a table or a chart. Table and column names are completed while you type. Running only reads: a query cannot change data. Save it as a model, and every run of the pipeline builds it as a table ([ADR-0024](adr/0024-sql-editor.md)).

### Make your own Silver table

![Saving a Silver table: its name and the columns that identify one row](releases/v0.1.0/own-silver-table.png)

Bronze keeps every version of a row. **New Silver table** drafts the SQL that keeps the newest one. When you save, you name the key, and a key that does not identify one row is refused with the reason ([ADR-0026](adr/0026-data-modelling-on-the-screen.md)).

### Build your own pipeline

![The form for a new pipeline: its name and the tables to bring up to date](releases/v0.1.0/own-pipeline.png)

A pipeline is a name and the tables to bring up to date; the order of the steps follows from the SQL. Start it, follow its log and cancel it on the screen. Leaving the page stops nothing: a run ends only by itself or by **Cancel**, and the result waits for you.

### See where a table comes from

![Table lineage from Bronze through Silver to Gold](releases/v0.1.0/lineage.png)

**Lineage** shows every table from Bronze to Gold, your own tables included. **Catalog** lists them with their layer and kind; the columns are in the list on the left of the **Model editor**.

### dbt docs

![The page of a model in the dbt docs, with its description and lineage](releases/v0.1.0/dbt-docs.png)

**dbt docs** in the menu opens the documentation that dbt generates, in a new tab: the description, SQL, columns and lineage of each model. `morrow-glow up` generates it, and it is made again after each pipeline run and each saved model ([how to read it](handbook/en/src/guide/dbt-docs.md)).

### Explore metrics

![Total revenue by day and store as a line chart](releases/v0.1.0/metric-by-store.png)

Five revenue metrics are defined once and computed by MetricFlow. Look at them by day, week or month, choose the period, group and filter them, and choose a line, bars, a ranking or a table. Days with incomplete data are marked. In a test, 50,219 values equalled those of direct SQL ([record](progress/2026-12-30-metrics.md)).

![Total revenue ranked by store](releases/v0.1.0/metric-rank.png)

### Define your own metrics and save charts

![The form that says what a table means: its date, row key, groups and links](releases/v0.1.0/table-meaning.png)

![The form that defines a metric: its name, calculation, table, column and unit](releases/v0.1.0/define-metric.png)

![A saved chart of an own metric, by day and store](releases/v0.1.0/saved-chart.png)

Say once what your table means: the day on which a row counts, its key, and what to group by. Then define a metric without SQL: a sum, a count, the number of different values, the smallest or the largest. Averages and ratios work too and are marked **In development**; v0.2.0 reviews them. Save a chart under a name, and it shows the current numbers each time you open it ([ADR-0025](adr/0025-metrics.md)).

### Also in this version

- **One command:** `morrow-glow up` builds and starts everything; only the web page's port is open, on `127.0.0.1`, behind an access token.
- **Backup and restore** hold the data, your models, pipelines, metrics and charts.

### Try it

The [tutorial](handbook/en/src/guide/tutorial.md) leads from the start to your own chart. It needs Linux, Docker with Compose and Buildx, and Rust.

### Known limits

- **Not yet tried in a browser:** averages, ratios, and deleting a metric or a chart. They are tested through the API on real images.
- Tested on Linux amd64 only. arm64 (Apple silicon) has not been tried.
- Runs are started by hand. Schedules are shown in grey, planned for v1.0.0.
- One person, one access token. Screens are made for desktop widths.
- New data cannot be loaded from the screens yet; the demo's data is synthetic.
- One chart is saved at a time; there are no dashboards.
- The **Define a metric** link in the editor shows only right after a run on the same page. Otherwise: **Metrics** → **What tables mean**.
- After a restore, your own tables say that they are behind until their next run.
- **Agent audit** shows sample data, labelled as such.

### About the pictures

They show the demo's synthetic data in the dark theme and were taken on 2027-01-02. A picture of a ratio follows.

## Adding a version

Change this page and [the Japanese one](releases.ja.md) in the same pull request. Add its row to the table and a section above the older ones, in the same form: what people can do, one picture for each topic, how to try it, the known limits. Pictures go to `docs/releases/<version>/` as PNG, 1,366 pixels wide, with synthetic data only and without tokens, names or addresses. Write only what was verified; label the rest as planned.
