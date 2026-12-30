#!/bin/sh
# The Control Plane's object store reader against a real RustFS (developer
# test; ADR-0021 decision 16, RUN-07; docs/architecture/interfaces.md
# IF-S3-3, IF-S3-4). Starts the pinned RustFS with throwaway keys, creates
# the buckets runs-dev and runs-prod, the objects, and a reader allowed
# s3:GetObject on runs-dev only, with curl in the RustFS container (keys are
# read inside it), then runs the ignored tests of tests/objects_live.rs.
# Needs docker and cargo. Exit 0 when every test passes.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../../.." && pwd)
# The region the reader signs for (ADR-0022).
# shellcheck source=SCRIPTDIR/../../../../config/defaults.env
. "$root/config/defaults.env"
name="mg-objects-test-$$"
work=$(mktemp -d)
cleanup() {
  docker rm -f "$name" >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT INT TERM

image=$(sed -n 's/^ *image: \(rustfs\/rustfs:[^ ]*\)$/\1/p' "$root/deployments/compose/compose.yaml" | head -n 1)
docker image inspect "$image" >/dev/null 2>&1 || docker pull -q "$image" >/dev/null

# Throwaway keys, readable by the container's user (the directory stays 0700).
umask 077
keys="root-key root-secret reader-key reader-secret"
for f in $keys; do
  head -c 18 /dev/urandom | od -An -tx1 | tr -d ' \n' >"$work/$f"
  chmod 0644 "$work/$f"
done
docker run -d --name "$name" -p 127.0.0.1::9000 \
  -e RUSTFS_ACCESS_KEY_FILE=/keys/root-key -e RUSTFS_SECRET_KEY_FILE=/keys/root-secret \
  -e RUSTFS_CONSOLE_ENABLE=false -e RUSTFS_CHECK_UPDATE=false -e RUSTFS_REGION="$MG_RUSTFS_REGION" \
  $(for f in $keys; do printf -- '-v %s/%s:/keys/%s:ro ' "$work" "$f" "$f"; done) \
  --cap-drop ALL --security-opt no-new-privileges:true "$image" >/dev/null

WAIT_SECONDS=60 # RustFS 1.0.7 answers within a few seconds of start (measured)
i=0
until docker exec "$name" curl -fs -m 2 -o /dev/null http://127.0.0.1:9000/health/ready; do
  i=$((i + 1))
  [ "$i" -lt "$WAIT_SECONDS" ] || { docker logs "$name" 2>&1 | tail -n 5 >&2; exit 1; }
  sleep 1
done

# s3 PATH CURL_ARGS...: a request signed with the root key, inside the container; fails unless 200.
s3() {
  path=$1
  shift
  code=$(docker exec "$name" sh -c 'curl -s -m 10 -o /dev/null -w "%{http_code}" --aws-sigv4 "aws:amz:$0:s3" \
    --user "$(cat /keys/root-key):$(cat /keys/root-secret)" "$@"' "$MG_RUSTFS_REGION" "$@" "http://127.0.0.1:9000$path")
  [ "$code" = 200 ] || { echo "setup: $path answered $code" >&2; exit 1; }
}
for bucket in runs-dev runs-prod; do
  s3 "/$bucket" -X PUT
  s3 "/$bucket/dagster/storage/run-1/compute_logs/step%20a.out" -X PUT --data-binary 0123456789
  s3 "/$bucket/dagster/storage/run-1/compute_logs/step%20a.err" -X PUT --data-binary ''
done
# The reader's policy (RustFS admin API, docs.rustfs.com "IAM policies").
s3 "/rustfs/admin/v3/add-canned-policy?name=runs-dev-read" -X PUT --data-binary \
  '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":["s3:GetObject"],"Resource":["arn:aws:s3:::runs-dev/*"]}]}'
reader=$(cat "$work/reader-key")
docker exec "$name" sh -c 'printf "{\"secretKey\":\"%s\",\"status\":\"enabled\"}" "$(cat /keys/reader-secret)" >/tmp/user.json'
s3 "/rustfs/admin/v3/add-user?accessKey=$reader" -X PUT --data-binary @/tmp/user.json
s3 "/rustfs/admin/v3/set-user-or-group-policy?policyName=runs-dev-read&userOrGroup=$reader&isGroup=false" -X PUT
echo "setup: buckets runs-dev and runs-prod, a reader of runs-dev, the objects"

port=$(docker port "$name" 9000/tcp | head -n 1 | sed 's/.*://')
MG_TEST_S3_URL="http://127.0.0.1:$port" \
  MG_TEST_READER_KEY_FILE="$work/reader-key" MG_TEST_READER_SECRET_FILE="$work/reader-secret" \
  cargo test -q --manifest-path "$root/Cargo.toml" -p morrow-glow-control-plane --test objects_live -- --ignored
