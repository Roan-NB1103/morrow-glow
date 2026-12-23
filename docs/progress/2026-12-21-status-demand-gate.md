# M2 milestone gate after realistic demo sales, and the frame-first re-plan

- Date: 2026-12-21 (UTC), 2026-12-22 (JST)
- PR: [#81](https://github.com/Roan-NB1103/morrow-glow/pull/81) (draft), branch `claude/m2-status-demand-gate`, from `main` (73a0248)
- Milestone: M2 (approved), gate

## Summary

The deliverables the founder added to M2 on 2026-12-21 are merged: the generator's demand model (#75–#77), the product lifecycle that replaced the fixture product `PF001` (#78, #79) and the Gold data test that deleted products keep their past sales (#80). With #49, #53, #69, #70 and #72, every open PR merged on 2026-12-21 or 2026-12-22 (JST), so M2 is at its milestone gate again. This PR updates `docs/status.md` only:

- M2's state: the PRs that were "in review" are recorded as merged, and the realistic demo sales are done.
- "Waiting on the founder": no open PR but this one; the product delete fixture question is closed by the lifecycle; `backup-restore.yml` (#61) and `codespaces-watchdog.yml` (#49) were merged while still staged and join the list of workflow moves; ADR-0016 is Accepted (founder, agent session, 2026-12-22); its status line and the wording of validation item 1's acceptance (`[cdc]` on against off, since the goldens were re-baselined on purpose) are updated, and so is the matching roadmap row.

Re-plan (founder decision in the agent session, 2026-12-22): the whole application frame first, every screen of M3–M6 on real data and Open Ontologies included, in five days; then the founder's design proposals; then the internal design, deepened together in iterations. This PR records it in `ROADMAP_16_WEEKS.md` ("Re-plan 2026-12-22") and sets M3–M6 to "approved for the frame" in `docs/status.md`. The founder kept the scheduled runs paused and the PR rules as they are.

Update of the same day (founder, agent session): the frame is a skeleton (layout, operation feel, charts and indicators; the founder's logo, screen drafts and palette come later), built on Laravel Rust after a spike (ADR-0017, #92), with Rust 1.99.0 (#91) and the web application's own dependency checks approved together. The five days now are: ADR, toolchain and Control Plane API; the web application with Overview and a one-command start; catalog and lineage; ontology (Open Ontologies time-boxed, else labelled sample data) and metrics; agent audit with sample data, guide, screenshots and a clean-clone run. Read-only MCP, live Playground data and the release rehearsal move to the iterations; #88 and #89 are superseded and #90 is paused. `docs/status.md` lists the open PRs.

## Evidence

- Pull requests read through the GitHub REST API on 2026-12-21: #49, #53 and #68–#80 closed by merges into `main`; no PR open before this one.
- Dagster integration test on a checkout of `main` (73a0248), 2026-12-22: 203 checks ok, 0 not ok; each of the manifest's 201 dbt tests is an asset check on the model it tests, and all 201 ran and passed. The earlier Dagster run of #80 used a first version of the new data test; this run covers the merged version.
- `main` at 73a0248 differs from the tree the CDC and lifecycle checks ran on (the branch of #80) only in `docs/progress/2026-12-21-product-lifecycle.md`.
- Remote branches (`git ls-remote --heads origin 'claude/*'`): this branch and the stale `claude/m1-status-after-merges`.

## Waiting on the founder

- The workflow moves, ADR-0008 and the spending approvals already listed in `docs/status.md`.
