# 2026-12-30: check `main` itself after every merge

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/158
- Summary: `AGENTS.md` 3.6 gains two rules the founder agreed in the session on 2026-12-30: after every merge the agent builds and tests the latest `origin/main` in a fresh worktree with an empty build cache and names the commit tested; a report of passing checks names what was checked and lists the relevant checks that did not run. `docs/decisions.md` records the reason.
- Why: the merge commit of #150 on `main` defined `http1::TIMEOUT` twice and the Control Plane did not compile, although the trial merge before review had passed; the trial merge was a local merge, not the commit that landed (fixed in #157). A shared build cache also ran a stale test binary built from a deleted worktree.
- Evidence: applying the rule once, `origin/main` at `8e97905` (after #157) in a fresh worktree with an empty cache: `cargo build`, `cargo test --workspace` (36 suites), clippy `-D warnings`, fmt and `tools/web-check.sh` pass. Not run: the Compose smoke test and live upstream tests (no Compose or upstream change since they last ran).
- Waits on the founder: review (`AGENTS.md` is owned by the founder, `CODEOWNERS`).
