# W7: basic execution lineage and provenance (ADR-0015)

- Date: 2026-12-13
- PR: [#60](https://github.com/Roan-NB1103/morrow-glow/pull/60) (draft), branch `claude/m2-run-provenance`, independent of other open PRs
- Milestone: M2 (approved), roadmap W7, deliverable "basic execution lineage/provenance" (first part: the spike and the proposal)
- Decision record: [ADR-0015](../adr/0015-run-provenance.md) (Proposed; a founder decision is needed)
- Spike: [`spikes/w7-run-provenance/`](../../spikes/w7-run-provenance/README.md)

## Acceptance test

For this first part, the spike and the proposal:

1. On a real run of the demo (synthetic data), every Bronze, Silver and Gold snapshot is read through the catalog, and the spike establishes what ties each one to the run that wrote it.
2. Each proposed link rule is checked against an independent answer:
   - Bronze: the `_dlt_load_id` values each snapshot added;
   - Silver and Gold: dbt's `execute` timings and the Dagster run spans.
3. ADR-0015 proposes the rules, with their confidence and the cases they cannot decide. It also gives the upstream verification, the validation plan for the implementation, and a replacement path.

## Result

`spikes/w7-run-provenance/run.sh`: 18 checks, all passed (2026-12-13, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root). Two syncs and two Dagster runs; 21 tables and 70 snapshots at the end.

## Findings

1. **No writer names its run in Iceberg metadata.** Summaries hold counts only; none of 13 run identifiers appears. dlt 1.33.0 calls PyIceberg's `append` without `snapshot_properties`.
2. **Bronze:** each of the 43 snapshots holds exactly one dlt load. `ingest.py` can record the link itself, exactly, without reading data.
3. **Silver and Gold:** each of the 27 snapshots falls inside the `execute` window of exactly one dbt model execution, 29 to 62 ms before the window closes. The link can be inferred from dbt's own artifacts.
4. **Reads:** no input changed while a model read it. A sync during a Dagster run could change that, so ADR-0015 marks such reads `ambiguous`.
5. **Table identity:** no table was re-created and no snapshot left the history between the runs.
6. **The spike's own first runs found three bugs in the spike, fixed before the final run:**
   - PyIceberg's `Summary` iterates as a model, not as a mapping;
   - `check_assets.py wait` prints no run ID;
   - `run.sh` did not check `analyze.py`'s exit status.

## Waiting on the founder

- ~~ADR-0015 decision 1~~ approved by the founder on 2026-12-14 in the agent session, as proposed: exact Bronze links from `ingest.py`, inferred Silver and Gold links from dbt's timings, and the collector recording the whole snapshot history (a change to ADR-0008). The founder asked to hold the implementation until a separate design request (CDC, change data capture) is assessed.
- ~~ADR-0015 decision 2~~ approved by the founder on 2026-12-15 in the agent session, as recommended: the OpenLineage export later, with the mapping fixed now.
- Review and merge this PR; both decisions are taken.
- The implementation of the linker follows. ADR-0014's extractors are merged (#57, #58, 2026-12-14); it still needs ADR-0008's collector, and the founder holds new implementation until the change data capture (CDC) decisions are taken.

## Evidence

```text
$ MG_SPIKE_OUT=... MG_SPIKE_RAW=... spikes/w7-run-provenance/run.sh   # 2026-12-13
ok - Playground and Dagster started
ok - phase 1: ingest sync
ok - phase 1: Dagster run e33731b4-d74e-4109-b5ec-e65ea3b86054 succeeded
ok - snapshots1.json: snapshots of every Bronze, Silver and Gold table read through the catalog
ok - phase 2: ingest sync
ok - phase 2: Dagster run 7195bdc9-980e-44d4-ad65-a4d567c89ac1 succeeded
ok - snapshots.json: snapshots of every Bronze, Silver and Gold table read through the catalog
ok - dbt's run_results.json of both runs copied
# table identity across runs: 20 tables after the first run; a new table-uuid after the second: 0 []; earlier snapshots no longer in the history: 0 []
# snapshot summaries and table properties holding a dlt load ID, Dagster run ID or dbt invocation ID: 0 (13 IDs searched)
# bronze: 43 snapshots in 7 tables
ok - bronze: each snapshot added the rows of exactly one dlt load (43 of 43)
ok - bronze: every load ID found in a snapshot is one that `ingest.py sync` reported
ok - bronze: every load ID that sync reported for a table is in exactly one snapshot of that table
ok - bronze: every snapshot was committed while a sync ran (host clock)
ok - one dbt run directory per Dagster run, named after its run ID (2 found)
# dbt models by materialization: {'incremental': 28}
# snapshots of a model's table inside its execute window, per model execution: {0: 1, 1: 27}
ok - every model result has an execute timing and a manifest node
# silver and gold: 27 snapshots in 14 tables
ok - silver and gold: every snapshot falls inside the execute window of a model of its table (27 of 27)
ok - silver and gold: no snapshot falls inside two model executions
ok - silver and gold: every snapshot was committed during a Dagster run
# dbt model inputs: 44 (model execution, input table) pairs; 42 with a snapshot committed before the execute window; without any snapshot yet: [...returns <- bronze.raw_returns, ...fct_order_items <- silver.returns]
ok - dbt: no input table got a new snapshot while a model that reads it executed
# all checks passed
```

Also run: `ruff check` and `ruff format --check` (`demo/ruff.toml`), `mypy --strict` on `analyze.py`, `shellcheck` on `run.sh`, and `snapshots.py` against a local SQLite Iceberg catalog with two appends; pre-commit at every commit.
