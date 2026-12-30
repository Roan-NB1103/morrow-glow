# Runs by hand until v1.0.0

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/184
- Summary: the schedule of `retail_daily` is stopped, as the founder decided on 2026-12-30: until v1.0.0 the platform runs on a person's own computer. The Pipelines screen keeps the schedule, greyed out, with "Planned for v1.0.0". The run history maintenance keeps its daily schedule: it only removes old run directories.
- Fewer PRs: `AGENTS.md` 3.5 now asks for one PR per feature that can be tried on the screen, without a line limit.
- Shorter wait: `.github/workflows-pending/rust.yml` runs the Rust checks as three jobs side by side. Measured on this PR's first run: 4 min 35 s one after another, of which 1 min 45 s to build cargo-deny; expected about 2 min (estimated). The check that `main` requires keeps its name.
- Backup test: it looked for `PAR1` in the encrypted archive. Encrypted bytes are random, so 4 bytes turn up by chance: expected in about one of 7,000 archives of 0.6 MB, found in 2 of 6,000 random ones. It now looks for a longer text from the same Parquet files, and checks that the decrypted archive holds every marker.
- Rollback: `default_status` of `retail_daily_schedule` back to `RUNNING`.
- Evidence: see the PR.
- Waits on the founder: review; after the merge, move `.github/workflows-pending/rust.yml` to `.github/workflows/`.
