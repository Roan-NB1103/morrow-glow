# 2026-12-28: spike, a container per pipeline run (ADR-0021, E2)

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/140 (draft)
- Summary: measured Dagster's `DockerRunLauncher` (a new container per run) against today's launcher on the demo pipeline. Nothing is decided by this PR: the founder has not approved a run-start design yet; the measurements feed that comparison.
- Evidence (measured 2026-12-28, 4 CPUs, 16 GB): `spikes/e2-run-launcher/startup.sh` and `e2e.sh current|docker`. About 6 to 10 s more per run (queued to run start 7.4–10.5 s today, 14.2–15.3 s per container), most of it dbt's parse at start (7.2 s); idle memory 747 and 745 MiB; the run container peaks at 905 MiB and is gone after the run.
- Waits on the founder: how the daemon reaches the Docker API (a body-checking filter of our own, rootless Docker or Podman, or Kubernetes later), and the new license CNRI-Python (`regex`, needed by `dagster-docker`).
