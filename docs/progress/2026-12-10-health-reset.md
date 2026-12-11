# 2026-12-10 — Playground health reporting and reset

- **PR:** [#10](https://github.com/Roan-NB1103/morrow-glow/pull/10) (draft), branch `claude/m0-health-reset`, **stacked on #7** (`claude/m0-compose-base`)
- **Milestone:** M0, roadmap W2 deliverable "health checks and reset"

## Summary

Faster and stricter container health checks (start interval 1 s within a 60 s start period, then three failures at 5 s mark a service unhealthy). `scripts/health.sh` reports every service and exits 0 only when all are healthy. `scripts/reset.sh` is a dry run by default; `--yes` deletes the project's containers, networks and data volumes; `--secrets` also deletes the generated credentials.

## Evidence

- Smoke test: 40/40 ok (26 from #7 plus 14 new), exit 0, about 50 s, nothing left behind.
- Five mutants (health check removed, dry run deletes, `down` without `--volumes`, `health.sh` always 0, old `retries: 20`) each fail the smoke test.
- ShellCheck clean; pre-commit passed.

## Waiting on the founder

- Review #7 first, then this PR; after #7 is merged, set this PR's base to `main`.
