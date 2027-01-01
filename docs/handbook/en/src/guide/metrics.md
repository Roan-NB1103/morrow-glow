# Metrics

List, explore and define metrics.

## Standard metrics

| Metric | Meaning |
|---|---|
| **Total revenue** | Sales less returns |
| **Gross revenue** | Sales before returns |
| **Returned amount** | The value of returns, counted on the day of the original sale |
| **Orders** | The number of orders |
| **Average order value** | Total revenue ÷ Orders |

All of them count orders that are fully paid and not cancelled.

## Explore

![Daily revenue by store](../../../images/metric-by-store.png)

| Setting | Meaning |
|---|---|
| **Period** | The dates to include |
| **By** | Day, week or month |
| **Group by** | What to split the metric by |
| **Filters** | Which rows to count |
| **Chart** | Line, bar, ranking or table |

Filters also apply to the total. An order that belongs to several groups counts in each of them, but only once in the total.

## Define a metric

1. In **What tables mean**, set the date, the row key and the grouping columns of the table.
2. In **Define a metric**, set the label, the calculation and the column.

![What a table means](../../../images/table-meaning.png)

The calculations are sum, count, distinct count, minimum and maximum. Averages and ratios are available but marked **In development**. The [tutorial](tutorial.md) has a complete example.

## Save a chart

**Save this chart** saves your current settings under a name. It saves the settings, not the numbers, so the chart always shows current data.

If the metric was changed after you saved the chart, you see **The definition changed after it was saved.**
