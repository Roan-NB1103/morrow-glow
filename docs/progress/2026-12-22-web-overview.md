# 2026-12-22: Overview screen

- **What:** the first screen of the frame on `GET /api/v1/overview`: environment, tables per layer, the newest dbt run (outcome, command, finish time, elapsed, result counts) and dlt load (outcome, pipeline, load id, finish time, duration), and problems reading run artifacts. "Not configured" and "no run yet" states; an API problem response becomes an alert; Refresh re-reads. `src/api.ts` is the API client.
- **Evidence:** `src/fixtures/overview.json` is the Control Plane's real answer on the connectors' demo fixtures. 7 vitest tests (axe-core included), type check, lint, build. Control Plane and Vite dev server together on 127.0.0.1: the screen shows bronze 7, silver 8, gold 6 tables, the dbt build with 116 test passes and dlt load 1797383743.51439; axe in Chromium: 0 violations.
- **Limitations:** layout and wording are placeholders until the founder's design. Times are shown in UTC.
- **PR:** see the pull request that adds this file.
