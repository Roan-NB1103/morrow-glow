# 2026-12-23: Metrics screen

Frame day 4, second part. Stacked on the Catalog and Lineage screens (#104), which it shares the menu, routes and Control Plane fetch with.

- `/metrics`: four tiles (total revenue, returned amount, orders, average order value over all days), a line chart of one metric per order date with a metric switch and a "Show as table" view, and the definitions with their status (all `proposed`). A dashed note says that the values are the recorded golden result of the synthetic demo data (from `GET /api/v1/metrics`, PR #105) and that the metric layer computes them later; the chart notes that the first and last days hold only part of a day's orders.
- One series, so no legend; neutral chart color (`--chart-4`); the status colors stay reserved for states.
- On a phone the definitions table becomes one column (name, status, definition).

Evidence: `cargo test` 12 passed (2 new); clippy, `vp check`, `vp build` clean. Playwright on both real servers (Control Plane of #105 with `--metrics demo/dbt/golden/demo.json`), desktop and iPhone 15: tiles $842,428.28 / $13,972.10 / 5,570 / $151.24 as in the golden file; tooltip "2025-12-24, Total revenue 31,902.51"; the Orders table has 30 rows, the first 2025-12-07 with 24; no console errors or external requests.

Limitations: the tooltip shows plain numbers, not currency; one currency in the demo data, the currency switch appears only with more.
