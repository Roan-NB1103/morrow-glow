# 2026-12-29: E2b part 1, Dagster's instance storage in PostgreSQL

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/144 (draft)
- Summary: Dagster's runs, event logs and schedules move from SQLite files on the `dagster-data` volume to PostgreSQL (database and role `dagster`), so the run containers of E2b can start without a writable volume for run storage (ADR-0021 decision 16). New: `dagster-postgres` 0.29.33 and `psycopg2-binary` 2.9.13 (inventory entries); the secret `MG_DAGSTER_DB_PASSWORD` (init-secrets, `doctor`); the one-shot job `dagster-db-setup` (`deployments/compose/dagster/db-setup.sh`, as Polaris's); `demo/dagster/scripts/with-db-password.sh`, which exports the password from its secret file because Dagster reads only variables. Run history kept in SQLite is not migrated.
- Decisions recorded (agent session, 2026-12-29): plan A, run storage in PostgreSQL; LGPL-3.0-or-later accepted for `psycopg2-binary` (ADR-0021 decision 16).
- Also: `tools/license_watch.py` failed on `main` (#140's spike Dockerfile); fixed in #143, merged into this branch.
- Evidence: `demo/dagster/tests/integration.sh`: all checks pass, including the leak search over a `pg_dump` of the `dagster` database.
- Not done here: run logs (compute logs) and local artifacts still on `dagster-data`, their destination is the next decision; the bundled libraries' licenses are to be checked one by one before an image is published (D011).
- Waits on the founder: review; the destination of run logs and artifacts.
