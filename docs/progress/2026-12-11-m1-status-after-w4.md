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

## Review pass (later on 2026-12-11)

The agent reviewed the open PRs while the founder was away and fixed two problems in this one.

- **The status was stale.** The waiting list did not mention #27, #28 and #29, which were opened after this PR. D007 also still read as open with no decision. Both are added, and so is the note that ADR-0010 would add backup to M2.
- **Wrong labels and references.**
  - The project tree listed `docs/architecture/` as planned, although this PR adds the pictures there.
  - Seven references on `main` still called merged PRs (#8, #9, #12, #16) "draft PR":
    - in ADR-0001's verification table, which also still said "to be written" for ADR-0006 and the DuckDB sandbox;
    - in ADR-0002;
    - in the telemetry inventory;
    - in threat model rows TM-R5 and TM-C4.
  - Those are corrected here. TM-G3 has the same problem, but #27 changes that row, so it is corrected there to avoid a conflict.

`git grep "draft PR #"` outside `docs/progress/` now finds only TM-G3. All four open branches were merged together without conflicts. A relative-link and anchor check of the changed Markdown found no problems, on each branch and on the combination.

## ADR-0011 accepted (later on 2026-12-11)

The founder merged #29 (a36ef27 on `main`) and accepted ADR-0011 with the parts the agent had proposed: TLS, role-based authorization, per-person audit, and the validation plan as the v1.0.0 release check. `main` was merged into this branch, and this PR records the acceptance, as it did for ADR-0007 and ADR-0009:

- ADR-0011: status Accepted; the v1.0.0 requirements no longer read as proposals; the OIDC library is still not chosen.
- Threat model, D007 section: the decision is recorded and links to ADR-0011; the options stay as the analysis behind it.
- `docs/dependencies/inventory.toml` (`openidconnect`) and the spike README: ADR-0011 is accepted, the library is a candidate.
- `docs/status.md`: #29 leaves the review list, ADR-0011 is ticked, and `claude/m1-auth-oidc-adr` joins the branches to delete. The `AGENTS.md` entry for D007 stays with the founder; a suggested text is in the list.

## Waiting on the founder

The list in `docs/status.md`. The decision that unblocks the remaining M1 agent work is ADR-0008.
