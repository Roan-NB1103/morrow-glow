# 2026-12-30: RustFS counts as healthy only when S3 answers

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/173
- Summary: the RustFS health check asks `/health/ready` instead of `/health`, in Compose, the `doctor` test and the object reader's test. In RustFS 1.0.7 `/health` answers 200 while S3 still answers 503, so a service that waits for "healthy" could start too early.
- Found by one failure of `rustfs_image_defaults_fail` (`doctor` got HTTP 503) in the check of `main` after #170, while a smoke test ran on the same machine.
- Existing Playgrounds: Compose recreates the RustFS container on the next start, because its health check changed; the data volume stays.
- Evidence: see the PR.
- Waits on the founder: review.
