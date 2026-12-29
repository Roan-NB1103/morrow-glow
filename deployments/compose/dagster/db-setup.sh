#!/bin/sh
# One-shot job (service dagster-db-setup, postgres image): creates the role
# and database of Dagster's instance storage and sets the role's password from
# the secret file. Idempotent: it runs on every start-up, so a changed secret
# takes effect at the next start. Exit 0 on success.
set -eu

for f in postgres_password dagster_db_password; do
  [ -s "/run/secrets/$f" ] || { echo "error: secret $f is missing or empty" >&2; exit 1; }
done
PGPASSWORD=$(cat /run/secrets/postgres_password)
export PGPASSWORD

# As deployments/compose/polaris/db-setup.sh: the password reaches psql
# through \set with a backtick command, never a command line, and statement
# logging is off for this session.
psql -X -q -v ON_ERROR_STOP=1 -h postgres -U postgres -d postgres <<'SQL'
SET log_statement = 'none';
SET log_min_error_statement = 'panic';
\set dagster_password `cat /run/secrets/dagster_db_password`
SELECT 'CREATE ROLE dagster' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'dagster') \gexec
ALTER ROLE dagster WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'dagster_password';
\unset dagster_password
SELECT 'CREATE DATABASE dagster OWNER dagster' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'dagster') \gexec
REVOKE ALL ON DATABASE dagster FROM PUBLIC;
GRANT CONNECT ON DATABASE dagster TO dagster;
SQL
echo "Dagster database ready: role dagster, database dagster."
