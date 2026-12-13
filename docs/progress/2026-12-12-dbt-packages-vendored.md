# W6: dbt packages vendored (no runtime fetch)

- Date: 2026-12-12
- PR: [#45](https://github.com/Roan-NB1103/morrow-glow/pull/45) (draft), branch `claude/m2-dbt-packages-vendored`, from `main` (independent)
- Milestone: M2 (approved), roadmap W6, seventh deliverable ("dbt packages vendored (no runtime fetch)"); AGENTS.md technical guardrails ("dbt packages vendored, no runtime fetch")
- Decision records: [ADR-0013](../adr/0013-dbt-v2-with-duckdb-driver.md) (Proposed; its row on other hosts now notes the measured package behavior)

## Acceptance test

1. The project fetches no dbt package at run time: it lists none, and a check refuses any package that dbt would download (hub, git, tarball, private, `dependencies.yml`).
2. A package can still be used: a vendored local package installs and compiles with no network through the container's entry point.
3. Both are checked automatically: pre-commit and the end-to-end test.

## Result

- The project uses **no dbt package**. Nothing to vendor today; the deliverable is the rule, its check and a tested path for vendoring.
- `demo/dbt/tests/check_packages.py`: allows only `- local: vendor/<name>` entries in `packages.yml` (exact line match, no YAML parsing), refuses `dependencies.yml` and `packages:` in `dbt_project.yml`, and requires a `dbt_project.yml` and a license file in each vendored package and every `vendor/` directory to be listed. Self-test: 13 cases (2 allowed, 11 refused), all as expected.
- `demo/dbt/scripts/entry.sh` (and the end-to-end test's offline parse) copy `packages.yml` and `vendor/` into the container's copy of the project when they exist.
- `demo/dbt/tests/fixtures/mg_vendor_probe/`: a synthetic one-macro package. The end-to-end test vendors it into a copy of the project, adds a model that calls its macro and runs `entry.sh compile` with no network and dummy secrets: dbt installs it and the model compiles to `select 42 as answer`. With the previous `entry.sh` (which did not copy `vendor/`), the same probe fails (the macro is not found), so the test tells the two apart.
- pre-commit: `dbt packages (vendored local packages only)` on every change under `demo/dbt/`, and the check's self-test.
- README "Packages": the measured behavior, the rule and the steps to vendor a package. ADR-0013's evidence row updated.
- End-to-end test: 134 checks, all passed (2026-12-12, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root), including the two new ones.

## Finding: dbt-oss 2.0.15 installs packages by itself (measured 2026-12-12)

All with `docker run --network none`, the project's dbt-oss 2.0.15 runtime and a copy of the project:

| Project | `parse` | `deps` | Notes |
|---|---|---|---|
| no package | ok | ok, nothing to do | |
| one local package (`- local: vendor/...`) | ok: "Auto installing dependencies while running `dbt parse`", installed into `dbt_packages/` | ok | `compile` renders the package's macro; `build` also auto-installs ("... while running `dbt build`") |
| one hub package (`dbt-labs/dbt_utils` 1.3.0) | **fails**: "Failed to get index from https://hub.getdbt.com/api/v1/index.json ... dns error" | fails the same way | so with network it would download at every run |
| the same hub package in `dependencies.yml` | fails the same way | — | `dependencies.yml` is read too |

- `parse` succeeds even when a model calls a macro of a package that is missing, so the test uses `compile`.
- Git and tarball packages were not measured; they name a URL to download from, and the check refuses them.
- In the Playground the dbt container has no route out, so a listed hub package would make every run fail rather than download. Outside it, it would download code at run time.

## Evidence

**2026-12-13, after #44 was merged:** `main` (the metric golden query) was brought into this branch with a second merge commit (no rebase). The conflicts were in `.pre-commit-config.yaml` (both PRs added hooks: all three are kept), `demo/README.md` and `demo/dbt/README.md` (both contents kept). `check_packages.py check` and `check_metrics.py verify` pass on the result. `integration.sh` was run again, reusing an installed runtime: 140 checks, all passed (this PR's checks plus the unit-test and golden-query checks from `main`).

```text
$ MG_DBT_RUNTIME=... demo/dbt/tests/integration.sh   # 2026-12-13, after #44
ok - dbt packages: only vendored local packages, nothing fetched (vendored: none)
ok - a vendored local package installs and compiles with no network, through entry.sh (tests/fixtures/mg_vendor_probe)
ok - golden/small.json is the golden result for these landing files (demo/generator/tests/small.toml)
ok - the golden file equals the metrics computed from the landing files (11 rows)
ok - the golden query on Gold returns the golden result: 11 rows, total_revenue 4938.55, order_count 80, average_order_value 61.73
...
# all checks passed
#   (140 checks, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root)
```

**2026-12-13, after #43 was merged:** `main` (the SCD2 unit tests) was brought into this branch with a merge commit (no rebase). The conflicts were only in `demo/README.md` and `demo/dbt/README.md`, where both PRs had edited the same lines; both contents are kept. `integration.sh` was run again on the result, this time installing the dbt runtime itself: 136 checks, all passed (134 of this PR, the unit-test check of #43 and the runtime-install check that a reused runtime skips).

```text
$ sudo demo/dbt/tests/integration.sh   # 2026-12-13, runtime installed afresh
ok - dbt runtime installed: dbt-oss, DuckDB library and extensions match their recorded hashes
ok - dbt packages: only vendored local packages, nothing fetched (vendored: none)
ok - a vendored local package installs and compiles with no network, through entry.sh (tests/fixtures/mg_vendor_probe)
ok - first build as mg_writer: 8 Silver and 6 Gold models, their tests and unit tests (Summary: 133 total | 133 success); returns created empty
ok - the 3 unit tests (SCD2 versions, version at order time, local dates and DST) pass
...
# all checks passed
```

The first run, before the merge (2026-12-12):

```text
$ sudo demo/dbt/tests/integration.sh   # MG_DBT_RUNTIME and MG_INGEST_SITE reused
# dbt test project mg-dbt-17687
ok - dbt parse succeeds offline, without warnings
ok - dbt packages: only vendored local packages, nothing fetched (vendored: none)
ok - a vendored local package installs and compiles with no network, through entry.sh (tests/fixtures/mg_vendor_probe)
ok - Playground stack starts and the lakehouse bootstrap completes (16 s)
ok - Bronze: days 1 to 5 loaded
ok - first build as mg_writer: 8 Silver and 6 Gold models and their tests (Summary: 130 total | 130 success); returns created empty
...  (Silver and Gold compared with the landing files after each load step, the docs site: all ok)
ok - a build with no new Bronze rows leaves every Silver and Gold row as it was
ok - --full-refresh is ignored: same rows, no temporary table left in either namespace
ok - mg_reader cannot write: Polaris refuses its commit (403)
ok - dbt looks up only polaris and rustfs: no telemetry host, no CDN
ok - no connection attempt leaves the stack network
ok - no secret value in any output, dbt's files, the docs site or the stack's logs
# all checks passed
#   (134 checks, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root)
```

Also: ruff, ruff format and mypy --strict on `check_packages.py`; shellcheck on `integration.sh` and `entry.sh`; `pre-commit run --all-files` passes.

## Decisions in this PR (proposals, reversible)

1. **Vendored packages live in `demo/dbt/vendor/<name>/`, listed as local packages**, copied unchanged from a release with their license and recorded in the dependency inventory. Alternative: a private package mirror; more moving parts for a demo.
2. **Adding a package stays a reviewed change** (new dependency: license, version, security notices per AGENTS.md "Operating contract" 2); the check only enforces the form.

## Waiting on the founder

- Nothing blocks this PR.

## Next

Preview stage 1, once its two open points are settled (the DuckDB-WASM source for the docs page, and the commits to pin `actions/upload-artifact` and `actions/download-artifact`; see the [docs progress file](2026-12-12-dbt-docs.md)). With that, every W6 deliverable that does not need the founder has a PR.
