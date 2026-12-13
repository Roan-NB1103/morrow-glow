# W7: column-level lineage, comparing four approaches (spike)

- Date: 2026-12-13
- PR: [#47](https://github.com/Roan-NB1103/morrow-glow/pull/47) (draft), branch `claude/m2-lineage-spike`, from `main` (independent)
- Milestone: M2 (approved), roadmap W7 ("column-level lineage"), founder decision of 2026-12-11 ([progress file](2026-12-11-m2-approval.md), "Column-level lineage": an OSS parser plus the project's own logic; DataFusion first, compared with sqlglot, DuckDB's own parser and an own IR)
- Spike: [`spikes/w7-column-lineage/`](../../spikes/w7-column-lineage/README.md)

## Acceptance test

1. Every fixture is valid DuckDB 2.0.1 SQL, and its labels name exactly the output columns DuckDB returns (`python -m lineage check-fixtures`).
2. Each analyzer runs on every fixture; each labelled column gets one outcome: exact, superset, unresolved, failed (safe), or missing, absent (unsafe). Control dependence is scored separately.
3. The result lists per analyzer: outcomes on the demo models and on DuckDB-specific SQL, control dependence, own code size, and what changes with the previous major version.

## Result

Met. 52 fixtures, 264 labelled columns: the 15 demo dbt models (164 columns), 24 DuckDB-specific queries (65) and 13 held-out queries (35), written and committed before any analyzer ran on them and run once on the frozen analyzers.

| Analyzer | Own code | Unsafe values (all groups) | Control missing | Held out: exact / safe of 35 | Previous major version |
|---|---|---:|---:|---|---|
| Own IR on DuckDB's parser (`ir_duckdb_ast`) | 573 lines Python | 0 | 0 | 31 / 35 | DuckDB 1.5.6: 2 fixtures silently wrong |
| DuckDB's plan (`duckdb_plan`) | 271 lines Python | 0 | 2 (ORDER BY with LIMIT) | 34 / 35 | DuckDB 1.5.6: 17 control dependences silently lost |
| DataFusion 56 (`datafusion_plan`) | 728 lines Rust + 56 Python | 0 (1 before an adapter rule) | 2 (ORDER BY with LIMIT) | 27 / 35 (8 failed) | DataFusion 55.3.0: compiles unchanged; 1 held-out column silently wrong |
| sqlglot 30.40.0 (`sqlglot_lineage`) | 29 lines Python | 12 | (none given) | 32 / 33 | sqlglot 29: API break, 3-line fix |

Details, every number and the label correction made during development: the spike README.

## Proposal: founder decision required (important technical decision)

**Use the project's own lineage IR fed by DuckDB's parser, with the labelled fixtures as its contract test and DuckDB upgrade gate.** It is the only analyzer with no unsafe result on either fixture set, and it reports control dependence and "unresolved" as the 2026-12-11 decision asks. DataFusion, the first candidate, is not proposed: it plans DuckDB SQL with its own parser and semantics, gave no lineage for 37 of the 100 columns outside the demo models, and needs the most adapter code. Reasoning, mitigations and what stays open (production language: the IR is Python here, the core is Rust): spike README, "Proposal".

Nothing in the platform changes until the founder decides; the spike is throwaway code.

## Evidence

```text
$ uv pip install -p .venv --require-hashes -r requirements.txt
$ .venv/bin/python -m lineage check-fixtures
52 fixtures, 264 labelled columns, 0 failed
$ .venv/bin/python -m lineage run        # all analyzers, all groups (commit 1cfe002)
(tables in spikes/w7-column-lineage/results/summary.md)
$ cargo clippy --release --all-targets   # datafusion/: no warnings
$ python3 tools/license_watch.py --online
34 entries; 0 failure(s), 0 warning(s), 0 not checked
$ cargo audit                            # datafusion/Cargo.lock, RustSec database of 2026-12-11
224 crates: no vulnerability; 3 unmaintained warnings (chrono, chrono-tz, humantime)
```

Order of the commits on the branch, so that the held-out run can be checked: analyzers frozen in 4d65311, held-out fixtures committed earlier in d96dc7c, the one held-out run in 1cfe002, no analyzer change after it.

## Not in this PR

- No product code: the lineage engine, its language and where it runs follow the founder's decision.
- No CI job for the fixtures yet (part of the proposal; would go to `.github/workflows-pending/`).
- Lineage across models, dbt's own macro expansion, `INSERT`/`MERGE` and Python models (spike README, "Limitations").

## Waiting on the founder

- The lineage approach (proposal above).

## Next

- After the decision: an ADR for column-level lineage and the first product issue (engine with the fixtures as contract tests).
- W7 continues meanwhile with the deliverables that do not depend on it (Dagster assets, run metadata).
