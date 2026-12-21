# M2 milestone gate: status update

- Date: 2026-12-13
- PR: [#53](https://github.com/Roan-NB1103/morrow-glow/pull/53) (draft), branch `claude/m2-status-w7`, from `main`
- Milestone: M2 (approved), gate

## Summary

Every W5–W7 deliverable now has a PR, or waits on a founder decision ("Delegation" in `AGENTS.md`: stop and report at the gate). This PR updates `docs/status.md` only:

- M2's state: what is merged (#34–#48), what is in review (#49–#52), and what waits on a decision (execution lineage on ADR-0014, the backup and restore commands on #50's tool choice).
- "Waiting on the founder": the decisions of the four open PRs, one line each; the decisions that merged M2 PRs proposed and that are not recorded as decided (ADR-0013, #42, #44, #47, #48, upstream reports of the dbt-oss findings); the preview stage 1 blocker; branch clean-up reduced to the one stale branch left.

The "Current architecture" section is unchanged (state of `main` at 12aae6e); redrawing it for M2 is left for after the open PRs are decided.

## Evidence

- Pull requests read through the GitHub REST API on 2026-12-13: #1–#48 accepted into `main`, none closed otherwise; #49–#52 open as drafts.
- Remote branches (`git ls-remote --heads origin 'claude/*'`): `claude/m1-status-after-merges` and the four branches of the open PRs.
- Waiting items taken from the "Waiting on the founder" sections of `docs/progress/` files on `main` and of the open PRs.

## Revision 2026-12-13: the founder's decisions

The founder took the open M2 decisions on the same day, and `main` moved on (#50–#52 and #56 merged). This revision merges `main` into the branch and records them:

- `docs/status.md`: M2's state (the gate was reached, then work resumed on the backup and restore commands); the open PRs are now #49, #54 and #55; done items for ADR-0013, the backup tool, #51's run settings, ADR-0014, the Codespaces direction and the Japanese-output guard (#56).
- ADR status lines: ADR-0013 (decision 1 accepted, decision 2 option (a); validation item 3 marked done by #40–#43), ADR-0014 (direction approved), ADR-0010 (tool B chosen).
- New waiting item, added to the ADR-0008 line: the ADR-0014 extractors read JSON in Rust, and the workspace has no third-party crate yet, so basic execution lineage waits on the same crates decision as the collector.

Sources of the decisions: ADR-0013 and the Codespaces direction in the agent session (2026-12-13); #50, #51 and #52 by the founder's comments on those PRs (author `Roan-NB1103`, checked), each followed by the merge; #56, the setup-script change and the scheduled-run prompts in the agent session.

Evidence: `git log origin/main` shows the merges of #50, #51, #52 and #56; `Cargo.lock` on `main` lists only the workspace's own two packages; `demo/dbt/README.md` and `demo/dbt/runtime/adbc/duckdb.toml` show the Silver and Gold models running on dbt-oss 2.0.15 with DuckDB's own library.

## Waiting on the founder

- Review this PR; tick or reject the listed decisions.

Later the same day the founder approved `serde`, `serde_json` and the `cargo-deny` gate for the ADR-0014 extractors (agent session); `docs/status.md` and the ADR-0014 status line record it. `ureq` and the rest of ADR-0008 stay open.

## Revision 2026-12-13: new PRs of the resumed M2

After the founder's decisions, the agent opened #57–#60. This revision adds them to `docs/status.md`:

- M2's state: the ADR-0014 extractors (#57, #58 stacked on #57) and dbt's run directories on a volume (#59) in review; the first part of basic execution lineage/provenance (#60: spike and ADR-0015, Proposed); the backup and restore commands still in progress.
- "Waiting on the founder": the four PRs in the review line; a new item with the decisions inside the open PRs (ADR-0015's two decisions, #59's deviation from ADR-0014, #58's two notes); on the ADR-0008 line, ADR-0015's proposed change to the collector.

Evidence: open PRs read through the GitHub REST API on 2026-12-13 (#49, #53–#55, #57–#60, all drafts, no comment or review by the owner); the "Waiting on the founder" sections of the progress files of #57–#60; the founder's comment on #50 ("Approval to plan B.", author `Roan-NB1103`).

## Revision 2026-12-14: #61 and the second gate

The agent opened #61, the backup and restore commands (ADR-0010, tool B). With it every W5–W7 deliverable has a PR, so M2 is at its milestone gate again; basic execution lineage/provenance beyond the spike and ADR-0015 waits on ADR-0015's two decisions. This revision changes `docs/status.md`:

- M2's state: the second gate; #61 in review instead of "in progress".
- "Waiting on the founder": #61 in the review line; its decisions (ADR-0010 Accepted, the restore rule, two security rules) under "Decisions in the open M2 PRs".

Evidence: open PRs read through the GitHub REST API on 2026-12-14 (#49, #53–#55, #57–#61, all drafts, no comment or review by the owner since 2026-12-13T21:00Z); `origin/main` still at d252c07; the progress record of #61.

Later on 2026-12-14 the founder approved ADR-0015 decision 1 as proposed (agent session) and asked to hold further work until a separate design request; `docs/status.md` records it. Decision 2 stays open.

The same day the founder set how decisions are recorded: taken in the agent session, then recorded by the agent in the open PRs; a merge alone does not decide a PR's proposals. ADR-0015's status line in #60 now records decision 1.

## Revision 2026-12-14: CDC design study

The founder asked for a design study: how change data capture (CDC) fits the current architecture, building on the SCD2 dimension that already exists. In the agent session the founder approved the recommended basic direction: Bronze stays an append-only change log; deletes, the current state and SCD2 history are applied in dbt's Silver and Gold; file and database sources are brought to one change-event shape before Silver. This revision changes `docs/status.md`:

- M2's state: the CDC design study under "Outside the roadmap".
- "Waiting on the founder": a new item with the five open CDC decisions, and the basic direction as decided.

Evidence: dlt 1.33.0 (pinned) read in its installed package: the filesystem destination's merge strategies for Iceberg are `upsert` and `insert-only` (`cdc` is filtered out), and the Iceberg merge calls PyIceberg's `upsert` in batches of 1,000 rows without delete handling. The current generator, Bronze ingestion and dbt models on `main` (d252c07). ADR-0016 follows the remaining decisions; nothing is implemented yet.

Later the same day the founder chose option A for the demo data: extend the existing generator with an operation type, a sequence number and delete events, rather than a separate change-log dataset. `docs/status.md` records it; four CDC decisions stay open.

The founder then chose soft deletes, with deletes only for customers and products in the demo, and asked how restored rows and past states are reproduced. `docs/status.md` records the decision and the outline of the answer, which ADR-0016 will propose; three CDC decisions stay open. Evidence for the answer: dlt 1.33.0 creates each load ID from the Unix time at which the load package is created, increasing over time (`create_load_id` in `dlt/common/storages/load_package.py`).

The founder then chose to keep the record time in the versions table from the first stage (bitemporal reading of the versions table; Gold's SCD2 dimension keeps the source time only). Two CDC decisions stay open: when to add a database change-log reader and which one, and the place in the roadmap.

## Revision 2026-12-14: #57 and #58 merged

The founder merged #57 (dbt extractor) and #58 (dlt extractor). This revision changes `docs/status.md`: both PRs leave the review line and join the merged list; M2's state; the staged `rust.yml` now has the `cargo-deny` step; the project tree shows the extractors, `extract dbt` and `extract dlt`. #58's two notes on ADR-0014 stay open: merging the PR did not decide them.

Evidence: `origin/main` at b9c98c0 (#57 merged as 0e8038c, #58 as b9c98c0, its base retargeted to `main`); the check "Secrets scan and workflow audit" passed on b9c98c0. The two PRs that then conflicted with `main` were brought up to date by bringing `main` into them: #61 (`.pre-commit-config.yaml`, both hooks kept) and #49 (`docs/dependencies/inventory.toml`, both sets of entries kept); all 14 hooks pass on every file of each. One pair of open PRs still conflicts: #54 and #59 (`demo/dagster/README.md`); the second to be merged needs `main` brought in.

## Revision 2026-12-15: #58's notes accepted

In the agent session the founder accepted the two implementation notes that #58 added to ADR-0014. This revision brings `main` into this branch (b9c98c0, with #57 and #58), records the acceptance in ADR-0014's status line and in its notes, and moves the item in `docs/status.md` from the open decisions to the decided ones.

The same day the founder accepted #59's two differences from ADR-0014 decision 6 (export to the host instead of a read-only mount; retention by count only). `docs/status.md` records it; #59 adds both points to ADR-0014's implementation notes.

The same day the founder approved ADR-0015 decision 2 as recommended (the OpenLineage export later). `docs/status.md` records it and M2's state; #60 records it in ADR-0015's status line, its decision 2 and its progress record.

The same day the founder accepted #61's restore rule (unreferenced objects are not put back) and suggested declaring tables in advance, kept as a later improvement. `docs/status.md` records both; #61 notes them in ADR-0010 and its progress record.

The founder then accepted #61's security rule 1 (secrets-file lines); `docs/status.md`, ADR-0010 and #61's progress record note it.

The founder then accepted #61's security rule 2 (`pg_restore` as the database owner); one decision of #61 stays open: whether ADR-0010 becomes Accepted.

The founder then accepted ADR-0010 (status line changed here, since this PR already edits it; #61 records it in the results). Every decision inside the open M2 PRs is now taken; the item is removed from "Waiting on the founder".

The founder then chose the CDC database change-log reader (option A: after the generator's change events work through Silver and Gold, a source PostgreSQL in an optional Compose profile, read with dlt's `pg_replication`; adopted only after a spike). One CDC decision stays open: the place in the roadmap.

The founder then chose the place of CDC in the roadmap (option A: stage 1, the generator's change events through Silver and Gold, as an added M2 deliverable before M3; stage 2, the database change-log reader, after v0.1.0 in v0.2.x). Every CDC decision is now taken; the hold on new implementation ends. The open item now asks for the review of ADR-0016 and the roadmap change, which follow in a draft PR.

The agent then opened #62 (ADR-0016, Proposed, and the roadmap change). It names a breaking change of keys and columns, which the open CDC item now asks the founder to decide.

The founder then approved the breaking change that #62 names (version key from the sequence number; `is_deleted`/`deleted_at`). The open CDC item now asks only for the review of #62.

The founder then merged #54 and #55 (2026-12-15). #59 conflicted with `main` in `demo/dagster/README.md`; the agent merged `main` into it and resolved the conflict (a36e8ee). `docs/status.md` lists #54 and #55 as merged.

The agent then resumed basic execution lineage/provenance (2026-12-16) and opened #63: the dlt run reports record each Bronze table's snapshots (ADR-0015 decision 3 and validation item 6), checked end to end against the catalog. `docs/status.md` lists it under the M2 row and in the review item.

The agent then opened #64: `extract dbt` keeps each node's `timing` phases, so that ADR-0015 decision 4 can take the `execute` window. The rest of basic execution lineage/provenance, the linker (decision 7), needs the collector's snapshot history (decision 6), which waits on the founder's decision on ADR-0008; `docs/status.md` says so in the M2 row.

The agent then started CDC stage 1 (2026-12-16) and opened #65: the generator's change columns, random and late deletes and four fixtures, behind an optional `[cdc]` table. It proposes two changes to ADR-0016's plan (the option stays off in `generator.toml` until item 5; a product delete fixture), written into the plan in #62; `docs/status.md` asks the founder to confirm them in the CDC item and lists #65 under the M2 row and in the review item.

The agent then raised an open question for CDC item 2 before implementing it: the exact commit time of each load is in its run report (#63), not in the catalog, so Silver needs a way to read it. The options and the recommendation are in ADR-0016's plan (#62) and in the CDC item of `docs/status.md`. Items 2 to 5 now wait on that decision and on the merge of #63 and #65; the linker waits on ADR-0008. Every other M2 deliverable has a PR: **milestone gate**.

The agent then opened #66, the first part of CDC item 2: the change-event columns in Bronze, stacked on #65.

On 2026-12-16 the founder took the open decision in the agent session: option A, `ingest.py` keeps the commit records in a Bronze table (ADR-0016 decision 7). The founder also put #59 to #66 into `main` the same day; #49 is still open. The agent opened #67, the second part of CDC item 2: it records decision 7 in ADR-0016 and implements the commit records. `docs/status.md` records the decision as done, lists #49 and #67 for review, and keeps #65's two plan changes as still to confirm, because putting #65 into `main` did not decide them. Next: CDC items 3 to 5 (Silver, Gold, the as-of tests); the linker waits on ADR-0008.

## Revision 2026-12-20: vendor practice first, #67 merged

On 2026-12-20 the founder took these decisions in the agent session, and `docs/status.md` records them as done:

- Silver is redesigned from the finished product's requirements before Gold, with option A for its input shapes.
- #67's rule for the commit records is confirmed.
- Every design and module is first aligned with vendor practice. The agent chooses where vendors differ and reports afterwards.

The agent then reworked #68 (Silver and Gold, aligned with Databricks AUTO CDC, with a full load at a change of capture mode) and opened #69 (ADR-0001 to ADR-0015 compared with vendor practice).

The founder put #67 into `main` the same day, so #68 no longer depends on another open PR. They also decided that a commit record which cannot be derived needs only test cases and a known issue for now. The agent opened #70 for that. Next: CDC item 5 (the as-of tests).

## Revision 2026-12-20: CDC item 5 and the milestone gate

The agent then opened the two PRs of CDC item 5, both stacked on #68 and independent of each other: #71, the as-of queries and their end-to-end checks (half-open windows, `valid_at`, `valid_at_period_end`, "known at" by the commit time), and #73, `[cdc]` on in the shipped `generator.toml` and `bronze.toml`, so that the demo itself runs the change logs. With these, every M2 deliverable has a PR except the linker (waits on ADR-0008) and preview stage 1 (blocked): **milestone gate** again. `docs/status.md` lists both for review after #68.

While checking the demo with change logs on, the agent found that the Dagster integration test fails on `main` since #58 (the `dlt-runs` volume came without its init step in that test) and opened #72, a fix to the test scripts only (with a second fix for a timing race in one retry check, found in a later run); no workflow runs that test yet, so the founder decides whether one should. With #72's fix, the test then showed that nine of #68's SQL tests would not be Dagster asset checks (several parents or none). #68 now follows dbt's and dagster-dbt's documented rules: generic tests per table, `meta.dagster.ref` for tests with several parents, a declared dependency for the test that reads no table, and source tests as checks; every one of its 200 tests is an asset check. The agent also brought #49 up to date with `main`.

## Revision 2026-12-21: #68 and #73 merged; smaller PRs

The founder merged #68 (Silver and Gold of CDC stage 1) and #73 (`[cdc]` on in the demo). They also said that one PR held too much to review: #68 had grown to 49 files and a description of about 20,000 characters. From now on each PR has one purpose and a description of about one screen (what and why, at most three review points, a short evidence summary, a link to its progress file); history and logs stay in the progress files. The agent shortened the descriptions of the open PRs accordingly. `docs/status.md` lists #68 and #73 as merged; #71 is now independent.

Later the same day the founder set the limits: a description of at most 1,000 characters, without the template's checklist, AI-assistance section and footer, since GitHub already shows the agent's work; a diff of about 100 lines, split above 400 (tests and docs count, generated files and lockfiles do not), following Google's "Small CLs" guidance and SmartBear's review study; and an index of related PRs and files instead of prose. The agent rewrote the open PR descriptions to fit and wrote the rules into `AGENTS.md` (#74). #71 (719 lines) and #49 (976 lines) predate the limit and stay as they are while in review.

## Revision 2026-12-21: #71 merged; CDC stage 1 complete

The founder merged #71 (the as-of queries), the last item of CDC stage 1. Every stage 1 item of ADR-0016's validation plan has now merged, so `docs/status.md` asks the founder whether ADR-0016 becomes Accepted, together with the product delete fixture that is still to confirm. #74 (the PR rules in `AGENTS.md`) merged the same day.

## Revision 2026-12-21: realistic demo sales

The founder asked why the demo used a fixture product that never sells (`PF001`) instead of realistic sales, and asked for a few long-sellers, holiday uplifts, a seasonal weighting per product and short trends. The agent's plan, approved the same day, also adds a long tail and a product lifecycle. The generator's demand model is in review as three stacked PRs under the 400-line limit (#75, #76, #77); with it on in the demo, three random product deletes fall inside the period. The agent withdrew its request to accept ADR-0016 until the product lifecycle and a Gold check on deleted products' revenue have followed.
