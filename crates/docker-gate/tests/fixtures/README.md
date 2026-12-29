# Fixtures of the Docker API filter

- `docker-py-7.2.0-launcher.json`: the requests docker-py 7.2.0 sends for the calls Dagster's `DockerRunLauncher` (dagster-docker 0.29.33) makes: create with the hardened settings of ADR-0021 decision 16, network inspect and connect, start, inspect, stop. Recorded on 2026-12-29 by `capture.py`, which answers on a Unix socket with canned replies; no Docker daemon was involved. Re-record with `python3 -I capture.py DIR > docker-py-7.2.0-launcher.json`, where `DIR` holds the unpacked docker 7.2.0 wheel. The names, paths and limits in it are examples.
- `policy-prod.json`: a policy that allows exactly that create.
