# 2026-12-30: three CI workflows are active

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/171
- Summary: the founder moved `rust.yml` (#167), `web.yml` (#166) and `backup-restore.yml` (#168) into `.github/workflows/`. The documents and comments that called them staged now say what runs. `docs/status.md` is left for the milestone gate.
- First runs on GitHub: `rust` and `web` passed on `main` (65985ac); `backup-restore` failed on its first run, which found the bug fixed by #169, and then passed all 31 checks on #168.
- Still staged: `integration.yml`, `demo.yml`, `license-watch.yml`, `codespaces-watchdog.yml`.
- Waits on the founder: review.
