#!/bin/sh
# Acceptance test for the Playground Compose base (PostgreSQL + RustFS).
# Runs in its own Compose project with throwaway secrets and volumes, and
# removes them at the end. It never touches the stack started by compose.sh.
# Needs: docker with compose, curl on the host. Exit 0 only if every check passes.
set -u

compose_dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
scripts="$compose_dir/scripts"
project="mg-smoke-$$"
port=${MG_SMOKE_S3_PORT:-19000}
work=$(mktemp -d)
failures=0

ok() { echo "ok - $1"; }
not_ok() { echo "not ok - $1"; failures=$((failures + 1)); }
expect() { # expect DESCRIPTION ACTUAL WANTED
  if [ "$2" = "$3" ]; then ok "$1"; else not_ok "$1 (got '$2')"; fi
}
check() { # check DESCRIPTION COMMAND...
  desc=$1
  shift
  if "$@" >/dev/null 2>&1; then ok "$desc"; else not_ok "$desc"; fi
}

# in_project PROJECT SECRETS_DIR COMMAND...: run a script against one throwaway project.
in_project() {
  p=$1 s=$2
  shift 2
  COMPOSE_PROJECT_NAME=$p MG_COMPOSE_SECRETS_DIR=$s MG_RUSTFS_S3_PORT=$port "$@"
}
# dc PROJECT SECRETS_DIR ARGS...: compose.sh for one throwaway project.
dc() {
  p=$1 s=$2
  shift 2
  in_project "$p" "$s" "$scripts/compose.sh" "$@"
}

# Removes everything labelled with the test projects, independent of the scripts under test.
cleanup() {
  for p in "$project" "$project-unset" "$project-empty"; do
    l="label=com.docker.compose.project=$p"
    docker ps -aq --filter "$l" | xargs -r docker rm -f -v >/dev/null 2>&1
    docker volume ls -q --filter "$l" | xargs -r docker volume rm >/dev/null 2>&1
    docker network ls -q --filter "$l" | xargs -r docker network rm >/dev/null 2>&1
  done
  [ -n "${probe:-}" ] && docker rm -f -v "$probe" >/dev/null 2>&1
  rm -rf "$work"
}
trap cleanup EXIT
# A handled signal would otherwise resume the checks after cleanup.
trap 'exit 130' INT
trap 'exit 143' TERM

# running_count PROJECT: number of running containers in a project.
running_count() {
  docker ps -q --filter "label=com.docker.compose.project=$1" | wc -l | tr -d ' '
}

# loopback_only CONTAINER: every host port binding uses 127.0.0.1.
# An empty HostIp means "all interfaces" and fails the check.
loopback_only() {
  ips=$(docker inspect -f '{{range $p, $b := .HostConfig.PortBindings}}{{range $b}}[{{.HostIp}}]{{end}}{{end}}' "$1") || return 1
  [ -z "$(printf '%s' "$ips" | sed 's/\[127\.0\.0\.1\]//g')" ]
}

echo "# Compose base smoke test (project $project, S3 port $port)"

# 1. Static: every image is pinned by digest.
if grep -E '^[[:space:]]+image:' "$compose_dir/compose.yaml" | grep -qv '@sha256:'; then
  not_ok "every image is referenced by digest"
else
  ok "every image is referenced by digest"
fi

# 2. Fail closed without the secrets file.
check "compose.sh refuses to run without a secrets file" sh -c "! COMPOSE_PROJECT_NAME=$project MG_COMPOSE_SECRETS_DIR=$work/none '$scripts/compose.sh' config -q"

# 3. Fail closed when a secret is unset.
mkdir -p "$work/unset" "$work/empty"
printf 'MG_POSTGRES_PASSWORD=unsetcaseonly0123456789\nMG_RUSTFS_ACCESS_KEY=unsetcase0123\n' >"$work/unset/compose.env"
dc "$project-unset" "$work/unset" up -d --wait --wait-timeout 60 >"$work/unset.log" 2>&1
rc=$?
if [ "$rc" -ne 0 ] && grep -q 'MG_RUSTFS_SECRET_KEY' "$work/unset.log" && [ "$(running_count "$project-unset")" -eq 0 ]; then
  ok "start-up fails when a secret variable is unset"
else
  not_ok "start-up fails when a secret variable is unset (rc=$rc)"
fi

# 4. Fail closed when a secret is empty: no file is mounted and RustFS refuses to start.
printf 'MG_POSTGRES_PASSWORD=emptycaseonly0123456789\nMG_RUSTFS_ACCESS_KEY=emptycase0123\nMG_RUSTFS_SECRET_KEY=\n' >"$work/empty/compose.env"
dc "$project-empty" "$work/empty" up -d --wait --wait-timeout 60 >"$work/empty.log" 2>&1
rc=$?
if [ "$rc" -ne 0 ] && dc "$project-empty" "$work/empty" logs rustfs 2>&1 | grep -q 'unreadable file'; then
  ok "RustFS refuses to start when a secret is empty"
else
  not_ok "RustFS refuses to start when a secret is empty (rc=$rc)"
fi
dc "$project-empty" "$work/empty" down -v >/dev/null 2>&1

# 5. The stack starts healthy with generated secrets.
# A random source that yields nothing must stop init-secrets.sh, not write empty values.
mkdir -p "$work/no-random/bin"
printf '#!/bin/sh\nexit 0\n' >"$work/no-random/bin/tr"
chmod +x "$work/no-random/bin/tr"
check "init-secrets.sh fails and writes nothing without random values" sh -c "! PATH='$work/no-random/bin':\"\$PATH\" MG_COMPOSE_SECRETS_DIR='$work/no-random/secrets' '$scripts/init-secrets.sh' && [ -z \"\$(ls -A '$work/no-random/secrets' 2>/dev/null)\" ]"
MG_COMPOSE_SECRETS_DIR="$work/good" "$scripts/init-secrets.sh" >/dev/null
check "generated secrets file has mode 600" sh -c "[ \"\$(ls -l '$work/good/compose.env' | cut -c1-10)\" = '-rw-------' ]"
if dc "$project" "$work/good" up -d --wait --wait-timeout 120 >"$work/up.log" 2>&1; then
  ok "stack starts and both services become healthy"
else
  not_ok "stack starts and both services become healthy"
  sed 's/^/#   /' "$work/up.log"
  echo "# $failures check(s) failed"
  exit 1
fi
pg=$(dc "$project" "$work/good" ps -q postgres)
fs=$(dc "$project" "$work/good" ps -q rustfs)

# 6. Network exposure.
check "PostgreSQL has no published port" sh -c "[ -z \"\$(docker port $pg)\" ]"
check "RustFS publishes only on 127.0.0.1" loopback_only "$fs"
check "PostgreSQL publishes only on 127.0.0.1 (none)" loopback_only "$pg"
probe=$(docker create -p 5432 "$(docker inspect -f '{{.Config.Image}}' "$pg")")
if loopback_only "$probe"; then
  not_ok "the loopback check flags a port published on all interfaces"
else
  ok "the loopback check flags a port published on all interfaces"
fi
docker rm -f -v "$probe" >/dev/null 2>&1
probe=
check "PostgreSQL is attached only to the internal network" sh -c "[ \"\$(docker inspect -f '{{range \$k, \$v := .NetworkSettings.Networks}}{{\$k}} {{end}}' $pg)\" = '${project}_internal ' ]"
check "the internal network has no outside access (internal: true)" sh -c "[ \"\$(docker network inspect -f '{{.Internal}}' ${project}_internal)\" = true ]"

# 7. Secrets inside containers: owned by the service user, mode 0400.
check "PostgreSQL secret file is 0400 and owned by uid 70" sh -c "[ \"\$(docker exec $pg stat -c '%a %u' /run/secrets/postgres_password)\" = '400 70' ]"
check "RustFS secret file is 0400 and owned by uid 10001" sh -c "[ \"\$(docker exec $fs stat -c '%a %u' /run/secrets/rustfs_secret_key)\" = '400 10001' ]"

# 8. RustFS: console off, health on the loopback port, credentials enforced.
check "RustFS update check is off" sh -c "docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' $fs | grep -qx 'RUSTFS_CHECK_UPDATE=false'"
check "RustFS console port 9001 is not listening" sh -c "! docker exec $fs curl -s -m 3 -o /dev/null http://127.0.0.1:9001/"
check "RustFS health answers on 127.0.0.1:$port" curl -fsS -m 5 -o /dev/null "http://127.0.0.1:$port/health"
s3() { # s3 USER_EXPR SECRET_EXPR CURL_ARGS...: signed request from inside the container
  u=$1 k=$2
  shift 2
  docker exec "$fs" sh -c "curl -s -m 10 -o /dev/null -w '%{http_code}' --aws-sigv4 'aws:amz:us-east-1:s3' --user \"$u:$k\" $*"
}
# Expanded inside the container, so the secrets never leave it.
# shellcheck disable=SC2016
real_user='$(cat /run/secrets/rustfs_access_key)'
# shellcheck disable=SC2016
real_key='$(cat /run/secrets/rustfs_secret_key)'
code=$(s3 rustfsadmin rustfsadmin http://127.0.0.1:9000/)
expect "RustFS rejects the well-known default credential" "$code" 403
code=$(s3 "$real_user" wrong-secret-0123456789 http://127.0.0.1:9000/)
expect "RustFS rejects a wrong secret" "$code" 403
code=$(s3 "$real_user" "$real_key" -X PUT http://127.0.0.1:9000/smoke-bucket)
expect "RustFS creates a bucket with the generated credential" "$code" 200
code=$(s3 "$real_user" "$real_key" -X PUT --data-binary smoke-payload http://127.0.0.1:9000/smoke-bucket/hello.txt)
expect "RustFS stores an object" "$code" 200
body=$(docker exec "$fs" sh -c "curl -s -m 10 --aws-sigv4 'aws:amz:us-east-1:s3' --user \"$real_user:$real_key\" http://127.0.0.1:9000/smoke-bucket/hello.txt")
expect "RustFS returns the stored object" "$body" smoke-payload

# 9. Secret values do not leak into container metadata or the rendered config.
leaks=0
for k in MG_POSTGRES_PASSWORD MG_RUSTFS_ACCESS_KEY MG_RUSTFS_SECRET_KEY; do
  v=$(sed -n "s/^$k=//p" "$work/good/compose.env")
  if [ -z "$v" ] || docker inspect "$pg" "$fs" | grep -qF "$v" ||
    dc "$project" "$work/good" config 2>/dev/null | grep -qF "$v"; then
    leaks=$((leaks + 1))
  fi
done
v=
expect "no secret value appears in docker inspect or compose config" "$leaks" 0

# 10. PostgreSQL: password required over TCP, generated password accepted.
check "PostgreSQL accepts the generated password over TCP" sh -c "[ \"\$(docker exec $pg sh -c 'PGPASSWORD=\$(cat /run/secrets/postgres_password) psql -h 127.0.0.1 -U postgres -d postgres -tAc \"select 1\"')\" = 1 ]"
check "PostgreSQL rejects a wrong password over TCP" sh -c "! docker exec -e PGPASSWORD=wrong-password $pg psql -h 127.0.0.1 -U postgres -d postgres -tAc 'select 1'"
check "PostgreSQL rejects a TCP login without password" sh -c "! docker exec $pg psql -w -h 127.0.0.1 -U postgres -d postgres -tAc 'select 1'"
# Other containers connect to the network address, which a different pg_hba line covers.
pg_ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "$pg" | awk '{print $1}')
check "PostgreSQL rejects a login without password on its network address" sh -c "[ -n '$pg_ip' ] && ! docker exec $pg psql -w -h '$pg_ip' -U postgres -d postgres -tAc 'select 1'"

# 11. Health checks: defined for every service, reported by health.sh, and they
# detect a hung service. SIGSTOP freezes each server (PID 1 in both images).
nohc=0
for svc in $(dc "$project" "$work/good" config --services); do
  c=$(dc "$project" "$work/good" ps -q "$svc")
  [ -n "$c" ] && [ "$(docker inspect -f '{{if .Config.Healthcheck}}{{len .Config.Healthcheck.Test}}{{else}}0{{end}}' "$c")" -gt 0 ] || nohc=$((nohc + 1))
done
expect "every service defines a health check" "$nohc" 0
check "health.sh exits 0 when every service is healthy" in_project "$project" "$work/good" "$scripts/health.sh"
# health_of CONTAINER...: distinct health states; "none" for a container without a health check.
health_of() { docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$@" | sort -u | paste -sd ' ' -; }
docker kill -s STOP "$pg" "$fs" >/dev/null
waited=0
while [ "$waited" -lt 60 ]; do
  [ "$(health_of "$pg" "$fs")" = unhealthy ] && break
  sleep 2
  waited=$((waited + 2))
done
expect "frozen services are marked unhealthy within 60 s" "$(health_of "$pg" "$fs")" unhealthy
in_project "$project" "$work/good" "$scripts/health.sh" >"$work/health.out" 2>&1
rc=$?
expect "health.sh exits 1 and names both unhealthy services" "$rc:$(grep -c ' unhealthy$' "$work/health.out")" 1:2
docker kill -s CONT "$pg" "$fs" >/dev/null
check "health.sh --wait reports recovery after the services resume" in_project "$project" "$work/good" "$scripts/health.sh" --wait 60

# 12. Reset: dry run by default; --yes deletes data but keeps credentials;
# --secrets also deletes the secrets file.
volumes() { docker volume ls -q --filter "label=com.docker.compose.project=$project" | wc -l | tr -d ' '; }
in_project "$project" "$work/good" "$scripts/reset.sh" >"$work/reset-dry.out" 2>&1
rc=$?
expect "reset.sh without --yes exits 0 and lists the volumes" "$rc:$(grep -c '^  volume ' "$work/reset-dry.out")" 0:2
code=$(s3 "$real_user" "$real_key" http://127.0.0.1:9000/smoke-bucket/hello.txt)
expect "the dry run keeps the data" "$(volumes):$code" 2:200
check "reset.sh --yes succeeds" in_project "$project" "$work/good" "$scripts/reset.sh" --yes
expect "reset.sh --yes removes the project's containers and volumes" "$(running_count "$project"):$(volumes)" 0:0
check "health.sh exits 1 when the services are missing" sh -c "! COMPOSE_PROJECT_NAME=$project MG_COMPOSE_SECRETS_DIR=$work/good MG_RUSTFS_S3_PORT=$port '$scripts/health.sh'"
if dc "$project" "$work/good" up -d --wait --wait-timeout 120 >"$work/up2.log" 2>&1; then
  pg=$(dc "$project" "$work/good" ps -q postgres)
  fs=$(dc "$project" "$work/good" ps -q rustfs)
  code=$(s3 "$real_user" "$real_key" http://127.0.0.1:9000/smoke-bucket/hello.txt)
  expect "after reset the stack starts empty (object gone)" "$code" 404
  check "after reset the kept PostgreSQL password still works" sh -c "[ \"\$(docker exec $pg sh -c 'PGPASSWORD=\$(cat /run/secrets/postgres_password) psql -h 127.0.0.1 -U postgres -d postgres -tAc \"select 1\"')\" = 1 ]"
else
  not_ok "after reset the stack starts again"
fi
check "reset.sh --yes --secrets succeeds" in_project "$project" "$work/good" "$scripts/reset.sh" --yes --secrets
expect "reset.sh --secrets removes the secrets file and the volumes" "$([ -e "$work/good/compose.env" ] && echo present || echo absent):$(volumes)" absent:0

if [ "$failures" -eq 0 ]; then
  echo "# all checks passed"
else
  echo "# $failures check(s) failed"
  exit 1
fi
