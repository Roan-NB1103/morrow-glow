#!/bin/sh
# Acceptance test for the Playground Compose stack (PostgreSQL, RustFS, Polaris).
# Runs in its own Compose project with throwaway secrets and volumes, and
# removes them at the end. It never touches the stack started by compose.sh.
# Needs: docker with compose, curl on the host. Exit 0 only if every check passes.
set -u

compose_dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
# The container ports and users that compose.yaml uses (ADR-0022).
# shellcheck source=SCRIPTDIR/../../../config/defaults.env
. "$compose_dir/../../config/defaults.env"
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

echo "# Compose smoke test (project $project, S3 port $port)"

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
printf 'MG_POSTGRES_PASSWORD=unsetcaseonly0123456789\nMG_RUSTFS_ACCESS_KEY=unsetcase0123\nMG_POLARIS_DB_PASSWORD=unsetcase0123456789\nMG_POLARIS_ROOT_SECRET=unsetcase0123456789\nMG_POLARIS_WRITER_SECRET=unsetcase0123456789\nMG_POLARIS_READER_SECRET=unsetcase0123456789\n' >"$work/unset/compose.env"
dc "$project-unset" "$work/unset" up -d --wait --wait-timeout 60 >"$work/unset.log" 2>&1
rc=$?
if [ "$rc" -ne 0 ] && grep -q 'MG_RUSTFS_SECRET_KEY' "$work/unset.log" && [ "$(running_count "$project-unset")" -eq 0 ]; then
  ok "start-up fails when a secret variable is unset"
else
  not_ok "start-up fails when a secret variable is unset (rc=$rc)"
fi

# 4. Fail closed when a secret is empty: no file is mounted and RustFS refuses to start.
printf 'MG_POSTGRES_PASSWORD=emptycaseonly0123456789\nMG_RUSTFS_ACCESS_KEY=emptycase0123\nMG_RUSTFS_SECRET_KEY=\nMG_POLARIS_DB_PASSWORD=emptycase0123456789\nMG_POLARIS_ROOT_SECRET=emptycase0123456789\nMG_POLARIS_WRITER_SECRET=emptycase0123456789\nMG_POLARIS_READER_SECRET=emptycase0123456789\n' >"$work/empty/compose.env"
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
# An existing file keeps its values and gets only the values it lacks: all
# eighteen secrets init-secrets.sh generates (Postgres, Polaris x4, Dagster, RustFS x4,
# the Control Plane token, the web app key, and a writer and a reader for each
# of the three environments).
mkdir -p "$work/upgrade"
printf 'MG_POSTGRES_PASSWORD=keptkeptkeptkeptkept\nMG_RUSTFS_ACCESS_KEY=keptkeptkept\nMG_RUSTFS_SECRET_KEY=keptkeptkeptkeptkept' >"$work/upgrade/compose.env"
chmod 600 "$work/upgrade/compose.env"
MG_COMPOSE_SECRETS_DIR="$work/upgrade" "$scripts/init-secrets.sh" >/dev/null
expect "init-secrets.sh adds missing values and keeps existing ones" \
  "$(grep -c '^MG_[A-Z_]*=..*$' "$work/upgrade/compose.env"):$(sed -n 's/^MG_RUSTFS_SECRET_KEY=//p' "$work/upgrade/compose.env"):$(grep -c '^MG_POLARIS_ROOT_SECRET=[A-Za-z0-9]\{40\}$' "$work/upgrade/compose.env")" \
  18:keptkeptkeptkeptkept:1
MG_COMPOSE_SECRETS_DIR="$work/good" "$scripts/init-secrets.sh" >/dev/null
check "generated secrets file has mode 600" sh -c "[ \"\$(ls -l '$work/good/compose.env' | cut -c1-10)\" = '-rw-------' ]"
# up --wait does not wait for lakehouse-bootstrap: no service depends on it
# (Compose v5.7.1). compose wait returns the job's exit code.
if dc "$project" "$work/good" up -d --wait --wait-timeout 180 >"$work/up.log" 2>&1 &&
  dc "$project" "$work/good" wait lakehouse-bootstrap >>"$work/up.log" 2>&1; then
  ok "stack starts: services healthy, one-shot jobs completed"
else
  not_ok "stack starts: services healthy, one-shot jobs completed"
  sed 's/^/#   /' "$work/up.log"
  dc "$project" "$work/good" logs --no-log-prefix lakehouse-bootstrap 2>&1 | tail -n 5 | sed 's/^/#   /'
  echo "# $failures check(s) failed"
  exit 1
fi
pg=$(dc "$project" "$work/good" ps -q postgres)
fs=$(dc "$project" "$work/good" ps -q rustfs)
pl=$(dc "$project" "$work/good" ps -q polaris)
jobs=$(dc "$project" "$work/good" ps -aq polaris-db-setup polaris-bootstrap lakehouse-bootstrap)

# 6. Network exposure.
check "PostgreSQL has no published port" sh -c "[ -z \"\$(docker port $pg)\" ]"
check "Polaris has no published port" sh -c "[ -z \"\$(docker port $pl)\" ]"
check "RustFS publishes only on 127.0.0.1" loopback_only "$fs"
check "PostgreSQL publishes only on 127.0.0.1 (none)" loopback_only "$pg"
probe=$(docker create -p "$MG_POSTGRES_CONTAINER_PORT" "$(docker inspect -f '{{.Config.Image}}' "$pg")")
if loopback_only "$probe"; then
  not_ok "the loopback check flags a port published on all interfaces"
else
  ok "the loopback check flags a port published on all interfaces"
fi
docker rm -f -v "$probe" >/dev/null 2>&1
probe=
for c in $pg $pl $jobs; do
  check "$(docker inspect -f '{{index .Config.Labels "com.docker.compose.service"}}' "$c") is attached only to the internal network" sh -c "[ \"\$(docker inspect -f '{{range \$k, \$v := .NetworkSettings.Networks}}{{\$k}} {{end}}' $c)\" = '${project}_internal ' ]"
done
check "the internal network has no outside access (internal: true)" sh -c "[ \"\$(docker network inspect -f '{{.Internal}}' ${project}_internal)\" = true ]"
# A container whose image declares a volume gets an anonymous volume unless
# something is mounted there; "down" leaves those behind, unlabelled.
anon=0
for c in $pg $fs $pl $jobs; do
  for v in $(docker inspect -f '{{range .Mounts}}{{if eq .Type "volume"}}{{.Name}} {{end}}{{end}}' "$c"); do
    [ "$(docker volume inspect -f '{{index .Labels "com.docker.compose.project"}}' "$v")" = "$project" ] || anon=$((anon + 1))
  done
done
expect "containers mount only the project's named volumes (no anonymous volumes)" "$anon" 0

# 7. Secrets inside containers: owned by the service user, mode 0400.
check "PostgreSQL secret file is 0400 and owned by uid $MG_POSTGRES_UID" sh -c "[ \"\$(docker exec $pg stat -c '%a %u' /run/secrets/postgres_password)\" = '400 $MG_POSTGRES_UID' ]"
check "RustFS secret file is 0400 and owned by uid $MG_RUSTFS_UID" sh -c "[ \"\$(docker exec $fs stat -c '%a %u' /run/secrets/rustfs_secret_key)\" = '400 $MG_RUSTFS_UID' ]"
check "Polaris secret files are 0400 and owned by uid $MG_POLARIS_UID" sh -c "[ \"\$(docker exec $pl stat -c '%a %u' /run/secrets/polaris_db_password /run/secrets/rustfs_secret_key | sort -u)\" = '400 $MG_POLARIS_UID' ]"

# 8. RustFS: console off, health on the loopback port, credentials enforced.
check "RustFS update check is off" sh -c "docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' $fs | grep -qx 'RUSTFS_CHECK_UPDATE=false'"
check "RustFS console port 9001 is not listening" sh -c "! docker exec $fs curl -s -m 3 -o /dev/null http://127.0.0.1:9001/"
check "RustFS health answers on 127.0.0.1:$port" curl -fsS -m 5 -o /dev/null "http://127.0.0.1:$port/health"
s3() { # s3 USER_EXPR SECRET_EXPR CURL_ARGS...: signed request from inside the container
  u=$1 k=$2
  shift 2
  docker exec "$fs" sh -c "curl -s -m 10 -o /dev/null -w '%{http_code}' --aws-sigv4 'aws:amz:$MG_RUSTFS_REGION:s3' --user \"$u:$k\" $*"
}
# Expanded inside the container, so the secrets never leave it.
# shellcheck disable=SC2016
real_user='$(cat /run/secrets/rustfs_access_key)'
# shellcheck disable=SC2016
real_key='$(cat /run/secrets/rustfs_secret_key)'
code=$(s3 rustfsadmin rustfsadmin http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT/)
expect "RustFS rejects the well-known default credential" "$code" 403
code=$(s3 "$real_user" wrong-secret-0123456789 http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT/)
expect "RustFS rejects a wrong secret" "$code" 403
code=$(s3 "$real_user" "$real_key" -X PUT http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT/smoke-bucket)
expect "RustFS creates a bucket with the generated credential" "$code" 200
code=$(s3 "$real_user" "$real_key" -X PUT --data-binary smoke-payload http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT/smoke-bucket/hello.txt)
expect "RustFS stores an object" "$code" 200
body=$(docker exec "$fs" sh -c "curl -s -m 10 --aws-sigv4 'aws:amz:$MG_RUSTFS_REGION:s3' --user \"$real_user:$real_key\" http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT/smoke-bucket/hello.txt")
expect "RustFS returns the stored object" "$body" smoke-payload

# 9. Secret values do not leak into container metadata, logs or the rendered config.
leaks=0
for k in MG_POSTGRES_PASSWORD MG_RUSTFS_ACCESS_KEY MG_RUSTFS_SECRET_KEY MG_RUSTFS_READER_ACCESS_KEY MG_RUSTFS_READER_SECRET_KEY MG_POLARIS_DB_PASSWORD MG_POLARIS_ROOT_SECRET MG_POLARIS_WRITER_SECRET MG_POLARIS_READER_SECRET; do
  v=$(sed -n "s/^$k=//p" "$work/good/compose.env")
  # shellcheck disable=SC2086 # $jobs holds container ids
  if [ -z "$v" ] || docker inspect "$pg" "$fs" "$pl" $jobs | grep -qF "$v" ||
    dc "$project" "$work/good" config 2>/dev/null | grep -qF "$v" ||
    dc "$project" "$work/good" logs 2>&1 | grep -aqF "$v"; then
    leaks=$((leaks + 1))
  fi
done
v=
expect "no secret value appears in docker inspect, container logs or compose config" "$leaks" 0
check "Polaris printed no generated root credentials" sh -c "! docker logs $pl 2>&1 | grep -aq 'root principal credentials'"

# 10. PostgreSQL: password required over TCP, generated password accepted.
check "PostgreSQL accepts the generated password over TCP" sh -c "[ \"\$(docker exec $pg sh -c 'PGPASSWORD=\$(cat /run/secrets/postgres_password) psql -h 127.0.0.1 -U postgres -d postgres -tAc \"select 1\"')\" = 1 ]"
check "PostgreSQL rejects a wrong password over TCP" sh -c "! docker exec -e PGPASSWORD=wrong-password $pg psql -h 127.0.0.1 -U postgres -d postgres -tAc 'select 1'"
check "PostgreSQL rejects a TCP login without password" sh -c "! docker exec $pg psql -w -h 127.0.0.1 -U postgres -d postgres -tAc 'select 1'"
# Other containers connect to the network address, which a different pg_hba line covers.
pg_ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "$pg" | awk '{print $1}')
check "PostgreSQL rejects a login without password on its network address" sh -c "[ -n '$pg_ip' ] && ! docker exec $pg psql -w -h '$pg_ip' -U postgres -d postgres -tAc 'select 1'"

# 11. Polaris: catalog in PostgreSQL, root principal from the generated secret,
# only S3 storage, GCP metadata lookup off, RustFS reachable.
psql_super() { # psql_super DATABASE SQL: run SQL as the superuser inside the PostgreSQL container
  docker exec "$pg" sh -c "PGPASSWORD=\$(cat /run/secrets/postgres_password) psql -h 127.0.0.1 -U postgres -d $1 -tAc \"$2\""
}
expect "Polaris persists its catalog in PostgreSQL (tables in polaris_schema)" \
  "$(psql_super polaris "select count(*) > 0 from information_schema.tables where table_schema = 'polaris_schema'")" t
expect "the polaris database role has no superuser, role or database rights" \
  "$(psql_super postgres "select rolsuper or rolcreaterole or rolcreatedb from pg_roles where rolname = 'polaris'")" f
check "Polaris is configured with relational-jdbc persistence" sh -c "docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' $pl | grep -qx 'POLARIS_PERSISTENCE_TYPE=relational-jdbc'"
check "Polaris GCP metadata lookup is off" sh -c "docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' $pl | grep -qx 'OTEL_JAVA_DISABLED_RESOURCE_PROVIDERS=io.opentelemetry.contrib.gcp.resource.GCPResourceProvider'"
root_secret=$(sed -n 's/^MG_POLARIS_ROOT_SECRET=//p' "$work/good/compose.env")
# principal_token CLIENT_ID SECRET: OAuth response (body, then the HTTP code on
# its own line). The form goes through stdin: printf is a builtin, so the
# secret is in no command line.
principal_token() {
  printf 'grant_type=client_credentials&client_id=%s&client_secret=%s&scope=PRINCIPAL_ROLE:ALL' "$1" "$2" |
    docker exec -i "$pl" curl -s -m 10 -w '\n%{http_code}' -d @- http://127.0.0.1:$MG_POLARIS_CATALOG_CONTAINER_PORT/api/catalog/v1/oauth/tokens
}
polaris_token() { principal_token root "$1"; }
# access_token RESPONSE: the access token in a principal_token response.
access_token() { printf '%s\n' "$1" | sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p'; }
# polaris_call TOKEN METHOD PATH [JSON [HEADER]]: call the Polaris API; sets
# $code and $body. Token and body go through a curl config on stdin, so they
# are in no command line.
polaris_call() {
  r=$({
    printf 'header = "Authorization: Bearer %s"\n' "$1"
    if [ -n "${5:-}" ]; then printf 'header = "%s"\n' "$5"; fi
    if [ -n "${4:-}" ]; then
      printf 'header = "Content-Type: application/json"\ndata = "%s"\n' "$(printf '%s' "$4" | sed 's/["\\]/\\&/g')"
    fi
  } | docker exec -i "$pl" curl -s -m 10 -K - -X "$2" -w '\n%{http_code}' "http://127.0.0.1:$MG_POLARIS_CATALOG_CONTAINER_PORT$3")
  code=$(printf '%s\n' "$r" | tail -n 1)
  body=$(printf '%s\n' "$r" | sed '$d')
  r=
}
# polaris_api METHOD PATH [JSON]: call the API as root; prints "BODY HTTP-CODE".
polaris_api() {
  polaris_call "$token" "$@"
  printf '%s %s' "$body" "$code"
}
# json FILTER: apply a jq filter to $body (jq of the RustFS image; the host needs none).
json() { printf '%s' "$body" | docker exec -i "$fs" jq -r "$1"; }
expect "Polaris rejects a wrong root secret" "$(polaris_token wrong-secret-0123456789 | tail -n 1)" 401
response=$(polaris_token "$root_secret")
expect "Polaris issues a token to root with the generated secret" "$(printf '%s\n' "$response" | tail -n 1)" 200
token=$(access_token "$response")
response=
code=$(polaris_api POST /api/management/v1/catalogs '{"catalog":{"name":"gcs_probe","type":"INTERNAL","properties":{"default-base-location":"gs://probe/gcs_probe"},"storageConfigInfo":{"storageType":"GCS","allowedLocations":["gs://probe/"]}}}' | awk '{print $NF}')
expect "Polaris refuses a catalog on GCS storage (only S3 enabled)" "$code" 400
code=$(polaris_api POST /api/management/v1/catalogs '{"catalog":{"name":"smoke_catalog","type":"INTERNAL","properties":{"default-base-location":"s3://smoke-bucket/smoke_catalog"},"storageConfigInfo":{"storageType":"S3","allowedLocations":["s3://smoke-bucket/"],"endpoint":"http://rustfs:'"$MG_RUSTFS_S3_CONTAINER_PORT"'","pathStyleAccess":true,"stsUnavailable":true,"region":"'"$MG_RUSTFS_REGION"'"}}}' | awk '{print $NF}')
expect "Polaris creates a catalog on RustFS without credential vending" "$code" 201
expect "Polaris reaches RustFS on the internal network" "$(docker exec "$pl" curl -s -m 5 -o /dev/null -w '%{http_code}' http://rustfs:$MG_RUSTFS_S3_CONTAINER_PORT/health)" 200

# 12. Lakehouse bootstrap job: bucket, catalog without credential vending,
# least-privilege principals, and the demo table with its metadata in RustFS.
lb_log() { dc "$project" "$work/good" logs --no-log-prefix lakehouse-bootstrap 2>&1; }
lb=$(dc "$project" "$work/good" ps -aq lakehouse-bootstrap)
# Per catalog (dev, staging, prod, playground): bucket, catalog, then per role a
# principal role, catalog role and principal, then namespace and table: 4 x 10.
expect "lakehouse-bootstrap creates 40 objects on the first start and reports completion" \
  "$(lb_log | grep -c ': created$'):$(lb_log | grep -c '^lakehouse bootstrap complete: catalogs dev staging prod playground, tables: dev:demo.events staging:demo.events prod:demo.events playground:demo.events$')" 40:1
# docker cp also reads an exited container; tar lists mode and owner, never the content.
expect "lakehouse-bootstrap secret files are 0400 and owned by uid $MG_RUSTFS_UID" \
  "$(for f in rustfs_access_key rustfs_secret_key rustfs_reader_access_key rustfs_reader_secret_key polaris_root_secret polaris_writer_secret polaris_reader_secret \
    polaris_dev_writer_secret polaris_dev_reader_secret polaris_staging_writer_secret polaris_staging_reader_secret \
    polaris_prod_writer_secret polaris_prod_reader_secret; do
    docker cp "$lb:/run/secrets/$f" - 2>/dev/null | tar -tvf - | awk '{print $1, $2}'
  done | sort | uniq -c | awk '{print $1, $2, $3}')" "13 -r-------- $MG_RUSTFS_UID/$MG_RUSTFS_GID"
expect "the bucket warehouse exists" "$(s3 "$real_user" "$real_key" -I http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT/warehouse)" 200
# The storage reader (TM-E6), with the keys on stdin: reads an object of the
# bucket "warehouse"; may not write, delete, list, read another bucket or
# administer users.
reader_s3() { # reader_s3 PATH CURL_ARGS...: the HTTP status
  path=$1
  shift
  printf 'user = "%s:%s"\n' "$(sed -n 's/^MG_RUSTFS_READER_ACCESS_KEY=//p' "$work/good/compose.env")" \
    "$(sed -n 's/^MG_RUSTFS_READER_SECRET_KEY=//p' "$work/good/compose.env")" |
    docker exec -i "$fs" curl -s -m 10 -o /dev/null -w '%{http_code}' -K - --aws-sigv4 "aws:amz:$MG_RUSTFS_REGION:s3" "$@" \
      "http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT$path"
}
code=$(s3 "$real_user" "$real_key" -X PUT --data-binary smoke-payload http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT/warehouse/smoke-read.txt)
expect "the storage reader reads an object of the bucket warehouse" "$code:$(reader_s3 /warehouse/smoke-read.txt)" 200:200
expect "the storage reader cannot write, delete, list, read another bucket or list users" \
  "$(reader_s3 /warehouse/smoke-write.txt -X PUT --data-binary x):$(reader_s3 /warehouse/smoke-read.txt -X DELETE):$(reader_s3 '/warehouse?list-type=2'):$(reader_s3 /smoke-bucket/hello.txt):$(reader_s3 /rustfs/admin/v3/list-users)" \
  403:403:403:403:403
s3 "$real_user" "$real_key" -X DELETE http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT/warehouse/smoke-read.txt >/dev/null
polaris_call "$token" GET /api/management/v1/catalogs/playground
expect "catalog playground: vending off (stsUnavailable), base location s3://warehouse/playground" \
  "$code:$(json '[.storageConfigInfo.stsUnavailable, .properties."default-base-location"] | join(" ")')" '200:true s3://warehouse/playground'
writer_secret=$(sed -n 's/^MG_POLARIS_WRITER_SECRET=//p' "$work/good/compose.env")
reader_secret=$(sed -n 's/^MG_POLARIS_READER_SECRET=//p' "$work/good/compose.env")
expect "Polaris rejects mg_writer with a wrong secret" "$(principal_token mg_writer wrong-secret-0123456789 | tail -n 1)" 401
response=$(principal_token mg_writer "$writer_secret")
writer=$(access_token "$response")
expect "Polaris issues a token to mg_writer with the generated secret" "$(printf '%s\n' "$response" | tail -n 1)" 200
response=$(principal_token mg_reader "$reader_secret")
reader=$(access_token "$response")
response=
expect "Polaris issues a token to mg_reader with the generated secret" "$([ -n "$reader" ] && echo yes)" yes
# The privilege boundary of the two principals (catalog-level grants, no TABLE_DROP).
tables=/api/catalog/v1/playground/namespaces/demo/tables
new_table='{"name":"smoke_w","schema":{"type":"struct","schema-id":0,"fields":[{"id":1,"name":"id","required":true,"type":"long"}]}}'
commit='{"requirements":[],"updates":[{"action":"set-properties","updates":{"smoke":"persisted"}}]}'
polaris_call "$writer" POST "$tables" "$new_table"
c1=$code
polaris_call "$writer" POST "$tables" "$new_table"
expect "mg_writer creates a table, and a second create of the same name is refused" "$c1:$code" 200:409
polaris_call "$writer" POST "$tables/smoke_w" "$commit"
expect "mg_writer commits a metadata change" "$code" 200
polaris_call "$writer" DELETE "$tables/smoke_w"
expect "mg_writer cannot drop a table" "$code" 403
polaris_call "$reader" GET "$tables"
expect "mg_reader lists the tables of namespace demo" "$code:$(json '[.identifiers[].name] | sort | join(",")')" 200:events,smoke_w
polaris_call "$reader" GET "$tables/events"
expect "mg_reader loads table demo.events" "$code" 200
events_meta=$(json '."metadata-location"')
# The load result's config carries only the endpoint settings: no storage credentials.
expect "a table load hands out no storage credentials" \
  "$(json '[(.config // {} | keys[] | select(test("key|secret|token|credential|session"; "i"))), (."storage-credentials" // [])[]] | length'):$(json '.config | keys | sort | join(",")')" \
  '0:client.region,s3.endpoint,s3.path-style-access'
polaris_call "$reader" POST /api/catalog/v1/playground/namespaces '{"namespace":["smoke_r"]}'
c1=$code
polaris_call "$reader" POST "$tables" '{"name":"smoke_r","schema":{"type":"struct","schema-id":0,"fields":[{"id":1,"name":"id","required":true,"type":"long"}]}}'
c2=$code
polaris_call "$reader" POST "$tables/smoke_w" "$commit"
c3=$code
polaris_call "$reader" DELETE "$tables/smoke_w"
expect "mg_reader cannot create a namespace or table, commit or drop" "$c1:$c2:$c3:$code" 403:403:403:403
# A load that asks for vended credentials is refused without side effects (a
# create with the same header is refused too, but creates the table).
polaris_call "$reader" GET "$tables/events" '' 'X-Iceberg-Access-Delegation: vended-credentials'
expect "a load that requests vended credentials is refused (400)" "$code:$(json '.error.message' | grep -c 'Credential vending was requested')" 400:1
polaris_call "$reader" GET "$tables/smoke_w"
smoke_meta=$(json '."metadata-location"')
case $events_meta:$smoke_meta in
  s3://warehouse/playground/demo/events/metadata/00000-*.metadata.json:s3://warehouse/playground/demo/smoke_w/metadata/00001-*.metadata.json)
    ok "table metadata is written under s3://warehouse/playground/<namespace>/<table>/metadata/" ;;
  *) not_ok "table metadata is written under s3://warehouse/playground/<namespace>/<table>/metadata/ (got '$events_meta' '$smoke_meta')" ;;
esac
# Environments (ADR-0021 decisions 1 and 2): one catalog and bucket each, and
# each environment's principals reach their own catalog only.
envs="dev staging prod"
places=
for e in $envs; do
  polaris_call "$token" GET "/api/management/v1/catalogs/$e"
  places="$places $code:$(json '[.storageConfigInfo.stsUnavailable, .properties."default-base-location"] | join(" ")'):$(s3 "$real_user" "$real_key" -I "http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT/warehouse-$e")"
done
expect "catalogs dev, staging and prod: vending off, each on its own bucket warehouse-<env>" "$places" \
  " 200:true s3://warehouse-dev/dev:200 200:true s3://warehouse-staging/staging:200 200:true s3://warehouse-prod/prod:200"
own='' cross='' cross_n=0
for e in $envs; do
  E=$(printf '%s' "$e" | tr '[:lower:]' '[:upper:]')
  ew=$(access_token "$(principal_token "${e}_writer" "$(sed -n "s/^MG_POLARIS_${E}_WRITER_SECRET=//p" "$work/good/compose.env")")")
  er=$(access_token "$(principal_token "${e}_reader" "$(sed -n "s/^MG_POLARIS_${E}_READER_SECRET=//p" "$work/good/compose.env")")")
  polaris_call "$er" GET "/api/catalog/v1/$e/namespaces/demo/tables/events"
  c1=$code
  polaris_call "$ew" POST "/api/catalog/v1/$e/namespaces" '{"namespace":["smoke_env"]}'
  own="$own $e:$c1:$code"
  for o in dev staging prod playground; do
    [ "$o" != "$e" ] || continue
    polaris_call "$er" GET "/api/catalog/v1/$o/namespaces"
    cross="$cross$code"
    polaris_call "$er" GET "/api/catalog/v1/$o/namespaces/demo/tables/events"
    cross="$cross$code"
    polaris_call "$ew" POST "/api/catalog/v1/$o/namespaces" '{"namespace":["smoke_env"]}'
    cross="$cross$code"
    cross_n=$((cross_n + 3)) # list, read and write
  done
done
ew='' er=''
expect "each environment's reader loads its own table and its writer creates a namespace there" "$own" " dev:200:200 staging:200:200 prod:200:200"
expect "each environment's principals are refused on the other three catalogs: list, read, write ($cross_n calls)" \
  "$(printf '%s' "$cross" | sed 's/403//g'):${#cross}" ":$((cross_n * 3))" # three characters per status code
legacy=
for o in dev staging prod; do
  polaris_call "$reader" GET "/api/catalog/v1/$o/namespaces"
  legacy="$legacy $code"
done
expect "mg_reader of the playground catalog is refused on dev, staging and prod" "$legacy" " 403 403 403"
expect "the metadata files named by Polaris exist in RustFS" \
  "$(s3 "$real_user" "$real_key" -I "http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT/${events_meta#s3://}"):$(s3 "$real_user" "$real_key" -I "http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT/${smoke_meta#s3://}")" 200:200

# 13. Restart without the volumes: the catalogs, tables and secrets must
# survive, and both bootstrap jobs must find everything in place.
dc "$project" "$work/good" down >/dev/null 2>&1
if dc "$project" "$work/good" up -d --wait --wait-timeout 180 >"$work/up-restart.log" 2>&1 &&
  dc "$project" "$work/good" wait lakehouse-bootstrap >>"$work/up-restart.log" 2>&1; then
  pg=$(dc "$project" "$work/good" ps -q postgres)
  fs=$(dc "$project" "$work/good" ps -q rustfs)
  pl=$(dc "$project" "$work/good" ps -q polaris)
  if dc "$project" "$work/good" logs polaris-bootstrap 2>&1 | grep -q 'already bootstrapped'; then
    ok "the bootstrap job skips the existing realm on restart"
  else
    not_ok "the bootstrap job skips the existing realm on restart"
  fi
  expect "lakehouse-bootstrap creates nothing on restart and completes" \
    "$(lb_log | grep -c ': created$'):$(lb_log | grep -c ': exists$'):$(lb_log | grep -c '^lakehouse bootstrap complete')" 0:40:1
  response=$(polaris_token "$root_secret")
  token=$(access_token "$response")
  response=
  expect "after a restart the catalog is still there" "$(polaris_api GET /api/management/v1/catalogs | grep -o '"name":"smoke_catalog"')" '"name":"smoke_catalog"'
  # Tokens do not survive a Polaris restart (new signing key).
  reader=$(access_token "$(principal_token mg_reader "$reader_secret")")
  polaris_call "$reader" GET "$tables/events"
  expect "after a restart demo.events loads with the same metadata file" "$code:$(json '."metadata-location"')" "200:$events_meta"
  polaris_call "$reader" GET "$tables/smoke_w"
  expect "after a restart the committed property of smoke_w is still there" \
    "$code:$(json '."metadata-location" + " " + .metadata.properties.smoke')" "200:$smoke_meta persisted"
  expect "after a restart the metadata file is still in RustFS" "$(s3 "$real_user" "$real_key" -I "http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT/${events_meta#s3://}")" 200
else
  not_ok "the stack restarts with its data"
  sed 's/^/#   /' "$work/up-restart.log"
fi

# 14. Drift: lakehouse-bootstrap stops with an error when a role holds a grant
# beyond its definition, and completes again once the grant is revoked
# (revoke is a POST to the grants endpoint).
grants=/api/management/v1/catalogs/playground/catalog-roles/writer/grants
polaris_call "$token" PUT "$grants" '{"grant":{"type":"catalog","privilege":"TABLE_DROP"}}'
dc "$project" "$work/good" start lakehouse-bootstrap >/dev/null 2>&1
dc "$project" "$work/good" wait lakehouse-bootstrap >/dev/null 2>&1
rc=$?
expect "lakehouse-bootstrap exits 1 and names the extra grant TABLE_DROP (drift)" \
  "$rc:$(lb_log | grep -c '^error: catalog role writer in playground has more than its definition (drift): catalog:TABLE_DROP;')" 1:1
polaris_call "$token" POST "$grants" '{"grant":{"type":"catalog","privilege":"TABLE_DROP"}}'
c1=$code
dc "$project" "$work/good" start lakehouse-bootstrap >/dev/null 2>&1
dc "$project" "$work/good" wait lakehouse-bootstrap >/dev/null 2>&1
rc=$?
expect "after the grant is revoked lakehouse-bootstrap completes again" "$c1:$rc" 201:0
# A principal role that holds a role in another environment's catalog is drift too.
cross_role=/api/management/v1/principal-roles/dev_reader/catalog-roles/prod
polaris_call "$token" PUT "$cross_role" '{"catalogRole":{"name":"reader"}}'
c1=$code
dc "$project" "$work/good" start lakehouse-bootstrap >/dev/null 2>&1
dc "$project" "$work/good" wait lakehouse-bootstrap >/dev/null 2>&1
rc=$?
expect "lakehouse-bootstrap exits 1 when dev_reader holds a catalog role of prod (drift)" \
  "$c1:$rc:$(lb_log | grep -c '^error: principal role dev_reader in catalog prod has more than its definition (drift): reader;')" 201:1:1
polaris_call "$token" DELETE "$cross_role/reader"
c1=$code
dc "$project" "$work/good" start lakehouse-bootstrap >/dev/null 2>&1
dc "$project" "$work/good" wait lakehouse-bootstrap >/dev/null 2>&1
rc=$?
expect "after that role is removed lakehouse-bootstrap completes again" "$c1:$rc" 204:0

# 15. Health checks: defined for every service that is not a one-shot job,
# reported by health.sh, and they detect a hung service. SIGSTOP freezes each
# server (PID 1 in every image).
nohc=0
for svc in $(dc "$project" "$work/good" config --services); do
  c=$(dc "$project" "$work/good" ps -aq "$svc")
  [ -n "$c" ] || { nohc=$((nohc + 1)); continue; }
  [ "$(docker inspect -f '{{index .Config.Labels "morrow-glow.role"}}' "$c")" = job ] && continue
  [ "$(docker inspect -f '{{if .Config.Healthcheck}}{{len .Config.Healthcheck.Test}}{{else}}0{{end}}' "$c")" -gt 0 ] || nohc=$((nohc + 1))
done
expect "every service that is not a one-shot job defines a health check" "$nohc" 0
check "health.sh exits 0 when every service is healthy" in_project "$project" "$work/good" "$scripts/health.sh"
in_project "$project" "$work/good" "$scripts/health.sh" >"$work/health-ok.out" 2>&1
expect "health.sh reports the three one-shot jobs as completed" "$(grep -cE '^(polaris|lakehouse)-[a-z-]+ +exited +completed$' "$work/health-ok.out")" 3
# health_of CONTAINER...: distinct health states; "none" for a container without a health check.
health_of() { docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$@" | sort -u | paste -sd ' ' -; }
docker kill -s STOP "$pg" "$fs" "$pl" >/dev/null
waited=0
while [ "$waited" -lt 60 ]; do
  [ "$(health_of "$pg" "$fs" "$pl")" = unhealthy ] && break
  sleep 2
  waited=$((waited + 2))
done
expect "frozen services are marked unhealthy within 60 s" "$(health_of "$pg" "$fs" "$pl")" unhealthy
in_project "$project" "$work/good" "$scripts/health.sh" >"$work/health.out" 2>&1
rc=$?
expect "health.sh exits 1 and names the three unhealthy services" "$rc:$(grep -c ' unhealthy$' "$work/health.out")" 1:3
docker kill -s CONT "$pg" "$fs" "$pl" >/dev/null
check "health.sh --wait reports recovery after the services resume" in_project "$project" "$work/good" "$scripts/health.sh" --wait 60

# 16. Reset: dry run by default; --yes deletes data but keeps credentials;
# --secrets also deletes the secrets file.
volumes() { docker volume ls -q --filter "label=com.docker.compose.project=$project" | wc -l | tr -d ' '; }
# A volume that an overlay file creates (as dagster-data of
# demo/dagster/compose.dagster.yaml) is not in compose.yaml but carries the
# project's label; reset.sh must remove it as well.
docker volume create --label "com.docker.compose.project=$project" --label com.docker.compose.volume=overlay-data \
  "${project}_overlay-data" >/dev/null
in_project "$project" "$work/good" "$scripts/reset.sh" >"$work/reset-dry.out" 2>&1
rc=$?
expect "reset.sh without --yes exits 0 and lists the volumes, the overlay's too" "$rc:$(grep -c '^  volume ' "$work/reset-dry.out")" 0:3
code=$(s3 "$real_user" "$real_key" http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT/smoke-bucket/hello.txt)
expect "the dry run keeps the data" "$(volumes):$code" 3:200
check "reset.sh --yes succeeds" in_project "$project" "$work/good" "$scripts/reset.sh" --yes
expect "reset.sh --yes removes the project's containers and volumes, the overlay's too" "$(running_count "$project"):$(volumes)" 0:0
check "health.sh exits 1 when the services are missing" sh -c "! COMPOSE_PROJECT_NAME=$project MG_COMPOSE_SECRETS_DIR=$work/good MG_RUSTFS_S3_PORT=$port '$scripts/health.sh'"
if dc "$project" "$work/good" up -d --wait --wait-timeout 180 >"$work/up2.log" 2>&1 &&
  dc "$project" "$work/good" wait lakehouse-bootstrap >>"$work/up2.log" 2>&1; then
  pg=$(dc "$project" "$work/good" ps -q postgres)
  fs=$(dc "$project" "$work/good" ps -q rustfs)
  pl=$(dc "$project" "$work/good" ps -q polaris)
  code=$(s3 "$real_user" "$real_key" http://127.0.0.1:$MG_RUSTFS_S3_CONTAINER_PORT/smoke-bucket/hello.txt)
  expect "after reset the stack starts empty (object gone)" "$code" 404
  check "after reset the kept PostgreSQL password still works" sh -c "[ \"\$(docker exec $pg sh -c 'PGPASSWORD=\$(cat /run/secrets/postgres_password) psql -h 127.0.0.1 -U postgres -d postgres -tAc \"select 1\"')\" = 1 ]"
  response=$(polaris_token "$root_secret")
  token=$(access_token "$response")
  response=
  polaris_call "$token" GET /api/management/v1/catalogs
  expect "after reset Polaris is bootstrapped again with the kept root secret, with only the catalogs of the bootstrap" \
    "$code:$(json '[.catalogs[].name] | sort | join(",")')" 200:dev,playground,prod,staging
  expect "after reset lakehouse-bootstrap creates everything again" "$(lb_log | grep -c ': created$')" 40
else
  not_ok "after reset the stack starts again"
  sed 's/^/#   /' "$work/up2.log"
fi
# 17. The services listen where config/defaults.env says: with other container
# ports they move, and nothing stays on the shipped ones. The catalogs created
# above keep the S3 endpoint of their creation, so the bootstrap stops first (drift).
moved=100 # added to each shipped port; any free port would do
moved_dc() {
  (
    MG_POSTGRES_CONTAINER_PORT=$((MG_POSTGRES_CONTAINER_PORT + moved))
    MG_RUSTFS_S3_CONTAINER_PORT=$((MG_RUSTFS_S3_CONTAINER_PORT + moved))
    MG_POLARIS_CATALOG_CONTAINER_PORT=$((MG_POLARIS_CATALOG_CONTAINER_PORT + moved))
    MG_POLARIS_MANAGEMENT_CONTAINER_PORT=$((MG_POLARIS_MANAGEMENT_CONTAINER_PORT + moved))
    export MG_POSTGRES_CONTAINER_PORT MG_RUSTFS_S3_CONTAINER_PORT MG_POLARIS_CATALOG_CONTAINER_PORT MG_POLARIS_MANAGEMENT_CONTAINER_PORT
    dc "$project" "$work/good" "$@"
  )
}
moved_dc up -d --wait --wait-timeout 180 >"$work/up-moved.log" 2>&1
moved_dc wait lakehouse-bootstrap >>"$work/up-moved.log" 2>&1
rc=$?
expect "with another S3 port lakehouse-bootstrap exits 1 on the existing catalog (drift)" \
  "$rc:$(lb_log | grep -c '^error: catalog dev has another S3 endpoint than ')" 1:1
in_project "$project" "$work/good" "$scripts/reset.sh" --yes >/dev/null 2>&1
if moved_dc up -d --wait --wait-timeout 180 >"$work/up-moved.log" 2>&1 &&
  moved_dc wait lakehouse-bootstrap >>"$work/up-moved.log" 2>&1; then
  ok "with other container ports a new stack starts and bootstraps"
else
  not_ok "with other container ports a new stack starts and bootstraps"
  sed 's/^/#   /' "$work/up-moved.log"
fi
# listens SERVICE PORT: whether the service accepts a TCP connection on PORT, asked
# from the RustFS container (curl exits 7 when the connection is refused).
listens() {
  docker exec "$(dc "$project" "$work/good" ps -q rustfs)" curl -s -m 5 -o /dev/null "telnet://$1:$2" </dev/null
  if [ $? -eq 7 ]; then echo refused; else echo open; fi
}
for at in "postgres $MG_POSTGRES_CONTAINER_PORT" "rustfs $MG_RUSTFS_S3_CONTAINER_PORT" \
  "polaris $MG_POLARIS_CATALOG_CONTAINER_PORT" "polaris $MG_POLARIS_MANAGEMENT_CONTAINER_PORT"; do
  svc=${at% *} shipped=${at#* }
  expect "$svc moved from port $shipped to $((shipped + moved))" \
    "$(listens "$svc" "$shipped"):$(listens "$svc" "$((shipped + moved))")" refused:open
done
check "reset.sh --yes --secrets succeeds" in_project "$project" "$work/good" "$scripts/reset.sh" --yes --secrets
expect "reset.sh --secrets removes the secrets file and the volumes" "$([ -e "$work/good/compose.env" ] && echo present || echo absent):$(volumes)" absent:0

if [ "$failures" -eq 0 ]; then
  echo "# all checks passed"
else
  echo "# $failures check(s) failed"
  exit 1
fi
