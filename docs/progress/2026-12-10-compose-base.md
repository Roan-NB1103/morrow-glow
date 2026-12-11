# 2026-12-10 — Compose base with PostgreSQL and RustFS

- **PR:** [#7](https://github.com/Roan-NB1103/morrow-glow/pull/7) (draft), branch `claude/m0-compose-base`
- **Milestone:** M0, Week 2 deliverable "Compose network, Postgres, RustFS (loopback bind, generated credentials, fail-closed, console off)"

## Summary

`deployments/compose/`: PostgreSQL 18.7 on an internal-only network without a published port, RustFS 1.0.7 with its S3 API on `127.0.0.1` and the console and update check off, images by digest, generated credentials passed as Compose secrets through `*_FILE`, dropped capabilities, health checks. Interim scripts generate secrets and wrap `docker compose` until the CLI's `init` and `up` exist.

## Evidence

`scripts/smoke-test.sh`: 26 checks pass in a throwaway project (fail-closed start-up for a missing file, unset and empty secret; loopback-only ports; default and wrong credentials rejected; update check off; no secret values in `docker inspect` or `compose config`). Five mutants of `compose.yaml` each fail their check. ShellCheck clean; `pre-commit run --all-files`: Passed.

## Waiting on the founder

- Review the technical choices listed in the PR (PostgreSQL 18.7, secrets from an environment file, RustFS outbound access) and accept PR #7.
