# 2026-12-29: license check accepts the project's own local base images and runs on every commit

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/143 (draft)
- Summary: `tools/license_watch.py` failed on `main` for `spikes/e2-run-launcher/Dockerfile` (#140), whose stages start from the project's own local images (`morrow-glow-dagster:local`, `morrow-glow-pipeline:local`). Two changes:
  - Dockerfiles now skip such images, as Compose files already did. A local image has no stable digest (each build gives a new one), and what goes into it is pinned where it is built: digest-pinned external base images and hash-locked packages, checked in the Dockerfile that builds it.
  - Root cause of the late failure: the pre-commit hook started this check only for some file patterns, and Dockerfiles were missing although the check reads them since 2026-12-24. The hook now runs on every commit (`always_run`), offline, 0.6 s (measured).
- Practice checked: Docker's "Building best practices" (docs.docker.com/build/building/best-practices/, read 2026-12-29) recommends pinning base images by digest for supply-chain integrity, and reusable stages in one Dockerfile for images with much in common; it says nothing on referencing locally built tags. The production Dockerfiles use stages; only the spike uses local tags.
- Evidence:
  - `python3 tools/license_watch.py` on `main`: 2 failures before, 0 after.
  - A commit with an unpinned `FROM python:3.13-slim` Dockerfile is refused by the new hook. With `main`'s configuration, the same file is skipped ("no files to check").
- Waits on the founder: review. Follow-up: audit the other hooks' file patterns (separate PR).
