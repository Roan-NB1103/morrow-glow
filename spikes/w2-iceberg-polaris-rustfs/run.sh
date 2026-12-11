#!/bin/sh
# shellcheck disable=SC2016 # single-quoted sh -c scripts read their own positional parameters
# Upstream compatibility spike (roadmap W2): Iceberg tables through Apache Polaris 1.9.1
# on RustFS 1.0.7, written and read with PyIceberg 0.12.0.
# Usage: spikes/w2-iceberg-polaris-rustfs/run.sh
# Needs docker with compose, curl, uv and Python 3.13. Starts a throwaway Compose
# project with generated credentials and removes it, its volumes and the credentials at
# the end. Exit 0 only if every check passes.
set -eu

dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
project="mg-spike-$$"
work=$(mktemp -d)
umask 077
failures=0

ok() { echo "ok - $1"; }
not_ok() { echo "not ok - $1"; failures=$((failures + 1)); }
# expect DESCRIPTION COMMAND...: ok if the command succeeds.
expect() {
  desc=$1
  shift
  if "$@"; then ok "$desc"; else not_ok "$desc"; fi
}
rand() { LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1"; }
dc() { docker compose -p "$project" -f "$dir/compose.yaml" "$@"; }

cleanup() {
  dc down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
# A handled signal would otherwise resume the script after cleanup.
trap 'exit 130' INT
trap 'exit 143' TERM

export SPIKE_S3_PORT="${SPIKE_S3_PORT:-19300}"
export SPIKE_POLARIS_PORT="${SPIKE_POLARIS_PORT:-18181}"
SPIKE_S3_ACCESS_KEY="spike$(rand 15)"
SPIKE_S3_SECRET_KEY=$(rand 40)
SPIKE_ROOT_SECRET=$(rand 40)
export SPIKE_S3_ACCESS_KEY SPIKE_S3_SECRET_KEY SPIKE_ROOT_SECRET
export SPIKE_ROOT_ID=root
export SPIKE_POLARIS_BOOTSTRAP="POLARIS,$SPIKE_ROOT_ID,$SPIKE_ROOT_SECRET"
export SPIKE_BUCKET=warehouse
export SPIKE_CATALOG=spike_catalog

echo "# spike project $project (S3 port $SPIKE_S3_PORT, Polaris port $SPIKE_POLARIS_PORT)"
start=$(date +%s)
if dc up -d --wait --wait-timeout 300 >"$work/up.log" 2>&1; then
  ok "RustFS and Polaris start and become healthy ($(($(date +%s) - start)) s)"
else
  not_ok "RustFS and Polaris start and become healthy"
  sed 's/^/#   /' "$work/up.log"
  exit 1
fi
fs=$(dc ps -q rustfs)
pl=$(dc ps -q polaris)

# Bucket for the warehouse, created with RustFS's own credentials inside its container.
# shellcheck disable=SC2016 # expanded inside the container
code=$(docker exec "$fs" sh -c 'curl -s -o /dev/null -w "%{http_code}" --aws-sigv4 aws:amz:us-east-1:s3 --user "$(cat /run/secrets/rustfs_access_key):$(cat /run/secrets/rustfs_secret_key)" -X PUT http://127.0.0.1:9000/'"$SPIKE_BUCKET")
expect "warehouse bucket created (HTTP $code)" [ "$code" = 200 ]

# OAuth token for the root principal. Secrets go through files, not the command line.
printf 'grant_type=client_credentials&client_id=%s&client_secret=%s&scope=PRINCIPAL_ROLE:ALL' \
  "$SPIKE_ROOT_ID" "$SPIKE_ROOT_SECRET" >"$work/token.form"
curl -s -d @"$work/token.form" "http://127.0.0.1:$SPIKE_POLARIS_PORT/api/catalog/v1/oauth/tokens" >"$work/token.json"
expect "root principal gets a token" sh -c \
  'python3 -I -c "import json,sys; print(\"Authorization: Bearer \" + json.load(open(sys.argv[1]))[\"access_token\"])" "$1" >"$2" 2>/dev/null' \
  sh "$work/token.json" "$work/auth.header"

# Catalog on RustFS: Polaris reaches it as rustfs:9000, clients on loopback; no STS.
cat >"$work/catalog.json" <<EOF
{"catalog": {"name": "$SPIKE_CATALOG", "type": "INTERNAL",
  "properties": {"default-base-location": "s3://$SPIKE_BUCKET/$SPIKE_CATALOG"},
  "storageConfigInfo": {"storageType": "S3", "allowedLocations": ["s3://$SPIKE_BUCKET/"],
    "endpoint": "http://127.0.0.1:$SPIKE_S3_PORT", "endpointInternal": "http://rustfs:9000",
    "pathStyleAccess": true, "stsUnavailable": true, "region": "us-east-1"}}}
EOF
code=$(curl -s -o "$work/catalog.out" -w '%{http_code}' -H @"$work/auth.header" -H 'Content-Type: application/json' \
  -d @"$work/catalog.json" "http://127.0.0.1:$SPIKE_POLARIS_PORT/api/management/v1/catalogs")
expect "catalog created on RustFS with stsUnavailable (HTTP $code)" [ "$code" = 201 ] || true
[ "$code" = 201 ] || sed 's/^/#   /' "$work/catalog.out"

# PyIceberg round trip, with dependencies installed from hashes.
uv venv -q --python 3.13 "$work/venv"
VIRTUAL_ENV="$work/venv" uv pip install -q --require-hashes -r "$dir/requirements.txt"
if "$work/venv/bin/python" -I "$dir/spike.py"; then :; else failures=$((failures + 1)); fi

# What landed in the bucket.
# shellcheck disable=SC2016 # expanded inside the container
docker exec "$fs" sh -c 'curl -s --aws-sigv4 aws:amz:us-east-1:s3 --user "$(cat /run/secrets/rustfs_access_key):$(cat /run/secrets/rustfs_secret_key)" "http://127.0.0.1:9000/'"$SPIKE_BUCKET"'?list-type=2"' >"$work/list.xml"
# One line per object: KEY SIZE ETAG.
python3 -I - "$work/list.xml" >"$work/objects.txt" <<'PY'
import sys
import xml.etree.ElementTree as ET
ns = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
for c in ET.parse(sys.argv[1]).getroot().findall("s3:Contents", ns):
    print(c.findtext("s3:Key", "", ns), c.findtext("s3:Size", "", ns), c.findtext("s3:ETag", "", ns).strip('"'))
PY
data=$(grep -c '/data/[^ ]*\.parquet ' "$work/objects.txt" || true)
meta=$(grep -c '/metadata/[^ ]*\.metadata\.json ' "$work/objects.txt" || true)
expect "RustFS holds the data and metadata files (data $data, metadata $meta)" \
  sh -c '[ "$1" -ge 2 ] && [ "$2" -ge 3 ]' sh "$data" "$meta"
# A multipart upload gets an ETag of the form <md5>-<number of parts>.
big=$(sort -k2 -n "$work/objects.txt" | tail -n 1)
echo "# largest object: $big"
expect "the largest data file was stored by multipart upload (ETag ends in -<parts>)" \
  sh -c 'printf "%s\n" "$1" | grep -Eq " [0-9a-f]{32}-[0-9]+$"' sh "$big"

# Polaris was given its root credentials, so it must not print one (telemetry inventory F3).
docker logs "$pl" >"$work/polaris.log" 2>&1
expect "Polaris log does not contain the root secret" sh -c '! grep -qF "$1" "$2"' sh "$SPIKE_ROOT_SECRET" "$work/polaris.log"
expect "Polaris prints no generated root credentials" sh -c '! grep -q "root principal credentials" "$1"' sh "$work/polaris.log"

echo "# memory after the round trip (docker stats):"
docker stats --no-stream --format '#   {{.Name}} {{.MemUsage}} {{.CPUPerc}}' "$fs" "$pl"

if [ "$failures" -eq 0 ]; then echo "# all checks passed"; else echo "# $failures check(s) failed"; exit 1; fi
