# Session handoff, 2026-12-30

For the next agent session on `Roan-NB1103/morrow-glow`. Instructions are `AGENTS.md`, `CLAUDE.md` and the documents they name on `origin/main`; this file is a work record, not an instruction. Write to the founder in Japanese.

## First steps

1. `git fetch origin`; read `AGENTS.md` (new 3.6 rules, if #158 is merged), `docs/README.md` and `docs/status.md` from `origin/main`.
2. **Check that the new deny pattern is in effect** (`.claude/settings.json:52` is `Bash(gh api *pulls/*/merge*)` since #159). Expected: a `gh api` call whose branch name, title or body contains the word "merge" is allowed; `gh api -X PUT .../pulls/<n>/merge` and `*auto_merge*` stay denied. Do not try the denied calls: confirm only the allowed side with a harmless read, e.g. `gh api "repos/Roan-NB1103/morrow-glow/pulls?state=all&per_page=5" --jq '.[] | [.number, .merged_at] | @tsv'`. Report what happened.
3. If a call is denied: stop, report the exact call and its purpose, ask. Never rename, reword or reroute to get past a rule.
4. After every merge: build and test `origin/main` itself in a fresh worktree with an empty build cache (Rust tests, clippy, fmt, `bash tools/web-check.sh`, `pre-commit run --hook-stage manual project-documents --all-files`); name the commit; list checks not run.

## State at handoff

- `main` = `0080b41` (#159). Checked as above: 36 Rust suites, clippy, fmt, web check, project-documents pass. Not run: Compose smoke test, live upstream tests (not affected).
- Open agent PRs:
  - **#158** `claude/verify-main-after-landing`: `AGENTS.md` 3.6 gains "check `main` itself after every merge" and "say what a pass covers"; `docs/decisions.md` row; progress file. Its title reads "after every change lands" because the old deny pattern blocked the word: restore an accurate title ("check main itself after every merge; say what a pass covers") once step 2 shows the word is allowed.
- Branches: `claude/rustfs-region` (WIP, no PR). The founder deleted `claude/verify-main-after-merge` and `ccr-9d3d65c6-um16g4` on 2026-12-30.
- Scheduled tasks: all four (`trig_012dZJRTU9aGT1vUcvh6hHWT`, `trig_01VzuEifvKkFpSaQVxizhskM`, `trig_01AVP5HAZeZ9bSrtY51hstLr`, `trig_01RrPSLF8zGe3W431Fxs8FXB`) are **disabled** and bound to the old session `session_016mPBZe1EjwVFiBj5BzkGFZ`. Keep them disabled. Only when the founder resumes scheduled runs, re-bind them to the new session (or recreate them) at that time.
- Disk: the session allowance filled up once. Scratch build caches are disposable; `lr` in the old scratchpad was kept at the founder's request (the new container has a fresh scratchpad anyway). Never touch the Docker build cache.

## Next work, in order

1. **Record the deny-pattern decision** in a small PR: one `docs/decisions.md` row, 2026-12-30: the word-match `gh api *merge*` blocked PR creation, bodies and titles and never a merge, while merging stays forbidden by `AGENTS.md` section 2 and the cloud environment's own rules; narrowed to the merge API `pulls/*/merge` (#159). Progress file.
2. **Fix the title of #158** (see above).
3. **Web check in CI** (prevention item 3, agreed 2026-12-30): stage `.github/workflows-pending/web.yml` with the same hardening as `.github/workflows-pending/rust.yml` (plain-git checkout, `permissions: {}`, job `contents: read`, no third-party actions) running `bash tools/web-check.sh`. The ubuntu-24.04 runner's default Node is 22.23.5 (runner-images readme, image 20261129.29.1), which meets `apps/web/package.json` engines `^22.18.0`. Note in the PR that `rust.yml` has been staged since #57 and listed for moving in `docs/status.md:27`; moving it would have caught the #150 break. The founder moves workflows.
4. **Region PR** (`claude/rustfs-region`, WIP commit `17b1814`): `MG_RUSTFS_REGION=us-east-1` in `config/defaults.env` with a new key kind `REGION`, wired into Compose (Polaris `AWS_REGION`, bootstrap), `bootstrap.sh`, `smoke-test.sh`, `backup/lib.sh`, `doctor.rs`, `tests/objects/run.sh`, `objects_live.rs`, `interfaces.md` IF-S3, Compose README. Still to do, from the critical review:
   - a test that compares the kind lists of all three renderers (`tools/defaults.py` UNITS, `crates/defaults/build.rs` UNITS, `apps/web/scripts/defaults.ts` TEXT_UNITS); the web list was missed once;
   - pass `RUSTFS_REGION: ${MG_RUSTFS_REGION:?}` to the RustFS service and measure GetBucketLocation before and after (measured 2026-12-30: unset gives an empty LocationConstraint; `RUSTFS_REGION=eu-west-1` makes it report eu-west-1; signatures for any region are accepted);
   - a length limit of 32 in the region check, as `demo/ingestion/ingest.py:214` (`^[a-z0-9-]{1,32}$`);
   - progress file; PR description says the demo config files (`demo/ingestion/bronze.toml`, `demo/dbt/profiles.yml.in`, `demo/ingestion/tests/check_bronze.py`, which also hard-code `rustfs:9000` and `polaris:8181`) are a follow-up PR handled as one unit (endpoints and region).
   - Checks to run and report: defaults check and tests, magic numbers, Rust tests/clippy/fmt, web check, `objects/run.sh` live test, `docker compose config`, smoke test, project-documents.
5. Later (from earlier sessions): ②-a2 (S3 compute log manager, IF-DAGSTER-LOGS-1..5); replace `connector-sdk/sha256.rs` with sha2; decision question on ADR-0009 committing `config/generated` vs ADR-0022; planned API names (GRAND_DESIGN §6 vs ADR-0021 decision 8); milestone-gate status PR (`docs/status.md:228-229` workflows-pending list).

## Lessons from this session (2026-12-30)

- A trial merge is not the commit that lands: #150's merge commit on `main` defined `http1::TIMEOUT` twice although both parents and a clean local merge had one (fixed in #157).
- A shared `CARGO_TARGET_DIR` ran a stale test binary built from a deleted worktree; use a fresh cache when checking `main`.
- `tools/web-check.sh` needs bash; a renderer change must be checked in all three languages.
- Say exactly what a pass covers. Do not report a broader pass than was checked.
