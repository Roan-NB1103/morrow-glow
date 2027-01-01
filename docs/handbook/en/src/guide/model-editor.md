# Model editor

Write SQL, check the result and save it as a table.

![The SQL editor with a query's result as a line chart](../../../images/sql-editor-chart.png)

## The parts of the screen

- **Tables:** every table and column you can use. Search with **Filter tables and columns**
- **dbt models:** your own models (**Your models**) and the standard ones (**Project models**)
- **Query:** the SQL, with completion for table and column names
- **Result:** the answer as **Table**, **Chart** or **Compiled SQL**

## Run a query

1. Choose **New query**.
2. Write the SQL and choose **Run**, or press Ctrl + Enter (⌘ + Enter on macOS).

Queries only read. They never change data.

## Save a model

**Save as model** saves the query as a dbt model. Saving does not create the table yet: choose **Run this model**, or run **Retail daily load** or a pipeline that contains the model.

Write table names with their schema, as in `silver.orders`. You get a warning if you leave it out.

Some SQL cannot be saved as a model; the screen then says why. You can still run it as a query.

## Make a silver table

Open a bronze table in the list and choose **New Silver table**. You get SQL that keeps only the latest state of each record.

![The dialog that saves a silver table](../../../images/own-silver-table.png)

When you save it, choose the columns that identify a row (the key). A key that is not unique is refused.

## Delete a model

A model that another model, a pipeline or a metric uses cannot be deleted. The message names what uses it; change or delete that first.
