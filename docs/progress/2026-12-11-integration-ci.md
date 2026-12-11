# 2026-12-11 — First integration CI (M1 / W4)

- **PR:** [#21](https://github.com/Roan-NB1103/morrow-glow/pull/21) (draft), branch `claude/m1-integration-ci`, from `main`. It is independent of #17–#20.
- **Milestone:** M1, roadmap W4 deliverable "first integration CI". M1 is approved (`docs/status.md` on `main`).

## Acceptance test

1. A workflow runs `deployments/compose/scripts/smoke-test.sh` on a GitHub-hosted runner. It runs on pull requests and on `main` pushes that change `deployments/compose/` or the workflow itself, and by hand.
2. It uses the Docker Compose version the smoke test is verified with (5.7.1), from the upstream release, checked by SHA-256. A different binary stops the job before the test.
3. Same hardening as `ci.yml`:
   - plain-git checkout without stored credentials;
   - `permissions: {}`, with `contents: read` for the job;
   - no event payload inside `run:`;
   - no third-party actions;
   - actionlint and zizmor pass.
4. The steps after checkout pass locally (results below).

The workflow cannot run on GitHub until the founder moves it from `.github/workflows-pending/` to `.github/workflows/`: agents cannot write there.

## What changed

| File | Change |
|---|---|
| `.github/workflows-pending/integration.yml` | New workflow `integration`, job "Compose Playground smoke test" (30 min limit). |
| `docs/dependencies/inventory.toml` | New entry: Docker Compose 5.7.1 (Apache-2.0, release binary, SHA-256), pinned in the workflow. |

## Evidence

The run blocks after checkout ran locally, unchanged, with `RUNNER_TEMP` and `HOME` set to empty scratch directories. This is the same Linux x86_64 container with Docker Engine 29.9.3 used for all other verification. They ran on the `main` checkout, so the smoke test is `main`'s 62-check version; #19 raises it to 88.

| Step | Result |
|---|---|
| Download `docker-compose-linux-x86_64` v5.7.1 from the GitHub release | ok |
| `sha256sum -c` against `COMPOSE_SHA256` | `…/docker-compose: OK` |
| Install into `$HOME/.docker/cli-plugins/` | `docker info` lists the compose plugin at the scratch `HOME` path, not the system one, so the user directory takes precedence |
| `test "$(docker compose version --short)" = "$COMPOSE_VERSION"` | `5.7.1` = `5.7.1` |
| Version line | `Docker Engine 29.9.3, Docker Compose 5.7.1` |
| `deployments/compose/scripts/smoke-test.sh` | 62 ok, 0 not ok, "all checks passed", exit 0, 2 min 4 s; afterwards no `mg-smoke` container or volume left |

Negative check: the same binary with one byte appended gives `FAILED` and `sha256sum` exit code 1, so `set -e` stops the step before Compose is installed.

`pre-commit run --all-files` (gitleaks, actionlint, zizmor, inventory check) passes with the new workflow. `tools/license_watch.py` reports 26 entries, 0 failures and 2 warnings. Both warnings are about the Polaris entries' status, which #18 fixes.

## Decisions

- **Pinned Compose, not the runner's.**
  - The smoke test has been verified only with Compose 5.7.1. It relies on Compose features whose behaviour has not been checked on other versions: secrets from environment variables with owner and mode, `--wait`, and `compose wait` in #19.
  - The release binary's SHA-256 equals the published `.sha256` file and the plugin used for every local verification (`af426722…`).
  - The plugin goes into `~/.docker/cli-plugins`, which Docker searches before the system directory. The step checks the resulting version.
- **The Docker Engine stays the runner's.** It is verified locally with 29.9.3. The job log prints the runner's engine version, so a difference is visible.
- **Path filter.** The job pulls about 3 GB of images and takes several minutes, so it runs only when the Compose stack or the workflow changes. `doctor`'s Docker tests already run in `rust.yml` (staged).
- **No separate SBOM or image scan here.** Image provenance is W14.

## Limitations and follow-ups

- **After the move,** `pinned_in` of the Docker Compose entry must name `.github/workflows/integration.yml`, or `tools/license_watch.py` fails. The agent updates it in the next PR once the move is on `main`.
- linux/amd64 only, like the local verification.
- Docker Hub pull limits could slow or fail a run. Anonymous pulls on GitHub-hosted runners have been enough so far for `ci.yml`'s two images; this job pulls four.
- Later W4 checks (catalog round trip, DuckDB sandbox) extend `smoke-test.sh` and run here automatically.

## Waiting on the founder

- Review this PR.
- After it is merged, move `.github/workflows-pending/integration.yml` to `.github/workflows/`.
