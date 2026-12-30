# Runs by hand until v1.0.0

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/184
- Summary: the schedule of `retail_daily` is stopped, as the founder decided on 2026-12-30: until v1.0.0 the platform runs on a person's own computer. The Pipelines screen keeps the schedule, greyed out, with "Planned for v1.0.0". The run history maintenance keeps its daily schedule: it only removes old run directories.
- Rollback: `default_status` of `retail_daily_schedule` back to `RUNNING`.
- Evidence: see the PR.
- Waits on the founder: review.
