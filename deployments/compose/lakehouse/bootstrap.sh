#!/bin/sh
# One-shot job lakehouse-bootstrap of the Playground. On every start-up it
# creates what is missing of:
#   1. the RustFS bucket "warehouse";
#   2. the Polaris catalog "playground" on that bucket, without credential
#      vending (stsUnavailable);
#   3. the roles "writer" and "reader" with the privileges listed below, and the
#      principals mg_writer and mg_reader (client IDs mg_writer and mg_reader,
#      secrets from the generated secrets file);
#   4. one namespace and table per file tables/<namespace>.<table>.json, an
#      Iceberg REST CreateTableRequest without "name".
# It never changes or drops what exists, except that it sets the two
# principals' credentials to the secret files on every run. It stops with an
# error when what exists differs from this definition in a way that widens
# access (drift):
#   - the catalog has credential vending on, or another base location;
#   - a role holds a grant beyond its list, or a principal or principal role
#     has a role beyond its own.
# It runs in the RustFS image, which has curl 8 with SigV4 signing (the curl
# 7.76 of the Polaris image sends no x-amz-content-sha256 header, which RustFS
# requires), jq and a POSIX shell. Secrets and tokens reach curl only through a
# config on stdin, never a command line, the environment, a file or the log.
set -eu

# Container ports from config/defaults.env, passed in by compose.yaml.
POLARIS=http://polaris:${MG_POLARIS_CATALOG_CONTAINER_PORT:?}
S3=http://rustfs:${MG_RUSTFS_S3_CONTAINER_PORT:?}
REGION=us-east-1
BUCKET=warehouse
CATALOG=playground
TABLES=/opt/morrow-glow/tables
WRITER_GRANTS="NAMESPACE_CREATE NAMESPACE_LIST NAMESPACE_READ_PROPERTIES TABLE_CREATE TABLE_LIST TABLE_READ_PROPERTIES TABLE_WRITE_PROPERTIES TABLE_READ_DATA TABLE_WRITE_DATA"
READER_GRANTS="NAMESPACE_LIST NAMESPACE_READ_PROPERTIES TABLE_LIST TABLE_READ_PROPERTIES TABLE_READ_DATA"
MGMT=/api/management/v1
# How long one request to Polaris or RustFS may take: both answer within a
# second on the Playground (estimated); a hung server stops the job instead.
HTTP_TIMEOUT_SECONDS=30
# HTTP status codes the calls below accept (RFC 9110).
HTTP_OK=200
HTTP_CREATED=201
HTTP_CONFLICT=409 # the object exists

fail() {
  echo "error: $*" >&2
  exit 1
}

for tool in curl jq sed; do
  command -v "$tool" >/dev/null 2>&1 || fail "$tool not found in the image"
done

# secret NAME: contents of /run/secrets/NAME; stops the script if it is
# missing, unreadable, empty or not alphanumeric (call it in an assignment, so
# set -e applies). Values from init-secrets.sh are [A-Za-z0-9], which also
# makes them safe inside JSON and curl config strings.
secret() {
  [ -r "/run/secrets/$1" ] || fail "secret $1 is missing or unreadable"
  v=$(cat "/run/secrets/$1")
  case $v in
    '' | *[!A-Za-z0-9]*) fail "secret $1 is empty or not alphanumeric" ;;
  esac
  printf '%s' "$v"
}

# quote TEXT: TEXT as the inside of a double-quoted curl config string.
quote() { printf '%s' "$1" | sed 's/["\\]/\\&/g'; }

# split RESPONSE: set $code (last line) and $body (the rest) from curl output
# that ends in "\n%{http_code}". Keeps the body in memory only.
split() {
  code=$(printf '%s\n' "$1" | tail -n 1)
  body=$(printf '%s\n' "$1" | sed '$d')
}

# s3 METHOD PATH: signed request to RustFS; sets $code and $body.
s3() {
  r=$(printf 'user = "%s:%s"\n' "$s3_key" "$s3_secret" |
    curl -sS -m "$HTTP_TIMEOUT_SECONDS" -K - --aws-sigv4 "aws:amz:$REGION:s3" -w '\n%{http_code}' -X "$1" "$S3$2") || true
  split "$r"
}

# api TOKEN METHOD PATH [JSON]: call Polaris; sets $code and $body.
api() {
  r=$({
    printf 'header = "Authorization: Bearer %s"\n' "$1"
    if [ $# -ge 4 ]; then # a JSON body was given
      printf 'header = "Content-Type: application/json"\ndata = "%s"\n' "$(quote "$4")"
    fi
  } | curl -sS -m "$HTTP_TIMEOUT_SECONDS" -K - -w '\n%{http_code}' -X "$2" "$POLARIS$3") || true
  split "$r"
}

# expect WHAT ALLOWED...: stop unless $code is one of ALLOWED. Prints the error
# message of a Polaris (JSON) or S3 (XML) error body, never a whole body.
expect() {
  what=$1
  shift
  for allowed in "$@"; do
    [ "$code" = "$allowed" ] && return 0
  done
  msg=$(printf '%s' "$body" | jq -r '.error.message // empty' 2>/dev/null) ||
    msg=$(printf '%s' "$body" | sed -n 's/.*<Code>\([^<]*\)<\/Code>.*/\1/p')
  fail "$what: HTTP $code${msg:+: $(printf '%s' "$msg" | head -c 300)}" # the message's first 300 bytes
}

# created WHAT: log line after a create call that allows 409 (exists).
created() {
  if [ "$code" = "$HTTP_CONFLICT" ]; then echo "$1: exists"; else echo "$1: created"; fi
}

# token CLIENT_ID SECRET: access token of a principal (call it in an
# assignment). The form goes through stdin: printf is a shell builtin.
token() {
  r=$(printf 'grant_type=client_credentials&client_id=%s&client_secret=%s&scope=PRINCIPAL_ROLE:ALL' "$1" "$2" |
    curl -sS -m "$HTTP_TIMEOUT_SECONDS" -w '\n%{http_code}' -d @- "$POLARIS/api/catalog/v1/oauth/tokens") || true
  split "$r"
  expect "token for principal $1" "$HTTP_OK"
  printf '%s' "$body" | jq -er .access_token || fail "no access token for principal $1"
}

# only WHAT EXPECTED ACTUAL: stop if ACTUAL (lines) holds anything beyond
# EXPECTED (words).
only() {
  extra=$(printf '%s\n' "$3" | while read -r item; do
    [ -n "$item" ] || continue
    case " $2 " in *" $item "*) ;; *) printf ' %s' "$item" ;; esac
  done)
  [ -z "$extra" ] || fail "$1 has more than its definition (drift):$extra; remove it or reset the Playground"
}

s3_key=$(secret rustfs_access_key)
s3_secret=$(secret rustfs_secret_key)
root_secret=$(secret polaris_root_secret)
writer_secret=$(secret polaris_writer_secret)
reader_secret=$(secret polaris_reader_secret)

# 1. Bucket. RustFS answers 200 to a PUT of an existing bucket, so list first.
s3 GET "/$BUCKET?list-type=2&max-keys=1" # one key is enough to see that it exists
if [ "$code" = "$HTTP_OK" ]; then
  echo "bucket $BUCKET: exists"
else
  s3 PUT "/$BUCKET"
  expect "create bucket $BUCKET" "$HTTP_OK"
  echo "bucket $BUCKET: created"
fi

root=$(token root "$root_secret")

# 2. Catalog, without credential vending: clients use their own storage
# credentials, and the catalog hands none out (ADR-0002, threat model TM-D7).
location="s3://$BUCKET/$CATALOG"
api "$root" POST "$MGMT/catalogs" "{\"catalog\":{\"name\":\"$CATALOG\",\"type\":\"INTERNAL\",\"properties\":{\"default-base-location\":\"$location\"},\"storageConfigInfo\":{\"storageType\":\"S3\",\"allowedLocations\":[\"$location/\"],\"endpoint\":\"$S3\",\"endpointInternal\":\"$S3\",\"pathStyleAccess\":true,\"stsUnavailable\":true,\"region\":\"$REGION\"}}}"
expect "create catalog $CATALOG" "$HTTP_CREATED" "$HTTP_CONFLICT"
created "catalog $CATALOG"
api "$root" GET "$MGMT/catalogs/$CATALOG"
expect "read catalog $CATALOG" "$HTTP_OK"
[ "$(printf '%s' "$body" | jq -r '.storageConfigInfo.stsUnavailable')" = true ] ||
  fail "catalog $CATALOG has credential vending on (stsUnavailable is not true; drift)"
[ "$(printf '%s' "$body" | jq -r '.properties."default-base-location"')" = "$location" ] ||
  fail "catalog $CATALOG has another base location than $location (drift)"

# 3. Roles, grants and principals. A principal role and the catalog role of the
# same name pair up: writer -> writer, reader -> reader.
for role in writer reader; do
  case $role in
    writer) grants=$WRITER_GRANTS principal_secret=$writer_secret ;;
    reader) grants=$READER_GRANTS principal_secret=$reader_secret ;;
  esac
  principal=mg_$role

  api "$root" POST "$MGMT/principal-roles" "{\"principalRole\":{\"name\":\"$role\"}}"
  expect "create principal role $role" "$HTTP_CREATED" "$HTTP_CONFLICT"
  created "principal role $role"
  api "$root" POST "$MGMT/catalogs/$CATALOG/catalog-roles" "{\"catalogRole\":{\"name\":\"$role\"}}"
  expect "create catalog role $role" "$HTTP_CREATED" "$HTTP_CONFLICT"
  created "catalog role $role"
  for grant in $grants; do
    api "$root" PUT "$MGMT/catalogs/$CATALOG/catalog-roles/$role/grants" "{\"grant\":{\"type\":\"catalog\",\"privilege\":\"$grant\"}}"
    expect "grant $grant to catalog role $role" "$HTTP_CREATED"
  done
  api "$root" GET "$MGMT/catalogs/$CATALOG/catalog-roles/$role/grants"
  expect "list grants of catalog role $role" "$HTTP_OK"
  # shellcheck disable=SC2086 # $grants is a list of words
  only "catalog role $role" "$(printf 'catalog:%s ' $grants)" "$(printf '%s' "$body" | jq -r '.grants[] | "\(.type):\(.privilege)"')"
  echo "catalog role $role: grants $(printf '%s' "$grants" | tr ' ' ',')"

  api "$root" PUT "$MGMT/principal-roles/$role/catalog-roles/$CATALOG" "{\"catalogRole\":{\"name\":\"$role\"}}"
  expect "assign catalog role $role to principal role $role" "$HTTP_CREATED"
  api "$root" GET "$MGMT/principal-roles/$role/catalog-roles/$CATALOG"
  expect "list catalog roles of principal role $role" "$HTTP_OK"
  only "principal role $role" "$role" "$(printf '%s' "$body" | jq -r '.roles[].name')"

  # The create response holds generated credentials: drop it unread.
  api "$root" POST "$MGMT/principals" "{\"principal\":{\"name\":\"$principal\"}}"
  case $code in 2*) body= ;; esac # any success
  expect "create principal $principal" "$HTTP_CREATED" "$HTTP_CONFLICT"
  created "principal $principal"
  # Polaris 1.9.1 accepts a chosen client ID and secret here. The response
  # repeats the secret: drop it unread.
  api "$root" POST "$MGMT/principals/$principal/reset" "{\"clientId\":\"$principal\",\"clientSecret\":\"$principal_secret\"}"
  case $code in 2*) body= ;; esac # any success
  expect "set the credentials of principal $principal" "$HTTP_OK"
  api "$root" PUT "$MGMT/principals/$principal/principal-roles" "{\"principalRole\":{\"name\":\"$role\"}}"
  expect "assign principal role $role to principal $principal" "$HTTP_CREATED"
  api "$root" GET "$MGMT/principals/$principal/principal-roles"
  expect "list principal roles of principal $principal" "$HTTP_OK"
  only "principal $principal" "$role" "$(printf '%s' "$body" | jq -r '.roles[].name')"
  echo "principal $principal: client ID $principal, principal role $role"
done
principal_secret=

# 4. Namespaces and tables, created by root; existing tables stay as they are
# (no schema migration).
tables=
for file in "$TABLES"/*.json; do
  [ -e "$file" ] || continue
  name=${file##*/}
  name=${name%.json}
  namespace=${name%%.*}
  table=${name#*.}
  case $namespace.$table in
    *[!a-z0-9_.]* | .* | *. | *.*.*) fail "table file $file: name must be <namespace>.<table>.json with [a-z0-9_]" ;;
  esac
  [ "$namespace" != "$table" ] || fail "table file $file: name must be <namespace>.<table>.json"
  request=$(jq -ce --arg t "$table" 'if has("name") then error("has a name") else .name = $t end' "$file") ||
    fail "table file $file: not a CreateTableRequest without \"name\""
  api "$root" POST "/api/catalog/v1/$CATALOG/namespaces" "{\"namespace\":[\"$namespace\"]}"
  expect "create namespace $namespace" "$HTTP_OK" "$HTTP_CONFLICT"
  created "namespace $namespace"
  api "$root" POST "/api/catalog/v1/$CATALOG/namespaces/$namespace/tables" "$request"
  expect "create table $namespace.$table" "$HTTP_OK" "$HTTP_CONFLICT"
  created "table $namespace.$table"
  tables="$tables $namespace.$table"
done

# 5. Self-check: both principals get a token, and the reader loads every table.
token mg_writer "$writer_secret" >/dev/null
reader=$(token mg_reader "$reader_secret")
for t in $tables; do
  api "$reader" GET "/api/catalog/v1/$CATALOG/namespaces/${t%%.*}/tables/${t#*.}"
  expect "load table $t as mg_reader" "$HTTP_OK"
done
body=''
reader=''
root=''
echo "lakehouse bootstrap complete: catalog $CATALOG, tables:${tables:- none}"
