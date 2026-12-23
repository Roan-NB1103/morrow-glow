# 2026-12-23: Control Plane metrics endpoint

Frame day 4, first part (roadmap "Re-plan 2026-12-22": "Metrics screen: definitions and daily values"). Stacked on the catalog endpoint (#103) because both add a route and an OpenAPI path.

- `GET /api/v1/metrics`: the five revenue metric definitions of the golden query (`demo/dbt/golden/revenue_metrics.sql`), each with `status: proposed`, and the values per day and in total from the file given with `--metrics` (`source.kind: golden-result`, with its description and the batch it runs through). At most 1000 daily rows (`truncated`), a file larger than 4 MiB or not JSON is reported in `problems`.
- `tools/frame/start.sh` passes `--metrics demo/dbt/golden/demo.json`.
- Why the recorded result: the metric layer (MetricFlow) is planned for week 9; the golden result is the reference that layer must reproduce, so the screen shows real numbers of the demo data, labelled as the recorded result, and switches to the metric layer later without a change to the API's shape.

Evidence: `cargo test -p morrow-glow-control-plane`: 16 passed (3 new: 30 days and one total of 842428.28 over 5570 orders through batch 2026-01-04, definitions only without a file, an unreadable file as a problem); clippy `-D warnings` clean; the OpenAPI route test covers the new path; shellcheck clean.
