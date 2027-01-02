# Pipelines

Group the work that updates tables, and run it.

## The standard pipeline

**Retail daily load** loads the demo data into bronze, updates the silver and gold tables and runs every data test.

## Make a pipeline

![The form for a new pipeline](../../../images/own-pipeline.png)

1. Choose **New pipeline**.
2. Enter a name and choose the tables to update.
3. Turn on **Load new data first** to load bronze before the tables are updated. Turn on **Also build the tables that they read** to update the tables upstream too; otherwise they are used as they are.
4. Choose **Save pipeline**.

The order of the steps follows from the SQL. You do not set it.

## Run and cancel

**Run now** starts a run. Only one run works at a time; others wait for it. After a failure, the run is retried up to twice, starting from the table that failed.

**Cancel run** stops it, which can take a moment.

Schedules are planned for v1.0.0. The screen says **Planned for v1.0.0**.

## Results and logs

Choose a run under **Run history** to see its details.

| On the screen | Meaning |
|---|---|
| **Status** | The state of the run |
| **Duration** | How long it took |
| **Steps ok / failed** | How many steps succeeded and failed |
| **Trigger** | What started it |
| **Run events** | What happened during the run |
| **Captured output** | The output of each step. Look here for the cause of a failure |
