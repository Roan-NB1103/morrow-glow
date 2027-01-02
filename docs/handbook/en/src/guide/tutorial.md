# Tutorial: from the first start to a saved chart

For people who learn data engineering with morrow-glow in the browser; no experience with its tools is needed, only a little SQL. It follows one example from an empty start to a saved chart, in about 30 minutes (estimated) after the first build. The words in **bold** are the names on the screen.

> Sections 5 and 6 are tested through the API on real images, but nobody has tried them through to the end in a browser yet.

## 1. Start

You need Linux, Docker with the Compose and Buildx plugins, and Rust through `rustup`; 8 GB of memory and 30 GB of free disk are recommended (estimated). Check Docker first:

```sh
docker compose version
docker buildx version
```

Then, inside the checkout:

```sh
cargo run -q -p morrow-glow-cli -- up       # the first time takes about 6 minutes, plus the download
cargo run -q -p morrow-glow-cli -- token    # prints the access token
```

`up` asks what to install; **Full install** is suggested. [How long it takes](cli.md#how-long-it-takes) has the details. The ontology is installed in the background, so you can start before it is ready.

Open the address that `up` prints (normally <http://127.0.0.1:8000>) and sign in with the token. The token opens everything: do not share it.

## 2. Load the data

Open **Pipelines** and choose **Run now** under **Retail daily load**. Wait for **Succeeded**. You can leave the page meanwhile; the run goes on.

Data has three layers: **bronze** is what was loaded, with every version of a row; **silver** is cleaned, one row for each thing; **gold** is ready for analysis.

## 3. Write SQL and save it as a table

1. Open **Model editor**, choose **New query** and paste:

   ```sql
   select order_id, store_id, status,
          cast(ordered_at as date) as order_day,
          order_total, currency
   from silver.orders
   ```

2. Choose **Run** to see the rows. This only reads and makes no table. **Chart** draws the result.
3. Choose **Save as model**, name it `my_order_days` and save. It becomes `gold.my_order_days`.
4. Choose **Run this model** and stay on the page until it says **Succeeded**. Now the table exists, and **Retail daily load** and every pipeline that contains it build it again.

`cast(… as date)` takes the day in UTC. For the day in a store's time zone, use the macro `local_date()`, as the project's own models do.

To start from Bronze instead, open a bronze table in the list on the left and choose **New Silver table**.

## 4. Say what the table means

Choose **Define a metric** beside **Succeeded**, then **Say what it means**. If you left the page: **Metrics** → **What tables mean** → `gold.my_order_days`.

| Where | Choose |
|---|---|
| **On which day does a row count?** | `order_day` |
| Row `order_id` | **Row key** |
| Row `status` | **Group by** |
| Row `store_id` | **Belongs to**: `gold.dim_store` |

Choose **Save**. A key that does not identify one row is refused.

## 5. Define a metric

The form opens after **Save**. Later: **Metrics** → **Define a metric**.

| Field | Value |
|---|---|
| **Label** | `Order amount` (in any language; if it has no Latin letters, also fill in **Name**) |
| **Calculation** | `Sum` |
| **Table** | `gold.my_order_days` |
| **Column** | `order_total` |
| **Unit** | `Money, currency in currency` |

Choose **Save metric**. The metric opens; set **Group by** to `Store`.

For a ratio, first define a second metric on the same table: label `Number of orders`, calculation `Number of rows`. Then define a third one: label `Amount per order`, calculation `Ratio of two metrics`, **Divide** `Order amount`, **By** `Number of orders`. Both parts count the same orders. The project's own metric `Orders` counts only orders that are paid and not cancelled, so it does not fit here. Averages and ratios are marked **In development**.

## 6. Save a chart

Set the period, the grouping and the kind of chart, choose **Save this chart** and give it a name. It is listed on the **Metrics** page. The choices are saved, not the numbers: it shows the current ones each time.

## 7. Make a pipeline of your own (optional)

Open **Pipelines** → **New pipeline**, give it a name, tick the tables to bring up to date and choose **Save pipeline**. Then **Run now**. With **Load new data first** it loads Bronze before it builds.

## Stop, and start again

```sh
cargo run -q -p morrow-glow-cli -- down     # stops; data and saved work are kept
cargo run -q -p morrow-glow-cli -- up       # goes on where it was
```

The [command line reference](cli.md) has the other commands, and [Backup and restore](backup.md) explains how to protect your data.

## When something does not work

| What you see | What to do |
|---|---|
| `BuildKit is enabled but the buildx component is missing` | Install Buildx: `docker-buildx` on Arch and Manjaro and for Ubuntu's own Docker, `docker-buildx-plugin` for Docker's packages. Then run `up` again |
| **Define a metric** is not there | It shows only after **Run this model** succeeded on the same page. Use **Metrics** → **What tables mean** |
| **Not built yet** or **not built** | The table does not exist yet: for your own table, open it in **Model editor** and choose **Run this model**; for a table of the project, run **Retail daily load** |
| … **has the rows of its last run** | Its SQL, or that of a table it reads, was changed after that: run the model or its pipeline again |
| Deleting is refused | Something still uses it, and the message names it. Change or delete that first |
| A run **Failed** | **Open the log** says why |
| A page says that the Control Plane is unavailable | `cargo run -q -p morrow-glow-cli -- status` shows which part is not running |
