#!/bin/sh
# DuckDB sandbox spike (roadmap W4, ADR-0006 validation plan item 4, threat model
# TM-D1): DuckDB 2.0.1 reads the Playground's Iceberg table through Polaris with
# the sandbox settings, and is refused local files, other URLs, extensions and
# configuration changes.
# Usage: spikes/w4-duckdb-sandbox/run.sh
# Needs docker with compose, curl, gzip, sha256sum and uv on the host. Starts the
# Playground stack in a throwaway Compose project with generated credentials and
# removes it, its volumes and the credentials at the end. Exit 0 only if every
# check passes; checks marked "# TODO" are known gaps and are listed, not counted.
set -eu

dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
compose_dir=$(CDPATH='' cd -- "$dir/../../deployments/compose" && pwd)
project="mg-sandbox-$$"
work=$(mktemp -d)
umask 077
failures=0

ok() { echo "ok - $1"; }
not_ok() { echo "not ok - $1"; failures=$((failures + 1)); }

export COMPOSE_PROJECT_NAME="$project" MG_COMPOSE_SECRETS_DIR="$work/secrets"
# Port 9000 may be taken by a running Playground.
export MG_RUSTFS_S3_PORT="${SPIKE_S3_PORT:-19500}"
export SPIKE_DIR="$dir" SPIKE_SITE="$work/site" SPIKE_EXTENSIONS="$work/extensions"
dc() { "$compose_dir/scripts/compose.sh" --progress quiet -f "$dir/compose.sandbox.yaml" "$@"; }

cleanup() {
  dc --profile spike down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
# A handled signal would otherwise resume the script after cleanup.
trap 'exit 130' INT
trap 'exit 143' TERM

echo "# DuckDB sandbox spike, project $project"

# 1. Client dependencies, fetched on the host and checked before they are mounted.
if uv pip install -q --target "$SPIKE_SITE" --python-platform x86_64-manylinux_2_28 --python-version 3.13 \
  --require-hashes --only-binary :all: --no-deps -r "$dir/requirements.txt"; then
  ok "DuckDB installed from hashes ($(du -sh "$SPIKE_SITE" | cut -f1))"
else
  not_ok "DuckDB installed from hashes"
  exit 1
fi
# DuckDB also checks each extension's signature when it loads it; the W3 writer
# spike shows that it refuses a tampered copy.
ext="$SPIKE_EXTENSIONS/v2.0.1/linux_amd64"
mkdir -p "$ext"
for name in iceberg httpfs avro; do
  curl -fsS --proto '=https' "https://extensions.duckdb.org/v2.0.1/linux_amd64/$name.duckdb_extension.gz" |
    gzip -dc >"$ext/$name.duckdb_extension"
done
if (cd "$SPIKE_EXTENSIONS" && sha256sum --quiet -c "$dir/duckdb-extensions.sha256"); then
  ok "DuckDB extensions match the recorded SHA-256 checksums"
else
  not_ok "DuckDB extensions match the recorded SHA-256 checksums"
  exit 1
fi
# The clients run as uid 10011; the mounted files are read-only for them.
chmod -R a+rX "$SPIKE_SITE" "$SPIKE_EXTENSIONS"
chmod a+x "$work"

# 2. The Playground stack with generated secrets. The lakehouse bootstrap job
#    creates the catalog, the reader and writer principals and demo.events.
"$compose_dir/scripts/init-secrets.sh" >/dev/null
start=$(date +%s)
if dc up -d --wait --wait-timeout 180 >"$work/up.log" 2>&1 && dc wait lakehouse-bootstrap >>"$work/up.log" 2>&1; then
  ok "Playground stack starts and the lakehouse bootstrap completes ($(($(date +%s) - start)) s)"
else
  not_ok "Playground stack starts and the lakehouse bootstrap completes"
  sed 's/^/#   /' "$work/up.log"
  dc logs --no-color lakehouse-bootstrap 2>&1 | tail -20 | sed 's/^/#   /'
  exit 1
fi

# 3. Three synthetic rows, written as mg_writer outside the sandbox.
if dc run --rm --no-deps seed >"$work/seed.out" 2>&1 && grep -q '^# seed: demo.events has 3 rows$' "$work/seed.out"; then
  ok "writer seeds demo.events with 3 synthetic rows"
else
  not_ok "writer seeds demo.events with 3 synthetic rows"
  sed 's/^/#   /' "$work/seed.out"
fi

# 4. The sandbox checks, as mg_reader. The script exits 1 on a failed check;
#    the count below comes from its output.
dc run --rm --no-deps sandbox >"$work/sandbox.out" 2>&1 || true
cat "$work/sandbox.out"
grep -q '^ok - the table still has the 3 seeded rows$' "$work/sandbox.out" || not_ok "sandbox checks ran to the end"
failed=$(grep '^not ok' "$work/sandbox.out" | grep -vc '# TODO' || true)
failures=$((failures + failed))
todo=$(grep -c '^not ok.*# TODO' "$work/sandbox.out" || true)

# 5. No secret value in the clients' output or the stack's logs.
dc logs --no-color >"$work/stack.log" 2>&1
leaks=0
for name in MG_POSTGRES_PASSWORD MG_RUSTFS_ACCESS_KEY MG_RUSTFS_SECRET_KEY MG_POLARIS_DB_PASSWORD \
  MG_POLARIS_ROOT_SECRET MG_POLARIS_WRITER_SECRET MG_POLARIS_READER_SECRET; do
  value=$(sed -n "s/^$name=//p" "$MG_COMPOSE_SECRETS_DIR/compose.env")
  [ -n "$value" ] || { not_ok "secret $name was generated"; continue; }
  if grep -aqF "$value" "$work/seed.out" "$work/sandbox.out" "$work/stack.log"; then leaks=$((leaks + 1)); fi
done
if [ "$leaks" -eq 0 ]; then ok "no secret value in the clients' output or the stack's logs"; else not_ok "$leaks secret value(s) in output or logs"; fi

echo "# DuckDB: $(du -sm "$SPIKE_SITE" | cut -f1) MB; extensions: $(du -sm "$SPIKE_EXTENSIONS" | cut -f1) MB; known gaps (TODO): $todo"
if [ "$failures" -eq 0 ]; then echo "# all checks passed"; else echo "# $failures check(s) failed"; exit 1; fi
