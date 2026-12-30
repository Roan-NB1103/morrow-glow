# 2026-12-30: the inventory names the moved workflows

- PR: (added after opening)
- Summary: the founder moved `integration.yml`, `demo.yml` and `license-watch.yml` into `.github/workflows/` (#174, #175, #176). `inventory.toml` still named two of them at the old path, so the inventory check failed on `main` (32e69c9) and in the commit hook. The paths are corrected; Docker Compose's pin is now also checked in `backup-restore.yml`. The documents that called these workflows staged are updated.
- Missed before the move: the workflows' commands were tried at the old path, not after a trial move.
- Still staged: `codespaces-watchdog.yml` (needs a token and a GitHub environment first).
- Evidence: see the PR.
- Waits on the founder: review.
