#!/bin/sh
# Spike (ADR-0021, E2): how long a warm editing session takes to become
# usable: from creating a code location container (scripts/entry.sh, which
# writes the profile, copies the projects and runs dbt's parse, then starts
# the gRPC server) to its first passing gRPC health check. Runs ROUNDS times
# with no network and placeholder secrets (nothing connects anywhere); prints
# the median.
#
# Usage: spikes/e2-run-launcher/session-start.sh
set -eu
repo=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
# shellcheck source=SCRIPTDIR/../../config/defaults.env
. "$repo/config/defaults.env"
image=$(sed -n 's/^  image: //p' "$repo/demo/dagster/compose.dagster.yaml" | head -1)
rounds=5 # as startup.sh
work=$(mktemp -d)
trap 'docker rm -f "mg-session-$$" >/dev/null 2>&1; rm -rf "$work"' EXIT
for s in polaris_writer_secret rustfs_access_key rustfs_secret_key; do
  printf 'placeholder%s\n' "$s" | tr -cd 'A-Za-z0-9\n' >"$work/$s" # alphanumeric, as entry.sh requires
done
chmod 0444 "$work"/*
now() { python3 -c 'import time; print(int(time.time() * 1000))'; }
times=""
i=0
while [ "$i" -lt "$rounds" ]; do
  i=$((i + 1))
  t0=$(now)
  docker run -d --name "mg-session-$$" --network none --user "$MG_DAGSTER_UID:$MG_DAGSTER_GID" \
    --tmpfs "/tmp:uid=$MG_DAGSTER_UID,gid=$MG_DAGSTER_GID,mode=0700" \
    --tmpfs "/var/lib/dagster:uid=$MG_DAGSTER_UID,gid=$MG_DAGSTER_GID,mode=0700" \
    --tmpfs "/var/lib/mg-dbt-runs:uid=$MG_DAGSTER_UID,gid=$MG_DAGSTER_GID,mode=0750" \
    -e HOME=/tmp -e PYTHONPATH=/opt/morrow-glow/site -e PYTHONDONTWRITEBYTECODE=1 \
    -e DAGSTER_HOME=/opt/morrow-glow/dagster/instance -e DAGSTER_DG_UPDATE_CHECK_ENABLED=false \
    -e MG_POLARIS_PRINCIPAL=mg_writer -e MG_DAGSTER_CODE_CONTAINER_PORT="$MG_DAGSTER_CODE_CONTAINER_PORT" \
    -e MG_INGESTION_DIR=/opt/morrow-glow/ingestion -e MG_INGEST_SITE_DIR=/opt/morrow-glow/ingest-site \
    -e DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false -e DO_NOT_TRACK=1 \
    -v "$work/polaris_writer_secret:/run/secrets/polaris_writer_secret:ro" \
    -v "$work/rustfs_access_key:/run/secrets/rustfs_access_key:ro" \
    -v "$work/rustfs_secret_key:/run/secrets/rustfs_secret_key:ro" \
    --entrypoint /opt/morrow-glow/dagster/scripts/entry.sh "$image" >/dev/null
  until docker exec "mg-session-$$" python3 -s -m dagster api grpc-health-check \
    --port "$MG_DAGSTER_CODE_CONTAINER_PORT" >/dev/null 2>&1; do
    sleep 0.2 # poll interval of this measurement
    docker inspect -f '{{.State.Running}}' "mg-session-$$" | grep -q true || { docker logs "mg-session-$$"; exit 1; }
  done
  t1=$(now)
  times="$times $((t1 - t0))"
  docker rm -f "mg-session-$$" >/dev/null
done
echo "session start to first healthy gRPC check, ms (median of $rounds): $(echo "$times" | tr ' ' '\n' | grep . | sort -n | awk '{ v[NR] = $1 } END { print v[int((NR + 1) / 2)] }')"
echo "all rounds, ms:$times"
