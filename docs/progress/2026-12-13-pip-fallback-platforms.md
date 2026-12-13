# Fix: the install scripts' pip fallback finds every compatible wheel

- Date: 2026-12-13
- PR: [#55](https://github.com/Roan-NB1103/morrow-glow/pull/55) (draft), branch `claude/m2-pip-fallback-platforms`, from `main` (independent)
- Milestone: M2 (approved). A bug in the pip fallback of the W5–W7 install scripts; found while verifying the Codespaces review environment (#49), whose image has pip and no uv.

## Problem

`demo/dagster/scripts/install-packages.sh`, `demo/ingestion/scripts/install-packages.sh` and `demo/dbt/scripts/install-runtime.sh` prefer uv. Without uv they call pip with `--platform manylinux_2_28_<arch>`. pip matches that one tag exactly (it expands only the legacy `manylinux2014`/`manylinux2010` names), so a package whose wheels carry an older tag is "not found", although uv's `<arch>-manylinux_2_28` target, the container's glibc and the hashes all accept it. On x86_64 with pip 24.0 the Dagster set failed on `cffi==2.1.1` and the ingestion set on `pydantic-core==2.50.5`; the dbt runtime happened to install.

## Acceptance test

1. With uv absent from `PATH`, all three scripts install their sets, and the Dagster and ingestion sets contain the same packages and versions as with uv.
2. The same command fails before the fix (the test catches the bug).
3. The uv path is unchanged.

## Result

The pip fallback passes one `--platform` per tag that uv's target accepts: `manylinux_2_28` down to `manylinux_2_5` on x86_64 (with `manylinux2014`, `manylinux2010`, `manylinux1`), down to `manylinux_2_17` on aarch64 (with `manylinux2014`). Hashes, `--only-binary`, `--no-deps` and the Python version are unchanged, so pip can still only install the pinned files.

## Evidence (2026-12-13, linux/amd64, pip 24.0, uv removed from `PATH`)

| Script | Before (`main`) | After | Compared with uv |
|---|---|---|---|
| Dagster packages | exit 1: no matching distribution for `cffi==2.1.1` | exit 0, 480 MB | same 108 `*.dist-info` (names and versions) |
| Ingestion packages | exit 1: no matching distribution for `pydantic-core==2.50.5` | exit 0, 354 MB | same 65 `*.dist-info` |
| dbt runtime | exit 0 | exit 0 | same `*.dist-info` as before |

`shellcheck` clean. Not checked: aarch64 (the tag list follows the same rule; no arm64 machine here).

## Waiting on the founder

- Review and merge. No decision needed.
