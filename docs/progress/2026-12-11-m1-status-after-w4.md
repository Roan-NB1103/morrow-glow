# 2026-12-11 — M1 status after the W4 PRs

- **PR:** [#26](https://github.com/Roan-NB1103/morrow-glow/pull/26) (draft), branch `claude/m1-status-after-w4`, from `main` (12aae6e).
- **Milestone:** M1 gate bookkeeping (`AGENTS.md` "Delegation": status updates go in a separate small PR).

## Summary

The founder merged #20, #21, #22 and #23 on 2026-12-11, after #24 and #25. No agent PR is open.

| Deliverable | PR | State |
|---|---|---|
| Registry ID schema | #20 | Done. ADR-0007 said "The founder accepts it by merging the PR"; its status is now Accepted. |
| First integration CI | #21 | Workflow staged in `.github/workflows-pending/integration.yml`; it runs once the founder moves it. |
| DuckDB query integration with sandbox settings | #22 | Spike merged. The W4 exit criterion (no `/etc/passwd`, no URL fetch) holds in the spike, and known gaps are recorded in TM-D1. The product query path follows D003 (ADR-0006, Proposed). |
| Snapshot/schema inspection, Polaris collector prototype | #23 | Design merged. ADR-0008 is still Proposed: merging the PR did not decide it. The implementation waits on that decision. |

Changes:

- `docs/status.md`:
  - The M1 state lists what is done and what is left.
  - In the founder's list, the PR review item is replaced by this PR.
  - All four staged workflows can be moved now.
  - ADR-0007 is ticked as accepted.
  - ADR-0008 is marked as still open on `main`.
  - The branch item names the merged agent branches as well.
- `ROADMAP_16_WEEKS.md`: W4 ticks "registry ID schema". The other W4 items stay open, each with a note on what is merged and what it waits on.
- `docs/adr/0007-canonical-resource-ids.md`: status Accepted; the crate's doc comment says so too.
- `docs/status.md`, new section "Current architecture" (founder request, 2026-12-11). It has three parts, each marking what exists on `main` and what is designed or planned:
  - a Mermaid diagram of the overall picture;
  - a Mermaid diagram of the core concepts;
  - the project tree annotated with each part's development state.
  Both diagrams render with `@mermaid-js/mermaid-cli` 11.17.1. The founder could not see them: the PR diff shows Markdown as text, and the GitHub mobile app does not render Mermaid. The rendered pictures are therefore committed as `docs/architecture/overview.png` and `docs/architecture/core-concepts.png` and shown as images; the Mermaid sources stay below them in collapsed sections.

## Evidence

On `main` at 12aae6e (2026-12-11):

```text
$ pre-commit run --all-files
gitleaks / actionlint / zizmor / dependency inventory / domains / domains-selftest: Passed
$ python3 tools/license_watch.py
27 entries; 0 failure(s), 0 warning(s), 0 not checked
$ cargo fmt --all -- --check && cargo clippy --all-targets --locked -- -D warnings && cargo test --locked
test result: ok. 32 passed / 6 passed / 19 passed; 7 ignored (need Docker)
CI "Secrets scan and workflow audit" on 12aae6e: success
$ cargo test --locked -- --ignored        # needs Docker
first run: 6 passed, 1 failed (rustfs_image_defaults_fail: one expected FAIL line missing from doctor's output; the run took about 39 s)
two further runs: 7 passed, 0 failed (about 8 s each); the test alone: passed
```

The first-run failure did not come back. It looks timing-dependent on a cold start and is left as a follow-up: find which line was missing and make the test wait for it.

## Waiting on the founder

The list in `docs/status.md`. The decision that unblocks the remaining M1 agent work is ADR-0008.
