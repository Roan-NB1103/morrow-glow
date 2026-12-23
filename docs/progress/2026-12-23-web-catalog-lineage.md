# 2026-12-23: Catalog and Lineage screens

Frame day 3 (roadmap "Re-plan 2026-12-22"). PR: Catalog and Lineage screens (draft).

- `/catalog`: tables of the newest dbt run, filter by layer and by name, upstream and downstream counts; a name opens the table in the lineage.
- `/lineage`: a left-to-right layered graph (column = longest upstream path; rows ordered by the barycenter of their upstream tables), drawn with SVG and buttons, no new library. Choosing a table highlights everything upstream and downstream of it and lists its direct neighbours; `?table=<key>` keeps the choice in the URL.
- Both read the Control Plane's `GET /api/v1/catalog` (PR #103); the shared fetch moved to `src/http/handlers/control_plane.rs`.

Evidence:
- `cargo test`: 10 passed (3 new page tests against a faked Control Plane); clippy `-D warnings` clean; `vp check` and `vp build` pass.
- Playwright against both real servers with the demo fixtures, desktop and iPhone 15: 21 rows, 6 with the Gold filter; `dim_customer_scd2` opens the lineage with upstream `customer_versions` (2 in all) and downstream `fct_order_items`; no console errors, no external requests.

Limitations: on a phone the graph scrolls sideways (the chosen table is scrolled into view); a large project (hundreds of tables) needs grouping or search in the graph, which waits for the design.
