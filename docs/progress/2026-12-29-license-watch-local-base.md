# 2026-12-29: license check accepts the project's own local base images

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/143 (draft)
- Summary: `tools/license_watch.py` failed on `main` for `spikes/e2-run-launcher/Dockerfile` (#140), whose stages start from the project's own local images (`morrow-glow-dagster:local`, `morrow-glow-pipeline:local`). Compose files already skip such images; Dockerfiles now do the same, since those images' own Dockerfiles are checked.
- Evidence: `python3 tools/license_watch.py` on `main`: 2 failures before, 0 after.
- Waits on the founder: review.
