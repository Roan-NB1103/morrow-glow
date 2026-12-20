# W7: dbt timing phases in the extractor's records (ADR-0015 decision 4, input)

- Date: 2026-12-16
- PR: [#64](https://github.com/Roan-NB1103/morrow-glow/pull/64) (draft), branch `claude/m2-dbt-execute-timing`, from `main`, independent of the other open PRs
- Milestone: M2 (approved), roadmap W7, deliverable "basic execution lineage/provenance" (third part: the dbt side of the linker's input)
- Decision record: ADR-0015, in [#60](https://github.com/Roan-NB1103/morrow-glow/pull/60) (Proposed; decisions taken by the founder in the agent session). Decision 4 links a Silver or Gold snapshot to the model execution whose `execute` window in `run_results.json` contains its commit time; decision 7 takes that window from the extractors' records.

## Acceptance test

1. Each node's `runs` relation from `extract dbt` carries `timing`: each phase as dbt records it (name, start, end), in dbt's order.
2. Phases are `compile` or `execute`, each at most once; times are `YYYY-MM-DDTHH:MM:SS[.fraction]Z` with up to 9 fraction digits; no phase ends before it starts. Anything else is refused with a structured error.
3. A node's `started_at` and `completed_at` (earliest start, latest end over its phases) are found by value, so 6-digit (dbt Core) and 9-digit (dbt-oss) fractions compare correctly.
4. On the real demo fixtures, the recorded outputs change only by the new `timing` attribute.

## Design decisions

1. **Pass dbt's phases through unchanged** rather than only an `execute` window: the extractor stays a faithful reader of the artifact, and the rule that picks the window stays in the linker (as #63 does for the dlt snapshots).
2. **Nodes only.** Tests' results keep their start and end only; no rule reads their phases.
3. **Compare by value.** The extractor took the earliest and latest times as text. That is right only while all fractions have the same number of digits; `"…50.12Z"` sorts before `"…50.1Z"`. The times are now parsed to seconds and nanoseconds; the text written is the one dbt wrote.

## Evidence

- `cargo test --workspace --locked`: 116 passed, 0 failed. New in `connectors/dbt/tests/refusals.rs`: 7 timing refusals (unknown phase, a phase twice, no name, time form, ten fraction digits, an offset instead of `Z`, end before start) and a comparison by value with phases kept.
- Negative control: with the comparison done on the text again, `timing_is_compared_by_value_and_kept_per_phase` fails (`left: "2026-12-13T12:44:50.12Z"`, `right: "2026-12-13T12:44:50.1Z"`); restored, it passes.
- Recorded outputs (`connectors/dbt/tests/fixtures/demo-2026-12-13/*.expected.jsonl`), compared record by record before and after: 79 records per run; the 14 node `runs` relations of each run gained `timing`, nothing else changed; each node's `execute` window lies within its `started_at`–`completed_at`.
- `cargo fmt --all -- --check`, `cargo clippy --workspace --all-targets --locked -- -D warnings`: clean. No new crate.
- `pre-commit run --all-files`: all 13 hooks passed.

## Known limitations

- In the demo's runs (dbt-oss 2.0.15) the `compile` and `execute` phases carry the same times, so the `execute` window equals the node's span. The distinction matters for dbt Core 1.x, the documented fallback (ADR-0013); no dbt Core fixture is in the repository yet.
- The linker that uses the window is not written yet: it needs the tables' snapshot history from the collector (ADR-0015 decision 6), which waits on ADR-0008.
- Rollback: reverting this PR removes `timing` from the records; nothing stores them yet.

## Waiting on the founder

- Review and merge this PR; it does not depend on #60 or #63.
