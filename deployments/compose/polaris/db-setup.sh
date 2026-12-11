#!/bin/sh
# One-shot job of the Playground (service polaris-db-setup, postgres image).
# Creates the PostgreSQL role, database and schema that Polaris persists its
# catalog in, and sets the role's password from the secret file. Idempotent: it
# runs on every start-up, so a changed secret takes effect at the next start.
# Connects to the postgres service as superuser with the password from its
# secret file. Exit 0 on success.
set -eu

for f in postgres_password polaris_db_password; do
  [ -s "/run/secrets/$f" ] || { echo "error: secret $f is missing or empty" >&2; exit 1; }
done
PGPASSWORD=$(cat /run/secrets/postgres_password)
export PGPASSWORD

# The password reaches psql through \set with a backtick command, so it is in
# no command line. Statement logging is switched off for these sessions, so a
# failing ALTER ROLE does not write the password to the server log.
psql -X -q -v ON_ERROR_STOP=1 -h postgres -U postgres -d postgres <<'SQL'
SET log_statement = 'none';
SET log_min_error_statement = 'panic';
\set polaris_password `cat /run/secrets/polaris_db_password`
SELECT 'CREATE ROLE polaris' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'polaris') \gexec
ALTER ROLE polaris WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'polaris_password';
\unset polaris_password
SELECT 'CREATE DATABASE polaris' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'polaris') \gexec
REVOKE ALL ON DATABASE polaris FROM PUBLIC;
GRANT CONNECT ON DATABASE polaris TO polaris;
\connect polaris
CREATE SCHEMA IF NOT EXISTS polaris_schema AUTHORIZATION polaris;
SQL
echo "Polaris database ready: role polaris, database polaris, schema polaris_schema."
