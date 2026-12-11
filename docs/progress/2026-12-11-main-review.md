# 2026-12-11 — Review of merged M0 work on `main`

- **PR:** [#15](https://github.com/Roan-NB1103/morrow-glow/pull/15) (draft), branch `claude/m0-main-review` (from `main` at 41ddda6)
- **Milestone:** M0 follow-up, requested by the founder on 2026-12-11 ("main もね": review `main` as strictly as the open PRs)

## Findings and changes

| # | Finding | Change | Evidence |
|---|---|---|---|
| 1 | `init-secrets.sh` wrote a secrets file with **empty values and exit 0** when no random value could be generated: `$(rand)` failed inside `printf` arguments, where `set -e` does not apply | Values are generated into variables first, so a failure stops the script before anything is written; INT/TERM now run the temp-file cleanup | With a `tr` that yields nothing: `main` → exit 0, file with 3 empty values; this branch → exit 1, nothing written. New smoke-test check |
| 2 | The smoke test checked "no password" only over loopback inside the PostgreSQL container. Other containers use its network address, which a different `pg_hba` line covers: with `POSTGRES_HOST_AUTH_METHOD=trust` added, all 41 checks still passed | New check over the network address (the probe `doctor` uses) | Mutant with `trust`: only the new check fails |
| 3 | The smoke test trapped INT/TERM with cleanup only and runs without `set -e`, so after Ctrl-C it resumed its checks against removed containers | INT/TERM exit after cleanup | ShellCheck clean |
| 4 | CI ran actionlint and zizmor only on `.github/workflows/`; workflows staged by agents in `.github/workflows-pending/` were checked only by local pre-commit | Proposed `.github/workflows-pending/ci.yml` (founder moves it over `.github/workflows/ci.yml`) also checks staged workflows | Steps run locally: exit 0 on this tree; a staged workflow expanding a PR title in `run:` fails both actionlint and zizmor |
| 5 | `README.md` said "Nothing in this repository is runnable yet" and "Week 1 in progress" | Current-state table now lists the local stack (PostgreSQL, RustFS) as verified locally, not in CI | Smoke test 42/42; Rust 30 tests + 5 end-to-end pass |
| 6 | `ROADMAP_16_WEEKS.md` W2 boxes for the merged Compose base, health/reset and `doctor` were unchecked; W1 Rust row did not say the CI is staged | Boxes checked; W1 note added | — |
| 7 | ADR-0002 validation plan had no status | Items 1, 2 and 4 annotated (done; shown in the spike #12; overwrite untested) | — |
| 8 | Compose README still called `doctor` planned | Links `doctor`; security table notes the new checks | — |

## Proposals that need the founder (not changed here)

- Move `.github/workflows-pending/ci.yml` over `.github/workflows/ci.yml` (finding 4).
- `.claude/settings.json` (agents must not change it): the deny rules are a second line of defense; some option spellings of the denied commands are not matched. The agent gave the founder the details in the session rather than in this public file.
- `.claude/hooks/session-start.sh`: a fresh cloud container has no ShellCheck, which the agents use to lint shell scripts; consider installing it (`uv tool install shellcheck-py`) in the hook or the environment's setup script.

## Checks

- `deployments/compose/scripts/smoke-test.sh`: 42/42 (about 50 s); two mutants each fail exactly one new check; no containers left.
- `cargo test --workspace --locked`: 24 + 6 passed; `-- --ignored`: 5 end-to-end passed.
- ShellCheck 0.11.0 clean on `deployments/compose/scripts/*.sh`; pre-commit passed.
