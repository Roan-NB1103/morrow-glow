#!/bin/sh
# The Control Plane's object store reader against a real RustFS (developer
# test; ADR-0021 decision 16, RUN-07). Starts the pinned RustFS with a
# throwaway root key, creates the buckets runs-dev and runs-prod, a reader of
# runs-dev only and one object (setup.py, with the botocore of the pipeline
# image), then runs the ignored tests of tests/objects_live.rs.
# Needs docker, cargo and the local image morrow-glow-pipeline:local
# (`morrow-glow up` builds it). Exit 0 when every test passes.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../../.." && pwd)
name="mg-objects-test-$$"
work=$(mktemp -d)
cleanup() {
  docker rm -f "$name" >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT INT TERM

image=$(sed -n 's/^ *image: \(rustfs\/rustfs:[^ ]*\)$/\1/p' "$root/deployments/compose/compose.yaml" | head -n 1)
pipeline=morrow-glow-pipeline:local
for i in "$image" "$pipeline"; do
  docker image inspect "$i" >/dev/null 2>&1 || { echo "the image $i is not local; run the stack once" >&2; exit 1; }
done

# Throwaway keys, readable by the containers' users (the directory stays 0700).
umask 077
for f in root-key root-secret reader-key reader-secret; do
  head -c 18 /dev/urandom | od -An -tx1 | tr -d ' \n' >"$work/$f"
  chmod 0644 "$work/$f"
done
port=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
docker run -d --name "$name" -p "127.0.0.1:$port:9000" \
  -e RUSTFS_ACCESS_KEY_FILE=/keys/root-key -e RUSTFS_SECRET_KEY_FILE=/keys/root-secret \
  -e RUSTFS_CONSOLE_ENABLE=false -e RUSTFS_CHECK_UPDATE=false \
  -v "$work/root-key:/keys/root-key:ro" -v "$work/root-secret:/keys/root-secret:ro" \
  --cap-drop ALL --security-opt no-new-privileges:true "$image" >/dev/null

docker run --rm --network "container:$name" --user 65534:65534 --read-only \
  $(for f in root-key root-secret reader-key reader-secret; do printf -- '-v %s/%s:/keys/%s:ro ' "$work" "$f" "$f"; done) \
  -v "$here/setup.py:/setup.py:ro" \
  "$pipeline" python3 -s /setup.py /keys http://127.0.0.1:9000

MG_TEST_S3_URL="http://127.0.0.1:$port" \
  MG_TEST_READER_KEY_FILE="$work/reader-key" MG_TEST_READER_SECRET_FILE="$work/reader-secret" \
  cargo test -q --manifest-path "$root/Cargo.toml" -p morrow-glow-control-plane --test objects_live -- --ignored
