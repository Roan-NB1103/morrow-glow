#!/bin/sh
# Container entry point of the dbt client (compose.dbt.yaml). Writes
# profiles.yml from the template profiles.yml.in with the Compose secret files,
# into a directory only the container user can read (secrets never pass through
# environment variables or the command line, ADR-0006), copies the read-only
# project to /tmp because dbt writes target/ and logs/ next to it, and runs dbt
# with the given arguments.
# MG_POLARIS_PRINCIPAL selects the catalog principal: mg_writer or mg_reader.
set -eu
# dbt creates its files world-writable under the container's default umask.
umask 077
case "${MG_POLARIS_PRINCIPAL:-}" in
  mg_writer) catalog_secret=polaris_writer_secret ;;
  mg_reader) catalog_secret=polaris_reader_secret ;;
  *) echo "error: MG_POLARIS_PRINCIPAL must be mg_writer or mg_reader" >&2; exit 2 ;;
esac
project=/opt/morrow-glow/dbt
rm -rf /tmp/profile /tmp/project
mkdir -m 700 /tmp/profile /tmp/project
# DuckDB looks for its extensions under $HOME/.duckdb (HOME is /tmp, in
# memory); they are the checked files of the image, read-only.
mkdir -p -m 700 /tmp/.duckdb
ln -sfn /opt/morrow-glow/duckdb-extensions /tmp/.duckdb/extensions
# Python reads the secret files itself, so no value appears in an argument list.
python3 -I - "$project/profiles.yml.in" "$MG_POLARIS_PRINCIPAL" "$catalog_secret" <<'PY'
import os
import re
import sys

template, principal, catalog_secret = sys.argv[1:]


def secret(name):
    with open(f"/run/secrets/{name}", encoding="utf-8") as handle:
        value = handle.read().rstrip("\n")
    if not re.fullmatch(r"[A-Za-z0-9]+", value):
        sys.exit(f"error: secret {name} is not alphanumeric")
    return value


values = {
    "MG_POLARIS_CLIENT_ID": principal,
    "MG_POLARIS_CLIENT_SECRET": secret(catalog_secret),
    "MG_RUSTFS_ACCESS_KEY": secret("rustfs_access_key"),
    "MG_RUSTFS_SECRET_KEY": secret("rustfs_secret_key"),
}
with open(template, encoding="utf-8") as handle:
    text = handle.read()
for name, value in values.items():
    text = text.replace(f"@{name}@", value)
if "@MG_" in text:
    sys.exit("error: profiles.yml.in has an unknown placeholder")
fd = os.open("/tmp/profile/profiles.yml", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as handle:
    handle.write(text)
PY
# Only the dbt project itself: not the runtime, scripts or tests.
cp -R "$project/dbt_project.yml" "$project/catalogs.yml" "$project/macros" "$project/models" "$project/data-tests" /tmp/project/
# Vendored dbt packages, if any (README.md, "Packages"): packages.yml lists only
# local packages under vendor/ (tests/check_packages.py), which dbt installs
# into the copy without network before each command.
for extra in packages.yml vendor; do
  if [ -e "$project/$extra" ]; then cp -R "$project/$extra" /tmp/project/; fi
done
cd /tmp/project
export DBT_PROFILES_DIR=/tmp/profile
exec python3 -s -c 'import sys; sys.argv[0] = "dbt"; from dbt.cli.main import cli; cli()' "$@"
