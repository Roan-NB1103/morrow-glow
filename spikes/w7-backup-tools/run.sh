#!/bin/sh
# W7 spike (ADR-0010): back up the Playground's state with two candidate tool
# chains, delete the original, restore each into a new project, and compare.
#
#   export   pg_dump of the Polaris database, an rclone copy of every RustFS
#            bucket, and the secrets file, into a staging directory
#   A        restic: an encrypted, deduplicating repository (password)
#   B        tar + age: one archive per backup, encrypted to an age public key;
#            the private key is needed only to restore
#
# Both restores go into a new Compose project that has no secrets file of its
# own. A restore passes if the catalog names the same metadata file for every
# table and the dlt ingestion's own status check finds every batch in Bronze
# with the same rows and snapshot as before.
#
# Needs: docker with compose, python3, Go 1.21 or later (it fetches the pinned
# toolchain), the ingestion's packages (MG_INGEST_SITE,
# demo/ingestion/scripts/install-packages.sh). Pulls the pinned restic and
# rclone images and builds age 1.4.0 into a local image (age/Dockerfile). Prints TAP-style lines and a results table; exits 1 if
# a check fails. Removes its projects, volumes and files at the end.
set -u
dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
compose_dir=$repo/deployments/compose
config=${MG_SPIKE_CONFIG:-$repo/demo/generator/tests/small.toml}
split=${MG_SPIKE_SPLIT_DAY:-5}
work=$(mktemp -d)
project="mg-bk-$$"
failures=0

RESTIC_IMAGE=restic/restic:0.20.0@sha256:c907f4b76cf63e41517573a37b0319ff78b83db524aac3401a1cf54521d8f2a4
RCLONE_IMAGE=rclone/rclone:1.76.1@sha256:62dae32d3bf7a5d665b6bdb184ae8a154f94a4ef3481de0172d9f25768166134
AGE_IMAGE=mg-spike-age:local

: "${MG_INGEST_SITE:?set MG_INGEST_SITE to an installed ingestion package directory}"
export MG_INGEST_SITE MG_LANDING_DIR="$work/landing" MG_RUSTFS_S3_PORT="${MG_TEST_S3_PORT:-19850}"

ok() { echo "ok - $1"; }
not_ok() { echo "not ok - $1"; failures=$((failures + 1)); }
expect() { if [ "$2" = "$3" ]; then ok "$1"; else not_ok "$1 (got '$2', want '$3')"; fi; }
now() { date +%s.%N; }
secs() { python3 -c "import sys; print(f'{float(sys.argv[2]) - float(sys.argv[1]):.1f}')" "$1" "$2"; }
size() { du -sb "$1" | cut -f1; }
# use PROJECT: the Compose project and secrets file that dc, ingest and the helpers act on.
use() { COMPOSE_PROJECT_NAME=$1; MG_COMPOSE_SECRETS_DIR=$work/secrets-$1; export COMPOSE_PROJECT_NAME MG_COMPOSE_SECRETS_DIR; }
dc() { "$compose_dir/scripts/compose.sh" --progress quiet "$@"; }
ingest() { "$repo/demo/ingestion/scripts/ingest.sh" "$@"; }
secret() { sed -n "s/^$1=//p" "$MG_COMPOSE_SECRETS_DIR/compose.env"; }

cleanup() {
  for p in "$project" "$project-a" "$project-b"; do
    l="label=com.docker.compose.project=$p"
    docker ps -aq --filter "$l" | xargs -r docker rm -f -v >/dev/null 2>&1
    docker volume ls -q --filter "$l" | xargs -r docker volume rm >/dev/null 2>&1
    docker network ls -q --filter "$l" | xargs -r docker network rm >/dev/null 2>&1
  done
  docker rm -f "$project-rcl" >/dev/null 2>&1
  docker network rm "$project-backup" >/dev/null 2>&1
  # MG_BK_LOGS=DIR keeps the logs (checked for secrets before the results).
  [ -n "${MG_BK_LOGS:-}" ] && mkdir -p "$MG_BK_LOGS" && cp "$work"/*.log "$MG_BK_LOGS"/ 2>/dev/null
  rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# rclone_conf: an rclone configuration for the current project's RustFS, from
# the secrets file; mode 0600, mounted read-only, removed with the work dir.
rclone_conf() {
  umask 077
  printf '[rustfs]\ntype = s3\nprovider = Other\nendpoint = http://rustfs:9000\nregion = us-east-1\nforce_path_style = true\naccess_key_id = %s\nsecret_access_key = %s\n' \
    "$(secret MG_RUSTFS_ACCESS_KEY)" "$(secret MG_RUSTFS_SECRET_KEY)" >"$work/rclone-$COMPOSE_PROJECT_NAME.conf"
  umask 022
}
# rclone ARGS...: rclone on the project's internal network (no route out).
rclone() {
  docker run --rm --network "${COMPOSE_PROJECT_NAME}_internal" --cap-drop ALL --security-opt no-new-privileges \
    -v "$work/rclone-$COMPOSE_PROJECT_NAME.conf:/config/rclone/rclone.conf:ro" -v "$work:$work" "$RCLONE_IMAGE" "$@"
}
# restic ARGS...: restic with no network, the repository and the password file mounted.
# Both run as the invoking user, who owns the work directory and the keys.
restic_run() {
  key=$1
  shift
  docker run --rm -i --network none --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
    -e RESTIC_CACHE_DIR=/tmp/cache -e RESTIC_REPOSITORY=/repo -e RESTIC_PASSWORD_FILE=/key \
    -v "${restic_repo:-$work/target-a}:/repo" -v "$key:/key:ro" -v "$work:$work" "$RESTIC_IMAGE" "$@"
}
# age ARGS...: age with no network, reading stdin and writing stdout.
age_run() {
  docker run --rm -i --network none --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
    -v "$work/keys:/keys:ro" "$AGE_IMAGE" "$@"
}

# catalog_state OUT: "namespace.table metadata-location" for every table, as mg_reader.
catalog_state() {
  pl=$(dc ps -q polaris)
  token=$(printf 'grant_type=client_credentials&client_id=mg_reader&client_secret=%s&scope=PRINCIPAL_ROLE:ALL' "$(secret MG_POLARIS_READER_SECRET)" |
    docker exec -i "$pl" curl -s -m 10 -d @- http://127.0.0.1:8181/api/catalog/v1/oauth/tokens | sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p')
  call() { printf 'header = "Authorization: Bearer %s"\n' "$token" | docker exec -i "$pl" curl -s -m 10 -K - "http://127.0.0.1:8181/api/catalog/v1/playground$1"; }
  : >"$1"
  for ns in $(call /namespaces | python3 -c 'import json,sys; print(" ".join(".".join(n) for n in json.load(sys.stdin)["namespaces"]))'); do
    for t in $(call "/namespaces/$ns/tables" | python3 -c 'import json,sys; print(" ".join(i["name"] for i in json.load(sys.stdin)["identifiers"]))'); do
      printf '%s.%s %s\n' "$ns" "$t" "$(call "/namespaces/$ns/tables/$t" | python3 -c 'import json,sys; print(json.load(sys.stdin)["metadata-location"])')" >>"$1"
    done
  done
  sort -o "$1" "$1"
  token=
}
# bronze_state OUT: the ingestion's status report without the per-batch list.
bronze_state() {
  ingest status >"$work/status.json" 2>"$work/status.err"
  rc=$?
  python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(json.dumps({"states": sorted({b["state"] for b in d["batches"]}), "unknown": d["unknown_source_files"], "tables": d["tables"]}, sort_keys=True))' \
    "$work/status.json" >"$1" 2>/dev/null
  return $rc
}
start() {
  dc up -d --wait --wait-timeout 240 >>"$work/up.log" 2>&1 && dc wait lakehouse-bootstrap >>"$work/up.log" 2>&1
}

# export_state STAGE: secrets file, catalog dump, then every object (ADR-0010 rule 2: catalog first).
export_state() {
  rm -rf "$1" && mkdir -p "$1/objects" && chmod 700 "$1"
  cp "$MG_COMPOSE_SECRETS_DIR/compose.env" "$1/compose.env"
  docker exec "$(dc ps -q postgres)" pg_dump -U postgres -d polaris -n polaris_schema -Fc >"$1/polaris.dump" &&
    rclone copy rustfs: "$1/objects"
}
# import_state STAGE: into the current project, which has nothing yet.
import_state() {
  mkdir -p "$MG_COMPOSE_SECRETS_DIR" && chmod 700 "$MG_COMPOSE_SECRETS_DIR"
  cp "$1/compose.env" "$MG_COMPOSE_SECRETS_DIR/compose.env" && chmod 600 "$MG_COMPOSE_SECRETS_DIR/compose.env"
  rclone_conf
  dc up -d --wait --wait-timeout 120 postgres rustfs >>"$work/up.log" 2>&1 &&
    dc up -d polaris-db-setup >>"$work/up.log" 2>&1 && dc wait polaris-db-setup >>"$work/up.log" 2>&1 &&
    docker exec -i "$(dc ps -q postgres)" pg_restore -U postgres -d polaris --clean --if-exists --exit-on-error <"$1/polaris.dump" &&
    rclone copy "$1/objects" rustfs: &&
    start
}

echo "# Backup tool spike (projects $project, $project-a, $project-b; config $(basename "$config"), split after day $split)"
mkdir -p "$work/age-build" && cp "$dir/age/Dockerfile" "$work/age-build/"
if ! (cd "$work/age-build" && GOBIN="$work/age-build" CGO_ENABLED=0 GOTOOLCHAIN=go1.27.5 GOFLAGS=-trimpath \
  go install filippo.io/age/cmd/age@v1.4.0 filippo.io/age/cmd/age-keygen@v1.4.0 >"$work/age-build.log" 2>&1) ||
  ! docker build -q -t "$AGE_IMAGE" "$work/age-build" >/dev/null; then
  not_ok "build age 1.4.0"
  tail -n 5 "$work/age-build.log" | sed 's/^/#   /'
  exit 1
fi
mkdir -p "$work/keys" "$work/target-a" "$work/target-b" "$work/off-device"
chmod 700 "$work/keys" "$work/off-device"

# 0. Versions.
echo "# restic: $(docker run --rm --network none "$RESTIC_IMAGE" version | head -1)"
echo "# rclone: $(docker run --rm --network none "$RCLONE_IMAGE" version | head -1)"
echo "# age: $(docker run --rm --network none "$AGE_IMAGE" age --version)"

# 1. The original: Playground, Bronze from the first days of the configuration.
use "$project"
"$compose_dir/scripts/init-secrets.sh" >/dev/null
python3 "$repo/demo/generator/generate.py" generate --config "$config" --out "$MG_LANDING_DIR" --through-day "$split" >/dev/null
chmod -R a+rX "$MG_LANDING_DIR"
if start && ingest sync >"$work/sync1.log" 2>&1; then ok "original: stack up, Bronze loaded through day $split"; else not_ok "original: stack up and Bronze loaded"; tail -n 5 "$work/up.log" "$work/sync1.log" | sed 's/^/#   /'; exit 1; fi
rclone_conf

# 2. Keys. A: a random password (the same secret on the device and off it).
#    B: an age key pair; only the public key stays on the device.
head -c 32 /dev/urandom | base64 | tr -d '\n' >"$work/keys/restic-password"
head -c 32 /dev/urandom | base64 | tr -d '\n' >"$work/keys/restic-wrong"
age_run age-keygen 2>/dev/null >"$work/off-device/age-identity.txt"
sed -n 's/^# public key: //p' "$work/off-device/age-identity.txt" >"$work/keys/age-recipient.txt"
age_run age-keygen 2>/dev/null >"$work/off-device/age-wrong.txt"
expect "age: the recipient file on the device holds a public key only" "$(grep -c '^age1' "$work/keys/age-recipient.txt"):$(grep -c 'AGE-SECRET-KEY' "$work/keys/age-recipient.txt")" 1:0
restic_run "$work/keys/restic-password" init >"$work/restic-init.log" 2>&1 || not_ok "restic: init the repository"

# Filled in by backup 1 and backup 2 (through eval below).
objects_1='' objects_2=''
export_s_1='' export_s_2=''
stage_b_1='' stage_b_2=''
restic_s_1='' restic_s_2=''
repo_b_1='' repo_b_2=''
age_s_1='' age_s_2=''
archive_b_1='' archive_b_2=''
# backup N: export, then seal with both candidates; records times and sizes.
backup() {
  n=$1
  t0=$(now)
  export_state "$work/stage" || { not_ok "export $n"; return; }
  t1=$(now)
  restic_run "$work/keys/restic-password" backup --host playground --tag "backup-$n" "$work/stage" >"$work/restic-$n.log" 2>&1 || not_ok "restic backup $n"
  t2=$(now)
  tar -C "$work/stage" -cf - . | age_run age -R /keys/age-recipient.txt >"$work/target-b/backup-$n.tar.age" || not_ok "age backup $n"
  t3=$(now)
  eval "export_s_$n=$(secs "$t0" "$t1") restic_s_$n=$(secs "$t1" "$t2") age_s_$n=$(secs "$t2" "$t3")"
  eval "stage_b_$n=$(size "$work/stage") repo_b_$n=$(size "$work/target-a") archive_b_$n=$(size "$work/target-b/backup-$n.tar.age")"
  eval "objects_$n=$(find "$work/stage/objects" -type f | wc -l | tr -d ' ')"
}
backup 1
ok "backup 1: exported and sealed with both candidates"

# 3. More data, then the second backup (what an incremental backup costs).
python3 "$repo/demo/generator/generate.py" generate --config "$config" --out "$MG_LANDING_DIR" >/dev/null
chmod -R a+rX "$MG_LANDING_DIR"
if ingest sync >"$work/sync2.log" 2>&1; then ok "original: the remaining days loaded"; else not_ok "original: the remaining days loaded"; fi
catalog_state "$work/catalog-original.txt"
bronze_state "$work/bronze-original.json" || not_ok "original: ingestion status reports a problem"
backup 2
ok "backup 2: exported and sealed with both candidates"
echo "# original catalog: $(wc -l <"$work/catalog-original.txt" | tr -d ' ') tables"

# 4. Confidentiality and integrity of what leaves the device.
# Markers go to grep through a file (-f), so the secret is in no command line.
umask 077
{ secret MG_POLARIS_ROOT_SECRET; printf '%s\n' polaris_schema format-version PAR1 synthetic_retail_bronze; } >"$work/markers"
umask 022
expect "the markers occur in the plaintext staging directory (control)" "$(grep -rlaF -f "$work/markers" "$work/stage" | wc -l | tr -d ' ' | sed 's/^0$/none/;s/^[1-9][0-9]*$/some/')" some
for target in a b; do
  expect "target $target: no plaintext marker (a secret, catalog, Iceberg and Parquet strings) in any file" "$(grep -rlaF -f "$work/markers" "$work/target-$target" | wc -l | tr -d ' ')" 0
done
rm -f "$work/markers"
if restic_run "$work/keys/restic-wrong" snapshots >"$work/restic-wrong.log" 2>&1; then rc=opened; else rc=refused; fi
expect "restic: a wrong password opens nothing" "$rc:$(grep -c 'wrong password' "$work/restic-wrong.log")" refused:1
if age_run age -d -i /keys/age-recipient.txt <"$work/target-b/backup-2.tar.age" >/dev/null 2>&1; then
  not_ok "age: the public key on the device cannot decrypt"
else ok "age: the public key on the device cannot decrypt"; fi
cp "$work/off-device/age-wrong.txt" "$work/keys/age-wrong.txt"
if age_run age -d -i /keys/age-wrong.txt <"$work/target-b/backup-2.tar.age" >/dev/null 2>&1; then
  not_ok "age: a wrong identity decrypts nothing"
else ok "age: a wrong identity decrypts nothing"; fi
rm -f "$work/keys/age-wrong.txt"
# Flip one byte in the middle of a copy and expect each tool to refuse it
# (control: the untouched repository passes the same check).
if restic_run "$work/keys/restic-password" check --read-data >"$work/check-a.log" 2>&1; then
  ok "restic check --read-data passes on the untouched repository"
else not_ok "restic check --read-data passes on the untouched repository"; fi
cp -a "$work/target-a" "$work/tamper-a"
pack=$(find "$work/tamper-a/data" -type f -size +2k | head -n 1)
python3 -c 'import sys; p=sys.argv[1]; b=bytearray(open(p,"rb").read()); b[len(b)//2]^=1; open(p,"wb").write(b)' "$pack"
restic_repo="$work/tamper-a"
if restic_run "$work/keys/restic-password" check --read-data >"$work/tamper-a.log" 2>&1; then
  not_ok "restic check --read-data finds a flipped byte"
else ok "restic check --read-data finds a flipped byte: $(grep -c -i 'error\|fail\|does not match' "$work/tamper-a.log") error lines"; fi
restic_repo=''
cp "$work/target-b/backup-2.tar.age" "$work/tamper-b.age"
python3 -c 'import sys; p=sys.argv[1]; b=bytearray(open(p,"rb").read()); b[len(b)//2]^=1; open(p,"wb").write(b)' "$work/tamper-b.age"
cp "$work/off-device/age-identity.txt" "$work/keys/age-identity.txt"
if age_run age -d -i /keys/age-identity.txt <"$work/tamper-b.age" >/dev/null 2>"$work/tamper-b.log"; then
  not_ok "age refuses an archive with a flipped byte"
else ok "age refuses an archive with a flipped byte"; fi
rm -f "$work/keys/age-identity.txt"

# 5. Append-only target for A: restic through `rclone serve restic --append-only`.
docker network create --internal "$project-backup" >/dev/null
docker run -d --name "$project-rcl" --network "$project-backup" --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
  -v "$work/target-a:/repo" "$RCLONE_IMAGE" serve restic --append-only --addr :8000 /repo >/dev/null
rest() {
  docker run --rm --network "$project-backup" --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges -e RESTIC_CACHE_DIR=/tmp/cache -e RESTIC_REPOSITORY="rest:http://$project-rcl:8000/" \
    -e RESTIC_PASSWORD_FILE=/key -v "$work/keys/restic-password:/key:ro" "$RESTIC_IMAGE" "$@"
}
until rest cat config >/dev/null 2>&1; do i=$((${i:-0} + 1)); [ "$i" -gt 30 ] && break; sleep 1; done
snapshots_before=$(rest snapshots --json 2>/dev/null | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))')
rest forget --keep-last 1 --prune >"$work/append-only.log" 2>&1
rc=$?
snapshots_after=$(rest snapshots --json 2>/dev/null | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))')
expect "restic through an append-only rclone server: forget --prune fails and no snapshot is removed" "$([ "$rc" -ne 0 ] && echo failed):$snapshots_after" "failed:$snapshots_before"
docker rm -f "$project-rcl" >/dev/null 2>&1

# 6. Delete the original: data volumes and the secrets file.
"$compose_dir/scripts/reset.sh" --yes --secrets >"$work/reset.log" 2>&1
expect "original deleted: no volume and no secrets file left" \
  "$(docker volume ls -q --filter "label=com.docker.compose.project=$project" | wc -l | tr -d ' '):$([ -e "$MG_COMPOSE_SECRETS_DIR/compose.env" ] && echo kept || echo gone)" 0:gone

# 7. Restore each candidate into a new project with no secrets file of its own.
restore_check() {
  catalog_state "$work/catalog-$1.txt"
  expect "$1: the catalog names the same metadata file for every table ($(wc -l <"$work/catalog-$1.txt" | tr -d ' ') tables)" \
    "$(cmp -s "$work/catalog-original.txt" "$work/catalog-$1.txt" && echo same || echo differs)" same
  bronze_state "$work/bronze-$1.json"
  expect "$1: the ingestion finds every batch loaded, with the same rows and snapshots as before" \
    "$?:$(cmp -s "$work/bronze-original.json" "$work/bronze-$1.json" && echo same || echo differs)" 0:same
  expect "$1: mg_writer and mg_reader sign in with the restored secrets" "$(for c in mg_writer:MG_POLARIS_WRITER_SECRET mg_reader:MG_POLARIS_READER_SECRET; do
    printf 'grant_type=client_credentials&client_id=%s&client_secret=%s&scope=PRINCIPAL_ROLE:ALL' "${c%%:*}" "$(secret "${c#*:}")" |
      docker exec -i "$(dc ps -q polaris)" curl -s -o /dev/null -w '%{http_code} ' -m 10 -d @- http://127.0.0.1:8181/api/catalog/v1/oauth/tokens
  done)" '200 200 '
}
use "$project-a"
t0=$(now)
rm -rf "$work/restore-a" && mkdir -p "$work/restore-a"
if restic_run "$work/keys/restic-password" restore latest --target "$work/restore-a" >"$work/restic-restore.log" 2>&1 &&
  import_state "$work/restore-a$work/stage"; then
  restore_a_s=$(secs "$t0" "$(now)")
  ok "A (restic): restored into $COMPOSE_PROJECT_NAME and started (${restore_a_s} s)"
  restore_check A
else
  not_ok "A (restic): restore and start"
  tail -n 5 "$work/restic-restore.log" "$work/up.log" | sed 's/^/#   /'
fi
dc down -v >/dev/null 2>&1 # frees the published port for B
use "$project-b"
t0=$(now)
cp "$work/off-device/age-identity.txt" "$work/keys/age-identity.txt"
rm -rf "$work/restore-b" && mkdir -p "$work/restore-b"
if age_run age -d -i /keys/age-identity.txt <"$work/target-b/backup-2.tar.age" | tar -C "$work/restore-b" -xf - &&
  import_state "$work/restore-b"; then
  restore_b_s=$(secs "$t0" "$(now)")
  ok "B (age): restored into $COMPOSE_PROJECT_NAME and started (${restore_b_s} s)"
  restore_check B
else
  not_ok "B (age): restore and start"
  tail -n 5 "$work/up.log" | sed 's/^/#   /'
fi
rm -f "$work/keys/age-identity.txt"

# No generated secret, password or private key in any log (keys from the
# staged secrets file, the restic passwords, the age identities).
umask 077
{
  sed -n 's/^MG_[A-Z_]*=//p' "$work/stage/compose.env"
  printf '%s\n' "$(cat "$work/keys/restic-password")" "$(cat "$work/keys/restic-wrong")"
  grep -h '^AGE-SECRET-KEY' "$work/off-device/age-identity.txt" "$work/off-device/age-wrong.txt"
} | grep -v '^$' >"$work/secret-values"
umask 022
expect "no secret value, password or private key in any log ($(wc -l <"$work/secret-values" | tr -d ' ') values, $(find "$work" -maxdepth 1 -name '*.log' | wc -l | tr -d ' ') logs)" \
  "$(find "$work" -maxdepth 1 -name '*.log' -exec grep -laF -f "$work/secret-values" {} + | wc -l | tr -d ' ')" 0
rm -f "$work/secret-values"

# 8. Results.
echo "# | | backup 1 | backup 2 |"
echo "# |---|---:|---:|"
echo "# | objects copied from RustFS | $objects_1 | $objects_2 |"
echo "# | export (pg_dump + rclone), s | $export_s_1 | $export_s_2 |"
echo "# | staging size, bytes | $stage_b_1 | $stage_b_2 |"
echo "# | A restic: time, s | $restic_s_1 | $restic_s_2 |"
echo "# | A restic: repository size after, bytes | $repo_b_1 | $repo_b_2 |"
echo "# | B age: time, s | $age_s_1 | $age_s_2 |"
echo "# | B age: archive size, bytes | $archive_b_1 | $archive_b_2 |"
echo "# restore into a new project and start: A ${restore_a_s:-failed} s, B ${restore_b_s:-failed} s"
if [ "$failures" -eq 0 ]; then echo "# all checks passed"; else echo "# $failures check(s) failed"; exit 1; fi
