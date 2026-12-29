#!/bin/sh
# The Docker API filter against a real Docker daemon (developer test).
# Builds the gate, starts it on a private socket with a test policy, and runs
# check.py: an allowed run end to end, refused creates and calls, and what the
# probe inside the container could do. Needs docker, cargo, python3.
# Exit 0 when every check passes.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../../.." && pwd)
docker_socket=${MG_DOCKER_SOCKET:-/var/run/docker.sock}
tag="mg-gate-test-$$"
work=$(mktemp -d)
cleanup() {
  [ -n "${gate_pid:-}" ] && kill "$gate_pid" 2>/dev/null || true
  docker ps -aq --filter "label=morrow-glow.environment=$tag" | xargs -r docker rm -f >/dev/null 2>&1 || true
  docker volume rm "$tag-data" "$tag-noexec" >/dev/null 2>&1 || true
  docker network rm "$tag" >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT INT TERM

cargo build -q --manifest-path "$root/Cargo.toml" -p morrow-glow-docker-gate
image=$(sed -n 's/^ *image: \(postgres:[^ ]*\)$/\1/p' "$root/deployments/compose/compose.yaml" | head -n 1)
docker image inspect "$image" >/dev/null 2>&1 || { echo "the pinned image $image is not local; run the stack once" >&2; exit 1; }

docker network create --internal "$tag" >/dev/null
mkdir -m 0777 "$work/data" "$work/noexec"
docker volume create --driver local --opt type=none --opt o=bind --opt "device=$work/data" "$tag-data" >/dev/null
docker volume create --driver local --opt type=none --opt o=bind,noexec --opt "device=$work/noexec" "$tag-noexec" >/dev/null

# The probe prints what it could do; check.py compares with "expect".
# Exit 126 is the shell's "cannot execute" (here: noexec). /data has no
# noexec and is the control that the probe can tell the two apart. /scratch is
# a volume created with o=bind,noexec: measured 2026-12-29, the kernel ignores
# noexec on a first bind mount, so it stays executable (a known limit, kept
# as a check so a change is noticed).
script='touch /probe 2>/dev/null && echo root-writable || echo root-readonly
for d in /tmp /data /scratch; do cp /bin/busybox "$d/busybox"; "$d/busybox" true 2>/dev/null; r=$?; case $r in 0) echo "$d-exec";; 126) echo "$d-noexec";; *) echo "$d-error-$r";; esac; done
wget -q -T 3 -O /dev/null http://example.com 2>/dev/null && echo network-out || echo network-none
echo "uid-$(id -u)"'
memory_bytes=268435456 # 256 MiB: the probe needs a few MiB
pids=64                 # the probe runs a handful of processes
python3 - "$work" "$image" "$tag" "$script" "$memory_bytes" "$pids" <<'PY'
import json, sys
work, image, tag, script, memory, pids = sys.argv[1:7]
policy = {"environment": tag, "image": image, "entrypoint": ["/bin/sh", "-c"], "user": "65534:65534",
          "network": tag, "labels": {"morrow-glow.environment": tag},
          "binds": [{"source": f"{tag}-data", "target": "/data", "read_only": False},
                    {"source": f"{tag}-noexec", "target": "/scratch", "read_only": False}],
          "tmpfs": ["/tmp"], "max_memory_bytes": int(memory), "max_pids": int(pids)}
json.dump([policy], open(f"{work}/policies.json", "w"))
json.dump({"environment": tag, "image": image, "user": "65534:65534", "network": tag, "name": tag,
           "data_volume": f"{tag}-data", "noexec_volume": f"{tag}-noexec", "script": script,
           "memory_bytes": int(memory), "pids": int(pids),
           "expect": ["root-readonly", "/tmp-noexec", "/data-exec", "/scratch-exec", "network-none", "uid-65534"]},
          open(f"{work}/settings.json", "w"))
PY

MG_DOCKER_GATE_SOCKET="$work/gate.sock" MG_DOCKER_GATE_UPSTREAM="$docker_socket" \
  MG_DOCKER_GATE_POLICIES="$work/policies.json" "$root/target/debug/morrow-glow-docker-gate" 2>"$work/gate.log" &
gate_pid=$!
tries=0
until [ -S "$work/gate.sock" ]; do
  tries=$((tries + 1)); [ "$tries" -le 50 ] || { cat "$work/gate.log" >&2; exit 1; } # 50 x 0.1 s
  sleep 0.1
done
status=0
python3 -I "$here/check.py" "$work/gate.sock" "$docker_socket" "$work/settings.json" || status=$?
echo "gate decisions: $(grep -c '"decision":"allow"' "$work/gate.log") allowed, $(grep -c '"decision":"deny"' "$work/gate.log") refused"
exit "$status"
