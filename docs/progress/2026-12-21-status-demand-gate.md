# M2 milestone gate after realistic demo sales: status update

- Date: 2026-12-21
- PR: [#81](https://github.com/Roan-NB1103/morrow-glow/pull/81) (draft), branch `claude/m2-status-demand-gate`, from `main` (73a0248)
- Milestone: M2 (approved), gate

## Summary

The deliverables the founder added to M2 on 2026-12-21 are merged: the generator's demand model (#75–#77), the product lifecycle that replaced the fixture product `PF001` (#78, #79) and the Gold data test that deleted products keep their past sales (#80). With #49, #53, #69, #70 and #72, every open PR merged on 2026-12-21, so M2 is at its milestone gate again. This PR updates `docs/status.md` only:

- M2's state: the PRs that were "in review" are recorded as merged, and the realistic demo sales are done.
- "Waiting on the founder": no open PR but this one; the product delete fixture question is closed by the lifecycle; `backup-restore.yml` (#61) and `codespaces-watchdog.yml` (#49) were merged while still staged and join the list of workflow moves; ADR-0016 acceptance is asked in the agent session.

## Evidence

- Pull requests read through the GitHub REST API on 2026-12-21: #49, #53 and #68–#80 closed by merges into `main`; no PR open before this one.
- `main` at 73a0248 differs from the tree the CDC and lifecycle checks ran on (the branch of #80) only in `docs/progress/2026-12-21-product-lifecycle.md`.
- Remote branches (`git ls-remote --heads origin 'claude/*'`): this branch and the stale `claude/m1-status-after-merges`.

## Waiting on the founder

- Accept ADR-0016, or not (asked in the agent session).
- The workflow moves, ADR-0008 and the spending approvals already listed in `docs/status.md`.
